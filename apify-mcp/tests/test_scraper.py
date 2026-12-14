"""Tests for the Mexico gas prices MCP Actor.

Offline tests use real excerpts of the dashboard CSVs (tests/fixtures). Tests
marked `live` download the real files from raw.githubusercontent.com.
Run all:      pytest
Offline only: pytest -m "not live"
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastmcp import Client

from src import main as actor_main
from src import service
from src.scraper import FILES, DataStore, build_snapshot, match_state, norm, permit_key, snapshot_at, to_price

FIX = Path(__file__).parent / "fixtures"
ISO_MX = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}-06:00$")
GDL = (20.6736, -103.3440)
MILLENIUM = "PL/8931/EXP/ES/2015"  # real station, Av. Hidalgo 705, Guadalajara: regular 22.99 on 2026-12-13


@pytest.fixture(scope="module")
def texts() -> dict[str, str]:
    return {n: (FIX / n).read_text(encoding="utf-8") for n in FILES}


@pytest.fixture(scope="module")
def snap(texts):
    return build_snapshot(texts)


# ---------------------------------------------------------------- helpers
def test_permit_key_and_norm():
    assert permit_key(" cne/pl/14/exp/es/2025 ") == "PL/14/EXP/ES/2025"
    assert norm("  Michoacán  de Ocampo") == "michoacan de ocampo"
    assert match_state("CDMX") == "ciudad de mexico"
    assert to_price("0.01") is None and to_price("22.99") == 22.99
    assert snapshot_at("2026-12-13") == "2026-12-13T07:00:00-06:00"


# ---------------------------------------------------------------- snapshot
def test_snapshot_dates_and_join(snap):
    assert snap.dates == ["2026-12-11", "2026-12-12", "2026-12-13"]
    st = snap.stations[MILLENIUM]
    assert st.price("regular", "2026-12-13") == 22.99
    assert st.municipality == "Guadalajara" and st.state == "Jalisco"
    assert st.commercial_name == "62 HD JALISCO" and st.postal_code == "44100"  # INEGI DENUE join


# ---------------------------------------------------------------- tools (offline)
def test_find_cheapest_near(snap):
    r = service.find_cheapest_near(snap, *GDL, 5, "regular", 5)
    assert r.total_matches > 50
    assert r.stations[0].permit == MILLENIUM and r.stations[0].regular == 22.99
    prices = [s.regular for s in r.stations]
    assert prices == sorted(prices)
    assert all(s.distance_km <= 5 for s in r.stations)
    assert ISO_MX.match(r.snapshot_at)


def test_find_cheapest_rejects_outside_mexico(snap):
    with pytest.raises(service.QueryError):
        service.find_cheapest_near(snap, 40.7, -74.0, 5, "regular", 5)


def test_search_by_storefront_name(snap):
    r = service.search_stations(snap, "oxxo gas", None, "Guadalajara", None, "regular", "price_asc", 50)
    assert r.total_matches >= 1
    assert all("OXXO" in (s.commercial_name or "") for s in r.stations)


def test_search_by_permit_and_not_found(snap):
    r = service.search_stations(snap, "pl/8931/exp/es/2015", None, None, None, "regular", "price_asc", 5)
    assert [s.permit for s in r.stations] == [MILLENIUM]
    empty = service.search_stations(snap, "ESTACION QUE NO EXISTE XYZ", "Jalisco", None, None, "regular", "price_asc", 5)
    assert empty.total_matches == 0 and empty.stations == []


def test_unknown_state_is_explained(snap):
    with pytest.raises(service.QueryError, match="Unknown Mexican state"):
        service.search_stations(snap, None, "Texas", None, None, "regular", "price_asc", 5)


def test_station_report(snap):
    r = service.station_report(snap, MILLENIUM)
    assert r.station.regular == 22.99
    assert [d.date for d in r.last_7_cuts] == snap.dates
    band = next(b for b in r.local_bands if b.fuel == "regular")
    assert band.scope == "radius" and band.badge == "fair_price" and band.stations_compared >= 8
    assert len(r.nearest_competitors) == 10
    assert r.nearest_competitors[0].distance_km <= r.nearest_competitors[-1].distance_km


def test_station_report_not_found(snap):
    with pytest.raises(service.QueryError, match="No station with permit"):
        service.station_report(snap, "PL/0/EXP/ES/1900")


def test_municipality_homonyms(snap):
    with pytest.raises(service.QueryError, match="several states"):
        service.market_snapshot(snap, "municipality", "Juárez", "regular", None)
    r = service.market_snapshot(snap, "municipality", "Juárez, Chihuahua", "regular", None)
    assert r.stats[0].stations == 185 and r.stats[0].key == "Juárez, Chihuahua"


def test_national_market_report(snap):
    r = service.market_snapshot(snap, "national", None, None, None)
    assert {s.fuel for s in r.stats} == {"regular", "premium", "diesel"}
    assert all(s.date == "2026-12-13" and s.stations > 10000 for s in r.stats)
    r2 = service.market_snapshot(snap, "region", "occidente", "diesel", "2026-12-12")
    assert len(r2.stats) == 1 and r2.stats[0].key == "Occidente"


def test_price_trend(snap):
    r = service.price_trend(snap, "state", "jalisco", "regular", 30)
    assert r.key == "Jalisco" and r.last_date == "2026-12-13"
    assert r.points[0].date >= "2026-11-13"
    assert r.change == pytest.approx(r.last_average - r.first_average, abs=1e-3)


def test_price_moves(snap):
    r = service.price_moves(snap, "2026-12-01", "2026-12-13", "Jalisco", None, None, "up", 0.0, 100)
    assert r.increases == r.total_matches and all(m.change > 0 for m in r.moves)
    changes = [abs(m.change) for m in r.moves]
    assert changes == sorted(changes, reverse=True)


def test_pricing_leaders(snap):
    r = service.pricing_leaders(snap, "Chihuahua", "Juárez", None, None, 10, "leader", 10)
    assert r.leaders and all(x.behavior.role == "leader" for x in r.leaders)
    with pytest.raises(service.QueryError):
        service.pricing_leaders(snap, None, None, None, None, 10, "any", 10)


def test_rank_municipalities(snap):
    r = service.rank_municipalities(snap, "Chihuahua", "regular", "cheapest", 3, 5)
    assert r.municipalities[0].municipality == "Juárez"


# ---------------------------------------------------------------- loader
async def test_datastore_etag_and_retry(texts):
    calls: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        calls[name] = calls.get(name, 0) + 1
        if name == "fallback.csv" and calls[name] == 1:
            return httpx.Response(503)  # first attempt fails -> backoff retry
        if request.headers.get("if-none-match") == f'"{name}"':
            return httpx.Response(304)
        return httpx.Response(200, text=texts[name], headers={"etag": f'"{name}"'})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ds = DataStore(base_url="https://example.test/data", ttl_seconds=0, client=client)
    first = await ds.get()
    second = await ds.get()  # all 304 -> same object, no re-parse
    assert first is second and calls["fallback.csv"] == 3
    await client.aclose()


async def test_cut_times_from_commits(texts):
    commits = [
        {"commit": {"message": "Precios 2026-12-14", "committer": {"date": "2026-12-14T02:23:32Z"}}},
        {"commit": {"message": "Precios 2026-12-13", "committer": {"date": "2026-12-13T05:01:55Z"}}},
        {"commit": {"message": "Merge pull request #1", "committer": {"date": "2026-12-12T01:00:00Z"}}},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            assert request.url.params["path"] == "fallback.csv" and request.url.params["sha"] == "main"
            return httpx.Response(200, json=commits)
        return httpx.Response(200, text=texts[request.url.path.rsplit("/", 1)[-1]])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ds = DataStore(base_url="https://raw.githubusercontent.com/o/r/main/", ttl_seconds=0, client=client)
    s = await ds.get()
    assert s.cut_time("2026-12-13") == "2026-12-12T23:01:55-06:00"  # real publication time, UTC-6
    assert s.cut_time("2026-12-14") == "2026-12-13T20:23:32-06:00"
    assert ISO_MX.match(s.cut_time("2026-12-11"))  # unknown -> fallback, still ISO UTC-6
    r = service.find_cheapest_near(s, *GDL, 5, "regular", 1)
    assert r.snapshot_at == "2026-12-12T23:01:55-06:00"
    await client.aclose()


# ---------------------------------------------------------------- MCP + PPE
@pytest.fixture
def mcp_env(monkeypatch, snap):
    charges: list[str] = []
    state = {"limit_reached": False}

    async def fake_charge(event_name, **_):
        charges.append(event_name)
        if state["limit_reached"]:
            return SimpleNamespace(event_charge_limit_reached=True, charged_count=0)
        return SimpleNamespace(event_charge_limit_reached=False, charged_count=1)

    async def fake_get():
        return snap

    monkeypatch.setattr(actor_main.Actor, "charge", fake_charge)
    monkeypatch.setattr(actor_main.store, "get", fake_get)
    return charges, state


async def test_mcp_tools_listed_and_charged(mcp_env):
    charges, _ = mcp_env
    async with Client(actor_main.get_server()) as c:
        names = {t.name for t in await c.list_tools()}
        assert {"find_cheapest_fuel_near", "get_station_report", "get_data_status"} <= names
        res = await c.call_tool("find_cheapest_fuel_near", {"latitude": GDL[0], "longitude": GDL[1], "limit": 3})
        assert res.structured_content["stations"][0]["permit"] == MILLENIUM
        await c.call_tool("get_station_report", {"permit": MILLENIUM})
        await c.call_tool("get_data_status", {})
    assert charges == ["price-lookup", "market-insight"]  # status is free


async def test_mcp_refuses_when_budget_exhausted(mcp_env):
    _, state = mcp_env
    state["limit_reached"] = True
    async with Client(actor_main.get_server()) as c:
        res = await c.call_tool("search_gas_stations", {"state": "Jalisco"}, raise_on_error=False)
        assert res.is_error and "maximum charge" in res.content[0].text


async def test_mcp_bad_input_is_tool_error(mcp_env):
    async with Client(actor_main.get_server()) as c:
        res = await c.call_tool("get_station_report", {"permit": "PL/0/EXP/ES/1900"}, raise_on_error=False)
        assert res.is_error and "No station with permit" in res.content[0].text


async def test_batch_mode_stops_at_charge_limit(monkeypatch, snap):
    pushed = []

    async def fake_input():
        return {"latitude": GDL[0], "longitude": GDL[1], "radiusKm": 5, "maxItems": 50}

    async def fake_push(item, charged_event_name=None):
        pushed.append((item["permit"], charged_event_name))
        return SimpleNamespace(event_charge_limit_reached=len(pushed) >= 3)

    async def fake_get():
        return snap

    monkeypatch.setattr(actor_main.Actor, "get_input", fake_input)
    monkeypatch.setattr(actor_main.Actor, "push_data", fake_push)
    monkeypatch.setattr(actor_main.store, "get", fake_get)
    await actor_main.run_batch()
    assert len(pushed) == 3 and pushed[0] == (MILLENIUM, "station-result")


# ---------------------------------------------------------------- live
@pytest.fixture(scope="module")
async def live_snap():
    ds = DataStore(ttl_seconds=0)
    s = await ds.get()
    await ds.aclose()
    return s


@pytest.mark.live
async def test_live_full_dataset(live_snap):
    s = live_snap
    assert len(s.dates) >= 3 and len(s.stations) > 14000
    priced = sum(1 for st in s.stations.values() if s.latest in st.prices)
    assert priced > 12000
    assert ISO_MX.match(snapshot_at(s.latest))


@pytest.mark.live
async def test_live_cheapest_guadalajara_and_report(live_snap):
    r = service.find_cheapest_near(live_snap, *GDL, 5, "regular", 5)
    assert r.total_matches > 50 and 15 <= r.cheapest <= 45
    rep = service.station_report(live_snap, r.stations[0].permit)
    assert rep.local_bands and rep.nearest_competitors


@pytest.mark.live
async def test_live_history_moves_and_not_found(live_snap):
    t = service.price_trend(live_snap, "national", None, "diesel", 60)
    assert len(t.points) > 20
    mv = service.price_moves(live_snap, None, None, None, None, None, "any", 0.0, 10)
    assert mv.total_matches > 0
    with pytest.raises(service.QueryError):
        service.station_report(live_snap, "PL/0/EXP/ES/1900")
