"""Data layer: downloads and indexes the LB GAS 23 dashboard's published CSVs.

The LB GAS 23 dashboard (github.com/luismib7-eng/LB-GAS-23-Dashboard) runs a
GitHub Actions ETL once a day: it
downloads the official CNE price XML (publicacionexterna.azurewebsites.net),
joins it to the CNE station catalog by place_id, discards out-of-range prices,
and commits clean CSVs. This module reads those CSVs over plain HTTP (no
browser), keeps them in memory, and revalidates them with ETags.

Files used (all verified against the live repository, Dec 2026):
  fallback.csv            last 7 daily cuts, one row per station per day
  catalogo_estaciones.csv permit -> name, brand, address, municipality, state, region, lat, lon
  denue.csv               permit -> INEGI DENUE storefront name, address, postal code, staff bracket
  historico.csv           daily average per national / region / state and fuel since 2026-08-19
  reporte_mercado.csv     daily min/avg/max/percentiles per national / region / brand
  movimientos.csv         every station price change since 2026-10-01
  conducta.csv            per-station leader / follower behavior inside a 5 km radius
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import math
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://raw.githubusercontent.com/luismib7-eng/LB-GAS-23-Dashboard/main/"
MX_TZ = timezone(timedelta(hours=-6))  # Mexico Central Time, no DST since Oct 2022
CUT_LOCAL_TIME = "07:00:00"  # fallback only: scheduled ETL time (13:00 UTC)
_CUT_MSG = re.compile(r"Precios (\d{4}-\d{2}-\d{2})")
FUELS = ("regular", "premium", "diesel")
FUEL_COL = {"regular": "Regular", "premium": "Premium", "diesel": "Diesel"}
PRICE_MIN, PRICE_MAX = 15.0, 45.0  # same cleaning rule as the dashboard ETL

FILES = (
    "fallback.csv",
    "catalogo_estaciones.csv",
    "denue.csv",
    "historico.csv",
    "reporte_mercado.csv",
    "movimientos.csv",
    "conducta.csv",
)


# ---------------------------------------------------------------- helpers
def norm(text: str | None) -> str:
    """Lowercase, accent-free, single-spaced. 'Michoacán ' -> 'michoacan'."""
    s = unicodedata.normalize("NFKD", text or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.lower().split())


def permit_key(permit: str | None) -> str:
    """Canonical permit: uppercase, no spaces, no 'CNE/' prefix (same rule as the ETL)."""
    k = "".join(str(permit or "").split()).upper()
    return k[4:] if k.startswith("CNE/") else k


def to_price(value: str | None) -> float | None:
    try:
        p = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return p if PRICE_MIN <= p <= PRICE_MAX else None


def to_float(value: str | None) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def to_int(value: str | None) -> int | None:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def blank(value: str | None) -> str | None:
    v = (value or "").strip()
    return None if not v or v == "No especificado" else v


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def snapshot_at(date: str | None, cut_times: dict[str, str] | None = None) -> str:
    """Publication time of a daily cut, ISO 8601 in UTC-6.

    Uses the real time the ETL committed that cut ('Precios YYYY-MM-DD' commit)
    when known. Otherwise '<date>T07:00:00-06:00', never later than now.
    Note: the cut label is the UTC date of the ETL run, so a cut published at
    20:23 local on Dec 13 is labelled 2026-12-14.
    """
    if not date:
        return ""
    if cut_times and date in cut_times:
        return cut_times[date]
    guess = f"{date}T{CUT_LOCAL_TIME}-06:00"
    return min(guess, now_mx()) if guess[:10] >= now_mx()[:10] else guess


def utc_to_mx(iso_utc: str) -> str:
    dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
    return dt.astimezone(MX_TZ).replace(microsecond=0).isoformat()


def now_mx() -> str:
    return datetime.now(MX_TZ).replace(microsecond=0).isoformat()


def quantile(sorted_values: list[float], q: float) -> float:
    """Linear interpolation, identical to the dashboard's percentil()/quantile()."""
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def read_csv(text: str) -> list[dict[str, str]]:
    if text.startswith("﻿"):
        text = text[1:]
    return list(csv.DictReader(io.StringIO(text)))


# ---------------------------------------------------------------- records
@dataclass(slots=True)
class Station:
    key: str
    permit: str
    name: str
    brand: str | None = None
    address: str | None = None
    municipality: str | None = None
    state: str | None = None
    region: str | None = None
    lat: float | None = None
    lon: float | None = None
    commercial_name: str | None = None
    postal_code: str | None = None
    staff_size: str | None = None
    # date -> (regular, premium, diesel)
    prices: dict[str, tuple[float | None, float | None, float | None]] = field(default_factory=dict)

    def price(self, fuel: str, date: str) -> float | None:
        row = self.prices.get(date)
        return row[FUELS.index(fuel)] if row else None


