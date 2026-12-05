#!/usr/bin/env python3
"""Profile the alarms export so you can define labels from real disposition codes.

Usage:
    python scripts/profile_data.py data/raw/alarms.csv
"""
from __future__ import annotations

import os
import sys

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.data import (  # noqa: E402
    ADDRESS,
    CALL_NUMBER,
    DISPOSITION,
    FINAL_PRIORITY,
    RECEIVED,
    find_column,
    load_alarms,
    normalize_columns,
)


def section(title: str) -> None:
    print(f"\n## {title}\n")


def main(path: str) -> int:
    raw = normalize_columns(pd.read_csv(path, dtype=str))
    calls = load_alarms(path)

    section("Size")
    print(f"- unit-level rows: {len(raw):,}")
    print(f"- unique calls:    {len(calls):,}")

    disp = find_column(calls, DISPOSITION)
    section("Final disposition (one row per call)")
    if disp:
        print(calls[disp].value_counts(dropna=False).to_markdown())
    else:
        print("No disposition column found. Columns:", list(calls.columns))

    prio = find_column(calls, FINAL_PRIORITY)
    section("Final priority")
    if prio:
        print(calls[prio].value_counts(dropna=False).to_markdown())

    recv = find_column(calls, RECEIVED)
    section("Calls per year")
    if recv:
        years = pd.to_datetime(calls[recv], errors="coerce").dt.year
        print(years.value_counts().sort_index().to_markdown())

    addr = find_column(calls, ADDRESS)
    section("Address concentration (site-history signal)")
    if addr:
        per_addr = calls[addr].value_counts()
        print(f"- distinct address blocks: {len(per_addr):,}")
        print(f"- blocks with 2+ alarms:   {(per_addr >= 2).sum():,}")
        print(f"- blocks with 5+ alarms:   {(per_addr >= 5).sum():,}")
        print("\nTop repeat blocks:\n")
        print(per_addr.head(10).to_markdown())

    print("\nNext: map each disposition to routine / real / excluded in docs/label-definition.md")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
