"""market_latest_prices — O(1) latest price reads for detection."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "market_latest_prices",
        sa.Column("market_id", sa.Uuid(), nullable=False),
        sa.Column("yes_price", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("no_price", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("volume_24h", sa.Numeric(precision=18, scale=2), nullable=False, server_default=sa.text("0")),
        sa.Column("liquidity", sa.Numeric(precision=18, scale=2), nullable=False, server_default=sa.text("0")),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("market_id"),
    )
    op.execute(
        """
        INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
        SELECT DISTINCT ON (market_id)
            market_id, yes_price, no_price, volume_24h, liquidity, captured_at
        FROM price_snapshots
        ORDER BY market_id, captured_at DESC
        """
    )


def downgrade() -> None:
    op.drop_table("market_latest_prices")