@dataclass(slots=True)
class Snapshot:
    """Fully indexed in-memory copy of the dashboard data."""

    stations: dict[str, Station]
    dates: list[str]  # ascending, cuts present in fallback.csv
    history: list[dict[str, str]]
    market: list[dict[str, str]]
    moves: list[dict[str, str]]
    behavior: dict[str, dict[str, str]]
    loaded_at: str
    cut_times: dict[str, str] = field(default_factory=dict)  # cut date -> publication time (UTC-6)

    @property
    def latest(self) -> str | None:
        return self.dates[-1] if self.dates else None

    def cut_time(self, date: str | None) -> str:
        return snapshot_at(date, self.cut_times)


def build_snapshot(texts: dict[str, str], cut_times: dict[str, str] | None = None) -> Snapshot:
    stations: dict[str, Station] = {}

    for r in read_csv(texts["catalogo_estaciones.csv"]):
        k = permit_key(r.get("Permiso CRE"))
        if not k:
            continue
        lat, lon = to_float(r.get("Lat")), to_float(r.get("Lon"))
        if lat is not None and lon is not None and (lat == 0 or lon == 0):
            lat = lon = None  # the CNE catalog publishes 0,0 for unknown locations
        stations[k] = Station(
            key=k,
            permit=(r.get("Permiso CRE") or "").strip(),
            name=(r.get("Estacion") or "").strip() or k,
            brand=blank(r.get("Marca")),
            address=blank(r.get("Direccion")),
            municipality=blank(r.get("Municipio")),
            state=blank(r.get("Estado")),
            region=blank(r.get("Region")),
            lat=lat,
            lon=lon,
        )

    dates: set[str] = set()
    for r in read_csv(texts["fallback.csv"]):
        k = permit_key(r.get("Permiso CRE"))
        d = (r.get("Fecha") or "").strip()
        if not k or not d:
            continue
        st = stations.get(k)
        if st is None:  # priced but missing from the catalog: still counts, like the dashboard
            st = stations[k] = Station(
                key=k,
                permit=(r.get("Permiso CRE") or "").strip(),
                name=(r.get("Estacion") or "").strip() or k,
                municipality=blank(r.get("Municipio")),
                state=blank(r.get("Estado")),
                region=blank(r.get("Region")),
                brand=blank(r.get("Marca")),
                address=blank(r.get("Direccion")),
            )
        trio = (to_price(r.get("Regular")), to_price(r.get("Premium")), to_price(r.get("Diesel")))
        if trio == (None, None, None):
            continue
        prev = st.prices.get(d)
        if prev:  # duplicate permit in a cut: keep first, only fill missing fuels (ETL rule)
            trio = tuple(a if a is not None else b for a, b in zip(prev, trio))  # type: ignore[assignment]
        st.prices[d] = trio  # type: ignore[assignment]
        dates.add(d)

    for r in read_csv(texts["denue.csv"]):
        st = stations.get(permit_key(r.get("Permiso CRE")))
        if st is None:
            continue
        st.commercial_name = blank(r.get("Nombre comercial"))
        st.postal_code = blank(r.get("CP"))
        st.staff_size = blank(r.get("Personal"))
        if not st.address:
            st.address = blank(r.get("Direccion"))

    behavior = {permit_key(r.get("Permiso CRE")): r for r in read_csv(texts["conducta.csv"])}

    return Snapshot(
        stations=stations,
        dates=sorted(dates),
        history=read_csv(texts["historico.csv"]),
        market=read_csv(texts["reporte_mercado.csv"]),
        moves=read_csv(texts["movimientos.csv"]),
        behavior=behavior,
        loaded_at=now_mx(),
        cut_times=dict(cut_times or {}),
    )


