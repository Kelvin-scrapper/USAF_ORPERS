"""
USAF_ORPERS scraper — Oregon Public Employees Retirement Fund (OPERF)
Oregon State Treasury

Source: https://www.oregon.gov/treasury/invested-for-oregon/pages/performance-holdings.aspx
Monthly OPERF PDF links — pattern: OPERF-{date}.pdf under each year folder.

Each PDF has one page. The "Regular Account" table format:
  TOTAL OPERF Regular Account $ {value} {returns...}
  {Label} {policy_range}% {target}% $ {value} {actual}% {returns...}
  Total Equity 42.5-52.5% 47.5% $ 44,392,327 43.8%   ← no returns for total equity row

Negative values use parentheses for level: $ (94,639)
Negative actual uses plain minus: -0.1%

Label changes across history:
  "Fixed Income" (current) / "Total Fixed" (older PDFs) → both map to BONDS
  "Risk Parity" — present in older PDFs; absent from current format → NaN

Returns:
  {"records": [{"date": "YYYY-MM", "rows": {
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
  }}]}

Usage:
  cd USAF_ORPERS
  python -c "import scraper; print(scraper.fetch_data())"
"""

import os
import re
import sys

import requests
from bs4 import BeautifulSoup

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PAGE_URL  = "https://www.oregon.gov/treasury/invested-for-oregon/pages/performance-holdings.aspx"
_BASE_URL = "https://www.oregon.gov"

_MONTH_ORDER = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
_MONTH_ABBR = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "may": "05", "jun": "06", "jul": "07", "aug": "08",
    "sep": "09", "oct": "10", "nov": "11", "dec": "12",
}

# PDF source label → internal key (more-specific first)
_ROW_LABEL_MAP = [
    ("Total Equity",                "TOTEQUITY"),   # before any "Total" partial match
    ("TOTAL OPERF Regular Account", "TOTAL"),
    ("Public Equity",               "PUBEQUITY"),
    ("Private Equity",              "PRIVEQUITY"),
    ("Fixed Income",                "BONDS"),        # current label (renamed from Total Fixed)
    ("Total Fixed",                 "BONDS"),        # historical label
    ("Risk Parity",                 "RISKPARITY"),
    ("Real Estate",                 "REALESTATE"),
    ("Real Assets",                 "REALASSETS"),
    ("Diversifying Strategies",     "DIVSTRAT"),
    ("Opportunity Portfolio",       "OPPORT"),
    ("Cash w/Overlay",              "CASH"),
]


def _parse_num(s: str) -> float | None:
    """Parse plain or parenthetical-negative number string."""
    s = s.strip()
    if s.startswith("(") and s.endswith(")"):
        try:
            return -float(s[1:-1].replace(",", ""))
        except ValueError:
            return None
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _parse_asset_line(line: str) -> dict | None:
    """
    Parse a Regular Account asset-class row.
    Format: {label} {range}% {target}% $ {value} {actual}% ...
    Level value may be parenthetical: $ (94,639)
    Actual may be plain-negative: -0.1%
    Returns {"level", "target", "actual"} or None.
    """
    # Match: end-of-range%, target%, $ value, actual%
    m = re.search(
        r"%\s+"
        r"([\d.]+|\([\d.]+\))%\s+"       # target (plain or parens)
        r"\$\s*"
        r"(\(?[\d,]+\)?)"                  # level (plain or parens)
        r"\s+"
        r"(-?[\d.]+|\([\d.]+\))%",        # actual (plain-negative or parens)
        line,
    )
    if m:
        return {
            "level":  _parse_num(m.group(2)),
            "target": _parse_num(m.group(1)),
            "actual": _parse_num(m.group(3)),
        }
    # Fallback: Total Equity row sometimes has no returns columns after actual
    m = re.search(
        r"%\s+([\d.]+|\([\d.]+\))%\s+\$\s*(\(?[\d,]+\)?)\s+(-?[\d.]+|\([\d.]+\))%\s*$",
        line.rstrip(),
    )
    if m:
        return {
            "level":  _parse_num(m.group(2)),
            "target": _parse_num(m.group(1)),
            "actual": _parse_num(m.group(3)),
        }
    return None


