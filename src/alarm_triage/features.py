"""Leak-safe history features and the area-history baseline. Standard library only.

Leakage rules:
  * History for an alarm uses only calls received at least `lag_days` BEFORE it.
    The lag stops a call that is still in progress (outcome not yet known) from counting.
  * The alarm's own record and anything later are never visible to its features.
  * Prior rates come from calls before the test period only.
"""
from __future__ import annotations

import csv
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime

LABELED = ("routine", "substantial")
_EPOCH = datetime(1970, 1, 1)


def to_epoch(ts: str | None) -> float | None:
    """ISO timestamp to seconds since 1970 (timezone-naive, deterministic)."""
    if not ts:
        return None
    try:
        return (datetime.fromisoformat(ts.replace("Z", "")) - _EPOCH).total_seconds()
    except ValueError:
        return None


def load_all_calls(path: str) -> list[dict]:
    """Read data/processed/all_calls.csv written by build_golden.py."""
    csv.field_size_limit(10_000_000)
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class HistoryIndex:
    """Per-key (address, station area, ...) time-ordered call history with prefix counts."""

    def __init__(self, calls: list[dict], keys=("address", "neighborhood", "station_area")):
        self.keys = keys
        grouped: dict[tuple[str, str], list[tuple[float, str]]] = defaultdict(list)
        for c in calls:
            ts = to_epoch(c.get("received_dttm"))
            if ts is None:
                continue
            for k in keys:
                v = c.get(k)
                if v:
                    grouped[(k, v)].append((ts, c.get("label", "")))
        self._data: dict[str, dict[str, tuple]] = {k: {} for k in keys}
        for (k, v), items in grouped.items():
            items.sort()
            times = [t for t, _ in items]
            cum_all, cum_lab, cum_sub = [0], [0], [0]
            for _, lab in items:
                cum_all.append(cum_all[-1] + 1)
                cum_lab.append(cum_lab[-1] + (lab in LABELED))
                cum_sub.append(cum_sub[-1] + (lab == "substantial"))
            self._data[k][v] = (times, cum_all, cum_lab, cum_sub)

    def stats(self, key: str, value: str, as_of: float, lag_days: float = 1.0,
              window_days: float = 365.0) -> dict:
        """Counts of earlier calls in [as_of - lag - window, as_of - lag]."""
        entry = self._data.get(key, {}).get(value)
        if entry is None:
            return {"n_all": 0, "n_labeled": 0, "n_substantial": 0}
        times, cum_all, cum_lab, cum_sub = entry
        hi = bisect_right(times, as_of - lag_days * 86400)
        lo = bisect_left(times, as_of - (lag_days + window_days) * 86400)
        if hi <= lo:
            return {"n_all": 0, "n_labeled": 0, "n_substantial": 0}
        return {"n_all": cum_all[hi] - cum_all[lo], "n_labeled": cum_lab[hi] - cum_lab[lo],
                "n_substantial": cum_sub[hi] - cum_sub[lo]}


def prior_rate(calls: list[dict], before_date: str) -> float:
    """Share of `substantial` among labeled calls received before `before_date` (YYYY-MM-DD)."""
    lab = sub = 0
    for c in calls:
        if c.get("label") in LABELED and (c.get("received_dttm") or "")[:10] < before_date:
            lab += 1
            sub += c["label"] == "substantial"
    return sub / lab if lab else 0.0


def smoothed(sub: int, lab: int, parent_rate: float, k: float) -> float:
    """Shrink an observed rate toward its parent rate; k = pseudo-count weight of the parent."""
    return (sub + k * parent_rate) / (lab + k)


def history_score(index: HistoryIndex, rec: dict, prior: float, k: float = 10.0,
                  window_days: float = 730.0, lag_days: float = 1.0) -> float:
    """Baseline B1: address rate, shrunk toward station-area rate, shrunk toward the prior."""
    as_of = to_epoch(rec["received_dttm"])
    st = index.stats("station_area", rec.get("station_area", ""), as_of, lag_days, window_days)
    r_station = smoothed(st["n_substantial"], st["n_labeled"], prior, k)
    ad = index.stats("address", rec.get("address", ""), as_of, lag_days, window_days)
    return smoothed(ad["n_substantial"], ad["n_labeled"], r_station, k)


def time_features(received_dttm: str) -> dict:
    dt = datetime.fromisoformat(received_dttm.replace("Z", ""))
    return {"hour": dt.hour, "weekday": dt.weekday(), "month": dt.month,
            "is_night": dt.hour >= 22 or dt.hour < 6}


def time_cell(received_dttm: str) -> str:
    """Time slot used by baseline B2: 4-hour bucket x weekday/weekend (12 cells)."""
    tf = time_features(received_dttm)
    b = tf["hour"] // 4 * 4
    return f"{b:02d}:00-{b + 3:02d}:59|{'weekend' if tf['weekday'] >= 5 else 'weekday'}"


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def fit_time_effects(calls: list[dict], before_date: str, k: float = 20.0) -> dict:
    """Per time-cell log-odds shift vs the overall rate, from labeled calls before `before_date`."""
    p0 = prior_rate(calls, before_date)
    cells: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for c in calls:
        if c.get("label") in LABELED and (c.get("received_dttm") or "")[:10] < before_date:
            cell = time_cell(c["received_dttm"])
            cells[cell][0] += c["label"] == "substantial"
            cells[cell][1] += 1
    return {cell: {"n": n, "rate": s / n, "delta": _logit(smoothed(s, n, p0, k)) - _logit(p0)}
            for cell, (s, n) in cells.items()}


def b2_score(index: HistoryIndex, rec: dict, prior: float, effects: dict, **kw) -> float:
    """Baseline B2: B1 area-history score plus the time-slot log-odds shift."""
    p = history_score(index, rec, prior, **kw)
    return _logit(p) + effects.get(time_cell(rec["received_dttm"]), {}).get("delta", 0.0)
