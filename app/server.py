"""SaeimaRead web app: JSON API over data/saeima.db plus the static frontend.

Run:  uvicorn app.server:app --port 8731
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import threading
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from saeimaread import live, lock
from saeimaread.outcomes import bill_state, open_state, passed, vote_kind

from . import cache

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "data"


def find_db() -> Path:
    """$SAEIMA_DB, else ./data/saeima.db (pipeline output / mounted volume)."""
    candidates = ([Path(os.environ["SAEIMA_DB"])] if os.environ.get("SAEIMA_DB") else []) + [
        ROOT.parent / "data" / "saeima.db"]
    return next((c for c in candidates if c.exists()), candidates[0])


DB = find_db()
if DB.exists():
    live.tune_file(DB)  # a database built by an older version

app = FastAPI(title="SaeimaRead", docs_url="/api/docs")


def data_version():
    """Changes whenever a page could look different: new database, promises or AI answers, or a new day (ages)."""
    from saeimaread import llm

    promised = DATA / "index" / "promises.json"
    return (DB.stat().st_mtime_ns if DB.exists() else 0, promised.stat().st_mtime_ns if promised.exists() else 0,
            llm.version(), date.today())


cache.install(app, data_version)  # before the check of the host name below, which so runs first, also for kept answers
# answer only to this computer's own names: otherwise a web page could point its domain at 127.0.0.1 (DNS
# rebinding) and then read the app, start Claude runs or crawls as if it were the app itself
HOSTS = ["localhost", "127.0.0.1", *filter(None, os.environ.get("SAEIMA_HOSTS", "").split(","))]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)


@app.middleware("http")
async def no_stale_assets(request, call_next):
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"  # revalidate, so a new release shows at once
    return resp


def q(sql: str, *args) -> list[dict]:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA mmap_size=1000000000")  # read straight from the system's file cache
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def meta(key: str):
    r = q("SELECT value FROM meta WHERE key=?", key)
    return json.loads(r[0]["value"]) if r else None


DEBATE = "kind='member' AND role='debate'"
Term = Annotated[int, Query(ge=0, le=99)]  # 0 = none in particular; a number SQLite cannot hold is refused


def this_year() -> int:
    return __import__("datetime").date.today().year  # not fixed at start: the app may run over New Year


def topic_words(term: int, extra: str = "", args: tuple = ()) -> dict[str, int]:
    return {r["topic"]: r["w"] for r in q(
        f"SELECT topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? {extra} GROUP BY topic", term, *args)}


# ------------------------------------------------------------------ meta / sessions
@app.get("/api/meta")
def api_meta():
    from saeimaread import parties, research

    terms = q("SELECT term, COUNT(*) sittings, MIN(date) first, MAX(date) last FROM sittings WHERE error IS NULL GROUP BY term ORDER BY term DESC")
    factions = q(f"SELECT term, faction, COUNT(DISTINCT person) speakers, SUM(words) words FROM speeches WHERE {DEBATE} AND faction IS NOT NULL GROUP BY term, faction ORDER BY words DESC")
    pages = parties.with_page(q)
    for f in factions:
        f["page"] = f["faction"] in pages.get(f["term"], (f["faction"],))
    return {"built": meta("built"), "topics": meta("topics"), "terms": terms, "factions": factions,
            "label_eval": meta("label_eval"), "vote_coverage": meta("vote_coverage") or {},
            "researched": [e["at"] for e in research.feed(q)]}  # for the number of new ones on the tab


@app.get("/api/sessions")
def api_sessions():
    return q("SELECT * FROM sittings ORDER BY date DESC, id")


# ------------------------------------------------------------------ overview
@app.get("/api/overview")
def api_overview(term: Term = 15):
    k = q(f"""SELECT COUNT(DISTINCT sitting_id) sittings, COUNT(*) speeches, SUM(words) words, COUNT(DISTINCT person) speakers
              FROM speeches WHERE {DEBATE} AND term=?""", term)[0]
    k["votes"] = q("SELECT COUNT(*) n FROM votes WHERE term=? AND par+pret+atturas>0", term)[0]["n"]  # not attendance checks
    k["deputies"] = q("SELECT COUNT(*) n FROM deputies WHERE term=?", term)[0]["n"]
    new = q(f"""SELECT d.new, COUNT(DISTINCT s.person) speakers, SUM(s.words) words, COUNT(*) speeches
               FROM speeches s JOIN deputies d ON d.person=s.person AND d.term=s.term
               WHERE s.kind='member' AND s.role='debate' AND s.term=? GROUP BY d.new""", term) if term == 15 else []
    new_total = q("SELECT new, COUNT(*) n FROM deputies WHERE term=15 AND status='current' GROUP BY new") if term == 15 else []
    this = topic_words(term)
    terms = [r["term"] for r in q("SELECT DISTINCT term FROM sittings WHERE error IS NULL")]
    other_term = term - 1 if term - 1 in terms else (term + 1 if term + 1 in terms else term)
    other = topic_words(other_term)
    by_sitting = q(f"""SELECT sitting_id, date, topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=?
                      GROUP BY sitting_id, topic ORDER BY date, sitting_id, topic""", term)
    faction_topic = q(f"""SELECT faction, topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? AND faction IS NOT NULL
                         GROUP BY faction, topic ORDER BY faction, topic""", term)
    top = q(f"""SELECT s.person, s.speaker, SUM(s.words) words, COUNT(*) speeches, d.new,
               (SELECT s2.faction FROM speeches s2 WHERE s2.person=s.person AND s2.term=s.term AND s2.faction IS NOT NULL
                GROUP BY s2.faction ORDER BY COUNT(*) DESC LIMIT 1) faction
               FROM speeches s LEFT JOIN deputies d ON d.person=s.person AND d.term=s.term
               WHERE s.kind='member' AND s.role='debate' AND s.term=? GROUP BY s.person ORDER BY words DESC LIMIT 12""", term)
    return {"kpi": k, "new": new, "new_total": new_total, "topics": this, "topics_other": other, "other_term": other_term,
            "by_sitting": by_sitting, "faction_topic": faction_topic, "top_speakers": top}


# ------------------------------------------------------------------ trending
def rising_words(term: int, sittings: list[str]) -> list[dict]:
    """Words used far more in these sittings than in the rest of the term, the clearest first."""
    ph = ",".join("?" * len(sittings))
    # rising words: log-odds with an informative prior (Monroe et al. 2008), recent vs everything else
    wr = {r["stem"]: r for r in q(f"SELECT stem, MAX(form) form, SUM(n) n FROM word_counts WHERE sitting_id IN ({ph}) GROUP BY stem", *sittings)}
    wb = {}
    for r in q("SELECT stem, n FROM word_totals WHERE term=?", term):  # the term's words less those of the latest sittings
        left = r["n"] - (wr[r["stem"]]["n"] if r["stem"] in wr else 0)
        if left:
            wb[r["stem"]] = left
    if not wb:  # first sittings of a term: compare with the previous term
        wb = {r["stem"]: r["n"] for r in q("SELECT stem, n FROM word_totals WHERE term=?", term - 1)}
    nr, nb = sum(r["n"] for r in wr.values()) or 1, sum(wb.values()) or 1
    a0 = 0.01
    scored = []
    for st, r in wr.items():
        yr, yb = r["n"], wb.get(st, 0)
        prior = a0 * (yr + yb)
        d = math.log((yr + prior) / (nr + a0 * (nr + nb) - yr - prior)) - math.log((yb + prior) / (nb + a0 * (nr + nb) - yb - prior))
        var = 1 / (yr + prior) + 1 / (yb + prior)
        if yr >= 4:
            scored.append({"stem": st, "form": r["form"], "recent": yr, "before": yb, "z": round(d / math.sqrt(var), 2)})
    scored.sort(key=lambda x: -x["z"])
    return scored


@app.get("/api/trending")
def api_trending(term: Term = 15, latest: int = Query(3, ge=1, le=20)):
    sits = q(f"SELECT DISTINCT sitting_id, date FROM speeches WHERE {DEBATE} AND term=?", term)
    # of two sittings on one day, the one that voted last is the later one
    voted = {(r["sitting_id"], r["day"]): r["t"] for r in q("SELECT sitting_id, substr(time,1,10) day, MAX(time) t FROM votes WHERE term=? GROUP BY 1, 2", term)}
    sits.sort(key=lambda s: s["sitting_id"])
    sits.sort(key=lambda s: (s["date"], voted.get((s["sitting_id"], s["date"]), "")), reverse=True)
    recent = [s["sitting_id"] for s in sits[:latest]]
    if not recent:
        return {"recent": [], "topics": [], "words": []}
    ph = ",".join("?" * len(recent))
    rec = topic_words(term, f"AND sitting_id IN ({ph})", tuple(recent))
    base = topic_words(term, f"AND sitting_id NOT IN ({ph})", tuple(recent))
    if not base:  # too early in the term: compare with the previous term
        base = topic_words(term - 1)
    tr, tb = sum(rec.values()) or 1, sum(base.values()) or 1
    topics = sorted(({"topic": t, "recent": rec.get(t, 0) / tr, "before": base.get(t, 0) / tb,
                      "delta": rec.get(t, 0) / tr - base.get(t, 0) / tb} for t in set(rec) | set(base)),
                    key=lambda x: -x["delta"])
    scored = rising_words(term, recent)
    series = q(f"""SELECT sitting_id, date, topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=?
                  GROUP BY sitting_id, topic ORDER BY date, sitting_id, topic""", term)
    return {"recent": sits[:latest], "baseline": "earlier sittings of this term" if topic_words(term, f"AND sitting_id NOT IN ({ph})", tuple(recent)) else "previous term",
            "topics": topics, "words": scored[:30], "series": series}


@app.get("/api/sitting_day")
def api_sitting_day(term: Term = 15, date: str = Query("", pattern=r"^(\d{4}-\d\d-\d\d)?$")):
    """What one day's sittings debated: by day, because last week's sitting is often finished on the day of the next one.
    Without a date, or on a date with no debate: the last such day up to then."""
    days = [r["date"] for r in q(f"SELECT DISTINCT date FROM speeches WHERE {DEBATE} AND term=? ORDER BY date DESC", term)]
    if not days:
        return {"days": [], "day": None}
    day = next((d for d in days if not date or d <= date), days[-1])
    here, rest = topic_words(term, "AND date=?", (day,)), topic_words(term, "AND date<>?", (day,))
    baseline = "the other sittings of this term"
    if not rest:  # the first day of a term
        rest, baseline = topic_words(term - 1), "previous term"
    th, tr = sum(here.values()) or 1, sum(rest.values()) or 1
    # one row per bill; an item without a bill goes by its text. Its topic is the one most of its words are about
    items = {}
    for r in q(f"""SELECT COALESCE(bill, agenda, '') k, bill, agenda, topic, COUNT(*) n, SUM(words) w FROM speeches
                   WHERE {DEBATE} AND term=? AND date=? GROUP BY k, topic ORDER BY w DESC""", term, day):
        i = items.setdefault(r["k"], {"bill": r["bill"], "agenda": r["agenda"], "topic": r["topic"], "n": 0, "w": 0})
        i["n"] += r["n"]
        i["w"] += r["w"]
    known = {r["bill"] for r in q("SELECT bill FROM bills WHERE term=?", term)}
    for i in items.values():
        i["page"] = i["bill"] in known
    sittings = q("SELECT id, title, transcript FROM sittings WHERE term=? AND date=? AND error IS NULL ORDER BY id", term, day)
    # what was decided: every bill or decision with a result that day, by the state the day left it in
    decided = []
    for b in q("SELECT bill, title, kind, speeches, events FROM bills WHERE term=? AND events LIKE ? ORDER BY speeches DESC, bill", term, f'%"{day}"%'):
        ev = json.loads(b.pop("events"))
        then = bill_state(b["kind"], [e for e in ev if e["date"] <= day])
        if then["date"] == day:
            decided.append({**b, "now": then, "result": next((e["result"] for e in reversed(ev) if e["date"] == day and e["result"]), None)})
    total = q(f"SELECT COUNT(*) speeches, SUM(words) words_total, COUNT(DISTINCT person) speakers FROM speeches WHERE {DEBATE} AND term=? AND date=?", term, day)[0]
    return {"days": days, "day": day, "baseline": baseline, **total, "sittings": sittings,
            "topics": [{"topic": t, "share": w / th, "usual": rest.get(t, 0) / tr} for t, w in sorted(here.items(), key=lambda x: (-x[1], x[0] or ""))],
            "items": _ai_answers(sorted(items.values(), key=lambda i: -i["w"]), term),
            "decided": _ai_answers(decided, term),
            "words": [w for w in rising_words(term, [s["id"] for s in sittings]) if w["z"] > 0][:20]}


# ------------------------------------------------------------------ topics
@app.get("/api/topic/{topic}")
def api_topic(topic: str, term: Term = 15):
    by_faction = q(f"SELECT faction, SUM(words) w, COUNT(*) n FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY faction ORDER BY w DESC", term, topic)
    positions = q(f"SELECT faction, position, COUNT(*) n FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY faction, position", term, topic)
    period = "date" if term == 15 else "substr(date,1,7)"
    said = {r["period"]: r["w"] for r in q(f"SELECT {period} period, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY period", term, topic)}
    # every period with a debate, also those in which the topic never came up
    over_time = [{"period": r["period"], "w": said.get(r["period"], 0), "share": said.get(r["period"], 0) / (r["w"] or 1)}
                 for r in q(f"SELECT {period} period, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? GROUP BY period ORDER BY period", term)]
    speakers = q(f"""SELECT s.person, MAX(s.speaker) speaker, SUM(s.words) w, COUNT(*) n, d.new FROM speeches s
                    LEFT JOIN deputies d ON d.person=s.person AND d.term=s.term
                    WHERE s.kind='member' AND s.role='debate' AND s.term=? AND s.topic=? GROUP BY s.person ORDER BY w DESC, s.person LIMIT 15""", term, topic)
    party = {}  # of a deputy who changed party: the one they said most of it for
    for r in q(f"SELECT person, faction FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY person, faction ORDER BY SUM(words) DESC, faction", term, topic):
        party.setdefault(r["person"], r["faction"])
    for r in speakers:
        r["faction"] = party[r["person"]]
    # one row per bill: many bills share a title ("Grozījumi Izglītības likumā"); items without a bill go by their text
    items = q(f"""SELECT agenda, bill, MIN(date || sitting_id || printf('%06d', seq)) date, COUNT(*) n, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? AND topic=?
                 GROUP BY COALESCE(bill, agenda) ORDER BY w DESC LIMIT 12""", term, topic)
    for r in items:
        r["date"] = r["date"][:10]  # the rest made it the first speech, whose agenda text the row shows
    return {"by_faction": by_faction, "positions": positions, "over_time": over_time, "speakers": speakers, "items": _ai_answers(items, term)}


# ------------------------------------------------------------------ members
@app.get("/api/deputies")
def api_deputies(term: Term = 15):
    from saeimaread import facts

    checked = facts.by_person(term, q)
    deps = q("SELECT * FROM deputies WHERE term=? ORDER BY last, first", term)
    sp = {r["person"]: r for r in q(f"""SELECT person, COUNT(*) speeches, SUM(words) words, AVG(heat) heat,
             SUM(applause) applause, COUNT(DISTINCT sitting_id) sittings FROM speeches WHERE {DEBATE} AND term=? GROUP BY person""", term)}
    top = {}
    for r in q(f"SELECT person, topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? GROUP BY person, topic ORDER BY topic='other', w DESC", term):
        top.setdefault(r["person"], r["topic"])  # "other" only when nothing else was said
    vs = {r["person"]: r for r in q("SELECT * FROM voting_stats WHERE term=?", term)}
    ppl = {r["person"]: r for r in q("SELECT * FROM people")}
    for d in deps:
        pp = ppl.get(d["person"], {})
        d.update({"birth_year": pp.get("birth_year"), "birth_src": pp.get("birth_src"), "years_total": pp.get("years_total"),
                  "words_per_year": pp.get("words_per_year"), "years_loaded": pp.get("years_loaded"), "first_year": pp.get("first_year"),
                  "age": this_year() - pp["birth_year"] if pp.get("birth_year") else None})
        s = sp.get(d["person"], {})
        d.update({"speeches": s.get("speeches", 0), "words": s.get("words", 0), "heat": s.get("heat"),
                  "applause": s.get("applause", 0), "top_topic": top.get(d["person"])})
        v = vs.get(d["person"])
        d["participation"] = v["cast"] / v["votes"] if v and v["votes"] else None
        d["with_faction"] = v["with_faction"] if v else None
        d["other_terms"] = json.loads(d["other_terms"] or "[]")
        d["facts"] = checked.get(d["person"])
    return deps


@app.get("/api/deputy/{person}")
def api_deputy(person: str, term: Term = 15):
    rec = q("SELECT * FROM deputies WHERE person=? ORDER BY term DESC", person)
    if not rec:
        raise HTTPException(404, "unknown deputy")
    for r in rec:
        r["other_terms"] = json.loads(r["other_terms"] or "[]")
    terms = q(f"""SELECT term, COUNT(*) speeches, SUM(words) words, COUNT(DISTINCT sitting_id) sittings, AVG(heat) heat,
                 SUM(applause) applause FROM speeches WHERE {DEBATE} AND person=? GROUP BY term ORDER BY term DESC""", person)
    topics = q(f"SELECT term, topic, SUM(words) w, COUNT(*) n FROM speeches WHERE {DEBATE} AND person=? GROUP BY term, topic ORDER BY w DESC", person)
    timeline = q(f"""SELECT date, sitting_id, SUM(words) w, COUNT(*) n FROM speeches WHERE {DEBATE} AND person=? AND term=?
                    GROUP BY sitting_id ORDER BY date""", person, term)
    positions = q(f"SELECT position, COUNT(*) n FROM speeches WHERE {DEBATE} AND person=? AND term=? GROUP BY position", person, term)
    speeches = q(f"""SELECT id, sitting_id, date, agenda, bill, topic, topic_src, position, position_src, role, words, heat, sentiment,
                    sentiment_src, tone, summary, quote, quote_src, quote_ok, vote_cast, vote_motive, voice, faction, applause,
                    text FROM speeches WHERE kind='member' AND person=? AND term=? AND role IN ('debate','rapporteur')
                    ORDER BY date DESC, seq DESC LIMIT 60""", person, term)
    speeches_total = q("SELECT COUNT(*) n FROM speeches WHERE kind='member' AND person=? AND term=? AND role IN ('debate','rapporteur')", person, term)[0]["n"]
    for sp in speeches:
        sp.update(quote_context(sp.pop("text"), sp["quote"]))
    vstats = q("SELECT * FROM voting_stats WHERE person=? AND term=?", person, term)
    # vote agreement with every other deputy of the term (both voted for, against or abstained); 100% over a
    # handful of shared votes says little, so they must share a quarter of this deputy's votes
    enough = max(10, (vstats[0]["cast"] if vstats else 0) // 4)
    similar = q("""SELECT a.b person, v.name, s.faction, a.n, 1.0*a.same/a.n agree FROM agreement a JOIN voters v ON v.person=a.b
                   JOIN voting_stats s ON s.person=a.b AND s.term=a.term
                   WHERE a.term=? AND a.a=? AND a.n>=? ORDER BY agree DESC""", term, person, enough)
    own = vstats[0]["faction"] if vstats else (rec[0]["faction"])
    outside = [s for s in similar if s["faction"] != own]
    words = q(f"""SELECT text FROM speeches WHERE {DEBATE} AND person=? AND term=?""", person, term)
    pp = q("SELECT * FROM people WHERE person=?", person)
    pp = pp[0] if pp else None
    if pp:
        pp["terms"], pp["periods"] = json.loads(pp["terms"]), json.loads(pp["periods"])
        pp["age"] = this_year() - pp["birth_year"] if pp["birth_year"] else None
        rank = q("SELECT COUNT(*)+1 r, (SELECT COUNT(*) FROM people WHERE words_per_year IS NOT NULL AND years_loaded>=0.5) n FROM people WHERE years_loaded>=0.5 AND words_per_year>?", pp["words_per_year"] or 0)
        pp["wpy_rank"], pp["wpy_of"] = rank[0]["r"], rank[0]["n"]
    from saeimaread import facts

    return {"facts": facts.of(term, q, "person", person), "person": pp, "records": rec, "terms": terms, "topics": topics, "timeline": timeline, "positions": positions,
            "speeches": _ai_answers(speeches, term), "speeches_total": speeches_total, "voting": vstats[0] if vstats else None,
            "closest_outside": outside[:6], "furthest": similar[-6:][::-1] if similar else [],
            "words": distinctive_words(person, term, [w["text"] for w in words])}


def quote_context(text: str, quote: str | None, before: int = 160, after: int = 140) -> dict:
    """A few lines around the speech's key quote, so the card can show the quote highlighted in place."""
    import re

    if quote:
        pat = r"\s+".join(re.escape(w) for w in quote.split())
        m = re.search(pat, text)
        if m:
            a, b = m.span()
            pre = text[max(0, a - before):a]
            post = text[b:b + after]
            return {"pre": ("…" if a > before else "") + pre, "hit": text[a:b], "post": post + ("…" if b + after < len(text) else "")}
    return {"pre": text[:420] + ("…" if len(text) > 420 else ""), "hit": None, "post": ""}


