"""refused checks

Revision ID: d4f1b6e2a8c3
Revises: c3e8a1d5f9b2
Create Date: 2027-01-01 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d4f1b6e2a8c3"
down_revision: Union[str, None] = "c3e8a1d5f9b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing checks were all verdicts (up or down): false is right for them.
    op.add_column(
        "uptimelog",
        sa.Column("refused", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("uptimelog", "refused")
