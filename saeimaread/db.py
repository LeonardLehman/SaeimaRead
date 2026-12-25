"""Load everything into one SQLite file the web app serves: data/saeima.db

Usage:  python -m saeimaread.db
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sqlite3
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import live
from .common import PROCESSED, ROOT
from .label import TOPIC_LABELS
from .parse import add_until, day_of, fold, load_index, norm_faction

DB = ROOT / "data" / "saeima.db"

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE sittings(id TEXT PRIMARY KEY, term INT, date TEXT, kind TEXT, title TEXT, source TEXT, transcript TEXT,
  sitting_page TEXT, agenda_nr TEXT, alternatives TEXT, updated TEXT, labels TEXT, audio INT,
  turns INT, chair_turns INT, speeches INT, words INT, speakers INT, votes INT, text_votes INT, linked INT, error TEXT);
CREATE TABLE deputies(person TEXT, term INT, id TEXT, name TEXT, first TEXT, last TEXT, faction TEXT, faction_label TEXT,
  status TEXT, mandate TEXT, district TEXT, url TEXT, new INT, other_terms TEXT, elected_from TEXT, mandate_from TEXT,
  PRIMARY KEY(person, term));
CREATE TABLE speeches(id TEXT PRIMARY KEY, sitting_id TEXT, term INT, date TEXT, seq INT, kind TEXT, speaker TEXT,
  person TEXT, deputy_id TEXT, faction TEXT, role TEXT, agenda TEXT, doc_nr TEXT, words INT, applause INT,
  interjections INT, text TEXT, topic TEXT, topic_src TEXT, agenda_topic TEXT, position TEXT, position_src TEXT,
  heat REAL, heat_src TEXT, sentiment REAL, sentiment_src TEXT, tone TEXT, summary TEXT, quote TEXT, quote_src TEXT, quote_ok INT,
  vote_id TEXT, vote_motive TEXT, vote_cast TEXT, consistency TEXT, voice REAL, start TEXT);
CREATE INDEX sp_person ON speeches(person, term);
CREATE INDEX sp_sitting ON speeches(sitting_id);
CREATE VIRTUAL TABLE speeches_fts USING fts5(text, speaker, agenda, content='speeches', content_rowid='rowid',
  tokenize='unicode61 remove_diacritics 2');
CREATE TABLE votes(nr INTEGER PRIMARY KEY, id TEXT UNIQUE, sitting_id TEXT, term INT, time TEXT, motive TEXT, doc_nr TEXT,
  par INT, pret INT, atturas INT, nebalsoja INT);
CREATE INDEX v_doc ON votes(term, doc_nr);
CREATE TABLE voters(person TEXT PRIMARY KEY, name TEXT);
CREATE TABLE vote_casts(nr INT, person TEXT, faction TEXT, vote TEXT, PRIMARY KEY(nr, person)) WITHOUT ROWID;
-- made from vote_casts, attendance checks left out: how each party split, who voted against their own party's
-- majority, and how often each two deputies of a term voted the same way (both cast a vote)
CREATE TABLE party_votes(nr INT, faction TEXT, par INT, pret INT, atturas INT, other INT, majority TEXT, PRIMARY KEY(nr, faction)) WITHOUT ROWID;
CREATE TABLE rebels(person TEXT, term INT, nr INT, faction TEXT, vote TEXT, party_vote TEXT);
CREATE INDEX rb_person ON rebels(person, term);
CREATE TABLE agreement(term INT, a TEXT, b TEXT, n INT, same INT, PRIMARY KEY(term, a, b)) WITHOUT ROWID;
CREATE TABLE word_counts(sitting_id TEXT, term INT, stem TEXT, form TEXT, n INT);
CREATE INDEX wc_sit ON word_counts(sitting_id);
CREATE TABLE people(person TEXT PRIMARY KEY, name TEXT, birth_year INT, birth_src TEXT, birth_url TEXT,
  terms TEXT, periods TEXT, first_year INT, years_total REAL, years_loaded REAL, words_loaded INT, words_per_year REAL);
CREATE TABLE seats(row INT, nr INT, x REAL, y REAL, angle REAL, person TEXT, name TEXT, label TEXT);
CREATE TABLE bills(term INT, bill TEXT, title TEXT, kind TEXT, submitter TEXT, committee TEXT, events TEXT,
  first_date TEXT, last_date TEXT, speeches INT, words INT, PRIMARY KEY(term, bill));
CREATE TABLE voting_stats(person TEXT, term INT, faction TEXT, votes INT, present INT, cast INT, with_faction REAL, PRIMARY KEY(person, term));
"""

