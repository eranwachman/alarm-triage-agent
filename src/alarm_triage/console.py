"""Build the data payload for the static review console (docs/index.html). Standard library only.

Everything shown comes from the saved evaluation: golden test inputs, the one-time agent run, and the
baselines. Nothing is generated or invented here. Outcome labels are included for the evaluation
view only; the UI hides them until the reviewer asks to reveal them.
"""
from __future__ import annotations

import json
import math

from alarm_triage.faithfulness import classify_evidence_item
from alarm_triage.features import b2_score, history_score


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def build_payload(golden: list[dict], results: dict, index, prior: float, effects: dict, summary: dict) -> dict:
    alarms = []
    for g in golden:
        r = results.get(g["call_number"])
        if not r or r.get("score") is None:
            continue
        inp = g["inputs"]
        evidence = []
        for item in r.get("evidence") or []:
            cls = classify_evidence_item(item, r["tool_log"])
            if isinstance(item, dict):
                evidence.append({"tool": item.get("tool"), "field": item.get("field"),
                                 "value": item.get("value"), "check": cls})
        alarms.append({
            "id": g["call_number"],
            "t": inp.get("received_dttm"),
            "addr": inp.get("address"),
            "nb": inp.get("neighborhood"),
            "sa": inp.get("station_area"),
            "bat": inp.get("battalion"),
            "label": g["label"],
            "s": {"b1": round(history_score(index, inp, prior), 8),
                  "b2": round(_sigmoid(b2_score(index, inp, prior, effects)), 8),
                  "ag": round(float(r["score"]), 8)},
            "why": r.get("rationale") or "",
            "ev": evidence,
            "tools": [{"name": e["name"], "out": e["output"]} for e in r["tool_log"]],
        })
    return {"alarms": alarms, "auc": summary.get("auc", {}), "model": summary.get("model"),
            "agent_version": summary.get("agent_version"), "test_from": summary.get("test_from")}


def render(template: str, payload: dict) -> str:
    marker = "/*__PAYLOAD__*/null"
    if marker not in template:
        raise ValueError("template has no payload marker")
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return template.replace(marker, data, 1)
