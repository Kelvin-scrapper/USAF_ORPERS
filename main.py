"""
USAF_ORPERS main — Oregon OPERF Regular Account pipeline

Scrapes the latest monthly OPERF PDF from Oregon State Treasury,
extracts the Regular Account asset allocation table, and appends to history.

Output (relative to USAF_ORPERS/):
  output/USAF_ORPERS_DATA_YYYYMMDD.xlsx
  output/USAF_ORPERS_META_YYYYMMDD.xlsx
  output/USAF_ORPERS_YYYYMMDD.ZIP

Usage:
  cd USAF_ORPERS
  python main.py                            # fetch latest + append
  python main.py --seed PATH/TO/REF.xlsx   # seed history from reference template
  python main.py --all                      # backfill from --start-year onwards
  python main.py --all --start-year 2023
"""

import argparse
import glob
import os
import sys
import zipfile
from datetime import date, timedelta

import openpyxl
import pandas as pd

import mapper
import scraper

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUTPUT_DIR    = "output"
DOWNLOADS_DIR = "downloads"
OUTPUT_PREFIX = "USAF_ORPERS"


def _datestamp() -> str:
    return date.today().strftime("%Y%m%d")


def _apply_number_format(filepath: str) -> None:
    wb = openpyxl.load_workbook(filepath)
    ws = wb.active
    for row in ws.iter_rows(min_row=3, min_col=2):
        for cell in row:
            if isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0.##"
    wb.save(filepath)


def _find_existing_data() -> str | None:
    pattern = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_DATA_*.xlsx")
    files = sorted(glob.glob(pattern))
    return files[-1] if files else None


def _save_data(df: pd.DataFrame, datestamp: str) -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    filepath = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_DATA_{datestamp}.xlsx")
    df.to_excel(filepath, index=False, header=False)
    _apply_number_format(filepath)
    print(f"[main] DATA saved: {filepath}")
    return filepath


def _save_metadata(datestamp: str) -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    filepath = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_META_{datestamp}.xlsx")

    next_day = date.today() + timedelta(days=1)
    while next_day.weekday() >= 5:
        next_day += timedelta(days=1)
    next_release = next_day.strftime("%Y-%m-%dT08:00:00")

    rows = mapper.build_metadata_rows()
    for row in rows:
        row["NEXT_RELEASE_DATE"] = next_release
    pd.DataFrame(rows).to_excel(filepath, index=False)
    print(f"[main] META saved: {filepath}")
    return filepath


def _create_zip(data_path: str, meta_path: str, datestamp: str) -> str:
    zip_path = os.path.join(OUTPUT_DIR, f"{OUTPUT_PREFIX}_{datestamp}.ZIP")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(data_path, arcname=os.path.basename(data_path))
        zf.write(meta_path, arcname=os.path.basename(meta_path))
    print(f"[main] ZIP created: {zip_path}")
    return zip_path


def run(seed_path: str = None, backfill: bool = False, start_year: int = 2023) -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)

    existing_path = _find_existing_data()
    if existing_path:
        print(f"[main] Found existing data: {existing_path}")
        history_path = existing_path
    elif seed_path:
        print(f"[main] Seeding history from: {seed_path}")
        history_path = seed_path
    else:
        print("[main] No existing data — starting fresh")
        history_path = None

    if backfill:
        print(f"[main] Step 1: Backfill mode — fetching all months from {start_year}...")
        scraped = scraper.fetch_all_data(downloads_dir=DOWNLOADS_DIR, start_year=start_year)
    else:
        print("[main] Step 1: Fetching latest ORPERS data...")
        scraped = scraper.fetch_data(downloads_dir=DOWNLOADS_DIR)

    recs = scraped.get("records", [])
    if recs:
        print(f"[main] Scraped {len(recs)} record(s): {[r['date'] for r in recs]}")
    else:
        print("[main] WARNING: Scrape returned no records")

    print("[main] Step 2: Building output DataFrame...")
    out_df = mapper.map_to_output(scraped, existing_path=history_path)
    data_rows = out_df.shape[0] - 2
    print(f"[main] Output: {data_rows} data row(s)")
    if data_rows > 0:
        print(f"[main] Date range: {out_df.iloc[2, 0]} → {out_df.iloc[-1, 0]}")

    print("[main] Step 3: Saving files...")
    datestamp = _datestamp()
    data_path = _save_data(out_df, datestamp)
    meta_path = _save_metadata(datestamp)
    _create_zip(data_path, meta_path, datestamp)

    print("[main] Done.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", metavar="PATH",
                        help="Path to reference DATA xlsx for seeding initial history")
    parser.add_argument("--all", action="store_true",
                        help="Backfill all months from --start-year onwards")
    parser.add_argument("--start-year", type=int, default=2023,
                        help="Earliest year to fetch in backfill mode (default 2023)")
    args = parser.parse_args()
    run(seed_path=args.seed, backfill=args.all, start_year=args.start_year)
