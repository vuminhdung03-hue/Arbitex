from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class MarketResponse(BaseModel):
    id: UUID
    exchange: str
    question: str
    category: str | None
    yes_price: Decimal
    no_price: Decimal
    volume_24h: Decimal
    is_active: bool
    closes_at: datetime | None = None
    resolved_outcome: str | None

    model_config = {"from_attributes": True}


class PriceSnapshotResponse(BaseModel):
    yes_price: Decimal
    no_price: Decimal
    captured_at: datetime


class MarketDetailResponse(MarketResponse):
    price_history: list[PriceSnapshotResponse]


class MarketListResponse(BaseModel):
    markets: list[MarketResponse]
    total: int
    page: int
