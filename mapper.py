"""
USAF_ORPERS mapper — Oregon OPERF Regular Account

Raw scraper output per record:
  {"date": "YYYY-MM", "rows": {
      "PUBEQUITY":  {"level": float|None, "actual": float|None, "target": float|None},
      "PRIVEQUITY": {...},
      "TOTEQUITY":  {...},
      "OPPORT":     {...},
      "BONDS":      {...},
      "RISKPARITY": {...},
      "REALESTATE": {...},
      "REALASSETS": {...},
      "DIVSTRAT":   {...},
      "CASH":       {...},
      "TOTAL":      {"level": float|None, "actual": None, "target": None},
  }}

Output: 33 value columns (> 20 → loaded from headers.json).
Column groups (each covering the same 11 asset classes in order):
  cols  1-11: LEVEL ($ Thousands)
  cols 12-22: ACTUAL ALLOCATION (%)
  cols 23-33: TARGET ALLOCATION (%)

Asset class order within each group:
  PUBEQUITY, PRIVEQUITY, TOTEQUITY, OPPORT, BONDS, RISKPARITY,
  REALESTATE, REALASSETS, DIVSTRAT, CASH, TOTAL

RISKPARITY: NaN in current reports (removed from OPERF portfolio before 2023-11).
TOTAL actual/target: always NaN (per source).
"""

import json
import os

import pandas as pd

with open(os.path.join(os.path.dirname(__file__), "headers.json")) as _f:
    COLUMN_HEADERS = json.load(_f)

# (internal_key, metric, output_col_index)  — 1-based, matching COLUMN_HEADERS
_COL_MAP = [
    ("PUBEQUITY",  "level",  1),
    ("PRIVEQUITY", "level",  2),
    ("TOTEQUITY",  "level",  3),
    ("OPPORT",     "level",  4),
    ("BONDS",      "level",  5),
    ("RISKPARITY", "level",  6),
    ("REALESTATE", "level",  7),
    ("REALASSETS", "level",  8),
    ("DIVSTRAT",   "level",  9),
    ("CASH",       "level", 10),
    ("TOTAL",      "level", 11),
    ("PUBEQUITY",  "actual", 12),
    ("PRIVEQUITY", "actual", 13),
    ("TOTEQUITY",  "actual", 14),
    ("OPPORT",     "actual", 15),
    ("BONDS",      "actual", 16),
    ("RISKPARITY", "actual", 17),
    ("REALESTATE", "actual", 18),
    ("REALASSETS", "actual", 19),
    ("DIVSTRAT",   "actual", 20),
    ("CASH",       "actual", 21),
    ("TOTAL",      "actual", 22),
    ("PUBEQUITY",  "target", 23),
    ("PRIVEQUITY", "target", 24),
    ("TOTEQUITY",  "target", 25),
    ("OPPORT",     "target", 26),
    ("BONDS",      "target", 27),
    ("RISKPARITY", "target", 28),
    ("REALESTATE", "target", 29),
    ("REALASSETS", "target", 30),
    ("DIVSTRAT",   "target", 31),
    ("CASH",       "target", 32),
    ("TOTAL",      "target", 33),
]


def _record_to_row(record: dict) -> list:
    """Convert one scraped record to a 34-element output row [date, v1, ..., v33]."""
    row = [record["date"]] + [None] * 33
    for key, metric, col_idx in _COL_MAP:
        entry = record.get("rows", {}).get(key, {})
        row[col_idx] = entry.get(metric)
    return row


def map_to_output(scraped: dict, existing_path: str = None) -> pd.DataFrame:
    """
    Merge new scraped records into existing history.

    existing_path: path to existing DATA xlsx (rows 0/1 = headers, row 2+ = data).
                   If None, starts with empty history.
    Returns DataFrame with 2 header rows followed by merged, date-sorted data rows.
    """
    existing_rows = {}

    if existing_path and os.path.exists(existing_path):
        ex = pd.read_excel(existing_path, header=None)
        for _, r in ex.iloc[2:].iterrows():
            date_val = str(r.iloc[0]) if pd.notna(r.iloc[0]) else None
            if date_val:
                existing_rows[date_val] = list(r)
        print(f"[mapper] Loaded {len(existing_rows)} existing rows from {existing_path}")

    for record in scraped.get("records", []):
        row = _record_to_row(record)
        existing_rows[record["date"]] = row
        print(f"[mapper] Mapped {record['date']}")

    sorted_rows = [existing_rows[d] for d in sorted(existing_rows)]
    all_rows = (
        [COLUMN_HEADERS["codes"], COLUMN_HEADERS["descriptions"]]
        + sorted_rows
    )
    return pd.DataFrame(all_rows)


def build_metadata_rows() -> list:
    codes = COLUMN_HEADERS["codes"][1:]
    descs = COLUMN_HEADERS["descriptions"][1:]
    rows = []
    for code, desc in zip(codes, descs):
        unit = "$ Thousands" if ".LEVEL." in code else "%"
        rows.append({
            "CODE":              code,
            "DESCRIPTION":       desc,
            "FREQUENCY":         "Monthly",
            "UNIT":              unit,
            "SOURCE_NAME":       "Oregon State Treasury",
            "SOURCE_URL":        PAGE_URL,
            "DATASET":           "USAF_ORPERS",
            "NEXT_RELEASE_DATE": "",
        })
    return rows


PAGE_URL = "https://www.oregon.gov/treasury/invested-for-oregon/pages/performance-holdings.aspx"
