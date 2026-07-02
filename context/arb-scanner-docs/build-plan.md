# Build Plan

## Philosophy

Build one thing at a time. Verify it works before moving on. Never touch the next feature until the current one passes its verify step. Every feature produces something you can see — in logs, in the database, or in the browser.

The order is deliberate. Infrastructure before data. Data before detection. Detection before analysis. Analysis before learning. Backend before frontend. Never skip ahead.

---

## Phase 1 — Foundation
*Goal: one command starts everything. No application logic yet.*

---

### 01 — Docker Compose + Project Scaffold

Everything the system needs to run, wired together before a single line of application code.

**Files to create:**
```
docker-compose.yml
Dockerfile.backend
Dockerfile.frontend
init.sql                          → mounted into postgres container
.env.example
backend/__init__.py
backend/main.py
backend/config.py
backend/database.py
backend/api/__init__.py
backend/api/health.py
```

**`docker-compose.yml` — 6 services:**
```yaml
postgres:
  image: pgvector/pgvector:pg16
  volumes:
    - ./init.sql:/docker-entrypoint-initdb.d/init.sql
    - postgres_data:/var/lib/postgresql/data
  env: POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD

redis:
  image: redis:7-alpine
  volumes: redis_data

backend:
  build: Dockerfile.backend
  command: uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
  depends_on: postgres, redis
  volumes: ./backend → /app/backend (for hot reload)
  env_file: .env

worker:
  build: Dockerfile.backend          ← same image as backend
  command: celery -A backend.worker.celery_app worker --loglevel=info
  depends_on: postgres, redis
  env_file: .env

beat:
  build: Dockerfile.backend          ← same image as backend
  command: celery -A backend.worker.celery_app beat --loglevel=info
  depends_on: redis
  env_file: .env

frontend:
  build: Dockerfile.frontend
  command: npm run dev -- --host
  ports: 5173:5173
```

**`init.sql`:**
```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
```

**`Dockerfile.backend`:**
```
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
```

**`backend/config.py`** — Pydantic BaseSettings loading all env vars from `.env`. Every variable typed. DATABASE_URL and REDIS_URL are required — no default. All others have sensible defaults matching architecture.md config table.

**`backend/database.py`** — async SQLAlchemy engine using `DATABASE_URL`. `async_sessionmaker` with `expire_on_commit=False`. `get_session` async generator for FastAPI dependency injection.

**`backend/main.py`** — FastAPI app. CORS middleware using `CORS_ORIGINS`. Includes only `health.router` for now. Startup log: `"Arbitex API started"`.

**`backend/api/health.py`** — `GET /health` returns `{"status": "ok", "timestamp": datetime.utcnow()}`.

**`.env.example`** — every variable listed in architecture.md config table with placeholder values. Comments on each line explaining what it does.

**Verify steps (run in order):**
1. `docker compose up` — all 6 containers start, no errors
2. `docker compose ps` — all services show status `running`
3. `curl localhost:8000/health` — returns `{"status":"ok"}`
4. `docker compose exec postgres psql -U predge -c "\dx"` — shows `vector` and `uuid-ossp` extensions installed
5. Frontend container running — `curl localhost:5173` returns HTML

---

### 02 — Database Schema + Migrations

All 7 tables created via Alembic before any data touches the system.

**Files to create:**
```
backend/models/__init__.py
backend/models/base.py
backend/models/market.py
backend/models/price_snapshot.py
backend/models/signal.py
backend/models/signal_outcome.py
backend/models/news_article.py
backend/models/learned_pattern.py
backend/models/ingestion_run.py
alembic.ini
alembic/env.py
alembic/versions/001_initial_schema.py
```

**`backend/models/base.py`:**
```python
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass
```

**`backend/models/market.py`:**
```python
class Market(Base):
    __tablename__ = "markets"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    exchange: Mapped[str]                        # 'polymarket' or 'kalshi'
    external_id: Mapped[str]                     # exchange's own ID
    slug: Mapped[str]
    question: Mapped[str]
    category: Mapped[str | None]                 # politics/sports/economics/crypto/other
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    resolved_at: Mapped[datetime | None]
    resolved_outcome: Mapped[str | None]         # 'yes' or 'no'
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (UniqueConstraint("exchange", "external_id"),)
```

**`backend/models/price_snapshot.py`:**
```python
class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    market_id: Mapped[UUID] = mapped_column(ForeignKey("markets.id"))
    yes_price: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    no_price: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    volume_24h: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    liquidity: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=0)
    captured_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
```

**`backend/models/signal.py`:**
```python
class Signal(Base):
    __tablename__ = "signals"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    type: Mapped[str]                            # 'arb' / 'overround' / 'correlation'
    market_a_id: Mapped[UUID] = mapped_column(ForeignKey("markets.id"))
    market_b_id: Mapped[UUID | None] = mapped_column(ForeignKey("markets.id"), nullable=True)
    yes_price_a: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    yes_price_b: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    gap_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    implied_profit_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    overpriced_side: Mapped[str | None]          # 'yes' or 'no' — overround only
    analysis: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    analysis_status: Mapped[str] = mapped_column(default="pending")
    outcome_status: Mapped[str | None]           # closed/narrowed/persisted/widened
    market_resolved_outcome: Mapped[str | None]  # 'yes' or 'no'
    detected_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
```

**`backend/models/signal_outcome.py`:**
```python
class SignalOutcome(Base):
    __tablename__ = "signal_outcomes"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    signal_id: Mapped[UUID] = mapped_column(ForeignKey("signals.id"), unique=True)
    gap_at_1h: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    gap_at_4h: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    gap_at_24h: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    checked_at_1h: Mapped[datetime | None]
    checked_at_4h: Mapped[datetime | None]
    checked_at_24h: Mapped[datetime | None]
```

**`backend/models/news_article.py`:**
```python
class NewsArticle(Base):
    __tablename__ = "news_articles"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    url: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str]
    summary: Mapped[str]                         # truncated to 500 chars
    source: Mapped[str]
    category: Mapped[str]                        # news source category (politics/economics/crypto/general/prediction markets)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
    published_at: Mapped[datetime | None]
    ingested_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
```

**`backend/models/learned_pattern.py`:**
```python
class LearnedPattern(Base):
    __tablename__ = "learned_patterns"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    pattern_type: Mapped[str]    # 'category_durability'/'cause_accuracy'/'hourly_gap'/'confidence_calibration'
    category: Mapped[str | None]
    cause: Mapped[str | None]
    sample_size: Mapped[int]
    metric_value: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    metadata_: Mapped[dict] = mapped_column(JSONB, default=dict)
    computed_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
```

**`backend/models/ingestion_run.py`:**
```python
class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_type: Mapped[str]        # 'markets'/'news'/'outcomes'/'resolutions'/'patterns'
    status: Mapped[str]          # 'running'/'completed'/'failed'
    markets_fetched: Mapped[int | None]
    signals_found: Mapped[int | None]
    articles_fetched: Mapped[int | None]
    outcomes_tracked: Mapped[int | None]
    error: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    completed_at: Mapped[datetime | None]
```

**`alembic/versions/001_initial_schema.py`** — creates all 7 tables plus:
- Unique constraint: `markets(exchange, external_id)`
- Index: `markets.embedding` — HNSW `vector_cosine_ops`
- Index: `news_articles.embedding` — HNSW `vector_cosine_ops`
- Index: `price_snapshots(market_id, captured_at DESC)`
- Index: `signals(type, detected_at DESC)`
- Index: `news_articles(published_at DESC)`

HNSW index SQL:
```sql
CREATE INDEX markets_embedding_hnsw_idx
ON markets USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);
```

**`alembic/env.py`** — uses async engine. Imports all models from `backend.models` so autogenerate detects them. Reads `DATABASE_URL` from `backend.config.settings`.

**Backend startup script** — `backend/main.py` startup event runs `alembic upgrade head` automatically on container start.

**Verify steps:**
1. `docker compose up` — backend logs show `"Running alembic upgrade head"` with no errors
2. `docker compose exec postgres psql -U predge -c "\dt"` — shows all 7 tables
3. `docker compose exec postgres psql -U predge -c "\d markets"` — shows `embedding vector(1536)` column
4. `docker compose exec postgres psql -U predge -c "\di"` — shows HNSW indexes on both embedding columns
5. Running migrations a second time is a no-op — no errors

---

### 03 — Celery Worker + Beat

Task queue running with all 5 scheduled tasks registered. No business logic yet — tasks log and return.

**Files to create:**
```
backend/worker/__init__.py
backend/worker/celery_app.py
backend/worker/beat_schedule.py
backend/worker/tasks.py
```

