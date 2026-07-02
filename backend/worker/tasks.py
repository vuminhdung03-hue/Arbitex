import logging
import os
import time
from datetime import timedelta
from uuid import UUID

from decimal import Decimal

from sqlalchemy import and_, case, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import settings
from backend.database import async_session
from backend.detectors.arbitrage import DetectedSignal, detect_arbitrage, pick_best_arb_per_poly
from backend.detectors.correlation import detect_correlation
from backend.detectors.overround import detect_overround
from backend.learning.calibrator import compute_cause_accuracy
from backend.learning.prompt_synthesizer import synthesize_prompt_rules
from backend.learning.insights_synthesizer import synthesize_insights_briefing
from backend.learning.outcome_tracker import (
    OutcomeUpdate,
    _WINDOWS,
    classify_outcome,
    track_window_outcomes,
)
from backend.learning.pattern_extractor import (
    MIN_ELIGIBLE_SIGNALS,
    PatternRecord,
    count_eligible_signals,
    extract_patterns as compute_learning_patterns,
)
from backend.learning.prompt_builder import build_system_prompt
from backend.signal_serializer import fetch_markets, load_signal_response
from backend.ws.pubsub import publish_signal_event
from backend.rag.analyzer import AnalysisError, analyze_signal
from backend.rag.embedder import embed_texts
from backend.rag.equivalence import check_pair_equivalence, drop_qualities
from backend.rag.retriever import (
    find_cross_exchange_matches,
    find_relevant_news,
    find_same_exchange_similar_pairs,
    find_similar_signals,
)
from backend.ingestion.kalshi import fetch_kalshi_markets
from backend.ingestion.normalizer import FetchResult, NormalizedMarket
from backend.ingestion.polymarket import fetch_polymarket_markets
from backend.ingestion.resolution import MarketResolution, fetch_resolutions as fetch_market_resolutions
from backend.models.base import utcnow
from backend.models.ingestion_run import IngestionRun
from backend.models.learned_pattern import LearnedPattern
from backend.models.market import Market
from backend.models.market_latest_price import MarketLatestPrice
from backend.models.news_article import NewsArticle
from backend.rag.news_ingestion import NormalizedArticle, fetch_all_news
from backend.models.price_snapshot import PriceSnapshot
from backend.models.signal import Signal
from backend.models.signal_outcome import SignalOutcome
from backend.worker.async_runner import run_async_task
from backend.worker.celery_app import celery_app

logger = logging.getLogger(__name__)

_PERSIST_BATCH_SIZE = 500
_STALE_RUN_MINUTES = 10
_STALE_ANALYSIS_MINUTES = 30
_SIGNAL_DEDUP_MINUTES = 30

_OVERROUND_CANDIDATES_SQL = text("""
    SELECT m.id AS market_id, lp.yes_price, lp.no_price
    FROM markets m
    INNER JOIN market_latest_prices lp ON lp.market_id = m.id
    WHERE m.is_active = true
      AND (lp.yes_price + lp.no_price) > 1 + :min_overround
""")

_BULK_INSERT_SNAPSHOTS_DEDUP_SQL = text("""
    INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
    SELECT gen_random_uuid(), v.market_id, v.yes_price, v.no_price, v.volume_24h, v.liquidity, v.captured_at
    FROM unnest(
        CAST(:market_ids AS uuid[]),
        CAST(:yes_prices AS numeric[]),
        CAST(:no_prices AS numeric[]),
        CAST(:volumes AS numeric[]),
        CAST(:liquidities AS numeric[]),
        CAST(:captured_ats AS timestamptz[])
    ) AS v(market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
    WHERE NOT EXISTS (
        SELECT 1 FROM price_snapshots ps
        WHERE ps.market_id = v.market_id
          AND ps.captured_at > NOW() - CAST(:dedup_interval AS interval)
          AND ps.yes_price = v.yes_price
          AND ps.no_price = v.no_price
    )
""")


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30, queue="ingest")
def ingest_all(self) -> None:
    try:
        run_async_task(_ingest_all_async(snapshot_dedup=self.request.retries > 0))
    except Exception as exc:
        logger.error("[tasks/ingest_all] %s", exc)
        raise self.retry(exc=exc, countdown=_retry_countdown(self.request.retries)) from exc


def _retry_countdown(retries: int) -> int:
    return min(30 * (2**retries), 300)


async def _has_active_ingest(run_type: str) -> bool:
    async with async_session() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(IngestionRun)
            .where(
                IngestionRun.run_type == run_type,
                IngestionRun.status == "running",
            )
        )
        return bool(count)


async def _expire_stale_ingests(run_type: str) -> int:
    cutoff = utcnow() - timedelta(minutes=_STALE_RUN_MINUTES)
    async with async_session() as session:
        result = await session.execute(
            update(IngestionRun)
            .where(
                IngestionRun.run_type == run_type,
                IngestionRun.status == "running",
                IngestionRun.started_at < cutoff,
            )
            .values(
                status="failed",
                error=f"stale running ingestion exceeded {_STALE_RUN_MINUTES} minutes",
                completed_at=utcnow(),
            )
        )
        await session.commit()
        return result.rowcount or 0


async def _bulk_insert_snapshots(
    session: AsyncSession,
    rows: list[dict],
    *,
    dedup: bool,
) -> None:
    if not rows:
        return
    if not dedup or settings.SNAPSHOT_DEDUP_MINUTES <= 0:
        await session.execute(insert(PriceSnapshot), rows)
        return

    await session.execute(
        _BULK_INSERT_SNAPSHOTS_DEDUP_SQL,
        {
            "market_ids": [row["market_id"] for row in rows],
            "yes_prices": [row["yes_price"] for row in rows],
            "no_prices": [row["no_price"] for row in rows],
            "volumes": [row["volume_24h"] for row in rows],
            "liquidities": [row["liquidity"] for row in rows],
            "captured_ats": [row["captured_at"] for row in rows],
            "dedup_interval": f"{settings.SNAPSHOT_DEDUP_MINUTES} minutes",
        },
    )


