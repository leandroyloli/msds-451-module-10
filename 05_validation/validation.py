"""Walk-forward ETF validation and paired block-bootstrap scenarios."""

from dataclasses import replace

import numpy as np
import pandas as pd

from portfolio_math import constraints, dea, portfolios, sample_metrics, select


def fit(inputs, day, model, current, previous, exhaustive, window=240, fallback_earliest=False):
    book = inputs.book(day, current=current, fallback_earliest=fallback_earliest)
    tickers = inputs.eligible(day, book)
    if len(tickers) < 3:
        raise ValueError("Fewer than three ETFs with price eligibility and holdings")
    # Market observations end in a complete calendar month. The prospective book
    # may use holdings disclosed after that month but before this analysis date.
    month = pd.Timestamp(day) + pd.offsets.MonthEnd(-1) if pd.Timestamp(day).day < 25 else pd.Timestamp(day)
    training = inputs.monthly.loc[:month, tickers].tail(window)
    valid_tickers = [t for t in tickers if training[t].notna().all()]
    if len(valid_tickers) < 15 and window > 60:
        for fallback_w in (180, 120, 60):
            if fallback_w < window:
                cand_train = inputs.monthly.loc[:month, tickers].tail(fallback_w)
                cand_tickers = [t for t in tickers if cand_train[t].notna().all()]
                if len(cand_tickers) >= 15:
                    training, valid_tickers = cand_train, cand_tickers
                    break
    tickers = valid_tickers
    training = training[tickers]
    if len(training) < 18 or len(tickers) < 3:
        raise ValueError("The common monthly training window is too short")
    previous = np.array([previous.get(t, 0.0) for t in tickers])
    rf = inputs.rf.reindex(training.index).ffill().fillna(0).to_numpy()
    kwargs = dict(faces=15, vertices=13, mixtures=64) if exhaustive else dict(faces=4, vertices=5, mixtures=18)
    strict = constraints(tickers, inputs.roster, book, model)
    try:
        weights, metrics, status = portfolios(training.to_numpy(), rf, strict, model, previous, **kwargs)
        selected_model = model
    except ValueError as error:
        if "No portfolio meets" not in str(error):
            raise
        selected_model = replace(model, conservative_missing_industry=False)
        observed = constraints(tickers, inputs.roster, book, selected_model)
        weights, metrics, status = portfolios(training.to_numpy(), rf, observed, selected_model, previous, **kwargs)
    scores = dea(metrics)
    chosen, max_sharpe, threshold = select(metrics, scores, model)
    return {
        "model": selected_model, "book": book, "tickers": tickers, "training": training, "rf": rf,
        "weights": weights, "metrics": metrics, "scores": scores, "chosen": chosen,
        "max_sharpe": max_sharpe, "threshold": threshold, "solver_success": sum(status),
        "feasible_faces": len(status),
    }


def _combine_weights(parts):
    combined = {}
    for tier_weight, w_dict in parts:
        for ticker, weight in w_dict.items():
            combined[ticker] = combined.get(ticker, 0.0) + tier_weight * weight
    combined = {t: float(w) for t, w in combined.items() if abs(w) > 1e-6}
    gross = sum(abs(w) for w in combined.values())
    if gross > 0 and abs(gross - 1.0) > 1e-7:
        combined = {t: float(w / gross) for t, w in combined.items()}
    return combined


def fit_tiered(inputs, day, model, current, previous, exhaustive, fallback_earliest=False):
    """Run the identical Sharpe + DEA optimizer inside each maturity tier and combine."""
    tier_results = []
    dea_parts, ms_parts = [], []
    for label, tier_weight, window in model.tiers:
        res = fit(inputs, day, model, current=current, previous=previous, exhaustive=exhaustive,
                  window=window, fallback_earliest=fallback_earliest)
        w_dea = weights_dict(res["tickers"], res["weights"][res["chosen"]])
        w_ms = weights_dict(res["tickers"], res["weights"][res["max_sharpe"]])
        tier_results.append({
            "label": label, "allocation": tier_weight, "window": window,
            "result": res, "dea_weights": w_dea, "max_sharpe_weights": w_ms,
        })
        dea_parts.append((tier_weight, w_dea))
        ms_parts.append((tier_weight, w_ms))
    return {
        "tiers": tier_results,
        "book": tier_results[0]["result"]["book"],
        "dea_weights": _combine_weights(dea_parts),
        "max_sharpe_weights": _combine_weights(ms_parts),
        "conservative_missing_industry": all(t["result"]["model"].conservative_missing_industry for t in tier_results),
    }