def distinctive_words(person: str, term: int, texts: list[str]) -> list[dict]:
    import re

    if not texts:
        return []
    mine = Counter()
    form = defaultdict(Counter)
    for t in texts:
        for w in re.findall(r"[a-zāčēģīķļņšūž]{5,}", t.lower()):
            mine[w[:7]] += 1
            form[w[:7]][w] += 1
    allw = {r["stem"]: r["n"] for r in q("SELECT stem, n FROM word_totals WHERE term=?", term)}
    tot_m, tot_a = sum(mine.values()) or 1, sum(allw.values()) or 1
    out = []
    for st, n in mine.items():
        if st in allw and n >= 3:
            out.append({"form": form[st].most_common(1)[0][0], "n": n, "ratio": round((n / tot_m) / (allw[st] / tot_a), 1)})
    return sorted(out, key=lambda x: -x["ratio"] * math.log(1 + x["n"]))[:20]


# ------------------------------------------------------------------ seats
@app.get("/api/seats")
def api_seats():
    """The real seating plan of the current Saeima, with each occupant's figures."""
    deps = {d["person"]: d for d in api_deputies(15)}
    seats = q("SELECT * FROM seats ORDER BY row, nr")
    for st in seats:
        d = deps.get(st["person"]) if st["person"] else None
        if d:
            st.update({k: d.get(k) for k in ("faction", "new", "words", "speeches", "heat", "with_faction", "top_topic", "age",
                                             "years_total", "words_per_year", "first", "last")})
    return {"seats": seats, "view": {"w": 300, "h": 170}}


