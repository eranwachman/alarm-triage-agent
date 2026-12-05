"""Shared evaluation report used by the dev runner and the one-time final test runner."""
from __future__ import annotations

from alarm_triage.agent import check_evidence
from alarm_triage.features import b2_score, history_score
from alarm_triage.metrics import auc, bootstrap_auc_diff, deprioritization_table


def print_report(title: str, results: dict, golden_by_id: dict, index, prior, effects, *,
                 agent_name: str = "Agent", tools: bool = True, price_in=None, price_out=None) -> dict:
    """Print the comparison and return a summary dict (for saving). Same alarms for every system."""
    ok = [r for r in results.values() if r["score"] is not None and r["call_number"] in golden_by_id]
    failed = [r for r in results.values() if r["score"] is None]
    print(f"\n## {title}\n")
    print(f"alarms scored: {len(ok)}   failed: {len(failed)}")
    for r in failed[:3]:
        print(f"  failure example: {r['error']}")
    if len(ok) < 20:
        print("Too few scored alarms for a comparison.")
        return {"n_scored": len(ok), "n_failed": len(failed)}
    recs = [{**golden_by_id[r["call_number"]]["inputs"], "label": golden_by_id[r["call_number"]]["label"]} for r in ok]
    y = [1 if r["label"] == "substantial" else 0 for r in recs]
    systems = {
        "B1 area history": [history_score(index, r, prior) for r in recs],
        "B2 history + time": [b2_score(index, r, prior, effects) for r in recs],
        agent_name: [r["score"] for r in ok],
    }
    summary = {"n_scored": len(ok), "n_failed": len(failed), "n_substantial": sum(y), "auc": {}, "diff": {}}
    print(f"\nSame {len(ok)} alarms for every system ({sum(y)} substantial, {len(y) - sum(y)} routine). "
          "Balanced sample: judge by AUC and the table, not accuracy.\n")
    print(f"{'system':<20}{'AUC':>8}")
    for name, s in systems.items():
        summary["auc"][name] = round(auc(s, y), 4)
        print(f"{name:<20}{summary['auc'][name]:>8.3f}")
    for base in ("B2 history + time", "B1 area history"):
        lo, hi = bootstrap_auc_diff(systems[agent_name], systems[base], y)
        verdict = "agent better" if lo > 0 else "baseline better" if hi < 0 else "no clear difference"
        summary["diff"][base] = {"lo": round(lo, 4), "hi": round(hi, 4), "verdict": verdict}
        print(f"\n{agent_name} minus {base}: 95% interval [{lo:+.3f}, {hi:+.3f}]  -> {verdict}")

    print("\nIf the lowest-scored share were deprioritized (miss rate / routine captured):")
    print(f"{'':<14}" + "".join(f"{n:>22}" for n in systems))
    tables = {n: deprioritization_table(s, y) for n, s in systems.items()}
    for i, f in enumerate((0.2, 0.3, 0.4, 0.5)):
        print(f"{f:<14.0%}" + "".join(
            f"{tables[n][i]['miss_rate']:>12.1%} / {tables[n][i]['routine_captured']:>5.1%} " for n in systems))
    summary["deprioritization"] = tables

    n = len(ok)
    tin, tout = sum(r["input_tokens"] for r in ok), sum(r["output_tokens"] for r in ok)
    print(f"\nCost and effort per alarm: {tin / n:,.0f} input + {tout / n:,.0f} output tokens, "
          f"{sum(r['turns'] for r in ok) / n:.1f} API turns")
    summary["tokens_in"], summary["tokens_out"] = tin, tout
    if price_in is not None and price_out is not None:
        cost = (tin * price_in + tout * price_out) / 1e6
        summary["cost_usd"] = round(cost, 4)
        print(f"Total cost for {n} alarms: ${cost:.2f}  (${cost / n:.4f} per alarm)")
    else:
        print("(pass --price-in and --price-out to include dollars)")

    if tools:
        stats = {}
        for label, norm in (("strict", False), ("normalized", True)):
            checked = good = full = 0
            for r in ok:
                c, g = check_evidence(r["evidence"], r["tool_log"], normalize=norm)
                checked, good = checked + c, good + g
                full += c > 0 and c == g
            stats[label] = {"items": checked, "supported": good, "alarms_fully_supported": full}
            print(f"Faithfulness ({label}): {good}/{checked} cited items match a real tool result "
                  f"({good / max(checked, 1):.1%}); {full}/{n} alarms fully supported")
        print("  strict = exact field name required; normalized = also accepts labels like 'n_alarms (730d)'.")
        summary["faithfulness"] = stats
        used = sum(1 for r in ok if r["tool_log"])
        print(f"Alarms where the agent used at least one tool: {used}/{n}")
    mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")  # noqa: E731
    print(f"Mean agent score: substantial {mean([r['score'] for r, v in zip(ok, y) if v]):.3f}, "
          f"routine {mean([r['score'] for r, v in zip(ok, y) if not v]):.3f}")
    return summary
