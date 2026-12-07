"""Extract selected ETFs from the CVM monthly holdings archives."""

import argparse
import csv
import io
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile, is_zipfile


CVM_CDA = "https://dados.cvm.gov.br/dados/FI/DOC/CDA/DADOS"
PILOT_FUNDS = {
    "10.406.511/0001-61": "BOVA11",
    "19.909.560/0001-91": "IVVB11",
    "42.280.262/0001-05": "WRLD11",
}
SOURCE_FIELDS = {
    "CNPJ_FUNDO_CLASSE": "fund_cnpj",
    "DT_COMPTC": "holdings_as_of",
    "ID_DOC": "filing_id",
    "TP_APLIC": "investment_type",
    "TP_ATIVO": "security_type",
    "CD_ATIVO": "security_code",
    "CD_ISIN": "isin",
    "DS_ATIVO": "security_description",
    "CD_SELIC": "selic_code",
    "EMISSOR": "issuer_name",
    "CPF_CNPJ_EMISSOR": "reported_issuer_id",
    "PAIS": "reported_country",
    "VL_MERC_POS_FINAL": "market_value_brl",
    "VL_PATRIM_LIQ": "fund_nav_brl",
    "DT_CONFID_APLIC": "reported_confidentiality_date",
}


def extract(month, funds, cache):
    source = f"{CVM_CDA}/cda_fi_{month}.zip"
    local = cache / f"msds451-cvm-cda-{month}.zip"
    yield from extract_archive(source, local, funds, month, month)


def extract_archive(source, local, funds, first_month, last_month):
    if not is_zipfile(local):
        with urlopen(source, timeout=45) as response:
            data = response.read()
        with ZipFile(io.BytesIO(data)):
            local.write_bytes(data)

    with ZipFile(local) as archive:
        names = []
        for name in archive.namelist():
            stem = Path(name).stem.lower()
            if stem.startswith(("cda_fie_", "cda_fiim_")):
                period = stem.rsplit("_", 1)[-1]
                if first_month <= period <= last_month or (
                    len(period) == 4 and first_month[:4] <= period <= last_month[:4]
                ):
                    names.append(name)
        if not names:
            raise ValueError(f"No ETF holdings file in {source}")
        for name in names:
            with archive.open(name) as raw:
                stream = io.TextIOWrapper(raw, encoding="latin-1", newline="")
                fields = next(csv.reader([next(stream)], delimiter=";"))
                for line in stream:
                    prefix = line.split(";", 2)
                    if len(prefix) < 3 or prefix[1].strip('"') not in funds:
                        continue
                    row = dict(zip(fields, next(csv.reader([line], delimiter=";"))))
                    cnpj = row.get("CNPJ_FUNDO_CLASSE") or row.get("CNPJ_FUNDO")
                    if cnpj in funds:
                        yield {
                            **{field: row.get(key, "") for key, field in SOURCE_FIELDS.items()},
                            "ticker": funds[cnpj],
                            "fund_cnpj": cnpj,
                            "source_url": source,
                            "source_file": name,
                            "record_type": (
                                "confidential_aggregate" if "_confid_" in name.lower() else "disclosed"
                            ),
                            "public_available_on": "",
                        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", required=True, action="append", help="CDA report month, e.g. 202609")
    parser.add_argument("--fund", action="append", help="CNPJ=TICKER. Defaults to BOVA11, IVVB11 and WRLD11.")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if any(len(month) != 6 or not month.isdecimal() or not 1 <= int(month[-2:]) <= 12
           for month in args.month):
        parser.error("--month requires a valid YYYYMM value")
    funds = dict(fund.split("=", 1) for fund in args.fund) if args.fund else PILOT_FUNDS
    cache = Path(tempfile.gettempdir())
    rows = [row for month in sorted(set(args.month)) for row in extract(month, funds, cache)]
    if not rows:
        parser.error("No holdings matched the selected ETFs and report months")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, [
            "ticker", *SOURCE_FIELDS.values(), "public_available_on",
            "record_type", "source_url", "source_file",
        ], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):,} CDA rows to {args.output}")