def _parse_total_line(line: str) -> dict | None:
    """Parse the TOTAL OPERF Regular Account line: no target/actual."""
    m = re.search(r"\$\s*(\(?[\d,]+\)?)", line)
    if m:
        return {"level": _parse_num(m.group(1)), "actual": None, "target": None}
    return None


def _parse_period(text: str) -> str | None:
    """Extract YYYY-MM from 'periods ending MON-YYYY'."""
    m = re.search(r"periods ending\s+([A-Za-z]{3})[A-Za-z]*-(\d{4})", text, re.IGNORECASE)
    if m:
        abbr = m.group(1).lower()
        year = m.group(2)
        month = _MONTH_ABBR.get(abbr)
        if month:
            return f"{year}-{month}"
    return None


def _parse_pdf(pdf_path: str) -> dict | None:
    import pdfplumber

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if "Regular Account" not in text:
                continue

            period = _parse_period(text)
            if not period:
                print("[scraper] WARNING: could not find period in PDF")
                return None
            print(f"[scraper] Period extracted: {period}")

            rows = {}
            for line in text.splitlines():
                stripped = line.strip()
                for label, key in _ROW_LABEL_MAP:
                    if not stripped.startswith(label):
                        continue
                    if key == "TOTAL":
                        entry = _parse_total_line(stripped)
                    else:
                        entry = _parse_asset_line(stripped)
                    if entry:
                        rows[key] = entry
                        print(f"[scraper]   {key}: level={entry['level']}, "
                              f"actual={entry['actual']}, target={entry['target']}")
                    break

            return {"date": period, "rows": rows}

    print("[scraper] WARNING: Regular Account page not found in PDF")
    return None


def _find_operf_monthly_links(soup) -> list:
    """Return [(year, month_num, url), ...] sorted ascending."""
    results = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "OPERF-" not in href or not href.lower().endswith(".pdf"):
            continue
        month_name = a.get_text(strip=True).lower()
        if month_name not in _MONTH_ORDER:
            continue
        m_year = re.search(r"/(\d{4})/", href)
        if not m_year:
            continue
        year = int(m_year.group(1))
        month_num = _MONTH_ORDER[month_name]
        full_url = href if href.startswith("http") else _BASE_URL + href
        results.append((year, month_num, full_url))
    return sorted(results)


def _download_file(url: str, downloads_dir: str) -> str:
    filename = os.path.basename(url.split("?")[0])
    local_path = os.path.join(downloads_dir, filename)
    if os.path.exists(local_path):
        print(f"[scraper] Using cached {filename}")
    else:
        print(f"[scraper] Downloading {filename}...")
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
        r.raise_for_status()
        with open(local_path, "wb") as f:
            f.write(r.content)
        print(f"[scraper] Saved ({len(r.content):,} bytes)")
    return local_path


def fetch_data(downloads_dir: str = "downloads") -> dict:
    """Fetch the latest monthly OPERF PDF and extract the Regular Account table."""
    os.makedirs(downloads_dir, exist_ok=True)
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    r = requests.get(PAGE_URL, headers=hdrs, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    links = _find_operf_monthly_links(soup)
    if not links:
        raise RuntimeError("No monthly OPERF PDF links found on the page")

    year, month_num, url = links[-1]
    print(f"[scraper] Latest link: {year}-{month_num:02d} → {url}")

    local_pdf = _download_file(url, downloads_dir)
    record = _parse_pdf(local_pdf)
    if not record:
        raise RuntimeError(f"Failed to extract data from PDF: {local_pdf}")

    return {"records": [record]}


def fetch_all_data(downloads_dir: str = "downloads", start_year: int = 2023) -> dict:
    """Download all monthly OPERF PDFs from start_year onwards and extract all records."""
    os.makedirs(downloads_dir, exist_ok=True)
    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    r = requests.get(PAGE_URL, headers=hdrs, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    links = _find_operf_monthly_links(soup)
    target = [(yr, mn, url) for yr, mn, url in links if yr >= start_year]
    print(f"[scraper] Found {len(target)} PDF(s) from {start_year} onwards")

    all_records = []
    for yr, mn, url in target:
        local_pdf = _download_file(url, downloads_dir)
        record = _parse_pdf(local_pdf)
        if record:
            all_records.append(record)
        else:
            print(f"[scraper] WARNING: skipped {url}")

    return {"records": all_records}
