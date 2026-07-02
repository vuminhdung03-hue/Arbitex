from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.news_article import NewsArticle
from backend.models.signal import Signal
from backend.models.signal_outcome import SignalOutcome

_NEWS_LOOKBACK_DAYS = 7

_CROSS_EXCHANGE_MATCH_SQL = text("""
    SELECT pm.id AS poly_id, km.id AS kalshi_id,
           1.0 - km.dist AS similarity
    FROM markets pm
    CROSS JOIN LATERAL (
        SELECT id, embedding <=> pm.embedding AS dist
        FROM markets
        WHERE exchange = 'kalshi'
          AND is_active = true
          AND embedding IS NOT NULL
          AND embedding <=> pm.embedding < :max_distance
        ORDER BY embedding <=> pm.embedding
        LIMIT :per_poly_limit
    ) km
    WHERE pm.exchange = 'polymarket'
      AND pm.is_active = true
      AND pm.embedding IS NOT NULL
    ORDER BY pm.id, km.id
""")

_SAME_EXCHANGE_MATCH_SQL = text("""
    SELECT a.id AS market_a_id, b.id AS market_b_id
    FROM markets a
    INNER JOIN market_latest_prices lp_a ON lp_a.market_id = a.id
    CROSS JOIN LATERAL (
        SELECT b.id
        FROM markets b
        INNER JOIN market_latest_prices lp_b ON lp_b.market_id = b.id
        WHERE b.exchange = a.exchange
          AND b.id <> a.id
          AND b.is_active = true
          AND b.embedding IS NOT NULL
          AND lp_b.volume_24h >= :min_volume
          AND b.embedding <=> a.embedding < :max_distance
        ORDER BY b.embedding <=> a.embedding
        LIMIT :per_market_limit
    ) b
    WHERE a.exchange = :exchange
      AND a.is_active = true
      AND a.embedding IS NOT NULL
      AND lp_a.volume_24h >= :min_volume
    ORDER BY a.id, b.id
    LIMIT :market_limit
""")


def _clamp_match_params(threshold: float, per_poly_limit: int) -> tuple[float, int]:
    safe_threshold = max(0.01, min(0.99, threshold))
    safe_limit = max(1, min(10, per_poly_limit))
    return safe_threshold, safe_limit


def _effective_market_limit(market_limit: int | None) -> int:
    limit = settings.CORRELATION_MARKET_LIMIT if market_limit is None else market_limit
    return limit if limit > 0 else 2_147_483_647


async def _set_hnsw_ef_search(session: AsyncSession) -> None:
    ef = max(1, min(400, settings.HNSW_EF_SEARCH))
    await session.execute(text("SET LOCAL hnsw.ef_search = :ef"), {"ef": ef})


async def find_cross_exchange_matches(
    session: AsyncSession,
    *,
    similarity_threshold: float | None = None,
    per_poly_limit: int = 3,
) -> list[tuple[UUID, UUID, float]]:
    threshold = (
        settings.MARKET_MATCH_SIMILARITY
        if similarity_threshold is None
        else similarity_threshold
    )
    threshold, per_poly_limit = _clamp_match_params(threshold, per_poly_limit)
    max_distance = 1.0 - threshold

    await _set_hnsw_ef_search(session)
    result = await session.execute(
        _CROSS_EXCHANGE_MATCH_SQL,
        {"max_distance": max_distance, "per_poly_limit": per_poly_limit},
    )
    return [(row.poly_id, row.kalshi_id, float(row.similarity)) for row in result.all()]


async def find_same_exchange_similar_pairs(
    session: AsyncSession,
    exchange: str,
    *,
    similarity_threshold: float | None = None,
    per_market_limit: int = 5,
    market_limit: int | None = None,
    min_volume: float | None = None,
) -> list[tuple[UUID, UUID]]:
    threshold = (
        settings.CORRELATION_SIMILARITY
        if similarity_threshold is None
        else similarity_threshold
    )
    threshold, per_market_limit = _clamp_match_params(threshold, per_market_limit)
    max_distance = 1.0 - threshold
    volume_floor = settings.CORRELATION_MIN_VOLUME if min_volume is None else min_volume

    await _set_hnsw_ef_search(session)
    result = await session.execute(
        _SAME_EXCHANGE_MATCH_SQL,
        {
            "exchange": exchange,
            "max_distance": max_distance,
            "per_market_limit": per_market_limit,
            "min_volume": volume_floor,
            "market_limit": _effective_market_limit(market_limit),
        },
    )
    return [(row.market_a_id, row.market_b_id) for row in result.all()]


async def find_relevant_news(
    query_embedding: list[float],
    limit: int,
    session: AsyncSession,
) -> list[NewsArticle]:
    cutoff = utcnow() - timedelta(days=_NEWS_LOOKBACK_DAYS)
    await _set_hnsw_ef_search(session)
    result = await session.execute(
        select(NewsArticle)
        .where(NewsArticle.embedding.isnot(None))
        .where(NewsArticle.published_at.isnot(None))
        .where(NewsArticle.published_at >= cutoff)
        .order_by(NewsArticle.embedding.op("<=>")(query_embedding))
        .limit(max(1, limit))
    )
    return list(result.scalars().all())


async def find_similar_signals(
    query_embedding: list[float],
    exclude_signal_id: UUID,
    limit: int,
    session: AsyncSession,
) -> list[tuple[Signal, SignalOutcome | None]]:
    await _set_hnsw_ef_search(session)
    result = await session.execute(
        select(Signal, SignalOutcome)
        .join(Market, Signal.market_a_id == Market.id)
        .outerjoin(SignalOutcome, SignalOutcome.signal_id == Signal.id)
        .where(Signal.id != exclude_signal_id)
        .where(Signal.analysis_status == "complete")
        .where(Market.embedding.isnot(None))
        .order_by(Market.embedding.op("<=>")(query_embedding))
        .limit(max(1, limit))
    )
    return list(result.all())


if __name__ == "__main__":
    t, limit = _clamp_match_params(1.5, 0)
    assert t == 0.99 and limit == 1
    t, limit = _clamp_match_params(0.85, 3)
    assert t == 0.85 and limit == 3
    assert _effective_market_limit(0) == 2_147_483_647
    assert _effective_market_limit(100) == 100
    print("retriever self-check ok")
