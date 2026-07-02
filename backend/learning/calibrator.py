import logging
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.learning.pattern_extractor import PatternRecord, _ratio

logger = logging.getLogger(__name__)

MIN_CAUSE_SAMPLES = 5

_CAUSE_ACCURACY_SQL = text("""
    SELECT m.category,
           s.analysis->>'cause' AS cause,
           COUNT(*) AS total,
           SUM(
               CASE
                   WHEN s.analysis->>'durability' = 'durable'
                        AND s.outcome_status IN ('persisted', 'widened')
                   THEN 1
                   WHEN s.analysis->>'durability' = 'noise'
                        AND s.outcome_status IN ('closed', 'narrowed')
                   THEN 1
                   ELSE 0
               END
           ) AS correct_count
    FROM signals s
    INNER JOIN markets m ON s.market_a_id = m.id
    WHERE s.analysis_status = 'complete'
      AND s.outcome_status IS NOT NULL
      AND s.market_resolved_outcome IS NOT NULL
      AND m.category IS NOT NULL
      AND s.analysis->>'cause' IS NOT NULL
      AND s.analysis->>'durability' IN ('durable', 'noise')
    GROUP BY m.category, s.analysis->>'cause'
    HAVING COUNT(*) >= :min_samples
""")


async def compute_cause_accuracy(session: AsyncSession) -> list[PatternRecord]:
    result = await session.execute(_CAUSE_ACCURACY_SQL, {"min_samples": MIN_CAUSE_SAMPLES})
    patterns: list[PatternRecord] = []
    for row in result.all():
        patterns.append(
            PatternRecord(
                pattern_type="cause_accuracy",
                category=row.category,
                cause=row.cause,
                sample_size=int(row.total),
                metric_value=_ratio(int(row.correct_count), int(row.total)),
                metadata={},
            )
        )
    return patterns


if __name__ == "__main__":
    assert _ratio(4, 6) == Decimal("0.6667")
    print("calibrator self-check ok")
