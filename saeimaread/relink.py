"""Keep stored AI answers on the speeches they are about when the speeches get new ids.

A speech id is the sitting plus the running number of the turn, so it changes when the Saeima replaces an unedited
transcript with the edited one, or when the parser learns to recognise more speakers. The database being replaced
still holds the speeches the answers were written about: each cited id is looked up there, and the same speech is
found in the new database by its speaker and text. db.build runs this at every rebuild.
"""
from __future__ import annotations

import os
import re
import sqlite3
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

ID = re.compile(r"(?<![\w-])\d+-\d{4}-\d\d-\d\d-[a-z]+(?:-\d+)?(?:-u)?-\d{4}(?:-away)?(?![\w-])")
LOST = "-lost"  # no speech has such an id, so the app leaves the citation out instead of showing somebody else's words
AWAY = "-away"  # the speech is only in the database that was put aside (db.back): left out too, until it is found again


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _find(con: sqlite3.Connection, row: tuple) -> str | None:
    """The id of the same speech in the new database."""
    sid, term, date, speaker, text = row
    same = con.execute("SELECT id, date, speaker, text FROM speeches WHERE sitting_id IN (SELECT id FROM sittings WHERE term=? AND abs(julianday(date)-julianday(?))<=14) AND words BETWEEN ? AND ?",
                       (term, date, len(text.split()) * .6 - 3, len(text.split()) * 1.6 + 3)).fetchall()
    mine = _words(text)
    exact = [r for r in same if _words(r[3]) == mine]
    if exact:  # short answers ("Paldies!") occur more than once: the same speaker, then the same day, then the nearest number
        nr = int(sid[-4:])
        return min(exact, key=lambda r: (r[2] != speaker, r[1] != date, abs(int(r[0][-4:]) - nr)))[0]
    if len(mine) < 8:
        return None
    # one speech that used to be cut in two: the piece is found inside the whole
    piece = f" {' '.join(mine)} "
    whole = [i for i, other in con.execute("SELECT id, text FROM speeches WHERE sitting_id IN (SELECT id FROM sittings WHERE term=? AND abs(julianday(date)-julianday(?))<=14) AND speaker=? AND words>=?",
                                           (term, date, speaker, len(text.split()))) if piece in f" {' '.join(_words(other))} "]
    if len(whole) == 1:
        return whole[0]
    bag, best = Counter(mine), []
    for r in same:  # the editors changed some words
        other = _words(r[3])
        if 2 * sum((bag & Counter(other)).values()) / (len(mine) + len(other)) > .7:
            best.append((SequenceMatcher(None, mine, other, autojunk=False).ratio(), r[0]))
    best.sort(reverse=True)
    return best[0][1] if best and best[0][0] > .6 and (len(best) == 1 or best[0][0] - best[1][0] > .1) else None


def moves(old: Path, new: Path, store: Path, aside: Path | None = None, gone: str = LOST) -> dict[str, str]:
    """old id → new id, for the ids that the stored answers cite and that no longer mean the same speech. Those marked
    AWAY are looked up in the database `aside`; those found nowhere get the mark `gone`."""
    cited = {i for f in store.glob("*/*/*.json") for i in ID.findall(f.read_text(encoding="utf-8"))}
    if not cited or not old.exists():
        return {}
    a, b, c = (sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True) if p and p.exists() else None for p in (old, new, aside))
    out = {}
    try:
        for sid in sorted(cited):
            real, source = sid.removesuffix(AWAY), c if sid.endswith(AWAY) else a
            row = source and source.execute("SELECT id, term, date, speaker, text FROM speeches WHERE id=?", (real,)).fetchone()
            if not row:
                continue
            now = b.execute("SELECT text FROM speeches WHERE id=?", (real,)).fetchone()
            to = real if now and now[0] == row[4] else _find(b, row) or real + gone
            if to != sid:
                out[sid] = to
    finally:
        for con in (a, b, c):
            if con:
                con.close()
    return out


def apply(change: dict[str, str], store: Path) -> int:
    """Rewrite the ids in the stored answers, all at once per file; returns the number of files changed."""
    n = 0
    for f in store.glob("*/*/*.json") if change else []:
        text = f.read_text(encoding="utf-8")
        new = ID.sub(lambda m: change.get(m.group(0), m.group(0)), text)
        if new != text:
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(new, encoding="utf-8")
            os.replace(tmp, f)
            n += 1
    return n
