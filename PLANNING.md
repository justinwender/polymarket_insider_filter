# Polymarket Insider Trade Detector — Planning Document

## Overview

A web interface that uses Allium's SQL Explorer API to query Polymarket on-chain data (Polygon) and surface wallets exhibiting statistically anomalous trading patterns consistent with insider trading. The tool assigns each flagged wallet a composite confidence score and presents the wallet, market, and evidence breakdown to the user.

---

## 1. Data Source: Allium Explorer API

### Authentication
- API key passed via `X-API-KEY` header
- Base URL: `https://api.allium.so/api/v1/explorer`

### Workflow
1. **Create a saved query** → returns `query_id`
2. **Execute the query** (POST) → returns `run_id`
3. **Poll run status** (GET) → wait for `SUCCEEDED`
4. **Fetch results** (GET) → paginated JSON rows

### Key Polymarket Tables on Allium

| Table | Use |
|---|---|
| `polygon.predictions.trades` | Core trade-level data (maker, taker, price, USD amount, timestamp, condition_id) |
| `polygon.predictions.trades_enriched` | Trades joined with market metadata (event name, category, resolution status) |
| `polygon.predictions.markets` | Market metadata (question, end_date, category, status, outcomes) |
| `polygon.predictions.wallets` | Wallet creation events (first seen timestamps) |
| `polygon.predictions.user_actions` | Deposits, withdrawals, transfers per wallet |
| `polygon.predictions.user_positions` | Daily user holdings snapshots |
| `polygon.predictions.prices_daily` | Daily market price snapshots |

---

## 2. Insider Trading Detection Filters

Each filter produces a boolean signal per wallet-market pair. Signals are combined into a weighted composite score.

### Filter 1: Fresh Wallet (Weight: 15%)
**Signal**: Wallet created recently and immediately places large bets.

```sql
-- Wallet age at time of trade < 30 days AND first bet > $25,000
SELECT t.taker AS wallet,
       t.condition_id,
       w.first_seen,
       t.block_timestamp AS trade_time,
       DATEDIFF(day, w.first_seen, t.block_timestamp) AS wallet_age_days,
       t.usd_collateral_amount
FROM polygon.predictions.trades t
JOIN polygon.predictions.wallets w ON t.taker = w.address
WHERE DATEDIFF(day, w.first_seen, t.block_timestamp) < 30
  AND t.usd_collateral_amount > 25000
```

**Thresholds**:
- Wallet age < 30 days → flag
- First bet > $25,000 USDC → flag
- Both conditions together → strong signal

### Filter 2: Sniper Timing (Weight: 25%)
**Signal**: Large bet placed within 12 hours of market resolution.

```sql
-- Bet placed < 12 hours before market end_date
SELECT t.taker AS wallet,
       t.condition_id,
       m.question,
       m.end_date,
       t.block_timestamp,
       DATEDIFF(hour, t.block_timestamp, m.end_date) AS hours_to_resolution,
       t.usd_collateral_amount,
       t.price
FROM polygon.predictions.trades_enriched t
JOIN polygon.predictions.markets m ON t.condition_id = m.condition_id
WHERE DATEDIFF(hour, t.block_timestamp, m.end_date) BETWEEN 0 AND 12
  AND t.usd_collateral_amount > 1000
  AND m.status = 'resolved'
```

**Thresholds**:
- Trade within 12 hrs of resolution → flag
- Trade within 2 hrs of resolution → critical flag (higher weight multiplier)
- Combined with position size > $10k → strong signal

### Filter 3: Rapid Withdrawal (Weight: 20%)
**Signal**: Winnings withdrawn within 1 hour of market resolution.

```sql
-- Withdrawal within 1 hour of market resolution
SELECT ua.wallet,
       ua.action_type,
       ua.block_timestamp AS withdrawal_time,
       m.end_date AS resolution_time,
       DATEDIFF(minute, m.end_date, ua.block_timestamp) AS minutes_after_resolution,
       ua.usd_amount
FROM polygon.predictions.user_actions ua
JOIN polygon.predictions.markets m ON ua.condition_id = m.condition_id
WHERE ua.action_type = 'withdrawal'
  AND DATEDIFF(minute, m.end_date, ua.block_timestamp) BETWEEN 0 AND 60
```

