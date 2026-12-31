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
  var MISSING_HINTS = {
    skip: "Its weight is shared among the criteria the company does have. A company with no P/E is neither cheap nor dear.",
    middle: "It is read as an average company on that criterion.",
    worst: "It is read as the worst company on that criterion. A loss-maker with no P/E ranks last on it."
  };
  var SIDE_HINTS = {
    long: "The top of the list is what the screen likes.",
    short: "The top of the list is what the screen distrusts most. Colours and the year-ago test are read that way round."
  };
  var OPS = { ">=": "at least", "<=": "at most", ">": "more than", "<": "less than", "between": "between" };
  /* Offered under Columns: things read across a list that seldom belong in a score. */
  var CONTEXT = ["market_cap", "return_1m", "return_3m", "return_12m", "from_52w_high", "dollar_volume", "short_interest",
    "days_to_cover", "short_interest_change", "next_report_days"];
  var CHART = "price_chart";
  var MAX_WEIGHT = 100;

  var D = null, ctx = null, version = null, token = null, seq = 0, floor = 0;
  var S = null, base = null, baseline = {}, res = null, sel = null, tab = "rank";
  var trs = {}, SECTORS = [], screens = [], custom = [], lastFlash = null, syncTimer = null;
  var ROW = 36, later = null, rowTimer = 0, rowFrame = 0, anTimer = 0, anStale = false, dragFrame = 0;
  var segs = {}, an = null, sortBy = null, find = "", shown = [], panelMode = "company", why = "", only = false;
  var list = readList();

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
  function act(action) { clearTimeout(syncTimer); syncTimer = null; remember(); report(action); }
  /* An edit is reported a moment after it is made. Leaving the page
     inside that moment must not lose it. */
  function flush() { remember(); if (syncTimer) { clearTimeout(syncTimer); syncTimer = null; report(null); } }
  window.addEventListener("blur", flush); window.addEventListener("pagehide", flush);

  /* Where the reader was: which row, which tab, how far down, sorted how.
     Opening a company and coming back draws this page again from nothing,
     and it used to come back at the top with nothing selected. */
  /* One visit to the page: coming back from a company is the same
     visit, a link opened afresh is not, and must not open on somebody's
     scrolled list with a panel out. */
  function visit() {
    try { var host = window.parent; if (!host.__screenerVisit) host.__screenerVisit = Date.now() + "." + Math.random(); return host.__screenerVisit; }
    catch (e) { return ""; }
  }
  function viewKey() { return "screener.view." + visit() + "." + token; }
  function remember() {
    if (token == null || !S) return;
    try { sessionStorage.setItem(viewKey(), JSON.stringify({ name: S.name, sel: sel, tab: tab, top: $("#scroll").scrollTop, left: $("#scroll").scrollLeft, sortBy: sortBy, find: find })); } catch (e) { /* private mode */ }
  }
  function recall() {
    try {
      var v = JSON.parse(sessionStorage.getItem(viewKey()) || "null");
      return v && v.name === S.name ? v : null;
    } catch (e) { return null; }
  }
  function readList() { try { return JSON.parse(localStorage.getItem("screener.shortlist") || "{}") || {}; } catch (e) { return {}; } }
  function writeList() { try { localStorage.setItem("screener.shortlist", JSON.stringify(list)); } catch (e) { /* private mode */ } drawListCount(); }

  window.addEventListener("message", function (event) {
    var m = event.data;
    if (!m || m.type !== "streamlit:render") return;
    var a = m.args || {};
    /* The panel is several megabytes and this page is drawn again from
       nothing each time the reader comes back to it. The host window
       outlives it, so the panel is left there: coming back asks the
       app for nothing and the list is on screen at once. */
    if (!a.data && !D && a.version) { try { var kept = window.parent.__screenerPanel; if (kept && kept.version === a.version) a.data = kept.data; } catch (e) { /* another origin */ } }
    else if (a.data) { try { window.parent.__screenerPanel = { version: a.version, data: a.data }; } catch (e) { /* another origin */ } }
    if (a.data && a.version !== version) {
      D = a.data; version = a.version; ctx = Scoring.context(D);
      SECTORS = uniq(D.companies.map(function (c) { return c.s; })).sort();
      token = null;
    }
    if (!D) { act({ type: "need" }); return; }
    screens = a.screens || []; custom = a.custom || []; floor = +a.floor || 0;
    var fresh = a.token !== token, back = null;
    if (!fresh && S) drawMenu();
    if (fresh) {
      token = a.token; S = adopt(a.recipe); base = clone(S); sel = null; tab = "rank"; sortBy = null; find = "";
      var was = recall();
      if (was) { tab = was.tab || "rank"; sortBy = was.sortBy || null; find = was.find || ""; }
      $("#find").value = find;
      baseline = ranksOf(compared()); drawAll(true);
      $("#panel").classList.remove("open"); $("#main").classList.remove("open");
      back = was;
    }
    $("#app").hidden = false;
    placeSegs(false);
    if (back) {
      /* After the page is shown: a hidden list has no height to scroll. */
      if (tab !== "rank") drawTab(true, false);
      if (back.sel && D.companies.some(function (c) { return c.t === back.sel; })) select(back.sel);
      $("#scroll").scrollTop = back.top || 0; $("#scroll").scrollLeft = back.left || 0;
    }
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
      side: r.side === "short" ? "short" : "long",
      missing: MISSING_HINTS[r.missing] ? r.missing : "skip",
      columns: (r.columns || []).filter(function (c) { return c === CHART || ctx.index[c] != null; }),
      within_sector: !!r.within_sector,
      min_coverage: typeof r.min_coverage === "number" ? r.min_coverage : 2 / 3,
      sectors: (r.sectors || []).filter(function (s) { return SECTORS.indexOf(s) >= 0; }),
      picks: (r.picks || []).filter(function (p) { return ctx.index[p.criterion] != null; }).map(function (p) {
        var better = p.better || "", has = better || crit(p.criterion).better;
        /* A criterion with no direction cannot be ranked on. It is kept,
           shown, and counted for nothing until the reader says which way
           is better - instead of taking the whole ranking down with it. */
        return { criterion: p.criterion, weight: has ? Math.min(MAX_WEIGHT, +p.weight || 0) : 0, better: better }; }),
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
  /* What a rank is compared with for its arrow: the screen as opened, on
     the companies the list holds NOW. Adding a filter removes companies,
     and everyone left used to show an arrow for having moved up past
     names that were simply gone. */
  function compared() {
    var c = clone(base); c.filters = clone(S.filters); c.sectors = S.sectors.slice(); c.min_coverage = S.min_coverage;
    return c;
  }
  function group(n) { return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
  function fixed(x, d) { var t = x.toFixed(d).split("."); t[0] = group(t[0]); return t.join("."); }
  /* The same conventions as asset_screener/ui/fmt.py. */
  function fmt(x, unit) {
    if (x == null || !isFinite(x)) return "\u2014";
    var a = Math.abs(x), t;
    if (unit === "pct") t = fixed(a * 100, a > 0 && a < 0.0005 ? 2 : 1) + "%";
    else if (unit === "x") t = fixed(a, 1) + "x";
    else if (unit === "usd") t = a >= 1e12 ? "$" + fixed(a / 1e12, 2) + "T" : a >= 1e9 ? "$" + fixed(a / 1e9, 1) + "B"
      : a >= 1e6 ? "$" + fixed(a / 1e6, 1) + "M" : "$" + fixed(a, 0);
    else if (unit === "days" || unit === "count") t = fixed(a, 0);
    else if (unit === "score") t = a === Math.floor(a) ? fixed(a, 0) : fixed(a, 2);
    else t = fixed(a, 2);
    /* A minus sign, and none on a figure that rounds to nothing. */
    return x < 0 && /[1-9]/.test(t) ? "\u2212" + t : t;
  }
  function scoreText(x) { return S.method === "zscore" ? (x >= 0 ? "+" : "\u2212") + Math.abs(x).toFixed(2) : x.toFixed(1); }
  /* A standing as 0-100 whatever the method, for bars and tints. */
  function pos(part) { return part == null ? null : S.method === "zscore" ? Math.max(0, Math.min(100, 50 + part / 3 * 50)) : part; }
  /* On a short screen a high standing is the suspect end, and is not green. */
  function hue(high) { return (S.side === "short") !== high ? "good" : "bad"; }
  function tone(part) {
    var p = pos(part); if (p == null) return "";
    return "--tone:var(--" + hue(p >= 50) + ");--a:" + (Math.abs(p - 50) / 50 * 0.3).toFixed(3);
  }
  function toast(text, kind) {
    var el = $("#toast"); el.textContent = text; el.className = "toast show" + (kind === "error" ? " error" : "");
    clearTimeout(toast.t); toast.t = setTimeout(function () { el.className = "toast"; }, 3200);
  }
  function copy(text, said) {
    var done = function () { toast(said); };
    var old = function () {
      var t = document.createElement("textarea"); t.value = text; t.style.position = "fixed"; t.style.opacity = "0";
      document.body.appendChild(t); t.select();
      try { document.execCommand("copy"); done(); } catch (e) { toast("Copying is blocked here. Use Export CSV.", "error"); }
      t.remove();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, old); else old();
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

  seg("#within", function (v) { S.within_sector = v === "1"; update(); changed(); });
  seg("#combine", function (v) { S.combine = v; update(); changed(); });
  seg("#method", function (v) {
    S.method = v;
    if (v === "zscore" && S.combine === "geometric") { S.combine = "average"; setSeg("#combine", "average", true); }
    drawMethod(); update(); changed();
  });
  seg("#missing", function (v) { S.missing = v; drawMethod(); update(); changed(); });
  seg("#side", function (v) { S.side = v; drawMethod(); drawRail(); update(true); changed(); });

  function drawMethod() {
    setSeg("#within", S.within_sector ? "1" : "0"); setSeg("#combine", S.combine); setSeg("#method", S.method);
    setSeg("#missing", S.missing); setSeg("#side", S.side);
    $('#combine [data-v="geometric"]').disabled = S.method === "zscore";
    $("#cover").value = Math.round(S.min_coverage * 100);
    $("#method-hint").textContent = METHOD_HINTS[S.method];
    $("#missing-hint").textContent = MISSING_HINTS[S.missing];
    $("#side-hint").textContent = SIDE_HINTS[S.side];
    $("#key-lo").textContent = S.side === "short" ? "More suspect" : "Worse";
    $("#key-hi").textContent = S.side === "short" ? "Less suspect than the group" : "Better than the group";
    $("#key").classList.toggle("short", S.side === "short");
    var notes = [];
    if (S.side === "short") notes.push("short screen");
    if (S.method === "zscore") notes.push("z-score");
    if (S.missing !== "skip") notes.push("missing as " + S.missing);
    if (Math.round(S.min_coverage * 100) !== 67) notes.push(Math.round(S.min_coverage * 100) + "% data");
    $("#more-sum").textContent = notes.join(" \u00b7 ");
  }
  function drawSectors() {
    $("#sec-chips").innerHTML = '<button class="chip all" aria-pressed="' + !S.sectors.length + '" data-s="">All</button>' + SECTORS.map(function (s) {
      return '<button class="chip" aria-pressed="' + (S.sectors.indexOf(s) >= 0) + '" data-s="' + esc(s) + '">' + esc(s) + "</button>"; }).join("");
    $("#sec-sum").textContent = !S.sectors.length ? "All " + SECTORS.length + " sectors"
      : S.sectors.length === 1 ? S.sectors[0] : S.sectors.length + " of " + SECTORS.length + " sectors";
  }
  function dirLabel(p) {
    var d = dirOf(p), short = S.side === "short";
    return d === "lower" ? "\u2193 Lower is " + (short ? "more suspect" : "better") : d === "higher" ? "\u2191 Higher is " + (short ? "more suspect" : "better") : "Choose: higher or lower?";
  }
  function drawRail() {
    $("#crits").innerHTML = S.picks.map(function (p, k) {
      var c = crit(p.criterion), w = Math.min(p.weight, MAX_WEIGHT), ask = !dirOf(p);
      return '<div class="crit" data-c="' + esc(c.id) + '"><div class="row1"><span class="name" title="' + esc(c.description || c.label) + '">' + esc(c.label) + "</span>" +
        '<input type="number" min="0" max="' + MAX_WEIGHT + '" step="1" value="' + p.weight + '" data-k="' + k + '" aria-label="Weight for ' + esc(c.label) + '"' + (ask ? " disabled" : "") + "></div>" +
        '<input type="range" min="0" max="' + MAX_WEIGHT + '" step="1" value="' + w + '" data-k="' + k + '" style="--p:' + w + '%" aria-label="Weight for ' + esc(c.label) + '" tabindex="-1"' + (ask ? " disabled" : "") + ">" +
        '<div class="row3"><button class="dir' + (ask ? " ask" : "") + '" data-k="' + k + '" title="Switch which way is ' + (S.side === "short" ? "more suspect" : "better") + '">' + dirLabel(p) + "</button>" +
        '<span class="share"></span><button class="rm" data-k="' + k + '" aria-label="Remove ' + esc(c.label) + '" title="Remove">\u2715</button></div></div>';
    }).join("") || '<p class="hint">No criteria yet. Add one below.</p>';
    drawHead();
  }
  /* The criteria shown beside the ranking without counting in it. */
  function extras() { return S.columns.filter(function (c) { return c !== CHART && !S.picks.some(function (p) { return p.criterion === c; }); }); }
  function arrow(key) { return sortBy && sortBy.k === key ? '<i class="srt ' + (sortBy.dir > 0 ? "up" : "dn") + '"></i>' : ""; }
  function drawHead() {
    var th = function (key, cls, inner, title) {
      return '<th class="' + cls + (sortBy && sortBy.k === key ? " on" : "") + '" data-sort="' + esc(key) + '"' + (title ? ' title="' + esc(title) + '"' : "") + ' tabindex="0" role="button">' + inner + "</th>"; };
    $("#thead").innerHTML = th("rank", "num rk", '<span class="h">#' + arrow("rank") + "</span>", "Sort by rank") + '<th class="dl"></th><th class="st"></th>' +
      th("name", "nm", '<span class="h">Company' + arrow("name") + "</span>", "Sort by ticker") +
      th("sector", "sec", '<span class="h">Sector' + arrow("sector") + "</span>", "Sort by sector") +
      th("score", "num sc", '<span class="h">Score' + arrow("score") + "</span>", "Sort by score") +
      '<th class="num cv" title="Criteria with a figure, of those that apply to the company"><span class="h">Data</span></th>' +
      (S.columns.indexOf(CHART) >= 0 ? '<th class="ch"><span class="h">Price, one year</span></th>' : "") +
      S.picks.map(function (p) { var c = crit(p.criterion);
        return th("c:" + c.id, "num c", '<span class="h">' + esc(c.label) + arrow("c:" + c.id) + '</span><span class="w"></span>', c.description || c.label).replace("<th ", '<th data-c="' + esc(c.id) + '" '); }).join("") +
      extras().map(function (id) { var c = crit(id);
        return th("c:" + c.id, "num c x", '<span class="h">' + esc(c.label) + arrow("c:" + c.id) + '</span><span class="w">shown</span>', c.description || c.label).replace("<th ", '<th data-c="' + esc(c.id) + '" '); }).join("") +
      '<th class="fill"></th>';
    trs = {}; $("#tbody").innerHTML = "";
  }
  function drawFilters() {
    $("#filters").innerHTML = S.filters.map(function (f, k) {
      var c = crit(f.criterion), t = esc(c.label) + " " + OPS[f.op] + " " + fmt(f.value, c.unit) + (f.op === "between" && f.upper != null ? " and " + fmt(f.upper, c.unit) : "");
      return '<div class="flt"><span>' + t + '</span><button data-k="' + k + '" aria-label="Remove filter">\u2715</button></div>'; }).join("");
    var by = {}; D.crit.forEach(function (c) { (by[c.family] = by[c.family] || []).push(c); });
    var held = $("#f-crit").value || (ctx.index.market_cap != null ? "market_cap" : "");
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
  function drawCols() {
    var have = {}; S.columns.forEach(function (c) { have[c] = 1; });
    $("#cols-menu").innerHTML = '<div class="fam label">Show beside the ranking</div>' +
      (D.spark ? '<button role="menuitemcheckbox" aria-checked="' + !!have[CHART] + '" data-col="' + CHART + '">Price, one year</button>' : "") +
      CONTEXT.filter(function (id) { return ctx.index[id] != null; }).map(function (id) {
        var inScreen = S.picks.some(function (p) { return p.criterion === id; });
        return '<button role="menuitemcheckbox" aria-checked="' + (!!have[id] || inScreen) + '" data-col="' + esc(id) + '"' + (inScreen ? " disabled" : "") + ">" + esc(crit(id).label) + (inScreen ? "<small>in the screen</small>" : "") + "</button>"; }).join("") +
      '<p class="hint">Shown, not scored. Any other criterion can be shown the same way: add it on the left and set its weight to 0.</p>';
  }
  function drawListCount() {
    var n = Object.keys(list).length; $("#short-n").textContent = n ? n : "";
    $("#only").hidden = !n && !only; $("#only").setAttribute("aria-pressed", only);
  }
  function drawAll(instant) {
    $("#name").value = S.name; drawSectors(); drawRail(); drawFilters(); drawMethod(); drawMenu(); drawCols(); drawListCount(); update(instant);
  }

  // ------------------------------------------------------------- ranking
  function spark(i) {
    var pts = D.spark && D.spark[i]; if (!pts || pts.length < 2) return "";
    var lo = Math.min.apply(null, pts), hi = Math.max.apply(null, pts), W = 84, H = 20, span = hi - lo || 1;
    var d = pts.map(function (v, k) { return (k / (pts.length - 1) * W).toFixed(1) + "," + (H - 1 - (v - lo) / span * (H - 2)).toFixed(1); }).join(" ");
    return '<svg class="spark ' + (pts[pts.length - 1] >= pts[0] ? "up" : "dn") + '" viewBox="0 0 ' + W + " " + H + '" width="' + W + '" height="' + H + '" aria-hidden="true"><polyline points="' + d + '"/></svg>';
  }
  /* Why a blank is blank. A dash alone cannot tell "its earnings fell"
     from "it pays no dividend" from "the data does not reach". */
  function whyBlank(ci, i) {
    if (ctx.na[ci][i]) return "Does not describe this kind of company";
    var w = D.why, at = w && w.at[ci] ? w.at[ci][i] : null;
    return at == null ? "" : w.text[at];
  }
  function cell(id, i, part, counted) {
    var ci = ctx.index[id], v = D.V[ci][i];
    if (v == null) return '<td class="num c na" data-c="' + esc(id) + '" title="' + esc(whyBlank(ci, i)) + '"><span>' + (ctx.na[ci][i] ? "n/a" : "\u2014") + "</span></td>";
    return '<td class="num c" data-c="' + esc(id) + '" style="' + (counted ? tone(part) : "") + '"><span>' + fmt(v, D.crit[ci].unit) + "</span></td>";
  }
  function rowHtml(r, dirty) {
    var c = D.companies[r.i], was = baseline[r.t], d = was == null ? null : was - r.rank;
    var dl = !dirty ? "" : d == null ? "new" : d > 0 ? "\u25b2" + d : d < 0 ? "\u25bc" + (-d) : "";
    var bar = S.method === "percentile" ? '<i><u style="width:' + r.score.toFixed(1) + '%"></u></i>' : "";
    var cells = S.picks.map(function (p, k) { return cell(p.criterion, r.i, r.all[k], p.weight > 0); }).join("") +
      extras().map(function (id) { return cell(id, r.i, null, false); }).join("");
    var cover = r.have < r.applies ? '<span title="A figure for ' + r.have + " of the " + r.applies + ' criteria that apply to this company">' + r.have + "/" + r.applies + "</span>" : "";
    return '<td class="rk">' + r.rank + '</td><td class="dl ' + (d > 0 ? "up" : d < 0 ? "dn" : "") + '">' + dl + "</td>" +
      '<td class="st"><button class="star' + (list[r.t] ? " on" : "") + '" data-star="' + esc(r.t) + '" aria-pressed="' + !!list[r.t] + '" aria-label="Shortlist ' + esc(r.t) + '" title="' + (list[r.t] ? "On the shortlist" : "Add to the shortlist") + '"></button></td>' +
      '<td class="nm" title="' + esc(c.n) + '"><b>' + esc(c.t) + "</b><span>" + esc(c.n) + "</span></td>" +
      '<td class="sec">' + esc(c.s) + '</td><td class="num sc"><b>' + scoreText(r.score) + "</b>" + bar + '</td><td class="num cv">' + cover + "</td>" +
      (S.columns.indexOf(CHART) >= 0 ? '<td class="ch">' + spark(r.i) + "</td>" : "") + cells + '<td class="fill"></td>';
  }
  /* The rows as shown: found, then sorted. The rank in the first column
     stays the screen's own, however the list is ordered. */
  function display(rows) {
    var q = find.trim().toLowerCase(), out = rows;
    /* A shortlist is a coverage list too: every screen, on my names only. */
    if (only) out = out.filter(function (r) { return !!list[r.t]; });
    if (q) out = out.filter(function (r) { var c = D.companies[r.i]; return c.t.toLowerCase().indexOf(q) === 0 || c.n.toLowerCase().indexOf(q) >= 0; });
    if (!sortBy || sortBy.k === "rank" && sortBy.dir > 0) return out;
    var k = sortBy.k, dir = sortBy.dir, key;
    if (k === "rank") key = function (r) { return r.rank; };
    else if (k === "score") key = function (r) { return -r.score; };
    else if (k === "name") key = function (r) { return r.t; };
    else if (k === "sector") key = function (r) { return D.companies[r.i].s; };
    else { var ci = ctx.index[k.slice(2)]; if (ci == null) return out; key = function (r) { return D.V[ci][r.i]; }; }
    return out.slice().sort(function (a, b) {
      var x = key(a), y = key(b);
      if (x == null || y == null) return x == null && y == null ? a.rank - b.rank : x == null ? 1 : -1;   // no figure: always last
      return (x < y ? -1 : x > y ? 1 : 0) * dir || a.rank - b.rank; });
  }
  function update(instant) {
    res = Scoring.score(ctx, S);
    var rows = res.rows || [], total = 0, dirty = !same(S, base);
    S.picks.forEach(function (p) { total += p.weight; });
    baseline = dirty ? ranksOf(compared()) : {};
    // every pick's standing for every ranked company, weighted or not
    var norms = S.picks.map(function (p) {
      var d = dirOf(p); if (!d) return null;
      return { base: Scoring.normalised(ctx, ctx.index[p.criterion], S.within_sector, S.method), flip: d !== "higher", ci: ctx.index[p.criterion], w: p.weight }; });
    rows.forEach(function (r) {
      r.have = 0; r.applies = 0;
      r.all = norms.map(function (n) {
        if (!n || ctx.na[n.ci][r.i]) return null; var v = n.base[r.i];
        if (n.w > 0) { r.applies++; if (v != null) r.have++; }
        return v == null ? null : n.flip ? (S.method === "percentile" ? 100 - v : -v) : v; }); });

    [].forEach.call(document.querySelectorAll(".crit"), function (el, k) {
      var p = S.picks[k]; el.classList.toggle("off", !(p.weight > 0));
      el.querySelector(".share").innerHTML = !dirOf(p) ? "shown, not counted" : p.weight > 0 && total ? Math.round(p.weight / total * 100) + "%<span> of score</span>" : "shown, not counted"; });
    [].forEach.call(document.querySelectorAll("#thead th[data-c]"), function (th) {
      var p = S.picks.filter(function (x) { return x.criterion === th.dataset.c; })[0]; if (!p) return;
      var d = dirOf(p);
      th.querySelector(".w").textContent = (p.weight > 0 && total ? Math.round(p.weight / total * 100) + "%" : "shown") + (d === "lower" ? " \u2193" : d === "higher" ? " \u2191" : ""); });
    /* Weights are shares: 50 and 50 is the same screen as 10 and 10.
       Said only when they do not already add to 100. */
    $("#w-total").textContent = ""; 
    $("#w-note").textContent = S.picks.length > 1 && total && Math.round(total) !== 100 ? "Weights are read as shares of their total, " + (+total.toFixed(2)) + "." : "";
    $("#w-note").hidden = !$("#w-note").textContent;
    var pool = S.sectors.length ? D.companies.filter(function (c) { return S.sectors.indexOf(c.s) >= 0; }).length : D.companies.length;
    $("#u-count").textContent = group(pool) + " companies";
    $("#combine-hint").textContent = HINTS[S.combine];
    $("#reset").disabled = !dirty;
    $("#csv").disabled = !rows.length; $("#copy").disabled = !rows.length;
    var n = S.picks.filter(function (p) { return p.weight > 0; }).length, out = (res.excluded || []).length;
    $("#sum").innerHTML = res.error ? "" : "<b>" + group(rows.length) + "</b> of <b>" + group(res.compared) + "</b> companies ranked on <b>" + n + (n === 1 ? " criterion" : " criteria") +
      "</b>, each compared with <b>" + (S.within_sector ? "its own sector" : "everyone") + "</b> and combined by <b>" +
      (S.combine === "average" ? "weighted average" : S.combine === "geometric" ? "geometric mean" : "weakest criterion") + "</b>." +
      (S.side === "short" ? " A short screen: <b>the most suspect come first</b>." : "");
    /* The Analysis tab is a fifth of a second of arithmetic. It was
       done on every step of a slider, behind a table that was not
       showing it. Now: at once when it is the tab on screen, and
       otherwise when the hand has stopped. */
    clearTimeout(anTimer); anStale = true;
    if (tab === "an" || (sel && panelMode === "company")) analyse(); else anTimer = setTimeout(analyse, 250);
    $("#tab-rank span").textContent = res.error ? "" : group(rows.length);
    $("#tab-out span").textContent = res.error ? "" : group(out);
    drawTab(instant, dirty);
    if (sel && panelMode === "company") drawPanel();
  }
  function analyse() {
    clearTimeout(anTimer); if (!anStale) return; anStale = false;
    an = Analysis.build(ctx, S, res);
    var line = AnalysisView.tease(an);
    $("#tease").hidden = !line || tab === "an"; $("#tease").textContent = line; $("#tease").title = line;
    $("#tab-an").disabled = !an;
    if (!an && tab === "an") { tab = "rank"; drawTab(true, !same(S, base)); }
  }
  /* Rows below the window are drawn once the list has stopped changing.
     Laying out every row of a 360-row table took a quarter of a second,
     and Safari twice that, on each step of a slider, each letter typed
     in the search and each sort; the eye is on the forty at the top. */
  function fillRows() {
    var todo = later; if (!todo) return;
    var frag = document.createDocumentFragment();
    todo.rows.splice(0, 120).forEach(function (r) { frag.appendChild(rowEl(r, todo.dirty)); });
    $("#tbody").appendChild(frag);
    if (todo.rows.length) rowFrame = requestAnimationFrame(fillRows); else later = null;
  }
  function finishRows() {
    clearTimeout(rowTimer); cancelAnimationFrame(rowFrame);
    while (later) fillRows();
    cancelAnimationFrame(rowFrame);
  }
  function rowEl(r, dirty) {
    var tr = trs[r.t]; if (!tr) { tr = document.createElement("tr"); tr.dataset.t = r.t; trs[r.t] = tr; }
    tr.innerHTML = rowHtml(r, dirty); tr.className = r.t === sel ? "sel" : ""; return tr;
  }
  function drawTab(instant, dirty) {
    clearTimeout(rowTimer); cancelAnimationFrame(rowFrame); later = null;
    var rows = res.rows || [];
    $("#tab-rank").setAttribute("aria-selected", tab === "rank"); $("#tab-out").setAttribute("aria-selected", tab === "out");
    $("#tab-an").setAttribute("aria-selected", tab === "an"); $("#tease").hidden = tab === "an" || !an;
    var blank = $("#blank");
    $("#an").hidden = tab !== "an" || !an;
    $("#tools").hidden = tab !== "rank";
    if (res.error || (tab !== "out" && !rows.length)) {
      $("#rank").hidden = true; $("#out").hidden = true; blank.hidden = false;
      var none = !S.picks.some(function (p) { return p.weight > 0; });
      blank.innerHTML = "<h3>" + (none ? (S.picks.length ? "Nothing is counted yet" : "Start with one criterion") : res.error ? "Not ranked yet" : "Nothing to rank") + "</h3><p>" +
        esc(none ? (S.picks.length ? "Every criterion on the left has a weight of 0 or no direction. Give one a weight, or say which way is better, and the companies are ranked on it."
            : "Add a criterion on the left and every company is ranked on it. Add more and set how much each one counts.")
          : res.error ? res.error : "No company passes the filters with enough data for this screen.") + "</p>";
      return;
    }
    blank.hidden = true; $("#rank").hidden = tab !== "rank"; $("#out").hidden = tab !== "out";
    if (tab === "an") { drawAnalysis(); return; }
    if (tab === "out") {
      $("#obody").innerHTML = res.excluded.map(function (e) { var c = D.companies[e[0]];
        return '<tr data-t="' + esc(c.t) + '"' + (c.t === sel ? ' class="sel"' : "") + '><td class="nm"><b>' + esc(c.t) + "</b><span>" + esc(c.n) + '</span></td><td class="sec">' + esc(c.s) + "</td><td>" + esc(/^Data for only 0% /.test(e[1]) ? "No figure for any criterion on this screen" : e[1]) + "</td></tr>"; }).join("") ||
        '<tr><td colspan="3">Every company is ranked.</td></tr>';
      return;
    }
    shown = display(rows);
    var body = $("#tbody"), first = {};
    var still = instant || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!still) for (var t in trs) if (trs[t].isConnected) first[t] = trs[t].getBoundingClientRect().top;
    var frag = document.createDocumentFragment(), keep = {};
    var sc = $("#scroll"), now = Math.max(40, Math.ceil((sc.scrollTop + sc.clientHeight) / ROW) + 12);
    shown.forEach(function (r, k) { keep[r.t] = 1; if (k < now) frag.appendChild(rowEl(r, dirty)); });
    if (shown.length > now) { later = { rows: shown.slice(now), dirty: dirty }; rowTimer = setTimeout(fillRows, 140); }
    if (!shown.length) { var none2 = document.createElement("tr"); none2.innerHTML = '<td class="none" colspan="99">' +
      (only && !find.trim() ? "None of the companies on your shortlist is ranked on this screen." : "No company in the list matches \u201c" + esc(find.trim()) + "\u201d.") + "</td>"; frag.appendChild(none2); }
    body.replaceChildren(frag);
    for (var k in trs) if (!keep[k]) delete trs[k];
    if (still) return;
    var vh = window.innerHeight;
    shown.slice(0, now).forEach(function (r) {
      var a = first[r.t]; if (a == null) return; var tr = trs[r.t], b = tr.getBoundingClientRect().top;
      if (Math.abs(a - b) > 0.5 && ((b < vh + 200 && b > -200) || (a < vh + 200 && a > -200)))
        tr.animate([{ transform: "translateY(" + (a - b) + "px)" }, { transform: "none" }], { duration: 300, easing: "cubic-bezier(.22,1,.36,1)" }); });
  }
  function listButton(t) {
    return '<div class="keep"><input id="why" type="text" maxlength="140" placeholder="Why it is worth a look" value="' + esc(list[t] ? list[t].why : why) + '" aria-label="Why this company is on the shortlist">' +
      '<button class="btn small' + (list[t] ? " on" : "") + '" data-keep="' + esc(t) + '">' + (list[t] ? "On the shortlist" : "Add to shortlist") + "</button></div>";
  }
  function drawPanel() {
    panelMode = "company";
    analyse();
    var el = $("#panel"), r = (res.rows || []).filter(function (x) { return x.t === sel; })[0];
    var company = D.companies.filter(function (c) { return c.t === sel; })[0];
    var open = '<button class="btn go" data-open="' + esc(sel) + '">Open full profile</button>';
    if (!r) {
      var not = (res.excluded || []).filter(function (e) { return D.companies[e[0]].t === sel; })[0];
      el.innerHTML = '<button class="x" aria-label="Close">\u2715</button><span class="label">' + esc(sel) + "</span><h3>" + esc(company ? company.n : sel) +
        '</h3><p class="note">Not ranked on this screen. ' + esc(not ? not[1] + "." : "") + "</p>" + listButton(sel) + open;
      return;
    }
    var avg = S.combine === "average", active = S.picks.map(function (p, k) { return p.weight > 0 ? r.all[k] : null; }).filter(function (v) { return v != null; });
    var low = Math.min.apply(null, active), short = S.side === "short";
    el.innerHTML = '<button class="x" aria-label="Close">\u2715</button><span class="label">' + esc(company.t) + " \u00b7 " + esc(company.s) + "</span><h3>" + esc(company.n) + "</h3>" +
      '<div class="big"><b>' + scoreText(r.score) + "</b><span>Ranked " + r.rank + " of " + res.rows.length + (short ? ", most suspect first" : "") + "</span></div>" +
      (r.coverage < 0.9995 ? '<p class="note">Scored on ' + Math.round(r.coverage * 100) + "% of the screen by weight. " +
        (S.missing === "skip" ? "The rest has no figure for this company, so the points below are out of what it does have and can exceed a criterion\u2019s share." : "The rest has no figure and is read as the " + S.missing + " of the group.") + "</p>" : "") +
      listButton(sel) +
      '<h4><span class="label">What drives the score</span><span class="label">' + (avg ? "Points" : "Standing") + "</span></h4>" +
      S.picks.map(function (p, k) {
        var ci = ctx.index[p.criterion], part = r.all[k], v = D.V[ci][r.i], used = p.weight > 0 && part != null, at = pos(part);
        var right = !used ? "not counted" : avg ? (S.method === "zscore" ? scoreText(p.weight * part / (r.covered + r.filled)) : "+" + (p.weight * part / (r.covered + r.filled)).toFixed(1))
          : (S.combine === "weakest" && part === low ? "weakest" : "");
        return '<div class="drv" data-c="' + esc(p.criterion) + '"><div class="a"><span>' + esc(D.crit[ci].label) + "</span><b>" +
          (v == null ? (ctx.na[ci][r.i] ? "n/a" : "\u2014") : fmt(v, D.crit[ci].unit)) + "</b></div>" +
          (v == null && whyBlank(ci, r.i) ? '<div class="b why"><span>' + esc(whyBlank(ci, r.i)) + "</span></div></div>" :
          '<div class="b"><span>' + (part == null ? "\u2014" : S.method === "zscore" ? scoreText(part) : part.toFixed(0) + "%") + '</span><span class="bar"><u style="width:' + (at == null ? 0 : at) +
          "%;--tone:var(--" + hue((at == null ? 0 : at) >= 50) + ')"></u></span><span>' + right + "</span></div></div>"); }).join("") +
      '<p class="note">' + (S.method === "zscore" ? "The number beside each bar is how far the company sits from the average of " : "The percentage beside each bar is the share of ") +
      (S.within_sector ? "its sector" : "all companies") + (S.method === "zscore" ? ", in standard deviations." : (short ? " it is more suspect than on that criterion." : " it beats on that criterion, whichever way is better.")) + " The tick marks the middle.</p>" +
      AnalysisView.dossier(an, { D: D, S: S, res: res, ctx: ctx, fmt: fmt }, r) + open;
  }
  function drawList() {
    panelMode = "list";
    var el = $("#panel"), names = Object.keys(list).sort(function (a, b) { return list[a].at - list[b].at; });
    el.innerHTML = '<button class="x" aria-label="Close">\u2715</button><span class="label">Kept in this browser</span><h3>Shortlist</h3>' +
      (names.length ? '<div class="acts2"><button class="btn small" data-list="copy">Copy tickers</button><button class="btn small" data-list="csv">Download</button><button class="btn small" data-list="clear">Clear</button></div>' +
        names.map(function (t) { var x = list[t];
          return '<div class="kept"><button class="who" data-pick="' + esc(t) + '"><b>' + esc(t) + "</b><span>" + esc(x.name || "") + '</span></button><button class="rm2" data-drop="' + esc(t) + '" aria-label="Remove ' + esc(t) + '">\u2715</button>' +
            "<p>" + esc(x.why || "No reason written.") + "</p><small>" + esc(x.screen || "") + (x.rank ? ", ranked " + x.rank : "") + "</small></div>"; }).join("")
        : '<p class="note">Nothing kept yet. Star a row, or open a company and write why it is worth a look. The list stays in this browser across screens.</p>');
  }
  function keep(t, reason) {
    var c = D.companies.filter(function (x) { return x.t === t; })[0], r = (res.rows || []).filter(function (x) { return x.t === t; })[0];
    list[t] = { why: (reason || "").trim(), name: c ? c.n : "", screen: S.name, rank: r ? r.rank : null, at: list[t] ? list[t].at : Date.now() };
    writeList();
  }
  function drop(t) { delete list[t]; writeList(); }
  function restar() { [].forEach.call(document.querySelectorAll(".star"), function (b) { var on = !!list[b.dataset.star]; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); }); }
  function select(t, scroll) {
    sel = t; for (var k in trs) trs[k].className = k === t ? "sel" : "";
    [].forEach.call(document.querySelectorAll("#obody tr"), function (tr) { tr.className = tr.dataset.t === t ? "sel" : ""; });
    $("#main").classList.toggle("open", !!t); $("#panel").classList.toggle("open", !!t);
    if (t) { drawPanel(); if (scroll) { finishRows(); if (trs[t]) trs[t].scrollIntoView({ block: "nearest" }); } }
    if (!t) why = "";
    if (tab === "an") drawAnalysis();
  }
  function openList() { sel = null; for (var k in trs) trs[k].className = ""; drawList(); $("#main").classList.add("open"); $("#panel").classList.add("open"); }
  function drawAnalysis() {
    AnalysisView.draw($("#an"), an, { D: D, S: S, res: res, sel: sel, pos: pos, scoreText: scoreText, fmt: fmt });
  }
  function show(name) { tab = name; if (name === "an") analyse(); drawTab(true, !same(S, base)); $("#scroll").scrollTop = 0; }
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
    var raw = parseFloat(e.target.value), w = isFinite(raw) ? Math.max(0, Math.min(MAX_WEIGHT, raw)) : 0;
    S.picks[k].weight = w;
    var box = e.target.closest(".crit"), num = box.querySelector("[type=number]"), rng = box.querySelector("[type=range]");
    if (e.target !== num || raw !== w) num.value = w;
    rng.value = w; rng.style.setProperty("--p", w + "%");
    /* A dragged slider reports faster than the screen redraws. One
       ranking a frame, of the weights as they stand at that frame. */
    if (!dragFrame) dragFrame = requestAnimationFrame(function () { dragFrame = 0; update(); });
    changed();
  });
  $("#crits").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return; var k = +b.dataset.k;
    if (b.classList.contains("dir")) {
      var had = dirOf(S.picks[k]);
      S.picks[k].better = had === "higher" ? "lower" : "higher";
      if (!had) { S.picks[k].weight = 10; drawRail(); update(true); }
      else { b.textContent = dirLabel(S.picks[k]); update(); }
      changed();
    } else if (b.classList.contains("rm")) { S.picks.splice(k, 1); drawRail(); drawCols(); update(true); changed(); }
  });
  document.addEventListener("mouseover", function (e) { var el = e.target.closest && e.target.closest("[data-c]"); highlight(el ? el.dataset.c : null); });
  /* From "all", a click means "only this one": that is what someone
     opening the list wants, and it used to take ten clicks to get there. */
  $("#sec-chips").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return; var s = b.dataset.s;
    if (!s) S.sectors = [];
    else if (!S.sectors.length) S.sectors = [s];
    else {
      var cur = S.sectors.indexOf(s) >= 0 ? S.sectors.filter(function (x) { return x !== s; }) : S.sectors.concat([s]);
      S.sectors = cur.length === SECTORS.length ? [] : SECTORS.filter(function (x) { return cur.indexOf(x) >= 0; });
    }
    drawSectors(); update(); changed();
  });
  $("#cover").addEventListener("change", function (e) {
    var v = Math.max(10, Math.min(100, Math.round(+e.target.value || 67)));
    S.min_coverage = v === 67 ? 2 / 3 : v / 100; drawMethod(); update(); changed();
  });
  $("#more").addEventListener("toggle", function () { placeSegs(false); });
  $("#f-crit").addEventListener("change", unitHint); $("#f-op").addEventListener("change", unitHint);
  function addFilter() {
    var c = crit($("#f-crit").value), op = $("#f-op").value, a = parseFloat($("#f-a").value), b = parseFloat($("#f-b").value);
    if (!c || !isFinite(a) || (op === "between" && !isFinite(b))) { toast("Type a number for the filter.", "error"); return; }
    var scale = c.unit === "pct" ? 0.01 : c.unit === "usd" ? 1e9 : 1;
    if (op === "between" && b < a) { var t = a; a = b; b = t; }
    S.filters.push({ criterion: c.id, op: op, value: a * scale, upper: op === "between" ? b * scale : null });
    $("#f-a").value = ""; $("#f-b").value = ""; drawFilters(); drawMethod(); update(); changed();
  }
  $("#f-add").addEventListener("click", addFilter);
  ["#f-a", "#f-b"].forEach(function (id) { $(id).addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); addFilter(); } }); });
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
      if (!q.every(function (w) { return hay.indexOf(w) >= 0; })) return;
      /* A word found in the name comes before one found only in the family. */
      var near = q.length && q.every(function (w) { return c.label.toLowerCase().indexOf(w) >= 0; });
      (by[c.family] = by[c.family] || []).push({ c: c, near: near }); });
    var fams = Object.keys(by), menu = $("#add-menu");
    if (q.length) fams.sort(function (a, b) {
      var x = by[a].some(function (i) { return i.near; }), y = by[b].some(function (i) { return i.near; }); return x === y ? 0 : x ? -1 : 1; });
    menu.innerHTML = fams.length ? fams.map(function (f) {
      var items = by[f].slice().sort(function (a, b) { return a.near === b.near ? 0 : a.near ? -1 : 1; });
      return '<div class="fam label">' + esc(f) + "</div>" + items.map(function (i) {
        return '<button role="option" data-id="' + esc(i.c.id) + '" title="' + esc(i.c.description) + '">' + esc(i.c.label) + "</button>"; }).join(""); }).join("")
      : '<div class="none">Nothing matches \u201c' + esc($("#add").value.trim()) + "\u201d.</div>";
    var firstBtn = menu.querySelector("button"); if (firstBtn) firstBtn.classList.add("on");
    /* Open upward where there is no room below. */
    var box = $("#add").getBoundingClientRect(), below = window.innerHeight - box.bottom - 12;
    menu.classList.toggle("up", below < 220 && box.top > below);
    menu.style.maxHeight = Math.max(160, Math.min(340, (menu.classList.contains("up") ? box.top : below) - 8)) + "px";
    menu.classList.add("open"); $("#add").setAttribute("aria-expanded", "true");
  }
  function closeAdd() { $("#add-menu").classList.remove("open"); $("#add-menu").innerHTML = ""; $("#add").setAttribute("aria-expanded", "false"); }
  function addPick(id) {
    if (S.picks.some(function (p) { return p.criterion === id; })) { $("#add").value = ""; closeAdd(); return; }
    var ranked = !!crit(id).better;
    S.picks.push({ criterion: id, weight: ranked ? 10 : 0, better: "" }); $("#add").value = ""; closeAdd(); drawRail(); drawCols(); update(true); changed();
    if (!ranked) toast(crit(id).label + " is shown as a column. Say which way is better to rank on it.");
    var el = document.querySelector('.crit[data-c="' + id + '"]'); if (el) el.scrollIntoView({ block: "nearest" });
  }
  $("#add").addEventListener("focus", addMenu); $("#add").addEventListener("input", addMenu);
  /* Adding from the list leaves the box focused, so a second click on it
     is not a focus. The click itself has to open the list. */
  $("#add").addEventListener("click", function () { if (!$("#add-menu").classList.contains("open")) addMenu(); });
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

  function closeMenus() {
    $("#screen-menu").classList.remove("open"); $("#screens").setAttribute("aria-expanded", "false");
    $("#cols-menu").classList.remove("open"); $("#cols").setAttribute("aria-expanded", "false");
  }
  $("#screens").addEventListener("click", function (e) {
    e.stopPropagation(); var was = $("#screen-menu").classList.contains("open"); closeMenus();
    $("#screen-menu").classList.toggle("open", !was); $("#screens").setAttribute("aria-expanded", !was);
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
  $("#cols").addEventListener("click", function (e) {
    e.stopPropagation(); var was = $("#cols-menu").classList.contains("open"); closeMenus();
    $("#cols-menu").classList.toggle("open", !was); $("#cols").setAttribute("aria-expanded", !was);
  });
  $("#cols-menu").addEventListener("click", function (e) {
    e.stopPropagation(); var b = e.target.closest("button[data-col]"); if (!b || b.disabled) return;
    var id = b.dataset.col, at = S.columns.indexOf(id);
    if (at >= 0) S.columns.splice(at, 1); else S.columns.push(id);
    drawCols(); drawHead(); update(true); changed();
  });
  document.addEventListener("click", closeMenus);

  $("#tab-rank").addEventListener("click", function () { show("rank"); });
  $("#tab-out").addEventListener("click", function () { show("out"); });
  $("#tab-an").addEventListener("click", function () { show("an"); });
  $("#tease").addEventListener("click", function () { show("an"); });
  $("#find").addEventListener("input", function (e) { find = e.target.value; drawTab(true, !same(S, base)); });
  $("#only").addEventListener("click", function () { only = !only; drawListCount(); drawTab(true, !same(S, base)); });
  $("#find").addEventListener("keydown", function (e) {
    if (e.key === "Escape") { e.target.value = ""; find = ""; drawTab(true, !same(S, base)); e.target.blur(); }
    else if (e.key === "Enter" && shown.length) { select(shown[0].t, true); e.target.blur(); }
  });
  function sortOn(key) {
    /* First click: the best of that column on top. Second: the other
       end. Third: back to the screen's own order. */
    var firstDir = key === "name" || key === "sector" || key === "rank" || key === "score" ? 1 : -1;
    if (key.indexOf("c:") === 0) {
      /* "Best" is whatever this screen ranks first: the pick's own
         direction where it has one, the criterion's otherwise. */
      var id = key.slice(2), pick = S.picks.filter(function (p) { return p.criterion === id; })[0];
      var way = pick ? dirOf(pick) : (crit(id) || {}).better;
      if (way === "lower") firstDir = 1;
    }
    if (!sortBy || sortBy.k !== key) sortBy = { k: key, dir: firstDir };
    else if (sortBy.dir === firstDir) sortBy = { k: key, dir: -firstDir };
    else sortBy = null;
    if (sortBy && sortBy.k === "rank" && sortBy.dir > 0) sortBy = null;
    var left = $("#scroll").scrollLeft; drawHead(); update(true); $("#scroll").scrollLeft = left; $("#scroll").scrollTop = 0;
  }
  $("#thead").addEventListener("click", function (e) { var th = e.target.closest("th[data-sort]"); if (th) sortOn(th.dataset.sort); });
  $("#thead").addEventListener("keydown", function (e) {
    var th = e.target.closest("th[data-sort]"); if (th && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); sortOn(th.dataset.sort); } });

  // the analysis: its figures lead to their sections, its companies open
  $("#an").addEventListener("click", function (e) {
    var go = e.target.closest("[data-go]"), who = e.target.closest("[data-t]"), to = e.target.closest("[data-tab]");
    if (go) {
      var sec = document.getElementById(go.dataset.go); if (!sec) return;
      sec.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      sec.classList.remove("flash"); void sec.offsetWidth; sec.classList.add("flash");
    } else if (who) {
      /* The section a company was opened from is the reason it is
         interesting, and is offered as the shortlist note. */
      var from = who.closest(".an-sec"), q = from && from.querySelector("header .label");
      why = q ? q.textContent : "";
      select(who.dataset.t === sel ? null : who.dataset.t);
    }
    else if (to) show(to.dataset.tab);
  });
  $("#an").addEventListener("mouseover", function (e) {
    var dot = e.target.closest && e.target.closest("circle[data-tip]"), tip = $("#tip");
    if (!dot) { tip.hidden = true; return; }
    var box = dot.getBoundingClientRect();
    tip.innerHTML = "<b>" + esc(dot.dataset.tip) + "</b><span>" + esc(dot.dataset.tip2 || "") + "</span>";
    tip.hidden = false;
    var wide = tip.offsetWidth, left = Math.min(window.innerWidth - wide - 8, Math.max(8, box.left + box.width / 2 - wide / 2));
    tip.style.left = left + "px"; tip.style.top = Math.max(8, box.top - tip.offsetHeight - 8) + "px";
  });
  $("#an").addEventListener("mouseleave", function () { $("#tip").hidden = true; });
  if (window.ResizeObserver) new ResizeObserver(function () { if (tab === "an" && an) drawAnalysis(); }).observe($("#scroll"));
  $("#tbody").addEventListener("click", function (e) {
    var star = e.target.closest("[data-star]");
    if (star) { var t = star.dataset.star; if (list[t]) drop(t); else keep(t, "Ranked " + ((res.rows.filter(function (r) { return r.t === t; })[0] || {}).rank || "") + " on " + S.name); restar(); if (panelMode === "list" && $("#panel").classList.contains("open")) drawList(); else if (sel === t) drawPanel(); return; }
    var tr = e.target.closest("tr"); if (tr && tr.dataset.t) { why = ""; select(tr.dataset.t === sel ? null : tr.dataset.t); } });
  $("#obody").addEventListener("click", function (e) { var tr = e.target.closest("tr"); if (tr && tr.dataset.t) { why = ""; select(tr.dataset.t === sel ? null : tr.dataset.t); } });
  $("#panel").addEventListener("click", function (e) {
    if (e.target.closest(".x")) { if (panelMode === "list") { $("#main").classList.remove("open"); $("#panel").classList.remove("open"); panelMode = "company"; } else select(null); return; }
    var go = e.target.closest("[data-open]"); if (go) { act({ type: "company", ticker: go.dataset.open }); return; }
    var k = e.target.closest("[data-keep]");
    if (k) { var t = k.dataset.keep; if (list[t] && $("#why").value.trim() === (list[t].why || "")) drop(t); else keep(t, $("#why").value); restar(); drawPanel(); return; }
    var pick = e.target.closest("[data-pick]"); if (pick) { select(pick.dataset.pick, true); return; }
    var gone = e.target.closest("[data-drop]"); if (gone) { drop(gone.dataset.drop); restar(); drawList(); return; }
    var l = e.target.closest("[data-list]");
    if (l) {
      var names = Object.keys(list).sort(function (a, b) { return list[a].at - list[b].at; });
      if (l.dataset.list === "copy") copy(names.join(" "), names.length + " tickers copied.");
      else if (l.dataset.list === "csv") download(csvLines([["ticker", "company", "why", "screen", "rank"]].concat(names.map(function (t) { var x = list[t]; return [t, x.name, x.why, x.screen, x.rank == null ? "" : x.rank]; }))), "shortlist.csv", "text/csv");
      else if (l.dataset.list === "clear") { list = {}; writeList(); restar(); drawList(); }
    }
  });
  $("#panel").addEventListener("keydown", function (e) { if (e.target.id === "why" && e.key === "Enter") { keep(sel, e.target.value); restar(); drawPanel(); } });
  $("#short-open").addEventListener("click", openList);
  $("#copy").addEventListener("click", function () {
    var rows = tab === "rank" && shown.length ? shown : (res.rows || []);
    copy(rows.map(function (r) { return r.t; }).join(" "), rows.length + " tickers copied, in the order shown.");
  });
  document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    /* Typing into a field is typing. A button or a tab that happens to
       hold the focus is not, and used to swallow every shortcut after
       the first click. */
    if (e.target.closest("input, select, textarea")) return;
    var onButton = !!e.target.closest("button, summary, a, th");
    var rows = tab === "rank" ? shown : [];
    if (e.key === "Escape") { closeMenus(); if (panelMode === "list") { $("#main").classList.remove("open"); $("#panel").classList.remove("open"); panelMode = "company"; } else select(null); }
    else if (e.key === "/") { e.preventDefault(); $("#add").focus(); }
    else if (e.key === "f" && tab === "rank") { e.preventDefault(); $("#find").focus(); }
    else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && rows.length) {
      e.preventDefault(); var k = rows.findIndex(function (r) { return r.t === sel; });
      select(rows[k < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, k + (e.key === "ArrowDown" ? 1 : -1)))].t, true);
    } else if (e.key === "Enter" && sel && !onButton) act({ type: "company", ticker: sel });
    else if (e.key === "s" && sel && !onButton) { if (list[sel]) drop(sel); else keep(sel, why); restar(); drawPanel(); }
  });
  $("#reset").addEventListener("click", function () { S = clone(base); sel = null; sortBy = null; select(null); drawAll(false); changed(); });
  $("#save").addEventListener("click", function () { act({ type: "save" }); });
  /* Text that a spreadsheet would run as a formula is made plain text. */
  function q(s) {
    var t = String(s == null ? "" : s);
    if (typeof s === "string" && /^[=+\-@\t\r]/.test(t)) t = "'" + t;
    return '"' + t.replace(/"/g, '""') + '"';
  }
  function csvLines(lines) { return lines.map(function (l) { return l.map(q).join(","); }).join("\n") + "\n"; }
  $("#csv").addEventListener("click", function () {
    var picks = S.picks.map(function (p, k) { return { p: p, k: k }; }), more = extras();
    var head = ["rank", "ticker", "company", "sector", "score", "coverage", "equal_weight_rank"];
    picks.forEach(function (x) { var l = crit(x.p.criterion).label; head.push(l); if (x.p.weight > 0) head.push(l + " (standing)"); });
    more.forEach(function (id) { head.push(crit(id).label); });
    analyse();
    var then = D.then && an && an.past && an.past.ok ? an.past : null;
    if (then) head.push("rank on " + then.as_of, "price change since");
    var rows = tab === "rank" && shown.length ? shown : res.rows;
    download(csvLines([head].concat(rows.map(function (r) {
      var c = D.companies[r.i], line = [r.rank, c.t, c.n, c.s, r.score.toFixed(4), r.coverage.toFixed(4), r.equalRank];
      picks.forEach(function (x) { var v = D.V[ctx.index[x.p.criterion]][r.i], part = r.all[x.k];
        line.push(v == null ? "" : +v.toPrecision(6)); if (x.p.weight > 0) line.push(part == null ? "" : part.toFixed(2)); });
      more.forEach(function (id) { var v = D.V[ctx.index[id]][r.i]; line.push(v == null ? "" : +v.toPrecision(6)); });
      if (then) { var was = then.was[r.t], ret = D.then.ret[r.i]; line.push(was == null ? "" : was, ret == null ? "" : ret.toFixed(4)); }
      return line; }))), slug(S.name) + ".csv", "text/csv");
  });
  function slug(name) { return (name || "screen").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 80) || "screen"; }
  function download(text, file, type) {
    var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: type })); a.download = file;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  }
  $("#scroll").addEventListener("scroll", function () { $("#rank").classList.toggle("slid", $("#scroll").scrollLeft > 2); }, { passive: true });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { placeSegs(false); });
  window.addEventListener("resize", function () { placeSegs(false); });
})();
