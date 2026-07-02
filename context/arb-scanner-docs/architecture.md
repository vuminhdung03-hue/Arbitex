# Architecture

## Stack

| Layer               | Tool                           | Purpose                                               |
| ------------------- | ------------------------------ | ----------------------------------------------------- |
| API Framework       | FastAPI                        | REST API and WebSocket endpoints                      |
| Task Queue          | Celery + Celery Beat           | Async ingestion, news, RAG, outcome tracking          |
| Message Broker      | Redis                          | Celery broker + embedding cache                       |
| Database            | PostgreSQL 16 + pgvector       | All persistent storage + vector embeddings            |
| ORM                 | SQLAlchemy (async) + Alembic   | DB models and migrations                              |
| Validation          | Pydantic v2                    | Request/response schemas and config                   |
| HTTP Client         | httpx (async)                  | Exchange APIs, news feeds, market resolution          |
| Embeddings          | OpenAI text-embedding-3-small  | Market question + news article embeddings (1536 dims) |
| LLM                 | OpenAI GPT-4o-mini             | Signal analysis, cause classification, prompt evolution |
| Vector Search       | pgvector                       | Cosine similarity for market matching + RAG retrieval |
| News (RSS)          | feedparser                     | Free RSS feeds from Reuters, BBC, Politico, CoinDesk, Fed |
| News (articles)     | The Guardian Open API          | Free full-text articles, no rate limit issues         |
| News (community)    | Reddit JSON API                | Free prediction market community discussion — no key  |
| Frontend            | React + Vite + TypeScript      | Dashboard SPA                                         |
| Charts              | Recharts                       | Price history, signal volume, calibration charts      |
| Containerization    | Docker + Docker Compose        | Full stack reproducible deployment                    |
| Language            | Python 3.12                    | Throughout backend                                    |
| Language            | TypeScript                     | Throughout frontend                                   |

---

## Folder Structure

```
/
├── backend/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── models/
│   │   ├── market.py                    → includes embedding vector(1536)
│   │   ├── price_snapshot.py
│   │   ├── signal.py                    → includes analysis jsonb, outcome tracking columns
│   │   ├── signal_outcome.py            → NEW: gap tracking at 1h/4h/24h
│   │   ├── news_article.py              → includes embedding vector(1536)
│   │   ├── learned_pattern.py           → NEW: extracted statistical patterns
│   │   └── ingestion_run.py
│   ├── schemas/
│   │   ├── market.py
│   │   ├── signal.py                    → includes analysis + outcome fields
│   │   ├── signal_outcome.py            → NEW
│   │   └── ingestion_run.py
│   ├── api/
│   │   ├── markets.py
│   │   ├── signals.py                   → GET /signals/{id}, POST /signals/{id}/analyze
│   │   ├── insights.py                  → /insights — patterns, calibration, briefing, system health
│   │   ├── auth.py                      → X-Auth-Token guard for costly endpoints
│   │   ├── health.py
│   │   └── websocket.py
│   ├── ingestion/
│   │   ├── polymarket.py
│   │   ├── kalshi.py
│   │   ├── normalizer.py
│   │   └── resolution.py               → NEW: fetches market resolution outcomes
│   ├── detectors/
│   │   ├── arbitrage.py                 → embedding-based matching
│   │   ├── overround.py
│   │   └── correlation.py              → NEW: logically linked market inconsistency detector
│   ├── rag/
│   │   ├── embedder.py                  → single entry point for all embeddings + Redis cache
│   │   ├── news_ingestion.py
│   │   ├── retriever.py                 → news + similar signal retrieval
│   │   ├── equivalence.py               → LLM contract-equivalence gate for arb pairs (Redis cache)
│   │   └── analyzer.py                  → GPT-4o-mini synthesis with cause taxonomy
│   ├── learning/                        → self-improvement layer
│   │   ├── __init__.py
│   │   ├── outcome_tracker.py           → tracks gap persistence over time
│   │   ├── pattern_extractor.py         → statistical pattern extraction from resolved signals
│   │   ├── calibrator.py               → cause classifier accuracy tracking
│   │   ├── prompt_builder.py           → builds enriched system prompt from learned patterns
│   │   ├── prompt_synthesizer.py       → weekly GPT → prompt_rules for analyst
│   │   └── insights_synthesizer.py     → weekly GPT → insights_briefing for Insights UI
│   ├── worker/
│   │   ├── celery_app.py
│   │   ├── tasks.py
│   │   └── beat_schedule.py
│   └── alembic/
│       ├── env.py
│       └── versions/
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   ├── markets.ts
│   │   │   ├── signals.ts
│   │   │   └── insights.ts             → NEW: insights API client
│   │   ├── components/
│   │   │   ├── SignalCard.tsx
│   │   │   ├── SignalAnalysis.tsx
│   │   │   ├── OutcomeTag.tsx          → NEW: shows resolved outcome on historical signals
│   │   │   ├── CalibrationChart.tsx    → NEW: cause accuracy chart
│   │   │   ├── MarketRow.tsx
│   │   │   ├── PriceChart.tsx
│   │   │   ├── SignalBadge.tsx
│   │   │   └── StatsBar.tsx
│   │   ├── pages/
│   │   │   ├── Dashboard.tsx
│   │   │   ├── Markets.tsx
│   │   │   ├── MarketDetail.tsx
│   │   │   ├── History.tsx
│   │   │   └── Insights.tsx            → NEW: patterns, calibration, system health
│   │   └── hooks/
│   │       ├── useSignals.ts
│   │       └── useWebSocket.ts
├── docker-compose.yml
├── Dockerfile.backend
├── Dockerfile.frontend
├── .env.example
└── README.md
```

