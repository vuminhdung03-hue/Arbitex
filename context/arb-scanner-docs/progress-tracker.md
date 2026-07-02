# Progress Tracker

Update this file after every completed feature. Any AI agent reading this should immediately know what is done, what is in progress, and what is next.

---

## Current Status

**Phase:** Phase 7 — Dashboard (complete) + post-build enhancements
**Last completed:** Post-Phase 7 — cost controls, equivalence gate, on-demand analysis, Insights AI briefing
**Next:** —

---

## Progress

### Phase 1 — Foundation
- [x] 01 Docker Compose + Project Scaffold
- [x] 02 Database Schema + Migrations
- [x] 03 Celery Worker + Beat

### Phase 2 — Market Ingestion
- [x] 04 Polymarket + Kalshi Ingestion
- [x] 05 Market Embeddings + Redis Cache

### Phase 3 — Signal Detection
- [x] 06 Arbitrage Detector (Embedding-Based)
- [x] 07 Overround Detector
- [x] 08 Correlation Detector

### Phase 4 — RAG Pipeline
- [x] 09 News Ingestion + Embedding
- [x] 10 RAG Retriever
- [x] 11 Signal Analyzer + Cause Taxonomy
- [x] 12 Analysis Task + Learned Prompt Enrichment

### Phase 5 — Outcome Tracking + Self-Improvement
- [x] 13 Outcome Tracker
- [x] 14 Market Resolution Ingestion
- [x] 15 Pattern Extractor + Calibrator

### Phase 6 — API Layer
- [x] 16 Markets + Signals + Insights API
- [x] 17 WebSocket Signal Stream

### Phase 7 — Dashboard
- [x] 18 Dashboard + Stats Bar
- [x] 19 Live Signal Feed + Analysis Panels
- [x] 20 Markets Page + Price Chart
- [x] 21 Insights Page
- [x] 22 History Page

---

## Decisions Made During Build

- Feature 01 includes a minimal Celery stub (`backend/worker/celery_app.py`) so worker and beat containers start before Feature 03.
- Feature 01 includes a minimal Vite shell so verify step 5 (`curl :5173`) passes before Feature 18.
- **Post-Phase 7 (2026-07):** Dashboard feed is arb-only; correlation detection off by default (`ENABLE_CORRELATION_DETECTION=false`). One arb per Polymarket (`pick_best_arb_per_poly`). LLM equivalence gate (`backend/rag/equivalence.py`) drops dubious cross-exchange pairs before persist. Analysis is on-demand by default (`ANALYSIS_MODE=on_demand`) — expand card triggers inline `POST /signals/{id}/analyze` (no Celery queue). Weekly GPT: `prompt_rules` (analyst system prompt) + `insights_briefing` (Insights UI). Auth: `X-Auth-Token` header on analyze endpoint (same value as `WS_AUTH_TOKEN`). Docker API service is named `backend`, not `api`.

---

## Notes

