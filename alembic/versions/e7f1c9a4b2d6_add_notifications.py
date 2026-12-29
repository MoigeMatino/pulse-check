"""Add notifications: every alert, recovery and reminder, sent or not

Revision ID: e7f1c9a4b2d6
Revises: d5e8b3c1a7f2
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e7f1c9a4b2d6"
down_revision: Union[str, None] = "d5e8b3c1a7f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "notification",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user.id"), nullable=False),
        sa.Column(
            "website_id",
            sa.Uuid(),
            sa.ForeignKey("website.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "incident_id",
            sa.Integer(),
            sa.ForeignKey("incident.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        # Unique: the same message can never be queued twice.
        sa.Column("dedupe_key", sa.String(length=255), nullable=False, unique=True),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("body", sa.String(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="pending"
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    for column in ("user_id", "website_id", "incident_id"):
        op.create_index(f"ix_notification_{column}", "notification", [column])


def downgrade() -> None:
    for column in ("user_id", "website_id", "incident_id"):
        op.drop_index(f"ix_notification_{column}", table_name="notification")
    op.drop_table("notification")
