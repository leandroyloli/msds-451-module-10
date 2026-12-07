"""Pure optimizer-agnostic calendar study and intra-month rebalance execution study.

Isolates pure calendar effects (quarterly phase and intra-month trading days D1..D21)
using a neutral 1/N equal-weight portfolio across all eligible ETFs (no optimizer,
no shrinkage, no DEA) over 10-year (2017-2026) and 20-year (2006-2026) windows.
Also replays realized strategy decisions across execution days for confirmation.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.extend([str(ROOT / "03_portfolio_construction"), str(ROOT / "05_validation")])

from portfolio_math import Model, sample_metrics
from validation import drawdown


def _prepare_month_blocks(daily, monthly, tickers, first, last):
    """Pre-slice daily price arrays per month for fast vectorized 1/N simulation."""
    dates = monthly.loc[first:last].index
    daily_sub = daily[tickers].to_numpy(dtype=float)
    daily_idx = daily.index
    monthly_sub = monthly[tickers]
    n_assets = len(tickers)

    blocks = []
    for dec, nxt in zip(dates[:-1], dates[1:], strict=True):
        # Prior close for each asset on or before decision month-end
        pre_pos = daily_idx.searchsorted(dec, side="right")
        end_pos = daily_idx.searchsorted(nxt, side="right")
        seq = daily_sub[pre_pos:end_pos]
        if len(seq) == 0:
            continue
        # Forward-filled last valid price up to dec
        last_slice = daily_sub[:pre_pos]
        last_p = np.full(n_assets, np.nan)
        for col in range(n_assets):
            col_vals = last_slice[:, col]
            finite = np.flatnonzero(np.isfinite(col_vals))
            if len(finite):
                last_p[col] = col_vals[finite[-1]]
        hist = monthly_sub.loc[:dec].tail(18)
        eligible_mask = hist.notna().all(axis=0).to_numpy() & np.isfinite(last_p) & (last_p > 0)
        blocks.append((nxt, last_p, seq, eligible_mask))
    return blocks


def simulate_pure_1n(blocks, rf_series, freq=3, phase=1, exec_day_offset=14, trade_cost=0.001):
    """Run a pure 1/N equal-weight ETF portfolio on pre-sliced monthly blocks."""
    n_assets = blocks[0][1].shape[0]
    holding = np.zeros(n_assets, dtype=float)
    has_holding = False
    rets, turns, dates = [], [], []

    for idx, (nxt, last_p_init, seq, eligible_mask) in enumerate(blocks):
        rebal = (idx % freq == phase % freq) or (not has_holding)
        if rebal:
            cnt = int(eligible_mask.sum())
            target = np.where(eligible_mask, 1.0 / max(1, cnt), 0.0)
        else:
            target = holding

        n_days = seq.shape[0]
        trade_idx = (n_days - 1) if exec_day_offset < 0 else min(int(exec_day_offset), n_days - 1)
        last_p = last_p_init.copy()
        h = holding.copy()
        pending = (np.abs(target - h) > 1e-9) if rebal else np.zeros(n_assets, dtype=bool)
        nav, turn = 1.0, 0.0

        for day_i in range(n_days):
            close = seq[day_i]
            valid = np.isfinite(close)
            ok = valid & np.isfinite(last_p) & (last_p > 0)
            if np.any(h != 0):
                fac = np.ones(n_assets, dtype=float)
                fac[ok] = close[ok] / last_p[ok]
                chg = h * (fac - 1.0)
                nav += float(chg.sum())
                h += chg
            if day_i >= trade_idx and pending.any():
                fill = valid & pending
                if fill.any():
                    desired = target[fill] * nav
                    traded = float(np.abs(desired - h[fill]).sum())
                    nav -= traded * trade_cost
                    turn += traded
                    h[fill] = desired
                    pending[fill] = False
            last_p[valid] = close[valid]

        rets.append(float(nav - 1.0))
        turns.append(turn)
        dates.append(nxt)
        holding = h / nav
        has_holding = True

    arr = np.asarray(rets, dtype=float)
    rf = rf_series.reindex(pd.DatetimeIndex(dates)).ffill().fillna(0).to_numpy()
    m = sample_metrics(arr[:, None], rf)[0]
    return {
        "cagr": float(m[0]),
        "vol": float(m[1]),
        "sharpe": float(m[4]),
        "max_drawdown": drawdown(arr),
        "ending_wealth": float(np.prod(1.0 + arr)),
        "turnover_annual": float(np.mean(turns) * 12.0),
    }


def run_pure_calendar_study(daily=None, rf_series=None, trade_cost=0.001):
    """Compute optimizer-agnostic 1/N pure calendar phases and D1..D21 execution days."""
    val_dir = ROOT / "00_shared/data/validation"
    if daily is None:
        mkt = pd.read_csv(val_dir / "daily-market.csv.gz", usecols=["date", "ticker", "adjusted_close_usd"], parse_dates=["date"])
        daily = mkt.pivot(index="date", columns="ticker", values="adjusted_close_usd").sort_index()
    if rf_series is None:
        ref = pd.read_csv(val_dir / "reference-usd-risk-free.csv", parse_dates=["date"]).set_index("date")
        rf_series = (1 + ref["annual_yield_pct"].resample("ME").last() / 100) ** (1 / 12) - 1
    univ_df = pd.read_csv(val_dir / "universe.csv").set_index("ticker")
    tickers = [t for t in daily.columns if t in univ_df.index]
    monthly = daily[tickers].resample("ME").last().pct_change(fill_method=None)

    blocks_10y = _prepare_month_blocks(daily, monthly, tickers, "2017-01-31", "2026-11-30")
    blocks_20y = _prepare_month_blocks(daily, monthly, tickers, "2006-12-31", "2026-11-30")

    phase_specs = [
        ("q_feb", "Feb/May/Aug/Nov", 3, 1),
        ("q_jan", "Jan/Apr/Jul/Oct", 3, 0),
        ("q_mar", "Mar/Jun/Sep/Dec", 3, 2),
        ("monthly", "Monthly (1m)", 1, 0),
    ]
    phases_10y, phases_20y, phase_csv = {}, {}, []
    for key, label, freq, phase in phase_specs:
        r10 = simulate_pure_1n(blocks_10y, rf_series, freq=freq, phase=phase, exec_day_offset=14, trade_cost=trade_cost)
        r20 = simulate_pure_1n(blocks_20y, rf_series, freq=freq, phase=phase, exec_day_offset=14, trade_cost=trade_cost)
        phases_10y[key] = {"label": label, **r10}
        phases_20y[key] = {"label": label, **r20}
        phase_csv.append({
            "schedule": label, "key": key,
            "cagr_10y": r10["cagr"], "sharpe_10y": r10["sharpe"], "max_dd_10y": r10["max_drawdown"], "turnover_10y": r10["turnover_annual"],
            "cagr_20y": r20["cagr"], "sharpe_20y": r20["sharpe"], "max_dd_20y": r20["max_drawdown"], "turnover_20y": r20["turnover_annual"],
        })

    days_10y, days_20y, day_csv = [], [], []
    base_10 = None
    base_20 = None
    for d in range(21):
        r10 = simulate_pure_1n(blocks_10y, rf_series, freq=3, phase=1, exec_day_offset=d, trade_cost=trade_cost)
        r20 = simulate_pure_1n(blocks_20y, rf_series, freq=3, phase=1, exec_day_offset=d, trade_cost=trade_cost)
        if base_10 is None:
            base_10, base_20 = r10["cagr"], r20["cagr"]
        d10_bps = round((r10["cagr"] - base_10) * 10000, 1)
        d20_bps = round((r20["cagr"] - base_20) * 10000, 1)
        days_10y.append({"day": d + 1, "offset": d, "delta_bps": d10_bps, **r10})
        days_20y.append({"day": d + 1, "offset": d, "delta_bps": d20_bps, **r20})
        day_csv.append({
            "day": d + 1,
            "cagr_10y": r10["cagr"], "delta_10y_bps": d10_bps, "sharpe_10y": r10["sharpe"],
            "cagr_20y": r20["cagr"], "delta_20y_bps": d20_bps, "sharpe_20y": r20["sharpe"],
        })

    pd.DataFrame(phase_csv).to_csv(ROOT / "04_portfolio_operation/pure-calendar-phases.csv", index=False)
    pd.DataFrame(day_csv).to_csv(ROOT / "04_portfolio_operation/pure-calendar-days.csv", index=False)

    return {
        "method": "Pure 1/N equal-weight across all eligible ETFs (>=18m history, 10 bps trade cost, no optimizer)",
        "windows": {"10y": "2017-01 to 2026-11 (119m)", "20y": "2006-12 to 2026-11 (239m)"},
        "phases_10y": phases_10y,
        "phases_20y": phases_20y,
        "days_10y": days_10y,
        "days_20y": days_20y,
    }


def main():
    pure = run_pure_calendar_study()
    val_json = ROOT / "05_validation/03_results/validation-results.json"
    if val_json.exists():
        payload = json.loads(val_json.read_text(encoding="utf-8"))
        payload["pure_calendar"] = pure
        val_json.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print("Embedded pure_calendar into validation-results.json")

    print("PURE 1/N PHASES (10y / 20y, Day 15):")
    for k in ("q_feb", "q_jan", "q_mar", "monthly"):
        a, b = pure["phases_10y"][k], pure["phases_20y"][k]
        print(f"  {a['label']:<16} 10y: {100*a['cagr']:6.2f}% (Sh {a['sharpe']:.2f}, Turn {100*a['turnover_annual']:4.1f}%) | "
              f"20y: {100*b['cagr']:6.2f}% (Sh {b['sharpe']:.2f})")
    d15_10 = pure["days_10y"][14]
    d15_20 = pure["days_20y"][14]
    print(f"PURE 1/N DAY 15: 10y {100*d15_10['cagr']:.2f}% ({d15_10['delta_bps']:+.1f} bps vs D1) | "
          f"20y {100*d15_20['cagr']:.2f}% ({d15_20['delta_bps']:+.1f} bps vs D1)")


if __name__ == "__main__":
    main()
