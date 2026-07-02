"""Initial schema — all 7 tables with indexes."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "markets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("exchange", sa.String(length=32), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=512), nullable=False),
        sa.Column("question", sa.String(length=1024), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("embedding", Vector(1536), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_outcome", sa.String(length=8), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exchange", "external_id"),
    )

    op.create_table(
        "price_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("market_id", sa.Uuid(), nullable=False),
        sa.Column("yes_price", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("no_price", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("volume_24h", sa.Numeric(precision=18, scale=2), nullable=False, server_default=sa.text("0")),
        sa.Column("liquidity", sa.Numeric(precision=18, scale=2), nullable=False, server_default=sa.text("0")),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "signals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("market_a_id", sa.Uuid(), nullable=False),
        sa.Column("market_b_id", sa.Uuid(), nullable=True),
        sa.Column("yes_price_a", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("yes_price_b", sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column("gap_pct", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("implied_profit_pct", sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column("overpriced_side", sa.String(length=8), nullable=True),
        sa.Column("analysis", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("analysis_status", sa.String(length=32), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("outcome_status", sa.String(length=32), nullable=True),
        sa.Column("market_resolved_outcome", sa.String(length=8), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["market_a_id"], ["markets.id"]),
        sa.ForeignKeyConstraint(["market_b_id"], ["markets.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "signal_outcomes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("signal_id", sa.Uuid(), nullable=False),
        sa.Column("gap_at_1h", sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column("gap_at_4h", sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column("gap_at_24h", sa.Numeric(precision=6, scale=4), nullable=True),
        sa.Column("checked_at_1h", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_at_4h", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_at_24h", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("signal_id"),
    )

    op.create_table(
        "news_articles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=1024), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("url"),
    )

    op.create_table(
        "learned_patterns",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("pattern_type", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("cause", sa.String(length=64), nullable=True),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("metric_value", sa.Numeric(precision=6, scale=4), nullable=False),
        sa.Column("metadata", sa.dialects.postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pattern_type", "category", "cause", name="uq_learned_patterns_type_category_cause"),
    )

    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("markets_fetched", sa.Integer(), nullable=True),
        sa.Column("signals_found", sa.Integer(), nullable=True),
        sa.Column("articles_fetched", sa.Integer(), nullable=True),
        sa.Column("outcomes_tracked", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(length=2048), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_price_snapshots_market_id_captured_at",
        "price_snapshots",
        ["market_id", "captured_at"],
        postgresql_ops={"captured_at": "DESC"},
    )
    op.create_index(
        "ix_signals_type_detected_at",
        "signals",
        ["type", "detected_at"],
        postgresql_ops={"detected_at": "DESC"},
    )
    op.create_index(
        "ix_news_articles_published_at",
        "news_articles",
        ["published_at"],
        postgresql_ops={"published_at": "DESC"},
    )

    op.execute(
        """
        CREATE INDEX markets_embedding_hnsw_idx
        ON markets USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        """
    )
    op.execute(
        """
        CREATE INDEX news_articles_embedding_hnsw_idx
        ON news_articles USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS news_articles_embedding_hnsw_idx")
    op.execute("DROP INDEX IF EXISTS markets_embedding_hnsw_idx")
    op.drop_index("ix_news_articles_published_at", table_name="news_articles")
    op.drop_index("ix_signals_type_detected_at", table_name="signals")
    op.drop_index("ix_price_snapshots_market_id_captured_at", table_name="price_snapshots")
    op.drop_table("ingestion_runs")
    op.drop_table("learned_patterns")
    op.drop_table("news_articles")
    op.drop_table("signal_outcomes")
    op.drop_table("signals")
    op.drop_table("price_snapshots")
    op.drop_table("markets")
