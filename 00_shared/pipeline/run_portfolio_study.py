"""Run the local final project and write data for the HTML report."""

import argparse
import json
import sys
import warnings
from collections import Counter

warnings.filterwarnings("ignore", category=RuntimeWarning)
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.extend([str(ROOT / "03_portfolio_construction"), str(ROOT / "04_portfolio_operation"), str(ROOT / "05_validation")])

from portfolio_inputs import DATA, VALIDATION, Inputs
from portfolio_math import Model, bayes_stein_returns, constraints, dea, pareto_front, portfolio_metrics, sample_metrics
from rebalance_day_study import run_pure_calendar_study
from validation import drawdown, execute_month, fit_tiered, monte_carlo, run_backtest, weights_dict


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
                    encoding="utf-8")


def build_catalog(data, as_of):
    current = data.book(as_of, current=True)
    observed = data.eligible(as_of, current)
    market = pd.read_csv(VALIDATION / "market-coverage.csv", dtype=str).fillna("").set_index("ticker")
    fees = pd.read_csv(DATA / "etf-fees.csv", dtype=str).fillna("").set_index("ticker").to_dict("index")
    target_fees = pd.read_csv(DATA / "etf-expansion-targets.csv", dtype=str).fillna("").set_index("ticker").to_dict("index")
    fees.update(target_fees)
    fees.update(pd.read_csv(DATA / "broker-etf-fees.csv", dtype=str).fillna("").set_index("ticker").to_dict("index"))
    cda = pd.read_csv(VALIDATION / "cvm-reports.csv", dtype=str).groupby("ticker")["holdings_as_of"].max().to_dict()
    assets = data.roster
    date = pd.Timestamp(as_of)
    volume = data.volume.loc[(date - pd.DateOffset(months=6)):date]
    medians = volume.median()
    rows = []
    for ticker, row in assets.iterrows():
        info = market.loc[ticker]
        rate = fees.get(ticker, {})
        book = current.get(ticker)
        rows.append({
            "ticker": ticker, "name": row["name"], "exchange": row["listing"], "currency": row["quote_currency"],
            "class": row["asset_class"], "domicile": row["domicile"] or rate.get("domicile", ""), "broker": data.brokers.get(ticker, ""),
            "fee": rate.get("annual_fee_pct", ""), "fee_measure": rate.get("fee_measure", ""),
            "fee_source": rate.get("source_url") or rate.get("fee_source", ""),
            "history_first": info["first"], "history_last": info["last"],
            "usd_obs": int(info["usd_price_rows"]), "holdings_date": book.date if book else cda.get(ticker, ""),
            "holdings_source": book.source if book else "CVM archive" if ticker in cda else "",
            "public_reports": len(data.sec_by_ticker.get(ticker, [])),
            "market_issue": info["source_issue"],
            "volume_usd": float(medians[ticker]) if ticker in medians and pd.notna(medians[ticker]) else None,
            "eligible": ticker in observed,
        })
    pd.DataFrame(rows).to_csv(VALIDATION / "catalog.csv", index=False)
    return rows


def exposure_summary(selected, book, roster, top_n=8):
    """Top look-through exposures plus an 'other' bucket so each list sums to its full base."""
    exposure = {}
    for dim in ("company", "industry", "country", "currency"):
        amounts = Counter()
        unknown = 0.0
        for ticker, weight in selected.items():
            amounts.update({k: abs(weight) * v for k, v in book[ticker].maps[dim].items()})
            unknown += abs(weight) * book[ticker].unknown[dim]
        eq = sum(abs(w) for t, w in selected.items() if roster.loc[t, "asset_class"] == "Equity")
        scale = eq if dim == "country" and eq else 1.0
        ranked = amounts.most_common()
        top, rest = ranked[:top_n], ranked[top_n:]
        exposure[dim] = {"top": [(label, share / scale) for label, share in top],
                         "unclassified": unknown / scale,
                         "other": sum(share for _, share in rest) / scale,
                         "other_count": len(rest),
                         "classified_total": sum(amounts.values()) / scale}
    return exposure


