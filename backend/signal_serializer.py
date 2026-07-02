import logging
from decimal import Decimal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.market import Market
from backend.models.market_latest_price import MarketLatestPrice
from backend.models.signal import Signal
from backend.schemas.market import MarketResponse
from backend.schemas.signal import SignalAnalysis, SignalResponse

logger = logging.getLogger(__name__)

_ZERO = Decimal("0")


def _extract_equivalence(raw: dict | None) -> tuple[str | None, str | None]:
    if not raw:
        return None, None
    equiv = raw.get("equivalence")
    if not isinstance(equiv, dict):
        return None, None
    quality = equiv.get("match_quality")
    reason = equiv.get("reason")
    return (
        str(quality) if quality else None,
        str(reason) if reason else None,
    )


def parse_analysis(raw: dict | None, analysis_status: str) -> SignalAnalysis | None:
    if analysis_status != "complete" or not raw:
        return None
    analysis_only = {k: v for k, v in raw.items() if k != "equivalence"}
    try:
        return SignalAnalysis.model_validate(analysis_only)
    except ValidationError as e:
        logger.warning("[signal_serializer/parse_analysis] invalid analysis JSON: %s", e)
        return None


def market_response(
    market: Market,
    prices: dict[UUID, MarketLatestPrice],
) -> MarketResponse:
    price = prices.get(market.id)
    return MarketResponse(
        id=market.id,
        exchange=market.exchange,
        question=market.question,
        category=market.category,
        yes_price=price.yes_price if price else _ZERO,
        no_price=price.no_price if price else _ZERO,
        volume_24h=price.volume_24h if price else _ZERO,
        is_active=market.is_active,
        closes_at=market.closes_at,
        resolved_outcome=market.resolved_outcome,
    )


def signal_response(
    signal: Signal,
    markets: dict[UUID, Market],
    prices: dict[UUID, MarketLatestPrice],
) -> SignalResponse:
    market_a = markets[signal.market_a_id]
    market_b = markets.get(signal.market_b_id) if signal.market_b_id else None
    match_quality, equivalence_reason = _extract_equivalence(signal.analysis)
    return SignalResponse(
        id=signal.id,
        type=signal.type,
        market_a=market_response(market_a, prices),
        market_b=market_response(market_b, prices) if market_b else None,
        gap_pct=signal.gap_pct,
        implied_profit_pct=signal.implied_profit_pct,
        overpriced_side=signal.overpriced_side,
        match_quality=match_quality,
        equivalence_reason=equivalence_reason,
        analysis=parse_analysis(signal.analysis, signal.analysis_status),
        analysis_status=signal.analysis_status,
        outcome_status=signal.outcome_status,
        detected_at=signal.detected_at,
    )


async def fetch_markets(
    session: AsyncSession,
    market_ids: set[UUID],
) -> dict[UUID, Market]:
    if not market_ids:
        return {}
    result = await session.execute(select(Market).where(Market.id.in_(market_ids)))
    return {market.id: market for market in result.scalars().all()}


async def _fetch_latest_prices(
    session: AsyncSession,
    market_ids: set[UUID],
) -> dict[UUID, MarketLatestPrice]:
    if not market_ids:
        return {}
    result = await session.execute(
        select(MarketLatestPrice).where(MarketLatestPrice.market_id.in_(market_ids))
    )
    return {row.market_id: row for row in result.scalars().all()}


def collect_market_ids(signals: list[Signal]) -> set[UUID]:
    market_ids: set[UUID] = set()
    for signal in signals:
        market_ids.add(signal.market_a_id)
        if signal.market_b_id is not None:
            market_ids.add(signal.market_b_id)
    return market_ids


async def load_signal_response(
    session: AsyncSession,
    signal_id: UUID,
) -> SignalResponse | None:
    signal = await session.get(Signal, signal_id)
    if signal is None:
        return None

    market_ids = {signal.market_a_id}
    if signal.market_b_id is not None:
        market_ids.add(signal.market_b_id)

    markets = await fetch_markets(session, market_ids)
    if signal.market_a_id not in markets:
        logger.warning(
            "[signal_serializer/load_signal_response] market_a_id=%s missing",
            signal.market_a_id,
        )
        return None

    prices = await _fetch_latest_prices(session, market_ids)
    return signal_response(signal, markets, prices)


async def load_signal_responses(
    session: AsyncSession,
    signals: list[Signal],
) -> list[SignalResponse]:
    market_ids = collect_market_ids(signals)
    markets = await fetch_markets(session, market_ids)
    prices = await _fetch_latest_prices(session, market_ids)
    return [
        signal_response(signal, markets, prices)
        for signal in signals
        if signal.market_a_id in markets
    ]
