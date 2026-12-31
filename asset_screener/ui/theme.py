"""The Screener's look: white, black, one blue.

The rules, which the tests hold this file to:

  Five text sizes - 11, 13, 16, 24, 40 - and nothing between them.
  Two families: a grotesk for titles, Inter for everything else. Figures
    are Inter with tabular, slashed zeros, never a monospace.
  One accent. Blue marks the thing you selected or can follow; it is
    never a fill behind text and never a primary button. Primary is black.
  Green and red mean better and worse than the group, and nothing else.
  Hairlines separate; nothing is a card. A shadow is allowed only under
    something that floats over the page.
  6px corners on buttons, 4px on fields. Nothing rounder.
  Colour, border and fill may move (150ms). Layout never does.

Every colour is declared once, in the token block at the top. A hex
value anywhere below it fails the suite.
"""

from __future__ import annotations

_FONTS = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=Inter:wght@400;500;600&"
    "family=Space+Grotesk:wght@500;600&display=swap');"
)

TOKENS = """
:root {
  --bg: #ffffff; --surface: #f9f9f9; --ink: #000000; --ink2: #666666;
  --line: #e4e4e4; --line2: #c9c9c9;
  --accent: #004dff; --wash: #e6edff;
  --good: #0f7a4d; --bad: #c2371d; --warn: #8a5a00;
  --t1: 11px; --t2: 13px; --t3: 16px; --t4: 24px; --t5: 40px;
  --s1: 4px; --s2: 8px; --s3: 12px; --s4: 16px; --s5: 24px; --s6: 32px; --s7: 48px;
  --r: 6px; --r-field: 4px;
  --ui: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
  --display: 'Space Grotesk', 'Inter', system-ui, sans-serif;
  --ease: cubic-bezier(.4, 0, .2, 1);
  --float: 0 0 0 1px rgba(0, 0, 0, .08), 0 2px 2px rgba(0, 0, 0, .04),
    0 8px 16px -4px rgba(0, 0, 0, .08);
  --col: 1200px;
}
"""

