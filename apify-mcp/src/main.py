"""Apify Actor entry point.

* Standby (MCP) mode: serves a FastMCP Streamable-HTTP server at /mcp. Every
  paid tool call is charged with Actor.charge() BEFORE doing the work; if the
  caller's budget is exhausted (event_charge_limit_reached with nothing
  charged) the tool returns an error instead of spending compute.
* Normal run (batch) mode: runs one station search from the input and pushes
  one dataset item per station with
  Actor.push_data(item, charged_event_name="station-result"), stopping as soon
  as charge_result.event_charge_limit_reached is True.
"""

from __future__ import annotations

import os
from typing import Annotated, Literal

import uvicorn
from apify import Actor
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

from . import service
from .models import (
    DataStatus,
    Fuel,
    MarketSnapshot,
    MunicipalityRanking,
    PriceMoves,
    PriceTrend,
    PricingLeaders,
    StationList,
    StationReport,
)
from .scraper import DataStore, now_mx, snapshot_at

SERVER_NAME = "mexico-gas-prices-mcp"
EVENT_LOOKUP = "price-lookup"
EVENT_INSIGHT = "market-insight"
EVENT_ROW = "station-result"
PRICING = {
    EVENT_LOOKUP: "USD 0.01 per call: find_cheapest_fuel_near, search_gas_stations, get_market_snapshot, get_price_changes",
    EVENT_INSIGHT: "USD 0.03 per call: get_station_report, get_price_trend, get_pricing_leaders, rank_municipalities",
    "get_data_status": "free",
}
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)

store = DataStore()


async def charge(event: str) -> None:
    """Charge one PPE event for the current MCP request, or refuse if the budget is spent."""
    headers = get_http_headers(include={"x-actor-request-id"})
    request_id = headers.get("x-actor-request-id")
    result = await Actor.charge(event_name=event, request_id=request_id) if request_id else await Actor.charge(event_name=event)
    if result.event_charge_limit_reached and result.charged_count == 0:
        raise ToolError(
            "Your maximum charge for this Actor has been reached. Raise the spending limit in Apify to keep querying."
        )


def _guard(fn):
    async def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except service.QueryError as exc:
            raise ToolError(str(exc)) from exc

    return run


FuelArg = Annotated[Fuel, Field(description="regular (Magna), premium or diesel.")]
Limit = Annotated[int, Field(ge=1, le=100, description="Max rows returned.")]


