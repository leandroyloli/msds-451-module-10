"""Refresh the cash-rate, official BRL FX and inflation inputs."""

import argparse
import csv
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from seed_etf_data import ROOT, read_csv, write_rows


DATA = ROOT / "00_shared/data"
SERIES = {"USD_BRL_SELL": 1, "USD_BRL_BUY": 10813, "CDI_DAILY_PCT": 12, "IPCA_MONTHLY_PCT": 433}
USER_AGENT = "Mozilla/5.0 Academic fund research"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS3MO"


def read_url(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=25) as response:
        return response.read()


def collect(first, cutoff, output):
    rates = {
        row["observation_date"]: (row["DGS3MO"], "checkpoint_fred_dgs3mo")
        for row in read_csv(DATA / "market/risk-free.csv") if row["DGS3MO"] and row["DGS3MO"] != "."
    }
    treasury_url = (
        f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
        f"daily-treasury-rates.csv/{cutoff.year}/all?type=daily_treasury_yield_curve"
        f"&field_tdr_date_value={cutoff.year}&page&_format=csv"
    )
    sources = []
    for url, name in [(FRED_URL, "fred"), (treasury_url, "us_treasury")]:
        try:
            raw = read_url(url)
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            count = 0
            for row in reader:
                if name == "fred":
                    day, value = row["observation_date"], row["DGS3MO"]
                else:
                    day = datetime.strptime(row["Date"], "%m/%d/%Y").date().isoformat()
                    value = row["3 Mo"]
                if value and value not in {".", "N/A"} and day <= cutoff.isoformat():
                    if name == "fred" or day not in rates:
                        rates[day] = value, name
                    count += 1
            sources.append({"series": "DGS3MO", "url": url, "rows": count,
                            "source_sha256": hashlib.sha256(raw).hexdigest(), "issue": ""})
        except (OSError, ValueError, KeyError) as error:
            sources.append({"series": "DGS3MO", "url": url, "rows": 0, "source_sha256": "", "issue": str(error)})
    write_rows(output / "reference-usd-risk-free.csv", ["date", "annual_yield_pct", "source"],
               ({"date": day, "annual_yield_pct": value, "source": source}
                for day, (value, source) in sorted(rates.items()) if first.isoformat() <= day <= cutoff.isoformat()))

    jobs = [(name, code, year) for name, code in SERIES.items() for year in range(first.year, cutoff.year + 1)]

    def load(job):
        name, code, year = job
        begin = max(first, date(year, 1, 1))
        end = min(cutoff, date(year, 12, 31))
        for extra in (False, True):
            query_from, query_to = begin, end
            if extra:
                # Use a wider interval when a yearly response is unavailable.
                pair_start = year - year % 2
                query_from = max(first, date(pair_start, 1, 1))
                query_to = min(cutoff, date(pair_start + 1, 12, 31))
            query = urlencode({"formato": "json", "dataInicial": query_from.strftime("%d/%m/%Y"),
                               "dataFinal": query_to.strftime("%d/%m/%Y")}, safe="/" if extra else "")
            url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados?{query}"
            try:
                raw = read_url(url)
                observations = ((datetime.strptime(row["data"], "%d/%m/%Y").date(), row["valor"])
                                for row in json.loads(raw))
                rows = [{"date": day.isoformat(), "series": name, "value": value, "sgs_code": code}
                        for day, value in observations if begin <= day <= end]
                return rows, {"series": name, "url": url, "rows": len(rows),
                              "source_sha256": hashlib.sha256(raw).hexdigest(), "issue": ""}
            except (OSError, ValueError, KeyError, TypeError) as error:
                issue = str(error)
        return [], {"series": name, "url": url, "rows": 0, "source_sha256": "", "issue": issue}

    observations = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for rows, source in pool.map(load, jobs):
            observations.extend(rows)
            sources.append(source)
    write_rows(output / "reference-brazil.csv", ["date", "series", "value", "sgs_code"], observations)
    write_rows(output / "reference-sources.csv", sources[0].keys(), sources)
    print(f"Brazil reference data: {len(observations):,} observations; source issues: {sum(bool(r['issue']) for r in sources)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=date.fromisoformat, default=date(2019, 1, 1))
    parser.add_argument("--cutoff", type=date.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, default=DATA / "validation")
    args = parser.parse_args()
    collect(args.first, args.cutoff, args.output)
