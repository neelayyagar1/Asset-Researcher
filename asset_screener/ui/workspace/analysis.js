/* What a ranking is made of.
 *
 * Every figure the Analysis view draws is worked out here, from the
 * ranking score.js produced, and nothing here draws anything. That is
 * what lets tests/test_screener_analysis.py hold each figure to the same
 * sum done in Python.
 *
 *   spread     how far apart the scores are
 *   influence  how much of that spread each criterion accounts for
 *   sectors    who is in the top quarter, against who was ranked
 *   profile    what the top quarter looks like on things you did not ask for
 *   overlap    criteria that rank companies alike
 *   equal      what your weights changed, against equal weights
 *   left       who is not ranked, and why
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./score.js"));
  else root.Analysis = factory(root.Scoring);
})(typeof self !== "undefined" ? self : this, function (Scoring) {
  "use strict";
  var OVERLAP = 0.7, MIN_PAIR = 20, TOP_NAMES = 25;

  /* The style a top quarter leans to. Each is read as plain position in
     the whole universe, high value = high position, whatever the screen
     thinks is good: a tilt is a fact about the list, not a verdict. */
  var PROFILE = [
    { key: "Size", id: "market_cap", low: "smaller", high: "larger" },
    { key: "Price", id: "pe", low: "cheaper", high: "dearer" },
    { key: "Profitability", id: "roic", low: "less profitable", high: "more profitable" },
    { key: "Growth", id: "revenue_growth", low: "slower growing", high: "faster growing" },
    { key: "Momentum", id: "momentum_12_1", low: "weaker on price", high: "stronger on price" },
    { key: "Volatility", id: "volatility", low: "calmer", high: "more volatile" },
    { key: "Debt", id: "net_debt_to_ebitda", low: "less indebted", high: "more indebted" },
    { key: "Dividend", id: "dividend_yield", low: "lower yielding", high: "higher yielding" }
  ];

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

  function spread(rows, method) {
    var scores = rows.map(function (r) { return r.score; }), sorted = scores.slice().sort(function (a, b) { return a - b; });
    var n = sorted.length, tenth = Math.max(1, Math.floor(n / 10));
    var low = method === "zscore" ? -3 : 0, high = method === "zscore" ? 3 : 100, count = 20, bins = [];
    for (var b = 0; b < count; b++) bins.push(0);
    scores.forEach(function (s) { bins[Math.min(count - 1, Math.max(0, Math.floor((s - low) / (high - low) * count)))]++; });
    return {
      n: n, low: low, high: high, bins: bins,
      min: sorted[0], max: sorted[n - 1],
      q1: quantile(sorted, 0.25), median: quantile(sorted, 0.5), q3: quantile(sorted, 0.75),
      top: mean(sorted.slice(n - tenth)), bottom: mean(sorted.slice(0, tenth)),
      gap: mean(sorted.slice(n - tenth)) - mean(sorted.slice(0, tenth))
    };
  }

  /* A weighted average's spread splits exactly into one piece per
     criterion: weight times how that criterion moves with the score.
     For the other two ways of combining there is no exact split, and
     the same measure is used without the weight, as a reading. */
  function influence(ctx, rows, active, combine) {
    var total = 0; active.forEach(function (p) { total += p.weight; });
    var out = active.map(function (p, k) {
      var xs = [], ys = [];
      rows.forEach(function (r) { if (r.parts[k] != null) { xs.push(r.parts[k]); ys.push(r.score); } });
      var c = xs.length > 1 ? covariance(xs, ys) : 0;
      return { id: p.criterion, label: ctx.data.crit[ctx.index[p.criterion]].label,
        weight: total ? p.weight / total : 0, raw: Math.max(0, (combine === "average" ? p.weight : 1) * c) };
    });
    var sum = 0; out.forEach(function (o) { sum += o.raw; });
    out.forEach(function (o) { o.share = sum > 0 ? o.raw / sum : null; delete o.raw; });
    return out;
  }

  function quarter(rows) { return rows.slice(0, Math.max(1, Math.floor(rows.length / 4))); }

  function sectors(ctx, rows) {
    var top = quarter(rows), all = {}, lead = {};
    rows.forEach(function (r) { var s = ctx.data.companies[r.i].s; all[s] = (all[s] || 0) + 1; });
    top.forEach(function (r) { var s = ctx.data.companies[r.i].s; lead[s] = (lead[s] || 0) + 1; });
    return Object.keys(all).map(function (s) {
      return { name: s, nAll: all[s], nTop: lead[s] || 0, all: all[s] / rows.length, top: (lead[s] || 0) / top.length };
    }).sort(function (a, b) { return b.top - a.top || b.all - a.all || (a.name < b.name ? -1 : 1); });
  }

  function profile(ctx, rows, active) {
    var top = quarter(rows), used = {};
    active.forEach(function (p) { used[p.criterion] = true; });
    return PROFILE.filter(function (f) { return ctx.index[f.id] != null; }).map(function (f) {
      var place = Scoring.normalised(ctx, ctx.index[f.id], false, "percentile");
      var pick = function (set) { return set.map(function (r) { return place[r.i]; }).filter(function (v) { return v != null; }); };
      var a = pick(top), b = pick(rows);
      return { key: f.key, id: f.id, label: ctx.data.crit[ctx.index[f.id]].label, low: f.low, high: f.high,
        top: a.length >= 3 ? median(a) : null, all: b.length >= 3 ? median(b) : null, inScreen: !!used[f.id] };
    });
  }

  function overlap(ctx, rows, active) {
    var n = active.length, m = [], pairs = [];
    for (var a = 0; a < n; a++) { m.push([]); for (var b = 0; b < n; b++) m[a].push(a === b ? 1 : null); }
    for (a = 0; a < n; a++) for (b = a + 1; b < n; b++) {
      var xs = [], ys = [];
      rows.forEach(function (r) { if (r.parts[a] != null && r.parts[b] != null) { xs.push(r.parts[a]); ys.push(r.parts[b]); } });
      var rho = spearman(xs, ys);
      m[a][b] = m[b][a] = rho;
      if (rho != null) pairs.push({ a: active[a].criterion, b: active[b].criterion, rho: rho });
    }
    pairs.sort(function (x, y) { return Math.abs(y.rho) - Math.abs(x.rho); });
    return { ids: active.map(function (p) { return p.criterion; }),
      labels: active.map(function (p) { return ctx.data.crit[ctx.index[p.criterion]].label; }),
      m: m, pairs: pairs, close: pairs.filter(function (p) { return p.rho >= OVERLAP; }),
      against: pairs.filter(function (p) { return p.rho <= -OVERLAP; }) };
  }

  function equal(rows) {
    var of = Math.min(TOP_NAMES, rows.length), kept = 0;
    var moved = rows.map(function (r) { return { t: r.t, rank: r.rank, was: r.equalRank, d: r.equalRank - r.rank }; });
    moved.forEach(function (x) { if (x.rank <= of && x.was <= of) kept++; });
    var byUp = moved.slice().sort(function (a, b) { return b.d - a.d || a.rank - b.rank; });
    var byDown = moved.slice().sort(function (a, b) { return a.d - b.d || a.rank - b.rank; });
    return { of: of, kept: kept,
      up: byUp.filter(function (x) { return x.d > 0; }).slice(0, 5),
      down: byDown.filter(function (x) { return x.d < 0; }).slice(0, 5) };
  }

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

  /* The one thing each part has to say, as figures. The view puts them
     into words; keeping the words out of here keeps this testable. */
  function headline(a) {
    var lead = null; a.influence.forEach(function (x) { if (x.share != null && (!lead || x.share > lead.share)) lead = x; });
    var tilt = null; a.sectors.forEach(function (s) { var d = s.top - s.all; if (!tilt || Math.abs(d) > Math.abs(tilt.d)) tilt = { name: s.name, d: d, top: s.top, all: s.all }; });
    return { gap: a.spread.gap, lead: lead, tilt: a.sectors.length > 1 ? tilt : null, repeats: a.overlap.close.length };
  }

  function build(ctx, recipe, res) {
    if (!res || res.error || !res.rows || !res.rows.length) return null;
    var rows = res.rows, active = res.active, out = {
      n: rows.length, method: res.method, combine: recipe.combine || "average",
      spread: spread(rows, res.method),
      influence: influence(ctx, rows, active, recipe.combine || "average"),
      sectors: sectors(ctx, rows),
      profile: profile(ctx, rows, active),
      overlap: overlap(ctx, rows, active),
      equal: equal(rows),
      left: left(ctx, recipe, res, active),
      quarter: quarter(rows).length
    };
    out.headline = headline(out);
    return out;
  }

  return { build: build, ranks: ranks, spearman: spearman, quantile: quantile, PROFILE: PROFILE };
});
