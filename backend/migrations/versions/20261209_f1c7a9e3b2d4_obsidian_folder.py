"""projects.obsidian_folder and obsidian_synced_at: export the story to an Obsidian vault

Revision ID: f1c7a9e3b2d4
Revises: e5b2c8d1f4a6
Create Date: 2026-12-09 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f1c7a9e3b2d4"
down_revision: str | None = "e5b2c8d1f4a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("obsidian_folder", sa.String(length=120), nullable=True))
    op.add_column(
        "projects", sa.Column("obsidian_synced_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("projects", "obsidian_synced_at")
    op.drop_column("projects", "obsidian_folder")