# ---------------------------------------------------------------- loader
class DataStore:
    """Async, cached loader. One instance per process; safe for concurrent tool calls."""

    def __init__(
        self,
        base_url: str | None = None,
        ttl_seconds: int | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("LBGAS23_DATA_URL") or DEFAULT_BASE_URL).rstrip("/") + "/"
        self.ttl = ttl_seconds if ttl_seconds is not None else int(os.environ.get("LBGAS23_CACHE_TTL", "1800"))
        self._client = client
        self._lock = asyncio.Lock()
        self._snapshot: Snapshot | None = None
        self._checked_at = 0.0
        self._etags: dict[str, str] = {}
        self._texts: dict[str, str] = {}
        self._cut_times: dict[str, str] = {}
        self._commits_etag: str | None = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, connect=15.0),
                headers={"User-Agent": "lbgas23-mcp/1.0 (+https://apify.com)"},
                follow_redirects=True,
            )
        return self._client

    async def _fetch(self, name: str, attempts: int = 4) -> bool:
        """Download one file with ETag revalidation and exponential backoff. True if it changed."""
        client = await self._http()
        headers = {"If-None-Match": self._etags[name]} if name in self._etags and name in self._texts else {}
        delay = 1.0
        for attempt in range(1, attempts + 1):
            try:
                resp = await client.get(self.base_url + name, headers=headers)
                if resp.status_code == 304:
                    return False
                if resp.status_code == 200:
                    self._texts[name] = resp.content.decode("utf-8-sig")
                    if etag := resp.headers.get("etag"):
                        self._etags[name] = etag
                    return True
                if resp.status_code < 500 and resp.status_code != 429:
                    raise RuntimeError(f"{name}: HTTP {resp.status_code}")
                log.warning("%s: HTTP %s (attempt %d)", name, resp.status_code, attempt)
            except httpx.HTTPError as exc:
                log.warning("%s: %s (attempt %d)", name, exc, attempt)
            if attempt < attempts:
                await asyncio.sleep(delay)
                delay *= 2
        raise RuntimeError(f"Could not download {name} after {attempts} attempts")

    def _commits_url(self) -> str | None:
        """GitHub API URL listing the ETL commits of fallback.csv, when the source is raw.githubusercontent.com."""
        m = re.match(r"https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.*)$", self.base_url)
        if not m:
            return None
        owner, repo, ref, prefix = m.groups()
        return (
            f"https://api.github.com/repos/{owner}/{repo}/commits"
            f"?path={prefix}fallback.csv&sha={ref}&per_page=20"
        )

    async def _fetch_cut_times(self) -> bool:
        """Best effort: map each cut date to the real commit time. Never raises. True if it changed."""
        url = self._commits_url()
        if not url:
            return False
        try:
            client = await self._http()
            headers = {"Accept": "application/vnd.github+json"}
            if self._commits_etag:
                headers["If-None-Match"] = self._commits_etag
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                return False
            times: dict[str, str] = {}
            for c in resp.json():
                commit = c.get("commit") or {}
                m = _CUT_MSG.search(commit.get("message") or "")
                when = (commit.get("committer") or {}).get("date")
                if m and when and m.group(1) not in times:  # newest first: keep the latest publication
                    times[m.group(1)] = utc_to_mx(when)
            self._commits_etag = resp.headers.get("etag")
            changed = times != self._cut_times
            self._cut_times = times
            return changed
        except Exception as exc:  # noqa: BLE001 - optional enrichment
            log.warning("Could not read cut publication times: %s", exc)
            return False

    async def get(self) -> Snapshot:
        if self._snapshot is not None and time.monotonic() - self._checked_at < self.ttl:
            return self._snapshot
        async with self._lock:
            if self._snapshot is not None and time.monotonic() - self._checked_at < self.ttl:
                return self._snapshot
            try:
                changed = await asyncio.gather(*(self._fetch(n) for n in FILES), self._fetch_cut_times())
            except Exception:
                if self._snapshot is not None:  # serve the last good copy rather than fail
                    log.exception("Refresh failed; serving cached data")
                    self._checked_at = time.monotonic()
                    return self._snapshot
                raise
            if self._snapshot is None or any(changed):
                self._snapshot = await asyncio.to_thread(build_snapshot, dict(self._texts), dict(self._cut_times))
                log.info(
                    "Loaded %d stations, cuts %s", len(self._snapshot.stations), ", ".join(self._snapshot.dates)
                )
            self._checked_at = time.monotonic()
            return self._snapshot

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()


# ---------------------------------------------------------------- matching
_STATE_ALIASES = {
    "cdmx": "ciudad de mexico",
    "df": "ciudad de mexico",
    "distrito federal": "ciudad de mexico",
    "edomex": "mexico",
    "estado de mexico": "mexico",
    "edo mex": "mexico",
    "nl": "nuevo leon",
    "bc": "baja california",
    "bcs": "baja california sur",
    "qroo": "quintana roo",
    "slp": "san luis potosi",
    "michoacan de ocampo": "michoacan",
    "veracruz de ignacio de la llave": "veracruz",
    "coahuila de zaragoza": "coahuila",
}


def match_state(query: str | None) -> str | None:
    q = norm(query)
    return _STATE_ALIASES.get(q, q) or None


_WORD = re.compile(r"[a-z0-9]+")


def text_matches(query: str, *fields: str | None) -> bool:
    """All query words appear in the concatenated fields (accent/case-insensitive)."""
    hay = norm(" ".join(f for f in fields if f))
    return all(w in hay for w in _WORD.findall(norm(query)))
