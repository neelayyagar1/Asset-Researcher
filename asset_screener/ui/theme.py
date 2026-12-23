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
.as-strip.good i { background: var(--positive); width: 3px; }
.as-strip.bad i { background: var(--negative); width: 3px; }
.as-meter.good i { background: var(--positive); }
.as-meter.bad i { background: var(--negative); }
.as-at { font-family: var(--mono); font-size: 11.5px; margin-left: 10px;
  color: var(--shell-mute); font-feature-settings: "tnum" 1;
  display: inline-block; min-width: 22px; text-align: right; }
.as-at.good { color: var(--positive); font-weight: 600; }
.as-at.bad { color: var(--negative); font-weight: 600; }
/* Eight family tables down one page: fixed columns, so the figures and
   the marks line up from the first table to the last. */
table.as-profile { table-layout: fixed; min-width: 640px; }
table.as-profile th:nth-child(1) { width: 40%; }
table.as-profile th:nth-child(2) { width: 14%; }
table.as-profile th:nth-child(3), table.as-profile th:nth-child(4) { width: 23%; }
.as-wrap:focus-visible { outline: 2px solid var(--shell-focus);
  outline-offset: 2px; }
svg.as-chart .bar.good { fill: var(--positive); }
svg.as-chart .bar.bad { fill: var(--negative); }

.as-standouts { display: grid; grid-template-columns: 1fr 1fr; gap: 0 40px;
  margin: 14px 0 4px; max-width: 760px; }
[data-testid="stAppViewContainer"] .as-standouts h3 {
  font-family: var(--sans) !important; font-size: 13px !important;
  font-weight: 600 !important; letter-spacing: 0; line-height: 1.4;
  margin: 0 0 4px; padding: 0; }
[data-testid="stAppViewContainer"] .as-standouts h3.good,
.as-standouts b.good { color: var(--positive); }
[data-testid="stAppViewContainer"] .as-standouts h3.bad,
.as-standouts b.bad { color: var(--negative); }
.as-standouts ul { list-style: none; margin: 0; padding: 0;
  border-top: 1px solid var(--shell-line-2); }
[data-testid="stAppViewContainer"] .as-standouts ul,
[data-testid="stAppViewContainer"] .as-standouts li {
  margin-left: 0; padding-left: 0; }
.as-standouts li { display: flex; justify-content: space-between;
  font-family: var(--sans); font-size: 13px; color: var(--shell-ink);
  padding: 5px 0; border-bottom: 1px solid var(--shell-line-2); }
.as-standouts li b { font-family: var(--mono); font-weight: 600; }
.as-standouts li.quiet { color: var(--shell-mute); }

.as-step { border-top: 1px solid var(--shell-ink); padding-top: 10px;
  margin-top: 8px; min-height: 92px; }
[data-testid="stAppViewContainer"] .as-step h2 {
  font-family: var(--shell-display) !important; font-weight: 300 !important;
  font-size: 22px !important; line-height: 1.25; margin: 0 0 4px;
  padding: 0; color: var(--shell-ink); }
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
/* The host and the shell both restate h3 at a higher specificity than a
   lone class, so this heading was rendering in the research note's serif
   at weight 500 - heavier and larger than the page title above it. It is
   the shell's display face, one step under the page title. */
[data-testid="stAppViewContainer"] h3.as-fam {
  font-family: var(--shell-display) !important; font-weight: 300 !important;
  font-size: 20px !important; line-height: 1.25 !important;
  letter-spacing: -.01em; color: var(--shell-ink);
  margin: 26px 0 2px; padding: 0; }
.as-sub { font-family: var(--sans); font-size: 11.5px;
  color: var(--shell-mute); }
.as-figtitle { font-family: var(--sans); font-size: 13px; font-weight: 600;
  color: var(--shell-ink); margin-bottom: 6px; }
/* Headings written as markup pick up the host's "link to heading"
   control, which is a documentation-site affordance, not this page's. */
[data-testid="stHeaderActionElements"] { display: none; }

/* ----------------------------------------------------------- controls */
/* One secondary and one primary, wherever the host nests the button. A
   button with a tooltip is wrapped once more, which took it out of the
   shell's child selector and left Save and Download in the host's
   rounded grey beside two square buttons on the same row. */