async def _upsert_latest_prices(session: AsyncSession, rows: list[dict]) -> None:
    if not rows:
        return
    insert_stmt = insert(MarketLatestPrice).values(rows)
    await session.execute(
        insert_stmt.on_conflict_do_update(
            index_elements=["market_id"],
            set_={
                "yes_price": insert_stmt.excluded.yes_price,
                "no_price": insert_stmt.excluded.no_price,
                "volume_24h": insert_stmt.excluded.volume_24h,
                "liquidity": insert_stmt.excluded.liquidity,
                "captured_at": insert_stmt.excluded.captured_at,
            },
        )
    )


async def _persist_batch(
    session: AsyncSession,
    batch: list[NormalizedMarket],
    *,
    snapshot_dedup: bool,
) -> int:
    if not batch:
        return 0

    now = utcnow()
    market_rows = [
        {
            "exchange": market.exchange,
            "external_id": market.external_id,
            "slug": market.slug,
            "question": market.question,
            "category": market.category,
            "is_active": market.is_active,
            "closes_at": market.closes_at,
        }
        for market in batch
    ]
    insert_stmt = insert(Market).values(market_rows)
    upsert_stmt = insert_stmt.on_conflict_do_update(
        index_elements=["exchange", "external_id"],
        set_={
            "slug": insert_stmt.excluded.slug,
            "question": insert_stmt.excluded.question,
            "category": insert_stmt.excluded.category,
            "embedding": case(
                (Market.question != insert_stmt.excluded.question, None),
                else_=Market.embedding,
            ),
            "is_active": insert_stmt.excluded.is_active,
            "closes_at": case(
                (insert_stmt.excluded.closes_at.isnot(None), insert_stmt.excluded.closes_at),
                else_=Market.closes_at,
            ),
            "updated_at": now,
        },
    ).returning(Market.id, Market.exchange, Market.external_id)
    result = await session.execute(upsert_stmt)
    id_map = {(row.exchange, row.external_id): row.id for row in result.all()}

    price_rows: list[dict] = []
    for market in batch:
        market_id = id_map[(market.exchange, market.external_id)]
        price_rows.append(
            {
                "market_id": market_id,
                "yes_price": market.yes_price,
                "no_price": market.no_price,
                "volume_24h": market.volume_24h,
                "liquidity": market.liquidity,
                "captured_at": now,
            }
        )

    await _bulk_insert_snapshots(session, price_rows, dedup=snapshot_dedup)
    await _upsert_latest_prices(session, price_rows)
    await session.commit()
    return len(batch)


async def _persist_markets(
    markets: list[NormalizedMarket],
    *,
    snapshot_dedup: bool = False,
) -> int:
    seen: set[tuple[str, str]] = set()
    batch: list[NormalizedMarket] = []
    persisted = 0

    async with async_session() as session:
        for market in markets:
            key = (market.exchange, market.external_id)
            if key in seen:
                continue
            seen.add(key)
            batch.append(market)

            if len(batch) >= _PERSIST_BATCH_SIZE:
                persisted += await _persist_batch(
                    session, batch, snapshot_dedup=snapshot_dedup
                )
                batch = []

        if batch:
            persisted += await _persist_batch(session, batch, snapshot_dedup=snapshot_dedup)

    return persisted


async def _prune_old_snapshots() -> int:
    if settings.PRICE_SNAPSHOT_RETENTION_DAYS <= 0:
        return 0
    cutoff = utcnow() - timedelta(days=settings.PRICE_SNAPSHOT_RETENTION_DAYS)
    async with async_session() as session:
        result = await session.execute(
            delete(PriceSnapshot).where(PriceSnapshot.captured_at < cutoff)
        )
        await session.commit()
        pruned = result.rowcount or 0
    if pruned:
        logger.info("[tasks/ingest_all] pruned %s old price_snapshots", pruned)
    return pruned


async def _embed_new_markets() -> int:
    query = (
        select(Market.id, Market.question)
        .outerjoin(MarketLatestPrice, Market.id == MarketLatestPrice.market_id)
        .where(
            Market.embedding.is_(None),
            Market.is_active.is_(True),
        )
        .order_by(Market.created_at)
    )
    if settings.EMBED_MIN_VOLUME > 0:
        query = query.where(
            or_(
                MarketLatestPrice.market_id.is_(None),
                MarketLatestPrice.volume_24h >= settings.EMBED_MIN_VOLUME,
            )
        )
    if settings.EMBEDDINGS_PER_INGEST_LIMIT > 0:
        query = query.limit(settings.EMBEDDINGS_PER_INGEST_LIMIT)

    async with async_session() as session:
        result = await session.execute(query)
        rows = result.all()

    if not rows:
        return 0

    market_ids = [row.id for row in rows]
    embeddings = await embed_texts([row.question for row in rows])

    for batch_start in range(0, len(market_ids), _PERSIST_BATCH_SIZE):
        batch_ids = market_ids[batch_start : batch_start + _PERSIST_BATCH_SIZE]
        batch_embeddings = embeddings[batch_start : batch_start + _PERSIST_BATCH_SIZE]
        async with async_session() as session:
            await session.execute(
                update(Market),
                [
                    {"id": market_id, "embedding": embedding}
                    for market_id, embedding in zip(batch_ids, batch_embeddings)
                ],
            )
            await session.commit()

    return len(market_ids)


def _apply_kalshi_exclusivity(pairs: list[tuple[UUID, UUID]]) -> list[tuple[UUID, UUID]]:
    kalshi_matched: set[UUID] = set()
    exclusive: list[tuple[UUID, UUID]] = []
    for poly_id, kalshi_id in pairs:
        if kalshi_id in kalshi_matched:
            continue
        kalshi_matched.add(kalshi_id)
        exclusive.append((poly_id, kalshi_id))
    return exclusive


def _deduplicate_correlation_pairs(pairs: list[tuple[UUID, UUID]]) -> list[tuple[UUID, UUID]]:
    seen: set[tuple[UUID, UUID]] = set()
    unique: list[tuple[UUID, UUID]] = []
    for market_a_id, market_b_id in pairs:
        key = tuple(sorted((market_a_id, market_b_id)))
        if key in seen:
            continue
        seen.add(key)
        unique.append((market_a_id, market_b_id))
    return unique