**`backend/worker/celery_app.py`:**
```python
from celery import Celery
from backend.config import settings

celery_app = Celery(
    "arbitex",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=["backend.worker.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    worker_prefetch_multiplier=1,    # one task at a time per worker — predictable
    task_acks_late=True,             # ack after completion — no lost tasks on crash
)
```

**`backend/worker/beat_schedule.py`:**
```python
from celery.schedules import crontab
from backend.config import settings

beat_schedule = {
    "ingest-markets": {
        "task": "backend.worker.tasks.ingest_all",
        "schedule": settings.INGESTION_INTERVAL_SECS,      # 60s
    },
    "ingest-news": {
        "task": "backend.worker.tasks.ingest_news",
        "schedule": settings.NEWS_INTERVAL_SECS,            # 900s
    },
    "track-outcomes": {
        "task": "backend.worker.tasks.track_outcomes",
        "schedule": settings.OUTCOME_INTERVAL_SECS,         # 3600s
    },
    "fetch-resolutions": {
        "task": "backend.worker.tasks.fetch_resolutions",
        "schedule": settings.RESOLUTION_INTERVAL_SECS,      # 21600s
    },
    "extract-patterns": {
        "task": "backend.worker.tasks.extract_patterns",
        "schedule": crontab(hour=2, minute=0, day_of_week=0),  # Sunday 2am UTC
    },
}
```

**`backend/worker/tasks.py`** — all 5 tasks defined, each just logs `"[task_name] started"` and returns. No logic yet. Each uses `@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)`.

**`docker-compose.yml`** update — pass `beat_schedule` to beat container:
```yaml
beat:
  command: celery -A backend.worker.celery_app beat --loglevel=info -S celery.beat.PersistentScheduler
```

**Verify steps:**
1. `docker compose up` — worker logs show all 5 task names registered
2. Beat logs show `"Scheduler: Sending due task ingest-markets"` every 60 seconds
3. Worker logs show `"[ingest_all] started"` when task fires
4. `docker compose exec redis redis-cli keys "*"` — shows Celery result keys appearing

---

## Phase 2 — Market Ingestion
*Goal: real market data flowing from both exchanges into PostgreSQL every 60 seconds.*

---

### 04 — Polymarket + Kalshi Ingestion

**Files to create:**
```
backend/ingestion/__init__.py
backend/ingestion/normalizer.py
backend/ingestion/polymarket.py
backend/ingestion/kalshi.py
```

**`backend/ingestion/normalizer.py`:**
```python
from dataclasses import dataclass
from decimal import Decimal

@dataclass
class NormalizedMarket:
    exchange: str              # 'polymarket' or 'kalshi'
    external_id: str
    slug: str
    question: str
    category: str              # detected from keywords or exchange metadata
    yes_price: Decimal
    no_price: Decimal
    volume_24h: Decimal
    liquidity: Decimal
    is_active: bool
```

Category detection — simple keyword classifier on `question` text:
```python
CATEGORY_KEYWORDS = {
    "politics": ["election", "president", "senate", "congress", "vote", "democrat", "republican", "governor"],
    "economics": ["fed", "rate", "gdp", "inflation", "unemployment", "cpi", "fomc", "treasury"],
    "crypto": ["bitcoin", "ethereum", "btc", "eth", "crypto", "blockchain", "solana"],
    "sports": ["nba", "nfl", "mlb", "nhl", "super bowl", "championship", "playoff", "world series"],
}
# default: "other"
```

**`backend/ingestion/polymarket.py`:**

Endpoint: `GET https://gamma-api.polymarket.com/markets`
Params: `active=true`, `limit=100`, `offset=0` (paginate until empty)

Response fields used:
- `id` → external_id
- `question` → question
- `slug` → slug
- `outcomePrices` → list of stringified floats, index 0 = YES, index 1 = NO
- `volume` → volume_24h (string, parse to Decimal)
- `liquidity` → liquidity (string, parse to Decimal)
- `active` → is_active
- `closed` → if true, skip

Error handling:
- `TimeoutException` → log `"[polymarket] timeout"`, return `[]`
- `HTTPStatusError 429` → log rate limit, return `[]`
- `HTTPStatusError` other → log status, return `[]`
- Any other exception → log, return `[]`

Never raise from this function. Always return a list.

**`backend/ingestion/kalshi.py`:**

Endpoint: `GET https://api.elections.kalshi.com/trade-api/v2/markets`
Params: `status=open`, `limit=100`, cursor-based pagination

Response fields used:
- `ticker` → external_id and slug (lowercased, dashes → underscores)
- `title` → question
- `yes_bid` + `yes_ask` → midpoint / 100 = yes_price (Kalshi prices are in cents 0–99)
- `volume` → volume_24h
- `status` → filter for `"open"` only

Kalshi price normalization:
```python
yes_mid = ((yes_bid + yes_ask) / 2) / 100   # cents → 0.0–1.0
no_price = round(1.0 - yes_mid, 4)
```

Kalshi liquidity: not available — store as `Decimal("0")`.

**`worker/tasks.py` — `ingest_all` task:**

Full implementation:
```
1. Create ingestion_run(run_type='markets', status='running')
2. fetch_polymarket_markets() + fetch_kalshi_markets() — run sequentially (avoid rate limits)
3. For each NormalizedMarket:
   - Upsert markets table: INSERT ... ON CONFLICT (exchange, external_id) DO UPDATE
     Update: slug, question, category, is_active, yes_price (via price_snapshot), updated_at
   - Insert price_snapshots row
4. Update ingestion_run: status='completed', markets_fetched=count, completed_at=now
5. On any exception: update ingestion_run status='failed', error=str(exception)
```

Price snapshot insert happens for every market every cycle — this is the time series data.

**Verify steps:**
1. Trigger manually: `docker compose exec worker celery -A backend.worker.celery_app call backend.worker.tasks.ingest_all`
2. `SELECT count(*), exchange FROM markets GROUP BY exchange` — shows rows for both exchanges
3. `SELECT count(*) FROM price_snapshots` — should have 1 row per market
4. Wait 60 seconds, run again — `SELECT count(*) FROM price_snapshots` doubles
5. `SELECT * FROM ingestion_runs ORDER BY started_at DESC LIMIT 1` — shows `status='completed'`
6. Check category distribution: `SELECT category, count(*) FROM markets GROUP BY category`

---

### 05 — Market Embeddings + Redis Cache

**Files to create:**
```
backend/rag/__init__.py
backend/rag/embedder.py
```

**`backend/rag/embedder.py`** — full implementation:

```python
import hashlib, json
import redis.asyncio as aioredis
from openai import AsyncOpenAI
from backend.config import settings

openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)

async def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Returns embeddings in same order as input.
    Checks Redis cache first. Only calls OpenAI for uncached texts.
    Batch size max 100 per OpenAI call.
    """
    if not texts:
        return []

    results: list[list[float] | None] = [None] * len(texts)
    uncached_indices: list[int] = []
    uncached_texts: list[str] = []

    for i, text in enumerate(texts):
        cache_key = f"emb:{hashlib.sha256(text.encode()).hexdigest()}"
        cached = await redis_client.get(cache_key)
        if cached:
            results[i] = json.loads(cached)
        else:
            uncached_indices.append(i)
            uncached_texts.append(text)

    logger.debug("[embedder] cache: %d hits, %d misses", len(texts) - len(uncached_texts), len(uncached_texts))

    # Batch in chunks of 100
    for batch_start in range(0, len(uncached_texts), 100):
        batch = uncached_texts[batch_start:batch_start + 100]
        batch_indices = uncached_indices[batch_start:batch_start + 100]

        response = await openai_client.embeddings.create(
            model="text-embedding-3-small",
            input=batch,
        )
        for idx, item in zip(batch_indices, response.data):
            results[idx] = item.embedding
            cache_key = f"emb:{hashlib.sha256(uncached_texts[idx - batch_start].encode()).hexdigest()}"
            await redis_client.setex(
                cache_key,
                settings.EMBEDDING_CACHE_TTL,
                json.dumps(item.embedding),
            )

    return results  # type: ignore — all slots filled
```

**`worker/tasks.py` — `ingest_all` update:**

After upserting markets, before detecting signals:
```
1. SELECT id, question FROM markets WHERE embedding IS NULL AND is_active = true
2. If any found:
   - embed_texts([m.question for m in markets_without_embeddings])
   - UPDATE markets SET embedding = ? WHERE id = ?
   - Log: "[ingest_all] embedded N new markets"
```

**Verify steps:**
1. After first ingestion, run: `SELECT count(*) FROM markets WHERE embedding IS NULL` — should be 0
2. Check Redis: `docker compose exec redis redis-cli keys "emb:*" | wc -l` — matches market count
3. Run ingestion again — logs show "0 misses" — all embeddings from cache
4. Manually delete one Redis key, run again — that one market gets re-embedded
5. Check embedding dimension: `SELECT array_length(embedding, 1) FROM markets LIMIT 1` — shows 1536

