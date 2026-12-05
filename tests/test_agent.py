from datetime import datetime, timedelta

import pytest

from alarm_triage.agent import (
    TOOLS, ApiError, TriageContext, check_evidence, run_agent,
)
from alarm_triage.features import HistoryIndex, fit_time_effects, prior_rate

T0 = datetime(2024, 6, 1, 12, 0, 0)


def call_rec(days: float, address: str, label: str) -> dict:
    return {"received_dttm": (T0 + timedelta(days=days)).isoformat(), "address": address,
            "station_area": "S1", "neighborhood": "N", "label": label}


def make_ctx(rec_day=100.0):
    history = [call_rec(0, "A", "substantial"), call_rec(rec_day - 0.5, "A", "substantial"),
               call_rec(rec_day + 20, "A", "substantial"), call_rec(5, "B", "routine")]
    index = HistoryIndex(history)
    rec = {**call_rec(rec_day, "A", "x"), "battalion": "B1", "zipcode": "94102", "box": "1"}
    return TriageContext(index, rec, prior=0.2, effects=fit_time_effects(history, "2030-01-01"))


class Scripted:
    """Fake API: returns canned responses in order and records every payload sent."""

    def __init__(self, *responses):
        self.responses, self.payloads = list(responses), []

    def __call__(self, payload):
        self.payloads.append(payload)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def tool_use(name, inp=None, id_="t1"):
    return {"type": "tool_use", "id": id_, "name": name, "input": inp or {}}


def resp(*blocks, tokens=(100, 20)):
    return {"content": list(blocks), "stop_reason": "tool_use",
            "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1]}}


SUBMIT = tool_use("submit_triage", {
    "probability_substantial": 0.4, "rationale": "Past alarms here were substantial.",
    "evidence": [{"tool": "address_history", "field": "n_substantial", "value": 1}]}, id_="t2")


def test_tool_loop_returns_score_and_logs_tools():
    fake = Scripted(resp(tool_use("address_history")), resp(SUBMIT))
    out = run_agent(make_ctx(), "m", fake)
    assert out["error"] is None and out["score"] == 0.4 and out["turns"] == 2
    assert out["input_tokens"] == 200 and out["output_tokens"] == 40
    assert [e["name"] for e in out["tool_log"]] == ["address_history"]
    # the tool result was sent back to the model
    assert fake.payloads[1]["messages"][-1]["content"][0]["type"] == "tool_result"


def test_history_tool_never_sees_future_or_in_progress_calls():
    ctx = make_ctx(rec_day=100.0)
    out = ctx.run_tool("address_history", {})
    # calls at day 0 only: day 99.5 is inside the 1-day lag, day 120 is in the future
    assert out["n_alarms"] == 1 and out["n_substantial"] == 1


def test_tools_cannot_be_pointed_at_other_places_or_times():
    for tool in TOOLS:
        props = tool["input_schema"]["properties"]
        assert not {"address", "station_area", "date", "as_of", "time"} & set(props)
    ctx = make_ctx()
    # extra arguments the model might try are ignored
    assert ctx.run_tool("address_history", {"address": "B"})["n_alarms"] == 1


def test_window_is_clamped():
    ctx = make_ctx()
    assert ctx.run_tool("address_history", {"window_days": 5})["window_days"] == 90
    assert ctx.run_tool("address_history", {"window_days": 10**6})["window_days"] == 1825
    assert ctx.run_tool("address_history", {"window_days": "bad"})["window_days"] == 730


def test_unknown_tool_does_not_crash():
    assert "error" in make_ctx().run_tool("get_outcome", {})


def test_no_tool_call_is_recorded_as_error_not_crash():
    out = run_agent(make_ctx(), "m", Scripted(resp({"type": "text", "text": "It is probably fine."})))
    assert out["score"] is None and "without calling submit_triage" in out["error"]


def test_api_error_is_captured_without_leaking_anything():
    out = run_agent(make_ctx(), "m", Scripted(ApiError("HTTP 401: invalid x-api-key")))
    assert out["score"] is None and out["error"].startswith("HTTP 401")


def test_missing_probability_is_an_error():
    bad = tool_use("submit_triage", {"rationale": "x", "evidence": []})
    out = run_agent(make_ctx(), "m", Scripted(resp(bad)))
    assert out["score"] is None and "probability" in out["error"]


def test_score_is_clamped_to_unit_interval():
    high = tool_use("submit_triage", {"probability_substantial": 7, "rationale": "x", "evidence": []})
    assert run_agent(make_ctx(), "m", Scripted(resp(high)))["score"] == 1.0


def test_turn_limit():
    fake = Scripted(*[resp(tool_use("time_pattern")) for _ in range(3)])
    out = run_agent(make_ctx(), "m", fake, max_turns=3)
    assert out["score"] is None and "no submit_triage" in out["error"]


@pytest.mark.parametrize("evidence, expected", [
    ([{"tool": "address_history", "field": "n_substantial", "value": 1}], (1, 1)),      # true
    ([{"tool": "address_history", "field": "n_substantial", "value": 9}], (1, 0)),      # invented number
    ([{"tool": "station_area_history", "field": "n_substantial", "value": 1}], (1, 0)),  # tool never called
    ([{"tool": "address_history", "field": "share_substantial", "value": 1.0}], (1, 1)),
    ([{"tool": "address_history", "field": "share_substantial", "value": 0.996}], (1, 1)),  # rounding slack
    (["not a dict", {"tool": "address_history"}], (2, 0)),                               # malformed
    ([], (0, 0)),
])
def test_check_evidence(evidence, expected):
    log = [{"name": "address_history", "input": {}, "output": {"n_substantial": 1, "share_substantial": 1.0}}]
    assert check_evidence(evidence, log) == expected


def test_no_tools_ablation_sends_only_submit_without_evidence_field():
    submit = tool_use("submit_triage", {"probability_substantial": 0.25, "rationale": "Night alarm."})
    fake = Scripted(resp(submit))
    out = run_agent(make_ctx(), "m", fake, tools_enabled=False)
    assert out["score"] == 0.25 and out["tool_log"] == [] and out["turns"] == 1
    sent = fake.payloads[0]
    assert [t["name"] for t in sent["tools"]] == ["submit_triage"]
    assert "evidence" not in sent["tools"][0]["input_schema"]["properties"]
    assert "no history tools" in sent["system"]


def test_check_evidence_normalize_and_enum_matches_tool_fields():
    from alarm_triage.agent import EVIDENCE_FIELDS, AGENT_VERSION
    log = [{"name": "address_history", "input": {}, "output": {"n_alarms": 14}}]
    ev = [{"tool": "address_history", "field": "n_alarms (730d)", "value": 14}]
    assert check_evidence(ev, log) == (1, 0)
    assert check_evidence(ev, log, normalize=True) == (1, 1)
    assert AGENT_VERSION == "v3"
    item = next(t for t in TOOLS if t["name"] == "submit_triage")["input_schema"]["properties"]["evidence"]["items"]
    assert item["properties"]["field"]["enum"] == EVIDENCE_FIELDS
