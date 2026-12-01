"""voice: message language and channel, usage per session and characters

Revision ID: b4d2e6f1a9c3
Revises: a3c5d1e8b2f4
Create Date: 2026-12-01 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4d2e6f1a9c3"
down_revision: str | None = "a3c5d1e8b2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "session_messages",
        sa.Column("language", sa.String(length=5), server_default="", nullable=False),
    )
    op.add_column(
        "session_messages",
        sa.Column("channel", sa.String(length=20), server_default="text", nullable=False),
    )
    op.add_column("usage_records", sa.Column("session_log_id", sa.Integer(), nullable=True))
    op.add_column("usage_records", sa.Column("characters", sa.Integer(), nullable=True))
    op.create_index(
        op.f("ix_usage_records_session_log_id"), "usage_records", ["session_log_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_usage_records_session_log_id_session_logs"),
        "usage_records",
        "session_logs",
        ["session_log_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_usage_records_session_log_id_session_logs"), "usage_records", type_="foreignkey"
    )
    op.drop_index(op.f("ix_usage_records_session_log_id"), table_name="usage_records")
    op.drop_column("usage_records", "characters")
    op.drop_column("usage_records", "session_log_id")
    op.drop_column("session_messages", "channel")
    op.drop_column("session_messages", "language")