@app.get("/api/terms_topics")
def api_terms_topics():
    rows = q(f"SELECT term, topic, SUM(words) w FROM speeches WHERE {DEBATE} GROUP BY term, topic")
    tot = defaultdict(int)
    for r in rows:
        tot[r["term"]] += r["w"]
    return [{"term": r["term"], "topic": r["topic"], "share": r["w"] / tot[r["term"]]} for r in rows]


# ------------------------------------------------------------------ search
def _one_term(term: str | None) -> int | None:
    """"14" → 14; "", "all" or anything else = every term."""
    return int(term) if re.fullmatch(r"\s*[0-9]{1,2}\s*", term or "") else None


@app.get("/api/search")
def api_search(text: str = "", term: str | None = None, faction: str | None = None, topic: str | None = None,
               person: str | None = None, limit: int = Query(40, ge=1, le=200)):
    term = _one_term(term)
    where, args = ["s.kind='member'"], []
    if faction:
        where.append("s.faction=?"); args.append(faction)
    if topic:
        where.append("s.topic=?"); args.append(topic)
    if person:
        where.append("s.person=?"); args.append(person)
    any_term, any_args = " AND ".join(where), list(args)  # the per-term counts use every filter but the term
    if term:
        where.append("s.term=?"); args.append(term)
    import re

    tokens = re.findall(r"\w+", text)  # FTS5 syntax characters (quotes, colons, brackets) never reach the query
    terms = " ".join(f'"{t}"' + ("*" if len(t) > 3 else "") for t in tokens)
    # CROSS JOIN: look the words up first, then the speeches found. Left to choose, SQLite goes through every speech of the term
    if tokens:
        rows = q(f"""SELECT s.id, s.date, s.term, s.speaker, s.person, s.faction, s.topic, s.position, s.agenda, s.words, s.sitting_id,
                       s.quote, s.quote_src, s.bill, snippet(speeches_fts, 0, '[[', ']]', ' … ', 28) snip, bm25(speeches_fts) score
                    FROM speeches_fts CROSS JOIN speeches s ON s.rowid=speeches_fts.rowid
                    WHERE speeches_fts MATCH ? AND {' AND '.join(where)} ORDER BY score LIMIT ?""", terms, *args, limit)
        count = q(f"SELECT COUNT(*) n FROM speeches_fts CROSS JOIN speeches s ON s.rowid=speeches_fts.rowid WHERE speeches_fts MATCH ? AND {' AND '.join(where)}", terms, *args)[0]["n"]
    else:
        rows = q(f"""SELECT s.id, s.date, s.term, s.speaker, s.person, s.faction, s.topic, s.position, s.agenda, s.words, s.sitting_id,
                       s.quote, s.quote_src, s.bill, substr(s.text,1,300) snip FROM speeches s WHERE {' AND '.join(where)} AND s.role='debate' ORDER BY s.date DESC, s.seq LIMIT ?""", *args, limit)
        count = q(f"SELECT COUNT(*) n FROM speeches s WHERE {' AND '.join(where)} AND s.role='debate'", *args)[0]["n"]
    by_term = q(f"""SELECT s.term, COUNT(*) n FROM speeches_fts CROSS JOIN speeches s ON s.rowid=speeches_fts.rowid
                   WHERE speeches_fts MATCH ? AND {any_term} GROUP BY s.term ORDER BY s.term DESC""", terms, *any_args) if tokens else []
    return {"count": count, "rows": _ai_answers(rows), "by_term": by_term}


