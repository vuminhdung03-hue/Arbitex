# Library Docs

Project-specific usage patterns for every third party library in this project. Read the relevant section before implementing any feature that touches these libraries.

---

## FastAPI

### App Setup

```python
# backend/main.py

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.config import settings
from backend.api import markets, signals, health, websocket

app = FastAPI(title="Arbitex API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS.split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(markets.router)
app.include_router(signals.router)
app.include_router(health.router)
app.include_router(websocket.router)
```

### Dependency Injection — DB Session

```python
# database.py
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

engine = create_async_engine(settings.DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)

async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session

# In route handler
from fastapi import Depends
from backend.database import get_session

@router.get("/")
async def list_signals(session: AsyncSession = Depends(get_session)):
    ...
```

**Rules:**
- Always use `Depends(get_session)` for DB access in route handlers — never instantiate sessions manually in routes
- `expire_on_commit=False` is required for async sessions — always set this
- Never use synchronous SQLAlchemy in async context

---

## SQLAlchemy (Async)

### Model Definition

```python
# models/signal.py

from sqlalchemy import String, Numeric, DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from datetime import datetime
from uuid import UUID, uuid4

class Base(DeclarativeBase):
    pass

class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    type: Mapped[str] = mapped_column(String(20))
    gap_pct: Mapped[float] = mapped_column(Numeric(6, 4))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
```

### Queries

```python
from sqlalchemy import select

# Select with filter
result = await session.execute(
    select(Signal)
    .where(Signal.type == "arb")
    .order_by(Signal.detected_at.desc())
    .limit(50)
    .offset(0)
)
signals = result.scalars().all()

# Insert
signal = Signal(type="arb", gap_pct=0.045)
session.add(signal)
await session.commit()
await session.refresh(signal)

# Upsert (markets table — update on conflict)
from sqlalchemy.dialects.postgresql import insert

stmt = insert(Market).values(**market_data)
stmt = stmt.on_conflict_do_update(
    index_elements=["exchange", "external_id"],
    set_={"yes_price": stmt.excluded.yes_price, "updated_at": datetime.utcnow()},
)
await session.execute(stmt)
await session.commit()
```

**Rules:**
- Always `await session.commit()` after mutations
- Always `await session.refresh(obj)` if you need the updated object back
- Use upsert (`on_conflict_do_update`) for markets — exchange + external_id is unique

---

## Alembic

### Configuration

Alembic uses async engine. `alembic/env.py` must use `run_async_migrations()` pattern.

```python
# alembic/env.py (key parts)

from backend.models import Base  # import all models so they register with metadata
from backend.config import settings

def run_migrations_online() -> None:
    connectable = create_async_engine(settings.DATABASE_URL)

    async def run_async_migrations():
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)

    asyncio.run(run_async_migrations())
```

### Commands

```bash
# Create new migration
alembic revision --autogenerate -m "description"

# Apply all pending migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1
```

**Rules:**
- Always import all models in `alembic/env.py` — autogenerate only detects models that have been imported
- Run migrations automatically on backend container startup via a startup script
- Never write raw SQL in migration files — use Alembic operations

---

## Celery

### App Configuration

```python
# worker/celery_app.py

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
)
```

### Beat Schedule

```python
# worker/beat_schedule.py

from celery.schedules import crontab
from backend.config import settings

beat_schedule = {
    "ingest-all": {
        "task": "backend.worker.tasks.ingest_all",
        "schedule": settings.INGESTION_INTERVAL_SECS,  # seconds
    },
}
```

### Task Pattern

```python
# worker/tasks.py

from backend.worker.celery_app import celery_app
import logging

logger = logging.getLogger(__name__)

@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def ingest_all(self) -> None:
    import asyncio
    asyncio.run(_ingest_all_async())

async def _ingest_all_async() -> None:
    # all async DB and HTTP logic here
    pass
```

**Important:** Celery tasks are synchronous. Use `asyncio.run()` to call async functions from tasks. Keep the `@celery_app.task` wrapper thin — put all logic in an async helper.

