"""The screen's own styles, on the shell's tokens.

Asset Screener wears the same shell as Asset Researcher: the same
ground, the same three type families, the same hairlines-not-cards
rule. So this file declares no colours and no fonts of its own. Every
value is a token the shared stylesheet already defines, which is what
keeps the two products from drifting into two design systems - a new
colour here would be a second palette, and the suite fails on one.

What it adds is the furniture a screen needs and a research note does
not: a dense ranking table, a meter under a figure, a standing on a
track, and the chart classes.
"""

from __future__ import annotations

_CSS = """
/* A screen is a table, and a table wants width. The research note reads
   at 1120px because prose does; a ranking with eight criteria across
   does not fit there without scrolling sideways on a laptop. The column
   is the one token this product sets differently, and it is still ONE
   column - the bar, the page and the closing band all follow it. */
:root { --shell-col: 1400px; }

/* The host paints two controls in its primary colour: the chosen
   segment of the navigation and every chip in a multi-select. On this
   page that put a saturated blue on a dozen things at once, which is a
   second accent by another name. Both are ink and chip here, so the
   accent stays where the shell reserves it. */
[data-testid="stButtonGroup"] button[data-variant="segmented_control"] {
  font-family: var(--sans); font-size: 13px; }
[data-testid="stButtonGroup"] button[aria-checked="true"] {
  background: var(--shell-ink) !important;
  border-color: var(--shell-ink) !important;
  color: var(--shell-on-ink) !important; }
[data-testid="stButtonGroup"] button[aria-checked="true"] * {
  color: var(--shell-on-ink) !important; }
[data-testid="stMultiSelect"] span[data-tag] {
  background: var(--shell-chip) !important;
  border: 1px solid var(--shell-line-2);
  color: var(--shell-ink) !important; }
[data-testid="stMultiSelect"] span[data-tag] * {
  color: var(--shell-ink) !important; fill: var(--shell-soft) !important; }

/* ------------------------------------------------------------ tables */
.as-wrap { overflow-x: auto; margin: 6px 0 4px;
  border-top: 1px solid var(--shell-line-2); }
table.as-table { width: 100%; border-collapse: collapse;
  font-family: var(--sans); font-size: 12.5px; }
table.as-table th { text-align: left; font-weight: 500;
  color: var(--shell-mute); font-size: 11px; letter-spacing: .02em;
  padding: 9px 12px; background: var(--shell-sink);
  border-bottom: 1px solid var(--shell-line-2); white-space: nowrap;
  vertical-align: bottom; }
table.as-table th small { display: block; font-weight: 400;
  font-size: 10px; letter-spacing: 0; color: var(--shell-mute); }
table.as-table td { padding: 8px 12px; color: var(--shell-ink);
  border-bottom: 1px solid var(--shell-line); vertical-align: middle; }
table.as-table tr:hover td { background: var(--shell-row-hover); }
table.as-table th.num, table.as-table td.num { text-align: right;
  white-space: nowrap; }
table.as-table td.num, table.as-table td.tk, table.as-table td.rk {
  font-family: var(--mono); font-feature-settings: "tnum" 1;
  font-size: 12px; }
table.as-table td.tk { font-weight: 600; white-space: nowrap; }
table.as-table td.rk { color: var(--shell-mute); width: 1%; }
table.as-table td.who { min-width: 180px; }
table.as-table td.who small, table.as-table td small.why {
  display: block; color: var(--shell-mute); font-size: 11.5px;
  font-family: var(--sans); }
table.as-table td.lead { font-weight: 600; }
table.as-table td.quiet, table.as-table td .quiet {
  color: var(--shell-mute); }
table.as-table td.formula { font-family: var(--mono); font-size: 11px;
  color: var(--shell-soft); max-width: 340px; word-break: break-word; }
table.as-table td.said { color: var(--shell-soft); max-width: 420px;
  line-height: 1.5; }
table.as-table caption { caption-side: bottom; text-align: left;
  padding: 8px 0 0; color: var(--shell-mute); font-size: 11.5px; }

/* A figure with its standing under it: the value is what was filed, the
   rule is where that puts the company. Two facts, so two marks. */
.as-cell { display: inline-flex; flex-direction: column;
  align-items: flex-end; gap: 4px; }
.as-meter { display: block; width: 52px; height: 2px;
  background: var(--shell-line-2); position: relative; }
.as-meter i { position: absolute; left: 0; top: 0; bottom: 0;
  background: var(--shell-ink); }

.as-strip { display: inline-block; width: 132px; height: 11px;
  position: relative; border-bottom: 1px solid var(--shell-line-2);
  vertical-align: middle; }
.as-strip::before { content: ""; position: absolute; left: 50%;
  bottom: 0; width: 1px; height: 4px; background: var(--shell-line-2); }
.as-strip i { position: absolute; top: 0; width: 2px; height: 11px;
  background: var(--shell-ink); transform: translateX(-1px); }
.as-strip.empty { border-bottom-style: dashed; }
/* Strong and weak, in the shell's own positive and negative: the only
   two hues in the screen beside the accent, and they mean one thing
   each - top third, bottom third. */
.as-strip.good { border-bottom-color: var(--positive); }
.as-strip.good i { background: var(--positive); width: 3px; }
.as-strip.bad { border-bottom-color: var(--negative); }
.as-strip.bad i { background: var(--negative); width: 3px; }
svg.as-chart .bar.good { fill: var(--positive); }
svg.as-chart .bar.bad { fill: var(--negative); }

.as-standouts { display: grid; grid-template-columns: 1fr 1fr; gap: 0 40px;
  margin: 14px 0 4px; max-width: 760px; }
.as-standouts h4 { font-family: var(--sans); font-size: 11px; font-weight: 600;
  letter-spacing: .06em; text-transform: uppercase; margin: 0 0 4px; }
.as-standouts h4.good, .as-standouts b.good { color: var(--positive); }
.as-standouts h4.bad, .as-standouts b.bad { color: var(--negative); }
.as-standouts ul { list-style: none; margin: 0; padding: 0;
  border-top: 1px solid var(--shell-line-2); }
.as-standouts li { display: flex; justify-content: space-between;
  font-family: var(--sans); font-size: 13px; color: var(--shell-ink);
  padding: 5px 0; border-bottom: 1px solid var(--shell-line-2); }
.as-standouts li b { font-family: var(--mono); font-weight: 600; }
.as-standouts li.quiet { color: var(--shell-mute); }

.as-step { border-top: 1px solid var(--shell-ink); padding-top: 10px;
  margin-top: 8px; min-height: 92px; }
.as-step h3 { font-family: var(--shell-display); font-weight: 300;
  font-size: 22px; margin: 0 0 4px; color: var(--shell-ink); }
.as-step p { font-family: var(--sans); font-size: 13px; line-height: 1.5;
  color: var(--shell-soft); margin: 0; }
.as-share { font-family: var(--mono); font-size: 12.5px;
  color: var(--shell-mute); }
.as-quiet { font-family: var(--sans); font-size: 13px;
  color: var(--shell-soft); }

/* ------------------------------------------------------------- stats */
.as-stats { display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  border-top: 1px solid var(--shell-line-2);
  border-bottom: 1px solid var(--shell-line-2); margin: 10px 0 6px; }
.as-stat { padding: 12px 18px 12px 0; }
.as-stat .k { font-family: var(--sans); font-size: 11px;
  color: var(--shell-mute); }
.as-stat .v { font-family: var(--mono); font-size: 16px;
  color: var(--shell-ink); font-feature-settings: "tnum" 1;
  margin-top: 2px; }
.as-stat .n { font-family: var(--sans); font-size: 11px;
  color: var(--shell-mute); margin-top: 1px; }

/* -------------------------------------------------------------- text */
.as-note { font-family: var(--sans); font-size: 12.5px;
  color: var(--shell-soft); line-height: 1.55; max-width: 720px;
  margin: 4px 0 8px; }
.as-note b { color: var(--shell-ink); font-weight: 600; }
.as-note code, .as-ref code { font-family: var(--mono); font-size: 11.5px;
  background: var(--shell-chip); border-radius: var(--shell-r-sm);
  padding: 1px 5px; color: var(--shell-ink); }
.as-fam { font-family: var(--shell-display); font-weight: 300;
  font-size: 21px; letter-spacing: -.01em; color: var(--shell-ink);
  margin: 30px 0 2px; }
.as-ref { font-family: var(--sans); font-size: 12px;
  color: var(--shell-soft); line-height: 1.9; }
.as-ref dt { font-family: var(--mono); font-size: 11.5px;
  color: var(--shell-ink); float: left; clear: left; width: 210px; }
.as-ref dd { margin: 0 0 0 220px; }

/* ------------------------------------------------------------ charts */
.as-figure { margin: 14px 0 6px; max-width: 560px; }
.as-figure.wide { max-width: 900px; }
.as-figure.wide figcaption { font-size: 13px; max-width: 640px; }
.as-step p { margin-bottom: 10px; }
.as-figure figcaption { font-family: var(--sans); font-size: 11.5px;
  color: var(--shell-mute); margin-top: 4px; line-height: 1.5; }
svg.as-chart { width: 100%; height: auto; display: block; }
svg.as-chart .bar { fill: var(--shell-ink); }
svg.as-chart .bar.neg { fill: var(--shell-mute); }
svg.as-chart .track { fill: var(--shell-line); }
svg.as-chart .axis, svg.as-chart .grid { stroke: var(--shell-line-2);
  stroke-width: 1; }
svg.as-chart .frame { fill: none; stroke: var(--shell-line-2); }
svg.as-chart text { font-family: var(--sans); font-size: 10.5px;
  fill: var(--shell-mute); }
svg.as-chart text.label { fill: var(--shell-soft); font-size: 11px; }
svg.as-chart text.value { font-family: var(--mono); fill: var(--shell-ink); }
/* The one use of the accent in a chart: the company the reader asked
   about. An accent that marked more than one thing would be decoration. */
svg.as-chart .mark { stroke: var(--shell-accent); stroke-width: 1.5; }
svg.as-chart text.mark-label { fill: var(--shell-accent); font-weight: 600; }
svg.as-chart .dot { fill: var(--shell-mute); opacity: .5; }
svg.as-chart .dot.hot { fill: var(--shell-accent); opacity: 1; }

@media (max-width: 700px) {
  .as-ref dt { float: none; width: auto; }
  .as-ref dd { margin-left: 0; }
  table.as-table td.who { min-width: 120px; }
}
"""


def stylesheet() -> str:
    """One <style> element, written after the shared shell's."""
    return f"<style>{_CSS}</style>"
