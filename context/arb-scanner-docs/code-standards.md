# Code Standards

Implementation rules and conventions for the entire project. Follow these in every session without exception. These rules prevent pattern drift across sessions.

---

## Engineering Mindset

- **Think before implementing** — understand what is being built and why before writing a single line
- **Read context files first** — never assume, always verify against architecture.md and project-overview.md
- **Scope is sacred** — only build what the current feature requires
- **Every feature must be testable** — if it cannot be verified immediately after implementation, it is incomplete
- **Clean over clever** — simple readable code is always preferred over clever abstractions
- **One thing at a time** — complete one feature fully before touching the next
- **Failures are expected** — wrap all Celery tasks and HTTP calls in try/except, log failures, never let one failure crash the worker

---

## Python

- Python 3.12 throughout
- Type hints on every function — parameters and return types
- Never use `Any` from typing — use specific types or `Unknown` and narrow
- `async`/`await` throughout — never use blocking calls in async functions
- Use `dataclasses` or Pydantic models for structured data — never raw dicts
- `black` formatting, `ruff` linting — follow their defaults
- All environment config via `config.py` BaseSettings — never `os.environ.get()` directly in business logic

---

## FastAPI Conventions

```python
# api/signals.py

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from backend.database import get_session
from backend.schemas.signal import SignalResponse, SignalListResponse

router = APIRouter(prefix="/signals", tags=["signals"])

@router.get("/", response_model=SignalListResponse)
async def list_signals(
    type: str | None = Query(None, description="Filter by signal type: arb or overround"),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    session: AsyncSession = Depends(get_session),
) -> SignalListResponse:
    try:
        # query and return
        pass
    except Exception as e:
        logger.error("[signals/list] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")
```

- Every route has a try/except
- Every route validates query parameters via FastAPI's type system
- Errors logged with route path as prefix: `[signals/list]`
- Always use `response_model` on every route
- Route handlers contain no business logic — delegate to query functions
- No raw SQL in route handlers — use SQLAlchemy query functions

---

## SQLAlchemy Async Pattern

```python
# Correct — use async session
async with async_session() as session:
    result = await session.execute(
        select(Signal).where(Signal.type == "arb").order_by(Signal.detected_at.desc()).limit(50)
    )
    signals = result.scalars().all()

# Correct — always commit mutations
async with async_session() as session:
    session.add(snapshot)
    await session.commit()
    await session.refresh(snapshot)
```

- Always use `async with` — never leave sessions open
- Never use synchronous SQLAlchemy in async context
- Always commit after mutations — never leave uncommitted writes

---

## Celery Task Pattern

```python
# worker/tasks.py

from worker.celery_app import celery_app
import logging

logger = logging.getLogger(__name__)

@celery_app.task(bind=True, max_retries=3)
def ingest_all(self) -> None:
    try:
        # create ingestion_run record
        # fetch both exchanges
        # run detectors
        # write results
        # update ingestion_run to completed
    except Exception as exc:
        logger.error("[tasks/ingest_all] %s", exc)
        # update ingestion_run to failed
        raise self.retry(exc=exc, countdown=30)
```

- Every task has a try/except
- Every task updates `ingestion_run` status — never leave a run stuck in 'running'
- Retry with exponential backoff on transient failures — max 3 retries
- Log with task name as prefix: `[tasks/ingest_all]`

---

## Ingestion Client Pattern

```python
# ingestion/polymarket.py

import httpx
from ingestion.normalizer import NormalizedMarket

async def fetch_polymarket_markets() -> list[NormalizedMarket]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            response = await client.get(
                f"{settings.POLYMARKET_API_BASE}/markets",
                params={"active": True, "limit": 100},
            )
            response.raise_for_status()
            return _normalize(response.json())
        except httpx.TimeoutException:
            logger.error("[polymarket] Request timed out")
            return []
        except httpx.HTTPStatusError as e:
            logger.error("[polymarket] HTTP %s: %s", e.response.status_code, e.response.text)
            return []
```

- Always set explicit timeout — never make unbounded requests
- Return a structured fetch result from ingestion clients. Partial pagination failures must be explicit (for example `truncated=True`) so workers can fail the run instead of silently treating partial data as complete.
- Normalize immediately after fetching — API routes and detectors never see raw exchange data
- Log errors with exchange prefix: `[polymarket]`, `[kalshi]`

---

## Detector Pattern

```python
# detectors/arbitrage.py

from ingestion.normalizer import NormalizedMarket
from schemas.signal import DetectedSignal

def detect_arbitrage(
    polymarket: list[NormalizedMarket],
    kalshi: list[NormalizedMarket],
    threshold_pct: float,
) -> list[DetectedSignal]:
    signals: list[DetectedSignal] = []
    # pure computation — no DB, no HTTP, no side effects
    return signals
```

- Detectors are pure functions — input data in, signal list out
- No DB calls inside detectors — ever
- No HTTP calls inside detectors — ever
- No logging inside detectors — return signals, let the caller log
- Always return a list — never raise, never return None

