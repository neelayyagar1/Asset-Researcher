/* The ranking, in the browser.
 *
 * A line-for-line port of asset_screener/scoring.py score(), so that
 * dragging a weight re-ranks at once instead of after a round trip to
 * the server. The Python is the reference: tests/test_screener_workspace.py
 * runs both over the same screens and fails if they part company.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Scoring = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  var Z_LIMIT = 3.0, WINSOR = 0.01;

  function countBelow(ordered, x, orEqual) {
    var low = 0, high = ordered.length;
    while (low < high) {
      var mid = (low + high) >> 1;
      if (orEqual ? ordered[mid] <= x : ordered[mid] < x) low = mid + 1; else high = mid;
    }
    return low;
  }

  /* Mid-rank percentiles, 0 to 100. Ties share a rank. */
  function percentileRanks(members, values, out) {
    var n = members.length;
    if (!n) return;
    var ordered = members.map(function (i) { return values[i]; }).sort(function (a, b) { return a - b; });
    for (var k = 0; k < n; k++) {
      var x = values[members[k]], below = countBelow(ordered, x, false);
      var equal = countBelow(ordered, x, true) - below;
      out[members[k]] = 100.0 * (below + 0.5 * equal) / n;
    }
  }

  /* Winsorised z-scores, held within three standard deviations. */
  function zScores(members, values, out) {
    var n = members.length, k;
    if (n < 3) { for (k = 0; k < n; k++) out[members[k]] = 0.0; return; }
    var ordered = members.map(function (i) { return values[i]; }).sort(function (a, b) { return a - b; });
    var low = ordered[Math.floor(WINSOR * (n - 1))];
    var high = ordered[Math.ceil((1 - WINSOR) * (n - 1))];
    // Every value the same: no spread. Said outright, because the mean
    // of n equal floats is not always that float and the sum of squares
    // would come out a hair above nothing.
    if (low === high) { for (k = 0; k < n; k++) out[members[k]] = 0.0; return; }
    var clipped = members.map(function (i) { return Math.min(Math.max(values[i], low), high); });
    var mean = 0; for (k = 0; k < n; k++) mean += clipped[k]; mean /= n;
    var ss = 0; for (k = 0; k < n; k++) ss += (clipped[k] - mean) * (clipped[k] - mean);
    var spread = Math.sqrt(ss / n);
    for (k = 0; k < n; k++)
      out[members[k]] = spread === 0 ? 0.0 : Math.min(Math.max((clipped[k] - mean) / spread, -Z_LIMIT), Z_LIMIT);
  }

  function context(data) {
    var index = {};
    data.crit.forEach(function (c, i) { index[c.id] = i; });
    return {
      data: data, index: index, cache: {},
      na: data.crit.map(function (c) { var s = {}; (c.na || []).forEach(function (i) { s[i] = true; }); return s; })
    };
  }

  /* One criterion scored against the group, higher always better. */
  function normalised(ctx, ci, within, method) {
    var key = ci + "|" + (within ? 1 : 0) + "|" + method, held = ctx.cache[key];
    if (held) return held;
    var values = ctx.data.V[ci], n = values.length, out = new Array(n), i;
    for (i = 0; i < n; i++) out[i] = null;
    var scorer = method === "percentile" ? percentileRanks : zScores;
    if (!within) {
      var all = []; for (i = 0; i < n; i++) if (values[i] != null) all.push(i);
      scorer(all, values, out);
    } else {
      var groups = {};
      for (i = 0; i < n; i++) if (values[i] != null) {
        var s = ctx.data.companies[i].s || ""; (groups[s] = groups[s] || []).push(i);
      }
      Object.keys(groups).forEach(function (g) { scorer(groups[g], values, out); });
    }
    ctx.cache[key] = out;
    return out;
  }

  function passes(f, x) {
    if (x == null) return false;
    if (f.op === ">=") return x >= f.value;
    if (f.op === "<=") return x <= f.value;
    if (f.op === ">") return x > f.value;
    if (f.op === "<") return x < f.value;
    if (f.op === "between") return f.upper != null && f.value <= x && x <= f.upper;
    return false;
  }

  function pct0(x) { return Math.floor(x * 100 + 0.5) + "%"; }

  function directionOf(ctx, pick) {
    var c = ctx.data.crit[ctx.index[pick.criterion]];
    return pick.better || c.better || "";
  }

  /* recipe is the saved-screen shape: Recipe.to_dict() in the Python. */
  function score(ctx, recipe) {
    var data = ctx.data, N = data.companies.length;
    var active = (recipe.picks || []).filter(function (p) { return p.weight > 0 && ctx.index[p.criterion] != null; });
    if (!active.length) return { error: "Pick at least one criterion and give it a weight above zero." };
    var method = recipe.method || "percentile", combine = recipe.combine || "average";
    if (combine === "geometric" && method !== "percentile")
      return { error: "A geometric mean needs percentile scores; z-scores go below zero." };
    var seen = {}, k, p;
    for (k = 0; k < active.length; k++) {
      p = active[k];
      if (seen[p.criterion]) return { error: "'" + p.criterion + "' is in the screen twice." };
      seen[p.criterion] = true;
      if (!directionOf(ctx, p)) {
        return { error: "'" + data.crit[ctx.index[p.criterion]].label + "' has no built-in direction. " +
          "Say whether higher or lower is better before ranking on it.", needs: p.criterion };
      }
    }
    var filters = (recipe.filters || []).filter(function (f) { return ctx.index[f.criterion] != null; });
    var minCov = recipe.min_coverage == null ? 2 / 3 : recipe.min_coverage;
    /* The standing a missing figure is given, or null to leave it out. */
    var fill = !recipe.missing || recipe.missing === "skip" ? null
      : method === "percentile" ? (recipe.missing === "middle" ? 50.0 : 0.0) : (recipe.missing === "middle" ? 0.0 : -Z_LIMIT);
    var norms = active.map(function (pick) {
      var ci = ctx.index[pick.criterion], base = normalised(ctx, ci, !!recipe.within_sector, method);
      return { ci: ci, base: base, flip: directionOf(ctx, pick) !== "higher", w: pick.weight };
    });
    var recipeWeight = 0; norms.forEach(function (n) { recipeWeight += n.w; });
    var wanted = {}, anyWanted = false;
    (recipe.sectors || []).forEach(function (s) { wanted[s] = true; anyWanted = true; });
    var rows = [], excluded = [], equal = [];
    for (var i = 0; i < N; i++) {
      var company = data.companies[i];
      if (anyWanted && !wanted[company.s]) { excluded.push([i, "Sector is " + company.s]); continue; }
      var failed = null;
      for (k = 0; k < filters.length; k++) {
        if (!passes(filters[k], data.V[ctx.index[filters[k].criterion]][i])) { failed = filters[k]; break; }
      }
      if (failed) {
        var fc = ctx.index[failed.criterion], label = data.crit[fc].label;
        excluded.push([i, data.V[fc][i] == null ? "No value for " + label : "Fails the filter on " + label]);
        continue;
      }
      var applicable = 0, covered = 0, filled = 0, total = 0, flatTotal = 0, flatCount = 0, logTotal = 0, lowest = null;
      var parts = new Array(norms.length), used = new Array(norms.length);
      for (k = 0; k < norms.length; k++) {
        var n = norms[k];
        if (ctx.na[n.ci][i]) { parts[k] = null; used[k] = null; continue; }
        applicable += n.w;
        var part = n.base[i];
        if (part == null) {
          parts[k] = null; used[k] = fill;
          if (fill != null) { filled += n.w; total += n.w * fill; logTotal += n.w * Math.log(Math.max(fill, 0.5)); lowest = lowest == null ? fill : Math.min(lowest, fill); }
          continue;
        }
        if (n.flip) part = method === "percentile" ? 100.0 - part : -part;
        parts[k] = part; used[k] = part;
        covered += n.w;
        total += n.w * part;
        logTotal += n.w * Math.log(Math.max(part, 0.5));
        lowest = lowest == null ? part : Math.min(lowest, part);
        flatTotal += part; flatCount += 1;
      }
      if (applicable === 0) { excluded.push([i, "None of the chosen criteria apply to this kind of company"]); continue; }
      var coverage = covered / recipeWeight;
      if (covered === 0 || coverage < minCov - 1e-9) {
        excluded.push([i, applicable / recipeWeight < minCov - 1e-9
          ? "Only " + pct0(applicable / recipeWeight) + " of the screen applies to this kind of company"
          : "Data for only " + pct0(coverage) + " of the screen by weight"]);
        continue;
      }
      var combined = combine === "geometric" ? Math.exp(logTotal / (covered + filled))
        : combine === "weakest" ? (lowest == null ? 0.0 : lowest) : total / (covered + filled);
      rows.push({ i: i, t: company.t, score: combined, rank: 0, coverage: coverage, covered: covered, filled: filled, parts: parts, used: used, equalRank: 0 });
      equal.push([company.t, flatTotal / flatCount]);
    }
    rows.sort(function (a, b) { return b.score - a.score || (a.t < b.t ? -1 : a.t > b.t ? 1 : 0); });
    equal.sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0); });
    var flat = {}; equal.forEach(function (e, j) { flat[e[0]] = j + 1; });
    rows.forEach(function (r, j) { r.rank = j + 1; r.equalRank = flat[r.t]; });
    return { rows: rows, excluded: excluded, compared: N, active: active, method: method };
  }

  return { context: context, score: score, normalised: normalised, directionOf: directionOf };
});
