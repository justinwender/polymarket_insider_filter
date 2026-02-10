# Polymarket Insider Trade Detection -- Planning Document

## 1. Overview

A Python-based tool that queries Polymarket on-chain trading data via **Allium's SQL API** (Polygon blockchain) to flag wallets exhibiting patterns consistent with insider trading. The tool scores each suspicious wallet against a set of heuristic filters, outputs a ranked list of flagged wallets with market context and confidence levels, and provides a CLI + web dashboard interface.

---

## 2. Data Sources

### 2.1 Allium Explorer API (Primary)

All on-chain data is queried through Allium's asynchronous Explorer API.

- **Auth**: `X-API-KEY` header
- **Workflow**: Save SQL query -> POST to create query run -> poll for completion -> GET results
- **SQL dialect**: Snowflake SQL
- **Result limit**: 250,000 rows per query

**Key Allium tables:**

| Table | Use |
|-------|-----|
| `polygon.predictions.trades` | Core trade data (maker, taker, price, USD amount, timestamp, event name) |
| `polygon.predictions.trades_enriched` | Enriched trade data with additional context |
| `polygon.predictions.markets` | Market metadata (question, resolution time, outcomes) |
| `polygon.predictions.wallets` | Wallet-level data (first activity, profile info) |
| `polygon.predictions.user_actions` | User actions beyond trades (deposits, withdrawals) |
| `polygon.predictions.user_positions_daily` | Daily position snapshots per user per market |
| `polygon.raw.transactions` | Raw Polygon transactions (for wallet age / first-ever tx) |
| `polygon.assets.erc20_token_transfers` | USDC transfer tracking (for withdrawal speed detection) |

### 2.2 Polymarket Gamma API (Supplementary, No Auth)

Used to enrich market metadata when Allium tables lack specific fields (e.g., `end_date_iso`, `condition_id` <-> market question mapping, whether a market is binary).

- **Base URL**: `https://gamma-api.polymarket.com`
- **Key endpoints**: `GET /markets`, `GET /events`
- **No authentication required**

---

## 3. Insider Trading Detection Filters

Each filter produces a boolean flag and a numeric sub-score (0.0 - 1.0). The final **confidence score** is a weighted sum of all sub-scores, normalized to a 0-100 scale.

### 3.1 Core Filters (User-Specified)

| # | Filter | Signal | Detection Method |
|---|--------|--------|-----------------|
| F1 | **New Wallet** | Wallet age < 30 days at time of trade | Query `polygon.raw.transactions` for wallet's first-ever transaction. Compare to trade timestamp. |
| F2 | **Large First Bet** | First Polymarket bet > $25,000 | Query `polygon.predictions.trades` grouped by wallet, ordered by timestamp. Check `usd_collateral_amount` of earliest trade. |
| F3 | **Late Bet Timing** | Bet placed < 12 hours before market resolution | Compare trade `block_timestamp` against market resolution timestamp from `polygon.predictions.markets`. |
| F4 | **Fast Withdrawal** | Funds withdrawn < 1 hour after winning | Track market resolution time, then check `polygon.assets.erc20_token_transfers` for outbound USDC from the wallet within 1 hour. |
| F5 | **High-Stakes Binary Only** | Wallet only trades high-volume binary (YES/NO) markets | Filter `polygon.predictions.markets` for binary markets. Cross-reference wallet's trade history -- flag if 100% of trades are on high-stakes binary events. |
| F6 | **Abnormal Win Rate** | Win rate > 70% on bets placed within 24h of resolution | Join trades with market outcomes. Compute win rate only for "short-duration" bets (placed close to resolution). |
| F7 | **No Hedging / No DCA** | Single directional bet per market, no averaging in | Per wallet per market: check if all positions are on one outcome only, and if there's a single entry (not multiple smaller buys over time). |

### 3.2 Additional Filters (Proposed)

| # | Filter | Signal | Detection Method |
|---|--------|--------|-----------------|
| F8 | **Concentrated Markets** | Wallet trades in very few markets (1-3) with large positions | Count distinct markets per wallet. Flag wallets with < 4 unique markets but > $10k total volume. |
| F9 | **Funding Source Clustering** | Multiple flagged wallets funded from same source | Trace USDC inflows to flagged wallets via `polygon.assets.erc20_token_transfers`. Group by common funding addresses. |
| F10 | **Position Size vs. Liquidity** | Bet size is disproportionate to market liquidity | Compare `usd_collateral_amount` to market's average daily volume or open interest from `polygon.predictions.open_interest_daily`. Flag if bet > 10% of daily volume. |
| F11 | **Price Impact Timing** | Wallet's trade caused significant price movement | Check price before and after trade. If a single trade moves the price > 5%, it suggests an outsized informed bet. |
| F12 | **Dormant-then-Active** | Wallet is dormant for extended period, then suddenly active around a specific event | Detect gaps > 30 days in activity followed by a burst of large trades. |

