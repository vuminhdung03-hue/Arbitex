"""learned_patterns unique constraint treats NULLs as equal for upserts."""

from typing import Sequence, Union

from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_learned_patterns_type_category_cause",
        "learned_patterns",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_learned_patterns_type_category_cause",
        "learned_patterns",
        ["pattern_type", "category", "cause"],
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_learned_patterns_type_category_cause",
        "learned_patterns",
        type_="unique",
    )
    op.create_unique_constraint(
        "uq_learned_patterns_type_category_cause",
        "learned_patterns",
        ["pattern_type", "category", "cause"],
    )