def drawdown(series):
    wealth = np.concatenate(([1.], np.cumprod(1 + series)))
    return float(np.min(wealth / np.maximum.accumulate(wealth) - 1))


def summary(frame, rf):
    metrics = sample_metrics(frame.to_numpy(), rf)
    return {name: {
        "cagr": float(metrics[i, 0]), "vol": float(metrics[i, 1]), "es": float(metrics[i, 2]),
        "ced": float(metrics[i, 3]), "sharpe": float(metrics[i, 4]),
        "max_drawdown": drawdown(frame[name].to_numpy()),
        "ending_wealth": float(np.prod(1 + frame[name])),
    } for i, name in enumerate(frame)}


def weights_dict(tickers, vector):
    return {ticker: float(weight) for ticker, weight in zip(tickers, vector, strict=True) if abs(weight) > 1e-6}


def execute_month(daily, decision, next_month, tickers, start, target, model, exec_day_offset=None):
    """Execute trades on the configured trading day offset after the signal date (default: Trading Day 15)."""
    prices = daily.loc[:next_month, tickers]
    last = prices.loc[:decision].ffill().iloc[-1].to_numpy(copy=True)
    sequence = prices.loc[prices.index > decision].to_numpy()
    changes = np.abs(target - start) > 1e-9
    needs_price = (np.abs(start) > 1e-9) | (np.abs(target) > 1e-9)
    if not len(sequence) or not np.isfinite(sequence[:, needs_price]).any(axis=0).all():
        raise RuntimeError(f"No observable execution or mark for an active position in {next_month}")
    offset = model.exec_day_offset if exec_day_offset is None else exec_day_offset
    trade_idx = (len(sequence) - 1) if offset < 0 else min(int(offset), len(sequence) - 1)
    holding = np.asarray(start, dtype=float).copy()
    nav, turnover, cost, short_total = 1.0, 0.0, 0.0, 0.0
    for day_i, close in enumerate(sequence):
        valid = np.isfinite(close)
        factor = np.divide(close, last, out=np.ones(len(tickers)), where=valid & np.isfinite(last) & (last > 0))
        change = holding * (factor - 1)
        nav += change.sum()
        holding += change
        if day_i >= trade_idx and changes.any():
            fill = valid & changes
            if fill.any():
                desired = target[fill] * nav
                traded = np.abs(desired - holding[fill]).sum()
                fee = traded * model.trade_cost
                nav -= fee
                cost += fee
                turnover += traded
                holding[fill] = desired
                changes[fill] = False
        last[valid] = close[valid]
        short = float(np.maximum(-holding, 0).sum())
        short_total += short
        borrow = short * model.borrow_annual / (12 * len(sequence))
        cost += borrow
        nav -= borrow
    if nav <= 0:
        raise RuntimeError(f"Portfolio equity exhausted at {next_month.date()}")
    return float(nav - 1), holding / nav, float(turnover), float(cost), short_total / len(sequence)


