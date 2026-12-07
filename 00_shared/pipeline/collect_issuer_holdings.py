"""Collect issuer positions where the public files expose weights and portfolio dates."""

import argparse
import calendar
import hashlib
import io
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from urllib.request import Request, urlopen

import openpyxl
import pymupdf

from seed_etf_data import ROOT, write_rows


DATA = ROOT / "00_shared/data"
STATE_STREET = "https://www.ssga.com/library-content/products/fund-data/etfs"
WORKBOOKS = {
    "IMID": [f"{STATE_STREET}/emea/holdings-daily-emea-en-spyi-gy.xlsx"],
    "ES3": [f"{STATE_STREET}/apac/holdings-{cadence}-sg-en-es3.xlsx" for cadence in ("daily", "monthly")],
    "2821": [
        f"{STATE_STREET}/apac/hsbc-paif-hk-fullholdings-download-sg-en-daily.xlsx",
        f"{STATE_STREET}/apac/psg-paif-hk-fullholdings-download-sg-en-monthly.xlsx",
    ],
    "1306": ["https://www.nomura-am.co.jp/fund/monthly_holdings/1306_brd_data.xlsx"],
}
NIPPON = "https://mf.nipponindiaim.com/FundsAndPerformance/ProductNotes/NipponIndia-ETF-Nifty-50-BeES-"
HOLDING_FIELDS = [
    "ticker", "holdings_as_of", "public_available_on", "position_name", "isin",
    "local_security_code", "reported_country", "security_currency", "industry_label",
    "weight_pct_of_nav", "source_url",
]


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as response:
        return response.read()


def equity_or_bond_workbook(ticker, url, raw):
    book = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
    try:
        sheet = book["保有明細"] if ticker == "1306" else book["holdings"]
        rows = iter(sheet.values)
        if ticker == "1306":
            next(rows)
            label = next(rows)[1]
            match = re.search(r"as of (\w+ \d+, \d{4})", label)
            day = datetime.strptime(match[1], "%B %d, %Y").date().isoformat()
            next(rows)
            return day, [{
                "position_name": row[4], "local_security_code": row[1], "isin": row[2],
                "reported_country": "Japan", "security_currency": "JPY",
                "weight_pct_of_nav": float(row[7]) * 100,
            } for row in rows if isinstance(row[0], int) and row[2] and isinstance(row[7], (int, float))]
        day = ""
        for header in rows:
            if str(header[0]).lower() == "holdings as of:":
                day = datetime.strptime(header[1], "%d-%b-%Y").date().isoformat()
            if "ISIN" in header or "ISIN Number" in header:
                break
        positions = []
        for row in rows:
            cell = dict(zip(header, row))
            security = cell.get("Security Name") or cell.get("Issue Name")
            weight = cell.get("Percent of Fund") or cell.get("Weight %") or cell.get("MV+AccInt - % of NAV")
            if not security or weight in {None, ""}:
                continue
            try:
                weight = float(str(weight).strip("%").replace(",", ""))
            except ValueError:
                continue
            positions.append({
                "position_name": security, "isin": cell.get("ISIN") or cell.get("ISIN Number"),
                "local_security_code": cell.get("Ticker"), "industry_label": cell.get("Industry Classification"),
                "reported_country": cell.get("Trade Country Name") or cell.get("Country of Issue Name"),
                "security_currency": cell.get("Currency") or cell.get("Local Currency") or cell.get("ISO Currency"),
                "weight_pct_of_nav": weight,
            })
        return day, positions
    finally:
        book.close()


def india_portfolio(raw, year, month):
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        for page in pdf:
            title = re.search(
                r"Scheme Portfolio of Nippon India ETF Nifty 50 BeES as on (\d+)(?:st|nd|rd|th) (\w+), (\d{4})",
                page.get_text(),
            )
            if not title:
                continue
            day = datetime.strptime(" ".join(title.groups()), "%d %B %Y").date()
            if (day.year, day.month) != (year, month):
                raise ValueError(f"Factsheet date {day} does not match requested month")
            columns = defaultdict(list)
            for x, y, _, _, word, *_ in page.get_text("words"):
                columns[round(y), x >= page.rect.width * 0.49].append((x, word))
            positions = {}
            for cells in columns.values():
                words = [word for _, word in sorted(cells)]
                if len(words) >= 3 and words[0].isdigit() and re.fullmatch(r"-?\d+\.\d+%", words[-1]):
                    positions[int(words[0])] = (" ".join(words[1:-1]), float(words[-1][:-1]))
            if set(range(1, 51)).issubset(positions) and 95 <= sum(weight for _, weight in positions.values()) <= 102:
                return day.isoformat(), [{
                    "position_name": name, "reported_country": "India", "security_currency": "INR",
                    "weight_pct_of_nav": weight,
                } for _, (name, weight) in sorted(positions.items())]
            raise ValueError(f"Incomplete portfolio table ({len(positions)} extracted ranks)")
    raise ValueError("No dated portfolio table found")


def collect(first, cutoff, output):
    workbook_jobs = [(ticker, url, 0, 0) for ticker, urls in WORKBOOKS.items() for url in urls]
    india_jobs = [("NIFTYBEES", NIPPON, year, month)
                  for year in range(first.year, cutoff.year + 1) for month in range(1, 13)
                  if (first.year, first.month) <= (year, month) < (cutoff.year, cutoff.month)]

    def load(job):
        ticker, url, year, month = job
        urls = [url]
        if year:
            names = dict.fromkeys([calendar.month_abbr[month], calendar.month_name[month]])
            urls = [f"{url}{name}-{year}.pdf" for name in names]
        error = ""
        for candidate in urls:
            try:
                raw = fetch(candidate)
                day, rows = (india_portfolio(raw, year, month) if year
                             else equity_or_bond_workbook(ticker, candidate, raw))
                if not rows or not day or day > cutoff.isoformat():
                    raise ValueError("No holdings for the requested cutoff")
                summary = {"ticker": ticker, "holdings_as_of": day, "rows": len(rows), "source_url": candidate,
                           "sha256": hashlib.sha256(raw).hexdigest(), "issue": ""}
                return [{**row, "ticker": ticker, "holdings_as_of": day, "source_url": candidate}
                        for row in rows], summary
            except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration) as exc:
                error = str(exc)
        return [], {"ticker": ticker, "holdings_as_of": f"{year}-{month:02}" if year else "",
                    "rows": 0, "source_url": urls[-1], "sha256": "", "issue": error}

    positions, sources = [], []
    with ThreadPoolExecutor(max_workers=5) as pool:
        for rows, source in pool.map(load, workbook_jobs + india_jobs):
            positions.extend(rows)
            sources.append(source)
    write_rows(output / "issuer-positions.csv.gz", HOLDING_FIELDS, positions)
    write_rows(output / "issuer-position-sources.csv", sources[0].keys(), sources)
    print(f"Issuer positions: {len(positions):,} with {sum(bool(r['rows']) for r in sources)} dated source files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--cutoff", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, default=DATA / "validation")
    args = parser.parse_args()
    collect(args.first, args.cutoff, args.output)
