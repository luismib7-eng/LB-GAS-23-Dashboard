# Mexico Gas Prices MCP Server: CNE gasolina and diésel prices by station for AI agents

**Official daily prices for regular (Magna), premium and diesel at about 13,800 gas stations in Mexico**, served as a
Model Context Protocol (MCP) server that Claude, ChatGPT, Cursor, n8n or any MCP-compatible AI agent can call.

The data comes from the public price feed of Mexico's **Comisión Nacional de Energía (CNE, formerly CRE)**. The
[LB GAS 23 dashboard](https://github.com/luismib7-eng/LB-GAS-23-Dashboard) ETL cleans and enriches it once a day
with GitHub Actions:

- CNE station catalog join: legal name, municipality, state, region and coordinates
- **INEGI DENUE** storefront name, address, postal code (código postal) and staff size
- Out-of-range prices removed (the feed publishes 0.01 or 1.00 when a station does not report)
- **Price history since 2026-08-19** for the country, the 8 regions and the 32 states
- **Price-move log since 2026-10-01** that shows who raised or lowered prices, by how much, and when
- **Leader vs. follower pricing behavior** inside a 5 km radius
- 5 km **competitive percentile bands**: `fair_price`, `mid_band`, `upper_quartile` and `exposure_risk`

No scraping happens when you call a tool. The data is already in memory, so answers come back in milliseconds and use
little compute.

## What can an AI agent do with it?

| Ask your agent… | Tool |
|---|---|
| "Where is the cheapest diesel within 10 km of Zapopan?" | `find_cheapest_fuel_near` |
| "List OXXO Gas stations in Monterrey with their prices" | `search_gas_stations` |
| "Give me a competitive report for permit PL/8931/EXP/ES/2015" | `get_station_report` |
| "What is the average Magna price in Jalisco today, and the p90?" | `get_market_snapshot` |
| "How did diesel move in the Noreste region over the last 60 days?" | `get_price_trend` |
| "Which stations in Guanajuato raised premium by more than 50 cents yesterday?" | `get_price_changes` |
| "Who sets prices in Ciudad Juárez? Who just follows?" | `get_pricing_leaders` |
| "Which cities in Michoacán have the cheapest gasoline?" | `rank_municipalities` |
| "How fresh is the data?" | `get_data_status` (free) |

**Who uses it:** fleet and logistics managers, gas station owners and pricing teams, fuel distributors, journalists
covering price hikes (gasolinazo), economists tracking inflation, and travel or route-planning assistants.

## Pricing (pay per event)

You pay only for successful tool calls. There is no subscription, and idle time in Standby costs nothing extra.

| Event | When it is charged | Price (USD) | 1,000 calls |
|---|---|---|---|
| `price-lookup` | `find_cheapest_fuel_near`, `search_gas_stations`, `get_market_snapshot`, `get_price_changes` | $0.01 | $10 |
| `market-insight` | `get_station_report`, `get_price_trend`, `get_pricing_leaders`, `rank_municipalities` | $0.03 | $30 |
| `station-result` | one station exported in a normal (batch) run | $0.002 | $2 |
| `get_data_status` | never | free | free |

Each call is charged before the work is done. When your spending limit is reached, the server answers with a clear
error instead of running the query, so an autonomous agent can never overspend your budget.

## Connect it to your MCP client

The endpoint is Streamable HTTP. Authenticate with your Apify API token as a Bearer token.

```
https://RmCc6uGtDUlsfdHZW.apify.actor/mcp
```

**Claude Desktop / Claude Code / Cursor** (`mcpServers` config):

```json
{
  "mcpServers": {
    "mexico-gas-prices": {
      "type": "http",
      "url": "https://RmCc6uGtDUlsfdHZW.apify.actor/mcp",
      "headers": { "Authorization": "Bearer <YOUR_APIFY_TOKEN>" }
    }
  }
}
```

**Claude Code CLI:**

```bash
claude mcp add --transport http mexico-gas-prices \
  https://RmCc6uGtDUlsfdHZW.apify.actor/mcp \
  --header "Authorization: Bearer $APIFY_TOKEN"
```

**Python (FastMCP client):**

```python
from fastmcp import Client
from fastmcp.client.auth import BearerAuth

async with Client("https://RmCc6uGtDUlsfdHZW.apify.actor/mcp", auth=BearerAuth(APIFY_TOKEN)) as c:
    r = await c.call_tool("find_cheapest_fuel_near", {"latitude": 20.6736, "longitude": -103.344, "fuel": "diesel"})
    print(r.structured_content)
```

The Actor also works through Apify's hosted MCP gateway at `https://mcp.apify.com`.

## Example: `find_cheapest_fuel_near`

Input:

```json
{ "latitude": 20.6736, "longitude": -103.344, "radius_km": 5, "fuel": "regular", "limit": 1 }
```

Output (real data, CNE cut of 2026-12-13):

```json
{
  "fuel": "regular",
  "snapshot_at": "2026-12-13T07:00:00-06:00",
  "total_matches": 107,
  "cheapest": 22.99,
  "average": 23.93,
  "most_expensive": 24.59,
  "stations": [
    {
      "permit": "PL/8931/EXP/ES/2015",
      "name": "CORPORACION GASOLINERA MILLENIUM SA DE CV",
      "commercial_name": "62 HD JALISCO",
      "address": "AVENIDA HIDALGO 705, COLONIA CENTRO, 039",
      "postal_code": "44100",
      "municipality": "Guadalajara",
      "state": "Jalisco",
      "region": "Occidente",
      "latitude": 20.67702,
      "longitude": -103.3534,
      "distance_km": 1.05,
      "regular": 22.99,
      "premium": 27.99,
      "diesel": null,
      "change_7d": 0.0,
      "snapshot_at": "2026-12-13T07:00:00-06:00"
    }
  ]
}
```

`get_station_report` adds the station's last 7 daily cuts, its percentile band against its 5 km market (for example,
`"badge": "fair_price", "percentile_rank": 2.0` across 99 competitors), its leader or follower role, its recent price
moves and its 10 nearest competitors.

