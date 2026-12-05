#!/usr/bin/env python3
"""Build docs/index.html: a static review console from the saved final evaluation (no API calls).

Run after scripts/run_final_test.py has produced its result files:
    python scripts/build_console.py
Then open docs/index.html by double-click. For GitHub Pages, publish the docs/ folder.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.console import build_payload, render  # noqa: E402
from alarm_triage.features import HistoryIndex, fit_time_effects, load_all_calls, prior_rate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--agent-version", default="v3")
    ap.add_argument("--processed", default="data/processed/all_calls.csv")
    ap.add_argument("--golden", default="data/golden/test.jsonl")
    ap.add_argument("--results-dir", default="evals/results")
    ap.add_argument("--template", default="docs/console_template.html")
    ap.add_argument("--out", default="docs/index.html")
    args = ap.parse_args()

    stem = os.path.join(args.results_dir, f"FINAL_test_{args.model}_{args.agent_version}")
    for p in (stem + ".json", stem + ".jsonl", args.golden, args.processed, args.template):
        if not os.path.exists(p):
            print(f"Missing: {p}")
            return 1
    with open(stem + ".json", encoding="utf-8") as f:
        summary = json.load(f)
    with open(stem + ".jsonl", encoding="utf-8") as f:
        results = {r["call_number"]: r for r in map(json.loads, f)}
    with open(args.golden, encoding="utf-8") as f:
        golden = [json.loads(line) for line in f]

    test_from = summary.get("test_from", "2025-07-01")
    calls = load_all_calls(args.processed)
    index = HistoryIndex(calls)
    payload = build_payload(golden, results, index, prior_rate(calls, test_from),
                            fit_time_effects(calls, test_from), summary)
    with open(args.template, encoding="utf-8") as f:
        html = render(f.read(), payload)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Wrote {args.out}: {len(payload['alarms'])} alarms, {len(html) / 1024:,.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
