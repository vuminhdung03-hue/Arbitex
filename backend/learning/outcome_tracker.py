import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.detectors.arbitrage import gap_pct as compute_gap
from backend.models.base import utcnow
from backend.models.market_latest_price import MarketLatestPrice
from backend.models.signal import Signal
from backend.models.signal_outcome import SignalOutcome

logger = logging.getLogger(__name__)

_TRACKED_TYPES = ("arb", "correlation")
_WINDOWS = (
    (1, "1h", "gap_at_1h", None),
    (4, "4h", "gap_at_4h", "gap_at_1h"),
    (24, "24h", "gap_at_24h", "gap_at_4h"),
)
_PER_WINDOW_LIMIT = 50
# ponytail: after 25h, allow 24h check even if 1h/4h never filled (missing prices)
_SOLO_24H_HOURS = 25


@dataclass(frozen=True)
class OutcomeUpdate:
    signal_id: UUID
    time_window: str
    gap_pct_now: Decimal
    checked_at: datetime


def classify_outcome(original_gap: Decimal, current_gap: Decimal) -> str:
    if current_gap < Decimal("1.0"):
        return "closed"
    ratio = current_gap / original_gap
    if ratio < Decimal("0.5"):
        return "narrowed"
    if ratio <= Decimal("1.0"):
        return "persisted"
    return "widened"


async def _find_signals_needing_check(
    session: AsyncSession,
    *,
    window_hours: int,
    outcome_col: str,
    prior_col: str | None = None,
    limit: int = _PER_WINDOW_LIMIT,
) -> list[tuple[Signal, SignalOutcome | None]]:
    cutoff = utcnow() - timedelta(hours=window_hours)
    solo_cutoff = utcnow() - timedelta(hours=_SOLO_24H_HOURS)
    outcome_attr = getattr(SignalOutcome, outcome_col)
    stmt = (
        select(Signal, SignalOutcome)
        .outerjoin(SignalOutcome, SignalOutcome.signal_id == Signal.id)
        .where(Signal.detected_at <= cutoff)
        .where(Signal.type.in_(_TRACKED_TYPES))
        .where(
            or_(
                SignalOutcome.id.is_(None),
                outcome_attr.is_(None),
            )
        )
    )
    if prior_col is not None:
        prior_attr = getattr(SignalOutcome, prior_col)
        if window_hours == 24:
            stmt = stmt.where(
                or_(
                    prior_attr.isnot(None),
                    Signal.detected_at <= solo_cutoff,
                )
            )
        else:
            stmt = stmt.where(prior_attr.isnot(None))
    result = await session.execute(stmt.limit(limit))
    return list(result.all())


async def _load_yes_prices(
    session: AsyncSession, market_ids: set[UUID]
) -> dict[UUID, Decimal]:
    if not market_ids:
        return {}
    result = await session.execute(
        select(MarketLatestPrice.market_id, MarketLatestPrice.yes_price).where(
            MarketLatestPrice.market_id.in_(market_ids)
        )
    )
    return {row.market_id: row.yes_price for row in result.all()}


async def track_window_outcomes(
    session: AsyncSession,
    *,
    window_hours: int,
    window_label: str,
    outcome_col: str,
    prior_col: str | None,
) -> list[OutcomeUpdate]:
    updates: list[OutcomeUpdate] = []
    now = utcnow()

    signals_to_check = await _find_signals_needing_check(
        session,
        window_hours=window_hours,
        outcome_col=outcome_col,
        prior_col=prior_col,
    )
    if not signals_to_check:
        return updates

    market_ids = {
        market_id
        for signal, _outcome in signals_to_check
        for market_id in (signal.market_a_id, signal.market_b_id)
        if market_id is not None
    }
    prices = await _load_yes_prices(session, market_ids)

    for signal, _outcome in signals_to_check:
        try:
            if signal.market_b_id is None:
                continue
            yes_a = prices.get(signal.market_a_id)
            yes_b = prices.get(signal.market_b_id)
            if yes_a is None or yes_b is None:
                continue
            updates.append(
                OutcomeUpdate(
                    signal_id=signal.id,
                    time_window=window_label,
                    gap_pct_now=compute_gap(yes_a, yes_b),
                    checked_at=now,
                )
            )
        except Exception as exc:
            logger.warning(
                "[outcome_tracker] signal=%s window=%s error=%s",
                signal.id,
                window_label,
                exc,
            )

    return updates


async def track_signal_outcomes(session: AsyncSession) -> list[OutcomeUpdate]:
    """
    Finds signals needing outcome checks.
    Reads current prices from market_latest_prices.
    Returns outcome updates — never writes to DB.
    """
    updates: list[OutcomeUpdate] = []
    for window_hours, window_label, outcome_col, prior_col in _WINDOWS:
        updates.extend(
            await track_window_outcomes(
                session,
                window_hours=window_hours,
                window_label=window_label,
                outcome_col=outcome_col,
                prior_col=prior_col,
            )
        )
    return updates


if __name__ == "__main__":
    assert compute_gap(Decimal("0.60"), Decimal("0.45")) == Decimal("15.0000")
    assert classify_outcome(Decimal("15"), Decimal("0.5")) == "closed"
    assert classify_outcome(Decimal("15"), Decimal("5")) == "narrowed"
    assert classify_outcome(Decimal("15"), Decimal("12")) == "persisted"
    assert classify_outcome(Decimal("15"), Decimal("20")) == "widened"
    print("outcome_tracker self-check ok")
