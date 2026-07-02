import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.signal import Signal

logger = logging.getLogger(__name__)

MIN_ELIGIBLE_SIGNALS = 50
MIN_CATEGORY_SAMPLES = 10

_CONFIDENCE_BUCKETS = (
    ("1-3", 1, 3),
    ("4-6", 4, 6),
    ("7-10", 7, 10),
)

_CATEGORY_DURABILITY_SQL = text("""
    SELECT m.category,
           COUNT(*) AS total,
           SUM(
               CASE WHEN s.outcome_status IN ('persisted', 'widened') THEN 1 ELSE 0 END
           ) AS durable_count
    FROM signals s
    INNER JOIN markets m ON s.market_a_id = m.id
    WHERE s.analysis_status = 'complete'
      AND s.outcome_status IS NOT NULL
      AND s.market_resolved_outcome IS NOT NULL
      AND m.category IS NOT NULL
    GROUP BY m.category
    HAVING COUNT(*) >= :min_samples
""")

_HOURLY_GAP_SQL = text("""
    SELECT EXTRACT(HOUR FROM s.detected_at AT TIME ZONE 'UTC')::int AS hour_utc,
           COUNT(*) AS total,
           AVG(so.gap_at_24h / NULLIF(s.gap_pct, 0)) AS avg_ratio
    FROM signals s
    INNER JOIN signal_outcomes so ON so.signal_id = s.id
    WHERE s.analysis_status = 'complete'
      AND s.outcome_status IS NOT NULL
      AND s.market_resolved_outcome IS NOT NULL
      AND so.gap_at_24h IS NOT NULL
      AND s.gap_pct > 0
    GROUP BY EXTRACT(HOUR FROM s.detected_at AT TIME ZONE 'UTC')::int
""")

_CONFIDENCE_BUCKET_SQL = text("""
    SELECT COUNT(*) AS total,
           SUM(
               CASE WHEN s.outcome_status IN ('persisted', 'widened') THEN 1 ELSE 0 END
           ) AS durable_count
    FROM signals s
    WHERE s.analysis_status = 'complete'
      AND s.outcome_status IS NOT NULL
      AND s.market_resolved_outcome IS NOT NULL
      AND s.analysis->>'confidence' ~ '^[0-9]+$'
      AND (s.analysis->>'confidence')::int BETWEEN :min_conf AND :max_conf
""")


@dataclass(frozen=True)
class PatternRecord:
    pattern_type: str
    category: str | None
    cause: str | None
    sample_size: int
    metric_value: Decimal
    metadata: dict


def _ratio(numerator: int, denominator: int) -> Decimal:
    if denominator <= 0:
        return Decimal("0")
    return (Decimal(numerator) / Decimal(denominator)).quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP,
    )


async def count_eligible_signals(session: AsyncSession) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(Signal)
        .where(
            Signal.analysis_status == "complete",
            Signal.outcome_status.isnot(None),
            Signal.market_resolved_outcome.isnot(None),
        )
    )
    return int(count or 0)


async def extract_category_durability(session: AsyncSession) -> list[PatternRecord]:
    result = await session.execute(
        _CATEGORY_DURABILITY_SQL,
        {"min_samples": MIN_CATEGORY_SAMPLES},
    )
    patterns: list[PatternRecord] = []
    for row in result.all():
        patterns.append(
            PatternRecord(
                pattern_type="category_durability",
                category=row.category,
                cause=None,
                sample_size=int(row.total),
                metric_value=_ratio(int(row.durable_count), int(row.total)),
                metadata={},
            )
        )
    return patterns


async def extract_confidence_calibration(session: AsyncSession) -> list[PatternRecord]:
    buckets: dict[str, float] = {}
    total_signals = 0
    high_bucket_rate = Decimal("0")

    for label, min_conf, max_conf in _CONFIDENCE_BUCKETS:
        row = (
            await session.execute(
                _CONFIDENCE_BUCKET_SQL,
                {"min_conf": min_conf, "max_conf": max_conf},
            )
        ).one()
        bucket_total = int(row.total)
        total_signals += bucket_total
        if bucket_total == 0:
            continue
        rate = _ratio(int(row.durable_count), bucket_total)
        buckets[label] = float(rate)
        if label == "7-10":
            high_bucket_rate = rate

    if not buckets:
        return []

    return [
        PatternRecord(
            pattern_type="confidence_calibration",
            category=None,
            cause=None,
            sample_size=total_signals,
            metric_value=high_bucket_rate,
            metadata={"buckets": buckets},
        )
    ]


async def extract_hourly_gap_persistence(session: AsyncSession) -> list[PatternRecord]:
    result = await session.execute(_HOURLY_GAP_SQL)
    hours: dict[str, float] = {}
    ratios: list[Decimal] = []
    total_signals = 0

    for row in result.all():
        if row.avg_ratio is None:
            continue
        total_signals += int(row.total)
        ratio = Decimal(str(row.avg_ratio)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        hours[str(int(row.hour_utc))] = float(ratio)
        ratios.append(ratio)

    if not ratios:
        return []

    mean_ratio = (sum(ratios) / Decimal(len(ratios))).quantize(
        Decimal("0.0001"),
        rounding=ROUND_HALF_UP,
    )
    return [
        PatternRecord(
            pattern_type="hourly_gap",
            category=None,
            cause=None,
            sample_size=total_signals,
            metric_value=mean_ratio,
            metadata={"hours": hours},
        )
    ]


async def extract_patterns(session: AsyncSession) -> list[PatternRecord]:
    patterns: list[PatternRecord] = []
    patterns.extend(await extract_category_durability(session))
    patterns.extend(await extract_confidence_calibration(session))
    patterns.extend(await extract_hourly_gap_persistence(session))
    return patterns


if __name__ == "__main__":
    assert _ratio(3, 4) == Decimal("0.7500")
    assert _ratio(0, 0) == Decimal("0")
    print("pattern_extractor self-check ok")
