"""The feed of the AI research tab: what the AIs looked into last, newest first.

One entry per subject (a bill, a party's promises, a question), dated by its newest answer; the earlier answers
about the same subject are listed in it, so asking three AIs about one bill does not fill the page three times."""
from __future__ import annotations

from collections import Counter

from . import llm


def _entry(a: dict) -> dict:
    """What the feed shows of one answer: enough to decide whether to open it."""
    kind = a["kind"]
    e = {"kind": kind, "key": a.get("_key"), "id": a["_id"], "term": a.get("term"), "at": a.get("_imported") or "", "model": a.get("model"),
         "effort": a.get("_effort"), "source": a["_source"], "lang": a["_lang"], "sources": len(a.get("sources") or []), "earlier": []}
    if kind == "bill":
        claims = [c for s in a.get("speeches") or [] for c in s.get("claims") or []]
        e |= {"bill": a.get("bill"), "text": (a.get("summary") or a.get("outcome") or {}).get("text") or "",
              "claims": {"n": len(claims), **{v: sum(c.get("verdict") == v for c in claims) for v in sorted(llm.VERDICTS)}}}
    elif kind == "promises":
        e |= {"party": a.get("party"), "status": Counter(p["status"] for p in a.get("promises") or [])}
    else:
        e |= {"question": a.get("question"), "text": a.get("short") or "", "answered": a.get("answered"), "passages": len(a.get("read") or [])}
    return e


def feed(q) -> list[dict]:
    """q: runs a query on the database and gives its rows as dicts."""
    out: dict[tuple, dict] = {}
    for a in llm.everything():  # newest first
        if a.get("kind") not in ("bill", "promises", "archive"):
            continue
        first = out.get((a["kind"], a.get("_key")))
        if first:
            first["earlier"].append({"at": a.get("_imported") or "", "model": a.get("model"), "effort": a.get("_effort"), "source": a["_source"]})
        else:
            out[a["kind"], a.get("_key")] = _entry(a)
    for e in out.values():
        if e["kind"] != "bill":
            continue
        row = q("SELECT title, kind, last_date FROM bills WHERE term=? AND bill=?", e["term"], e["bill"])
        e |= {"title": None, "bill_kind": None, "last_date": None}  # a bill can leave the database when a sitting is read anew
        if row:
            e |= {"title": row[0]["title"], "bill_kind": row[0]["kind"], "last_date": row[0]["last_date"]}
        topic = q("""SELECT topic FROM speeches WHERE term=? AND bill=? AND kind='member' AND topic IS NOT NULL AND topic<>'other'
                     GROUP BY topic ORDER BY SUM(words) DESC LIMIT 1""", e["term"], e["bill"])
        e["topic"] = topic[0]["topic"] if topic else None
    return list(out.values())
