from pathlib import Path

import pandas as pd

from alarm_triage.data import find_column, load_alarms, normalize_columns

FIXTURE = Path(__file__).parent / "fixtures" / "sample_alarms.csv"


def test_normalize_columns():
    df = normalize_columns(pd.DataFrame(columns=["Call Number", "Received DtTm"]))
    assert list(df.columns) == ["call_number", "received_dttm"]


def test_dedupe_one_row_per_call():
    calls = load_alarms(str(FIXTURE))
    assert len(calls) == 4
    assert calls["call_number"].is_unique


def test_dedupe_keeps_earliest_unit_row():
    calls = load_alarms(str(FIXTURE))
    row = calls[calls["call_number"] == "1001"].iloc[0]
    assert row["unit_id"] == "E01"


def test_find_column():
    df = normalize_columns(pd.read_csv(FIXTURE, dtype=str))
    assert find_column(df, ["nope", "call_final_disposition"]) == "call_final_disposition"
    assert find_column(df, ["nope"]) is None
