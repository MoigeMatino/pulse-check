# CLAUDE.md

Project rules for Claude Code. Read this before doing anything in this repo.

## What this is

PulseCheck watches websites: it checks that they answer (uptime) and that their certificates are
valid (SSL), keeps the history, and will alert the owner and explain incidents in plain words. It is
a portfolio project, so honest results and clear code matter more than cleverness.

## Commands

- `make install` installs the dependencies (Python 3.10, as in the Dockerfile).
- `make check` runs pre-commit (black, flake8, isort) and pytest. Run it before saying any task is
  done. Tests need no Docker, Postgres or Redis.
- `docker compose up --build` runs the full stack; it needs a `.env` made from `.env.example`.

## Hard rules

- Never read, print, or log the contents of `.env` or any API key.
- Tests marked `xfail(strict=True)` describe known bugs. Remove a marker only by fixing the bug,
  never by weakening the test. Never edit a test's expectations just to make it pass; if a test is
  wrong, say why in the commit message.
- Checks must never reach real websites in tests: replace the network.
- Do not add dependencies without asking first.
- One issue per branch, named `issue-N-short-name`, from a fresh `main`, with a pull request that
  says `Closes #N`. The owner reviews and merges; never merge or push to `main`. Do not add Claude
  attribution to commits or pull requests (no Co-Authored-By or "Generated with" lines). Commit with
  the owner's GitHub noreply address.
- Document every milestone in `docs/build-log/`: the plan before starting, then what was done, why,
  how, and what was learned. Each entry opens with "In plain words" (one paragraph for a
  non-technical reader) and ends with "Questions you could be asked". Record choices in
  `DECISIONS.md` and keep `docs/explainer.md` and the README (with its Contents list) current.
- Anything an AI model writes for users must cite the evidence it was given and say when it is
  unsure; it is measured by a benchmark before it ships.
