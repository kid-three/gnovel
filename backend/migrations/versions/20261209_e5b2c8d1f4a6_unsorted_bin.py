"""chapters.is_unsorted: a hidden per-project chapter holding scenes not placed yet

Revision ID: e5b2c8d1f4a6
Revises: d9a4b6c3e1f7
Create Date: 2026-12-09 14:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b2c8d1f4a6"
down_revision: str | None = "d9a4b6c3e1f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chapters",
        sa.Column("is_unsorted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_index(
        "uq_chapters_one_unsorted_per_project",
        "chapters",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("is_unsorted"),
    )


def downgrade() -> None:
    # The Unsorted bin becomes an ordinary chapter (titled "Unsorted").
    op.drop_index("uq_chapters_one_unsorted_per_project", table_name="chapters")
    op.drop_column("chapters", "is_unsorted")