_found: dict = {"db": None}


def _find_index() -> dict:
    """Everyone and every bill, ready to compare with what is typed; read again when the database changes."""
    at = DB.stat().st_mtime_ns
    if _found["db"] != at:
        people: dict[str, dict] = {}
        for r in q("SELECT person, name, term, faction FROM deputies ORDER BY term"):
            p = people.setdefault(r["person"], {"person": r["person"], "terms": []})
            p["terms"].append(r["term"])
            p.update(name=r["name"], faction=r["faction"] or p.get("faction"))
        for p in people.values():
            p["key"] = _fold(p["name"]).replace("-", " ").split()
        bills = q("SELECT term, bill, title, speeches, last_date FROM bills")
        for b in bills:
            b["key"] = " ".join(re.findall(r"\w+", _fold(b["title"])))
            b["tight"] = b["key"].replace(" ", "")
        _found.update(db=at, people=list(people.values()), bills=bills)
    return _found


@app.get("/api/find")
def api_find(text: str = Query("", max_length=200), term: Term = 0):
    """What the box at the top suggests while typing: members of any term by name, bills by number or title."""
    typed = _fold(text).strip()
    words = re.findall(r"\w+", typed)
    if not words or len("".join(words)) < 2:
        return {"people": [], "bills": []}
    idx = _find_index()
    people = [p for p in idx["people"] if all(any(k.startswith(w) for k in p["key"]) for w in words)]
    people.sort(key=lambda p: (term not in p["terms"], -p["terms"][-1], p["name"]))
    # Latvian endings change: compare longer words without theirs. "airBaltic" is written "Air Baltic" in most titles
    stems, tight = [w[:-2] if len(w) > 7 else w[:-1] if len(w) > 4 else w for w in words], "".join(words)
    number = typed if re.match(r"\d+(/\w*)?$", typed) else ""
    bills = []
    for b in idx["bills"]:
        nr = b["bill"].lower()
        if number and (nr.startswith(number) if "/" in number else nr.split("/")[0] == number):
            rank = 0
        elif number:
            continue
        elif " ".join(words) in b["key"]:
            rank = 1
        elif all(w in b["key"] for w in stems) or len(tight) > 4 and tight in b["tight"]:
            rank = 2
        else:
            continue
        bills.append((rank, b["term"] != term, not b["speeches"], b))
    bills.sort(key=lambda x: x[3]["last_date"] or "", reverse=True)
    bills.sort(key=lambda x: x[:3])
    show = lambda r, keys: {k: r[k] for k in keys}  # noqa: E731
    return {"people": [show(p, ("person", "name", "terms", "faction")) for p in people[:5]], "more_people": max(0, len(people) - 5),
            "bills": [show(b, ("term", "bill", "title", "speeches", "last_date")) for *_, b in bills[:6]], "more_bills": max(0, len(bills) - 6)}


@app.get("/api/speech/{sid}")
def api_speech(sid: str):
    r = q("SELECT s.*, t.transcript, t.title FROM speeches s JOIN sittings t ON t.id=s.sitting_id WHERE s.id=?", sid)
    if not r:
        raise HTTPException(404)
    return r[0]


# ------------------------------------------------------------------ bills and official context
def _fold(s: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower()) if not unicodedata.combining(c))


def _bill_key(term: int, bill: str) -> str:
    return f"{term}-{bill.replace('/', '_')}"


def _ai_answers(rows: list[dict], term: int | None = None) -> list[dict]:
    """Adds to every row that names a bill how many AIs have analysed it ("llm"), for the AI badge."""
    from saeimaread import llm

    store = llm.STORE / "bill"
    answered = {p.name for p in store.iterdir()} if store.is_dir() else set()
    known: dict[str, int] = {}
    for r in rows:
        key = _bill_key(r.get("term") or term, r["bill"]) if r.get("bill") else ""
        if key in answered and key not in known:
            known[key] = len(llm.answers("bill", key))
        r["llm"] = known.get(key, 0)
    return rows


def _party_key(term: int, party: str) -> str:
    import re

    return f"{term}-{re.sub(r'[^A-Za-z]', '', party).lower()}"


def _check_header(request: Request) -> None:
    # a custom header cannot be sent cross-site without a CORS preflight, which this app never grants
    if request.headers.get("x-saeimaread") != "1":
        raise HTTPException(403, "missing X-SaeimaRead header")


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "the request must be a JSON object")
    return body


_LV_ORDER = str.maketrans({**dict(zip("āēīōū", "aeiou")), **{c: b + "\uffff" for c, b in zip("čģķļņŗšž", "cgklnrsz")}})


def _lv_key(s: str) -> str:
    """Latvian alphabetical order: long vowels as short ones, č after c, š after s…; quotes and spaces ahead of the title left out."""
    return re.sub(r"^\W+", "", (s or "").lower()).translate(_LV_ORDER)


def _margin(result: str | None) -> int | None:
    """Votes for minus the rest: above zero it passed (a bill needs more votes for than against and abstained together)."""
    m = re.match(r"par (\d*), pret (\d*)(?:, atturas (\d*))?", result or "")
    return int(m[1] or 0) - int(m[2] or 0) - int(m[3] or 0) if m else None


# how far a bill got, from turned down to law
STATES = ["none", "rejected", "dropped", "withdrawn", "dealt", "committee", "passed", "returned", "adopted", "law"]
# what a click on each column of the bills table sorts by; None = nothing to sort by, always last
BILL_SORT = {
    "number": lambda r: (int(m[1]), m[2]) if (m := re.match(r"(\d+)/?(.*)", r["bill"])) else None,
    "title": lambda r: _lv_key(r["title"]) or None,
    "date": lambda r: r["last_date"] or None,
    "result": lambda r: (STATES.index(r["now"]["state"]), r["now"]["reading"] or 0, _margin(r["last_result"]) or 0) if r["now"]["state"] != "none" else None,
    "speeches": lambda r: r["speeches"],
    "parties": lambda r: (len(r["sides"]), r["speeches"]),
    "ai": lambda r: r["llm"],
}