def current_results(data, model, as_of):
    tiered = fit_tiered(data, as_of, model, current=True, previous={}, exhaustive=True)
    primary = tiered["tiers"][0]["result"]
    metrics, weights, book = primary["metrics"], primary["weights"], tiered["book"]
    chosen, best = primary["chosen"], primary["max_sharpe"]
    dims = (1, 2, 3)
    score_sets = {
        "".join(map(str, combo)): (primary["scores"] if combo == dims else dea(metrics, combo))
        for size in (1, 2, 3) for combo in combinations(dims, size)
    }
    frontiers = {str(axis): set(pareto_front(np.column_stack((metrics[:, axis], -metrics[:, 0])))) for axis in dims}
    candidates = []
    for i, metrics_row in enumerate(metrics):
        candidates.append({
            "id": f"P{i + 1:04}", "m": metrics_row.tolist(),
            "d": {key: float(column[i]) if np.isfinite(column[i]) else None for key, column in score_sets.items()},
            "frontier": [int(axis) for axis in dims if i in frontiers[str(axis)]],
            "weights": weights_dict(primary["tickers"], weights[i]),
        })
    pd.DataFrame([{**{"id": row["id"], "dea": row["d"]["123"]},
                   **dict(zip(("net_growth", "vol", "es", "ced", "sharpe"), row["m"], strict=True)),
                   **row["weights"]} for row in candidates]).to_csv(ROOT / "03_portfolio_construction/portfolio-candidates.csv", index=False)

    # Consolidated 3-tier portfolio weights and 24-month common-window projected metrics
    selected = tiered["dea_weights"]
    sel_tickers = sorted(selected.keys())
    sel_vec = np.array([selected[t] for t in sel_tickers])
    common_train = tiered["tiers"][-1]["result"]["training"][sel_tickers]
    common_rf = tiered["tiers"][-1]["result"]["rf"]
    consolidated_metrics = portfolio_metrics(common_train.to_numpy(), common_rf, sel_vec[None, :], model)[0].tolist()

    exposure = exposure_summary(selected, book, data.roster)
    checks = constraints(sel_tickers, data.roster, book, model)
    slack = checks.upper - checks.matrix @ np.abs(sel_vec)
    selected_names = {ticker: data.roster.loc[ticker, "name"] for ticker in selected}
    mix = Counter()
    for ticker, weight in selected.items():
        mix[data.roster.loc[ticker, "asset_class"]] += abs(weight)
    mix["Cash inside funds"] = sum(abs(weight) * book[t].cash for t, weight in selected.items())
    limits = {
        "gross": sum(abs(w) for w in selected.values()), "net": sum(selected.values()),
        "long": sum(max(w, 0) for w in selected.values()), "short": sum(max(-w, 0) for w in selected.values()),
        "asset_mix": dict(mix), "max_constraint_breach": max(0, float(-np.min(slack))),
        "tightest": [(checks.labels[i], float(slack[i])) for i in np.argsort(slack)[:8]],
    }
    tier_summaries = []
    for entry in tiered["tiers"]:
        res = entry["result"]
        ch = res["chosen"]
        _, _, alpha_bs, delta_lw = bayes_stein_returns(res["training"].to_numpy()) if model.use_shrinkage else (None, None, 0.0, 0.0)
        tier_summaries.append({
            "label": entry["label"],
            "allocation": entry["allocation"],
            "window_months": entry["window"],
            "from": str(res["training"].index[0].date()),
            "to": str(res["training"].index[-1].date()),
            "eligible_count": len(res["tickers"]),
            "candidate_count": len(res["weights"]),
            "chosen_id": f"P{ch + 1:04}",
            "metrics": res["metrics"][ch].tolist(),
            "dea_score": float(res["scores"][ch]),
            "shrinkage_alpha": round(float(alpha_bs), 4),
            "shrinkage_delta": round(float(delta_lw), 4),
            "weights": entry["dea_weights"],
            "names": {t: data.roster.loc[t, "name"] for t in entry["dea_weights"]},
        })
    write_json(ROOT / "03_portfolio_construction/current-results.json", {
        "as_of": as_of, "analysis_month": str(primary["training"].index[-1].date()),
        "first_training_month": str(primary["training"].index[0].date()),
        "current_missing_industry_rule": tiered["conservative_missing_industry"],
        "chosen": candidates[chosen]["id"], "best_sharpe": candidates[best]["id"],
        "consolidated": {"weights": selected, "metrics": consolidated_metrics},
        "tiers": tier_summaries,
        "selected_exposure": exposure, "selected_names": selected_names, "limits": limits,
        "eligible_count": tiered["tiers"][-1]["result"]["tickers"].__len__(),
        "candidate_count": len(candidates),
        "candidate_points": candidates, "threshold": primary["threshold"],
        "feasible_faces": primary["feasible_faces"], "growth_solver_success": primary["solver_success"],
        "model": asdict(model),
    })
    print(f"Current: 3 tiers combined ({len(selected)} ETFs, max breach {limits['max_constraint_breach']:.2e}); Tier 1 {len(candidates):,} cands, selected {candidates[chosen]['id']}", flush=True)


