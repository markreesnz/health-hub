/* Pure calculations used by both Plan and Spending. Dates are calendar days. */
(function(root) {
  function forecast(state, categories, target, startISO, endISO) {
    const excluded = new Set(categories.filter(c => c.excluded || c.oneOff).map(c => c.name));
    const today = new Date(endISO + "T00:00:00Z");
    const baselineStart = new Date(startISO + "T00:00:00Z");
    const daysElapsed = Math.max(1, Math.floor((today - baselineStart) / 86400000) + 1);
    const ANNUAL_DAYS = 365;
    // "Remaining" in the 12-month projection window from baseline; floors at 0
    const daysRemaining = Math.max(0, ANNUAL_DAYS - daysElapsed);
    const fortnightsRemaining = daysRemaining / 14;
    const monthsElapsed = daysElapsed / 30.44;
    const monthsRemaining = daysRemaining / 30.44;

    // Per-category spend since baseline (RAW cash). For the rolling 12-month view we don't
    // care about pre-baseline cash anymore — we're projecting the future, not retro-fitting.
    const catYtd = {};
    (state.transactions||[]).forEach(t => {
      if (excluded.has(t.category) || t.excluded) return;
      if (t.amount >= 0) return;
      if (t.date < startISO || t.date > endISO) return;
      catYtd[t.category] = (catYtd[t.category] || 0) + (-t.amount);
    });

    // A budgeted category is forecast at its budget for a year: the headline answers "what does a
    // year cost from here", which the draw-rate maths needs. Actual pace is shown separately on the
    // Spending tab. (Before Nov 2026 this was max(spent since baseline, full-year budget), which
    // mixed part-year actuals with full-year budgets and kept old overspending in the forward view.)
    //   year: 1×   quarter: 4×   month: 12×   fortnight: 26×
    const PERIODS_PER_YEAR = { fortnight: 26, month: 12, quarter: 4, year: 1 };
    const overrides = state.categoryAnnualForecast || {};
    function getOverrideShape(cat) {
      const o = overrides[cat];
      if (o == null) return null;
      if (typeof o === 'number') return { amount: o, period: 'year' };
      return { amount: +o.amount || 0, period: o.period || 'year' };
    }
    function forecastFromOverride(o, ytdAmt) {
      if (o == null) return null;
      const shape = (typeof o === 'number') ? { amount: o, period: 'year' } : { amount: +o.amount, period: o.period || 'year' };
      const amt = +shape.amount;
      if (isNaN(amt) || amt < 0) return null;
      const annualEquivalent = amt * (PERIODS_PER_YEAR[shape.period] || 1);
      return annualEquivalent;
    }
    // Single canonical target — the same $142K figure the Plan/retirement math uses. Account
    // funding sums to ~the same amount; education is a separate pre-funded pot.
    const spendingCategories = categories.filter(c => !c.excluded && !c.oneOff).map(c => c.name);
    const catRows = spendingCategories.map(cat => {
      const ytdAmt = catYtd[cat] || 0;
      const overrideForecast = forecastFromOverride(overrides[cat], ytdAmt);
      const isManual = overrideForecast != null;
      // Auto-inferred forecast: annualize the since-baseline daily rate
      const forecastCat = isManual ? overrideForecast : (ytdAmt * ANNUAL_DAYS / daysElapsed);
      const remaining = Math.max(0, forecastCat - ytdAmt);
      const shape = getOverrideShape(cat);
      return { cat, ytdAmt, forecastCat, remaining, isManual, shape };
    }).sort((a, b) => b.forecastCat - a.forecastCat);

    // Headline totals — sum of per-category forecasts
    const totalYtd = catRows.reduce((s, r) => s + r.ytdAmt, 0);
    const totalForecast = catRows.reduce((s, r) => s + r.forecastCat, 0);
    const totalRemaining = catRows.reduce((s, r) => s + r.remaining, 0);
    const gap = totalForecast - target;
    const avgPerMonth = monthsElapsed > 0 ? totalYtd / monthsElapsed : 0;
    const remainingBudget = target - totalYtd;
    const monthlyBudget = monthsRemaining > 0 ? remainingBudget / monthsRemaining : 0;

    return {startISO, daysElapsed, ANNUAL_DAYS, daysRemaining, fortnightsRemaining, monthsElapsed, monthsRemaining, catRows, totalYtd, totalForecast, totalRemaining, gap, avgPerMonth, remainingBudget, monthlyBudget, target};
  }
  function alignedStart(anchorISO, dateISO) {
    const anchor = Date.parse(anchorISO + 'T00:00:00Z');
    const target = Date.parse(dateISO + 'T00:00:00Z');
    const start = anchor + Math.floor((target - anchor) / (14 * 86400000)) * 14 * 86400000;
    return new Date(start).toISOString().slice(0, 10);
  }
  function dayIndex(startISO, dateISO) {
    return Math.floor((Date.parse(dateISO + 'T00:00:00Z') - Date.parse(startISO + 'T00:00:00Z')) / 86400000) + 1;
  }
  // Retirement projection in today's dollars (all returns are real, after inflation).
  // One liquid pool (cash + growth, rebalanced yearly to cashShare) pays spending less NZ Super;
  // KiwiSaver grows locked until ksAge, then joins the pool. Lump sums arrive at given ages.
  // A run fails if the pool goes below zero before endAge. Simulated years draw one normal market
  // shock shared by the growth assets and KiwiSaver, from a seeded generator so results are stable.
  function rng(seed) {
    let a = seed >>> 0;
    return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }
  function normal(rand) {
    const u = Math.max(rand(), 1e-12), v = rand();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  }
  function projectOnce(p, rand) {
    let liquid = p.liquid, ks = p.ks, lastsTo = null;
    const path = [];
    for (let age = p.startAge; age <= p.endAge; age++) {
      (p.lumps || []).forEach(l => { if (l.age === age) liquid += l.amount; });
      if (age === p.ksAge) { liquid += ks; ks = 0; }
      const z = rand ? normal(rand) : 0;
      const shock = (p.shocks || []).reduce((s, x) => s + (x.age === age ? x.growth : 0), 0);
      const rg = p.rGrowth + p.sdGrowth * z + shock;
      const rk = p.rKs + p.sdKs * z + shock;
      const income = age >= p.superAge ? p.superAmount : 0;
      const spend = p.spend + (p.spendSteps || []).reduce((s, x) => s + (age >= x.age ? x.amount : 0), 0);
      liquid = liquid * (1 + p.cashShare * p.rCash + (1 - p.cashShare) * rg) - (spend - income);
      if (age < p.ksAge) ks *= 1 + rk;
      path.push({ age, liquid: Math.max(0, liquid), ks, total: Math.max(0, liquid) + ks, spend, income });
      if (liquid < 0 && lastsTo === null) lastsTo = age;
      if (liquid < 0) liquid = 0;
    }
    return { path, lastsTo };
  }
  function percentile(sorted, q) { return sorted[Math.min(sorted.length - 1, Math.max(0, Math.round(q * (sorted.length - 1))))]; }
  function retirementProjection(p, runs, seed) {
    runs = runs || 1000;
    const plan = projectOnce(p, null);
    const rand = rng(seed || 20261202);
    const totals = plan.path.map(() => []);
    let ok = 0;
    for (let r = 0; r < runs; r++) {
      const run = projectOnce(p, rand);
      if (run.lastsTo === null) ok++;
      run.path.forEach((pt, i) => totals[i].push(pt.total));
    }
    const band = totals.map(col => { col.sort((a, b) => a - b); return { p10: percentile(col, 0.1), p50: percentile(col, 0.5), p90: percentile(col, 0.9) }; });
    return { plan: plan.path, lastsTo: plan.lastsTo, success: ok / runs, band };
  }
  // Highest yearly spending that lasts to endAge: on average returns (runs = 0), or in at least
  // `target` of simulated markets.
  function affordableSpend(p, target, runs) {
    let lo = 0, hi = 1000000;
    const lasts = spend => runs ? retirementProjection(Object.assign({}, p, { spend }), runs).success >= target
                                : projectOnce(Object.assign({}, p, { spend }), null).lastsTo === null;
    for (let k = 0; k < 24; k++) { const mid = (lo + hi) / 2; if (lasts(mid)) lo = mid; else hi = mid; }
    return Math.floor(lo / 100) * 100;
  }
  const api = {forecast, alignedStart, dayIndex, retirementProjection, affordableSpend};
  if (typeof module !== 'undefined') module.exports = api;
  root.FinanceCalculations = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