@app.get("/api/bills")
def api_bills(term: Term = 15, text: str = "", kind: str = "", state: str = "", debated: bool = True, limit: int = Query(200, ge=1, le=5000),
              sort: str = Query("date", pattern="^(" + "|".join(BILL_SORT) + ")$"), desc: bool = True):
    rows = q("SELECT * FROM bills WHERE term=? " + ("AND speeches>0 " if debated else "") + "ORDER BY last_date DESC, bill", term)
    want = _fold(text)
    rows = [r for r in rows if (not want or want in _fold(r["title"] or "") or want in r["bill"].lower()) and (not kind or r["kind"] == kind)]
    sides = defaultdict(dict)
    for r in q("""SELECT bill, faction, SUM(position='support') sup, SUM(position='oppose') opp, COUNT(*) n FROM speeches
                  WHERE term=? AND bill IS NOT NULL AND kind='member' AND role='debate' GROUP BY bill, faction""", term):
        sides[r["bill"]][r["faction"] or "?"] = {"support": r["sup"], "oppose": r["opp"], "n": r["n"]}
    for r in _ai_answers(rows, term):
        ev = json.loads(r.pop("events") or "[]")
        r["last_result"] = next((e["result"] for e in reversed(ev) if e["result"]), None)
        r["now"] = bill_state(r["kind"], ev)
        r["sides"] = sides.get(r["bill"], {})
    if state:  # "open" = every state in which it can still go on
        rows = [r for r in rows if (open_state(r["now"]["state"]) if state == "open" else r["now"]["state"] in state.split(","))]
    # sorted before the cut, so the first rows are the first of the whole term; equal rows stay newest first
    by = BILL_SORT[sort]
    rows = sorted((r for r in rows if by(r) is not None), key=by, reverse=desc) + [r for r in rows if by(r) is None]
    return {"total": len(rows), "rows": rows[:limit]}


def _shortened(term: int, bill: str, speeches: list[dict]) -> dict | None:
    """What the exported file leaves out, by the same count of words as there; the texts are read only if it can matter."""
    from saeimaread import llm

    if sum(s["words"] for s in speeches) < .8 * llm.MAX_WORDS:
        return None
    return llm.shortened([len(r["text"].split()) for r in q("SELECT text FROM speeches WHERE term=? AND bill=? AND kind='member'", term, bill)])


@app.get("/api/bill")
def api_bill(term: Term, bill: str):
    from saeimaread import llm

    b = q("SELECT * FROM bills WHERE term=? AND bill=?", term, bill)
    if not b:
        raise HTTPException(404, "unknown bill")
    b = b[0]
    b["events"] = json.loads(b["events"] or "[]")
    b["now"] = bill_state(b["kind"], b["events"])
    speeches = q("""SELECT id, date, speaker, person, faction, role, position, position_src, quote, quote_src, words, vote_cast, agenda
                    FROM speeches WHERE term=? AND bill=? AND kind='member' ORDER BY date, seq""", term, bill)
    # votes on the bill itself: procedural motions (continue the sitting, breaks, registration) are left out
    votes = q("""SELECT v.nr, v.time, v.motive, v.par, v.pret, v.atturas FROM votes v
                 WHERE v.nr IN (SELECT v2.nr FROM speeches s JOIN votes v2 ON v2.id=s.vote_id WHERE s.term=? AND s.bill=?
                                UNION SELECT nr FROM votes WHERE term=? AND doc_nr=?)
                 AND v.par+v.pret+v.atturas>0 AND v.motive NOT LIKE '%sēdes turpināšan%' AND v.motive NOT LIKE '%pārtraukum%'
                 AND v.motive NOT LIKE '%reģistr%' ORDER BY v.time""", term, bill, term, bill)
    split = defaultdict(list)
    for r in q(f"SELECT nr, faction, par, pret, atturas, other FROM party_votes WHERE nr IN ({','.join('?' * len(votes))}) ORDER BY nr, faction", *[v["nr"] for v in votes]):
        split[r.pop("nr")].append(r)
    for v in votes:
        v["by_faction"] = split[v["nr"]]
    answers = llm.answers("bill", _bill_key(term, bill))
    here = {s["id"] for s in speeches}
    for a in answers:  # an answer can be older than a correction of which bill a speech is about
        gone = [s["id"] for s in a.get("speeches") or [] if s.get("id") not in here]
        a["_moved"] = q(f"SELECT id, bill, speaker, person, faction FROM speeches WHERE id IN ({','.join('?' * len(gone))})", *gone) if gone else []
    return {"bill": b, "speeches": speeches, "votes": votes, "llm": answers, "shortened": _shortened(term, bill, speeches), "same_title": _ai_answers(llm.same_title(term, bill, DB), term)}


# ------------------------------------------------------------------ parties
@app.get("/api/parties")
def api_parties(term: Term = 15):
    from saeimaread import parties

    return parties.overview(term, q)


@app.get("/api/party")
def api_party(party: str, term: Term = 15):
    from saeimaread import llm, parties

    d = parties.detail(term, party, q)
    if not d:
        raise HTTPException(404, "no such party in this term")
    _ai_answers(d["items"], term)
    _ai_answers(d["submitted"], term)
    n = sum(1 for p in promises_data() if p["term"] == term and p["code"] == party)
    ans = llm.latest("promises", _party_key(term, party)) if n else None
    d["promises"] = {"n": n, "model": ans and ans["model"], "status": Counter(v["status"] for v in ans["promises"]) if ans else {}}
    return d


# ------------------------------------------------------------------ votes
@app.get("/api/vote/{nr}")
def api_vote(nr: Annotated[int, PathParam(ge=1, le=2**62)]):
    """Who voted how in one vote, with the party's majority next to it."""
    v = q("SELECT * FROM votes WHERE nr=?", nr)
    if not v:
        raise HTTPException(404, "unknown vote")
    # three votes name a bill that is in no agenda, and one voter is in no list of deputies: they have no page to open
    casts = q("""SELECT c.person, w.name, c.faction, c.vote, p.majority, c.person IN (SELECT person FROM deputies) listed FROM vote_casts c JOIN voters w ON w.person=c.person
                 LEFT JOIN party_votes p ON p.nr=c.nr AND p.faction=c.faction WHERE c.nr=? ORDER BY c.faction, w.name""", nr)
    listed = q("SELECT 1 FROM bills WHERE term=? AND bill=?", v[0]["term"], v[0]["doc_nr"])
    return {**v[0], "bill": v[0]["doc_nr"] if listed else None, "casts": casts}


