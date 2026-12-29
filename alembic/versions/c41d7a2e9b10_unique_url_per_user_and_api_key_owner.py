"""Unique URL per user; API key owner is a user

Revision ID: c41d7a2e9b10
Revises: 9e89addf7ab5
Create Date: 2026-12-29

Stored URLs are rewritten in one spelling (app.utils.generic.normalize_url),
then (user_id, url) becomes unique. If a user already has the same site twice
in different spellings, the migration stops and lists them: it never deletes
anyone's data. Remove or rename the duplicates, then run it again.

api_key.owner was free text holding a user id; it becomes a UUID that refers
to user.id. Values that aren't a user's id are cleared.
"""

from collections import defaultdict
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.utils.generic import normalize_url

revision: str = "c41d7a2e9b10"
down_revision: Union[str, None] = "9e89addf7ab5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # 1. One spelling per URL, refusing to merge a user's duplicates.
    rows = conn.execute(sa.text("SELECT id, user_id, url FROM website")).all()
    seen = defaultdict(list)
    for row in rows:
        seen[(row.user_id, normalize_url(row.url))].append(row.url)
    duplicates = {key: urls for key, urls in seen.items() if len(urls) > 1}
    if duplicates:
        listed = "; ".join(
            f"user {user_id}: {', '.join(urls)}"
            for (user_id, _), urls in duplicates.items()
        )
        raise RuntimeError(
            "Some users have the same website more than once. Remove or rename "
            f"the duplicates, then run this migration again. {listed}"
        )
    for row in rows:
        clean = normalize_url(row.url)
        if clean != row.url:
            conn.execute(
                sa.text("UPDATE website SET url = :url WHERE id = :id"),
                {"url": clean, "id": row.id},
            )
    op.create_unique_constraint("uq_website_user_url", "website", ["user_id", "url"])

    # 2. api_key.owner refers to a user.
    op.execute(
        "UPDATE api_key SET owner = NULL WHERE owner IS NOT NULL AND owner !~* "
        "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'"
    )
    op.alter_column(
        "api_key",
        "owner",
        type_=postgresql.UUID(as_uuid=True),
        postgresql_using="owner::uuid",
        existing_nullable=True,
    )
    op.execute(
        'UPDATE api_key SET owner = NULL WHERE owner NOT IN (SELECT id FROM "user")'
    )
    op.create_foreign_key("fk_api_key_owner_user", "api_key", "user", ["owner"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_api_key_owner_user", "api_key", type_="foreignkey")
    op.alter_column(
        "api_key",
        "owner",
        type_=sa.String(),
        postgresql_using="owner::text",
        existing_nullable=True,
    )
    op.drop_constraint("uq_website_user_url", "website", type_="unique")
    # URLs stay in their normalised spelling: it is still a valid URL.
