/* The screen workspace. State is one saved-screen object (the shape of
   Recipe.to_dict() in the Python); every control edits it, the ranking is
   recomputed from it, and it is reported back to the app a moment later. */
(function () {
  "use strict";
  var $ = function (s) { return document.querySelector(s); };
  var HINTS = {
    average: "Each standing counts in proportion to its weight. Strength on one criterion can make up for weakness on another.",
    geometric: "Standings are multiplied, so one very weak criterion pulls the whole score down.",
    weakest: "A company scores only as well as its worst criterion. Weights only decide which criteria count."
  };
  var METHOD_HINTS = {
    percentile: "Where the company stands in the group, 0 to 100. Ignores outliers.",
    zscore: "How far from the group's average, in standard deviations. The size of a gap counts."
  };
  var OPS = { ">=": "at least", "<=": "at most", ">": "more than", "<": "less than", "between": "between" };

  var D = null, ctx = null, version = null, token = null, seq = 0, floor = 0;
  var S = null, base = null, baseline = {}, res = null, sel = null, tab = "rank";
  var trs = {}, SECTORS = [], screens = [], custom = [], lastFlash = null, syncTimer = null;
  var segs = {}, an = null;

  // ------------------------------------------------------------- host
  function post(type, extra) {
    var msg = { isStreamlitMessage: true, type: type };
    for (var k in extra) msg[k] = extra[k];
    window.parent.postMessage(msg, "*");
  }
  function report(action) {
    seq = Math.max(seq + 1, floor + 1, Date.now());
    var value = { seq: seq, token: token, have: version, recipe: S ? clean(S) : null };
    if (action) value.action = action;
    post("streamlit:setComponentValue", { value: value, dataType: "json" });
  }
  function changed() {
    clearTimeout(syncTimer);
    syncTimer = setTimeout(function () { syncTimer = null; report(null); }, 450);
  }
  function act(action) { clearTimeout(syncTimer); syncTimer = null; report(action); }
  /* An edit is reported a moment after it is made. Leaving the page
     inside that moment must not lose it. */
  function flush() { if (syncTimer) { clearTimeout(syncTimer); syncTimer = null; report(null); } }
  window.addEventListener("blur", flush); window.addEventListener("pagehide", flush);

  window.addEventListener("message", function (event) {
    var m = event.data;
    if (!m || m.type !== "streamlit:render") return;
    var a = m.args || {};
    if (a.data && a.version !== version) {
      D = a.data; version = a.version; ctx = Scoring.context(D);
      SECTORS = uniq(D.companies.map(function (c) { return c.s; })).sort();
      token = null;
    }
    if (!D) { act({ type: "need" }); return; }
    screens = a.screens || []; custom = a.custom || []; floor = +a.floor || 0;
    var fresh = a.token !== token;
    if (!fresh && S) drawMenu();
    if (fresh) {
      token = a.token; S = adopt(a.recipe); base = clone(S); sel = null; tab = "rank";
      baseline = ranksOf(base); drawAll(true);
      $("#panel").classList.remove("open"); $("#main").classList.remove("open");
    }
    $("#app").hidden = false;
    placeSegs(false);
    if (a.flash && a.flash.id !== lastFlash) { lastFlash = a.flash.id; toast(a.flash.text, a.flash.kind); }
    if (fresh || m.args.data) act(null);   // tell the app the panel has arrived
  });
  post("streamlit:componentReady", { apiVersion: 1 });
  post("streamlit:setFrameHeight", { height: 760 });

  // ------------------------------------------------------------ helpers
  function uniq(a) { return a.filter(function (v, i) { return a.indexOf(v) === i; }); }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function same(a, b) { return JSON.stringify(clean(a)) === JSON.stringify(clean(b)); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (m) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]; }); }
  function crit(id) { return D.crit[ctx.index[id]]; }
  function adopt(r) {
    r = clone(r || {});
    var out = {
      version: r.version || 1, name: r.name || "Untitled screen", description: r.description || "",
      method: r.method === "zscore" ? "zscore" : "percentile",
      combine: HINTS[r.combine] ? r.combine : "average",
      within_sector: !!r.within_sector,
      min_coverage: typeof r.min_coverage === "number" ? r.min_coverage : 2 / 3,
      sectors: (r.sectors || []).filter(function (s) { return SECTORS.indexOf(s) >= 0; }),
      picks: (r.picks || []).filter(function (p) { return ctx.index[p.criterion] != null; }).map(function (p) {
        return { criterion: p.criterion, weight: +p.weight || 0, better: p.better || "" }; }),
      filters: (r.filters || []).filter(function (f) { return ctx.index[f.criterion] != null; })
    };
    return out;
  }
  function clean(s) { return adopt(s); }
  function dirOf(p) { return p.better || crit(p.criterion).better || ""; }
  function ranksOf(recipe) {
    var r = Scoring.score(ctx, recipe), out = {};
    if (r.rows) r.rows.forEach(function (x) { out[x.t] = x.rank; });
    return out;
  }
  function group(n) { return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
  function fixed(x, d) { var t = x.toFixed(d).split("."); t[0] = group(t[0]); return t.join("."); }
  /* The same conventions as asset_screener/ui/fmt.py. */
  function fmt(x, unit) {
    if (x == null || !isFinite(x)) return "\u2014";
    var neg = x < 0, a = Math.abs(x), t;
    if (unit === "pct") t = fixed(a * 100, 1) + "%";
    else if (unit === "x") t = fixed(a, 1) + "x";
    else if (unit === "usd") t = a >= 1e12 ? "$" + fixed(a / 1e12, 2) + "T" : a >= 1e9 ? "$" + fixed(a / 1e9, 1) + "B"
      : a >= 1e6 ? "$" + fixed(a / 1e6, 1) + "M" : "$" + fixed(a, 0);
    else if (unit === "days" || unit === "count") t = fixed(a, 0);
    else if (unit === "score") t = a === Math.floor(a) ? fixed(a, 0) : fixed(a, 2);
    else t = fixed(a, 2);
    return neg ? "(" + t + ")" : t;
  }
  function scoreText(x) { return S.method === "zscore" ? (x >= 0 ? "+" : "\u2212") + Math.abs(x).toFixed(2) : x.toFixed(1); }
  /* A standing as 0-100 whatever the method, for bars and tints. */
  function pos(part) { return part == null ? null : S.method === "zscore" ? Math.max(0, Math.min(100, 50 + part / 3 * 50)) : part; }
  function tone(part) {
    var p = pos(part); if (p == null) return "";
    return "--tone:var(--" + (p >= 50 ? "good" : "bad") + ");--a:" + (Math.abs(p - 50) / 50 * 0.3).toFixed(3);
  }
  function toast(text, kind) {
    var el = $("#toast"); el.textContent = text; el.className = "toast show" + (kind === "error" ? " error" : "");
    clearTimeout(toast.t); toast.t = setTimeout(function () { el.className = "toast"; }, 3200);
  }

  // ----------------------------------------------------------- controls
  function seg(id, on) {
    var el = $(id), pill = el.querySelector("i");
    el._place = function (animate) {
      var b = el.querySelector('[data-v="' + el.dataset.value + '"]'); if (!b) return;
      if (!animate) pill.style.transition = "none";
      pill.style.width = b.offsetWidth + "px"; pill.style.transform = "translateX(" + b.offsetLeft + "px)";
      if (!animate) { void pill.offsetWidth; pill.style.transition = ""; }
      [].forEach.call(el.querySelectorAll("button"), function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    };
    el.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b || b.disabled) return;
      el.dataset.value = b.dataset.v; el._place(true); on(b.dataset.v);
    });
    segs[id] = el;
  }
  function setSeg(id, v, animate) { segs[id].dataset.value = v; segs[id]._place(!!animate); }
  function placeSegs(animate) { for (var k in segs) segs[k]._place(animate); }

  seg("#within", function (v) { S.within_sector = v === "1"; update(); });
  seg("#combine", function (v) { S.combine = v; update(); });
  seg("#method", function (v) {
    S.method = v;
    if (v === "zscore" && S.combine === "geometric") { S.combine = "average"; setSeg("#combine", "average", true); }
    drawMethod(); update();
  });

  function drawMethod() {
    setSeg("#within", S.within_sector ? "1" : "0"); setSeg("#combine", S.combine); setSeg("#method", S.method);
    $('#combine [data-v="geometric"]').disabled = S.method === "zscore";
    $("#cover").value = Math.round(S.min_coverage * 100);
    $("#method-hint").textContent = METHOD_HINTS[S.method];
    var notes = [];
    if (S.method === "zscore") notes.push("z-score");
    if (Math.round(S.min_coverage * 100) !== 67) notes.push(Math.round(S.min_coverage * 100) + "% data");
    if (S.filters.length) notes.push(S.filters.length + (S.filters.length === 1 ? " filter" : " filters"));
    $("#more-sum").textContent = notes.join(" \u00b7 ");
  }
  function drawSectors() {
    $("#sec-chips").innerHTML = SECTORS.map(function (s) {
      return '<button class="chip" aria-pressed="' + (!S.sectors.length || S.sectors.indexOf(s) >= 0) + '" data-s="' + esc(s) + '">' + esc(s) + "</button>"; }).join("");
    $("#sec-sum").textContent = !S.sectors.length ? "All " + SECTORS.length + " sectors"
      : S.sectors.length === 1 ? S.sectors[0] : S.sectors.length + " of " + SECTORS.length + " sectors";
  }
  function dirLabel(p) {
    var d = dirOf(p);
    return d === "lower" ? "\u2193 Lower is better" : d === "higher" ? "\u2191 Higher is better" : "Choose: higher or lower?";
  }
  function drawRail() {
    $("#crits").innerHTML = S.picks.map(function (p, k) {
      var c = crit(p.criterion), w = Math.min(p.weight, 50);
      return '<div class="crit" data-c="' + esc(c.id) + '"><div class="row1"><span class="name" title="' + esc(c.description || c.label) + '">' + esc(c.label) + "</span>" +
        '<input type="number" min="0" max="1000" step="1" value="' + p.weight + '" data-k="' + k + '" aria-label="Weight for ' + esc(c.label) + '"></div>' +
        '<input type="range" min="0" max="50" step="1" value="' + w + '" data-k="' + k + '" style="--p:' + w * 2 + '%" aria-label="Weight for ' + esc(c.label) + '" tabindex="-1">' +
        '<div class="row3"><button class="dir' + (dirOf(p) ? "" : " ask") + '" data-k="' + k + '" title="Switch which way is better">' + dirLabel(p) + "</button>" +
        '<span class="share"></span><button class="rm" data-k="' + k + '" aria-label="Remove ' + esc(c.label) + '">\u2715</button></div></div>';
    }).join("") || '<p class="hint">No criteria yet. Add one below.</p>';
    drawHead();
  }
  function drawHead() {
    var wide = S.picks.length <= 6;
    $("#thead").innerHTML = '<th class="num"><span class="h">#</span></th><th></th><th><span class="h">Company</span></th>' +
      (wide ? '<th><span class="h">Sector</span></th>' : "") + '<th class="num"><span class="h">Score</span></th>' +
      S.picks.map(function (p) { var c = crit(p.criterion);
        return '<th class="num" data-c="' + esc(c.id) + '" title="' + esc(c.description || c.label) + '"><span class="h">' + esc(c.label) + '</span><span class="w"></span></th>'; }).join("") + '<th class="fill"></th>';
    trs = {}; $("#tbody").innerHTML = "";
  }
  function drawFilters() {
    $("#filters").innerHTML = S.filters.map(function (f, k) {
      var c = crit(f.criterion), t = esc(c.label) + " " + OPS[f.op] + " " + fmt(f.value, c.unit) + (f.op === "between" && f.upper != null ? " and " + fmt(f.upper, c.unit) : "");
      return '<div class="flt"><span>' + t + '</span><button data-k="' + k + '" aria-label="Remove filter">\u2715</button></div>'; }).join("");
    var by = {}; D.crit.forEach(function (c) { (by[c.family] = by[c.family] || []).push(c); });
    var held = $("#f-crit").value;
    $("#f-crit").innerHTML = Object.keys(by).map(function (f) {
      return '<optgroup label="' + esc(f) + '">' + by[f].map(function (c) { return '<option value="' + esc(c.id) + '">' + esc(c.label) + "</option>"; }).join("") + "</optgroup>"; }).join("");
    if (held && ctx.index[held] != null) $("#f-crit").value = held;
    unitHint();
  }
  function unitHint() {
    var c = crit($("#f-crit").value);
    $("#f-unit").textContent = c ? ({ pct: "%", x: "x", usd: "$bn", days: "days" }[c.unit] || "") : "";
    $("#f-b").hidden = $("#f-op").value !== "between";
  }
  function drawMenu() {
    var groups = {}; screens.forEach(function (s) { (groups[s.kind] = groups[s.kind] || []).push(s); });
    var html = Object.keys(groups).map(function (k) {
      return '<div class="fam label">' + esc(k) + "</div>" + groups[k].map(function (s) {
        return '<button data-ref="' + esc(s.ref) + '"><b>' + esc(s.name) + "</b>" + (s.note ? "<small>" + esc(s.note) + "</small>" : "") + "</button>"; }).join(""); }).join("");
    html += '<hr><button data-do="new"><b>New blank screen</b></button><button data-do="file"><b>Download this screen as a file</b><small>To keep or send. Open it again from Screens.</small></button>';
    $("#screen-menu").innerHTML = html;
  }
  function drawAll(instant) {
    $("#name").value = S.name; drawSectors(); drawRail(); drawFilters(); drawMethod(); drawMenu(); update(instant);
  }

  // ------------------------------------------------------------- ranking
  function rowHtml(r, wide, dirty) {
    var c = D.companies[r.i], was = baseline[r.t], d = was == null ? null : was - r.rank;
    var dl = !dirty ? "" : d == null ? "new" : d > 0 ? "\u25b2" + d : d < 0 ? "\u25bc" + (-d) : "";
    var bar = S.method === "percentile" ? '<i><u style="width:' + r.score.toFixed(1) + '%"></u></i>' : "";
    var cells = S.picks.map(function (p, k) {
      var ci = ctx.index[p.criterion], v = D.V[ci][r.i], part = r.all[k];
      if (v == null) return '<td class="num c na" data-c="' + esc(p.criterion) + '"><span>' + (ctx.na[ci][r.i] ? "n/a" : "\u2014") + "</span></td>";
      return '<td class="num c" data-c="' + esc(p.criterion) + '" style="' + (p.weight > 0 ? tone(part) : "") + '"><span>' + fmt(v, D.crit[ci].unit) + "</span></td>"; }).join("");
    return '<td class="rk">' + r.rank + '</td><td class="dl ' + (d > 0 ? "up" : d < 0 ? "dn" : "") + '">' + dl + '</td><td class="co"><b>' + esc(c.t) + "</b><span>" + esc(c.n) + "</span></td>" +
      (wide ? '<td class="sec">' + esc(c.s) + "</td>" : "") + '<td class="num sc"><b>' + scoreText(r.score) + "</b>" + bar + "</td>" + cells + '<td class="fill"></td>';
  }
  function update(instant) {
    res = Scoring.score(ctx, S);
    var rows = res.rows || [], total = 0, dirty = !same(S, base);
    S.picks.forEach(function (p) { total += p.weight; });
    // every pick's standing for every ranked company, weighted or not
    var norms = S.picks.map(function (p) {
      var d = dirOf(p); if (!d) return null;
      return { base: Scoring.normalised(ctx, ctx.index[p.criterion], S.within_sector, S.method), flip: d !== "higher", ci: ctx.index[p.criterion] }; });
    rows.forEach(function (r) { r.all = norms.map(function (n) {
      if (!n || ctx.na[n.ci][r.i]) return null; var v = n.base[r.i];
      return v == null ? null : n.flip ? (S.method === "percentile" ? 100 - v : -v) : v; }); });

    [].forEach.call(document.querySelectorAll(".crit"), function (el, k) {
      var p = S.picks[k]; el.classList.toggle("off", !(p.weight > 0));
      el.querySelector(".share").textContent = p.weight > 0 && total ? Math.round(p.weight / total * 100) + "% of score" : "not counted"; });
    [].forEach.call(document.querySelectorAll("#thead th[data-c]"), function (th, k) {
      var p = S.picks[k], d = dirOf(p);
      th.querySelector(".w").textContent = (p.weight > 0 && total ? Math.round(p.weight / total * 100) + "%" : "0%") + (d === "lower" ? " \u2193" : d === "higher" ? " \u2191" : ""); });
    $("#w-total").textContent = S.picks.length ? "Weights total " + (+total.toFixed(2)) : "";
    var pool = S.sectors.length ? D.companies.filter(function (c) { return S.sectors.indexOf(c.s) >= 0; }).length : D.companies.length;
    $("#u-count").textContent = group(pool) + " companies";
    $("#combine-hint").textContent = HINTS[S.combine];
    $("#reset").disabled = !dirty;
    $("#csv").disabled = !rows.length;
    var n = S.picks.filter(function (p) { return p.weight > 0; }).length, out = (res.excluded || []).length;
    $("#sum").innerHTML = res.error ? "" : "<b>" + group(rows.length) + "</b> of <b>" + group(res.compared) + "</b> companies ranked on <b>" + n + (n === 1 ? " criterion" : " criteria") +
      "</b>, each compared with <b>" + (S.within_sector ? "its own sector" : "everyone") + "</b> and combined by <b>" +
      (S.combine === "average" ? "weighted average" : S.combine === "geometric" ? "geometric mean" : "weakest criterion") + "</b>.";
    an = Analysis.build(ctx, S, res);
    var line = AnalysisView.tease(an);
    $("#tease").hidden = !line || tab === "an"; $("#tease").textContent = line;
    $("#tab-an").disabled = !an;
    if (!an && tab === "an") tab = "rank";
    $("#tab-rank span").textContent = res.error ? "" : group(rows.length);
    $("#tab-out span").textContent = res.error ? "" : group(out);
    drawTab(instant, dirty);
    if (sel) drawPanel();
  }
  function drawTab(instant, dirty) {
    var rows = res.rows || [];
    $("#tab-rank").setAttribute("aria-selected", tab === "rank"); $("#tab-out").setAttribute("aria-selected", tab === "out");
    $("#tab-an").setAttribute("aria-selected", tab === "an"); $("#tease").hidden = tab === "an" || !an;
    var blank = $("#blank");
    $("#an").hidden = tab !== "an" || !an;
    if (res.error || (tab !== "out" && !rows.length)) {
      $("#rank").hidden = true; $("#out").hidden = true; blank.hidden = false; $("#key").hidden = true;
      var none = !S.picks.length;
      blank.innerHTML = "<h3>" + (none ? "Start with one criterion" : res.error ? "Not ranked yet" : "Nothing to rank") + "</h3><p>" +
        esc(none ? "Add a criterion on the left and every company is ranked on it. Add more and set how much each one counts."
          : res.error ? res.error : "No company passes the filters with enough data for this screen.") + "</p>";
      return;
    }
    blank.hidden = true; $("#rank").hidden = tab !== "rank"; $("#out").hidden = tab !== "out"; $("#key").hidden = tab !== "rank";
    if (tab === "an") { drawAnalysis(); return; }
    if (tab === "out") {
      $("#obody").innerHTML = res.excluded.map(function (e) { var c = D.companies[e[0]];
        return '<tr><td class="co"><b>' + esc(c.t) + "</b><span>" + esc(c.n) + '</span></td><td class="sec">' + esc(c.s) + "</td><td>" + esc(e[1]) + "</td></tr>"; }).join("") ||
        '<tr><td colspan="3">Every company is ranked.</td></tr>';
      return;
    }
    var body = $("#tbody"), first = {}, wide = S.picks.length <= 6;
    var still = instant || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!still) for (var t in trs) if (trs[t].isConnected) first[t] = trs[t].getBoundingClientRect().top;
    var frag = document.createDocumentFragment(), keep = {};
    rows.forEach(function (r) {
      var tr = trs[r.t]; if (!tr) { tr = document.createElement("tr"); tr.dataset.t = r.t; trs[r.t] = tr; }
      tr.innerHTML = rowHtml(r, wide, dirty); tr.className = r.t === sel ? "sel" : ""; frag.appendChild(tr); keep[r.t] = 1; });
    body.replaceChildren(frag);
    for (var k in trs) if (!keep[k]) delete trs[k];
    if (still) return;
    var vh = window.innerHeight;
    rows.forEach(function (r) {
      var a = first[r.t]; if (a == null) return; var tr = trs[r.t], b = tr.getBoundingClientRect().top;
      if (Math.abs(a - b) > 0.5 && ((b < vh + 200 && b > -200) || (a < vh + 200 && a > -200)))
        tr.animate([{ transform: "translateY(" + (a - b) + "px)" }, { transform: "none" }], { duration: 300, easing: "cubic-bezier(.22,1,.36,1)" }); });
  }
  function drawPanel() {
    var el = $("#panel"), r = (res.rows || []).filter(function (x) { return x.t === sel; })[0];
    var company = D.companies.filter(function (c) { return c.t === sel; })[0];
    var open = '<button class="btn go" data-open="' + esc(sel) + '">Open full profile</button>';
    if (!r) {
      var why = (res.excluded || []).filter(function (e) { return D.companies[e[0]].t === sel; })[0];
      el.innerHTML = '<button class="x" aria-label="Close">\u2715</button><span class="label">' + esc(sel) + "</span><h3>" + esc(company ? company.n : sel) +
        '</h3><p class="note">Not ranked on this screen. ' + esc(why ? why[1] + "." : "") + "</p>" + open;
      return;
    }
    var avg = S.combine === "average", active = S.picks.map(function (p, k) { return p.weight > 0 ? r.all[k] : null; }).filter(function (v) { return v != null; });
    var low = Math.min.apply(null, active);
    el.innerHTML = '<button class="x" aria-label="Close">\u2715</button><span class="label">' + esc(company.t) + " \u00b7 " + esc(company.s) + "</span><h3>" + esc(company.n) + "</h3>" +
      '<div class="big"><b>' + scoreText(r.score) + "</b><span>Ranked " + r.rank + " of " + res.rows.length + "</span></div>" +
      (r.coverage < 0.9995 ? '<p class="note">Scored on ' + Math.round(r.coverage * 100) + "% of the screen by weight. The rest has no data for this company.</p>" : "") +
      '<h4><span class="label">What drives the score</span><span class="label">' + (avg ? "Points" : "Standing") + "</span></h4>" +
      S.picks.map(function (p, k) {
        var ci = ctx.index[p.criterion], part = r.all[k], v = D.V[ci][r.i], used = p.weight > 0 && part != null, at = pos(part);
        var right = !used ? "not counted" : avg ? (S.method === "zscore" ? scoreText(p.weight * part / r.covered) : "+" + (p.weight * part / r.covered).toFixed(1))
          : (S.combine === "weakest" && part === low ? "weakest" : "");
        return '<div class="drv" data-c="' + esc(p.criterion) + '"><div class="a"><span>' + esc(D.crit[ci].label) + "</span><b>" +
          (v == null ? (ctx.na[ci][r.i] ? "n/a" : "\u2014") : fmt(v, D.crit[ci].unit)) + "</b></div>" +
          '<div class="b"><span>' + (part == null ? "\u2014" : S.method === "zscore" ? scoreText(part) : part.toFixed(0)) + '</span><span class="bar"><u style="width:' + (at == null ? 0 : at) +
          "%;--tone:var(--" + ((at == null ? 0 : at) >= 50 ? "good" : "bad") + ')"></u></span><span>' + right + "</span></div></div>"; }).join("") +
      '<p class="note">' + (S.method === "zscore" ? "The number beside each bar is how far the company sits from the average of " : "The number beside each bar is where the company stands among ") +
      (S.within_sector ? "its sector" : "all companies") + (S.method === "zscore" ? ", in standard deviations." : ", 0 to 100.") + " The tick marks the middle.</p>" + open;
  }
  function select(t, scroll) {
    sel = t; for (var k in trs) trs[k].className = k === t ? "sel" : "";
    $("#main").classList.toggle("open", !!t); $("#panel").classList.toggle("open", !!t);
    if (t) { drawPanel(); if (scroll && trs[t]) trs[t].scrollIntoView({ block: "nearest" }); }
    if (tab === "an") drawAnalysis();
  }
  function drawAnalysis() {
    AnalysisView.draw($("#an"), an, { D: D, S: S, res: res, sel: sel, pos: pos, scoreText: scoreText });
  }
  function show(name) { tab = name; if (name === "out") select(null); drawTab(true, !same(S, base)); $("#scroll").scrollTop = 0; }
  function highlight(id) {
    [].forEach.call(document.querySelectorAll(".hl,.hlc"), function (e) { e.classList.remove("hl", "hlc"); });
    if (!id) return;
    [].forEach.call(document.querySelectorAll(".crit"), function (e) { if (e.dataset.c === id) e.classList.add("hl"); });
    [].forEach.call(document.querySelectorAll("th[data-c]"), function (e) { if (e.dataset.c === id) e.classList.add("hlc"); });
  }

  // -------------------------------------------------------------- wiring
  $("#name").addEventListener("input", function (e) { S.name = e.target.value.slice(0, 120); $("#reset").disabled = same(S, base); changed(); });
  $("#name").addEventListener("blur", function (e) { if (!e.target.value.trim()) { S.name = "Untitled screen"; e.target.value = S.name; changed(); } });
  $("#name").addEventListener("keydown", function (e) { if (e.key === "Enter") e.target.blur(); });

  $("#crits").addEventListener("input", function (e) {
    var k = e.target.dataset.k; if (k == null) return;
    var raw = parseFloat(e.target.value), w = isFinite(raw) ? Math.max(0, Math.min(1000, raw)) : 0;
    S.picks[k].weight = w;
    var box = e.target.closest(".crit"), num = box.querySelector("[type=number]"), rng = box.querySelector("[type=range]");
    if (e.target !== num) num.value = w;
    rng.value = Math.min(w, 50); rng.style.setProperty("--p", Math.min(w, 50) * 2 + "%");
    update(); changed();
  });
  $("#crits").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return; var k = +b.dataset.k;
    if (b.classList.contains("dir")) {
      S.picks[k].better = dirOf(S.picks[k]) === "higher" ? "lower" : "higher";
      b.textContent = dirLabel(S.picks[k]); b.classList.remove("ask"); update(); changed();
    } else if (b.classList.contains("rm")) { S.picks.splice(k, 1); drawRail(); update(true); changed(); }
  });
  document.addEventListener("mouseover", function (e) { var el = e.target.closest && e.target.closest("[data-c]"); highlight(el ? el.dataset.c : null); });
  $("#sec-chips").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return; var s = b.dataset.s;
    var cur = S.sectors.length ? S.sectors.slice() : SECTORS.slice();
    cur = cur.indexOf(s) >= 0 ? cur.filter(function (x) { return x !== s; }) : cur.concat([s]);
    S.sectors = cur.length === SECTORS.length || !cur.length ? [] : SECTORS.filter(function (x) { return cur.indexOf(x) >= 0; });
    drawSectors(); update(); changed();
  });
  $("#cover").addEventListener("change", function (e) {
    var v = Math.max(10, Math.min(100, Math.round(+e.target.value || 67)));
    S.min_coverage = v === 67 ? 2 / 3 : v / 100; drawMethod(); update(); changed();
  });
  $("#more").addEventListener("toggle", function () { placeSegs(false); });
  $("#f-crit").addEventListener("change", unitHint); $("#f-op").addEventListener("change", unitHint);
  $("#f-add").addEventListener("click", function () {
    var c = crit($("#f-crit").value), op = $("#f-op").value, a = parseFloat($("#f-a").value), b = parseFloat($("#f-b").value);
    if (!c || !isFinite(a) || (op === "between" && !isFinite(b))) { toast("Type a number for the filter.", "error"); return; }
    var scale = c.unit === "pct" ? 0.01 : c.unit === "usd" ? 1e9 : 1;
    if (op === "between" && b < a) { var t = a; a = b; b = t; }
    S.filters.push({ criterion: c.id, op: op, value: a * scale, upper: op === "between" ? b * scale : null });
    $("#f-a").value = ""; $("#f-b").value = ""; drawFilters(); drawMethod(); update(); changed();
  });
  $("#filters").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    S.filters.splice(+b.dataset.k, 1); drawFilters(); drawMethod(); update(); changed();
  });

  // add a criterion: type to search, arrows to move, Enter to add
  function addMenu() {
    var q = $("#add").value.trim().toLowerCase().split(/\s+/).filter(Boolean), have = {}, by = {};
    S.picks.forEach(function (p) { have[p.criterion] = 1; });
    D.crit.forEach(function (c) {
      if (have[c.id]) return;
      var hay = (c.label + " " + c.family + " " + c.id.replace(/_/g, " ")).toLowerCase() + (/free cash flow/i.test(c.label) ? " fcf" : "");
      if (q.every(function (w) { return hay.indexOf(w) >= 0; })) (by[c.family] = by[c.family] || []).push(c); });
    var fams = Object.keys(by), menu = $("#add-menu");
    menu.innerHTML = fams.length ? fams.map(function (f) {
      return '<div class="fam label">' + esc(f) + "</div>" + by[f].map(function (c) {
        var n = D.V[ctx.index[c.id]].filter(function (v) { return v != null; }).length;
        return '<button role="option" data-id="' + esc(c.id) + '" title="' + esc(c.description) + '"><span>' + esc(c.label) + '</span><span class="q">' + n + " companies</span></button>"; }).join(""); }).join("")
      : '<div class="none">Nothing matches \u201c' + esc($("#add").value.trim()) + "\u201d.</div>";
    var firstBtn = menu.querySelector("button"); if (firstBtn) firstBtn.classList.add("on");
    menu.classList.add("open"); $("#add").setAttribute("aria-expanded", "true");
  }
  function closeAdd() { $("#add-menu").classList.remove("open"); $("#add-menu").innerHTML = ""; $("#add").setAttribute("aria-expanded", "false"); }
  function addPick(id) {
    if (S.picks.some(function (p) { return p.criterion === id; })) { $("#add").value = ""; closeAdd(); return; }
    S.picks.push({ criterion: id, weight: 10, better: "" }); $("#add").value = ""; closeAdd(); drawRail(); update(true); changed();
    var el = document.querySelector('.crit[data-c="' + id + '"]'); if (el) el.scrollIntoView({ block: "nearest" });
  }
  $("#add").addEventListener("focus", addMenu); $("#add").addEventListener("input", addMenu);
  $("#add").addEventListener("keydown", function (e) {
    var items = [].slice.call(document.querySelectorAll("#add-menu button")), at = items.findIndex(function (b) { return b.classList.contains("on"); });
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); if (!items.length) return;
      if (at >= 0) items[at].classList.remove("on");
      at = (at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; items[at].classList.add("on"); items[at].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") { if (at >= 0) addPick(items[at].dataset.id); }
    else if (e.key === "Escape") { e.target.blur(); }
  });
  $("#add-menu").addEventListener("mousedown", function (e) { var b = e.target.closest("button"); e.preventDefault(); if (b) addPick(b.dataset.id); });
  $("#add").addEventListener("blur", closeAdd);

  $("#screens").addEventListener("click", function (e) {
    e.stopPropagation(); var open = $("#screen-menu").classList.toggle("open"); $("#screens").setAttribute("aria-expanded", open);
  });
  $("#screen-menu").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    if (b.dataset.ref) act({ type: "open", ref: b.dataset.ref });
    else if (b.dataset.do === "new") act({ type: "new" });
    else if (b.dataset.do === "file") {
      var payload = clean(S); payload.custom = custom;
      download(JSON.stringify(payload, null, 2), slug(S.name) + ".screen.json", "application/json");
    }
  });
  document.addEventListener("click", function () { $("#screen-menu").classList.remove("open"); $("#screens").setAttribute("aria-expanded", "false"); });

  $("#tab-rank").addEventListener("click", function () { show("rank"); });
  $("#tab-out").addEventListener("click", function () { show("out"); });
  $("#tab-an").addEventListener("click", function () { show("an"); });
  $("#tease").addEventListener("click", function () { show("an"); });

  // the analysis: its figures lead to their sections, its companies open
  $("#an").addEventListener("click", function (e) {
    var go = e.target.closest("[data-go]"), who = e.target.closest("[data-t]"), to = e.target.closest("[data-tab]");
    if (go) {
      var sec = document.getElementById(go.dataset.go); if (!sec) return;
      sec.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      sec.classList.remove("flash"); void sec.offsetWidth; sec.classList.add("flash");
    } else if (who) select(who.dataset.t === sel ? null : who.dataset.t);
    else if (to) show(to.dataset.tab);
  });
  $("#an").addEventListener("change", function (e) {
    if (e.target.id === "an-x") AnalysisView.axes(e.target.value, null);
    else if (e.target.id === "an-y") AnalysisView.axes(null, e.target.value);
    else return;
    drawAnalysis();
  });
  $("#an").addEventListener("mouseover", function (e) {
    var dot = e.target.closest && e.target.closest("circle[data-t]"), tip = $("#tip");
    if (!dot) { tip.hidden = true; return; }
    var r = res.rows.filter(function (x) { return x.t === dot.dataset.t; })[0]; if (!r) return;
    var c = D.companies[r.i], box = dot.getBoundingClientRect();
    tip.innerHTML = "<b>" + esc(c.t) + " \u00b7 " + esc(c.n) + "</b><span>Ranked " + r.rank + " of " + res.rows.length + ", score " + scoreText(r.score) + "</span>";
    tip.hidden = false;
    var wide = tip.offsetWidth, left = Math.min(window.innerWidth - wide - 8, Math.max(8, box.left + box.width / 2 - wide / 2));
    tip.style.left = left + "px"; tip.style.top = Math.max(8, box.top - tip.offsetHeight - 8) + "px";
  });
  $("#an").addEventListener("mouseleave", function () { $("#tip").hidden = true; });
  if (window.ResizeObserver) new ResizeObserver(function () { if (tab === "an" && an) drawAnalysis(); }).observe($("#scroll"));
  $("#tbody").addEventListener("click", function (e) { var tr = e.target.closest("tr"); if (tr) select(tr.dataset.t === sel ? null : tr.dataset.t); });
  $("#panel").addEventListener("click", function (e) {
    if (e.target.closest(".x")) select(null);
    var go = e.target.closest("[data-open]"); if (go) act({ type: "company", ticker: go.dataset.open });
  });
  document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.target.closest("input, select, textarea, button, summary, a")) return;
    var rows = (res && res.rows) || [];
    if (e.key === "Escape") select(null);
    else if (e.key === "/") { e.preventDefault(); $("#add").focus(); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && rows.length && tab === "rank") {
      e.preventDefault(); var k = rows.findIndex(function (r) { return r.t === sel; });
      select(rows[k < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, k + (e.key === "ArrowDown" ? 1 : -1)))].t, true);
    } else if (e.key === "Enter" && sel) act({ type: "company", ticker: sel });
  });
  $("#reset").addEventListener("click", function () { S = clone(base); sel = null; select(null); drawAll(false); changed(); });
  $("#save").addEventListener("click", function () { act({ type: "save" }); });
  $("#csv").addEventListener("click", function () {
    // Text that a spreadsheet would run as a formula is made plain text.
    var q = function (s) {
      var t = String(s == null ? "" : s);
      if (typeof s === "string" && /^[=+\-@\t\r]/.test(t)) t = "'" + t;
      return '"' + t.replace(/"/g, '""') + '"'; };
    var picks = S.picks.map(function (p, k) { return { p: p, k: k }; }).filter(function (x) { return x.p.weight > 0; });
    var head = ["rank", "ticker", "company", "sector", "score", "coverage", "equal_weight_rank"];
    picks.forEach(function (x) { var l = crit(x.p.criterion).label; head.push(l, l + " (standing)"); });
    var lines = [head.map(q).join(",")].concat(res.rows.map(function (r) {
      var c = D.companies[r.i], line = [r.rank, c.t, c.n, c.s, r.score.toFixed(4), r.coverage.toFixed(4), r.equalRank];
      picks.forEach(function (x) { var v = D.V[ctx.index[x.p.criterion]][r.i], part = r.all[x.k];
        line.push(v == null ? "" : +v.toPrecision(6), part == null ? "" : part.toFixed(2)); });
      return line.map(q).join(","); }));
    download(lines.join("\n") + "\n", slug(S.name) + ".csv", "text/csv");
  });
  function slug(name) { return (name || "screen").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80) || "screen"; }
  function download(text, file, type) {
    var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: type })); a.download = file;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { placeSegs(false); });
  window.addEventListener("resize", function () { placeSegs(false); });
})();