def _correlation_pair_key(market_a_id: UUID, market_b_id: UUID) -> tuple[UUID, UUID]:
    return tuple(sorted((market_a_id, market_b_id)))


async def _load_latest_snapshots(
    session: AsyncSession, market_ids: set[UUID]
) -> dict[UUID, tuple[Decimal, Decimal, Decimal]]:
    if not market_ids:
        return {}

    result = await session.execute(
        select(
            MarketLatestPrice.market_id,
            MarketLatestPrice.yes_price,
            MarketLatestPrice.no_price,
            MarketLatestPrice.volume_24h,
        ).where(MarketLatestPrice.market_id.in_(market_ids))
    )
    return {
        row.market_id: (row.yes_price, row.no_price, row.volume_24h)
        for row in result.all()
    }


async def _load_latest_prices(
    session: AsyncSession, market_ids: set[UUID]
) -> dict[UUID, tuple[Decimal, Decimal]]:
    snapshots = await _load_latest_snapshots(session, market_ids)
    return {market_id: (yes, no) for market_id, (yes, no, _volume) in snapshots.items()}


async def _load_overround_candidates(session: AsyncSession) -> list[tuple[UUID, Decimal, Decimal]]:
    min_overround = settings.OVERROUND_THRESHOLD_PCT / 100.0
    result = await session.execute(
        _OVERROUND_CANDIDATES_SQL,
        {"min_overround": min_overround},
    )
    return [(row.market_id, row.yes_price, row.no_price) for row in result.all()]


async def _load_recent_overround_markets(session: AsyncSession) -> set[UUID]:
    cutoff = utcnow() - timedelta(minutes=_SIGNAL_DEDUP_MINUTES)
    result = await session.execute(
        select(Signal.market_a_id).where(
            Signal.type == "overround",
            Signal.detected_at >= cutoff,
        )
    )
    return {row.market_a_id for row in result.all()}


async def _load_recent_arb_pairs(session: AsyncSession) -> set[tuple[UUID, UUID]]:
    cutoff = utcnow() - timedelta(minutes=_SIGNAL_DEDUP_MINUTES)
    result = await session.execute(
        select(Signal.market_a_id, Signal.market_b_id).where(
            Signal.type == "arb",
            Signal.detected_at >= cutoff,
            Signal.market_b_id.isnot(None),
        )
    )
    return {(row.market_a_id, row.market_b_id) for row in result.all()}


async def _load_recent_correlation_pairs(session: AsyncSession) -> set[tuple[UUID, UUID]]:
    cutoff = utcnow() - timedelta(minutes=_SIGNAL_DEDUP_MINUTES)
    result = await session.execute(
        select(Signal.market_a_id, Signal.market_b_id).where(
            Signal.type == "correlation",
            Signal.detected_at >= cutoff,
            Signal.market_b_id.isnot(None),
        )
    )
    return {
        _correlation_pair_key(row.market_a_id, row.market_b_id) for row in result.all()
    }


async def _persist_new_signals(
    session: AsyncSession,
    to_insert: list[DetectedSignal],
    *,
    log_label: str,
) -> list[UUID]:
    if not to_insert:
        return []

    result = await session.execute(
        insert(Signal).returning(Signal.id),
        [_signal_row(signal) for signal in to_insert],
    )
    signal_ids = [row.id for row in result.all()]
    logger.info("[tasks/ingest_all] persisted %s %s signals", len(signal_ids), log_label)
    return signal_ids


async def _apply_equivalence_filter(
    session: AsyncSession,
    signals: list[DetectedSignal],
    similarities: dict[tuple[UUID, UUID], float] | None = None,
) -> list[DetectedSignal]:
    if not settings.ENABLE_EQUIVALENCE_CHECK or not signals:
        return signals

    market_ids = {s.market_a_id for s in signals}
    for s in signals:
        if s.market_b_id:
            market_ids.add(s.market_b_id)
    markets = await fetch_markets(session, market_ids)
    drop = drop_qualities()
    skip_llm_above = settings.EQUIVALENCE_SKIP_LLM_ABOVE

    kept: list[DetectedSignal] = []
    for signal in signals:
        if signal.market_b_id is None:
            kept.append(signal)
            continue
        market_a = markets.get(signal.market_a_id)
        market_b = markets.get(signal.market_b_id)
        if market_a is None or market_b is None:
            continue

        pair_key = (signal.market_a_id, signal.market_b_id)
        sim = similarities.get(pair_key) if similarities else None
        if sim is not None and sim >= skip_llm_above:
            quality, reason = "exact", f"High embedding similarity ({sim:.2f})"
        else:
            result = await check_pair_equivalence(market_a, market_b)
            if result.match_quality in drop:
                logger.info(
                    "[tasks/equivalence] dropped pair quality=%s poly=%s kalshi=%s",
                    result.match_quality,
                    signal.market_a_id,
                    signal.market_b_id,
                )
                continue
            quality, reason = result.match_quality, result.reason

        kept.append(
            DetectedSignal(
                type=signal.type,
                market_a_id=signal.market_a_id,
                market_b_id=signal.market_b_id,
                yes_price_a=signal.yes_price_a,
                yes_price_b=signal.yes_price_b,
                gap_pct=signal.gap_pct,
                implied_profit_pct=signal.implied_profit_pct,
                overpriced_side=signal.overpriced_side,
                match_quality=quality,
                equivalence_reason=reason,
            )
        )
    return kept


