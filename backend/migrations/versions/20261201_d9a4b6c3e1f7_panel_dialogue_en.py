"""panel dialogue_en: English translation of panel dialogue

Revision ID: d9a4b6c3e1f7
Revises: c7e1f3a2d5b8
Create Date: 2026-12-01 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9a4b6c3e1f7"
down_revision: str | None = "c7e1f3a2d5b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("panels", sa.Column("dialogue_en", sa.Text(), server_default="", nullable=False))


def downgrade() -> None:
    op.drop_column("panels", "dialogue_en")
