#!/usr/bin/env python3
"""ONE-TIME final evaluation on the held-out TEST golden set. Do not run until dev work is finished.

This is the only script that reads test.jsonl. It runs B1, B2 and the agent exactly once, prints the
report, and writes evals/results/FINAL_test_<model>_<agent version>.json. If that file exists the
script refuses to run again, so the test result cannot be re-rolled until it looks better.

Usage (PowerShell; key set with the hidden prompt, never pasted into chat or files):
    python scripts/run_final_test.py --confirm-final --price-in 0.10 --price-out 0.50
"""
import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.agent import AGENT_VERSION, DEFAULT_MODEL, TriageContext, call_api, run_agent  # noqa: E402
from alarm_triage.features import (  # noqa: E402
    HistoryIndex, b2_score, fit_time_effects, history_score, load_all_calls, prior_rate,
)
from alarm_triage.metrics import auc, bootstrap_auc_diff  # noqa: E402
from alarm_triage.reporting import print_report  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--confirm-final", action="store_true", help="required: acknowledges this is a one-time run")
    ap.add_argument("--processed", default="data/processed/all_calls.csv")
    ap.add_argument("--golden", default="data/golden")
    ap.add_argument("--test-from", default="2025-07-01")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--price-in", type=float, default=None)
    ap.add_argument("--price-out", type=float, default=None)
    args = ap.parse_args()

    final_path = os.path.join("evals", "results", f"FINAL_test_{args.model}_{AGENT_VERSION}.json")
    raw_path = os.path.join("evals", "results", f"FINAL_test_{args.model}_{AGENT_VERSION}.jsonl")
    if os.path.exists(final_path):
        print(f"Refusing to run: {final_path} already exists. The final test is run once; "
              "report that result, whatever it says.")
        return 1
    if not args.confirm_final:
        print("Add --confirm-final to acknowledge this is the one-time held-out test run.")
        return 1
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        print("ANTHROPIC_API_KEY is not set in this window.")
        return 1

    calls = load_all_calls(args.processed)
    index = HistoryIndex(calls)
    prior = prior_rate(calls, args.test_from)
    effects = fit_time_effects(calls, args.test_from)
    with open(os.path.join(args.golden, "test.jsonl"), encoding="utf-8") as f:
        golden = [json.loads(line) for line in f]
    golden_by_id = {g["call_number"]: g for g in golden}

    os.makedirs("evals/results", exist_ok=True)
    results = {}
    if os.path.exists(raw_path):  # resume an interrupted run (no result summary exists yet)
        with open(raw_path, encoding="utf-8") as f:
            results = {r["call_number"]: r for r in map(json.loads, f)}
    todo = [g for g in golden if g["call_number"] not in results]
    print(f"FINAL TEST: {len(results)} already done; running {len(todo)} alarms with {args.model} ({AGENT_VERSION})")
    lock, counter = threading.Lock(), [0]

    def work(g):
        res = run_agent(TriageContext(index, g["inputs"], prior, effects), args.model, lambda p: call_api(p, key))
        res.update({"call_number": g["call_number"], "label": g["label"]})
        with lock:
            with open(raw_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(res) + "\n")
            results[g["call_number"]] = res
            counter[0] += 1
            if counter[0] % 20 == 0 or counter[0] == len(todo):
                print(f"  {counter[0]}/{len(todo)} done", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, todo))

    summary = print_report(f"FINAL TEST: Agent {AGENT_VERSION}, {args.model}, held-out test golden set",
                           results, golden_by_id, index, prior, effects, agent_name=f"Agent {AGENT_VERSION}",
                           price_in=args.price_in, price_out=args.price_out)

    # Baselines on every labeled test-period call (larger sample, no API cost).
    pool_calls = [c for c in calls if c.get("label") in ("routine", "substantial")
                  and (c.get("received_dttm") or "")[:10] >= args.test_from]
    y = [1 if c["label"] == "substantial" else 0 for c in pool_calls]
    s1 = [history_score(index, c, prior) for c in pool_calls]
    s2 = [b2_score(index, c, prior, effects) for c in pool_calls]
    lo, hi = bootstrap_auc_diff(s2, s1, y)
    summary["baselines_full_test_period"] = {
        "n": len(pool_calls), "n_substantial": sum(y), "auc_b1": round(auc(s1, y), 4),
        "auc_b2": round(auc(s2, y), 4), "b2_minus_b1_interval": [round(lo, 4), round(hi, 4)]}
    print(f"\nBaselines on ALL {len(pool_calls):,} labeled test-period calls (natural class mix, "
          f"{sum(y):,} substantial): B1 AUC {summary['baselines_full_test_period']['auc_b1']:.3f}, "
          f"B2 AUC {summary['baselines_full_test_period']['auc_b2']:.3f}")
    summary.update({"model": args.model, "agent_version": AGENT_VERSION, "test_from": args.test_from})
    with open(final_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved {final_path}. This result is final; do not re-run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