---

## Phase 3 — Signal Detection
*Goal: three types of pricing inefficiencies detected and stored every 60 seconds.*

---

### 06 — Arbitrage Detector

**Files to create:**
```
backend/detectors/__init__.py
backend/detectors/arbitrage.py
backend/rag/retriever.py          (partial — market matching only)
```

**`backend/rag/retriever.py`** — market matching function only (rest added later):

```python
from pgvector.sqlalchemy import Vector
from sqlalchemy import select
from backend.models.market import Market

async def find_matching_markets(
    query_embedding: list[float],
    target_exchange: str,
    threshold: float,
    session: AsyncSession,
    limit: int = 3,
) -> list[Market]:
    """
    Finds markets on target_exchange whose question embedding is similar to query_embedding.
    Uses pgvector cosine distance (<=>). Lower = more similar.
    Only returns active markets above similarity threshold.
    """
    result = await session.execute(
        select(Market)
        .where(Market.exchange == target_exchange)
        .where(Market.is_active == True)
        .where(Market.embedding.isnot(None))
        .where(
            # cosine distance threshold: 1 - similarity
            Market.embedding.op("<=>")(query_embedding) < (1 - threshold)
        )
        .order_by(Market.embedding.op("<=>")(query_embedding))
        .limit(limit)
    )
    return result.scalars().all()
```

**`backend/detectors/arbitrage.py`:**

```python
from dataclasses import dataclass
from decimal import Decimal
from backend.models.market import Market

@dataclass
class DetectedSignal:
    type: str
    market_a_id: UUID
    market_b_id: UUID | None
    yes_price_a: Decimal
    yes_price_b: Decimal | None
    gap_pct: Decimal
    implied_profit_pct: Decimal | None
    overpriced_side: str | None

ESTIMATED_FEE_PCT = Decimal("0.02")  # 2% round trip fee estimate

async def detect_arbitrage(
    polymarket_markets: list[Market],
    kalshi_markets: list[Market],    # pre-loaded from DB with embeddings
    find_matches_fn,                  # injected — retriever.find_matching_markets
    threshold: float,
    min_gap_pct: float,
    session: AsyncSession,
) -> list[DetectedSignal]:
    signals = []
    kalshi_ids_matched = set()

    for pm in polymarket_markets:
        if pm.embedding is None:
            continue

        matches = await find_matches_fn(
            query_embedding=pm.embedding,
            target_exchange="kalshi",
            threshold=threshold,
            session=session,
        )

        for km in matches:
            if km.id in kalshi_ids_matched:
                continue  # each kalshi market matched at most once per cycle

            gap = abs(float(pm.yes_price) - float(km.yes_price))
            gap_pct = Decimal(str(round(gap * 100, 4)))

            if gap_pct < Decimal(str(min_gap_pct)):
                continue

            implied_profit = gap_pct - (ESTIMATED_FEE_PCT * 100)

            signals.append(DetectedSignal(
                type="arb",
                market_a_id=pm.id,
                market_b_id=km.id,
                yes_price_a=pm.yes_price,
                yes_price_b=km.yes_price,
                gap_pct=gap_pct,
                implied_profit_pct=max(implied_profit, Decimal("0")),
                overpriced_side=None,
            ))
            kalshi_ids_matched.add(km.id)

    return signals
```

**`worker/tasks.py` — `ingest_all` update:**

After embedding step, before writing signals:
```
1. Load all active Polymarket markets with embeddings from DB
2. Load all active Kalshi markets with embeddings from DB
3. detect_arbitrage(poly_markets, kalshi_markets, find_matching_markets, threshold, min_gap)
4. For each DetectedSignal:
   - Check if identical signal (same market_a_id, market_b_id, same gap_pct bucket) already exists
     in last 30 minutes — if so, skip (deduplication)
   - Insert into signals table with analysis_status='pending'
```

Signal deduplication query:
```sql
SELECT id FROM signals
WHERE market_a_id = ? AND market_b_id = ?
AND detected_at > NOW() - INTERVAL '30 minutes'
LIMIT 1
```

**Verify steps:**
1. Run ingestion cycle, check: `SELECT count(*) FROM signals WHERE type = 'arb'`
2. For each arb signal, verify: `SELECT m1.question, m2.question, s.gap_pct FROM signals s JOIN markets m1 ON s.market_a_id = m1.id JOIN markets m2 ON s.market_b_id = m2.id WHERE s.type = 'arb' LIMIT 5`
3. Confirm matched questions are genuinely the same event (not false positives)
4. Confirm `analysis_status = 'pending'` on all new signals
5. Run 3 consecutive cycles — check deduplication prevents duplicate signals within 30 min

---

### 07 — Overround Detector

**Files to create:**
```
backend/detectors/overround.py
```

**`backend/detectors/overround.py`:**

```python
async def detect_overround(
    markets: list[Market],
    threshold_pct: float,
) -> list[DetectedSignal]:
    signals = []
    for market in markets:
        yes = float(market.yes_price)
        no = float(market.no_price)
        overround = (yes + no) - 1.0

        if overround * 100 < threshold_pct:
            continue

        overpriced_side = "yes" if yes > 0.5 else "no"

        signals.append(DetectedSignal(
            type="overround",
            market_a_id=market.id,
            market_b_id=None,
            yes_price_a=market.yes_price,
            yes_price_b=None,
            gap_pct=Decimal(str(round(overround * 100, 4))),
            implied_profit_pct=None,
            overpriced_side=overpriced_side,
        ))

    return signals
```

**`worker/tasks.py` — `ingest_all` update:**

After arbitrage detection:
```
1. All active markets from both exchanges (already loaded)
2. detect_overround(all_markets, threshold_pct=OVERROUND_THRESHOLD_PCT)
3. Same deduplication logic — skip if identical signal within last 30 minutes
4. Write new overround signals with analysis_status='pending'
```

**Verify steps:**
1. `SELECT count(*) FROM signals WHERE type = 'overround'`
2. Check: `SELECT m.question, s.gap_pct, s.overpriced_side FROM signals s JOIN markets m ON s.market_a_id = m.id WHERE s.type = 'overround' LIMIT 5`
3. Manually verify: for a flagged market, `yes_price + no_price` should be > 1.05

---

### 08 — Correlation Detector

The most complex detector. Finds markets on the same exchange whose prices imply a logical contradiction.

**Files to create:**
```
backend/detectors/correlation.py
```

**Algorithm:**

For each active market A on an exchange:
1. Find top 5 semantically similar markets (same exchange, cosine similarity > 0.70)
2. For each similar market B: check if their prices are logically inconsistent
3. Inconsistency rule: if market A's question implies market B (A is a necessary condition for B), then P(B) cannot exceed P(A) by more than CORRELATION_THRESHOLD_PCT
4. Detection: `yes_price_b - yes_price_a > CORRELATION_THRESHOLD_PCT / 100`

Semantic similarity threshold for correlation is lower (0.70) than for arb matching (0.85) — we want a wider net for related markets.

```python
async def detect_correlation(
    markets: list[Market],
    find_similar_fn,
    similarity_threshold: float = 0.70,
    price_threshold_pct: float = 10.0,
    session: AsyncSession,
) -> list[DetectedSignal]:
    signals = []
    seen_pairs: set[tuple[UUID, UUID]] = set()

    for market_a in markets:
        if market_a.embedding is None:
            continue
        if float(market_a.volume_24h) < 100:
            continue  # skip illiquid markets

        similar = await find_similar_fn(
            query_embedding=market_a.embedding,
            target_exchange=market_a.exchange,
            threshold=similarity_threshold,
            session=session,
            limit=5,
        )

        for market_b in similar:
            if market_b.id == market_a.id:
                continue

            pair = tuple(sorted([market_a.id, market_b.id]))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)

            price_diff = float(market_b.yes_price) - float(market_a.yes_price)
            if abs(price_diff) * 100 < price_threshold_pct:
                continue

            # flag: market_b priced significantly higher than market_a
            # even though they appear logically related
            gap_pct = Decimal(str(round(abs(price_diff) * 100, 4)))
            signals.append(DetectedSignal(
                type="correlation",
                market_a_id=market_a.id,
                market_b_id=market_b.id,
                yes_price_a=market_a.yes_price,
                yes_price_b=market_b.yes_price,
                gap_pct=gap_pct,
                implied_profit_pct=None,
                overpriced_side=None,
            ))

    return signals
```

**Verify steps:**
1. `SELECT count(*) FROM signals WHERE type = 'correlation'`
2. Inspect: `SELECT m1.question, m2.question, s.gap_pct FROM signals s JOIN markets m1 ON s.market_a_id = m1.id JOIN markets m2 ON s.market_b_id = m2.id WHERE s.type = 'correlation' LIMIT 5`
3. Manually confirm: flagged market pairs should be about related topics, not random markets

