# 23. Ribbons on the overview (#208)

## In plain words

The graph at the top of the dashboard used to draw every site as a line against "usual". On the
live site it showed a single dotted line, because sites need two days of history before they
have a usual, and even later a good day was a flat bundle of grey. Now each site is a coloured
ribbon, stacked with no gaps like cron-job.org's execution history. A ribbon's thickness is how
long that site took compared with its own usual: steady when it's normal, swelling when it's
slow. It shows something from the very first check.

## The plan

1. Two mock-ups from the demo data: ribbons (A) and half-hour strips (B). The owner chose A,
   and asked for it to look exactly like cron-job.org's graph, ribbons touching.
2. The stacking in `lib.js`, tested; the drawing in `ui.js`; screenshots; hover checked in a
   real browser.

## What was done

- `ribbonThickness(site)`: each slice's median time over its usual (or the site's own median
  while learning), between 0.2 and 4 (`RIBBON_MAX`); no checks is 0; all checks failed is a thin
  0.35, drawn coral.
- `ribbonStack(sites)`: paused sites left out, calmest first (by peak ratio), each ribbon's
  lower edge the one below's upper edge; which slices were slow or failed.
- `drawRibbons` in `ui.js`: each ribbon a closed shape between two smooth edges, in the site's
  colour at 42% with a bright top edge; amber and coral laid over just the slow or failed
  stretches (clip paths); names at the end of each ribbon; the same hover as before (#195).
- Removed the old line graph's pieces: `ratioTop`, `ratioTicks`, their styles and tests.

## Why this way

- **Thickness is a ratio, not milliseconds.** Stacking milliseconds would add a 90 ms site to a
  1,500 ms one: a total that describes nothing, dominated by the slowest site. A ratio to each
  site's own usual makes every ribbon the same size when all is well.
- **Calmest at the bottom.** In a stack, a ribbon that swells lifts everything above it. Putting
  the slow ones on top means a slowdown moves only its own ribbon.
- **Learning sites still show.** Against their own median until they have a usual.
- **Scaling matters.** The mock-up's first draft scaled each row to its own range, which made
  ordinary wobble look alarming; the ratio keeps calm sites calm.

## How it was checked

- Web tests: thickness (ratio, caps, no checks, failed, learning), stacking (no gaps, order,
  paused left out, height, slow and failed flags).
- Screenshots on desktop and phone from the demo data.
- Hover in headless Chrome over both ends of the graph and with the keys, and that nothing
  covers it.

## What I learned

- A stacked graph is only honest when each layer's thickness means something on its own.
- Order is part of the design: it decides what moves when one thing changes.
- Show people the look they asked for, then tell them the one thing it costs.

## Questions you could be asked

- **Isn't a stacked chart misleading here?** It would be with milliseconds. Each ribbon's
  thickness is its own ratio to usual, and the total height is never labelled or read.
- **Why cap at 4×?** So one site's outage-like slowness doesn't flatten the others into slivers.
  The hover and the sentence under the graph give the real figure.
- **What does a new site look like?** A ribbon from its first check, as thick as its time against
  its own median so far; no amber until it has a usual.
