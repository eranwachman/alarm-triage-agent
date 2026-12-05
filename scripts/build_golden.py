#!/usr/bin/env python3
"""Label every alarm call and build the golden dev/test sets (standard library only).

Usage:
    python scripts/build_golden.py data/raw/alarms.csv
    python scripts/build_golden.py data/raw/alarms.csv --test-from 2025-07-01 --dev-n 400 --test-n 400

Writes:
    data/processed/all_calls.csv         every call with its label (for history features)
    data/golden/dev.jsonl, test.jsonl    alarm-time inputs + label only
    data/golden/audit_outcomes.jsonl     outcome fields, for audit only; never show to the agent
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.golden import build  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("--out-dir", default="data")
    ap.add_argument("--test-from", default="2025-07-01", help="calls on/after this date form the test period")
    ap.add_argument("--dev-n", type=int, default=400)
    ap.add_argument("--test-n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    print(build(args.input, args.out_dir, args.test_from, args.dev_n, args.test_n, args.seed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
