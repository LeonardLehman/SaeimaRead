"""What each party does in the Saeima: seats, share of the debate, bills handed in, votes. For the Parties tab.

Every function takes `q`, which runs a query on the app's database."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from . import facts
from .parse import OTHER_NAMES, fold

DEBATE = "kind='member' AND role='debate'"
_cache: dict[tuple, dict] = {}


def members(term: int, q) -> dict[str, dict]:
    """person → {name, faction, current, new}. The faction is the deputy's (latest) one; in finished terms the one they
    voted with most, because the Saeima's lists show only where they ended up."""
    voted = {r["person"]: r["faction"] or "IND" for r in q("SELECT person, faction FROM voting_stats WHERE term=?", term)}
    now = q("SELECT COUNT(*) n FROM deputies WHERE term=? AND status='current'", term)[0]["n"] > 0
    return {r["person"]: {"person": r["person"], "name": r["name"], "new": r["new"], "current": r["status"] == "current" or not now,
                          "faction": (r["faction"] if now else voted.get(r["person"]) or r["faction"]) or "IND"}
            for r in q("SELECT person, name, faction, status, new FROM deputies WHERE term=?", term)}


def voting(term: int, q) -> dict:
    """Party lines of the term's votes: cohesion, agreement between parties, average number of members at a vote."""
    key = ("voting", term, repr(q("SELECT value FROM meta WHERE key='built'")))
    if key in _cache:
        return _cache[key]
    line, coh, size = defaultdict(dict), defaultdict(lambda: [0, 0, 0]), Counter()
    nrs = set()
    for r in q("""SELECT p.nr, p.faction, p.par, p.pret, p.atturas, p.other, p.majority FROM party_votes p JOIN votes v ON v.nr=p.nr
                  WHERE v.term=? AND v.par+v.pret+v.atturas>0""", term):
        f = r["faction"] or "IND"
        nrs.add(r["nr"])
        size[f] += r["par"] + r["pret"] + r["atturas"] + r["other"]
        if r["majority"] and f != "IND":
            line[r["nr"]][f] = r["majority"]
            c = coh[f]
            c[0] += 1
            c[1] += r["par"] + r["pret"] + r["atturas"]
            c[2] += {"Par": r["par"], "Pret": r["pret"], "Atturas": r["atturas"]}[r["majority"]]
    pairs = defaultdict(lambda: [0, 0])
    for d in line.values():
        for a in d:
            for b in d:
                if a != b:
                    pairs[(a, b)][0] += 1
                    pairs[(a, b)][1] += d[a] == d[b]
    part = {r["f"]: r["c"] / r["v"] for r in q("""SELECT COALESCE(NULLIF(faction,''),'IND') f, SUM("cast") c, SUM(votes) v
                                                 FROM voting_stats WHERE term=? GROUP BY 1""", term) if r["v"]}
    out = {"votes": len(nrs), "size": {f: n / len(nrs) for f, n in size.items()}, "cast": part,
           "cohesion": {f: c[2] / c[1] for f, c in coh.items() if c[1]},
           "agree": {a: sorted(({"faction": b, "n": n, "agree": k / n} for (x, b), (n, k) in pairs.items() if x == a), key=lambda r: -r["agree"])
                     for a in coh}}
    for k in [k for k in _cache if k[:2] == key[:2]]:
        del _cache[k]
    _cache[key] = out
    return out


def outcome(kind: str, result: str | None) -> str:
    """passed / rejected / open: from the last result of a bill or draft decision in the sittings."""
    word = re.sub(r"^par \d*, pret \d*(?:, atturas \d*)?\s*", "", result or "").strip()
    if word == "Noraidīts":
        return "rejected"
    # a bill is "Pieņemts" after each reading, "Likums" only at the end; a decision needs one vote
    return "passed" if word == "Likums" or kind != "bill" and word in ("Paziņojums", "Pieņemts") else "open"


