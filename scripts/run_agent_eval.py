#!/usr/bin/env python3
"""Run the Claude agent on the DEV golden set and compare it with the baselines.

Setup (PowerShell, current window only; never paste the key into files or chat):
    $env:ANTHROPIC_API_KEY = 'your-key'

Usage:
    python scripts/run_agent_eval.py --limit 10            # smoke test first
    python scripts/run_agent_eval.py                       # all 400 dev alarms
    python scripts/run_agent_eval.py --model claude-sonnet-5-5
    python scripts/run_agent_eval.py --report-only         # recompute the report from saved results
    python scripts/run_agent_eval.py --no-tools            # ablation: no history tools

Results are saved incrementally to evals/results/<model>_<version>_dev.jsonl (v1 runs: <model>_dev.jsonl), so an interrupted run resumes.
This script only reads dev.jsonl. It has no code path for the held-out test set.
Pass --price-in and --price-out (dollars per million tokens, from the Console pricing page)
to include cost in the report; prices are not hard-coded here.
"""
import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from alarm_triage.agent import AGENT_VERSION, DEFAULT_MODEL, TriageContext, call_api, run_agent  # noqa: E402
from alarm_triage.features import HistoryIndex, fit_time_effects, load_all_calls, prior_rate  # noqa: E402
from alarm_triage.reporting import print_report  # noqa: E402


def load_results(path):
    out = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                out[r["call_number"]] = r
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--processed", default="data/processed/all_calls.csv")
    ap.add_argument("--golden", default="data/golden")
    ap.add_argument("--test-from", default="2025-07-01")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--no-tools", action="store_true",
                    help="ablation: the agent sees only the alarm details and has no history tools")
    ap.add_argument("--price-in", type=float, default=None)
    ap.add_argument("--price-out", type=float, default=None)
    args = ap.parse_args()

    calls = load_all_calls(args.processed)
    index = HistoryIndex(calls)
    prior = prior_rate(calls, args.test_from)
    effects = fit_time_effects(calls, args.test_from)
    with open(os.path.join(args.golden, "dev.jsonl"), encoding="utf-8") as f:
        golden = [json.loads(line) for line in f]
    golden_by_id = {g["call_number"]: g for g in golden}

    os.makedirs("evals/results", exist_ok=True)
    # v1 results keep their old file name; v2+ tool runs get the version in the name so runs never mix.
    tag = "_notools" if args.no_tools else (f"_{AGENT_VERSION}" if AGENT_VERSION != "v1" else "")
    path = os.path.join("evals", "results", f"{args.model}{tag}_dev.jsonl")
    results = load_results(path)

    if not args.report_only:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            print("ANTHROPIC_API_KEY is not set in this window.")
            return 1
        todo = [g for g in golden if g["call_number"] not in results]
        if args.limit is not None:
            todo = todo[: max(args.limit - len(results), 0)]
        print(f"{len(results)} already done; running {len(todo)} alarms with {args.model}")
        lock, counter = threading.Lock(), [0]

        def work(g):
            rec = g["inputs"]
            res = run_agent(TriageContext(index, rec, prior, effects), args.model, lambda p: call_api(p, key),
                            tools_enabled=not args.no_tools)
            res.update({"call_number": g["call_number"], "label": g["label"]})
            with lock:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(res) + "\n")
                results[g["call_number"]] = res
                counter[0] += 1
                if counter[0] % 10 == 0 or counter[0] == len(todo):
                    print(f"  {counter[0]}/{len(todo)} done", flush=True)

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(work, todo))

    name = "Agent (no tools)" if args.no_tools else f"Agent {AGENT_VERSION}"
    print_report(f"{name} report: {args.model}, dev golden set", results, golden_by_id, index, prior, effects,
                 agent_name=name, tools=not args.no_tools, price_in=args.price_in, price_out=args.price_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
