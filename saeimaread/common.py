"""Shared helpers: polite cached HTTP, paths."""
from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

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


PATIENT = False  # an update tries again after a failure; a reader waiting for a page is told at once
RETRY_AFTER = (5, 20)  # seconds
_failures: dict[str, int] = {}  # host → pages in a row that failed every try: a server that is down is not asked three times for each page


def _get(url: str) -> bytes:
    host = urlsplit(url).netloc
    down = _failures.get(host, 0) >= 3
    for wait in (*(RETRY_AFTER if PATIENT and not down else ()), None):
        throttle()
        try:
            resp = _session().get(url, timeout=(20, 30 if down else 120))
            resp.raise_for_status()
            _failures.pop(host, None)
            return resp.content
        except requests.RequestException as e:
            status = e.response.status_code if e.response is not None else None
            if status and status < 500 and status not in (408, 429):  # "not found" stays not found
                _failures.pop(host, None)  # and the server does answer
                raise
            if wait is None:
                _failures[host] = _failures.get(host, 0) + 1
                raise
            print(f"  … {url}: {type(e).__name__}, trying again in {wait} s", flush=True)
            time.sleep(wait)


def fetch(url: str, dest: Path | None = None, *, refresh: bool = False, saved_ok: bool = True) -> bytes:
    """GET url with a disk cache and a rate limit. Returns the body bytes. When a page that was saved before
    cannot be fetched anew, the saved copy is used, and the log says so (not with saved_ok=False)."""
    if dest is None:
        dest = RAW / "cache" / (hashlib.sha1(url.encode()).hexdigest()[:16])
    if dest.exists() and not refresh:
        return dest.read_bytes()
    try:
        content = _get(url)
    except requests.RequestException as e:
        if not dest.exists() or not saved_ok:
            raise
        print(f"  ! {url}: {type(e).__name__}; using the copy of {time.strftime('%Y-%m-%d', time.localtime(dest.stat().st_mtime))}", flush=True)
        return dest.read_bytes()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(content)
    tmp.replace(dest)  # never leave a half-written file in the cache
    return content


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