def recent_market_events(data, selected_weights):
    """Measure Q4 2026 (2026-09-30 to latest available daily close) realized performance."""
    daily = data.daily
    base_dates = daily.loc[:"2026-09-30"].index
    if len(base_dates) == 0:
        return {}
    start_dt = base_dates[-1]
    end_dt = daily.index[-1]
    window = daily.loc[start_dt:end_dt].ffill()
    bench = {}
    for tk in ("SPY", "VT", "BOVA11"):
        if tk in window.columns and pd.notna(window[tk].iloc[0]) and pd.notna(window[tk].iloc[-1]):
            series = window[tk] / window[tk].iloc[0]
            dd = float((series / series.cummax() - 1).min())
            bench[tk] = {"return": float(series.iloc[-1] - 1), "max_drawdown": dd}
    # Buy-and-hold consolidated 3-tier portfolio over Q4 2026
    sel_tickers = [t for t in selected_weights if t in window.columns]
    w_vec = np.array([selected_weights[t] for t in sel_tickers], dtype=float)
    rel = window[sel_tickers].div(window[sel_tickers].iloc[0])
    port_wealth = (rel.to_numpy() @ w_vec)
    port_ret = float(port_wealth[-1] - 1)
    port_dd = float(np.min(port_wealth / np.maximum.accumulate(port_wealth) - 1))
    contrib = sorted(
        [(t, float(selected_weights[t] * (rel[t].iloc[-1] - 1)), float(rel[t].iloc[-1] - 1))
         for t in sel_tickers],
        key=lambda x: x[1], reverse=True,
    )
    return {
        "from": str(start_dt.date()), "to": str(end_dt.date()),
        "portfolio_return": port_ret, "portfolio_max_drawdown": port_dd,
        "benchmarks": bench,
        "top_contributors": [{"ticker": t, "contribution": c, "return": r} for t, c, r in contrib[:4]],
        "bottom_contributors": [{"ticker": t, "contribution": c, "return": r} for t, c, r in contrib[-3:]],
    }


