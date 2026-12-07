# ETF data for the Growth portfolio

## Validation refresh

Market data is frozen at 4 December 2026. The expanded research catalog contains **289 ETFs** across 44 countries (**245 eligible** after the 18-month history, US$100k/day median USD volume, and holdings checks), integrating 3,724 public SEC N-PORT XML filings, CVM CDA archives, and issuer disclosures. The [access table](broker-access-observed.csv) records broker-verified listings observed in Avenue and Revolut screenshots.

| Input | File | Scope |
| --- | --- | --- |
| Market | [Daily prices and liquidity](validation/daily-market.csv.gz), [FX](validation/daily-fx.csv.gz), [coverage](validation/market-coverage.csv) | Local and USD prices, volume, provider corporate actions and the actual FX observation date. An FX close may be carried forward for up to seven calendar days. |
| Official reference rates | [USD cash reference](validation/reference-usd-risk-free.csv), [Brazil reference data](validation/reference-brazil.csv), [provenance](validation/reference-sources.csv) | Short U.S. Treasury yield, official BRL FX, daily CDI and monthly IPCA. |
| Public positions | [SEC filing dates](validation/sec-filings.csv), [SEC portfolios](validation/sec-holdings.csv.gz), [GLD trust exposure](validation/gld-sec-exposure.csv) | Filings retain portfolio dates, public filing timestamps and versions. GLD uses the gold share of NAV in public trust filings. |
| CVM positions | [Reports](validation/cvm-reports.csv), [positions](validation/cvm-holdings.csv.gz), [archive provenance](validation/cvm-archives.csv) | The 17 B3 candidates by CNPJ, using disclosed and confidential-aggregate records where available. First publication dates are not verified. |
| International issuer positions | [Positions](validation/issuer-positions.csv.gz), [source coverage](validation/issuer-position-sources.csv) | Nomura 1306, State Street IMID, ES3 and 2821, and Nippon India NIFTYBEES factsheets. The files supply portfolio dates. |
| Research catalog | [Catalog](validation/catalog.csv), [observed brokerage listings](broker-access-observed.csv) | Fee measure, quote venue, data history and brokerage visibility. Brokerage listing evidence is current and does not establish historical access or borrow. |

To refresh, run `collect_validation_market.py`, `collect_reference_rates.py`, `collect_sec_holdings.py`, `collect_cvm_history.py` and `collect_issuer_holdings.py` in [the pipeline directory](../pipeline/) with `--cutoff 2026-12-04`. The SEC and CVM collectors use temporary public-source archives for repeat runs. 

## Starting checkpoint files

The starting universe has 66 exchange-traded products from Checkpoint C. The expansion list adds 11 targets, bringing the research universe to 77. Eligibility depends on the rules in the report and on the data available at each rebalance.

| Input | Coverage and use |
| --- | --- |
| [ETF roster](etf-universe.csv) | 66 tickers with listing market, fund domicile, quote currency and asset class. |
| [Expansion targets](etf-expansion-targets.csv) | 11 new candidates, including five Irish UCITS and six Asia-listed ETFs. Includes share-class ISIN, listing, quote currency, published fee measure and sources. |
| [Prices](market/daily-prices.csv.gz), [liquidity](market/daily-liquidity.csv.gz) and [FX](market/fx.csv.gz) | Daily checkpoint series. All 66 ETFs have price and volume records, with different inception and end dates. The [coverage table](etf-coverage.csv) gives the dates and counts by ETF. Fourteen PIBB11 rows with zero volume and no matching FX have blank USD volume. |
| [ETF fees](etf-fees.csv) | At least one publicly documented annual fee measure per ETF. The measure, source and observation date travel with the value. |
| [Disclosed holdings](holdings/snapshot.csv.gz) | 68,260 source rows across 46 ETFs. Most report dates are in September and October 2026. The [source coverage file](holdings/checkpoint-coverage.csv) records missing classification weights by ETF. |
| [CVM pilot](holdings/cvm-pilot.csv) | 517 report rows for BOVA11, IVVB11 and WRLD11 from August to October 2026. Each row retains its filing ID and source archive. |
| [Benchmark history](benchmark-history.csv) and [US Treasury yield](market/risk-free.csv) | The existing benchmark series and archived three-month US Treasury yield. Choose a risk-free series consistent with the currency used for Sharpe before running the comparison. |
| [Provenance](seed-provenance.json) | Input hashes and aggregate coverage. The [source manifests](provenance/) retain checkpoint source details. |

## Expansion priorities

Review window December 2023 to December 2026. The priorities combine published ETF recommendations, evidence of fund adoption, and the exposure each candidate adds to this project. The order is the project's collection priority.