**Thresholds**:
- Withdrawal < 1 hour after resolution → flag
- Withdrawal < 15 minutes → critical flag
- Full position liquidation (not partial) → higher weight

### Filter 4: Market Selection — High-Stakes Binary Only (Weight: 10%)
**Signal**: Wallet only trades high-stakes binary events (avoids diversified normal traders).

```sql
-- Wallet trades exclusively in high-volume binary markets
SELECT t.taker AS wallet,
       COUNT(DISTINCT t.condition_id) AS markets_traded,
       COUNT(DISTINCT CASE WHEN m.outcome_count = 2 THEN t.condition_id END) AS binary_markets,
       AVG(t.usd_collateral_amount) AS avg_bet_size
FROM polygon.predictions.trades t
JOIN polygon.predictions.markets m ON t.condition_id = m.condition_id
GROUP BY t.taker
HAVING binary_markets = markets_traded  -- 100% binary
   AND avg_bet_size > 5000
   AND markets_traded <= 10
```

**Thresholds**:
- 100% of trades in binary markets → flag
- Average bet > $5,000 → flag
- Low market diversity (< 10 unique markets) → flag

### Filter 5: Abnormal Win Rate (Weight: 20%)
**Signal**: Win rate on short-duration bets exceeds 70%.

```sql
-- Win rate on bets placed < 24 hours before resolution
WITH short_bets AS (
    SELECT t.taker AS wallet,
           t.condition_id,
           t.price AS entry_price,
           m.outcome AS resolved_outcome,
           -- Determine if the wallet's position won
           CASE
               WHEN t.price > 0.5 AND m.resolved_to = 'YES' THEN 1
               WHEN t.price < 0.5 AND m.resolved_to = 'NO' THEN 1
               ELSE 0
           END AS is_win,
           t.usd_collateral_amount
    FROM polygon.predictions.trades_enriched t
    JOIN polygon.predictions.markets m ON t.condition_id = m.condition_id
    WHERE m.status = 'resolved'
      AND DATEDIFF(hour, t.block_timestamp, m.end_date) < 24
      AND t.usd_collateral_amount > 500
)
SELECT wallet,
       COUNT(*) AS total_short_bets,
       SUM(is_win) AS wins,
       SUM(is_win)::FLOAT / COUNT(*) AS win_rate,
       SUM(usd_collateral_amount) AS total_wagered
FROM short_bets
GROUP BY wallet
HAVING COUNT(*) >= 5
   AND win_rate > 0.70
```

**Thresholds**:
- Win rate > 70% on 5+ short-duration bets → flag
- Win rate > 90% on 10+ bets → critical flag
- Minimum wager threshold: $500 per bet to filter noise

### Filter 6: No Hedging / No DCA (Weight: 10%)
**Signal**: Wallet places single large directional bets with no opposing positions or averaging.

```sql
-- Check for one-directional betting with no hedging
WITH wallet_positions AS (
    SELECT t.taker AS wallet,
           t.condition_id,
           -- Determine direction: buying YES vs buying NO
           CASE WHEN t.price > 0.5 THEN 'YES' ELSE 'NO' END AS bet_direction,
           COUNT(*) AS trade_count,
           SUM(t.usd_collateral_amount) AS total_amount
    FROM polygon.predictions.trades t
    GROUP BY t.taker, t.condition_id, bet_direction
)
SELECT wallet,
       condition_id,
       COUNT(DISTINCT bet_direction) AS directions,
       MAX(trade_count) AS max_trades_one_direction,
       MAX(total_amount) AS largest_directional_amount
FROM wallet_positions
GROUP BY wallet, condition_id
HAVING directions = 1           -- Only one direction (no hedging)
   AND max_trades_one_direction <= 2  -- No DCA (1-2 trades max)
   AND largest_directional_amount > 10000
```

**Thresholds**:
- Single-direction only (no opposing bets in same market) → flag
- 1-2 trades total (no dollar-cost averaging) → flag
- Position > $10,000 → flag

---

## 3. Composite Scoring System

