"""Collect a dated market panel for the 77 ETF candidates and their quote currencies."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import time
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from seed_etf_data import ROOT, read_csv, write_rows


DATA = ROOT / "00_shared/data"
FX_SYMBOLS = {
    "BRL": ("BRL=X", True), "EUR": ("EURUSD=X", False), "GBP": ("GBPUSD=X", False),
    "JPY": ("JPY=X", True), "HKD": ("HKD=X", True), "TWD": ("TWD=X", True),
    "SGD": ("SGD=X", True), "INR": ("INR=X", True),
}
TARGET_SYMBOLS = {
    "IMID": "IMID.L", "EXUS": "EXUS.DE", "1306": "1306.T", "IJPA": "IJPA.L",
    "WEBN": "WEBN.DE", "AGGU": "AGGU.L", "2800": "2800.HK", "0050": "0050.TW",
    "ES3": "ES3.SI", "NIFTYBEES": "NIFTYBEES.NS", "2821": "2821.HK",
}
START = date(1998, 1, 1)
MARKET_FIELDS = [
    "date", "ticker", "symbol", "quote_currency", "close_local", "adjusted_close_local",
    "volume", "dividend_local", "split_ratio", "fx_date", "usd_per_quote_currency",
    "adjusted_close_usd", "dollar_volume_usd", "source",
]


def fetch(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                return response.read()
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def epoch(day):
    return int(datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc).timestamp())


def chart(symbol, cutoff):
    params = urlencode({
        "period1": epoch(START), "period2": epoch(cutoff + timedelta(days=2)),
        "interval": "1d", "events": "div,splits", "includeAdjustedClose": "true",
    })
    link = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?{params}"
    content = fetch(link)
    payload = json.loads(content)["chart"]["result"][0]
    meta = payload["meta"]
    zone = ZoneInfo(meta["exchangeTimezoneName"])

    def local_date(timestamp):
        return datetime.fromtimestamp(timestamp, zone).date().isoformat()

    dividends = {}
    events = payload.get("events") or {}
    for event in events.get("dividends", {}).values():
        day = local_date(event["date"])
        dividends[day] = dividends.get(day, 0) + event["amount"]
    splits = {local_date(row["date"]): row["splitRatio"] for row in events.get("splits", {}).values()}
    quote = payload["indicators"]["quote"][0]
    adjusted = payload["indicators"]["adjclose"][0]["adjclose"]
    observations = {}
    for i, timestamp in enumerate(payload.get("timestamp", [])):
        day = local_date(timestamp)
        close, adj = quote["close"][i], adjusted[i]
        if day <= cutoff.isoformat() and close and adj and close > 0 and adj > 0:
            observations[day] = (close, adj, quote["volume"][i], dividends.get(day, 0), splits.get(day, ""))
    if not observations:
        raise ValueError(f"No usable prices for {symbol}")
    return meta, observations, {
        "url": link, "sha256": hashlib.sha256(content).hexdigest(),
        "currency": meta.get("currency"), "rows": len(observations),
        "first": min(observations), "last": max(observations),
        "dividend_events": len(dividends), "split_events": len(splits),
    }


def collect(cutoff, output):
    roster = read_csv(DATA / "etf-universe.csv")
    for row in roster:
        row["roster_origin"] = "checkpoint"
    for target in read_csv(DATA / "etf-expansion-targets.csv"):
        roster.append({
            "ticker": target["ticker"], "symbol": TARGET_SYMBOLS[target["ticker"]],
            "listing": target["listing"], "domicile": target["fund_domicile"],
            "quote_currency": target["quote_currency"], "asset_class": target["asset_class"],
            "metadata_source": target["fee_source"], "name": target["benchmark"],
            "isin": target["isin"], "roster_origin": "expansion",
        })
    broker_rows = {row["ticker"]: row for row in read_csv(DATA / "broker-access-observed.csv")}
    for candidate in read_csv(DATA / "broker-etf-candidates.csv"):
        ticker = candidate["ticker"]
        access = broker_rows[ticker]
        is_us = access["listing"] == "United States"
        roster.append({
            **candidate, "symbol": ticker if is_us else ticker + ".L",
            "quote_currency": access["display_currency"], "listing": access["listing"],
            "domicile": "United States" if is_us else "",
            "metadata_source": "Broker listing observed in user app", "roster_origin": "broker",
        })
    roster.sort(key=lambda row: row["ticker"])
    roster_fields = [*roster[0]]
    for row in roster:
        for field in row:
            if field not in roster_fields:
                roster_fields.append(field)

    jobs = {row["symbol"] for row in roster}
    jobs.update(symbol for symbol, _ in FX_SYMBOLS.values())

    def download(symbol):
        try:
            return symbol, chart(symbol, cutoff), None
        except (HTTPError, URLError, ValueError, KeyError, IndexError, TypeError, TimeoutError, ConnectionError) as error:
            return symbol, None, str(error)

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = {symbol: (data, error) for symbol, data, error in pool.map(download, sorted(jobs))}

    fx_rows, fx_lookup, coverage, records = [], {}, [], {}
    for currency, (symbol, reciprocal) in FX_SYMBOLS.items():
        result, error = results[symbol]
        if error:
            records[symbol] = {"error": error}
            continue
        _, observations, records[symbol] = result
        dates = sorted(observations)
        rates = [1 / observations[day][0] if reciprocal else observations[day][0] for day in dates]
        fx_lookup[currency] = dates, rates
        fx_rows.extend({"date": day, "quote_currency": currency, "usd_per_quote_currency": rate,
                        "source_symbol": symbol} for day, rate in zip(dates, rates, strict=True))

    market_rows = []
    with gzip.open(DATA / "market/daily-prices.csv.gz", "rt", encoding="utf-8", newline="") as stream:
        previous = {}
        for row in csv.DictReader(stream):
            previous.setdefault(row["ticker"], {})[row["date"]] = row
    with gzip.open(DATA / "market/daily-liquidity.csv.gz", "rt", encoding="utf-8", newline="") as stream:
        volume_archive = {(row["ticker"], row["date"]): row["volume"] for row in csv.DictReader(stream)}

    for fund in roster:
        ticker, symbol, currency = fund["ticker"], fund["symbol"], fund["quote_currency"]
        result, error = results[symbol]
        source, scale = "yahoo_chart", 1.0
        archive = previous.get(ticker, {})
        history = {}
        if result is not None:
            meta, history, records[symbol] = result
            reported = meta.get("currency")
            if reported in {"GBp", "GBX"} and currency == "GBP":
                scale = 0.01
            elif reported != currency:
                error = f"Provider currency {reported} differs from roster currency {currency}"
                history = {}
        if error:
            records[symbol] = {"error": error}
            source = "checkpoint_archive" if archive else "unavailable"
            history = {
                day: (float(row["close"]), float(row["adjusted_close"]),
                      volume_archive.get((ticker, day), ""), row["dividends"], row["splits"])
                for day, row in archive.items() if day <= cutoff.isoformat()
            }
            scale = 1.0

        dates, rates = fx_lookup.get(currency, ([], []))
        usable_usd, max_gap = 0, 0
        for day, (close, adjusted, volume, dividend, split) in sorted(history.items()):
            rate, fx_date = "", ""
            if currency == "USD":
                rate, fx_date = 1.0, day
            else:
                i = bisect_right(dates, day) - 1
                if i >= 0:
                    gap = (date.fromisoformat(day) - date.fromisoformat(dates[i])).days
                    if gap <= 7:
                        rate, fx_date = rates[i], dates[i]
                        max_gap = max(max_gap, gap)
            usable_usd += bool(rate)
            market_rows.append(dict(zip(MARKET_FIELDS, (
                day, ticker, symbol, currency, close * scale, adjusted * scale, volume,
                float(dividend) * scale if dividend != "" else "", split, fx_date, rate,
                adjusted * scale * rate if rate else "",
                float(volume) * close * scale * rate if volume not in {"", None} and rate else "",
                source,
            ), strict=True)))
        coverage.append({
            "ticker": ticker, "symbol": symbol, "source": source, "price_rows": len(history),
            "usd_price_rows": usable_usd, "max_fx_staleness_days": max_gap if usable_usd else "",
            "first": min(history, default=""), "last": max(history, default=""),
            "source_issue": error or "",
        })

    write_rows(output / "universe.csv", roster_fields, roster)
    write_rows(output / "daily-market.csv.gz", MARKET_FIELDS, market_rows)
    write_rows(output / "daily-fx.csv.gz", ["date", "quote_currency", "usd_per_quote_currency", "source_symbol"], fx_rows)
    write_rows(output / "market-coverage.csv", coverage[0].keys(), coverage)
    fred = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS3MO"
    records["DGS3MO"] = {"url": fred}
    try:
        raw = fetch(fred)
        rows = [row for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
                if row["DGS3MO"] and START.isoformat() <= row["observation_date"] <= cutoff.isoformat()]
        records["DGS3MO"].update(rows=len(rows), sha256=hashlib.sha256(raw).hexdigest())
    except (HTTPError, URLError, ValueError, KeyError, TimeoutError, ConnectionError) as error:
        rows = [row for row in read_csv(DATA / "market/risk-free.csv") if row["DGS3MO"]]
        records["DGS3MO"].update(fallback="checkpoint_archive", error=str(error))
    write_rows(output / "usd-risk-free.csv", ["observation_date", "DGS3MO"], rows)
    manifest = {"cutoff": cutoff.isoformat(), "retrieved_utc": datetime.now(timezone.utc).isoformat(),
                "sources": records}
    (output / "market-provenance.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Candidate histories: {sum(bool(row['price_rows']) for row in coverage)}/{len(roster)}")
    print(f"Daily observations: {len(market_rows):,}; FX observations: {len(fx_rows):,}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff", required=True, type=date.fromisoformat)
    parser.add_argument("--output", type=Path, default=DATA / "validation")
    args = parser.parse_args()
    collect(args.cutoff, args.output)
