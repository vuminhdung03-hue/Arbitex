import logging
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models.ingestion_run import IngestionRun
from backend.models.learned_pattern import LearnedPattern
from backend.schemas.ingestion_run import (
    CalibrationEntry,
    CalibrationResponse,
    IngestionRunResponse,
    InsightsBriefingResponse,
    LearnedPatternResponse,
    PatternTypeGroup,
    SystemRunTypeGroup,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/insights", tags=["insights"])

RUN_TYPES = ("markets", "news", "outcomes", "resolutions", "patterns")


def _pattern_response(row: LearnedPattern) -> LearnedPatternResponse:
    return LearnedPatternResponse(
        id=row.id,
        pattern_type=row.pattern_type,
        category=row.category,
        cause=row.cause,
        sample_size=row.sample_size,
        metric_value=row.metric_value,
        metadata=row.metadata_,
        computed_at=row.computed_at,
    )


def _aggregate_calibration(rows: list[LearnedPattern]) -> list[CalibrationEntry]:
    totals: dict[str, tuple[Decimal, int]] = defaultdict(lambda: (Decimal("0"), 0))
    for row in rows:
        if row.cause is None:
            continue
        weighted, samples = totals[row.cause]
        totals[row.cause] = (
            weighted + row.metric_value * row.sample_size,
            samples + row.sample_size,
        )

    scores: list[CalibrationEntry] = []
    for cause, (weighted, samples) in sorted(totals.items()):
        accuracy = float(weighted / samples) if samples > 0 else 0.0
        scores.append(
            CalibrationEntry(cause=cause, accuracy=accuracy, sample_size=samples)
        )
    return scores


@router.get("/patterns", response_model=list[PatternTypeGroup])
async def list_patterns(
    session: AsyncSession = Depends(get_session),
) -> list[PatternTypeGroup]:
    try:
        result = await session.execute(
            select(LearnedPattern).order_by(
                LearnedPattern.pattern_type,
                LearnedPattern.computed_at.desc(),
            )
        )
        grouped: dict[str, list[LearnedPatternResponse]] = defaultdict(list)
        for row in result.scalars().all():
            grouped[row.pattern_type].append(_pattern_response(row))

        return [
            PatternTypeGroup(pattern_type=pattern_type, patterns=patterns)
            for pattern_type, patterns in sorted(grouped.items())
        ]
    except Exception as e:
        logger.error("[insights/patterns] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/calibration", response_model=CalibrationResponse)
async def get_calibration(
    session: AsyncSession = Depends(get_session),
) -> CalibrationResponse:
    try:
        result = await session.execute(
            select(LearnedPattern).where(LearnedPattern.pattern_type == "cause_accuracy")
        )
        rows = list(result.scalars().all())
        return CalibrationResponse(scores=_aggregate_calibration(rows))
    except Exception as e:
        logger.error("[insights/calibration] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/system", response_model=list[SystemRunTypeGroup])
async def get_system_health(
    session: AsyncSession = Depends(get_session),
) -> list[SystemRunTypeGroup]:
    try:
        groups: list[SystemRunTypeGroup] = []
        for run_type in RUN_TYPES:
            result = await session.execute(
                select(IngestionRun)
                .where(IngestionRun.run_type == run_type)
                .order_by(IngestionRun.started_at.desc())
                .limit(10)
            )
            runs = [
                IngestionRunResponse.model_validate(run)
                for run in result.scalars().all()
            ]
            groups.append(SystemRunTypeGroup(run_type=run_type, runs=runs))
        return groups
    except Exception as e:
        logger.error("[insights/system] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/briefing", response_model=InsightsBriefingResponse)
async def get_insights_briefing(
    session: AsyncSession = Depends(get_session),
) -> InsightsBriefingResponse:
    try:
        result = await session.execute(
            select(LearnedPattern)
            .where(LearnedPattern.pattern_type == "insights_briefing")
            .order_by(LearnedPattern.computed_at.desc())
            .limit(1)
        )
        row = result.scalar_one_or_none()
        if row is None:
            return InsightsBriefingResponse(text=None, computed_at=None)
        text = row.metadata_.get("text")
        return InsightsBriefingResponse(
            text=str(text) if text else None,
            computed_at=row.computed_at,
        )
    except Exception as e:
        logger.error("[insights/briefing] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e