---

## System Boundaries

| Folder       | Owns                                                                                     |
| ------------ | ---------------------------------------------------------------------------------------- |
| `api/`       | Route handlers only — no business logic, no DB queries                                   |
| `ingestion/` | Exchange API clients and normalizers — no DB writes                                      |
| `detectors/` | Signal computation — pure functions, no DB writes                                        |
| `rag/`       | All LLM and vector logic — embedder, news, retriever, analyzer                           |
| `learning/`  | Outcome tracking, pattern extraction, calibration, prompt building — returns data only   |
| `worker/`    | Celery tasks — orchestrates all modules, owns ALL DB writes                              |
| `models/`    | SQLAlchemy ORM models only                                                               |
| `schemas/`   | Pydantic request/response schemas only                                                   |

---

## Data Flow

### Ingestion Cycle (every 600 seconds default)

```
Celery Beat → ingest_all
    ↓
fetch_polymarket() + fetch_kalshi() sequentially to avoid rate limits
    ↓
Embed new market questions in batch (capped by EMBEDDINGS_PER_INGEST_LIMIT) → upsert markets with vectors
    ↓
detect_arbitrage() — pgvector cosine similarity matching
detect_overround() — YES + NO > threshold
detect_correlation() — optional (ENABLE_CORRELATION_DETECTION=false by default)
    ↓
check_pair_equivalence() — GPT-4o-mini gate; drop dubious pairs (ENABLE_EQUIVALENCE_CHECK)
pick_best_arb_per_poly() — one arb signal per Polymarket (best quality/gap)
    ↓
Write new signals → analysis_status = 'unrequested' (on_demand) or 'pending' (auto)
    ↓
If ANALYSIS_MODE=auto: enqueue analyze_signal_task for top N gaps (ANALYSIS_MAX_PER_INGEST)
    ↓
WebSocket broadcasts signal_new to clients
```

### Signal Analysis Flow (on-demand default)

```
User expands signal card → POST /signals/{id}/analyze (X-Auth-Token required)
    ↓
If ANALYSIS_MODE=on_demand: run _analyze_signal_async inline in API (skip Celery queue)
If ANALYSIS_MODE=auto: analyze_signal_task via Celery worker
    ↓
Load signal + markets from DB
    ↓
retriever.find_relevant_news() — pgvector on news_articles (last 7 days)
retriever.find_similar_signals() — optional (HISTORICAL_SIGNAL_LIMIT; 0 = skip)
    ↓
learning.prompt_builder.build_system_prompt()
  → loads learned_patterns (category stats + prompt_rules from weekly GPT)
    ↓
GPT-4o-mini synthesizes analysis JSON
    ↓
Update signals.analysis + analysis_status = 'complete'
    ↓
WebSocket broadcasts signal_analyzed (auto mode) or POST returns complete (on_demand)
```

### News Ingestion Cycle (every 15 minutes)

```
Celery Beat → ingest_news
    ↓
Three parallel fetchers — all free, no API cost:
  RSS feeds (feedparser) → Reuters, BBC, Politico, CoinDesk, Fed, NPR
  Guardian API (free key) → full-text articles, 50 per run
  Reddit JSON API (no key) → r/Polymarket, r/Economics, r/politics new posts
    ↓
Deduplicate by URL against DB
    ↓
Batch embed title + summary → bulk insert news_articles
```

### Outcome Tracking Cycle (every hour)