async def _detect_and_persist_arb_signals(session: AsyncSession) -> list[UUID]:
    t0 = time.perf_counter()
    raw_matches = await find_cross_exchange_matches(
        session,
        per_poly_limit=settings.ARB_MATCHES_PER_POLY,
    )
    t_match = time.perf_counter()
    similarities = {
        (poly_id, kalshi_id): sim for poly_id, kalshi_id, sim in raw_matches
    }
    pairs = [(poly_id, kalshi_id) for poly_id, kalshi_id, _ in raw_matches]
    matches = _apply_kalshi_exclusivity(pairs)
    if not matches:
        return []

    market_ids = {market_id for pair in matches for market_id in pair}
    prices = await _load_latest_prices(session, market_ids)

    candidates: list[tuple[UUID, UUID, Decimal, Decimal]] = []
    for poly_id, kalshi_id in matches:
        poly_prices = prices.get(poly_id)
        kalshi_prices = prices.get(kalshi_id)
        if poly_prices is None or kalshi_prices is None:
            continue
        candidates.append((poly_id, kalshi_id, poly_prices[0], kalshi_prices[0]))

    detected = detect_arbitrage(candidates, settings.ARB_THRESHOLD_PCT)
    t_detect = time.perf_counter()
    if not detected:
        return []

    detected = pick_best_arb_per_poly(detected)
    detected = await _apply_equivalence_filter(session, detected, similarities)
    t_equiv = time.perf_counter()
    if not detected:
        return []

    recent_pairs = await _load_recent_arb_pairs(session)
    to_insert = [
        signal
        for signal in detected
        if (signal.market_a_id, signal.market_b_id) not in recent_pairs
    ]
    signal_ids = await _persist_new_signals(session, to_insert, log_label="arb")
    logger.info(
        "[tasks/arb_detect/perf] match_ms=%.0f detect_ms=%.0f equiv_ms=%.0f "
        "pairs=%s candidates=%s kept=%s inserted=%s",
        (t_match - t0) * 1000,
        (t_detect - t_match) * 1000,
        (t_equiv - t_detect) * 1000,
        len(matches),
        len(candidates),
        len(detected),
        len(signal_ids),
    )
    return signal_ids


async def _detect_and_persist_overround_signals(session: AsyncSession) -> list[UUID]:
    candidates = await _load_overround_candidates(session)
    if not candidates:
        return []

    detected = detect_overround(candidates, settings.OVERROUND_THRESHOLD_PCT)
    if not detected:
        return []

    recent_markets = await _load_recent_overround_markets(session)
    to_insert = [signal for signal in detected if signal.market_a_id not in recent_markets]
    return await _persist_new_signals(session, to_insert, log_label="overround")


async def _detect_and_persist_correlation_signals(session: AsyncSession) -> list[UUID]:
    if not settings.ENABLE_CORRELATION_DETECTION:
        return []

    raw_pairs = await find_same_exchange_similar_pairs(session, "polymarket")
    raw_pairs.extend(await find_same_exchange_similar_pairs(session, "kalshi"))
    pairs = _deduplicate_correlation_pairs(raw_pairs)
    if not pairs:
        return []

    market_ids = {market_id for pair in pairs for market_id in pair}
    snapshots = await _load_latest_snapshots(session, market_ids)

    min_volume = Decimal(str(settings.CORRELATION_MIN_VOLUME))
    candidates: list[tuple[UUID, UUID, Decimal, Decimal]] = []
    for market_a_id, market_b_id in pairs:
        snap_a = snapshots.get(market_a_id)
        snap_b = snapshots.get(market_b_id)
        if snap_a is None or snap_b is None:
            continue
        yes_a, _no_a, volume_a = snap_a
        yes_b, _no_b, volume_b = snap_b
        if volume_a < min_volume or volume_b < min_volume:
            continue
        candidates.append((market_a_id, market_b_id, yes_a, yes_b))

    detected = detect_correlation(candidates, settings.CORRELATION_THRESHOLD_PCT)
    if not detected:
        return []

    recent_pairs = await _load_recent_correlation_pairs(session)
    to_insert = [
        signal
        for signal in detected
        if _correlation_pair_key(signal.market_a_id, signal.market_b_id) not in recent_pairs
    ]
    return await _persist_new_signals(session, to_insert, log_label="correlation")


def _analyze_types() -> frozenset[str]:
    return frozenset(
        t.strip() for t in settings.ANALYZE_SIGNAL_TYPES.split(",") if t.strip()
    )


def _initial_analysis_status(signal_type: str) -> str:
    if signal_type not in _analyze_types():
        return "skipped"
    if settings.ANALYSIS_MODE == "on_demand":
        return "unrequested"
    return "pending"


def _signal_row(signal: DetectedSignal) -> dict:
    analysis = None
    if signal.match_quality:
        analysis = {
            "equivalence": {
                "match_quality": signal.match_quality,
                "reason": signal.equivalence_reason or "",
            }
        }
    return {
        "type": signal.type,
        "market_a_id": signal.market_a_id,
        "market_b_id": signal.market_b_id,
        "yes_price_a": signal.yes_price_a,
        "yes_price_b": signal.yes_price_b,
        "gap_pct": signal.gap_pct,
        "implied_profit_pct": signal.implied_profit_pct,
        "overpriced_side": signal.overpriced_side,
        "analysis": analysis,
        "analysis_status": _initial_analysis_status(signal.type),
    }


async def _mark_ingestion_failed(run_id: UUID, error: Exception) -> None:
    async with async_session() as session:
        run = await session.get(IngestionRun, run_id)
        if run is None:
            return
        run.status = "failed"
        run.error = str(error)[:2048]
        run.completed_at = utcnow()
        await session.commit()


async def _record_stub_run(run_type: str, log_name: str) -> None:
    logger.info("[tasks/%s] started", log_name)
    async with async_session() as session:
        session.add(
            IngestionRun(
                run_type=run_type,
                status="completed",
                completed_at=utcnow(),
            )
        )
        await session.commit()


