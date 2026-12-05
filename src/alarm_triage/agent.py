"""Claude triage agent over the raw HTTP API. Standard library only.

Design rules:
  * The agent sees only alarm-time inputs, plus tools that read HISTORY for THIS alarm.
    The tools take no address or date arguments, so the agent cannot look up other places
    or later times; history is always limited to calls at least one day before this alarm.
  * Every tool call and result is logged so claims can be checked afterwards.
  * The API key is read from the ANTHROPIC_API_KEY environment variable by the caller and is
    never written to logs, results, or error messages.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from alarm_triage.faithfulness import strip_label
from alarm_triage.features import HistoryIndex, time_cell, to_epoch

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-haiku-5-5"
LAG_DAYS = 1.0
# v1: first dev run. v2: evidence `field` constrained to exact tool field names (see decision log 008). v3: time-slot labels read "00:00-03:59" instead of "00-03h" (decision log 010).
AGENT_VERSION = "v3"
# Exact numeric field names the tools return; the only values allowed in `evidence.field`.
EVIDENCE_FIELDS = ["window_days", "n_alarms", "n_with_clear_outcome", "n_substantial", "share_substantial",
                   "n_alarms_in_slot", "share_substantial_in_slot", "overall_share_substantial"]

SYSTEM_PROMPT = """You are an alarm triage assistant for an operations center, working on historical public fire-alarm activations.

Estimate the probability that this alarm will turn out to need a SUBSTANTIAL response: a long stay on scene (30+ minutes) or an enlarged response (5+ units). The alternative, ROUTINE, means no unit reached the scene, or a short stay (6 minutes or less) with a standard response. Across clear-cut alarms, about 19% are substantial. You do not know this alarm's outcome.

Use the tools to look at history for THIS alarm's address, its station area, and the time-of-day pattern. Call the ones you need, then call submit_triage exactly once.

Rules:
- Base every claim on tool results. Do not rely on outside knowledge or stereotypes about specific places or neighborhoods.
- In `evidence`, cite the specific numbers you relied on, exactly as the tools returned them. Set `field` to the exact field name a tool returned (for example `share_substantial`), with nothing added; describe windows and time slots in the rationale instead.
- If history is thin or missing, stay close to the overall share rather than guessing.
- A human operator makes the final decision; your job is to rank and explain."""

_WINDOW = {"window_days": {"type": "integer", "description": "Look-back window in days (90 to 1825). Default 730."}}

TOOLS = [
    {"name": "address_history",
     "description": "Earlier alarms at THIS alarm's address (intersection-level): how many, and what share needed a substantial response. Excludes the most recent day.",
     "input_schema": {"type": "object", "properties": _WINDOW, "required": []}},
    {"name": "station_area_history",
     "description": "Earlier alarms in THIS alarm's fire station area: how many, and what share needed a substantial response. Excludes the most recent day.",
     "input_schema": {"type": "object", "properties": _WINDOW, "required": []}},
    {"name": "time_pattern",
     "description": "How often alarms in this alarm's time slot (4-hour bucket, weekday or weekend) needed a substantial response, versus the overall share. Based on alarms before the test period.",
     "input_schema": {"type": "object", "properties": {}, "required": []}},
    {"name": "submit_triage",
     "description": "Submit the final triage. Call exactly once, after gathering evidence.",
     "input_schema": {
         "type": "object",
         "properties": {
             "probability_substantial": {"type": "number", "description": "0 to 1, under the natural base rate of about 0.19"},
             "rationale": {"type": "string", "description": "At most 60 words, for the operator"},
             "evidence": {
                 "type": "array",
                 "items": {"type": "object",
                           "properties": {"tool": {"type": "string", "enum": ["address_history", "station_area_history", "time_pattern"]},
                                          "field": {"type": "string", "enum": EVIDENCE_FIELDS},
                                          "value": {"type": "number"}},
                           "required": ["tool", "field", "value"]}},
         },
         "required": ["probability_substantial", "rationale", "evidence"]}},
]


NO_TOOLS_PROMPT = """You are an alarm triage assistant for an operations center, working on historical public fire-alarm activations.

Estimate the probability that this alarm will turn out to need a SUBSTANTIAL response: a long stay on scene (30+ minutes) or an enlarged response (5+ units). The alternative, ROUTINE, means no unit reached the scene, or a short stay (6 minutes or less) with a standard response. Across clear-cut alarms, about 19% are substantial. You do not know this alarm's outcome.

