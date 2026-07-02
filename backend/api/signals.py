import asyncio
import logging
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import verify_analyze_request
from backend.config import settings
from backend.database import get_session
from backend.models.signal import Signal
from backend.schemas.signal import SignalListResponse, SignalResponse
from backend.signal_serializer import load_signal_response, load_signal_responses
from backend.worker.tasks import (
    _analyze_signal_async,
    _analyze_types,
    _claim_signal_for_analysis,
    analyze_signal_task,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/signals", tags=["signals"])

SIGNAL_TYPES = frozenset({"arb", "overround", "correlation"})
OUTCOME_STATUSES = frozenset({"closed", "narrowed", "persisted", "widened"})
_analyze_tasks: set[asyncio.Task[None]] = set()


def _schedule_analyze(signal_id: UUID, *, claimed: bool = False) -> None:
    task = asyncio.create_task(_analyze_signal_async(signal_id, claimed=claimed))
    _analyze_tasks.add(task)
    task.add_done_callback(_analyze_tasks.discard)


async def _list_signals(
    session: AsyncSession,
    *,
    signal_type: str | None,
    outcome_status: str | None,
    from_date: date | None,
    to_date: date | None,
    page: int,
    page_size: int,
) -> SignalListResponse:
    filters = []
    if signal_type is not None:
        filters.append(Signal.type == signal_type)
    if outcome_status == "unresolved":
        filters.append(Signal.outcome_status.is_(None))
    elif outcome_status is not None:
        filters.append(Signal.outcome_status == outcome_status)
    if from_date is not None:
        filters.append(
            Signal.detected_at
            >= datetime.combine(from_date, time.min, tzinfo=timezone.utc)
        )
    if to_date is not None:
        filters.append(
            Signal.detected_at
            < datetime.combine(to_date, time.max, tzinfo=timezone.utc)
        )

    count_query = select(func.count()).select_from(Signal)
    if filters:
        count_query = count_query.where(*filters)
    total = int(await session.scalar(count_query) or 0)

    offset = (page - 1) * page_size
    rows_query = (
        select(Signal)
        .order_by(Signal.detected_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    if filters:
        rows_query = rows_query.where(*filters)

    signals = list((await session.execute(rows_query)).scalars().all())
    return SignalListResponse(
        signals=await load_signal_responses(session, signals),
        total=total,
    )


@router.get("/history", response_model=SignalListResponse)
async def list_signal_history(
    type: str | None = Query(None, description="Filter by signal type"),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    outcome_status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> SignalListResponse:
    try:
        if type is not None and type not in SIGNAL_TYPES:
            raise HTTPException(status_code=422, detail="Invalid signal type")
        if outcome_status is not None and outcome_status not in OUTCOME_STATUSES | {
            "unresolved"
        }:
            raise HTTPException(status_code=422, detail="Invalid outcome status")

        return await _list_signals(
            session,
            signal_type=type,
            outcome_status=outcome_status,
            from_date=from_date,
            to_date=to_date,
            page=page,
            page_size=page_size,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[signals/history] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("", response_model=SignalListResponse)
async def list_signals(
    type: str | None = Query(None, description="Filter by signal type"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> SignalListResponse:
    try:
        if type is not None and type not in SIGNAL_TYPES:
            raise HTTPException(status_code=422, detail="Invalid signal type")

        return await _list_signals(
            session,
            signal_type=type,
            outcome_status=None,
            from_date=None,
            to_date=None,
            page=page,
            page_size=page_size,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[signals/list] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/{signal_id}", response_model=SignalResponse)
async def get_signal(
    signal_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> SignalResponse:
    try:
        response = await load_signal_response(session, signal_id)
        if response is None:
            raise HTTPException(status_code=404, detail="Signal not found")
        return response
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[signals/get] signal_id=%s %s", signal_id, e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.post("/{signal_id}/analyze", response_model=SignalResponse)
async def request_signal_analysis(
    signal_id: UUID,
    session: AsyncSession = Depends(get_session),
    _: None = Depends(verify_analyze_request),
) -> SignalResponse:
    try:
        signal = await session.get(Signal, signal_id)
        if signal is None:
            raise HTTPException(status_code=404, detail="Signal not found")
        if signal.type not in _analyze_types():
            raise HTTPException(status_code=422, detail="Signal type is not analyzable")
        if signal.analysis_status == "complete":
            response = await load_signal_response(session, signal_id)
            if response is None:
                raise HTTPException(status_code=404, detail="Signal not found")
            return response
        if signal.analysis_status == "processing":
            response = await load_signal_response(session, signal_id)
            if response is None:
                raise HTTPException(status_code=404, detail="Signal not found")
            return response
        if signal.analysis_status not in {"unrequested", "failed", "pending"}:
            raise HTTPException(
                status_code=422,
                detail=f"Cannot analyze signal in status {signal.analysis_status}",
            )

        # ponytail: fire-and-forget in API process — frontend polls; avoids HTTP timeout
        if settings.ANALYSIS_MODE == "on_demand":
            if not await _claim_signal_for_analysis(session, signal_id):
                session.expire_all()
                response = await load_signal_response(session, signal_id)
                if response is None:
                    raise HTTPException(status_code=404, detail="Signal not found")
                return response
            await session.commit()
            _schedule_analyze(signal_id, claimed=True)
            session.expire_all()
            response = await load_signal_response(session, signal_id)
            if response is None:
                raise HTTPException(status_code=404, detail="Signal not found")
            return response

        await session.execute(
            update(Signal)
            .where(Signal.id == signal_id)
            .values(analysis_status="pending")
        )
        await session.commit()
        analyze_signal_task.delay(str(signal_id))

        response = await load_signal_response(session, signal_id)
        if response is None:
            raise HTTPException(status_code=404, detail="Signal not found")
        return response
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[signals/analyze] signal_id=%s %s", signal_id, e)
        raise HTTPException(status_code=500, detail="Internal server error") from e
