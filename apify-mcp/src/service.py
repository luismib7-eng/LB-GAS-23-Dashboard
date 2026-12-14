"""Pure query functions over a Snapshot. No I/O, no billing: easy to unit-test."""

from __future__ import annotations

from collections import defaultdict
from datetime import date as Date
from datetime import timedelta

from .models import (
    Competitor,
    DailyPrice,
    LeaderRow,
    LocalBand,
    MarketSnapshot,
    MarketStat,
    MunicipalityRank,
    MunicipalityRanking,
    PriceMove,
    PriceMoves,
    PriceTrend,
    PricingBehavior,
    PricingLeaders,
    StationList,
    StationPrice,
    StationReport,
    TrendPoint,
)
from .scraper import (
    FUELS,
    Snapshot,
    Station,
    haversine_km,
    match_state,
    norm,
    permit_key,
    quantile,
    snapshot_at,
    text_matches,
    to_float,
    to_int,
)

MIN_BAND = 8  # same threshold as the dashboard's bandaLocal()
BAND_RADIUS_KM = 5.0


class QueryError(ValueError):
    """Bad or unresolvable input; message is safe to show to the caller."""


# ---------------------------------------------------------------- shared
def _r2(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def _change_7d(st: Station, fuel: str, snap: Snapshot) -> float | None:
    latest = snap.latest
    now = st.price(fuel, latest) if latest else None
    if now is None:
        return None
    for d in snap.dates:  # oldest first
        old = st.price(fuel, d)
        if old is not None:
            return _r2(now - old) if d != latest else 0.0
    return None


def to_station_price(st: Station, snap: Snapshot, fuel: str = "regular", distance: float | None = None) -> StationPrice:
    d = snap.latest
    row = st.prices.get(d) if d else None
    return StationPrice(
        permit=st.permit,
        name=st.name,
        commercial_name=st.commercial_name,
        brand=st.brand,
        address=st.address,
        postal_code=st.postal_code,
        municipality=st.municipality,
        state=st.state,
        region=st.region,
        latitude=st.lat,
        longitude=st.lon,
        distance_km=_r2(distance),
        regular=row[0] if row else None,
        premium=row[1] if row else None,
        diesel=row[2] if row else None,
        change_7d=_change_7d(st, fuel, snap),
        snapshot_at=snapshot_at(d),
    )


def _state_filter(snap: Snapshot, state: str | None) -> str | None:
    """Resolve a user state string to the catalog's spelling, or raise."""
    if not state:
        return None
    q = match_state(state)
    known = {norm(s.state): s.state for s in snap.stations.values() if s.state}
    if q in known:
        return known[q]
    hits = [v for k, v in known.items() if q and q in k]
    if len(hits) == 1:
        return hits[0]
    raise QueryError(f"Unknown Mexican state '{state}'. Valid: {', '.join(sorted(known.values()))}")


def _summary(prices: list[float]) -> tuple[float | None, float | None, float | None]:
    if not prices:
        return None, None, None
    return min(prices), _r2(sum(prices) / len(prices)), max(prices)


# ---------------------------------------------------------------- tools
def find_cheapest_near(
    snap: Snapshot, latitude: float, longitude: float, radius_km: float, fuel: str, limit: int
) -> StationList:
    if not (14.0 <= latitude <= 33.5 and -118.6 <= longitude <= -86.5):
        raise QueryError("Coordinates are outside Mexico (lat 14..33.5, lon -118.6..-86.5).")
    latest = snap.latest
    found: list[tuple[float, float, Station]] = []
    for st in snap.stations.values():
        if st.lat is None or st.lon is None or abs(st.lat - latitude) > radius_km / 100:
            continue  # 1 degree of latitude ~ 111 km: cheap pre-filter
        p = st.price(fuel, latest) if latest else None
        if p is None:
            continue
        dist = haversine_km(latitude, longitude, st.lat, st.lon)
        if dist <= radius_km:
            found.append((p, dist, st))
    found.sort(key=lambda t: (t[0], t[1]))
    lo, avg, hi = _summary([p for p, _, _ in found])
    return StationList(
        fuel=fuel,  # type: ignore[arg-type]
        snapshot_at=snapshot_at(latest),
        total_matches=len(found),
        cheapest=lo,
        average=avg,
        most_expensive=hi,
        stations=[to_station_price(st, snap, fuel, dist) for _, dist, st in found[:limit]],
    )


def search_stations(
    snap: Snapshot,
    query: str | None,
    state: str | None,
    municipality: str | None,
    postal_code: str | None,
    fuel: str,
    sort: str,
    limit: int,
) -> StationList:
    if not any([query, state, municipality, postal_code]):
        raise QueryError("Give at least one filter: query, state, municipality or postal_code.")
    st_name = _state_filter(snap, state)
    mun = norm(municipality) if municipality else None
    latest = snap.latest
    rows: list[tuple[float | None, Station]] = []
    for st in snap.stations.values():
        if st_name and st.state != st_name:
            continue
        if mun and norm(st.municipality) != mun:
            continue
        if postal_code and (st.postal_code or "") != postal_code.strip():
            continue
        if query and not (
            permit_key(query) == st.key or text_matches(query, st.name, st.commercial_name, st.brand, st.address)
        ):
            continue
        p = st.price(fuel, latest) if latest else None
        if sort != "name" and p is None:
            continue
        rows.append((p, st))
    if sort == "price_desc":
        rows.sort(key=lambda t: -(t[0] or 0))
    elif sort == "name":
        rows.sort(key=lambda t: t[1].name)
    else:
        rows.sort(key=lambda t: t[0] or 99)
    lo, avg, hi = _summary([p for p, _ in rows if p is not None])
    return StationList(
        fuel=fuel,  # type: ignore[arg-type]
        snapshot_at=snapshot_at(latest),
        total_matches=len(rows),
        cheapest=lo,
        average=avg,
        most_expensive=hi,
        stations=[to_station_price(st, snap, fuel) for _, st in rows[:limit]],
    )


def _find_station(snap: Snapshot, permit: str) -> Station:
    st = snap.stations.get(permit_key(permit))
    if st is None:
        raise QueryError(
            f"No station with permit '{permit}'. Use search_gas_stations to find the permit (e.g. PL/1234/EXP/ES/2015)."
        )
    return st


def local_band(snap: Snapshot, st: Station, fuel: str) -> LocalBand | None:
    """Percentile band like the dashboard: 5 km radius, then municipality, state, national (min 8)."""
    latest = snap.latest
    price = st.price(fuel, latest) if latest else None
    if price is None:
        return None
    universes: list[tuple[str, str, list[float]]] = []
    if st.lat is not None and st.lon is not None:
        vals = [
            p
            for o in snap.stations.values()
            if o.lat is not None
            and abs(o.lat - st.lat) < 0.06
            and (p := o.price(fuel, latest)) is not None
            and haversine_km(st.lat, st.lon, o.lat, o.lon) <= BAND_RADIUS_KM  # type: ignore[arg-type]
        ]
        universes.append(("radius", f"{BAND_RADIUS_KM:g} km radius", vals))
    if st.municipality and st.state:
        vals = [
            p
            for o in snap.stations.values()
            if o.state == st.state and o.municipality == st.municipality and (p := o.price(fuel, latest)) is not None
        ]
        universes.append(("municipality", f"{st.municipality}, {st.state}", vals))
    if st.state:
        vals = [p for o in snap.stations.values() if o.state == st.state and (p := o.price(fuel, latest)) is not None]
        universes.append(("state", st.state, vals))
    vals = [p for o in snap.stations.values() if (p := o.price(fuel, latest)) is not None]
    universes.append(("national", "Mexico", vals))
    for scope, label, values in universes:
        if len(values) < MIN_BAND:
            continue
        v = sorted(values)
        p25, p50, p75, p90 = (quantile(v, q) for q in (0.25, 0.5, 0.75, 0.9))
        if price <= p25:
            badge = "fair_price"
        elif price >= p90:
            badge = "exposure_risk"
        elif price >= p75:
            badge = "upper_quartile"
        else:
            badge = "mid_band"
        rank = 100.0 * sum(1 for x in v if x <= price) / len(v)
        return LocalBand(
            fuel=fuel,  # type: ignore[arg-type]
            price=price,
            scope=scope,  # type: ignore[arg-type]
            scope_label=label,
            stations_compared=len(v),
            p25=round(p25, 2),
            median=round(p50, 2),
            p75=round(p75, 2),
            p90=round(p90, 2),
            percentile_rank=round(rank, 1),
            badge=badge,  # type: ignore[arg-type]
        )
    return None


def behavior_of(snap: Snapshot, key: str) -> PricingBehavior | None:
    r = snap.behavior.get(key)
    if not r:
        return None
    leads, follows = to_int(r.get("Inicia")) or 0, to_int(r.get("Sigue")) or 0
    evaluated = to_int(r.get("Dias_evaluados")) or 0
    ratio = round(leads / evaluated, 3) if evaluated else None
    if evaluated == 0:
        role = "static"
    elif ratio is not None and ratio >= 0.6:
        role = "leader"
    elif ratio is not None and ratio <= 0.4:
        role = "follower"
    else:
        role = "mixed"
    return PricingBehavior(
        price_moves=to_int(r.get("Movimientos")) or 0,
        last_move_date=(r.get("Ultimo") or None),
        days_without_moving=to_int(r.get("Dias_sin_mover")),
        neighbors_within_5km=to_int(r.get("Vecinos")) or 0,
        days_evaluated=evaluated,
        leads=leads,
        follows=follows,
        leader_ratio=ratio,
        role=role,  # type: ignore[arg-type]
    )


def _move(r: dict[str, str]) -> PriceMove | None:
    prev, new, chg = to_float(r.get("Anterior")), to_float(r.get("Nuevo")), to_float(r.get("Cambio"))
    fuel = norm(r.get("Producto"))
    if prev is None or new is None or fuel not in FUELS:
        return None
    return PriceMove(
        date=r.get("Fecha") or "",
        permit=(r.get("Permiso CRE") or "").strip(),
        name=(r.get("Estacion") or "").strip(),
        state=r.get("Estado") or None,
        municipality=r.get("Municipio") or None,
        fuel=fuel,  # type: ignore[arg-type]
        previous=prev,
        new=new,
        change=round(chg if chg is not None else new - prev, 2),
    )


def station_report(snap: Snapshot, permit: str) -> StationReport:
    st = _find_station(snap, permit)
    main_fuel = next((f for f in FUELS if snap.latest and st.price(f, snap.latest) is not None), "regular")
    competitors: list[Competitor] = []
    if st.lat is not None and st.lon is not None:
        near = []
        for o in snap.stations.values():
            if o.key == st.key or o.lat is None or o.lon is None or abs(o.lat - st.lat) > 0.1:
                continue
            near.append((haversine_km(st.lat, st.lon, o.lat, o.lon), o))
        near.sort(key=lambda t: t[0])
        competitors = [
            Competitor(
                permit=o.permit,
                name=o.commercial_name or o.name,
                distance_km=round(d, 2),
                price=o.price(main_fuel, snap.latest) if snap.latest else None,
            )
            for d, o in near[:10]
        ]
    moves = [m for r in snap.moves if permit_key(r.get("Permiso CRE")) == st.key and (m := _move(r))]
    return StationReport(
        station=to_station_price(st, snap, main_fuel),
        staff_size=st.staff_size,
        last_7_cuts=[
            DailyPrice(date=d, regular=st.prices[d][0], premium=st.prices[d][1], diesel=st.prices[d][2])
            for d in snap.dates
            if d in st.prices
        ],
        local_bands=[b for f in FUELS if (b := local_band(snap, st, f))],
        behavior=behavior_of(snap, st.key),
        recent_moves=moves[-15:][::-1],
        nearest_competitors=competitors,
    )


_SCOPES_MARKET = {"national": "nacional", "region": "region", "brand": "marca"}


def market_snapshot(snap: Snapshot, scope: str, key: str | None, fuel: str | None, date: str | None) -> MarketSnapshot:
    fuels = [fuel] if fuel else list(FUELS)
    if scope in ("state", "municipality"):
        return _live_market(snap, scope, key, fuels)
    block = _SCOPES_MARKET[scope]
    rows = [r for r in snap.market if r.get("Bloque") == block]
    if not rows:
        raise QueryError("Market report is empty.")
    target = date or max(r["Fecha"] for r in rows)
    rows = [r for r in rows if r.get("Fecha") == target]
    if not rows:
        raise QueryError(f"No market report for {date}. Reports exist from 2026-08-19 to the latest daily cut.")
    if key:
        nk = norm(key)
        rows = [r for r in rows if nk in norm(r.get("Clave"))]
        if not rows:
            raise QueryError(f"No {scope} matching '{key}' on {target}.")
    stats = []
    for r in rows:
        f = norm(r.get("Producto"))
        if f not in fuels:
            continue
        stats.append(
            MarketStat(
                date=target,
                fuel=f,  # type: ignore[arg-type]
                scope=scope,
                key=r.get("Clave") or "",
                stations=to_int(r.get("Estaciones")) or 0,
                average=round(to_float(r.get("Promedio")) or 0, 2),
                minimum=to_float(r.get("Minimo")) or 0,
                maximum=to_float(r.get("Maximo")) or 0,
                spread_vs_min=to_float(r.get("Diferencial_vs_minimo")),
                p25=to_float(r.get("P25")),
                median=to_float(r.get("Mediana")),
                p75=to_float(r.get("P75")),
                p90=to_float(r.get("P90")),
                cheapest_station=r.get("Estacion_extremo") or None,
                cheapest_permit=r.get("Permiso_extremo") or None,
            )
        )
    stats.sort(key=lambda s: (s.key, FUELS.index(s.fuel)))
    return MarketSnapshot(snapshot_at=snapshot_at(target), stats=stats[:150])


def _live_market(snap: Snapshot, scope: str, key: str | None, fuels: list[str]) -> MarketSnapshot:
    """State / municipality stats computed from the latest cut."""
    if not key:
        raise QueryError(f"scope='{scope}' needs key (a state name, or 'Municipality, State').")
    latest = snap.latest
    if scope == "state":
        state = _state_filter(snap, key)
        members = [s for s in snap.stations.values() if s.state == state]
        label = state or key
    else:
        mun, _, state_q = key.partition(",")
        state = _state_filter(snap, state_q) if state_q.strip() else None
        members = [
            s
            for s in snap.stations.values()
            if norm(s.municipality) == norm(mun) and (state is None or s.state == state)
        ]
        if state is None and len({s.state for s in members}) > 1:
            states = sorted({s.state or "?" for s in members})
            raise QueryError(f"'{mun.strip()}' exists in several states ({', '.join(states)}). Use 'Municipality, State'.")
        label = f"{mun.strip()}, {members[0].state}" if members else key
    if not members:
        raise QueryError(f"No stations found for {scope} '{key}'.")
    stats = []
    for f in fuels:
        priced = sorted(((p, s) for s in members if (p := s.price(f, latest)) is not None), key=lambda t: t[0])
        if not priced:
            continue
        v = [p for p, _ in priced]
        stats.append(
            MarketStat(
                date=latest or "",
                fuel=f,  # type: ignore[arg-type]
                scope=scope,
                key=label,
                stations=len(v),
                average=round(sum(v) / len(v), 2),
                minimum=v[0],
                maximum=v[-1],
                spread_vs_min=round(v[-1] - v[0], 2),
                p25=round(quantile(v, 0.25), 2),
                median=round(quantile(v, 0.5), 2),
                p75=round(quantile(v, 0.75), 2),
                p90=round(quantile(v, 0.9), 2),
                cheapest_station=priced[0][1].commercial_name or priced[0][1].name,
                cheapest_permit=priced[0][1].permit,
            )
        )
    return MarketSnapshot(snapshot_at=snapshot_at(latest), stats=stats)


_SCOPES_HIST = {"national": "nacional", "region": "region", "state": "estado"}


def price_trend(snap: Snapshot, scope: str, key: str | None, fuel: str, days: int) -> PriceTrend:
    amb = _SCOPES_HIST[scope]
    rows = [r for r in snap.history if r.get("Ambito") == amb and norm(r.get("Producto")) == fuel]
    if scope == "state":
        name = _state_filter(snap, key or "")
        if not name:
            raise QueryError("scope='state' needs key, e.g. 'Jalisco'.")
        rows = [r for r in rows if r.get("Clave") == name]
        label = name
    elif scope == "region":
        if not key:
            raise QueryError("scope='region' needs key: Centro, Golfo, Noreste, Noroeste, Norte, Occidente, Sur or Sureste.")
        rows = [r for r in rows if norm(r.get("Clave")) == norm(key)]
        label = key.title()
    else:
        label = "MX"
    if not rows:
        raise QueryError(f"No history for {scope} '{key}'.")
    rows.sort(key=lambda r: r["Fecha"])
    last = Date.fromisoformat(rows[-1]["Fecha"])
    cutoff = (last - timedelta(days=days)).isoformat()
    pts = [
        TrendPoint(date=r["Fecha"], average=round(to_float(r.get("Promedio")) or 0, 3), stations=to_int(r.get("Estaciones")) or 0)
        for r in rows
        if r["Fecha"] >= cutoff
    ]
    first, lastp = pts[0], pts[-1]
    avgs = [p.average for p in pts]
    change = round(lastp.average - first.average, 3)
    return PriceTrend(
        scope=scope,
        key=label,
        fuel=fuel,  # type: ignore[arg-type]
        first_date=first.date,
        last_date=lastp.date,
        first_average=first.average,
        last_average=lastp.average,
        change=change,
        change_pct=round(100 * change / first.average, 2) if first.average else None,
        min_average=min(avgs),
        max_average=max(avgs),
        points=pts,
    )


def price_moves(
    snap: Snapshot,
    date_from: str | None,
    date_to: str | None,
    state: str | None,
    municipality: str | None,
    fuel: str | None,
    direction: str,
    min_change: float,
    limit: int,
) -> PriceMoves:
    if not snap.moves:
        raise QueryError("Price-move log is empty.")
    last = max(r["Fecha"] for r in snap.moves)
    d_to = date_to or last
    d_from = date_from or d_to
    st_name = _state_filter(snap, state)
    mun = norm(municipality) if municipality else None
    out: list[PriceMove] = []
    for r in snap.moves:
        if not (d_from <= (r.get("Fecha") or "") <= d_to):
            continue
        if st_name and r.get("Estado") != st_name:
            continue
        if mun and norm(r.get("Municipio")) != mun:
            continue
        m = _move(r)
        if m is None or (fuel and m.fuel != fuel) or abs(m.change) < min_change:
            continue
        if (direction == "up" and m.change <= 0) or (direction == "down" and m.change >= 0):
            continue
        out.append(m)
    ups = sum(1 for m in out if m.change > 0)
    out.sort(key=lambda m: (-abs(m.change), m.date))
    return PriceMoves(
        date_from=d_from,
        date_to=d_to,
        total_matches=len(out),
        increases=ups,
        decreases=len(out) - ups,
        average_change=round(sum(m.change for m in out) / len(out), 3) if out else None,
        moves=out[:limit],
    )


def pricing_leaders(
    snap: Snapshot,
    state: str | None,
    municipality: str | None,
    latitude: float | None,
    longitude: float | None,
    radius_km: float,
    role: str,
    limit: int,
) -> PricingLeaders:
    st_name = _state_filter(snap, state)
    mun = norm(municipality) if municipality else None
    use_point = latitude is not None and longitude is not None
    if not (st_name or mun or use_point):
        raise QueryError("Give state, municipality, or latitude+longitude to define the market area.")
    rows: list[LeaderRow] = []
    for key in snap.behavior:
        st = snap.stations.get(key)
        if st is None:
            continue
        if st_name and st.state != st_name:
            continue
        if mun and norm(st.municipality) != mun:
            continue
        if use_point:
            if st.lat is None or st.lon is None:
                continue
            if haversine_km(latitude, longitude, st.lat, st.lon) > radius_km:  # type: ignore[arg-type]
                continue
        b = behavior_of(snap, key)
        if b is None or b.days_evaluated == 0:
            continue
        if role != "any" and b.role != role:
            continue
        rows.append(
            LeaderRow(
                permit=st.permit,
                name=st.commercial_name or st.name,
                municipality=st.municipality,
                state=st.state,
                regular=st.price("regular", snap.latest) if snap.latest else None,
                behavior=b,
            )
        )
    if role == "follower":
        rows.sort(key=lambda r: (-r.behavior.follows, r.behavior.leads))
    else:
        rows.sort(key=lambda r: (-r.behavior.leads, r.behavior.follows))
    area = ", ".join(x for x in [municipality, st_name] if x) or f"{radius_km:g} km around {latitude},{longitude}"
    return PricingLeaders(area=area, total_stations_with_moves=len(rows), leaders=rows[:limit])


def rank_municipalities(snap: Snapshot, state: str | None, fuel: str, order: str, min_stations: int, limit: int) -> MunicipalityRanking:
    st_name = _state_filter(snap, state)
    latest = snap.latest
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for s in snap.stations.values():
        if not s.municipality or not s.state or (st_name and s.state != st_name):
            continue
        p = s.price(fuel, latest) if latest else None
        if p is not None:
            groups[(s.municipality, s.state)].append(p)
    ranks = [
        MunicipalityRank(municipality=m, state=e, stations=len(v), average=round(sum(v) / len(v), 2), minimum=min(v), maximum=max(v))
        for (m, e), v in groups.items()
        if len(v) >= min_stations
    ]
    ranks.sort(key=lambda r: r.average, reverse=(order == "most_expensive"))
    return MunicipalityRanking(fuel=fuel, snapshot_at=snapshot_at(latest), state=st_name, municipalities=ranks[:limit])  # type: ignore[arg-type]