WORD = re.compile(r"[a-zāčēģīķļņšūž]{5,}")
STOP = set("""kolēģi kolēģ paldies deputāt saeima saeimas likumprojekt priekšlikum komisij lasījum balsojum lūdzu kungs
kundze tātad šobrīd patiesībā attiecīgi piemēram vienkārši jebkurā faktiski protams manuprāt godātie cienījamie godājamie
priekšsēdētāj sēdes vadītāj aicinu tieši tomēr kāpēc jautājum šajā šodien šogad gadījum vienlaikus pašlaik lēmuma projekt
likuma likumā likums grozījum gribu varētu vajadzētu jebkur visiem visus mūsu jūsu viņiem tāpēc kādēļ kurā kuras kuriem
tikai vairāk mazāk varbūt nekādu nekāds tādēļ tāpat kopumā kamēr atkal joprojām diemžēl redzam zināt saprotam teikt
saka teica runāt runājam svarīgi labdien labrīt lielā daļa""".split())


def stem(w: str) -> str:
    return w[:7]


STOP = {stem(w) for w in STOP}


# first sitting of each term; the next term's first sitting ends the previous one
TERM_START = {5: "1993-07-06", 6: "1995-11-07", 7: "1998-11-03", 8: "2002-11-05", 9: "2006-11-07", 10: "2010-11-02",
              11: "2011-10-17", 12: "2014-11-04", 13: "2018-11-06", 14: "2022-11-01", 15: "2026-11-03"}


def _d(s: str) -> datetime:
    return datetime.strptime(s, "%d.%m.%Y") if "." in s else datetime.fromisoformat(s)


# One person listed under two names in different terms. Evidence for Ločmele: her 15th-term profile lists the
# 12th and 13th Saeima; the 12th's deputy list has only "Ločmele-Luņova" and the 13th's only "Ločmele". (Janīna
# Kursīte and Janīna Kursīte-Pakule are two people: both sat in the 12th and 13th, with separate profiles.)
PERSON_ALIAS = {"regina locmele-lunova": "regina locmele"}


def person_key(name: str) -> str:
    k = fold(name)
    return PERSON_ALIAS.get(k, k)


def is_registration(votes: list[str]) -> bool:
    """An attendance check ("Deputātu klātbūtnes reģistrācija"), not a vote: nobody votes for or against."""
    return any("eģistrējies" in v for v in votes)


def build_people(con, deps: list[dict]) -> None:
    """Per person: birth year (with source), periods served in the Saeima, years served,
    and debate words per year served within the terms loaded here."""
    births_path = ROOT / "data" / "index" / "births.json"
    births = json.loads(births_path.read_text(encoding="utf-8")) if births_path.exists() else {}
    today = datetime.now()
    loaded_terms = sorted({r[0] for r in con.execute("SELECT DISTINCT term FROM sittings WHERE error IS NULL")})
    loaded_from = _d(TERM_START[min(loaded_terms)]) if loaded_terms else today
    words = {(r[0]): r[1] for r in con.execute("SELECT person, SUM(words) FROM speeches WHERE kind='member' AND role='debate' GROUP BY person")}
    people: dict[str, dict] = {}
    for d in deps:
        k = person_key(d["name"])
        p = people.setdefault(k, {"name": d["name"], "periods": {}, "terms": set(), "latest": 0})
        if d["term"] >= p["latest"]:
            p["name"], p["latest"] = d["name"], d["term"]
        p["terms"].add(d["term"])
        for per in d.get("periods", []):  # exact dates from the profile
            p["periods"][per["term"]] = (_d(per["from"]), _d(per["to"]))
            p["terms"].add(per["term"])
    for k, p in people.items():
        for t in p["terms"]:
            if t not in p["periods"] and t in TERM_START:  # own (latest) term: mandate date or term start, to the term's end
                dep = next((d for d in deps if person_key(d["name"]) == k and d["term"] == t), {})
                start = _d(dep["mandate_from"]) if dep.get("mandate_from") else _d(TERM_START[t])
                end = _d(TERM_START[t + 1]) if t + 1 in TERM_START else today
                p["periods"][t] = (start, min(end, today))
        spans = sorted(p["periods"].values())
        years_total = sum((b - a).days for a, b in spans) / 365.25
        years_loaded = sum(max(0, (b - max(a, loaded_from)).days) for a, b in spans) / 365.25
        b = births.get(k, {})
        w = words.get(k, 0) or 0
        con.execute("INSERT INTO people VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
            k, p["name"], b.get("year"), b.get("src"), b.get("url"), json.dumps(sorted(p["terms"])),
            json.dumps({str(t): [a.date().isoformat(), e.date().isoformat()] for t, (a, e) in sorted(p["periods"].items())}),
            spans[0][0].year if spans else None, round(years_total, 2), round(years_loaded, 2), w,
            round(w / years_loaded, 1) if years_loaded >= 0.05 else None))


