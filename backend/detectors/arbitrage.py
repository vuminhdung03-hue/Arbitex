from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

ESTIMATED_FEE_PCT = Decimal("0.02")


@dataclass(frozen=True)
class DetectedSignal:
    type: str
    market_a_id: UUID
    market_b_id: UUID | None
    yes_price_a: Decimal
    yes_price_b: Decimal | None
    gap_pct: Decimal
    implied_profit_pct: Decimal | None
    overpriced_side: str | None = None
    match_quality: str | None = None
    equivalence_reason: str | None = None


def gap_pct(yes_a: Decimal, yes_b: Decimal) -> Decimal:
    gap = abs(float(yes_a) - float(yes_b))
    return Decimal(str(round(gap * 100, 4)))


def score_arb_pair(
    market_a_id: UUID,
    market_b_id: UUID,
    yes_a: Decimal,
    yes_b: Decimal,
    min_gap_pct: float,
) -> DetectedSignal | None:
    gap_pct_value = gap_pct(yes_a, yes_b)
    if gap_pct_value < Decimal(str(min_gap_pct)):
        return None

    implied_profit = gap_pct_value - (ESTIMATED_FEE_PCT * 100)
    return DetectedSignal(
        type="arb",
        market_a_id=market_a_id,
        market_b_id=market_b_id,
        yes_price_a=yes_a,
        yes_price_b=yes_b,
        gap_pct=gap_pct_value,
        implied_profit_pct=max(implied_profit, Decimal("0")),
    )


def detect_arbitrage(
    candidates: list[tuple[UUID, UUID, Decimal, Decimal]],
    min_gap_pct: float,
) -> list[DetectedSignal]:
    signals: list[DetectedSignal] = []
    for market_a_id, market_b_id, yes_a, yes_b in candidates:
        scored = score_arb_pair(market_a_id, market_b_id, yes_a, yes_b, min_gap_pct)
        if scored is not None:
            signals.append(scored)
    return signals


_QUALITY_RANK = {"exact": 2, "similar": 1, "dubious": 0}


def pick_best_arb_per_poly(signals: list[DetectedSignal]) -> list[DetectedSignal]:
    """One signal per Polymarket — prefer exact match, then highest gap."""
    best: dict[UUID, DetectedSignal] = {}
    for signal in signals:
        poly_id = signal.market_a_id
        existing = best.get(poly_id)
        if existing is None:
            best[poly_id] = signal
            continue
        sig_rank = (
            _QUALITY_RANK.get(signal.match_quality or "similar", 1),
            float(signal.gap_pct),
        )
        ex_rank = (
            _QUALITY_RANK.get(existing.match_quality or "similar", 1),
            float(existing.gap_pct),
        )
        if sig_rank > ex_rank:
            best[poly_id] = signal
    return list(best.values())


if __name__ == "__main__":
    from uuid import uuid4

    poly_id = uuid4()
    kalshi_id = uuid4()
    hit = score_arb_pair(poly_id, kalshi_id, Decimal("0.60"), Decimal("0.45"), 3.0)
    assert hit is not None and hit.gap_pct == Decimal("15.0000")
    miss = score_arb_pair(poly_id, kalshi_id, Decimal("0.50"), Decimal("0.48"), 3.0)
    assert miss is None
    kalshi_b = uuid4()
    low = score_arb_pair(poly_id, kalshi_id, Decimal("0.60"), Decimal("0.50"), 3.0)
    high = score_arb_pair(poly_id, kalshi_b, Decimal("0.60"), Decimal("0.40"), 3.0)
    assert low is not None and high is not None
    picked = pick_best_arb_per_poly([low, high])
    assert len(picked) == 1 and picked[0].gap_pct == Decimal("20.0000")
    print("arbitrage self-check ok")
