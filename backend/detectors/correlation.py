from decimal import Decimal
from uuid import UUID

from backend.detectors.arbitrage import DetectedSignal


def score_correlation_pair(
    market_a_id: UUID,
    market_b_id: UUID,
    yes_a: Decimal,
    yes_b: Decimal,
    threshold_pct: float,
) -> DetectedSignal | None:
    price_diff = float(yes_b) - float(yes_a)
    if abs(price_diff) * 100 < threshold_pct:
        return None

    gap_pct = Decimal(str(round(abs(price_diff) * 100, 4)))
    return DetectedSignal(
        type="correlation",
        market_a_id=market_a_id,
        market_b_id=market_b_id,
        yes_price_a=yes_a,
        yes_price_b=yes_b,
        gap_pct=gap_pct,
        implied_profit_pct=None,
        overpriced_side=None,
    )


def detect_correlation(
    candidates: list[tuple[UUID, UUID, Decimal, Decimal]],
    threshold_pct: float,
) -> list[DetectedSignal]:
    signals: list[DetectedSignal] = []
    for market_a_id, market_b_id, yes_a, yes_b in candidates:
        scored = score_correlation_pair(
            market_a_id, market_b_id, yes_a, yes_b, threshold_pct
        )
        if scored is not None:
            signals.append(scored)
    return signals


if __name__ == "__main__":
    from uuid import uuid4

    a_id = uuid4()
    b_id = uuid4()
    hit = score_correlation_pair(a_id, b_id, Decimal("0.40"), Decimal("0.55"), 10.0)
    assert hit is not None and hit.gap_pct == Decimal("15.0000")
    miss = score_correlation_pair(a_id, b_id, Decimal("0.50"), Decimal("0.55"), 10.0)
    assert miss is None
    print("correlation self-check ok")
