"""One site, two products: the door between them, and what gets past it.

The Researcher was the whole site. The Screener now ships inside it:
after the passphrase a visitor chooses, each product has an address of
its own, and a link sent before there were two still opens what it was
sent to open. The Screener's data travels sealed, as the notes do.
"""

from __future__ import annotations

import hmac
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from asset_researcher.ui import door
from asset_screener import bundle

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app.py")


def page(at) -> str:
    return " ".join(str(m.value) for m in at.markdown)


def token(secret: str) -> str:
    return hmac.new(secret.encode(), b"asset-researcher-gate-v1", "sha256").hexdigest()[:32]


@pytest.fixture()
def open_site(monkeypatch):
    """No passphrase and no pinned front door: the site as a visitor who
    is already in meets it."""
    monkeypatch.delenv("FRONT_DOOR", raising=False)
    monkeypatch.delenv("DEMO_PASSPHRASE", raising=False)


def test_the_door_is_two_links_each_the_whole_of_its_half():
    markup = door.markup("abc123")
    assert markup.count("<a ") == 2
    assert 'href="?app=researcher&k=abc123"' in markup
    assert 'href="?app=screener&k=abc123"' in markup
    assert markup.count('target="_self"') == 2, "a choice opens here, not in a new tab"
    assert "Asset Researcher" in markup and "Asset Screener" in markup
    # with no passphrase there is no token to carry
    assert 'href="?app=screener"' in door.markup()
    # a token cannot break out of the address it is written into
    assert '"><script>' not in door.markup('"><script>')


def test_each_half_has_its_picture_and_the_picture_is_small():
    """The pictures are of the products, blurred in the file itself: a
    public repository must not carry a readable research note."""
    for product in door.PRODUCTS:
        picture = door.FOLDER / f"{product}.jpg"
        assert picture.exists() and picture.stat().st_size < 60_000
    assert door.markup().count("--shot:url(data:image/jpeg;base64,") == 2


def test_the_bare_address_is_the_door(open_site):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    shown = page(at)
    assert 'class="door"' in shown
    assert "Open the Researcher" in shown and "Open the Screener" in shown
    assert len(at.button) == 0, "the Researcher is not drawn behind the door"


def test_an_address_names_its_product(open_site):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params = {"app": ["researcher"]}
    at = at.run()
    assert not at.exception and 'class="door"' not in page(at)
    assert at.session_state["view"] == "home"


def test_a_link_from_before_there_were_two_still_opens_the_researcher(open_site):
    """The reviewer has links into reports. They name a view, not a
    product, and must not land on a choice."""
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params = {"view": ["home"]}
    at = at.run()
    assert not at.exception and 'class="door"' not in page(at)


def test_an_unknown_product_is_the_door_not_an_error(open_site):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params = {"app": ["../../etc/passwd"]}
    at = at.run()
    assert not at.exception and 'class="door"' in page(at)


def test_the_gate_stands_in_front_of_the_door_and_of_both_products(monkeypatch):
    monkeypatch.delenv("FRONT_DOOR", raising=False)
    monkeypatch.setenv("DEMO_PASSPHRASE", "for-the-test")
    for params in ({}, {"app": ["researcher"]}, {"app": ["screener"]}):
        at = AppTest.from_file(APP, default_timeout=60)
        at.query_params = params
        at = at.run()
        assert not at.exception
        shown = page(at)
        assert 'class="door"' not in shown and "Screens" not in shown
        assert at.text_input(key="gate_input") is not None, params
    # the token the gate hands out opens the door without asking again
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params = {"k": [token("for-the-test")]}
    at = at.run()
    assert 'class="door"' in page(at)
    assert f"k={token('for-the-test')}" in page(at)
    # and a wrong one does not
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params = {"k": ["0" * 32]}
    at = at.run()
    assert 'class="door"' not in page(at)


# ------------------------------------------------------------ the data

def make_store(path: Path) -> None:
    db = sqlite3.connect(path)
    db.execute("create table t (x)")
    db.executemany("insert into t values (?)", [(i,) for i in range(500)])
    db.commit()
    db.close()


def test_the_store_travels_sealed_and_opens_with_its_key(tmp_path):
    store = tmp_path / "made" / "screener.db"
    store.parent.mkdir()
    make_store(store)
    cache = store.parent / "cache"
    cache.mkdir()
    (cache / "year-ago-abc.json").write_text('{"as_of": "2025-12-26"}')
    blob = bundle.pack(store, cache, "the-key")
    assert b"SQLite format" not in blob and b"year-ago" not in blob, "readable in the repository"
    there = tmp_path / "host" / "screener.db"
    sealed = tmp_path / "screener.enc"
    sealed.write_bytes(blob)
    assert bundle.restore(there, "the-key", sealed)
    assert there.read_bytes() == store.read_bytes()
    assert (there.parent / "cache" / "year-ago-abc.json").read_text() == '{"as_of": "2025-12-26"}'


