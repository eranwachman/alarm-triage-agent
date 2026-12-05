#!/usr/bin/env python3
"""Explore candidate ground-truth signals for alarm triage (standard library only).

Usage:
    python scripts/explore_labels_lite.py data/raw/alarms.csv

Looks at: whether any unit reached the scene, time on scene, units dispatched,
alarm level, and priority changes, to decide how to define "real vs routine".
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", ""))
    except ValueError:
        return None


def quantiles(values: list[float], qs=(0.10, 0.25, 0.50, 0.75, 0.90, 0.99)) -> str:
    if not values:
        return "(no data)"
    v = sorted(values)
    return "  ".join(f"p{int(q * 100)}={v[min(int(q * len(v)), len(v) - 1)]:.0f}" for q in qs)


def show(title: str, counter: Counter, limit: int = 15) -> None:
    total = sum(counter.values()) or 1
    print(f"\n## {title}\n")
    for k, n in counter.most_common(limit):
        print(f"{str(k or '(blank)')[:40]:<42}{n:>9,}  {n / total:6.1%}")


def main(path: str) -> int:
    csv.field_size_limit(10_000_000)
    calls: dict[str, list[dict]] = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [norm(c) for c in reader.fieldnames or []]
        cols = set(reader.fieldnames)
        if "call_number" not in cols:
            print("No call_number column. Columns:", sorted(cols))
            return 1
        for row in reader:
            calls[row["call_number"]].append(row)

    print(f"unique calls: {len(calls):,}")
    print(f"columns present: {sorted(cols)}")
    needed = ["on_scene_dttm", "available_dttm", "number_of_alarms", "original_priority", "unit_type"]
    missing = [c for c in needed if c not in cols]
    if missing:
        print(f"\nWARNING: columns not found: {missing}. Results that depend on them are NOT valid.")
        print("Paste this warning and the 'columns present' line back to Claude.")
        if "on_scene_dttm" in missing:
            return 1

    never_on_scene = 0
    n_units_c: Counter = Counter()
    alarm_level: Counter = Counter()
    prio_pairs: Counter = Counter()
    unit_types: Counter = Counter()
    durations: list[float] = []
    disp_by_scene: dict[str, Counter] = defaultdict(Counter)

    for rows in calls.values():
        n_units = len(rows)
        n_units_c["5+" if n_units >= 5 else str(n_units)] += 1
        lvl = max((r.get("number_of_alarms") or "0") for r in rows)
        alarm_level[lvl] += 1
        first = rows[0]
        prio_pairs[(first.get("original_priority"), first.get("final_priority") or first.get("priority"))] += 1
        for r in rows:
            unit_types[r.get("unit_type")] += 1

        best_minutes = None
        for r in rows:
            start, end = parse(r.get("on_scene_dttm")), parse(r.get("available_dttm"))
            if start and end and end >= start:
                m = (end - start).total_seconds() / 60
                best_minutes = m if best_minutes is None else max(best_minutes, m)
        on_scene = any(parse(r.get("on_scene_dttm")) for r in rows)
        if not on_scene:
            never_on_scene += 1
        if best_minutes is not None:
            durations.append(best_minutes)
        disp_by_scene[first.get("call_final_disposition") or "(blank)"]["on_scene" if on_scene else "never_on_scene"] += 1

    print(f"\ncalls where NO unit reached the scene: {never_on_scene:,} ({never_on_scene / len(calls):.1%})")
    print(f"\n## Longest unit time on scene, minutes (calls with data: {len(durations):,})\n")
    print(quantiles(durations))
    over = lambda t: sum(1 for d in durations if d >= t)
    for t in (10, 20, 30, 60):
        print(f"calls with a unit on scene >= {t} min: {over(t):,} ({over(t) / max(len(durations), 1):.1%})")

    show("Units dispatched per call", n_units_c)
    show("Highest alarm level (number_of_alarms)", alarm_level)
    show("Original priority -> final priority", prio_pairs)
    show("Unit types (unit-level rows)", unit_types)

    print("\n## Disposition x reached scene\n")
    for disp, c in sorted(disp_by_scene.items(), key=lambda kv: -sum(kv[1].values()))[:12]:
        t = sum(c.values())
        print(f"{disp[:32]:<34}{t:>9,}   never_on_scene {c['never_on_scene'] / t:6.1%}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
