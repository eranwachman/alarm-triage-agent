#!/usr/bin/env python3
"""Break down HOW the agent's explanations fail to match tool results (standard library only).

Usage:
    python scripts/analyze_faithfulness.py
    python scripts/analyze_faithfulness.py --results evals/results/claude-haiku-5-5_dev.jsonl
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.faithfulness import (  # noqa: E402
    EVIDENCE_CLASSES, classify_evidence_item, unsupported_rationale_numbers,
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default="evals/results/claude-haiku-5-5_dev.jsonl", help="results file (v2 runs: ..._v2_dev.jsonl)")
    ap.add_argument("--golden", default="data/golden")
    ap.add_argument("--examples", type=int, default=3)
    args = ap.parse_args()

    with open(os.path.join(args.golden, "dev.jsonl"), encoding="utf-8") as f:
        inputs = {g["call_number"]: g["inputs"] for g in map(json.loads, f)}
    with open(args.results, encoding="utf-8") as f:
        results = [r for r in map(json.loads, f) if r["score"] is not None]

    classes, fields_wrong = Counter(), Counter()
    examples = defaultdict(list)
    alarms_with_bad_evidence = 0
    for r in results:
        bad = False
        for item in r["evidence"] or []:
            c = classify_evidence_item(item, r["tool_log"])
            classes[c] += 1
            if c not in ("supported", "label_annotated"):
                bad = True
                if isinstance(item, dict):
                    fields_wrong[(item.get("tool"), item.get("field"))] += 1
                if len(examples[c]) < args.examples:
                    examples[c].append((r["call_number"], item))
        alarms_with_bad_evidence += bad

    total = sum(classes.values())
    print(f"## Structured evidence: {total:,} items from {len(results)} alarms\n")
    for c in EVIDENCE_CLASSES:
        if classes[c]:
            print(f"{c:<16}{classes[c]:>7,}  {classes[c] / total:6.1%}")
    print(f"\nalarms with at least one unsupported item: {alarms_with_bad_evidence}/{len(results)}")

    print("\nMost often unsupported (tool, field):")
    for (tool, field), n in fields_wrong.most_common(6):
        print(f"  {n:>4}  {tool} / {field}")

    for c in EVIDENCE_CLASSES[1:]:
        if examples[c]:
            print(f"\nExamples: {c}")
            for call_number, item in examples[c]:
                print(f"  call {call_number}: claimed {json.dumps(item)}")

    flagged = []
    for r in results:
        nums = unsupported_rationale_numbers(r["rationale"], r["tool_log"], inputs.get(r["call_number"], {}), r["score"])
        if nums:
            flagged.append((r, nums))
    print(f"\n## Rationale text (heuristic screen): numbers not found in tool results or alarm details")
    print(f"alarms with at least one: {len(flagged)}/{len(results)} ({len(flagged) / max(len(results), 1):.1%})")
    for r, nums in flagged[: args.examples]:
        print(f"\n  call {r['call_number']}, unsupported numbers {nums}")
        print(f"  rationale: {(r['rationale'] or '')[:300]}")
    print("\nNote: the rationale screen can flag harmless derived figures; read the examples before drawing conclusions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