**Rules:**
- Always use `asyncio.run()` to bridge Celery (sync) to async DB/HTTP code
- Always set `max_retries` and `default_retry_delay`
- Always update `ingestion_run` status to 'failed' before raising for retry
- Never import from `api/` inside task code

---

## httpx

### Async Client Pattern

```python
# ingestion/polymarket.py

import httpx
import logging
from backend.config import settings

logger = logging.getLogger(__name__)

async def fetch_polymarket_markets() -> list[NormalizedMarket]:
    async with httpx.AsyncClient(
        base_url=settings.POLYMARKET_API_BASE,
        timeout=httpx.Timeout(10.0, connect=5.0),
        headers={"Accept": "application/json"},
    ) as client:
        try:
            response = await client.get("/markets", params={"active": "true", "limit": 100})
            response.raise_for_status()
            return _normalize(response.json())
        except httpx.TimeoutException:
            logger.error("[polymarket] Request timed out")
            return []
        except httpx.HTTPStatusError as e:
            logger.error("[polymarket] HTTP %s", e.response.status_code)
            return []
        except Exception as e:
            logger.error("[polymarket] Unexpected error: %s", e)
            return []
```

**Rules:**
- Always use `async with httpx.AsyncClient()` — never reuse clients across requests in tasks
- Always set explicit timeout — `httpx.Timeout(10.0, connect=5.0)` for all exchange calls
- Always call `response.raise_for_status()` to surface HTTP errors
- Always return empty list on any failure — never raise from ingestion clients
- Never use `requests` — always `httpx`

---

## Polymarket API

### Public Endpoints Used

```
Base: https://gamma-api.polymarket.com

GET /markets
  params:
    active: true          — only active markets
    limit: 100            — max per page
    offset: 0             — pagination
  response: { markets: [...] }

Each market object:
  id: string              — use as external_id
  question: string        — human readable question
  slug: string            — URL slug — use for cross-exchange matching
  outcomePrices: string[] — stringified floats e.g. ["0.65", "0.35"] — YES is [0], NO is [1]
  volume: string          — total volume as string — parse to float
  liquidity: string       — available liquidity as string — parse to float
  active: boolean
  closed: boolean
```

### Normalization

```python
def _normalize(data: dict) -> list[NormalizedMarket]:
    markets = []
    for m in data.get("markets", []):
        try:
            prices = m.get("outcomePrices", ["0.5", "0.5"])
            markets.append(NormalizedMarket(
                exchange="polymarket",
                external_id=m["id"],
                slug=m.get("slug", ""),
                question=m["question"],
                yes_price=float(prices[0]),
                no_price=float(prices[1]),
                volume_24h=float(m.get("volume", 0)),
                liquidity=float(m.get("liquidity", 0)),
            ))
        except (KeyError, ValueError, IndexError):
            continue  # skip malformed markets
    return markets
```

**Rules:**
- `outcomePrices` is a list of strings — always parse to float
- Skip individual malformed markets — never let one bad record fail the whole fetch
- Prices are already 0.0–1.0 — no conversion needed

---

## Kalshi API

### Public Endpoints Used

```
Base: https://api.elections.kalshi.com

GET /trade-api/v2/markets
  params:
    status: open          — only active markets
    limit: 100
    cursor: ""            — pagination cursor
  response: { markets: [...], cursor: string }

Each market object:
  ticker: string          — use as external_id (e.g. "PRES-2024-DEM")
  title: string           — human readable question
  yes_bid: number         — best YES bid price in cents (0-99)
  yes_ask: number         — best YES ask price in cents (0-99)
  volume: number          — total contracts traded
  open_interest: number
  status: string          — "open" when active
```

### Normalization