---

## Pydantic Schema Pattern

```python
# schemas/signal.py

from pydantic import BaseModel, Field
from datetime import datetime
from uuid import UUID

class SignalResponse(BaseModel):
    id: UUID
    type: str
    gap_pct: float
    implied_profit_pct: float | None
    detected_at: datetime

    model_config = {"from_attributes": True}  # allow ORM → schema conversion

class SignalListResponse(BaseModel):
    signals: list[SignalResponse]
    total: int
    limit: int
    offset: int
```

- Every response schema has `model_config = {"from_attributes": True}`
- Use `UUID` not `str` for IDs in schemas
- Use `datetime` not `str` for timestamps
- Use `float | None` not `Optional[float]` — Python 3.10+ union syntax throughout

---

## Logging

```python
import logging
logger = logging.getLogger(__name__)

# Prefix every log with the module/function context
logger.info("[tasks/ingest_all] Ingestion cycle started")
logger.error("[polymarket] HTTP 429: rate limited")
logger.warning("[arbitrage] No matching markets found")
```

- Every module has its own logger via `logging.getLogger(__name__)`
- Every log message has a `[module/function]` prefix
- `info` for normal operations, `warning` for expected edge cases, `error` for failures
- Never log sensitive data — no API keys, no raw user data

---

## TypeScript (Frontend)

- Strict mode enabled in tsconfig.json
- Never use `any` — use `unknown` and narrow the type
- All function parameters and return types explicitly typed
- Use `type` for object shapes — use `interface` only for extendable component props
- All async functions have proper error handling
- Named exports only — never default exports for components

---

## React Conventions

```typescript
// components/SignalCard.tsx

import type { Signal } from "@/api/signals";

type Props = {
  signal: Signal;
};

export function SignalCard({ signal }: Props) {
  // state
  // derived values
  // handlers
  // return JSX
}
```

- All components are functional — no class components
- Props type defined directly above the component
- No inline styles — Tailwind classes only
- Data fetching via custom hooks in `hooks/` — never fetch directly in components

---

## API Client Pattern (Frontend)

```typescript
// api/signals.ts

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export async function fetchSignals(type?: string): Promise<SignalListResponse> {
  const params = new URLSearchParams();
  if (type) params.set("type", type);

  const res = await fetch(`${API_BASE}/signals?${params}`);
  if (!res.ok) throw new Error(`signals API error: ${res.status}`);
  return res.json() as Promise<SignalListResponse>;
}
```

- All API base URLs from environment variables — never hardcoded
- Always check `res.ok` — never assume success
- Always return typed responses — never `any`

---

## Environment Variables

All variables defined in `.env` for local development. `.env.example` committed to repo with placeholder values. Never commit real values.

| Variable                   | Service             |
| -------------------------- | ------------------- |
| `DATABASE_URL`             | backend, worker, beat |
| `REDIS_URL`                | backend, worker, beat |
| `POLYMARKET_API_BASE`      | worker              |
| `KALSHI_API_BASE`          | worker              |
| `ARB_THRESHOLD_PCT`        | worker              |
| `OVERROUND_THRESHOLD_PCT`  | worker              |
| `INGESTION_INTERVAL_SECS`  | beat                |
| `ANALYSIS_MODE`            | backend, worker     |
| `ENABLE_CORRELATION_DETECTION` | worker          |
| `ENABLE_EQUIVALENCE_CHECK` | worker              |
| `WS_AUTH_TOKEN`            | backend, worker     |
| `VITE_WS_AUTH_TOKEN`       | frontend            |
| `CORS_ORIGINS`             | backend             |
| `VITE_API_BASE`            | frontend            |

---

## Comments

- No comments explaining what the code does — code must be self-explanatory
- Comments only for why — explaining a non-obvious decision
- Ingestion clients may have a brief comment explaining the exchange API quirks
- Never leave TODO comments in committed code

---

## Import Order (Python)

```python
# 1. Standard library
import logging
from datetime import datetime
from uuid import UUID

# 2. Third party
import httpx
from fastapi import APIRouter
from sqlalchemy import select

# 3. Internal — absolute paths only
from backend.config import settings
from backend.models.signal import Signal
from backend.schemas.signal import SignalResponse
```

Always use absolute imports — never relative imports that go up more than one level.

---

## RAG Module Pattern

```python
# rag/analyzer.py

from openai import AsyncOpenAI
from backend.models.signal import Signal
from backend.models.market import Market
from backend.models.news_article import NewsArticle

async def analyze_signal(
    signal: Signal,
    market_a: Market,
    market_b: Market | None,
    news: list[NewsArticle],
    past_signals: list[Signal],
) -> dict:
    """
    Returns analysis dict matching signals.analysis jsonb schema.
    Never writes to DB — caller is responsible for persisting.
    Raises AnalysisError on LLM or parse failure — caller sets analysis_status = 'failed'.
    """
    try:
        # build prompts
        # call LLM
        # parse and validate JSON
        return analysis
    except Exception as e:
        raise AnalysisError(f"Analysis failed: {e}") from e
```

