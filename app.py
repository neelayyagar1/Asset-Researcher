"""The research interface.

A view layer only. Every function it calls is importable and testable
without Streamlit, which keeps the pipeline, the tests and this page on one
set of code paths. Nothing here computes a figure; it arranges figures other
modules produced.

**The report is one document, not nine tabs.** A research note is read top
to bottom and then jumped back through, so the sections run in reading order
down a single scroll and the sidebar carries a sticky index. Tabs chopped
one note into nine screens and gave the running application a different
shape from the file it exports, which is the artefact anyone actually keeps.

Layout is done in our own markup rather than with Streamlit columns. A
Streamlit column is its own full-width block outside the page grid, so
charts placed in one escaped the content column and stopped lining up with
the tables above them.
"""

from __future__ import annotations

import hmac
import secrets
import logging
import os
import re
import time
from html import escape

import streamlit as st
import streamlit.components.v1 as components


def _deployed() -> str:
    """The commit this folder is at, read from git's own files."""
    from pathlib import Path

    git = Path(__file__).resolve().parent / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head
        ref = head[5:]
        loose = git / ref
        if loose.exists():
            return loose.read_text(encoding="utf-8").strip()
        for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split(" ", 1)[0]
    except OSError:
        pass
    return ""


@st.cache_resource(show_spinner=False)
def _started_at() -> dict:
    return {"commit": _deployed()}


def _follow_the_deploy() -> None:
    """Run the code that was pushed, all of it.

    The host updates a running app by pulling the new files and running
    this script again. This script is read afresh; the modules it imports
    are not, because they are already loaded. After a push the site ran
    new entry code against old components: the tab said "Asset Projects"
    and the sign-in screen under it was last week's. It stayed that way
    until the host was rebuilt.

    When the commit on disk is not the one this process started on, the
    project's own modules are dropped so the imports below load them
    again, and everything cached from the old code goes with them.
    """
    import sys

    started, now = _started_at(), _deployed()
    if not now or now == started["commit"]:
        return
    for name in [m for m in sys.modules if m.split(".")[0] in ("asset_researcher", "asset_screener")]:
        del sys.modules[name]
    st.cache_resource.clear()
    st.cache_data.clear()
    _started_at()


_follow_the_deploy()

from asset_researcher.analysis.assemble import assemble_bundle
from asset_researcher.analysis.mandate import (
    default_profile,
    load_presets,
    parse_mandate,
)
from asset_researcher.analysis.narrative import generate_narrative
from asset_researcher.analysis.reconcile import generate_reconciliation
from asset_researcher.analysis.report import build_report
from asset_researcher.config import get_settings
from asset_researcher.hosting import samples
from asset_researcher.hosting.spend import (
    ESTIMATED_REPORT_COST_USD,
    SpendLimitExceeded,
    SpendTracker,
)
from asset_researcher.llm.claude import ClaudeProvider
from asset_researcher.sources.edgar.client import EdgarClient
from asset_researcher.sources.finnhub import FinnhubClient
from asset_researcher.sources.web import UrlRejected, fetch_user_source
from asset_researcher.ui import document, door, markdown, theme
from asset_researcher import reports_store
from asset_researcher.ui import components as ui
from asset_researcher.ui import convert, note_index
from asset_researcher.ui import frame
from asset_researcher.ui.frame import framed
from asset_researcher.ui.export import report_to_html, report_to_markdown
from asset_researcher.ui.headline import headline_stats

def _bridge_hosted_secrets() -> None:
    """Make Streamlit Cloud's secrets look like a local .env.

    The config loader reads os.environ and knows nothing about Streamlit,
    which is what keeps it importable by the tests and the CLI. Streamlit
    Community Cloud puts deployment secrets in st.secrets instead, so
    without this bridge a deployed instance starts with no credentials and
    fails on the first EDGAR call.
    """
    # st.secrets is lazy: the attribute resolves fine and the load happens
    # on first use, so wrapping only the attribute access let a missing
    # secrets.toml crash the app on every local run.
    for key in (
        "ANTHROPIC_API_KEY", "FINNHUB_API_KEY", "EDGAR_USER_AGENT",
        "DEMO_PASSPHRASE", "SAMPLES_KEY",
    ):
        if key in os.environ:
            continue
        try:
            value = st.secrets[key]
        except Exception:
            # No secrets file, or no such key. `continue`, not `return`:
            # returning here meant a secrets.toml that set Finnhub and the
            # EDGAR agent but not Anthropic bridged nothing at all, and the
            # deployment then failed on its first EDGAR call with a 403,
            # which is the exact failure this function exists to prevent.
            continue
        os.environ[key] = str(value)


_bridge_hosted_secrets()


# Attempts before the delay starts, and the ceiling it doubles up to.
_GATE_FREE_ATTEMPTS = 3
_GATE_MAX_DELAY = 30.0


def _passphrase() -> str:
    """The shared passphrase, or "" when none is configured.

    Absent means open, which is right for a local run and wrong for a
    deployment. Setting DEMO_PASSPHRASE in the host's secrets is what
    turns the gate on.
    """
    if os.environ.get("DEMO_PASSPHRASE"):
        return os.environ["DEMO_PASSPHRASE"]
    try:
        return str(st.secrets["DEMO_PASSPHRASE"])
    except Exception:
        return ""


def _unlock_token() -> str:
    """A value that proves the passphrase was given, without being it.

    A digest rather than the phrase, so the passphrase itself never
    appears in a URL, a browser history, a server log or a screenshot.

    It is still password-equivalent for this deployment: anyone holding
    this token is in, which is the price of surviving the reload that
    Back requires. The passphrase is already shared by email, so the
    exposure is the same kind - but a URL travels more easily than a
    sentence in a message, so treat a pasted link as granting access.
    """
    secret = _passphrase()
    if not secret:
        return ""
    return hmac.new(
        secret.encode("utf-8"), b"asset-researcher-gate-v1", "sha256"
    ).hexdigest()[:32]


def _gate() -> bool:
    """Stop here unless the visitor knows the passphrase.

    This is not authentication and does not pretend to be: one secret,
    shared by everyone who has it, with no per-person revocation. What it
    buys is the thing that actually matters for a deployed demo, which is
    that a stranger cannot reach the Generate button and spend the API
    balance behind it. The spend caps are the second line and the
    provider's own limit is the third.

    `st.stop()` rather than a wrapper around the page body, because the
    rest of this file runs top to bottom at import: stopping is what keeps
    an unauthenticated visitor from reaching any of it.
    """
    secret = _passphrase()
    if not secret:
        return True
    if st.session_state.get("unlocked"):
        return True

    # A token in the URL reopens the gate after the reload that Back
    # needs. Compared as a digest against a digest, in constant time.
    supplied = st.query_params.get("k") or ""
    if supplied and hmac.compare_digest(
        supplied.encode("utf-8"), _unlock_token().encode("utf-8")
    ):
        st.session_state["unlocked"] = True
        return True

    # Backoff. Each guess was one websocket message against a microsecond
    # comparison, with nothing in front of it on Community Cloud, so the
    # gate could be ground down by a trivial script. This does not stop a
    # distributed attacker and is not meant to; it removes the easy path
    # and makes the attempt count visible to the person making them.
    #
    # The wait is refused at submission, not by removing the controls.
    # This branch used to render the countdown and return before the
    # form existed: no field, no button, nothing re-rendering when the
    # delay elapsed, and the countdown frozen at whatever second the
    # last attempt landed on. The only way forward was a page reload,
    # which the screen did not mention. That is the first screen of the
    # artifact, and a reviewer who mistypes four times met a dead end on
    # its front door.
    attempts = st.session_state.get("gate_attempts", 0)
    waiting = 0
    if attempts >= _GATE_FREE_ATTEMPTS:
        delay = min(2 ** (attempts - _GATE_FREE_ATTEMPTS), _GATE_MAX_DELAY)
        waited = time.monotonic() - st.session_state.get("gate_last", 0.0)
        if waited < delay:
            waiting = max(1, int(delay - waited))

    write(ui.gate())
    if waiting:
        write(ui.shell_status(
            "warning", "Slow down",
            f"Too many attempts. Wait {waiting} seconds, then try again.",
        ))
    # A form, so Return submits. A password box that ignores Return is
    # the most practised gesture in the world failing silently on the
    # first interaction, which reads as broken rather than as strict.
    # `not waiting`, so a throttled submit does not eat what was typed.
    #
    # The throttle refuses before the secret is compared, which is
    # correct and deliberate - see below. But the form cleared on every
    # submit regardless, so a visitor who typed the RIGHT passphrase
    # during the wait lost it and had to retype it after a delay that
    # doubles to thirty seconds. The refusal is the security control;
    # discarding their input was just a tax on top of it, and it fell
    # hardest on the person who had done nothing wrong.
    #
    # An audit proposed instead comparing the secret before applying the
    # throttle, on the reasoning that a correct guess is not a guess.
    # Rejected: the throttle's whole function is to rate-limit online
    # guessing, and comparing during the wait would let an attacker
    # submit unlimited attempts through the window at no cost. The wait
    # would become a message rather than a control. Refusing before the
    # comparison is the part that must not change.
    with st.form("gate_form", clear_on_submit=not waiting, border=False):
        entered = st.text_input(
            "Passphrase", type="password", key="gate_input",
            label_visibility="collapsed", placeholder="Passphrase",
        )
        submitted = st.form_submit_button("Enter", type="primary")
    if submitted and waiting:
        # Refused without touching the secret. The wait is enforced here
        # so the screen stays operable while it runs, and pressing Enter
        # reports the time left rather than appearing to do nothing.
        write(ui.shell_status(
            "warning", "Slow down",
            f"Still waiting. Try again in {waiting} seconds.",
        ))
    elif submitted:
        # Bytes, because compare_digest raises TypeError on a str holding
        # any non-ASCII character. A visitor typing an accented letter got
        # an uncaught exception instead of a refusal, and a passphrase
        # containing one would have made the gate raise for everyone, with
        # no way to unlock the app at all.
        #
        # compare_digest rather than ==, so the content comparison runs in
        # constant time. It does not hide the secret's length and is not
        # claimed to: it returns early when the lengths differ.
        # Autocorrect in a mail client turns a hyphen into an en dash, and
        # a reviewer pastes this out of an email. Folding the dash
        # variants costs nothing and saves a support round-trip.
        attempt = (entered or "").strip()
        for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014"):
            attempt = attempt.replace(dash, "-")
        if hmac.compare_digest(attempt.encode("utf-8"), secret.encode("utf-8")):
            st.session_state["unlocked"] = True
            st.session_state["gate_attempts"] = 0
            st.query_params["k"] = _unlock_token()
            st.rerun()
        else:
            st.session_state["gate_attempts"] = attempts + 1
            st.session_state["gate_last"] = time.monotonic()
            write(ui.shell_status("error", "Refused", "That passphrase is not right."))
    _stay_light()
    return False