```
Celery Beat → track_outcomes
    ↓
Load signals detected > 1h ago with no 1h outcome recorded
Load signals detected > 4h ago with no 4h outcome recorded
Load signals detected > 24h ago with no 24h outcome recorded
    ↓
For each: fetch current prices from exchange APIs
Compute gap_pct_now = current price gap for that market pair
    ↓
Write signal_outcomes rows: gap_at_1h, gap_at_4h, gap_at_24h
    ↓
Classify persistence:
  closed    → gap_now < 1%
  narrowed  → gap reduced by >50%
  persisted → gap reduced by <50%
  widened   → gap increased
    ↓
Update signals.outcome_status
```

### Market Resolution Cycle (every 6 hours)

```
Celery Beat → fetch_resolutions
    ↓
ingestion/resolution.py queries both exchange APIs
  for markets resolved in last 24h
    ↓
Update markets.resolved_at, markets.resolved_outcome ('yes' or 'no')
    ↓
For resolved markets: find all signals that touched those markets
Update signals.market_resolved_outcome
```

### Pattern Extraction Cycle (weekly, Sunday 2am UTC)

```
Celery Beat → extract_patterns
    ↓
learning/pattern_extractor.py queries resolved signals
  with known outcomes (outcome_status + market_resolved_outcome)
    ↓
Computes per-category statistics:
  - durability rate by category + gap_pct bucket
  - cause classification accuracy by cause type
  - avg gap persistence by hour of day
  - confidence score calibration (predicted vs actual)
    ↓
Upserts learned_patterns table
    ↓
learning/calibrator.py updates cause accuracy scores
```

---

## Database Schema

### `markets`

| Column             | Type         | Notes                                         |
| ------------------ | ------------ | --------------------------------------------- |
| id                 | uuid PK      |                                               |
| exchange           | text         | 'polymarket' or 'kalshi'                      |
| external_id        | text         | Exchange identifier                           |
| slug               | text         |                                               |
| question           | text         |                                               |
| category           | text         | politics / sports / economics / crypto / other|
| embedding          | vector(1536) | text-embedding-3-small                        |
| is_active          | boolean      |                                               |
| resolved_at        | timestamptz  | null until market resolves                    |
| resolved_outcome   | text         | 'yes' or 'no' — null until resolved           |
| created_at         | timestamptz  |                                               |
| updated_at         | timestamptz  |                                               |

Unique: `(exchange, external_id)`
Index: `embedding vector_cosine_ops` HNSW

### `price_snapshots`

| Column      | Type        | Notes              |
| ----------- | ----------- | ------------------ |
| id          | uuid PK     |                    |
| market_id   | uuid FK     |                    |
| yes_price   | numeric     | 0.00 to 1.00       |
| no_price    | numeric     | 0.00 to 1.00       |
| volume_24h  | numeric     | USD                |
| liquidity   | numeric     | USD                |
| captured_at | timestamptz |                    |

Index: `(market_id, captured_at DESC)`

### `signals`

| Column                  | Type        | Notes                                          |
| ----------------------- | ----------- | ---------------------------------------------- |
| id                      | uuid PK     |                                                |
| type                    | text        | 'arb' / 'overround' / 'correlation'            |
| market_a_id             | uuid FK     |                                                |
| market_b_id             | uuid FK     | null for overround                             |
| yes_price_a             | numeric     |                                                |
| yes_price_b             | numeric     | null for overround                             |
| gap_pct                 | numeric     |                                                |
| implied_profit_pct      | numeric     | null for overround                             |
| overpriced_side         | text        | 'yes' or 'no' — overround only                 |
| analysis                | jsonb       | RAG-generated analysis                         |
| analysis_status         | text        | 'pending' / 'processing' / 'complete' / 'failed' |
| outcome_status          | text        | null / 'closed' / 'narrowed' / 'persisted' / 'widened' |
| market_resolved_outcome | text        | 'yes' or 'no' — null until market resolves     |
| detected_at             | timestamptz |                                                |

Index: `(type, detected_at DESC)`

**`signals.analysis` jsonb shape:**
```json
{
  "summary": "Why this gap likely exists in plain English",
  "durability": "durable | noise | uncertain",
  "durability_reason": "Mechanism explanation",
  "cause": "liquidity_imbalance | information_lag | retail_bias | resolution_ambiguity | stale_price | unknown",
  "cause_confidence": 0.82,
  "news_context": [
    {
      "headline": "...",
      "source": "Reuters",
      "relevance": "...",
      "published_at": "2025-06-10T14:30:00Z"
    }
  ],
  "historical_precedent": "Summary of similar past signals and outcomes",
  "confidence": 7
}
```

