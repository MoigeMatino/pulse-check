"""Add incidents; deleting a website deletes its history

Revision ID: d5e8b3c1a7f2
Revises: c41d7a2e9b10
Create Date: 2026-12-29

Before this, uptimelog and ssllog referred to website with no ON DELETE
rule, so Postgres refused to delete any website that had been checked.
They now cascade, and so does the new incident table.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d5e8b3c1a7f2"
down_revision: Union[str, None] = "c41d7a2e9b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LOGS = ("uptimelog", "ssllog")


def upgrade() -> None:
    op.create_table(
        "incident",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "website_id",
            sa.Uuid(),
            sa.ForeignKey("website.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recovered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("times_down", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("failed_checks", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("last_status_code", sa.Integer(), nullable=True),
    )
    op.create_index("ix_incident_website_id", "incident", ["website_id"])
    op.create_index("ix_incident_resolved_at", "incident", ["resolved_at"])

    for table in LOGS:
        op.drop_constraint(f"{table}_website_id_fkey", table, type_="foreignkey")
        op.create_foreign_key(
            f"{table}_website_id_fkey",
            table,
            "website",
            ["website_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    for table in LOGS:
        op.drop_constraint(f"{table}_website_id_fkey", table, type_="foreignkey")
        op.create_foreign_key(
            f"{table}_website_id_fkey", table, "website", ["website_id"], ["id"]
        )
    op.drop_index("ix_incident_resolved_at", table_name="incident")
    op.drop_index("ix_incident_website_id", table_name="incident")
    op.drop_table("incident")