BILL_KIND = {"Lp": "bill", "Lm": "draft decision", "P": "request", "J": "question", "I": "interpellation"}


def vote_days(con, items: list[dict]) -> list[dict]:
    """The items with the day of the sitting that voted on them. Titania dates an agenda by the day it began, but one
    result in ten comes a week later, when the sitting is finished: the recorded vote with the same bill and the same
    result says when. A vote after midnight belongs to the sitting of the day before."""
    from .outcomes import totals, vote_kind

    days = defaultdict(set)
    for term, bill, par, pret, atturas, day, motive in con.execute(
            """SELECT v.term, v.doc_nr, v.par, v.pret, v.atturas, COALESCE(s.date, substr(v.time, 1, 10)), v.motive
               FROM votes v LEFT JOIN sittings s ON s.id=v.sitting_id WHERE v.doc_nr IS NOT NULL AND v.time IS NOT NULL"""):
        if vote_kind(motive)[0] != "proposal":
            days[(term, bill, par, pret, atturas)].add(day)
    out = []
    for it in items:
        n = totals(it["result"])
        last = (datetime.fromisoformat(it["date"]) + timedelta(days=31)).date().isoformat()
        later = [d for d in days.get((it["term"], it["bill"], *n), ()) if it["date"] <= d <= last] if n and not it.get("motion") else []
        out.append({**it, "date": min(later)} if later else it)
    return out


