"""Pydantic v2 output models. Flat, typed, token-lean JSON for AI agents.

Prices are MXN per liter as reported by each permit holder to Mexico's
Comisión Nacional de Energía (CNE, formerly CRE). Timestamps are ISO 8601 in
Mexico Central Time (UTC-6, no DST since 2022).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Fuel = Literal["regular", "premium", "diesel"]
Badge = Literal["fair_price", "mid_band", "upper_quartile", "exposure_risk"]


class _Flat(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StationPrice(_Flat):
    """One gas station with its latest CNE prices."""

    permit: str = Field(description="CNE/CRE fuel retail permit, e.g. PL/1234/EXP/ES/2015 (unique station id).")
    name: str = Field(description="Legal name of the permit holder (razón social).")
    commercial_name: str | None = Field(None, description="Storefront name from INEGI DENUE when matched.")
    brand: str | None = None
    address: str | None = None
    postal_code: str | None = None
    municipality: str | None = None
    state: str | None = None
    region: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    distance_km: float | None = Field(None, description="Distance from the query point (Haversine).")
    regular: float | None = Field(None, description="Regular / Magna gasoline, MXN per liter.")
    premium: float | None = Field(None, description="Premium gasoline, MXN per liter.")
    diesel: float | None = Field(None, description="Diesel, MXN per liter.")
    change_7d: float | None = Field(
        None, description="Change of the requested fuel vs. the oldest cut in the last 7 days, MXN."
    )
    snapshot_at: str = Field(description="CNE daily cut timestamp, ISO 8601 UTC-6.")


class StationList(_Flat):
    fuel: Fuel
    snapshot_at: str
    total_matches: int = Field(description="Stations matching the filters before applying the limit.")
    cheapest: float | None = None
    average: float | None = None
    most_expensive: float | None = None
    stations: list[StationPrice]


class LocalBand(_Flat):
    fuel: Fuel
    price: float
    scope: Literal["radius", "municipality", "state", "national"] = Field(
        description="Universe used: 5 km radius first; widened when it has fewer than 8 priced stations."
    )
    scope_label: str
    stations_compared: int
    p25: float
    median: float
    p75: float
    p90: float
    percentile_rank: float = Field(description="Share of compared stations priced at or below this one (0-100).")
    badge: Badge = Field(
        description="fair_price <= p25; mid_band p25-p75; upper_quartile >= p75; exposure_risk >= p90 "
        "(top 10% most expensive, the band public price comparisons usually call out)."
    )


class DailyPrice(_Flat):
    date: str
    regular: float | None = None
    premium: float | None = None
    diesel: float | None = None


class PricingBehavior(_Flat):
    price_moves: int = Field(description="Price changes logged since 2026-10-01.")
    last_move_date: str | None = None
    days_without_moving: int | None = None
    neighbors_within_5km: int
    days_evaluated: int
    leads: int = Field(description="Days it moved with no neighbor moving in the 2 previous days (price leader).")
    follows: int = Field(description="Days it moved after at least one neighbor had already moved.")
    leader_ratio: float | None = Field(None, description="leads / days_evaluated (0-1).")
    role: Literal["leader", "follower", "mixed", "static"]


class Competitor(_Flat):
    permit: str
    name: str
    distance_km: float
    price: float | None


class StationReport(_Flat):
    station: StationPrice
    staff_size: str | None = Field(None, description="INEGI DENUE employee bracket, e.g. '11 a 30 personas'.")
    last_7_cuts: list[DailyPrice]
    local_bands: list[LocalBand]
    behavior: PricingBehavior | None = None
    recent_moves: list[PriceMove]
    nearest_competitors: list[Competitor] = Field(description="Closest stations with the station's main fuel price.")


class MarketStat(_Flat):
    date: str
    fuel: Fuel
    scope: str
    key: str
    stations: int
    average: float
    minimum: float
    maximum: float
    spread_vs_min: float | None = None
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    p90: float | None = None
    cheapest_station: str | None = Field(None, description="Name of the station holding the minimum price.")
    cheapest_permit: str | None = None


class MarketSnapshot(_Flat):
    snapshot_at: str
    stats: list[MarketStat]


class TrendPoint(_Flat):
    date: str
    average: float
    stations: int


class PriceTrend(_Flat):
    scope: str
    key: str
    fuel: Fuel
    first_date: str | None
    last_date: str | None
    first_average: float | None
    last_average: float | None
    change: float | None
    change_pct: float | None
    min_average: float | None
    max_average: float | None
    points: list[TrendPoint]


class PriceMove(_Flat):
    date: str
    permit: str
    name: str
    state: str | None = None
    municipality: str | None = None
    fuel: Fuel
    previous: float
    new: float
    change: float


class PriceMoves(_Flat):
    date_from: str
    date_to: str
    total_matches: int
    increases: int
    decreases: int
    average_change: float | None
    moves: list[PriceMove]


class LeaderRow(_Flat):
    permit: str
    name: str
    municipality: str | None
    state: str | None
    regular: float | None
    behavior: PricingBehavior


class PricingLeaders(_Flat):
    area: str
    total_stations_with_moves: int
    leaders: list[LeaderRow]


class MunicipalityRank(_Flat):
    municipality: str
    state: str
    stations: int
    average: float
    minimum: float
    maximum: float


class MunicipalityRanking(_Flat):
    fuel: Fuel
    snapshot_at: str
    state: str | None
    municipalities: list[MunicipalityRank]


class DataStatus(_Flat):
    source: str
    latest_cut: str | None
    cuts_in_memory: list[str]
    stations_in_catalog: int
    stations_priced_latest: int
    history_first_date: str | None
    history_last_date: str | None
    moves_first_date: str | None
    moves_last_date: str | None
    loaded_at: str
    pricing: dict[str, str]


StationReport.model_rebuild()
