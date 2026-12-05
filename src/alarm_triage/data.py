"""Loading and normalizing the DataSF alarm calls export."""
from __future__ import annotations

import re

import pandas as pd


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Lowercase column names and replace non-alphanumerics with underscores."""
    out = df.copy()
    out.columns = [re.sub(r"[^a-z0-9]+", "_", c.strip().lower()).strip("_") for c in out.columns]
    return out


def find_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Return the first candidate column present in df, else None."""
    for c in candidates:
        if c in df.columns:
            return c
    return None


CALL_NUMBER = ["call_number"]
DISPOSITION = ["call_final_disposition", "final_disposition"]
FINAL_PRIORITY = ["final_priority"]
RECEIVED = ["received_dttm", "received_dt_tm", "call_date"]
ADDRESS = ["address"]


def load_alarms(path: str) -> pd.DataFrame:
    """Read a raw export and return one normalized row per call number.

    DataSF stores one row per responding unit. We keep the row with the
    earliest received time for each call; disposition tiebreaks are
    handled later in label building (see docs/label-definition.md).
    """
    df = normalize_columns(pd.read_csv(path, dtype=str))
    call_col = find_column(df, CALL_NUMBER)
    if call_col is None:
        raise ValueError("No call_number column found; check the export.")
    return dedupe_by_call(df, call_col)


def dedupe_by_call(df: pd.DataFrame, call_col: str = "call_number") -> pd.DataFrame:
    recv = find_column(df, RECEIVED)
    if recv is not None:
        df = df.sort_values(recv, kind="stable")
    return df.drop_duplicates(subset=call_col, keep="first").reset_index(drop=True)