### Score Calculation

Each wallet-market pair receives a score from 0 to 100:

```
composite_score = (
    fresh_wallet      * 0.15 +
    sniper_timing     * 0.25 +
    rapid_withdrawal  * 0.20 +
    market_selection  * 0.10 +
    abnormal_win_rate * 0.20 +
    no_hedging        * 0.10
) * 100
```

Each signal value is:
- `0.0` — not triggered
- `0.5` — soft trigger (threshold partially met)
- `1.0` — hard trigger (threshold fully met)
- `1.5` — critical trigger (extreme threshold exceeded)

### Confidence Tiers

| Score | Tier | Color | Description |
|---|---|---|---|
| 80-100+ | Critical | Red | Very high likelihood — multiple strong signals |
| 60-79 | High | Orange | Probable insider — majority of signals triggered |
| 40-59 | Medium | Yellow | Suspicious — investigate further |
| 20-39 | Low | Blue | Mildly anomalous — likely coincidental |
| 0-19 | Minimal | Gray | Normal trading behavior |

---

## 4. Architecture

### Tech Stack

| Layer | Technology | Rationale |
|---|---|---|
| Frontend | React + TypeScript | Component-based UI, type safety |
| Styling | Tailwind CSS | Rapid prototyping, utility-first |
| Data Viz | Recharts or Tremor | Charts for score breakdowns, timelines |
| Backend | Python (FastAPI) | Lightweight API server, async HTTP for Allium calls |
| Database | SQLite (local cache) | Cache Allium query results to avoid re-querying |
| API Client | `httpx` (async) | Non-blocking HTTP calls to Allium Explorer API |

### System Diagram

```
┌─────────────────────────────────────────────────────┐
│                   React Frontend                     │
│                                                      │
│  ┌──────────┐  ┌──────────┐  ┌────────────────────┐ │
│  │ Dashboard │  │ Wallet   │  │ Market Detail View │ │
│  │ (table)   │  │ Deep Dive│  │ (timeline + score) │ │
│  └──────────┘  └──────────┘  └────────────────────┘ │
└───────────────────────┬─────────────────────────────┘
                        │ REST API
┌───────────────────────▼─────────────────────────────┐
│                  FastAPI Backend                      │
│                                                      │
│  ┌──────────┐  ┌──────────┐  ┌────────────────────┐ │
│  │ /scan     │  │ /wallet  │  │ /market            │ │
│  │ (trigger  │  │ (detail  │  │ (detail view)      │ │
│  │  analysis)│  │  view)   │  │                    │ │
│  └──────────┘  └──────────┘  └────────────────────┘ │
│                                                      │
│  ┌──────────────────────────────────────────────────┐│
│  │           Scoring Engine                          ││
│  │  Applies 6 filters → composite score per wallet  ││
│  └──────────────────────────────────────────────────┘│
│                                                      │
│  ┌──────────────────────────────────────────────────┐│
│  │           Allium Query Manager                    ││
│  │  Builds SQL → Submits → Polls → Fetches results  ││
│  └──────────────────────────────────────────────────┘│
│                                                      │
│  ┌───────────┐                                       │
│  │ SQLite    │  Cache layer for query results         │
│  │ Cache     │                                       │
│  └───────────┘                                       │
└───────────────────────┬─────────────────────────────┘
                        │ HTTPS (X-API-KEY)
┌───────────────────────▼─────────────────────────────┐
│              Allium Explorer API                      │
│         polygon.predictions.* tables                 │
└─────────────────────────────────────────────────────┘
```

### Project Structure