@app.get("/api/votes")
def api_votes(term: Term = 15, year: str = ""):
    """How the parties voted: agreement between their majorities, cohesion, and who breaks the party line."""
    where, args = "v.term=?", [term]
    if year.isdigit():
        where, args = where + " AND substr(v.time,1,4)=?", [term, year]
    rows = q(f"""SELECT p.nr, p.faction, p.par, p.pret, p.atturas, p.majority FROM party_votes p JOIN votes v ON v.nr=p.nr
                 WHERE {where} AND p.faction NOT IN ('', 'IND')""", *args)
    line: dict[int, dict[str, str]] = defaultdict(dict)
    coh = defaultdict(lambda: [0, 0, 0])  # votes with a party line, casts, casts along the line
    for r in rows:
        if r["majority"]:
            line[r["nr"]][r["faction"]] = r["majority"]
            c = coh[r["faction"]]
            c[0] += 1
            c[1] += r["par"] + r["pret"] + r["atturas"]
            c[2] += {"Par": r["par"], "Pret": r["pret"], "Atturas": r["atturas"]}[r["majority"]]
    pairs = defaultdict(lambda: [0, 0])
    for d in line.values():
        for a in d:
            for b in d:
                pairs[(a, b)][0] += 1
                pairs[(a, b)][1] += d[a] == d[b]
    split = q(f"""SELECT v.nr, v.time, v.motive, v.doc_nr, v.par, v.pret, v.atturas, COUNT(*) n, GROUP_CONCAT(DISTINCT r.faction) parties
                  FROM rebels r JOIN votes v ON v.nr=r.nr WHERE {where} GROUP BY v.nr ORDER BY n DESC, v.time DESC LIMIT 15""", *args)
    # out of each deputy's votes with a party line (counted beforehand, see saeimaread/live.py)
    rebels = q(f"""SELECT r.person, w.name, r.n, s.faction, o.of
                   FROM (SELECT r.person, COUNT(*) n FROM rebels r JOIN votes v ON v.nr=r.nr WHERE {where} GROUP BY r.person) r
                   JOIN (SELECT person, SUM(n) of FROM line_votes WHERE term=?{' AND year=?' if len(args) > 1 else ''} GROUP BY person) o ON o.person=r.person
                   JOIN voters w ON w.person=r.person LEFT JOIN voting_stats s ON s.person=r.person AND s.term=? ORDER BY r.person""", *args, *args, term)
    rebels = sorted((r for r in rebels if r["of"] >= 20), key=lambda r: -r["n"] / r["of"])[:20]
    return {"votes": len({r["nr"] for r in rows}), "years": [r["y"] for r in q("SELECT DISTINCT substr(time,1,4) y FROM votes WHERE term=? ORDER BY y", term)],
            "coverage": (meta("vote_coverage") or {}).get(str(term)),
            "parties": [{"faction": f, "votes": c[0], "cohesion": c[2] / c[1] if c[1] else None} for f, c in sorted(coh.items(), key=lambda x: -x[1][1])],
            "pairs": [{"a": a, "b": b, "n": n, "agree": k / n} for (a, b), (n, k) in pairs.items()],
            "rebels": rebels, "split": split}


MAIN = ("reading", "decision")  # what the Saeima settled; the rest are amendments and steps on the way


@app.get("/api/vote_list")
def api_vote_list(term: Term = 15, text: str = "", kind: str = Query("main", pattern="^(main|all|reading|decision|proposal|referral|procedure)$"),
                  year: str = Query("", pattern=r"^(\d{4})?$"), result: str = Query("", pattern="^(passed|failed)?$"), person: str = "",
                  cast: str = Query("", pattern="^(Par|Pret|Atturas|none|absent|rebel)?$"), sort: str = Query("date", pattern="^(date|result)$"),
                  desc: bool = True, limit: int = Query(50, ge=1, le=10000)):
    """The votes of a term, newest first, filtered; with a person, also how they voted in each one held while they were
    in office. Attendance checks are left out: party_votes has none."""
    mine = "c.vote, c.faction, p.majority," if person else ""
    rows = q(f"""SELECT v.nr, v.time, v.motive, v.doc_nr, v.par, v.pret, v.atturas, {mine} b.bill
                 FROM votes v LEFT JOIN bills b ON b.term=v.term AND b.bill=v.doc_nr
                 {"LEFT JOIN vote_casts c ON c.nr=v.nr AND c.person=? LEFT JOIN party_votes p ON p.nr=c.nr AND p.faction=c.faction" if person else ""}
                 WHERE v.term=? AND v.nr IN (SELECT nr FROM party_votes) ORDER BY v.time DESC, v.nr DESC""", *([person] if person else []), term)
    if person:
        from saeimaread.db import in_office

        # attendance checks are votes nobody casts, but being named in one shows the person was there that day
        seen = {r["day"]: set() for r in q("SELECT DISTINCT substr(time,1,10) day FROM votes WHERE term=?", term)}
        for r in q("SELECT DISTINCT substr(v.time,1,10) day FROM votes v JOIN vote_casts c ON c.nr=v.nr AND c.person=? WHERE v.term=?", person, term):
            seen[r["day"]].add(person)
        held = in_office(seen).get(person, set())
        rows = [r for r in rows if r["time"][:10] in held]
        for r in rows:
            r["cast"] = r["vote"] if r["vote"] in ("Par", "Pret", "Atturas") else "none" if r["vote"] else "absent"
            r["rebel"] = bool(r["majority"]) and r["cast"] not in ("none", "absent") and r["cast"] != r["majority"]
            del r["vote"]
    years = sorted({r["time"][:4] for r in rows})
    want = _fold(text)
    rows = [r for r in rows if (not want or want in _fold(r["motive"] or "") or want in (r["doc_nr"] or "").lower()) and r["time"].startswith(year)]
    for r in rows:
        r["kind"], r["reading"] = vote_kind(r["motive"])
        r["passed"] = passed(r)
    if result:
        rows = [r for r in rows if r["passed"] == (result == "passed")]
    kinds = Counter(r["kind"] for r in rows)  # before the kind is chosen: how many the other kinds would show
    if kind != "all":
        rows = [r for r in rows if r["kind"] in (MAIN if kind == "main" else (kind,))]
    casts = Counter(r["cast"] for r in rows) if person else {}
    rebels = sum(r["rebel"] for r in rows) if person else 0
    if cast:
        rows = [r for r in rows if (r["rebel"] if cast == "rebel" else r["cast"] == cast)] if person else rows
    if sort == "result":
        rows.sort(key=lambda r: r["par"] - r["pret"] - r["atturas"], reverse=desc)
    elif not desc:
        rows.reverse()
    return {"total": len(rows), "years": years, "kinds": kinds, "casts": casts, "rebels": rebels, "rows": rows[:limit]}


_ctx_locks: dict[str, "threading.Lock"] = {}


def _context(term: int, bill: str) -> dict:
    import threading

    from saeimaread import context

    if not re.fullmatch(r"\d+/[A-Za-z]+\d+", bill):  # it becomes the name of a folder
        raise HTTPException(404, "unknown bill")
    # two requests for the same bill (page + export) would download into the same files
    lock = _ctx_locks.setdefault(_bill_key(term, bill), threading.Lock())
    try:
        with lock:
            return context.bill_context(term, bill)
    except Exception as e:  # offline, or Titania does not know the number
        return {"error": f"{type(e).__name__}: {e}"}


@app.get("/api/bill_context")
def api_bill_context(term: Term, bill: str):
    """Titania page and explanatory memo; fetched from the Saeima on first use, then cached."""
    return _context(term, bill)


