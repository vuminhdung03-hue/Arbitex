import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_session
from backend.models.market import Market
from backend.models.market_latest_price import MarketLatestPrice
from backend.models.price_snapshot import PriceSnapshot
from backend.schemas.market import (
    MarketDetailResponse,
    MarketListResponse,
    PriceSnapshotResponse,
)
from backend.signal_serializer import market_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/markets", tags=["markets"])


@router.get("", response_model=MarketListResponse)
async def list_markets(
    exchange: str | None = Query(None),
    category: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
) -> MarketListResponse:
    try:
        filters = []
        if exchange is not None:
            filters.append(Market.exchange == exchange)
        if category is not None:
            filters.append(Market.category == category)

        count_query = select(func.count()).select_from(Market)
        if filters:
            count_query = count_query.where(*filters)
        total = int(await session.scalar(count_query) or 0)

        offset = (page - 1) * page_size
        rows_query = (
            select(Market, MarketLatestPrice)
            .outerjoin(MarketLatestPrice, Market.id == MarketLatestPrice.market_id)
            .order_by(Market.updated_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        if filters:
            rows_query = rows_query.where(*filters)

        result = await session.execute(rows_query)
        markets = [
            market_response(market, {market.id: price} if price else {})
            for market, price in result.all()
        ]

        return MarketListResponse(markets=markets, total=total, page=page)
    except Exception as e:
        logger.error("[markets/list] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e


@router.get("/{market_id}", response_model=MarketDetailResponse)
async def get_market(
    market_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> MarketDetailResponse:
    try:
        market = await session.get(Market, market_id)
        if market is None:
            raise HTTPException(status_code=404, detail="Market not found")

        price = await session.get(MarketLatestPrice, market_id)
        snapshots_result = await session.execute(
            select(PriceSnapshot)
            .where(PriceSnapshot.market_id == market_id)
            .order_by(PriceSnapshot.captured_at.desc())
            .limit(100)
        )
        price_history = [
            PriceSnapshotResponse(
                yes_price=snapshot.yes_price,
                no_price=snapshot.no_price,
                captured_at=snapshot.captured_at,
            )
            for snapshot in snapshots_result.scalars().all()
        ]

        base = market_response(market, {market.id: price} if price else {})
        return MarketDetailResponse(**base.model_dump(), price_history=price_history)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("[markets/get] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e