def execution_day_study(data, decisions, model):
    """Replay realized decisions across intra-month execution trading-day offsets."""
    schedules = [
        ("Day 1 (turn-of-month)", 0),
        ("Day 3 (post turn-of-month)", 2),
        ("Day 5 (~end of week 1)", 4),
        ("Day 10 (~mid-month)", 9),
        ("Day 15 (~options expiration · primary)", 14),
        ("Last trading day (month-end)", -1),
    ]
    rows = []
    day1_cagr = None
    for label, offset in schedules:
        holding_weights = {}
        rets, turns = [], []
        dates = []
        for rec in decisions:
            if "dea_weights" not in rec:
                continue
            decision = pd.Timestamp(rec["date"])
            next_month = pd.Timestamp(rec["next"])
            target = rec["dea_weights"]
            universe = sorted(holding_weights.keys() | target.keys())
            if not universe:
                continue
            start_vec = np.array([holding_weights.get(t, 0.0) for t in universe], dtype=float)
            did_trade = rec.get("dea_turnover", 0.0) > 1e-9 or not holding_weights
            target_vec = np.array([target.get(t, 0.0) for t in universe], dtype=float) if did_trade else start_vec.copy()
            net, grown, turnover, _, _ = execute_month(
                data.daily, decision, next_month, universe, start_vec, target_vec, model, exec_day_offset=offset
            )
            rets.append(net)
            turns.append(turnover)
            dates.append(next_month)
            holding_weights = weights_dict(universe, grown)
        arr = np.array(rets, dtype=float)
        rf = data.rf.reindex(pd.to_datetime(dates)).ffill().fillna(0).to_numpy()
        m = sample_metrics(arr[:, None], rf)[0]
        if day1_cagr is None:
            day1_cagr = float(m[0])
        rows.append({
            "label": label, "offset": offset,
            "cagr": float(m[0]), "delta_bps": round((float(m[0]) - day1_cagr) * 10000, 1),
            "vol": float(m[1]), "sharpe": float(m[4]),
            "max_drawdown": drawdown(arr), "ending_wealth": float(np.prod(1 + arr)),
            "turnover_annual": float(np.mean(turns) * 12),
        })
    return rows