---

## Phase 4 — RAG Pipeline
*Goal: every signal gets a plain-English explanation grounded in real news within 5 seconds of detection.*

---

### 09 — News Ingestion + Embedding

Three completely free news sources. No API payment required. Each fetcher is independent — if one fails, the others still run.

**Files to create:**
```
backend/rag/news_ingestion.py
```

**Source 1 — RSS Feeds**

RSS (Really Simple Syndication) is a standard format that news websites publish automatically. It's an XML file at a fixed URL that always contains their latest articles — title, summary, link, and publication date. You fetch the URL, parse the XML with `feedparser`, and get structured data. No API key, no rate limits, completely free. Every major outlet has one because they generate it for their own purposes.

```python
import feedparser

RSS_FEEDS = [
    # Politics / elections
    ("politics", "https://feeds.reuters.com/reuters/politicsNews"),
    ("elections", "https://rss.politico.com/politics-news.xml"),
    # Economics / Fed
    ("economics", "https://feeds.reuters.com/reuters/businessNews"),
    ("fed", "https://www.federalreserve.gov/feeds/press_all.xml"),
    # Crypto
    ("crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("crypto", "https://decrypt.co/feed"),
    # General world news
    ("general", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("general", "https://feeds.npr.org/1001/rss.xml"),
]

async def fetch_rss_articles() -> list[NormalizedArticle]:
    articles = []
    for category, url in RSS_FEEDS:
        try:
            # feedparser.parse is synchronous — run in thread pool
            feed = await asyncio.get_event_loop().run_in_executor(
                None, feedparser.parse, url
            )
            for entry in feed.entries[:15]:  # max 15 per feed
                title = entry.get("title", "")
                link = entry.get("link", "")
                if not title or not link:
                    continue
                published_str = entry.get("published", "")
                try:
                    published_at = parse(published_str) if published_str else datetime.utcnow()
                except Exception:
                    published_at = datetime.utcnow()

                # Skip articles older than 48 hours
                if datetime.utcnow() - published_at.replace(tzinfo=None) > timedelta(hours=48):
                    continue

                summary = (
                    entry.get("summary")
                    or entry.get("description")
                    or ""
                )[:500]

                articles.append(NormalizedArticle(
                    url=link,
                    title=title,
                    summary=summary,
                    source=feed.feed.get("title", url),
                    category=category,
                    published_at=published_at,
                ))
        except Exception as e:
            logger.warning("[rss] feed=%s error=%s", url, e)
            continue  # one bad feed never stops the rest
    return articles
```

**Source 2 — The Guardian API (free key, no payment ever)**

Register at `open-platform.theguardian.com` — free, no credit card, no rate limits that matter for this project. Returns full article trail text, not just headlines.

```python
GUARDIAN_SECTIONS = [
    "politics",
    "us-news",
    "world",
    "business",
    "technology",
]

async def fetch_guardian_articles() -> list[NormalizedArticle]:
    articles = []
    async with httpx.AsyncClient(timeout=10.0) as client:
        for section in GUARDIAN_SECTIONS:
            try:
                response = await client.get(
                    "https://content.guardianapis.com/search",
                    params={
                        "section": section,
                        "api-key": settings.GUARDIAN_API_KEY,
                        "show-fields": "trailText",
                        "page-size": 10,
                        "order-by": "newest",
                        "from-date": (datetime.utcnow() - timedelta(days=2)).strftime("%Y-%m-%d"),
                    },
                )
                response.raise_for_status()
                data = response.json()
                for result in data.get("response", {}).get("results", []):
                    articles.append(NormalizedArticle(
                        url=result["webUrl"],
                        title=result["webTitle"],
                        summary=result.get("fields", {}).get("trailText", "")[:500],
                        source="The Guardian",
                        category=section,
                        published_at=parse(result["webPublicationDate"]),
                    ))
            except Exception as e:
                logger.warning("[guardian] section=%s error=%s", section, e)
                continue
    return articles
```

**Source 3 — Reddit JSON API (no key, no account needed)**

Reddit exposes a public JSON API for any subreddit: `https://www.reddit.com/r/{subreddit}/new.json`. No authentication needed for read-only access. Just set a descriptive `User-Agent` header to avoid being rate-limited.

Relevant subreddits for prediction markets:
- `r/Polymarket` — traders discussing specific markets and events
- `r/politics` — US political events, elections, legislation
- `r/Economics` — economic data, Fed decisions, GDP releases
- `r/CryptoCurrency` — crypto price movements and news

```python
REDDIT_SOURCES = [
    ("prediction markets", "Polymarket"),
    ("politics", "politics"),
    ("economics", "Economics"),
    ("crypto", "CryptoCurrency"),
]

async def fetch_reddit_posts() -> list[NormalizedArticle]:
    articles = []
    headers = {"User-Agent": "Arbitex/1.0 (signal analysis bot; educational project)"}
    async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
        for category, subreddit in REDDIT_SOURCES:
            try:
                response = await client.get(
                    f"https://www.reddit.com/r/{subreddit}/new.json",
                    params={"limit": 25},
                )
                response.raise_for_status()
                posts = response.json().get("data", {}).get("children", [])
                for post in posts:
                    d = post.get("data", {})
                    title = d.get("title", "")
                    url = f"https://reddit.com{d.get('permalink', '')}"
                    selftext = (d.get("selftext") or "")[:500]
                    created_utc = d.get("created_utc", 0)
                    published_at = datetime.utcfromtimestamp(created_utc) if created_utc else datetime.utcnow()

                    # Skip very old posts
                    if datetime.utcnow() - published_at > timedelta(hours=48):
                        continue
                    # Skip posts with very low engagement (noise)
                    if d.get("score", 0) < 5:
                        continue

                    articles.append(NormalizedArticle(
                        url=url,
                        title=title,
                        summary=selftext or title,  # selftext or repeat title as fallback
                        source=f"r/{subreddit}",
                        category=category,
                        published_at=published_at,
                    ))
            except Exception as e:
                logger.warning("[reddit] subreddit=%s error=%s", subreddit, e)
                continue
    return articles
```

**`news_articles.source` values** — now includes `r/Polymarket`, `r/politics`, `r/Economics`, `r/CryptoCurrency`, `The Guardian`, and RSS feed names. All stored the same way, retrieved the same way.

**`worker/tasks.py` — `ingest_news` task:**
```
1. Create ingestion_run(run_type='news', status='running')
2. Run all three fetchers:
   rss_articles = await fetch_rss_articles()
   guardian_articles = await fetch_guardian_articles()
   reddit_posts = await fetch_reddit_posts()
   all_articles = rss_articles + guardian_articles + reddit_posts
3. Deduplicate: SELECT url FROM news_articles WHERE url IN (all urls)
   → filter out already-stored articles
4. embed_texts([f"{a.title} {a.summary}" for a in new_articles])
5. Bulk INSERT new articles with embeddings
6. Update ingestion_run: completed, articles_fetched=len(new_articles)
```

Expected yield per run: 120 RSS + 50 Guardian + 60 Reddit = ~230 raw articles, ~50–100 new after deduplication.

**Required packages to add to `requirements.txt`:**
```
feedparser==6.0.11   ← for RSS parsing
```
(httpx already handles Guardian and Reddit)

**Verify steps:**
1. After first run: `SELECT count(*) FROM news_articles` — expect 100–200 rows
2. `SELECT source, count(*) FROM news_articles GROUP BY source ORDER BY count DESC` — shows all 3 sources contributing
3. `SELECT count(*) FROM news_articles WHERE embedding IS NULL` — should be 0
4. Run again — count should grow slowly, not double (deduplication works)
5. `SELECT title, source, published_at FROM news_articles ORDER BY published_at DESC LIMIT 10` — recent articles from mix of sources
6. `SELECT title FROM news_articles WHERE source LIKE 'r/%' LIMIT 5` — Reddit posts visible
7. Redis cache: second run shows cache hits for already-embedded articles

---

### 10 — RAG Retriever

**Files to update:**
```
backend/rag/retriever.py          (add news + signal retrieval functions)
```

**Add to `backend/rag/retriever.py`:**