- RAG functions never write to DB — they return data, the worker writes it
- RAG functions never import from `api/` or `worker/`
- `rag/embedder.py` is the single entry point for all embedding calls — never call OpenAI embeddings elsewhere
- Always validate LLM JSON output against expected keys before returning — never trust raw LLM output
- On analysis failure, raise a typed exception — never return partial or empty analysis silently

---

## pgvector Query Pattern

```python
# rag/retriever.py

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from backend.models.news_article import NewsArticle
from datetime import datetime, timedelta

async def find_relevant_news(
    query_embedding: list[float],
    limit: int,
    session: AsyncSession,
) -> list[NewsArticle]:
    result = await session.execute(
        select(NewsArticle)
        .where(NewsArticle.embedding.isnot(None))
        .where(NewsArticle.published_at > datetime.utcnow() - timedelta(days=7))
        .order_by(NewsArticle.embedding.op("<=>")(query_embedding))
        .limit(limit)
    )
    return result.scalars().all()
```

- Always filter `embedding IS NOT NULL` — rows without embeddings are mid-processing
- Always filter news by recency (`published_at > 7 days ago`) — stale news misleads analysis
- `<=>` is cosine distance, not similarity — ascending order = most similar first
- Never run similarity queries without the HNSW index — migrations must create it first

---

## Learning Module Pattern

```python
# learning/pattern_extractor.py

async def extract_patterns(session: AsyncSession) -> list[LearnedPattern]:
    """
    Pure computation — reads from DB, returns patterns.
    Never writes to DB. Never raises — return [] on insufficient data.
    Caller (worker/tasks.py) is responsible for writing results.
    """
```

- All `learning/` functions return data — never write to DB
- Always enforce minimum sample size before computing patterns — never run on <50 signals
- Always fall back gracefully — missing patterns never crash the analysis pipeline
- Prompt enrichment is capped at 300 tokens — never let learned context dominate the prompt

---

## Correlation Detector Pattern

```python
# detectors/correlation.py

def detect_correlation(
    markets: list[NormalizedMarket],
    similar_markets_fn: Callable,  # injected — retriever.find_matching_markets
    threshold_pct: float,
) -> list[DetectedSignal]:
    """
    Pure function. similar_markets_fn injected to keep detector testable.
    Returns signals for logically inconsistent market pairs.
    Never writes to DB, never calls OpenAI directly.
    """
```

- Correlation detector takes `similar_markets_fn` as an injected callable — keeps it testable without DB
- Semantic grouping threshold lower than arb matching (0.70 vs 0.85) — wider net for correlated markets
- Never flag a pair as correlated unless both markets have volume > 0 — no liquidity means no signal

---

## Outcome Tracker Pattern

```python
# learning/outcome_tracker.py

async def track_signal_outcomes(session: AsyncSession) -> list[OutcomeUpdate]:
    """
    Finds signals needing outcome checks.
    Reads current prices from market_latest_prices (refreshed by ingest_all).
    Returns outcome updates — never writes to DB.
    """
```

- Never modify a signal that already has its outcome recorded for a given time window
- Later windows require earlier windows filled (4h needs 1h, 24h needs 4h); after 25h, 24h may run solo if prices were never available
- If prices are missing, skip that signal's update — log warning, never mark as failed
- `outcome_status` is set when `gap_at_24h` is recorded
- Outcome classification thresholds:
  - `closed`: current gap < 1%
  - `narrowed`: gap reduced by > 50% from original
  - `persisted`: gap reduced by < 50%
  - `widened`: current gap > original gap

---

## News Ingestion Pattern

Three independent fetchers — RSS, Guardian, Reddit. Each runs in its own try/except. One failing never stops the others.

```python
# rag/news_ingestion.py

async def fetch_all_news() -> list[NormalizedArticle]:
    """
    Runs all three fetchers independently.
    Returns combined deduplicated list.
    Never raises — always returns whatever succeeded.
    """
    results = []
    for fetcher, name in [
        (fetch_rss_articles, "rss"),
        (fetch_guardian_articles, "guardian"),
        (fetch_reddit_posts, "reddit"),
    ]:
        try:
            articles = await fetcher()
            results.extend(articles)
            logger.info("[news] %s fetched %d articles", name, len(articles))
        except Exception as e:
            logger.error("[news] %s failed: %s", name, e)
            continue  # never let one source crash all three

    return results
```

**Rules:**
- `feedparser.parse()` is blocking — always call via `asyncio.run_in_executor`
- Reddit uses subreddit RSS (`/r/{name}/new.rss`) — unauthenticated `.json` is blocked since 2026
- Skip any article older than 48 hours — stale content misleads the RAG retriever
- Reddit permalink from RSS `entry.link` — not the external URL the post may point to
- All three sources produce `NormalizedArticle` with identical fields — the rest of the pipeline never knows which source an article came from
