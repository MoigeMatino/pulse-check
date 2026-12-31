"""Add incident explanations: what the AI explainer said, and what it saw

Revision ID: a9c4e2f7b1d3
Revises: f3a6d2c8e1b4
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a9c4e2f7b1d3"
down_revision: Union[str, None] = "f3a6d2c8e1b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "incident_explanation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "incident_id",
            sa.Integer(),
            sa.ForeignKey("incident.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_incident_explanation_incident_id", "incident_explanation", ["incident_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_incident_explanation_incident_id", "incident_explanation")
    op.drop_table("incident_explanation")