async def _ingest_all_async(*, snapshot_dedup: bool = False) -> None:
    expired = await _expire_stale_ingests("markets")
    if expired:
        logger.warning("[tasks/ingest_all] marked %s stale ingestion runs failed", expired)

    if await _has_active_ingest("markets"):
        logger.info("[tasks/ingest_all] skipped — already in progress")
        return

    logger.info("[tasks/ingest_all] started")
    run_id: UUID | None = None
    new_signal_ids: list[UUID] = []
    t_start = time.perf_counter()
    t_poly = t_start
    t_kalshi = t_start
    t_persist = t_start
    t_embed = t_start
    t_detect = t_start

    try:
        async with async_session() as session:
            run = IngestionRun(run_type="markets", status="running")
            session.add(run)
            await session.commit()
            run_id = run.id

        polymarket: FetchResult
        kalshi: FetchResult
        if os.getenv("VERIFY_SKIP_MARKET_FETCH") == "true":
            # ponytail: verify-feature-05 only — skip live exchange fetch
            polymarket = FetchResult(markets=[], truncated=False)
            kalshi = FetchResult(markets=[], truncated=False)
        else:
            polymarket = await fetch_polymarket_markets()
            t_poly = time.perf_counter()
            kalshi = await fetch_kalshi_markets()
            t_kalshi = time.perf_counter()
        if polymarket.truncated or kalshi.truncated:
            raise RuntimeError("market fetch truncated due to API error")

        markets_fetched = await _persist_markets(
            polymarket.markets + kalshi.markets,
            snapshot_dedup=snapshot_dedup,
        )
        t_persist = time.perf_counter()
        await _prune_old_snapshots()

        embedded = await _embed_new_markets()
        t_embed = time.perf_counter()
        if embedded:
            logger.info("[tasks/ingest_all] embedded %s new markets", embedded)

        async with async_session() as session:
            new_signal_ids.extend(await _detect_and_persist_arb_signals(session))
            new_signal_ids.extend(await _detect_and_persist_overround_signals(session))
            new_signal_ids.extend(await _detect_and_persist_correlation_signals(session))
            t_detect = time.perf_counter()
            signals_found = len(new_signal_ids)
            run = await session.get(IngestionRun, run_id)
            if run is None:
                raise RuntimeError(f"ingestion_run {run_id} not found")
            run.status = "completed"
            run.markets_fetched = markets_fetched
            run.signals_found = signals_found
            run.completed_at = utcnow()
            await session.commit()
            logger.info(
                "[tasks/ingest_all] completed markets_fetched=%s signals_found=%s",
                markets_fetched,
                signals_found,
            )
            logger.info(
                "[tasks/ingest_all/perf] fetch_poly_ms=%.0f fetch_kalshi_ms=%.0f "
                "persist_ms=%.0f embed_ms=%.0f detect_ms=%.0f total_ms=%.0f embedded=%s",
                (t_poly - t_start) * 1000,
                (t_kalshi - t_poly) * 1000,
                (t_persist - t_kalshi) * 1000,
                (t_embed - t_persist) * 1000,
                (t_detect - t_embed) * 1000,
                (t_detect - t_start) * 1000,
                embedded,
            )
    except Exception as exc:
        if run_id is not None:
            await _mark_ingestion_failed(run_id, exc)
        raise

    if settings.ANALYSIS_MODE == "auto":
        analysis_ids = await _select_signal_ids_for_analysis(new_signal_ids)
        _enqueue_signal_analysis(analysis_ids)
    await _broadcast_new_signals(new_signal_ids)


async def _broadcast_new_signals(signal_ids: list[UUID]) -> None:
    for signal_id in signal_ids:
        try:
            async with async_session() as session:
                response = await load_signal_response(session, signal_id)
            if response is None:
                continue
            await publish_signal_event("signal_new", response.model_dump(mode="json"))
        except Exception as exc:
            logger.error(
                "[tasks/broadcast_signal_new] signal_id=%s %s",
                signal_id,
                exc,
            )


async def _broadcast_signal_analyzed(signal_id: UUID) -> None:
    try:
        async with async_session() as session:
            response = await load_signal_response(session, signal_id)
        if response is None:
            return
        await publish_signal_event("signal_analyzed", response.model_dump(mode="json"))
    except Exception as exc:
        logger.error(
            "[tasks/broadcast_signal_analyzed] signal_id=%s %s",
            signal_id,
            exc,
        )


async def _select_signal_ids_for_analysis(signal_ids: list[UUID]) -> list[UUID]:
    if not signal_ids:
        return []

    allowed = _analyze_types()
    if not allowed:
        return []

    async with async_session() as session:
        result = await session.execute(
            select(Signal.id)
            .where(Signal.id.in_(signal_ids))
            .where(Signal.type.in_(allowed))
            .where(Signal.analysis_status == "pending")
            .order_by(Signal.gap_pct.desc())
            .limit(settings.ANALYSIS_MAX_PER_INGEST)
        )
        return [row.id for row in result.all()]


def _enqueue_signal_analysis(signal_ids: list[UUID]) -> None:
    for signal_id in signal_ids:
        try:
            analyze_signal_task.delay(str(signal_id))
        except Exception as exc:
            logger.error(
                "[tasks/ingest_all] failed to enqueue analysis signal_id=%s error=%s",
                signal_id,
                exc,
            )


async def _claim_signal_for_analysis(session: AsyncSession, signal_id: UUID) -> bool:
    stale_cutoff = utcnow() - timedelta(minutes=_STALE_ANALYSIS_MINUTES)
    result = await session.execute(
        update(Signal)
        .where(Signal.id == signal_id)
        .where(
            or_(
                Signal.analysis_status == "pending",
                Signal.analysis_status == "unrequested",
                Signal.analysis_status == "failed",
                and_(
                    Signal.analysis_status == "processing",
                    Signal.detected_at < stale_cutoff,
                ),
            )
        )
        .values(analysis_status="processing")
        .returning(Signal.id)
    )
    return result.scalar_one_or_none() is not None


async def _reset_signal_to_pending(signal_id: UUID) -> None:
    async with async_session() as session:
        await session.execute(
            update(Signal)
            .where(Signal.id == signal_id)
            .where(Signal.analysis_status == "processing")
            .values(analysis_status="pending")
        )
        await session.commit()


async def _mark_signal_analysis_failed(signal_id: UUID) -> None:
    async with async_session() as session:
        result = await session.execute(
            update(Signal)
            .where(Signal.id == signal_id)
            .where(Signal.analysis_status.in_(["pending", "processing"]))
            .values(analysis_status="failed")
        )
        await session.commit()
        if not result.rowcount:
            logger.warning(
                "[tasks/analyze_signal_task] signal_id=%s not marked failed — already terminal",
                signal_id,
            )


