# 04. Keep users apart and refuse internal addresses (issue #124)

## In plain words

PulseCheck has many users in one database, so it must never mix them up. One place did: when you
added a website, PulseCheck checked whether *anyone* had it already. So you couldn't watch a site
someone else watched, and the error told you that they did. Now each user's list is their own,
and a test tries every route as the wrong user to prove it. The second fix protects PulseCheck
itself. It connects to whatever address it is given, so a user could have pointed it at our own
private network. Now it refuses any address that isn't on the public internet.

## Plan

The strategy, agreed before starting: multitenancy in the pool model (decision 008), in layers:
1. One way in: every website lookup takes the user.
2. The database enforces it: unique `(user_id, url)`, with URLs in one spelling.
3. Not yours looks like not there: 404 everywhere.
4. An isolation test suite, which fails if a new route isn't covered.
5. Workers check across tenants on purpose, but write only to the website they were given.
6. API keys belong to a user.

## What was done

- **`get_website_by_url` takes the user.** The duplicate check when adding or changing a site now
  asks "do *you* already have it?". Changing a URL to one you already have is refused with a clear
  message, instead of a 500 from the database.
- **URLs have one spelling** (`normalize_url`):
  - lowercase scheme and host;
  - no default port, trailing slash or fragment;
  - no user name or password (never stored).

  `https://Example.com:443/` and `https://example.com` are the same site.
- **The database enforces it:** a unique constraint on `(user_id, url)`, added by a migration that
  first rewrites the URLs already stored. If a user has the same site twice, it stops and lists
  them (decision 010).
- **`APIKey.owner` is a real link to the user** (it was free text). The migration clears values that
  aren't a user's id.
- **The isolation suite** (`tests/test_isolation.py`): Bob tries all six website routes with Alice's
  website id, and must get the same 404 as for an id that doesn't exist. Nothing of Alice's may be
  renamed, deleted, or checked. A second test lists every route with `{website_id}` in its path and
  fails if one is missing from the suite.
- **Private addresses are refused** (decision 009):
  - The guard is `app/utils/network.py`.
  - It runs when a site is added or changed (422 with the reason), on the one-off SSL endpoint, and
    before every check and every redirect a check follows.
  - The SSL check connects to the vetted address. A name that doesn't resolve yet can still be
    added.
- **Tests never resolve real names:** a fake DNS in `conftest.py` answers with a public address
  unless a test points a name somewhere else.

## Results

`make check`: **109 passed** (was 65).

Against the old code:
- The duplicate, constraint and API key tests fail.
- "Two users can watch the same URL" fails with "Website with URL https://shop.example/ already
  exists": the leak itself.
- The six route tests pass. Those routes were already scoped, so the tests stand guard rather than
  fix anything.

The migration was run on a throwaway Postgres 16:
- old-style URLs were rewritten, and both users kept `https://shop.example`;
- the valid API key owner was kept, while junk and orphaned owners were cleared;
- a duplicate insert was refused, and the downgrade restored the old column type and dropped the
  constraint;
- with a user's duplicate seeded, it stopped, listed it, and changed nothing.

## What was learned

- A test can pass by accident on spelling alone. "Two users can watch the same URL" first passed on
  the old code, because the fixture stored the URL without a trailing slash and the API added one.
  Making both users go through the API fixed the test.
- httpx runs its event hooks inside `send`, so replacing `send` in a test also skips the guard. The
  tests record requests at the transport instead.
- The first migration test inserted a URL the database's own check constraint rejects. The upgrade
  then ran on an empty table and "passed". Seeding fresh data in a script, and reading what was
  actually there, caught it.

## Questions you could be asked

- **How do you keep tenants apart?** Shared database, an owner id on every row, every lookup scoped
  to the user, a unique constraint per user, and an isolation test suite that tries every route as
  the wrong user and must be extended for every new route.
- **Why not row-level security?** It's the next layer, not the first one. The workers read across
  tenants and the tests use SQLite; at this size it adds more complexity than protection. It's the
  move when teams arrive.
- **Why 404 and not 403?** 403 says "this exists, but it's not yours". 404 says nothing.
- **What is SSRF and how do you stop it?** Server-side request forgery is making a server fetch
  something on your behalf, typically inside its own network. PulseCheck resolves every host, refuses
  non-public addresses, re-checks on every redirect, and connects to the vetted address for SSL. The
  remaining gap (DNS rebinding on HTTP) is written down with why it's acceptable for now.
- **Why check at save time and at check time?** Save time gives a clear error; check time catches a
  DNS record that changed after saving.