```python
async def find_relevant_news(
    query_embedding: list[float],
    limit: int,
    session: AsyncSession,
) -> list[NewsArticle]:
    """
    Returns most semantically relevant news articles published in last 7 days.
    Ordered by cosine similarity to query_embedding.
    """
    cutoff = datetime.utcnow() - timedelta(days=7)
    result = await session.execute(
        select(NewsArticle)
        .where(NewsArticle.embedding.isnot(None))
        .where(NewsArticle.published_at >= cutoff)
        .order_by(NewsArticle.embedding.op("<=>")(query_embedding))
        .limit(limit)
    )
    return result.scalars().all()


async def find_similar_signals(
    query_embedding: list[float],
    exclude_signal_id: UUID,
    limit: int,
    session: AsyncSession,
) -> list[tuple[Signal, SignalOutcome | None]]:
    """
    Returns most similar historical signals with their outcome data.
    Uses market_a embedding as the query vector.
    Excludes the current signal being analyzed.
    Returns tuples of (signal, signal_outcome_or_None).
    """
    # Join signals with their market embeddings and outcome data
    result = await session.execute(
        select(Signal, SignalOutcome)
        .join(Market, Signal.market_a_id == Market.id)
        .outerjoin(SignalOutcome, SignalOutcome.signal_id == Signal.id)
        .where(Signal.id != exclude_signal_id)
        .where(Signal.analysis_status == "complete")
        .where(Market.embedding.isnot(None))
        .order_by(Market.embedding.op("<=>")(query_embedding))
        .limit(limit)
    )
    return result.all()
```

**Verify steps:**
1. In Python shell, test directly:
   ```python
   embedding = await embed_texts(["Federal Reserve raises rates"])
   news = await find_relevant_news(embedding[0], limit=5, session=session)
   assert all("fed" in n.title.lower() or "rate" in n.title.lower() for n in news)
   ```
2. Run after a few ingestion cycles: `find_similar_signals` should return signals with `outcome_status` populated once tracking runs

---

### 11 — Signal Analyzer + Cause Taxonomy

**Files to create:**
```
backend/rag/analyzer.py
```

**`backend/rag/analyzer.py`:**

System prompt (base — before learned pattern injection):
```
You are a prediction market analyst specializing in cross-exchange pricing inefficiencies.

Given a detected price signal, relevant news, and historical precedent, produce a concise structured analysis.

CAUSE TAXONOMY — you must classify the signal into exactly one of these causes:
- liquidity_imbalance: one exchange has a thin order book causing price to drift
- information_lag: material news is already priced on one exchange but not the other
- retail_bias: one exchange's user base (typically retail) is mispricing vs the other (more institutional)
- resolution_ambiguity: the two exchanges have different resolution rules for this event type
- stale_price: one exchange has had no recent trades — last price is stale
- unknown: insufficient context to determine cause

RULES:
- Ground every claim in the provided news or market data — never invent facts
- If no relevant news was found, say so explicitly — do not fabricate news context
- Keep every field tight — one to two sentences maximum per field
- Durability: 'durable' means the gap is likely to persist more than 1 hour
- Return ONLY valid JSON — no preamble, no markdown, no explanation outside the JSON
```

User prompt construction:
```python
def _build_user_prompt(signal, market_a, market_b, news, past_signals) -> str:
    parts = [
        f"SIGNAL TYPE: {signal.type}",
        f"MARKET A ({market_a.exchange}): {market_a.question}",
        f"MARKET A YES PRICE: {signal.yes_price_a:.1%}",
    ]
    if market_b:
        parts += [
            f"MARKET B ({market_b.exchange}): {market_b.question}",
            f"MARKET B YES PRICE: {signal.yes_price_b:.1%}",
        ]
    parts.append(f"GAP: {signal.gap_pct:.2f}%")

    if news:
        parts.append("\nRELEVANT NEWS (last 7 days):")
        for i, article in enumerate(news, 1):
            parts.append(f"{i}. [{article.source}] {article.title} ({article.published_at.strftime('%b %d')})")
    else:
        parts.append("\nRELEVANT NEWS: None found in last 7 days.")

    if past_signals:
        parts.append("\nSIMILAR HISTORICAL SIGNALS:")
        for sig, outcome in past_signals:
            outcome_str = outcome.outcome_status if outcome else "outcome not yet tracked"
            parts.append(f"- {sig.gap_pct:.2f}% gap, {sig.type}, outcome: {outcome_str}")

    return "\n".join(parts)
```

Expected output JSON (schema enforced by prompt):
```json
{
  "summary": "string — one paragraph",
  "durability": "durable | noise | uncertain",
  "durability_reason": "string — one sentence",
  "cause": "one of the 6 taxonomy values",
  "cause_confidence": 0.82,
  "news_context": [
    {"headline": "...", "source": "...", "relevance": "...", "published_at": "ISO string"}
  ],
  "historical_precedent": "string — one paragraph",
  "confidence": 7
}
```

Post-processing validation:
```python
VALID_CAUSES = {"liquidity_imbalance", "information_lag", "retail_bias",
                "resolution_ambiguity", "stale_price", "unknown"}
VALID_DURABILITY = {"durable", "noise", "uncertain"}

def _validate_analysis(data: dict) -> dict:
    assert data["cause"] in VALID_CAUSES
    assert data["durability"] in VALID_DURABILITY
    assert 0.0 <= data["cause_confidence"] <= 1.0
    assert 1 <= data["confidence"] <= 10
    return data
```

If validation fails, raise `AnalysisError` — caller sets `analysis_status = 'failed'`.

**Verify steps:**
1. Call manually with a real signal:
   ```python
   result = await analyze_signal(signal, market_a, None, news=[], past_signals=[])
   assert result["cause"] in VALID_CAUSES
   assert result["durability"] in VALID_DURABILITY
   ```
2. Call with no news — result should say "no relevant news found" in summary, not fabricate news
3. Call with past signals — result should reference historical context

---

### 12 — Analysis Task + Learned Prompt Enrichment

**Files to create:**
```
backend/learning/__init__.py
backend/learning/prompt_builder.py
```

**`backend/learning/prompt_builder.py`:**

```python
BASE_SYSTEM_PROMPT = "..."  # the prompt from feature 11

async def build_system_prompt(category: str | None, session: AsyncSession) -> str:
    if not category:
        return BASE_SYSTEM_PROMPT

    patterns = await _load_category_patterns(category, session)
    if not patterns:
        return BASE_SYSTEM_PROMPT  # graceful fallback — never fail

    context_lines = []
    for pattern in patterns:
        if pattern.pattern_type == "category_durability" and pattern.sample_size >= 10:
            context_lines.append(
                f"- In {category} markets, arb signals are durable "
                f"{pattern.metric_value:.0%} of the time (n={pattern.sample_size})"
            )
        elif pattern.pattern_type == "cause_accuracy" and pattern.cause and pattern.sample_size >= 5:
            context_lines.append(
                f"- '{pattern.cause}' cause classification has been correct "
                f"{pattern.metric_value:.0%} of the time (n={pattern.sample_size})"
            )

    if not context_lines:
        return BASE_SYSTEM_PROMPT

    learned_section = (
        f"\nLEARNED PATTERNS FOR {category.upper()} MARKETS "
        f"(from historical data — use to calibrate your analysis):\n"
        + "\n".join(context_lines)
    )
    # Cap at 300 tokens of learned context — never let it dominate the prompt
    if len(learned_section) > 1200:  # ~300 tokens
        learned_section = learned_section[:1200] + "..."

    return BASE_SYSTEM_PROMPT + learned_section
```

**`worker/tasks.py` — `analyze_signal_task`:**

```python
@celery_app.task(bind=True, max_retries=3, default_retry_delay=15)
def analyze_signal_task(self, signal_id: str) -> None:
    import asyncio
    asyncio.run(_analyze_signal_async(UUID(signal_id)))

async def _analyze_signal_async(signal_id: UUID) -> None:
    async with async_session() as session:
        # 1. Load signal + markets
        signal = await session.get(Signal, signal_id)
        market_a = await session.get(Market, signal.market_a_id)
        market_b = await session.get(Market, signal.market_b_id) if signal.market_b_id else None

        # 2. Get query embedding for retrieval
        questions = [market_a.question]
        if market_b:
            questions.append(market_b.question)
        query_embedding = (await embed_texts([" ".join(questions)]))[0]

        # 3. RAG retrieval
        news = await find_relevant_news(query_embedding, limit=settings.NEWS_RETRIEVAL_LIMIT, session=session)
        past = await find_similar_signals(query_embedding, signal_id, limit=settings.HISTORICAL_SIGNAL_LIMIT, session=session)

        # 4. Build enriched prompt
        system_prompt = await build_system_prompt(market_a.category, session)

        # 5. Analyze
        try:
            analysis = await analyze_signal(signal, market_a, market_b, news, past, system_prompt)
            signal.analysis = analysis
            signal.analysis_status = "complete"
        except Exception as e:
            logger.error("[analyze_signal_task] signal_id=%s error=%s", signal_id, e)
            signal.analysis_status = "failed"

        await session.commit()

        # 6. Broadcast
        await ws_manager.broadcast_json({
            "type": "signal_analyzed",
            "data": signal_to_dict(signal),
        })
```

**`worker/tasks.py` — update `ingest_all`:**

