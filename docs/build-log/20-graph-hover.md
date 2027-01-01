# 20: Hover for the numbers

Date: 2027-01-01. Issue #195.

## In plain words

The graphs show shapes, but not the numbers behind them. Now, pointing at a graph (or tapping it
on a phone, or using the arrow keys) shows a small box with that moment's values: how fast each
site answered against its usual, or, on a site's own page, its average and slowest answers and
any failed checks.

## Plan

1. The words in `lib.js`, so they're tested: which time slice the pointer is over, its time range,
   and the box's lines.
2. One hover helper in `ui.js` for both graphs: mouse, touch and keyboard, read out to screen
   readers.
3. Check it in a real browser, on desktop and phone.

## What was done, why and how

- **The server marks each point `unusual`**, so the box highlights exactly the slices the server
  judged slow, instead of the page repeating the rule.
- **`setHover`** adds a line and a box to a graph once; every redraw gives it the latest data, so
  the minute's refresh keeps an open box current. Pointer events cover mouse and touch; a mouse
  leaving hides the box, a finger lifting keeps it until a tap elsewhere. `touch-action: pan-y`
  lets a finger slide along the graph while the page still scrolls up and down. Arrow keys, Home
  and End move along it; Escape closes it. An `aria-live` region reads the values.
- **Calm rows stay calm:** "276 ms · usually 280 ms"; only slow slices get "3× usual (115 ms)".
- **Checked in headless Chrome** over the DevTools protocol (Node's built-in WebSocket): mouse on
  both halves of the graph, the mouse leaving, three arrow keys, Escape, and the site graph, on
  desktop and phone.

## What was learned

- The browser check found a bug from before: the paused site's name was a stretched link (the
  pattern that makes a whole card clickable) inside a line that isn't positioned, so the stretch
  covered the whole page, graph included. Whenever a site was paused, clicking almost anywhere
  opened it. Inline links are no longer stretched.
- A failed automated check isn't always a failed feature: the first desktop run moved the mouse
  before the demo had drawn. The script now waits for the graph.
- "1× usual" and "0.9× usual" were noise; a number only earns a ratio when it's unusual.

## Questions you could be asked

**Why not a charting library with tooltips built in?**
No new dependencies, and the graphs are small SVGs already; the hover is about 60 lines, tested
where it matters (the words) and checked in a real browser.

**How does it work without a mouse?**
The graph can take focus: arrow keys move through the time slices, and a screen reader hears each
slice's values through a live region.
