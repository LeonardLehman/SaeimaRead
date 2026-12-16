"""SaeimaRead web app: JSON API over data/saeima.db plus the static frontend.

Run:  uvicorn app.server:app --port 8000
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
def find_db() -> Path:
    """$SAEIMA_DB, else ./data/saeima.db (pipeline output / mounted volume)."""
    candidates = ([Path(os.environ["SAEIMA_DB"])] if os.environ.get("SAEIMA_DB") else []) + [
        ROOT.parent / "data" / "saeima.db"]
    return next((c for c in candidates if c.exists()), candidates[0])


DB = find_db()

app = FastAPI(title="SaeimaRead", docs_url="/api/docs")


@app.middleware("http")
async def no_stale_assets(request, call_next):
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"  # revalidate, so a new release shows at once
    return resp


def q(sql: str, *args) -> list[dict]:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def meta(key: str):
    r = q("SELECT value FROM meta WHERE key=?", key)
    return json.loads(r[0]["value"]) if r else None


DEBATE = "kind='member' AND role='debate'"
THIS_YEAR = __import__("datetime").date.today().year


def topic_words(term: int, extra: str = "", args: tuple = ()) -> dict[str, int]:
    return {r["topic"]: r["w"] for r in q(
        f"SELECT topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? {extra} GROUP BY topic", term, *args)}


# ------------------------------------------------------------------ meta / sessions
@app.get("/api/meta")
def api_meta():
    terms = q("SELECT term, COUNT(*) sittings, MIN(date) first, MAX(date) last FROM sittings WHERE error IS NULL GROUP BY term ORDER BY term DESC")
    factions = q(f"SELECT term, faction, COUNT(DISTINCT person) speakers, SUM(words) words FROM speeches WHERE {DEBATE} AND faction IS NOT NULL GROUP BY term, faction ORDER BY words DESC")
    return {"built": meta("built"), "topics": meta("topics"), "terms": terms, "factions": factions,
            "label_eval": meta("label_eval")}


@app.get("/api/sessions")
def api_sessions():
    return q("SELECT * FROM sittings ORDER BY date DESC, id")


# ------------------------------------------------------------------ overview
@app.get("/api/overview")
def api_overview(term: int = 15):
    k = q(f"""SELECT COUNT(DISTINCT sitting_id) sittings, COUNT(*) speeches, SUM(words) words, COUNT(DISTINCT person) speakers
              FROM speeches WHERE {DEBATE} AND term=?""", term)[0]
    k["votes"] = q("SELECT COUNT(*) n FROM votes WHERE term=?", term)[0]["n"]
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
                      GROUP BY sitting_id, topic ORDER BY date""", term)
    faction_topic = q(f"""SELECT faction, topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? AND faction IS NOT NULL
                         GROUP BY faction, topic""", term)
    top = q(f"""SELECT s.person, s.speaker, SUM(s.words) words, COUNT(*) speeches, d.new,
               (SELECT s2.faction FROM speeches s2 WHERE s2.person=s.person AND s2.term=s.term AND s2.faction IS NOT NULL
                GROUP BY s2.faction ORDER BY COUNT(*) DESC LIMIT 1) faction
               FROM speeches s LEFT JOIN deputies d ON d.person=s.person AND d.term=s.term
               WHERE s.kind='member' AND s.role='debate' AND s.term=? GROUP BY s.person ORDER BY words DESC LIMIT 12""", term)
    return {"kpi": k, "new": new, "new_total": new_total, "topics": this, "topics_other": other, "other_term": other_term,
            "by_sitting": by_sitting, "faction_topic": faction_topic, "top_speakers": top}