def _download(text: str, name: str):
    from fastapi.responses import Response

    return Response(text, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _bill_export(term: int, bill: str, max_words: int | None = None, lang: str = "en") -> str:
    from saeimaread import llm

    ctx = _context(term, bill)
    try:
        return llm.export_bill(term, bill, DB, None if ctx.get("error") else ctx, max_words or llm.MAX_WORDS, lang)
    except KeyError as e:
        raise HTTPException(404, e.args[0]) from None


@app.get("/api/export/bill")
def api_export_bill(term: Term, bill: str, max_words: int = Query(60000, ge=2000, le=1000000), lang: str = "en"):
    return _download(_bill_export(term, bill, max_words, lang), f"saeimaread-{_bill_key(term, bill)}.md")


# ------------------------------------------------------------------ promises
_promises = {"mtime": None, "data": []}


def promises_data() -> list[dict]:
    path = DATA / "index" / "promises.json"
    if not path.exists():
        return []
    m = path.stat().st_mtime
    if _promises["mtime"] != m:
        _promises.update(mtime=m, data=json.loads(path.read_text(encoding="utf-8")))
    return _promises["data"]


@app.get("/api/promises")
def api_promises(term: Term = 15, party: str = ""):
    from saeimaread import llm

    allp = promises_data()
    parties = {}
    for p in allp:
        parties.setdefault(p["term"], {}).setdefault(p["code"], {"code": p["code"], "list": p["list"], "year": p["year"], "n": 0, "source": p["source"]})
        parties[p["term"]][p["code"]]["n"] += 1
    mine = [dict(p) for p in allp if p["term"] == term and (not party or p["code"] == party)]  # copies: the list is cached
    said = sorted({h["speech"] for p in mine for h in p["own"] + p["others"]}) if party else []
    who = {r["id"]: r["person"] for r in q(f"SELECT id, person FROM speeches WHERE id IN ({','.join('?' * len(said))})", *said)} if said else {}
    answers = {}
    for p in mine:
        p["verdicts"] = {}
        for k in ("own", "others"):
            p[k] = [{**h, "person": who.get(h["speech"])} for h in p[k]]
        p["bills"] = [dict(b) for b in p["bills"]]
    _ai_answers([b for p in mine for b in p["bills"]], term)  # all at once: the stored answers are read once
    by_id = {p["id"]: p for p in mine}
    for code in {p["code"] for p in mine}:
        answers[code] = []
        for ans in llm.answers("promises", _party_key(term, code)):  # cleaned on read
            sources = {s["id"]: s for s in ans.get("sources", [])}
            for v in ans["promises"]:
                if v["id"] in by_id:
                    by_id[v["id"]]["verdicts"][ans["_id"]] = {**v, "sources": [sources[e] for e in v["evidence"] if e in sources]}
            answers[code].append({"id": ans["_id"], "model": ans["model"], "source": ans["_source"], "imported": ans["_imported"], "effort": ans.get("_effort"),
                                  "warnings": ans.get("_warnings", []), "sources": ans.get("sources", []), "judged": len(ans["promises"]),
                                  "usage": ans.get("_usage"), "lang": ans["_lang"]})
    return {"terms": {t: sorted(v.values(), key=lambda x: -x["n"]) for t, v in sorted(parties.items(), reverse=True)},
            "promises": mine, "answers": answers}


def _promises_export(term: int, party: str, lang: str = "en") -> str:
    from saeimaread import llm

    try:
        return llm.export_promises(term, party, promises_data(), DB, lang)
    except KeyError as e:
        raise HTTPException(404, e.args[0]) from None


@app.get("/api/export/promises")
def api_export_promises(term: Term, party: str, lang: str = "en"):
    return _download(_promises_export(term, party, lang), f"saeimaread-promises-{_party_key(term, party)}.md")


# ------------------------------------------------------------------ LLM imports
@app.post("/api/import")
async def api_import(request: Request, filename: str = "answer.json", source: str = "file"):
    from saeimaread import llm

    _check_header(request)
    raw = (await request.body()).decode("utf-8", "replace")
    if len(raw) > 5_000_000:
        raise HTTPException(413, "file too large")
    try:
        data = llm.parse_answer(raw)
        data, warnings = llm.validate(data, DB, promises_data())
    except llm.ImportError_ as e:
        raise HTTPException(422, str(e)) from None
    data["_source"] = "paste" if source == "paste" else "file"
    path = llm.store(data, warnings, filename[:120])
    return {"kind": data["kind"], "term": data["term"], "bill": data.get("bill"), "party": data.get("party"),
            "warnings": warnings, "stored": path.name, "id": path.relative_to(llm.STORE).as_posix()}


@app.get("/api/enrichments")
def api_enrichments():
    from saeimaread import llm

    return llm.listing()


@app.get("/api/enrichments/backup")
def api_enrichments_backup():
    """Every stored answer in one zip file: they exist nowhere else."""
    from fastapi.responses import Response

    from saeimaread import backup

    return Response(backup.pack(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="saeimaread-ai-answers-{date.today()}.zip"', "Cache-Control": "no-store"})


@app.post("/api/enrichments/restore")
async def api_enrichments_restore(request: Request):
    from starlette.concurrency import run_in_threadpool

    from saeimaread import backup, llm

    _check_header(request)
    if int(request.headers.get("content-length") or 0) > 100_000_000:
        raise HTTPException(413, "file too large")
    raw = await request.body()
    try:
        return await run_in_threadpool(backup.restore, raw, DB, promises_data())
    except llm.ImportError_ as e:
        raise HTTPException(422, str(e)) from None


@app.get("/api/research")
def api_research():
    from saeimaread import research

    return {"items": research.feed(q)}


@app.delete("/api/enrichments")
def api_enrichment_delete(request: Request, path: str):
    from saeimaread import llm

    _check_header(request)
    try:
        llm.delete(path)
    except (llm.ImportError_, FileNotFoundError) as e:
        raise HTTPException(404, str(e)) from None
    return {"deleted": path}


# ------------------------------------------------------------------ ask Claude
def _lang(body: dict) -> str:
    return "lv" if body.get("lang") == "lv" else "en"


def _claude_ready() -> None:
    from saeimaread import ask

    st = ask.status()
    if not st["configured"]:
        raise HTTPException(400, "Claude Code is not ready: start the app with launch.cmd, which starts the bridge (see Claude settings)"
                            if st["engine"] == "code" else "no Claude API key: add one in the Claude settings")


@app.get("/api/archive")
def api_archive(key: str = ""):
    """Answers of Ask the archive: the list of questions, or every answer to one of them with its speeches."""
    from saeimaread import llm

    if not key:
        seen, out = set(), []
        for r in llm.listing():
            if r["kind"] == "archive" and r["key"] not in seen:
                seen.add(r["key"])
                out.append({k: r[k] for k in ("key", "question", "lang", "model", "imported")})
        return {"questions": out}
    answers = llm.answers("archive", key)
    if not answers:
        raise HTTPException(404, "no answer to this question is stored")
    ids = list({x["speech"] for a in answers for x in a.get("read") or []})
    rows = q(f"""SELECT s.id, s.date, s.term, s.speaker, s.person, s.faction, s.agenda, s.bill, s.words, s.vote_cast, s.topic, t.transcript
                 FROM speeches s JOIN sittings t ON t.id=s.sitting_id WHERE s.id IN ({','.join('?' * len(ids))})""", *ids) if ids else []
    return {"answers": answers, "speeches": {r["id"]: r for r in rows}}


@app.post("/api/archive/ask")
async def api_archive_ask(request: Request):
    from saeimaread import ask, embed

    _check_header(request)
    _claude_ready()
    body = await _body(request)
    _choose(body)
    try:
        job = ask.start_archive(body.get("question"), _lang(body), DB, semantic_index, embed.embed_texts)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    threading.Thread(target=_sem_warm, daemon=True).start()  # ready by the time Claude has planned the search
    return job


def _ask_target(body: dict) -> tuple[str, str, str, str]:
    """kind, storage key, label and export text for a {kind, term, bill|party} request."""
    kind = body.get("kind")
    try:
        term = int(body.get("term"))
    except (TypeError, ValueError, OverflowError):
        term = -1
    if not 0 <= term <= 99:
        raise HTTPException(400, "term must be a number from 0 to 99")
    if kind == "bill":
        bill = str(body.get("bill") or "")
        return kind, _bill_key(term, bill), bill, _bill_export(term, bill, lang=_lang(body))
    if kind == "promises":
        party = str(body.get("party") or "")
        return kind, _party_key(term, party), f"promises {party}, {term}th Saeima", _promises_export(term, party, _lang(body))
    raise HTTPException(400, "kind must be bill or promises")


@app.get("/api/claude")
def api_claude():
    from saeimaread import ask

    return {**ask.status(), "jobs": ask.jobs()}


@app.post("/api/claude/engine")
async def api_claude_engine(request: Request):
    from saeimaread import ask

    _check_header(request)
    try:
        return ask.set_engine((await _body(request)).get("engine"))
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@app.post("/api/claude/choice")
async def api_claude_choice(request: Request):
    """Remember which Claude model and effort the next runs use: {"model": id, "effort": "auto" | "low" … "max"}."""
    from saeimaread import ask

    _check_header(request)
    _choose(await _body(request))
    return ask.status()


def _choose(body: dict) -> None:
    """A run can bring its own model and effort; they are remembered like a change in the settings."""
    from saeimaread import ask

    try:
        ask.set_choice(body.get("model"), body.get("effort"))
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from None


@app.post("/api/claude/test")
def api_claude_test(request: Request):
    """A one-word Claude Code run: is the bridge up and Claude Code signed in?"""
    from saeimaread import ask

    _check_header(request)
    return ask.test_code()


@app.post("/api/claude/key")
async def api_claude_key(request: Request):
    """Save an API key typed into the Claude settings (checked first), or forget it with {"key": null}."""
    from starlette.concurrency import run_in_threadpool

    from saeimaread import ask

    _check_header(request)
    key = (await _body(request)).get("key")
    if not key:
        return ask.forget_key()
    try:
        return await run_in_threadpool(ask.save_key, key)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@app.post("/api/claude/estimate")
async def api_claude_estimate(request: Request):
    from starlette.concurrency import run_in_threadpool

    from saeimaread import ask

    _check_header(request)
    body = await _body(request)
    _choose(body)
    kind, key, label, text = await run_in_threadpool(_ask_target, body)
    return {**await run_in_threadpool(ask.estimate, text, kind), "configured": ask.status()["configured"], "label": label}


@app.post("/api/claude/run")
async def api_claude_run(request: Request):
    from starlette.concurrency import run_in_threadpool

    from saeimaread import ask, llm

    _check_header(request)
    _claude_ready()
    body = await _body(request)
    _choose(body)
    kind, key, label, text = await run_in_threadpool(_ask_target, body)
    try:
        return ask.start(kind, key, label, text, lambda data: llm.validate(data, DB, promises_data()))
    except ValueError as e:
        raise HTTPException(409, str(e)) from None


@app.post("/api/claude/cancel")
def api_claude_cancel(request: Request, id: str):
    from saeimaread import ask

    _check_header(request)
    return {"cancelled": ask.cancel(id)}


# ------------------------------------------------------------------ semantic search
# The model and the index take most of the app's memory, so they are let go when nobody has searched for a while.
_sem = {"index": None, "lock": threading.Lock(), "used": 0.0, "watched": False}
SEM_IDLE = 15 * 60  # seconds


def semantic_index():
    from saeimaread import embed

    vec = DATA / "embeddings" / "vectors.npy"
    if not vec.exists():
        raise HTTPException(503, "The meaning search index is not built yet: run an update (Methods → Update the data).")
    with _sem["lock"]:
        _sem["used"] = time.monotonic()
        if not _sem["watched"]:
            _sem["watched"] = True
            threading.Thread(target=_sem_watch, daemon=True).start()
        if _sem["index"] is None or _sem["index"].mtime != vec.stat().st_mtime or _sem.get("db") != DB.stat().st_mtime:
            try:
                _sem["index"] = embed.Index()
            except Exception as e:  # files mid-write: keep serving the previous index
                if _sem["index"] is None:
                    raise HTTPException(503, str(e)) from None
            # filter fields in memory: filtering through SQL would scan the whole speeches table on every query
            _sem["meta"] = {r["id"]: r for r in q("SELECT id, term, faction, topic, person FROM speeches WHERE kind='member' AND role!='procedural'")}
            _sem["db"] = DB.stat().st_mtime
        embed.model()  # load the model once, under the lock
        return _sem["index"]


def _sem_watch(step: float = 60) -> None:
    from saeimaread import embed

    while True:
        time.sleep(step)
        with _sem["lock"]:
            if time.monotonic() - _sem["used"] >= SEM_IDLE:
                _sem.update(index=None, meta=None, watched=False)
                embed.unload()
                return


def _sem_warm() -> None:
    try:
        semantic_index()
    except Exception:  # no index yet: the search itself says so
        pass


@app.get("/api/semantic/warm")
def api_semantic_warm():
    """Load the model in the background, while the question is still being typed."""
    threading.Thread(target=_sem_warm, daemon=True).start()
    return {"loading": True}


@app.get("/api/semantic")
def api_semantic(text: str, term: str | None = None, faction: str | None = None, topic: str | None = None,
                 person: str | None = None, limit: int = Query(40, ge=1, le=200)):
    from saeimaread import embed

    if not text.strip():
        return {"rows": []}
    idx = semantic_index()
    term = _one_term(term)
    want = {k: v for k, v in (("term", term), ("faction", faction), ("topic", topic), ("person", person)) if v}
    allowed = None if not want else {sid for sid, m in _sem["meta"].items() if all(m[k] == v for k, v in want.items())}
    qv = embed.embed_texts([text[:500]])[0]
    hits = idx.search(qv, allowed=allowed, k=limit)
    if not hits:
        return {"rows": []}
    meta = {r["id"]: r for r in q(f"""SELECT id, date, term, speaker, person, faction, topic, position, agenda, bill, words, sitting_id,
                                       quote, quote_src, text FROM speeches WHERE id IN ({','.join('?' * len(hits))})""", *[h["speech"] for h in hits])}
    rows = []
    for h in hits:
        if h["speech"] not in meta:
            continue  # the index is older than the database (e.g. a transcript was replaced)
        m = dict(meta[h["speech"]])
        t = m.pop("text")
        m.update(score=h["score"], passage=t[h["start"]:h["end"]], before=t[max(0, h["start"] - 160):h["start"]],
                 after=t[h["end"]:h["end"] + 160])
        rows.append(m)
    return {"rows": _ai_answers(rows)}


# ------------------------------------------------------------------ data update
# The pipeline writes ./data (raw cache, index, processed files, data/saeima.db). When the app serves a copy
# elsewhere (the container's /tmp, for speed), the new database is copied over it once the build succeeds.
UPDATE = {"state": "idle", "started": None, "finished": None, "log": None, "error": None}
_update_lock = threading.Lock()
UPDATE_MARK = DATA / "settings" / "update-running"  # exists while an update runs: left behind if the app stops meanwhile


def _run_update(terms: list[str]) -> None:
    import subprocess
    import sys
    from collections import deque
    from datetime import datetime

    log: deque[str] = deque(maxlen=300)
    UPDATE.update(state="running", started=datetime.now().astimezone().isoformat(timespec="seconds"), finished=None, log=log, error=None)
    try:
        UPDATE_MARK.parent.mkdir(parents=True, exist_ok=True)
        UPDATE_MARK.write_text(UPDATE["started"], encoding="utf-8")
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        proc = subprocess.Popen([sys.executable, "-m", "saeimaread.update", "--terms", *terms], cwd=ROOT.parent, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for line in proc.stdout:
            log.append(line.rstrip())
        if proc.wait() != 0:
            raise RuntimeError(f"the pipeline stopped with exit code {proc.returncode}")
        built = DATA / "saeima.db"
        if built.resolve() != DB.resolve():
            live.copy(built, DB)  # requests already running keep the old file; new ones open this one
        log.append("The new data is live: reload the page.")
        UPDATE["state"] = "done"
    except Exception as e:
        UPDATE.update(state="failed", error=f"{type(e).__name__}: {e}")
    finally:
        UPDATE["finished"] = datetime.now().astimezone().isoformat(timespec="seconds")
        UPDATE_MARK.unlink(missing_ok=True)  # it ended, well or badly, and the card says how
        _update_lock.release()


def update_status() -> dict:
    writable = DATA.is_dir() and os.access(DATA, os.W_OK)
    state = {k: v for k, v in UPDATE.items() if k != "log"}
    if state["state"] != "running" and lock.held():  # launch.cmd --update, or a terminal
        state["state"] = "elsewhere"
    elif state["state"] == "idle" and UPDATE_MARK.exists():  # the app was stopped in the middle of an update
        state.update(state="interrupted", started=UPDATE_MARK.read_text(encoding="utf-8"))
    return {**state, "log": list(UPDATE["log"] or [])[-80:], "writable": writable,
            "built": meta("built") if DB.exists() else None}


@app.get("/api/update")
def api_update_status():
    return update_status()


@app.post("/api/update")
def api_update(request: Request, terms: str = "15"):
    # a custom header cannot be sent cross-site without a CORS preflight, which this app never grants,
    # so other web pages open in the browser cannot start a crawl
    if request.headers.get("x-saeimaread") != "1":
        raise HTTPException(403, "missing X-SaeimaRead header")
    if not update_status()["writable"]:
        raise HTTPException(409, "the data folder is read-only here (mount ./data without :ro)")
    wanted = [t for t in terms.split(",") if t.strip() in {"12", "13", "14", "15"}] or ["15"]
    if lock.held() or not _update_lock.acquire(blocking=False):
        raise HTTPException(409, "an update is already running")
    threading.Thread(target=_run_update, args=(wanted,), daemon=True).start()
    return update_status()


# ------------------------------------------------------------------ static
STATIC = ROOT / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    from fastapi.responses import Response

    return Response(status_code=204)  # no icon; answer instead of a 404 on every page


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
