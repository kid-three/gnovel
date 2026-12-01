"""model choices

Revision ID: a3c5d1e8b2f4
Revises: e7cae249c453
Create Date: 2026-12-01 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3c5d1e8b2f4"
down_revision: str | None = "e7cae249c453"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_choices",
        sa.Column("mode", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("mode", name=op.f("pk_model_choices")),
    )


def downgrade() -> None:
    op.drop_table("model_choices")
