import pytest

from alarm_triage.faithfulness import classify_evidence_item, unsupported_rationale_numbers

LOG = [{"name": "address_history", "input": {"window_days": 730},
        "output": {"window_days": 730, "n_alarms": 14, "n_with_clear_outcome": 12,
                   "n_substantial": 3, "share_substantial": 0.25}}]


@pytest.mark.parametrize("item, expected", [
    ({"tool": "address_history", "field": "n_substantial", "value": 3}, "supported"),
    ({"tool": "address_history", "field": "share_substantial", "value": 0.25}, "supported"),
    ({"tool": "address_history", "field": "share_substantial", "value": 25}, "percent_scale"),
    ({"tool": "address_history", "field": "share_substantial", "value": 0.27}, "near_miss"),
    ({"tool": "address_history", "field": "n_alarms", "value": 20}, "wrong_value"),
    ({"tool": "address_history", "field": "n_fires", "value": 3}, "unknown_field"),
    ({"tool": "time_pattern", "field": "n_alarms_in_slot", "value": 5}, "tool_not_called"),
    ({"tool": "address_history", "field": "n_alarms"}, "malformed"),
    ({"tool": "address_history", "field": "n_alarms", "value": "14"}, "malformed"),
    ("n_alarms=14", "malformed"),
])
def test_classify_evidence_item(item, expected):
    assert classify_evidence_item(item, LOG) == expected


def test_rationale_numbers_supported_by_tools_alarm_details_and_derivations():
    inputs = {"received_dttm": "2024-06-01T02:00:00", "address": "EDDY ST/MASON ST"}
    ok = "14 alarms in 2 years at this block; 3 were substantial (25%), and it is 02:00 on a Saturday."
    assert unsupported_rationale_numbers(ok, LOG, inputs) == []


def test_rationale_numbers_flags_invented_figures():
    inputs = {"received_dttm": "2024-06-01T02:00:00"}
    bad = "This address had 9 substantial alarms, about 64% of all calls."
    assert unsupported_rationale_numbers(bad, LOG, inputs) == ["9", "64"]


def test_rationale_none_is_safe():
    assert unsupported_rationale_numbers(None, LOG, {}) == []


def test_label_annotated_is_its_own_class_and_wrong_value_still_caught():
    ann = {"tool": "address_history", "field": "n_alarms (730d)", "value": 14}
    assert classify_evidence_item(ann, LOG) == "label_annotated"
    assert classify_evidence_item({**ann, "value": 99}, LOG) == "wrong_value"


def test_thousands_separator_and_derived_numbers_not_flagged():
    log = [{"name": "station_area_history", "input": {},
            "output": {"n_alarms": 1072, "n_with_clear_outcome": 1000, "share_substantial": 0.2}}]
    text = "1,072 alarms, 72 without a clear outcome, and my estimate of 0.4."
    assert unsupported_rationale_numbers(text, log, {}, score=0.4) == []
    assert unsupported_rationale_numbers("0.4", log, {}) == ["0.4"]
