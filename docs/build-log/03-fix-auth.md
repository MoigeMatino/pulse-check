# 03. Fix login (issue #123)

## In plain words

When you log in, PulseCheck gives you a short pass (30 minutes) and a long one (7 days) to get new
short passes without typing your password again. The long pass only worked for one person: the code
compared yours with the first one it found in the database, whoever it belonged to. Logging out had
the same flaw. Two smaller problems are also fixed. Your own profile page wasn't reachable. And
every API key, the kind scripts use, caused a server error, because of how its expiry date was
compared.

## Plan

Write a failing test for each bug from review (build log 00, bugs 7, 8 and 13), then fix it.

## What was done

- **Refresh and logout** look the token up by its SHA-256 hash (decision 007). Before, they took
  the first unexpired token of any user and checked it with bcrypt.
- **`/user/me`** (read and update your profile) is registered. The routes existed but were never
  added to the app.
- **API key expiry** is compared in UTC. The database returns the expiry without a timezone, and
  Python refuses to compare it with the current time in UTC, so every key with an expiry (all
  generated keys) got a 500 on the one-off SSL check.
- **The API docs' "Authorize" button** pointed at `/auth/login`. It now points at
  `/api/v1/auth/login`, the real route.

## Results

`make check`: **65 passed** (was 57). Against the old code, four of the new tests fail for their
bug: refresh for a second user (401), the profile (404), and the two API key tests (TypeError). The
docs login URL test also fails there.

## What was learned

- One bug can hide another. The logout test passed on the old code by accident: logout revoked
  nothing, but refresh was broken for the second user anyway, so the "revoked" token was refused.
  It only means something now that refresh works.
- A test I wrote expected the password rule to be missing on profile updates. It wasn't. The test
  stays, as a guard, and the wrong claim was dropped.
- bcrypt vs SHA-256 is a question of what's being protected. A password a person chose needs to be
  slow to guess. A random token needs to be easy to look up.

## Questions you could be asked

- **Isn't SHA-256 too fast for storing secrets?** For passwords, yes. A 32-byte random token has
  2^256 possibilities, so speed doesn't help an attacker, and a deterministic hash lets the database
  find it by index.
- **Why store a hash at all, if the token is random?** If the database leaks, the hashes can't be
  used to log in.
- **What happened to people already logged in?** Their old refresh tokens no longer match, so they
  log in once more. That's acceptable for a 7-day token and simpler than a migration.
