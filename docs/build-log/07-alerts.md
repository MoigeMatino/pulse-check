# 07. Alerts by email and Slack (issue #131)

## In plain words

PulseCheck now tells you when something is wrong.
- **When a site has been down for 5 minutes,** you get one email (and a Slack message, if you've
  connected Slack). It says what's wrong, since when, and what the last check saw.
- **When the site is back for good,** you get one "back up" message. It waits until the site has
  stayed up for 30 minutes, so a bouncing site doesn't flood you.
- **Certificates** get a message when they stop being valid, and reminders 30, 7 and 1 day before
  they expire.

You can switch email or Slack off, or change how long to wait. Every message is saved, so the
dashboard will show what was sent and when. The first real run found a bug the tests had missed,
and a safety net that recovered from it.

## Plan

Agreed before starting:
- Alert after a threshold (default 5 minutes); "back up" only when resolved, and only if "down"
  went out.
- Certificate reminders at 30, 7 and 1 days.
- Email over SMTP with Python's own `smtplib`, and Mailpit in Compose to see the emails locally.
- Slack through incoming webhooks, which must be Slack's own address.
- A `Notification` table so nothing is sent twice, and preferences endpoints. SMS later.

## What was done

- **The rules live in one module,** `app/alerts.py` (decision 015). After each check it looks at
  the incident and queues what's due. Each message gets a key that is unique in the database, so it
  can never be queued twice.
- **The words live in another,** `app/notify/messages.py`. They're plain functions, so the wording
  is tested like code. The voice is calm and specific: what happened, since when, the evidence, and
  what happens next. Durations read naturally ("1 hour 5 minutes"). Python's SSL wrapping is
  stripped from errors in messages; the logs keep the exact text.
- **Sending** is a Celery task (`app/tasks/notifier.py`). It sends by email or Slack, retries a
  failing provider with backoff, records why it failed when it can't send, and never sends a sent
  message again.
- **Preferences:** `GET` and `PUT /notification-preferences` switch email or Slack on or off and set
  each one's threshold (0, meaning the first failed check, up to 24 hours; it takes effect at the
  first check after it, and checks run every 5 minutes). A Slack webhook must start with
  `https://hooks.slack.com/`.
- **Incidents show their alerts:** each incident from `/incidents` lists what was sent, on which
  channel, and whether it went out.
- **Mailpit** in Compose catches every email at http://localhost:8025. Production sets `SMTP_*` to
  a real provider.
- **Saved with the check, sent after, swept if missed** (decision 016).

## Results

`make check`: **165 passed** (was 126). The alert tests drive incidents check by check and look at
what was queued:
- a single failure sends nothing;
- an hour's outage sends one alert;
- a flapping site sends one "down" and one "back up";
- "back up" waits for the window;
- thresholds and switched-off channels are respected;
- reminders come once each at 30, 7 and 1 day, and a renewed certificate starts over;
- the messages read correctly;
- sending, retrying and failing work, and only Slack webhooks are accepted.

**End to end**, in a scratch copy of the full stack with a throwaway `.env`:
- I registered, set a 1-minute threshold, and added a site with an expired certificate
  (`expired.badssl.com`) and a host that doesn't exist.
- The certificate alert was saved, then **crashed before reaching the queue**. The alert code read
  each notification's id after its database session had closed. The tests missed it because their
  sessions were set up more forgivingly than production's (decision 017).
- After the fix, the scheduler's sweep found the stuck alert and sent it.
- Two "down" alerts followed once the outages passed the threshold, one each, even though the
  checks kept failing.
- All three emails arrived in Mailpit, and `/incidents` listed each incident with its alert marked
  sent.
- The migration upgraded, downgraded and re-upgraded cleanly on Postgres 17.

## What was learned

- **Twice now, a test setup kinder than production has hidden a bug:** foreign keys in 06,
  sessions here. Make the test environment as strict as the real one, then run the real thing
  anyway.
- **CI caught one more:** a new test queued a real task. It passed on my machine, where a Redis
  server happened to be running, and failed on CI, where none was. Now any test that queues a task
  without replacing it fails at once, with a message saying so.
- **Between "saved" and "sent" there is always a gap where things die.** Saving first and
  sweeping later makes the database the record of what still needs doing.
- **Testing the wording like code keeps the voice honest.** A message that says "6 minutes" when it
  was 5 is a bug.

## Questions you could be asked

- **How do you stop duplicate alerts?** Each message has a key (incident, channel, kind) that the
  database keeps unique. Retries, overlapping checks or a flapping site can't add a second one, and
  the sender skips anything already sent.
- **What if the email provider is down?** The task retries with growing, randomised waits, five
  times. Each attempt and its error are saved. If the server has no email set up at all, it fails at
  once with that reason, because retrying won't help.
- **What if the worker crashes after saving the alert but before queueing it?** The scheduler finds
  alerts still unqueued after 5 minutes and sends them. That's the outbox pattern, and the
  end-to-end run needed it.
- **Why can users only give a `hooks.slack.com` URL?** The server posts to whatever URL is stored.
  Fixing the host means nobody can make it post into a private network or anywhere else.
- **Why wait 5 minutes before alerting?** Most single failures are blips. A user who wants every blip
  sets 0. Anything from 1 to 5 minutes means the second failed check, because checks run every 5
  minutes. (The first version of this PR said "down to 1 minute", which overstated it.)
