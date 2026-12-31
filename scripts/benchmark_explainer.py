"""Grade the incident explainer on benchmarks/explainer/cases.json.

    python scripts/benchmark_explainer.py               # the free baseline only
    python scripts/benchmark_explainer.py --claude      # also Claude (costs money)
    python scripts/benchmark_explainer.py --claude --effort low

--claude needs ANTHROPIC_API_KEY (or an `ant auth login` profile). Results go
to benchmarks/explainer/results/, one JSON file per run, and a table is
printed for the build log.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.explainer.benchmark import baseline, grade, load_cases, summary  # noqa: E402
from app.explainer.claude import Declined, explain  # noqa: E402

# Claude Haiku 5.5, per million tokens, for prompts up to 100K tokens.
PRICE_IN, PRICE_OUT = 0.10, 0.50
RESULTS = Path(__file__).resolve().parents[1] / "benchmarks" / "explainer" / "results"


def run_baseline(cases):
    return [grade(case, baseline(case.evidence)) for case in cases], None


def run_claude(cases, model, effort):
    import anthropic

    client = anthropic.Anthropic()
    grades, tokens_in, tokens_out = [], 0, 0
    for case in cases:
        try:
            answer, usage = explain(client, model, effort, case.evidence)
        except Declined as exc:
            grades.append(grade(case, None, str(exc)))
            continue
        tokens_in += usage["input_tokens"]
        tokens_out += usage["output_tokens"]
        grades.append(grade(case, answer))
    cost = tokens_in / 1e6 * PRICE_IN + tokens_out / 1e6 * PRICE_OUT
    return grades, {"input_tokens": tokens_in, "output_tokens": tokens_out, "usd": cost}


def row(name, grades, usage):
    s = summary(grades)
    cost = f"${usage['usd']:.4f}" if usage else "free"
    return (
        f"| {name} | {s['answered']:.0%} | {s['cause']:.0%} | {s['cited']:.0%} "
        f"| {s['calibrated']:.0%} | {cost} |"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--claude", action="store_true")
    parser.add_argument("--model", default="claude-haiku-5-5")
    parser.add_argument("--effort", default="medium")
    args = parser.parse_args()

    cases = load_cases()
    runs = {"baseline": run_baseline(cases)}
    if args.claude:
        runs[f"{args.model} ({args.effort})"] = run_claude(
            cases, args.model, args.effort
        )

    print(f"{len(cases)} cases\n")
    print(
        "| System | Answered | Right cause | Cites deciding evidence "
        "| Calibrated | Cost |"
    )
    print("|---|---|---|---|---|---|")
    for name, (grades, usage) in runs.items():
        print(row(name, grades, usage))
    print()
    for name, (grades, _) in runs.items():
        misses = [g for g in grades if not (g.cause and g.cited and g.calibrated)]
        for g in misses:
            print(f"{name}: {g.case} -> {g.got}")

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = {
        name: {"summary": summary(g), "usage": u, "grades": [vars(x) for x in g]}
        for name, (g, u) in runs.items()
    }
    (RESULTS / f"{stamp}.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
