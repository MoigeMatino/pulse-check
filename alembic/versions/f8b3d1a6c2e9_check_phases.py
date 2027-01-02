"""check phases: where each check's time went (#203)

Revision ID: f8b3d1a6c2e9
Revises: e5a2c7d9b1f4
Create Date: 2027-01-02 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f8b3d1a6c2e9"
down_revision: Union[str, None] = "e5a2c7d9b1f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("connect_ms", "tls_ms", "wait_ms", "download_ms")


def upgrade() -> None:
    # Older checks didn't measure phases: they stay empty, not zero.
    for name in COLUMNS:
        op.add_column("uptimelog", sa.Column(name, sa.Integer(), nullable=True))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("uptimelog", name)
