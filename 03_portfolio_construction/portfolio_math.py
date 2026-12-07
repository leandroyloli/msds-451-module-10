"""Long/short portfolio construction, empirical risk frontiers and DEA."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog, minimize
from scipy.optimize import Bounds, LinearConstraint
from numpy.lib.stride_tricks import sliding_window_view


@dataclass(frozen=True)
class Model:
    seed: int = 451
    borrow_annual: float = 0.02
    trade_cost: float = 0.001
    max_industry: float = 0.25
    max_company: float = 0.10
    max_country: float = 0.50
    max_currency: float = 0.50
    max_cash: float = 0.02
    min_equity: float = 0.70
    max_bond: float = 0.30
    max_gold: float = 0.10
    max_crypto: float = 0.05
    max_etf: float = 0.20
    sharpe_fraction: float = 0.90
    use_shrinkage: bool = True
    rebalance_months: int = 3
    rebalance_phase: int = 1   # Feb/May/Aug/Nov (post-earnings quarterly schedule)
    exec_day_offset: int = 14  # 15th trading day of rebalance month (0-indexed; ~options-expiration week)
    tiers: tuple = (
        ("Tier 1 · Structural (20y)", 0.70, 240),
        ("Tier 2 · Trends (5y)", 0.25, 60),
        ("Tier 3 · Recent (2y)", 0.05, 24),
    )
    conservative_missing_industry: bool = True


@dataclass
class Limits:
    matrix: np.ndarray
    upper: np.ndarray
    labels: list


def constraints(tickers, metadata, book, model):
    eq = np.array([metadata.loc[t, "asset_class"] == "Equity" for t in tickers], dtype=float)
    bond = np.array([metadata.loc[t, "asset_class"] == "Fixed income" for t in tickers], dtype=float)
    gold = np.array([metadata.loc[t, "asset_class"] == "Gold" for t in tickers], dtype=float)
    crypto = np.array([metadata.loc[t, "asset_class"] == "Crypto" for t in tickers], dtype=float)
    cash = np.array([book[t].cash for t in tickers])
    left, right, labels = [-eq, bond, gold, crypto, cash], [
        -model.min_equity, model.max_bond, model.max_gold, model.max_crypto, model.max_cash
    ], ["Minimum equity", "Maximum bonds", "Maximum gold", "Maximum crypto", "Cash within funds"]
    for i, ticker in enumerate(tickers):
        row = np.zeros(len(tickers))
        row[i] = 1.0
        left.append(row)
        right.append(model.max_etf)
        labels.append(f"etf: {ticker}")
    for dim, cap in (("company", model.max_company), ("industry", model.max_industry),
                     ("currency", model.max_currency), ("country", model.max_country)):
        groups = sorted(set().union(*(book[t].maps[dim].keys() for t in tickers)))
        unknown = np.array([book[t].unknown[dim] for t in tickers])
        # Use the undisclosed amount as a conservative increment to each industry,
        # equity-country and currency limit. Company attribution is reported separately.
        bounded = dim in {"country", "currency"} or (dim == "industry" and model.conservative_missing_industry)
        protected = unknown if bounded else np.zeros(len(tickers))
        for group in [*groups, "(unclassified)"]:
            observed = np.array([book[t].maps[dim][group] for t in tickers])
            a = unknown if group == "(unclassified)" and dim == "industry" else observed + protected
            if dim == "country":
                a = a - cap * eq
            limit = 0 if dim == "country" else cap
            if np.max(a) > limit:
                left.append(a)
                right.append(limit)
                labels.append(f"{dim}: {group}")
    return Limits(np.asarray(left), np.asarray(right), labels)


def ledoit_wolf_cov(returns):
    """Ledoit & Wolf (2004) optimal analytical shrinkage toward the scaled identity target."""
    X = np.asarray(returns, dtype=float)
    T, N = X.shape
    Xc = X - X.mean(axis=0, keepdims=True)
    S = (Xc.T @ Xc) / max(1, T)
    mu_trace = float(np.trace(S) / max(1, N))
    F = mu_trace * np.eye(N)
    # Exact Ledoit & Wolf (2004, JMA) analytical intensity:
    # delta = (1/T^2) * sum_t ||x_t x_t^T - S||_F^2 / ||S - F||_F^2
    # Vectorized: sum_t ||x_t x_t^T - S||_F^2 = sum_t (x_t^T x_t)^2 - T * ||S||_F^2
    row_norm2 = np.sum(Xc ** 2, axis=1)
    s_frob2 = float(np.sum(S ** 2))
    beta_bar = float(np.sum(row_norm2 ** 2) - T * s_frob2) / max(1, T ** 2)
    delta_num = float(np.sum((S - F) ** 2))
    delta = float(np.clip(beta_bar / max(delta_num, 1e-16), 0.0, 1.0))
    sigma = ((1.0 - delta) * S + delta * F) * (T / max(1, T - 1))
    return sigma, delta


def bayes_stein_returns(returns):
    """Apply Jorion (1986) Bayes-Stein return shrinkage + Ledoit-Wolf (2004) covariance."""
    X = np.asarray(returns, dtype=float)
    T, N = X.shape
    sigma, delta = ledoit_wolf_cov(X)
    mu_raw = X.mean(axis=0)
    # Regularized inverse of strictly positive-definite Ledoit-Wolf covariance
    ones = np.ones(N)
    try:
        inv_ones = np.linalg.solve(sigma, ones)
        inv_mu = np.linalg.solve(sigma, mu_raw)
    except np.linalg.LinAlgError:
        inv_ones = np.linalg.lstsq(sigma, ones, rcond=None)[0]
        inv_mu = np.linalg.lstsq(sigma, mu_raw, rcond=None)[0]
    denom = float(ones @ inv_ones)
    mu_0 = float((ones @ inv_mu) / denom) if abs(denom) > 1e-12 else float(mu_raw.mean())
    diff = mu_raw - mu_0
    try:
        quad = float(diff @ np.linalg.solve(sigma, diff))
    except np.linalg.LinAlgError:
        quad = float(diff @ np.linalg.lstsq(sigma, diff, rcond=None)[0])
    quad = max(0.0, quad)
    alpha = float(np.clip((N + 2.0) / ((N + 2.0) + T * quad), 0.0, 1.0))
    mu_shrunk = (1.0 - alpha) * mu_raw + alpha * mu_0
    # Shift training return columns to shrunk means while preserving historical crash shapes
    X_shrunk = X + (mu_shrunk - mu_raw)[None, :]
    return X_shrunk, sigma, alpha, delta


def sample_metrics(returns, rf, annual_vol_override=None):
    """Input columns are alternative portfolios and each row is a monthly return."""
    n = len(returns)
    cagr = np.expm1(12 * np.log1p(np.clip(returns, -0.9999, None)).mean(axis=0))
    annual_vol = returns.std(axis=0, ddof=1) * np.sqrt(12) if annual_vol_override is None else annual_vol_override
    sharpe = np.divide((returns - np.asarray(rf)[:, None]).mean(axis=0) * 12, annual_vol,
                       out=np.zeros_like(annual_vol), where=annual_vol > 1e-12)
    tail_count = max(1, int(np.ceil(0.05 * n)))
    es = np.maximum(0, -np.sort(returns, axis=0)[:tail_count].mean(axis=0))
    windows = sliding_window_view(returns, min(12, n), axis=0)
    levels = np.concatenate((np.ones((*windows.shape[:-1], 1)), np.cumprod(1 + windows, axis=-1)), axis=-1)
    drawdowns = (1 - levels / np.maximum.accumulate(levels, axis=-1)).max(axis=-1)
    drawdown_tail = max(1, int(np.ceil(0.10 * len(drawdowns))))
    ced = np.sort(drawdowns, axis=0)[-drawdown_tail:].mean(axis=0)
    return np.column_stack((cagr, annual_vol, es, ced, sharpe))


def portfolios(returns, rf, limits, model, previous=None, faces=10, vertices=9, mixtures=32):
    n = returns.shape[1]
    previous = np.zeros(n) if previous is None else previous
    if model.use_shrinkage:
        est_returns, cov_lw, alpha_bs, delta_lw = bayes_stein_returns(returns)
    else:
        est_returns, cov_lw, alpha_bs, delta_lw = returns, None, 0.0, 0.0
    rng = np.random.default_rng(model.seed)
    linear_set = [LinearConstraint(limits.matrix, -np.inf, limits.upper),
                  LinearConstraint(np.ones((1, n)), 1, 1)]
    vol_diag = np.sqrt(np.maximum(np.diag(cov_lw), 1e-12)) if cov_lw is not None else est_returns.std(axis=0)
    rng_bias = (est_returns.mean(axis=0) - vol_diag / 2)
    candidates = []
    optimizer_status = []
    Aeq = np.ones((1, n))
    starts = [np.ones(n)]
    short_number = max(1, n // 5)
    for face in range(faces - 1):
        sign = np.ones(n)
        if face == 0:
            idx = np.argsort(rng_bias)[:short_number]
        else:
            idx = rng.choice(n, size=short_number, replace=False)
        sign[idx] = -1
        starts.append(sign)

    for sign in starts:
        net = est_returns * sign - (sign < 0) * (model.borrow_annual / 12)
        targets = [net.mean(axis=0), -vol_diag]
        targets.extend(rng.normal(size=n) for _ in range(max(0, vertices - len(targets))))
        corners = []
        for target in targets:
            fit = linprog(-target, A_ub=limits.matrix, b_ub=limits.upper,
                          A_eq=Aeq, b_eq=[1], bounds=(0, model.max_etf), method="highs")
            if fit.success:
                corners.append(fit.x)
        if not corners:
            continue

        def loss(weight):
            entry = model.trade_cost * np.abs(weight * sign - previous).sum()
            path = net @ weight
            path[0] -= entry
            return -np.log1p(np.maximum(path, -0.9999)).sum()

        optimum = minimize(loss, min(corners, key=loss), method="SLSQP", bounds=Bounds(0, model.max_etf),
                           constraints=linear_set, options={"maxiter": 55, "ftol": 1e-9})
        if optimum.success and np.max(limits.matrix @ optimum.x - limits.upper) <= 1e-7:
            corners.append(optimum.x)
        optimizer_status.append(bool(optimum.success))
        vertices_array = np.asarray(corners)
        mixed = rng.dirichlet(np.full(len(corners), 0.55), size=mixtures) @ vertices_array
        candidates.extend(np.vstack((vertices_array, mixed)) * sign)
    if not candidates:
        raise ValueError("No portfolio meets the current concentration and asset-class constraints")
    weights = np.unique(np.round(candidates, 10), axis=0)
    risk = portfolio_metrics(est_returns, rf, weights, model, previous, cov_lw=cov_lw)
    if np.abs(np.abs(weights).sum(axis=1) - 1).max() > 1e-7:
        raise RuntimeError("Gross weight validation failed")
    if np.max(limits.matrix @ np.abs(weights).T - limits.upper[:, None]) > 1e-7:
        raise RuntimeError("Concentration validation failed")
    return weights, risk, optimizer_status


def portfolio_metrics(returns, rf, weights, model, previous=None, cov_lw=None):
    previous = np.zeros(weights.shape[1]) if previous is None else previous
    net = returns @ weights.T
    net -= np.maximum(-weights, 0).sum(axis=1) * (model.borrow_annual / 12)
    net[0, :] -= model.trade_cost * np.abs(weights - previous).sum(axis=1)
    vol_override = None
    if cov_lw is not None:
        # Annualized portfolio volatility from Ledoit-Wolf shrunk covariance matrix
        var_p = np.einsum("ij,jk,ik->i", weights, cov_lw, weights)
        vol_override = np.sqrt(np.maximum(var_p, 1e-12) * 12.0)
    return sample_metrics(net, rf, annual_vol_override=vol_override)


def pareto_front(points):
    """The columns are minimized. Return all non-dominated row indices."""
    remaining = np.ones(len(points), dtype=bool)
    for i, row in enumerate(points):
        if remaining[i]:
            dominated = np.all(points >= row - 1e-10, axis=1) & np.any(points > row + 1e-10, axis=1)
            remaining[dominated] = False
    return np.flatnonzero(remaining)


def dea(metrics, inputs=(1, 2, 3)):
    """Input-oriented BCC frontier, using compound growth as the single output."""
    x = np.maximum(metrics[:, inputs], 1e-8)
    x = x / np.maximum(np.median(x, axis=0), 1e-8)
    output = metrics[:, 0]
    ref = pareto_front(np.column_stack((x, -output)))
    reference = np.vstack((x[ref].T, -output[ref]))
    a = np.column_stack((reference, np.zeros(len(inputs) + 1)))
    eq = np.array([[1.] * len(ref) + [0.]])
    obj = np.array([0.] * len(ref) + [1.])
    score = np.empty(len(metrics))
    for i, risk in enumerate(x):
        a[:-1, -1] = -risk
        fit = linprog(obj, A_ub=a, b_ub=[0.] * len(inputs) + [-output[i]], A_eq=eq, b_eq=[1.],
                      bounds=(0, None), method="highs")
        score[i] = np.clip(fit.fun, 0, 1) if fit.success else np.nan
    return score


def select(metrics, score, model):
    best_sharpe = int(np.argmax(metrics[:, 4]))
    threshold = metrics[best_sharpe, 4] - (1 - model.sharpe_fraction) * abs(metrics[best_sharpe, 4])
    eligible = np.flatnonzero((metrics[:, 4] >= threshold - 1e-10) & np.isfinite(score))
    if not len(eligible):
        raise ValueError("No candidate meets the Sharpe condition and has a valid DEA score")
    efficient = eligible[score[eligible] >= 1 - 1e-6]
    if not len(efficient):
        efficient = eligible[score[eligible] >= np.max(score[eligible]) - 1e-6]
    chosen = int(efficient[np.argmax(metrics[efficient, 0])])
    return chosen, best_sharpe, float(threshold)
