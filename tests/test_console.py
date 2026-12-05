import json

import pytest

from alarm_triage.console import build_payload, render
from alarm_triage.features import HistoryIndex, fit_time_effects, prior_rate

CALLS = [{"call_number": str(i), "received_dttm": f"2024-0{1 + i % 9}-10T1{i % 10}:00:00", "address": "A/B",
          "neighborhood": "N", "station_area": "01", "label": "substantial" if i % 3 == 0 else "routine"}
         for i in range(60)]


def _fixture():
    inp = {"received_dttm": "2025-08-01T03:36:00", "address": "A/B", "neighborhood": "N", "station_area": "01",
           "battalion": "B01"}
    golden = [{"call_number": "x1", "label": "substantial", "inputs": inp}]
    log = [{"name": "address_history", "input": {}, "output": {"n_alarms": 14, "share_substantial": 0.25}}]
    results = {"x1": {"score": 0.3, "rationale": "r", "tool_log": log,
                      "evidence": [{"tool": "address_history", "field": "n_alarms", "value": 14},
                                   {"tool": "address_history", "field": "n_alarms", "value": 99}]}}
    return golden, results


def test_payload_has_scores_checks_and_no_outcome_in_scores():
    golden, results = _fixture()
    p = build_payload(golden, results, HistoryIndex(CALLS), prior_rate(CALLS, "2025-01-01"),
                      fit_time_effects(CALLS, "2025-01-01"), {"auc": {"B1 area history": 0.66}})
    a = p["alarms"][0]
    assert set(a["s"]) == {"b1", "b2", "ag"} and all(0 <= v <= 1 for v in a["s"].values())
    assert [e["check"] for e in a["ev"]] == ["supported", "wrong_value"]
    assert a["label"] == "substantial"


def test_render_embeds_json_and_escapes_script_close():
    out = render("x /*__PAYLOAD__*/null y", {"why": "</script><b>"})
    assert "</script>" not in out.split("x ", 1)[1]
    assert json.loads(out[2:-2].replace("<\\/", "</"))["why"] == "</script><b>"
    with pytest.raises(ValueError):
        render("no marker", {})