def test_a_wrong_key_or_no_bundle_leaves_no_store(tmp_path):
    store = tmp_path / "screener.db"
    make_store(store)
    sealed = tmp_path / "screener.enc"
    sealed.write_bytes(bundle.pack(store, None, "the-key"))
    there = tmp_path / "host" / "screener.db"
    assert not bundle.restore(there, "another-key", sealed)
    assert not bundle.restore(there, "", sealed)
    assert not bundle.restore(there, "the-key", tmp_path / "absent.enc")
    assert not there.exists()
    with pytest.raises(ValueError):
        bundle.pack(store, None, "")
    with pytest.raises(ValueError):
        bundle.unpack(b"short", "the-key", tmp_path / "x")


def test_a_store_already_there_is_left_alone(tmp_path):
    store = tmp_path / "screener.db"
    make_store(store)
    before = store.read_bytes()
    assert bundle.restore(store, "any", tmp_path / "absent.enc")
    assert store.read_bytes() == before


def test_an_archive_cannot_write_outside_its_folder(tmp_path):
    import io
    import os
    import tarfile

    from cryptography.fernet import Fernet

    from asset_researcher.hosting.samples import _SALT_BYTES, _key

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name in ("../escaped.txt", "cache/../../up.json", "other.db", "screener.db"):
            data = b"x"
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    salt = os.urandom(_SALT_BYTES)
    blob = salt + Fernet(_key("k", salt)).encrypt(buffer.getvalue())
    folder = tmp_path / "in" / "here"
    bundle.unpack(blob, "k", folder)
    written = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert written == ["in/here/screener.db"]


def test_both_halves_of_the_door_are_set_in_the_sign_in_screens_type():
    """The first two screens of the site read as one place. Each half
    used to wear its own product's type, and side by side that looked
    like two sites."""
    css = door.CSS
    assert "Newsreader" in css and "Public Sans" in css
    assert "Space Grotesk" not in css and "Inter" not in css


def test_pointing_at_a_half_moves_it_without_laying_the_page_out_again():
    """An animated width is laid out again on every frame and stuttered.
    The halves move by transform, which is not."""
    css = door.CSS
    assert "flex-grow" not in css
    assert "translate3d" in css and "will-change: transform" in css
    assert "blur(" not in css, "the pictures are blurred in the file, not on the page"


def test_the_sign_in_screen_asks_to_sign_in_and_names_no_product():
    from asset_researcher.ui import components as researcher
    from asset_screener.ui import components as screener

    for gate in (researcher.gate(), screener.gate()):
        assert "Please sign in" in gate
        assert "Asset Researcher" not in gate and "Asset Screener" not in gate
        assert "passphrase you were sent" not in gate


def test_neither_product_dims_the_page_while_it_redraws():
    """Streamlit fades the whole page to a third during a run and snaps
    it back. On pages redrawn on every click that was a flicker."""
    from asset_researcher.ui import theme as researcher
    from asset_screener.ui import theme as screener

    for sheet in (researcher.stylesheet(), screener.stylesheet()):
        assert '[data-stale="true"] { opacity: 1 !important' in sheet


def test_a_newer_bundle_replaces_the_store_an_older_one_left(tmp_path):
    """A host keeps its disk when it is handed new code. It went on
    serving the data it unpacked the first time."""
    import os

    def sealed_with(marker: str, name: str) -> Path:
        source = tmp_path / name
        source.mkdir()
        store = source / bundle.STORE_NAME
        with sqlite3.connect(store) as db:
            db.execute("create table t (v text)")
            db.execute("insert into t values (?)", (marker,))
        blob = tmp_path / f"{name}.enc"
        blob.write_bytes(bundle.pack(store, None, "the-key"))
        return blob

    def held(store: Path) -> str:
        with sqlite3.connect(store) as db:
            return db.execute("select v from t").fetchone()[0]

    first, second = sealed_with("first", "a"), sealed_with("second", "b")
    there = tmp_path / "host" / bundle.STORE_NAME
    assert bundle.stale(there, first)
    assert bundle.restore(there, "the-key", first) and held(there) == "first"
    assert not bundle.stale(there, first), "the same bundle is not unpacked twice"
    shipped = tmp_path / "shipped.enc"
    shipped.write_bytes(first.read_bytes())
    assert bundle.restore(there, "the-key", shipped)
    shipped.write_bytes(second.read_bytes())
    os.utime(shipped, ns=(1, 1))
    assert bundle.stale(there, shipped)
    assert bundle.restore(there, "the-key", shipped) and held(there) == "second"


def test_a_store_built_on_this_machine_is_never_replaced_by_a_bundle(tmp_path):
    """No mark beside it means nobody unpacked it: it is the original."""
    store = tmp_path / bundle.STORE_NAME
    with sqlite3.connect(store) as db:
        db.execute("create table t (v text)")
    blob = tmp_path / "shipped.enc"
    blob.write_bytes(b"anything at all")
    assert not bundle.stale(store, blob)
    assert bundle.restore(store, "the-key", blob)
    with sqlite3.connect(store) as db:
        assert db.execute("select count(*) from t").fetchone()[0] == 0


def test_the_app_reloads_its_own_modules_when_the_commit_changes():
    """After a push the host ran new entry code against modules it had
    already loaded. The check sits ahead of every project import."""
    source = Path(APP).read_text(encoding="utf-8")
    call = source.index("\n_follow_the_deploy()\n")
    assert call < source.index("\nfrom asset_researcher.")
    assert "del sys.modules[name]" in source and "st.cache_resource.clear()" in source