```
polymarket_insider_filter/
├── backend/
│   ├── main.py                  # FastAPI app entry point
│   ├── config.py                # API keys, thresholds, weights
│   ├── allium_client.py         # Allium API wrapper (create/execute/poll/fetch)
│   ├── queries/
│   │   ├── fresh_wallet.sql     # Filter 1 SQL
│   │   ├── sniper_timing.sql    # Filter 2 SQL
│   │   ├── rapid_withdrawal.sql # Filter 3 SQL
│   │   ├── market_selection.sql # Filter 4 SQL
│   │   ├── win_rate.sql         # Filter 5 SQL
│   │   └── no_hedging.sql       # Filter 6 SQL
│   ├── scoring.py               # Composite score calculator
│   ├── scanner.py               # Orchestrates all filters, aggregates results
│   ├── cache.py                 # SQLite cache layer
│   ├── models.py                # Pydantic models (WalletFlag, ScanResult, etc.)
│   └── requirements.txt
├── frontend/
│   ├── package.json
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api/
│   │   │   └── client.ts        # Backend API client
│   │   ├── components/
│   │   │   ├── Dashboard.tsx     # Main results table
│   │   │   ├── ScoreBreakdown.tsx# Radar/bar chart of 6 filter scores
│   │   │   ├── WalletDetail.tsx  # Deep dive into a flagged wallet
│   │   │   ├── MarketDetail.tsx  # Market-level view with timeline
│   │   │   ├── ScanControls.tsx  # Start scan, set filters/thresholds
│   │   │   └── ConfidenceBadge.tsx # Colored tier badge
│   │   ├── types/
│   │   │   └── index.ts         # TypeScript interfaces
│   │   └── utils/
│   │       └── formatting.ts    # USD formatting, date helpers
│   └── tailwind.config.js
├── PLANNING.md
└── README.md
```

---

## 5. Backend API Endpoints

### `POST /api/scan`
Trigger a full scan. Accepts optional filter overrides.

**Request Body:**
```json
{
  "lookback_days": 30,
  "min_bet_usd": 1000,
  "filters": {
    "fresh_wallet": { "enabled": true, "max_age_days": 30, "min_first_bet": 25000 },
    "sniper_timing": { "enabled": true, "max_hours_to_resolution": 12 },
    "rapid_withdrawal": { "enabled": true, "max_minutes_after_resolution": 60 },
    "market_selection": { "enabled": true, "binary_only": true },
    "win_rate": { "enabled": true, "min_rate": 0.70, "min_bets": 5 },
    "no_hedging": { "enabled": true, "max_trades_per_direction": 2 }
  }
}
```

**Response:**
```json
{
  "scan_id": "abc123",
  "status": "running",
  "started_at": "2026-02-10T12:00:00Z"
}
```

### `GET /api/scan/{scan_id}`
Poll scan status and get results when complete.

**Response:**
```json
{
  "scan_id": "abc123",
  "status": "completed",
  "results": [
    {
      "wallet": "0xabc...def",
      "market": "Will X happen by Feb 2026?",
      "condition_id": "0x...",
      "composite_score": 82,
      "confidence_tier": "critical",
      "signals": {
        "fresh_wallet": { "triggered": true, "value": 1.0, "detail": "Wallet age: 3 days, first bet: $47,000" },
        "sniper_timing": { "triggered": true, "value": 1.5, "detail": "Bet placed 1.5 hrs before resolution" },
        "rapid_withdrawal": { "triggered": true, "value": 1.0, "detail": "Withdrew $92,000 within 23 min" },
        "market_selection": { "triggered": false, "value": 0.0, "detail": null },
        "win_rate": { "triggered": true, "value": 1.0, "detail": "85% win rate on 7 short-duration bets" },
        "no_hedging": { "triggered": true, "value": 1.0, "detail": "Single $47k YES bet, no opposing positions" }
      },
      "total_wagered_usd": 47000,
      "total_won_usd": 92000,
      "trade_count": 7,
      "markets_traded": 4
    }
  ],
  "summary": {
    "wallets_scanned": 12847,
    "wallets_flagged": 23,
    "critical": 3,
    "high": 7,
    "medium": 13
  }
}
```

### `GET /api/wallet/{address}`
Detailed profile for a specific wallet.

### `GET /api/market/{condition_id}`
All flagged wallets for a specific market, with a timeline of suspicious activity.

---

## 6. Frontend Views

### View 1: Dashboard (Main Table)
- Sortable/filterable table of all flagged wallets
- Columns: Wallet (truncated), Market, Score, Tier (colored badge), Total Wagered, Total Won, Signals Hit
- Filter by: confidence tier, min score, date range
- Click row → Wallet Detail

