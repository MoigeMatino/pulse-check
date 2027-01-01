# 14: Personal access tokens, for the MCP server

Date: 2027-01-01. Issue #170.

## In plain words

PulseCheck is getting an MCP server, so that an AI assistant such as Claude can answer "is anything
down?" from your real data. The assistant needs a key to sign in as you. This milestone makes
those keys safe: the database keeps only a fingerprint of each, a key can be limited to reading,
it expires, and you can switch it off. The old keys, which were stored as plain text, are
converted.

## Plan

The first of three milestones for project 4 (the MCP server, in its own repo `pulsecheck-mcp`):
tokens here; then the server with read tools; then write tools and hosting.

## What was done, why and how

- **Tokens** (`app/auth.py`): `pc_` and 32 random bytes. Stored as SHA-256 plus the first 8
  characters. `get_current_user` accepts a token as `Authorization: Bearer`; a `read` token gets
  403 on anything but GET. Each use records `last_used_at`.
- **Routes** (`/auth/api-keys`): POST takes a name, scope (`read` by default) and expiry (90 days
  by default, or none) and returns the token once (201); GET lists tokens without the secret;
  DELETE revokes one. Making and revoking need a signed-in session, not a token.
- **Migration** `b7d2e9f4a1c6`: adds the columns, hashes existing keys in SQL (`sha256()`), wipes
  their plain text, and marks any key with nothing left to hash as revoked. The `key` column
  stays, empty, for rollbacks (decision 010).
- **Tests:** 13 new (`tests/test_access_tokens.py`); the tests that made keys now store hashes.
- Decision 025; README usage; explainer ("Logging in"); senior story 15.

## What was learned

- **The real database finds what SQLite can't.** The tests build tables with SQLite, which never
  runs the migration. Running it on Postgres 17 with an old key in the table failed: it emptied
  `key` before making the column nullable. Then upgrade → downgrade → upgrade failed too, on rows
  with no key left. Both fixed; both would have broken a deploy.
- The original code had a note, "maybe think of hashing this api key in future". The MCP server
  made the future arrive: a feature that hands keys to an AI is the moment to fix how keys are
  kept.

## Questions you could be asked

**Why can't a token make tokens?**
If one leaks, the damage should stop at that token: it can't mint a replacement for itself
before you revoke it, or revoke yours.

**Why is read the default scope?**
The first user is an AI assistant. Looking is useful and safe; changing things should be a choice
you make on purpose.

**How do you roll back safely?**
The old column is still there, empty, so the previous version starts. Old keys then fail to sign
in, which is the safe way to fail; new tokens work again when the new version returns.