async def _query_embedding_for_market(market: Market) -> list[float]:
    if market.embedding is not None:
        return list(market.embedding)
    embeddings = await embed_texts([market.question])
    return embeddings[0]


async def _analyze_signal_async(signal_id: UUID, *, claimed: bool = False) -> None:
    t_start = time.perf_counter()
    if not claimed:
        async with async_session() as session:
            existing = await session.get(Signal, signal_id)
            if existing is None:
                logger.error("[tasks/analyze_signal_task] signal_id=%s not found", signal_id)
                return
            if existing.analysis_status == "skipped" or existing.type not in _analyze_types():
                return

            if not await _claim_signal_for_analysis(session, signal_id):
                if existing.analysis_status == "complete":
                    logger.info(
                        "[tasks/analyze_signal_task] signal_id=%s already complete",
                        signal_id,
                    )
                else:
                    logger.info(
                        "[tasks/analyze_signal_task] signal_id=%s skipped — status=%s",
                        signal_id,
                        existing.analysis_status,
                    )
                return
            await session.commit()
    else:
        async with async_session() as session:
            existing = await session.get(Signal, signal_id)
            if existing is None:
                logger.error("[tasks/analyze_signal_task] signal_id=%s not found", signal_id)
                return
            if existing.analysis_status == "skipped" or existing.type not in _analyze_types():
                return
            if existing.analysis_status != "processing":
                logger.info(
                    "[tasks/analyze_signal_task] signal_id=%s skipped — status=%s",
                    signal_id,
                    existing.analysis_status,
                )
                return

    try:
        async with async_session() as session:
            signal = await session.get(Signal, signal_id)
            if signal is None:
                raise RuntimeError(f"signal {signal_id} missing after claim")

            market_a = await session.get(Market, signal.market_a_id)
            if market_a is None:
                logger.error(
                    "[tasks/analyze_signal_task] signal_id=%s market_a_id=%s not found",
                    signal_id,
                    signal.market_a_id,
                )
                signal.analysis_status = "failed"
                await session.commit()
                return

            market_b = (
                await session.get(Market, signal.market_b_id) if signal.market_b_id else None
            )

            query_embedding = await _query_embedding_for_market(market_a)
            t_rag_start = time.perf_counter()
            news_limit = settings.NEWS_RETRIEVAL_LIMIT
            hist_limit = settings.HISTORICAL_SIGNAL_LIMIT
            if news_limit > 0:
                news = await find_relevant_news(query_embedding, news_limit, session)
            else:
                news = []
            if hist_limit > 0:
                past = await find_similar_signals(
                    query_embedding, signal_id, hist_limit, session
                )
            else:
                past = []
            system_prompt = await build_system_prompt(market_a.category, session)
            t_rag = time.perf_counter()

            analysis_complete = False
            try:
                prior_equiv = (
                    signal.analysis.get("equivalence")
                    if isinstance(signal.analysis, dict)
                    else None
                )
                analysis = await analyze_signal(
                    signal,
                    market_a,
                    market_b,
                    news,
                    past,
                    system_prompt=system_prompt,
                )
                t_llm = time.perf_counter()
                if prior_equiv:
                    analysis["equivalence"] = prior_equiv
                signal.analysis = analysis
                signal.analysis_status = "complete"
                analysis_complete = True
                logger.info(
                    "[tasks/analyze_signal/perf] signal_id=%s rag_ms=%.0f llm_ms=%.0f total_ms=%.0f",
                    signal_id,
                    (t_rag - t_rag_start) * 1000,
                    (t_llm - t_rag) * 1000,
                    (t_llm - t_start) * 1000,
                )
            except AnalysisError as exc:
                logger.error(
                    "[tasks/analyze_signal_task] signal_id=%s analysis_error=%s",
                    signal_id,
                    exc,
                )
                signal.analysis_status = "failed"

            await session.commit()
            if analysis_complete:
                await _broadcast_signal_analyzed(signal_id)
    except Exception:
        await _reset_signal_to_pending(signal_id)
        raise


@celery_app.task(bind=True, max_retries=3, default_retry_delay=15)
def analyze_signal_task(self, signal_id: str) -> None:
    try:
        run_async_task(_analyze_signal_async(UUID(signal_id)))
    except AnalysisError as exc:
        logger.error("[tasks/analyze_signal_task] signal_id=%s %s", signal_id, exc)
        run_async_task(_mark_signal_analysis_failed(UUID(signal_id)))
    except Exception as exc:
        logger.error("[tasks/analyze_signal_task] signal_id=%s error=%s", signal_id, exc)
        if self.request.retries >= self.max_retries:
            run_async_task(_mark_signal_analysis_failed(UUID(signal_id)))
            return
        raise self.retry(exc=exc, countdown=_retry_countdown(self.request.retries)) from exc


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30, queue="ingest")
def ingest_news(self) -> None:
    try:
        run_async_task(_ingest_news_async())
    except Exception as exc:
        logger.error("[tasks/ingest_news] %s", exc)
        raise self.retry(exc=exc, countdown=_retry_countdown(self.request.retries)) from exc


async def _persist_news_articles(
    session: AsyncSession,
    articles: list[NormalizedArticle],
) -> int:
    if not articles:
        return 0

    urls = [article.url for article in articles]
    existing = await session.scalars(select(NewsArticle.url).where(NewsArticle.url.in_(urls)))
    existing_urls = set(existing.all())
    seen = set(existing_urls)
    new_articles: list[NormalizedArticle] = []
    for article in articles:
        if article.url in seen:
            continue
        seen.add(article.url)
        new_articles.append(article)
    if not new_articles:
        return 0

    texts = [f"{article.title} {article.summary}" for article in new_articles]
    embeddings = await embed_texts(texts)
    now = utcnow()
    rows = [
        {
            "url": article.url,
            "title": article.title,
            "summary": article.summary,
            "source": article.source,
            "category": article.category,
            "embedding": embedding,
            "published_at": article.published_at,
            "ingested_at": now,
        }
        for article, embedding in zip(new_articles, embeddings, strict=True)
    ]
    await session.execute(insert(NewsArticle), rows)
    return len(new_articles)


