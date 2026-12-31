/* What a ranking leads to.
 *
 * A ranked list answers "who is on top". This works out what a reader
 * would ask next, and answers each with companies and filed figures:
 *
 *   past      ranked a year ago on what was filed by then: what did
 *             prices do since, and who has climbed or fallen
 *   robust    which top names stay on top when the weights are moved
 *   equal     what your weights changed, against equal weights
 *   price     the growth the price needs from the top names, against
 *             the growth they have delivered
 *   against   top names somebody is betting against: short sellers,
 *             insiders, the share price, or the accounts
 *   flaw      names held back by one criterion
 *   pairs     same sector, same score, very different price
 *   overlap   whether the criteria are several signals or one, and which
 *             familiar style the score is closest to
 *   periods   the same test on each quarter the price history allows
 *   notes     what Asset Researcher has written about ranked companies
 *   left      who is not ranked, and why
 *
 * Nothing here draws anything, and nothing here is an opinion: every
 * figure is arithmetic on the panel, which is what lets
 * tests/test_screener_analysis.py redo each one in Python.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./score.js"));
  else root.Analysis = factory(root.Scoring);
})(typeof self !== "undefined" ? self : this, function (Scoring) {
  "use strict";
  var MIN_PAIR = 20, RUNS = 300, SEED = 20261223;
  /* Resamples behind every "give or take". */
  var DRAWS = 400;
  /* A pair's dearer side must earn at least this on its price. Under it
     the ratio of two yields is the ratio of something to almost nothing:
     Micron against Datadog read 130.6x. */
  var YIELD_FLOOR = 0.01;
  /* Criteria that ARE a price. A screen ranking on one cannot also be
     asked which of two names it scores alike is the cheaper. */
  var PRICED = { ebit_yield: 1, ev_ebit: 1, ev_ebitda: 1, earnings_yield: 1, pe: 1, pe_normalised: 1, fcf_yield: 1, ev_fcf: 1,
    ev_sales: 1, price_to_sales: 1, price_to_book: 1, implied_growth: 1, expectations_gap: 1 };
  /* Familiar styles a score can turn out to be, each one library criterion. */
  var STYLES = [
    { id: "ebit_yield", name: "Value", flip: false }, { id: "momentum_12_1", name: "Momentum", flip: false },
    { id: "roic", name: "Profitability", flip: false }, { id: "market_cap", name: "Size", flip: false },
    { id: "volatility", name: "Low volatility", flip: true }
  ];
  /* A reweighting moves each weight by up to this factor, either way. */
  var SWING = 2;
  /* Beneish's own line: above it, the accounts resemble a manipulator's. */
  var BENEISH = -1.78;

  function mean(xs) { var t = 0; for (var i = 0; i < xs.length; i++) t += xs[i]; return xs.length ? t / xs.length : null; }
  /* Linear interpolation between the two nearest values. */
  function quantile(sorted, p) {
    if (!sorted.length) return null;
    var at = (sorted.length - 1) * p, lo = Math.floor(at), hi = Math.ceil(at);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (at - lo);
  }
  function median(xs) { return quantile(xs.slice().sort(function (a, b) { return a - b; }), 0.5); }
  /* Ranks from 1, ties sharing the average of the places they take. */
  function ranks(xs) {
    var order = xs.map(function (x, i) { return [x, i]; }).sort(function (a, b) { return a[0] - b[0]; });
    var out = new Array(xs.length), i = 0;
    while (i < order.length) {
      var j = i; while (j + 1 < order.length && order[j + 1][0] === order[i][0]) j++;
      var r = (i + j) / 2 + 1; for (var k = i; k <= j; k++) out[order[k][1]] = r;
      i = j + 1;
    }
    return out;
  }
  function covariance(xs, ys) {
    var mx = mean(xs), my = mean(ys), t = 0;
    for (var i = 0; i < xs.length; i++) t += (xs[i] - mx) * (ys[i] - my);
    return xs.length ? t / xs.length : 0;
  }
  function pearson(xs, ys) {
    var sx = Math.sqrt(covariance(xs, xs)), sy = Math.sqrt(covariance(ys, ys));
    return sx === 0 || sy === 0 ? null : covariance(xs, ys) / (sx * sy);
  }
  function spearman(xs, ys) { return xs.length < MIN_PAIR ? null : pearson(ranks(xs), ranks(ys)); }
  /* A small seeded generator, so the same screen gives the same answer. */
  function generator(seed) {
    var a = seed >>> 0;
    return function () {
      a = (a + 0x6D2B79F5) >>> 0; var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /* How many names "the top" is: twenty-five, or a quarter of a short list. */
  function topCount(n) { return n < 8 ? 0 : Math.min(25, Math.max(3, Math.round(n / 4))); }

  /* One company's score from its standings, as score.js combines them. */
  function combined(parts, weights, combine, skip) {
    var covered = 0, total = 0, logs = 0, lowest = null;
    for (var k = 0; k < parts.length; k++) {
      if (k === skip || parts[k] == null) continue;
      covered += weights[k]; total += weights[k] * parts[k];
      logs += weights[k] * Math.log(Math.max(parts[k], 0.5));
      lowest = lowest == null ? parts[k] : Math.min(lowest, parts[k]);
    }
    if (!covered) return null;
    return combine === "geometric" ? Math.exp(logs / covered) : combine === "weakest" ? lowest : total / covered;
  }

  function label(ctx, id) { return ctx.data.crit[ctx.index[id]].label; }
  function valueOf(ctx, id, i) { var ci = ctx.index[id]; return ci == null ? null : ctx.data.V[ci][i]; }
  /* Plain place in the whole universe, 0 to 100, high value = high place. */
  function placeOf(ctx, id) { var ci = ctx.index[id]; return ci == null ? null : Scoring.normalised(ctx, ci, false, "percentile"); }

  // ---------------------------------------------------------------- past
  /* The same screen, scored on the panel as it stood a year ago. */
  function thenContext(ctx) {
    if (!ctx.data.then) return null;
    if (!ctx.then) ctx.then = Scoring.context({ companies: ctx.data.companies, crit: ctx.data.crit, V: ctx.data.then.V });
    return ctx.then;
  }
  function group(xs) { return { n: xs.length, mean: mean(xs), median: xs.length ? median(xs) : null }; }
  function sorted(xs) { return xs.slice().sort(function (a, b) { return a - b; }); }
  /* Each return less the average of its own sector, so a year in which
     energy rose and retail fell does not pass for stock picking. A sector
     with fewer than three names is set against the whole list. */
  function withinSector(ctx, held, rets) {
    var by = {}, all = mean(rets);
    held.forEach(function (r, k) { var s = ctx.data.companies[r.i].s || ""; (by[s] = by[s] || []).push(rets[k]); });
    return { rets: held.map(function (r, k) { var g = by[ctx.data.companies[r.i].s || ""]; return rets[k] - (g.length >= 3 ? mean(g) : all); }),
      sectors: Object.keys(by).filter(function (s) { return by[s].length >= 3; })
        .map(function (s) { return { s: s, n: by[s].length, mean: mean(by[s]) }; })
        .sort(function (a, b) { return b.mean - a.mean || (a.s < b.s ? -1 : 1); }) };
  }
  /* The typical top-quarter name against the typical name. `rets` is in
     rank order, best first. */
  function lead(rets, size) { return median(rets.slice(0, size)) - median(rets); }
  /* The middle 95% of a figure over DRAWS resamples of the companies,
     each drawn with replacement and kept in rank order. One year of one
     list is a sample, and this is how far the figure moves when the
     sample is a different one. */
  function band(rets, size, figure) {
    var next = generator(SEED + 7), n = rets.length, seen = [];
    for (var d = 0; d < DRAWS; d++) {
      var pick = new Array(n);
      for (var k = 0; k < n; k++) pick[k] = Math.floor(next() * n);
      pick.sort(function (a, b) { return a - b; });
      seen.push(figure(pick.map(function (j) { return rets[j]; }), size));
    }
    seen.sort(function (a, b) { return a - b; });
    return [quantile(seen, 0.025), quantile(seen, 0.975)];
  }
  /* One period of the test: the screen as it stood, against what prices
     did next. */
  function tested(ctx, was, slice, recipe) {
    var old = Scoring.score(was, recipe);
    if (old.error || !old.rows || old.rows.length < 8) return null;
    var held = old.rows.filter(function (r) { return slice.ret[r.i] != null; });
    if (held.length < 8) return null;
    var rets = held.map(function (r) { return slice.ret[r.i]; }), size = Math.floor(held.length / 4);
    var inside = withinSector(ctx, held, rets), scores = held.map(function (r) { return r.score; });
    return { old: old, held: held, rets: rets, size: size, inside: inside, scores: scores,
      gap: lead(rets, size), gapInside: lead(inside.rets, size), ic: spearman(scores, rets), icInside: spearman(scores, inside.rets) };
  }

  function past(ctx, recipe, res, N) {
    var was = thenContext(ctx);
    if (!was) return null;
    var then = ctx.data.then, old = Scoring.score(was, recipe);
    var out = { as_of: then.as_of, end: then.end, missing: [], ok: false };
    res.active.forEach(function (p) {
      var row = then.V[ctx.index[p.criterion]];
      if (!row || !row.some(function (v) { return v != null; })) out.missing.push({ id: p.criterion, label: label(ctx, p.criterion) });
    });
    var run = tested(ctx, was, then, recipe);
    if (!run) return out;
    var held = run.held, size = run.size, rets = run.rets;
    out.ok = true; out.n = held.length; out.ranked = old.rows.length; out.short = recipe.side === "short";
    out.gap = run.gap; out.gapBand = band(rets, size, lead);
    out.inside = { gap: run.gapInside, band: band(run.inside.rets, size, lead), ic: run.icInside, sectors: run.inside.sectors };
    /* A rank correlation of nothing has a standard error of one over the
       root of n - 1. Twice that is the smallest figure worth reading. */
    out.icBand = 1.96 / Math.sqrt(held.length - 1);
    out.criteria = res.active.map(function (p) {
      var ci = ctx.index[p.criterion], base = Scoring.normalised(was, ci, !!recipe.within_sector, res.method);
      var flip = Scoring.directionOf(ctx, p) !== "higher", xs = [], ys = [], zs = [];
      held.forEach(function (r, k) {
        if (base[r.i] == null || was.na[ci][r.i]) return;
        xs.push(flip ? -base[r.i] : base[r.i]); ys.push(rets[k]); zs.push(run.inside.rets[k]);
      });
      return { id: p.criterion, label: label(ctx, p.criterion), n: xs.length, ic: spearman(xs, ys), icInside: spearman(xs, zs),
        band: xs.length > 1 ? 1.96 / Math.sqrt(xs.length - 1) : null };
    });
    out.quarters = [0, 1, 2, 3].map(function (q) {
      return group(rets.slice(q * size, q === 3 ? held.length : (q + 1) * size)); });
    out.all = group(rets);
    out.spread = out.quarters[0].mean - out.quarters[3].mean;
    out.ic = spearman(held.map(function (r) { return r.score; }), rets);
    var beat = 0; rets.slice(0, size).forEach(function (x) { if (x > out.all.median) beat++; });
    out.beat = beat; out.of = size;
    out.points = held.map(function (r, k) { return { t: r.t, i: r.i, rank: r.rank, ret: then.ret[r.i], top: k < size }; });

    // who has moved since
    var before = {}, now = {}; old.rows.forEach(function (r) { before[r.t] = r.rank; });
    out.was = before;
    res.rows.forEach(function (r) { now[r.t] = r.rank; });
    var edge = Math.max(N, Math.floor(res.rows.length / 4)), moved = [];
    res.rows.forEach(function (r) {
      if (before[r.t] == null) return;
      moved.push({ t: r.t, i: r.i, rank: r.rank, was: before[r.t], d: before[r.t] - r.rank, ret: then.ret[r.i],
        /* The price has not followed the filings. On a screen for
           buying that is a name that did less than the typical company;
           on a short screen, where climbing means looking worse, it is
           one that did no worse. */
        lag: then.ret[r.i] != null && (out.short ? then.ret[r.i] >= out.all.median : then.ret[r.i] < out.all.median) });
    });
    /* The headline counts the top N, so the lists are the top N: who is
       in it now and was not, who was in it and is not. */
    out.up = moved.filter(function (m) { return m.rank <= N && m.was > N; })
      .sort(function (a, b) { return b.d - a.d || a.rank - b.rank; });
    out.down = moved.filter(function (m) { return m.was <= N && m.rank > N; })
      .sort(function (a, b) { return a.d - b.d || a.was - b.was; });
    var stayed = 0; res.rows.slice(0, N).forEach(function (r) { if (before[r.t] != null && before[r.t] <= N) stayed++; });
    out.stayed = stayed; out.top = N; out.edge = edge;
    /* Climbed into the top quarter while the price did less than the
       typical company's: the filings moved and the market has not. */
    /* Into it: a name that was already inside and rose further has not
       climbed in, and used to be counted as if it had. */
    var quiet = moved.filter(function (m) { return m.rank <= edge && m.was > edge && m.lag; })
      .sort(function (a, b) { return b.d - a.d || a.rank - b.rank; });
    out.quiet = quiet.length; out.quietNames = quiet.slice(0, 10);
    return out;
  }

  /* The same test on each shorter period the price history allows. One
     year is one draw; four quarters are four, and whether the screen led
     in most of them says more than how far it led in one. */
  function periods(ctx, recipe) {
    var held = ctx.data.periods; if (!held || !held.length) return null;
    if (!ctx.periods) ctx.periods = held.map(function (p) { return Scoring.context({ companies: ctx.data.companies, crit: ctx.data.crit, V: p.V }); });
    var out = [];
    held.forEach(function (p, k) {
      var run = tested(ctx, ctx.periods[k], p, recipe); if (!run) return;
      out.push({ as_of: p.as_of, end: p.end, n: run.held.length, gap: run.gap, gapInside: run.gapInside, ic: run.ic, icInside: run.icInside,
        top: median(run.rets.slice(0, run.size)), all: median(run.rets) });
    });
    if (!out.length) return null;
    var short = recipe.side === "short", led = out.filter(function (p) { return short ? p.gapInside < 0 : p.gapInside > 0; }).length;
    return { names: out, led: led, short: short };
  }

  // ------------------------------------------------------------- overlap
  /* Are the criteria several things or one thing counted several times,
     and is the score a familiar style under another name? */
  function overlap(ctx, rows, active) {
    if (rows.length < MIN_PAIR) return null;
    var twins = [];
    for (var a = 0; a < active.length; a++) for (var b = a + 1; b < active.length; b++) {
      var xs = [], ys = [];
      rows.forEach(function (r) { if (r.parts[a] != null && r.parts[b] != null) { xs.push(r.parts[a]); ys.push(r.parts[b]); } });
      var rho = spearman(xs, ys); if (rho == null) continue;
      twins.push({ a: active[a].criterion, b: active[b].criterion, la: label(ctx, active[a].criterion), lb: label(ctx, active[b].criterion), rho: rho, n: xs.length });
    }
    twins.sort(function (x, y) { return Math.abs(y.rho) - Math.abs(x.rho) || (x.a < y.a ? -1 : 1); });
    var styles = [];
    STYLES.forEach(function (s) {
      var ci = ctx.index[s.id]; if (ci == null) return;
      var place = Scoring.normalised(ctx, ci, false, "percentile"), xs = [], ys = [];
      rows.forEach(function (r) { if (place[r.i] != null && !ctx.na[ci][r.i]) { xs.push(r.score); ys.push(s.flip ? -place[r.i] : place[r.i]); } });
      var rho = spearman(xs, ys); if (rho == null) return;
      styles.push({ id: s.id, name: s.name, rho: rho, n: xs.length, own: active.some(function (p) { return p.criterion === s.id; }) });
    });
    styles.sort(function (x, y) { return Math.abs(y.rho) - Math.abs(x.rho); });
    return { twins: twins, close: twins.filter(function (t) { return Math.abs(t.rho) >= 0.6; }), styles: styles };
  }

  // -------------------------------------------------------------- robust
  /* Move every weight at random, by up to SWING either way, many times
     over, and count how often each company is still in the top N. The
     companies ranked stay the same ones; only their order is redone. */
  function robust(ctx, rows, active, combine, N) {
    if (!N) return null;
    var out = { runs: RUNS, n: N, swing: SWING, fixed: active.length < 2 || combine === "weakest" };
    var weights = active.map(function (p) { return p.weight; }), count = {}, k;
    rows.forEach(function (r) { count[r.t] = 0; });
    if (out.fixed) rows.slice(0, N).forEach(function (r) { count[r.t] = RUNS; });
    else {
      var next = generator(SEED), span = Math.log(SWING);
      for (var run = 0; run < RUNS; run++) {
        var w = weights.map(function (x) { return x * Math.exp((next() * 2 - 1) * span); });
        var scored = rows.map(function (r) { return [combined(r.used || r.parts, w, combine, -1), r.t]; });
        scored.sort(function (a, b) { return b[0] - a[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0); });
        for (k = 0; k < N; k++) count[scored[k][1]]++;
      }
    }
    var lean = function (r) {
      var best = -1; r.parts.forEach(function (p, j) { if (p != null && (best < 0 || p > r.parts[best])) best = j; });
      return best < 0 ? null : { id: active[best].criterion, label: label(ctx, active[best].criterion), part: r.parts[best] };
    };
    out.names = rows.slice(0, N).map(function (r) { return { t: r.t, i: r.i, rank: r.rank, stay: count[r.t] / RUNS, lean: lean(r) }; });
    out.core = out.names.filter(function (x) { return x.stay >= 0.9; }).length;
    out.always = out.names.filter(function (x) { return x.stay === 1; }).length;
    out.shaky = out.names.filter(function (x) { return x.stay < 0.5; }).sort(function (a, b) { return a.stay - b.stay || a.rank - b.rank; });
    out.knocking = rows.slice(N).map(function (r) { return { t: r.t, i: r.i, rank: r.rank, stay: count[r.t] / RUNS }; })
      .filter(function (x) { return x.stay >= 0.5; }).sort(function (a, b) { return b.stay - a.stay || a.rank - b.rank; }).slice(0, 5);
    return out;
  }

  function equal(rows, N) {
    var of = N || Math.min(25, rows.length), kept = 0;
    var moved = rows.map(function (r) { return { t: r.t, rank: r.rank, was: r.equalRank, d: r.equalRank - r.rank }; });
    moved.forEach(function (x) { if (x.rank <= of && x.was <= of) kept++; });
    var byUp = moved.slice().sort(function (a, b) { return b.d - a.d || a.rank - b.rank; });
    var byDown = moved.slice().sort(function (a, b) { return a.d - b.d || a.rank - b.rank; });
    return { of: of, kept: kept,
      up: byUp.filter(function (x) { return x.d > 0; }).slice(0, 5),
      down: byDown.filter(function (x) { return x.d < 0; }).slice(0, 5) };
  }

  // --------------------------------------------------------------- price
  /* The growth the price needs, against the growth already delivered.
     Both are library criteria: a ten-year discounted cash flow solved
     backwards, and the five-year growth of free cash flow as filed. */
  function price(ctx, rows, active, N) {
    if (!N || ctx.index.implied_growth == null || ctx.index.expectations_gap == null) return null;
    var read = function (r) {
      var need = valueOf(ctx, "implied_growth", r.i), gap = valueOf(ctx, "expectations_gap", r.i);
      return need == null || gap == null ? null : { t: r.t, i: r.i, rank: r.rank, need: need, done: need - gap, gap: gap };
    };
    var all = rows.map(read).filter(Boolean), top = rows.slice(0, N).map(read).filter(Boolean);
    if (!top.length) return null;
    var under = function (xs) { return xs.filter(function (x) { return x.gap < 0; }).length; };
    return { n: N, read: top.length, under: under(top), listRead: all.length, listUnder: under(all),
      names: top.sort(function (a, b) { return a.gap - b.gap || a.rank - b.rank; }),
      inScreen: active.some(function (p) { return p.criterion === "implied_growth" || p.criterion === "expectations_gap"; }) };
  }

  // ------------------------------------------------------------- against
  /* Each test reads one library criterion. `edge` is a place in the
     whole universe, 0 to 100: at or past it, the reading is unusual. */
  var TESTS = [
    { id: "short_interest", kind: "shorts", high: 95 },
    { id: "return_12m", kind: "price", low: 10 },
    { id: "insider_net_buying", kind: "insiders", low: 5, below: 0 },
    { id: "accruals", kind: "accounts", high: 95, above: 0 },
    { id: "receivables_vs_revenue", kind: "accounts", high: 95, above: 0 },
    { id: "beneish_m", kind: "accounts", above: BENEISH },
    { id: "late_filings", kind: "filings", above: 0 },
    { id: "restatement_notices", kind: "filings", above: 0 }
  ];
  /* What reads against one company, on every test with a figure for it.
     `skip` holds criteria the screen itself ranks on: a screen built on
     accruals would otherwise be told its top names have high accruals. */
  function flagger(ctx, skip) {
    var tests = TESTS.filter(function (t) { return !(skip && skip[t.id]) && ctx.index[t.id] != null && ctx.data.V[ctx.index[t.id]].some(function (v) { return v != null; }); })
      .map(function (t) { return { t: t, place: placeOf(ctx, t.id) }; });
    var read = function (i) {
      var out = [], could = 0;
      tests.forEach(function (x) {
        var t = x.t, v = valueOf(ctx, t.id, i), at = x.place[i];
        if (v == null || ctx.na[ctx.index[t.id]][i]) return;
        could++;
        if (t.high != null && !(at >= t.high)) return;
        if (t.low != null && !(at <= t.low)) return;
        if (t.above != null && !(v > t.above)) return;
        if (t.below != null && !(v < t.below)) return;
        out.push({ id: t.id, kind: t.kind, value: v, place: at });
      });
      return { flags: out, tested: could };
    };
    return { tests: tests.map(function (x) { return x.t.id; }), read: read };
  }
  /* Short sellers, insiders and the price are someone positioned the
     other way. The accounts and the filing record are not anybody's bet:
     they are a reason to read further. The two are counted apart. */
  var POSITIONED = { shorts: 1, price: 1, insiders: 1 };
  function against(ctx, rows, active, N) {
    if (!N) return null;
    var own = {}, skipped = [];
    active.forEach(function (p) { if (TESTS.some(function (t) { return t.id === p.criterion; })) { own[p.criterion] = 1; skipped.push({ id: p.criterion, label: label(ctx, p.criterion) }); } });
    var f = flagger(ctx, own);
    if (!f.tests.length) return null;
    var flagged = 0; rows.forEach(function (r) { if (f.read(r.i).flags.length) flagged++; });
    var top = rows.slice(0, N).map(function (r) { var x = f.read(r.i); return { t: r.t, i: r.i, rank: r.rank, flags: x.flags, tested: x.tested }; });
    var names = top.filter(function (x) { return x.flags.length; });
    var has = function (x, positioned) { return x.flags.some(function (g) { return !!POSITIONED[g.kind] === positioned; }); };
    var kinds = {}; names.forEach(function (x) { var seen = {}; x.flags.forEach(function (g) { if (!seen[g.kind]) { seen[g.kind] = 1; kinds[g.kind] = (kinds[g.kind] || 0) + 1; } }); });
    var out = { n: N, names: names, clear: N - names.length, kinds: kinds, listFlagged: flagged, list: rows.length,
      positioned: names.filter(function (x) { return has(x, true); }), accounts: names.filter(function (x) { return has(x, false); }),
      /* Not flagged, and not read on every test either: clean is not the word. */
      partly: top.filter(function (x) { return !x.flags.length && x.tested < f.tests.length; }).length,
      tests: f.tests, own: skipped, buying: [], contrary: [] };
    if (ctx.index.insider_cluster != null) {
      var buyers = function (r) { return valueOf(ctx, "insider_cluster", r.i); };
      out.buying = rows.slice(0, N).filter(function (r) { return buyers(r) >= 2; })
        .map(function (r) { return { t: r.t, i: r.i, rank: r.rank, buyers: buyers(r) }; });
      out.contrary = rows.slice(Math.floor(rows.length * 0.75)).filter(function (r) { return buyers(r) >= 2; })
        .map(function (r) { return { t: r.t, i: r.i, rank: r.rank, buyers: buyers(r) }; })
        .sort(function (a, b) { return b.buyers - a.buyers || b.rank - a.rank; }).slice(0, 5);
    }
    return out;
  }

  // ---------------------------------------------------------------- flaw
  /* Score each company again without its own worst criterion, and see
     where that would put it among the scores as they stand. */
  function flaw(ctx, rows, active, combine, method, N) {
    if (!N || active.length < 3) return null;
    var weights = active.map(function (p) { return p.weight; }), weak = method === "zscore" ? -0.67 : 25;
    var scores = rows.map(function (r) { return r.score; }).sort(function (a, b) { return b - a; });
    var out = [];
    rows.slice(N).forEach(function (r) {
      var worst = -1, have = 0;
      r.parts.forEach(function (p, k) { if (p == null) return; have++; if (worst < 0 || p < r.parts[worst]) worst = k; });
      if (have < 3 || r.parts[worst] > weak) return;
      var s = combined(r.used || r.parts, weights, combine, worst), would = 1;
      for (var k = 0; k < scores.length && scores[k] > s; k++) would++;
      if (would > N) return;
      out.push({ t: r.t, i: r.i, rank: r.rank, would: would, id: active[worst].criterion,
        label: label(ctx, active[worst].criterion), part: r.parts[worst], value: valueOf(ctx, active[worst].criterion, r.i) });
    });
    out.sort(function (a, b) { return a.would - b.would || a.rank - b.rank; });
    return { n: N, names: out.slice(0, 6), found: out.length };
  }

  // --------------------------------------------------------------- pairs
  /* Two companies in one sector, both in the top quarter, that the
     screen scores alike and the market prices very differently. The price is operating profit over
     enterprise value, or net earnings over market value where a company
     has no operating profit to speak of. */
  function pairs(ctx, rows, active, combine, method) {
    var id = ctx.index.ebit_yield != null ? "ebit_yield" : ctx.index.earnings_yield != null ? "earnings_yield" : null;
    if (!id || rows.length < 8) return null;
    /* Where the screen ranks on price, "scores alike" is judged on the
       rest of it. Otherwise equal scores and a higher yield only mean a
       lower standing somewhere else, which is arithmetic and not a find. */
    var weights = active.map(function (p) { return PRICED[p.criterion] ? 0 : p.weight; });
    var priced = active.filter(function (p) { return PRICED[p.criterion]; }).map(function (p) { return label(ctx, p.criterion); });
    if (!weights.some(function (x) { return x > 0; })) return { id: id, label: label(ctx, id), names: [], priced: priced, all: true };
    var like = function (r) { return priced.length ? combined((r.used || r.parts).map(function (p, k) { return weights[k] > 0 ? p : null; }), weights, combine, -1) : r.score; };
    var near = method === "zscore" ? 0.15 : 3, half = rows.slice(0, Math.ceil(rows.length / 4)), by = {}, f = flagger(ctx, null);
    half.forEach(function (r) {
      var y = valueOf(ctx, id, r.i), s = like(r); if (y == null || !(y > 0) || s == null) return;
      /* One sector AND one industry group (the first two digits of the
         SEC's industry code), so a chip maker is not paired with a
         software company because both are "Technology". */
      var c = ctx.data.companies[r.i], key = c.s + "|" + (c.g || "");
      (by[key] = by[key] || []).push({ t: r.t, i: r.i, rank: r.rank, score: s, y: y, flags: f.read(r.i).flags.length, sector: c.s });
    });
    var found = [];
    Object.keys(by).forEach(function (key) {
      var g = by[key];
      for (var a = 0; a < g.length; a++) for (var b = a + 1; b < g.length; b++) {
        if (Math.abs(g[a].score - g[b].score) > near) continue;
        var cheap = g[a].y >= g[b].y ? g[a] : g[b], dear = cheap === g[a] ? g[b] : g[a];
        if (dear.y < YIELD_FLOOR) continue;
        found.push({ sector: cheap.sector, cheap: cheap, dear: dear, ratio: cheap.y / dear.y });
      }
    });
    found.sort(function (x, y) { return y.ratio - x.ratio || x.cheap.rank - y.cheap.rank; });
    var used = {}, out = [];
    found.forEach(function (p) {
      if (out.length >= 5 || p.ratio < 1.5 || used[p.cheap.t] || used[p.dear.t]) return;
      used[p.cheap.t] = used[p.dear.t] = true; out.push(p);
    });
    return { id: id, label: label(ctx, id), near: near, names: out, priced: priced, floor: YIELD_FLOOR };
  }

  // --------------------------------------------------------------- notes
  function notes(ctx, res) {
    var held = ctx.data.notes; if (!held) return null;
    var rank = {}; res.rows.forEach(function (r) { rank[r.t] = r.rank; });
    var out = [];
    ctx.data.companies.forEach(function (c, i) {
      var n = held[c.t]; if (!n) return;
      out.push({ t: c.t, i: i, rank: rank[c.t] == null ? null : rank[c.t], finding: n.finding, metric: n.metric, value: n.value, record: n.record });
    });
    out.sort(function (a, b) { return (a.rank == null ? 1e9 : a.rank) - (b.rank == null ? 1e9 : b.rank); });
    return out.length ? { of: res.rows.length, names: out } : null;
  }

  // ---------------------------------------------------------------- left
  function plain(reason) {
    if (/^Sector is /.test(reason)) return "Outside the sectors you chose";
    if (/^Data for only /.test(reason)) return "Too little data for this screen";
    if (/^Only .* applies to this kind of company$/.test(reason)) return "Most of the screen does not describe this kind of company";
    if (/^None of the chosen criteria apply/.test(reason)) return "None of the criteria describe this kind of company";
    return reason;
  }
  function left(ctx, recipe, res, active) {
    var by = {}, wanted = {}, any = false;
    (res.excluded || []).forEach(function (e) { var k = plain(e[1]); by[k] = (by[k] || 0) + 1; });
    (recipe.sectors || []).forEach(function (s) { wanted[s] = true; any = true; });
    var pool = []; ctx.data.companies.forEach(function (c, i) { if (!any || wanted[c.s]) pool.push(i); });
    return {
      total: (res.excluded || []).length, pool: pool.length,
      reasons: Object.keys(by).map(function (k) { return { reason: k, n: by[k] }; })
        .sort(function (a, b) { return b.n - a.n || (a.reason < b.reason ? -1 : 1); }),
      coverage: active.map(function (p) {
        var ci = ctx.index[p.criterion], have = 0, applies = 0;
        pool.forEach(function (i) { if (!ctx.na[ci][i]) { applies++; if (ctx.data.V[ci][i] != null) have++; } });
        return { id: p.criterion, label: ctx.data.crit[ci].label, have: have, applies: applies };
      })
    };
  }

  function build(ctx, recipe, res) {
    if (!res || res.error || !res.rows || !res.rows.length) return null;
    var rows = res.rows, active = res.active, combine = recipe.combine || "average", N = topCount(rows.length);
    return {
      n: rows.length, top: N, method: res.method, combine: combine,
      past: N ? past(ctx, recipe, res, N) : null,
      periods: N ? periods(ctx, recipe) : null,
      overlap: overlap(ctx, rows, active),
      short: recipe.side === "short",
      robust: robust(ctx, rows, active, combine, N),
      equal: equal(rows, N),
      price: price(ctx, rows, active, N),
      against: against(ctx, rows, active, N),
      flaw: flaw(ctx, rows, active, combine, res.method, N),
      pairs: pairs(ctx, rows, active, combine, res.method),
      notes: notes(ctx, res),
      left: left(ctx, recipe, res, active)
    };
  }

  return { build: build, ranks: ranks, spearman: spearman, quantile: quantile, combined: combined,
    topCount: topCount, flagger: flagger, RUNS: RUNS, SEED: SEED, SWING: SWING, BENEISH: BENEISH, TESTS: TESTS,
    DRAWS: DRAWS, YIELD_FLOOR: YIELD_FLOOR, PRICED: PRICED, STYLES: STYLES };
});
