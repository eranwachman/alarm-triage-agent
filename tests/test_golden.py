import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from alarm_triage.golden import INPUT_FIELDS, OUTCOME_FIELDS, build, parse_point

TEST_FROM = "2025-07-01"
RAW_COLUMNS = [
    "call_number", "unit_id", "received_dttm", "on_scene_dttm", "available_dttm",
    "call_final_disposition", "address", "neighborhoods_analysis_boundaries", "station_area",
    "battalion", "zipcode_of_incident", "box", "fire_prevention_district", "supervisor_district",
    "case_location", "final_priority", "number_of_alarms", "unit_type",
]


def _make_raw(path: Path, n_calls: int = 600) -> None:
    """Synthetic export in the DataSF unit-per-row shape: mixed outcomes, dates 2024-2026."""
    rng = random.Random(7)
    start = datetime(2024, 1, 1)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=RAW_COLUMNS)
        w.writeheader()
        for i in range(n_calls):
            received = start + timedelta(hours=i * 24 * 900 / n_calls / 1.0)
            kind = rng.choice(["cancelled", "short", "middle", "long", "big"])
            n_units = 6 if kind == "big" else 3
            for u in range(n_units):
                on_scene = avail = ""
                if kind != "cancelled":
                    minutes = {"short": 4, "middle": 12, "long": 40, "big": 15}[kind]
                    t0 = received + timedelta(minutes=6)
                    on_scene = t0.isoformat()
                    avail = (t0 + timedelta(minutes=minutes)).isoformat()
                w.writerow({
                    "call_number": str(1000 + i), "unit_id": f"U{u}", "received_dttm": received.isoformat(),
                    "on_scene_dttm": on_scene, "available_dttm": avail,
                    "call_final_disposition": "Fire", "address": f"BLOCK {i % 40} ST",
                    "neighborhoods_analysis_boundaries": "Tenderloin", "station_area": "03",
                    "battalion": "B02", "zipcode_of_incident": "94102", "box": "1234",
                    "fire_prevention_district": "2", "supervisor_district": "5",
                    "case_location": "{'type': 'Point', 'coordinates': [-122.41, 37.78]}",
                    "final_priority": "3", "number_of_alarms": "1", "unit_type": "ENGINE",
                })


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("golden")
    raw = tmp / "raw.csv"
    _make_raw(raw)
    out = tmp / "out"
    text = build(raw, out, test_from=TEST_FROM, dev_n=40, test_n=20, seed=1)
    return out, text


def _read(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def test_no_outcome_leakage_in_inputs(built):
    out, _ = built
    for split in ("dev", "test"):
        for rec in _read(out / "golden" / f"{split}.jsonl"):
            assert set(rec["inputs"]) == set(INPUT_FIELDS)
            assert not set(rec["inputs"]) & set(OUTCOME_FIELDS)
            assert set(rec) == {"call_number", "inputs", "label"}


def test_outcomes_only_in_audit_file(built):
    out, _ = built
    audit = _read(out / "golden" / "audit_outcomes.jsonl")
    assert audit and all(set(OUTCOME_FIELDS) <= set(a) for a in audit)


def test_time_split_has_no_overlap_in_time(built):
    out, _ = built
    dev = _read(out / "golden" / "dev.jsonl")
    test = _read(out / "golden" / "test.jsonl")
    assert all(r["inputs"]["received_dttm"][:10] < TEST_FROM for r in dev)
    assert all(r["inputs"]["received_dttm"][:10] >= TEST_FROM for r in test)
    assert not {r["call_number"] for r in dev} & {r["call_number"] for r in test}


def test_sets_are_balanced_and_exclude_ambiguous(built):
    out, _ = built
    for split, n in (("dev", 40), ("test", 20)):
        labels = [r["label"] for r in _read(out / "golden" / f"{split}.jsonl")]
        assert set(labels) <= {"routine", "substantial"}
        assert labels.count("routine") == n // 2
        assert labels.count("substantial") == n // 2


def test_all_calls_file_has_every_label(built):
    out, text = built
    rows = list(csv.DictReader(open(out / "processed" / "all_calls.csv", encoding="utf-8")))
    assert {r["label"] for r in rows} == {"routine", "substantial", "excluded"}
    assert "Label x official disposition" in text


def test_parse_point():
    assert parse_point("{'type': 'Point', 'coordinates': [-122.4194, 37.7749]}") == (37.7749, -122.4194)
    assert parse_point('{"type": "Point", "coordinates": [-122.4, 37.8]}') == (37.8, -122.4)
    assert parse_point("") == (None, None)
    assert parse_point("not a point") == (None, None)


def test_dev_sample_unchanged_by_test_size():
    import random
    from alarm_triage.golden import split_and_sample
    rng = random.Random(1)
    recs = [{"call_number": str(i), "received_dttm": f"{2023 + (i % 3)}-0{1 + i % 9}-15T10:00:00",
             "label": "substantial" if i % 2 else "routine"} for i in range(600)]
    a = split_and_sample(recs, "2025-01-01", 40, 20, 42)[1]["dev"]
    b = split_and_sample(recs, "2025-01-01", 40, 40, 42)[1]["dev"]
    assert [r["call_number"] for r in a] == [r["call_number"] for r in b]