def get_server() -> FastMCP:
    mcp = FastMCP(
        SERVER_NAME,
        version="1.0.0",
        instructions=(
            "Official daily gasoline (regular/Magna, premium) and diesel prices for ~13,800 gas stations in Mexico, "
            "from the Comisión Nacional de Energía (CNE, ex-CRE) public feed, cleaned and enriched by the LB GAS 23 "
            "dashboard ETL (INEGI DENUE names, 5 km competitive bands, price-move log since 2026-10-01, history since "
            "2026-08-19). Prices are MXN per liter; timestamps are ISO 8601 in UTC-6. Start with "
            "find_cheapest_fuel_near or search_gas_stations; use get_station_report for a full station profile."
        ),
    )

    @mcp.custom_route("/", methods=["GET"])
    async def root(request: Request):
        if "x-apify-container-server-readiness-probe" in request.headers:
            return PlainTextResponse("ok")
        return JSONResponse({"server": SERVER_NAME, "mcp_endpoint": "/mcp", "pricing": PRICING})

    @mcp.tool(annotations=READ_ONLY)
    async def find_cheapest_fuel_near(
        latitude: Annotated[float, Field(description="WGS84 latitude in Mexico, e.g. 20.6736 (Guadalajara).")],
        longitude: Annotated[float, Field(description="WGS84 longitude in Mexico, e.g. -103.3440.")],
        radius_km: Annotated[float, Field(gt=0, le=50, description="Search radius in km.")] = 5.0,
        fuel: FuelArg = "regular",
        limit: Limit = 10,
    ) -> StationList:
        """Cheapest gas stations around a point in Mexico, sorted by today's CNE price (MXN/liter), with distance,
        address, INEGI DENUE storefront name and 7-day price change. Use for 'where is the cheapest gasolina/diésel
        near me', fleet refuelling and route planning."""
        await charge(EVENT_LOOKUP)
        snap = await store.get()
        return await _guard(service.find_cheapest_near)(snap, latitude, longitude, radius_km, fuel, limit)

    @mcp.tool(annotations=READ_ONLY)
    async def search_gas_stations(
        query: Annotated[str | None, Field(description="Station name, brand, storefront name, address words or CNE permit (PL/1234/EXP/ES/2015).")] = None,
        state: Annotated[str | None, Field(description="Mexican state, e.g. Jalisco, CDMX, Nuevo León.")] = None,
        municipality: Annotated[str | None, Field(description="Municipality, e.g. Zapopan. Combine with state for homonyms (Juárez).")] = None,
        postal_code: Annotated[str | None, Field(description="5-digit Mexican postal code (código postal), from INEGI DENUE.")] = None,
        fuel: FuelArg = "regular",
        sort: Annotated[Literal["price_asc", "price_desc", "name"], Field(description="Sort order.")] = "price_asc",
        limit: Limit = 20,
    ) -> StationList:
        """Search Mexican gas stations (gasolineras) by name, brand, CNE permit, state, municipality or postal code
        and get their latest CNE prices for regular, premium and diesel, plus min/avg/max of the matches."""
        await charge(EVENT_LOOKUP)
        snap = await store.get()
        return await _guard(service.search_stations)(snap, query, state, municipality, postal_code, fuel, sort, limit)

    @mcp.tool(annotations=READ_ONLY)
    async def get_station_report(
        permit: Annotated[str, Field(description="CNE/CRE permit of the station, e.g. PL/1000/EXP/ES/2015.")],
    ) -> StationReport:
        """Full competitive profile of one Mexican gas station: latest prices, last 7 daily CNE cuts, percentile band
        vs. its 5 km market (fair_price / mid_band / upper_quartile / exposure_risk), price leader vs. follower
        behavior, recent price moves and its 10 nearest competitors. Ideal for gas station owners and pricing
        analysts."""
        await charge(EVENT_INSIGHT)
        snap = await store.get()
        return await _guard(service.station_report)(snap, permit)

    @mcp.tool(annotations=READ_ONLY)
    async def get_market_snapshot(
        scope: Annotated[
            Literal["national", "region", "state", "municipality", "brand"],
            Field(description="national, region (Centro, Occidente, Noreste...), state, municipality or brand."),
        ] = "national",
        key: Annotated[str | None, Field(description="Region/state/brand name, or 'Municipality, State'. Optional for national.")] = None,
        fuel: Annotated[Fuel | None, Field(description="Limit to one fuel; default all three.")] = None,
        date: Annotated[str | None, Field(description="YYYY-MM-DD (national/region/brand only, since 2026-08-19). Default latest.")] = None,
    ) -> MarketSnapshot:
        """Average, minimum, maximum and percentiles (p25, median, p75, p90) of gasoline and diesel prices in Mexico
        for the whole country, a region, a state, a municipality or a brand, with the cheapest station."""
        await charge(EVENT_LOOKUP)
        snap = await store.get()
        return await _guard(service.market_snapshot)(snap, scope, key, fuel, date)

    @mcp.tool(annotations=READ_ONLY)
    async def get_price_trend(
        scope: Annotated[Literal["national", "region", "state"], Field(description="Aggregation level.")] = "national",
        key: Annotated[str | None, Field(description="Region or state name (not needed for national).")] = None,
        fuel: FuelArg = "regular",
        days: Annotated[int, Field(ge=1, le=400, description="Look-back window in days (history starts 2026-08-19).")] = 30,
    ) -> PriceTrend:
        """Daily average price series of regular, premium or diesel for Mexico, one of its 8 regions or any of the 32
        states, with change and % change over the window. Use for inflation, fuel cost forecasting and reporting."""
        await charge(EVENT_INSIGHT)
        snap = await store.get()
        return await _guard(service.price_trend)(snap, scope, key, fuel, days)

    @mcp.tool(annotations=READ_ONLY)
    async def get_price_changes(
        date_from: Annotated[str | None, Field(description="YYYY-MM-DD, default = date_to.")] = None,
        date_to: Annotated[str | None, Field(description="YYYY-MM-DD, default = latest daily cut.")] = None,
        state: Annotated[str | None, Field(description="Mexican state filter.")] = None,
        municipality: Annotated[str | None, Field(description="Municipality filter.")] = None,
        fuel: Annotated[Fuel | None, Field(description="Fuel filter; default all.")] = None,
        direction: Annotated[Literal["any", "up", "down"], Field(description="Only increases, decreases, or both.")] = "any",
        min_change: Annotated[float, Field(ge=0, description="Minimum absolute change in MXN.")] = 0.0,
        limit: Limit = 50,
    ) -> PriceMoves:
        """Which Mexican gas stations raised or lowered prices, by how much and when (log since 2026-10-01). Sorted by
        largest absolute change. Use to detect price hikes (gasolinazo), price wars and competitor moves."""
        await charge(EVENT_LOOKUP)
        snap = await store.get()
        return await _guard(service.price_moves)(snap, date_from, date_to, state, municipality, fuel, direction, min_change, limit)

    @mcp.tool(annotations=READ_ONLY)
    async def get_pricing_leaders(
        state: Annotated[str | None, Field(description="Mexican state.")] = None,
        municipality: Annotated[str | None, Field(description="Municipality.")] = None,
        latitude: Annotated[float | None, Field(description="Center latitude (with longitude) instead of state/municipality.")] = None,
        longitude: Annotated[float | None, Field(description="Center longitude.")] = None,
        radius_km: Annotated[float, Field(gt=0, le=50, description="Radius when using coordinates.")] = 10.0,
        role: Annotated[Literal["any", "leader", "follower", "mixed"], Field(description="Filter by pricing role.")] = "any",
        limit: Limit = 20,
    ) -> PricingLeaders:
        """Who sets fuel prices in a Mexican market: stations that move first (leaders) vs. those that react to
        neighbors within 5 km (followers), from the daily CNE move log. Competitive intelligence for gas station
        groups."""
        await charge(EVENT_INSIGHT)
        snap = await store.get()
        return await _guard(service.pricing_leaders)(snap, state, municipality, latitude, longitude, radius_km, role, limit)

    @mcp.tool(annotations=READ_ONLY)
    async def rank_municipalities(
        state: Annotated[str | None, Field(description="Mexican state; omit for all of Mexico.")] = None,
        fuel: FuelArg = "regular",
        order: Annotated[Literal["cheapest", "most_expensive"], Field(description="Ranking direction.")] = "cheapest",
        min_stations: Annotated[int, Field(ge=1, le=100, description="Ignore municipalities with fewer priced stations.")] = 3,
        limit: Limit = 20,
    ) -> MunicipalityRanking:
        """Rank Mexican municipalities (cities) by average gasoline or diesel price today, cheapest or most expensive
        first, nationally or within one state."""
        await charge(EVENT_INSIGHT)
        snap = await store.get()
        return await _guard(service.rank_municipalities)(snap, state, fuel, order, min_stations, limit)

    @mcp.tool(annotations=READ_ONLY)
    async def get_data_status() -> DataStatus:
        """Free. Data freshness and coverage: latest CNE cut, cuts in memory, station counts, history range and the
        price of each tool."""
        snap = await store.get()
        hist = sorted({r["Fecha"] for r in snap.history})
        mv = [r["Fecha"] for r in snap.moves]
        return DataStatus(
            source="CNE public price feed via LB GAS 23 dashboard ETL (" + store.base_url + ")",
            latest_cut=snapshot_at(snap.latest) or None,
            cuts_in_memory=snap.dates,
            stations_in_catalog=len(snap.stations),
            stations_priced_latest=sum(1 for s in snap.stations.values() if snap.latest in s.prices),
            history_first_date=hist[0] if hist else None,
            history_last_date=hist[-1] if hist else None,
            moves_first_date=min(mv) if mv else None,
            moves_last_date=max(mv) if mv else None,
            loaded_at=snap.loaded_at,
            pricing=PRICING,
        )

    return mcp