_STAY_LIGHT = r"""
(function () {
  try {
    var host = window.parent;
    var key = "stActiveTheme-" + host.location.pathname + "-v2";
    var keep = function () {
      try { host.localStorage.setItem(key, JSON.stringify("Light")); } catch (e) {}
    };
    keep(); setTimeout(keep, 1500);
    if (!host.__staysLight) {
      host.__staysLight = true;
      host.addEventListener("pagehide", keep);
      host.addEventListener("beforeunload", keep);
    }
  } catch (e) {}
})();
"""


def _stay_light() -> None:
    """Keep the browser from painting this site dark for a moment on
    every page load.

    The site is light and says so (.streamlit/config.toml), but the
    browser only learns that once it has connected. Until then Streamlit
    paints the theme it remembers for this address, and what it
    remembers is "System": on a computer set to dark that is a
    near-black page, replaced a fraction of a second later by the light
    one. Each link between pages is a page load, so the site flashed
    black on every one of them. Measured in a browser set to dark: black
    at 0.14s, the site's own ground at 0.28s.

    This writes "Light" where Streamlit keeps that memory - the same
    thing its own settings menu writes when a reader picks Light - and
    writes it again as the page is left, because Streamlit puts "System"
    back while it runs. The first page of a first visit is still painted
    before any of this exists; every load after it starts light.

    The key carries Streamlit's own version number and this is pinned to
    the version in requirements.txt. If a later version renames it, this
    writes a key nothing reads and the flash returns; nothing breaks.
    """
    components.html(f"<script>{_STAY_LIGHT}</script>", height=0)


def _product() -> str:
    """Which of the site's two products this visit is for, or "" for the
    front door where a visitor chooses.

    The address says so (`?app=screener`). A link into a report from
    before there were two products still opens the Researcher: it names
    a view or a note, and nobody who was sent one should land on a
    choice instead of the thing they were sent. FRONT_DOOR pins a
    deployment to one product at its bare address.
    """
    asked = st.query_params.get("app") or ""
    if asked in door.PRODUCTS:
        return asked
    if any(key in st.query_params for key in ("view", "sid", "s")):
        return "researcher"
    pinned = os.environ.get("FRONT_DOOR", "")
    return pinned if pinned in door.PRODUCTS else ""


def _already_in() -> bool:
    """True where the visitor is past the gate without being asked now:
    no passphrase is set, this session gave it, or the address carries
    the token that proves it was given."""
    secret = _passphrase()
    if not secret or st.session_state.get("unlocked"):
        return True
    supplied = st.query_params.get("k") or ""
    if supplied and hmac.compare_digest(
        supplied.encode("utf-8"), _unlock_token().encode("utf-8")
    ):
        st.session_state["unlocked"] = True
        return True
    return False


PRODUCT = _product()
if PRODUCT == "screener" and _already_in():
    # The Screener is its own app (screener_app.py) with its own look. It
    # is run here, before this file sets the page up as the Researcher,
    # and nothing below runs for it. A visitor who is not yet in falls
    # through to the gate and arrives here on the run after.
    import runpy
    from pathlib import Path

    runpy.run_path(str(Path(__file__).with_name("screener_app.py")), run_name="screener_app")
    st.stop()

