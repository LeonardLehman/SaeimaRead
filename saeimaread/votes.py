"""Download the per-deputy votes of the 12th-14th Saeima: one Titania page per vote, about 24 600 of them.

At one request a second this takes about seven hours, so it can be stopped at any time and goes on where it
left off: the votes of one agenda are kept together in data/raw/votes/<term>/<agenda>/votes.json.gz, written
once that agenda is complete. The newest term comes first. (The 15th Saeima's votes come with every update.)

Usage:  python -m saeimaread.votes [--terms 14 13 12] [--status]
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from .common import PROCESSED, RAW, ROOT, TITANIA, _session, throttle

TERMS = [14, 13, 12]
FILE = "votes.json.gz"
LINK = re.compile(r'addVotesLink\("[0-9A-F]{32}","([0-9A-F]{32})"')


def agendas(term: int) -> list[Path]:
    d = RAW / "votes" / str(term)
    return sorted(p.parent for p in d.glob("*/agenda.html")) if d.is_dir() else []


def vote_ids(adir: Path) -> list[str]:
    return list(dict.fromkeys(LINK.findall((adir / "agenda.html").read_text(encoding="utf-8", errors="replace"))))


_counts: dict[Path, tuple] = {}  # agenda pages of past terms do not change: count their votes once


def status(terms: list[int] = TERMS) -> dict:
    """{term: {"have", "total"}}: votes downloaded so far."""
    out = {}
    for t in terms:
        have = total = 0
        for a in agendas(t):
            m = (a / "agenda.html").stat().st_mtime
            if _counts.get(a, (None,))[0] != m:
                _counts[a] = (m, len(vote_ids(a)))
            n = _counts[a][1]
            total += n
            have += n if n and (a / FILE).exists() else 0
        out[t] = {"have": have, "total": total}
    return out


def read(adir: Path) -> dict[str, str]:
    """{vote id: page} of an agenda (bytes as latin-1 text); empty while it is not downloaded."""
    f = adir / FILE
    return json.loads(gzip.decompress(f.read_bytes())) if f.exists() else {}


def _tokens(name: str) -> frozenset:
    from .parse import fold

    return frozenset(fold(name).replace("-", " ").split())


def _names(term: int) -> dict[frozenset, str]:
    """Titania lists "Abu Meri Hosams" (surname first, any number of words): find the deputy by the same words."""
    from .parse import OTHER_NAMES

    path = ROOT / "data" / "index" / "deputies.json"
    deps = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    names = {_tokens(d["name"]): d["name"] for d in deps if d["term"] == term}
    return {_tokens(old): new for old, new in OTHER_NAMES.get(term, {}).items()} | names


_days: dict[int, list[dict]] = {}


def _by_day(term: int) -> list[dict]:
    """The downloaded votes of a term: for each agenda, {day: votes} (None: Titania gives no time)."""
    from .parse import day_of, parse_votes

    if term not in _days:
        out = []
        names = _names(term)
        for a in agendas(term):
            if not (a / FILE).exists():
                continue
            cache = PROCESSED / "votes" / str(term) / (a.name + ".json")  # parsed once: these pages do not change
            if cache.exists() and cache.stat().st_mtime > (a / FILE).stat().st_mtime:
                vs = json.loads(cache.read_text(encoding="utf-8"))
            else:
                vs = parse_votes(a)
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(vs, ensure_ascii=False), encoding="utf-8")
            for v in vs:
                for r in v["votes"]:
                    r["name"] = names.get(_tokens(r["name"]), r["name"])
            by: dict[str | None, list] = {}
            for v in vs:
                by.setdefault(day_of(v), []).append(v)
            out.append(by)
        _days.clear()  # one term at a time: a term is about 200 MB in memory
        _days[term] = out
    return _days[term]


def of_sitting(term: int, date: str, until: str) -> list[list[dict]]:
    """The votes of the sittings that began on a day, one list per agenda (a day can have several sittings).

    A sitting can run past midnight or over several days (the budget debates do): the later days up to `until`
    that go on with the same agenda are part of it."""
    return [[v for d in sorted(k for k in by if k and date <= k <= until) for v in by[d]] for by in _by_day(term) if date in by]


def unplaced(term: int, used: set[str]) -> list[dict]:
    """Votes that belong to no sitting with a transcript."""
    return [v for by in _by_day(term) for g in by.values() for v in g if v["id"] not in used]


def _get(term: int, unid: str) -> str | None:
    url = f"{TITANIA}/LIVS{term}/SaeimaLIVS2_DK.nsf/0/{unid}?OpenDocument"
    for wait in (5, 30, 120, 300, None):
        throttle()
        try:
            r = _session().get(url, timeout=120)
            if r.status_code == 404:
                return None  # linked but gone
            r.raise_for_status()
            return r.content.decode("latin-1")  # lossless: the vote lists mix UTF-8 with a bare 0xA4 separator
        except requests.RequestException as e:
            if wait is None:
                raise
            print(f"  ! {type(e).__name__}, trying again in {wait} s", flush=True)
            time.sleep(wait)


def fetch_agenda(term: int, adir: Path) -> int:
    ids = vote_ids(adir)
    if not ids or (adir / FILE).exists():
        return 0
    with ThreadPoolExecutor(max_workers=3) as pool:  # slow answers may overlap; requests still start a second apart
        pages = dict(zip(ids, pool.map(lambda u: _get(term, u), ids)))
    tmp = adir / (FILE + ".part")
    tmp.write_bytes(gzip.compress(json.dumps({u: p for u, p in pages.items() if p}, ensure_ascii=False).encode("utf-8")))
    os.replace(tmp, adir / FILE)
    return len(ids)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terms", nargs="+", type=int, default=TERMS)
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args(argv)
    st = status(args.terms)
    left = sum(s["total"] - s["have"] for s in st.values())
    print("; ".join(f"{t}th: {s['have']} of {s['total']}" for t, s in st.items()) + f"; {left} to go", flush=True)
    if args.status:
        return
    t0, done, said = time.time(), 0, time.time()
    for t in args.terms:
        for a in agendas(t):
            done += fetch_agenda(t, a)
            if time.time() - said > 60:
                said = time.time()
                rate = done / (said - t0)
                print(f"  {t}th Saeima: {done} of {left} votes, about {(left - done) / max(rate, 1e-6) / 3600:.1f} h left", flush=True)
        print(f"{t}th Saeima: all votes downloaded", flush=True)


if __name__ == "__main__":
    sys.exit(main())