def build_bills(con) -> None:
    """Link speeches to bill numbers (e.g. 22/Lp15) via each day's Titania agenda, and list the bills."""
    from .bills import item_title, link_sitting, norm

    con.execute("ALTER TABLE speeches ADD COLUMN bill TEXT")
    path = ROOT / "data" / "index" / "agendas.json"
    items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    by_nr, by_day = defaultdict(list), defaultdict(list)
    titles: dict[int, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for it in items:
        by_nr[it.get("agenda_nr")].append(it)
        by_day[(it["term"], it["date"])].append(it)
        titles[it["term"]][it["bill"]].add(norm(item_title(it)))
    settled: Counter = Counter()
    for sid, term, day, kind, nr in con.execute("SELECT id, term, date, kind, agenda_nr FROM sittings WHERE error IS NULL").fetchall():
        before = sorted((d for t, d in by_day if t == term and d < (day or "")), reverse=True)[:6]
        earlier = [[it for it in by_day[(term, d)] if not it.get("motion")] for d in before]
        # a continued sitting works through the agenda of the day it began, not that of its own date
        own = by_nr.get(nr) if nr else by_day[(term, before[0])] if kind == "continuation" and before else None
        turns = [dict(zip(("id", "kind", "agenda", "doc_nr", "text"), r)) for r in con.execute(
            "SELECT id, kind, agenda, doc_nr, text FROM speeches WHERE sitting_id=? ORDER BY seq", (sid,))]
        linked = link_sitting(turns, [own or [], by_day.get((term, day), []), *earlier], titles[term])
        con.executemany("UPDATE speeches SET bill=? WHERE id=?", [(b, t["id"]) for t, (b, _) in zip(turns, linked) if b])
        settled.update(how for t, (_, how) in zip(turns, linked) if t["kind"] == "member" and how)
    con.execute("CREATE INDEX sp_bill ON speeches(term, bill)")
    bills: dict[tuple, dict] = {}
    items = vote_days(con, items)
    # a day's agenda can come in any order: readings by number, and "Likums" (it became law) after them all
    for it in sorted(items, key=lambda x: (x["date"], "Likums" in (x["result"] or ""), int(x.get("stage") or 0))):
        if it.get("motion"):
            continue  # only used to recognise the bill in a transcript
        b = bills.setdefault((it["term"], it["bill"]), {"title": it["title"], "submitter": it["submitter"],
                                                         "committee": it["committee"], "events": []})
        b["title"] = it["title"] or b["title"]
        ev = {"date": it["date"], "result": it["result"], "stage": it.get("stage")}
        if ev not in b["events"]:
            b["events"].append(ev)
    for term, bill, title in con.execute("SELECT DISTINCT term, bill, agenda FROM speeches WHERE bill IS NOT NULL").fetchall():
        bills.setdefault((term, bill), {"title": title, "submitter": None, "committee": None, "events": []})
    stats = {(r[0], r[1]): r[2:] for r in con.execute(
        f"SELECT term, bill, MIN(date), MAX(date), COUNT(*), SUM(words) FROM speeches WHERE bill IS NOT NULL AND kind='member' GROUP BY term, bill")}
    for (term, bill), b in bills.items():
        first, last, n, w = stats.get((term, bill), (None, None, 0, 0))
        dates = [e["date"] for e in b["events"]] + [d for d in (first, last) if d]
        kind = re.match(r"\d+/([A-Za-z]+)\d+", bill)
        con.execute("INSERT INTO bills VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
            term, bill, b["title"], BILL_KIND.get(kind.group(1), kind.group(1)) if kind else None, b["submitter"],
            b["committee"], json.dumps(b["events"], ensure_ascii=False), min(dates) if dates else None,
            max(dates) if dates else None, n, w or 0))
    linked = con.execute("SELECT COUNT(*), SUM(bill IS NOT NULL) FROM speeches WHERE kind='member' AND role='debate'").fetchone()
    print(f"bills: {len(bills)}; {linked[1]}/{linked[0]} debate speeches linked to a bill number", flush=True)
    print("  settled by: " + ", ".join(f"{how} {n}" for how, n in settled.most_common()), flush=True)


CAST = ("Par", "Pret", "Atturas")
NO_PARTY = {"", "IND"}  # deputies outside the factions have no party line to follow


def bill_in(motive: str | None) -> str | None:
    """The bill a vote on a proposal or on urgency belongs to: Titania gives its number only inside the title."""
    nrs = set(re.findall(r"\((\d+/L[a-z]\d+)\)", motive or ""))
    return nrs.pop() if len(nrs) == 1 else None


AWAY = 5  # voting days in a row


def in_office(seen: dict[str, set[str]]) -> dict[str, set[str]]:
    """person → the voting days they held a seat, from the days the vote lists name them ({day: persons}).

    A list names only those present, and the Saeima publishes no dates for members who gave up the seat (to become
    a minister, say) and came back. Somebody missing for up to AWAY voting days was absent; for longer, somebody else
    had the seat. Counted this way 97 to 102 members hold the 100 seats on nearly every day of the 12th to 15th Saeima."""
    days = sorted(seen)
    at = defaultdict(list)
    for i, d in enumerate(days):
        for p in seen[d]:
            at[p].append(i)
    out = {}
    for p, idx in at.items():
        held = set(idx)
        for a, b in zip(idx, idx[1:]):
            if b - a - 1 <= AWAY:
                held.update(range(a, b))
        out[p] = {days[i] for i in held}
    return out