### 3.3 Scoring Weights (Default, Configurable)

```
F1  New Wallet:               weight = 0.10
F2  Large First Bet:          weight = 0.15
F3  Late Bet Timing:          weight = 0.20  (strongest individual signal)
F4  Fast Withdrawal:          weight = 0.15
F5  High-Stakes Binary Only:  weight = 0.05
F6  Abnormal Win Rate:        weight = 0.20  (strongest individual signal)
F7  No Hedging / No DCA:      weight = 0.05
F8  Concentrated Markets:     weight = 0.03
F9  Funding Clustering:       weight = 0.02  (bonus, not always computable)
F10 Position vs. Liquidity:   weight = 0.03
F11 Price Impact:             weight = 0.02
F12 Dormant-then-Active:      weight = 0.00  (disabled by default)
```

**Confidence tiers:**
- **HIGH** (75-100): Multiple strong signals, very likely informed trading
- **MEDIUM** (50-74): Several signals present, warrants investigation
- **LOW** (25-49): Some anomalies detected, possibly legitimate
- **NOISE** (0-24): Unlikely insider, mostly normal behavior

---

## 4. Architecture

```
polymarket_insider_filter/
├── config/
│   ├── settings.py              # Filter thresholds, weights, API config
│   └── .env.example             # Template for API keys
├── src/
│   ├── __init__.py
│   ├── allium_client.py         # Allium Explorer API client (async query runs)
│   ├── polymarket_client.py     # Polymarket Gamma API client (market metadata)
│   ├── queries/
│   │   ├── __init__.py
│   │   ├── wallet_age.sql       # F1: First tx per wallet
│   │   ├── first_bet.sql        # F2: First Polymarket trade per wallet
│   │   ├── late_bets.sql        # F3: Trades within N hours of resolution
│   │   ├── withdrawals.sql      # F4: Post-win USDC transfers
│   │   ├── market_profile.sql   # F5: Market type breakdown per wallet
│   │   ├── win_rate.sql         # F6: Win rate on short-duration bets
│   │   ├── hedging.sql          # F7: Position direction analysis
│   │   ├── concentration.sql    # F8: Market concentration per wallet
│   │   ├── funding.sql          # F9: Funding source tracing
│   │   ├── liquidity.sql        # F10: Position size vs market liquidity
│   │   └── price_impact.sql     # F11: Price movement around trades
│   ├── filters/
│   │   ├── __init__.py
│   │   ├── base.py              # Abstract filter interface
│   │   ├── new_wallet.py        # F1
│   │   ├── large_first_bet.py   # F2
│   │   ├── late_timing.py       # F3
│   │   ├── fast_withdrawal.py   # F4
│   │   ├── market_selection.py  # F5
│   │   ├── win_rate.py          # F6
│   │   ├── no_hedging.py        # F7
│   │   ├── concentrated.py      # F8
│   │   ├── funding_cluster.py   # F9
│   │   ├── liquidity_ratio.py   # F10
│   │   └── price_impact.py      # F11
│   ├── scorer.py                # Weighted scoring engine
│   ├── scanner.py               # Orchestrator: runs filters, aggregates results
│   ├── models.py                # Data classes (Wallet, Trade, Market, Flag, Report)
│   └── utils.py                 # Shared helpers (time math, formatting)
├── web/
│   ├── app.py                   # FastAPI web server
│   ├── templates/
│   │   └── dashboard.html       # Jinja2 dashboard template
│   └── static/
│       └── styles.css
├── cli.py                       # CLI entry point (click/typer)
├── requirements.txt
├── .gitignore
└── .env                         # API keys (git-ignored)
```

### 4.1 Core Flow

```
1. CLI/Web triggers a scan (optionally scoped to a time range or market)
2. scanner.py orchestrates the pipeline:
   a. Fetch candidate wallets via Allium (e.g., all wallets with >$10k volume in last N days)
   b. For each candidate wallet, run all enabled filters in parallel
   c. Each filter executes its SQL query via allium_client.py
   d. Each filter returns a sub-score (0.0 - 1.0) and metadata
   e. scorer.py computes weighted confidence score
   f. Results ranked by confidence, grouped by market
3. Output rendered as CLI table or web dashboard
```