st.set_page_config(
    # The site's first two screens belong to neither product.
    page_title="Asset Researcher" if PRODUCT else "Asset Projects",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(theme.stylesheet(), unsafe_allow_html=True)
# Nothing decorative runs here.
#
# A design-direction contract used to be emitted at this point, as an
# HTML comment, before `write` was even defined. When the deployed
# process held a stale copy of the components module that one call
# raised AttributeError and the whole site served a red traceback
# instead of a gate - for a comment no reader ever sees. The design
# record lives in DESIGN.md and NOTES.md, where it cannot take the
# product down.

# A bypass link. The report carries twenty section anchors ahead of its
# content, so without this a keyboard user tabs through the whole index to
# reach the note. Streamlit owns the document shell and gives our content
# no `main` element to target, so the link points at the masthead, which
# is the first thing in the report proper. The exported file, whose shell
# we do write, gets a real `main` landmark.
def _skip_link(target: str, label: str) -> None:
    """A bypass link, emitted only where its target exists.

    The targets it points at carry `role="group"` and a name, not
    `role="region"`. A named region is a LANDMARK, and these targets are
    empty spans: the content each one is named after is its next
    SIBLING, not its child - on the samples view the span named "The
    report" sits immediately before the iframe holding it. So the
    landmark list grew four entries that promise content and hold none,
    and a reader navigating by landmark arrives in one and has to leave
    it again to reach the thing. `group` takes an accessible name the
    same way, so focus landing here is still announced, and it is not a
    landmark, so it does not join that list. The name is what the
    original fix was for; the landmark was incidental to it.

    This was emitted unconditionally and pointed at `#ar-report`, which
    is written only on the report screen, so on home and on the workspace
    the first thing a keyboard user met was a bypass control that went
    nowhere.
    """
    st.markdown(
        f'<a class="ar-skip" href="#{target}">{label}</a>',
        unsafe_allow_html=True,
    )


def write(html: str) -> None:
    """Emit a rendered block.

    Nothing reaches this that the component producing it did not escape,
    which is why the components own escaping rather than the view.
    """
    if html:
        st.markdown(html, unsafe_allow_html=True)


# Before anything that can spend money, and after `write`, which the gate
# screen renders through. Everything below this point is reachable only by
# a visitor who knows the passphrase.
if not _gate():
    st.stop()

if not PRODUCT:
    # The front door. Each half is a link, so choosing is a page load
    # with the product in its address: a product can be bookmarked and
    # sent, and Back from either returns here.
    write(door.markup(_unlock_token()))
    _stay_light()
    st.stop()



@st.cache_data(show_spinner=False)
def _sample_label(title: str) -> str:
    """"COSTCO WHOLESALE CORP /NEW (COST)" -> "Costco Wholesale (COST)"."""
    if "(" in title:
        name, _, ticker = title.rpartition("(")
        return f"{ui.display_name(name.strip())} ({ticker.rstrip(')')})"
    return ui.display_name(title)


_LEAD_STAT = re.compile(
    r'<div class="ar-stat lead"><div class="ar-stat-label">(.*?)</div>'
    r'<div class="ar-stat-value[^"]*">(.*?)</div>',
    re.S,
)


def _headline_of(html: str) -> tuple[str, str]:
    """The note's own lead statistic, or two empty strings.

    Read out of the built note rather than recomputed, so the figure on
    the index is the figure in the document by construction. A note that
    declined to produce one returns empty and the cell stays blank: the
    index may not be the one place in this product where a number
    appears without a filing behind it.
    """
    match = _LEAD_STAT.search(html or "")
    if not match:
        return "", ""
    label, value = (re.sub(r"<[^>]+>", "", g).strip() for g in match.groups())
    return label, value


class _Doc:
    """One readable document, whatever it came from.

    The index used to list only the sealed samples, and a report a
    visitor generated appeared nowhere: it existed for the life of a
    websocket and then did not. Samples and generated reports are the
    same object to a reader - a rendered note with a title - so they
    are the same object here, and the screen that lists them does not
    have to know which is which.
    """

    __slots__ = ("slug", "title", "html", "shipped")

    def __init__(self, slug: str, title: str, html: str,
                 shipped: bool = False) -> None:
        self.slug = slug
        self.title = title
        self.html = html
        # Whether this note was sealed into the repository or built
        # here. A reader has to be able to tell the two apart; the
        # screen that says so needs to be told which this is.
        self.shipped = shipped


# Sixteen hex characters, anchored at both ends. The scope arrives in
# a query string and names a directory, so it is validated before it
# is used - and declared here, above its only reader, rather than two
# hundred lines below it where it happened to be written.
_SCOPE_OK = re.compile(r"\A[a-f0-9]{16}\Z")


def _session_scope() -> str:
    """This visitor's own corner of the report store.

    The store is one directory in one container, and every visitor to
    the deployment shares that container. Unscoped, a reviewer who
    generated a report on a name they were considering put that name
    at the top of the index for every other reviewer holding the link.

    The scope rides in the query string for the same reason the unlock
    token does: a row on the index is a link, a link is a page load,
    and a page load is a new Streamlit session. Without it in the URL
    a reader would lose their own reports the first time they opened
    one. It is a random value, not derived from anything about the
    visitor, and it grants access to nothing but the reports made
    under it.
    """
    scope = st.session_state.get("scope") or st.query_params.get("sid") or ""
    if not _SCOPE_OK.match(scope or ""):
        scope = secrets.token_hex(8)
    if st.session_state.get("scope") != scope:
        st.session_state["scope"] = scope

    # Into the URL only once something is under it.
    #
    # (`_scope_for_links` below applies the same rule to the row
    # links, so a copied link from a fresh session is bare too.)
    #
    # It has to be there before a report can be opened, because a row
    # is a link and a link is a page load. It does not have to be
    # there before one exists - and a visitor who has generated
    # nothing should be able to copy the address bar without sending
    # someone a parameter that would later carry their research list.
    # A link copied from a fresh session stays a bare link.
    if reports_store.has_any(scope=scope):
        if st.query_params.get("sid") != scope:
            st.query_params["sid"] = scope
    return scope


def _scope_for_links() -> str:
    """The scope, if the links need to carry it.

    A row is a link and a link is a page load, so a visitor with saved
    reports must keep their scope across the click. A visitor with
    none has nothing to keep, and a link they copy out of the table
    should not carry a parameter that would later resolve to their
    research list.
    """
    scope = _session_scope()
    return scope if reports_store.has_any(scope=scope) else ""


def _store_stamp() -> float:
    """The report directory's modification time, as a cache key.

    Streamlit reruns the whole script on every interaction, and the
    home screen reads each saved report's full HTML - a quarter of a
    megabyte each - and regexes it for the index figures. Unscoped by
    a cache that is a few megabytes read and scanned before the page
    can draw, on every click, growing with each report generated. The
    sealed samples were already cached this way; these were not.

    Keyed on mtime rather than a timer: the directory changes exactly
    when a report is saved, which is the only moment the answer can
    differ.
    """
    try:
        return reports_store.directory(_session_scope()).stat().st_mtime
    except OSError:
        return 0.0


# Bounded. `cache_resource` does not evict by default, and this holds
# the full HTML of every report in every scope it has been asked
# about - a quarter of a megabyte each. One long-lived container
# meeting many visitors would accumulate all of them for its whole
# life. Thirty-two entries is far more than a demo needs and a ceiling
# rather than a guess at the right number.
@st.cache_resource(show_spinner=False, max_entries=32)
def _saved_documents(scope: str, stamp: float):
    """This visitor's saved reports, re-read only when one is added.

    Both arguments are cache keys and both have to be: scope so one
    visitor's cache cannot answer another's call, stamp so a report
    saved a second ago appears.
    """
    return reports_store.listing(scope=scope)


def _documents() -> list:
    """What there is to read: this visitor's reports, then the samples.

    Theirs first, because a report someone just generated is the thing
    they came back for, and the samples do not move.
    """
    mine = [
        _Doc(s.slug, s.title, s.html, False)
        for s in _saved_documents(_session_scope(), _store_stamp())
    ]
    shipped = [_Doc(s.slug, s.title, s.html, True) for s in _samples()]
    # A generated report's slug carries a timestamp, so it cannot
    # collide with a sample's - but the index is addressable by slug
    # and a collision would make one document unreachable rather than
    # merely duplicated, which is worth one line to rule out.
    seen = {d.slug for d in mine}
    return mine + [d for d in shipped if d.slug not in seen]


@st.cache_resource(show_spinner=False)
def _load_samples(key: str, stamp: float):
    """Open the sealed notes. Cached on the key and the file's mtime.

    Both arguments are cache keys, and that is the whole point. This took
    none, so the first call decided the answer for the life of the
    process: an app that started before SAMPLES_KEY was set cached the
    empty list and went on returning it after the secret was added, with
    the only symptom a missing button.
    """
    if not key:
        return []
    return samples.load(key)


def _samples():
    """The packed sample notes, or an empty list.

    Returns empty for a deployment that ships none, which is a normal
    state. A key that is set but does not open the archive is not: that
    is a misconfiguration, and it is recorded so the next render can say
    so rather than quietly dropping the feature.
    """
    key = os.environ.get("SAMPLES_KEY", "")
    st.session_state["samples_problem"] = ""
    if not key:
        return []
    try:
        stamp = samples.SAMPLES_PATH.stat().st_mtime
    except OSError:
        st.session_state["samples_problem"] = (
            "SAMPLES_KEY is set but no sample archive shipped with this "
            "build."
        )
        return []
    try:
        return _load_samples(key, stamp)
    except ValueError:
        st.session_state["samples_problem"] = (
            "SAMPLES_KEY does not open the sample archive. It must be the "
            "key the reports were packed under, not the demo passphrase."
        )
        return []


@st.cache_resource
def services():
    settings = get_settings()
    return (
        settings,
        EdgarClient(settings),
        FinnhubClient(settings),
        ClaudeProvider(settings),
        SpendTracker(
            # Anchored to the repository like every cache path. Relative to
            # the process working directory, launching from anywhere else
            # started the daily counter at zero with no error.
            path=settings.repo_root / "data" / "spend.json",
            daily_cap_usd=settings.hosting.spend_cap_daily_usd,
            session_cap_usd=settings.hosting.spend_cap_session_usd,
        ),
    )


settings, edgar, finnhub, llm, spend = services()
st.session_state.setdefault("session_spend", 0.0)
st.session_state.setdefault("report", None)


# ------------------------------------------------------------------ views

# Three screens, not one. The tool used to open on a form, which asks a
# stranger to supply an input before anything has told them what they get
# back. Home states the proposition, the workspace runs the report, and the
# form returns as a dialog once a report is on screen, because at that
# point it is a thing you reach for occasionally rather than the first
# thing you meet.
_VIEWS = ("home", "tool", "samples", "report")


def go(view: str) -> None:
    """Move to a view, and put it in the address bar.

    The three screens used to share one history entry, so the browser's
    Back - and a two-finger swipe, which is the same gesture - left the
    site entirely rather than going back a screen. Writing the view into
    the query string gives each screen its own entry, so Back means what
    a reader expects it to mean.
    """
    st.session_state["view"] = view
    st.query_params["view"] = view
    st.rerun()


def _sync_view_from_url() -> None:
    """Adopt the view the address bar is asking for.

    Streamlit does not rerun when the browser's own Back changes the
    query string: popstate fires, the URL updates, and the script never
    runs again, so the address bar said one thing and the page showed
    another. Reloading would fix that and would also end the Streamlit
    session, which means re-locking the gate on every Back - a worse
    outcome than the bug.

    So `_back_bridge` below listens for popstate in the page and asks
    Streamlit for a rerun instead, and this runs on each rerun to take
    whatever the URL now says.
    """
    # An absent parameter means home, not "leave it alone". Going back to
    # the bare URL is going back to where the visitor started, and
    # treating absence as no-opinion left the address bar on the base URL
    # while the page still showed the screen they had just left.
    requested = st.query_params.get("view") or "home"
    if requested in _VIEWS and requested != st.session_state.get("view"):
        st.session_state["view"] = requested


_sync_view_from_url()
st.session_state.setdefault("view", "home")


def _back_bridge() -> None:
    """Make the browser's Back reload, so the page follows the URL.

    Streamlit keeps query parameters on the server: they are set when the
    browser first connects and when the app writes them, and a history
    change never reaches the server. Verified directly - a rerun
    triggered after Back still read the old value - so there is no way to
    follow Back without reloading.

    A reload ends the Streamlit session, which would normally re-lock the
    gate. `_unlock_token` is what makes that survivable: the unlock rides
    in the URL, so the reloaded page comes back already open.
    """
    # A RAW string. The JavaScript below contains `\n` escapes inside a
    # JS string literal, and in a non-raw Python literal Python consumed
    # them first: the browser was served a single-quoted JS string with
    # two real newlines inside it, which is a SyntaxError, so the whole
    # listener never parsed and browser Back silently did nothing. The
    # in-app Back buttons kept working because those are server-side
    # widgets, which is exactly why the fault looked like "only your
    # buttons work".
    components.html(
        r"""<script>
        (function () {
          // The window that owns the ADDRESS BAR, which is not always
          // the one above this frame.
          //
          // This read `window.parent`. From a component iframe that is
          // the app window, which is correct on a directly served
          // Streamlit and wrong on Streamlit Cloud, where the whole app
          // runs inside `//<app>.streamlit.app/~/+/`. There, Back fires
          // on the top window and the listener never heard it: the
          // address bar went back and the page stayed put, which is the
          // original fault, unfixed in production while every local
          // check passed. A directly served app is not framed, so
          // window.top and window.parent are the same object and the
          // broken code looks correct.
          //
          // Both frames are same-origin. Reaching across origins throws,
          // so the reach is guarded and falls back to the parent.
          //
          // And BOTH of them, not whichever one looks like the owner.
          // A history entry belongs to the window that created it. On
          // Streamlit Cloud the app runs in an iframe, so the entries
          // this app pushes - one per screen, which is what gives Back
          // a screen to go back to - are the IFRAME's. Back traverses
          // the joint session history and fires popstate on the window
          // that owns the entry, so listening only on the top window
          // heard nothing: the address bar went back and the page
          // stayed where it was. The screens reached by a real link
          // kept working, because a link is a top-level navigation and
          // the browser handles that itself - which is why this looked
          // like "only the generate screen is broken".
          var hosts = [];
          try {
            if (window.top && window.top.location) hosts.push(window.top);
          } catch (e) {}
          if (window.parent && hosts.indexOf(window.parent) === -1) {
            hosts.push(window.parent);
          }
          var host = hosts[0] || window.parent;
          // The app's own window, which is where the report lives.
          // On Streamlit Cloud these are two different windows: the top
          // window holds the Cloud chrome and the address bar, the app
          // runs in an iframe inside it. Binding popstate to the top
          // window and then looking for the report in the top window's
          // document found nothing, so the confirm never fired and Back
          // silently discarded a note that cost a minute and a dollar.
          // This frame carries a script and nothing a reader can
          // use, and Streamlit titles it "st.iframe". Hide it rather
          // than offer it as a frame with the framework's name.
          try {
            var self = window.frameElement;
            if (self) {
              self.setAttribute('aria-hidden', 'true');
              self.setAttribute('tabindex', '-1');
              self.setAttribute('title', '');
            }
          } catch (e) {}
          var appWindow = window.parent || host;
          if (!hosts.length) return;
          var onPop = function () {
            // A reload is the only way to follow Back, and a reload
            // ends the Streamlit session - which takes the LIVE report
            // with it. That used to mean losing the work, and the guard
            // asked every time. It no longer does: the rendered
            // document is written to disk before this screen draws and
            // the first screen links to it, so the only case left worth
            // asking about is a save that failed.
            var hasReport = null;
            try {
              hasReport = appWindow.document.getElementById('ar-report');
            } catch (e) {
              // Unreachable document: treat as no report rather than
              // blocking navigation on a guess.
            }
            // Only when the save failed. A saved report is in the
            // list on the first screen, so leaving loses the live
            // view and not the work.
            var unsaved = hasReport
              && hasReport.getAttribute('data-saved') !== '1';
            if (unsaved && !host.confirm(
                  'This report could not be saved, so leaving this page '
                  + 'loses it. Download it first if you want to keep '
                  + 'it.\n\nLeave anyway?')) {
              // Put the entry back, so the address bar matches the page.
              host.history.forward();
              return;
            }
            host.location.reload();
          };
          hosts.forEach(function (w) {
            // One flag per window: a second install on the same window
            // would reload twice and ask twice.
            if (w.__arBack) return;
            w.__arBack = true;
            w.addEventListener('popstate', onPop);
          });
        })();
        </script>""",
        height=0,
    )


def _drop_nav() -> None:
    """Undo what the reading screen leaves in the page behind it.

    Two things outlive the note, and both for the same reason: they
    were written into the parent document from inside a frame, so they
    are outside the tree Streamlit owns and Streamlit never takes them
    away.

    THE SECTION INDEX. `_nav_bridge` copies it out of the note, because
    the frame is sized to the whole document and nothing inside it can
    stick to anything. Pressing Back left that report's section names
    sitting under Get started, linking into a document no longer there.

    THE NOTE'S HEIGHT. `fitFrame` sets the frame's height AND its
    wrapper's, so the page scrolls once instead of through a nested
    scrollbar. Streamlit then recycles that wrapper for whatever
    element lands in the same position on the next screen - and the
    inline height goes with it. Measured on the home screen one click
    after a report: a `stElementContainer` still 37,369px tall, so the
    index and the closing band rendered correctly 37,000px below the
    fold with nothing but marble in between. The page looked like it
    had stopped rendering halfway, and a reload fixed it because a
    reload builds the DOM again. That is the whole of the Back defect.

    Keyed on the view rather than on whether a tall frame is present,
    because the frame mounts after this runs and a check would race it.
    """
    components.html(
        r"""<script>
        (function () {
          var doc;
          try { doc = window.parent.document; } catch (e) { return; }
          if (!doc) return;

          function clean() {
            var nav = doc.getElementById('ar-shell-nav');
            if (nav) nav.remove();

            // Any inline height a note left behind. Only a note writes
            // one this big - Streamlit sizes its own containers with
            // classes, not with inline pixels - so the test is the
            // size rather than the element, and it cannot catch a
            // legitimately tall element on a screen that has no note.
            var sized = doc.querySelectorAll('[style*="height"]');
            for (var i = 0; i < sized.length; i++) {
              var el = sized[i];
              if (parseFloat(el.style.height) > 1200) el.style.height = '';
            }
          }

          clean();
          // And again after the screen settles. The rerun that brings
          // a reader here is still writing elements when this frame
          // first runs, so the stale wrapper can be re-created under
          // us; three cheap passes cost nothing and close the race.
          var n = 0;
          var timer = setInterval(function () {
            clean();
            if (++n > 3) clearInterval(timer);
          }, 220);
        })();
        </script>""",
        height=0,
    )


# Below the gate, so nothing renders for a visitor who has not got in,
# and below the definition, which is where it has to be in a module that
# executes top to bottom.
_back_bridge()
_stay_light()
# The reading screen rebuilds the index a moment later; every other
# screen is telling the page it has no sections.
if st.session_state.get("view") != "samples":
    _drop_nav()
report = st.session_state.get("report")
presets = load_presets()



def _download_row(slug: str, html: str, key: str,
                  markdown_text: str = "") -> None:
    """The note, in the four shapes a reader circulates it in.

    Behind ONE control, not spread across a row of four or five.

    Spread, they were the loudest thing on the report screen: five
    equal buttons, none of which is what a reader came to do. A reader
    arrives to READ the note; circulating it is what happens once,
    afterwards, and a format is a decision taken at that moment rather
    than an option that needs to be standing by. One button named for
    the act, opening on the formats, puts the choice exactly where the
    choice is made and gives the screen back to the document.

    The formats stay four (five with Markdown), because each is a
    different act and no single file is all of them - see below. What
    changed is when a reader is asked.

    Where the file lands and what it is called is the browser's and the
    operating system's to decide, not this app's: a page cannot open a
    save dialog, and the one it can reach is the one the reader's own
    browser opens when "Ask where to save each file" is on. The
    filename is the part that IS ours, so each format carries the
    ticker and the words research-report rather than a hash.

    HTML is the report itself - the file this product actually
    builds, with its live citations back to EDGAR.

    PDF is the BROWSER'S, not a server renderer's. The report carries a
    complete print stylesheet, so the browser lays it out with the real
    typography and keeps every citation clickable; every PDF engine
    installable without system libraries would re-flow it worse and
    flatten the links. Calling `print()` on the frame is therefore the
    higher-fidelity answer, not the lazy one. It is a button and not a
    download because the file is produced by the reader's own print
    dialog, where they choose the paper.

    DOCX is for marking up and for pasting a section into a memo, which
    is the one thing a PDF cannot do.

    PPTX exists because pitches happen in a room. It is a summary and
    says so on its cover: a slide cannot carry a reconciliation table,
    and a reader who mistakes the deck for the evidence has been misled
    by the format.
    """
    # Markdown only where a report object exists to render it. It is
    # NOT derived from the HTML here: `export.report_to_markdown` is
    # the one implementation, and a second one reading the rendered
    # document back would be a second source of truth for the same
    # file - the exact fault that put two free cash flow series in one
    # note. A screen without a report object offers four, not a fifth
    # built a different way.
    # The same repair the framed copy gets. A note is downloaded to be
    # opened outside this app, where `fitFrame` has no frame to size -
    # but `arTableStops` still has tables to mark, and both died in the
    # same SyntaxError. A reader who saves the file should not be saving
    # the broken one.
    html = frame.repair(html)

    # The payloads are built when the menu OPENS, not on every rerun of
    # the screen. `to_docx` and `to_pptx` each walk the whole document,
    # and a reader who never downloads anything - most of them - was
    # paying for both on every single interaction with the page.
    with st.popover("Download", use_container_width=True,
                    icon=":material/download:"):
        write(ui.download_note())
        st.download_button(
            "HTML", data=html, file_name=f"{slug}-research-report.html",
            mime="text/html", use_container_width=True,
            help="The report itself, with its citations live to EDGAR.",
            key=f"{key}_dl_html")
        if st.button("PDF", use_container_width=True,
                     help="Opens your print dialog, where you choose the "
                          "paper and save as PDF.",
                     key=f"{key}_dl_pdf"):
            st.session_state["print_note"] = True
        st.download_button(
            "Word", data=convert.to_docx(html, _sample_label_plain(slug, html)),
            file_name=f"{slug}-research-report.docx",
            mime=("application/vnd.openxmlformats-officedocument"
                  ".wordprocessingml.document"),
            use_container_width=True,
            help="For marking up, or pasting a section into a memo.",
            key=f"{key}_dl_docx")
        st.download_button(
            "PowerPoint",
            data=convert.to_pptx(html, _sample_label_plain(slug, html)),
            file_name=f"{slug}-research-report.pptx",
            mime=("application/vnd.openxmlformats-officedocument"
                  ".presentationml.presentation"),
            use_container_width=True,
            help="A summary deck. It is not the evidence, and says so.",
            key=f"{key}_dl_pptx")
        if markdown_text:
            st.download_button(
                "Markdown", data=markdown_text,
                file_name=f"{slug}-research-report.md", mime="text/markdown",
                use_container_width=True,
                help="Plain text, for a repository or a notes app.",
                key=f"{key}_dl_md")
    if st.session_state.pop("print_note", False):
        _print_bridge()


def _print_bridge() -> None:
    """Hand the note's own document to the browser's print dialog.

    The frame is same-origin, so its window is reachable and printing
    IT rather than the page prints the note alone - without the shell's
    topbar, buttons and padding, which is what a reader asking for a
    PDF of a research note means.
    """
    components.html(
        r"""<script>
        (function () {
          var doc;
          try { doc = window.parent.document; } catch (e) { return; }
          if (!doc) return;
          // The note is the tallest frame on the page; the bridges are
          // zero-height. Picking by size avoids depending on an
          // attribute Streamlit owns and may rename.
          var best = null;
          var frames = doc.querySelectorAll("iframe");
          for (var i = 0; i < frames.length; i++) {
            if (!best || frames[i].offsetHeight > best.offsetHeight) {
              best = frames[i];
            }
          }
          // On the live report screen the note is written straight
          // into the page rather than framed, so there is no tall
          // frame to print and the page itself is the document.
          var target = (best && best.offsetHeight > 400 && best.contentWindow)
            ? best.contentWindow : win;
          try {
            target.focus();
            target.print();
          } catch (e) { /* a cross-origin frame cannot be printed */ }
        })();
        </script>""",
        height=0,
    )


def _sample_label_plain(slug: str, html: str) -> str:
    """The document's own title, for the file it is converted into.

    Read out of the note rather than passed in, so a converted file
    carries the same name the document carries - the one place these
    could disagree is the one place nobody would look.
    """
    found = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
    if found:
        text = re.sub(r"<[^>]+>", " ", found.group(1))
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            return text
    return slug.replace("-", " ").upper()


def _nav_bridge() -> None:
    """Put the note's section index where it can actually stick.

    `position: sticky` resolves against the element's own scrollport.
    `fitFrame` sizes the note's iframe to the full height of the
    document inside it - 35,691px for ADP - precisely so the page
    scrolls once instead of through a nested scrollbar. The cost,
    unnoticed until it was measured, is that the note's document then
    never scrolls, so nothing inside it can stick to anything: the
    section index sat at viewport-top 773 at the top of the note and
    at -19,227 twenty thousand pixels down. On the longest screen in
    the product a reader had no navigation at all past the first
    screen.

    The scrollport is the shell's own `section.stMain`, so the index
    has to live out here. This copies it out of the note, hides the
    original, and scrolls the parent to the frame's offset plus the
    section's offset inside it - the frame is same-origin, so that
    offset is readable.

    Same shape as `_back_bridge`: a zero-height component that reaches
    its parent. The downloaded file is untouched and keeps its own
    sticky index, because there the document is what scrolls.
    """
    components.html(
        r"""<script>
        (function () {
          var doc;
          try { doc = window.parent.document; } catch (e) { return; }
          if (!doc) return;
          var win = doc.defaultView;

          // The scrolling function is INSTALLED INTO THE PARENT, as a
          // script element whose text the parent evaluates, and the
          // links call it through inline onclick attributes.
          //
          // The first version added listeners with addEventListener
          // from in here. Those closures belong to this component
          // iframe's realm, and Streamlit discards that iframe on the
          // next rerun - so the nav rendered, looked right, and did
          // nothing when clicked, which is the worst of the three
          // possible outcomes. Parent-realm code outlives this frame.
          // THE 113 BELOW IS THE SAME 113 THE STYLESHEET DECLARES.
          //
          // `.ar-sec` carries `scroll-margin-top: calc(var(--nav-h) +
          // 72px)`, which is what a section clears when the BROWSER
          // scrolls to it. Nothing here goes through the browser: this
          // sets `scrollTop` by hand, so scroll-margin never applies
          // and the figure has to be repeated. It cleared 12px, and
          // the page's top bar is fixed and 56px tall, so every
          // section a reader jumped to from these tabs landed under
          // the bar with its heading hidden and the body text where
          // the heading should have been - which is the inch.
          //
          // The offset was measured wrong as well. `offsetTop`
          // resolves against the nearest positioned ancestor, which
          // here is `.ar-page` and carries 2.4rem of its own top
          // padding, so the error compounded. A bounding rect inside a
          // document that cannot scroll IS its offset from the top of
          // that document, and the scrollTop term is there for the
          // case where it can.
          if (!win.__arNavGo) {
            var install = doc.createElement('script');
            install.textContent =
              'window.__arNavGo = function (id) {' +
              '  var frames = document.querySelectorAll("iframe");' +
              '  var frame = null;' +
              '  for (var i = 0; i < frames.length; i++) {' +
              '    if (frames[i].getBoundingClientRect().height > 1200) {' +
              '      frame = frames[i];' +
              '    }' +
              '  }' +
              '  if (!frame) return;' +
              '  var inner = frame.contentDocument;' +
              '  if (!inner) return;' +
              '  var target = inner.getElementById(id);' +
              '  if (!target) return;' +
              '  var scroller = document.querySelector("section.stMain")' +
              '    || document.scrollingElement;' +
              '  var inside = target.getBoundingClientRect().top' +
              '    + (inner.documentElement.scrollTop || 0);' +
              '  var top = frame.getBoundingClientRect().top' +
              '    + scroller.scrollTop' +
              '    - scroller.getBoundingClientRect().top' +
              '    + inside;' +
              '  /* Not behaviour:"smooth". Measured on this container:' +
              '     a smooth scrollTo is a silent no-op - scrollTop stays' +
              '     where it was - while the same call without it lands' +
              '     exactly. Something in the host cancels it, and a' +
              '     navigation that does not navigate is worse than one' +
              '     that does not animate. */' +
              '  scroller.scrollTop = top - 113;' +
              '  var cls = target.classList;' +
              '  cls.remove("ar-hit");' +
              '  void target.offsetWidth;' +
              '  cls.add("ar-hit");' +
              '  window.setTimeout(function () {' +
              '    cls.remove("ar-hit");' +
              '  }, 2400);' +
              '};';
            doc.head.appendChild(install);
          }

          function build() {
            var frames = doc.querySelectorAll('iframe');
            var frame = null;
            for (var i = 0; i < frames.length; i++) {
              if (frames[i].getBoundingClientRect().height > 1200) {
                frame = frames[i];
              }
            }
            if (!frame) return false;
            var inner;
            try { inner = frame.contentDocument; } catch (e) { return false; }
            if (!inner) return false;
            var source = inner.querySelector('.ar-nav');
            if (!source) return false;

            var host = frame.closest('[data-testid="stElementContainer"]')
              || frame.parentElement;
            if (!host || !host.parentNode) return false;

            var existing = doc.getElementById('ar-shell-nav');
            if (existing) existing.remove();

            var nav = doc.createElement('nav');
            nav.id = 'ar-shell-nav';
            nav.className = 'ar-shell-nav';
            nav.setAttribute('aria-label', 'Sections');

            var links = source.querySelectorAll('a');
            for (var j = 0; j < links.length; j++) {
              var id = (links[j].getAttribute('href') || '').replace('#', '');
              if (!/^[A-Za-z0-9_-]+$/.test(id)) continue;
              var a = doc.createElement('a');
              a.textContent = links[j].textContent;
              a.href = '#' + id;
              a.setAttribute(
                'onclick', "window.__arNavGo('" + id + "');return false;"
              );
              nav.appendChild(a);
            }
            if (!nav.children.length) return false;

            host.parentNode.insertBefore(nav, host);
            // The original would otherwise print twice, once dead.
            source.style.display = 'none';
            return true;
          }

          var tries = 0;
          var timer = setInterval(function () {
            tries += 1;
            if (build() || tries > 40) clearInterval(timer);
          }, 250);
        })();
        </script>""",
        height=0,
    )


def _controls(key: str) -> tuple[str, str, str, bool]:
    """The report form. Rendered inline on the empty workspace and inside
    a dialog once there is a report to replace."""
    # `help` rather than another caption: it is the one parameter
    # Streamlit wires to the widget with aria-describedby, and this
    # constraint appears nowhere on screen - `max_chars` truncates
    # typing silently, so a reader who pastes a longer symbol watches
    # characters vanish with no explanation. The longer prose below
    # stays a visible caption, because it is read by everyone there
    # and a tooltip is read by almost nobody.
    ticker = st.text_input(
        "Ticker", value="AAPL", max_chars=8, key=f"{key}_ticker",
        help="Up to 8 characters.",
    ).strip().upper()
    st.caption(
        "A US-listed company symbol. The tool looks it up in the SEC's own "
        "ticker list, so anything that files with the SEC works and "
        "anything else is refused by name."
    )
    # "Strategy", not "Mandate". The word mandate is real and citable -
    # CFA Standard III(C) uses "mandate, strategy, or style" in sequence -
    # but a mandate is a document agreed between an asset owner and a
    # manager, not a line someone types into a box, and "Long-only,
    # quality compounders" is a style. The word stays where the object
    # genuinely is one: MandateProfile, and the note's "Prepared for" line.
    choice = st.selectbox(
        "Strategy",
        ["Describe my own"] + [p.name for p in presets],
        index=1,
        key=f"{key}_preset",
    )
    prefill = (
        ""
        if choice == "Describe my own"
        else next(p.description for p in presets if p.name == choice)
    )
    # Streamlit ignores `value=` once a keyed widget exists: on every
    # rerun after the first, session state wins. So changing the
    # selector recomputed the prefill and the field kept whatever was
    # in it - choosing "Describe my own" left the previous preset's
    # paragraph sitting in a box labelled as the reader's own words,
    # which is the one field here that must not put words in their
    # mouth. The seed is written into state when, and only when, the
    # selection changes, so an edited description survives a rerun but
    # a new selection replaces it.
    seen = f"{key}_preset_seen"
    if st.session_state.get(seen) != choice:
        st.session_state[seen] = choice
        st.session_state[f"{key}_mandate"] = prefill
    # Tall enough for the seeded description. At 110 the default content
    # was cut through the middle of a line of type, so the first thing a
    # reader saw of the field they most need to read was the app failing
    # to hold its own text.
    # No `value=`. Session state above is what drives this field, and
    # Streamlit ignores `value` once a keyed widget exists - so the two
    # together are two sources of truth for one box, one of which does
    # nothing, and Streamlit logs a warning on every render saying so.
    mandate_text = st.text_area(
        "How you invest", height=150, key=f"{key}_mandate",
    )
    # Plain words first, then the term of art, rather than the term alone.
    # A reviewer who does not work in finance read "Mandate" and could not
    # tell whether it was real vocabulary or invented, which is a fair
    # reaction to a one-word label with nothing around it. A mandate is
    # the standing brief a fund is run to; saying what it does here means
    # a reader needs no glossary, and a portfolio manager still sees the
    # word they would use themselves.
    st.caption(
        "Horizon, what you hold, and what would make you sell. This "
        "changes which findings the report leads with and in what order. It "
        "does not change a single reported figure, a citation, or which "
        "disagreements with management get disclosed."
    )
    urls_text = st.text_area(
        "Other documents to read (URLs, optional)", height=70,
        placeholder="https://  one per line",
        key=f"{key}_urls",
        # The format lived only in the placeholder, which disappears
        # on the first keystroke and was never an accessible name.
        help="One URL per line.",
    )
    # No running budget figure here. It used to print the remaining daily
    # allowance, which told a reviewer a number that is none of their
    # business and invited them to treat the demo as a meter rather than
    # as a research tool. The cap still binds; it simply does so quietly,
    # and says so only in the one case where it has to - when a run is
    # refused, which is the only moment the figure explains anything.
    st.caption(
        "Leave this empty and the report is built from SEC filings alone. "
        "Paste a public web page - a transcript, a press release, a broker "
        "note - and it is read alongside them. Anything found this way is "
        "labelled as a secondary source and attributed as opinion, never "
        "mixed in with the filed figures."
    )
    # Back sits with the action it is an alternative to, at the foot of
    # the form, rather than above it where it read as a page control. The
    # primary keeps most of the width; leaving is the smaller gesture.
    #
    # This form had a second home: a "New report" dialog opened from the
    # report screen, where the same control had to read "Cancel" and
    # dismiss rather than navigate, because labelling it "Back" there
    # walked a reader away from a report that cost a minute and about a
    # dollar. That dialog is gone - a reader looking at a finished report
    # did not come to start another, and the home screen offers that act
    # one click away - so the form has one home again and the control one
    # meaning.
    row = st.columns([3, 1])
    run = row[0].button(
        "Generate report", type="primary", use_container_width=True,
        key=f"{key}_run",
    )
    if row[1].button("Back", use_container_width=True, key=f"{key}_back"):
        go("home")
    return ticker, mandate_text, urls_text, run


def generate(ticker: str, mandate_text: str, urls: list[str]):
    # Reserved, not checked: the estimate is charged to the shared counter
    # before the run starts, so two visitors arriving together cannot both
    # pass a check neither has yet paid for.
    try:
        spend.reserve(
            st.session_state["session_spend"], ESTIMATED_REPORT_COST_USD
        )
    except SpendLimitExceeded as exc:
        write(ui.shell_status("error", "Budget", str(exc)))
        return None
    st.session_state["session_spend"] += ESTIMATED_REPORT_COST_USD

    user_sources = []

    # Call A costs roughly a dollar and runs before Call B, which is the one
    # that can fail on a truncated structured response. Recording the cost
    # only after both succeeded meant a repeatable late failure spent real
    # money against a counter that never moved, and neither cap ever bound.
    # Scoped rather than differenced against the provider's cumulative
    # counter. The provider is shared by every browser session, so a
    # before-and-after reading of that counter charged this visitor for
    # whatever other visitors spent while this run was in flight.
    try:
        with llm.usage_scope() as run:
            return _generate(ticker, mandate_text, urls, user_sources)
    finally:
        # Settle the reservation against what it really cost. The session
        # total is corrected the same way, so the estimate's headroom is
        # returned to the visitor rather than quietly kept.
        cost = run.cost_usd
        spend.settle(ESTIMATED_REPORT_COST_USD, cost)
        st.session_state["session_spend"] += cost - ESTIMATED_REPORT_COST_USD


def _generate(ticker: str, mandate_text: str, urls: list[str], user_sources: list):
    with st.status(f"Building {ticker}", expanded=True) as status:
        # The stage lines below all land within the first few seconds and
        # the longest stage then runs silently for over a minute, which
        # reads as a hung process. The bar is a time estimate, not measured
        # progress, and stops short of full for that reason; it is honest
        # here only because this block mounts once per run and is replaced
        # when the run ends, so it cannot replay on an unrelated rerun.
        # A placeholder that IS the live region, re-rendered per stage.
        #
        # The previous version wrote the region as one closed markdown
        # element and then wrote the stage lines after it with st.write.
        # st.markdown is not a container: its div closes, and every
        # stage line landed as a sibling outside the region, so nothing
        # was ever announced. The comment above it said the opposite -
        # the second time in this file that a note described an
        # intention rather than the code - which is why the stage text
        # is now inside the markup the region owns, where it can be seen
        # to be there.
        stage_slot = st.empty()

        def say(sentence: str) -> None:
            """Show a stage, and announce it once."""
            # No `aria-busy`. It was set here on every render and
            # never cleared, and aria-busy="true" instructs assistive
            # technology to withhold changes until it is false - so a
            # conforming screen reader announced none of the stages of
            # a ninety-second run. There is nothing for it to mark
            # anyway: the stage text IS the status, and the bar beside
            # it is already aria-hidden.
            stage_slot.markdown(
                '<div role="status" aria-live="polite" aria-atomic="true">'
                f"<p class=\"ar-stage\">{escape(sentence)}</p>"
                '<div class="ar-progress" aria-hidden="true"><i></i></div>'
                "</div>",
                unsafe_allow_html=True,
            )

        for url in urls:
            try:
                user_sources.append(fetch_user_source(url))
                st.write(f"Source accepted: {url}")
            except UrlRejected as exc:
                st.write(f"Source rejected ({url}): {exc}")

        say("Retrieving filings, market data and the peer set")
        bundle = assemble_bundle(ticker, settings, edgar, finnhub, llm)
        st.write(
            f"{len(bundle.passages)} passages, "
            f"{bundle.total_passage_chars:,} characters"
        )

        say("Parsing mandate")
        mandate = (
            parse_mandate(mandate_text, llm)
            if mandate_text.strip()
            else default_profile()
        )

        say("Drafting descriptive sections and verifying citations")
        narrative = generate_narrative(
            bundle,
            llm,
            effort=settings.llm.effort.get("narrative", "medium"),
            user_sources=user_sources,
        )

        say("Reconciling the narrative against filed figures")
        reconciliation = generate_reconciliation(
            bundle,
            narrative,
            mandate,
            llm,
            effort=settings.llm.effort.get("reconciliation", "high"),
        )
        status.update(label=f"{ticker} complete", state="complete", expanded=False)

    return build_report(bundle, mandate, narrative, reconciliation)


def _failure_message(exc: BaseException) -> str:
    """What a reader is told when a run fails.

    Never `str(exc)`. The deployment sets `showErrorDetails` to none so
    a traceback cannot reach a visitor, and this line printed the
    exception text straight into the page anyway - which is the same
    disclosure by a different route, and can carry a URL, a provider's
    error body or a key name.

    Mapped to what the reader can act on instead. The exception is still
    raised into the server log, where the owner can read it.
    """
    name = type(exc).__name__
    text = str(exc).lower()

    if "ticker" in text or "not found" in text or name == "KeyError":
        return (
            "That ticker was not found in the SEC's own ticker list. Check "
            "the symbol and try again - the tool covers US-listed filers "
            "only."
        )
    if "budget" in text or "cap" in text or "spend" in text:
        return (
            "The spending cap for this demo has been reached, so no new "
            "report can be built. The sample reports are still available and "
            "cost nothing."
        )
    if any(word in text for word in ("timeout", "timed out", "connection",
                                     "network", "503", "502")):
        return (
            "A source did not answer in time. This is usually temporary; "
            "trying again in a minute often works."
        )
    if "403" in text or "rate" in text:
        return (
            "SEC EDGAR refused the request, which it does when it is busy. "
            "Waiting a minute and trying again usually clears it."
        )
    if "api" in text or "auth" in text or "401" in text:
        return (
            "The model provider rejected the request. This is a "
            "configuration problem rather than something you can fix from "
            "here; the owner has been given the detail in the logs."
        )
    return (
        "The report could not be generated. The failure has been recorded "
        "in the server log; nothing was charged for an incomplete run."
    )


def _run_pending() -> None:
    pending = st.session_state.pop("pending", None)
    if not pending:
        return
    ticker, mandate_text, urls_text = pending
    urls = [u.strip() for u in urls_text.splitlines() if u.strip()]
    # The report already on screen survives a failure. Assigning the
    # result straight into session state discarded it whenever `generate`
    # returned None, which it does on a budget refusal, so a visitor who
    # hit the cap lost the note they were reading and landed back on an
    # empty form.
    try:
        fresh = generate(ticker, mandate_text, urls)
    except Exception as exc:
        # Logged with its traceback for the owner; the reader is told
        # what they can do about it.
        logging.getLogger("asset_researcher").exception(
            "report generation failed for %s", ticker
        )
        # Held, not drawn here. `_run_pending` executes before any view
        # writes its chrome, so rendering the failure at this point put
        # the error and its Try again button above the topbar, with the
        # form restated underneath - a message floating above the page
        # it belongs to. The workspace draws it in place.
        #
        # urls_text, not urls: that slot is unpacked above as the raw
        # textarea contents and split here, so storing the parsed list
        # would hand a list to `.splitlines()` on the next run.
        st.session_state["failure"] = (
            _failure_message(exc),
            (ticker, mandate_text, urls_text),
        )
        return
    st.session_state.pop("failure", None)
    if fresh is not None:
        st.session_state["report"] = fresh
        # Cleared before the attempt. It was only ever set, never
        # reset, so after one successful save the Back guard believed
        # every later report was on disk - including one whose save
        # raised, which is the single case the guard exists for.
        st.session_state.pop("report_slug", None)
        # Written down before it is shown. The index on the first
        # screen is a table of links now, and a link is a page load:
        # without this, the first row a reader clicked would end the
        # session holding the report they had just paid for. A failure
        # to save is not a reason to lose the report that is in hand,
        # so it is logged and the screen carries on.
        try:
            scope = _session_scope()
            saved = reports_store.save(
                fresh.ticker,
                f"{fresh.bundle.company_name} ({fresh.ticker})",
                report_to_html(fresh),
                scope=scope,
            )
            st.session_state["report_slug"] = saved.slug
            # The scope goes into the URL HERE, not on the next
            # render. `_session_scope` publishes it only once the
            # store holds something, and the only call during a run is
            # the one above - which happens before the file exists. So
            # a visitor's first report left the URL bare, and a reload
            # at that moment started a fresh session with a fresh
            # scope and orphaned it: on disk, under a name nothing in
            # the UI could reach again.
            st.query_params["sid"] = scope
        except Exception:
            logging.getLogger("asset_researcher").exception(
                "could not save the rendered report for %s", fresh.ticker
            )
        # A finished run is its own screen. Without this the report was
        # not a view at all: it rendered whenever one existed, whatever
        # the view said, which is what made Home a dead button.
        #
        # The address bar has to follow, and did not. `_sync_view_from_url`
        # runs at the top of every rerun and adopts whatever the URL
        # says; the URL still read `view=tool`, put there by the form
        # screen. So the report rendered once and the first rerun after
        # it - any button, any widget - set the view back to `tool` and
        # drew the empty form, discarding the screen the visitor had
        # just waited ninety seconds for. Found by running a real
        # report through the browser; no test clicks Generate, because
        # that queues a paid run.
        st.session_state["view"] = "report"
        st.query_params["view"] = "report"


# ------------------------------------------------------------------- home

if st.session_state["view"] == "home":
    # The link first, its target where the CONTENT starts. The span
    # used to sit above the topbar, so activating the link moved focus
    # backwards past the very thing it offers to skip.
    _skip_link("ar-home", "Skip to start")
    write(ui.topbar("reports"))
    write(ui.home())
    write('<span id="ar-home" tabindex="-1" role="group" aria-label="Start"></span>')

    notes = _documents()
    has_samples = bool(notes)

    # One column, not two. The listing used to sit in 1.9 of a 2.9-part
    # split with Get started in a rail beside it, which left a
    # four-column table rattling around in two thirds of a wide screen
    # and the lower half of the page empty - the owner's report was
    # "so much goddamn whitespace all around the front page".
    #
    # The table now runs the full measure and carries seven columns
    # instead of four, and the instructions sit beneath it as a row of
    # four steps rather than a stacked card. That is the right order
    # besides: a reader arriving at a tool they have been sent looks
    # first at what it produced, and reads how to drive it second.
    rows = []
    for note in notes:
        label = _sample_label(note.title)
        # Guarded, because `rpartition` on a string with no "(" returns
        # ("", "", whole): the Ticker cell took the entire company name
        # and the Company cell fell back to the same name, printing it
        # twice across two columns. Every title this app writes carries
        # a ticker in parentheses, so it takes a hand-edited or legacy
        # file to reach - which is exactly the kind of row an index has
        # to survive rather than garble.
        if "(" in label:
            name, _, ticker = label.rpartition("(")
            ticker = ticker.rstrip(")")
        else:
            name, ticker = label, ""
        figures = note_index.summarise(note.html)
        rows.append(
            {
                "ticker": ticker or note.slug.split("-")[0].upper(),
                "company": name.strip() or label,
                "slug": note.slug,
                **figures,
            }
        )
    # Get started is gone, and the opening block says what it said.
    # Four numbered steps occupied a third of the first screen to tell a
    # reader to press a button that was directly beneath them, to name
    # the two fields the form already labels, and to repeat the run
    # length - three of the four were the interface describing itself.
    # What was actually load-bearing (what you supply, where the figures
    # come from, how long it takes) is one sentence under the opening
    # line now, and the button follows it immediately.

    # The action, then the way back to a held report. Sized rather than
    # stretched: a primary button spanning 1120px reads as a banner.
    acts = st.columns([1.4, 1.4, 4])
    if acts[0].button(ui.START_LABEL, type="primary",
                      use_container_width=True, key="enter"):
        go("tool")
    # A held report is reachable again. Leaving one is navigation, not
    # disposal: it cost a minute and about a dollar, so the only thing
    # that throws it away is the browser's own Back, which asks first.
    if st.session_state.get("report") is not None:
        if acts[1].button("Return to report", use_container_width=True,
                          key="back_to_report"):
            go("report")

    # The subtitle that stood here said what the table already shows.
    write(ui.head("Reports", eyebrow="Archive"))
    # No card. An index is a list of rows on the page, the way every
    # research index worth copying renders one - the hairlines between
    # the rows do the grouping, and a box around them groups it twice.
    write(ui.report_rows(rows, token=_unlock_token(), scope=_scope_for_links()))
    if st.session_state.get("samples_problem"):
        write(ui.shell_status("warning", "Samples",
                        st.session_state["samples_problem"]))
    # The page's ending. Both lines are true of THIS screen: it lists
    # reports built from filings, and it is an index rather than advice.
    write(ui.closing([
        "Figures are read from SEC EDGAR company facts, the XBRL a "
        "company files itself, and every one in a report links back to "
        "the filing it came from.",
        "Research tooling, not investment advice. A citation locates a "
        "figure in its source; whether the figure supports the claim "
        "beside it is what the report is for, and what a reader is "
        "meant to judge.",
    ]))
    st.stop()


# ---------------------------------------------------------------- samples

if st.session_state["view"] == "samples":
    _skip_link("ar-samples", "Skip to the report")
    # Not `samples`: that is the module, imported above, and rebinding it
    # here would break any later call to samples.load in this block.
    notes = _documents()
    write(ui.topbar("samples"))

    # Before any control. This view is addressable by URL, so a bookmark,
    # a pasted link or the browser's Back reaches it whether or not the
    # button that leads here was ever rendered - and with no archive the
    # picker that used to stand here was built over an empty list and
    # raised StopIteration into a red error panel, which is the most
    # expensive single thing that can happen on a page a reader is
    # judging.
    if not notes:
        # The empty state is this screen's content, so the bypass link
        # has to land on it here too. Moving the single target down to
        # the iframe left this branch with a link pointing at an id that
        # was never written - caught by the suite, which checks the
        # target exists on the screen rather than that the markup
        # contains the word.
        write('<span id="ar-samples" tabindex="-1" role="group" aria-label="The report"></span>')
        write(ui.samples_empty())
        if st.session_state.get("samples_problem"):
            write(ui.shell_status("warning", "Samples",
                            st.session_state["samples_problem"]))
        gone = st.columns([1.4, 1.4, 4])
        if gone[0].button("Back", key="samples_back_empty"):
            go("home")
        if gone[1].button(ui.NEW_LABEL, type="primary",
                          use_container_width=True,
                          key="samples_build_empty"):
            go("tool")
        st.stop()

    # ONE report, named by the link that reached here.
    #
    # This screen used to carry a radio of every note in the archive
    # above the document, so opening one report handed the reader a
    # six-way picker they had already made their choice in. A row on the
    # index is a link to a document, and a link to a document opens that
    # document. The list lives on the home screen, which is the one
    # place a list belongs.
    #
    # `s` is hostile input: it is matched against the documents that
    # exist rather than used to find one, so an unknown or hand-edited
    # value falls back to the newest rather than raising.
    asked = st.query_params.get("s") or ""
    note = next((d for d in notes if d.slug == asked), notes[0])

    write(ui.report_head(
        _sample_label(note.title),
        is_sample=getattr(note, "shipped", False),
    ))

    # Two controls, one row, equal width: the way out of this report and
    # the way to take it with you.
    #
    # "Generate a new report" used to sit between them, as the primary.
    # A reader who has opened a report has not come here to start a
    # different one, and the home screen - one Back away - offers that
    # act where it belongs, named and alone. Standing here it was the
    # blackest thing on a screen whose subject is a document, competing
    # with the document for the eye and offering to leave it.
    acts = st.columns([1.5, 1.5, 4])
    if acts[0].button("Back", use_container_width=True, key="samples_back"):
        go("home")
    with acts[1]:
        _download_row(note.slug, note.html, key="sample")

    # NOTE: `components.v1.html` is deprecated and Streamlit's own warning
    # gives a removal date that has now passed, so this call is on
    # borrowed time. `st.iframe` is not a replacement for it: that takes a
    # URL or a path, and this needs to render a complete HTML document
    # held in memory.
    #
    # Rendered in its own document rather than injected into this page:
    # each note is a complete HTML file carrying its own stylesheet, and
    # inlining it would let those rules reach the app around it.
    # 2,000px is the height Streamlit is told; the note then sizes its
    # own frame to its content, because the frame is same-origin and the
    # document inside it can reach `window.frameElement`.
    _nav_bridge()
    # The bypass target belongs HERE, not under the topbar.
    #
    # It sat immediately after the bar, which put it before the note's
    # title, the Back button, "Generate a new report" and the four
    # export buttons. A keyboard user who took a link reading "Skip to
    # the report" still had five controls to traverse before reaching
    # one. The link did not bypass the block it is named after, which is
    # the whole of SC 2.4.1, and it is the kind of defect that only
    # exists for the people who need the link.
    #
    # Home and the workspace already place their targets after the
    # content being skipped. This view was the one that was not updated.
    write('<span id="ar-samples" tabindex="-1" role="group" aria-label="The report"></span>')
    components.html(framed(note.html), height=2000, scrolling=True)
    st.stop()


# -------------------------------------------------------------- workspace

_run_pending()
report = st.session_state.get("report")

# Only the report view shows a report, and it needs one to show. A view
# asking for a report that is no longer held falls back to the form
# rather than rendering a blank screen.
if st.session_state["view"] == "report" and report is None:
    st.session_state["view"] = "tool"

if st.session_state["view"] != "report" or report is None:
    _skip_link("ar-form", "Skip to the form")
    # One column. This was `st.columns([1.15, 1])` with nothing ever
    # written to the right half, so the screen where a reader decides
    # whether the tool is serious was 46% empty cream and looked like a
    # layout that had broken. The form sits at its own measure instead.
    write(ui.topbar("tool"))
    write(ui.workspace_intro())
    failure = st.session_state.get("failure")
    if failure:
        message, previous = failure
        write(ui.shell_status("error", "Failed", message))
        if st.button("Try again", key="retry_failed"):
            st.session_state["pending"] = previous
            st.session_state.pop("failure", None)
            st.rerun()
    # Below the heading and below any failure message, so "Skip to the
    # form" lands at the form rather than above the page.
    write('<span id="ar-form" tabindex="-1" role="group" aria-label="Report form"></span>')
    ticker, mandate_text, urls_text, run = _controls("inline")
    if run and ticker:
        st.session_state["pending"] = (ticker, mandate_text, urls_text)
        st.rerun()
    if run and not ticker:
        write(ui.shell_status("error", "Input", "Enter a ticker."))
    # This screen ends too. Its two lines are the ones true HERE: what
    # a run costs a reader in time, and what it will and will not read.
    write(ui.closing([
        "A run reads the company's filings from SEC EDGAR and writes "
        "the report. It takes about five minutes and is not "
        "interactive once it starts.",
        "Research tooling, not investment advice.",
    ]))
    st.stop()


bundle = report.bundle
rec = report.reconciliation
price = bundle.quote.price if bundle.quote else None
cases = bundle.valuation_cases
implied = bundle.implied
context = bundle.cash_context

# ----------------------------------------------------------------- masthead

# The bar the rest of the shell carries. This screen is the longest in
# the product and had no persistent chrome at all, so a reader deep in a
# 33,000px note had no indication of where they were and no way out
# except the browser's Back - which ends the session holding the live
# report, though the rendered document survives in the index.
# The marker the stylesheet widens the column for. It was declared and
# never emitted, so the report screen - the one that needs the width for
# a sixteen-column comparables table - was rendering in the standard
# column the whole time.
write('<span class="ar-report-view" hidden></span>')
write(ui.topbar("report"))
# Before the action row. This was emitted after New report, Home, HTML
# and Markdown, so on the longest screen in the product the bypass was
# the fifth tab stop rather than the first.
_skip_link("ar-report", "Skip to report")

# Two controls, one row, equal width - the same pair as the sample
# screen, because it is the same screen with a different source.
#
# It was seven: Home, "Generate a new report", and five export buttons
# on a second, narrower row. The new-report dialog is gone from here for
# the reason it is gone from the sample view - a reader looking at a
# finished report did not come to start another, and Home offers it one
# click away - and the exports are behind the one control named for what
# they all are.
#
# Leaving is still a control in the page rather than a browser gesture,
# because the browser's own Back ends the session holding the live
# report.
actions = st.columns([1.5, 1.5, 4])
if actions[0].button("Home", use_container_width=True, key="to_home"):
    go("home")
with actions[1]:
    _download_row(report.ticker.lower(), report_to_html(report), key="live",
                  markdown_text=report_to_markdown(report))

# The marker the Back guard looks for, carrying whether this report
# was written to disk. It almost always was - `_run_pending` saves the
# rendered document before this screen draws - and when it was, leaving
# costs the live view and nothing else, because the index links to the
# file. The guard reads this rather than asking on every Back, which is
# the friction the owner has objected to three times.
write(
    '<span id="ar-report" tabindex="-1" data-saved="'
    + ("1" if st.session_state.get("report_slug") else "0")
    + '"></span>'
)
write(
    ui.masthead(
        bundle.company_name,
        bundle.ticker,
        bundle.as_of,
        [bundle.display_industry, f"Prepared for {report.mandate.summary()}"],
    )
)
write(ui.chips(document.provenance_items(report)))
write(ui.stat_strip(headline_stats(report)))

# ------------------------------------------------------------- document

# The sections come from asset_researcher/ui/document.py, which the export
# also renders. They used to be built here and again there, which is how the
# screen came to show one set of section labels and the file another.
blocks = document.sections(report)
write(ui.nav([s.label for s in blocks]))
for block in blocks:
    write(block.html)

write(
    '<p class="ar-foot" style="margin-top:var(--s7);border-top:1px solid '
    f'var(--rule);padding-top:var(--s3)">{settings.report.disclaimer}</p>'
)

