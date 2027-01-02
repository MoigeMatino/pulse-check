# 28. Sample tokens in the demo, and a new video (#202)

## In plain words

The public demo's Tokens page was empty, so a visitor couldn't see what it's for. It now shows
three made-up tokens: one Claude Code uses, one never used, one expired. Trying to make or revoke
a token in the demo points at the note saying the demo changes nothing. The demo video was
recorded again, so it now shows everything added since the last recording: the snapshot drawer,
the checks strip, the Certificates page and the tokens.

## The plan

- Sample tokens written by the demo recorder, in the real API's shape.
- Make the page tell the truth in the demo: times by the recording's clock, no "are you sure?"
  before an action that can't happen.
- Re-record `make video` with the tokens page in the walk-through, for the README and the
  portfolio site.

## What was done

- `scripts/record_demo.py` has `sample_tokens()`, which builds three tokens through the
  `APIKeyRead` schema, relative to the recording's `NOW`: "Claude Code" (read only, used 4
  minutes before, expires in 81 days), "Laptop script" (read and write, never used, never
  expires) and "Old CI job" (expired 10 days before). Their prefixes start with `demo`, and no
  secret exists behind them. They go to `web/demo/tokens.json`, which `data.tokens()` reads in the
  demo.
- The Tokens page used the real clock while the rest of the demo uses the recording's, so the
  Claude Code token said "last used 3 days ago". It now takes the page's `now`, which is the
  recording time in the demo and the load time live.
- In the demo, Make token and Revoke no longer ask "are you sure? This can't be undone" and then
  fail with an orange error. They briefly turn the grey "making and revoking tokens is off" note
  aqua instead.
- The video walks through the tokens page after Certificates; the README GIF and poster are new.

## What was learned

- A demo with a fixed clock needs every page to use it. One page on the real clock gave a token
  "last used 3 days ago" beside checks from "a few minutes ago".
- An error that repeats a note already on screen reads as something going wrong. Pointing at the
  note says the same thing calmly.

## Questions you could be asked

- **Why made-up tokens rather than real ones from the recording database?** A real token has a
  secret, even if only its hash is kept. Fixed, obviously fake prefixes can't be mistaken for a
  leaked token, and the file is the same on every recording.
- **Why not let the demo make tokens in the browser?** It would show a secret that works nowhere,
  and the next screen, the Claude Code command, would fail. Saying plainly that the demo changes
  nothing is more honest.
