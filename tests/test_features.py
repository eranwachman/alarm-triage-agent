from datetime import datetime, timedelta

from alarm_triage.features import (
    HistoryIndex, b2_score, fit_time_effects, history_score, prior_rate, smoothed, time_cell, to_epoch,
)
from alarm_triage.metrics import auc, bootstrap_auc_diff, deprioritization_table

T0 = datetime(2024, 1, 1, 12, 0, 0)


def call(days: float, address: str, label: str, station: str = "S1") -> dict:
    return {"received_dttm": (T0 + timedelta(days=days)).isoformat(), "address": address,
            "station_area": station, "neighborhood": "N", "label": label}


def stats(idx, as_of_days, **kw):
    return idx.stats("address", "A", to_epoch((T0 + timedelta(days=as_of_days)).isoformat()), **kw)


def test_history_excludes_own_and_future_calls():
    idx = HistoryIndex([call(0, "A", "substantial"), call(10, "A", "routine"), call(20, "A", "substantial")])
    s = stats(idx, 10)  # scoring the day-10 call
    assert s == {"n_all": 1, "n_labeled": 1, "n_substantial": 1}  # only day 0; not itself, not day 20


def test_lag_excludes_calls_still_in_progress():
    idx = HistoryIndex([call(0, "A", "substantial"), call(9.5, "A", "substantial")])
    s = stats(idx, 10, lag_days=1.0)  # day 9.5 is only 12 hours earlier: inside the lag
    assert s["n_all"] == 1


def test_window_drops_old_calls():
    idx = HistoryIndex([call(0, "A", "substantial"), call(500, "A", "routine")])
    s = stats(idx, 520, window_days=365)
    assert s == {"n_all": 1, "n_labeled": 1, "n_substantial": 0}


def test_excluded_calls_count_for_volume_not_rates():
    idx = HistoryIndex([call(0, "A", "excluded"), call(1, "A", "routine")])
    s = stats(idx, 30)
    assert s["n_all"] == 2 and s["n_labeled"] == 1 and s["n_substantial"] == 0


def test_prior_uses_only_pre_cutoff_calls():
    calls = [call(0, "A", "substantial"), call(1, "A", "routine"), call(900, "A", "substantial")]
    cutoff = (T0 + timedelta(days=100)).date().isoformat()
    assert prior_rate(calls, cutoff) == 0.5


def test_smoothing_shrinks_toward_parent():
    assert smoothed(0, 0, 0.2, 10) == 0.2
    assert smoothed(10, 10, 0.2, 10) == 0.6
    assert abs(smoothed(100, 100, 0.2, 10) - (100 + 2) / 110) < 1e-9


def test_history_score_ranks_hot_address_above_cold():
    past = [call(i, "HOT", "substantial") for i in range(0, 60, 2)] + \
           [call(i, "COLD", "routine") for i in range(1, 60, 2)]
    idx = HistoryIndex(past)
    now = (T0 + timedelta(days=100)).isoformat()
    hot = history_score(idx, {"received_dttm": now, "address": "HOT", "station_area": "S1"}, prior=0.2)
    cold = history_score(idx, {"received_dttm": now, "address": "COLD", "station_area": "S1"}, prior=0.2)
    unseen = history_score(idx, {"received_dttm": now, "address": "NEW", "station_area": "S1"}, prior=0.2)
    assert hot > unseen > cold


def test_auc_perfect_reversed_and_ties():
    assert auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == 1.0
    assert auc([0.9, 0.8, 0.2, 0.1], [0, 0, 1, 1]) == 0.0
    assert auc([0.5, 0.5, 0.5, 0.5], [0, 1, 0, 1]) == 0.5


def test_deprioritization_table():
    scores = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    y = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
    rows = deprioritization_table(scores, y, fractions=(0.2, 0.5))
    assert rows[0]["miss_rate"] == 0.0 and rows[0]["routine_captured"] == 0.4
    assert rows[1]["miss_rate"] == 0.0 and rows[1]["routine_captured"] == 1.0


def test_time_effects_fit_only_before_cutoff_and_shift_in_right_direction():
    night = datetime(2024, 1, 1, 2, 0)   # Monday 02:00 -> "00:00-03:59|weekday"
    noon = datetime(2024, 1, 1, 13, 0)   # Monday 13:00 -> "12:00-15:59|weekday"
    calls = ([{"received_dttm": (night + timedelta(days=i)).isoformat(), "label": "substantial"} for i in range(30)]
             + [{"received_dttm": (noon + timedelta(days=i)).isoformat(), "label": "routine"} for i in range(30)]
             # after the cutoff: must be ignored
             + [{"received_dttm": "2030-06-01T13:00:00", "label": "substantial"} for _ in range(500)])
    effects = fit_time_effects(calls, "2025-01-01")
    assert effects[time_cell(night.isoformat())]["delta"] > 0 > effects[time_cell(noon.isoformat())]["delta"]
    # all 30 noon-slot calls land in the 12-15h cells (weekday + weekend); none of the 500 later ones do
    assert sum(e["n"] for cell, e in effects.items() if cell.startswith("12:00-15:59")) == 30


def test_b2_adds_time_shift_to_history_score():
    idx = HistoryIndex([])
    rec = {"received_dttm": "2024-01-02T02:00:00", "address": "X", "station_area": "S"}
    cell = time_cell(rec["received_dttm"])
    base = b2_score(idx, rec, prior=0.2, effects={})
    shifted = b2_score(idx, rec, prior=0.2, effects={cell: {"delta": 0.7}})
    assert abs((shifted - base) - 0.7) < 1e-9


def test_bootstrap_interval_covers_zero_for_identical_scores_and_is_reproducible():
    y = [0, 1] * 50
    s = [0.1 * (i % 7) for i in range(100)]
    lo, hi = bootstrap_auc_diff(s, s, y, n_boot=200, seed=3)
    assert lo == 0.0 and hi == 0.0
    better = [yy + 0.01 * i for i, yy in enumerate(y)]
    assert bootstrap_auc_diff(better, s, y, n_boot=200, seed=3) == bootstrap_auc_diff(better, s, y, n_boot=200, seed=3)
    assert bootstrap_auc_diff(better, s, y, n_boot=200, seed=3)[0] > 0
