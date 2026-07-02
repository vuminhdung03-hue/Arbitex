from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str
    REDIS_URL: str
    OPENAI_API_KEY: str
    GUARDIAN_API_KEY: str
    POLYMARKET_API_BASE: str = "https://gamma-api.polymarket.com"
    KALSHI_API_BASE: str = "https://api.elections.kalshi.com"
    KALSHI_API_KEY_ID: str | None = None
    KALSHI_PRIVATE_KEY_PATH: str | None = None
    ARB_THRESHOLD_PCT: float = 5.0
    OVERROUND_THRESHOLD_PCT: float = 5.0
    CORRELATION_THRESHOLD_PCT: float = 10.0
    CORRELATION_SIMILARITY: float = 0.70
    MARKET_MATCH_SIMILARITY: float = 0.85
    HNSW_EF_SEARCH: int = 32
    # Kalshi candidates scored per Polymarket match; best gap per poly is kept
    ARB_MATCHES_PER_POLY: int = 3
    NEWS_RETRIEVAL_LIMIT: int = 3
    # How far back to accept articles during ingest (aligns with RAG 7-day window)
    NEWS_ARTICLE_MAX_AGE_HOURS: int = 168
    NEWS_RSS_LIMIT: int = 25
    NEWS_GUARDIAN_PAGE_SIZE: int = 20
    NEWS_REDDIT_LIMIT: int = 40
    HISTORICAL_SIGNAL_LIMIT: int = 1
    INGESTION_INTERVAL_SECS: int = 600
    NEWS_INTERVAL_SECS: int = 900
    OUTCOME_INTERVAL_SECS: int = 3600
    RESOLUTION_INTERVAL_SECS: int = 21600
    CORS_ORIGINS: str = "http://localhost:5173"
    EMBEDDING_CACHE_TTL: int = 604800
    # ponytail: cap embeddings per ingest cycle; 0 = no cap (embed all NULL markets)
    EMBEDDINGS_PER_INGEST_LIMIT: int = 100
    # Min 24h volume to embed a market; 0 = no volume gate
    EMBED_MIN_VOLUME: float = 100.0
    PRICE_SNAPSHOT_RETENTION_DAYS: int = 7
    SNAPSHOT_DEDUP_MINUTES: int = 2
    CORRELATION_MIN_VOLUME: float = 100.0
    # ponytail: 0 = unlimited anchor markets per exchange for correlation scan
    CORRELATION_MARKET_LIMIT: int = 5000
    # Same-exchange similar-market pairs; off by default — floods feed and skips AI budget
    ENABLE_CORRELATION_DETECTION: bool = False
    # Comma-separated signal types that get LLM analysis (e.g. arb only)
    ANALYZE_SIGNAL_TYPES: str = "arb"
    # Max analysis tasks enqueued per ingest cycle (highest gap first)
    ANALYSIS_MAX_PER_INGEST: int = 5
    # Max completion tokens per signal analysis (gpt-4o-mini)
    ANALYSIS_MAX_TOKENS: int = 400
    # auto = enqueue on ingest; on_demand = analyze when user requests
    ANALYSIS_MODE: str = "on_demand"
    # LLM contract-equivalence gate for cross-exchange arb pairs
    ENABLE_EQUIVALENCE_CHECK: bool = True
    EQUIVALENCE_DROP_QUALITIES: str = "dubious"
    # Embedding similarity at or above this skips GPT equivalence (auto exact)
    EQUIVALENCE_SKIP_LLM_ABOVE: float = 0.92
    # Weekly GPT summary of learned patterns into analyst system prompt
    PROMPT_SYNTHESIS_ENABLED: bool = True
    # Weekly GPT plain-English briefing on Insights dashboard
    INSIGHTS_BRIEFING_ENABLED: bool = True
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    WS_AUTH_TOKEN: str = "dev-ws-token-change-me"
    # Separate token for POST /analyze; falls back to WS_AUTH_TOKEN when unset
    ANALYSIS_AUTH_TOKEN: str | None = None
    ANALYZE_RATE_LIMIT: int = 10
    ANALYZE_RATE_WINDOW_SECS: int = 60
    SIGNAL_EVENT_SECRET: str = "dev-event-secret-change-me"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
