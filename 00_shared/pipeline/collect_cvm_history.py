"""Consolidate the 17 B3 ETF candidates from historical CVM CDA archives."""

import argparse
import csv
import hashlib
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.error import URLError
from zipfile import BadZipFile

from fetch_cvm_holdings import CVM_CDA, extract_archive
from seed_etf_data import ROOT, read_csv, write_rows


DATA = ROOT / "00_shared/data"


def collect(first, cutoff, output):
    csv.field_size_limit(8 * 1024 * 1024)
    funds = {row["cnpj"]: row["ticker"] for row in read_csv(DATA / "cvm-fund-identifiers.csv")}
    first_month, last_month = first.strftime("%Y%m"), cutoff.strftime("%Y%m")
    last_month = (cutoff.replace(day=1) - timedelta(days=1)).strftime("%Y%m")
    cache = Path(tempfile.gettempdir())
    jobs = [f"HIST/{year}" for year in range(first.year, min(2022, cutoff.year) + 1)]
    jobs.extend(f"{year}{month:02}" for year in range(max(2023, first.year), cutoff.year + 1)
                for month in range(1, 13) if first_month <= f"{year}{month:02}" <= last_month)

    def read_archive(job):
        base, _, year_or_month = job.rpartition("/")
        directory = CVM_CDA + "/" + base if base else CVM_CDA
        source = f"{directory}/cda_fi_{year_or_month}.zip"
        local = cache / f"msds451-cvm-cda-{year_or_month}.zip"
        try:
            positions = [row for row in extract_archive(source, local, funds, first_month, last_month)
                         if first.isoformat() <= row["holdings_as_of"] <= cutoff.isoformat()]
            with local.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            return positions, {"archive": job, "source_url": source, "sha256": digest,
                               "positions": len(positions), "issue": ""}
        except (URLError, TimeoutError, ConnectionError, BadZipFile, ValueError, csv.Error) as error:
            return [], {"archive": job, "source_url": source, "sha256": "",
                        "positions": 0, "issue": str(error)}

    positions, sources = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for count, (rows, source) in enumerate(pool.map(read_archive, jobs), 1):
            positions.extend(rows)
            sources.append(source)
            if count % 10 == 0:
                print(f"CVM archives checked: {count}/{len(jobs)}", flush=True)
    if not positions:
        raise RuntimeError("No ETF positions found in the CVM archives")
    positions.sort(key=lambda row: (row["ticker"], row["holdings_as_of"], row["filing_id"]))
    write_rows(output / "cvm-holdings.csv.gz", positions[0].keys(), positions)
    write_rows(output / "cvm-archives.csv", sources[0].keys(), sources)
    reports = Counter((row["ticker"], row["holdings_as_of"], row["filing_id"], row["record_type"])
                      for row in positions)
    write_rows(output / "cvm-reports.csv",
               ["ticker", "holdings_as_of", "filing_id", "record_type", "positions", "public_available_on"],
               (dict(ticker=t, holdings_as_of=day, filing_id=filing, record_type=kind, positions=count)
                for (t, day, filing, kind), count in sorted(reports.items())))
    print(f"CVM: {len(positions):,} positions across {len({(t, day) for t, day, _, _ in reports})} ETF/month pairs", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=date.fromisoformat, default=date(2019, 10, 1))
    parser.add_argument("--cutoff", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, default=DATA / "validation")
    args = parser.parse_args()
    collect(args.first, args.cutoff, args.output)
