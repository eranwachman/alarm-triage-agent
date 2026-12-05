"""Faithfulness analysis: do the agent's explanations match what the tools actually returned?

Two layers:
  1. Structured evidence items (tool, field, value) are classified exactly. A field label with a
     trailing annotation, such as "n_alarms (730d)", is reported as its own class
     (`label_annotated`) when the value is right, so strict and cleaned-up rates can both be shown.
  2. Numbers written in the free-text rationale are checked heuristically against tool outputs,
     the alarm's own details, the agent's own submitted estimate, and simple differences between
     tool counts. This is a screen, not a proof: it can flag harmless derived figures and cannot
     judge whether a sentence's meaning is correct.
"""
from __future__ import annotations

import re

EVIDENCE_CLASSES = ("supported", "label_annotated", "near_miss", "percent_scale", "wrong_value",
                    "unknown_field", "tool_not_called", "malformed")

_ANNOTATION = re.compile(r"\s*\([^)]*\)\s*$")
_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_EPS = 1e-9  # guard against floating-point noise exactly at a threshold


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def strip_label(field):
    """'n_alarms (730d)' -> 'n_alarms'. Non-strings are returned unchanged."""
    return _ANNOTATION.sub("", field) if isinstance(field, str) else field


def classify_evidence_item(item, tool_log: list[dict]) -> str:
    if not isinstance(item, dict) or not {"tool", "field", "value"} <= set(item) or not _is_num(item["value"]):
        return "malformed"
    entries = [e for e in tool_log if e["name"] == item["tool"]]
    if not entries:
        return "tool_not_called"

    def values_for(field):
        return [e["output"][field] for e in entries if _is_num(e["output"].get(field))]

    actual, annotated = values_for(item["field"]), False
    if not actual:
        clean = strip_label(item["field"])
        if clean != item["field"]:
            actual, annotated = values_for(clean), True
    if not actual:
        return "unknown_field"

    claimed = item["value"]
    best = min(abs(a - claimed) for a in actual)
    if best <= 0.005 + _EPS:
        return "label_annotated" if annotated else "supported"
    if any(abs(a * 100 - claimed) <= 0.55 + _EPS for a in actual):
        return "percent_scale"  # right number, written as a percentage where a fraction was returned
    if best <= 0.02 + _EPS:
        return "near_miss"
    return "wrong_value"


def _flatten_numbers(obj) -> list[float]:
    if _is_num(obj):
        return [float(obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _flatten_numbers(v)]
    if isinstance(obj, (list, tuple)):
        return [n for v in obj for n in _flatten_numbers(v)]
    if isinstance(obj, str):
        return [float(t.replace(",", "")) for t in _NUMBER.findall(obj)]
    return []


def unsupported_rationale_numbers(rationale: str | None, tool_log: list[dict], alarm_inputs: dict,
                                  score: float | None = None) -> list[str]:
    """Numbers in the rationale found in no tool output, alarm detail, own estimate, or simple derivation."""
    allowed: list[float] = []
    for entry in tool_log:
        out = entry["output"]
        allowed += _flatten_numbers(out) + _flatten_numbers(entry.get("input", {}))
        if _is_num(out.get("n_alarms")) and _is_num(out.get("n_with_clear_outcome")):
            allowed.append(out["n_alarms"] - out["n_with_clear_outcome"])  # alarms without a clear outcome
    allowed += _flatten_numbers(alarm_inputs)
    if _is_num(score):
        allowed.append(float(score))  # the agent's own submitted estimate, e.g. "about 0.4" or "40%"
    allowed += [a / 365 for a in allowed if a >= 365]  # a 730-day window may be called "2 years"
    out = []
    for tok in _NUMBER.findall(rationale or ""):
        x = float(tok.replace(",", ""))
        if any(abs(x - a) <= 0.005 + _EPS or abs(x - 100 * a) <= 0.55 + _EPS for a in allowed):
            continue
        out.append(tok)
    return out
