# 15: Forgot password, and a calmer sign-in card

Date: 2027-01-01. Issue #178 (and #174 before it).

## In plain words

The owner forgot her password and found there was no way back in. Now the sign-in page has
"Forgot password?": you give your email, get a link, and choose a new password. It's built so the
form can't be used to find out who has an account, and so the link can't be stolen or reused. The
sign-in card itself was also tidied: centred on the screen, with even spacing.

## Plan

1. A stopgap the same day: an owner-only command to set a password from the database (#174).
2. Email that works on the live app: Brevo's free SMTP (decision 026 says why not Resend).
3. The reset flow: routes, a table of hashed links, tests for every rule.
4. The web: one card with four uses (sign in, create, ask for a link, choose a password).

## What was done, why and how

- **Same answer for everyone.** `POST /auth/password-reset` answers 202 with the same words for
  any email. The lookup, the hourly limit and the email run in a background task after the answer,
  so the response time doesn't tell either.
- **The link.** 32 random bytes, stored as a SHA-256, single use, 30 minutes. It sits after `#`,
  which browsers never send to servers, so it stays out of access logs; the page reads it, removes
  it from the address bar and history, and keeps it in memory.
- **The address in the link comes from settings** (`APP_URL`, or Render's `RENDER_EXTERNAL_URL`).
  Taking it from the request's Host header is a classic hole: a forged request makes PulseCheck
  email the real owner a link to the attacker's server. A test forges the header to prove it.
- **Limits in the database**, 3 emails an hour per account: the Redis limiter is off on the free
  host, and the inbox is what needs protecting.
- **Using a link** applies the sign-up password rule, ends every session and cancels the account's
  other links.
- **Emails match whatever their capitals**, at sign-up, sign-in and reset.
- **The card.** It was pinned near the top, with a wide gap under the title, an empty error line
  adding space above the button, and a left-aligned link under a full-width button. Now it's
  centred, the spacing is even, "Forgot password?" sits on the password label's row, and the
  switching link is centred under the button. Screenshots at desktop and phone width checked each
  of the six states.
- **Tests:** 19 for the backend, one for reading the link in the page. Two rules (single use, the
  hourly limit) were broken on purpose to check the tests catch them; they did. The migration ran
  up, down and up on Postgres 17.

## What was learned

- **Going live found two things no test could.** Render's free tier blocks the usual email ports
  (25, 465, 587), so the first sends timed out and Brevo's logs stayed empty; port 2525 works.
  Then Brevo refused the sender as `451 Invalid from`: the address had no angle brackets. The
  logging added in #181 turned both into one readable line each, and the sender's format is now
  checked at startup. Reading the logs also showed every SQL statement printed with its values
  (emails, password hashes); that's off now (#181).

- **Run it the way the person will.** The #174 command passed its tests but failed in the owner's
  terminal, twice: once because the tests always set the database address beforehand, once
  because a placeholder leaked into the rest of the test run. Both were found only by running the
  whole suite and a clean-environment run.
- **Headless Chrome draws narrow windows wider than asked.** The phone screenshot looked broken in
  both the old and new design; rendering the page inside a 390-pixel frame showed the real layout.
- A passing test suite on the first run deserves suspicion: breaking the code on purpose is the
  cheapest proof that the tests can fail.

## Questions you could be asked

**Why does "Forgot password?" say the same thing for every email?**
Otherwise anyone could type addresses and learn which have accounts (user enumeration). The timing
is equalised too: all the work happens after the answer.

**Why not build the link from the request?**
The Host header is chosen by the caller. A forged one would make the server email a real user a
link pointing at the attacker, who then receives the token when the user clicks (host header
injection). The address comes from configuration only.

**Why put the token after `#`?**
Browsers don't send the fragment to servers, so the token never appears in access logs or in the
Referer header of other requests.

**Why SHA-256 and not bcrypt for the token?**
The token is 256 random bits, so it can't be guessed; slow hashes protect guessable passwords. A
fast hash can be looked up by index.

**What's still weak?**
A person can try many addresses from one place; per-address limits need Redis, which is off on the
free host. And mail from a Gmail address via Brevo can land in spam until there's a domain.