After writing signals to DB:
```python
for signal in new_signals:
    analyze_signal_task.delay(str(signal.id))
```

**Verify steps:**
1. After ingestion cycle, wait 5–10 seconds
2. `SELECT analysis_status, count(*) FROM signals GROUP BY analysis_status` — should show mostly 'complete'
3. `SELECT analysis->>'cause', analysis->>'durability' FROM signals WHERE analysis_status = 'complete' LIMIT 5`
4. `SELECT analysis->>'summary' FROM signals WHERE analysis_status = 'complete' LIMIT 1` — read the summary
5. Confirm: `analysis_status = 'failed'` records have meaningful error logged, not stuck as 'pending'

---

## Phase 5 — Outcome Tracking + Self-Improvement
*Goal: the system tracks whether its predictions were correct and learns from the results.*

---

### 13 — Outcome Tracker

**Files to create:**
```
backend/learning/outcome_tracker.py
```

**`backend/learning/outcome_tracker.py`:**

```python
from dataclasses import dataclass

@dataclass
class OutcomeUpdate:
    signal_id: UUID
    time_window: str        # '1h', '4h', '24h'
    gap_pct_now: Decimal
    checked_at: datetime

async def track_signal_outcomes(session: AsyncSession) -> list[OutcomeUpdate]:
    updates = []
    now = datetime.utcnow()

    # Find signals needing each time window check
    for window_hours, window_label, outcome_col, checked_col in [
        (1, "1h", "gap_at_1h", "checked_at_1h"),
        (4, "4h", "gap_at_4h", "checked_at_4h"),
        (24, "24h", "gap_at_24h", "checked_at_24h"),
    ]:
        cutoff = now - timedelta(hours=window_hours)
        result = await session.execute(
            select(Signal, SignalOutcome)
            .outerjoin(SignalOutcome, SignalOutcome.signal_id == Signal.id)
            .where(Signal.detected_at <= cutoff)
            .where(Signal.type.in_(["arb", "correlation"]))  # overround not gap-tracked
            .where(
                or_(
                    SignalOutcome.id.is_(None),              # no outcome row yet
                    getattr(SignalOutcome, outcome_col).is_(None),  # this window not yet checked
                )
            )
            .limit(50)  # cap per run — don't overload the exchange APIs
        )
        signals_to_check = result.all()

        for signal, outcome in signals_to_check:
            try:
                gap_now = await _fetch_current_gap(signal, session)
                if gap_now is not None:
                    updates.append(OutcomeUpdate(
                        signal_id=signal.id,
                        time_window=window_label,
                        gap_pct_now=gap_now,
                        checked_at=now,
                    ))
            except Exception as e:
                logger.warning("[outcome_tracker] signal=%s window=%s error=%s", signal.id, window_label, e)
                continue  # skip this signal — try again next hour

    return updates

async def _fetch_current_gap(signal: Signal, session: AsyncSession) -> Decimal | None:
    market_a = await session.get(Market, signal.market_a_id)
    market_b = await session.get(Market, signal.market_b_id)
    if not market_a or not market_b:
        return None

    # Get most recent price snapshots
    snap_a = await _latest_snapshot(market_a.id, session)
    snap_b = await _latest_snapshot(market_b.id, session)
    if not snap_a or not snap_b:
        return None

    return Decimal(str(abs(float(snap_a.yes_price) - float(snap_b.yes_price)) * 100))
```

Outcome classification (written in worker after receiving updates):
```python
def classify_outcome(original_gap: Decimal, current_gap: Decimal) -> str:
    if current_gap < Decimal("1.0"):
        return "closed"
    ratio = current_gap / original_gap
    if ratio < Decimal("0.5"):
        return "narrowed"
    if ratio <= Decimal("1.0"):
        return "persisted"
    return "widened"
```

**`worker/tasks.py` — `track_outcomes` task:**
```
1. Create ingestion_run(run_type='outcomes', status='running')
2. Call track_signal_outcomes(session) → list[OutcomeUpdate]
3. For each update:
   - Upsert signal_outcomes row (create if not exists, update the specific window column)
   - If all 3 windows now checked: compute final outcome_status from gap_at_24h vs original gap
   - Update signals.outcome_status
4. Update ingestion_run: completed, outcomes_tracked=count
```

**Verify steps:**
1. Create test signals manually with `detected_at` set 2 hours ago
2. Run `track_outcomes` task: `docker compose exec worker celery -A backend.worker.celery_app call backend.worker.tasks.track_outcomes`
3. `SELECT * FROM signal_outcomes WHERE gap_at_1h IS NOT NULL LIMIT 5`
4. `SELECT outcome_status, count(*) FROM signals WHERE outcome_status IS NOT NULL GROUP BY outcome_status`

---

### 14 — Market Resolution Ingestion

**Files to create:**
```
backend/ingestion/resolution.py
```

**`backend/ingestion/resolution.py`:**

Polymarket resolution endpoint:
```
GET https://gamma-api.polymarket.com/markets
Params: closed=true, after=<24h_ago_timestamp>
Look for: active=false AND resolved=true
Resolution outcome: outcomePrices — the winning outcome has price "1", loser has "0"
```

Kalshi resolution endpoint:
```
GET https://api.elections.kalshi.com/trade-api/v2/markets
Params: status=finalized
result field: "yes" or "no"
```

```python
@dataclass
class MarketResolution:
    exchange: str
    external_id: str
    resolved_outcome: str   # 'yes' or 'no'
    resolved_at: datetime

async def fetch_resolutions() -> list[MarketResolution]:
    resolutions = []
    # fetch from both exchanges, normalize, return
    return resolutions
```

**`worker/tasks.py` — `fetch_resolutions` task:**
```
1. Create ingestion_run(run_type='resolutions', status='running')
2. fetch_resolutions() → list[MarketResolution]
3. For each resolution:
   - UPDATE markets SET resolved_outcome=?, resolved_at=? WHERE exchange=? AND external_id=?
   - Find signals where market_a_id or market_b_id = this market's id
   - UPDATE signals SET market_resolved_outcome=? for those signals
4. Update ingestion_run: completed
```

**Verify steps:**
1. After a market resolves on either exchange, check: `SELECT question, resolved_outcome, resolved_at FROM markets WHERE resolved_outcome IS NOT NULL LIMIT 5`
2. `SELECT count(*) FROM signals WHERE market_resolved_outcome IS NOT NULL`

---

### 15 — Pattern Extractor + Calibrator

**Files to create:**
```
backend/learning/pattern_extractor.py
backend/learning/calibrator.py
```

**`backend/learning/pattern_extractor.py`:**

Only runs on signals with BOTH `outcome_status` AND `market_resolved_outcome` populated.
Minimum 50 such signals required.

Patterns computed:

**Pattern 1: Category durability rate**
```sql
SELECT m.category,
       COUNT(*) as total,
       SUM(CASE WHEN s.outcome_status IN ('persisted', 'widened') THEN 1 ELSE 0 END) as durable_count
FROM signals s
JOIN markets m ON s.market_a_id = m.id
WHERE s.outcome_status IS NOT NULL
GROUP BY m.category
HAVING COUNT(*) >= 10
```
→ LearnedPattern(pattern_type='category_durability', category=cat, metric_value=durable_count/total, sample_size=total)

**Pattern 2: Confidence calibration**
Group signals by confidence score bucket (1-3, 4-6, 7-10).
Within each bucket, compute actual durability rate.
A well-calibrated model: confidence 7-10 should correlate with higher durability.

**Pattern 3: Hour-of-day gap persistence**
Group by `EXTRACT(HOUR FROM detected_at)`.
Compute average gap persistence ratio per hour.
Some hours (e.g. overnight) may have more stale prices → more noise signals.

**`backend/learning/calibrator.py`:**

For each cause type, compute:
```sql
SELECT s.analysis->>'cause' as cause,
       COUNT(*) as total,
       SUM(CASE WHEN s.outcome_status IN ('persisted', 'widened') THEN 1 ELSE 0 END) as correct_durable,
       SUM(CASE WHEN s.outcome_status IN ('closed', 'narrowed') THEN 1 ELSE 0 END) as correct_noise
FROM signals s
WHERE s.analysis_status = 'complete'
AND s.outcome_status IS NOT NULL
GROUP BY s.analysis->>'cause'
HAVING COUNT(*) >= 5
```

"Correct" means: if LLM said durable AND outcome was persisted/widened → correct. If LLM said noise AND outcome was closed/narrowed → correct.

→ LearnedPattern(pattern_type='cause_accuracy', cause=cause, metric_value=accuracy_rate, sample_size=total)

