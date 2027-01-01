# 21. Shades of up (#198)

## In plain words

When every site was up, every avatar and every little graph was the same mint green: calm, but
flat, and the cards were hard to tell apart at a glance. Now each site that's up has its own shade
of green or cyan, and keeps it. The colours that mean something haven't changed: coral is still
down, amber is still settling or refusing, grey is still waiting or paused. So a healthy page
looks varied but calm, and a problem still stands out.

## The plan

1. A short list of shades, all in the green-to-cyan family, each readable.
2. Give each site one, the same one every time.
3. Use it wherever a site's own colour shows (its avatar and its card's graph), but not for the
   status pill, which keeps meaning "up".

## What was done

- `UP_SHADES` in `web/lib.js`: seven shades, alternating lighter and deeper so neighbours differ.
- `upShades(sites)`: each site's id picks a shade with a small hash (FNV-1a); if another site
  already has that shade, it takes the next free one. Sites are handled in id order, so the
  result doesn't depend on how the page sorts them, and a site that goes down keeps its shade for
  when it's back. With more than seven sites, shades repeat.
- `siteColor(site)` in `web/ui.js`: the shade while up, the status colour otherwise. Avatars (the
  cards, the top pile, Needs you, a site's page) and card graphs use it.

## Why this way

- **Stable, not by position.** Colouring the first card one shade and the second another would
  repaint everything when a site is added or the order changes. Tying the shade to the site's id
  means you learn "Blog is the light green one".
- **Only for up.** Shades of the status colours (several corals) would water down their meaning.
- **Not on the status pill.** The pill answers "is it up?", so it keeps the one colour for up.

## How it was checked

- Tests: every shade has contrast of at least 7:1 with the dark letter on an avatar and 3:1 with
  the page, sits between hue 140 and 200 (green to cyan), and no two match; five sites never
  share a shade; the result doesn't depend on order or status; ten sites all get one.
- Screenshots of the demo, and of a copy with every site up. A bright blue was swapped for cyan
  after the first look: it read as a different kind of thing, not another shade of up.

## What I learned

- Variety should never cost meaning: the shades live only inside "up".
- A colour test can be written down: contrast and hue bounds catch a bad shade before anyone
  looks.

## Questions you could be asked

- **Why not a colour per site for every state?** Then red wouldn't reliably mean down. Status
  wins whenever something is wrong.
- **Why hash the id instead of storing a colour?** Nothing to migrate or save, and it's the same
  on every device. Collisions are resolved on the page, in id order.
- **What if someone can't tell the shades apart?** They don't carry meaning; the name and the
  status pill do. The shades are only there to make a healthy page less flat.

## Follow-up: colours you can tell apart (#206)

The owner found the shades "kinda indistinguishable", and the numbers agreed: the closest two
were 6.7 apart in CIELAB ΔE, where about 2 is just noticeable and 20 is clearly different. The
set is now six colours (turquoise, green, sky blue, violet, pink, periwinkle), every pair at least
20 apart and every one at least 60 from the amber and coral that mean something. The test
measures ΔE instead of checking a hue range, and keeps the old closest pair as an example of
what fails. Lesson: "distinct" is measurable, so test it by measuring, not by hue bounds.