async def run_batch() -> None:
    """Non-standby run: one search from input -> dataset rows, charged per row."""
    inp = await Actor.get_input() or {}
    fuel = inp.get("fuel", "regular")
    limit = int(inp.get("maxItems", 100))
    snap = await store.get()
    if inp.get("latitude") is not None and inp.get("longitude") is not None:
        result = service.find_cheapest_near(
            snap, float(inp["latitude"]), float(inp["longitude"]), float(inp.get("radiusKm", 5)), fuel, limit
        )
    else:
        result = service.search_stations(
            snap,
            inp.get("query"),
            inp.get("state") or "Jalisco",
            inp.get("municipality"),
            inp.get("postalCode"),
            fuel,
            "price_asc",
            limit,
        )
    pushed = 0
    for st in result.stations:
        charge_result = await Actor.push_data(st.model_dump(), charged_event_name=EVENT_ROW)
        pushed += 1
        if charge_result and charge_result.event_charge_limit_reached:
            Actor.log.info("Charge limit reached after %d stations; stopping cleanly.", pushed)
            break
    Actor.log.info("Pushed %d of %d matching stations (cut %s).", pushed, result.total_matches, result.snapshot_at)


async def main() -> None:
    async with Actor:
        if Actor.configuration.meta_origin != "STANDBY" and os.environ.get("LBGAS23_FORCE_MCP") != "1":
            await run_batch()
            return
        await store.get()  # warm the cache before the first tool call
        port = int(os.environ.get("APIFY_CONTAINER_PORT") or Actor.configuration.web_server_port or 3000)
        # Stateless: the platform may route each request to any Standby run.
        app = get_server().http_app(transport="streamable-http", stateless_http=True)
        Actor.log.info("MCP server listening on :%d/mcp (started %s)", port, now_mx())
        await uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=port, log_level="info")).serve()  # noqa: S104