async def _ingest_news_async() -> None:
    expired = await _expire_stale_ingests("news")
    if expired:
        logger.warning("[tasks/ingest_news] expired %d stale running ingestion(s)", expired)

    if await _has_active_ingest("news"):
        logger.info("[tasks/ingest_news] skipped — already in progress")
        return

    logger.info("[tasks/ingest_news] started")
    run_id: UUID | None = None

    try:
        async with async_session() as session:
            run = IngestionRun(run_type="news", status="running")
            session.add(run)
            await session.commit()
            run_id = run.id

        articles = await fetch_all_news()
        if not articles:
            raise RuntimeError("all news sources returned zero articles")

        async with async_session() as session:
            inserted = await _persist_news_articles(session, articles)
            run = await session.get(IngestionRun, run_id)
            if run is None:
                raise RuntimeError(f"ingestion_run {run_id} not found")
            run.status = "completed"
            run.articles_fetched = inserted
            run.completed_at = utcnow()
            await session.commit()
            logger.info(
                "[tasks/ingest_news] completed raw=%d inserted=%d",
                len(articles),
                inserted,
            )
    except Exception as exc:
        if run_id is not None:
            await _mark_ingestion_failed(run_id, exc)
        raise


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def track_outcomes(self) -> None:
    try:
        run_async_task(_track_outcomes_async())
    except Exception as exc:
        logger.error("[tasks/track_outcomes] %s", exc)
        raise self.retry(exc=exc, countdown=_retry_countdown(self.request.retries)) from exc


_OUTCOME_WINDOW_COLUMNS: dict[str, tuple[str, str]] = {
    "1h": ("gap_at_1h", "checked_at_1h"),
    "4h": ("gap_at_4h", "checked_at_4h"),
    "24h": ("gap_at_24h", "checked_at_24h"),
}


async def _apply_outcome_update(session: AsyncSession, update: OutcomeUpdate) -> bool:
    gap_col, checked_col = _OUTCOME_WINDOW_COLUMNS[update.time_window]
    outcome = await session.scalar(
        select(SignalOutcome).where(SignalOutcome.signal_id == update.signal_id)
    )
    if outcome is None:
        outcome = SignalOutcome(signal_id=update.signal_id)
        session.add(outcome)

    if getattr(outcome, gap_col) is not None:
        return False

    setattr(outcome, gap_col, update.gap_pct_now)
    setattr(outcome, checked_col, update.checked_at)

    if outcome.gap_at_24h is None:
        return False

    signal = await session.get(Signal, update.signal_id)
    if signal is None or signal.outcome_status is not None:
        return False

    signal.outcome_status = classify_outcome(signal.gap_pct, outcome.gap_at_24h)
    return True


async def _track_outcomes_async() -> None:
    expired = await _expire_stale_ingests("outcomes")
    if expired:
        logger.warning("[tasks/track_outcomes] expired %d stale running ingestion(s)", expired)

    if await _has_active_ingest("outcomes"):
        logger.info("[tasks/track_outcomes] skipped — already in progress")
        return

    logger.info("[tasks/track_outcomes] started")
    run_id: UUID | None = None

    try:
        async with async_session() as session:
            run = IngestionRun(run_type="outcomes", status="running")
            session.add(run)
            await session.commit()
            run_id = run.id

        async with async_session() as session:
            statuses_set = 0
            updates: list[OutcomeUpdate] = []
            for window_hours, window_label, outcome_col, prior_col in _WINDOWS:
                batch = await track_window_outcomes(
                    session,
                    window_hours=window_hours,
                    window_label=window_label,
                    outcome_col=outcome_col,
                    prior_col=prior_col,
                )
                for update in batch:
                    if await _apply_outcome_update(session, update):
                        statuses_set += 1
                updates.extend(batch)
                await session.flush()

            run = await session.get(IngestionRun, run_id)
            if run is None:
                raise RuntimeError(f"ingestion_run {run_id} not found")
            run.status = "completed"
            run.outcomes_tracked = len(updates)
            run.completed_at = utcnow()
            await session.commit()
            logger.info(
                "[tasks/track_outcomes] completed outcomes_tracked=%s statuses_set=%s",
                len(updates),
                statuses_set,
            )
    except Exception as exc:
        if run_id is not None:
            await _mark_ingestion_failed(run_id, exc)
        raise


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def fetch_resolutions(self) -> None:
    try:
        run_async_task(_fetch_resolutions_async())
    except Exception as exc:
        logger.error("[tasks/fetch_resolutions] %s", exc)
        raise self.retry(exc=exc, countdown=_retry_countdown(self.request.retries)) from exc


async def _apply_resolutions(
    session: AsyncSession,
    resolutions: list[MarketResolution],
) -> int:
    applied = 0
    now = utcnow()

    for resolution in resolutions:
        market = await session.scalar(
            select(Market).where(
                Market.exchange == resolution.exchange,
                Market.external_id == resolution.external_id,
            )
        )
        if market is None:
            continue

        if market.resolved_outcome is not None:
            if market.resolved_outcome != resolution.resolved_outcome:
                logger.warning(
                    "[tasks/fetch_resolutions] market=%s conflict existing=%s new=%s",
                    market.id,
                    market.resolved_outcome,
                    resolution.resolved_outcome,
                )
            continue

        market.resolved_outcome = resolution.resolved_outcome
        market.resolved_at = resolution.resolved_at
        market.is_active = False
        market.updated_at = now
        applied += 1

        pending_signals = await session.scalars(
            select(Signal).where(
                or_(
                    Signal.market_a_id == market.id,
                    Signal.market_b_id == market.id,
                ),
                Signal.market_resolved_outcome.is_(None),
            )
        )
        for signal in pending_signals.all():
            signal.market_resolved_outcome = resolution.resolved_outcome

        conflict_signals = await session.scalars(
            select(Signal).where(
                or_(
                    Signal.market_a_id == market.id,
                    Signal.market_b_id == market.id,
                ),
                Signal.market_resolved_outcome.isnot(None),
                Signal.market_resolved_outcome != resolution.resolved_outcome,
            )
        )
        for signal in conflict_signals.all():
            logger.warning(
                "[tasks/fetch_resolutions] signal=%s outcome conflict existing=%s new=%s",
                signal.id,
                signal.market_resolved_outcome,
                resolution.resolved_outcome,
            )

    return applied


