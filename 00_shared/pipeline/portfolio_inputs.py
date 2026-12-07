"""Build dated ETF exposures and price eligibility from the collected inputs."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from industry_groups import group_label


DATA = Path(__file__).resolve().parents[1] / "data"
VALIDATION = DATA / "validation"
BENCHMARKS = ("SPY", "VT", "BOVA11")
NULL = {"", "-", "N/A", "NAN", "NONE", "000000000", "UNKNOWN"}
DIMENSIONS = ("company", "industry", "country", "currency")
USD_HEDGED_CLASSES = {"AGGU", "BNDX", "EMUU", "IJPD", "ISFD", "XEOU"}
COUNTRIES = {
    "UNITED STATES": "US", "BRAZIL": "BR", "JAPAN": "JP", "CHINA": "CN", "HONG KONG": "HK",
    "UNITED KINGDOM": "GB", "CANADA": "CA", "FRANCE": "FR", "GERMANY": "DE", "INDIA": "IN",
    "KOREA (SOUTH)": "KR", "SOUTH KOREA": "KR", "KOREA, REPUBLIC OF": "KR", "TAIWAN": "TW",
    "AUSTRALIA": "AU", "SINGAPORE": "SG", "SWITZERLAND": "CH", "NETHERLANDS": "NL", "SWEDEN": "SE",
    "DENMARK": "DK", "ITALY": "IT", "SPAIN": "ES", "FINLAND": "FI", "NORWAY": "NO",
    "BELGIUM": "BE", "IRELAND": "IE", "ISRAEL": "IL", "MEXICO": "MX", "INDONESIA": "ID",
    "THAILAND": "TH", "MALAYSIA": "MY", "SOUTH AFRICA": "ZA", "SAUDI ARABIA": "SA",
    "AUSTRIA": "AT", "PORTUGAL": "PT", "GREECE": "GR", "LUXEMBOURG": "LU", "POLAND": "PL",
    "TURKEY": "TR", "TURKIYE": "TR", "CHILE": "CL", "COLOMBIA": "CO", "PERU": "PE",
    "ARGENTINA": "AR", "VIETNAM": "VN", "PHILIPPINES": "PH", "NEW ZEALAND": "NZ",
    "CZECH REPUBLIC": "CZ", "HUNGARY": "HU", "UNITED ARAB EMIRATES": "AE", "QATAR": "QA",
    "KUWAIT": "KW", "EGYPT": "EG", "CAYMAN ISLANDS": "KY", "BERMUDA": "BM", "JERSEY": "JE",
    "GUERNSEY": "GG", "PANAMA": "PA", "URUGUAY": "UY",
}
COUNTRY_CURRENCY = {
    "US": "USD", "PR": "USD", "PA": "USD", "EC": "USD", "BM": "USD", "KY": "USD", "VG": "USD",
    "BR": "BRL", "JP": "JPY", "CN": "CNY", "HK": "HKD", "GB": "GBP", "JE": "GBP", "GG": "GBP",
    "CA": "CAD", "AU": "AUD", "NZ": "NZD", "CH": "CHF", "SE": "SEK", "DK": "DKK", "NO": "NOK",
    "IN": "INR", "KR": "KRW", "TW": "TWD", "SG": "SGD", "IL": "ILS", "MX": "MXN", "ID": "IDR",
    "TH": "THB", "MY": "MYR", "ZA": "ZAR", "SA": "SAR", "PL": "PLN", "TR": "TRY", "CL": "CLP",
    "CO": "COP", "PE": "PEN", "AR": "ARS", "VN": "VND", "PH": "PHP", "CZ": "CZK", "HU": "HUF",
    "AE": "AED", "QA": "QAR", "KW": "KWD", "EG": "EGP", "RO": "RON", "IS": "ISK",
    "DE": "EUR", "FR": "EUR", "NL": "EUR", "IT": "EUR", "ES": "EUR", "BE": "EUR", "FI": "EUR",
    "IE": "EUR", "AT": "EUR", "PT": "EUR", "GR": "EUR", "LU": "EUR", "CY": "EUR", "MT": "EUR",
    "EE": "EUR", "LV": "EUR", "LT": "EUR", "SK": "EUR", "SI": "EUR", "HR": "EUR",
}
_CORP_STOP = {
    "INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED",
    "PLC", "SA", "NV", "AG", "SE", "AB", "ASA", "OYJ", "OY", "KK", "SPA", "SRL",
    "GMBH", "KGAA", "SCA", "HOLDING", "HOLDINGS", "HLDGS", "HLDG", "GROUP", "GRP",
    "CLASS", "CL", "ORD", "ORDINARY", "SHS", "SHARES", "REG", "REGISTERED", "ADR", "ADS",
    "SPONSORED", "COMMON", "STOCK", "NEW", "THE", "PUBLIC", "BERHAD", "BHD", "TBK", "PT",
    "PTE", "PCL", "SAB", "DE", "CV", "AS", "A", "B", "C", "H", "N", "S",
}
_EQUITY_CLASSES = {
    "EQUITY", "ACOES", "AÇÕES", "ACOES E OUTROS TVM CEDIDOS EM EMPRESTIMO",
    "AÇÕES E OUTROS TVM CEDIDOS EM EMPRÉSTIMO", "BRAZILIAN DEPOSITORY RECEIPT - BDR",
    "OPAQUE UNDERLYING ETF",
}
# Verified GICS Level-2 industry groups for frontier-market, recent-IPO, and thematic issuers
# absent from the MSCI ACWI / VT base snapshots (keeps unclassified industry near zero).
SUPPLEMENTAL_INDUSTRY = {
    # Argentina (ARGT)
    "YPF SOCIEDAD ANONIMA": "ENERGY",
    "VISTA ENERGY": "ENERGY",
    "TRANSPORTADORA DE GAS DEL SUR": "ENERGY",
    "GRUPO FINANCIERO GALICIA": "BANKS",
    "BANCO MACRO": "BANKS",
    "BANCO BBVA ARGENTINA": "BANKS",
    "GRUPO SUPERVIELLE": "BANKS",
    "PAMPA ENERGIA": "UTILITIES",
    "CENTRAL PUERTO": "UTILITIES",
    "EDENOR": "UTILITIES",
    "EMPRESA DISTRIBUIDORA Y COMERCIALIZADORA NORTE": "UTILITIES",
    "TELECOM ARGENTINA": "TELECOMMUNICATION SERVICES",
    "LOMA NEGRA": "MATERIALS",
    "TERNIUM": "MATERIALS",
    "CRESUD": "FOOD, BEVERAGE & TOBACCO",
    "ADECOAGRO": "FOOD, BEVERAGE & TOBACCO",
    "IRSA INVERSIONES Y REPRESENTACIONES": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "CORPORACION AMERICA AIRPORTS": "TRANSPORTATION",
    "BIOCERES CROP SOLUTIONS": "MATERIALS",
    "DESPEGAR COM": "CONSUMER SERVICES",
    "GLOBANT": "SOFTWARE & SERVICES",
    # Vietnam (VNM)
    "VINHOMES JSC": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "VINGROUP JSC": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "VINCOM RETAIL JSC": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "KHANG DIEN HOUSE TRADING AND INVESTMENT JSC": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "NO VA LAND INVESTMENT JSC": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "PHAT DAT REAL ESTATE DEVELOPMENT": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "NAM LONG INVESTMENT": "REAL ESTATE MANAGEMENT & DEVELOPMENT",
    "MASAN": "FOOD, BEVERAGE & TOBACCO",
    "MASAN CONSUMER": "FOOD, BEVERAGE & TOBACCO",
    "VIETNAM DAIRY PRODUCTS JSC": "FOOD, BEVERAGE & TOBACCO",
    "SAIGON BEER ALCOHOL BEVERAGE": "FOOD, BEVERAGE & TOBACCO",
    "BANK FOR FOREIGN TRADE OF VIETNAM JSC": "BANKS",
    "VIETNAM JOINT STOCK COMMERCIAL BANK FOR INDUSTRY AND TRADE": "BANKS",
    "VIETNAM PROSPERITY JSC BANK": "BANKS",
    "MILITARY COMMERCIAL JOINT STOCK BANK": "BANKS",
    "SAIGON THUONG TIN COMMERCIAL JSB": "BANKS",
    "HOA PHAT JSC": "MATERIALS",
    "DUC GIANG CHEMICALS JSC": "MATERIALS",
    "PETROVIETNAM FERTILIZER AND CHEMICALS": "MATERIALS",
    "VPS SECURITIES JSC": "FINANCIAL SERVICES",
    "SSI SECURITIES": "FINANCIAL SERVICES",
    "VIX SECURITIES JSC": "FINANCIAL SERVICES",
    "VNDIRECT SECURITIES": "FINANCIAL SERVICES",
    "VIETCAP SECURITIES JSC": "FINANCIAL SERVICES",
    "HO CHI MINH CITY SECURITIES": "FINANCIAL SERVICES",
    "FPT": "SOFTWARE & SERVICES",
    "MOBILE WORLD INVESTMENT": "CONSUMER DISCRETIONARY DISTRIBUTION & RETAIL",
    "VIETJET AVIATION JSC": "TRANSPORTATION",
    "GEMADEPT": "TRANSPORTATION",
    "PETROVIETNAM GAS JSC": "UTILITIES",
    "PETROVIETNAM POWER": "UTILITIES",
    "PETROVIETNAM TECHNICAL SERVICES": "ENERGY",
    "VIETNAM NATIONAL PETROLEUM": "ENERGY",
    # Recent IPOs & Fintech/Cyber/Gold Miners (ARKF, ARKW, BUG, IHAK, GDXJ)
    "CIRCLE INTERNET": "FINANCIAL SERVICES",
    "ARK 21SHARES BITCOIN ETF": "FINANCIAL SERVICES",
    "3IQ SOLANA STAKING ETF": "FINANCIAL SERVICES",
    "3IQ ETHER STAKING ETF": "FINANCIAL SERVICES",
    "BULLISH": "FINANCIAL SERVICES",
    "ETORO": "FINANCIAL SERVICES",
    "KLARNA": "FINANCIAL SERVICES",
    "CHIME FINANCIAL": "FINANCIAL SERVICES",
    "SAILPOINT": "SOFTWARE & SERVICES",
    "NETSKOPE": "SOFTWARE & SERVICES",
    "RUBRIK": "SOFTWARE & SERVICES",
    "ONEIDENTITY": "SOFTWARE & SERVICES",
    "COREWEAVE": "SOFTWARE & SERVICES",
    "FIGMA": "SOFTWARE & SERVICES",
    "COEUR MINING": "MATERIALS",
    "ALAMOS GOLD": "MATERIALS",
    "EQUINOX GOLD": "MATERIALS",
    "ENDEAVOUR MINING": "MATERIALS",
    "IAMGOLD": "MATERIALS",
    "INDUSTRIAS PENOLES": "MATERIALS",
    "HECLA MINING": "MATERIALS",
    "FIRST MAJESTIC SILVER": "MATERIALS",
    "DPM METALS": "MATERIALS",
    "G MINING VENTURES": "MATERIALS",
    "DUNDEE PRECIOUS METALS": "MATERIALS",
    "PERSEUS MINING": "MATERIALS",
    "WEST AFRICAN RESOURCES": "MATERIALS",
    "GENESIS MINERALS": "MATERIALS",
    "CAPRICORN METALS": "MATERIALS",
    "RAMELIUS RESOURCES": "MATERIALS",
    "EMERALD RESOURCES": "MATERIALS",
    "VAULT MINERALS": "MATERIALS",
    "ORLA MINING": "MATERIALS",
    "ARTEMIS GOLD": "MATERIALS",
    "SKEENA RESOURCES": "MATERIALS",
    "NEW GOLD": "MATERIALS",
    "TOREX GOLD RESOURCES": "MATERIALS",
    "K92 MINING": "MATERIALS",
    "LUNDIN GOLD": "MATERIALS",
    "TRIPLE FLAG PRECIOUS METALS": "MATERIALS",
    "OSISKO GOLD ROYALTIES": "MATERIALS",
    "SANDSTORM GOLD": "MATERIALS",
    "ROYAL GOLD": "MATERIALS",
    "PAN AMERICAN SILVER": "MATERIALS",
    "B2GOLD": "MATERIALS",
    "HARMONY GOLD MINING": "MATERIALS",
    "DRDGOLD": "MATERIALS",
    "CENTAMIN": "MATERIALS",
    "ELDORADO GOLD": "MATERIALS",
    "CENTERRA GOLD": "MATERIALS",
    "SSR MINING": "MATERIALS",
    "OCEANAGOLD": "MATERIALS",
    "MAG SILVER": "MATERIALS",
    "SILVERCREST METALS": "MATERIALS",
    "FORTUNA MINING": "MATERIALS",
    "ENDEAVOUR SILVER": "MATERIALS",
}


@lru_cache(maxsize=None)
def clean(value):
    label = str(value).strip().upper()
    return "" if label in NULL else label


@lru_cache(maxsize=None)
def country_code(value):
    value = clean(value)
    return COUNTRIES.get(value, value)


@lru_cache(maxsize=None)
def norm_name(value):
    text = clean(value)
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    tokens = [tok for tok in re.sub(r"[^A-Z0-9]+", " ", text).split() if tok not in _CORP_STOP]
    return " ".join(tokens)


def _merge_info(existing, incoming):
    if not existing:
        return incoming
    return tuple(a or b for a, b in zip(existing, incoming, strict=True))


@dataclass
class Exposure:
    maps: dict
    unknown: dict
    cash: float
    date: str
    available: str
    source: str


def exposures(rows, cash, date, source, available=""):
    maps = {dim: Counter() for dim in DIMENSIONS}
    unknown = Counter()
    total = 0.0
    for weight, company, industry, country, currency, equity in rows:
        if not np.isfinite(weight) or weight <= 0:
            continue
        total += weight
        labels = {"company": company, "industry": industry, "country": country, "currency": currency}
        for dim, label in labels.items():
            if dim in {"company", "industry", "country"} and not equity:
                continue
            if label:
                maps[dim][label] += weight
            else:
                unknown[dim] += weight
    remainder = max(0, 1 - total - cash)
    # Any unaccounted margin may be equity or cash, so retain upper bounds.
    for dim in DIMENSIONS:
        unknown[dim] += remainder
    return Exposure(maps, dict(unknown), cash, date, available, source)


class Inputs:
    def __init__(self):
        self.roster = pd.read_csv(VALIDATION / "universe.csv", dtype=str).fillna("").set_index("ticker")
        market = pd.read_csv(VALIDATION / "daily-market.csv.gz",
                             dtype={"ticker": str}, parse_dates=["date"])
        self.daily = market.pivot(index="date", columns="ticker", values="adjusted_close_usd").sort_index()
        self.monthly = self.daily.resample("ME").last(min_count=1).pct_change(fill_method=None)
        self.volume = market.pivot(index="date", columns="ticker", values="dollar_volume_usd").sort_index()
        ref = pd.read_csv(VALIDATION / "reference-usd-risk-free.csv", parse_dates=["date"]).set_index("date")
        self.rf = (1 + ref["annual_yield_pct"].resample("ME").last() / 100) ** (1 / 12) - 1
        self.brokers = pd.read_csv(DATA / "broker-access-observed.csv", dtype=str)
        self.brokers = self.brokers.groupby("ticker")["broker"].agg(lambda x: " / ".join(sorted(set(x)))).to_dict()

        self.ids = {}
        self.names = {}
        self.norm_names = {}

        def index_record(keys, name, info):
            if not any(info):
                return
            for key in keys:
                if key:
                    self.ids[key] = _merge_info(self.ids.get(key), info)
            cname = clean(name)
            if cname:
                self.names[cname] = _merge_info(self.names.get(cname), info)
            nname = norm_name(name)
            if nname and len(nname) >= 3:
                self.norm_names[nname] = _merge_info(self.norm_names.get(nname), info)

        # Pass 1: index snapshot checkpoint holdings (VT, VEA, VWO, VXUS, SPY, IWDA, etc.)
        seed = pd.read_csv(DATA / "holdings/snapshot.csv.gz", dtype=str).fillna("")
        for row in seed.sort_values("as_of").itertuples(index=False):
            klass = clean(row.asset_class)
            if "OPAQUE" in klass or ("CASH" in klass and "COLLATERAL" not in klass):
                continue
            ind = group_label(row.industry) or group_label(row.sector)
            cty = country_code(row.country)
            cur = clean(row.currency) or COUNTRY_CURRENCY.get(cty, "")
            info = (clean(row.issuer_id), ind, cty, cur)
            keys = {clean(row.cusip), clean(row.sedol), clean(row.security_id)} - {""}
            index_record(keys, row.issuer_name, info)

        # Pass 2: index issuer-positions (IMID has ~5,000 global stocks with ISIN + GICS industry)
        issuer_path = VALIDATION / "issuer-positions.csv.gz"
        issuer = pd.read_csv(issuer_path, dtype=str).fillna("") if issuer_path.is_file() else pd.DataFrame()
        if not issuer.empty:
            for row in issuer.itertuples(index=False):
                ind = group_label(row.industry_label)
                cty = country_code(row.reported_country)
                cur = clean(row.security_currency) or COUNTRY_CURRENCY.get(cty, "")
                info = ("", ind, cty, cur)
                keys = {clean(row.isin)} - {""}
                index_record(keys, row.position_name, info)

        # Pass 3: index deduplicated SEC N-PORT metadata (ISIN, CUSIP, LEI, country, currency)
        sec = pd.read_csv(VALIDATION / "sec-filings.csv", dtype=str).fillna("")
        self.filings = sec.set_index("filing_id", drop=False)
        positions = pd.read_csv(VALIDATION / "sec-holdings.csv.gz", dtype=str).fillna("")
        eq_pos = positions[positions["asset_category"].isin({"EC", "EP"})]
        dedup = eq_pos.drop_duplicates(
            subset=["isin", "cusip", "issuer_lei", "position_name", "reported_investment_country", "security_currency"]
        )
        for row in dedup.itertuples(index=False):
            cty = country_code(row.reported_investment_country)
            cur = clean(row.security_currency) or COUNTRY_CURRENCY.get(cty, "")
            lei = clean(row.issuer_lei)
            cusip = clean(row.cusip)
            isin = clean(row.isin)
            known = self.classify(isin, cusip, row.position_name, lei)
            company = known[0] or lei or (cusip[:6] if len(cusip) >= 6 else "") or clean(row.position_name)
            info = (company, known[1], cty or known[2], cur or known[3])
            keys = {isin, cusip, lei} - {""}
            index_record(keys, row.position_name, info)

        # Build latest issuer-checkpoint exposures (with enrichment & opaque safety)
        self.latest = {}
        for ticker, group in seed.groupby("etf"):
            rows = []
            cash = 0.0
            for row in group.itertuples(index=False):
                weight = float(row.weight)
                klass = clean(row.asset_class)
                if "CASH" in klass and "COLLATERAL" not in klass:
                    cash += max(0, weight)
                    continue
                if "OPAQUE" in klass:
                    # Opaque underlying ETFs must count as unclassified across all equity dimensions.
                    rows.append((weight, "", "", "", "", True))
                    continue
                equity = klass in _EQUITY_CLASSES
                info = self.classify(row.security_id, row.cusip, row.issuer_name, row.sedol)
                company = clean(row.issuer_id) or info[0]
                ind = group_label(row.industry) or group_label(row.sector) or info[1]
                cty = country_code(row.country) or info[2]
                cur = clean(row.currency) or info[3] or COUNTRY_CURRENCY.get(cty, "")
                rows.append((weight, company, ind, cty, cur, equity))
            self.latest[ticker] = exposures(rows, cash, group["as_of"].max(), "issuer checkpoint")

        if not issuer.empty:
            for (ticker, day), group in issuer.groupby(["ticker", "holdings_as_of"]):
                if ticker not in self.roster.index:
                    continue
                rows = []
                is_eq = self.roster.loc[ticker, "asset_class"] == "Equity"
                for row in group.itertuples(index=False):
                    info = self.classify(row.isin, "", row.position_name)
                    label = group_label(row.industry_label) or info[1]
                    cty = country_code(row.reported_country) or info[2]
                    cur = clean(row.security_currency) or info[3] or COUNTRY_CURRENCY.get(cty, "")
                    company = info[0] or clean(row.isin) or clean(row.position_name)
                    rows.append((float(row.weight_pct_of_nav) / 100, company, label, cty, cur, is_eq))
                if rows and (ticker not in self.latest or day > self.latest[ticker].date):
                    self.latest[ticker] = exposures(rows, 0.0, day, "issuer file")

        self.sec_exposures = {}
        ticker_is_eq = (self.roster["asset_class"] == "Equity").to_dict()
        for filing, group in positions.groupby("filing_id", sort=False):
            file = self.filings.loc[filing]
            is_eq_etf = ticker_is_eq.get(file.ticker, True)
            rows = []
            cash = float(file.separately_reported_cash_usd or 0) / max(1, float(file.fund_nav_usd or 0))
            for row in group.itertuples(index=False):
                weight = float(row.weight_pct_of_fund_nav or 0) / 100
                acat = clean(row.asset_category)
                if acat == "STIV":
                    cash += max(0, weight)
                    continue
                info = self.classify(row.isin, row.cusip, row.position_name, row.issuer_lei)
                company = info[0] or clean(row.issuer_lei) or clean(row.cusip)[:6] or clean(row.position_name)
                cty = country_code(row.reported_investment_country) or info[2]
                cur = clean(row.security_currency) or info[3] or COUNTRY_CURRENCY.get(cty, "")
                rows.append((weight, company, info[1], cty, cur, is_eq_etf and acat in {"EC", "EP"}))
            self.sec_exposures[filing] = exposures(rows, cash, file.holdings_as_of, "SEC N-PORT", file.public_available_on)
        self.sec_by_ticker = {
            ticker: sorted((self.sec_exposures[f] for f in group["filing_id"]),
                           key=lambda e: (e.date, e.available), reverse=True)
            for ticker, group in sec.groupby("ticker")
        }
        gold_path = VALIDATION / "gld-sec-exposure.csv"
        if gold_path.is_file():
            gold = pd.read_csv(gold_path, dtype=str).fillna("")
            for ticker, group in gold.groupby("ticker"):
                self.sec_by_ticker[ticker] = [
                    exposures([(float(row.gold_to_net_assets), "", "", "",
                                getattr(row, "exposure_currency", "") or "XAU", False)], 0,
                              row.holdings_as_of, "SEC commodity/crypto trust filing", row.public_available_on)
                    for row in group.sort_values(["holdings_as_of", "public_available_on"], ascending=False).itertuples(index=False)
                ]

    def classify(self, isin, cusip, name, extra=""):
        merged = ("", "", "", "")
        for key in (clean(isin), clean(cusip), clean(extra)):
            if key and key in self.ids:
                merged = _merge_info(merged, self.ids[key])
        cname = clean(name)
        if cname and cname in self.names:
            merged = _merge_info(merged, self.names[cname])
        nname = norm_name(name)
        if nname:
            if nname in self.norm_names:
                merged = _merge_info(merged, self.norm_names[nname])
            if not merged[1] and nname in SUPPLEMENTAL_INDUSTRY:
                merged = (merged[0], SUPPLEMENTAL_INDUSTRY[nname], merged[2], merged[3])
        return merged

    def book(self, as_of, current=False, fallback_earliest=False):
        as_of = pd.Timestamp(as_of).normalize()
        result = {}
        day = as_of.date().isoformat()
        for ticker, reports in self.sec_by_ticker.items():
            for report in reports:
                if report.available < day and (as_of - pd.Timestamp(report.date)).days <= 220:
                    result[ticker] = report
                    break
            if fallback_earliest and ticker not in result and reports:
                # Extended historical proxy before SEC Form N-PORT filings existed (pre-2022-08):
                # use earliest known SEC filing while still enforcing point-in-time prices and volume.
                result[ticker] = reports[-1]
        if current or fallback_earliest:
            for ticker, report in self.latest.items():
                if (current and report.date <= day and (ticker not in result or report.date >= result[ticker].date)) or (
                    fallback_earliest and ticker not in result
                ):
                    # Do not let an incomplete issuer checkpoint overwrite a cleaner SEC N-PORT filing.
                    if ticker in result:
                        sec_unk = sum(result[ticker].unknown.get(d, 0) for d in ("industry", "country", "currency"))
                        chk_unk = sum(report.unknown.get(d, 0) for d in ("industry", "country", "currency"))
                        if chk_unk > sec_unk + 0.005:
                            continue
                    result[ticker] = report
        for ticker in result.keys() & USD_HEDGED_CLASSES:
            report = result[ticker]
            result[ticker] = replace(report, maps={**report.maps, "currency": Counter({"USD": 1.0})},
                                     unknown={**report.unknown, "currency": 0.0})
        return result

    def eligible(self, as_of, book):
        day = pd.Timestamp(as_of)
        returns = self.monthly.loc[:day].tail(18)
        full_ret = self.monthly.loc[:day]
        volume = self.volume.loc[(day - pd.DateOffset(months=6)):day]
        # Exclude price series with unadjusted split anomalies (>400% single-month jump, e.g. 1306.T).
        clean_prices = full_ret.max() <= 4.0
        has_counts = (returns.count() >= 18) & (volume.count() >= 100) & clean_prices
        candidates = [t for t in has_counts[has_counts].index if t in book
                      and self.roster.loc[t, "asset_class"] in {"Equity", "Fixed income", "Gold", "Crypto"}]
        if not candidates:
            return []
        med_vol = volume[candidates].median()
        return [t for t in candidates if pd.notna(med_vol[t]) and med_vol[t] >= 1e5]