def submitted(term: int, q, who: dict[str, dict]) -> dict[str, list[dict]]:
    """party → the bills its members handed in. `own`: more than half of the signatures are the party's."""
    by_name = {fold(m["name"]): m["faction"] for m in who.values()}
    for a, b in OTHER_NAMES.get(term, {}).items():
        for x, y in ((a, b), (b, a)):
            if fold(x) in by_name:
                by_name.setdefault(fold(y), by_name[fold(x)])
    out = defaultdict(list)
    for b in q("SELECT bill, title, kind, submitter, events, last_date, speeches FROM bills WHERE term=? AND submitter LIKE 'Deput%' ORDER BY last_date DESC, bill", term):
        names = re.sub(r"^Deput\w+\s+", "", b.pop("submitter")).split(",")
        signed = Counter(f for f in (by_name.get(fold(n.strip())) for n in names) if f)
        result = next((e["result"] for e in reversed(json.loads(b.pop("events") or "[]")) if e["result"]), None)
        for f, n in signed.items():
            out[f].append({**b, "last_result": result, "outcome": outcome(b["kind"], result), "own": n * 2 > sum(signed.values()),
                           "signed": n, "with": [x for x, _ in signed.most_common() if x != f]})
    return out


def _confidence(term: int, q) -> dict | None:
    v = q("""SELECT nr, time FROM votes WHERE term=? AND par+pret+atturas>0
             AND (motive LIKE 'Uzticības izteikšan_ Ministru kabinetam%' OR motive LIKE 'Par uzticības izteikšan_ Ministru kabinetam%')
             ORDER BY time DESC LIMIT 1""", term)
    if not v:
        return None
    return {**v[0], "by": {r["faction"] or "IND": {k: r[k] for k in ("par", "pret", "atturas", "other")}
                           for r in q("SELECT * FROM party_votes WHERE nr=?", v[0]["nr"])}}


def with_page(q) -> dict[int, set[str]]:
    """term → the parties overview() lists, without its figures. A speech can carry a name no party of the term has:
    one of the 13th Saeima is under VL–TB/LNNK, which had become NA by then. A term without votes or members is left out."""
    out = defaultdict(set)
    for r in q("""SELECT v.term, COALESCE(NULLIF(p.faction,''),'IND') f FROM party_votes p JOIN votes v ON v.nr=p.nr
                  WHERE v.par+v.pret+v.atturas>0 GROUP BY 1, 2"""):
        out[r["term"]].add(r["f"])
    now = defaultdict(set)
    for r in q("SELECT DISTINCT term, faction FROM deputies WHERE status='current'"):
        now[r["term"]].add(r["faction"] or "IND")
    return {**out, **now}


def overview(term: int, q) -> dict:
    who = members(term, q)
    v, subs = voting(term, q), submitted(term, q, who)
    said = {r["faction"]: r for r in q(f"""SELECT COALESCE(faction,'IND') faction, COUNT(*) speeches, SUM(words) words FROM speeches
                                           WHERE {DEBATE} AND term=? GROUP BY 1""", term)}
    spoke = {r["person"] for r in q(f"SELECT DISTINCT person FROM speeches WHERE {DEBATE} AND term=?", term)}
    now = q("SELECT COUNT(*) n FROM deputies WHERE term=? AND status='current'", term)[0]["n"] > 0
    here = Counter(m["faction"] for m in who.values() if m["current"])
    seats = dict(here) if now or not v["size"] else v["size"]  # a finished term: the average number at its votes
    all_seats, all_words = sum(seats.values()) or 1, sum(r["words"] for r in said.values()) or 1
    check = defaultdict(list)
    for c in facts.checked(term, q)["claims"]:
        check[c["faction"]].append(c)
    conf = _confidence(term, q)
    rows = []
    for f in seats:
        mine = [m for m in who.values() if m["faction"] == f and m["current"]]
        s, bills = said.get(f, {}), [b for b in subs.get(f, []) if b["own"]]
        rows.append({"faction": f, "seats": seats[f], "seat_share": seats[f] / all_seats, "members": len(mine), "new": sum(1 for m in mine if m["new"]),
                     "speeches": s.get("speeches", 0), "words": s.get("words", 0), "word_share": s.get("words", 0) / all_words,
                     "spoke": sum(1 for m in mine if m["person"] in spoke), "cast": v["cast"].get(f), "cohesion": v["cohesion"].get(f),
                     "bills": len(bills), "passed": sum(1 for b in bills if b["outcome"] == "passed"),
                     "cosigned": len(subs.get(f, [])) - len(bills), "facts": facts.count(check[f]), "confidence": conf and conf["by"].get(f)})
    rows.sort(key=lambda r: (r["faction"] == "IND", -r["seats"]))
    return {"parties": rows, "seats_now": now, "votes": v["votes"], "confidence": conf and {"nr": conf["nr"], "time": conf["time"]},
            "facts": {"bills": facts.checked(term, q)["bills"], "all": facts.count(facts.checked(term, q)["claims"])}}


