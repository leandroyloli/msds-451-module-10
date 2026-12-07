# 02 · Investment Policy

All candidate portfolios must satisfy the following eligibility screens and linear look-through concentration caps at every rebalance date (implemented in [portfolio_math.py](../03_portfolio_construction/portfolio_math.py)):

## Eligibility Screens
- **History:** At least 18 complete monthly USD returns (plus full window coverage for each maturity tier).
- **Liquidity:** At least 100 daily trading observations and >= US$100,000 median daily trading value over the prior 6 months.
- **Transparency:** Point-in-time underlying holdings data (SEC N-PORT, CVM CDA, or issuer disclosure).

## Hard Portfolio Limits (`sum |w_i| = 100%`)
- **Asset classes:** Equities 70-100%, Bonds <= 30%, Gold <= 10%, Crypto <= 5%, Cash inside ETFs <= 2%.
- **Look-through concentration:** Single ETF <= 20%, Company group <= 10%, GICS Industry group <= 25%, Equity country <= 50% of equity sleeve, Currency (after hedges) <= 50%.
- **Conservative unknown treatment:** Undisclosed industry, country, and currency shares are conservatively added to every bounded group so opaque ETFs cannot bypass policy limits.
