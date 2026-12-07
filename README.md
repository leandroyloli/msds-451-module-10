# MSDS 451 Final Term Project: Multi-Horizon ETF Portfolio Optimizer

**Author:** Leandro Loli · Northwestern University · MSDS 451 Financial Engineering · Fall 2026

This repository builds, backtests, and documents a systematic global ETF portfolio for the **Growth** block of a three-part household mandate (Reserve, Protection, Growth). Capital is split across **three maturity tiers** (70% 20-year Structural, 25% 5-year Trends, 5% 2-year Recent). Inside each tier, analytical **Bayes-Stein** expected-return shrinkage and **Ledoit-Wolf** covariance shrinkage regularize historical inputs before a linear-constrained Sharpe and BCC Data Envelopment Analysis (DEA) optimizer selects weights. Rebalancing runs quarterly (Feb/May/Aug/Nov) on Trading Day 15 with a +/-3 percentage-point drift band.

## Repository Structure

```text
msds-451-module-10/
├── README.md                          # Project overview, reproduction steps, GenAI log
├── 00_shared/
│   ├── pipeline/                      # Data collectors (SEC, CVM, Yahoo), GICS map, study runner
│   ├── data/                          # Cleaned USD prices, reference rates, catalog, provenance
│   ├── figures/                       # Static 2x PNG charts (01 to 07)
│   └── resources/                     # Assignment brief and GenAI usage log
├── 01_mandate/                        # Household allocation blocks (Reserve, Protection, Growth)
├── 02_investment_policy/              # Eligibility screens and 13 look-through policy caps
├── 03_portfolio_construction/
│   ├── portfolio_math.py              # Bayes-Stein, Ledoit-Wolf, HiGHS/SLSQP, ES95, CED90, DEA
│   ├── portfolio-candidates.csv       # Generated feasible candidates (Tier 1)
│   └── current-results.json           # Tier weights, consolidated ETFs, exposure checks
├── 04_portfolio_operation/
│   ├── cost-inputs.csv                # Research cost assumptions (10 bps / 2%) and broker fees
│   ├── rebalance_day_study.py         # Pure calendar and intra-month execution day study
│   └── rebalance-*.csv                # Cadence and trading-day study outputs
├── 05_validation/
│   ├── validation.py                  # Walk-forward engine and 60k paired Monte Carlo simulator
│   ├── 01_backtest/                   # 46m strict SEC and 10y extended monthly returns + decisions
│   ├── 02_monte_carlo/                # 60,000-path scenario summaries (46m and 10y samples)
│   └── 03_results/                    # study-summary.txt and validation-results.json
├── 06_report/
│   ├── Loli-MSDS451-Final-Term-Project.html  # Standalone interactive prospectus
│   ├── Loli-MSDS451-Final-Term-Project.pdf   # Print-ready PDF prospectus
│   └── build_report.py / export_static_artifacts.py
├── 07_presentation/
│   ├── Loli-MSDS451-Final-Presentation.html  # 12-slide deck with speaker notes (press N)
│   └── Loli-MSDS451-Final-Presentation.pdf   # Print version of the deck
└── 08_video/
    └── Loli-MSDS451-Final-Presentation.mp4   # Recorded presentation, about 6 minutes
```

## Key Methodology Summary

- **Universe and data hygiene:** 289 global ETFs cataloged across 44 countries (245 eligible after the >=18-month history, >=$100k/day median USD volume, and holdings checks), backed by 3,724 SEC Form N-PORT filings, CVM CDA archives, and issuer disclosures.
- **3-tier convex architecture:** `w = 0.70 w1 + 0.25 w2 + 0.05 w3`. Because every policy cap is linear in absolute weights, any limit satisfied inside each tier holds automatically on the combined portfolio.
- **Analytical shrinkage:** Jorion (1986) Bayes-Stein return shrinkage and Ledoit & Wolf (2004) covariance shrinkage reduce estimation error when ETFs outnumber months in Tiers 2 and 3, with zero free tuning parameters.
- **Validation:** Tests a strict point-in-time SEC N-PORT walk-forward (46 months, 2023-2026), an extended 10-year walk-forward proxy (119 months, 2017-2026), Q4 2026 recent market events, and 60,000 paired circular block-bootstrap Monte Carlo paths with 3x trade-cost and 2.5x borrow stress.

## Reproducing the Analysis

Requires Python 3.12 with `numpy`, `pandas`, and `scipy` (plus `openpyxl` and `pymupdf` for raw issuer collection, and `playwright` for PDF/PNG export):

```powershell
python 00_shared/pipeline/run_portfolio_study.py --paths 60000
python 06_report/build_report.py
python 06_report/export_static_artifacts.py
```

The 150 MB raw SEC positions cache (`00_shared/data/validation/sec-holdings.csv.gz`) is git-ignored because it exceeds GitHub's 100 MB file limit; rebuild it deterministically with `python 00_shared/pipeline/collect_sec_holdings.py`.

Open [Loli-MSDS451-Final-Term-Project.html](06_report/Loli-MSDS451-Final-Term-Project.html) in any browser for the interactive prospectus, [Loli-MSDS451-Final-Presentation.html](07_presentation/Loli-MSDS451-Final-Presentation.html) for the slide deck (arrow keys to navigate, N for speaker notes, Print / PDF to export), [Loli-MSDS451-Final-Presentation.mp4](08_video/Loli-MSDS451-Final-Presentation.mp4) for the recorded talk, or read [Loli-MSDS451-Final-Term-Project.pdf](06_report/Loli-MSDS451-Final-Term-Project.pdf) and [study-summary.txt](05_validation/03_results/study-summary.txt) directly in VS Code or GitHub.

## GenAI Tools

All investment philosophy, portfolio design, policy limits, experimental hypotheses, report storyline, and conclusions are my own work. I used **OpenAI Codex**, **Google Antigravity**, and **Anthropic Claude** strictly for guided execution of routine tasks (Python coding and debugging, HTML/CSS/SVG formatting, and academic literature lookups). A brief task log is archived in [genai-usage-log.txt](00_shared/resources/genai-usage-log.txt).