def voting(con) -> None:
    """Party majorities, votes against them, participation, and agreement between every two deputies, per term.
    voting_stats: votes = held while the person had a seat, present = those whose list names them, cast = for, against or abstained."""
    import numpy as np

    for (term,) in con.execute("SELECT DISTINCT term FROM votes ORDER BY term").fetchall():
        by_vote: dict[int, list] = defaultdict(list)
        for nr, person, f, vote in con.execute("""SELECT c.nr, c.person, c.faction, c.vote FROM vote_casts c
                                                  JOIN votes v ON v.nr=c.nr WHERE v.term=?""", (term,)):
            by_vote[nr].append((person, f, vote))
        day = dict(con.execute("SELECT nr, substr(time, 1, 10) FROM votes WHERE term=?", (term,)))
        seen: dict[str, set] = defaultdict(set)
        for nr, rs in by_vote.items():
            seen[day[nr]].update(r[0] for r in rs)
        # counted as votes, attendance checks made everyone look absent from one vote in seven
        by_vote = {nr: rs for nr, rs in by_vote.items() if not is_registration([r[2] for r in rs])}
        held = Counter(day[nr] for nr in by_vote)
        possible = {p: sum(held[d] for d in ds) for p, ds in in_office(seen).items()}
        people = {p: i for i, p in enumerate(sorted({r[0] for rs in by_vote.values() for r in rs}))}
        grid = np.zeros((len(people), len(by_vote)), dtype=np.int8)  # 0 = cast no vote, else 1, 2, 3
        stats = defaultdict(lambda: {"votes": 0, "cast": 0, "with": 0, "n": 0, "faction": Counter()})
        parties, rebels = [], []
        for k, (nr, rs) in enumerate(by_vote.items()):
            split: dict[str, Counter] = defaultdict(Counter)
            for _, f, vote in rs:
                split[f][vote if vote in CAST else "other"] += 1
            line = {}
            for f, c in split.items():
                top = sorted((c[x] for x in CAST), reverse=True)
                if f not in NO_PARTY and top[0] > top[1]:  # a tie is no majority
                    line[f] = max(CAST, key=lambda x: c[x])
                parties.append((nr, f, c["Par"], c["Pret"], c["Atturas"], c["other"], line.get(f)))
            for person, f, vote in rs:
                st = stats[person]
                st["votes"] += 1
                st["faction"][f] += 1
                if vote in CAST:
                    grid[people[person], k] = CAST.index(vote) + 1
                    st["cast"] += 1
                    if f in line:
                        st["n"] += 1
                        st["with"] += vote == line[f]
                        if vote != line[f]:
                            rebels.append((person, term, nr, f, vote, line[f]))
        con.executemany("INSERT INTO party_votes VALUES(?,?,?,?,?,?,?)", parties)
        con.executemany("INSERT INTO rebels VALUES(?,?,?,?,?,?)", rebels)
        con.executemany("INSERT INTO voting_stats VALUES(?,?,?,?,?,?,?)", [
            (p, term, st["faction"].most_common(1)[0][0], possible[p], st["votes"], st["cast"], round(st["with"] / st["n"], 4) if st["n"] else None)
            for p, st in stats.items()])
        both = (grid > 0).astype(np.float32)
        n = (both @ both.T).astype(int)
        same = sum((g @ g.T) for g in ((grid == x).astype(np.float32) for x in (1, 2, 3))).astype(int)
        names = list(people)
        con.executemany("INSERT INTO agreement VALUES(?,?,?,?,?)", [
            (term, names[i], names[j], int(n[i, j]), int(same[i, j]))
            for i in range(len(names)) for j in range(len(names)) if i != j and n[i, j]])


def store_vote(con, sid: str | None, term: int, v: dict) -> bool:
    """Add a vote and who voted how, once; True if it is new and no attendance check."""
    new = con.execute("INSERT OR IGNORE INTO votes VALUES(NULL,?,?,?,?,?,?,?,?,?,?)", (
        v["id"], sid, term, v["time"], v["motive"] or "", v.get("doc_nr") or bill_in(v["motive"]),
        v["totals"]["Par"], v["totals"]["Pret"], v["totals"]["Atturas"], v["totals"]["Nebalsoja"]))
    if not new.rowcount:
        return False
    cast = [html.unescape(r["vote"]) for r in v["votes"]]  # Titania encodes some values twice
    who = [person_key(r["name"]) for r in v["votes"]]
    parties = [norm_faction(r["faction"]) or "" for r in v["votes"]]
    if term >= 13:  # the first vote lists of the 13th Saeima still use the National Alliance's old code
        parties = ["NA" if p == "VL–TB/LNNK" else p for p in parties]
    con.executemany("INSERT OR IGNORE INTO voters VALUES(?,?)", [(k, r["name"]) for k, r in zip(who, v["votes"])])
    con.executemany("INSERT OR IGNORE INTO vote_casts VALUES(?,?,?,?)",
                    [(new.lastrowid, k, p, c) for k, p, c in zip(who, parties, cast)])
    return not is_registration(cast)