**`worker/tasks.py` — `extract_patterns` task:**
```
1. Create ingestion_run(run_type='patterns', status='running')
2. Count signals with both outcome fields — if < 50, log warning, mark completed (not failed)
3. extract_patterns(session) → list[LearnedPattern]
4. compute_cause_accuracy(session) → list[LearnedPattern]
5. Upsert all patterns: ON CONFLICT (pattern_type, category, cause) DO UPDATE
6. Log: "[extract_patterns] computed N patterns from M signals"
7. Update ingestion_run: completed
```

**Verify steps:**
1. After running with enough data: `SELECT pattern_type, category, cause, metric_value, sample_size FROM learned_patterns`
2. Confirm values are between 0 and 1
3. Confirm sample_size matches manual count
4. Run again — values update, no duplicates
5. Trigger `analyze_signal_task` for a new signal — system prompt should include learned pattern text

---

## Phase 6 — API Layer
*Goal: clean typed REST endpoints serving all data the frontend needs.*

---

### 16 — Markets + Signals + Insights API

**Files to create:**
```
backend/schemas/__init__.py
backend/schemas/market.py
backend/schemas/signal.py
backend/schemas/ingestion_run.py
backend/api/markets.py
backend/api/signals.py
backend/api/insights.py
```

**`backend/schemas/market.py`:**
```python
class MarketResponse(BaseModel):
    id: UUID
    exchange: str
    question: str
    category: str | None
    yes_price: Decimal
    no_price: Decimal
    volume_24h: Decimal
    is_active: bool
    resolved_outcome: str | None
    model_config = {"from_attributes": True}

class PriceSnapshotResponse(BaseModel):
    yes_price: Decimal
    no_price: Decimal
    captured_at: datetime

class MarketDetailResponse(MarketResponse):
    price_history: list[PriceSnapshotResponse]  # last 100 snapshots
```

**`backend/schemas/signal.py`:**
```python
class NewsContextItem(BaseModel):
    headline: str
    source: str
    relevance: str
    published_at: str

class SignalAnalysis(BaseModel):
    summary: str
    durability: str
    durability_reason: str
    cause: str
    cause_confidence: float
    news_context: list[NewsContextItem]
    historical_precedent: str
    confidence: int

class SignalResponse(BaseModel):
    id: UUID
    type: str
    market_a: MarketResponse
    market_b: MarketResponse | None
    gap_pct: Decimal
    implied_profit_pct: Decimal | None
    overpriced_side: str | None
    analysis: SignalAnalysis | None
    analysis_status: str
    outcome_status: str | None
    detected_at: datetime
    model_config = {"from_attributes": True}
```

**`backend/api/markets.py`:**
```
GET /markets
  Query params: exchange (optional), category (optional), page (default 1), page_size (default 50)
  Returns: { markets: list[MarketResponse], total: int, page: int }

GET /markets/{market_id}
  Returns: MarketDetailResponse with last 100 price_snapshots
  Raises 404 if not found
```

**`backend/api/signals.py`:**
```
GET /signals
  Query params: type (optional: arb/overround/correlation), page, page_size (default 50)
  Returns: { signals: list[SignalResponse], total: int }
  Order: detected_at DESC
  Each signal includes nested market_a and market_b objects

GET /signals/history
  Query params: type, from_date, to_date, outcome_status, page, page_size
  Returns: same shape as /signals
  Useful for filtering resolved signals
```

**`backend/api/insights.py`:**
```
GET /insights/patterns
  Returns all learned_patterns grouped by pattern_type
  Returns empty list gracefully if no patterns computed yet

GET /insights/calibration
  Returns cause accuracy scores formatted for chart:
  { cause: str, accuracy: float, sample_size: int }[]

GET /insights/system
  Returns last 10 runs per run_type:
  { run_type: str, runs: IngestionRunResponse[] }[]
```

**`backend/main.py`** — add all new routers.

**Verify steps:**
1. `curl localhost:8000/markets` — returns paginated market list with correct fields
2. `curl localhost:8000/signals` — returns signals with nested market_a, market_b, and analysis
3. `curl "localhost:8000/signals?type=arb"` — filters correctly
4. `curl localhost:8000/insights/patterns` — returns `[]` gracefully if no patterns yet
5. `curl localhost:8000/insights/system` — returns ingestion run history

---

### 17 — WebSocket Signal Stream

**Files to create:**
```
backend/api/websocket.py
backend/api/ws_manager.py
```

**`backend/api/ws_manager.py`:**
```python
from fastapi import WebSocket
import json

class ConnectionManager:
    def __init__(self):
        self.active_connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active_connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active_connections.discard(ws)

    async def broadcast_json(self, data: dict) -> None:
        dead = set()
        for ws in self.active_connections:
            try:
                await ws.send_json(data)
            except Exception:
                dead.add(ws)
        self.active_connections -= dead

ws_manager = ConnectionManager()  # module-level singleton
```

**`backend/api/websocket.py`:**
```python
@router.websocket("/ws/signals")
async def websocket_endpoint(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        while True:
            # Keep connection alive — client sends pings
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
```

Two message types broadcast from `worker/tasks.py`:
```json
{ "type": "signal_new", "data": { ...SignalResponse } }
{ "type": "signal_analyzed", "data": { ...SignalResponse with analysis } }
```

**Verify steps:**
1. Connect with `wscat -c ws://localhost:8000/ws/signals`
2. Trigger an ingestion cycle — see `signal_new` messages appear
3. Wait 5–10 seconds — see `signal_analyzed` messages for the same signals
4. Disconnect and reconnect — connection handled cleanly
5. Open 3 simultaneous connections — all receive broadcasts

---

## Phase 7 — Dashboard
*Goal: a dark, data-dense dashboard that shows everything the system is doing in real time.*

---

### 18 — React App Scaffold + Navbar + Stats Bar

**Files to create:**
```
frontend/index.html
frontend/package.json
frontend/vite.config.ts
frontend/tsconfig.json
frontend/tailwind.config.ts
frontend/src/main.tsx
frontend/src/App.tsx
frontend/src/index.css
frontend/src/api/signals.ts
frontend/src/api/markets.ts
frontend/src/api/insights.ts
frontend/src/components/layout/Navbar.tsx
frontend/src/components/dashboard/StatsBar.tsx
frontend/src/components/dashboard/StatCard.tsx
frontend/src/pages/Dashboard.tsx
```

**`frontend/tailwind.config.ts`** — full config from ui-tokens.md. All color tokens defined. Font family set to Inter + JetBrains Mono.

**`frontend/src/index.css`** — import Inter and JetBrains Mono from Google Fonts. Set base `bg-page` on `body`.

**`StatsBar.tsx`** — 4 stat cards in a grid:
- Markets Tracked — `GET /markets` total count
- Active Signals — `GET /signals` total count (last 24h)
- Avg Arb Gap — average `gap_pct` from arb signals today
- Last Ingestion — relative time since last completed ingestion run (`GET /insights/system`)

Stats poll every 30 seconds via `useEffect` + `setInterval`.

**`Navbar.tsx`** — Logo (green dot + "Arbitex"), nav links (Dashboard / Markets / History / Insights), live indicator.

Live indicator state: fetched from `GET /insights/system`, shows seconds since last ingestion run. Updates every second with `setInterval`.

**Verify steps:**
1. `docker compose up` — frontend loads at `localhost:5173`
2. Navbar renders with all 4 links
3. Stats bar shows real numbers from the API
4. Live indicator counts up in real time
5. Stats refresh every 30 seconds without page reload

---

### 19 — Live Signal Feed + Analysis Panels

**Files to create:**
```
frontend/src/hooks/useWebSocket.ts
frontend/src/hooks/useSignals.ts
frontend/src/components/signals/SignalCard.tsx
frontend/src/components/signals/SignalAnalysis.tsx
frontend/src/components/common/SignalTypeBadge.tsx
frontend/src/components/common/ExchangeBadge.tsx
frontend/src/components/common/DurabilityBadge.tsx
frontend/src/components/common/CauseBadge.tsx
frontend/src/components/common/OutcomeTag.tsx
frontend/src/components/common/EmptyState.tsx
```

**`useWebSocket.ts`:**
```typescript
export function useWebSocket(url: string) {
  const [signals, setSignals] = useState<Signal[]>([]);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    function connect() {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        setTimeout(connect, 3000);  // reconnect after 3s
      };
      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        if (msg.type === "signal_new") {
          setSignals(prev => [msg.data, ...prev].slice(0, 100));  // cap at 100
        } else if (msg.type === "signal_analyzed") {
          setSignals(prev => prev.map(s => s.id === msg.data.id ? msg.data : s));
        }
      };

      // Keepalive ping every 30s
      const ping = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send("ping");
      }, 30000);

      ws.onclose = () => {
        clearInterval(ping);
        setConnected(false);
        setTimeout(connect, 3000);
      };
    }
    connect();
    return () => wsRef.current?.close();
  }, [url]);

  return { signals, connected };
}
```

