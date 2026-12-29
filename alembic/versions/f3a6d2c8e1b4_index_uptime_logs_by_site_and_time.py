"""Index uptime logs by website and time, for the dashboard's ranges

Revision ID: f3a6d2c8e1b4
Revises: e7f1c9a4b2d6
Create Date: 2026-12-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "f3a6d2c8e1b4"
down_revision: Union[str, None] = "e7f1c9a4b2d6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_uptimelog_website_id_timestamp", "uptimelog", ["website_id", "timestamp"]
    )


def downgrade() -> None:
    op.drop_index("ix_uptimelog_website_id_timestamp", table_name="uptimelog")
