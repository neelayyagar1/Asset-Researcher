/* The Analysis view: what analysis.js worked out, put on the page.
 *
 * Three chapters, in the order a reader doubts a ranking: does it hold
 * up, what is already in the price, where to look next. Each section
 * asks one question in small capitals and answers it in its heading, in
 * a sentence written from the figures, and the rows under it are the
 * companies that sentence is about. Every company opens when clicked.
 * Nothing is computed here.
 *
 * The page is rebuilt as text on every change and then laid over what is
 * already there, node by node, so a bar that is still a bar only changes
 * its width - and a width that changes is a width that moves.
 */
(function (root) {
  "use strict";
  var plotWidth = 0;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (m) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]; }); }
  function w(x) { return (Math.max(0, Math.min(1, x)) * 100).toFixed(2) + "%"; }
  function plural(n, one, many) { return n === 1 ? one : many; }
  function day(iso) { var p = String(iso || "").split("-"); return p.length === 3 ? (+p[2]) + " " + MONTHS[+p[1] - 1] + " " + p[0] : ""; }
  /* A change, with its sign said: +6.8%, −18.1%. */
  function signed(x, digits) {
    if (x == null || !isFinite(x)) return "\u2014";
    var t = Math.abs(x * 100).toFixed(digits == null ? 1 : digits);
    return (x > 0 && +t !== 0 ? "+" : x < 0 && +t !== 0 ? "\u2212" : "") + t + "%";
  }
  function rate(x) { return x == null ? "\u2014" : (x < 0 ? "\u2212" : "") + Math.abs(x * 100).toFixed(1) + "%"; }
  function share(x) { return Math.round(x * 100) + "%"; }
  /* A difference between two returns, in points: +4.1 pts. */
  function points(x) {
    if (x == null || !isFinite(x)) return "\u2014";
    var t = Math.abs(x * 100).toFixed(1);
    return (x > 0 && +t !== 0 ? "+" : x < 0 && +t !== 0 ? "\u2212" : "") + t + " pts";
  }
  function corr(x) { if (x == null) return "\u2014"; var t = Math.abs(x).toFixed(2); return (+t === 0 ? "" : x < 0 ? "\u2212" : "+") + t; }
  /* Does a range sit clear of nothing? */
  function clear(b) { return b && (b[0] > 0 || b[1] < 0); }
  function ordinal(n) { var s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); }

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

  function section(id, question, finding, body, caption, wide) {
    return '<section class="an-sec' + (wide ? " wide" : "") + '" id="' + id + '"><header><div><span class="label">' + esc(question) +
      "</span><h3>" + finding + "</h3></div></header>" + body +
      (caption ? '<p class="cap">' + caption + "</p>" : "") + "</section>";
  }
  function chapter(n, title, line) {
    return '<div class="an-chap"><span class="no">' + n + "</span><h2>" + esc(title) + "</h2><p>" + esc(line) + "</p></div>";
  }
  /* One company, as a row that opens it: who, then what is said of it. */
  function who(env, t, i, rest, cls) {
    var c = env.D.companies[i], noted = env.D.notes && env.D.notes[t];
    return '<button class="co' + (cls ? " " + cls : "") + (t === env.sel ? " sel" : "") + '" data-t="' + esc(t) + '" title="' + esc(c ? c.n : t) + '"><span class="id"><b>' + esc(t) +
      "</b><span>" + esc(c ? c.n : "") + "</span>" + (noted ? '<em title="Asset Researcher has a note on this company">note</em>' : "") + "</span>" + rest + "</button>";
  }
  function unit(env, id) { var c = env.D.crit.filter(function (x) { return x.id === id; })[0]; return c ? c.unit : ""; }
  function name(env, id) { var c = env.D.crit.filter(function (x) { return x.id === id; })[0]; return c ? c.label : id; }

  // ------------------------------------------------------------ the band
  function lead(a) {
    var cells = [], p = a.past, r = a.robust, pr = a.price, ag = a.against;
    cells.push(["sec-past", "A year on", p && p.ok ? points(p.gap) : "\u2014",
      p && p.ok ? (a.short ? "the typical name in the most suspect quarter against the typical name on the list" : "the typical top-quarter name of a year ago against the typical name on the list") +
        " (<b>" + signed(p.quarters[0].median) + "</b> and <b>" + signed(p.all.median) + "</b>)" + (clear(p.gapBand) ? "" : ". Within the range chance gives")
        : "No year of prices to test the screen on"]);
    cells.push(["sec-robust", "Weight-proof", r ? r.core + "<small>of " + r.n + "</small>" : "\u2014",
      r ? (r.fixed ? "top names; this screen has no weights to move" : "top names still there in at least nine of ten reweightings") : "Too few companies to test"]);
    cells.push(["sec-price", "Priced for less", pr ? pr.under + "<small>of " + pr.read + "</small>" : "\u2014",
      pr ? "top names whose price needs less growth than they have delivered" + (pr.inScreen ? ". The screen ranks on this" : "") : "No reading for these companies"]);
    cells.push(["sec-against", "Flagged", ag ? ag.names.length + "<small>of " + ag.n + "</small>" : "\u2014",
      ag ? "top names with someone positioned against them or a mark on the accounts. Across the list, <b>" + share(ag.listFlagged / ag.list) + "</b>" : "No reading for these companies"]);
    return '<div class="an-lead">' + cells.map(function (c) {
      return '<button data-go="' + c[0] + '"><span class="k">' + c[1] + '</span><span class="v">' + c[2] + '</span><span class="n">' + c[3] + "</span></button>"; }).join("") + "</div>";
  }

  // ---------------------------------------------------------------- past
  function scatter(p, env) {
    var W = Math.max(300, plotWidth || 520), H = Math.round(Math.max(240, Math.min(340, W * 0.62)));
    var L = 46, R = 10, T = 10, B = 34, iw = W - L - R, ih = H - T - B;
    var rets = p.points.map(function (q) { return q.ret; }).sort(function (x, y) { return x - y; });
    var lo = Math.min(0, rets[Math.floor(rets.length * 0.02)]), hi = Math.max(0, rets[Math.ceil(rets.length * 0.98) - 1]);
    var pad = (hi - lo) * 0.06 || 0.1; lo -= pad; hi += pad;
    var X = function (rank) { return L + (1 - (rank - 1) / Math.max(1, p.ranked - 1)) * iw; };
    var Y = function (v) { return T + ih - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo) * ih; };
    var g = '<rect class="frame" x="' + L + '" y="' + T + '" width="' + iw + '" height="' + ih + '"/>';
    var step = (hi - lo) > 1.6 ? 0.5 : (hi - lo) > 0.8 ? 0.25 : 0.1;
    for (var v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
      var zero = Math.abs(v) < 1e-9;
      g += '<line class="' + (zero ? "zero" : "grid") + '" x1="' + L + '" y1="' + Y(v).toFixed(1) + '" x2="' + (L + iw) + '" y2="' + Y(v).toFixed(1) + '"/>' +
        '<text x="' + (L - 8) + '" y="' + (Y(v) + 4).toFixed(1) + '" text-anchor="end">' + signed(v, 0) + "</text>";
    }
    g += '<line class="mark" x1="' + L + '" y1="' + Y(p.all.median).toFixed(1) + '" x2="' + (L + iw) + '" y2="' + Y(p.all.median).toFixed(1) + '"/>';
    var edge = X(p.points.filter(function (q) { return q.top; }).length + 0.5);
    g += '<rect class="band" x="' + edge.toFixed(1) + '" y="' + T + '" width="' + (L + iw - edge).toFixed(1) + '" height="' + ih + '"/>';
    var dots = "", names = "", tops = p.points.filter(function (q) { return q.top; }).slice().sort(function (x, y) { return y.ret - x.ret; });
    var named = {}; tops.slice(0, 2).concat(tops.slice(-2)).forEach(function (q) { named[q.t] = 1; });
    var taken = [], at = p.points.map(function (q) { return [X(q.rank), Y(q.ret), q.t]; });
    p.points.forEach(function (q) {
      var sel = q.t === env.sel, c = env.D.companies[q.i], out = q.ret > hi || q.ret < lo;
      dots += '<circle class="' + (sel ? "s" : q.top ? "t" : "") + (out ? " out" : "") + '" data-t="' + esc(q.t) + '" data-tip="' + esc(q.t + " \u00b7 " + (c ? c.n : "")) +
        '" data-tip2="Ranked ' + q.rank + " of " + p.ranked + " a year ago, " + signed(q.ret) + ' since" r="' + (sel ? 5 : q.top ? 3.5 : 2.5) +
        '" style="transform:translate(' + X(q.rank).toFixed(1) + "px," + Y(q.ret).toFixed(1) + 'px)"/>';
      /* A name is not printed over another one. */
      if (!(sel || named[q.t])) return;
      /* Where the name goes: above and to the right of its dot unless
         that leaves the frame, prints over another name, or sits on a
         dot that is not its own. Four places are tried in turn. */
      var px = X(q.rank), py = Y(q.ret), wide = q.t.length * 7.5 + 6;
      var places = [[1, -1], [1, 1], [-1, -1], [-1, 1]], put = null, soft = null;
      for (var k = 0; k < places.length && !put; k++) {
        var x0 = places[k][0] > 0 ? px + 7 : px - 7 - wide, y0 = py + (places[k][1] < 0 ? -6 : 14);
        if (x0 < L || x0 + wide > L + iw + 2 || y0 - 10 < T || y0 > T + ih) continue;
        var onName = taken.some(function (b) { return x0 < b[1] && b[0] < x0 + wide && Math.abs(b[2] - y0) < 13; });
        var onDot = at.some(function (d) { return d[2] !== q.t && d[0] > x0 - 4 && d[0] < x0 + wide + 4 && d[1] > y0 - 13 && d[1] < y0 + 4; });
        if (!onName && !onDot) put = [x0, y0, places[k][0]];
        else if (!onName && !soft) soft = [x0, y0, places[k][0]];
      }
      /* In a crowd no place is clear of every dot; clear of the other
         names is then enough. */
      if (!put) put = soft;
      if (!put && sel) put = [px + 7, py - 6 > T + 10 ? py - 6 : py + 14, 1];
      if (put) {
        taken.push([put[0], put[0] + wide, put[1]]);
        names += '<text class="nm' + (sel ? " s" : "") + '" x="' + (put[2] > 0 ? put[0] : put[0] + wide).toFixed(1) + '" y="' + put[1].toFixed(1) + '" text-anchor="' + (put[2] > 0 ? "start" : "end") + '">' + esc(q.t) + "</text>";
      }
    });
    g += dots + names + '<text class="ax" x="' + L + '" y="' + (H - 6) + '">\u2190 ranked lower a year ago</text>' +
      '<text class="ax" x="' + (L + iw) + '" y="' + (H - 6) + '" text-anchor="end">ranked higher \u2192</text>';
    return '<div class="plot"><svg viewBox="0 0 ' + W + " " + H + '" height="' + H + '" role="img" aria-label="Each company\u2019s rank a year ago against its price change since">' + g + "</svg></div>";
  }
  function range(b) { return b ? "between " + points(b[0]) + " and " + points(b[1]) : ""; }
  function past(a, env) {
    var p = a.past;
    if (!p) return "";
    if (!p.ok) return section("sec-past", "Has it worked?", "This screen cannot be run on last year\u2019s figures.", "",
      p.missing.length ? "A year ago there was no figure for " + p.missing.map(function (m) { return esc(m.label); }).join(", ") + ", and too little of the screen is left without " + plural(p.missing.length, "it", "them") + "." :
        "Too few companies had the data for it a year ago.", true);
    var q = p.quarters, top = q[0], short = a.short;
    var names = short ? ["Most suspect quarter", "Second", "Third", "Least suspect quarter"] : ["Top quarter", "Second", "Third", "Bottom quarter"];
    var peak = 0.01; q.forEach(function (x) { peak = Math.max(peak, Math.abs(x.median)); }); peak = Math.max(peak, Math.abs(p.all.median));
    /* A short screen works when its top quarter does WORSE than the list. */
    var good = function (x) { return short ? x < 0 : x > 0; };
    var settled = clear(p.gapBand), insideSettled = clear(p.inside.band);
    var finding = "Ranked a year ago, the typical name in the " + (short ? "most suspect" : "top") + " quarter has made " + signed(top.median) + " since, against " + signed(p.all.median) + " for the typical name on the list" +
      (settled ? "." : ". The gap is inside what chance gives.");
    var bars = '<div class="qs">' + q.map(function (x, k) {
      return '<div class="q' + (k === 0 ? " top" : "") + '"><span class="nm">' + names[k] + '</span><span class="bar"><u class="' + (x.median < 0 ? "neg" : "") + '" style="width:' + w(Math.abs(x.median) / peak) +
        '"></u></span><span class="fg">' + signed(x.median) + "<small>average " + signed(x.mean) + "</small></span></div>"; }).join("") +
      '<div class="q all"><span class="nm">Everyone ranked</span><span class="bar"><u class="' + (p.all.median < 0 ? "neg" : "") + '" style="width:' + w(Math.abs(p.all.median) / peak) +
      '"></u></span><span class="fg">' + signed(p.all.median) + "<small>average " + signed(p.all.mean) + "</small></span></div></div>";
    var verdict = function (x, b) { return clear(b) ? (good(x) ? "up" : "dn") : "flat"; };
    var facts = '<dl class="facts"><div><dt>' + (short ? "Most suspect quarter" : "Top quarter") + " against the list <small>the typical name in each; " + range(p.gapBand) + " on other draws of the same companies</small></dt><dd class=\"" + verdict(p.gap, p.gapBand) + '">' + points(p.gap) + "</dd></div>" +
      "<div><dt>The same, within sectors <small>each company against its own sector\u2019s average; " + range(p.inside.band) + "</small></dt><dd class=\"" + verdict(p.inside.gap, p.inside.band) + '">' + points(p.inside.gap) + "</dd></div>" +
      "<div><dt>" + (short ? "Most suspect" : "Top-quarter") + " names that beat the typical company</dt><dd>" + p.beat + " of " + p.of + "</dd></div>" +
      "<div><dt>Rank and return together <small>1 is perfectly, 0 is not at all. Under " + p.icBand.toFixed(2) + " either way is not different from 0</small></dt><dd class=\"" +
        (p.ic != null && Math.abs(p.ic) > p.icBand ? (good(p.ic) ? "up" : "dn") : "flat") + '">' + corr(p.ic) + "<small>" + corr(p.inside.ic) + " within sectors</small></dd></div></dl>";
    var crit = "";
    if (p.criteria && p.criteria.length > 1) crit = '<div class="an-sub"><span class="label">Which criteria earned their weight</span><div class="rows ic">' +
      '<div class="rowx hd"><span class="nm">Criterion, as it stood a year ago</span><span class="fg">With return</span><span class="fg">Within sectors</span></div>' + p.criteria.map(function (c) {
        var real = c.icInside != null && c.band != null && Math.abs(c.icInside) > c.band;
        return '<div class="rowx" data-c="' + esc(c.id) + '"><span class="nm" title="' + esc(c.label) + '">' + esc(c.label) + '<small>' + c.n + " companies</small></span><span class=\"fg\">" + corr(c.ic) +
          '</span><span class="fg ' + (real ? (good(c.icInside) ? "up" : "dn") : "flat") + '">' + corr(c.icInside) + (real ? "" : "<small>not different from 0</small>") + "</span></div>"; }).join("") + "</div></div>";
    var quarterly = "";
    if (a.periods) quarterly = '<div class="an-sub"><span class="label">Quarter by quarter</span><p class="lede"><b>' + a.periods.led + " of " + a.periods.names.length + "</b> " + plural(a.periods.names.length, "quarter", "quarters") +
      " went the screen\u2019s way within sectors.</p><div class=\"rows ic\"><div class=\"rowx hd\"><span class=\"nm\">Ranked on, followed to</span><span class=\"fg\">Against the list</span><span class=\"fg\">Within sectors</span></div>" +
      a.periods.names.map(function (x) {
        return '<div class="rowx"><span class="nm">' + day(x.as_of) + " to " + day(x.end) + "<small>" + x.n + ' companies</small></span><span class="fg">' + points(x.gap) + '</span><span class="fg ' + (good(x.gapInside) ? "up" : "dn") + '">' + points(x.gapInside) + "</span></div>"; }).join("") + "</div></div>";
    var best = p.inside.sectors[0], worst = p.inside.sectors[p.inside.sectors.length - 1];
    var cap = "The screen was run on what had been filed by " + day(p.as_of) + ", at that day\u2019s prices, and each company\u2019s price followed to " + day(p.end) +
      ". " + p.n + " companies. Figures are the typical (median) name, so one stock cannot carry a quarter; the average is beside each. Each dot is one company: further right was ranked higher, higher up has gained more, the shaded band is the top quarter and the dashed line is the typical company. Dots past the frame are drawn on its edge. " +
      (crit ? "A criterion\u2019s figure is how well its standing, read the way this screen reads it, went with returns: plus means the names it favoured did better. " : "") +
      "<b>One year is one draw, not proof.</b> These figures move as you move the weights, and weights chosen to make them look good have been fitted to one year. The range beside each gap is where it falls 19 times in 20 when the same companies are drawn again at random, and a range that includes zero means the gap could be chance. " +
      (best && worst && best !== worst ? "Sectors moved far apart over the year (" + esc(best.s) + " " + signed(best.mean) + ", " + esc(worst.s) + " " + signed(worst.mean) + "), which is why the gap is also given within sectors. " : "") +
      "The companies are today\u2019s list: one bought or dropped during the year is not here to count against the screen, and one added because it rose is. " +
      (env.D.then.paid ? "The return is the price change plus the dividends per share filed for the trailing twelve months (" + env.D.then.paid + " of all " + env.D.companies.length + " companies paid one); the quarterly table is price change alone." : "Price change only; dividends are left out.") +
      (short ? " This is a short screen, so it has worked where its most suspect quarter did worse than the list." : "") +
      (p.missing.length ? " There was no figure a year ago for " + p.missing.map(function (m) { return esc(m.label); }).join(", ") + ", so the screen was run without " + plural(p.missing.length, "it", "them") + "." : "");
    return section("sec-past", "Has it worked?", finding, '<div class="split"><div>' + bars + facts + "</div>" + scatter(p, env) + '</div><div class="split even">' + (crit || "<div></div>") + (quarterly || "<div></div>") + "</div>", cap, true);
  }

  function moved(a, env) {
    var p = a.past; if (!p || !p.ok) return "";
    var fresh = p.top - p.stayed;
    var row = function (m, kind) {
      return who(env, m.t, m.i, '<span class="mvx"><span class="was">' + m.was + '</span><i class="' + kind + '"></i><b>' + m.rank + "</b></span>" +
        '<span class="fg' + (m.lag && kind === "up" ? " lag" : "") + '">' + signed(m.ret) + (m.lag && kind === "up" ? "<small>price has not followed</small>" : "") + "</span>", "c3"); };
    var list = function (title, items, kind, none) {
      var shown = items.slice(0, 8);
      return '<div><h4><span>' + title + "</span><span>Rank then, now \u00b7 return since</span></h4>" + (shown.length ? shown.map(function (m) { return row(m, kind); }).join("") +
        (items.length > shown.length ? '<p class="more">and ' + (items.length - shown.length) + " more</p>" : "") : "<p>" + none + "</p>") + "</div>"; };
    var quiet = p.quietNames && p.quietNames.length ? '<div class="an-sub"><span class="label">Climbed into the ' + (a.short ? "most suspect" : "top") + ' quarter, and the price has not followed</span><p class="lede"><b>' + p.quiet + "</b> " +
      plural(p.quiet, "company has", "companies have") + " climbed into the " + (a.short ? "most suspect " : "top ") + p.edge + " from outside it while " + (a.short ? "doing no worse than" : "gaining less than") + " the typical company (" + signed(p.all.median) + "). The filings moved and the price did not.</p>" +
      '<div class="grid2" style="--n:' + Math.ceil(p.quietNames.length / 2) + '">' + p.quietNames.map(function (m) { return row(m, "up"); }).join("") + "</div></div>" : "";
    return section("sec-move", "Who has moved on it?",
      fresh ? fresh + " of today\u2019s top " + p.top + " " + plural(fresh, "was", "were") + " not there a year ago." : "Today\u2019s top " + p.top + " were all there a year ago.",
      '<div class="mv">' + list("New to the top " + p.top, p.up, "up", "Nobody is new to it.") + list("Fell out of the top " + p.top, p.down, "dn", "Nobody has fallen out of it.") + "</div>" + quiet,
      "The same screen run on the two dates. A company climbs when its own figures " + (a.short ? "worsen" : "improve") + " against everyone else\u2019s. A company with no rank on either date is not listed. The return is the one the test above uses: price change plus dividends.", true);
  }

  // ------------------------------------------------------------- overlap
  function overlap(a, env) {
    var o = a.overlap; if (!o || (!o.twins.length && !o.styles.length)) return "";
    /* A style the screen ranks on is no discovery: only one it does NOT
       name can be "under another name". */
    var first = o.close[0], lead = o.styles.filter(function (t) { return !t.own; })[0];
    var finding = first ? esc(first.la) + " and " + esc(first.lb) + " rank companies nearly alike, so together they count for more than their weights say."
      : lead && Math.abs(lead.rho) >= 0.5 ? "The score ranks companies much as plain " + esc(lead.name.toLowerCase()) + " does, though " + esc(lead.name.toLowerCase()) + " is not one of its criteria."
      : "No two criteria rank companies alike, and the score is not a familiar style under another name.";
    var bar = function (rho) { return '<span class="bar1 mid"><u class="' + (rho < 0 ? "neg" : "") + '" style="width:' + w(Math.abs(rho) / 2) + '"></u></span>'; };
    var left = o.twins.length ? '<div><h4><span>Criteria against each other</span><span>1 is the same ranking</span></h4><div class="rows">' + o.twins.slice(0, 6).map(function (t) {
      return '<div class="rowx"><span class="nm" title="' + esc(t.la + " and " + t.lb) + '">' + esc(t.la) + "<small>" + esc(t.lb) + "</small></span>" + bar(t.rho) + '<span class="fg">' + corr(t.rho) + "</span></div>"; }).join("") + "</div></div>" : "<div></div>";
    var right = o.styles.length ? '<div><h4><span>The score against familiar styles</span><span>1 is the same ranking</span></h4><div class="rows">' + o.styles.map(function (t) {
      return '<div class="rowx" data-c="' + esc(t.id) + '"><span class="nm">' + esc(t.name) + (t.own ? "<small>in this screen</small>" : "") + "</span>" + bar(t.rho) + '<span class="fg">' + corr(t.rho) + "</span></div>"; }).join("") + "</div></div>" : "<div></div>";
    return section("sec-overlap", "Is this several signals or one?", finding, '<div class="mv">' + left + right + "</div>",
      "Left: how alike each pair of criteria ranks the companies on this screen, most alike first. Two criteria near 1 are one opinion held twice. Right: how alike the finished score ranks them to five plain styles, each a single criterion " +
      "(operating profit over enterprise value, twelve-month momentum, return on invested capital, market value, and low volatility). A score close to one of them is that style, whatever it is called.", true);
  }

  // -------------------------------------------------------------- robust
  function robust(a, env) {
    var r = a.robust; if (!r) return "";
    var e = a.equal, ws = env.res.active.map(function (p) { return p.weight; });
    var flat = ws.every(function (x) { return x === ws[0]; });
    var finding = r.fixed ? (a.combine === "weakest" ? "With the weakest criterion deciding, the weights change nobody\u2019s place." : "One criterion, so there are no weights to move.")
      : (r.core === r.n ? "All of the top " + r.n + " hold" : r.core + " of the top " + r.n + " " + plural(r.core, "holds its", "hold their")) +
        " place in at least nine reweightings out of ten; " + (r.always === r.n ? "all" : r.always) + " in every one.";
    if (r.fixed) return section("sec-robust", "Which names survive a change of weights?", finding, "", "", true);
    var cells = '<div class="grid2" style="--n:' + Math.ceil(r.names.length / 2) + '">' + r.names.map(function (x) {
      var cls = x.stay >= 0.9 ? "core" : x.stay < 0.5 ? "shaky" : "";
      return who(env, x.t, x.i, '<span class="bar1 ' + cls + '"><u style="width:' + w(x.stay) + '"></u></span><span class="fg">' + share(x.stay) + "</span>", "c3 tight"); }).join("") + "</div>";
    var side = "";
    if (r.shaky.length) side += '<div class="an-sub"><span class="label">There on your weights, not on the company</span>' + r.shaky.map(function (x) {
      return who(env, x.t, x.i, '<span class="say">Stays in ' + share(x.stay) + " of the runs" + (x.lean ? ". Leans on <b>" + esc(x.lean.label) + "</b>" : "") + "</span>", "c2"); }).join("") + "</div>";
    if (r.knocking.length) side += '<div class="an-sub"><span class="label">Outside the top ' + r.n + ", and in it more often than not</span>" + r.knocking.map(function (x) {
      return who(env, x.t, x.i, '<span class="say">Ranked ' + x.rank + ", in the top " + r.n + " in " + share(x.stay) + " of the runs</span>", "c2"); }).join("") + "</div>";
    var index = {}; env.D.companies.forEach(function (c, i) { index[c.t] = i; });
    var list = function (title, items, cls, mark) {
      return "<div><h4><span>" + title + "</span></h4>" + (items.length ? items.map(function (m) {
        return who(env, m.t, index[m.t], '<span class="fg ' + cls + '">' + mark + " " + Math.abs(m.d) + "</span>", "c2"); }).join("") : "<p>None.</p>") + "</div>"; };
    side += '<div class="an-sub" id="sec-eq"><span class="label">Against equal weights</span><p class="lede">' +
      (flat ? "Your weights are equal, so there is nothing to compare." : "<b>" + e.kept + " of the top " + e.of + "</b> would be there with every criterion counted the same. Places gained and lost:") + "</p>" +
      (flat ? "" : '<div class="mv">' + list("Raised by your weights", e.up, "up", "\u25b2") + list("Lowered by your weights", e.down, "dn", "\u25bc") + "</div>") + "</div>";
    return section("sec-robust", "Which names survive a change of weights?", finding, '<div class="split even"><div>' + cells + '</div><div class="stack">' + side + "</div></div>",
      "Every weight was moved at random to between half and double what you set, " + r.runs + " times, and the companies ranked again each time. The bar is how often each of today\u2019s top " + r.n +
      " was still in it. A name that stays does not depend on the exact weights. This moves the weights only: it does not test the choice of criteria, of percentile or z-score, or what is done about missing figures.", true);
  }

  // --------------------------------------------------------------- price
  function price(a, env) {
    var p = a.price; if (!p) return "";
    var shown = p.names.length > 10 ? p.names.slice(0, 6).concat(p.names.slice(-4)) : p.names;
    var lo = -0.1, hi = 0.3; shown.forEach(function (x) { lo = Math.min(lo, x.need, x.done); hi = Math.max(hi, x.need, x.done); });
    lo = Math.max(lo, -0.3); hi = Math.min(hi, 0.6);
    var at = function (v) { return (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo); };
    var rows = shown.map(function (x, k) {
      var l = Math.min(at(x.need), at(x.done)), h = Math.max(at(x.need), at(x.done));
      return (p.names.length > 10 && k === 6 ? '<div class="gapline"><span>and at the other end</span></div>' : "") +
        who(env, x.t, x.i, '<span class="trk zero" style="--z:' + w(at(0)) + '"><span class="' + (x.gap < 0 ? "ok" : "ask") + '" style="left:' + w(l) + ";width:" + w(h - l) +
          '"></span><em style="left:' + w(at(x.need)) + '"></em><b style="left:' + w(at(x.done)) + '"></b></span>' +
          '<span class="fg two"><span>needs ' + rate(x.need) + "</span><small>did " + rate(x.done) + "</small></span>", "c3"); }).join("");
    var finding = p.under === p.read && p.read > 1 ? "All " + p.read + " of the top names with a reading are priced for less growth than they have delivered."
      : p.under ? p.under + " of the top " + p.read + " " + plural(p.under, "is", "are") + " priced for less growth than " + plural(p.under, "it has", "they have") + " delivered."
      : "Every one of the top " + p.read + " is priced for more growth than it has delivered.";
    return section("sec-price", "What does the price expect of them?", finding,
      '<div class="legend"><span><i class="o"></i>Growth the price needs</span><span><i></i>Growth delivered</span></div>' + rows,
      "<b>Needs</b> is the yearly growth in free cash flow that today\u2019s price requires for ten years, at an 8.5% discount rate and 2.5% growth after that. <b>Did</b> is the yearly growth of free cash flow between two three-year averages four years apart, as filed, so one unusual year sets neither end. " +
      "Across everyone ranked, " + p.listUnder + " of " + p.listRead + " are priced for less than they did. The two rates are conventions, the same for every company; banks, insurers, property trusts and utilities are left out, and so is any company whose free cash flow was negative or next to nothing at either end." +
      (p.read < p.n ? " " + (p.n - p.read) + " of the top " + p.n + " have no reading." : "") +
      (p.inScreen ? " Your screen already ranks on this, so its top names are chosen for it." : ""));
  }

  // ------------------------------------------------------------- against
  var KIND = { shorts: "Short sellers", price: "The share price", insiders: "Insiders", accounts: "The accounts", filings: "Filings" };
  function flagText(env, f) {
    var v = f.value, u = unit(env, f.id);
    if (f.id === "short_interest") return rate(v) + " of the shares are sold short";
    if (f.id === "return_12m") return signed(v) + " in twelve months";
    if (f.id === "insider_net_buying") return "insiders sold " + (Math.abs(v) * 100).toFixed(Math.abs(v) < 0.001 ? 2 : 1) + "% of the company, net";
    if (f.id === "accruals") return "profit ahead of cash by " + rate(v) + " of assets";
    if (f.id === "receivables_vs_revenue") return "receivables grew " + Math.round(v * 100) + " points faster than revenue";
    if (f.id === "beneish_m") return "Beneish M-score " + (v < 0 ? "\u2212" : "") + Math.abs(v).toFixed(2);
    if (f.id === "late_filings") return v + " late-filing " + plural(v, "notice", "notices");
    if (f.id === "restatement_notices") return v + " " + plural(v, "notice", "notices") + " that past accounts cannot be relied on";
    return name(env, f.id) + " " + env.fmt(v, u);
  }
  function against(a, env) {
    var g = a.against; if (!g) return "";
    var row = function (x, positioned) {
      var flags = x.flags.filter(function (f) { return (f.kind === "shorts" || f.kind === "price" || f.kind === "insiders") === positioned; });
      return who(env, x.t, x.i, '<span class="chips">' + flags.map(function (f) {
        /* Under "Marks on the accounts" a label saying "the accounts"
           on every mark only took the room the company's name needed. */
        return '<span class="chip2" title="' + esc(name(env, f.id)) + '">' + (f.kind === "accounts" ? "" : "<i>" + KIND[f.kind] + "</i>") + esc(flagText(env, f)) + "</span>"; }).join("") + "</span>", "c2 tall"); };
    var block = function (title, items, positioned, none) {
      return '<div><h4><span>' + title + "</span><span>" + items.length + " of " + g.n + "</span></h4>" + (items.length ? items.map(function (x) { return row(x, positioned); }).join("") : "<p>" + none + "</p>") + "</div>"; };
    var both = g.positioned.filter(function (x) { return g.accounts.some(function (y) { return y.t === x.t; }); }).length;
    var finding = g.names.length ? g.positioned.length + " of the top " + g.n + " " + plural(g.positioned.length, "has", "have") + " someone positioned against " + plural(g.positioned.length, "it", "them") + ", and " +
        g.accounts.length + " " + plural(g.accounts.length, "has", "have") + " a mark on the accounts" + (both ? " (" + both + " " + plural(both, "has", "have") + " both)." : ".")
      : g.partly ? "None of the top " + g.n + " is flagged, though " + g.partly + " could not be read on every test." : "None of the top " + g.n + " is flagged on any test.";
    var extra = "";
    if (g.buying.length) extra += '<div class="an-sub"><span class="label">Top names their own insiders are buying</span>' + g.buying.map(function (x) {
      return who(env, x.t, x.i, '<span class="say">Ranked ' + x.rank + ". " + x.buyers + " insiders bought in the last three months</span>", "c2"); }).join("") + "</div>";
    if (g.contrary.length) extra += '<div class="an-sub"><span class="label">In your bottom quarter, and insiders are buying</span>' + g.contrary.map(function (x) {
      return who(env, x.t, x.i, '<span class="say">Ranked ' + x.rank + " of " + a.n + ". " + x.buyers + " insiders bought in the last three months</span>", "c2"); }).join("") + "</div>";
    var expect = g.listFlagged / g.list * g.n;
    return section("sec-against", "What stands against the top names?", finding,
      '<div class="mv">' + block("Positioned against", g.positioned, true, "Nobody.") + block("Marks on the accounts and filings", g.accounts, false, "None.") + "</div>" + extra,
      "<b>Positioned against</b>: short interest or net insider selling in the highest twentieth of all companies, or a price change over twelve months in the lowest tenth. Most companies\u2019 insiders are net sellers, so only the heaviest selling counts. " +
      "<b>Marks on the accounts</b>: profit further ahead of cash, or receivables further ahead of revenue, than at nineteen companies in twenty; a Beneish M-score above \u22121.78 (the published line); or a late filing or withdrawn accounts in three years. Nobody is betting on these: they are a reason to read further. " +
      "Across everyone ranked, " + g.listFlagged + " of " + g.list + " are flagged (" + share(g.listFlagged / g.list) + "), so about " + Math.round(expect) + " of any " + g.n + " would be." +
      (g.partly ? " " + g.partly + " of the unflagged top names had no figure for at least one test; unflagged there means untested, not clean." : "") +
      (env.D.dates && env.D.dates.short ? " Short interest is as FINRA reported it for " + esc(env.D.dates.short) + "." : "") +
      (g.own.length ? " " + g.own.map(function (o) { return esc(o.label); }).join(", ") + " " + plural(g.own.length, "is", "are") + " left out of the tests because this screen ranks on " + plural(g.own.length, "it", "them") + "." : ""), true);
  }

  // ---------------------------------------------------------------- flaw
  function flaw(a, env) {
    var f = a.flaw; if (!f) return "";
    var first = f.names[0], pct = a.method !== "zscore";
    var finding = first ? esc(first.t) + " would rank " + ordinal(first.would) + ", not " + ordinal(first.rank) + ", without its " + esc(first.label) + "."
      : "Nobody outside the top " + f.n + " is one criterion away from it.";
    return section("sec-flaw", "Who is one criterion away?", finding,
      f.names.map(function (x) {
        return who(env, x.t, x.i, '<span class="mvx"><span class="was">' + x.rank + '</span><i class="up"></i><b>' + x.would + '</b></span><span class="say">held back by <b>' + esc(x.label) + "</b>, " +
          env.fmt(x.value, unit(env, x.id)) + (pct ? " (beats " + Math.round(x.part) + "%)" : "") + "</span>", "c3 wide3"); }).join(""),
      first ? "Each company outside the top " + f.n + " was scored again without its own weakest criterion and placed among the scores as they stand. " + f.found + " would be in the top " + f.n +
        "; the nearest are shown. Taking away anyone\u2019s worst figure raises their score, so the count means little: the list is where to look. Whether the one figure is temporary, or matters as much as you weighted it, is a question for the filings." : "");
  }

  // --------------------------------------------------------------- pairs
  function pairs(a, env) {
    var p = a.pairs; if (!p) return "";
    if (p.all) return section("sec-pairs", "Same industry, same score, different price", "This screen ranks on price alone, so there is nothing else to match two companies on.", "", "");
    var first = p.names[0], side = function (x, cls) {
      return '<button class="side ' + cls + (x.t === env.sel ? " sel" : "") + '" data-t="' + esc(x.t) + '"><b>' + esc(x.t) + "</b><span>rank " + x.rank +
        (x.flags ? ' \u00b7 <em class="warn">' + x.flags + " " + plural(x.flags, "flag", "flags") + "</em>" : "") + '</span><strong>' + rate(x.y) + "</strong></button>"; };
    var finding = first ? esc(first.cheap.t) + " and " + esc(first.dear.t) + " score alike. One yields " + rate(first.cheap.y) + " on its price and the other " + rate(first.dear.y) + "."
      : "No two names in one industry score alike at very different prices.";
    return section("sec-pairs", "Same industry, same score, different price", finding,
      p.names.map(function (x) {
        return '<div class="pair"><span class="label">' + esc(x.sector) + "</span>" + side(x.cheap, "cheap") + '<span class="vs">' + x.ratio.toFixed(1) + "\u00d7</span>" + side(x.dear, "dear") + "</div>"; }).join(""),
      "Pairs from the top quarter of the ranking, in one sector and one industry group, whose scores are within " + (a.method === "zscore" ? p.near + " standard deviations" : p.near + " points") + " of each other" +
        (p.priced.length ? ", judged without " + p.priced.map(esc).join(", ") + " because a screen that ranks on price cannot also be asked which name is cheaper" : "") + ". The figure is " +
        esc(p.label) + ": what the business earns on what the market asks for it. A pair is only shown where the dearer side still earns " + rate(p.floor) + " on its price; under that the comparison is with nearly nothing. " +
        "A name marked with flags is in the section above, and a cheap price with flags on it is often cheap for that reason.");
  }

  // --------------------------------------------------------------- notes
  function notes(a, env) {
    var n = a.notes; if (!n) return "";
    var ranked = n.names.filter(function (x) { return x.rank != null; });
    return section("sec-notes", "What the research notes found",
      n.names.length + " " + plural(n.names.length, "company", "companies") + " here " + plural(n.names.length, "has", "have") + " a full research note.",
      n.names.map(function (x) {
        var held = env.D.notes[x.t] || {};
        return who(env, x.t, x.i, '<span class="quote">' + (held.title ? "<i>" + esc(held.title) + "</i>" : "") + "<q>" + esc(x.finding) + "</q><small>" + (x.rank == null ? "Not ranked on this screen" : "Ranked " + x.rank + " of " + n.of) +
          (x.metric && x.value ? " \u00b7 " + esc(x.metric) + " " + esc(x.value) + (x.record ? ", filed " + esc(x.record) : "") : "") + "</small></span>", "c2 tall"); }).join("") +
        (env.D.researcher ? '<a class="lnk" href="' + esc(env.D.researcher) + '" target="_blank" rel="noopener">Read the notes in Asset Researcher</a>' : ""),
      "Each line is the note\u2019s own finding, as written: the one thing that note says which the screen\u2019s numbers do not. The screen ranks " + env.D.companies.length +
      " companies on figures; a note reads one company\u2019s filings end to end." + (ranked.length < n.names.length ? " A company not ranked here is left out by this screen\u2019s sectors, filters or data." : ""), true);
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
    else if (el.clientWidth) plotWidth = Math.min(560, (el.clientWidth - 112) / 2);
    var one = past(a, env) + moved(a, env) + robust(a, env) + overlap(a, env);
    var two = price(a, env) + pairs(a, env) + against(a, env);
    var three = flaw(a, env) + left(a, env) + notes(a, env);
    morph(el, lead(a) +
      chapter(1, "Does it hold up?", "Against last year, against your own choice of weights, and against plain styles.") + '<div class="an-grid">' + one + "</div>" +
      (two ? chapter(2, "What is already in the price?", "What the price, short sellers, insiders and the accounts say of the names on top.") + '<div class="an-grid">' + two + "</div>" : "") +
      chapter(3, "Where to look next", "Names the ranking nearly found, names it left out, and what has been written.") + '<div class="an-grid">' + three + "</div>");
    // The plot is drawn to the width it was given. If that was a guess, draw again.
    var now = el.querySelector(".plot");
    if (now && now.clientWidth && Math.abs(now.clientWidth - plotWidth) > 2) { plotWidth = now.clientWidth; draw(el, a, env); }
  }

  /* One finding, for the line under the screen's summary. */
  function tease(a) {
    if (!a) return "";
    var p = a.past, r = a.robust, g = a.against;
    if (p && p.ok) {
      var t = Math.abs(p.gap * 100).toFixed(1), side = a.short ? "most suspect quarter" : "top quarter";
      return "A year on, the typical name in this screen\u2019s " + side + " is " + (+t === 0 ? "level with" : t + " points " + (p.gap > 0 ? "ahead of" : "behind")) +
        " the typical name on the list (" + signed(p.quarters[0].median) + " against " + signed(p.all.median) + ")";
    }
    if (r && !r.fixed) return r.core + " of the top " + r.n + " hold their place in at least nine reweightings out of ten";
    if (g && g.names.length) return g.names.length + " of the top " + g.n + " are flagged";
    return "See where this ranking leads";
  }

  /* Everything the analysis says about ONE company, for the panel that
     opens when it is clicked. The sections above are organised by
     question; someone who has opened a name wants them by name. */
  function dossier(a, env, r) {
    if (!a) return "";
    var t = r.t, ctx = env.ctx, lines = [], first = function (xs) { return (xs || []).filter(function (x) { return x.t === t; })[0]; };
    var value = function (id) { var ci = ctx.index[id]; return ci == null ? null : env.D.V[ci][r.i]; };
    var p = a.past;
    if (p && p.ok && p.was[t] != null) {
      var ret = env.D.then.ret[r.i];
      lines.push(["A year ago", "Ranked " + p.was[t] + " then, " + r.rank + " now" + (ret == null ? "." : ". It has returned " + signed(ret) + " since, against " + signed(p.all.median) + " for the typical company.")]);
    }
    var rb = a.robust && !a.robust.fixed ? first(a.robust.names) || first(a.robust.knocking) : null;
    if (rb) lines.push(["Weights", "In the top " + a.robust.n + " in " + share(rb.stay) + " of " + a.robust.runs + " reweightings" + (rb.lean ? ". Leans most on " + rb.lean.label + "." : ".")]);
    var need = value("implied_growth"), gap = value("expectations_gap");
    if (need != null && gap != null) lines.push(["Price", "The price needs free cash flow to grow " + rate(need) + " a year. It has grown " + rate(need - gap) + ". " + (gap < 0 ? "Priced for less than it has done." : "Priced for more than it has done.")]);
    var flags = root.Analysis ? root.Analysis.flagger(ctx, null).read(r.i) : { flags: [], tested: 0 };
    if (flags.flags.length) lines.push(["Against it", flags.flags.map(function (f) { return KIND[f.kind] + ": " + flagText(env, f); }).join(". ") + "."]);
    else if (flags.tested) lines.push(["Against it", "Nothing flagged on the " + flags.tested + " " + plural(flags.tested, "test", "tests") + " that could be read."]);
    var fl = a.flaw && first(a.flaw.names);
    if (fl) lines.push(["One criterion away", "Would rank " + ordinal(fl.would) + " without its " + fl.label + "."]);
    var pair = a.pairs && (a.pairs.names || []).filter(function (x) { return x.cheap.t === t || x.dear.t === t; })[0];
    if (pair) { var other = pair.cheap.t === t ? pair.dear : pair.cheap;
      lines.push(["Pair", "Scores like " + other.t + " (rank " + other.rank + "), which yields " + rate(other.y) + " on its price against " + rate((pair.cheap.t === t ? pair.cheap : pair.dear).y) + " here."]); }
    var note = env.D.notes && env.D.notes[t];
    if (note) lines.push(["Research note", "\u201c" + note.finding + "\u201d"]);
    if (!lines.length) return "";
    return '<h4><span class="label">What the analysis says</span></h4><dl class="dos">' + lines.map(function (l) {
      return "<div><dt>" + esc(l[0]) + "</dt><dd>" + esc(l[1]) + "</dd></div>"; }).join("") + "</dl>" +
      (note && note.url ? '<a class="lnk" href="' + esc(note.url) + '" target="_blank" rel="noopener">Read the note in Asset Researcher</a>' : "");
  }

  root.AnalysisView = { draw: draw, tease: tease, sync: sync, signed: signed, dossier: dossier };
})(typeof self !== "undefined" ? self : this);