```python
def _normalize(data: dict) -> list[NormalizedMarket]:
    markets = []
    for m in data.get("markets", []):
        try:
            # Kalshi prices are in cents — divide by 100
            yes_mid = ((m.get("yes_bid", 50) + m.get("yes_ask", 50)) / 2) / 100
            markets.append(NormalizedMarket(
                exchange="kalshi",
                external_id=m["ticker"],
                slug=m["ticker"].lower().replace("-", "_"),
                question=m["title"],
                yes_price=yes_mid,
                no_price=round(1.0 - yes_mid, 4),
                volume_24h=float(m.get("volume", 0)),
                liquidity=0.0,  # Kalshi does not expose liquidity directly
            ))
        except (KeyError, ValueError):
            continue
    return markets
```

**Rules:**
- Kalshi prices are in cents (0-99) — always divide by 100
- Use midpoint of bid/ask as the effective price for signal detection
- `liquidity` is not available from Kalshi — store as 0.0
- Ticker is the external_id — normalize slug by lowercasing and replacing dashes with underscores

---

## Pydantic v2

### Settings

```python
# config.py

from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str
    POLYMARKET_API_BASE: str = "https://gamma-api.polymarket.com"
    KALSHI_API_BASE: str = "https://api.elections.kalshi.com"
    ARB_THRESHOLD_PCT: float = 5.0
    OVERROUND_THRESHOLD_PCT: float = 5.0
    INGESTION_INTERVAL_SECS: int = 600
    ANALYSIS_MODE: str = "on_demand"
    ENABLE_CORRELATION_DETECTION: bool = False
    WS_AUTH_TOKEN: str = "dev-ws-token-change-me"
    CORS_ORIGINS: str = "http://localhost:5173"

    model_config = {"env_file": ".env", "extra": "ignore"}

settings = Settings()
```

**Rules:**
- `settings` is a module-level singleton — import it, never instantiate Settings() in functions
- All required variables (no default) will raise at startup if missing — this is intentional
- `extra = "ignore"` prevents errors from unexpected env variables

---

## Recharts (Frontend)

### Price History Chart

```typescript
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from "recharts";

type DataPoint = { time: string; yes_price: number };

export function PriceChart({ data }: { data: DataPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <LineChart data={data}>
        <XAxis dataKey="time" tick={{ fontSize: 11 }} />
        <YAxis domain={[0, 1]} tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} />
        <Tooltip formatter={(v: number) => `${(v * 100).toFixed(1)}%`} />
        <Line type="monotone" dataKey="yes_price" stroke="#7C5CFC" dot={false} strokeWidth={2} />
      </LineChart>
    </ResponsiveContainer>
  );
}
```

**Rules:**
- Always wrap in `ResponsiveContainer` — never set fixed width on charts
- Y axis domain is always `[0, 1]` — prices are stored as 0.0–1.0
- Format display values as percentages — multiply by 100 in `tickFormatter` and `Tooltip formatter`
- `dot={false}` for dense time-series data — dots make charts noisy at scale

---

## OpenAI (Embeddings + Chat)

### Embeddings — `rag/embedder.py`

```python
from openai import AsyncOpenAI
from backend.config import settings

client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    response = await client.embeddings.create(
        model="text-embedding-3-small",  # always this model — 1536 dims
        input=texts,                      # batch up to 100 at once
    )
    # responses are in same order as input
    return [item.embedding for item in response.data]
```

**Rules:**
- Model is always `text-embedding-3-small` — dimension is always 1536 — never change this
- Always batch embed — never call one text at a time in a loop
- Max batch size 100 — never exceed this in one API call
- This is the only module that calls OpenAI embeddings — never call directly from tasks or detectors
- Always handle `openai.RateLimitError` with exponential backoff and retry

### Chat Completion — `rag/analyzer.py`

```python
from openai import AsyncOpenAI

client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)

response = await client.chat.completions.create(
    model="gpt-4o-mini",           # always gpt-4o-mini for signal analysis — fast + cheap
    temperature=0.3,               # deterministic — never above 0.4 for analysis
    response_format={"type": "json_object"},
    messages=[
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ],
    max_tokens=600,                # analysis is concise — never needs more
)

result = json.loads(response.choices[0].message.content)
```