- Feature 01 verify gate passed (2026-07-01): all 6 containers running, `/health` ok, `vector` + `uuid-ossp` extensions installed, frontend serves HTML.
- Feature 02 verify gate: run `./scripts/verify-feature-02.sh` — Alembic auto-migrate on startup, 7 tables, HNSW indexes, idempotent restarts.
- Feature 03 verify gate: run `./scripts/verify-feature-03.sh` — 5 tasks registered, beat fires ingest-markets, worker logs stub execution, Redis result keys.
- Feature 04 verify gate: run `./scripts/verify-feature-04.sh` — both exchanges in DB, snapshots double on second run, ingestion_run completed.
- Feature 04 uses sequential exchange fetches and a 300s ingestion interval to avoid rate limits on full Polymarket + Kalshi catalog ingestion.
- Feature 05 clears embeddings when a market question changes so edited questions are re-embedded on the next ingest.
- Feature 05 verify gate passed (2026-07-01): seeds 5 markets, embedder + Redis cache, `ingest_all` orchestration via `VERIFY_SKIP_MARKET_FETCH`, 1536-dim vectors (~1-2 min). Production ingest embeds up to `EMBEDDINGS_PER_INGEST_LIMIT` (default 5000) per cycle until backfill completes.
- Feature 06 uses batched LATERAL pgvector join (one query per cycle) for cross-exchange matching; pure gap scoring in `detectors/arbitrage.py`; dedup by pair within 30 min.
- Feature 06 verify gate: run `./scripts/verify-feature-06.sh` — seeds matched pair + decoy, embeds, detects 15% gap arb, dedup, `ingest_all` orchestration (~1-2 min).
- Feature 07 uses SQL prefilter (`DISTINCT ON` latest snapshot) before pure `detect_overround()`; dedup per `market_a_id` within 30 min; `signals_found` sums arb + overround.
- Feature 07 verify gate: run `./scripts/verify-feature-07.sh` — seeds overround + fair market, no OpenAI (~30s).
- Feature 08 uses batched same-exchange LATERAL pgvector (polymarket + kalshi); `CORRELATION_SIMILARITY=0.70`; liquidity gate requires volume ≥ 100 on both markets in pair; dedup by unordered pair within 30 min; `signals_found` sums all three detectors.
- Feature 08 verify gate: run `./scripts/verify-feature-08.sh` — seeds hit/gap/vol decoys, embeds, 15% gap correlation, dedup, `ingest_all` orchestration (~1-2 min).
- Feature 09 uses RSS + Guardian + Reddit (via subreddit RSS; .json blocked since 2026) in `backend/rag/news_ingestion.py`; URL dedup in fetch + before insert; overlap guard + beat expires on `ingest_news`.
- Feature 09 verify gate: run `./scripts/verify-feature-09.sh` — live network fetch, 50+ articles, embeddings, dedup on second run (~1-2 min). Requires real `OPENAI_API_KEY` and `GUARDIAN_API_KEY`.
- Feature 10 adds `find_relevant_news()` + `find_similar_signals()` to `backend/rag/retriever.py`; 7-day news window; completed signals only; `hnsw.ef_search=40`.
- Feature 10 verify gate: run `./scripts/verify-feature-10.sh` — seeds articles/signals, embedding retrieval checks (~30s). Requires real `OPENAI_API_KEY`.
- Feature 11 adds `backend/rag/analyzer.py` — GPT-4o-mini JSON analysis, six-cause taxonomy, `AnalysisError` on validation failure; optional `system_prompt` for F12.
- Feature 11 verify gate: run `./scripts/verify-feature-11.sh` — no-news, with-news, with-past-signal LLM contract checks (~30-60s). Requires real `OPENAI_API_KEY`.
- Feature 12 adds `analyze_signal_task` Celery orchestration + `backend/learning/prompt_builder.py`; reuses `market_a.embedding` for RAG retrieval; enqueues analysis after `ingest_all` commit (enqueue errors do not fail ingestion); claim via `processing` status prevents duplicate LLM calls; exhausted Celery retries mark `failed`; WebSocket broadcast deferred to F17.
- Feature 12 verify gate: run `./scripts/verify-feature-12.sh` — task registration, end-to-end analysis persist, learned prompt enrichment, failed-status handling (~30-60s). Requires real `OPENAI_API_KEY`.
- Feature 13 adds `backend/learning/outcome_tracker.py` — hourly gap checks at 1h/4h/24h for arb/correlation signals; reads `market_latest_prices` (no live HTTP); `classify_outcome()` pure function; worker upserts `signal_outcomes` and sets `signals.outcome_status` after 24h window; overlap guard on `outcomes` ingestion runs.
- Feature 13 verify gate: run `./scripts/verify-feature-13.sh` — seeds aged signals, runs `track_outcomes`, checks window columns + classification + overround skip (~15s). No OpenAI required.
- Feature 14 adds `backend/ingestion/resolution.py` — Polymarket `closed=true` + Kalshi `status=settled` fetchers; `MarketResolution` dataclass; worker `_apply_resolutions()` updates `markets.resolved_*`, sets `is_active=false`, propagates `signals.market_resolved_outcome` (first-null wins); overlap guard on `resolutions` runs.
- Feature 14 verify gate: run `./scripts/verify-feature-14.sh` — fixture resolutions, idempotency + conflict checks, live fetch orchestration (~15-60s). No OpenAI required.
- Feature 15 adds `pattern_extractor.py` + `calibrator.py` — aggregates eligible signals (both outcome fields + complete analysis); category_durability, cause_accuracy, hourly_gap, confidence_calibration; cause accuracy cross-checks LLM durability vs observed gap; <50 eligible completes with warning; weekly upsert into `learned_patterns`.
- Feature 15 verify gate: run `./scripts/verify-feature-15.sh` — seeds 55 signals, pattern metrics, idempotent upsert, prompt enrichment, low-signal graceful skip (~60s). No OpenAI required.
- Feature 16 adds `backend/api/markets.py`, `signals.py`, `insights.py` + Pydantic schemas — paginated markets (joined with `market_latest_prices`), signals with nested markets + parsed analysis, history filters, insights patterns/calibration/system health; query helpers co-located in router modules.
- Feature 16 verify gate: run `./scripts/verify-feature-16.sh` — seeds fixture data, curl + jq checks for all REST endpoints (~15s). No OpenAI required.
- Feature 17 adds `backend/ws/pubsub.py` (Redis pub/sub bridge), `backend/api/ws_manager.py`, `backend/api/websocket.py`, `backend/signal_serializer.py` (shared with F16 signals API); worker publishes `signal_new` after ingest + `signal_analyzed` on complete analysis; backend lifespan subscribes and fans out to WS clients.
- Feature 17 verify gate: run `./scripts/verify-feature-17.sh` — WS connect/fanout, worker→Redis→WS bridge, optional OpenAI E2E for `signal_analyzed` (~25-90s).
- Feature 18 adds React dashboard scaffold — Tailwind tokens, `react-router-dom`, API clients, Navbar with live indicator, StatsBar (4 cards polling every 30s). Stats use calendar-day UTC via `/signals/history`; stub routes for Markets/History/Insights.
- Feature 18 verify gate: run `./scripts/verify-feature-18.sh` — seeds fixture data, API stat contract checks, frontend serves (~30s). Manual: live indicator tick + 30s poll in browser.
- Feature 19 adds live signal feed — `useWebSocket` + `useSignals` (App-level WS, 30s REST fallback), `SignalCard`/`SignalAnalysis`, badge components, `VITE_WS_AUTH_TOKEN`; OutcomeTag built but not shown on Dashboard.
- Feature 19 verify gate: run `./scripts/verify-feature-19.sh` — seeded signals API contract, WS auth, source files (~30s). Manual: expand cards, skeleton→analysis, reconnect.
- Feature 20 adds Markets page — server-side exchange/category filters + pagination, client-side search on current page, `MarketRow`, `MarketDetail` with Recharts YES price chart (160px).
- Feature 20 verify gate: run `./scripts/verify-feature-20.sh` — market list filters, detail price_history, source files (~30s). Manual: UI filter/search/click-through.
- Feature 21 adds Insights page — pattern library table, cause calibration chart (n≥5 per cause), pipeline health with RunStatusDot; skeleton loaders, per-section empty states.
- Feature 21 verify gate: run `./scripts/verify-feature-21.sh` — patterns/calibration/system API contracts, 5 run types (~25s). Manual: /insights UI check.
- Feature 22 adds History page — type/outcome/date filters, paginated `/signals/history`, expandable rows with SignalAnalysis + OutcomeTag; shared `signalQuestion()` helper.
- Feature 22 verify gate: run `./scripts/verify-feature-22.sh` — history filter API checks, restarts worker+beat (~25s). Manual: /history UI check.
- **Phase 7 complete** — all 5 dashboard pages (F18–F22) implemented.
- **Post-Phase 7 enhancements** — see Decisions Made During Build above. Key files: `equivalence.py`, `insights_synthesizer.py`, `prompt_synthesizer.py`, `api/auth.py`, `SignalPriceGap.tsx`, `MatchQualityBadge.tsx`. Cost defaults: `ARB_THRESHOLD_PCT=5`, `INGESTION_INTERVAL_SECS=600`, `EMBEDDINGS_PER_INGEST_LIMIT=500`, `HISTORICAL_SIGNAL_LIMIT=0`, `ANALYSIS_MAX_TOKENS=300`.
- Run `./scripts/verify-feature-01.sh` to re-verify after changes.
- **Warning:** `scripts/verify-feature-21.sh` TRUNCATEs markets/signals/ingestion_runs — do not run against live dev data without intent.