def detail(term: int, party: str, q) -> dict | None:
    top = overview(term, q)
    row = next((r for r in top["parties"] if r["faction"] == party), None)
    if not row:
        return None
    who, mine = members(term, q), f"{DEBATE} AND term=? AND COALESCE(faction,'IND')=?"
    period = "date" if term == max(r["term"] for r in q("SELECT DISTINCT term FROM sittings")) else "substr(date,1,7)"
    over = {r["p"]: r for r in q(f"SELECT {period} p, SUM(words) w, COUNT(*) n FROM speeches WHERE {mine} GROUP BY 1", term, party)}
    talk = {r["person"]: r for r in q(f"SELECT person, MAX(speaker) speaker, SUM(words) words, COUNT(*) speeches FROM speeches WHERE {mine} GROUP BY person", term, party)}
    # one row per bill; a bill whose debate was linked has its own page, other items go by their agenda text
    items = q(f"""SELECT MAX(agenda) agenda, bill, COUNT(*) n, SUM(words) w, MAX(date) date, SUM(position='support') sup, SUM(position='oppose') opp
                  FROM speeches WHERE {mine} GROUP BY COALESCE(bill, agenda) ORDER BY w DESC LIMIT 12""", term, party)
    code = "" if party == "IND" else party
    main = {}  # what most of the words on an item were about
    for r in q(f"SELECT COALESCE(bill, agenda) item, topic FROM speeches WHERE {mine} GROUP BY 1, 2 ORDER BY SUM(words) DESC", term, party):
        main.setdefault(r["item"], r["topic"])
    for i in items:
        i["topic"] = main.get(i["bill"] or i["agenda"])
        t = q("SELECT title FROM bills WHERE term=? AND bill=?", term, i["bill"]) if i["bill"] else []
        i["title"] = t[0]["title"] if t else i["agenda"]
        i["vote"] = (q("""SELECT v.nr, v.time, p.par, p.pret, p.atturas, p.majority FROM votes v JOIN party_votes p ON p.nr=v.nr AND p.faction=?
                          WHERE v.term=? AND v.doc_nr=? AND v.par+v.pret+v.atturas>0 ORDER BY v.time DESC LIMIT 1""", code, term, i["bill"]) or [None])[0] if i["bill"] else None
    rebels = q("""SELECT r.person, w.name, COUNT(*) n, s."cast" of FROM rebels r JOIN voters w ON w.person=r.person
                  LEFT JOIN voting_stats s ON s.person=r.person AND s.term=r.term
                  WHERE r.term=? AND r.faction=? GROUP BY r.person ORDER BY n DESC LIMIT 8""", term, party)
    check = facts.of(term, q, "faction", party)
    per = defaultdict(list)
    for c in check.pop("claims"):
        per[c["person"]].append(c)
    check["people"] = sorted(({"person": p, "name": cs[0]["speaker"], **facts.count(cs)} for p, cs in per.items()), key=lambda x: -x["n"])
    v = voting(term, q)
    return {**row, "votes": v["votes"], "seats_now": top["seats_now"], "confidence_vote": top["confidence"],
            "all": [r["faction"] for r in top["parties"]],
            "topics": q(f"SELECT topic, SUM(words) w, COUNT(*) n FROM speeches WHERE {mine} GROUP BY topic ORDER BY w DESC", term, party),
            "topics_all": {r["topic"]: r["w"] for r in q(f"SELECT topic, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? GROUP BY topic", term)},
            "timeline": [{"period": r["p"], "w": over.get(r["p"], {}).get("w", 0), "n": over.get(r["p"], {}).get("n", 0), "share": over.get(r["p"], {}).get("w", 0) / (r["w"] or 1)}
                         for r in q(f"SELECT {period} p, SUM(words) w FROM speeches WHERE {DEBATE} AND term=? GROUP BY 1 ORDER BY 1", term)],
            "speakers": sorted(({**r, "new": who.get(p, {}).get("new")} for p, r in talk.items()), key=lambda r: -r["words"])[:12],
            "silent": sorted((m for m in who.values() if m["faction"] == party and m["current"] and m["person"] not in talk), key=lambda m: fold(m["name"])),
            "items": items, "submitted": submitted(term, q, who).get(party, []), "agree": v["agree"].get(party, []), "rebels": rebels, "facts": check}
