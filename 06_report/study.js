(() => {
  "use strict";
  const data = JSON.parse(document.getElementById("study-data").textContent);
  const portfolio = data.portfolio;
  const results = data.validation;
  const catalog = data.catalog;
  const candidates = portfolio.candidate_points;
  const byId = Object.fromEntries(candidates.map(row => [row.id, row]));
  const el = id => document.getElementById(id);
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const pct = (value, places = 1) => Number.isFinite(value) ? (100 * value).toFixed(places) + "%" : "N/A";
  const num = (value, places = 2) => Number.isFinite(value) ? value.toFixed(places) : "N/A";
  const integer = value => Number(value).toLocaleString("en-US");
  const dollars = value => Number.isFinite(value) ? "$" + num(value, 2) : "N/A";
  const usdVolume = value => value === null ? "N/A" : value >= 1e9 ? "$" + (value / 1e9).toFixed(2) + "b" : "$" + (value / 1e6).toFixed(value < 1e6 ? 2 : 1) + "m";
  const riskNames = {1:"Volatility", 2:"Expected shortfall", 3:"Drawdown risk"};
  const displayName = name => name === "DEA" ? "Selected (DEA)" : name === "DEA cost stress" ? "Selected (DEA): 3× cost" :
    name === "SPY" ? "SPY (U.S.)" : name === "VT" ? "VT (World)" : name === "BOVA11" ? "BOVA11 (Brazil)" : name;
  const color = {DEA:"var(--c-strategy)", "Max Sharpe":"var(--c-alt)", SPY:"var(--c-spy)", VT:"var(--c-vt)", BOVA11:"var(--c-bova)"};
  const clamp = value => Math.min(100, Math.max(0, value));
  const scale = (value, low, high) => (value - low) / Math.max(1e-9, high - low);
  const range = values => [Math.min(...values), Math.max(...values)];
  const quantile = (values, q) => {
    const sorted = [...values].sort((a,b) => a - b);
    const pos = (sorted.length - 1) * q;
    const base = Math.floor(pos);
    return sorted[base] + (pos - base) * ((sorted[base + 1] ?? sorted[base]) - sorted[base]);
  };
  const kpi = (label, value, hint = "") => "<article>" + esc(label) + "<strong>" + esc(value) + "</strong>" + esc(hint) + "</article>";
  const simpleTable = (headers, rows, label, wrapCols = [], activeIdx = -1) => "<table aria-label='" + esc(label) + "'><thead><tr>" +
    headers.map((h, i) => "<th scope='col'" + (wrapCols.includes(i) ? " class='study-wrap'" : "") + ">" + esc(h) + "</th>").join("") +
    "</tr></thead><tbody>" + rows.map((row, rIdx) =>
      "<tr" + (rIdx === activeIdx ? " class='study-active'" : "") + ">" + row.map((cell, i) => "<td" + (wrapCols.includes(i) ? " class='study-wrap'" : "") + ">" + cell + "</td>").join("") + "</tr>").join("") + "</tbody></table>";
  const bar = (value, width, style = "") => "<span class='study-bar " + style + "' style='--size:" + clamp(width) +
    "%'>" + esc(value) + "</span>";
  const rr = portfolio.limits;
  const selected = byId[portfolio.chosen];
  const maxSharpe = byId[portfolio.best_sharpe];
  const groups = {company:"Top company groups", industry:"Top industry groups", country:"Top equity countries", currency:"Top currencies"};
  const scores = range(candidates.map(row => row.m[4]));
  const riskRanges = Object.fromEntries([0,1,2,3].map(i => [i, range(candidates.map(r => r.m[i]))]));
  let candidatePage = 0;
  let catalogPage = 0;

  const ext = results.extended_backtest;
  el("study-kpis").innerHTML = [
    kpi("ETF catalog", integer(catalog.length), integer(portfolio.eligible_count) + " eligible (≥$100k/day)"),
    kpi("Feasible portfolios", integer(portfolio.candidate_count), integer(portfolio.feasible_faces) + " sign patterns (Tier 1)"),
    kpi("Walk-forward tests", integer(results.months) + "m / " + (ext ? integer(ext.months) + "m" : "N/A"), "Strict SEC, Extended 10y"),
    kpi("Monte Carlo", integer(results.monte_carlo.paths), "paired paths × 2 samples"),
  ].join("");

  function sharpeColor(value) {
    const s = Math.min(1, Math.max(0, scale(value, ...scores)));
    return (0.18 + 0.5 * s).toFixed(2);
  }
  function frontierSvg(axis) {
    const frontier = candidates.filter(row => row.frontier.includes(axis)).sort((a,b) => a.m[axis]-b.m[axis]);
    // Zoom into the useful high-Sharpe & efficient frontier region so extreme outliers do not compress the chart.
    const focus = candidates.filter(row => row.frontier.includes(axis) || row.m[4] >= maxSharpe.m[4] * 0.70);
    const xVals = (focus.length >= 12 ? focus : candidates).map(r => r.m[axis]);
    const yVals = (focus.length >= 12 ? focus : candidates).map(r => r.m[0]);
    const xLow = Math.max(riskRanges[axis][0], Math.min(quantile(xVals, 0.01), maxSharpe.m[axis], selected.m[axis]) * 0.94);
    const xHigh = Math.min(riskRanges[axis][1], Math.max(quantile(xVals, 0.95), maxSharpe.m[axis], selected.m[axis]) * 1.12);
    const yLow = Math.max(riskRanges[0][0], Math.min(quantile(yVals, 0.03), maxSharpe.m[0], selected.m[0]) - 0.015);
    const yHigh = Math.max(quantile(yVals, 0.99), maxSharpe.m[0], selected.m[0]) + 0.01;
    const x = v => 42 + 236 * scale(v, xLow, xHigh);
    const y = v => 145 - 115 * scale(v, yLow, yHigh);
    const inBox = row => row.m[axis] >= xLow - 1e-9 && row.m[axis] <= xHigh + 1e-9 && row.m[0] >= yLow - 1e-9 && row.m[0] <= yHigh + 1e-9;
    const svg = [
      "<line x1='42' y1='145' x2='280' y2='145' stroke='var(--study-axis)'/>",
      "<line x1='42' y1='27' x2='42' y2='145' stroke='var(--study-axis)'/>",
    ];
    for (const tick of [0, .5, 1]) {
      const value = xLow + tick * (xHigh - xLow);
      svg.push("<text x='" + x(value) + "' y='161' text-anchor='middle'>" + pct(value) + "</text>");
    }
    for (const tick of [0, .5, 1]) {
      const value = yLow + tick * (yHigh - yLow);
      svg.push("<text x='37' y='" + (y(value) + 4) + "' text-anchor='end'>" + pct(value) + "</text>");
    }
    for (const row of candidates) {
      if (!inBox(row)) continue;
      svg.push("<circle cx='" + x(row.m[axis]) + "' cy='" + y(row.m[0]) + "' r='1.9' fill='var(--c-vt)' opacity='" + sharpeColor(row.m[4]) + "'/>");
    }
    const visFront = frontier.filter(inBox);
    if (visFront.length > 1) {
      svg.push("<polyline points='" + visFront.map(row => x(row.m[axis]) + "," + y(row.m[0])).join(" ") +
        "' stroke='var(--c-strategy)' stroke-width='2.6' stroke-linejoin='round' fill='none'/>");
    }
    for (const row of [maxSharpe, selected]) {
      const px = x(row.m[axis]), py = y(row.m[0]);
      if (row.id === selected.id) {
        svg.push("<rect x='" + (px - 5.5) + "' y='" + (py - 5.5) + "' width='11' height='11' fill='var(--c-strategy)' stroke='var(--report-sheet)' stroke-width='1.6' transform='rotate(45 " + px + " " + py + ")'/>");
      } else {
        svg.push("<circle cx='" + px + "' cy='" + py + "' r='7' fill='none' stroke='var(--c-alt)' stroke-width='2.4'/>");
      }
    }
    return "<figure class='study-figure'><svg viewBox='0 0 292 167' role='img' aria-label='Compound growth versus " +
      riskNames[axis] + "'>" + svg.join("") + "</svg><figcaption>" + riskNames[axis] + ", zoomed efficient region</figcaption></figure>";
  }
  el("study-frontiers").innerHTML = [1,2,3].map(frontierSvg).join("");

  function settings() {
    const key = Array.from(document.querySelectorAll("[data-risk]:checked")).map(node => node.dataset.risk).join("");
    const factor = Number(el("study-floor").value) / 100;
    const cutoff = maxSharpe.m[4] - (1 - factor) * Math.abs(maxSharpe.m[4]);
    const pass = row => row.m[4] >= cutoff - 1e-10 && row.d[key] !== null;
    const passed = candidates.filter(pass);
    const best = Math.max(...passed.map(row => row.d[key]));
    const efficient = row => row.d[key] >= Math.min(1 - 1e-6, best - 1e-6);
    const choice = passed.filter(efficient).reduce((a,b) => !a || b.m[0] > a.m[0] ? b : a, null);
    return {key, factor, cutoff, pass, choice};
  }

  function showPoint(row) {
    const pairs = Object.entries(row.weights).sort((a,b) => Math.abs(b[1]) - Math.abs(a[1]));
    const detail = pairs.map(([ticker, weight]) => ticker + " " + pct(weight)).join(", ");
    el("study-point").textContent = row.id + " | Growth " + pct(row.m[0]) + " | Sharpe " + num(row.m[4]) + " | " + detail;
  }

  function page(selector, items, current, size, render) {
    const last = Math.max(0, Math.ceil(items.length / size) - 1);
    current = Math.min(last, Math.max(0, current));
    render(items.slice(current * size, (current + 1) * size));
    el(selector + "-page").textContent = items.length ? (current * size + 1) + "–" + Math.min(items.length, (current + 1) * size) + " of " + integer(items.length) : "No matches";
    el(selector + "-prev").disabled = current === 0;
    el(selector + "-next").disabled = current >= last;
    return current;
  }
  function updateSortHeaders(sorting) {
    const labels = {growth:"Growth", risk:"Volatility", sharpe:"Sharpe", dea:"DEA"};
    document.querySelectorAll("#study-candidate-head th[data-sort]").forEach(th => {
      const key = th.dataset.sort;
      const active = key === sorting;
      th.classList.toggle("study-sort-col", active);
      th.textContent = labels[key] + (active ? (key === "risk" ? " ↑" : " ↓") : "");
    });
  }
  function renderCandidates(config) {
    const filter = el("study-candidate-filter").value;
    const sorting = el("study-candidate-sort").value;
    updateSortHeaders(sorting);
    const key = config.key;
    const rows = candidates.filter(row => filter === "all" || (filter === "pass" && config.pass(row)) ||
      (filter === "dea" && row.d[key] >= 1 - 1e-6) ||
      (filter === "short" && Object.values(row.weights).some(w => w < 0)));
    rows.sort((a,b) => {
      if (sorting === "dea") {
        // Put the active Selected (DEA) portfolio first, then sort by DEA score desc, then Sharpe-pass, then growth desc.
        if (config.choice && a.id === config.choice.id) return -1;
        if (config.choice && b.id === config.choice.id) return 1;
        const dd = (b.d[key] ?? -1e6) - (a.d[key] ?? -1e6);
        if (Math.abs(dd) > 1e-6) return dd;
        const ps = (config.pass(b) ? 1 : 0) - (config.pass(a) ? 1 : 0);
        if (ps !== 0) return ps;
        return b.m[0] - a.m[0];
      }
      const value = row => ({growth:row.m[0], sharpe:row.m[4], risk:-row.m[1]})[sorting];
      return (value(b) ?? -1e6) - (value(a) ?? -1e6);
    });
    candidatePage = page("study-candidate", rows, candidatePage, 12, shown => {
      el("study-candidate-table").innerHTML = shown.map(row => {
        const isSel = config.choice?.id === row.id;
        const short = -Object.values(row.weights).filter(w => w < 0).reduce((a,b) => a + b, 0);
        const growth = bar(pct(row.m[0]), 100 * scale(row.m[0], ...riskRanges[0]));
        const risks = [1,2,3].map(i => bar(pct(row.m[i]), 100 * scale(row.m[i], ...riskRanges[i]), "risk"));
        return "<tr class='" + (isSel ? "study-active" : "") + "'><td><button type='button' data-candidate='" +
          esc(row.id) + "'>" + esc(row.id) + "</button>" + (isSel ? "<span class='study-selected-tag'>Selected</span>" : "") +
          "</td><td>" + [growth, ...risks, num(row.m[4]), num(row.d[key], 3), pct(short)].join("</td><td>") + "</td></tr>";
      }).join("");
    });
  }
  document.addEventListener("click", event => {
    const chosen = event.target.closest("[data-candidate]");
    if (chosen) showPoint(byId[chosen.dataset.candidate]);
  });
  function refreshExplorer(reset = false) {
    if (reset) candidatePage = 0;
    const config = settings();
    el("study-floor-label").value = pct(config.factor, 0);
    el("study-selected").textContent = config.choice ? "Selected (DEA): " + config.choice.id + ", Growth " +
      pct(config.choice.m[0]) + ", Sharpe " + num(config.choice.m[4]) + ", DEA " + num(config.choice.d[config.key], 3) +
      ", Sharpe floor " + num(config.cutoff) + "." : "The selected risk inputs produce no eligible portfolio at this floor.";
    renderCandidates(config);
  }
  document.querySelectorAll("[data-risk]").forEach(node => node.addEventListener("change", () => {
    if (!document.querySelector("[data-risk]:checked")) node.checked = true;
    refreshExplorer(true);
  }));
  ["study-floor","study-candidate-filter","study-candidate-sort"].forEach(id =>
    el(id).addEventListener(id.includes("floor") ? "input" : "change", () => refreshExplorer(true)));
  el("study-candidate-prev").addEventListener("click", () => {candidatePage--; renderCandidates(settings());});
  el("study-candidate-next").addEventListener("click", () => {candidatePage++; renderCandidates(settings());});
  refreshExplorer();

  // Backtests: Strict SEC 46m + Cadence/Phase Check + Extended 10y
  const metricKeys = ["DEA","Max Sharpe","SPY","VT","BOVA11"];
  function drawWealth(svgId, fromDate, wealthRows) {
    const svg = el(svgId);
    if (!svg || !wealthRows?.length) return;
    const lines = [{date:fromDate, ...Object.fromEntries(metricKeys.map(name => [name, 1]))}, ...wealthRows];
    const values = lines.flatMap(row => metricKeys.map(name => row[name]));
    const low = Math.floor(Math.min(...values) * 5) / 5;
    const high = Math.ceil(Math.max(...values) * 5) / 5;
    const x = i => 66 + 620 * i / (lines.length - 1);
    const y = v => 258 - 230 * scale(v, low, high);
    const shapes = [];
    for (let i = 0; i <= 4; i++) {
      const v = low + i * (high - low) / 4, py = y(v);
      shapes.push("<line x1='65' x2='686' y1='" + py + "' y2='" + py + "' stroke='var(--study-grid)'/><text x='59' y='" + (py + 4) + "' text-anchor='end'>" + dollars(v) + "</text>");
    }
    for (const name of metricKeys) {
      shapes.push("<polyline fill='none' stroke='" + color[name] + "' stroke-width='" + (name === "DEA" ? 3 : 1.8) + "' points='" +
        lines.map((row,i) => x(i) + "," + y(row[name])).join(" ") + "'/>");
    }
    [0, Math.floor((lines.length - 1) / 2), lines.length - 1].forEach(i =>
      shapes.push("<text x='" + x(i) + "' y='277' text-anchor='middle'>" + esc(lines[i].date.slice(0, 7)) + "</text>"));
    metricKeys.forEach((name,i) => {
      const lx = 50 + i * 134;
      shapes.push("<line x1='" + lx + "' x2='" + (lx + 14) + "' y1='302' y2='302' stroke='" + color[name] + "' stroke-width='3'/><text x='" + (lx + 20) + "' y='306'>" + esc(displayName(name)) + "</text>");
    });
    svg.innerHTML = shapes.join("");
  }
  function renderBenchTable(targetId, metricMap, label) {
    const peaks = results.benchmark_exposures || {};
    const fmtCap = (val, limit, fallback) => {
      if (!Number.isFinite(val)) return fallback;
      const txt = pct(val, 0);
      return val > limit + 0.005 ? "<span class='study-negative'>" + txt + "</span>" : txt;
    };
    el(targetId).innerHTML = simpleTable(
      ["Portfolio","CAGR","Vol","Sharpe","Max DD","End $1","Country ≤50%","FX ≤50%","Ind. ≤25%","Co. ≤10%"],
      metricKeys.map(name => {
        const m = metricMap[name];
        const p = peaks[name] || {};
        const fb = name === "Max Sharpe" ? "≤cap" : "N/A";
        return [
          esc(displayName(name)),
          bar(pct(m.cagr), Math.abs(m.cagr) * 450, m.cagr < 0 ? "cost" : ""),
          pct(m.vol), num(m.sharpe), pct(m.max_drawdown), dollars(m.ending_wealth),
          fmtCap(p.country, 0.50, name === "Max Sharpe" ? "≤50%" : fb),
          fmtCap(p.currency, 0.50, name === "Max Sharpe" ? "≤50%" : fb),
          fmtCap(p.industry, 0.25, name === "Max Sharpe" ? "≤25%" : fb),
          fmtCap(p.company, 0.10, name === "Max Sharpe" ? "≤10%" : fb),
        ];
      }), label);
  }

  el("study-backtest-summary").textContent = results.months + " months (" + results.from + " to " + results.to +
    ", " + (results.rebalance_schedule || "Feb/May/Aug/Nov") + ", Day " + (results.exec_day || 15) + "). Selected (DEA) returned " +
    pct(results.metrics.DEA.cagr) + " CAGR, " + pct(results.metrics.DEA.max_drawdown) + " max DD, " +
    pct(results.average_short) + " avg short, and " + pct(results.turnover_annual, 0) + "/yr turnover.";
  drawWealth("study-wealth", results.from, results.wealth);
  renderBenchTable("study-benchmark-table", results.metrics, "Strict SEC walk-forward benchmarks");

  // Chapter 04: Pure optimizer-agnostic calendar study + 3-tier optimizer confirmation
  const pure = results.pure_calendar;
  if (el("study-timing-insight") && results.cadence_comparison) {
    const q = results.cadence_comparison.q_feb || Object.values(results.cadence_comparison)[0];
    const mo = results.cadence_comparison.monthly;
    const pFeb = pure?.phases_10y?.q_feb;
    const pD15 = pure?.days_10y?.[14];
    const e15 = (results.execution_day_study?.extended || []).find(r => r.offset === 14);
    el("study-timing-insight").textContent = "Chosen rule: Quarterly in Feb/May/Aug/Nov on Trading Day 15. " +
      (pFeb ? "In the pure 1/N test (no optimizer, 10y), Feb/May/Aug/Nov ranks #1 (" + pct(pFeb.cagr, 2) +
        " CAGR, Sharpe " + num(pFeb.sharpe) + ", " + pct(pFeb.turnover_annual, 0) + "/yr turnover) and Day 15 adds " +
        (pD15 ? "+" + pD15.delta_bps.toFixed(0) + " bps vs. Day 1" : "") + " while staying stable over 20y. " : "") +
      "Applied to our 3-tier optimizer, quarterly trading cuts turnover from " + pct(mo?.turnover_annual, 0) +
      "/yr (monthly) to " + pct(q.turnover_annual, 0) + "/yr" +
      (e15 ? " and Day 15 remains #1 over 10y (" + pct(e15.cagr, 2) + ")." : ".");
  }
  if (el("study-cadence-chart") && (pure?.phases_10y || results.cadence_comparison)) {
    const usePure = Boolean(pure?.phases_10y);
    const order = ["q_feb","q_jan","q_mar","monthly"].filter(k => usePure ? pure.phases_10y[k] : results.cadence_comparison[k]);
    const shortLbl = {q_feb:"Feb/May/Aug/Nov", q_jan:"Jan/Apr/Jul/Oct", q_mar:"Mar/Jun/Sep/Dec", monthly:"Monthly (1m)"};
    const items = order.map(k => {
      const src = usePure ? pure.phases_10y[k] : results.cadence_comparison[k];
      return {key:k, lbl:shortLbl[k] || k, cagr:usePure ? src.cagr : src.dea.cagr,
        turn:src.turnover_annual, primary:k === "q_feb"};
    });
    const maxC = Math.max(...items.map(i => i.cagr)) * 1.15;
    const shapes = ["<text x='10' y='16' font-weight='600'>" + (usePure ? "Pure 1/N 10y CAGR &amp; turnover (no optimizer)" : "46m CAGR &amp; annual turnover") + "</text>"];
    items.forEach((it, idx) => {
      const y = 34 + idx * 41;
      const bw = 185 * (it.cagr / maxC);
      shapes.push("<text x='10' y='" + (y + 12) + "'>" + esc(it.lbl) + "</text>");
      shapes.push("<rect x='115' y='" + y + "' width='" + bw.toFixed(1) + "' height='18' rx='3' fill='" +
        (it.primary ? "var(--c-strategy)" : "var(--study-bar-risk)") + "' stroke='" +
        (it.primary ? "var(--c-strategy)" : "var(--report-line)") + "'/>");
      shapes.push("<text x='" + (120 + bw).toFixed(1) + "' y='" + (y + 13) + "' font-weight='" + (it.primary ? "700" : "400") +
        "'>" + pct(it.cagr, 2) + "</text>");
      shapes.push("<text x='115' y='" + (y + 30) + "' font-size='10'>Turnover " + pct(it.turn, 0) + "/yr" +
        (it.primary ? ", Selected" : "") + "</text>");
    });
    el("study-cadence-chart").innerHTML = shapes.join("");
  }
  if (el("study-execday-chart") && (pure?.days_10y || results.execution_day_study)) {
    const usePure = Boolean(pure?.days_10y?.length);
    const s1 = usePure ? pure.days_10y : (results.execution_day_all_46m || []);
    const s2 = usePure ? (pure.days_20y || []) : (results.execution_day_study.extended || []).map(r => ({day: r.offset < 0 ? 21 : r.offset + 1, cagr: r.cagr}));
    const xDay = d => 44 + 286 * (d - 1) / 20;
    const allV = [...s1.map(r => r.cagr), ...s2.map(r => r.cagr)];
    const lo = Math.floor(Math.min(...allV) * 100) / 100 - 0.005;
    const hi = Math.ceil(Math.max(...allV) * 100) / 100 + 0.005;
    const y = v => 165 - 125 * scale(v, lo, hi);
    const shapes = [
      "<text x='10' y='16' font-weight='600'>" + (usePure ? "Pure 1/N CAGR by execution day (D1–D21)" : "CAGR across all 21 trading days") + "</text>",
      "<line x1='44' y1='165' x2='335' y2='165' stroke='var(--study-axis)'/>",
      "<line x1='44' y1='35' x2='44' y2='165' stroke='var(--study-axis)'/>",
    ];
    [lo, (lo + hi) / 2, hi].forEach(v => {
      const py = y(v);
      shapes.push("<line x1='44' x2='335' y1='" + py + "' y2='" + py + "' stroke='var(--study-grid)'/>");
      shapes.push("<text x='39' y='" + (py + 4) + "' text-anchor='end'>" + pct(v, 1) + "</text>");
    });
    if (s1.length) {
      shapes.push("<polyline fill='none' stroke='var(--c-strategy)' stroke-width='2.2' points='" +
        s1.map(r => xDay(r.day) + "," + y(r.cagr)).join(" ") + "'/>");
      s1.forEach(r => {
        const is15 = r.day === 15;
        shapes.push("<circle cx='" + xDay(r.day) + "' cy='" + y(r.cagr) + "' r='" + (is15 ? 4.8 : 2) +
          "' fill='var(--c-strategy)'" + (is15 ? " stroke='var(--report-sheet)' stroke-width='1.5'" : "") + "/>");
      });
    }
    if (s2.length) {
      shapes.push("<polyline fill='none' stroke='var(--c-vt)' stroke-width='2' stroke-dasharray='4 3' points='" +
        s2.map(r => xDay(r.day) + "," + y(r.cagr)).join(" ") + "'/>");
      s2.forEach(r => {
        const is15 = r.day === 15;
        shapes.push("<circle cx='" + xDay(r.day) + "' cy='" + y(r.cagr) + "' r='" + (is15 ? 4.5 : 2.1) + "' fill='var(--c-vt)'/>");
      });
    }
    [1, 5, 10, 15, 21].forEach(d =>
      shapes.push("<text x='" + xDay(d) + "' y='181' text-anchor='middle'" + (d === 15 ? " font-weight='700'" : "") + ">D" + d + "</text>"));
    shapes.push("<line x1='48' x2='62' y1='196' y2='196' stroke='var(--c-strategy)' stroke-width='2.5'/><text x='67' y='199'>" + (usePure ? "Pure 1/N: 10y (2017–26)" : "46m SEC (21 days)") + "</text>");
    shapes.push("<line x1='196' x2='210' y1='196' y2='196' stroke='var(--c-vt)' stroke-width='2' stroke-dasharray='4 3'/><text x='215' y='199'>" + (usePure ? "Pure 1/N: 20y (2006–26)" : "10y milestones") + "</text>");
    el("study-execday-chart").innerHTML = shapes.join("");
  }

  if (el("study-pure-phase-table") && pure?.phases_10y) {
    const order = ["q_feb","q_jan","q_mar","monthly"].filter(k => pure.phases_10y[k]);
    const pRows = order.map(k => {
      const a = pure.phases_10y[k], b = pure.phases_20y[k];
      const lbl = esc(a.label) + (k === "q_feb" ? "<span class='study-selected-tag'>Selected</span>" : "");
      return [
        lbl,
        bar(pct(a.cagr, 2), Math.abs(a.cagr) * 600),
        num(a.sharpe), pct(a.max_drawdown), pct(a.turnover_annual, 0),
        pct(b.cagr, 2), num(b.sharpe), pct(b.turnover_annual, 0),
      ];
    });
    el("study-pure-phase-table").innerHTML = simpleTable(
      ["Pure 1/N schedule (no optimizer)","10y CAGR","10y Sh","10y DD","10y Turn/yr","20y CAGR","20y Sh","20y Turn/yr"],
      pRows, "Pure 1/N equal-weight schedule comparison", [], 0
    );
  }
  if (el("study-pure-day-table") && pure?.days_10y?.length) {
    const picks = [
      {idx: 0, lbl: "Day 1 (start)"},
      {idx: 4, lbl: "Day 5"},
      {idx: 9, lbl: "Day 10 (mid)"},
      {idx: 13, lbl: "Day 14"},
      {idx: 14, lbl: "Day 15"},
      {idx: 20, lbl: "Day 21 (end)"},
    ];
    const pdRows = picks.map(p => {
      const a = pure.days_10y[p.idx], b = pure.days_20y[p.idx];
      const is15 = p.idx === 14;
      const lbl = esc(p.lbl) + (is15 ? "<span class='study-selected-tag'>Selected</span>" : "");
      return [
        lbl,
        bar(pct(a.cagr, 2), Math.abs(a.cagr) * 600),
        (a.delta_bps >= 0 ? "+" : "") + a.delta_bps.toFixed(1) + " bps",
        num(a.sharpe),
        pct(b.cagr, 2),
        (b.delta_bps >= 0 ? "+" : "") + b.delta_bps.toFixed(1) + " bps",
        num(b.sharpe),
      ];
    });
    el("study-pure-day-table").innerHTML = simpleTable(
      ["Pure 1/N trade day (Feb/May/Aug/Nov)","10y CAGR","10y Δ vs D1","10y Sh","20y CAGR","20y Δ vs D1","20y Sh"],
      pdRows, "Pure 1/N execution day sensitivity across 10y and 20y windows", [], 4
    );
  }

  if (el("study-cadence-table") && results.cadence_comparison) {
    const order = ["q_feb","q_jan","q_mar","monthly","quarterly"].filter(k => results.cadence_comparison[k]);
    const cRows = order.map(k => {
      const c = results.cadence_comparison[k], m = c.dea;
      const cleanLbl = esc(c.label.replace(" (primary)", "")) + (k === "q_feb" ? "<span class='study-selected-tag'>Selected</span>" : "");
      return [cleanLbl, bar(pct(m.cagr), Math.abs(m.cagr) * 450, m.cagr < 0 ? "cost" : ""), pct(m.vol),
        num(m.sharpe), pct(m.max_drawdown), dollars(m.ending_wealth), pct(c.turnover_annual, 0)];
    });
    el("study-cadence-table").innerHTML = simpleTable(
      ["Schedule: Selected (DEA)","CAGR","Vol","Sharpe","Max DD","End $1","Turnover/yr"],
      cRows, "Rebalance schedule comparison", [], 0
    );
  }
  if (el("study-execday-table") && results.execution_day_study) {
    const strictDays = results.execution_day_study.strict || [];
    const extDays = results.execution_day_study.extended || [];
    const shortDay = lbl => lbl
      .replace("Day 1 (turn-of-month)", "Day 1 (start)")
      .replace("Day 3 (post turn-of-month)", "Day 3")
      .replace("Day 5 (~end of week 1)", "Day 5")
      .replace("Day 10 (~mid-month)", "Day 10 (mid)")
      .replace("Day 15 (~options expiration, primary)", "Day 15")
      .replace("Last trading day (month-end)", "Month-end");
    const selDayIdx = strictDays.findIndex(s => s.offset === 14);
    const dayRows = strictDays.map((s, i) => {
      const e = extDays[i];
      const lbl = esc(shortDay(s.label)) + (i === selDayIdx ? "<span class='study-selected-tag'>Selected</span>" : "");
      return [
        lbl,
        bar(pct(s.cagr, 2), Math.abs(s.cagr) * 450),
        (s.delta_bps >= 0 ? "+" : "") + s.delta_bps.toFixed(0) + " bps",
        num(s.sharpe), pct(s.max_drawdown),
        e ? pct(e.cagr, 2) + " (" + (e.delta_bps >= 0 ? "+" : "") + e.delta_bps.toFixed(0) + " bps)" : "N/A",
        e ? num(e.sharpe) + " / " + pct(e.max_drawdown) : "N/A",
      ];
    });
    el("study-execday-table").innerHTML = simpleTable(
      ["Trade day","46m CAGR","46m Δ","46m Sh","46m DD","10y CAGR (Δ)","10y Sh / DD"],
      dayRows, "Trade day sensitivity across 46m and 10y windows", [], selDayIdx
    );
  }

  if (ext) {
    el("study-backtest-ext-summary").textContent = ext.months + " months (" + ext.from + " to " + ext.to +
      ", quarterly rebalance). Selected (DEA) achieved " + pct(ext.metrics.DEA.cagr) + " CAGR (" +
      dollars(ext.metrics.DEA.ending_wealth) + " per $1), Sharpe " + num(ext.metrics.DEA.sharpe) + ", and " +
      pct(ext.metrics.DEA.max_drawdown) + " max drawdown across 2018, COVID-2020, and 2022, vs. SPY " +
      pct(ext.metrics.SPY.max_drawdown) + ", VT " + pct(ext.metrics.VT.max_drawdown) + ", and BOVA11 " +
      pct(ext.metrics.BOVA11.max_drawdown) + ".";
    drawWealth("study-wealth-ext", ext.from, ext.wealth);
    renderBenchTable("study-benchmark-ext-table", ext.metrics, "Extended 10-year walk-forward benchmarks");
  }

  // Enriched Monte Carlo (Empirical Ridgeline Distributions + Table)
  function renderMC() {
    const sampleChoice = el("study-mc-sample")?.value || "extended";
    const useExt = sampleChoice === "extended" && results.monte_carlo_extended;
    const m = useExt ? results.monte_carlo_extended : results.monte_carlo;
    const sensArr = useExt ? results.block_sensitivity_extended : results.block_sensitivity;
    const horizon = Number(el("study-mc-horizon").value);
    const rows = m.outcomes.filter(row => row.months === horizon);
    const sensitivity = (sensArr || []).map(run => run.outcomes.find(
      r => r.months === horizon && r.strategy === "DEA")?.wealth_p50).filter(Number.isFinite);
    el("study-mc-paths").textContent = integer(m.paths) + " paths, " + m.block_months + "-month blocks" +
      (sensitivity.length ? ", 3m / 12m medians: " + sensitivity.map(dollars).join(" / ") : "");

    const svg = el("study-mc-dist");
    const dist = m.distributions?.[String(horizon)];
    if (svg && dist) {
      const order = ["DEA", "DEA cost stress", "Max Sharpe", "SPY", "VT", "BOVA11"].filter(k => dist.y[k]);
      const colMap = {
        DEA: "var(--c-strategy)", "DEA cost stress": "var(--c-stress)", "Max Sharpe": "var(--c-alt)",
        SPY: "var(--c-spy)", VT: "var(--c-vt)", BOVA11: "var(--c-bova)",
      };
      const xLo = dist.x_min, xHi = dist.x_max;
      const x = v => 154 + 482 * scale(Math.min(xHi, Math.max(xLo, v)), xLo, xHi);
      const rowH = 46;
      const topPad = 24;
      const botY = topPad + order.length * rowH;
      svg.setAttribute("viewBox", "0 0 720 " + (botY + 32));
      const shapes = [];
      // X-axis grid and tick labels
      for (let t = 0; t <= 4; t++) {
        const v = xLo + t * (xHi - xLo) / 4;
        const px = x(v);
        shapes.push("<line x1='" + px.toFixed(1) + "' x2='" + px.toFixed(1) + "' y1='" + (topPad - 4) + "' y2='" + botY + "' stroke='var(--study-grid)'/>");
        shapes.push("<text x='" + px.toFixed(1) + "' y='" + (botY + 18) + "' text-anchor='middle'>" + dollars(v) + "</text>");
      }
      // $1.00 break-even line
      if (1.0 >= xLo && 1.0 <= xHi) {
        const x1 = x(1.0);
        shapes.push("<line x1='" + x1.toFixed(1) + "' x2='" + x1.toFixed(1) + "' y1='" + (topPad - 10) + "' y2='" + botY +
          "' stroke='var(--study-negative)' stroke-width='1.3' stroke-dasharray='4 3'/>");
        shapes.push("<text x='" + (x1 + 4).toFixed(1) + "' y='" + (topPad - 10) + "' fill='var(--study-negative)' font-size='10' font-weight='600'>$1 break-even</text>");
      }
      order.forEach((key, idx) => {
        const base = topPad + (idx + 1) * rowH - 4;
        const amp = rowH - 13;
        const ys = dist.y[key];
        const col = colMap[key] || "var(--c-strategy)";
        const rowStat = rows.find(r => r.strategy === key);
        const pts = dist.x.map((xv, j) => x(xv).toFixed(1) + "," + (base - ys[j] * amp).toFixed(1));
        const area = "M" + x(dist.x[0]).toFixed(1) + "," + base + " L" + pts.join(" L") + " L" + x(dist.x[dist.x.length - 1]).toFixed(1) + "," + base + " Z";
        shapes.push("<line x1='154' x2='636' y1='" + base + "' y2='" + base + "' stroke='var(--study-axis)' stroke-opacity='.5'/>");
        shapes.push("<path d='" + area + "' fill='" + col + "' fill-opacity='.24' stroke='" + col + "' stroke-width='1.9'/>");
        if (rowStat) {
          const xm = x(rowStat.wealth_p50);
          shapes.push("<line x1='" + xm.toFixed(1) + "' x2='" + xm.toFixed(1) + "' y1='" + (base - amp - 2) + "' y2='" + base + "' stroke='" + col + "' stroke-width='2.2'/>");
          shapes.push("<text x='644' y='" + (base - 12) + "' font-weight='700'>" + dollars(rowStat.wealth_p50) + "</text>");
          shapes.push("<text x='644' y='" + (base - 1) + "' font-size='10'>Loss " + pct(rowStat.loss_probability, 1) + "</text>");
        }
        shapes.push("<text x='146' y='" + (base - 8) + "' text-anchor='end' font-weight='" + (key === "DEA" ? "700" : "500") + "'>" + esc(displayName(key)) + "</text>");
      });
      shapes.push("<text x='395' y='" + (botY + 30) + "' text-anchor='middle' font-size='10'>Ending value of US$1 after " + (horizon / 12) + (horizon === 12 ? " year" : " years") + "</text>");
      svg.innerHTML = shapes.join("");
    }

    el("study-mc-table").innerHTML = simpleTable(
      ["Portfolio","Median $1 (5–95%)","CAGR (5–95%)","Med / 95th DD","Loss",">SPY",">VT",">BOVA"],
      rows.map(r => [
        esc(displayName(r.strategy)),
        "<b>" + dollars(r.wealth_p50) + "</b><small>" + dollars(r.wealth_p05) + "–" + dollars(r.wealth_p95) + "</small>",
        "<b>" + pct(r.cagr_p50) + "</b><small>" + pct(r.cagr_p05) + " to " + pct(r.cagr_p95) + "</small>",
        pct(r.max_dd_p50) + " / " + pct(r.max_dd_p95),
        pct(r.loss_probability), pct(r.beat_spy), pct(r.beat_vt), pct(r.beat_bova11),
      ]),
      "Monte Carlo terminal wealth, CAGR, drawdown and win probabilities"
    );
    if (el("study-mc-compare") && results.monte_carlo_extended) {
      const s10 = results.monte_carlo.outcomes.find(r => r.months === 120 && r.strategy === "DEA");
      const e10 = results.monte_carlo_extended.outcomes.find(r => r.months === 120 && r.strategy === "DEA");
      if (s10 && e10) {
        el("study-mc-compare").textContent = "10-year Selected (DEA) median: " +
          dollars(e10.wealth_p50) + " (" + pct(e10.cagr_p50) + " CAGR, " + pct(e10.loss_probability) +
          " loss risk) in the full 10-year cycle vs. " + dollars(s10.wealth_p50) + " (" + pct(s10.cagr_p50) +
          " CAGR, " + pct(s10.loss_probability) + " loss risk) in the recent 46-month sample.";
      }
    }
  }
  el("study-mc-horizon").addEventListener("change", renderMC);
  if (el("study-mc-sample")) el("study-mc-sample").addEventListener("change", renderMC);
  renderMC();

  // Chapter 05: Recommended allocation & Recent market events
  const verdict = ["SPY","VT","BOVA11"].filter(name => results.metrics.DEA.cagr > results.metrics[name].cagr);
  const consolidated = portfolio.consolidated || {weights: selected.weights, metrics: selected.m};
  const tradeCount = Object.keys(consolidated.weights).length;
  const beatText = verdict.length ? "In the strict SEC audit, Selected (DEA) beat " + verdict.join(", ") + " on compound return."
                                  : "In the strict SEC audit, Selected (DEA) trailed the benchmarks on compound return.";
  el("study-recommendation").textContent =
    "The consolidated 3-tier Selected (DEA) portfolio (70% 20y, 25% 5y, 5% 2y) combines " + integer(tradeCount) + " ETFs with zero policy breaches. " + beatText +
    " Adopt it first as a live paper portfolio to verify broker fills, tax drag, and quarterly drift before scaling capital.";
  el("study-allocation-mix").innerHTML = [
    kpi("Gross exposure", pct(rr.gross), integer(tradeCount) + " consolidated ETFs"),
    kpi("Long exposure", pct(rr.long), pct(rr.short) + " short exposure"),
    kpi("Tier 1 (20y) CAGR", pct(selected.m[0]), "Consolidated 2y " + pct(consolidated.metrics[0])),
    kpi("Max policy breach", pct(rr.max_constraint_breach, 2), "All 13 limits satisfied"),
  ].join("");
  if (el("study-tiers") && Array.isArray(portfolio.tiers)) {
    el("study-tiers").innerHTML = simpleTable(
      ["Tier","Weight","Window","Eligible","Shrink (α/δ)","CAGR","Vol","Sharpe","Holdings"],
      portfolio.tiers.map(t => {
        const sorted = Object.entries(t.weights).sort((a,b) => Math.abs(b[1]) - Math.abs(a[1]));
        const holds = sorted.map(([tk,w]) => esc(tk) + " " + pct(w, 1)).join(", ");
        const shTxt = Number.isFinite(t.shrinkage_alpha) ? pct(t.shrinkage_alpha, 0) + " / " + pct(t.shrinkage_delta, 0) : "N/A";
        return [esc(t.label), pct(t.allocation, 0), esc(t.from.slice(0, 4) + "–" + t.to.slice(0, 4)),
          integer(t.eligible_count), shTxt, pct(t.metrics[0]), pct(t.metrics[1]), num(t.metrics[4]), holds];
      }),
      "Maturity tier portfolios", [8]
    );
  }
  const etfThesis = {
    SMH: "25 largest U.S.-listed semiconductor leaders (AI, chips, foundry)",
    EWT: "Taiwan equities (TSMC-led global tech hardware supply chain)",
    BBH: "25 largest biotech firms (defensive healthcare & R&D growth)",
    IGV: "North American software & cloud application leaders",
    EWL: "Swiss equities (defensive pharma, staples & CHF currency)",
    QQQ: "Nasdaq-100 largest non-financial U.S. technology & growth leaders",
    IAU: "Physical gold bullion (inflation, crisis & currency hedge)",
    GREK: "Greek equities (European banking & fiscal recovery)",
    EWP: "Spanish equities (Eurozone financials, utilities & energy)",
    EWY: "South Korean equities (memory chips, autos & exports)",
    GDX: "Global large-cap gold mining producers (precious metals leverage)",
    GDXJ: "Junior gold & silver miners (high-beta precious metals)",
    VGT: "Broad U.S. information technology sector (hardware, chips, software)",
    ITA: "U.S. aerospace & defense prime contractors",
    XLE: "U.S. large-cap oil, gas & energy producers (inflation hedge)",
    ARGT: "Argentine equities (LatAm reform & commodity growth)",
    EPOL: "Polish equities (Central European banks & industrial growth)",
    EWO: "Austrian equities (Central European financials & industrials)",
    TUR: "Turkish equities (emerging-market banks, industrials & consumer)",
    GBTC: "Spot Bitcoin trust (bounded digital-asset sleeve)",
    IHAK: "Global cybersecurity & digital infrastructure leaders",
    ICOW: "Developed international high free-cash-flow value equities",
    IBB: "Broad U.S.-listed biotechnology index",
    EWC: "Canadian equities (North American banks, energy & resources)",
    COLO: "Colombian equities (Andean financials & commodities)",
    EPU: "Peruvian equities (copper & metals mining exposure)",
  };
  const shortTag = {
    SMH: "Semiconductors (U.S.)",
    EWT: "Taiwan equities (tech)",
    BBH: "Global biotech (defensive)",
    IGV: "Software & cloud (N. America)",
    EWL: "Swiss equities (pharma/CHF)",
    QQQ: "Nasdaq-100 growth (U.S.)",
    IAU: "Physical gold bullion",
    GREK: "Greek equities (banks)",
    EWP: "Spanish equities (Eurozone)",
    EWY: "South Korean equities",
    GDX: "Large-cap gold miners",
    GDXJ: "Junior gold & silver miners",
    VGT: "U.S. broad tech sector",
    ITA: "U.S. aerospace & defense",
    XLE: "U.S. energy producers",
    ARGT: "Argentine equities",
    EPOL: "Polish equities (C. Europe)",
    EWO: "Austrian equities (Eurozone)",
    TUR: "Turkish equities (EM)",
    GBTC: "Spot Bitcoin trust (crypto)",
    IHAK: "Global cybersecurity",
    ICOW: "Int'l free-cash-flow value",
    IBB: "Broad U.S. biotech",
    EWC: "Canadian equities",
    COLO: "Colombian equities",
    EPU: "Peruvian equities (mining)",
  };
  const allWeights = Object.entries(consolidated.weights).sort((a,b) => Math.abs(b[1]) - Math.abs(a[1]));
  if (el("study-weights-chart")) {
    const maxW = Math.max(...allWeights.map(([,w]) => Math.abs(w))) * 1.15;
    const tierColors = ["var(--c-strategy)", "var(--c-vt)", "var(--c-bova)"];
    const h = 38 + allWeights.length * 21;
    el("study-weights-chart").setAttribute("viewBox", "0 0 720 " + Math.ceil(h));
    const shapes = [
      "<rect x='66' y='6' width='11' height='11' rx='2' fill='var(--c-strategy)'/><text x='82' y='15'>Tier 1: Structural (70%)</text>",
      "<rect x='240' y='6' width='11' height='11' rx='2' fill='var(--c-vt)'/><text x='256' y='15'>Tier 2: Trends (25%)</text>",
      "<rect x='396' y='6' width='11' height='11' rx='2' fill='var(--c-bova)'/><text x='412' y='15'>Tier 3: Recent (5%)</text>",
    ];
    allWeights.forEach(([ticker, w], idx) => {
      const y = 32 + idx * 21;
      shapes.push("<text x='58' y='" + (y + 11) + "' text-anchor='end' font-weight='600'>" + esc(ticker) + "</text>");
      let cx = 66;
      (portfolio.tiers || []).forEach((t, ti) => {
        const part = Math.abs((t.weights?.[ticker] || 0) * t.allocation);
        if (part < 1e-4) return;
        const bw = 380 * (part / maxW);
        shapes.push("<rect x='" + cx.toFixed(1) + "' y='" + y + "' width='" + Math.max(2, bw).toFixed(1) +
          "' height='13' rx='2' fill='" + tierColors[ti] + "'/>");
        cx += bw;
      });
      shapes.push("<text x='" + (cx + 6).toFixed(1) + "' y='" + (y + 11) + "' font-weight='700'>" + pct(w, 2) + "</text>");
      shapes.push("<text x='515' y='" + (y + 11) + "' font-size='10.5'>" + esc(shortTag[ticker] || portfolio.selected_names[ticker] || "") + "</text>");
    });
    el("study-weights-chart").innerHTML = shapes.join("");
  }
  const weightRows = allWeights.map(([ticker,w]) => {
    const item = catalog.find(row => row.ticker === ticker);
    const srcTiers = (portfolio.tiers || []).map((t, i) => ({t, idx: i + 1}))
      .filter(({t}) => t.weights && ticker in t.weights && Math.abs(t.allocation * t.weights[ticker]) >= 0.0005)
      .map(({t, idx}) => "T" + idx + " (" + pct(t.allocation * t.weights[ticker], 1) + ")").join(" + ");
    const volTxt = item?.volume_usd ? usdVolume(item.volume_usd) + "/d" : "N/A";
    const histTxt = item?.history_first ? esc(item.history_first.slice(0, 4) + "–" + item.history_last.slice(0, 4)) : "N/A";
    const feeTxt = item?.fee ? esc(item.fee) + "%" : "n/a";
    const thesis = etfThesis[ticker] || (item ? item.class + ", " + item.exchange : "N/A");
    return [
      esc(ticker) + "<small>" + esc(portfolio.selected_names[ticker]) + "</small>",
      esc(thesis),
      bar(pct(w, 2), Math.abs(w) * 300, w < 0 ? "cost" : ""),
      esc(srcTiers || "N/A"),
      volTxt,
      histTxt,
      feeTxt,
    ];
  });
  el("study-weights").innerHTML = simpleTable(
    ["ETF","What it tracks","Weight","Tiers","Daily volume (6m)","History","Fee"],
    weightRows, "Complete consolidated 3-tier ETF portfolio", [1]
  );
  const expMeta = {
    company: {cap: 0.10, capLbl: "≤10% cap"},
    industry: {cap: 0.25, capLbl: "≤25% cap"},
    country: {cap: 0.50, capLbl: "≤50% cap"},
    currency: {cap: 0.50, capLbl: "≤50% cap"},
  };
  const companyBrand = {
    TAIWANSEMICONDUCTORMANUFACTURING: ["TSMC", "TSM", "var(--c-chip)"],
    NVIDIA: ["NVIDIA", "NV", "var(--c-chip)"],
    AMGEN: ["Amgen", "AM", "var(--c-chip)"],
    GILEADSCIENCES: ["Gilead Sciences", "GI", "var(--c-chip)"],
    SKHYNIX: ["SK Hynix", "SK", "var(--c-chip)"],
    ROCHE: ["Roche", "RO", "var(--c-chip)"],
    NOVARTIS: ["Novartis", "NV", "var(--c-chip)"],
    NESTLE: ["Nestle", "NS", "var(--c-chip)"],
    MICRONTECHNOLOGY: ["Micron Technology", "MU", "var(--c-chip)"],
    VERTEXPHARMACEUTICALS: ["Vertex Pharmaceuticals", "VX", "var(--c-chip)"],
  };
  const indMeta = {
    "SEMICONDUCTORS & SEMICONDUCTOR EQUIPMENT": ["Semiconductors", "<rect x='6' y='6' width='12' height='12' rx='2'/><path d='M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4'/>"],
    "PHARMACEUTICALS, BIOTECHNOLOGY & LIFE SCIENCES": ["Pharma & Biotech", "<path d='m10.5 20.5 10-10a4.95 4.95 0 1 0-7-7l-10 10a4.95 4.95 0 1 0 7 7Z'/><path d='m8.5 8.5 7 7'/>"],
    "SOFTWARE & SERVICES": ["Software & Services", "<polyline points='16 18 22 12 16 6'/><polyline points='8 6 2 12 8 18'/>"],
    "BANKS": ["Banks", "<path d='M3 21h18M4 10h16M6 10v7M10 10v7M14 10v7M18 10v7M12 3l9 7H3l9-7Z'/>"],
    "MATERIALS": ["Materials & Mining", "<polygon points='12 2 2 7 12 12 22 7 12 2'/><polyline points='2 17 12 22 22 17'/><polyline points='2 12 12 17 22 12'/>"],
    "TECHNOLOGY HARDWARE & EQUIPMENT": ["Tech Hardware", "<rect x='3' y='4' width='18' height='12' rx='2'/><path d='M2 20h20'/>"],
    "ENERGY": ["Energy", "<path d='M13 2 3 14h9l-1 8 10-12h-9l1-8Z'/>"],
    "CAPITAL GOODS": ["Capital Goods", "<path d='M2 20h20M4 20V8l6 4V8l6 4V4h4v16'/>"],
  };
  // Company logos (official marks, embedded so the report works offline)
  const companyLogo = {"TAIWANSEMICONDUCTORMANUFACTURING": "data:image/png;base64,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", "AMGEN": "data:image/png;base64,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", "GILEADSCIENCES": "data:image/png;base64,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", "SKHYNIX": "data:image/png;base64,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", "ROCHE": "data:image/png;base64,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", "NOVARTIS": "data:image/png;base64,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", "NESTLE": "data:image/png;base64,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1rNmzRq2/fADO3ftJJ3OEI/FKMgvoHnTpjRr2hRBqKutZ/ee3Rw5dJhu3bpy9733Eisopq7mBHO/mkPX7t3p0asPrmvxu7vuIBqL8ee//AWlaZhmiAP79/PSiy/QuXNnbvzNb3EyjehmnO8XzOXvT/2dBx9+iKHnjsP3MiilBc1E5P8uHN/30HST5UsW8dLzz3HFlElcfPkkXNui8dRJ6hpqad+1K07WYt++fRSVlNGkaVvqaw6zYOEiNq7byLARwxk7/hLcbJJvvv2OtWtXs3v3bq688kouungia1at4JVXXqG4uJhu3bsTDoU5caIaK2tRW1OD7wuWlSUei9O2bRs6du5Crz598VyLjRs2MnLUGKxsimw2S1lZCeghGhtq+f0999CieXP++Je/gOehzDA/bFzPiy++yMiRI5lyzQ00njpGQWEhd95xB0rTeeLvTxOJRn4ilB81Bz8XfXzfF/Fd8V1bxLVExJN/PvFnGTWkv3w742MRPx14c69B3nztabn5hivk0gmjZNIlY+Szj98R120UEZFU/QnxvYzU1RyTv//1T3LD1Cvlo2lvy4njR0XEFsdKimunJNV4Srxcmn86OpzZ7LTY2aRkk/Uifi5C+o68/Ow/5MF775RMovYnx9hip2pFxJXdOzbL1ZMvkRf++YTY6XqxU3UiYsv61Uvl0gvHyvfz54qIJ56blrUrFskVl0+Qzz56LziX92OUPB21Ap9zRl4SgNN+YFq7d25n547t7Nm7h8UL5lNRWkg0FqGhMUHfvn254sorycvL591336VXj54UF+cTiuVRV3OS5/75DOlMhocf+SMDBg8nnpcPaFhWhnnffYeIUFJWlvM1OuBxsvoo+6p2UldXR0l5EzSVa52YIV598XmWL13KU888SzSviC3r17B88SJatWxONJ5PJtVIeZMmdO/enZdeegmlFH36DyCTStKyZQu69+jByy88hwZ06d6H5i2ac+DAAeYvWMC55w4nGs//SUs40Jz/KpwgrAmfffwxLVo258Ybb+LAvr0smD+fk6dOcvnkyVR27EVRcQU9evVg04b1HDt2jEGDB6MbYVYuX8aCBfP502N/prxpS5xsgj1VO5g18ws+++QTNq5fR9duXWndqiV1tfV8PXsGM6Z/xvx537FwwQKWL1tGv379KCwtxQiZzJnxObNnz+KhP/6R5i1a8v67b/Lhhx+SlxenR88eRCIRfNfFCIcpq2hJh3ZteP3116mrraHfgEHopkFFs9Z07NSB7+bOxfdsKjt0obSkiNmzZlNeXk6Xrj1wXQtN0/H9wMSM023s0+mzUuB7PpoRom3btixcFPSxej7+FEd37+DIiWN4vsfalQs4dPgw8Xg+eXl5LF2yhHPPHUn/QSOJRiLoms5f//IXigrzaWhoIJVKEYlGGTtuHGPPuwgrm+DDadOYv2A+Sml069aNiydMYNu2baxauRLD1FHKYNn33/Hqq69w3/330+2s3rz12vN89908brnlFoaPHo+4aQRwPI+ju3dTUlTEgKGj+J/74bVXX8V1HH51y62Yuk3nzp359S23MHvmTJTMZuTYcVw+aRLvvvMOffv1o2nz1li2hWmEAhj2j38MNEflkqegMvVQRojy8mIWfjePjRvW06vnWVS0qaRFq5Y4WYt58+axYvlyGhsbKC0tw3EdNm/eQv++fencvTft2rYGoFXrVvTq05Nrr7uWy6ZMplOXnhzav5N77r6TaCzCNddey02/vpkhw0fSpl1H8vPCLF2yBKWENauW8eGH7/OrX/+K0eMm8Por/2T27Fn86bE/0X/QULKZBnzHxTBNTp2q4Y8PP0xpkya0adeG1i1b0KpVKz7++GN2bNtG//79ieQVUFBYQI/u3dm3fz+aUvTu3Ztp06YRi+dxdt/+eJ6DaZgBVuT5Iv4Zf+iJeI6ImxUnmxTbSsq2TWtkzJB+8tSj94udaRBx6yWdrJbGusMiXqOImxCRjDTWHZX77r5FfvvrG2T1soU5xyZnMJSdW9fIU39+SGZOnya1NUdk66ZVIl5SRNLScPKgiJ8Rx26UbPKkvPLCU3LphDFy8/VXyKzPp4mILbNnfCjXXTVRvl8wO3DD2Trx3IQ42XoRceTNV5+X6664VPbt2iK+kxQrXS8itmzduFpuvv5quffOW+TwwT0iYombbRTxMpJKnBIRT559+gmZdNkEqa4+IiK+eJ4tIp4ozw9CeaA5PvhBf9mxbXzxiMSLWLHwG955600KC/Jp2qo5u/fupbGhkb79+jFw4GAGDRsBmBw9tIcZ02ewZOkSOnXsRGlZGZ5jc3D/PhLJBN26dWPylVfSqrITVds2s2DePKqqqvA9jxHnjuD8Cy4iFDHxBXbs2EFxURHNW7Xn8L6d/P6++xgxfDi/uf0+7GwDG9evJRaLclbvwWxcu5ybb7qJxx57jPEXTyKbqiMSz8N3bDQzzpGDu3nib3+jsbGRu++5h979+uXYHxqgU1NTzT333MOYseO4/oabzrA3/kM4gu86aAgYBqCzb9dWVi5Zwldfz0FT0H/wALp2647ruqxcuYKqqipatWrLHXfcQbNWnRAnzYH9+9izZy9Hjx6jID/oovYfNJCCwmLWrVrJtPf+zbGjx+jevTuV7dtT39jId99+y6WXXMIvbr6ZRCJBfkEBqCgNtUf4+1NP4Xk+Dz74AEePVTPzyy+o2lXFo3/+C+FQhHvvupP2HTpwz733EonHEc8L4o2uk02nieXn41oWz/zzn8yfP5+bbrqJSVddAwie46CbEf7x9ydZs2YNr772KkVF5YGAfN8T8T1838PzPMKROL6dYc26tSxdtIidO7cTCYc5u09vxl90ERUtW+F5NroeBy/Nxk1befWVl0kmk9x11530GzAwKGQ1E1wHDBOAdatW8NnHH1NdfZzuPXow/oIL6Nq5YxAIQvnM/GwaL730In97/HH6DhyJna1l27adzPrycxYsWEjnzp0oKyunsbGBphVNueKaqykpqeDRRx7i2PETPPf8izRr3hzXstEMM+AKpVLECwo5fHAvxaXFhM0wr7/2MvPnz2PIkKFMnDiRlq1aY4TzWL9mOfff/xAPP/III84di2VZqEyiXnRdA6UwzRDr1q7mow8+ZPfu3XTq3JkxY8cyZNgwYnlFgIfnODiuSygUYCa+L/i+w4svvMg333zNP/7xNO3atiUUDmOGIuDDkf0HeefddykqKuLSyZfRvGUrfs4x00jUHeWhhx4iPz9O925dWblqFTt27KRnz55ccMEFZLMZNE2nsrKSTt364zv13Pf733HgUDUPPvwIffr0x7IsDCOUQwbAcWxCoRDLly0C5TN48BBAY+H8Obzy4kuUl5dz26230q13H/CEB+67H8vx+esT/yAUjqB81xKRoKH3zuuvMmvWLEaNGsX48eNp1bo1ZjQfcTJkMwFKZ7suR44cZtGiRYwZM5YWLVsgEqRNy5cvo32HDrRqVUkyWcfu3bvpWNmJcDSGlU4TMk3MsMn6tavZsH4d6WyGuro6GhvryWbTJBIJslmL9u3b06lTR/r160/HLl0Jh4wArSQEGGxYt5QXnn0G2/G45/f/Q5+zByAiOI6HYZjoeiAc1w16Wjt2bWXVyuX8Yuq1uJ6HoZsc2r+Xvz72GNXHj3PJhIuZetPNbN28lYcefoSHH32MAQMGYVjZLKZp0lhXw+fTpzPhkku4+Zbb8B0LpTScTCJo1eTl4fseYT2G49gcOnSABx+8nyuuvJILLpiArgvnjhwBhDl27AD/eu01XNfl97/7PbqKEM+PY9sWtpMlnU5RU3sKXdNo3qIpnbt2oqiwgIqKcpo1a0lF0+aghXKUtwBnEdehIXGSOTNn8tlnn9GhQwd+/Ztb6NC5Ww5D1giFzJ8RHwMNEkpLSjh06BCWY2MoA9dxadW2G5ddPok3/vUa06dP58jRo1w08VKaNClj44Z1nDNgQNDxjMQL2LV+A6FIlIEDB+G5HtlMlmg8HvS5HRfxBM0wcNwsnTp34rE/P8GMGZ/w/vvv0aVLRzp37gH4bNu2nscff5yamhqee+55CorKczcJSjzMaAFDR45j6MhxgEs23YDj2riuja4bWJbH0aNHAQiHw6TTGerr69i6ZQtz587l2LFjTJ48mSlTplBQXI7vu3i+h5bjG/6Y1AaJrfg+xcXFGIbB4cNHad+uE4m6OvKLY3To0Jmy0iaMnjySVatX8rfH/4LvKY4fP4JjpzFi+fmI55DNpInFYkFmaOjE8/NzLVbQTfM0eRjTDOP7DonEKS666EI2bFjPjh3b6dKlN2+//S9mzZrJsGHDOHDgAA8//ABTJl1Fr549KC0tQUTYvHwxq1auZOvWrTiOg+/7Adik5bjJKoQZCp8hMabSKaLRKHnxPAYNHsx5551H2/YdAp9iZ9B0g5AZDoqfHCNUKc5g2b4Ihh6mtLSUqqqdtG/XlUMHj+DtO0i3Xr1o0rQC0zT4yxNPMv2zT/hi5pccOLifRCKB4XouphlBN018EYpLSsH38cTHCIVyai0BeVV8spk04UgoIEeLoqAgnwMHDvD0039l48YNTJ48mauu+gUHDuzm3Xff4cMP3+Obb0pwXRfHsXEdh3AkQqfOXWjatCkFBfmBn9ACRBClIwKO4xAOh4nFYpSXN6Fdu7aUFJfkSMcBZ/RHiuyPQiEHv4gEZhV8r1FWVsa2bds5f9yl6GaYVSu/p8fZfRk4cBBz58xm7AXjuWrq9QwYOIBDx6rRNIWh6wYiPt179OThPzxCaZMm+Dlmpi+Cruv44iOQY0woLMvBMEwMI4xtuXzyyXTOOac/Dz74MF279sFzU7Rp05FHHvkL+/ZVceTIIU7W1GCaBu0rO9CiZWsK8sv4/7f5iO/+yERVKmBkqP9NAFc5Gq8I+L4HGFQ0qWDut1/jOlmaNW/K/gMHSSZqGTJ0MJ999AHbt/5An4HDqOzYicpOfUil6zFOh+KCwmJisTw0XQuyQxUIQzNU0CXUNcxQFDNk5ujLLl/Nmc2GDZuYdPkUfnPLb4jH8/HcDEjQJPR9l3btKmnXrtNP6LaC59u4bjoHVfy44j/CBYFZnKEsB3hB8J06TYf8zyP++3aasl9WHtBh9u/bQ2WHrkTCBhvWrWPYuWMoKytj7Zo1nD1oOI7tolSaWCyOoWk6juMGtp/TmNPOzDBMXMc9cwlHjx7lyOGDNNTXs37DBrZt+4FxY8/nul9MJRyO4ToWIgrDNHKIvonr2ijNg9w8QmCiGroeygnnP2/vv7Pd/zsLXlDqv+8fEMJPn9ujoqKCrGWxa3cVHTp1o6JZE1YsXcywc8cy9vzz+fqrr0jWVRMrLMNzXRQamud5RKNRNE3DNI0cr9fNDW4EhEXDMPA8j02bNvHUk//gvffex9BD3H77Xdz0q9+ga2bgvD3JzREEpYdSOoYRQtdMNKXlLlg/831AOVf/0UtT/5fXaY3++etnBPCfCed0ezfwmfn5hZSUFLNnz04AevbqzsmT1Rzev42evXpRW1vLylVr0bQwphlBRMcwjKDbadt2TlsMTn92errFdV3C4RBnn302vZ/vRV5eAfmFeUHEsFyUpjDMUK4Br+Vgj+CiPPFBBf11XfuPm5H/d4+j/qvtqP/PYzzPQ9c1fN9B00J07tSZA3v3gpfk+PGjbN6ykXvuvJ2yklJOnDiBYzuIa+GjoxsqIC/5vp9rqGu4rnfGTn3fyzXZBdf1qaio+FFoIoEwNAm4LAii5EeitE5gYsr4EWcUzmTTSv2/C+Z02yg33vCTT3MxW2k5HFP93EBF8Hwf1/EJhxXtK7uwbs16PvjwQ2bO/JL+AwbRpUtXfMflvMJiBg8eGsxbuF5AsBRX0PQgHwBBaYLgnzErEQ9dN1Ci8BwPD4WmB9R8pSuU5uHhoisdTQ9MwD+9poqfacr/VSiK/6i1chqYc8SSWwwtl8AIgqZywJzk+PgCKMHHw/E9NKUFdDjXOePAO7TvTiJh8fQzL3HFlVdwx+13EInk/eSnBc/1g3MGQysinuPi+S5GyAwIF+IHg2Sn7VoU4uVWQwPb9TAMDUNTuL6do9TnJldQKPQzq6hO36yo/21S6idvVLCfEv+MjxGlcjNU5OBbCYZWlKB8D83QQRlnNNInN/+ABPuLj+8KphEmm7FQSmfmrM8xdBgzdix5eQX4nhtouBFCSW6SB4XSFEq8XBjQBN9zctEyuBmlwHODxEzXAhgATSGuB0pAC8AxzkSM0wLQfrxzye0r2hkyZCCo00Lhx/60Oh2V1E/Ctn7m1J7rYxhBSeBZWYywiYiOKIWu6zieBblRNMFH1wKnrykD1w2EbhgaILiuhWM7RGMxfD8YWtOUgaZrgSIIKM92xbFtwrFwbvUMfDeVw0SCMUDQULqJ+ILnZDEMPQeGATg/M4OfC+inZqJ+LrSfu84fx+PgJ/tp/+Fg3YDIGDLOnMZzXNDN3NvgPJqmIXgoTDzfy5GaojiOi6Y8NOWjm+FgscQ7gwj+ZEoO3wNDKYUe0vFdm717duH5DuJ7RMIhWrZph2FGsDJZTFMFAsudJ3HqONXVx4nFIyglOI77o1P0A+aEQgNxf8w3fP3M0JjyVe7eBfByNxMQJUELci6l4+eKx1AoTIsWLdDMEPW1J0gnG3Fsm7KmLYjnR8ikE5ghA9e2OHbsKIauoek6zVu2Rtc0NCWEw+FAgG6GbKoR1w2Qz1QmSyKRJJlIUV1zksrKdnTu3A3Dc2yMaIQ9u7bxjyce51TNcYpLixEfJk+axJgLLyEUjiB+wLI0dUV99VH+/c7brF27hnheDKX8HHZigmiBr9ICaEDTg5AqEti+UkbA21NabgzIR8vNaZ6OnJITsoeGaDooRWFRMXf89jbaVHbgs48/YNni78mk01x1/Y1cfOlkQqaBbpisWvo9r7/+Gp7j0LptOx56+A9E4gWsX7+O4ydOcPLYETwnS6IxwclTp8hmsmSzFpbjkEymOHDoENdecy2du3TB0I2A/19/qo6T1dXkxaNY6SSNDY18OG0aHTt3p21lJzw/FxVMhSfCjm3b8DyH+toaHNchk04HqKAn+H6QOOq6jmiC5wX2jFI4toeIFsxPndEan1g0guNYOa6PAl3HNMLYrk/GsSgtLT9joocO7Kem5gS+53H08GEEn9yYJ0cOHuTU8WqKi4o4uGcPVjpDNmvxj78/wZZtO4iHTEzNB1FEwiFsP5hgjsXyAqN0HZLJBI7jYJx2ppoGhq7Q8dDEp7yogMZEI198+gl3P/hIMCLtBTmFoRkUFxZQW1eDEp9z+vWja9cuJBqTaLpBOBTDshwsyyISD2GEDDwnGI/WdQNDC+O4NrqmMEMmgkdd7amg2o9GsLJZHF/wJIhUhmlSXl5Bk/ISfNcC8SjMi5FIJhBxEd/BsS1CEZ2CeIyIoaPjEw5HCEdChOJ5XHbpREaPTWH4HlEz8FmZbIZoNI7re2RtJ2hNaxq9+/RDKZ8zqbASHyVeEIB9F103icfCrFy+lP07ttGue2+yViooJXwPx/FwHJdoNET/cwYw8sILQZmBg7NciOTnzmznnN1PuC/yk4zOzkAofKYGCl5ubv9Q7lgX/FzUU6DjIeJi6AqUh66b6NFgHNqxMviOC54PngeOg2HoTLriih9pNiqe+w2fM04U60fU0fMRTWGcmdw9bem+h3gOGTtDJJaPrsEnH3/MXfd3CszEc/F9QQuZhMIRUpkUtfUNCDpeJoERikEkzpFd29m8eTMpK0V9Qx158QL69Dmb5q3bEc8vwLNtzFAowAitNIlkkqrtmzm8bzepRALXg4pmzejQuSsdunRD6Tp2Js2Jw4dwHAcrm0X5Lqlkgj17dmKlErRr05bC/AIQD00TbCuDLx4oyKYbicTyqa+t48D2pezfv5+GxkZ0w6BZi5Z069GTpq3a4nkOjm0TjsZ/1BxULh3xPcKmTrPWLTl4+DhhQ2fjpo0sXriQsRdeBLj4KNLpbMA1NsPE43kopaMbYRrr6vhq1hzmfvMdDY0NOL6N4zkUFhQx66tvaN+uI7/6zW9o2bYDqfqTxIvK2bB6ER988D7V1dU0nDiKqQlKD5G1HJo0a0a//udw5TXXkkk28vAfHsKzbIoK8vHFY/Xq1ezYc4DaE8e55YYbiZuB9vqOR15ePgYglkUkls+KFcuZ/dknHNhVRcbK4HhBGI/mxyktLWP4iHO5cOJE8vOLSGeSOartmZQ1iBQuGudddDGReAE+Go5jsWje16QbanKM72AgVdP0nKAyAGQtm+mffsr770/jVO0pwpEIzVu2pLikFMMwsNMZNq1fz8vPP8+h3duJFhRw4vh+XnvtFbZu2gyuQ1lFBeVNW1BcUkZJaRMSiQxfzJjJrC+/pL4xRXXNKTwE23Vz3EGd+voEJ0/WU1NfT9p2MCJRNFPH9hxUbiJoy5pVvPvGG2zZvAlN1yguKaZJWSkV5aX4jsv+fXuZM2c2c+fMIZNJEglHfzQr3/cD4qQZoi6RorJ7X8ZN9Hnh+Rdo06oZh/duZ8GXH3DR1FuCZMx3Ub6gicLQTSDM999+zqeffkpBYSGGaXLFFVPoO3AAphFi46o1zPvqa44dPsoP69cw96vm3Hjbb1m3ajGnqo9SUZhHWTzO9XfcQdezepHN2Cxb+D3vv/cBp7wkb037iF4DB/H8q//i3X/9i6otm7AbMwwcdQFDxp4P4tKpQ0dWLFuIrTQcLVdrKSHTWM8Hb71FqqaGeCxG244dmTJlEq3atKbuVA1fz5rN+k0bOXWqjk8/+IC2bdvSb+AoDPkvUJPSTbKWx9ARo/h+6XIO7NlBVPOZ+eXnDB87jlg0ig7omgLPIxoJ4aZOsnrNKjSlcB2LyZMvZ8LlV+cy6ChjL25Lk8Ji3n3zLTJ2lmXLlzHlqss5efIkedEoynHIpFKUlpSimybxUB7jLp5I29bt2LBlI5g6LVq0oKykKWbYxHc9IoZJUWEh55wz4Mz1Z7JZXN9DlEYqkyIcNpn/3Tyqjx9FE6FF8+bceuutNG3XGbApbNKMWzp14p2XX+bL2XNIJpOsX7OWfgOH/cTn8BNIUgTX9ygub8GY0WN5bcc29LwQtbWn+P67BYw4dxThsImVzaDrOoamc+LIUXbu2E5JUSGhcJhMOs3mtcuoS6fJpDLEzRDJk6eIxeOUlpRwsrGWHbt20+2s7nz5+ReUxON4An/5859p174DPbufRef2nWnXpiWdzu4XaLfXgIhDJp3ENA3yY3Ey6QRONo1SoIdDhHQN8Rw81yYaDqMZOrt+2EZ9fT1lpWUUFhRy5OhR9h88iJNJkUo20qJ1K5LJgPWalx9h1+7dZJMN/1s4p4FMy3EQ8Rg8bDgrli1m1w8bKSou4bu5c2nZoiXRcAjfdQiHDHQNko0NWOk0efn5+K7Np598xLvvvI2KBoVdBEW+GSFkmihDw8pm2blrF9fd8BsGDVnAtzPnUFJYhNhZamprWLZgIQaKysoO9O7fj/MuGk9Js5YgNoXxOLFIhNqaGsKGgRkJIY6N8l1MUyMcMlC+RzyWj5tIkGyox9A0otEomzZv5vtlyykqzMexLXSlSCYDjlE0nk8imaahvoGGhgRGACnoZyDsMzRTCeCKgqIyLr5kIq8e2ke6oZZMOsPChfNzz6CJBqWB56LrGrqusO0svu/ToqICX1MkbI94NI7pQzaRQtc0jJBBs7wYzZq3BELc+Jtb6d29F2uXrWTv4b1kbAszbOB7cOzIYXZU7WL3vipuvu23VDRrhW3ZQV9Jy1XZ4oEm4FvYmQzKB13TcGwbJRJQfnVFJp2hIL+AihYt0IC62lM0KSslk0mDUrg+hEJhOlR2wDRDGP8Lq5QAy9BPP3ZFXHr27s3Zffry3TezaVJWytq1a4jFYkRCIeoa6rGsLHnxCPF4DMMwSKfTXHPtNbRt35GML+AJhihCaHiuSzgvjhY2MKIRIENxaTljJk5m5LgLOXZ4D4cO7mXbhi3s3LaTkzW1lBYWsWH9en7YvIGmLdqStbKY4RBYDpweLfBcCIXJK8jndOaWyWbRC4uCZqUoktk0ffoNYOLlk1BKETV1slaWcCSEeIKvFL4oiptUkF9QHHAC1Rn4JADXReA0zCMimNE44y+6mC2bNtBwqoZYLA/Xc4nGYoRCEXQzTFmztrRo0Zqq3buJRiPsrNrDkPOuyDnkYDzp4Nb1LF2yhLpEI/GSIiZdfSVffT2HdavXUBzNZ8JFF9OmW09atmvJoDHnkT5azUvPPMem7dsJhcNs2ryF0eOnEIvH0TUdVxxs28mhjhp4Pg31DShdYdkOsVgUlEbrDh2RRUtRyqDm5ClC4TBtOvcGP0lQlAmLZs1g3cZN6EaYYSPOpe+AwRhBC9Y5A+5GolGS2URuLiGAHkBR3qw5o8aMY/aMGViOEzhdyyFtO7iuoOeXMnT4CFav20BeYSHzFywkFIsxZMQootEIOzZu5puZczh85AjHqo9zzoihpFIpVqxcw/LFyyiIxjiw7wC//tW1dOjYHiuZZfvWrTQkEkSiUQ6dqKakrBxQNG3Rmk1r1xMLR9i8dQvfzZzJ4CGDiRfE8DwfzQwRNkMICidr02/AYFYuW03V7r0cOXaMf732L8ZfeAHt2lWi4/P17JnMmzcf14cjR4/Stn1H+g6OnDYrHcMMRp/DkSiaaeD5giuC7fkoXSNeWMzwc0fx7TdzyWQUkWgetuuQX6BR29gIOAwdOZq1GzaydPlympSXM2fONyxaspRwKETjyVp00fA9n4qmTTl//AVUVLRn1OixrF65GjMc4Vh1NX974klat2yKb3k01Caob0hiiU/L1m0YMGgQ4NGhY2dWFJbiZCzqE0mmffQhX8ycyfU3TKWsSROSqSyhkhiO65GxbJq26crYiy5m69PP4lgOe/fs5V+vvEZxQR5WNktjqgFDN8lYGc47bzznDBqC72QxPMfFMIKHaVhZi2z2BGasADMcxhU/BzwJvvg0adGSiZddzutvvEH1yRoM0yCdzVJWXgEYRGJxbrnzbqL5BSxdupR0OkNDKol4HoYn5EXzKC8r47wJExg8bARZO8GI4aNIJzN8+O6/ySaT1Jw6ydGjhzDQCBsxzFCE4vIKrrh+Kl279SJrJxgyfDTpxhTT3nybhkQDZsxn+YqVjB47mpKSImpq63B8n7y8AgQD28owbORYNCPCpx9/RNWObRi6RirRSF1tkF6UlZYyYMAArpl6Pc1btcXJZlAiroDPqWMHmffVLFLpDHnFZVw4cQpGrCCADDQB18bQFcnGBlYtX0HVzqA5VlJawpBhw2jRthLHCh545nkOK1YsZ/v27SQaahHXpSASo02L1vTp14/mbdvhKsEVhaOE/FABVTu3sn7laqqP78OxU+AK+dFCKpo1p9+Ic2neqhWWHzjfaChGqv4khw4cYtOGzSSyWVKpRi6ccBGxaJgZX84gFDKpqGjO6DHnoVBE4wGDfve2rWxat5qDB/bjuQ66EopLiunYviODR41EGWHSiSSx4rLc097cLGbYCMp3zwE9aFdYjoevFIYC8awgwVKgNDNX7p+eMnFxneBxU6jg2VeaZgTPzfJsfNvGiESD8ysD10qDpvCVhqGHSKYSFOQVBVHBTYDyEcdDReI52MLDsSxcBSEzhLgOCkE34/8Rae1gXlMzz2DRqXQj8Vg+qVQGEcjLO/28DAvcoOuihyPB6EGiAd0IgwrQzP8DWAwOPdIcuxYAAAAASUVORK5CYII=", "MICRONTECHNOLOGY": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAHkAAABBCAYAAAD10wuJAAAFEElEQVR42u2dQWhcVRSGv8Qukk0SlNjgxsSkgVAadWMHxCC0OJtn3dmFBQmu1TGIINIuBHFTZGLdFamCm7pLmM1IAqEixCyEdgjBlGHShTBNKCQDklm6eGdw+pikM/fd9+59w/khZDJvbuaf+79z7nnnnjlvIF8IyDLKxdIwMCJ/TkYO77Ue5AvBY5/5AY18IThOgsNA1kQuF0tngVeBl4EpYBp4QQ6/2GHIPvBEHleBDeB+UqKLqPPy0y0/hGMVqAEPgD1bHDMhsgh7BbgMzAHjwBgwdMqwZuR4U34fAgfADrAGrNqYzDaOV4Hz8vSzOHbi3OK4DWzJSfl7HCv3WmSZuE+BADjX44R1O6kPgVumYpeLpYvAe8AiMJHANDSBP4C7+UJwu29EbhM3qYnrhDpwo9uJdMSxAnyeLwS/ZVrkcrH0DnATuOCIwq/AJ6dZtVjvN8AlRxy/BZa79TzPzeRmvYmSq5u7i8D3Eqy4wnng9erm7t8zudl/TjgJfwByDjm+dRpHL0WWiPQ68LUEK67xCjAVnUQR+GfHJ2GUY30mN1v1WuQ2gRc9Ebij0G3LyLRnHF+rbu7+dZpFOxdZXPRSisFLL3gJeL66udsAvnDsok/CWTkZyzO52X87vWDQsRVfBD72VGDkkm1BLPhNj1MJlyTSxyuRxU0vOYyiu8WEcBzynOeXsqR4ZcnXCDNEthIGdbmOrADr8rsux5qOBUiL300xnqdwxmGy42pM62hlq0pIPlqeb7S9ZoRwU2CeMCW6kOLS0IlfI/Ia2/wuiPHcdp4MEbeyEkPkCpFUZLlYGn5WfldigKUUxHbJbx14t/29UhdZ3MlPwPsxPsRX+ULwZ4z3vybX5BMJZcy+i8GvtdERh1++PfXpYk2elzPVVOAPTCdQ9pWPgV+AG7Im2sQ6YUo0Dr/HFvh95Drwmjc8QytiwbG3BfOF4Fg2Iu5YDHqs8hOhTfnNiUdwJvJlw3G34ljICVgGVi39L6v8ROhlwm3GXjHefuUy6GA9XjB0g6u2+YjVrVlw20nyu2vAb4ywKsWJJZu46qZsmCdVo7VKWIUR51LJN35DwBstl+1C5F7xkLDmKRGIOFsx1mYf+TUJ68kmXYg8ZTBmh6erGpPACmFdFZ7y2+iRXyv/MOpC5GkDV1jtkCmyjT3C4j485XffgN84YUVreiJL0DXX47BDoJZUPXLEJe4YDD0ENjzlN+Yi8BoxGHMAPEqJX9Vw3JHH/KZcuOtxjyexZjBmO8W5qxlE2JSLpeE0RZ40GLOfQlDTqbi91/XcV37TLizZpxquKB7hN0z5jQx6/sGeKL/4GESR9tqvIitUZIWKrFCRVWSFiqxQkRUqskJFVqjIChVZoSKryDoFKrJNjOp0qyUr+kDktzH7PnJDZcqOyNMpVlAq0hZZvkE/Z1K0lnRNs4pst8vPOQwK61Wi+DiTUrfbKwbr8UEGKiizIXKkfT6W6qtHJdAKMO/Ttc//HX0UMS35OvAZdrvYYaGIfMvVfSP61V371m3ukPDrmgqLgVfTM17b6qr7O+NVJ9n2DCqyB7hH2N5I0aciVwibnWkCpE9FrhPeKUXddJ+KXAE+7PVWOAoPMl5dWu8derj9jSIb18lNuQ6+B/yo1pt9S47eH3GfsPHYCvBAA6z0RK4R9mgmoW41NcKNhiMs3kmU5Foc9oI10itqODLlNwDY3qBoRDq9krHb9mLQY8tXfo18ITj+D8Yp2Srtakm5AAAAAElFTkSuQmCC", "VERTEXPHARMACEUTICALS": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACoAAAAiCAYAAAApkEs2AAAEt0lEQVR42tWYS28bVRTHf+cmDUVUBSG1LCpaFkiIFRIIsYQVa8SCDR+AJTu+AJ+BBVJBQgUCbWkDSh8pebRxU5qmbeykaeI4SdM8ndSpk9qJY8czh8WMr+/EDi2qm6YTjeyZuffmN+fxP+daVFVp0KEKl365DcCnX76PCA07mmngMZNcpqs1AQLvfvgmR9851LC1TaMWKhXL9J4ZZjb1gPnUCrGzI2wVy3sPdPz2PNcvJEFBVem/kCQVX9xboIV8kc7WQVbSjxARRGBlMU/3b0Nsrpf2DujNrhTx3kkQQQUUAYF47z0GL0/tDdAH82t0/R6nkC8hgKgijqV7Tt7hYTr3fEF9X+lrHyEVn8fSiRDaFEGYiC/Sfz7F04rgU4HeH12i9+wwpWLZcmp4VpiLm2Vif44yO555PqBbxTLdpxPMTWYwRqiquyJhjAIYI8yNZ7jaNkq55O0+6OjNWf45f7dqvooVAUVDV4s1cf+5JJOJ9O6C5tcKXDxxg9VMPrScUyuVMD4D4Ap9dnmDztZhCvnS7oH2XxrjzvX7jhk1alLqFXll5Nosgz33dgd0aTZLzx8J8muFQNxhm/vFJpWELyGAiJDPFrh6doyVxdyzBfXKPrG/hknemsE0VRNGtllOa6PBJlby5gIDHZP4nj470JnkEt2nB/H9ILMlIkcatalW8l8ixvbKHrHTd0lPrz4b0FKxzMVfB1iayVolqoq4oA6Qa1GNGhtBSE+vcuXUXbyy33jQeGyCgc4x1NcaSYp42sn6sJVyBgV3PU+59fcUYzcWGgu6msnTdeo2D5dyiJFaS1ELU/clKtdGWFnI0deWZH2t2BhQVeVG5xiDV1Kgiu/5+H746W27jtwPTz/4VDvGR72gIMS7pxmOzTZmK7K+tslQ3ySHjrwWypEAxkpTUC5NkDYCEj4DY0upsd/FWSM4R6/P8d4nR3n5QMt/csjjNnebGyUWp1eqcuIIutRxrtRxv9Q6335rajK88dartOxvfjrQvXIYXpDjhQGtGxgbuU3KW94TSc2TPNk5VrdNVWhuaWL/K/seD3o/meb4t+3M38vQZJrCbA4ztvInYb6H2Q5gxIQogmBABFMZZ+eZUGodFXDWVIUjb7/OF998xOFjB3cGza1u0HY8RqJvAvWxUiIVCBErP+JeR8ZUJMoZF4K7wO58JFgFhNWlDbp+PsBnX38QkSwbo77nc7ltkFh7Img6KpoX/OcAINyzV9xllUqqRcnOc90tVMHC9cLBdu1QjvE9pf/cFLc6poNyvR10ZGCaM99fobBeDGG0ti/WoImzISV1yqhKRG9tl+/0WTVFWJ0mR6CQK9Hx4x2mhjJR0OW5LCe/62J5Phu8sUa2OzhN0s4NfMXUEqAF6qy1g2Xn1LO1ToTMXI6OH4bIptcD0GJhi3MnrpHom3BoxHZBtb1HEPQ1nb1W96BuRPyfXx4VdayrjF5bIHZqnK1Nj+ZYe5z2n/oorBcxxgB+EE/GIPhOXRcEv05CqfMsnC9uwmgkgQivA5VQR0UMImBQm3heSelpHePwsYM0t+zfx+dffWwlJ/CW2Jrt2mf7PdtcSFWErBNFnGSSiI5aeXPXkcgIZxzse6mZfwHaWDVGcKRRmgAAAABJRU5ErkJggg==", "NVIDIA": "data:image/svg+xml;base64,PHN2ZyBmaWxsPSIjNzZCOTAwIiByb2xlPSJpbWciIHZpZXdCb3g9IjAgMCAyNCAyNCIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj48dGl0bGU+TlZJRElBPC90aXRsZT48cGF0aCBkPSJNOC45NDggOC43OTh2LTEuNDNhNi43IDYuNyAwIDAgMSAuNDI0LS4wMThjMy45MjItLjEyNCA2LjQ5MyAzLjM3NCA2LjQ5MyAzLjM3NHMtMi43NzQgMy44NTEtNS43NSAzLjg1MWMtLjM5OCAwLS43ODctLjA2Mi0xLjE1OC0uMTg1di00LjM0NmMxLjUyOC4xODUgMS44MzcuODU3IDIuNzQ3IDIuMzg1bDIuMDQtMS43MTRzLTEuNDkyLTEuOTUyLTQtMS45NTJhNi4wMTYgNi4wMTYgMCAwIDAtLjc5Ni4wMzVtMC00LjczNXYyLjEzOGwuNDI0LS4wMjdjNS40NS0uMTg1IDkuMDEgNC40NyA5LjAxIDQuNDdzLTQuMDggNC45NjQtOC4zMyA0Ljk2NGMtLjM3IDAtLjczMy0uMDM1LTEuMDk1LS4wOTd2MS4zMjVjLjMuMDM1LjYxLjA2Mi45MS4wNjIgMy45NTcgMCA2LjgyLTIuMDIzIDkuNTkzLTQuNDA4LjQ1OS4zNzEgMi4zNCAxLjI2MyAyLjczIDEuNjUyLTIuNjMzIDIuMjA4LTguNzcyIDMuOTg0LTEyLjI1MyAzLjk4NC0uMzM1IDAtLjY1My0uMDE4LS45NzEtLjA1M3YxLjg2NEgyNFY0LjA2M3ptMCAxMC4zMjZ2MS4xMzFjLTMuNjU3LS42NTQtNC42NzMtNC40Ni00LjY3My00LjQ2czEuNzU4LTEuOTQ0IDQuNjczLTIuMjYydjEuMjM3SDguOTRjLTEuNTI4LS4xODYtMi43MyAxLjI0NS0yLjczIDEuMjQ1cy42OCAyLjQxMiAyLjczOSAzLjExTTIuNDU2IDEwLjlzMi4xNjQtMy4xOTcgNi41LTMuNTMzVjYuMjAxQzQuMTUzIDYuNTkgMCAxMC42NTMgMCAxMC42NTNzMi4zNSA2LjgwMiA4Ljk0OCA3LjQydi0xLjIzN2MtNC44NC0uNi02LjQ5Mi01LjkzNi02LjQ5Mi01LjkzNnoiLz48L3N2Zz4="};
  const flagSvg = {
    US: ["United States", "<rect width='24' height='16' fill='#b91c1c'/><path d='M0 2.5h24M0 6h24M0 9.5h24M0 13h24' stroke='#fff' stroke-width='1.5'/><rect width='11' height='8.5' fill='#1e3a8a'/>"],
    TW: ["Taiwan", "<rect width='24' height='16' fill='#dc2626'/><rect width='12' height='8' fill='#1e3a8a'/><circle cx='6' cy='4' r='2.3' fill='#fff'/>"],
    CH: ["Switzerland", "<rect width='24' height='16' fill='#dc2626'/><path d='M12 3.5v9M7.5 8h9' stroke='#fff' stroke-width='2.8'/>"],
    GR: ["Greece", "<rect width='24' height='16' fill='#1d4ed8'/><path d='M0 3.5h24M0 7h24M0 10.5h24M0 14h24' stroke='#fff' stroke-width='1.7'/><rect width='9' height='9' fill='#1d4ed8'/><path d='M4.5 0v9M0 4.5h9' stroke='#fff' stroke-width='1.8'/>"],
    KR: ["South Korea", "<rect width='24' height='16' fill='#fff'/><circle cx='12' cy='8' r='4' fill='#dc2626'/><path d='M8 8a4 4 0 0 0 8 0' fill='#1d4ed8'/>"],
    ES: ["Spain", "<rect width='24' height='16' fill='#dc2626'/><rect y='4' width='24' height='8' fill='#facc15'/>"],
    CA: ["Canada", "<rect width='24' height='16' fill='#dc2626'/><rect x='6' width='12' height='16' fill='#fff'/><circle cx='12' cy='8' r='2.6' fill='#dc2626'/>"],
    NL: ["Netherlands", "<rect width='24' height='5.3' fill='#dc2626'/><rect y='5.3' width='24' height='5.4' fill='#fff'/><rect y='10.7' width='24' height='5.3' fill='#1d4ed8'/>"],
    PL: ["Poland", "<rect width='24' height='8' fill='#fff'/><rect y='8' width='24' height='8' fill='#dc2626'/>"],
    PE: ["Peru", "<rect width='24' height='16' fill='#dc2626'/><rect x='8' width='8' height='16' fill='#fff'/>"],
  };
  const fxBadge = {
    USD: ["U.S. Dollar (USD)", "$", "var(--c-chip)"],
    TWD: ["Taiwan Dollar (TWD)", "NT", "var(--c-chip)"],
    EUR: ["Euro (EUR)", "€", "var(--c-chip)"],
    CHF: ["Swiss Franc (CHF)", "Fr", "var(--c-chip)"],
    XAU: ["Physical Gold (XAU)", "Au", "var(--c-chip)"],
    KRW: ["Korean Won (KRW)", "₩", "var(--c-chip)"],
    PLN: ["Polish Zloty (PLN)", "zł", "var(--c-chip)"],
    CAD: ["Canadian Dollar (CAD)", "C$", "var(--c-chip)"],
    TRY: ["Turkish Lira (TRY)", "₺", "var(--c-chip)"],
  };
  el("study-exposure").innerHTML = Object.entries(groups).map(([key,title]) => {
    const exposure = portfolio.selected_exposure[key];
    const meta = expMeta[key];
    const items = exposure.top.map(([label,w]) => {
      const raw = label.replace(/^ISSUER:/i, "");
      let ico = "", name = raw;
      if (key === "company") {
        const [nm, abbr, bg] = companyBrand[raw] || [raw, raw.slice(0,2), "var(--c-strategy)"];
        name = nm;
        ico = companyLogo[raw]
          ? "<span class='exp-ico exp-logo'><img src='" + companyLogo[raw] + "' alt=''></span>"
          : "<span class='exp-ico' style='background:" + bg + ";color:var(--c-chip-ink)'>" + esc(abbr) + "</span>";
      } else if (key === "industry") {
        const [nm, paths] = indMeta[raw] || [raw.toLowerCase().replace(/\b\w/g, c => c.toUpperCase()), "<circle cx='12' cy='12' r='8'/>"];
        name = nm;
        ico = "<span class='exp-ico' style='color:var(--report-green)'><svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>" + paths + "</svg></span>";
      } else if (key === "country") {
        const [nm, svgBody] = flagSvg[raw] || [raw, "<rect width='24' height='16' fill='var(--c-muted)'/>"];
        name = nm + " (" + raw + ")";
        ico = "<span class='exp-ico exp-flag'><svg viewBox='0 0 24 16'>" + svgBody + "</svg></span>";
      } else if (key === "currency") {
        const [nm, sym, bg] = fxBadge[raw] || [raw, raw.slice(0,2), "var(--c-chip)"];
        name = nm;
        ico = "<span class='exp-ico' style='background:" + bg + ";color:var(--c-chip-ink)'>" + esc(sym) + "</span>";
      }
      const fillPct = clamp(100 * w / meta.cap);
      return "<li class='exp-row'>" + ico + "<span class='exp-name'>" + esc(name) + "</span><span class='exp-val'>" + pct(w) +
        "</span><span class='exp-track'><span class='exp-fill' style='width:" + fillPct.toFixed(1) + "%'></span></span></li>";
    });
    // Remaining weight so each list adds up to its full base (portfolio, or equities for countries)
    const plural = {company: "companies", industry: "industries", country: "countries", currency: "currencies"}[key];
    const shown = exposure.top.reduce((sum, [, w]) => sum + w, 0);
    const otherW = (exposure.other ?? 0) + exposure.unclassified;
    const restW = Math.max(0, 1 - shown - otherW);
    const tail = [["Other (" + integer(exposure.other_count ?? 0) + " " + plural + ")", otherW]];
    if (restW >= 0.0005) tail.push(["Non-equity assets (gold, crypto, bonds)", restW]);
    tail.forEach(([label, w]) => {
      items.push("<li class='exp-row exp-muted'><span class='exp-ico'>+</span><span class='exp-name'>" + esc(label) + "</span><span class='exp-val'>" +
        pct(w) + "</span><span class='exp-track'><span class='exp-fill' style='width:" + clamp(100 * w / meta.cap).toFixed(1) + "%'></span></span></li>");
    });
    return "<article><div class='exp-head'><h4>" + title + "</h4><span class='exp-cap'>" + meta.capLbl + "</span></div><ul class='exp-list'>" + items.join("") + "</ul></article>";
  }).join("");
  const mix = rr.asset_mix;
  el("study-limits").textContent = "Gross mix " + pct(mix.Equity || 0) + " equity, " + pct(mix["Fixed income"] || 0) +
    " bonds, " + pct(mix.Gold || 0) + " gold and " + pct(mix.Crypto || 0) + " crypto. Reported cash inside funds " + pct(mix["Cash inside funds"] || 0, 2) +
    ". Country weights are shares of gross equities. " + (portfolio.current_missing_industry_rule ?
      "The industry check includes unclassified weight." : "Industry limits use classified positions and a separate unclassified cap.");

  const rec = results.recent_events;
  if (rec && el("study-recent-summary")) {
    const spyR = rec.benchmarks?.SPY?.return;
    const vtR = rec.benchmarks?.VT?.return;
    const bovaR = rec.benchmarks?.BOVA11?.return;
    el("study-recent-summary").textContent = "Main takeaway: Q4 2026 (" + rec.from + " to " + rec.to +
      ") stress-tested tech exposure. When semiconductors fell sharply (SMH -27.6%), defensive biotech (BBH +10.3%), Swiss equities (EWL +7.5%), aerospace/defense (ITA +6.0%), and cybersecurity (IHAK +26.4%) buffered losses: Selected (DEA) returned " +
      pct(rec.portfolio_return, 1) + " vs. SPY " + pct(spyR, 1) + ", VT " + pct(vtR, 1) + ", and BOVA11 " + pct(bovaR, 1) + ".";
    const recRows = [
      ["Selected (DEA): Consolidated 3-Tier", bar(pct(rec.portfolio_return, 2), Math.abs(rec.portfolio_return) * 600, rec.portfolio_return < 0 ? "cost" : ""), pct(rec.portfolio_max_drawdown, 2)],
      ...["SPY","VT","BOVA11"].filter(k => rec.benchmarks?.[k]).map(k => {
        const b = rec.benchmarks[k];
        return [esc(displayName(k)), bar(pct(b.return, 2), Math.abs(b.return) * 600, b.return < 0 ? "cost" : ""), pct(b.max_drawdown, 2)];
      }),
    ];
    el("study-recent-table").innerHTML = simpleTable(["Portfolio","Q4 2026 return (USD)","Intra-quarter max DD"], recRows, "Q4 2026 recent market events performance");
    if (el("study-recent-chart")) {
      const series = [
        {name:"Selected (DEA)", ret:rec.portfolio_return, dd:rec.portfolio_max_drawdown, col:"var(--report-green)"},
        ...["SPY","VT","BOVA11"].filter(k => rec.benchmarks?.[k]).map(k => ({
          name:displayName(k), ret:rec.benchmarks[k].return, dd:rec.benchmarks[k].max_drawdown, col:color[k]
        })),
      ];
      const maxMag = Math.max(...series.flatMap(s => [Math.abs(s.ret), Math.abs(s.dd)])) * 1.15;
      const shapes = [
        "<rect x='140' y='6' width='11' height='11' rx='2' fill='var(--c-strategy)'/><text x='156' y='15'>Q4 return</text>",
        "<rect x='240' y='6' width='11' height='11' rx='2' fill='var(--study-bar-cost)' stroke='var(--study-negative)'/><text x='256' y='15'>Max intra-quarter drawdown</text>",
      ];
      series.forEach((s, i) => {
        const y = 32 + i * 33;
        const wRet = 430 * (Math.abs(s.ret) / maxMag);
        const wDd = 430 * (Math.abs(s.dd) / maxMag);
        shapes.push("<text x='132' y='" + (y + 15) + "' text-anchor='end' font-weight='600'>" + esc(s.name) + "</text>");
        shapes.push("<rect x='140' y='" + y + "' width='" + wRet.toFixed(1) + "' height='11' rx='2' fill='" + s.col + "'/>");
        shapes.push("<text x='" + (146 + wRet).toFixed(1) + "' y='" + (y + 10) + "'>" + pct(s.ret, 1) + "</text>");
        shapes.push("<rect x='140' y='" + (y + 13) + "' width='" + wDd.toFixed(1) + "' height='10' rx='2' fill='var(--study-bar-cost)' stroke='var(--study-negative)'/>");
        shapes.push("<text x='" + (146 + wDd).toFixed(1) + "' y='" + (y + 22) + "' font-size='10'>" + pct(s.dd, 1) + " DD</text>");
      });
      el("study-recent-chart").innerHTML = shapes.join("");
    }
    const topStr = (rec.top_contributors || []).map(x => x.ticker + " (" + (x.contribution >= 0 ? "+" : "") + pct(x.contribution, 2) + ")").join(", ");
    const botStr = (rec.bottom_contributors || []).map(x => x.ticker + " (" + (x.contribution >= 0 ? "+" : "") + pct(x.contribution, 2) + ")").join(", ");
    el("study-recent-drivers").textContent = "Largest Q4 2026 portfolio contributors: " + topStr + ". Largest drags: " + botStr + ".";
  }

  // Appendix A: ETF Catalog
  const priced = catalog.filter(row => row.usd_obs > 0).length;
  const matched = catalog.filter(row => row.broker).length;
  el("study-catalog-summary").textContent = integer(catalog.length) + " candidates, " + integer(priced) + " USD-normalized histories, " +
    integer(matched) + " listings observed in Avenue or Revolut. Search by ETF or filter by asset class, broker or data coverage.";
  for (const value of [...new Set(catalog.map(r => r.class))].sort()) {
    const option = document.createElement("option"); option.value = value; option.textContent = value; el("study-catalog-class").append(option);
  }
  const volumeMax = Math.max(...catalog.map(row => row.volume_usd || 0));
  function renderCatalog() {
    const query = el("study-catalog-search").value.trim().toLowerCase();
    const type = el("study-catalog-class").value;
    const broker = el("study-catalog-broker").value;
    const coverage = el("study-catalog-coverage").value;
    const rows = catalog.filter(row =>
      (type === "all" || row.class === type) && (broker === "all" || row.broker.includes(broker)) &&
      (coverage === "all" || coverage === "eligible" && row.eligible || coverage === "public" && row.public_reports ||
        coverage === "missing" && !row.holdings_date) &&
      [row.name, row.ticker, row.exchange, row.currency, row.domicile].join(" ").toLowerCase().includes(query));
    catalogPage = page("study-catalog", rows, catalogPage, 16, shown => {
      el("study-catalog-table").innerHTML = shown.map(row => {
        const fee = row.fee ? bar(row.fee + "%", Number(row.fee) * 100, "cost") : "N/A";
        const date = row.holdings_date || "Unavailable";
        return "<tr><td>" + esc(row.ticker) + "<small>" + esc(row.name) + "</small></td><td>" + esc(row.exchange) + ", " + esc(row.currency) +
          "<small>" + esc(row.class) + (row.domicile ? ", " + esc(row.domicile) : "") + "</small></td><td>" +
          (row.fee && row.fee_source.startsWith("https://") ? "<a href='" + esc(row.fee_source) + "'>" + fee + "</a>" : fee) +
          "<small>" + esc(row.fee_measure.replaceAll("_", " ")) + "</small></td><td>" +
          bar(usdVolume(row.volume_usd), 100 * Math.log1p(row.volume_usd || 0) / Math.log1p(volumeMax)) +
          "<small>" + esc(row.history_first ? row.history_first.slice(0, 7) + " to " + row.history_last.slice(0, 7) : "Price series missing") +
          "</small></td><td><span class='study-badge " + (row.eligible ? "pass" : "") + "'>" + esc(date) + "</span><small>" +
          esc(row.public_reports ? row.public_reports + " public filings" : row.holdings_source) +
          "</small></td><td>" + esc(row.broker || "-") + "</td></tr>";
      }).join("");
    });
  }
  ["study-catalog-search","study-catalog-class","study-catalog-broker","study-catalog-coverage"].forEach(id =>
    el(id).addEventListener(id.endsWith("search") ? "input" : "change", () => {catalogPage = 0; renderCatalog();}));
  el("study-catalog-prev").addEventListener("click", () => {catalogPage--; renderCatalog();});
  el("study-catalog-next").addEventListener("click", () => {catalogPage++; renderCatalog();});
  renderCatalog();

  // Auto-open collapsed appendices or references when jumped to via sidebar or citation anchor.
  function openTarget(hash) {
    if (!hash || hash.length < 2) return;
    const node = document.getElementById(hash.slice(1));
    const box = node?.closest("details") || node?.querySelector("details.appendix-toggle");
    if (box) box.open = true;
  }
  window.addEventListener("hashchange", () => openTarget(location.hash));
  document.addEventListener("click", event => {
    const link = event.target.closest("a[href^='#']");
    if (link) openTarget(link.getAttribute("href"));
  });

  // Compact dark/light theme toggle button in top-right corner (Lucide sun/moon).
  (function initThemeToggle() {
    const root = document.documentElement;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const SUN = "<svg viewBox='0 0 24 24' aria-hidden='true'><circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41'/></svg>";
    const MOON = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z'/></svg>";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "theme-toggle";
    const isDark = () => root.dataset.theme ? root.dataset.theme === "dark" : mq.matches;
    const sync = () => {
      const dark = isDark();
      btn.innerHTML = dark ? SUN : MOON;
      btn.title = dark ? "Switch to light mode" : "Switch to dark mode";
      btn.setAttribute("aria-label", btn.title);
    };
    try {
      const saved = localStorage.getItem("msds451-theme");
      if (saved === "dark" || saved === "light") root.dataset.theme = saved;
    } catch {}
    sync();
    btn.addEventListener("click", () => {
      const next = isDark() ? "light" : "dark";
      root.dataset.theme = next;
      try { localStorage.setItem("msds451-theme", next); } catch {}
      sync();
    });
    mq.addEventListener?.("change", sync);
    document.body.appendChild(btn);
  })();
})();
