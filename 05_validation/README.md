# 05 · Validation and Simulation

All backtest and Monte Carlo logic lives in [validation.py](validation.py), executed by [run_portfolio_study.py](../00_shared/pipeline/run_portfolio_study.py).

## Walk-Forward Tests
- **Architecture:** At each scheduled review, the optimizer fits three maturity tiers independently (70% 20-year, 25% 5-year, 5% 2-year) using analytical **Bayes-Stein** return shrinkage and **Ledoit-Wolf** covariance shrinkage, then combines their weights linearly.
- **Strict SEC audit (`01_backtest/monthly-returns.csv`):** 46 out-of-sample months (2023-02 to 2026-11) using only point-in-time SEC Form N-PORT filings published before each decision date.
- **Extended 10-year test (`01_backtest/extended-10y-monthly-returns.csv`):** 119 out-of-sample months (2017-01 to 2026-11), covering 2018, COVID-2020, and 2022. Prices and volume remain strictly point-in-time; holdings prior to August 2022 use the earliest public SEC filing as a proxy.
- **Execution and costs:** Quarterly reviews (Feb/May/Aug/Nov) executed on Trading Day 15 when any weight drifts beyond +/-3 percentage points or breaches a policy cap. Net returns deduct 10 bps per dollar traded and 2%/yr annualized borrow cost on shorts. Benchmarks (`SPY`, `VT`, `BOVA11` converted to USD via date-matched FX) reflect embedded fund expenses.

## Paired Block-Bootstrap Monte Carlo
- Resamples matched 6-month circular blocks from realized out-of-sample returns (`02_monte_carlo/scenarios.csv` for the 46m sample and `scenarios-extended-10y.csv` for the 10y sample), preserving cross-strategy co-movement.
- Runs **60,000 paired paths** over 1, 3, 5, and 10-year horizons (plus 3-month and 12-month block-length sensitivity checks).
- Applies a **cost stress test** (30 bps trade cost and 5%/yr short borrow) on the identical return draws.
- Consolidated text and JSON summaries are written to `03_results/study-summary.txt` and `03_results/validation-results.json`.
