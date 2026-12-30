"""The screen's data, carried in the repository without being readable.

The deployed site has no way to build the store: that is two hours of
calls to four providers, on a host whose disk is wiped at every restart.
So the store travels with the code, as the research notes do, and for
the same reason travels sealed: the repository is public, and two years
of a provider's daily prices are not ours to publish. A reader of the
repository sees a blob; the deployment holds SAMPLES_KEY and opens it.

Sealed the way the notes are (asset_researcher/hosting/samples.py):
scrypt for the key, Fernet for the seal, the salt in front. The store is
gzipped first - SQLite compresses to a fifth - and the year-ago and
quarterly panels go in beside it, so a cold start does not spend minutes
and most of the host's memory rebuilding them.
"""

from __future__ import annotations

import io
import os
import tarfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from asset_researcher.hosting.samples import _SALT_BYTES, _key

# Not under a folder called `data`: the repository ignores every one.
BUNDLE_PATH = Path(__file__).resolve().parent / "sealed" / "screener.enc"
STORE_NAME = "screener.db"


def pack(store: Path, cache: Path | None, key: str) -> bytes:
    """Seal the store and its kept panels into one blob."""
    if not key:
        raise ValueError("refusing to pack the store under an empty key")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", compresslevel=9) as archive:
        archive.add(store, arcname=STORE_NAME)
        for kept in sorted(cache.glob("*.json")) if cache and cache.is_dir() else []:
            archive.add(kept, arcname=f"cache/{kept.name}")
    salt = os.urandom(_SALT_BYTES)
    return salt + Fernet(_key(key, salt)).encrypt(buffer.getvalue())


def unpack(blob: bytes, key: str, folder: Path) -> Path:
    """Open a blob into `folder` and return the store's path. Raises
    ValueError on a wrong key or a blob that is not one of these."""
    if len(blob) <= _SALT_BYTES:
        raise ValueError("the data bundle is truncated")
    salt, sealed = blob[:_SALT_BYTES], blob[_SALT_BYTES:]
    try:
        raw = Fernet(_key(key, salt)).decrypt(sealed)
    except InvalidToken as problem:
        raise ValueError("the key does not open the data bundle") from problem
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
        for member in archive.getmembers():
            # Only the names this module writes: a store and its kept
            # panels. Nothing in an archive chooses where it lands.
            name = member.name
            wanted = name == STORE_NAME or (
                name.startswith("cache/") and name.endswith(".json")
                and "/" not in name[len("cache/"):] and ".." not in name
            )
            if not wanted or not member.isfile():
                continue
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is not None:
                # Written beside its place and moved in, so a restart
                # halfway through never leaves half a store to be read.
                part = target.with_suffix(target.suffix + ".part")
                part.write_bytes(source.read())
                part.replace(target)
    return folder / STORE_NAME


def restore(store: Path, key: str, bundle: Path | None = None) -> bool:
    """Put the shipped store where the app looks for it, if there is one
    and it can be opened. True when the store is now there."""
    if store.exists():
        return True
    bundle = bundle or BUNDLE_PATH
    if not key or not bundle.exists():
        return False
    try:
        unpack(bundle.read_bytes(), key, store.parent)
    except (ValueError, OSError, tarfile.TarError):
        return False
    return store.exists()
