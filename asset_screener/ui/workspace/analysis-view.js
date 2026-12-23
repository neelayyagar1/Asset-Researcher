/* The Analysis view: what analysis.js worked out, put on the page.
 *
 * Each section asks one question in small capitals and answers it in its
 * heading, in a sentence written from the figures. The chart under it is
 * the evidence. Nothing is computed here.
 *
 * The page is rebuilt as text on every change and then laid over what is
 * already there, node by node, so a bar that is still a bar only changes
 * its width - and a width that changes is a width that moves.
 */
(function (root) {
  "use strict";
  var ax = null, ay = null, plotWidth = 0;

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (m) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]; }); }
  function pct(x) { return Math.round(x * 100) + "%"; }
  function w(x) { return (Math.max(0, Math.min(1, x)) * 100).toFixed(2) + "%"; }
  function plural(n, one, many) { return n === 1 ? one : many; }

  /* Make `old`'s children match `fresh`'s, changing as little as possible. */
  function sync(old, fresh) {
    var a = old.childNodes, b = fresh.childNodes, i, k;
    for (i = 0; i < b.length; i++) {
      var n = b[i], o = a[i];
      if (!o) { old.appendChild(n.cloneNode(true)); continue; }
      if (o.nodeType !== n.nodeType || o.nodeName !== n.nodeName) { old.replaceChild(n.cloneNode(true), o); continue; }
      if (o.nodeType === 3) { if (o.nodeValue !== n.nodeValue) o.nodeValue = n.nodeValue; continue; }
      if (o.nodeType !== 1) continue;
      for (k = o.attributes.length - 1; k >= 0; k--) if (!n.hasAttribute(o.attributes[k].name)) o.removeAttribute(o.attributes[k].name);
      for (k = 0; k < n.attributes.length; k++)
        if (o.getAttribute(n.attributes[k].name) !== n.attributes[k].value) o.setAttribute(n.attributes[k].name, n.attributes[k].value);
      sync(o, n);
    }
    while (a.length > b.length) old.removeChild(old.lastChild);
  }
  function morph(el, html) { var t = document.createElement("template"); t.innerHTML = html; sync(el, t.content); }

  function section(id, question, finding, body, caption, extra, wide) {
    return '<section class="an-sec' + (wide ? " wide" : "") + '" id="' + id + '"><header><div><span class="label">' + esc(question) +
      "</span><h3>" + finding + "</h3></div>" + (extra || "") + "</header>" + body +
      (caption ? '<p class="cap">' + caption + "</p>" : "") + "</section>";
  }

  // ------------------------------------------------------------ the band
  function lead(a, env) {
    var h = a.headline, z = a.method === "zscore", cells = [];
    cells.push(["sec-spread", "Spread", (z ? h.gap.toFixed(1) : h.gap.toFixed(0)) + "<small>" + (z ? "sd" : "pts") + "</small>",
      "between the top tenth and the bottom tenth"]);
    cells.push(["sec-inf", "Carries most", h.lead ? pct(h.lead.share) : "\u2014",
      h.lead ? "<b>" + esc(h.lead.label) + "</b>, on a " + pct(h.lead.weight) + " weight" : "No spread to account for"]);
    var t = h.tilt;
    cells.push(["sec-sect", "Sector tilt", t ? (t.d >= 0 ? "+" : "\u2212") + Math.abs(Math.round(t.d * 100)) + "<small>pts</small>" : "\u2014",
      t ? "<b>" + esc(t.name) + "</b>: " + pct(t.top) + " of the top quarter, " + pct(t.all) + " of the list" : "One sector, so nothing to lean to"]);
    cells.push(["sec-over", "Repeats", String(h.repeats),
      h.repeats ? plural(h.repeats, "pair", "pairs") + " of criteria that rank companies alike" : "No two criteria rank companies alike"]);
    return '<div class="an-lead">' + cells.map(function (c) {
      return '<button data-go="' + c[0] + '"><span class="k">' + c[1] + '</span><span class="v">' + c[2] + '</span><span class="n">' + c[3] + "</span></button>"; }).join("") + "</div>";
  }

  // ------------------------------------------------------------- spread
  function spread(a, env) {
    var s = a.spread, z = a.method === "zscore", f = function (x) { return z ? env.scoreText(x) : x.toFixed(0); };
    var peak = Math.max.apply(null, s.bins) || 1, step = (s.high - s.low) / s.bins.length;
    var bars = s.bins.map(function (n, i) {
      var mid = s.low + (i + 0.5) * step;
      return '<i class="' + (mid >= s.q1 && mid <= s.q3 ? "mid" : "") + '" style="height:' + (n / peak * 100).toFixed(1) + '%" title="' +
        f(s.low + i * step) + " to " + f(s.low + (i + 1) * step) + ": " + n + '"></i>'; }).join("");
    var mine = env.sel ? env.res.rows.filter(function (r) { return r.t === env.sel; })[0] : null, pin = "";
    if (mine) {
      var at = (mine.score - s.low) / (s.high - s.low);
      pin = '<span class="pin' + (at > 0.8 ? " flip" : "") + '" style="left:' + w(at) + '"><b>' + esc(mine.t) + " " + env.scoreText(mine.score) + "</b></span>";
    }
    return section("sec-spread", "How far apart are the scores?",
      a.n < 4 ? "Too few companies to speak of a spread." : "Half the companies score between " + f(s.q1) + " and " + f(s.q3) + ".",
      '<div class="hist">' + bars + pin + '</div><div class="axis"><span>' + f(s.low) + "</span><span>" + f((s.low + s.high) / 2) + "</span><span>" + f(s.high) + "</span></div>",
      a.n + " companies, in bands of " + (z ? "0.3 standard deviations" : "five points") + ". The dark bars hold the middle half. A wide spread means the screen tells companies apart; a narrow one means its criteria pull against each other.");
  }

  // ---------------------------------------------------------- influence
  function influence(a) {
    var rows = a.influence.slice().sort(function (x, y) { return (y.share || 0) - (x.share || 0); });
    var top = 0; rows.forEach(function (r) { top = Math.max(top, r.weight, r.share || 0); }); top = top || 1;
    var h = a.headline.lead, finding = rows.length === 1 ? "One criterion, so it carries the whole ranking."
      : !h ? "The scores do not differ, so nothing carries them."
      : Math.abs(h.share - h.weight) >= 0.05 ? esc(h.label) + " carries " + pct(h.share) + " of the ranking on a " + pct(h.weight) + " weight."
      : "The ranking follows your weights closely.";
    return section("sec-inf", "What moves the ranking?", finding,
      '<div class="legend"><span><i class="w"></i>Weight you set</span><span><i class="c"></i>What it carries</span></div><div class="rows">' +
      rows.map(function (r) {
        return '<div class="rowx" data-c="' + esc(r.id) + '"><span class="nm" title="' + esc(r.label) + '">' + esc(r.label) + '</span><span class="two"><s style="width:' + w(r.weight / top) +
          '"></s><u style="width:' + w((r.share || 0) / top) + '"></u></span><span class="fg">' + (r.share == null ? "\u2014" : pct(r.share)) + "<small>set " + pct(r.weight) + "</small></span></div>"; }).join("") + "</div>",
      "How much of the spread in scores each criterion accounts for. One carries more than its weight when its standings vary more than the others\u2019, or move with them." +
      (a.combine === "average" ? "" : " For this way of combining it is a reading, not an exact split."));
  }

  // ------------------------------------------------------------ sectors
  function sectors(a, env) {
    var t = a.headline.tilt, top = 0.1;
    a.sectors.forEach(function (s) { top = Math.max(top, s.top, s.all); }); top = Math.ceil(top * 10 - 1e-9) / 10;
    var finding = !t ? "Every company ranked is in one sector."
      : t.d >= 0.05 ? esc(t.name) + " is " + pct(t.top) + " of the top quarter and " + pct(t.all) + " of the companies ranked."
      : t.d <= -0.05 ? esc(t.name) + " is " + pct(t.all) + " of the companies ranked and only " + pct(t.top) + " of the top quarter."
      : "The top quarter has much the same sector mix as the whole list.";
    return section("sec-sect", "Companies, or an industry?", finding,
      '<div class="legend"><span><i></i>Top quarter (' + a.quarter + ')</span><span><i class="o"></i>Everyone ranked (' + a.n + ')</span></div><div class="rows">' +
      a.sectors.map(function (s) {
        var lo = Math.min(s.top, s.all) / top, hi = Math.max(s.top, s.all) / top;
        return '<div class="rowx"><span class="nm">' + esc(s.name) + '</span><span class="trk"><span style="left:' + w(lo) + ";width:" + w(hi - lo) +
          '"></span><em style="left:' + w(s.all / top) + '"></em><b style="left:' + w(s.top / top) + '"></b></span><span class="fg">' + pct(s.top) + "<small>of " + pct(s.all) + "</small></span></div>"; }).join("") + "</div>",
      env.S.within_sector ? "Each company is compared with its own sector, which is what keeps one industry from taking the list."
        : "A sector far ahead of its share usually means the screen is ranking an industry. Comparing each company with its own sector removes that.");
  }

  // ------------------------------------------------------------ profile
  function profile(a, env) {
    var rows = a.profile.filter(function (p) { return p.top != null && p.all != null; });
    var lean = rows.filter(function (p) { return Math.abs(p.top - p.all) >= 10; })
      .sort(function (x, y) { return Math.abs(y.top - y.all) - Math.abs(x.top - x.all); }).slice(0, 2)
      .map(function (p) { return p.top > p.all ? p.high : p.low; });
    var finding = !rows.length ? "Too few companies to describe." : lean.length ? "The top quarter is " + lean.join(" and ") + " than the rest of the list."
      : "The top quarter looks much like the rest of the list.";
    return section("sec-prof", "What does the top quarter look like?", finding,
      '<div class="legend"><span><i></i>Top quarter</span><span><i class="o"></i>Everyone ranked</span></div><div class="rows">' +
      rows.map(function (p) {
        var d = p.top - p.all, lo = Math.min(p.top, p.all) / 100, hi = Math.max(p.top, p.all) / 100;
        return '<div class="rowx rowp" title="' + esc(p.label) + '"><span class="nm">' + esc(p.key) + (p.inScreen ? "<small>in your screen</small>" : "") +
          '</span><span class="lo' + (d <= -10 ? " on" : "") + '">' + esc(p.low) + '</span><span class="trk mid"><span style="left:' + w(lo) + ";width:" + w(hi - lo) +
          '"></span><em style="left:' + w(p.all / 100) + '"></em><b style="left:' + w(p.top / 100) + '"></b></span><span class="hi' + (d >= 10 ? " on" : "") + '">' + esc(p.high) + "</span></div>"; }).join("") + "</div>",
      "Where the typical company sits among all " + env.D.companies.length + ", low to high, on things the screen may not have asked for by name. A lean is a fact about the list, not a verdict on it.");
  }

  // --------------------------------------------------------------- plot
  function plot(a, env) {
    var act = env.res.active, ids = act.map(function (p) { return p.criterion; });
    if (ids.length < 2) return section("sec-plot", "Two criteria against each other", "Add a second criterion to set two against each other.", "", "", "", true);
    if (ids.indexOf(ax) < 0) ax = ids[0];
    if (ids.indexOf(ay) < 0 || ay === ax) ay = ids.filter(function (i) { return i !== ax; })[0];
    var kx = ids.indexOf(ax), ky = ids.indexOf(ay), rho = a.overlap.m[kx][ky];
    var lx = a.overlap.labels[kx], ly = a.overlap.labels[ky];
    var W = Math.max(320, plotWidth || 640), H = Math.round(Math.max(280, Math.min(440, W * 0.5)));
    var L = 44, R = 12, T = 12, B = 40, iw = W - L - R, ih = H - T - B;
    var X = function (v) { return L + v / 100 * iw; }, Y = function (v) { return T + ih - v / 100 * ih; };
    var g = '<rect class="frame" x="' + L + '" y="' + T + '" width="' + iw + '" height="' + ih + '"/>';
    [0, 25, 50, 75, 100].forEach(function (s) {
      if (s > 0 && s < 100) g += '<line class="grid" x1="' + X(s) + '" y1="' + T + '" x2="' + X(s) + '" y2="' + (T + ih) + '"/><line class="grid" x1="' + L + '" y1="' + Y(s) + '" x2="' + (L + iw) + '" y2="' + Y(s) + '"/>';
      g += '<text x="' + X(s) + '" y="' + (T + ih + 16) + '" text-anchor="middle">' + s + '</text><text x="' + (L - 8) + '" y="' + (Y(s) + 4) + '" text-anchor="end">' + s + "</text>";
    });
    var rows = env.res.rows.slice().sort(function (p, q) { return p.i - q.i; }), q = a.quarter, dots = "", names = "";
    rows.forEach(function (r) {
      var x = env.pos(r.parts[kx]), y = env.pos(r.parts[ky]);
      if (x == null || y == null) return;
      var sel = r.t === env.sel, cls = sel ? "s" : r.rank <= q ? "t" : "";
      dots += '<circle class="' + cls + '" data-t="' + esc(r.t) + '" r="' + (sel ? 5 : r.rank <= q ? 3.5 : 3) + '" style="transform:translate(' + X(x).toFixed(1) + "px," + Y(y).toFixed(1) + 'px)"/>';
      if (sel || r.rank <= 8) {
        var flip = X(x) > L + iw - 56;
        names += '<text class="nm' + (sel ? " s" : "") + '" x="' + (X(x) + (flip ? -8 : 8)).toFixed(1) + '" y="' + (Y(y) - 7).toFixed(1) + '" text-anchor="' + (flip ? "end" : "start") + '">' + esc(r.t) + "</text>";
      }
    });
    g += dots + names + '<text class="ax" x="' + (L + iw / 2) + '" y="' + (H - 4) + '" text-anchor="middle">' + esc(lx) + " \u2192</text>" +
      '<text class="ax" transform="translate(12 ' + (T + ih / 2) + ') rotate(-90)" text-anchor="middle">' + esc(ly) + " \u2192</text>";
    var opts = function (cur) { return act.map(function (p, k) { return '<option value="' + esc(p.criterion) + '"' + (p.criterion === cur ? " selected" : "") + ">" + esc(a.overlap.labels[k]) + "</option>"; }).join(""); };
    var finding = rho == null ? "Too few companies have both to say how they sit together."
      : rho >= 0.4 ? "Companies strong on one tend to be strong on the other."
      : rho <= -0.4 ? "Companies strong on one tend to be weak on the other."
      : "Strength on one says little about the other.";
    return section("sec-plot", "Two criteria against each other", finding,
      '<div class="legend"><span><i></i>Top quarter</span><span><i class="w" style="width:8px;height:8px;border-radius:50%"></i>Everyone else</span>' +
      (env.sel ? '<span><i class="a"></i>' + esc(env.sel) + "</span>" : "") + "</div>" +
      '<div class="plot"><svg viewBox="0 0 ' + W + " " + H + '" height="' + H + '" role="img" aria-label="' + esc(ly + " against " + lx) + '">' + g + "</svg></div>",
      "Each dot is a company, placed by its standing on the two, 0 to 100: better to the right and to the top. The eight highest ranked are named. Click a dot to open the company.",
      '<div class="picks"><label for="an-x">Across</label><select id="an-x">' + opts(ax) + '</select><label for="an-y">Up</label><select id="an-y">' + opts(ay) + "</select></div>", true);
  }

  // ------------------------------------------------------------ overlap
  function overlap(a) {
    var o = a.overlap, n = o.ids.length, name = function (id) { return o.labels[o.ids.indexOf(id)]; };
    var finding = n < 2 ? "One criterion has nothing to repeat."
      : o.close.length ? esc(name(o.close[0].a)) + " and " + esc(name(o.close[0].b)) + " rank companies almost alike." +
        (o.close.length > 1 ? " So " + plural(o.close.length - 1, "does", "do") + " " + (o.close.length - 1) + " other " + plural(o.close.length - 1, "pair", "pairs") + "." : "")
      : o.against.length ? esc(name(o.against[0].a)) + " and " + esc(name(o.against[0].b)) + " pull against each other."
      : "No two criteria repeat each other.";
    var body = "";
    if (n >= 2) {
      body = '<div class="mx" style="grid-template-columns:minmax(0,1fr) repeat(' + (n - 1) + ',minmax(28px,44px))"><span></span>';
      for (var j = 0; j < n - 1; j++) body += '<span class="hd">' + (j + 1) + "</span>";
      for (var i = 0; i < n; i++) {
        body += '<span class="nm" data-c="' + esc(o.ids[i]) + '" title="' + esc(o.labels[i]) + '"><small>' + (i + 1) + "</small>" + esc(o.labels[i]) + "</span>";
        for (j = 0; j < n - 1; j++) {
          if (j >= i) { body += "<span></span>"; continue; }
          var r = o.m[i][j];
          body += r == null ? '<span class="c x"><span>\u2013</span></span>'
            : '<span class="c' + (r < 0 ? " neg" : "") + (Math.abs(r) >= 0.5 ? " dk" : "") + (Math.abs(r) >= 0.7 ? " hot" : "") + '" style="--v:' + (Math.abs(r) * 0.92).toFixed(3) +
              '" title="' + esc(o.labels[i] + " and " + o.labels[j]) + '"><span>' + (r < 0 ? "\u2212" : "") + Math.abs(r).toFixed(2) + "</span></span>";
        }
      }
      body += "</div>";
    }
    return section("sec-over", "Do any criteria say the same thing?", finding, body,
      n < 2 ? "" : "How alike two criteria rank the companies: 1.00 is the same order, 0 is no relation, and a hollow cell is the opposite order. Above 0.70, outlined in blue, their weights add up to more of one idea than the screen says.");
  }

  // ------------------------------------------------------- equal weights
  function equal(a, env) {
    var e = a.equal, ws = env.res.active.map(function (p) { return p.weight; });
    var flat = ws.every(function (x) { return x === ws[0]; });
    var list = function (title, items, cls, mark) {
      return "<div><h4>" + title + "</h4>" + (items.length ? items.map(function (m) {
        return '<button data-t="' + esc(m.t) + '"><b>' + esc(m.t) + '</b><span class="' + cls + '">' + mark + " " + Math.abs(m.d) + " " + plural(Math.abs(m.d), "place", "places") + "</span></button>"; }).join("")
        : "<p>None.</p>") + "</div>"; };
    return section("sec-eq", "What did your weights change?",
      flat ? "Your weights are equal, so nothing moved." : e.kept + " of the top " + e.of + " would be there on equal weights too.",
      flat ? "" : '<div class="mv">' + list("Raised by your weights", e.up, "up", "\u25b2") + list("Lowered by your weights", e.down, "dn", "\u25bc") + "</div>",
      flat ? "Change a weight and this shows who rose and who fell because of it."
        : "Each company\u2019s place with your weights, against its place with every criterion counted the same.");
  }

  // ------------------------------------------------------------ left out
  function left(a, env) {
    var l = a.left, all = env.D.companies.length;
    var body = l.total ? '<div class="rows">' + l.reasons.map(function (r) {
      return '<div class="rowx"><span class="nm" title="' + esc(r.reason) + '">' + esc(r.reason) + '</span><span class="bar1"><u style="width:' + w(r.n / l.total) + '"></u></span><span class="fg">' + r.n + "</span></div>"; }).join("") +
      '</div><button class="lnk" data-tab="out">See who is not ranked</button>' : "";
    body += '<div class="an-sub"><span class="label">Companies with a figure, per criterion</span><div class="rows">' + l.coverage.map(function (c) {
      return '<div class="rowx" data-c="' + esc(c.id) + '"><span class="nm" title="' + esc(c.label) + '">' + esc(c.label) + '</span><span class="bar1"><u style="width:' + w(c.applies ? c.have / c.applies : 0) +
        '"></u></span><span class="fg">' + c.have + "<small>of " + c.applies + "</small></span></div>"; }).join("") + "</div></div>";
    return section("sec-left", "Who is left out?",
      l.total ? l.total + " of " + all + " companies are not ranked." : "Every company is ranked.", body,
      "A company is left out when it has too little data for the screen, fails a filter, or is a kind of company the criteria do not describe.");
  }

  function draw(el, a, env) {
    if (!a) { el.innerHTML = ""; return; }
    var held = el.querySelector(".plot");
    if (held && held.clientWidth) plotWidth = held.clientWidth;
    else if (el.clientWidth) plotWidth = el.clientWidth - 64;
    morph(el, lead(a, env) + '<div class="an-grid">' + spread(a, env) + influence(a) + sectors(a, env) + profile(a, env) +
      plot(a, env) + overlap(a) + equal(a, env) + left(a, env) + "</div>");
    var sx = el.querySelector("#an-x"), sy = el.querySelector("#an-y");
    if (sx) { sx.value = ax; sy.value = ay; }
    // The plot is drawn to the width it was given. If that was a guess, draw again.
    var now = el.querySelector(".plot");
    if (now && now.clientWidth && Math.abs(now.clientWidth - plotWidth) > 2) { plotWidth = now.clientWidth; draw(el, a, env); }
  }

  /* One finding, for the line under the screen's summary. */
  function tease(a) {
    if (!a) return "";
    var h = a.headline;
    if (h.repeats) return h.repeats + " " + plural(h.repeats, "pair", "pairs") + " of your criteria rank companies alike";
    if (h.lead && h.lead.share - h.lead.weight >= 0.08) return h.lead.label + " carries " + pct(h.lead.share) + " of this ranking on a " + pct(h.lead.weight) + " weight";
    if (h.tilt && h.tilt.d >= 0.08) return h.tilt.name + " is " + pct(h.tilt.top) + " of the top quarter, " + pct(h.tilt.all) + " of the list";
    return "See what this ranking is made of";
  }

  /* Choosing for one axis what the other already shows swaps the two. */
  function axes(x, y) {
    if (x) { if (x === ay) ay = ax; ax = x; }
    if (y) { if (y === ax) ax = ay; ay = y; }
  }

  root.AnalysisView = { draw: draw, tease: tease, axes: axes, sync: sync };
})(typeof self !== "undefined" ? self : this);
