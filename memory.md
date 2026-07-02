# Memory — Performance Phases 0–2, News, Close Dates, Review Fixes

Last updated: 2026-07-02

## What was built

**Performance Phases 0–2 (deployed)**

- `backend/worker/tasks.py` — ingest/analyze perf logs (`[tasks/ingest_all/perf]`, `[tasks/arb_detect/perf]`, `[tasks/analyze_signal/perf]`); equivalence after `pick_best_arb_per_poly`; borderline LLM skip via `EQUIVALENCE_SKIP_LLM_ABOVE`; `closes_at` on market upsert
- `backend/rag/retriever.py` — cross-exchange matches return similarity; configurable `HNSW_EF_SEARCH` (default 32); bound `:ef` param for `hnsw.ef_search`
- `backend/worker/celery_app.py` — `ingest` vs `default` task queues
- `docker-compose.yml` — split `worker` (default) + `worker-ingest` (ingest queue)
- `alembic/versions/004_partial_markets_hnsw.py` — partial HNSW index `WHERE is_active AND embedding IS NOT NULL`
- `frontend/src/hooks/useSignals.ts` — skip 30s REST poll when WS connected; refetch on tab visibility change

**News ingestion expansion**

- `backend/rag/news_ingestion.py` — 7-day window (`NEWS_ARTICLE_MAX_AGE_HOURS=168`); more RSS feeds (The Hill, BBC Business, CBS); more Reddit subs; configurable per-source limits
- `backend/config.py` — `NEWS_RSS_LIMIT`, `NEWS_GUARDIAN_PAGE_SIZE`, `NEWS_REDDIT_LIMIT`; `EMBEDDINGS_PER_INGEST_LIMIT=100`

**Market close dates on signal cards**

- `backend/models/market.py` — `closes_at` column
- `alembic/versions/005_market_closes_at.py`
- `backend/ingestion/normalizer.py` — `parse_market_timestamp()`; `closes_at` on `NormalizedMarket`
- `backend/ingestion/polymarket.py` — `endDate` / `endDateIso`
- `backend/ingestion/kalshi.py` — `close_time` / expiration fields
- `backend/schemas/market.py`, `signal_serializer.py`, `api/markets.py` — `closes_at` on API
- `frontend/src/components/signals/SignalCard.tsx` — `SignalCloseDates` (Poly/Kalshi close labels)
- `frontend/src/api/client.ts` — `formatMarketClose()`, `exchangeShortName()`
- Backfill completed: ~63k markets with `closes_at` populated

**Review hardening (manual review — no git repo for automated Bugbot/Security)**

- `backend/api/signals.py` — on-demand analyze: claim → background `asyncio` task → return `processing` (no HTTP timeout); `_schedule_analyze(claimed=True)`
- `backend/worker/tasks.py` — `_analyze_signal_async(..., claimed=False)`; stale ingest threshold 10 min (was 30)
- `backend/api/auth.py` — `verify_analyze_request` with optional `ANALYSIS_AUTH_TOKEN`, rate limit (`ANALYZE_RATE_LIMIT=10`/min/IP)
- `backend/main.py` — alembic startup retry on transient version-row race
- `frontend/src/api/client.ts` — `VITE_ANALYSIS_AUTH_TOKEN` for analyze (falls back to WS token)

## Decisions made

- **Equivalence after `pick_best_arb_per_poly`** — fewer GPT calls; high-similarity pairs (≥0.92) skip LLM
- **Celery queue split** — ingest tasks on `worker-ingest`, analysis/outcomes on `worker`
- **Partial HNSW index** — only active embedded markets indexed
- **News count in Insights** shows **new inserts per run**, not total corpus (~400+ articles in DB)
- **RSS + Guardian API + Reddit RSS** for news — no paid news API
- **`closes_at` is trading/resolution deadline**, distinct from `detected_at` (signal time) and `resolved_outcome`
- **On-demand analyze is fire-and-forget in API process** — frontend polls; avoids Celery queue wait AND HTTP timeout
- **Docker service name is `backend`** not `api`; use `docker compose up -d` (not `restart`) to reload `.env`
- **No git repo** in workspace — automated Bugbot/Security subagents need natural-language diff fallback

## Problems solved

- Backend startup failed on alembic race during dev reload — retry in `run_migrations()`
- Stuck `ingestion_runs` with `status=running` blocked all ingests — cleared manually; threshold lowered to 10 min
- News ingest showing "2" in Insights — was new inserts per cycle after dedup, not total pool
- Signal cards missing close dates — full pipeline added + backfill ingest
- Review: inline analyze HTTP timeout, analyze token abuse, HNSW f-string SQL, stale signal metadata

## Current state

**Working:**
- Phases 0–2 deployed; migration 004 + 005 applied
- `worker-ingest` on ingest queue, `worker` on default queue
- ~63k markets with `closes_at`; signal cards show close dates after refresh
- News corpus ~400+ articles; steady-state ingest adds 0–10 new/run
- On-demand analysis: POST returns `processing`, background task completes, WS/poll updates card
- Analyze endpoint: rate-limited + optional separate `ANALYSIS_AUTH_TOKEN`

**Partial / data-dependent:**
- Insights AI briefing empty until weekly `extract_patterns` with ≥50 resolved signals
- Some Kalshi combo markets lack tradeable prices → no `closes_at` (expected; not in arb feed)
- `GET /signals` still open (read-only); analyze is the protected/rate-limited endpoint

**Ops:**
```bash
docker compose up -d worker worker-ingest beat backend frontend
docker compose logs worker-ingest --tail=50 | grep perf   # ingest timings
```

**Env (no secrets):**
- `ANALYSIS_MODE=on_demand`, `ENABLE_CORRELATION_DETECTION=false`, `ANALYZE_SIGNAL_TYPES=arb`
- `EMBEDDINGS_PER_INGEST_LIMIT=100`, `EMBED_MIN_VOLUME=100`, `HNSW_EF_SEARCH=32`
- `WS_AUTH_TOKEN` / `VITE_WS_AUTH_TOKEN` must match for WS; optional `ANALYSIS_AUTH_TOKEN` / `VITE_ANALYSIS_AUTH_TOKEN` for analyze
- `ANALYZE_RATE_LIMIT=10`, `ANALYZE_RATE_WINDOW_SECS=60`

## Next session starts with

Run `/remember restore`, then:

1. `docker compose up -d worker worker-ingest beat backend frontend`
2. Confirm signal cards show close dates; expand card → analysis completes via poll (not stuck)
3. Check `docker compose logs worker-ingest | grep perf` after an ingest cycle

Optional if requested: full article text (lazy fetch at analyze time), `NEWS_RETRIEVAL_LIMIT` bump, git init + commit, hybrid auto-analyze for high-gap signals.

## Open questions

- Git init and commit all post-Phase 7 + performance + close-date work
- Full article body ingestion (trafilatura lazy fetch at analyze time)
- Production auth beyond dev tokens (proper session/JWT)
- Whether to label Insights news count as "new" vs total corpus