# ------------------------------------------------------------------ trending
@app.get("/api/trending")
def api_trending(term: int = 15, latest: int = Query(3, ge=1, le=20)):
    sits = q(f"SELECT DISTINCT sitting_id, date FROM speeches WHERE {DEBATE} AND term=? ORDER BY date DESC", term)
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
    # rising words: log-odds with an informative prior (Monroe et al. 2008), recent vs everything else
    wr = {r["stem"]: r for r in q(f"SELECT stem, MAX(form) form, SUM(n) n FROM word_counts WHERE sitting_id IN ({ph}) GROUP BY stem", *recent)}
    wb = {r["stem"]: r["n"] for r in q(f"SELECT stem, SUM(n) n FROM word_counts WHERE term=? AND sitting_id NOT IN ({ph}) GROUP BY stem", term, *recent)}
    if not wb:  # first sittings of a term: compare with the previous term
        wb = {r["stem"]: r["n"] for r in q("SELECT stem, SUM(n) n FROM word_counts WHERE term=? GROUP BY stem", term - 1)}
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
    series = q(f"""SELECT sitting_id, date, topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=?
                  GROUP BY sitting_id, topic ORDER BY date""", term)
    return {"recent": sits[:latest], "baseline": "earlier sittings of this term" if topic_words(term, f"AND sitting_id NOT IN ({ph})", tuple(recent)) else "previous term",
            "topics": topics, "words": scored[:30], "series": series}


# ------------------------------------------------------------------ topics
@app.get("/api/topic/{topic}")
def api_topic(topic: str, term: int = 15):
    by_faction = q(f"SELECT faction, SUM(words) w, COUNT(*) n FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY faction ORDER BY w DESC", term, topic)
    positions = q(f"SELECT faction, position, COUNT(*) n FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY faction, position", term, topic)
    period = "date" if term == 15 else "substr(date,1,7)"
    over_time = q(f"SELECT {period} period, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? AND topic=? GROUP BY period ORDER BY period", term, topic)
    totals = {r["period"]: r["w"] for r in q(f"SELECT {period} period, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? GROUP BY period", term)}
    for r in over_time:
        r["share"] = r["w"] / (totals.get(r["period"]) or 1)
    speakers = q(f"""SELECT s.person, s.speaker, s.faction, SUM(s.words) w, COUNT(*) n, d.new FROM speeches s
                    LEFT JOIN deputies d ON d.person=s.person AND d.term=s.term
                    WHERE s.kind='member' AND s.role='debate' AND s.term=? AND s.topic=? GROUP BY s.person ORDER BY w DESC LIMIT 15""", term, topic)
    items = q(f"""SELECT agenda, MIN(date) date, COUNT(*) n, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? AND topic=?
                 GROUP BY agenda ORDER BY w DESC LIMIT 12""", term, topic)
    return {"by_faction": by_faction, "positions": positions, "over_time": over_time, "speakers": speakers, "items": items}


# ------------------------------------------------------------------ members
@app.get("/api/deputies")
def api_deputies(term: int = 15):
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
                  "age": THIS_YEAR - pp["birth_year"] if pp.get("birth_year") else None})
        s = sp.get(d["person"], {})
        d.update({"speeches": s.get("speeches", 0), "words": s.get("words", 0), "heat": s.get("heat"),
                  "applause": s.get("applause", 0), "top_topic": top.get(d["person"])})
        v = vs.get(d["person"])
        d["participation"] = v["cast"] / v["votes"] if v and v["votes"] else None
        d["with_faction"] = v["with_faction"] if v else None
        d["other_terms"] = json.loads(d["other_terms"] or "[]")
    return deps


