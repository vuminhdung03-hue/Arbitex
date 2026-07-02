from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, utcnow


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    market_id: Mapped[UUID] = mapped_column(ForeignKey("markets.id"))
    yes_price: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    no_price: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    volume_24h: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    liquidity: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0"))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
