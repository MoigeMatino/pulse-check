"""Personal access tokens: store a hash of each key, never the key

Revision ID: b7d2e9f4a1c6
Revises: a9c4e2f7b1d3
Create Date: 2027-01-01

Existing keys keep working: each is hashed here (SHA-256, as the app does),
and its plain text is then wiped. The old `key` column stays, empty and
nullable, so that older code can still start after a rollback (decision 010:
migrations only add); those old keys just stop matching until a new version
runs again.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b7d2e9f4a1c6"
down_revision: Union[str, None] = "a9c4e2f7b1d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("api_key", sa.Column("key_hash", sa.String(), nullable=True))
    op.add_column("api_key", sa.Column("prefix", sa.String(16), nullable=True))
    op.add_column("api_key", sa.Column("name", sa.String(100), nullable=True))
    op.add_column("api_key", sa.Column("scope", sa.String(10), nullable=True))
    op.add_column(
        "api_key", sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True)
    )
    # First, so the key can be wiped below.
    op.alter_column("api_key", "key", existing_type=sa.String(), nullable=True)
    # Keys made before tokens had names and scopes were used only for the
    # one-off certificate check, which reads: they become read tokens.
    op.execute(
        """
        UPDATE api_key
        SET key_hash = encode(sha256(convert_to(key, 'UTF8')), 'hex'),
            prefix = left(key, 8),
            name = 'API key',
            scope = 'read',
            key = NULL
        WHERE key IS NOT NULL
        """
    )
    # Rows with no key left (wiped by an earlier run of this migration, then a
    # downgrade) can never match again: keep them, revoked, with a hash no
    # token can have.
    op.execute(
        """
        UPDATE api_key
        SET key_hash = 'revoked:' || id::text, prefix = 'revoked',
            name = 'API key', scope = 'read', is_active = false
        WHERE key_hash IS NULL
        """
    )
    for column in ("key_hash", "prefix", "name", "scope"):
        op.alter_column("api_key", column, nullable=False)
    op.create_unique_constraint("uq_api_key_key_hash", "api_key", ["key_hash"])


def downgrade() -> None:
    # The keys' plain text is gone for good: after a downgrade, make new keys.
    op.drop_constraint("uq_api_key_key_hash", "api_key", type_="unique")
    for column in ("last_used_at", "scope", "name", "prefix", "key_hash"):
        op.drop_column("api_key", column)
