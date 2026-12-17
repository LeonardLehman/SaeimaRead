"""Shared helpers: polite cached HTTP, paths."""
from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
ANNOTATIONS = ROOT / "data" / "annotations"
for _d in (RAW, PROCESSED, ANNOTATIONS):
    _d.mkdir(parents=True, exist_ok=True)

SAEIMA = "https://www.saeima.lv"
TITANIA = "https://titania.saeima.lv"
USER_AGENT = "SaeimaRead-prototype/0.1 (research; parliamentary speech analysis)"
MIN_INTERVAL_S = 1.0  # at most one request per second to Saeima servers

_local = threading.local()
_lock = threading.Lock()
_last_request = 0.0


def _session() -> requests.Session:
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.headers["User-Agent"] = USER_AGENT
    return _local.s


def throttle() -> None:
    """Space out request starts, even across threads."""
    global _last_request
    with _lock:
        wait = MIN_INTERVAL_S - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()


def fetch(url: str, dest: Path | None = None, *, refresh: bool = False) -> bytes:
    """GET url with a disk cache and a rate limit. Returns the body bytes."""
    if dest is None:
        dest = RAW / "cache" / (hashlib.sha1(url.encode()).hexdigest()[:16])
    if dest.exists() and not refresh:
        return dest.read_bytes()
    throttle()
    resp = _session().get(url, timeout=120)
    resp.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(resp.content)
    tmp.replace(dest)  # never leave a half-written file in the cache
    return resp.content


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