**Rules:**
- Model is always `gpt-4o-mini` for signal analysis — never gpt-4o (too slow for high-frequency analysis)
- Always use `response_format={"type": "json_object"}` — always parse as JSON
- Temperature always 0.3 — analysis must be grounded, not creative
- Always validate parsed JSON keys match expected schema before saving to DB
- Wrap in try/except — on parse failure, set `analysis_status = 'failed'`, never crash the worker

---

## pgvector (SQLAlchemy)

### Model Definition

```python
# models/market.py

from pgvector.sqlalchemy import Vector
from sqlalchemy.orm import Mapped, mapped_column

class Market(Base):
    __tablename__ = "markets"
    # ... other columns ...
    embedding: Mapped[list[float] | None] = mapped_column(Vector(1536), nullable=True)
```

### HNSW Index (in Alembic migration)

```python
from alembic import op

def upgrade():
    # After creating table, add HNSW index for fast cosine similarity search
    op.execute("""
        CREATE INDEX markets_embedding_idx
        ON markets
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
    op.execute("""
        CREATE INDEX news_articles_embedding_idx
        ON news_articles
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
```

### Cosine Similarity Query

```python
# rag/retriever.py

from pgvector.sqlalchemy import Vector
from sqlalchemy import select, func

async def find_relevant_news(
    query_embedding: list[float],
    limit: int,
    session: AsyncSession,
) -> list[NewsArticle]:
    # <=> is cosine distance — lower is more similar
    # 1 - cosine_distance = cosine_similarity
    result = await session.execute(
        select(NewsArticle)
        .where(NewsArticle.published_at > datetime.utcnow() - timedelta(days=7))
        .where(NewsArticle.embedding.isnot(None))
        .order_by(NewsArticle.embedding.op("<=>")(query_embedding))
        .limit(limit)
    )
    return result.scalars().all()
```

**Rules:**
- `<=>` is cosine distance — use it for `ORDER BY` (ascending = most similar first)
- Always filter `WHERE embedding IS NOT NULL` — markets without embeddings are not yet processed
- Always filter news by recency — never retrieve articles older than 7 days for signal context
- HNSW index must exist before running similarity queries at scale — migrations create it
- Embedding dimension must match the model — always 1536 for text-embedding-3-small

---

## News Sources (all free)

Three completely free news sources replace any paid news API. No API keys that cost money. No rate limits that matter. All produce the same `NormalizedArticle` shape.

---

### RSS Feeds — `feedparser`

**What RSS is:** RSS (Really Simple Syndication) is a standard XML format that news websites publish automatically. It's a file at a fixed URL that always contains the site's latest articles — title, summary, link, publication date. You fetch the URL and parse the XML. No authentication, no rate limits, completely free because the website already generates it for other purposes.

**Installation:** `feedparser==6.0.11` — add to `requirements.txt`.

**Usage pattern:**

```python
import feedparser
import asyncio

async def parse_feed(url: str) -> feedparser.FeedParserDict:
    # feedparser.parse is synchronous — run in executor to avoid blocking the event loop
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, feedparser.parse, url)

feed = await parse_feed("https://feeds.reuters.com/reuters/politicsNews")

# Feed metadata
feed.feed.title          # "Reuters - Politics"
feed.feed.link           # "https://reuters.com"

# Entries
for entry in feed.entries:
    entry.title          # article title
    entry.link           # article URL
    entry.summary        # article description/summary
    entry.published      # publication date string — parse with dateutil.parser.parse()
    entry.get("summary") # always use .get() — not all feeds have all fields
```

**Active RSS feeds for Arbitex:**

| Category    | Source              | URL                                                      |
| ----------- | ------------------- | -------------------------------------------------------- |
| politics    | Reuters Politics    | https://feeds.reuters.com/reuters/politicsNews           |
| elections   | Politico            | https://rss.politico.com/politics-news.xml               |
| economics   | Reuters Business    | https://feeds.reuters.com/reuters/businessNews           |
| fed         | Federal Reserve     | https://www.federalreserve.gov/feeds/press_all.xml       |
| crypto      | CoinDesk            | https://www.coindesk.com/arc/outboundfeeds/rss/          |
| crypto      | Decrypt             | https://decrypt.co/feed                                  |
| general     | BBC World           | https://feeds.bbci.co.uk/news/world/rss.xml              |
| general     | NPR News            | https://feeds.npr.org/1001/rss.xml                       |

