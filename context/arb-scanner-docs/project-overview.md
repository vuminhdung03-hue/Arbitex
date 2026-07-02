# Project Overview

## About the Project

Arbitex is a real-time prediction market arbitrage and inefficiency scanner with LLM-powered signal analysis and a self-improving feedback loop. It ingests live market data from Polymarket and Kalshi, detects three types of pricing inefficiencies (cross-exchange arbitrage, overround, and correlated market inconsistencies), retrieves relevant news context via RAG, generates structured signal analysis using GPT-4o-mini, and continuously improves its analysis quality by tracking whether past predictions were correct.

The system learns. Every resolved signal feeds back into a pattern library that enriches future LLM prompts with category-level statistics — so the analysis gets more accurate and grounded the longer the system runs.

---

## The Problem It Solves

Prediction markets are still inefficient. The same event is often priced differently across exchanges. Most traders have no tooling to spot these gaps in real time, no way to quickly understand why a gap exists, and no systematic way to know which signals are worth acting on vs. noise.

Arbitex surfaces the gaps continuously, immediately layers on context (news, cause classification, historical precedent), tracks whether each prediction was correct, and feeds that ground truth back into future analysis. The system does the research and improves from its own history.

---

## Pages / Endpoints

```
Backend API
GET  /markets               → All tracked markets with latest prices
GET  /markets/{id}          → Single market + price history + associated signals
GET  /signals               → Latest signals with full analysis + outcomes
GET  /signals/{id}          → Single signal with nested markets
POST /signals/{id}/analyze  → Request/trigger analysis (X-Auth-Token header; inline when on_demand)
GET  /signals/history       → Historical signals with filters
GET  /insights/patterns     → Learned statistical patterns
GET  /insights/calibration  → Cause classifier accuracy scores
GET  /insights/briefing     → Weekly GPT plain-English briefing (insights_briefing)
GET  /insights/system       → Ingestion run health summary
GET  /health                → Service health check
WS   /ws/signals            → Live signal stream + analysis updates

Frontend
/                           → Dashboard: live signals, stats bar
/markets                    → Market list with filters
/markets/{id}               → Market detail + price chart
/history                    → Historical signal log
/insights                   → AI briefing, pattern library, calibration chart, system health
```

---

## Core User Flow

### Data Ingestion (every 600 seconds default)
Polymarket and Kalshi fetched sequentially. New market questions embedded via OpenAI text-embedding-3-small (capped per cycle by `EMBEDDINGS_PER_INGEST_LIMIT`), cached in Redis (7-day TTL), stored in pgvector.

### Market Matching (embedding-based)
Cross-exchange matching uses cosine similarity between question embeddings. Up to `ARB_MATCHES_PER_POLY` Kalshi candidates per Polymarket; `pick_best_arb_per_poly()` keeps one arb per Poly (exact > similar > gap). Optional LLM equivalence gate drops dubious pairs before persist.

### Signal Detection (three detectors; dashboard shows arb only)
- **Arbitrage:** Same event priced differently across exchanges — gap above `ARB_THRESHOLD_PCT` (default 5%)
- **Overround:** YES + NO prices sum to more than 100% + threshold
- **Correlation:** Same-exchange similar markets — **disabled by default** (`ENABLE_CORRELATION_DETECTION=false`)

### Signal Analysis (on-demand by default)
Triggered when user expands a signal card (`ANALYSIS_MODE=on_demand`). Runs inline in API (~5–10s), not via Celery queue.
1. RAG retrieves relevant news (`NEWS_RETRIEVAL_LIMIT`, default 3)
2. Optional similar historical signals (`HISTORICAL_SIGNAL_LIMIT`; 0 = skip)
3. `prompt_builder` loads learned patterns + weekly `prompt_rules`
4. GPT-4o-mini returns structured analysis JSON

Set `ANALYSIS_MODE=auto` to enqueue analysis on ingest (capped by `ANALYSIS_MAX_PER_INGEST`).

### News Ingestion (every 15 minutes)
Three free sources: RSS feeds, Guardian API, Reddit RSS. Articles embedded and stored in pgvector for retrieval.

### Outcome Tracking (every hour)
For each signal, fetch current prices at 1h / 4h / 24h after detection. Classify as closed / narrowed / persisted / widened. This is the ground truth.

### Market Resolution (every 6 hours)
Fetch resolved market outcomes from both exchanges. Match to signals. Record which exchange's price was closer to the actual outcome.

### Pattern Extraction (weekly)
Analyze all resolved signals with known outcomes. Extract statistical patterns; optionally run two GPT calls: `prompt_rules` (analyst system prompt) and `insights_briefing` (Insights dashboard). Write to `learned_patterns` table.

---

## Self-Improvement Mechanism

The feedback loop works in four steps:

1. **Detect** — signal found, LLM analyzes and classifies cause + durability
2. **Track** — gap monitored at 1h/4h/24h to see if prediction was correct
3. **Learn** — weekly extraction builds statistical patterns from resolved signals
4. **Improve** — next signal's system prompt is enriched with "in politics markets, arb gaps >4% are durable 71% of the time" — grounding the LLM in actual data

This is not fine-tuning. It is statistical prompt enrichment — appropriate for the data volume and fully explainable.

---

## Data Architecture

| Table              | Purpose                                         |
| ------------------ | ----------------------------------------------- |
| `markets`          | Canonical market records with embeddings        |
| `price_snapshots`  | Time-series prices per market per cycle         |
| `signals`          | Detected signals with analysis + outcome fields |
| `signal_outcomes`  | Gap at 1h/4h/24h per signal                     |
| `news_articles`    | Ingested articles with embeddings               |
| `learned_patterns` | Extracted statistical patterns                  |
| `ingestion_runs`   | Audit log for all pipeline runs                 |

---

## Features In Scope

- Polymarket and Kalshi live ingestion
- Embedding-based cross-exchange market matching (pgvector)
- Redis embedding cache — avoids re-embedding known texts
- Arbitrage, overround, and correlation signal detection (correlation off by default; dashboard arb-only)
- LLM contract-equivalence gate for cross-exchange arb pairs
- On-demand signal analysis (expand card) with optional auto mode on ingest
- Insights AI weekly briefing (`GET /insights/briefing`)
- Token auth on analyze endpoint + WebSocket (`WS_AUTH_TOKEN` / `VITE_WS_AUTH_TOKEN`)
- RSS + Guardian + Reddit ingestion with embedding storage — all free
- RAG retrieval: relevant news + similar historical signals with outcomes
- Fixed cause taxonomy: 6 types with confidence score
- Dynamic system prompt enriched with learned patterns
- Signal outcome tracking: 1h / 4h / 24h gap persistence
- Market resolution ingestion from both exchanges
- Weekly pattern extraction and cause calibration
- FastAPI REST API with full typed responses
- WebSocket live streaming: signal_new + signal_analyzed messages
- React dashboard with live signal feed and expandable analysis panels
- OutcomeTag on resolved signals
- Insights page: pattern library, calibration chart, system health
- Docker Compose full stack packaging

---

## Features Out of Scope

- Order execution or trade placement
- Full user accounts / login (dev token auth only for WS + analyze)
- Email or push alerts
- Fine-tuning any LLM
- Manifold Markets integration (Phase 2)
- Mobile app
- Kubernetes or cloud deployment

---

## Target Audience

Engineers and technical interviewers evaluating: backend infrastructure, async pipeline design, RAG system architecture, feedback loop design, and domain knowledge of prediction markets and algorithmic trading.
