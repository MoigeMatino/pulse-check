# 11. The AI incident explainer, with a benchmark

Issue #145. Branch `issue-145-incident-explainer`.

## In plain words

When a site goes down, PulseCheck now asks an AI model to say, in plain words, what probably went
wrong and what to look at first. The model only sees what PulseCheck itself recorded (the failed
checks, how fast the site was before, the certificate, whether other sites failed at the same
time) and has to point to the exact records it used. If it points to something it wasn't shown,
its answer is thrown away. A set of 18 incidents with known causes measures how often it is
right, next to a simple rule-based version that costs nothing. Without an API key the feature is
off and nothing is sent anywhere.

## The plan

- Gather evidence from the database only, and number it (E1, E2...).
- One call to Claude Haiku 5.5 per incident, in a Celery task: on a down incident's second failed
  check, at once for a certificate, and when the user asks again.
- Structured output: what happened, the likely cause in words and from a fixed list, what to check
  first, the evidence cited, how sure it is and what would settle it.
- Check the citations in code. Store every answer with the evidence it saw.
- Show it on the incident card. Benchmark it against known causes and a free baseline.

## What was done

- `app/explainer/evidence.py` builds the evidence lines. The site's name is left out: it is the
  user's free text, not something PulseCheck observed.
- `app/explainer/claude.py` makes the call with `client.messages.parse()` and a Pydantic schema,
  `effort` set explicitly (Haiku 5.5 defaults to `medium`), no sampling settings (Haiku 5.5 refuses
  them). Anything but a finished answer (refusal, cut off, schema failure, a citation to evidence
  it wasn't given, no citation at all) becomes a stored failure with its reason.
- `app/tasks/explainer.py` runs it. A busy or unreachable service is retried after 1, 2 and 4
  minutes; a bad key or bad request is not retried.
- Table `incident_explanation` (migration `a9c4e2f7b1d3`): status, model, the evidence shown, the
  answer, the error, tokens used. Asking again adds a row; the newest is shown.
- `POST /incidents/{id}/explain` asks again: 202, 409 while one is being written, 503 when the
  explainer is off, 404 for someone else's incident. Incident lists carry the newest explanation
  and `explainer_enabled`.
- The incident card shows the likely cause, what to check first, how sure it is in words
  ("Fairly sure", "Probably", "A guess") and, folded away, the checks it relied on.
- `benchmarks/explainer/cases.json`, `app/explainer/benchmark.py`, `scripts/benchmark_explainer.py`.
- The `anthropic` SDK (2.25.0), approved. It needs a newer `h11`, so `httpcore` moved to 1.0.9.

## The benchmark

18 incidents, hand-written in the exact format the evidence code produces, with the error texts
PulseCheck's checks really record: DNS, refused, timeout after a slowdown, 503, 500 under load,
404, 403, an expired certificate seen by the HTTP check and by the certificate check, a wrong host
name, a redirect loop, a private address, many sites at once, flapping, and four unclear ones.
Each answer is graded by code:

| Grade | Means |
|---|---|
| Answered | came back, matched the schema, cited only real evidence |
| Right cause | the cause is one the case accepts |
| Cites deciding evidence | cites at least one of the records that settle it |
| Calibrated | not "low" on a clear case, not "high" on an unclear one |

`python scripts/benchmark_explainer.py`:

| System | Answered | Right cause | Cites deciding evidence | Calibrated | Cost |
|---|---|---|---|---|---|
| baseline | 100% | 100% | 89% | 83% | free |

The Claude row is not run yet: it waits on the API key. `--claude` adds it (18 calls, well under
one US cent at Haiku 5.5's prices).

What this says, honestly: most outages name their cause in the error text, so ten regular
expressions get the category right. The baseline's rules were written next to the cases, so its
100% flatters it. Where it fails is calibration on unclear cases (it says "high" whenever a
pattern matches) and it writes nothing a person can act on. The model has to beat it on the
unclear cases and on "what to check first" to be worth the call; if it doesn't, the rules ship
instead.

## What was learned

- The citation check caught the first test: a fake answer cited E3 on an incident with only two
  evidence items. That is exactly the mistake it exists for.
- Pre-commit only checks files git knows about; new files need `git add` before `make lint`.
- A benchmark whose baseline scores 100% is still useful: it tells you which grades the model
  must win on.

## Questions you could be asked

- **Why Haiku and not a bigger model?** It's a short, well-scoped job with all the evidence in the
  prompt. Haiku 5.5 costs $0.10 per million input tokens; one explanation is about a thousand
  tokens. The benchmark decides whether that's enough; the model name is one setting.
- **How do you stop it making things up?** It sees only numbered evidence, must cite it, and an
  answer citing anything else is rejected in code. The evidence shown is stored with the answer,
  so any explanation can be checked later.
- **What if Claude is down?** The task retries three times with growing waits, then stores
  "busy or unreachable". Alerts don't depend on it.
- **Why not explain on the first failed check?** One failed check is often a blip that clears by
  the next one; waiting for the second saves calls on noise. Certificates are checked daily, so
  they are explained at once.
- **Why a rule-based baseline?** To prove the model earns its cost. If ten regexes do as well, use
  the regexes.
- **Can a malicious site inject instructions?** The evidence is error text from PulseCheck's own
  checker, not page content, and the site's user-chosen name is left out. The prompt also says
  the evidence is data, not instructions.
