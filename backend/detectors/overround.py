from decimal import Decimal
from uuid import UUID

from backend.detectors.arbitrage import DetectedSignal


def score_overround(
    market_id: UUID,
    yes: Decimal,
    no: Decimal,
    threshold_pct: float,
) -> DetectedSignal | None:
    overround = float(yes) + float(no) - 1.0
    gap_pct = Decimal(str(round(overround * 100, 4)))
    if gap_pct < Decimal(str(threshold_pct)):
        return None

    overpriced_side = "yes" if float(yes) > 0.5 else "no"
    return DetectedSignal(
        type="overround",
        market_a_id=market_id,
        market_b_id=None,
        yes_price_a=yes,
        yes_price_b=None,
        gap_pct=gap_pct,
        implied_profit_pct=None,
        overpriced_side=overpriced_side,
    )


def detect_overround(
    candidates: list[tuple[UUID, Decimal, Decimal]],
    threshold_pct: float,
) -> list[DetectedSignal]:
    signals: list[DetectedSignal] = []
    for market_id, yes, no in candidates:
        scored = score_overround(market_id, yes, no, threshold_pct)
        if scored is not None:
            signals.append(scored)
    return signals


if __name__ == "__main__":
    from uuid import uuid4

    market_id = uuid4()
    hit = score_overround(market_id, Decimal("0.55"), Decimal("0.52"), 5.0)
    assert hit is not None and hit.gap_pct == Decimal("7.0000")
    assert hit.overpriced_side == "yes"
    miss = score_overround(market_id, Decimal("0.50"), Decimal("0.50"), 5.0)
    assert miss is None
    no_side = score_overround(market_id, Decimal("0.30"), Decimal("0.76"), 5.0)
    assert no_side is not None and no_side.overpriced_side == "no"
    print("overround self-check ok")
