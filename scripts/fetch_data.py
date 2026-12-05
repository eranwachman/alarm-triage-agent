#!/usr/bin/env python3
"""Download Alarms calls from the DataSF Fire Calls for Service dataset (nuek-vuh3).

Usage:
    python scripts/fetch_data.py --since 2018-01-01 --out data/raw/alarms.csv

Optional: set SODA_APP_TOKEN in your environment for higher rate limits.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.parse
import urllib.request

BASE_URL = "https://data.sfgov.org/resource/nuek-vuh3.json"
PAGE_SIZE = 50_000


def fetch_page(where: str, offset: int, token: str | None) -> list[dict]:
    params = {
        "$where": where,
        "$limit": str(PAGE_SIZE),
        "$offset": str(offset),
        "$order": ":id",
    }
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url)
    if token:
        req.add_header("X-App-Token", token)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.load(resp)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", default="2018-01-01", help="earliest call date (YYYY-MM-DD)")
    ap.add_argument("--out", default="data/raw/alarms.csv")
    ap.add_argument("--call-type", default="Alarms")
    args = ap.parse_args()

    token = os.environ.get("SODA_APP_TOKEN")
    where = f"call_type = '{args.call_type}' AND call_date >= '{args.since}T00:00:00'"

    rows: list[dict] = []
    offset = 0
    while True:
        page = fetch_page(where, offset, token)
        rows.extend(page)
        print(f"fetched {len(rows)} rows", file=sys.stderr)
        if len(page) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        time.sleep(0.5)  # be polite

    if not rows:
        print("No rows returned. Check the field names against the dataset page.", file=sys.stderr)
        return 1

    fields = sorted({k for r in rows for k in r})
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