PREVIOUS = DB.with_name("saeima.previous.db")  # the database before the last update, for one step back


def shrunk(old: Path, new: Path) -> list[str]:
    """Terms that lost a tenth of their sittings or speeches: no update does that, so something went wrong on the way."""
    if not old.exists():
        return []

    def counts(p):
        con = None
        try:
            con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
            return {t: (a, b) for t, a, b in con.execute("SELECT term, COUNT(DISTINCT sitting_id), COUNT(*) FROM speeches WHERE kind='member' GROUP BY term")}
        except sqlite3.Error:  # not a database this version can read: nothing to compare with
            return {}
        finally:
            if con:
                con.close()

    now = counts(new)
    return [f"{t}th Saeima: {now.get(t, (0, 0))[0]} sittings and {now.get(t, (0, 0))[1]} speeches, {a} and {b} before"
            for t, (a, b) in counts(old).items() if now.get(t, (0, 0))[0] < .9 * a or now.get(t, (0, 0))[1] < .9 * b]


def swap_in(ready: Path) -> None:
    """Make ready the live database and keep the one it replaces."""
    if not DB.exists():
        os.replace(ready, DB)
        return
    second = DB.with_name(DB.name + ".old")
    second.unlink(missing_ok=True)
    try:
        os.link(DB, second)  # a second name for the same file, so there is a live database at every moment
    except OSError:  # not on this disk
        os.replace(DB, second)
    try:
        os.replace(ready, DB)
    except OSError:
        if DB.exists():
            second.unlink(missing_ok=True)
        else:
            os.replace(second, DB)
        raise
    os.replace(second, PREVIOUS)


def back() -> None:
    """One step back: the previous database becomes the live one, and the other way round. Run it again to undo it."""
    from . import llm, relink

    if not PREVIOUS.exists():
        raise SystemExit("There is no earlier database to go back to: one is kept from the next update on.")
    # what is only in the database that is put aside is marked, and found again on the way forward or by the next update
    change = relink.moves(DB, PREVIOUS, llm.STORE, aside=PREVIOUS, gone=relink.AWAY)
    ready = DB.with_name(DB.name + ".new")
    os.replace(PREVIOUS, ready)
    try:
        swap_in(ready)
    except OSError:
        os.replace(ready, PREVIOUS)
        raise
    relink.apply(change, llm.STORE)
    print("The database from before the last update is back. The next update builds a new one.")


def build(force: bool = False) -> None:
    # built on this machine's own disk (in Docker, data/ is a folder of the host and many times slower), then copied
    # next to the live file and swapped in, so a running app never reads a half-built database
    with tempfile.TemporaryDirectory(prefix="saeimaread-") as work:
        _build(Path(work) / DB.name, force)


