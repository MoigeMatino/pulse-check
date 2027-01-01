# 13. Presenting it: logo, live app, real numbers

M5. Issues #151 (logo), #152 (live app), #153 (running it live), #154 (benchmark with Claude),
#155 (README for skimmers). This entry grows as each one lands.

## In plain words

PulseCheck works; this milestone is about showing it well and proving it under real use. It gets
a logo, goes live on the internet, monitors real sites for a few weeks, and publishes what
happened: how often it was right, how fast it warned, how well the AI explanations did. The README
then leads with those numbers, a short video and one diagram.

## The plan

1. Logo (#151): three pulse-line marks drawn on the design canvas; the owner picks one.
2. Live app on Render (#152): a blueprint, secrets kept in Render, a runbook.
3. Run it live (#153): real sites for two weeks, a public status page, measured false alarms and
   alert speed.
4. Benchmark with Claude (#154): the 18 cases, next to the free baseline.
5. README for skimmers (#155) and the portfolio site card.

## Logo (#151)

- **What:** mark A, "Heartbeat": a flat line, one beat, a flat line, in the dashboard's teal.
  Chosen over a beat ending in a tick (B) and a beat with a live dot (C).
- **Where:** `web/brand/` holds the mark on a dark tile (favicon), the bare line, and a darker
  line for light backgrounds. The top bar draws the line inline in the text colour, so it follows
  the theme. `docs/images/social.png` (1280 × 640) is the repository's social preview.
- **Why A:** it reads at 16 px, where the tick in B blurred into the beat, and everybody knows what
  a heartbeat trace means without being told.

## Demo video (#155, first part)

- **What:** a 47-second walk through the recorded demo, with a visible pointer: the answer line,
  speed and downtime in words, the Weeks view, the site cards, one site, the incidents timeline
  and the alert settings. `make video` re-records it into `docs/demo/` as an MP4 (1.2 MB), a GIF
  for the README (3.3 MB) and a poster image for the portfolio site.
- **How:** `scripts/record-video.mjs` is Second look's recorder, adapted. Headless Chrome saves
  screencast frames over the DevTools protocol, each frame lasts until the next one, and ffmpeg
  joins them. No npm packages: Node 20 needs `--experimental-websocket`, which is built in from 22.
- **Not in it yet:** an AI explanation. The demo data has none until the benchmark runs with the
  key (#154); the video is re-recorded then, with the same command.

## A free live deployment (#152)

- **Why:** a background worker costs money, and there's no budget for one yet. A monitor still
  has to check around the clock.
- **What:** `POST /api/v1/internal/run?job=checks|ssl`, protected by `CRON_TOKEN` (compared in
  constant time; the route answers 404 when no token is configured). It starts the same tasks
  Celery beat starts, after the answer is sent. `CELERY_EAGER=true` runs them in the web
  process. A GitHub Actions schedule calls it every 5 minutes and daily. `render.yaml` describes
  the free web service; `DATABASE_URL` takes Neon's connection string. Runbook:
  [docs/deploy.md](../deploy.md). Decision 023.
- **Checked:** the Docker image with Postgres 17, only `DATABASE_URL`, `CELERY_EAGER` and
  `CRON_TOKEN` set: migrations ran, a missing or wrong token got 401, and a run checked
  example.com (up, 692 ms) and its certificate (valid, 53 days left), with no worker or Redis.
- **First deploy failed (#161):** Render passed the quoted `sh -c "..."` start command to `sh` as
  one word, so it looked for a program called "alembic upgrade head && uvicorn ..." (exit 127).
  The local test had run the same text through a shell, which removed the quotes. Now
  `render.yaml` calls `sh scripts/start.sh`, and the test runs the container exactly as Render
  does: the command as plain arguments, no shell in between. Lesson: test the way the platform
  runs it, not a convenient version of it.
- **QA found (#165):** certificates were checked only in the daily run, so a site added in the
  afternoon showed no certificate until 03:07 the next morning. Now adding a site, resuming it,
  changing its address or switching certificate checks back on checks the certificate at once,
  after the answer is sent. True on every host, not only the free one.
- **The timer (#168):** the first night, GitHub ran the 5-minute schedule 3 times in about 10
  hours, so the free service slept, and one run failed on 502s while it woke (72 s). cron-job.org
  is now the main timer (decision 024); GitHub's schedule is the backup and retries for about 3
  minutes. Lesson: "runs late when busy" in a platform's docs can mean "barely runs"; measure the
  first night before trusting it.
- **Learned:** the whole deployment model changed through one setting and one route, because the
  tasks never assumed how they would be started.

## Questions you could be asked

- **Why did you move the timer off GitHub Actions?** Its 5-minute schedule ran 3 times in about
  10 hours on the first night, so the free service slept and checks were hours apart. GitHub only
  promises best effort. cron-job.org runs on time, for free, and GitHub stays as the backup and
  for the daily certificate run.
- **How did you notice?** By reading the schedule's run history the morning after launch, and a
  502 on the live page. Lesson: check a platform's real behaviour before trusting its promise.

- **Why plain SVG and no icon library?** One path, a few hundred bytes, no dependency, and it
  takes the text colour through `currentColor`.
- **How did you choose?** Three options shown at the sizes that decide a logo, 16 and 32 px, in a
  browser tab, on dark and on light; the owner picked.
