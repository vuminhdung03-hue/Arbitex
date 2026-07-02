from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base


class SignalOutcome(Base):
    __tablename__ = "signal_outcomes"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    signal_id: Mapped[UUID] = mapped_column(ForeignKey("signals.id"), unique=True)
    gap_at_1h: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    gap_at_4h: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    gap_at_24h: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    checked_at_1h: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_at_4h: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_at_24h: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
