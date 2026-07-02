"""Partial HNSW index on active markets with embeddings."""

from typing import Sequence, Union

from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS markets_embedding_hnsw_idx")
    op.execute(
        """
        CREATE INDEX markets_embedding_hnsw_idx
        ON markets USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        WHERE is_active = true AND embedding IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS markets_embedding_hnsw_idx")
    op.execute(
        """
        CREATE INDEX markets_embedding_hnsw_idx
        ON markets USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
        """
    )
