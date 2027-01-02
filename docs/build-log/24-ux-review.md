# 24. A UI/UX review: a Grafana-style layout (#211, #213)

## In plain words

The owner wasn't happy with how the dashboard looked, and asked for a proper review of how it
works for the person using it, starting with the Certificates page. The review found one big
problem: colour meant two different things. A site's circle was its own colour while it was up
and turned coral when it went down, so a colour told you which site one minute and that
something was wrong the next. Now the dashboard is laid out like Grafana, status colours (aqua, amber,
orange) only ever sit beside words, and each site keeps its own step on one mint-to-teal
gradient everywhere. After a first pass in Grafana's colours, the owner chose PulseCheck's own
near-black and aqua again (#213). The Certificates page now says each thing once, in the
order you'd ask: is anything wrong, four numbers, the timeline, one table. The menu has words
beside its icons, and the circle at the top right opens a menu instead of signing you out.

## The plan

1. Screenshot every page of the demo, desktop and phone, and review it against usability
   heuristics (visibility of status, recognition over recall, consistency, error prevention,
   minimalism). The screenshots are in the design-options folder, `2027-01-02-ux-review/before`.
2. Pick a palette from Grafana's colours by measuring them: status colours and site colours that
   can't be confused, readable on the new background.
3. Restructure the Certificates page, then the frame (nav, top bar, menu), then the overview and
   the site page.
4. Check every page at desktop, tablet and phone width, and drive the menu by mouse and keyboard
   in a real browser.

## What the review found

**Certificates page**
- The same expiry appeared three times: in "Coming up", in the timeline's notes, in the table.
- Nothing summed up the year: how many renewals, whether any were late, how long without a valid
  certificate. The data was there, in six columns of sentences.
- Two headings competed: "Certificates" and the amber answer under it at nearly the same size.
- The table's headers were long ("Without a valid certificate, past year") and long issuer names
  ("Sectigo Limited (Sectigo Public Server Authentication CA DV R36)") wrapped across lines.

**Everywhere**
- Colour meant two things (above). Amber meant slow, settling, refusing and late; the aqua time
  pills in "Today" looked like a status too.
- The navigation was icons only, with bare numbers as badges: you had to remember which icon was
  which (recognition over recall).
- Clicking your initial signed you out at once, with no warning (#180).
- The top bar repeated the headline ("3 of 4 sites up", "1 down").
- "Add a site" was an empty card as big as a real site's.
- On a site's page the numbers touched the graph, and "Stop certificate checks" and "Delete" sat
  in one row with "Rename".
- On a phone the icon rail sat above the page, and the demo banner wrapped to three lines.
- A bug from before: the red band for failed checks on a site's graph ran past the graph's edge.

## What was done

- **Palette and type** (`styles.css`): Grafana's dark theme, Inter, 6 px corners, panels with a
  1 px border. `STATUS_COLORS` and `SITE_COLORS` in `lib.js`; `statusBadge()` in `ui.js` draws a
  dot and words. A site's colour (`siteColor`) no longer changes with its status; the old
  `siteShade` is gone.
- **Certificates page**: `certificateStats()` gives the four tiles; `certificateFacts()` now also
  gives each certificate's status in words (`certificateStatus()`), its expiry date and days
  left, and its next renewal. `comingUp()` is retired: the table says what it said. A long
  intermediate name is dropped in favour of the organisation.
- **Frame**: a labelled sidebar (a narrow rail with words under the icons below 1,100 px, a tab
  bar along the bottom on a phone), badges that say what they count to a screen reader, a top
  bar with just the wordmark, the demo note and the profile menu (`menu.js`, the ARIA menu button
  pattern: arrow keys, Home, End, Escape, click outside).
- **Overview**: four stat tiles instead of the top bar's pills and the line of stats; "Add a
  site" as a button by "Your sites"; "Today" as a quiet log with the time first.
- **Site page**: spacing between sections, the graph in the site's colour, Delete set apart, the
  certificate checks switch in the certificate section (shown even when checks are off, so they
  can be turned back on).
- The failed-check band is clipped to the graph. The brand mark and the video's click highlight
  follow the new colours.

## Why this way

- **Grafana keeps state and identity apart.** Its thresholds colour a value by state; its
  palette colours series by identity. Borrowing both rules fixes the mixed meanings, not just the
  look.
- **Measured colours.** From Grafana's blues, purples and cyans the search picked the six most
  saturated colours that are at least 20 apart (CIELAB ΔE) from each other and at least 56 from
  green, orange and red, with contrast at least 4.5 on the page. Tests hold them to that.
- **One table, not three lists.** Each fact has one home. The stat tiles answer the questions
  the owner asked for ("more analytics"), from data the checks already keep.
- **Words beside icons.** Five items fit a labelled sidebar and a labelled tab bar; nobody has
  to learn the icons.

## How it was checked

- `make check`: lint, Python tests and web tests (two new certificate tests, the colour test
  rewritten for the new rules, the retired `comingUp` test removed).
- Screenshots at 1,440, 900 and 390 px wide of every page, in
  `design-options/2027-01-02-ux-review/after`.
- The profile menu driven in headless Chrome: a click opens it on the first item, a click
  outside closes it, the arrow keys wrap, End goes to the last item, Escape closes it and returns
  focus to the button, Enter on the button opens it, Enter on a link follows it. "Add a site"
  opens its dialog, and a table row's link opens the site.

## What was learned

- The review's best finding wasn't visual: it was that one colour carried two meanings. Fixing
  that was a rule (status colours only beside words; site colours only for identity), and the
  palette followed from the rule.
- Measuring colours settles arguments quickly: the first "obvious" pick had two near-white
  lavenders that would look washed out as ribbons.
- A headless-browser test can fail for the test's own reasons: keys sent without their text
  don't press buttons, and a modal left open blocks every click after it. Check what's under
  the pointer before blaming the page.

## Follow-up: PulseCheck's colours, one gradient (#213)

The owner liked the new structure but not its colours: she wanted the earlier look back, with
the sites as shades of one colour as before #206 rather than blue, purple and pink. So the
layout stays and the colours return: the near-black frame, the aqua accent for buttons, links
and "up", amber for needs a look and soft orange for down. The sites share one gradient from
pale mint to deep teal. A first try started at a very pale mint, which went grey once thinned
out in a ribbon, so the light end is more saturated. A one-hue gradient can't keep six colours
as far apart as a mix of hues: the best are 9.8 apart at the closest (the first greens were
6.7). So the sites are spread evenly along the gradient instead of picked by a hash of their
id: four sites take steps 1, 3, 4 and 6. A paused site is grey and leaves its step to the
others. Decision 034.

## Questions you could be asked

- **Why did you separate status colours from site colours?** Because one colour was carrying two
  meanings. A circle that is "Shop" while it's up and "down" when it isn't makes you read colour
  twice. Now green, orange and red only mean state, always with words, and a site keeps its
  colour.
- **How did you choose the palette?** Grafana's named colours, filtered by measurement: contrast
  on the background, CIELAB ΔE between each pair and from each status colour. Then the most
  saturated set that passed. The test suite checks the same numbers.
- **Why not keep the Coming up list?** It repeated the table. Every fact now has one home, and
  the table is sorted by what needs you first, which is what Coming up was for.
- **What's the profile menu's accessibility story?** The ARIA menu button pattern: the button has
  `aria-haspopup` and `aria-expanded`, items are `menuitem`s with roving focus, and Escape
  returns focus to the button. It was driven by keyboard in a real browser.
- **Why spread the sites along the gradient instead of hashing their ids?** With one hue, the
  neighbouring steps are the closest colours. A hash can put two sites on neighbours; spreading
  keeps a few sites at the gradient's far ends and middle. The cost is that adding a site can
  shift the others.
- **Why keep Grafana's layout but not its colours?** The layout answered usability problems
  (a labelled nav, one fact in one place, tiles that say what needs you); the colours were
  taste, and PulseCheck's own aqua is part of its identity. The rule that status always has
  words lets "up" share the sites' turquoise family safely.
- **What did it cost?** The sidebar takes 200 px on wide screens, yellow is given up as a status,
  and the old turquoise brand is gone.
