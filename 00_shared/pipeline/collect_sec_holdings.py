"""Download the public NPORT-P filings for the US ETF candidates."""

import argparse
import hashlib
import json
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from seed_etf_data import ROOT, read_csv, write_rows


DATA = ROOT / "00_shared/data"
SEC = "https://www.sec.gov"
ATOM = {"a": "http://www.w3.org/2005/Atom"}
NPORT = {"n": "http://www.sec.gov/edgar/nport"}
LOCK = threading.Lock()
NEXT_REQUEST = 0.0


def download(url, cache, use_cache=True):
    global NEXT_REQUEST
    path = cache / hashlib.sha256(url.encode()).hexdigest()
    if use_cache and path.is_file():
        return path.read_bytes()
    request = Request(url, headers={"User-Agent": "MSDS Academic Research market-data research-contact research@example.com"})
    for attempt in range(3):
        with LOCK:
            time.sleep(max(0, NEXT_REQUEST - time.monotonic()))
            NEXT_REQUEST = time.monotonic() + 0.13
        try:
            with urlopen(request, timeout=35) as response:
                data = response.read()
            if use_cache:
                path.write_bytes(data)
            return data
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def filings(series, cache, cutoff):
    query = urlencode(dict(action="getcompany", CIK=series, type="NPORT-P",
                           owner="exclude", count=100, output="atom"))
    url = f"{SEC}/cgi-bin/browse-edgar?{query}"
    root = ET.fromstring(download(url, cache, use_cache=False))
    for entry in root.findall("a:entry", ATOM):
        link = entry.findtext("a:content/a:filing-href", namespaces=ATOM)
        accession = entry.findtext("a:content/a:accession-number", namespaces=ATOM)
        available = entry.findtext("a:content/a:filing-date", namespaces=ATOM)
        form = entry.findtext("a:content/a:filing-type", namespaces=ATOM)
        if accession and available and available <= cutoff.isoformat() and form in {"NPORT-P", "NPORT-P/A"}:
            updated = entry.findtext("a:updated", namespaces=ATOM)
            yield accession, available, updated, link


def load_filing(ticker, series, item, cache):
    accession, available, timestamp, link = item
    url = link.rsplit("/", 1)[0] + "/primary_doc.xml"
    raw = download(url, cache)
    xml = ET.fromstring(raw)
    actual = xml.findtext(".//n:seriesId", namespaces=NPORT)
    if ticker in UIT_CIKS and actual is None:
        actual = xml.findtext(".//n:regCik", namespaces=NPORT)
    as_of = xml.findtext(".//n:repPdDate", namespaces=NPORT)
    assets = xml.findtext(".//n:netAssets", default="", namespaces=NPORT)
    cash = xml.findtext(".//n:cshNotRptdInCorD", default="", namespaces=NPORT)
    if series != actual or not as_of or as_of > available:
        raise ValueError(f"Unexpected reporting series or dates in {link}")
    rows = []
    for node in xml.findall(".//n:invstOrSec", NPORT):
        def get(field):
            return node.findtext("n:" + field, default="", namespaces=NPORT)

        isin = node.find("n:identifiers/n:isin", NPORT)
        security_ticker = node.find("n:identifiers/n:ticker", NPORT)
        cur = get("curCd")
        if not cur:
            cond = node.find("n:currencyConditional", NPORT)
            if cond is not None:
                cur = cond.get("curCd", "")
        rows.append({
            "ticker": ticker, "filing_id": accession, "holdings_as_of": as_of,
            "public_available_on": available, "position_name": get("name"), "title": get("title"),
            "issuer_lei": get("lei"), "cusip": get("cusip"), "isin": isin.get("value", "") if isin is not None else "",
            "security_ticker": security_ticker.get("value", "") if security_ticker is not None else "",
            "weight_pct_of_fund_nav": get("pctVal"), "market_value_usd": get("valUSD"),
            "reported_investment_country": get("invCountry"), "security_currency": cur,
            "asset_category": get("assetCat"), "issuer_category": get("issuerCat"),
            "payoff_profile": get("payoffProfile"),
        })
    stats = {
        "ticker": ticker, "sec_series": series, "filing_id": accession, "holdings_as_of": as_of,
        "public_available_on": available, "public_filing_timestamp": timestamp or "",
        "fund_nav_usd": assets, "separately_reported_cash_usd": cash, "positions": len(rows),
        "source_url": link, "xml_url": url, "xml_sha256": hashlib.sha256(raw).hexdigest(),
    }
    return stats, rows


UIT_CIKS = {"SPY": "0000884394", "DIA": "0001041130", "MDY": "0000936958"}
TRUST_XBRL = [
    ("GLD", "CIK0001222333", "XAU"),
    ("SGOL", "CIK0001450923", "XAU"),
    ("IAU", "CIK0001278680", "XAU"),
    ("IBIT", "CIK0001980994", "BTC"),
    ("FBTC", "CIK0001852317", "BTC"),
    ("BITB", "CIK0001763415", "BTC"),
    ("ARKB", "CIK0001869699", "BTC"),
    ("GBTC", "CIK0001588489", "BTC"),
    ("ETHA", "CIK0002000638", "ETH"),
    ("FETH", "CIK0002000046", "ETH"),
]


