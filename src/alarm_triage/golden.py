"""Build per-call records, labels, and the golden dev/test sets. Standard library only.

Design rules (see CLAUDE.md):
  * The agent only ever sees INPUT_FIELDS, which are known at alarm time.
  * Outcome fields go to a separate audit file, never into the golden inputs.
  * Dev and test are split by TIME (test = later period), not randomly.
"""
from __future__ import annotations

import ast
import csv
import json
import random
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from alarm_triage.labels import LABELS, label_call

# Known at alarm time. Nothing here may be derived from the outcome.
INPUT_FIELDS = [
    "received_dttm",
    "address",
    "neighborhood",
    "station_area",
    "battalion",
    "zipcode",
    "box",
    "fire_prevention_district",
    "supervisor_district",
    "lat",
    "lon",
]
# Outcomes: used only to build labels and past-history features.
OUTCOME_FIELDS = ["disposition", "n_units", "longest_minutes", "reached_scene"]

_COLUMN_CANDIDATES = {
    "call_number": ["call_number"],
    "received_dttm": ["received_dttm", "received_dt_tm"],
    "address": ["address"],
    "neighborhood": ["neighborhoods_analysis_boundaries", "neighborhood"],
    "station_area": ["station_area"],
    "battalion": ["battalion"],
    "zipcode": ["zipcode_of_incident", "zipcode"],
    "box": ["box"],
    "fire_prevention_district": ["fire_prevention_district"],
    "supervisor_district": ["supervisor_district"],
    "case_location": ["case_location"],
    "on_scene_dttm": ["on_scene_dttm"],
    "available_dttm": ["available_dttm"],
    "disposition": ["call_final_disposition", "final_disposition"],
}


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", ""))
    except ValueError:
        return None


def parse_point(value: str | None) -> tuple[float | None, float | None]:
    """Parse a GeoJSON-like point into (lat, lon), rounded to 4 decimals."""
    if not value:
        return None, None
    try:
        obj = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        try:
            obj = json.loads(value)
        except ValueError:
            return None, None
    try:
        lon, lat = obj["coordinates"][:2]
        return round(float(lat), 4), round(float(lon), 4)
    except (KeyError, TypeError, ValueError, IndexError):
        return None, None


def load_calls(path: str | Path) -> list[dict]:
    """Read the raw export (one row per unit) and return one record per call."""
    csv.field_size_limit(10_000_000)
    by_call: dict[str, list[dict]] = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        reader.fieldnames = [norm(c) for c in reader.fieldnames or []]
        cols = set(reader.fieldnames)
        pick = {k: next((c for c in v if c in cols), None) for k, v in _COLUMN_CANDIDATES.items()}
        for required in ("call_number", "received_dttm", "on_scene_dttm", "available_dttm"):
            if pick[required] is None:
                raise ValueError(f"Required column for '{required}' not found. Columns: {sorted(cols)}")
        for row in reader:
            by_call[row[pick["call_number"]]].append(row)

    def first(rows: list[dict], key: str) -> str:
        col = pick[key]
        if col is None:
            return ""
        return next((r[col] for r in rows if r.get(col)), "")

    records = []
    for call_number, rows in by_call.items():
        received_values = [r[pick["received_dttm"]] for r in rows if r.get(pick["received_dttm"])]
        reached = any(parse_ts(r.get(pick["on_scene_dttm"])) for r in rows)
        longest = None
        for r in rows:
            start = parse_ts(r.get(pick["on_scene_dttm"]))
            end = parse_ts(r.get(pick["available_dttm"]))
            if start and end and end >= start:
                minutes = (end - start).total_seconds() / 60
                longest = minutes if longest is None else max(longest, minutes)
        lat, lon = parse_point(first(rows, "case_location"))
        rec = {
            "call_number": call_number,
            "received_dttm": min(received_values) if received_values else "",
            "lat": lat,
            "lon": lon,
            "disposition": first(rows, "disposition"),
            "n_units": len(rows),
            "longest_minutes": None if longest is None else round(longest, 1),
            "reached_scene": reached,
        }
        for key in ("address", "neighborhood", "station_area", "battalion", "zipcode", "box",
                    "fire_prevention_district", "supervisor_district"):
            rec[key] = first(rows, key)
        rec["label"] = label_call(reached, longest, len(rows))
        records.append(rec)
    records.sort(key=lambda r: r["received_dttm"])
    return records