def _build(tmp: Path, force: bool = False) -> None:
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    idx = json.loads((ROOT / "data" / "index" / "sittings.json").read_text(encoding="utf-8"))
    add_until(idx["sittings"])
    deps = json.loads((ROOT / "data" / "index" / "deputies.json").read_text(encoding="utf-8"))
    for d in deps:
        con.execute("INSERT OR REPLACE INTO deputies VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            person_key(d["name"]), d["term"], d["id"], d["name"], d["first"], d["last"], d["faction_now"], d["faction_label"],
            d.get("status"), None, d.get("district"), d.get("url"), int(bool(d.get("new"))) if d["term"] == 15 else None,
            json.dumps(d.get("other_terms", [])), d.get("elected_from"), d.get("mandate_from")))

    # names of people and parties say who is talking, not what about: keep them out of the trend words
    for d in deps:
        for w in (d["first"] + " " + d["last"] + " " + (d.get("faction_label") or "")).lower().replace("-", " ").split():
            if len(w) >= 5:
                STOP.add(stem(w))
    doc_freq: Counter = Counter()
    per_sitting_words: dict[str, Counter] = {}
    other_votes: list[tuple[int, dict]] = []
    forms: dict[str, Counter] = defaultdict(Counter)
    for s in idx["sittings"]:
        d = PROCESSED / s["id"]
        if not (d / "speeches.json").exists():
            con.execute("INSERT INTO sittings(id,term,date,kind,title,source,transcript,error) VALUES(?,?,?,?,?,?,?,?)",
                        (s["id"], s["term"], s.get("date"), s.get("kind"), s.get("title"), s.get("source"), s.get("transcript"), "not parsed"))
            continue
        sp = json.loads((d / "speeches.json").read_text(encoding="utf-8"))
        labels = {l["id"]: l for l in json.loads((d / "labels.json").read_text(encoding="utf-8"))} if (d / "labels.json").exists() else {}
        votes = json.loads((d / "votes.json").read_text(encoding="utf-8"))
        tvotes = json.loads((d / "transcript_votes.json").read_text(encoding="utf-8"))
        audio = json.loads((d / "audio_features.json").read_text(encoding="utf-8")) if (d / "audio_features.json").exists() else {}
        words = Counter()
        for i, x in enumerate(sp):
            lab = labels.get(x["id"], {})
            person = person_key(x["speaker"]) if x["kind"] == "member" else None
            con.execute("INSERT INTO speeches VALUES(" + ",".join("?" * 37) + ")", (
                x["id"], s["id"], s["term"], s["date"], i, x["kind"], x["speaker"], person, x.get("deputy_id"),
                x.get("faction_on_day"), lab.get("role", "chair" if x["kind"] == "chair" else None), x["agenda_title"],
                x.get("doc_nr"), x["words"], x["applause"], x["interjections"], x["text"],
                lab.get("topic"), lab.get("topic_src"), lab.get("agenda_topic"), lab.get("position"), lab.get("position_src"),
                lab.get("heat"), lab.get("heat_src"), lab.get("sentiment"), lab.get("sentiment_src"), lab.get("tone"),
                lab.get("summary"), lab.get("quote"), lab.get("quote_src"), None if lab.get("quote_ok") is None else int(lab["quote_ok"]),
                lab.get("vote_id"), lab.get("vote_motive"), lab.get("vote_cast"), lab.get("consistency"),
                (audio.get(x["id"]) or {}).get("intensity"), x.get("est_start")))
            if x["kind"] == "member" and lab.get("role") == "debate":
                for w in WORD.findall(x["text"].lower()):
                    st = stem(w)
                    if st not in STOP:
                        words[st] += 1
                        forms[st][w] += 1
        per_sitting_words[s["id"]] = words
        doc_freq.update(words.keys())
        # a sitting and its continuation share one agenda (and its votes): keep each vote once, with the day it was cast
        stored = 0
        for v in votes:
            if v["time"] and s["date"] <= day_of(v) <= s["until"]:
                stored += store_vote(con, s["id"], s["term"], v)
            else:
                other_votes.append((s["term"], v))
        members = [x for x in sp if x["kind"] == "member"]
        con.execute("INSERT INTO sittings VALUES(" + ",".join("?" * 22) + ")", (
            s["id"], s["term"], s["date"], s["kind"], s.get("title"), s["source"], s["transcript"], s.get("sitting_page"),
            s.get("agenda_nr"), json.dumps(s.get("alternatives", [])), s.get("updated"),
            "hand" if s.get("annotations") else "rules", int(bool(s.get("audio"))),
            len(sp), sum(x["kind"] == "chair" for x in sp), len(members), sum(x["words"] for x in members),
            len({x["speaker"] for x in members}), stored, len(tvotes),
            sum(1 for l in labels.values() if l.get("vote_id")), None))
    # votes of a day without a transcript belong to no sitting here, but they count in how everyone voted
    for f in sorted((PROCESSED / "votes").glob("unplaced-*.json")):
        other_votes += [(int(f.stem.split("-")[1]), v) for v in json.loads(f.read_text(encoding="utf-8"))]
    for term, v in other_votes:
        if v["time"]:
            store_vote(con, None, term, v)
    # words said in almost every sitting carry no signal for trends
    n_sit = max(len(per_sitting_words), 1)
    common = {w for w, df in doc_freq.items() if df / n_sit > 0.6}
    for sid, words in per_sitting_words.items():
        term = int(sid.split("-")[0])
        con.executemany("INSERT INTO word_counts VALUES(?,?,?,?,?)",
                        [(sid, term, w, forms[w].most_common(1)[0][0], n) for w, n in words.items() if w not in common and n >= 2])
    for s in idx.get("failed", []):
        con.execute("INSERT OR IGNORE INTO sittings(id,term,date,kind,title,source,transcript,error) VALUES(?,?,?,?,?,?,?,?)",
                    ("failed-" + s["transcript"].rstrip("/").split("/")[-1], s["term"], s.get("date"), s.get("kind"),
                     s.get("sitting_title"), s.get("source"), s["transcript"], s.get("error")))

    build_bills(con)
    # the result was matched by order within an agenda item; a vote on another bill says nothing about this speech
    off = con.execute("""UPDATE speeches SET vote_id=NULL, vote_motive=NULL, vote_cast=NULL, consistency=NULL
                         WHERE bill IS NOT NULL AND vote_id IS NOT NULL AND EXISTS (
                           SELECT 1 FROM votes v WHERE v.id=speeches.vote_id AND v.doc_nr LIKE '%/L%' AND v.doc_nr<>speeches.bill)""").rowcount
    print(f"  {off} links from a speech to a vote on another bill removed", flush=True)
    build_people(con, deps)
    seats_path = ROOT / "data" / "index" / "seats.json"
    if seats_path.exists():
        for st in json.loads(seats_path.read_text(encoding="utf-8"))["seats"]:
            con.execute("INSERT INTO seats VALUES(?,?,?,?,?,?,?,?)", (st["row"], st["nr"], st["x"], st["y"], st["angle"],
                        person_key(st["name"]) if st["name"] else None, st["name"], st["label"]))

    voting(con)

    # short replies ("A. Vīksna. …") carry no faction: use the deputy's faction in the speech nearest in time
    con.execute("""UPDATE speeches SET faction=(SELECT faction FROM (
                     SELECT s2.faction, MIN(ABS(julianday(s2.date) - julianday(speeches.date))) FROM speeches s2
                     WHERE s2.person=speeches.person AND s2.term=speeches.term AND s2.faction IS NOT NULL))
                   WHERE faction IS NULL AND kind='member'""")
    con.execute("INSERT INTO speeches_fts(speeches_fts) VALUES('rebuild')")
    from . import votes as older

    meta = {
        "vote_coverage": {str(t): c for t, c in older.status().items() if c["total"]},  # downloaded votes of earlier terms
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "topics": TOPIC_LABELS,
        "label_eval": json.loads((PROCESSED / "label_eval.json").read_text(encoding="utf-8")) if (PROCESSED / "label_eval.json").exists() else {},
    }
    for k, v in meta.items():
        con.execute("INSERT INTO meta VALUES(?,?)", (k, json.dumps(v, ensure_ascii=False)))
    con.commit()
    live.tune(con)
    n = con.execute("SELECT COUNT(*), SUM(words) FROM speeches WHERE kind='member'").fetchone()
    con.execute("VACUUM")
    con.close()
    from . import llm, relink

    if (less := shrunk(DB, tmp)) and not force:
        raise RuntimeError("the new database holds much less than the one in use, which therefore stays: " + "; ".join(less)
                           + ". If this is right, run: python -m saeimaread.update --force")
    change = relink.moves(DB, tmp, llm.STORE, aside=PREVIOUS)
    ready = DB.with_name(DB.name + ".new")
    shutil.copyfile(tmp, ready)
    swap_in(ready)
    if change:
        files = relink.apply(change, llm.STORE)
        lost = sum(v.endswith(relink.LOST) for v in change.values())
        print(f"AI answers: {len(change) - lost} cited speeches have a new number, updated in {files} answers" + (f"; {lost} not found again" if lost else ""), flush=True)
    print(f"wrote data/{DB.name} ({DB.stat().st_size // 1_000_000} MB): {n[0]} deputy speeches, {n[1]:,} words")


if __name__ == "__main__":
    import sys

    from . import lock

    try:
        with lock.hold():
            back() if "--back" in sys.argv else build("--force" in sys.argv)
    except lock.Busy:
        sys.exit("An update is running. Wait until it ends, then try again.")
