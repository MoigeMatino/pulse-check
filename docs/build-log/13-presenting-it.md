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

## Questions you could be asked

- **Why plain SVG and no icon library?** One path, a few hundred bytes, no dependency, and it
  takes the text colour through `currentColor`.
- **How did you choose?** Three options shown at the sizes that decide a logo, 16 and 32 px, in a
  browser tab, on dark and on light; the owner picked.