def split_and_sample(records, test_from: str, dev_n: int, test_n: int, seed: int):
    """Time-based split, then class-balanced sampling within each period."""
    rng = random.Random(seed)
    labeled = [r for r in records if r["label"] != "excluded" and r["received_dttm"]]
    pools = {
        "dev": [r for r in labeled if r["received_dttm"][:10] < test_from],
        "test": [r for r in labeled if r["received_dttm"][:10] >= test_from],
    }
    wanted = {"dev": dev_n, "test": test_n}
    samples, warnings = {}, []
    for split, pool in pools.items():
        by_label = {lab: [r for r in pool if r["label"] == lab] for lab in ("routine", "substantial")}
        per_class = wanted[split] // 2
        chosen = []
        for lab, items in by_label.items():
            if len(items) < per_class:
                warnings.append(f"{split}: only {len(items)} '{lab}' calls available, wanted {per_class}")
            chosen += rng.sample(items, min(per_class, len(items)))
        rng.shuffle(chosen)
        samples[split] = chosen
    return pools, samples, warnings


def write_outputs(records, samples, out_dir: str | Path) -> None:
    out = Path(out_dir)
    (out / "processed").mkdir(parents=True, exist_ok=True)
    (out / "golden").mkdir(parents=True, exist_ok=True)

    cols = ["call_number", *INPUT_FIELDS, "label", *OUTCOME_FIELDS]
    with open(out / "processed" / "all_calls.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in records:
            w.writerow({c: r.get(c) for c in cols})

    audit = []
    for split, rows in samples.items():
        with open(out / "golden" / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({
                    "call_number": r["call_number"],
                    "inputs": {k: r[k] for k in INPUT_FIELDS},
                    "label": r["label"],
                }) + "\n")
                audit.append({"call_number": r["call_number"], "split": split, "label": r["label"],
                              **{k: r[k] for k in OUTCOME_FIELDS}})
    with open(out / "golden" / "audit_outcomes.jsonl", "w", encoding="utf-8") as f:
        for a in audit:
            f.write(json.dumps(a) + "\n")


def report(records, pools, samples, warnings, test_from: str) -> str:
    lines = []
    total = len(records)
    counts = Counter(r["label"] for r in records)
    lines.append("## Labels (all calls)\n")
    for lab in LABELS:
        lines.append(f"{lab:<12}{counts[lab]:>9,}  {counts[lab] / max(total, 1):6.1%}")
    lines.append(f"{'total':<12}{total:>9,}")

    lines.append("\n## Label x official disposition (sanity check)\n")
    lines.append(f"{'disposition':<32}{'calls':>8}{'routine':>10}{'substant.':>11}{'excluded':>10}")
    by_disp = defaultdict(Counter)
    for r in records:
        by_disp[r["disposition"] or "(blank)"][r["label"]] += 1
    for disp, c in sorted(by_disp.items(), key=lambda kv: -sum(kv[1].values()))[:10]:
        t = sum(c.values())
        lines.append(f"{disp[:31]:<32}{t:>8,}{c['routine'] / t:>10.1%}{c['substantial'] / t:>11.1%}{c['excluded'] / t:>10.1%}")

    lines.append(f"\n## Time split (test = calls received on/after {test_from})\n")
    for split in ("dev", "test"):
        pool = pools[split]
        c = Counter(r["label"] for r in pool)
        n = max(len(pool), 1)
        dates = [r["received_dttm"][:10] for r in pool]
        span = f"{min(dates)} to {max(dates)}" if dates else "empty"
        lines.append(f"{split}: {len(pool):,} labeled calls ({span}); "
                     f"natural share substantial {c['substantial'] / n:.1%}")
        s = Counter(r["label"] for r in samples[split])
        lines.append(f"      sampled {sum(s.values())}: routine {s['routine']}, substantial {s['substantial']}")

    reached_missing = sum(1 for r in records if r["reached_scene"] and r["longest_minutes"] is None)
    no_coords = sum(1 for r in records if r["lat"] is None)
    lines.append("\n## Data quality\n")
    lines.append(f"calls reached scene but no usable duration: {reached_missing:,}")
    lines.append(f"calls without coordinates: {no_coords:,} ({no_coords / max(total, 1):.1%})")
    for w in warnings:
        lines.append(f"WARNING: {w}")
    lines.append("\nNote: golden sets are class-balanced. Report metrics with the natural prevalence "
                 "above in mind; do not present balanced-set accuracy as real-world accuracy.")
    return "\n".join(lines)


def build(input_path, out_dir="data", test_from="2025-07-01", dev_n=400, test_n=200, seed=42) -> str:
    records = load_calls(input_path)
    pools, samples, warnings = split_and_sample(records, test_from, dev_n, test_n, seed)
    write_outputs(records, samples, out_dir)
    return report(records, pools, samples, warnings, test_from)