def run_backtest(inputs, model, first="2023-01-31", last="2026-11-30", band=0.03, freq=None, phase=0,
                 fallback_earliest=False, exec_day_offset=None):
    freq = model.rebalance_months if freq is None else freq
    dates = inputs.monthly.loc[first:last].index
    rows, decisions = [], []
    positions = {"DEA": {}, "Max Sharpe": {}}
    last_target = None
    for idx, (decision, next_month) in enumerate(zip(dates[:-1], dates[1:], strict=True)):
        book = inputs.book(decision, fallback_earliest=fallback_earliest)
        rebalance_due = (idx % freq == phase % freq) or (last_target is None)
        if rebalance_due:
            try:
                fitted = fit_tiered(inputs, decision, model, current=False, previous=positions["DEA"],
                                    exhaustive=False, fallback_earliest=fallback_earliest)
                target = {"DEA": fitted["dea_weights"], "Max Sharpe": fitted["max_sharpe_weights"]}
                last_target = target
                decision_status = "optimized" if fitted["conservative_missing_industry"] else "industry_proxy"
            except ValueError as error:
                if not positions["DEA"]:
                    decisions.append({"date": str(decision.date()), "next": str(next_month.date()),
                                      "status": "not_started", "issue": str(error)})
                    continue
                decision_status = "held_previous"
                target = positions
        else:
            decision_status = "held_between_reviews"
            target = positions
        benchmark = inputs.monthly.loc[next_month, ["SPY", "VT", "BOVA11"]]
        if benchmark.isna().any():
            raise RuntimeError(f"Missing benchmark price at {next_month.date()}")
        record = {"date": str(next_month.date()), **{k: float(v) for k, v in benchmark.items()}}
        day_record = {"date": str(decision.date()), "next": str(next_month.date()), "status": decision_status}
        for name, current in positions.items():
            requested = target[name]
            universe = sorted(current.keys() | requested.keys())
            current_vec = np.array([current.get(t, 0) for t in universe])
            target_vec = np.array([requested.get(t, 0) for t in universe])
            # Crossing the band on a scheduled review resets the sleeve to its feasible target.
            must_trade = (not current) or (rebalance_due and np.max(np.abs(current_vec - target_vec)) > band)
            if current and all(ticker in book for ticker in universe):
                policy = constraints(universe, inputs.roster, book, model)
                must_trade |= np.max(policy.matrix @ np.abs(current_vec) - policy.upper) > 1e-6
            weights = target_vec.copy() if must_trade else current_vec.copy()
            net, grown, turnover, cost, short = execute_month(
                inputs.daily, decision, next_month, universe, current_vec, weights, model,
                exec_day_offset=exec_day_offset,
            )
            record[name] = net
            key = name.lower().replace(" ", "_")
            day_record.update({
                f"{key}_turnover": turnover, f"{key}_short": short, f"{key}_cost": cost,
                f"{key}_weights": weights_dict(universe, weights),
            })
            positions[name] = weights_dict(universe, grown)
        rows.append(record)
        decisions.append(day_record)
        if len(rows) % 24 == 0:
            print(f"Walk-forward months complete ({freq}m p{phase}): {len(rows)}", flush=True)
    if len(rows) < 12:
        raise ValueError("Fewer than 12 executable walk-forward months")
    frame = pd.DataFrame(rows).set_index("date")
    rf = inputs.rf.reindex(pd.to_datetime(frame.index)).ffill().fillna(0).to_numpy()
    return frame, summary(frame, rf), decisions


def monte_carlo(frame, decisions, model, paths=60000, horizon=120, block=6):
    """Resample paired realized net returns in circular blocks and score terminal wealth, CAGR, and drawdowns."""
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
    final = {i: [] for i in checkpoints}
    dd_by_cp = {i: [] for i in checkpoints}
    for start in range(0, paths, 1500):
        count = min(1500, paths - start)
        origin = rng.integers(0, len(values), size=(count, int(np.ceil(horizon / block))))
        ix = (origin[:, :, None] + np.arange(block)) % len(values)
        sample = values[ix.reshape(count, -1)[:, :horizon]]
        wealth = np.cumprod(1 + sample, axis=1)
        level = np.concatenate((np.ones((count, 1, values.shape[1])), wealth), axis=1)
        running_dd = 1 - level / np.maximum.accumulate(level, axis=1)
        for month in checkpoints:
            final[month].append(wealth[:, month - 1, :])
            dd_by_cp[month].append(running_dd[:, :month + 1, :].max(axis=1))
    rows = []
    for month in checkpoints:
        samples = np.concatenate(final[month])
        dds = np.concatenate(dd_by_cp[month])
        years = month / 12.0
        for i, name in enumerate(names):
            p05, p50, p95 = np.quantile(samples[:, i], [0.05, 0.50, 0.95])
            dd50, dd95 = np.quantile(dds[:, i], [0.50, 0.95])
            rows.append({
                "months": month, "strategy": name,
                "wealth_p05": float(p05), "wealth_p50": float(p50), "wealth_p95": float(p95),
                "cagr_p05": float(p05 ** (1 / years) - 1),
                "cagr_p50": float(p50 ** (1 / years) - 1),
                "cagr_p95": float(p95 ** (1 / years) - 1),
                "max_dd_p50": float(-dd50), "max_dd_p95": float(-dd95),
                "loss_probability": float(np.mean(samples[:, i] < 1)),
                "beat_spy": float(np.mean(samples[:, i] > samples[:, names.index("SPY")])),
                "beat_vt": float(np.mean(samples[:, i] > samples[:, names.index("VT")])),
                "beat_bova11": float(np.mean(samples[:, i] > samples[:, names.index("BOVA11")])),
            })
    draws = np.concatenate(dd_by_cp[120])
    risk = {name: {"median_max_drawdown": float(np.median(draws[:, i])),
                   "p95_max_drawdown": float(np.quantile(draws[:, i], 0.95))} for i, name in enumerate(names)}
    return {"paths": paths, "block_months": block, "outcomes": rows, "risk": risk}