### 4.2 Allium Client Design

The Allium Explorer API is **asynchronous** (submit query, poll for results). The client will:

1. Maintain a pool of saved queries (one per filter SQL)
2. Submit query runs with parameters (e.g., time range, wallet address)
3. Poll with exponential backoff until completion
4. Parse and return typed results
5. Cache results to avoid redundant queries within a scan

```python
# Pseudocode
class AlliumClient:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.allium.so/api/v1/explorer"

    async def run_query(self, query_id: str, params: dict) -> list[dict]:
        # POST /query-runs with query_id and params
        # Poll /query-runs/{run_id}/status
        # GET /query-runs/{run_id}/results
        ...
```

### 4.3 Alternative: Direct SQL via Allium Developer API

If Allium supports executing raw SQL via their Developer product or MCP server without needing pre-saved queries, we can simplify the client to submit SQL strings directly. This removes the need to manage saved query IDs. We'll determine which approach works best during development.

---

## 5. Key SQL Queries (Drafts)

### F1: Wallet Age at Trade Time

```sql
-- Find the first-ever Polygon transaction for each wallet that traded on Polymarket
WITH polymarket_wallets AS (
    SELECT DISTINCT maker AS wallet
    FROM polygon.predictions.trades
    WHERE block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
      AND usd_collateral_amount >= {{min_volume}}
),
first_tx AS (
    SELECT from_address AS wallet, MIN(block_timestamp) AS first_tx_time
    FROM polygon.raw.transactions
    WHERE from_address IN (SELECT wallet FROM polymarket_wallets)
    GROUP BY from_address
),
first_trade AS (
    SELECT maker AS wallet, MIN(block_timestamp) AS first_trade_time
    FROM polygon.predictions.trades
    WHERE maker IN (SELECT wallet FROM polymarket_wallets)
    GROUP BY maker
)
SELECT
    ft.wallet,
    ft.first_tx_time,
    ftr.first_trade_time,
    DATEDIFF('day', ft.first_tx_time, ftr.first_trade_time) AS wallet_age_days
FROM first_tx ft
JOIN first_trade ftr ON ft.wallet = ftr.wallet
WHERE DATEDIFF('day', ft.first_tx_time, ftr.first_trade_time) < 30;
```

### F3: Late Bet Timing (< 12h before resolution)

```sql
SELECT
    t.maker AS wallet,
    t.event_name,
    t.usd_collateral_amount,
    t.block_timestamp AS trade_time,
    m.resolution_timestamp,
    DATEDIFF('hour', t.block_timestamp, m.resolution_timestamp) AS hours_before_resolution
FROM polygon.predictions.trades t
JOIN polygon.predictions.markets m
    ON t.event_name = m.event_name  -- join key TBD based on actual schema
WHERE t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
  AND m.resolution_timestamp IS NOT NULL
  AND DATEDIFF('hour', t.block_timestamp, m.resolution_timestamp) < 12
  AND t.usd_collateral_amount >= {{min_bet_size}}
ORDER BY t.usd_collateral_amount DESC;
```

### F6: Win Rate on Short-Duration Bets

```sql
WITH short_bets AS (
    SELECT
        t.maker AS wallet,
        t.event_name,
        t.price,
        t.usd_collateral_amount,
        -- Determine if the trade was a winning bet
        -- A bet wins if: bought YES and YES won, or bought NO and NO won
        -- price > 0.5 at resolution = YES won; trader buying at low price on winning side = win
        CASE
            WHEN t.price < 0.5 AND m.winning_outcome = 'YES' THEN 0  -- bought NO, YES won
            WHEN t.price >= 0.5 AND m.winning_outcome = 'NO' THEN 0  -- bought YES, NO won
            ELSE 1
        END AS is_win
    FROM polygon.predictions.trades t
    JOIN polygon.predictions.markets m
        ON t.event_name = m.event_name
    WHERE DATEDIFF('hour', t.block_timestamp, m.resolution_timestamp) < 24
      AND m.resolution_timestamp IS NOT NULL
      AND t.block_timestamp >= DATEADD('day', -{{lookback_days}}, CURRENT_TIMESTAMP)
)
SELECT
    wallet,
    COUNT(*) AS total_short_bets,
    SUM(is_win) AS wins,
    ROUND(SUM(is_win)::FLOAT / COUNT(*), 3) AS win_rate,
    SUM(usd_collateral_amount) AS total_volume
FROM short_bets
GROUP BY wallet
HAVING COUNT(*) >= 3  -- minimum sample size
   AND ROUND(SUM(is_win)::FLOAT / COUNT(*), 3) > 0.7
ORDER BY total_volume DESC;
```