**Rules:**
- Always run `feedparser.parse` in `asyncio.run_in_executor` — it's blocking I/O, never call directly in async context
- Always use `.get()` on entry fields — field presence varies across feeds
- Always parse `entry.published` with `dateutil.parser.parse()` — format varies across feeds
- Skip entries older than 48 hours — older articles are stale for signal context
- Skip entries with no `link` or `title` — malformed entries exist
- Never crash on a single bad feed — wrap each feed in try/except, log warning, continue

---

### The Guardian Open API — free key, no payment

Register at `https://open-platform.theguardian.com/access/` — free developer key, no credit card. Returns full article trail text (200–500 word summary), not just headlines. 5,000 calls/day free tier — far more than Arbitex needs.

**Base URL:** `https://content.guardianapis.com`

**Endpoint used:**
```
GET /search
Params:
  section:      politics | us-news | world | business | technology
  api-key:      GUARDIAN_API_KEY
  show-fields:  trailText          ← this gives the article summary
  page-size:    10                 ← 10 articles per section
  order-by:     newest
  from-date:    YYYY-MM-DD         ← filter to last 2 days
```

**Response shape:**
```json
{
  "response": {
    "results": [
      {
        "webUrl": "https://theguardian.com/...",
        "webTitle": "Article headline",
        "webPublicationDate": "2025-06-10T14:30:00Z",
        "fields": {
          "trailText": "Article summary paragraph..."
        }
      }
    ]
  }
}
```

**Rules:**
- `show-fields=trailText` is required — without it you only get headlines
- Always filter `from-date` to last 2 days — avoids re-fetching old content
- `webPublicationDate` is ISO 8601 — parse directly with `dateutil.parser.parse()`
- Free tier: 5,000 calls/day. Arbitex runs 5 sections × 96 runs/day = 480 calls/day. Well within limits.
- Store `GUARDIAN_API_KEY` in `.env` — never hardcode

---

### Reddit JSON API — no key, no account

Reddit exposes a public JSON endpoint for any subreddit. No authentication required for read-only access. Just set a `User-Agent` header to identify your bot.

**Pattern:**
```
GET https://www.reddit.com/r/{subreddit}/new.json
Params:
  limit:  25      ← posts per request
Headers:
  User-Agent: Arbitex/1.0 (signal analysis bot; educational project)
```

**Response shape:**
```json
{
  "data": {
    "children": [
      {
        "data": {
          "title": "Post title",
          "selftext": "Post body text (may be empty for link posts)",
          "permalink": "/r/Polymarket/comments/abc123/...",
          "score": 47,
          "created_utc": 1718025600.0,
          "url": "https://external-link.com"  ← for link posts
        }
      }
    ]
  }
}
```

**Subreddits used:**

| Category            | Subreddit         | Why                                               |
| ------------------- | ----------------- | ------------------------------------------------- |
| prediction markets  | r/Polymarket      | Traders discuss specific markets and events       |
| politics            | r/politics        | US political events and news                      |
| economics           | r/Economics       | Economic data, Fed decisions, GDP releases        |
| crypto              | r/CryptoCurrency  | Crypto price movements and major news             |

**Permalink construction:** `https://reddit.com{permalink}` — always prefix with the domain.

**Rules:**
- Always set `User-Agent` — Reddit blocks requests without one
- Filter `score < 5` — low-score posts are usually noise or spam
- Filter posts older than 48 hours — use `created_utc` timestamp
- Use `selftext` as summary for text posts — truncate to 500 chars
- For link posts (`selftext` is empty), use `title` as both title and summary
- Rate limit: Reddit allows ~60 requests/minute unauthenticated. Arbitex makes 4 requests per 15-minute run — well within limits
- Never use `url` field as the stored URL — use the Reddit permalink so you can deduplicate correctly. Two different subreddits may share the same external article URL but are different posts.

---

