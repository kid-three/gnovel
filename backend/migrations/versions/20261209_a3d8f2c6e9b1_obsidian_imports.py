"""obsidian_imports: vault notes imported into the app, to tell imported from changed

Revision ID: a3d8f2c6e9b1
Revises: f1c7a9e3b2d4
Create Date: 2026-12-09 17:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3d8f2c6e9b1"
down_revision: str | None = "f1c7a9e3b2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "obsidian_imports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Integer(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "session_log_id",
            sa.Integer(),
            sa.ForeignKey("session_logs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("project_id", "path"),
    )
    op.create_index("ix_obsidian_imports_project_id", "obsidian_imports", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_obsidian_imports_project_id", table_name="obsidian_imports")
    op.drop_table("obsidian_imports")