## Batch mode (no MCP)

A normal run, started from the Console, the API or a schedule, exports one station search to the dataset. The search
can be by coordinates and radius, or by state, municipality, postal code or name. Each row is charged as
`station-result`, and the run stops cleanly once your charge limit is reached. With no input, it exports the cheapest
regular-gasoline stations in Jalisco.

```json
{ "state": "Nuevo León", "municipality": "Monterrey", "fuel": "diesel", "maxItems": 100 }
```

## Data notes

- Prices are in **MXN per liter**, exactly as each permit holder reported them to the CNE for the daily cut. The
  feed has no per-station timestamp, so `snapshot_at` is the moment the cut was published (the ETL commit time,
  ISO 8601 in UTC-6). Cuts are labelled with the UTC date of the ETL run, so a cut published at 20:23 Mexico City
  time on Dec 13 is labelled `2026-12-14`.
- Station identity is the **CNE/CRE permit** (`PL/…/EXP/ES/…`, or the `CNE/PL/…` format used for permits issued
  since 2025).
- Municipality names repeat across states. For example, "Juárez" exists in Chihuahua, Nuevo León, Chiapas and
  Michoacán. Pass `"Juárez, Chihuahua"` to pick one.
- Percentile bands use the same method as the LB GAS 23 dashboard: a 5 km radius, widened to the municipality,
  state or country when fewer than 8 stations report the fuel. **This is not Profeco's margin methodology**, which
  needs SENER wholesale (TAR) prices.
- Sources are 100% public Mexican government open data (CNE and INEGI). The data has no personal information beyond
  the official public permit register.

## More Mexico data Actors by the same developer

| Actor | Source | Best for | Price |
|---|---|---|---|
| **[Mexico SAT 69-B EFOS Blacklist Checker](https://apify.com/mibaowlaw/mx-sat-69b-checker)** | SAT (Art. 69-B CFF) | RFC compliance, KYC, supplier due diligence | `$5.00 / 1,000` checks |
| **[Mexico DOF Intelligence Scraper](https://apify.com/mibaowlaw/mx-dof-intelligence-scraper)** | Diario Oficial de la Federación | Daily regulatory monitoring & clean Markdown for RAG | `$10.00 / 1,000` documents |
| **[Mexico Gas Prices API (CNE)](https://apify.com/mibaowlaw/mx-fuel-prices-cne)** | CNE (ex-CRE) Open Data | Current Magna, Premium & Diesel prices by GPS radius or state | `$2.00 / 1,000` stations |
| **[Mexico Government Tenders API (ComprasMX)](https://apify.com/mibaowlaw/mx-comprasmx-tenders-scraper)** | ComprasMX Open Data | Federal *licitaciones públicas*, CUCoP codes & deadlines | `$15.00 / 1,000` tenders |
| **[Mexico Trademark Search API (IMPI)](https://apify.com/mibaowlaw/mx-impi-trademark-monitor)** | IMPI Marcanet 2.0 | Brand clearance, Nice class lookup & expiration tracking | `$20.00 / 1,000` records |
| **[Mexico B2B Leads API (INEGI DENUE)](https://apify.com/mibaowlaw/mx-inegi-denue-prospector)** | INEGI DENUE (5M+ businesses) | B2B prospecting by SCIAN activity, state or GPS radius | `$3.00 / 1,000` leads |
| **[Home Depot Mexico Scraper & API](https://apify.com/mibaowlaw/home-depot-mexico-mcp-server-prices-stock-by-store-deals)** | homedepot.com.mx public catalog | Prices, promotions and stock by store | `$2.00 / 1,000` products |

## Run it yourself

```bash
pip install -r requirements-dev.txt
pytest                      # offline tests plus live tests against the real CSVs
pytest -m "not live"        # offline only
LBGAS23_FORCE_MCP=1 python -m src   # local MCP server on :3000/mcp
apify push                  # deploy (Standby is enabled in .actor/actor.json)
```

Environment variables: `LBGAS23_DATA_URL` (CSV base URL, defaults to the dashboard's `main` branch on
raw.githubusercontent.com; publication times come from the GitHub commits API) and `LBGAS23_CACHE_TTL` (seconds between ETag revalidations, default 1800).

**Keywords:** Mexico gas prices API, precios gasolina México, CNE precios combustibles, CRE gasolineras, Magna Premium
Diésel, fuel prices MCP server, gasolineras más baratas, INEGI DENUE, LB GAS 23.