def collect(output, first, cutoff):
    cache = Path(tempfile.gettempdir()) / "msds451-sec-nport"
    cache.mkdir(exist_ok=True)
    source = SEC + "/files/company_tickers_mf.json"
    ticker_map = json.loads(download(source, cache, use_cache=False))
    us_funds = {row["ticker"] for path in ("etf-universe.csv", "broker-access-observed.csv")
                for row in read_csv(DATA / path) if row["listing"] == "United States"}
    series_by_ticker = {ticker: series for _, series, _, ticker in ticker_map["data"] if ticker in us_funds}
    # SPDR UITs file N-PORT directly under their CIK, without a series ID.
    for uit, cik in UIT_CIKS.items():
        if uit in us_funds:
            series_by_ticker[uit] = cik
    issues = [{"ticker": ticker, "filing_id": "", "issue": "No series in SEC ticker-to-series catalog"}
              for ticker in sorted(us_funds - series_by_ticker.keys())]

    def list_fund(pair):
        ticker, series = pair
        try:
            return ticker, series, list(filings(series, cache, cutoff)), None
        except (HTTPError, URLError, ET.ParseError, TimeoutError) as error:
            return ticker, series, [], str(error)

    jobs, reports = [], []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for ticker, series, items, error in pool.map(list_fund, sorted(series_by_ticker.items())):
            if error or not items:
                issues.append({"ticker": ticker, "filing_id": "", "issue": error or "No public NPORT-P filings returned"})
            jobs.extend((ticker, series, item) for item in items if item[1] >= first.isoformat())
        print(f"SEC index: {len(series_by_ticker)} mapped U.S. tickers, {len(jobs)} forms to check", flush=True)

        def retrieve(job):
            ticker, series, item = job
            try:
                return load_filing(ticker, series, item, cache), None
            except (HTTPError, URLError, ET.ParseError, ValueError, TimeoutError) as error:
                return None, {"ticker": ticker, "filing_id": item[0], "issue": str(error)}

        for count, (result, issue) in enumerate(pool.map(retrieve, jobs), 1):
            if issue:
                issues.append(issue)
            elif result[0]["holdings_as_of"] >= first.isoformat():
                reports.append(result)
            if count % 100 == 0:
                print(f"SEC forms processed: {count}/{len(jobs)}", flush=True)
    if not reports:
        raise RuntimeError("No verifiable public N-PORT reports were retrieved")
    reports.sort(key=lambda item: (item[0]["ticker"], item[0]["holdings_as_of"], item[0]["public_available_on"], item[0]["filing_id"]))
    positions = [row for _, rows in reports for row in rows]
    write_rows(output / "sec-filings.csv", reports[0][0].keys(), (report for report, _ in reports))
    write_rows(output / "sec-holdings.csv.gz", positions[0].keys(), positions)
    write_rows(output / "sec-issues.csv", ["ticker", "filing_id", "issue"], issues)
    print(f"SEC public reports: {len(reports)}, positions: {len(positions):,}, collection issues: {len(issues)}", flush=True)


def collect_gold(output, first, cutoff):
    cache = Path(tempfile.gettempdir()) / "msds451-sec-nport"
    cache.mkdir(exist_ok=True)
    rows = []
    for ticker, cik, cur in TRUST_XBRL:
        url = f"https://data.sec.gov/api/xbrl/companyfacts/{cik}.json"
        archive = json.loads(download(url, cache, use_cache=False))
        us_gaap = archive["facts"].get("us-gaap", {})
        if "InvestmentOwnedPercentOfNetAssets" in us_gaap:
            facts = us_gaap["InvestmentOwnedPercentOfNetAssets"]["units"]["pure"]
            rows.extend({
                "ticker": ticker, "holdings_as_of": row["end"], "public_available_on": row["filed"],
                "accession": row["accn"], "gold_to_net_assets": row["val"],
                "exposure_currency": cur, "source_url": url,
            } for row in facts if first.isoformat() <= row["end"] <= row["filed"] <= cutoff.isoformat())
        else:
            inv = {(r["end"], r["filed"], r["accn"]): r["val"]
                   for r in us_gaap.get("InvestmentOwnedAtFairValue", {}).get("units", {}).get("USD", [])}
            denom_tag = "AssetsNet" if "AssetsNet" in us_gaap else "Assets"
            den = {(r["end"], r["filed"], r["accn"]): r["val"]
                   for r in us_gaap.get(denom_tag, {}).get("units", {}).get("USD", [])}
            for (end, filed, accn), val in inv.items():
                base = den.get((end, filed, accn))
                if base and base > 0 and first.isoformat() <= end <= filed <= cutoff.isoformat():
                    rows.append({
                        "ticker": ticker, "holdings_as_of": end, "public_available_on": filed,
                        "accession": accn, "gold_to_net_assets": round(val / base, 6),
                        "exposure_currency": cur, "source_url": url,
                    })
    rows.sort(key=lambda row: (row["ticker"], row["holdings_as_of"], row["public_available_on"]))
    write_rows(output / "gld-sec-exposure.csv", rows[0].keys(), rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=date.fromisoformat, default=date(2019, 10, 1))
    parser.add_argument("--cutoff", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, default=DATA / "validation")
    parser.add_argument("--gold-only", action="store_true")
    args = parser.parse_args()
    if not args.gold_only:
        collect(args.output, args.first, args.cutoff)
    collect_gold(args.output, args.first, args.cutoff)