**`SignalCard.tsx`** — collapsed by default, chevron in top-right:
```
[ARB badge] [Polymarket badge] [Kalshi badge]         [expand chevron]
Market question text (max 2 lines, truncate)
$gap_pct% gap · est. $profit% profit                  2 min ago
```

Expanded state adds `SignalAnalysis` below a `border-t border-default`.

**`SignalAnalysis.tsx`** — three render states:
- `analysis_status === 'pending'`: 3 skeleton lines (`animate-pulse bg-surface-raised`)
- `analysis_status === 'failed'`: "Analysis unavailable" in `text-xs text-text-muted`
- `analysis_status === 'complete'`: full panel

Full panel layout (top to bottom):
1. `DurabilityBadge` + `CauseBadge` in a row
2. Summary paragraph
3. "News context" label + list (up to 5 items)
4. "Historical precedent" label + paragraph
5. `Confidence: N/10` bottom right in `font-mono text-xs text-text-muted`

**`CauseBadge.tsx`** — always neutral color (`bg-surface-raised border-border-strong text-text-secondary`). Displays cause as sentence case ("Liquidity imbalance").

**`useSignals.ts`** — fallback polling: `GET /signals` every 30s when WebSocket unavailable.

**Verify steps:**
1. Open dashboard — signal cards appear after first ingestion cycle
2. Cards start with skeleton loader (analysis pending) then populate with analysis
3. Expand a card — analysis panel appears smoothly
4. Collapse and re-expand — state preserved
5. Kill the WebSocket from backend — frontend reconnects automatically after 3s
6. Open 2 browser tabs — both receive signals simultaneously

---

### 20 — Markets Page + Price Chart

**Files to create:**
```
frontend/src/pages/Markets.tsx
frontend/src/pages/MarketDetail.tsx
frontend/src/components/markets/MarketRow.tsx
frontend/src/components/charts/PriceChart.tsx
```

**`Markets.tsx`** — page layout:
- Search bar: filter by question text (client-side filter on loaded data)
- Dropdown filters: Exchange (All / Polymarket / Kalshi), Category (All / Politics / Economics / Crypto / Sports / Other)
- Paginated table — 50 markets per page
- Each `MarketRow`: exchange badge, question (truncated), category, YES price, NO price, 24h volume, resolved badge if resolved
- Clicking a row → `/markets/{id}`

**`MarketRow.tsx`** — all numeric values in `font-mono`. YES/NO prices as percentages. Volume formatted as `$1.2M` etc.

**`MarketDetail.tsx`** — two sections:
1. Market info card: question, exchange badge, category, current prices, volume, resolution status
2. Price history card: `PriceChart` with last 100 snapshots

**`PriceChart.tsx`:**
```typescript
// Recharts LineChart — full config from ui-rules.md
// X axis: timestamp formatted as "Jun 10 14:30"
// Y axis: 0–1 formatted as percentage
// Line: accent color #818cf8, strokeWidth 2, no dots
// Tooltip: dark theme from ui-tokens.md
// ResponsiveContainer height 200px
```

**Verify steps:**
1. `/markets` loads with correct data
2. Exchange filter shows only Polymarket or only Kalshi markets
3. Category filter works
4. Clicking a market opens detail page
5. Price chart renders with real historical data — multiple data points from ingestion cycles

---

### 21 — Insights Page

**Files to create:**
```
frontend/src/pages/Insights.tsx
frontend/src/components/insights/InsightPatternRow.tsx
frontend/src/components/charts/CalibrationChart.tsx
```

**`Insights.tsx`** — three sections, all always visible:

**Section 1: Pattern Library**
- Card title: "Pattern library"
- Fetches `GET /insights/patterns`
- Table: Category, Pattern Type, Durability Rate, Sample Size, Computed At (relative)
- Metric value colored: green > 70%, amber 50–70%, red < 50%
- Empty state: "Patterns appear after 50+ signals resolve. Check back in a few days."

**Section 2: Cause Calibration**
- Card title: "Cause classifier accuracy"
- Fetches `GET /insights/calibration`
- `CalibrationChart` — horizontal `BarChart` from Recharts
  - One bar per cause type
  - X axis: 0–100% accuracy
  - Bar color: green/amber/red based on threshold
  - Labels: cause name on Y axis, accuracy % on bar
- Below chart: `text-xs text-text-muted` — "Accuracy = how often the classified cause matched the actual observed resolution outcome"
- Empty state: "Need 5+ resolved signals per cause type"

**Section 3: Pipeline Health**
- Card title: "Pipeline health"
- Fetches `GET /insights/system`
- One row per run_type (markets / news / outcomes / resolutions / patterns)
- Columns: Run Type, Last Status (colored dot), Last Run (relative time), Count, Duration
- Failed rows: entire row text in `text-text-danger`

**Verify steps:**
1. Page loads with all 3 sections visible
2. Empty states show correctly before enough data accumulates
3. After patterns run: table populates with real values
4. After 5+ resolved signals per cause: calibration chart renders
5. Pipeline health shows all 5 run types with correct status dots

---

### 22 — History Page

**Files to create:**
```
frontend/src/pages/History.tsx
```

**`History.tsx`** — full signal history with filtering:

Controls (top of page):
- Signal type dropdown: All / Arb / Overround / Correlation
- Outcome filter dropdown: All / Closed / Narrowed / Persisted / Widened / Unresolved
- Date range picker: From date, To date (native `<input type="date">`)
- Clear filters button

Table: paginated, 50 per page
Each row:
- Type badge
- Market question(s) — if arb/correlation, show "Market A vs Market B" truncated
- Gap %
- `OutcomeTag` — shown when `outcome_status` is populated
- Detected at (relative time)
- Expand chevron

Expanding a row shows `SignalAnalysis` inline — same component reused from Dashboard.

**`OutcomeTag.tsx`** — pill badge, 4 states from ui-registry.md. Not rendered when `outcome_status` is null.

**Verify steps:**
1. `/history` loads with all signals
2. Type filter works — `?type=arb` in API call
3. Outcome filter works — `?outcome_status=closed` in API call
4. Date range filter works
5. Expanding a row shows full analysis
6. `OutcomeTag` appears on signals where `outcome_status` is set
7. Signals without outcomes show no tag — not a placeholder

---

## Build Order Summary

| # | Feature | Phase | Verifiable By |
|---|---------|-------|---------------|
| 01 | Docker + Scaffold | Foundation | `GET /health` returns ok |
| 02 | DB Schema + Migrations | Foundation | HNSW indexes exist |
| 03 | Celery + Beat | Foundation | 5 tasks fire on schedule |
| 04 | Market Ingestion | Ingestion | Both exchanges in DB |
| 05 | Embeddings + Cache | Ingestion | Redis cache hits on 2nd run |
| 06 | Arbitrage Detector | Detection | Arb signals in DB |
| 07 | Overround Detector | Detection | Overround signals in DB |
| 08 | Correlation Detector | Detection | Correlation signals in DB |
| 09 | News Ingestion | RAG | 50–120 articles with embeddings |
| 10 | RAG Retriever | RAG | Relevant news returned per query |
| 11 | Signal Analyzer | RAG | Analysis JSON matches schema |
| 12 | Analysis Task + Prompts | RAG | Signals analyzed within 10s |
| 13 | Outcome Tracker | Learning | Gap tracked at 1h/4h/24h |
| 14 | Market Resolution | Learning | Resolved outcomes in DB |
| 15 | Pattern Extractor | Learning | Patterns table populates |
| 16 | REST API | API | All endpoints typed + correct |
| 17 | WebSocket | API | signal_new + signal_analyzed received |
| 18 | Scaffold + Stats Bar | Dashboard | Stats show real numbers |
| 19 | Signal Feed + Analysis | Dashboard | Live cards with analysis panels |
| 20 | Markets + Price Chart | Dashboard | Chart renders price history |
| 21 | Insights Page | Dashboard | 3 sections with empty states |
| 22 | History Page | Dashboard | Filters + OutcomeTag work |

---

## Quality Gates

Before moving from one phase to the next, ALL verify steps in the current phase must pass.

**Between Phase 2 and 3:** Both exchanges must have real data in the DB. Embeddings must be cached.

**Between Phase 3 and 4:** At least one signal of each type must exist in the DB with `analysis_status = 'pending'`.

**Between Phase 4 and 5:** At least 10 signals must have `analysis_status = 'complete'` with valid JSON analysis.

**Between Phase 5 and 6:** At least 1 signal must have `outcome_status` set. Resolution ingestion must have run at least once.

**Between Phase 6 and 7:** All API endpoints must return correct data. WebSocket must broadcast both message types.

**Phase 7 completion:** All 5 dashboard pages render with real data. No hardcoded values anywhere in the frontend.