> **Note**: These queries are drafts. Exact column names and join keys will be validated against Allium's live schema during development. The `winning_outcome` field on markets and exact join between trades and markets need verification.

---

## 6. Output Format

### CLI Output

```
╔══════════════════════════════════════════════════════════════════════════╗
║                  POLYMARKET INSIDER TRADE SCANNER                      ║
║                  Scan period: 2025-01-01 to 2025-01-15                 ║
╠══════════════════════════════════════════════════════════════════════════╣
║ Found 12 suspicious wallets across 8 markets                           ║
╠══════════════════════════════════════════════════════════════════════════╣

  CONFIDENCE: HIGH (87/100)
  Wallet:  0xabc1...def2
  Market:  "Will X happen by January 15?"
  Flags:   [New Wallet] [Large First Bet: $42k] [Late Timing: 3h before]
           [Fast Withdrawal: 22min] [Win Rate: 100% on 4 short bets]
  Volume:  $42,000 | P&L: +$38,000
  ─────────────────────────────────────────────────────────────────

  CONFIDENCE: MEDIUM (61/100)
  Wallet:  0x1234...5678
  Market:  "Will Y happen by January 20?"
  Flags:   [Late Timing: 8h before] [Win Rate: 75% on 8 short bets]
           [No Hedging] [Concentrated: 2 markets only]
  Volume:  $18,500 | P&L: +$12,300
  ─────────────────────────────────────────────────────────────────
  ...
```

### Web Dashboard

A FastAPI + Jinja2 dashboard with:
- Summary cards (total flagged wallets, by confidence tier)
- Sortable/filterable table of flagged wallets
- Drill-down per wallet: trade history, filter breakdown, timeline
- Market view: all suspicious activity grouped by market
- Export to CSV/JSON

---

## 7. Tech Stack

| Component | Technology |
|-----------|-----------|
| Language | Python 3.11+ |
| HTTP client | `httpx` (async support) |
| CLI framework | `typer` |
| Web framework | `FastAPI` + `Jinja2` |
| Data handling | `pandas` for tabular manipulation |
| Configuration | `pydantic-settings` (env vars / .env) |
| Output formatting | `rich` (CLI tables and colors) |
| Testing | `pytest` + `pytest-asyncio` |

---

## 8. Implementation Phases

### Phase 1: Foundation
- Project scaffolding (directory structure, dependencies, config)
- Allium API client with async query execution and polling
- Polymarket Gamma API client for market metadata
- Data models (`Wallet`, `Trade`, `Market`, `ScanResult`, `Flag`)

### Phase 2: Core Filters (F1-F7)
- Implement each filter as a class with a standard interface
- Write and validate SQL queries against Allium's live schema
- Scoring engine with configurable weights
- Scanner orchestrator that runs filters and aggregates results

### Phase 3: CLI Interface
- `scan` command: run a full scan with configurable time range and thresholds
- `wallet` command: analyze a specific wallet address
- `market` command: show all suspicious activity on a specific market
- Rich table output with confidence tiers and flag details

### Phase 4: Web Dashboard
- FastAPI app with dashboard, wallet detail, and market detail views
- API endpoints (JSON) for programmatic access
- CSV/JSON export

### Phase 5: Extended Filters (F8-F12) & Refinement
- Implement additional filters
- Tune weights and thresholds based on real data
- Add caching layer for Allium query results
- Rate limiting and error handling hardening

---

## 9. Open Questions / Needs from User

1. **Allium API key**: Required to validate SQL queries and table schemas against live data.
2. **Allium plan tier**: Determines whether we use Explorer (async SQL) or Developer (real-time SQL endpoints). Explorer is assumed for now.
3. **Scan scope preference**: Should the default scan look at all Polymarket activity in the last N days, or focus on specific markets? (Broad scans will consume more Allium query credits.)
4. **Alert/notification needs**: Should the tool send alerts (email, Telegram, webhook) when high-confidence insider activity is detected, or is manual scanning sufficient for now?
5. **Historical depth**: How far back should we look? Some filters (wallet age, win rate) benefit from longer history but cost more in query volume.
6. **Allium schema validation**: The exact column names in `polygon.predictions.markets` (e.g., `resolution_timestamp`, `winning_outcome`) need verification against the live schema. This will be done in Phase 1 once we have API access.