.stButton button, .stDownloadButton button, .stFormSubmitButton button {
  font-family: var(--sans); font-size: 13px; font-weight: 500;
  letter-spacing: -.005em; border-radius: 0; min-height: 40px;
  box-shadow: none; white-space: nowrap;
  border: 1px solid var(--shell-btn-line); background: var(--shell-panel);
  color: var(--shell-ink);
  transition: background-color 120ms var(--ease),
    border-color 120ms var(--ease); }
.stButton button:hover, .stDownloadButton button:hover,
.stFormSubmitButton button:hover {
  background: var(--shell-hover); border-color: var(--shell-ink);
  color: var(--shell-ink); }
.stButton button[kind="primary"],
.stFormSubmitButton button[kind="primaryFormSubmit"] {
  background: var(--shell-ink); border-color: var(--shell-ink);
  color: var(--shell-on-ink); }
.stButton button[kind="primary"]:hover,
.stFormSubmitButton button[kind="primaryFormSubmit"]:hover {
  background: var(--shell-ink-hover); border-color: var(--shell-ink-hover);
  color: var(--shell-on-ink); }
.stButton button:focus-visible, .stDownloadButton button:focus-visible,
.stFormSubmitButton button:focus-visible,
[data-testid="stButtonGroup"] button:focus-visible {
  outline: 2px solid var(--shell-focus) !important; outline-offset: 2px;
  box-shadow: none !important; }
.stButton button:disabled { color: var(--shell-mute);
  border-color: var(--shell-line-2); background: var(--shell-sink); }

/* A drawer is a line you can open, not a card. */
[data-testid="stExpander"] { background: transparent; border: 0;
  border-top: 1px solid var(--shell-line-2);
  border-bottom: 1px solid var(--shell-line-2); }
[data-testid="stExpander"] details { border: 0; border-radius: 0;
  background: transparent; }
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary p {
  font-family: var(--sans); font-size: 13px; font-weight: 500;
  color: var(--shell-ink); }
[data-testid="stExpander"] summary { padding-left: 0; }
[data-testid="stExpander"] summary:focus-visible {
  outline: 2px solid var(--shell-focus); outline-offset: 2px; }

/* The dialog and its tabs, which the host draws in its own face. */
[data-testid="stDialog"] div[role="dialog"] h2,
[data-testid="stDialog"] div[role="dialog"] p,
[data-testid="stDialog"] div[role="dialog"] label,
.stTabs [data-baseweb="tab"] p, [data-testid="stCheckbox"] p,
[data-testid="stRadio"] p {
  font-family: var(--sans); }
[data-testid="stDialog"] div[role="dialog"] h2 { font-size: 16px;
  font-weight: 600; }
.stTabs [data-baseweb="tab"] p { font-size: 13px; }
.stTabs [data-baseweb="tab"][aria-selected="true"] { color: var(--shell-ink); }
.stTabs [data-baseweb="tab-highlight"] { background-color: var(--shell-ink); }
[data-testid="stCheckbox"] p { font-size: 13px; }

/* Figures typed by the reader are figures. */
textarea[aria-label="Holdings"], textarea[aria-label="Formula"] {
  font-family: var(--mono); font-size: 12.5px; }
/* The host's size limit is its own, and far above anything this accepts. */
[data-testid="stFileUploaderDropzoneInstructions"] small,
[data-testid="stFileUploaderDropzone"] small { display: none; }
.as-ref { font-family: var(--sans); font-size: 12px;
  color: var(--shell-soft); line-height: 1.9; }
.as-ref dt { font-family: var(--mono); font-size: 11.5px;
  color: var(--shell-ink); float: left; clear: left; width: 210px; }
.as-ref dd { margin: 0 0 0 220px; }

/* ------------------------------------------------------------ charts */
.as-figure { margin: 14px 0 6px; max-width: 560px; }
.as-figure.wide { max-width: 980px; }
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
/* A halo in the ground colour, so a name stays readable over the dots. */
svg.as-chart text.mark-label { fill: var(--shell-accent); font-weight: 600;
  paint-order: stroke; stroke: var(--shell-bg); stroke-width: 3px;
  stroke-linejoin: round; }
svg.as-chart text.num { font-family: var(--mono); }
svg.as-chart text.axis-title { fill: var(--shell-soft); font-size: 11.5px; }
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
