"""certificate details

Revision ID: e5a2c7d9b1f4
Revises: d4f1b6e2a8c3
Create Date: 2027-01-01 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e5a2c7d9b1f4"
down_revision: Union[str, None] = "d4f1b6e2a8c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ["valid_from", "issuer_org", "key", "names", "tls_version"]


def upgrade() -> None:
    # All nullable: older checks didn't keep these, and the page says so.
    op.add_column(
        "ssllog", sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("ssllog", sa.Column("issuer_org", sa.String(), nullable=True))
    op.add_column("ssllog", sa.Column("key", sa.String(), nullable=True))
    op.add_column("ssllog", sa.Column("names", sa.String(), nullable=True))
    op.add_column("ssllog", sa.Column("tls_version", sa.String(), nullable=True))


def downgrade() -> None:
    for column in reversed(COLUMNS):
        op.drop_column("ssllog", column)
