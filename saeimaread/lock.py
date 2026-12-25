"""One update at a time: the app's button, launch.cmd --update and a terminal all write the same data folder.

The lock is a file that the running update touches every half minute. A process number would say nothing, because the
updates can run in different containers; a file nobody has touched for a while was left by one that was killed."""
from __future__ import annotations

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .common import ROOT

PATH = ROOT / "data" / "settings" / "update.lock"
BEAT, STALE = 30, 180  # seconds


class Busy(RuntimeError):
    pass


def held(path: Path | None = None) -> bool:
    try:
        return abs(time.time() - (path or PATH).stat().st_mtime) < STALE
    except OSError:
        return False


@contextmanager
def hold(path: Path | None = None):
    path = path or PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if not held(path):
        path.unlink(missing_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise Busy("an update is already running") from None
    mine = f"{os.getpid()} {time.time()}"
    with os.fdopen(fd, "w") as f:
        f.write(mine)
    ended = threading.Event()

    def beat():
        while not ended.wait(BEAT):
            try:
                os.utime(path)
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