You have no history tools in this run. Judge from the alarm details alone (time and place). Do not rely on stereotypes about specific places or neighborhoods; if the details tell you little, stay close to the overall share. Call submit_triage exactly once."""


def _submit_without_evidence() -> dict:
    submit = json.loads(json.dumps(TOOLS[-1]))
    submit["input_schema"]["properties"].pop("evidence")
    submit["input_schema"]["required"] = ["probability_substantial", "rationale"]
    return submit


SUBMIT_NO_TOOLS = _submit_without_evidence()


class ApiError(RuntimeError):
    pass


def call_api(payload: dict, api_key: str, timeout: float = 120.0, retries: int = 5) -> dict:
    """POST to the Messages API with retries on transient errors. Never logs the key."""
    data = json.dumps(payload).encode("utf-8")
    headers = {"x-api-key": api_key, "anthropic-version": API_VERSION, "content-type": "application/json"}
    delay, last = 2.0, "unknown error"
    for attempt in range(retries):
        req = urllib.request.Request(API_URL, data=data, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:300]}"
            if e.code in (408, 429, 500, 502, 503, 504, 529) and attempt < retries - 1:
                time.sleep(delay)
                delay *= 2
                continue
            raise ApiError(last) from None
        except (urllib.error.URLError, TimeoutError) as e:
            last = f"network error: {e}"
            if attempt < retries - 1:
                time.sleep(delay)
                delay *= 2
                continue
            raise ApiError(last) from None
    raise ApiError(last)


class TriageContext:
    """Everything the tools may read for ONE alarm. History is anchored to this alarm's time."""

    def __init__(self, index: HistoryIndex, rec: dict, prior: float, effects: dict):
        self.index, self.rec, self.prior, self.effects = index, rec, prior, effects
        self.as_of = to_epoch(rec["received_dttm"])

    def _history(self, key: str, window_days: int) -> dict:
        s = self.index.stats(key, self.rec.get(key, ""), self.as_of, lag_days=LAG_DAYS, window_days=window_days)
        lab = s["n_labeled"]
        return {"window_days": window_days, "n_alarms": s["n_all"], "n_with_clear_outcome": lab,
                "n_substantial": s["n_substantial"],
                "share_substantial": round(s["n_substantial"] / lab, 3) if lab else None}

    def run_tool(self, name: str, args: dict | None) -> dict:
        args = args or {}
        try:
            window = min(max(int(args.get("window_days", 730)), 90), 1825)
        except (TypeError, ValueError):
            window = 730
        if name == "address_history":
            return self._history("address", window)
        if name == "station_area_history":
            return self._history("station_area", window)
        if name == "time_pattern":
            cell = time_cell(self.rec["received_dttm"])
            e = self.effects.get(cell)
            return {"time_slot": cell, "n_alarms_in_slot": e["n"] if e else 0,
                    "share_substantial_in_slot": round(e["rate"], 3) if e else None,
                    "overall_share_substantial": round(self.prior, 3)}
        return {"error": f"unknown tool {name}"}


def check_evidence(evidence, tool_log: list[dict], normalize: bool = False) -> tuple[int, int]:
    """(items checked, items that match a value some tool actually returned in this run).

    normalize=True also accepts a field label with a trailing annotation such as "n_alarms (730d)".
    """
    checked = ok = 0
    for item in evidence or []:
        checked += 1
        if not isinstance(item, dict):
            continue
        tool, field, value = item.get("tool"), item.get("field"), item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        fields = [field] + ([strip_label(field)] if normalize else [])
        for entry in tool_log:
            if entry["name"] != tool:
                continue
            if any(isinstance(entry["output"].get(f), (int, float)) and not isinstance(entry["output"].get(f), bool)
                   and abs(entry["output"][f] - value) <= 0.005 + 1e-9 for f in fields):
                ok += 1
                break
    return checked, ok


def _alarm_text(rec: dict) -> str:
    fields = ("received_dttm", "address", "neighborhood", "station_area", "battalion", "zipcode", "box")
    return "New alarm activation:\n" + json.dumps({k: rec.get(k) for k in fields}, indent=2)


def run_agent(ctx: TriageContext, model: str, call, max_turns: int = 6, tools_enabled: bool = True) -> dict:
    """Run the tool loop for one alarm. `call(payload) -> response dict` is injected (real or fake).

    tools_enabled=False is the ablation: the agent sees the alarm details only and may only submit.
    """
    system = SYSTEM_PROMPT if tools_enabled else NO_TOOLS_PROMPT
    tools = TOOLS if tools_enabled else [SUBMIT_NO_TOOLS]
    messages = [{"role": "user", "content": _alarm_text(ctx.rec)}]
    tool_log: list[dict] = []
    result = {"agent_version": AGENT_VERSION if tools_enabled else "notools",
              "score": None, "rationale": None, "evidence": [], "error": None,
              "input_tokens": 0, "output_tokens": 0, "turns": 0, "tool_log": tool_log}
    try:
        for _ in range(max_turns):
            resp = call({"model": model, "max_tokens": 1024, "system": system,
                         "tools": tools, "messages": list(messages)})
            result["turns"] += 1
            usage = resp.get("usage", {})
            result["input_tokens"] += usage.get("input_tokens", 0)
            result["output_tokens"] += usage.get("output_tokens", 0)
            blocks = resp.get("content", [])
            messages.append({"role": "assistant", "content": blocks})
            uses = [b for b in blocks if b.get("type") == "tool_use"]
            if not uses:
                result["error"] = "model stopped without calling submit_triage"
                return result
            tool_results = []
            for u in uses:
                if u["name"] == "submit_triage":
                    inp = u.get("input", {})
                    p = inp.get("probability_substantial")
                    if isinstance(p, bool) or not isinstance(p, (int, float)):
                        result["error"] = "submit_triage had no numeric probability"
                        return result
                    result["score"] = min(max(float(p), 0.0), 1.0)
                    result["rationale"] = inp.get("rationale")
                    result["evidence"] = inp.get("evidence", [])
                    return result
                out = ctx.run_tool(u["name"], u.get("input"))
                tool_log.append({"name": u["name"], "input": u.get("input", {}), "output": out})
                tool_results.append({"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(out)})
            messages.append({"role": "user", "content": tool_results})
        result["error"] = f"no submit_triage after {max_turns} turns"
    except ApiError as e:
        result["error"] = str(e)
    return result