### `signal_outcomes`

| Column        | Type        | Notes                                          |
| ------------- | ----------- | ---------------------------------------------- |
| id            | uuid PK     |                                                |
| signal_id     | uuid FK     | References signals                             |
| gap_at_1h     | numeric     | gap_pct 1 hour after detection                 |
| gap_at_4h     | numeric     | gap_pct 4 hours after detection                |
| gap_at_24h    | numeric     | gap_pct 24 hours after detection               |
| checked_at_1h | timestamptz |                                                |
| checked_at_4h | timestamptz |                                                |
| checked_at_24h| timestamptz |                                                |

One row per signal. Columns populated incrementally as time passes.

### `news_articles`

| Column       | Type         | Notes                          |
| ------------ | ------------ | ------------------------------ |
| id           | uuid PK      |                                |
| url          | text UNIQUE  |                                |
| title        | text         |                                |
| summary      | text         | First 500 chars                |
| source       | text         |                                |
| category     | text         |                                |
| embedding    | vector(1536) |                                |
| published_at | timestamptz  |                                |
| ingested_at  | timestamptz  |                                |

Index: `embedding vector_cosine_ops` HNSW
Index: `published_at DESC`

### `learned_patterns`

| Column            | Type        | Notes                                                   |
| ----------------- | ----------- | ------------------------------------------------------- |
| id                | uuid PK     |                                                         |
| pattern_type      | text        | 'category_durability' / 'cause_accuracy' / 'hourly_gap' / 'confidence_calibration' |
| category          | text        | Market category this pattern applies to                 |
| cause             | text        | Signal cause this pattern applies to — null for non-cause patterns |
| sample_size       | integer     | Number of resolved signals this was computed from       |
| metric_value      | numeric     | The actual statistic (e.g. 0.78 = 78% durable)         |
| metadata          | jsonb       | Additional breakdown data                               |
| computed_at       | timestamptz |                                                         |

Upserted weekly by `extract_patterns` task.

### `ingestion_runs`

| Column           | Type        | Notes                              |
| ---------------- | ----------- | ---------------------------------- |
| id               | uuid PK     |                                    |
| run_type         | text        | 'markets' / 'news' / 'outcomes' / 'resolutions' / 'patterns' |
| status           | text        | 'running' / 'completed' / 'failed' |
| markets_fetched  | integer     |                                    |
| signals_found    | integer     |                                    |
| articles_fetched | integer     |                                    |
| outcomes_tracked | integer     |                                    |
| error            | text        |                                    |
| started_at       | timestamptz |                                    |
| completed_at     | timestamptz |                                    |

---

## Docker Compose Services

```yaml
services:
  postgres:   PostgreSQL 16 + pgvector extension
  redis:      Redis 7
  backend:    FastAPI — port 8000
  worker:     Celery worker
  beat:       Celery Beat scheduler
  frontend:   Vite dev server — port 5173
```

Init script: `CREATE EXTENSION IF NOT EXISTS vector;`

---

## Configuration