async def _fetch_resolutions_async() -> None:
    expired = await _expire_stale_ingests("resolutions")
    if expired:
        logger.warning(
            "[tasks/fetch_resolutions] expired %d stale running ingestion(s)",
            expired,
        )

    if await _has_active_ingest("resolutions"):
        logger.info("[tasks/fetch_resolutions] skipped — already in progress")
        return

    logger.info("[tasks/fetch_resolutions] started")
    run_id: UUID | None = None

    try:
        async with async_session() as session:
            run = IngestionRun(run_type="resolutions", status="running")
            session.add(run)
            await session.commit()
            run_id = run.id

        resolutions = await fetch_market_resolutions()

        async with async_session() as session:
            applied = await _apply_resolutions(session, resolutions)
            run = await session.get(IngestionRun, run_id)
            if run is None:
                raise RuntimeError(f"ingestion_run {run_id} not found")
            run.status = "completed"
            run.completed_at = utcnow()
            await session.commit()
            logger.info(
                "[tasks/fetch_resolutions] completed resolutions_applied=%s raw=%s",
                applied,
                len(resolutions),
            )
    except Exception as exc:
        if run_id is not None:
            await _mark_ingestion_failed(run_id, exc)
        raise


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def extract_patterns(self) -> None:
    try:
        run_async_task(_extract_patterns_async())
    except Exception as exc:
        logger.error("[tasks/extract_patterns] %s", exc)
        raise self.retry(exc=exc, countdown=_retry_countdown(self.request.retries)) from exc


async def _upsert_patterns(session: AsyncSession, patterns: list[PatternRecord]) -> int:
    if not patterns:
        return 0

    pattern_types = {pattern.pattern_type for pattern in patterns}
    await session.execute(
        delete(LearnedPattern).where(LearnedPattern.pattern_type.in_(pattern_types))
    )

    now = utcnow()
    rows = [
        {
            "pattern_type": pattern.pattern_type,
            "category": pattern.category,
            "cause": pattern.cause,
            "sample_size": pattern.sample_size,
            "metric_value": pattern.metric_value,
            "metadata": pattern.metadata,
            "computed_at": now,
        }
        for pattern in patterns
    ]
    insert_stmt = insert(LearnedPattern.__table__).values(rows)
    upsert_stmt = insert_stmt.on_conflict_do_update(
        constraint="uq_learned_patterns_type_category_cause",
        set_={
            "sample_size": insert_stmt.excluded.sample_size,
            "metric_value": insert_stmt.excluded.metric_value,
            "metadata": insert_stmt.excluded.metadata,
            "computed_at": insert_stmt.excluded.computed_at,
        },
    )
    await session.execute(upsert_stmt)
    return len(patterns)


async def _upsert_text_pattern(
    session: AsyncSession,
    pattern_type: str,
    text: str,
) -> None:
    now = utcnow()
    row = {
        "pattern_type": pattern_type,
        "category": None,
        "cause": None,
        "sample_size": 1,
        "metric_value": Decimal("0"),
        "metadata": {"text": text},
        "computed_at": now,
    }
    insert_stmt = insert(LearnedPattern.__table__).values([row])
    upsert_stmt = insert_stmt.on_conflict_do_update(
        constraint="uq_learned_patterns_type_category_cause",
        set_={
            "sample_size": insert_stmt.excluded.sample_size,
            "metric_value": insert_stmt.excluded.metric_value,
            "metadata": insert_stmt.excluded.metadata,
            "computed_at": insert_stmt.excluded.computed_at,
        },
    )
    await session.execute(upsert_stmt)


async def _extract_patterns_async() -> None:
    expired = await _expire_stale_ingests("patterns")
    if expired:
        logger.warning(
            "[tasks/extract_patterns] expired %d stale running ingestion(s)",
            expired,
        )

    if await _has_active_ingest("patterns"):
        logger.info("[tasks/extract_patterns] skipped — already in progress")
        return

    logger.info("[tasks/extract_patterns] started")
    run_id: UUID | None = None

    try:
        async with async_session() as session:
            run = IngestionRun(run_type="patterns", status="running")
            session.add(run)
            await session.commit()
            run_id = run.id

        async with async_session() as session:
            eligible_count = await count_eligible_signals(session)
            if eligible_count < MIN_ELIGIBLE_SIGNALS:
                logger.warning(
                    "[tasks/extract_patterns] only %s eligible signals (need %s)",
                    eligible_count,
                    MIN_ELIGIBLE_SIGNALS,
                )
                run = await session.get(IngestionRun, run_id)
                if run is None:
                    raise RuntimeError(f"ingestion_run {run_id} not found")
                run.status = "completed"
                run.completed_at = utcnow()
                await session.commit()
                return

            patterns = await compute_learning_patterns(session)
            patterns.extend(await compute_cause_accuracy(session))
            pattern_count = await _upsert_patterns(session, patterns)

            if settings.PROMPT_SYNTHESIS_ENABLED:
                rules = await synthesize_prompt_rules(patterns)
                if rules:
                    await _upsert_text_pattern(session, "prompt_rules", rules)
                    pattern_count += 1
                    logger.info("[tasks/extract_patterns] synthesized prompt rules")

            if settings.INSIGHTS_BRIEFING_ENABLED:
                briefing = await synthesize_insights_briefing(patterns)
                if briefing:
                    await _upsert_text_pattern(session, "insights_briefing", briefing)
                    pattern_count += 1
                    logger.info("[tasks/extract_patterns] synthesized insights briefing")

            run = await session.get(IngestionRun, run_id)
            if run is None:
                raise RuntimeError(f"ingestion_run {run_id} not found")
            run.status = "completed"
            run.completed_at = utcnow()
            await session.commit()
            logger.info(
                "[tasks/extract_patterns] computed %s patterns from %s signals",
                pattern_count,
                eligible_count,
            )
    except Exception as exc:
        if run_id is not None:
            await _mark_ingestion_failed(run_id, exc)
        raise