@app.get("/api/deputy/{person}")
def api_deputy(person: str, term: int = 15):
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
    consistency = q("SELECT consistency, COUNT(*) n FROM speeches WHERE person=? AND term=? AND consistency IS NOT NULL GROUP BY consistency", person, term)
    speeches = q(f"""SELECT id, sitting_id, date, agenda, topic, topic_src, position, position_src, role, words, heat, sentiment,
                    sentiment_src, tone, summary, quote, quote_src, quote_ok, vote_cast, vote_motive, consistency, voice, faction, applause,
                    text FROM speeches WHERE kind='member' AND person=? AND term=? AND role IN ('debate','rapporteur')
                    ORDER BY date DESC, seq DESC LIMIT 60""", person, term)
    for sp in speeches:
        sp.update(quote_context(sp.pop("text"), sp["quote"]))
    vstats = q("SELECT * FROM voting_stats WHERE person=? AND term=?", person, term)
    # vote agreement with every other deputy (Par/Pret/Atturas only)
    similar = q("""SELECT b.person, b.name, b.faction, COUNT(*) n, AVG(a.vote=b.vote) agree
                   FROM vote_casts a JOIN vote_casts b ON a.vote_id=b.vote_id AND b.person<>a.person
                   WHERE a.person=? AND a.vote IN ('Par','Pret','Atturas') AND b.vote IN ('Par','Pret','Atturas')
                   GROUP BY b.person HAVING n>=10 ORDER BY agree DESC""", person)
    own = vstats[0]["faction"] if vstats else (rec[0]["faction"])
    outside = [s for s in similar if s["faction"] != own]
    words = q(f"""SELECT text FROM speeches WHERE {DEBATE} AND person=? AND term=?""", person, term)
    pp = q("SELECT * FROM people WHERE person=?", person)
    pp = pp[0] if pp else None
    if pp:
        pp["terms"], pp["periods"] = json.loads(pp["terms"]), json.loads(pp["periods"])
        pp["age"] = THIS_YEAR - pp["birth_year"] if pp["birth_year"] else None
        rank = q("SELECT COUNT(*)+1 r, (SELECT COUNT(*) FROM people WHERE words_per_year IS NOT NULL AND years_loaded>=0.5) n FROM people WHERE years_loaded>=0.5 AND words_per_year>?", pp["words_per_year"] or 0)
        pp["wpy_rank"], pp["wpy_of"] = rank[0]["r"], rank[0]["n"]
    return {"person": pp, "records": rec, "terms": terms, "topics": topics, "timeline": timeline, "positions": positions,
            "consistency": consistency, "speeches": speeches, "voting": vstats[0] if vstats else None,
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
    allw = {r["stem"]: r["n"] for r in q("SELECT stem, SUM(n) n FROM word_counts WHERE term=? GROUP BY stem", term)}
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
@app.get("/api/search")
def api_search(text: str = "", term: str | None = None, faction: str | None = None, topic: str | None = None,
               person: str | None = None, limit: int = Query(40, le=200)):
    term = int(term) if term and term.strip().isdigit() else None  # "" or "all" = every term
    where, args = ["s.kind='member'"], []
    if term:
        where.append("s.term=?"); args.append(term)
    if faction:
        where.append("s.faction=?"); args.append(faction)
    if topic:
        where.append("s.topic=?"); args.append(topic)
    if person:
        where.append("s.person=?"); args.append(person)
    import re

    tokens = re.findall(r"\w+", text)  # FTS5 syntax characters (quotes, colons, brackets) never reach the query
    terms = " ".join(f'"{t}"' + ("*" if len(t) > 3 else "") for t in tokens)
    if tokens:
        rows = q(f"""SELECT s.id, s.date, s.term, s.speaker, s.person, s.faction, s.topic, s.position, s.agenda, s.words, s.sitting_id,
                       s.quote, s.quote_src, snippet(speeches_fts, 0, '[[', ']]', ' … ', 28) snip, bm25(speeches_fts) score
                    FROM speeches_fts JOIN speeches s ON s.rowid=speeches_fts.rowid
                    WHERE speeches_fts MATCH ? AND {' AND '.join(where)} ORDER BY score LIMIT ?""", terms, *args, limit)
        count = q(f"SELECT COUNT(*) n FROM speeches_fts JOIN speeches s ON s.rowid=speeches_fts.rowid WHERE speeches_fts MATCH ? AND {' AND '.join(where)}", terms, *args)[0]["n"]
    else:
        rows = q(f"""SELECT s.id, s.date, s.term, s.speaker, s.person, s.faction, s.topic, s.position, s.agenda, s.words, s.sitting_id,
                       s.quote, s.quote_src, substr(s.text,1,300) snip FROM speeches s WHERE {' AND '.join(where)} AND s.role='debate' ORDER BY s.date DESC, s.seq LIMIT ?""", *args, limit)
        count = len(rows)
    by_term = q(f"""SELECT s.term, COUNT(*) n FROM speeches_fts JOIN speeches s ON s.rowid=speeches_fts.rowid
                   WHERE speeches_fts MATCH ? AND s.kind='member' GROUP BY s.term""", terms) if tokens else []
    return {"count": count, "rows": rows, "by_term": by_term}


@app.get("/api/speech/{sid}")
def api_speech(sid: str):
    r = q("SELECT s.*, t.transcript, t.title FROM speeches s JOIN sittings t ON t.id=s.sitting_id WHERE s.id=?", sid)
    if not r:
        raise HTTPException(404)
    return r[0]


# ------------------------------------------------------------------ static
STATIC = ROOT / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
