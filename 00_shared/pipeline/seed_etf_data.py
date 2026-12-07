"""Consolidate the frozen checkpoint inputs for the final project."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import shutil
from collections import Counter
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OBSERVATIONS = ROOT / "00_shared/data/issuer-fee-observations.csv"
EXTRA_FUNDS = {
    "EFA": ("iShares MSCI EAFE ETF", "Developed markets ex US and Canada", "Equity", "research-inputs"),
    "EEM": ("iShares MSCI Emerging Markets ETF", "Emerging markets", "Equity", "research-inputs"),
    "IEF": ("iShares 7-10 Year Treasury Bond ETF", "United States", "Fixed income", "resilience-defensive"),
    "TLT": ("iShares 20+ Year Treasury Bond ETF", "United States", "Fixed income", "resilience-defensive"),
    "GLD": ("SPDR Gold Shares", "Global", "Gold", "resilience-defensive"),
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_rows(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        binary = gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) if path.suffix == ".gz" else raw
        with io.TextIOWrapper(binary, encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def date_ranges(rows):
    ranges = {}
    for row in rows:
        ticker, date = row["ticker"], row["date"]
        first, last, count = ranges.get(ticker, (date, date, 0))
        ranges[ticker] = min(first, date), max(last, date), count + 1
    return ranges


def build(checkpoint_b, checkpoint_c, output):
    b_data, c_data = checkpoint_b / "data", checkpoint_c / "data"
    inputs = {"final/issuer-fee-observations.csv": OBSERVATIONS}

    def load(path, checkpoint="C"):
        inputs[f"checkpoint-{checkpoint}/{path}"] = (c_data if checkpoint == "C" else b_data) / path
        return read_csv(inputs[f"checkpoint-{checkpoint}/{path}"])

    universe = load("universe.csv")
    prices = load("daily_prices.csv")
    liquidity = load("daily_liquidity.csv")
    snapshots = load("research-inputs/holdings-holdings.csv")
    prior_coverage = load("research-inputs/holdings-coverage.csv")
    prior_fees = {row["ticker"]: row for row in load("fee_profiles.csv", checkpoint="B")}
    observations = {row["ticker"]: row for row in read_csv(OBSERVATIONS)}

    for row in universe:
        row["asset_class"] = "Equity"

    for ticker, (name, region, asset_class, folder) in EXTRA_FUNDS.items():
        universe.append({
            "ticker": ticker, "symbol": ticker, "name": name, "listing": "United States",
            "domicile": "United States", "quote_currency": "USD", "region": region,
            "asset_class": asset_class, "metadata_source": f"Checkpoint C {folder}",
        })
        for row in load(f"{folder}/{ticker}.csv"):
            prices.append({
                "date": row["date"], "ticker": ticker, "symbol": ticker, "quote_currency": "USD",
                "close": row["close"], "adjusted_close": row["adjusted_close"],
            })
            if row["volume"] and row["close"]:
                liquidity.append({
                    "date": row["date"], "ticker": ticker, "volume": row["volume"],
                    "quote_close": row["close"], "usd_multiplier": "1",
                    "dollar_volume_usd": Decimal(row["volume"]) * Decimal(row["close"]),
                })

    tickers = {row["ticker"] for row in universe}
    if len(tickers) != len(universe) or not observations.keys() <= tickers:
        raise ValueError("ETF roster has duplicates or a fee observation has no matching ETF")

    roster_fields = [
        "ticker", "symbol", "name", "listing", "domicile", "quote_currency",
        "asset_class", "exposure_group", "region", "sleeve", "metadata_source",
    ]
    universe.sort(key=lambda row: row["ticker"])
    write_rows(output / "etf-universe.csv", roster_fields, (
        {field: row.get(field, "") for field in roster_fields} for row in universe
    ))

    fees = []
    for ticker in sorted(tickers):
        if ticker in observations:
            row = {**observations[ticker], "observed_on": "2026-12-06", "status": "public_source"}
        else:
            prior = prior_fees.get(ticker, {})
            row = {"ticker": ticker, "status": "missing"}
            if prior.get("official_fee_pct"):
                row.update(
                    annual_fee_pct=prior["official_fee_pct"], fee_measure="checkpoint_b_published_rate",
                    source_url=prior["official_source"].partition(" [")[0],
                    source_as_of=prior["official_asof"], observed_on=prior["retrieved_utc"][:10],
                    status=prior["official_status"],
                )
        fees.append(row)
    write_rows(output / "etf-fees.csv", [
        "ticker", "annual_fee_pct", "fee_measure", "source_url", "source_as_of", "observed_on",
        "status", "note",
    ], fees)

    market = output / "market"
    write_rows(market / "daily-prices.csv.gz", prices[0].keys(), prices)
    write_rows(market / "daily-liquidity.csv.gz", liquidity[0].keys(), liquidity)
    fx = load("fx.csv")
    write_rows(market / "fx.csv.gz", fx[0].keys(), fx)
    inputs["checkpoint-C/dgs3mo_fred.csv"] = c_data / "dgs3mo_fred.csv"
    shutil.copyfile(c_data / "dgs3mo_fred.csv", market / "risk-free.csv")

    positions = Counter(row["etf"] for row in snapshots)
    coverage_by_etf = {row["etf"]: row for row in prior_coverage}
    price_ranges, liquidity_ranges = date_ranges(prices), date_ranges(liquidity)
    coverage = []
    for fee in fees:
        ticker = fee["ticker"]
        price_first, price_last, price_count = price_ranges.get(ticker, ("", "", 0))
        volume_first, volume_last, volume_count = liquidity_ranges.get(ticker, ("", "", 0))
        prior = coverage_by_etf.get(ticker, {})
        coverage.append({
            "ticker": ticker, "price_first": price_first, "price_last": price_last, "price_rows": price_count,
            "liquidity_first": volume_first, "liquidity_last": volume_last, "liquidity_rows": volume_count,
            "fee_status": fee["status"], "holdings_rows": positions[ticker],
            "snapshot_as_of": prior.get("as_of", ""),
            "holdings_status": prior.get("status", "not_in_checkpoint_archive"),
            "point_in_time_verified": "false",
        })
    write_rows(output / "etf-coverage.csv", coverage[0].keys(), coverage)
    write_rows(output / "holdings/checkpoint-coverage.csv", prior_coverage[0].keys(), prior_coverage)
    write_rows(output / "holdings/snapshot.csv.gz", [*snapshots[0], "public_available_on"], snapshots)

    metadata = output / "provenance"
    metadata.mkdir(exist_ok=True)
    for relative in (
        "sources.json", "liquidity_sources.json", "provenance.json", "research-inputs/manifest.json",
        "research-inputs/holdings-manifest.json", "resilience-defensive/manifest.json",
    ):
        source = c_data / relative
        if source.is_file():
            inputs[f"checkpoint-C/{relative}"] = source
            shutil.copyfile(source, metadata / relative.replace("/", "-"))

    hashes = {}
    for label, path in sorted(inputs.items()):
        with path.open("rb") as stream:
            hashes[label] = hashlib.file_digest(stream, "sha256").hexdigest()
    manifest = {
        "inputs_sha256": hashes,
        "coverage": {
            "etfs": len(tickers), "etfs_with_prices": len(price_ranges),
            "etfs_with_liquidity": len(liquidity_ranges), "etfs_with_holdings": len(positions),
            "holdings_rows": len(snapshots), "fee_status": dict(Counter(fee["status"] for fee in fees)),
            "monthly_point_in_time_holdings_verified": False,
        },
    }
    (output / "seed-provenance.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest["coverage"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-b", type=Path, default=ROOT.parent / "msds-451-module-6")
    parser.add_argument("--checkpoint-c", type=Path, default=ROOT.parent / "msds-451-module-8")
    parser.add_argument("--output", type=Path, default=ROOT / "00_shared/data")
    args = parser.parse_args()
    print(json.dumps(build(args.checkpoint_b, args.checkpoint_c, args.output), indent=2))
