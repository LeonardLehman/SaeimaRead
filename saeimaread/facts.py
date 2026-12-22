"""Fact-check statistics: the claims the AI answers checked in the debates on bills, counted per speaker.

Only debates somebody analysed with an AI are in it, so this is a sample, not everything a deputy said."""
from __future__ import annotations

from collections import defaultdict

from . import llm

VERDICTS = ("supported", "disputed", "false", "unverifiable")
_cache: dict[int, tuple] = {}


def count(claims) -> dict:
    c = dict.fromkeys(VERDICTS, 0)
    for x in claims:
        c[x["verdict"]] += 1
    return {"n": sum(c.values()), **c}


def _files(term: int) -> dict[str, list]:
    store = llm.STORE / "bill"
    dirs = [d for d in sorted(store.glob(f"{term}-*")) if d.is_dir()] if store.is_dir() else []
    return {d.name: sorted((f.name, f.stat().st_mtime_ns) for f in d.glob("*.json")) for d in dirs}


def checked(term: int, q) -> dict:
    """{"claims": every checked claim of the term with who said it, "speeches": the ids of the speeches read, "bills": …}.

    A bill several AIs answered counts once, by its newest answer with fact-checks: adding the answers up would
    count the same statement twice. `q` runs a query on the app's database."""
    files = _files(term)
    sign = (repr(files), q("SELECT value FROM meta WHERE key='built'"))
    if term in _cache and _cache[term][0] == sign:
        return _cache[term][1]
    per_bill = []
    for key in files:
        got = llm.answers("bill", key)
        ans = next((a for a in got if any(s.get("claims") for s in a.get("speeches") or [])), None)
        if ans:
            per_bill.append(ans)
    who = {r["id"]: r for r in q("SELECT id, person, speaker, faction, date, bill, role FROM speeches WHERE term=? AND kind='member'", term)}
    claims, speeches = [], set()
    # two answers can hold the same speech (it was linked to another bill before): the answer on its own bill counts
    read = [(a, s) for a in per_bill for s in a["speeches"] if s.get("id") in who]  # not the chair or a guest
    for own in (True, False):
        for a, s in read:
            r = who[s["id"]]
            if s["id"] in speeches or own and r["bill"] != a.get("bill"):
                continue
            src = {x["id"]: x for x in a.get("sources") or []}
            speeches.add(s["id"])
            for c in s.get("claims") or []:
                claims.append({"speech": s["id"], "person": r["person"], "speaker": r["speaker"], "faction": r["faction"] or "IND", "date": r["date"],
                               "bill": r["bill"] or a.get("bill"), "claim": c["claim"], "verdict": c["verdict"], "explanation": c["explanation"],
                               "refs": c["sources"], "sources": [src[x] for x in c["sources"] if x in src], "model": a.get("model")})
    claims.sort(key=lambda c: c["date"], reverse=True)
    out = {"claims": claims, "speeches": speeches, "bills": len(per_bill), "who": who}
    _cache[term] = (sign, out)
    return out


def by_person(term: int, q) -> dict[str, dict]:
    per = defaultdict(list)
    for c in checked(term, q)["claims"]:
        per[c["person"]].append(c)
    return {p: count(cs) for p, cs in per.items()}


def of(term: int, q, field: str, value: str) -> dict:
    """The fact-checks of one deputy (field "person") or one party on the day of the speech (field "faction")."""
    d = checked(term, q)
    mine = [c for c in d["claims"] if c[field] == value]
    read = sum(1 for s in d["speeches"] if (d["who"][s][field] or "IND") == value and d["who"][s]["role"] == "debate")
    total = q(f"SELECT COUNT(*) n FROM speeches WHERE kind='member' AND role='debate' AND term=? AND COALESCE({field}, 'IND')=?", term, value)[0]["n"]
    return {"counts": count(mine), "claims": mine, "read": read, "speeches": total, "bills": d["bills"], "all": count(d["claims"])}
