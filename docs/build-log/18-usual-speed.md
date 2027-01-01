# 18: Each site against its own usual speed

Date: 2027-01-01. Issue #191.

## In plain words

The big graph on the dashboard used to average every site's speed into one line. That line
described none of them, and if one site got three times slower, it barely moved. Now the graph
compares each site with its own normal: sites behaving as usual are quiet grey lines, and a site
that's much slower than usual turns amber, is named, and the sentence underneath says since when.

## Plan

1. Backend: a site's usual speed per hour of the day, each chart bucket's median, the ratio, and
   a verdict per site (learning, usual, unusual), tested on SQLite and checked on Postgres.
2. Check in with the owner on the look before building the page (she agreed, and to removing the
   "What changed" panel).
3. The page, the demo data, screenshots, docs.

## What was done, why and how

- **`app/usual_speed.py`.** For each site and hour of the day (UTC), the median of its good
  checks over the 7 days before the range, if the hour has at least 20 checks. Each bucket gets
  its own median; its usual is the median of the usuals of the hours it covers. Unusual = 1.5
  times usual and 100 ms more. Each site's summary gives the peak and, if the latest measured
  bucket is still unusual, when the run began.
- **Two databases, one answer.** Postgres works out the medians with `percentile_disc`; SQLite
  (the tests) can't, so Python does, with the same nearest-rank rule. Both were loaded with the
  same ~39,000 generated checks and gave identical results for all three ranges.
- **The page.** `drawUsualChart` draws each site's ratio on a scale from 0 to at least 2×, with
  a dashed "usual" line. `speedStory` writes the sentence: "Docs has taken 3× as long as usual to
  answer since 2:30 PM. Usually about 118 ms at this hour." The week-earlier comparison, its API
  call and the "What changed" panel are gone; so are three helpers nothing used any more.
- **Demo.** The recorder makes Docs three times slower since 11:20, and no longer records the
  comparison dashboards (the file got smaller despite the new fields).
- **Tests.** 16 backend, 4 web (replacing 2 for the removed helpers). Two rules broken on
  purpose (the 100 ms floor; usual by hour of day) and caught.

## What was learned

- "3× its usual speed" means *faster*. The words became "3× as long as usual".
- Medians against medians matter: an average sits above the usual median on an ordinary day,
  so every steady site would have looked slightly slow.
- Bucket size is a lens: the month view can't see a three-hour slowdown. Written down rather
  than hidden (decision 029).

## Questions you could be asked

**Why not just show each site's own graph?**
The cards do. This graph is for the question across them: is anything unusual, and which one?
Comparing each site with itself puts them all on one scale where "normal" is the same line.

**Why hour of day?**
Many sites are slower at their busy hours. Comparing 2 PM with the week's 2 PMs stops a daily
rush from being flagged every day.

**Why the 100 ms floor?**
Ratios exaggerate small numbers: 40 ms to 70 ms is 1.75 times and harmless. An alert-worthy
slowdown has to be big in both senses.

**How do you know the Postgres SQL is right when tests run on SQLite?**
The same generated data went through both, and every point matched. It's the method from build
log 08.

## Follow-up: words on the graph (#200)

The owner couldn't tell what the graph showed: the scale read "4×, 2×, 0", and nothing said what
a line was. Now a sentence above it says "Each line is one site. Level is its usual speed for
that hour; higher is slower.", the scale reads "usual", "2× slower", "4× slower" with a guide
line for each, and a slow site is amber only for its slow stretch (before, the whole line was
amber, which contradicted the legend). Lesson: a new kind of graph needs its reading
instructions on the graph, not in the docs.

She also suggested a stacked ribbon graph, like cron-job.org's. Stacking sites would add their
times into a total that describes no site, so the overview keeps one line per site; the ribbons
suit a single site's check, split into its phases (#203).
