#!/usr/bin/env python3
"""Run the baselines on the DEV period only (standard library only).

Usage:
    python scripts/run_baselines.py
    python scripts/run_baselines.py --processed data/processed/all_calls.csv --golden data/golden --test-from 2025-07-01

This script deliberately has no code path that reads data/golden/test.jsonl. The test set is
run once, at the very end, by a separate final-evaluation step.

B1: area history (address -> station area -> prior).
B2: B1 plus a time-slot shift (4-hour bucket x weekday/weekend, 12 parameters fit on dev calls;
    with 33,000+ labeled calls the in-sample optimism from 12 parameters is negligible).
"""
import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.features import (  # noqa: E402
    HistoryIndex, b2_score, fit_time_effects, history_score, load_all_calls, prior_rate, time_features,
)
from alarm_triage.metrics import auc, deprioritization_table  # noqa: E402


def evaluate(title, recs, scorers):
    y = [1 if r["label"] == "substantial" else 0 for r in recs]
    print(f"\n{title} (n={len(recs):,}, share substantial {sum(y) / len(y):.1%})")
    for name, scorer in scorers.items():
        scores = [scorer(r) for r in recs]
        print(f"\n  {name}   AUC {auc(scores, y):.3f}   (0.500 = no information)")
        print(f"  {'deprioritized':>14}{'miss rate':>12}{'routine captured':>20}")
        for row in deprioritization_table(scores, y):
            print(f"  {row['fraction']:>14.0%}{row['miss_rate']:>12.1%}{row['routine_captured']:>20.1%}")


def signal_check(dev_calls):
    print("\n## Signal check: share substantial among labeled dev calls\n")
    buckets = defaultdict(lambda: [0, 0])
    days = defaultdict(lambda: [0, 0])
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for c in dev_calls:
        tf = time_features(c["received_dttm"])
        b = tf["hour"] // 4 * 4
        for store, key in ((buckets, f"{b:02d}-{b + 3:02d}h"), (days, names[tf["weekday"]])):
            store[key][0] += c["label"] == "substantial"
            store[key][1] += 1
    for name, store, order in (("Hour of day", buckets, sorted(buckets)), ("Weekday", days, names)):
        print(name)
        for k in order:
            if k in store:
                s, n = store[k]
                print(f"  {k:<8}{s / n:>7.1%}  (n={n:,})")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--processed", default="data/processed/all_calls.csv")
    ap.add_argument("--golden", default="data/golden")
    ap.add_argument("--test-from", default="2025-07-01")
    args = ap.parse_args()

    calls = load_all_calls(args.processed)
    index = HistoryIndex(calls)  # history looks strictly backward with a lag
    prior = prior_rate(calls, args.test_from)  # pre-test period only
    effects = fit_time_effects(calls, args.test_from)  # pre-test period only
    print(f"Prior share substantial before {args.test_from}: {prior:.1%}")
    print("B0 constant score (no information): AUC 0.500 by definition")

    scorers = {
        "B1 area history": lambda r: history_score(index, r, prior),
        "B2 area history + time slot": lambda r: b2_score(index, r, prior, effects),
    }
    dev_all = [c for c in calls if c["label"] in ("routine", "substantial")
               and c["received_dttm"][:10] < args.test_from]
    golden_dev = []
    with open(os.path.join(args.golden, "dev.jsonl"), encoding="utf-8") as f:
        for line in f:
            g = json.loads(line)
            golden_dev.append({**g["inputs"], "label": g["label"]})

    print("\n## Baselines, dev period only")
    evaluate("Golden dev sample, balanced", golden_dev, scorers)
    evaluate("All labeled dev calls, natural prevalence", dev_all, scorers)
    signal_check(dev_all)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
