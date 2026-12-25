"""One update at a time: the app's button, launch.cmd --update and a terminal all write the same data folder.

The lock is a file that the running update touches every ten seconds. A process number would say nothing, because the
updates can run in different containers; a file nobody has touched for a while was left by one that was killed."""
from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .common import ROOT

PATH = ROOT / "data" / "settings" / "update.lock"
BEAT, STALE = 10, 60  # seconds


class Busy(RuntimeError):
    pass


def _touch(path: Path) -> None:
    os.utime(path, (time.time(),) * 2)  # by this clock: a folder of the host in Docker would write the host's, which can differ


def held(path: Path | None = None) -> bool:
    try:
        return abs(time.time() - (path or PATH).stat().st_mtime) < STALE
    except OSError:
        return False


@contextmanager
def hold(path: Path | None = None):
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not held(path):
        path.unlink(missing_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise Busy("an update is already running") from None
    mine = f"{os.getpid()} {time.time()}"
    with os.fdopen(fd, "w") as f:
        f.write(mine)
    _touch(path)
    ended = threading.Event()

    def beat():
        while not ended.wait(BEAT):
            try:
                _touch(path)
            except OSError:
                pass

    threading.Thread(target=beat, daemon=True).start()
    try:
        yield
    finally:
        ended.set()
        try:
            if path.read_text() == mine:
                path.unlink()
        except OSError:
            pass