def write_text_summary(current_payload, val_payload, path):
    """Write a readable plain-text summary (.txt) of optimizer, backtests, and Monte Carlo results."""
    lines = [
        "MSDS 451 FINAL TERM PROJECT — QUANTITATIVE STUDY SUMMARY",
        "=" * 64,
        f"As of: {current_payload['as_of']} | Eligible ETFs: {current_payload['eligible_count']}",
        f"Architecture: 3 Maturity Tiers (70% 20y · 25% 5y · 5% 2y) | Rebalance: Quarterly (Feb/May/Aug/Nov), Trading Day 15 (+/-3% band)",
        "",
        "1. MATURITY TIER PORTFOLIOS",
        "-" * 64,
    ]
    for t in current_payload["tiers"]:
        top = ", ".join(f"{k} {100*v:.1f}%" for k, v in sorted(t["weights"].items(), key=lambda x: -abs(x[1]))[:6])
        lines.append(
            f"  {t['label']} ({100*t['allocation']:.0f}%, {t['from'][:4]}-{t['to'][:4]}, {t['eligible_count']} ETFs): "
            f"CAGR {100*t['metrics'][0]:.2f}% | Vol {100*t['metrics'][1]:.2f}% | Sharpe {t['metrics'][4]:.2f} | {top}"
        )
    lines += [
        "",
        "2. CONSOLIDATED GLOBAL PORTFOLIO",
        "-" * 64,
    ]
    for tk, w in sorted(current_payload["consolidated"]["weights"].items(), key=lambda x: -abs(x[1])):
        lines.append(f"  {tk:<8} {100*w:6.2f}%  {current_payload['selected_names'].get(tk, '')}")
    lines.append(f"  Max policy constraint breach: {100*current_payload['limits']['max_constraint_breach']:.4f}%")
    lines += [
        "",
        f"3. STRICT SEC WALK-FORWARD ({val_payload['months']}m: {val_payload['from']} to {val_payload['to']})",
        "-" * 64,
    ]
    for name in ("DEA", "Max Sharpe", "SPY", "VT", "BOVA11"):
        m = val_payload["metrics"][name]
        label = "Selected (DEA)" if name == "DEA" else name
        lines.append(
            f"  {label:<16} CAGR {100*m['cagr']:6.2f}% | Vol {100*m['vol']:5.2f}% | "
            f"Sharpe {m['sharpe']:5.2f} | MaxDD {100*m['max_drawdown']:6.2f}% | End ${m['ending_wealth']:.2f}"
        )
    lines += ["", "4. REBALANCE CADENCE & EARNINGS-SEASON PHASE CHECK (TRADING DAY 15)", "-" * 64]
    for key, c in val_payload["cadence_comparison"].items():
        m = c["dea"]
        lines.append(
            f"  {c['label']:<38} CAGR {100*m['cagr']:6.2f}% | Sharpe {m['sharpe']:5.2f} | "
            f"MaxDD {100*m['max_drawdown']:6.2f}% | Turnover {100*c['turnover_annual']:5.0f}%/yr"
        )
    if val_payload.get("execution_day_study"):
        lines += ["", "4B. INTRA-MONTH EXECUTION DAY STUDY (STRICT 46m / EXTENDED 10y)", "-" * 64]
        for s_row, e_row in zip(val_payload["execution_day_study"]["strict"],
                                val_payload["execution_day_study"]["extended"], strict=True):
            lines.append(
                f"  {s_row['label']:<38} 46m: {100*s_row['cagr']:5.2f}% ({s_row['delta_bps']:+5.0f} bps, Sh {s_row['sharpe']:.2f}) | "
                f"10y: {100*e_row['cagr']:5.2f}% ({e_row['delta_bps']:+5.0f} bps, Sh {e_row['sharpe']:.2f})"
            )
    ext = val_payload.get("extended_backtest")
    if ext:
        lines += [
            "",
            f"5. EXTENDED 10-YEAR WALK-FORWARD PROXY ({ext['months']}m: {ext['from']} to {ext['to']})",
            "-" * 64,
        ]
        for name in ("DEA", "Max Sharpe", "SPY", "VT", "BOVA11"):
            m = ext["metrics"][name]
            label = "Selected (DEA)" if name == "DEA" else name
            lines.append(
                f"  {label:<16} CAGR {100*m['cagr']:6.2f}% | Vol {100*m['vol']:5.2f}% | "
                f"Sharpe {m['sharpe']:5.2f} | MaxDD {100*m['max_drawdown']:6.2f}% | End ${m['ending_wealth']:.2f}"
            )
    lines += ["", "6. MONTE CARLO 10-YEAR MEDIAN OUTCOMES (60,000 PAIRED PATHS)", "-" * 64]
    for tag, mc in [("Strict SEC 46m sample", val_payload["monte_carlo"]),
                    ("Extended 10y sample (incl. 2020 & 2022)", val_payload.get("monte_carlo_extended"))]:
        if not mc:
            continue
        lines.append(f"  [{tag}]")
        for r in [x for x in mc["outcomes"] if x["months"] == 120]:
            label = "Selected (DEA)" if r["strategy"] == "DEA" else r["strategy"].replace("DEA", "Selected (DEA)")
            lines.append(
                f"    {label:<28} Med ${r['wealth_p50']:5.2f} (p05 ${r['wealth_p05']:4.2f}, p95 ${r['wealth_p95']:5.2f}) | "
                f"CAGR {100*r['cagr_p50']:5.2f}% | MedMaxDD {100*r['max_dd_p50']:6.1f}% | P(loss) {100*r['loss_probability']:4.1f}%"
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


_WORKER_DATA = None


def _init_worker():
    global _WORKER_DATA
    _WORKER_DATA = Inputs()


def _run_bt_worker(kwargs):
    model = Model()
    return run_backtest(_WORKER_DATA, model, **kwargs)


def _exposure_peaks(data, as_of, current_payload):
    book = data.book(as_of, current=True)
    out = {}
    if current_payload and "selected_exposure" in current_payload:
        se = current_payload["selected_exposure"]
        out["DEA"] = {d: float(se[d]["top"][0][1]) if se[d]["top"] else 0.0 for d in ("country", "currency", "industry", "company")}
    out["Max Sharpe"] = {"country": None, "currency": None, "industry": None, "company": None}
    for tk in ("SPY", "VT", "BOVA11"):
        e = book.get(tk)
        if not e:
            out[tk] = {"country": None, "currency": None, "industry": None, "company": None}
            continue
        out[tk] = {
            d: float(e.maps[d].most_common(1)[0][1]) if e.maps[d] else (1.0 if d == "country" and tk == "SPY" else 0.0)
            for d in ("country", "currency", "industry", "company")
        }
    return out


def execution_day_all(data, decisions, model):
    """Compute CAGR, Sharpe, and drawdown across all 21 trading days of the month."""
    rows = []
    day1_cagr = None
    for offset in range(21):
        holding_weights = {}
        rets, dates = [], []
        for rec in decisions:
            if "dea_weights" not in rec:
                continue
            decision = pd.Timestamp(rec["date"])
            next_month = pd.Timestamp(rec["next"])
            target = rec["dea_weights"]
            universe = sorted(holding_weights.keys() | target.keys())
            if not universe:
                continue
            start_vec = np.array([holding_weights.get(t, 0.0) for t in universe], dtype=float)
            did_trade = rec.get("dea_turnover", 0.0) > 1e-9 or not holding_weights
            target_vec = np.array([target.get(t, 0.0) for t in universe], dtype=float) if did_trade else start_vec.copy()
            net, grown, _, _, _ = execute_month(
                data.daily, decision, next_month, universe, start_vec, target_vec, model, exec_day_offset=offset
            )
            rets.append(net)
            dates.append(next_month)
            holding_weights = weights_dict(universe, grown)
        arr = np.array(rets, dtype=float)
        rf = data.rf.reindex(pd.to_datetime(dates)).ffill().fillna(0).to_numpy()
        m = sample_metrics(arr[:, None], rf)[0]
        if day1_cagr is None:
            day1_cagr = float(m[0])
        rows.append({
            "day": offset + 1, "offset": offset, "label": f"Day {offset + 1}",
            "cagr": float(m[0]), "delta_bps": round((float(m[0]) - day1_cagr) * 10000, 1),
            "sharpe": float(m[4]), "max_drawdown": drawdown(arr),
        })
    return rows


def mc_distributions(frame, decisions, model, paths=60000, block=6):
    """Build 40-bin empirical ending-wealth density curves for 1y/3y/5y/10y."""
    values = frame.to_numpy()
    names = list(frame.columns)
    strategy = names.index("DEA")
    costs = pd.DataFrame([row for row in decisions if "dea_short" in row])
    stressed = values[:, strategy] - costs["dea_short"].to_numpy() * (0.05 - model.borrow_annual) / 12
    stressed -= costs["dea_turnover"].to_numpy() * (0.003 - model.trade_cost)
    values = np.column_stack((values, stressed))
    names.append("DEA cost stress")
    rng = np.random.default_rng(model.seed + 17 + block)
    checkpoints = [12, 36, 60, 120]
    final = {m: [] for m in checkpoints}
    for start in range(0, paths, 3000):
        count = min(3000, paths - start)
        origin = rng.integers(0, len(values), size=(count, int(np.ceil(120 / block))))
        ix = (origin[:, :, None] + np.arange(block)) % len(values)
        sample = values[ix.reshape(count, -1)[:, :120]]
        wealth = np.cumprod(1 + sample, axis=1)
        for m in checkpoints:
            final[m].append(wealth[:, m - 1, :])
    dists = {}
    for m in checkpoints:
        arr = np.concatenate(final[m])
        x_lo = max(0.2, float(np.quantile(arr, 0.01)))
        x_hi = float(np.quantile(arr, 0.96))
        edges = np.linspace(x_lo, x_hi, 41)
        centers = ((edges[:-1] + edges[1:]) / 2).tolist()
        series = {}
        for i, name in enumerate(names):
            clipped = np.clip(arr[:, i], x_lo, x_hi)
            counts, _ = np.histogram(clipped, bins=edges, density=True)
            smooth = np.convolve(counts, [0.25, 0.5, 0.25], mode="same")
            peak = float(smooth.max()) or 1.0
            series[name] = [round(float(v / peak), 4) for v in smooth]
        dists[str(m)] = {"x_min": round(x_lo, 3), "x_max": round(x_hi, 3), "x": [round(v, 3) for v in centers], "y": series}
    return dists


def validate(data, model, paths, current_payload=None, as_of="2026-12-06"):
    print(f"Running 5 walk-forward studies across 4 processes (max_etf={model.max_etf:.0%}, sharpe={model.sharpe_fraction:.0%}, Feb/May/Aug/Nov · Day {model.exec_day_offset + 1})...", flush=True)
    # Submit longest jobs (ext 10y & monthly) FIRST so all cores stay busy and wall time drops ~40%
    jobs = [
        ("ext", dict(first="2016-12-31", last="2026-11-30", freq=model.rebalance_months,
                     phase=model.rebalance_phase, fallback_earliest=True)),
        ("m1", dict(freq=1, phase=0)),
        ("p1", dict(freq=model.rebalance_months, phase=1)),
        ("p0", dict(freq=model.rebalance_months, phase=0)),
        ("p2", dict(freq=model.rebalance_months, phase=2)),
    ]
    results_map = {}
    with ProcessPoolExecutor(max_workers=4, initializer=_init_worker) as pool:
        futs = {k: pool.submit(_run_bt_worker, kw) for k, kw in jobs}
        for k, fut in futs.items():
            results_map[k] = fut.result()
            print(f"Completed backtest job: {k}", flush=True)

    # Primary strategy: Quarterly Feb/May/Aug/Nov (post-earnings, phase=1) + Trading Day 15
    frame, metrics, decisions = results_map["p1"]
    p0_frame, p0_metrics, p0_dec = results_map["p0"]
    p2_frame, p2_metrics, p2_dec = results_map["p2"]
    m_frame, m_metrics, m_decisions = results_map["m1"]
    ext_frame, ext_metrics, ext_decisions = results_map["ext"]

    cadence = {
        "q_feb": {
            "label": "Quarterly · Feb/May/Aug/Nov (primary)",
            "dea": metrics["DEA"],
            "turnover_annual": float(np.mean([r["dea_turnover"] for r in decisions if "dea_turnover" in r]) * 12),
            "average_short": float(np.mean([r["dea_short"] for r in decisions if "dea_short" in r])),
        },
        "q_mar": {
            "label": "Quarterly · Mar/Jun/Sep/Dec",
            "dea": p2_metrics["DEA"],
            "turnover_annual": float(np.mean([r["dea_turnover"] for r in p2_dec if "dea_turnover" in r]) * 12),
            "average_short": float(np.mean([r["dea_short"] for r in p2_dec if "dea_short" in r])),
        },
        "q_jan": {
            "label": "Quarterly · Jan/Apr/Jul/Oct",
            "dea": p0_metrics["DEA"],
            "turnover_annual": float(np.mean([r["dea_turnover"] for r in p0_dec if "dea_turnover" in r]) * 12),
            "average_short": float(np.mean([r["dea_short"] for r in p0_dec if "dea_short" in r])),
        },
        "monthly": {
            "label": "Monthly",
            "dea": m_metrics["DEA"],
            "turnover_annual": float(np.mean([r["dea_turnover"] for r in m_decisions if "dea_turnover" in r]) * 12),
            "average_short": float(np.mean([r["dea_short"] for r in m_decisions if "dea_short" in r])),
        },
    }
    ext_wealth = (1 + ext_frame).cumprod()
    ext_turnover = float(np.mean([r["dea_turnover"] for r in ext_decisions if "dea_turnover" in r]) * 12)
    ext_short = float(np.mean([r["dea_short"] for r in ext_decisions if "dea_short" in r]))
    extended = {
        "metrics": ext_metrics,
        "wealth": [{"date": i, **row} for i, row in ext_wealth.iterrows()],
        "from": ext_frame.index[0], "to": ext_frame.index[-1], "months": len(ext_frame),
        "turnover_annual": ext_turnover, "average_short": ext_short,
        "decisions": dict(Counter(record["status"] for record in ext_decisions)),
    }
    day_study = {
        "strict": execution_day_study(data, decisions, model),
        "extended": execution_day_study(data, ext_decisions, model),
    }
    all_21 = execution_day_all(data, decisions, model)
    pure_calendar = run_pure_calendar_study(daily=data.daily, rf_series=data.rf, trade_cost=model.trade_cost)
    pd.DataFrame(day_study["strict"]).to_csv(ROOT / "04_portfolio_operation/rebalance-day-results.csv", index=False)
    pd.DataFrame(day_study["extended"]).to_csv(ROOT / "04_portfolio_operation/rebalance-day-results-10y.csv", index=False)
    pd.DataFrame(all_21).to_csv(ROOT / "04_portfolio_operation/rebalance-all-21-days.csv", index=False)

    target = ROOT / "05_validation"
    frame.to_csv(target / "01_backtest/monthly-returns.csv")
    ext_frame.to_csv(target / "01_backtest/extended-10y-monthly-returns.csv")
    write_json(target / "01_backtest/decisions.json", decisions)

    output = monte_carlo(frame, decisions, model, paths=paths)
    output["distributions"] = mc_distributions(frame, decisions, model, paths=paths)
    sensitivity = [monte_carlo(frame, decisions, model, paths=paths // 2, block=size) for size in (3, 12)]
    output_ext = monte_carlo(ext_frame, ext_decisions, model, paths=paths)
    output_ext["distributions"] = mc_distributions(ext_frame, ext_decisions, model, paths=paths)
    sensitivity_ext = [monte_carlo(ext_frame, ext_decisions, model, paths=paths // 2, block=size) for size in (3, 12)]
    pd.DataFrame(output["outcomes"]).to_csv(target / "02_monte_carlo/scenarios.csv", index=False)
    pd.DataFrame(output_ext["outcomes"]).to_csv(target / "02_monte_carlo/scenarios-extended-10y.csv", index=False)

    wealth = (1 + frame).cumprod()
    val_payload = {
        "metrics": metrics, "wealth": [{"date": i, **row} for i, row in wealth.iterrows()],
        "from": frame.index[0], "to": frame.index[-1], "months": len(frame),
        "rebalance_months": model.rebalance_months,
        "rebalance_schedule": "Feb/May/Aug/Nov",
        "exec_day": model.exec_day_offset + 1,
        "benchmark_exposures": _exposure_peaks(data, as_of, current_payload),
        "cadence_comparison": cadence,
        "pure_calendar": pure_calendar,
        "execution_day_study": day_study,
        "execution_day_all_46m": all_21,
        "decisions": dict(Counter(record["status"] for record in decisions)),
        "turnover_annual": cadence["q_feb"]["turnover_annual"],
        "average_short": cadence["q_feb"]["average_short"],
        "extended_backtest": extended,
        "monte_carlo": output, "block_sensitivity": sensitivity,
        "monte_carlo_extended": output_ext, "block_sensitivity_extended": sensitivity_ext,
    }
    if current_payload:
        val_payload["recent_events"] = recent_market_events(data, current_payload["consolidated"]["weights"])
        write_text_summary(current_payload, val_payload, target / "03_results/study-summary.txt")
    write_json(target / "03_results/validation-results.json", val_payload)
    print(f"Validation: {len(frame)}m strict + {len(ext_frame)}m extended 10y, 3 quarterly phases vs monthly, and {paths:,} paired MC paths", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", default="2026-12-06")
    parser.add_argument("--paths", type=int, default=60000)
    parser.add_argument("--only", choices=("catalog", "current", "validation", "all"), default="all")
    args = parser.parse_args()
    data = Inputs()
    model = Model()
    cur_payload = None
    if args.only in {"catalog", "current", "all"}:
        catalog = build_catalog(data, args.as_of)
        print(f"Catalog: {len(catalog)} candidates", flush=True)
        if args.only != "catalog":
            current_results(data, model, args.as_of)
            cur_payload = json.loads((ROOT / "03_portfolio_construction/current-results.json").read_text(encoding="utf-8"))
    if args.only in {"validation", "all"}:
        if cur_payload is None and (ROOT / "03_portfolio_construction/current-results.json").is_file():
            cur_payload = json.loads((ROOT / "03_portfolio_construction/current-results.json").read_text(encoding="utf-8"))
        validate(data, model, args.paths, cur_payload, args.as_of)