| Variable                   | Default                              | Used In                          |
| -------------------------- | ------------------------------------ | -------------------------------- |
| `DATABASE_URL`             | required                             | database.py, alembic             |
| `REDIS_URL`                | required                             | celery_app.py, embedder.py       |
| `OPENAI_API_KEY`           | required                             | rag/embedder.py, rag/analyzer.py |
| `GUARDIAN_API_KEY`         | required (free at open-platform.theguardian.com) | rag/news_ingestion.py |
| `POLYMARKET_API_BASE`      | `https://gamma-api.polymarket.com`   | ingestion/polymarket.py          |
| `KALSHI_API_BASE`          | `https://api.elections.kalshi.com`   | ingestion/kalshi.py              |
| `KALSHI_API_KEY_ID`        | optional                             | ingestion/kalshi_auth.py         |
| `KALSHI_PRIVATE_KEY_PATH`  | optional (PEM file path)             | ingestion/kalshi_auth.py         |
| `ARB_THRESHOLD_PCT`        | `5.0`                                | detectors/arbitrage.py           |
| `OVERROUND_THRESHOLD_PCT`  | `5.0`                                | detectors/overround.py           |
| `CORRELATION_THRESHOLD_PCT`| `10.0`                               | detectors/correlation.py         |
| `MARKET_MATCH_SIMILARITY`  | `0.85`                               | rag/retriever.py                 |
| `ARB_MATCHES_PER_POLY`     | `3`                                  | worker/tasks.py                  |
| `NEWS_RETRIEVAL_LIMIT`     | `3`                                  | rag/retriever.py                 |
| `HISTORICAL_SIGNAL_LIMIT`  | `0` (skip similar-signal RAG)      | rag/retriever.py                 |
| `INGESTION_INTERVAL_SECS`  | `600`                                | worker/beat_schedule.py          |
| `EMBEDDINGS_PER_INGEST_LIMIT` | `500` (`0` = no cap)            | worker/tasks.py                  |
| `ENABLE_CORRELATION_DETECTION` | `false`                          | worker/tasks.py                  |
| `ANALYZE_SIGNAL_TYPES`     | `arb`                                | worker/tasks.py                  |
| `ANALYSIS_MODE`            | `on_demand` (`auto` = enqueue on ingest) | worker/tasks.py, api/signals.py |
| `ANALYSIS_MAX_PER_INGEST`  | `5`                                  | worker/tasks.py                  |
| `ANALYSIS_MAX_TOKENS`      | `300`                                | rag/analyzer.py                  |
| `ENABLE_EQUIVALENCE_CHECK` | `true`                               | rag/equivalence.py               |
| `EQUIVALENCE_DROP_QUALITIES` | `dubious`                          | rag/equivalence.py               |
| `PROMPT_SYNTHESIS_ENABLED` | `true`                               | learning/prompt_synthesizer.py   |
| `INSIGHTS_BRIEFING_ENABLED`| `true`                               | learning/insights_synthesizer.py |
| `WS_AUTH_TOKEN`            | required for WS + analyze auth       | api/websocket.py, api/auth.py  |
| `NEWS_INTERVAL_SECS`       | `900`                                | worker/beat_schedule.py          |
| `OUTCOME_INTERVAL_SECS`    | `3600`                               | worker/beat_schedule.py          |
| `RESOLUTION_INTERVAL_SECS` | `21600`                              | worker/beat_schedule.py          |
| `CORS_ORIGINS`             | `http://localhost:5173`              | main.py                          |
| `EMBEDDING_CACHE_TTL`      | `604800` (7 days)                    | rag/embedder.py                  |

---

## Improvements Over Initial Design

| Area                   | Initial Design                    | Improved Design                               |
| ---------------------- | --------------------------------- | --------------------------------------------- |
| Market matching        | Slug keyword heuristic            | pgvector cosine similarity — semantically accurate |
| Signal analysis        | Static LLM prompt                 | Dynamic prompt enriched with learned patterns |
| Historical retrieval   | Returns past signals only         | Returns past signals with known outcomes      |
| Cause classification   | Freeform LLM output               | Fixed taxonomy + calibration tracking         |
| Feedback loop          | None                              | Outcome tracking → pattern extraction → prompt evolution |
| Embedding calls        | No caching                        | Redis cache with 24h TTL — avoids re-embedding known texts |
| Signal types           | arb + overround only              | arb + overround + correlation                 |
| Market resolution      | Not tracked                       | Ingested from both exchanges every 6 hours    |
| Insights visibility    | No UI                             | Insights page + weekly AI briefing (`GET /insights/briefing`) |
| Analysis trigger       | Auto on every new signal          | On-demand by default (expand card); auto mode optional        |
| Arb pair quality       | Embedding match only              | LLM equivalence gate + match_quality badge in UI              |
| Feed noise             | All signal types on dashboard     | Dashboard arb-only; correlation off by default                |
| API auth               | None                              | `X-Auth-Token` on `POST /signals/{id}/analyze`; WS `?token=`  |

---

## Invariants

- API routes contain no business logic
- Detectors are pure functions — never write to DB
- `learning/` modules return data only — never write to DB
- All DB writes happen in `worker/tasks.py`
- `rag/embedder.py` is the only module that calls OpenAI embeddings
- `rag/equivalence.py` and `learning/*_synthesizer.py` also call GPT-4o-mini (ingest gate + weekly jobs)
- Redis embedding cache checked before every OpenAI embedding call
- Equivalence results cached in Redis (7 days) per market pair
- Embedding dimension is always 1536
- `signals.analysis_status` values include `unrequested` (on_demand, not yet analyzed), `pending`, `processing`, `complete`, `failed`, `skipped`
- News articles older than 7 days never retrieved for signal context
- Pattern extraction only runs on signals with both `outcome_status` AND `market_resolved_outcome` populated — never on incomplete data
- `learned_patterns` are read-only from all modules except `worker/tasks.py`
- All prices stored as 0.00–1.00 decimals
- All async DB sessions use `async with`
