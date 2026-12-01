"""image generation: status, kind, edit source, cost on image versions

Revision ID: c7e1f3a2d5b8
Revises: b4d2e6f1a9c3
Create Date: 2026-12-01 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e1f3a2d5b8"
down_revision: str | None = "b4d2e6f1a9c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "image_versions"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("status", sa.String(20), server_default="ready", nullable=False))
    op.add_column(TABLE, sa.Column("error", sa.Text(), server_default="", nullable=False))
    op.add_column(TABLE, sa.Column("kind", sa.String(20), server_default="new", nullable=False))
    op.add_column(TABLE, sa.Column("instruction", sa.Text(), server_default="", nullable=False))
    op.add_column(TABLE, sa.Column("source_version_id", sa.Integer(), nullable=True))
    op.add_column(
        TABLE, sa.Column("aspect_ratio", sa.String(10), server_default="4:3", nullable=False)
    )
    op.add_column(TABLE, sa.Column("model", sa.String(100), server_default="", nullable=False))
    op.add_column(TABLE, sa.Column("seed", sa.Integer(), nullable=True))
    op.add_column(
        TABLE, sa.Column("cost_usd", sa.Numeric(12, 6), server_default="0", nullable=False)
    )
    op.create_foreign_key(
        op.f("fk_image_versions_source_version_id_image_versions"),
        TABLE,
        TABLE,
        ["source_version_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_image_versions_source_version_id_image_versions"), TABLE, type_="foreignkey"
    )
    for column in (
        "cost_usd",
        "seed",
        "model",
        "aspect_ratio",
        "source_version_id",
        "instruction",
        "kind",
        "error",
        "status",
    ):
        op.drop_column(TABLE, column)