### View 2: Scan Controls (Sidebar/Top)
- "Run Scan" button with loading state
- Adjustable thresholds per filter (sliders/inputs)
- Lookback period selector
- Progress indicator during scan

### View 3: Wallet Detail
- Full wallet address with Polygonscan link
- Score breakdown: radar chart or horizontal bar chart showing each filter's contribution
- Trade history timeline (chronological list of all bets)
- Market-by-market performance summary
- Withdrawal pattern timeline

### View 4: Market Detail
- Market question, category, resolution date, outcome
- List of all flagged wallets in this market
- Price chart over time with flagged trade timestamps overlaid
- Aggregate volume and open interest leading up to resolution

---

## 7. Implementation Phases

### Phase 1: Backend Core (Allium Client + Scoring Engine)
1. Set up FastAPI project with config management
2. Build `allium_client.py` — create query, execute, poll, fetch results
3. Write and test the 6 SQL filter queries against Allium
4. Build `scoring.py` — composite score calculator
5. Build `scanner.py` — orchestrate filters, aggregate wallet-market pairs
6. Add SQLite caching to avoid redundant Allium queries

### Phase 2: API Layer
1. Implement `/api/scan` endpoint (trigger + poll)
2. Implement `/api/wallet/{address}` endpoint
3. Implement `/api/market/{condition_id}` endpoint
4. Add request validation with Pydantic models
5. Add error handling for Allium API failures/timeouts

### Phase 3: Frontend
1. Scaffold React + TypeScript + Tailwind project
2. Build Dashboard table with sorting/filtering
3. Build Scan Controls with threshold adjustment
4. Build Wallet Detail view with score breakdown chart
5. Build Market Detail view with price timeline
6. Connect to backend API

### Phase 4: Polish
1. Add export to CSV/JSON
2. Add dark mode
3. Add scan history (persist past scan results)
4. Performance optimization (parallel Allium queries)
5. Add websocket for real-time scan progress updates

---

## 8. Allium Query Execution Strategy

Since Allium's Explorer API is asynchronous (submit → poll → fetch), the backend will:

1. **Pre-register 6 saved queries** (one per filter) at startup, or create them on first use
2. **Execute all 6 in parallel** when a scan is triggered
3. **Poll each independently** with exponential backoff (1s, 2s, 4s... max 30s)
4. **Aggregate results** once all 6 queries complete
5. **Cache results** in SQLite with a TTL (default: 1 hour)

For scans with custom thresholds, the SQL queries will be dynamically parameterized before submission.

---

## 9. Things I Need From You

1. **Allium API Key** — needed to test queries and build the client
2. **Deployment preference** — local-only, or deploy to Vercel/Railway/etc.?
3. **Priority on any specific filter** — should any filter carry more weight than the default?
4. **Alert mechanism** — just the web UI, or also email/webhook notifications?
5. **Historical depth** — how far back should the default scan look? (30 days? 90 days? All time?)

---

## 10. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Allium query latency (seconds per query) | Parallel execution + caching |
| False positives (legitimate whale traders) | Require 3+ signals; adjustable thresholds; manual review |
| Allium rate limits unknown | Implement backoff + queue; cache aggressively |
| Polymarket schema changes | Pin queries to known column names; add schema validation |
| Score gaming (someone uses this tool to learn detection patterns) | Keep scoring weights configurable; log access |

---

## 11. Additional Filters Worth Considering

These are optional future enhancements beyond the initial 6:

### Cluster Detection (Coordinated Wallets)
Multiple wallets funded from the same source making similar bets at similar times. Uses graph analysis on funding paths.

### Funding Source Analysis
Trace USDC deposits back to CEX withdrawal addresses. Fresh wallets funded directly from Binance/Coinbase hot wallets → one-time-use accounts.

### Volume Spike Anomaly
Market volume spikes 5-10x above baseline without any public news catalyst. Indicates coordinated insider activity.

### Off-Hours Trading
Large positions opened during low-liquidity periods (2-6 AM UTC) when slippage is high — suggests urgency/foreknowledge rather than strategic timing.

### Price Impact Analysis
Single trade moves the market price by more than 5%. Measures how aggressively the wallet takes liquidity.