_CSS = """
/* ------------------------------------------------------------ the host */
html, body, [data-testid="stAppViewContainer"], [data-testid="stApp"] {
  background: var(--bg); color: var(--ink); }
body, [data-testid="stAppViewContainer"] { font-family: var(--ui);
  font-size: var(--t2); line-height: 1.45; -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums slashed-zero;
  font-feature-settings: "tnum" 1, "zero" 1; }
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"],
[data-testid="stStatusWidget"], [data-testid="stHeaderActionElements"],
[data-testid="stSidebarCollapsedControl"], footer { display: none !important; }
[data-testid="stMainBlockContainer"], .block-container { max-width: none;
  padding: 0 0 var(--s7); }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
  gap: 0; }
[data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li, [data-testid="stCaptionContainer"] {
  font-family: var(--ui); font-size: var(--t2); line-height: 1.45; }
[data-testid="stMarkdownContainer"] { color: var(--ink); }
[data-testid="stMarkdownContainer"] p { margin: 0; }
/* The host pulls each block of text up by the paragraph margin it
   expects underneath. There is none here, so the pull is undone. */
[data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"] {
  margin-bottom: 0; }
[data-testid="stMarkdownContainer"] a { color: var(--accent);
  text-decoration: none; }
[data-testid="stMarkdownContainer"] a:hover { text-decoration: underline; }
[data-testid="stAppViewContainer"] h1, [data-testid="stAppViewContainer"] h2,
[data-testid="stAppViewContainer"] h3 { font-family: var(--display);
  color: var(--ink); padding: 0; margin: 0; text-wrap: balance; }
[data-testid="stAppViewContainer"] h1 { font-size: var(--t5); font-weight: 500;
  letter-spacing: -.02em; line-height: 1.1; }
[data-testid="stAppViewContainer"] h2 { font-size: var(--t4); font-weight: 600;
  letter-spacing: -.01em; line-height: 1.2; }
[data-testid="stAppViewContainer"] h3 { font-size: var(--t3); font-weight: 600;
  letter-spacing: -.01em; line-height: 1.3; }
:focus-visible { outline: 2px solid var(--accent) !important;
  outline-offset: 2px; box-shadow: none !important; }

/* --------------------------------------------------------------- pages */
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
  min-height: calc(100vh - var(--s7)); min-height: calc(100svh - var(--s7)); }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] >
  [data-testid="stElementContainer"]:has(.as-close) { margin-top: auto; }
.st-key-page { max-width: var(--col); margin: 0 auto;
  padding: var(--s6) var(--s6) 0; width: 100%; }
.st-key-page { gap: var(--s4); }
.st-key-analysis { max-width: var(--col); margin: 0 auto; width: 100%;
  padding: var(--s5) var(--s6) 0; gap: var(--s4); }
/* The portfolio: a rail and a page, as the screen is. The page already
   fills the window under the bar, so the container's own foot padding
   is 48px more than the window: the page opened scrollable by exactly
   that, and sat with its heading half under the bar. */
[data-testid="stMainBlockContainer"]:has(.st-key-pf) { padding-bottom: 0; }
.st-key-pf { width: 100%; }
.st-key-pf [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-pf_rail) {
  display: grid; grid-template-columns: 336px minmax(0, 1fr); gap: 0;
  align-items: stretch; min-height: calc(100vh - 49px);
  min-height: calc(100svh - 49px); }
.st-key-pf [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-pf_rail)
  > [data-testid="stColumn"] { width: auto !important; min-width: 0 !important;
  flex: none !important; }
.st-key-pf [data-testid="stColumn"]:has(> div > .st-key-pf_rail),
.st-key-pf [data-testid="stColumn"]:has(.st-key-pf_rail):not(:has(.st-key-pf_main)) {
  background: var(--surface); border-right: 1px solid var(--line); }
.st-key-pf_rail { padding: var(--s5); gap: var(--s3); }
.st-key-pf_rail [data-testid="stElementContainer"]:has(.as-railhead):not(:first-child) {
  margin-top: var(--s4); padding-top: var(--s5); border-top: 1px solid var(--line); }
.st-key-pf_main { padding: var(--s6) var(--s6) var(--s7); gap: var(--s4);
  max-width: 1120px; }
.st-key-pf_main iframe { display: block; width: 100%; border: 0; }
.st-key-topbar { border-bottom: 1px solid var(--line); padding: 0 var(--s5);
  background: var(--bg); }
/* The bar stays put. It is the wrapper that has to stick: the bar is
   as tall as its own wrapper and has nowhere to stick within it. */
[data-testid="stLayoutWrapper"]:has(> .st-key-topbar) { position: sticky; top: 0;
  z-index: 100; }
.st-key-topbar [data-testid="stHorizontalBlock"] { align-items: center;
  flex-wrap: nowrap; min-height: 48px; }
.st-key-topbar [data-testid="stWidgetLabel"] { display: none; }
.st-key-topbar [role="radiogroup"] { gap: var(--s5); flex-wrap: nowrap; }
a.as-brand, a.as-brand:hover, a.as-brand:visited { color: var(--ink); text-decoration: none; }
.as-brand { font-family: var(--display); font-size: var(--t3); font-weight: 600;
  letter-spacing: -.01em; white-space: nowrap; }
.as-asof { font-size: var(--t1); color: var(--ink2); white-space: nowrap;
  text-align: right; }
/* The three places, drawn as tabs: no pills, a slim black underline. */
.st-key-topbar [data-testid="stButtonGroup"] { gap: var(--s5); }
.st-key-topbar [data-testid="stButtonGroup"] button { background: none !important;
  border: 0 !important; border-radius: 0 !important; height: 48px; padding: 0;
  min-height: 0; box-shadow: inset 0 -2px 0 transparent;
  color: var(--ink2) !important; font-family: var(--ui); font-size: var(--t2);
  transition: color 150ms var(--ease), box-shadow 150ms var(--ease); }
.st-key-topbar [data-testid="stButtonGroup"] button * { color: inherit !important;
  font-size: var(--t2); }
.st-key-topbar [data-testid="stButtonGroup"] button:hover { color: var(--ink) !important; }
.st-key-topbar [data-testid="stButtonGroup"] button[aria-checked="true"] {
  color: var(--ink) !important; font-weight: 500; background: none !important;
  box-shadow: inset 0 -2px 0 var(--ink); }
.st-key-topbar .stButton button { border: 0; background: none; min-height: 32px;
  color: var(--ink2); padding: 0 var(--s2); }
/* The last thing in the bar ends where the page's content ends. */
.st-key-topbar [data-testid="stColumn"]:last-child .stButton { display: flex; justify-content: flex-end; }
.st-key-topbar [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"] { align-items: flex-end; }
.st-key-topbar [data-testid="stColumn"]:last-child .stButton button { flex: none; white-space: nowrap; width: max-content; min-width: max-content; margin-right: calc(-1 * var(--s2)); }
.st-key-topbar [data-testid="stColumn"]:last-child .stButton button p { white-space: nowrap; overflow: visible; }
.st-key-topbar .stButton button:hover { color: var(--ink); background: var(--surface); }

.as-head { display: flex; align-items: flex-end; justify-content: space-between;
  gap: var(--s5); }
.as-head p, .as-lede { font-size: var(--t3); color: var(--ink2); line-height: 1.5;
  margin: var(--s2) 0 0 !important; max-width: 64ch; text-wrap: pretty; }
.as-head .side { text-align: right; white-space: nowrap; }
.as-head .side b { display: block; font-family: var(--display);
  font-size: var(--t5); font-weight: 500; letter-spacing: -.02em; line-height: 1; }
.as-head .side span { font-size: var(--t2); color: var(--ink2); }
.as-eyebrow { font-size: var(--t2); color: var(--ink2); margin-bottom: var(--s1); }
.as-section { margin-top: var(--s5); padding-top: var(--s5);
  border-top: 1px solid var(--line); }
.as-section.as-norule { margin-top: 0; border-top: 0; }
.as-rule { margin-top: var(--s5); border-top: 1px solid var(--line); }
.as-section p { color: var(--ink2); margin-top: var(--s1) !important; }
[data-testid="stAppViewContainer"] h3.as-fam { margin: var(--s5) 0 var(--s1); }
.as-note { font-size: var(--t2); color: var(--ink2); line-height: 1.5;
  max-width: 72ch; margin: 0; }
.as-note b { color: var(--ink); font-weight: 500; }
.as-note code, .as-ref code { font-family: var(--ui); font-size: var(--t2);
  background: var(--surface); border-radius: var(--r-field); padding: 1px 5px;
  color: var(--ink); }
.as-ref dt { color: var(--ink); font-weight: 500; }
.as-sub, .as-quiet, .as-share { font-size: var(--t2); color: var(--ink2); }
.as-figtitle { font-size: var(--t2); font-weight: 600; margin-bottom: var(--s2); }
.as-empty { padding: var(--s5) 0; color: var(--ink2); font-size: var(--t3);
  line-height: 1.5; max-width: 52ch; }
.as-empty b { display: block; font-family: var(--display); color: var(--ink);
  font-size: var(--t4); font-weight: 600; letter-spacing: -.01em;
  margin-bottom: var(--s2); }
.as-status { padding: var(--s3) var(--s4); border: 1px solid var(--line);
  border-radius: var(--r); font-size: var(--t2); color: var(--ink2);
  display: flex; gap: var(--s3); align-items: baseline; }
.as-status b { color: var(--ink); font-weight: 600; white-space: nowrap; }
.as-status.ok b { color: var(--good); }
.as-status.warn b { color: var(--warn); }
.as-status.bad b { color: var(--bad); }
.as-close { max-width: calc(var(--col) - 2 * var(--s6));
  width: calc(100% - 2 * var(--s6)); margin: var(--s7) auto 0;
  padding: var(--s4) 0 0; border-top: 1px solid var(--line);
  font-size: var(--t1); color: var(--ink2); display: flex;
  justify-content: space-between; gap: var(--s5); }

/* A screen you can open: its name, one line, and how much is in it.
   As many across as the window has room for, each ending in its button. */
.st-key-presets [data-testid="stHorizontalBlock"] { display: grid;
  grid-template-columns: repeat(auto-fill, minmax(216px, 1fr));
  gap: var(--s5) var(--s5); align-items: stretch; }
.st-key-presets [data-testid="stColumn"] { width: auto !important;
  min-width: 0 !important; flex: none !important;
  border-top: 1px solid var(--ink); padding-top: var(--s3); }
.st-key-presets [data-testid="stColumn"] > [data-testid="stVerticalBlock"] {
  height: 100%; gap: var(--s3); }
.st-key-presets [data-testid="stElementContainer"]:has(.stButton) { margin-top: auto; }
.as-card { padding: 0; }
.as-pre { font-family: var(--ui); font-size: var(--t2); line-height: 1.6;
  background: var(--surface); border-radius: var(--r-field); color: var(--ink);
  padding: var(--s3) var(--s4); margin: var(--s2) 0; white-space: nowrap;
  overflow-x: auto; max-width: 72ch; }
table.as-table td.who small.id { color: var(--ink2); font-size: var(--t1); }
.as-card b { display: block; font-family: var(--display); font-size: var(--t3);
  font-weight: 600; letter-spacing: -.01em; }
.as-card span { display: block; color: var(--ink2); margin-top: var(--s1);
  line-height: 1.45; }
.as-card small { display: block; font-size: var(--t1); color: var(--ink2);
  margin-top: var(--s2); }
.as-row b { font-weight: 600; }

/* ------------------------------------------------------------ controls */
.stButton button, .stDownloadButton button, .stFormSubmitButton button {
  font-family: var(--ui); font-size: var(--t2); font-weight: 500;
  border-radius: var(--r); min-height: 34px; padding: 0 var(--s4);
  box-shadow: none; white-space: nowrap; border: 1px solid var(--line);
  background: var(--bg); color: var(--ink);
  transition: background-color 150ms var(--ease), border-color 150ms var(--ease),
    transform 150ms var(--ease); }
[data-testid="stAppViewContainer"] button [data-testid="stMarkdownContainer"],
[data-testid="stAppViewContainer"] button [data-testid="stMarkdownContainer"] p {
  font-size: var(--t2); font-weight: inherit; color: inherit; }
.stButton button:hover, .stDownloadButton button:hover,
.stFormSubmitButton button:hover { background: var(--surface);
  border-color: var(--line2); color: var(--ink); }
.stButton button:active, .stDownloadButton button:active,
.stFormSubmitButton button:active { transform: scale(.98); }
.stButton button[kind="primary"],
.stFormSubmitButton button[kind="primaryFormSubmit"] { background: var(--ink);
  border-color: var(--ink); color: var(--bg); }
.stButton button[kind="primary"]:hover,
.stFormSubmitButton button[kind="primaryFormSubmit"]:hover { background: var(--ink);
  border-color: var(--ink); color: var(--bg); opacity: .86; }
.stButton button[kind="tertiary"] { border-color: transparent; background: none;
  color: var(--ink2); padding: 0 var(--s2); }
.stButton button[kind="tertiary"]:hover { color: var(--ink);
  background: var(--surface); border-color: transparent; }
.stButton button:disabled { opacity: .4; }

[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {
  font-family: var(--ui); font-size: var(--t2) !important; font-weight: 500;
  color: var(--ink); }
[data-testid="stTextInput"] input, [data-testid="stNumberInput"] input,
[data-testid="stTextArea"] textarea { font-family: var(--ui);
  font-size: var(--t2); color: var(--ink); }
[data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
[data-testid="stNumberInputContainer"],
[data-testid="stSelectbox"] > div > div {
  background: var(--bg) !important; border: 1px solid var(--line) !important;
  border-radius: var(--r-field) !important; box-shadow: none !important;
  transition: border-color 150ms var(--ease); }
[data-testid="stTextInputRootElement"]:hover,
[data-testid="stTextAreaRootElement"]:hover,
[data-testid="stSelectbox"] > div > div:hover {
  border-color: var(--line2) !important; }
[data-testid="stTextInputRootElement"]:focus-within,
[data-testid="stTextAreaRootElement"]:focus-within,
[data-testid="stSelectbox"] > div > div:focus-within {
  border-color: var(--ink) !important; }
[data-testid="stTextInputRootElement"] input:focus-visible,
[data-testid="stTextAreaRootElement"] textarea:focus-visible,
[data-testid="stSelectbox"] input:focus-visible { outline: 0 !important; }
[data-testid="stSelectbox"] input, [data-testid="stSelectbox"] [value] {
  font-family: var(--ui); font-size: var(--t2); }
.st-key-topbar [data-testid="stSelectbox"] > div > div {
  background: var(--surface) !important; border-color: transparent !important; }
.st-key-topbar [data-testid="stSelectbox"] > div > div:focus-within {
  background: var(--bg) !important; border-color: var(--ink) !important; }
[data-testid="stSelectbox"] [data-baseweb="select"] * { font-family: var(--ui);
  font-size: var(--t2); }
[data-baseweb="popover"] [role="listbox"] { box-shadow: var(--float);
  border-radius: var(--r); }
[data-baseweb="popover"] [role="option"] { font-family: var(--ui);
  font-size: var(--t2); }
[data-testid="InputInstructions"] { display: none; }
[data-testid="stForm"] { border: 0; padding: 0; }
textarea[aria-label="Holdings"], textarea[aria-label="Formula"] {
  line-height: 1.6; }

/* A chosen item in a list of several: black, as every chosen thing is. */
[data-baseweb="tag"] { background: var(--ink) !important; border-radius: var(--r-field) !important;
  font-family: var(--ui); }
[data-baseweb="tag"] span, [data-baseweb="tag"] svg { color: var(--bg) !important;
  fill: var(--bg) !important; font-size: var(--t2); }
[data-testid="stMultiSelect"] > div > div { background: var(--bg) !important;
  border: 1px solid var(--line) !important; border-radius: var(--r-field) !important;
  box-shadow: none !important; }
[data-testid="stMultiSelect"] > div > div:focus-within { border-color: var(--ink) !important; }
[data-testid="stMultiSelect"] input { font-family: var(--ui); font-size: var(--t2); }
[data-testid="stMultiSelect"] input:focus-visible { outline: 0 !important; }
/* Three controls in one row: one height, and the last one ends where
   the page does. */
.st-key-compare_bar [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"] {
  align-items: flex-end; }
.st-key-compare_bar .stButton button,
.st-key-compare_bar [data-testid="stButtonGroup"] button { min-height: 40px; height: 40px; }
.st-key-compare_bar { margin-bottom: var(--s2); }
.st-key-stands_bar [data-testid="stColumn"]:last-child [data-testid="stVerticalBlock"] {
  align-items: flex-end; }

/* A choice between a few things: quiet cells, the chosen one in black. */
[data-testid="stButtonGroup"] button { font-family: var(--ui);
  font-size: var(--t2); border-radius: var(--r); border-color: var(--line);
  background: var(--bg); color: var(--ink2); min-height: 30px; }
[data-testid="stButtonGroup"] button * { font-size: var(--t2); }
/* Streamlit butts the cells together and overlaps their borders. Each
   cell here has its own rounded border, so they stand a little apart. */
[data-testid="stButtonGroup"] [role="radiogroup"] { gap: var(--s2); }
[data-testid="stButtonGroup"] [role="radiogroup"] button { margin: 0 !important;
  border-radius: var(--r) !important; }
.st-key-topbar [data-testid="stButtonGroup"] [role="radiogroup"] { gap: var(--s5); }
.st-key-topbar [data-testid="stButtonGroup"] [role="radiogroup"] button {
  border-radius: 0 !important; }
.st-key-pf_rail [data-testid="stElementContainer"]:has([data-testid="stButtonGroup"]) { width: 100%; }
.st-key-pf_rail [data-testid="stButtonGroup"] [role="radiogroup"] { display: flex; width: 100%;
  max-width: none; }
.st-key-pf_rail [data-testid="stButtonGroup"] [role="radiogroup"] button { flex: 1 1 0;
  padding-left: var(--s2); padding-right: var(--s2); }
/* The page that listens for Back and Forward has nothing to show. */
.st-key-address { position: absolute; width: 0; height: 0; overflow: hidden; }
[data-testid="stButtonGroup"] button[aria-checked="true"] {
  background: var(--ink) !important; border-color: var(--ink) !important;
  color: var(--bg) !important; }
[data-testid="stButtonGroup"] button[aria-checked="true"] * {
  color: inherit !important; }
[data-testid="stRadio"] label p { font-size: var(--t2); }
[data-testid="stRadio"] label:has(input:checked) p { font-weight: 500; }
[data-testid="stRadio"] [role="radiogroup"] { gap: var(--s1) var(--s4); }

[data-testid="stExpander"] { border: 0; border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line); border-radius: 0; background: none; }
[data-testid="stExpander"] details { border: 0; border-radius: 0; background: none; }
[data-testid="stExpander"] summary { padding: var(--s2) 0; }
[data-testid="stExpander"] summary p { font-family: var(--ui);
  font-size: var(--t2); font-weight: 500; color: var(--ink); }
[data-testid="stExpanderDetails"] { padding: 0 0 var(--s4); }
/* A table that ends an open section does not rule its last row: the
   next section's own rule is a few pixels under it. */
[data-testid="stExpanderDetails"] [data-testid="stMarkdownContainer"] table.as-table tr:last-child td { border-bottom: 0; }

[data-testid="stTabs"] [role="tablist"] { gap: var(--s5); }
[data-testid="stTab"] { padding: 0; background: none; }
[data-testid="stTab"] p { font-family: var(--ui); font-size: var(--t2);
  color: var(--ink2); }
[data-testid="stTab"]:hover p { color: var(--ink); }
[data-testid="stTab"][aria-selected="true"] p { color: var(--ink);
  font-weight: 500; }
[data-testid="stTab"] .react-aria-Selection {
  background-color: var(--ink) !important; }
[data-testid="stFileUploaderDropzone"] { background: var(--surface);
  border: 1px dashed var(--line2); border-radius: var(--r); }
[data-testid="stFileUploaderDropzone"] small,
[data-testid="stFileUploaderDropzoneInstructions"] { display: none; }
[data-testid="stFileUploaderDropzone"] span { font-size: var(--t2); }
[data-testid="stDialog"] div[role="dialog"] { border-radius: var(--r);
  box-shadow: var(--float); }
[data-testid="stSpinner"] p { font-size: var(--t2); color: var(--ink2); }

/* The workspace fills what the bar leaves. */
iframe[title*="screen_workspace"] { display: block; width: 100%;
  height: calc(100vh - 49px) !important; height: calc(100svh - 49px) !important;
  min-height: 520px; border: 0; }
[data-testid="stMainBlockContainer"]:has(iframe[title*="screen_workspace"]) {
  padding-bottom: 0; }
[data-testid="stElementContainer"]:has(iframe[title*="screen_workspace"]) {
  width: 100%; }

/* Streamlit dims everything on the page to a third while the script
   runs longer than half a second, then snaps it back. On a page that
   is redrawn whole on every click that is a flicker, not a signal. */
[data-stale="true"] { opacity: 1 !important; transition: none !important; }
/* The grey shimmering box Streamlit shows for a tenth of a second
   where a control is about to be. It keeps its room; it is not drawn. */
[data-testid="stSkeleton"] { visibility: hidden !important; animation: none !important; }

.as-loading { max-width: 320px; margin: 30vh auto 0; text-align: center; }
.as-loading b { display: block; font-family: var(--display);
  font-size: var(--t4); font-weight: 600; letter-spacing: -.01em; }
.as-loading span { display: block; color: var(--ink2); margin-top: var(--s2); }
.as-loading i { display: block; height: 2px; margin-top: var(--s5);
  background: var(--line); position: relative; overflow: hidden; }
.as-loading i::after { content: ""; position: absolute; top: 0; bottom: 0;
  left: 0; width: 30%; background: var(--ink);
  animation: as-slide 1.4s var(--ease) infinite; }
@keyframes as-slide { from { transform: translateX(-100%); }
  to { transform: translateX(340%); } }

/* The gate: one object, in the middle. */
.block-container:has(.as-gate) { max-width: 360px; padding-top: 22vh; }
.as-gate { text-align: center; margin-bottom: var(--s4); }
.as-gate p { color: var(--ink2); font-size: var(--t3); margin-top: var(--s2) !important; }
.block-container:has(.as-gate) .stFormSubmitButton button { width: 100%; }
.block-container:has(.as-gate) [data-testid="stVerticalBlock"] { gap: var(--s3); }

/* -------------------------------------------------------------- tables */
.as-wrap { overflow-x: auto; }
.as-wrap:focus-visible { outline-offset: -2px; }
table.as-table { width: 100%; border-collapse: collapse; font-size: var(--t2); }
/* The host rules every cell on all four sides. Rows are ruled here,
   columns are not: alignment separates them. */
[data-testid="stMarkdownContainer"] table.as-table,
[data-testid="stMarkdownContainer"] table.as-table th,
[data-testid="stMarkdownContainer"] table.as-table td { border: 0;
  border-bottom: 1px solid var(--line); }
[data-testid="stMarkdownContainer"] table.as-table { border-bottom: 0; }
table.as-table th { text-align: left; font-weight: 400; color: var(--ink2);
  font-size: var(--t1); padding: var(--s2) var(--s3);
  border-bottom: 1px solid var(--line); white-space: nowrap;
  vertical-align: bottom; background: var(--bg); }
table.as-table th:first-child, table.as-table td:first-child { padding-left: 0; }
table.as-table th small { display: block; font-size: var(--t1); color: var(--ink2); }
table.as-table td { padding: var(--s2) var(--s3); color: var(--ink);
  border-bottom: 1px solid var(--line); vertical-align: middle; height: 36px;
  border-top: 0; border-left: 0; border-right: 0; }
table.as-table tr:hover td { background: var(--surface); }
table.as-table th.num, table.as-table td.num { text-align: right;
  white-space: nowrap; }
table.as-table td.tk { font-weight: 600; white-space: nowrap; }
table.as-table td.rk { color: var(--ink2); width: 1%; }
table.as-table td.who { min-width: 180px; }
table.as-table td.who small, table.as-table td small.why { display: block;
  color: var(--ink2); font-size: var(--t1); }
table.as-table td.lead { font-weight: 600; }
table.as-table td.quiet, table.as-table td .quiet { color: var(--ink2); }
table.as-table td.formula { font-size: var(--t1); color: var(--ink2);
  max-width: 320px; word-break: break-word; }
table.as-table td.said { color: var(--ink2); max-width: 420px; line-height: 1.45; }
table.as-table caption { caption-side: bottom; text-align: left;
  padding: var(--s2) 0 0; color: var(--ink2); font-size: var(--t1); }
table.as-profile { table-layout: fixed; min-width: 640px; }
table.as-profile th:nth-child(1) { width: 40%; }
table.as-profile th:nth-child(2) { width: 14%; }
table.as-profile th:nth-child(3), table.as-profile th:nth-child(4) { width: 23%; }

.as-cell { display: inline-flex; flex-direction: column; align-items: flex-end;
  gap: var(--s1); }
.as-meter { display: block; width: 52px; height: 3px; background: var(--line);
  border-radius: 2px; position: relative; overflow: hidden; }
.as-meter i { position: absolute; left: 0; top: 0; bottom: 0; background: var(--ink); }
.as-meter.good i { background: var(--good); }
.as-meter.bad i { background: var(--bad); }
.as-meter.short i { background: var(--bad); }
/* Where a company stands, 0 to 100: a track, a tick at the middle, a mark. */
.as-strip { display: inline-block; width: 132px; height: 4px; position: relative;
  background: var(--line); border-radius: 2px; vertical-align: middle; }
.as-strip::before { content: ""; position: absolute; left: 50%; top: -2px;
  bottom: -2px; width: 1px; background: var(--line2); }
.as-strip i { position: absolute; top: -3px; width: 2px; height: 10px;
  background: var(--ink); transform: translateX(-1px); border-radius: 1px; }
.as-strip.empty { background: none; border-bottom: 1px dashed var(--line2); }
.as-strip.good i { background: var(--good); width: 3px; }
.as-strip.bad i { background: var(--bad); width: 3px; }
/* Against its sector: a bar out from the middle, right when ahead. */
.as-vs { display: inline-block; width: 132px; height: 4px; position: relative;
  background: var(--line); border-radius: 2px; vertical-align: middle; }
.as-vs::before { content: ""; position: absolute; left: 50%; top: -4px;
  bottom: -4px; width: 1px; background: var(--ink2); }
.as-vs i { position: absolute; top: -1px; height: 6px; background: var(--ink);
  border-radius: 1px; }
.as-vs.empty { background: none; border-bottom: 1px dashed var(--line2); }
/* Companies side by side: the ranking's own wash behind each figure. */
table.as-compare th.num b { display: block; color: var(--ink); font-size: var(--t2);
  font-weight: 600; }
table.as-compare th.own b { color: var(--accent); }
table.as-compare th small { max-width: 16ch; overflow: hidden;
  text-overflow: ellipsis; margin-left: auto; }
table.as-compare td.c { position: relative; min-width: 96px; }
table.as-compare td.c::before { content: ""; position: absolute; inset: 3px 2px;
  border-radius: 2px; background: var(--tone, transparent); opacity: var(--a, 0); }
table.as-compare td.c span { position: relative; }
.as-at { font-size: var(--t2); margin-left: var(--s3); color: var(--ink2);
  display: inline-block; min-width: 40px; text-align: right;
  font-variant-numeric: tabular-nums; }
.as-way { color: var(--ink2); margin-left: 2px; cursor: help; }
.as-at.good { color: var(--good); font-weight: 600; }
.as-at.bad { color: var(--bad); font-weight: 600; }

.as-vs.wide { display: block; width: 100%; }
.as-vs.good i { background: var(--good); }
.as-vs.bad i { background: var(--bad); }
.as-hide { position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip-path: inset(50%); }
/* A name, a track, a figure: the row the Analysis view is built from. */
.as-lines { display: grid; }
.as-line { display: grid; grid-template-columns: minmax(0, 10fr) minmax(0, 12fr) 32px;
  gap: var(--s4); align-items: center; min-height: 32px;
  border-top: 1px solid var(--line); }
.as-line:first-child { border-top: 0; }
.as-line .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.as-line b { text-align: right; font-weight: 600; }
.as-line b.good { color: var(--good); }
.as-line b.bad { color: var(--bad); }
.as-line small { text-align: right; color: var(--ink2); font-size: var(--t1); }
.as-lines.pair .as-line { grid-template-columns: minmax(0, 10fr) minmax(0, 12fr) 36px 32px;
  gap: var(--s3); }
.as-pair { position: relative; height: 14px; }
.as-pair::before { content: ""; position: absolute; left: 0; right: 0; top: 6px;
  height: 2px; background: var(--line); border-radius: 1px; }
.as-pair i { position: absolute; left: 0; top: 4px; height: 6px; background: var(--ink);
  border-radius: 1px; }
.as-pair u { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px;
  background: var(--accent); border-radius: 1px; }
.as-key { display: flex; flex-wrap: wrap; gap: var(--s1) var(--s4); color: var(--ink2);
  font-size: var(--t1); margin-bottom: var(--s3); }
.as-key i { display: inline-block; vertical-align: middle; margin-right: 6px; }
.as-key i.bar { width: 14px; height: 6px; background: var(--ink); border-radius: 1px; }
.as-key i.tick { width: 2px; height: 12px; background: var(--accent); border-radius: 1px; }
.as-q { font-size: var(--t1); font-weight: 500; text-transform: uppercase;
  letter-spacing: .12em; color: var(--ink2); }
.as-block { padding: var(--s5) 0; border-top: 1px solid var(--line); }
[data-testid="stAppViewContainer"] .as-block h3 { margin: var(--s1) 0 var(--s4);
  max-width: 46ch; line-height: 1.35; }
.as-cap { margin: var(--s4) 0 0 !important; color: var(--ink2); font-size: var(--t1);
  line-height: 1.5; max-width: 64ch; text-wrap: pretty; }
/* Two across, never three: at three a card is a third of the page and
   its figures wrap to a word a line. A card left over on its own row
   takes the row. */
.as-blocks { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 var(--s7); }
.as-blocks > :last-child:nth-child(odd) { grid-column: 1 / -1; }
@media (max-width: 820px) { .as-blocks { grid-template-columns: minmax(0, 1fr); } }
.as-railhead { display: flex; justify-content: space-between; align-items: baseline;
  gap: var(--s3); }
[data-testid="stAppViewContainer"] .as-railhead h2 { font-size: var(--t3);
  line-height: 1.2; }

/* Eight families, one bar each: the company at a glance. */
.as-families { display: grid; grid-template-columns: repeat(4, 1fr);
  gap: var(--s4) var(--s6); }
.as-families div { border-top: 1px solid var(--line); padding-top: var(--s2); }
.as-families span { display: block; color: var(--ink2); }
.as-families b { font-family: var(--display); font-size: var(--t4);
  font-weight: 600; letter-spacing: -.01em; }
.as-families b.good { color: var(--good); }
.as-families b.bad { color: var(--bad); }
.as-families b.none { color: var(--ink2); }
.as-families i { display: block; height: 3px; background: var(--line);
  border-radius: 2px; margin-top: var(--s1); position: relative; overflow: hidden; }
.as-families i u { position: absolute; left: 0; top: 0; bottom: 0;
  background: var(--ink); }
.as-families i u.good { background: var(--good); }
.as-families i u.bad { background: var(--bad); }

.as-standouts { display: grid; grid-template-columns: 1fr 1fr; gap: 0 var(--s7);
  margin-top: var(--s4); }
[data-testid="stAppViewContainer"] .as-standouts h3 { margin: 0 0 var(--s2); }
.as-standouts ul { list-style: none; margin: 0; padding: 0;
  border-top: 1px solid var(--line); }
[data-testid="stAppViewContainer"] .as-standouts ul,
[data-testid="stAppViewContainer"] .as-standouts li { margin-left: 0;
  padding-left: 0; }
.as-standouts li { display: flex; justify-content: space-between;
  font-size: var(--t2); color: var(--ink); padding: var(--s2) 0;
  border-bottom: 1px solid var(--line); }
.as-standouts li b { font-weight: 600; }
.as-standouts b.good { color: var(--good); }
.as-standouts b.bad { color: var(--bad); }
.as-standouts li.quiet { color: var(--ink2); }

.as-stats { display: grid;
  grid-template-columns: repeat(auto-fit, minmax(132px, 1fr));
  border-top: 1px solid var(--line); }
.as-stat { padding: var(--s3) var(--s4) var(--s3) 0; }
.as-stat .k { font-size: var(--t1); color: var(--ink2); }
.as-stat .v { font-size: var(--t3); font-weight: 600; margin-top: 2px; }
.as-stat .n { font-size: var(--t1); color: var(--ink2); margin-top: 1px; }

.as-ref { font-size: var(--t2); color: var(--ink2); line-height: 1.5; margin: 0; }
/* A term and what it means, side by side. The terms' column is as
   wide as the longest of them: at a fixed 200px a long one ran into
   the text beside it. */
.as-ref { display: grid; grid-template-columns: fit-content(46%) minmax(0, 1fr);
  gap: var(--s2) var(--s5); align-items: baseline; }
.as-ref dd { margin: 0; }

/* -------------------------------------------------------------- charts */
.as-figure { margin: 0; max-width: 560px; }
.as-figure.wide { max-width: none; }
.as-figure figcaption { font-size: var(--t1); color: var(--ink2);
  margin-top: var(--s1); line-height: 1.5; max-width: 64ch; }
svg.as-chart { width: 100%; height: auto; display: block; }
svg.as-chart .bar { fill: var(--ink); }
svg.as-chart .bar.neg { fill: var(--ink2); }
svg.as-chart .bar.good { fill: var(--good); }
svg.as-chart .bar.bad { fill: var(--bad); }
.as-quote { margin: 0; line-height: 1.5; text-wrap: pretty; }
.as-links { list-style: none; margin: 0; padding: 0; }
[data-testid="stAppViewContainer"] .as-links,
[data-testid="stAppViewContainer"] .as-links li { margin-left: 0; padding-left: 0; }
.as-links li { display: flex; justify-content: space-between; gap: var(--s4);
  padding: var(--s2) 0; border-top: 1px solid var(--line); }
.as-links a { color: var(--accent); text-decoration: none; }
.as-links a:hover { text-decoration: underline; }
.as-links span { color: var(--ink2); white-space: nowrap; }
svg.as-chart .track { fill: var(--line); }
svg.as-chart .price { fill: none; stroke: var(--ink); stroke-width: 1.5; stroke-linejoin: round; }
svg.as-chart .price.good { stroke: var(--good); }
svg.as-chart .price.bad { stroke: var(--bad); }
svg.as-chart .axis, svg.as-chart .grid { stroke: var(--line); stroke-width: 1; }
svg.as-chart .frame { fill: none; stroke: var(--line); }
svg.as-chart text { font-family: var(--ui); font-size: var(--t1); fill: var(--ink2); }
svg.as-chart text.value { fill: var(--ink); }
svg.as-chart .mark { stroke: var(--accent); stroke-width: 1.5; }
svg.as-chart text.mark-label { fill: var(--accent); font-weight: 600;
  paint-order: stroke; stroke: var(--bg); stroke-width: 3px;
  stroke-linejoin: round; }
svg.as-chart .dot { fill: var(--ink2); opacity: .45; }
svg.as-chart .dot.hot { fill: var(--accent); opacity: 1; }

@media (max-width: 1000px) {
  .st-key-topbar [data-testid="stColumn"]:has(.as-asof) { display: none; }
}
@media (max-width: 760px) {
  .st-key-topbar { padding: var(--s2) var(--s4); }
  [data-testid="stLayoutWrapper"]:has(> .st-key-topbar) { position: static; }
  .st-key-topbar [data-testid="stHorizontalBlock"] { flex-wrap: wrap;
    gap: var(--s2) var(--s4); }
  .st-key-topbar [data-testid="stColumn"] { min-width: 0 !important;
    flex: 0 1 auto !important; width: auto !important; }
  .st-key-topbar [data-testid="stColumn"]:has([data-testid="stSelectbox"]) {
    flex: 1 1 100% !important; order: 5; }
  .st-key-topbar [data-testid="stButtonGroup"] button { height: 36px; }
  iframe[title*="screen_workspace"] { height: 88vh !important; }
  .as-standouts, .as-families { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 900px) {
  .st-key-pf [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-pf_rail) {
    grid-template-columns: minmax(0, 1fr); min-height: 0; }
  .st-key-pf [data-testid="stColumn"]:has(.st-key-pf_rail):not(:has(.st-key-pf_main)) {
    border-right: 0; border-bottom: 1px solid var(--line); }
  .st-key-pf_main { padding: var(--s5) var(--s4) var(--s6); }
  .st-key-page { padding: var(--s5) var(--s4) 0; }
  .as-families { grid-template-columns: repeat(2, 1fr); }
  .as-ref { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .as-ref dd { margin-bottom: var(--s2); }
  .as-head { flex-direction: column; align-items: flex-start; }
  .as-head .side { text-align: left; }
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none !important; animation: none !important; }
  .as-loading i::after { width: 100%; opacity: .3; }
}
"""


def sheet() -> str:
    """The rules alone, for a page of the app's own that is not the host's."""
    return f"{_FONTS}{TOKENS}{_CSS}"


def stylesheet() -> str:
    """One <style> element. No <link>: the host's sanitiser drops a sheet
    that carries one, and the page then renders unstyled."""
    return f"<style>{_FONTS}{TOKENS}{_CSS}</style>"
