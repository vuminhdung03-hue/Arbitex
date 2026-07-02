# Arbitex

Real-time prediction market arbitrage and inefficiency scanner with LLM-powered signal analysis and a self-improving feedback loop.

Arbitex ingests live market data from Polymarket and Kalshi, detects cross-exchange arbitrage, overround, and correlation signals, retrieves relevant news via RAG, and generates structured analysis with GPT-4o-mini. Every resolved signal feeds back into a learned-pattern library that improves future analysis.

## Stack

- **Backend:** FastAPI, SQLAlchemy (async), Celery + Redis, PostgreSQL + pgvector
- **Frontend:** React, TypeScript, Vite, Tailwind
- **LLM:** OpenAI (embeddings + GPT-4o-mini)

## Quick start

```bash
cp .env.example .env
# fill in OPENAI_API_KEY, GUARDIAN_API_KEY, and (optionally) Kalshi auth

docker compose up --build
```

- Backend: http://localhost:8000 (`/health`, `/docs`)
- Frontend: http://localhost:5173

Migrations run automatically on backend startup via Alembic.

## Required environment variables

See [.env.example](.env.example) for the full list with defaults. At minimum you need:

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Embeddings + signal analysis |
| `GUARDIAN_API_KEY` | Free news source ([open-platform.theguardian.com](https://open-platform.theguardian.com)) |
| `DATABASE_URL` / `REDIS_URL` | Preconfigured for the Docker Compose stack |

Kalshi RSA auth (`KALSHI_API_KEY_ID` / `KALSHI_PRIVATE_KEY_PATH`) is optional — unauthenticated requests work at a lower rate limit.

## How it works

1. **Ingest** — Polymarket + Kalshi markets pulled every 10 minutes, embedded, cached in Redis, stored in pgvector.
2. **Match & detect** — cross-exchange markets matched by embedding similarity; arbitrage, overround, and correlation detectors flag pricing gaps.
3. **Analyze** — on expanding a signal, RAG retrieves relevant news + similar past signals, GPT-4o-mini classifies cause and durability.
4. **Track & learn** — each signal's gap is re-measured at 1h/4h/24h; weekly pattern extraction turns resolved outcomes into statistics that enrich future analysis prompts.

Full architecture, API reference, and data model: [context/arb-scanner-docs/](context/arb-scanner-docs/).

## Project layout

```
backend/        FastAPI app, detectors, ingestion, RAG, learning loop, Celery workers
frontend/       React dashboard
alembic/        Database migrations
context/        Architecture and design docs
scripts/        Per-feature verification scripts (build history)
```

## Scope

Out of scope: order execution, real user accounts, alerting, LLM fine-tuning, mobile app, cloud/k8s deployment. See [project-overview.md](context/arb-scanner-docs/project-overview.md) for the full list.
