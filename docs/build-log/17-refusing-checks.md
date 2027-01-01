# 17: Sites that refuse checks

Date: 2027-01-01. Issue #176 (and #177 before it).

## In plain words

Some websites turn PulseCheck away: they answer, but with "you're not allowed". Reddit does this to
requests from cloud servers, which is where PulseCheck runs. PulseCheck used to call that "down"
and send an alert, for a site that was fine. Now it says "refusing checks": it doesn't pretend to
know whether the site is up, raises no alarm, and explains on the site's page what's happening.

## Plan

1. Find out why (build log 15's live testing, and #177): Reddit refuses cloud addresses whatever
   the client says; Wikipedia refused unnamed clients, fixed by naming the checks (decision 027).
2. Decide what a refusal counts as: neither up nor down (decision 028).
3. Backend, then the dashboard's words, agreed with the owner before building them.

## What was done, why and how

- **Recording:** 401, 403 and 429 are saved with `refused` true and `is_up` false, with the reason
  in words. Keeping `is_up` false means every existing reader stays safe by default; each one that
  should skip refusals (uptime, the dots, failed checks, incidents) now says so.
- **Incidents:** a refusal skips incident handling entirely. An outage that starts refusing stays
  open; a 403 is not a recovery.
- **The dashboard:** a `refusing` status ("Refusing checks · 12 h", amber), "since" the first
  refusal after the site last really answered. It's not counted as up ("1 of 4 sites up · 1
  refusing"), and it sits under a new **For your information** list rather than **Needs you**,
  because there's nothing to fix. The overview says "Docs is refusing PulseCheck's checks: it may
  be up, but it won't say." The site's page explains what refusing means and what its owner can
  allow.
- **Honest small print:** the card's "All of the last 48 checks passed" would have counted the
  checks from before the refusals, so for a refusing site it now says "before it started
  refusing".
- **Tests:** 13 backend, 5 web. Two rules were broken on purpose (a refusal opening an incident;
  refusals counting in uptime) and the tests caught both. The migration ran up, down and up on
  Postgres 17; every existing check stays a real up or down.

## What was learned

- The owner's wording choices (not counted as up; a separate "For your information" list) made
  the design clearer than my first proposal, which only kept refusals out of "Needs you".
- Screenshots caught the new note wrapping into a tall, thin column, and a sentence that was true
  of the data but misleading for this state.

## Questions you could be asked

**Why not count a refusal as up? The site is probably fine.**
"Probably" is a guess. A monitor's numbers are only useful if they're what it saw. It saw a
refusal, so that's what it shows, and it keeps it out of the uptime it can't vouch for.

**Why only 401, 403 and 429?**
They mean "I won't serve you" or "slow down", from a server that is working. 404 and 410 mean the
address is wrong, and 5xx means the server is failing: those are real problems and stay down.

**Couldn't a real outage hide behind a 403?**
Yes, a broken login wall would. That's the cost, written down in decision 028; the amber status
and the note on the site's page keep it in view rather than hiding it.