1. **IMID** gives the project an Irish, accumulating all-cap comparator to VT. Finanztip highlighted the index in 2025 and recommended this share class in its 2026 review. [2025 review](https://www.finanztip.de/daily/mit-diesem-etf-investierst-du-in-99-des-aktienmarktes/) and [2026 comparison](https://www.finanztip.de/indexfonds-etf/msci-acwi-imi/).
2. **EXUS** gives the optimizer a direct developed-market exposure outside the US. It launched in 2024, with assets approaching EUR 7 billion in the December 2026 comparison. [Launch data](https://big-xyt.com/wp-content/uploads/2024/03/European-ETF-Launches-Update-2024-03-13.pdf#page=1) and [justETF profile](https://www.justetf.com/en-de/etf-profile.html?isin=IE0006WW1TQ4).
3. **1306** adds broad Japan equities via Tokyo. The Taiwan and Tokyo stock exchanges identified it as Japan's largest ETF by assets when a Taiwanese feeder launched in 2025. [TWSE announcement](https://twmonthly.twse.com.tw/static/upload/09.18%20%E8%87%BA%E6%97%A5%E9%80%A3%E7%B5%90%E5%BC%8FETF%E6%96%BC%E8%AD%89%E4%BA%A4%E6%89%80%E5%8F%8A%E6%9D%B1%E8%AD%89%E6%89%80%E9%9B%99%E9%82%8A%E6%8E%9B%E7%89%8C%E4%B8%8A%E5%B8%82%EF%BC%81%E4%BA%9E%E6%B4%B2%E8%B3%87%E7%94%A2%E7%AE%A1%E7%90%86%E4%B8%AD%E5%BF%83%E6%94%BF%E7%AD%96%E5%86%8D%E9%80%B2%E4%B8%80%E6%AD%A5.pdf#page=1).

The targets need historical adjusted prices and volume, holdings with publication dates, and actual broker access before they enter the optimizer. Apply the report's age and liquidity screens at each rebalance and verify borrow separately where a short can be opened. The Asian feeds introduce JPY, HKD, TWD, SGD and INR trading lines. Match FX by date and keep currency exposure distinct from the trading line. For Taiwan's 0050, the issuer publishes a tiered management and custody schedule, and the single-rate field is blank until that schedule or a reporting period's effective expense ratio can be used.

## Holdings and exposure

Keep each fund's stable identifier and share class independent of its listing ticker. At the position level, keep the security identifier, parent issuer, weight, asset class, sector, industry, country and security currency. Roll share classes of the same company up to one issuer. Map country and industry with a dated crosswalk and keep unmapped weights visible.

The quote currency is used for trading and currency conversion. The holdings currency in the seed is the security's market currency. Use it as a starting proxy for currency exposure and record hedge positions separately. Cash, derivatives and unclassified positions need explicit treatment. Expand feeder ETFs through their investee funds using the holdings available at the same decision date.

For each rebalance, use the latest statement whose publication date is known and falls on or before that rebalance. Keep the statement date, public availability date and archive version separately. The existing 46 ETF snapshots have no verified public availability date. The snapshot file preserves blank dates and classifications. It can support checks of the exposure logic at a fixed date.

| Universe | First historical source | Join key and check |
| --- | --- | --- |
| US listings | [SEC Form N-PORT datasets](https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets) and [EDGAR filings](https://www.sec.gov/edgar/search/) | Link the filer and fund series to each ETF. Record the report date and public filing date. Verify the disclosure cadence for each fund. |
| Brazil listings | [CVM CDA datasets](https://dados.cvm.gov.br/dataset/fi-doc-cda) | Link the class or fund CNPJ. Check for confidential positions and amended filings before assigning an availability date. |
| Irish UCITS | Issuer holdings files and annual or interim reports, starting with the links in the [checkpoint holdings manifest](provenance/research-inputs-holdings-manifest.json) | Join on share-class ISIN. Track the months and reporting dates the issuer actually publishes. |

Build a coverage table by ETF and rebalance date before choosing the backtest window. Track the latest usable snapshot, its age, and the weight we can classify in each policy dimension. That table shows which ETFs and dates can support a test of all the concentration limits.

The CVM pilot demonstrates the monthly join by CNPJ. It includes fund-level positions and accounting balances. IVVB11 and WRLD11 still require the underlying ETF holdings for company, country, currency and industry limits. The archive provides the holdings date and filing ID. The public availability date remains unverified. [BOVA11 fund rules](https://www.blackrock.com/br/literature/bylaws/ishares-bova11-brl-regulamento-2026-ptbr.pdf#page=1), [IVVB11 fund rules](https://www.blackrock.com/br/literature/bylaws/ishares-ivvb11-brl-regulamento-2026-ptbr.pdf#page=1) and [WRLD11 annual report](https://fnet.bmfbovespa.com.br/fnet/publico/exibirDocumento?id=1204350#page=13).

## Fees, execution and tax

- **Fund fees.** `annual_fee_pct` is in percentage points. A value of `0.15` means 0.15% per year. Keep the scope of the published measure, including whether it covers underlying funds, and the date when known. Fund operating costs already reflected in observed ETF returns should be charged only once.
- **Execution costs.** Collect commissions and exchange fees, bid-ask spreads, conversion costs and short borrow rates and availability. Estimate slippage and the financing or collateral terms where relevant. Record venue, broker assumptions and dates. Volume is an eligibility and liquidity input.
- **Investor tax.** Model a Brazilian-resident individual as the project scenario. Use rules effective at the transaction date and distinguish fund-level withholding, cash distributions and realized gains at investor level. Track fund domicile, underlying jurisdiction, accumulation or distribution, trade lots and cash flows. Check what is already reflected in the return series before applying a tax adjustment. The seed contains no investor-level tax or execution-cost series. [Brazilian Law 14.754/2023](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14754.htm) and [Receita Federal guidance](https://www.gov.br/fazenda/pt-br/acesso-a-informacao/perguntas-frequentes/tributacao-offshore/perguntas-e-respostas-offshores-in-rfb-2-180-22-05-24.pdf).

The [seed script](../pipeline/seed_etf_data.py) rebuilds these tables using Python 3.11+ and the local Checkpoint B and C repositories. The [new fee observations](issuer-fee-observations.csv) are maintained separately from generated outputs.

The [CVM extractor](../pipeline/fetch_cvm_holdings.py) downloads public monthly archives for the selected fund CNPJs. It reuses the downloaded ZIPs in the system temporary directory. CVM publishes amendments, so a later download may return a different version of a report.
