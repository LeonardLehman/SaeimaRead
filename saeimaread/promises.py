"""Promise tracker: each party's election programme cut into promises, each promise linked to what was
said and decided in the Saeima afterwards.

    promises   sentences/bullets of the programme that commit to something ("samazināsim…", "ieviest…",
               "iestāsimies par…"), with a topic from the same keyword taxonomy as the speeches
    evidence   the closest passages (local semantic search) from the party's own deputies and from other
               parties in that term, and the bills those debates were about, with the party's vote where
               per-deputy votes are loaded (15th Saeima)
    verdicts   whether a promise was kept is a judgement: it comes from the LLM round trip (export the
               party's promises with this evidence, import the answer), never from the similarity score

Usage:  python -m saeimaread.promises      (needs data/saeima.db, data/index/programmes.json and data/embeddings)
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict

import numpy as np

from .common import ROOT
from .context import FACTION_GROUP
from .label import TOPIC_RE

INDEX = ROOT / "data" / "index"
# commitments: 1st person plural future (-sim), "we will/want/stand for", or a bullet that starts with an infinitive
FUTURE = re.compile(r"(?<![\wāčēģīķļņšūž])[a-zāčēģīķļņšūž]{3,}(?:sim|simies)(?![\wāčēģīķļņšūž])", re.I)
WE = re.compile(r"(?<![\wāčēģīķļņšūž])(?:mēs\s+)?(?:gribam|vēlamies|apņemamies|iestājamies|atbalstām|panāksim|esam par|esam pret|prasām|piedāvājam)(?![\wāčēģīķļņšūž])", re.I)
INFINITIVE = re.compile(r"^(?:ne)?[A-ZĀČĒĢĪĶĻŅŠŪŽa-zāčēģīķļņšūž][a-zāčēģīķļņšūž]{3,}(?:t|ties)(?![\wāčēģīķļņšūž])")
# noun-style programmes: "Ministriju apvienošana…", "…izveide", targets with numbers
ACTION_NOUN = re.compile(r"(?<![\wāčēģīķļņšūž])[a-zāčēģīķļņšūž]{3,}šan(?:a|u|as)(?![\wāčēģīķļņšūž])|(?<![\wāčēģīķļņšūž])(?:izveid|ieviešan|atcelšan|samazinā|palielinā|aizliegum|atbalst|attīstīb)\w*", re.I)
DASH = re.compile(r"\S\s[–—]\s\S")  # "Lielās ostas – pilnīgā valsts kontrolē."
TARGET = re.compile(r"\d+\s?(?:%|€|eiro|procent|miljon)", re.I)
DEBITIVE = re.compile(r"(?<![\wāčēģīķļņšūž])jā[a-zāčēģīķļņšūž]{3,}", re.I)
BULLET = re.compile(r"^\s*(?:[•●▪◦∙·\-–—*]|\d{1,2}[.)])\s*")
SENT = re.compile(r"[^.!?…]+(?:[.!?…]+|$)")


def units(text: str) -> list[str]:
    """Bullets and sentences of a programme."""
    out = []
    for line in text.splitlines():
        line = BULLET.sub("", line).strip()
        if not line:
            continue
        if len(line.split()) <= 45:
            out.append(line)
        else:
            out += [m.group(0).strip() for m in SENT.finditer(line) if m.group(0).strip()]
    return out


def is_promise(u: str) -> bool:
    words = u.split()
    if not 4 <= len(words) <= 80:
        return False
    letters = [c for c in u if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        return False  # a heading
    return bool(FUTURE.search(u) or WE.search(u) or INFINITIVE.match(u) or DEBITIVE.search(u)
                or (len(words) <= 40 and (ACTION_NOUN.search(u) or TARGET.search(u)))
                or (5 <= len(words) <= 40 and DASH.search(u) and not u.startswith("A. p.")))


def topic_of(u: str) -> str:
    sc = Counter({k: len(r.findall(u)) for k, r in TOPIC_RE.items()})
    best, n = sc.most_common(1)[0]
    return best if n else "other"


def extract(programmes: list[dict]) -> list[dict]:
    out = []
    for p in programmes:
        n = 0
        found = []
        for u in units(p["text"]):
            sents = [m.group(0).strip() for m in SENT.finditer(u) if m.group(0).strip()]
            each = [x for x in sents if is_promise(x)]
            found += each if len(each) >= 2 else [u] if is_promise(u) else []
        for u in found:
            u = u.rstrip(";,")
            n += 1
            out.append({"id": f"{p['term']}-{re.sub(r'[^A-Za-z]', '', p['code']).lower() or 'x'}-{n:03d}",
                        "term": p["term"], "code": p["code"], "list": p["list"], "year": p["year"],
                        "text": u, "topic": topic_of(u), "source": p["url"]})
    return out


def factions_of(code: str) -> list[str]:
    return FACTION_GROUP.get(code, [code])


def evidence(promises: list[dict], db=ROOT / "data" / "saeima.db") -> None:
    """Attach the closest debate passages and the bills they were about to each promise (in place)."""
    from .embed import Index, embed_texts

    idx = Index()
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    meta = {r[0]: r[1:] for r in con.execute(
        "SELECT id, term, faction, speaker, date, bill, agenda, text FROM speeches WHERE kind='member' AND role!='procedural'")}
    # the party's vote on each bill: its majority position in most of the votes linked to the debate
    party_vote: dict[tuple, str] = {}
    for bill, faction, vote, _ in con.execute("""
            SELECT s.bill, p.faction, p.majority, COUNT(*) FROM (SELECT DISTINCT bill, vote_id FROM speeches WHERE bill IS NOT NULL) s
            JOIN votes v ON v.id=s.vote_id JOIN party_votes p ON p.nr=v.nr
            WHERE p.majority IS NOT NULL GROUP BY s.bill, p.faction, p.majority ORDER BY 4"""):
        party_vote[(bill, faction)] = vote  # ascending count, so the majority is written last
    bill_titles = {(r[0], r[1]): r[2] for r in con.execute("SELECT term, bill, title FROM bills")}
    con.close()
    by_term: dict[int, set] = defaultdict(set)
    by_term_faction: dict[tuple, set] = defaultdict(set)
    for sid, (term, faction, *_rest) in meta.items():
        by_term[term].add(sid)
        by_term_faction[(term, faction)].add(sid)
    vecs = embed_texts([p["text"] for p in promises])
    for p, qv in zip(promises, vecs):
        own_f = factions_of(p["code"])
        own = set().union(*(by_term_faction[(p["term"], f)] for f in own_f))
        others = by_term[p["term"]] - own

        def hits(allowed, k):
            out = []
            for h in idx.search(qv, allowed=allowed, k=k):
                if h["speech"] not in meta:
                    continue  # the index is older than the database (e.g. a transcript was replaced)
                term, faction, speaker, date, bill, agenda, text = meta[h["speech"]]
                out.append({**h, "faction": faction, "speaker": speaker, "date": date, "bill": bill,
                            "agenda": agenda, "passage": text[h["start"]:h["end"]][:600]})
            return out

        p["own"] = hits(own, 6)
        p["others"] = hits(others, 4)
        # bills whose debates came closest to the promise, with the party's vote where known
        bills: dict[str, float] = {}
        for h in hits(by_term[p["term"]], 30):
            if h["bill"]:
                bills[h["bill"]] = max(bills.get(h["bill"], 0), h["score"])
        p["bills"] = [{"bill": b, "title": bill_titles.get((p["term"], b)), "score": round(s, 4),
                       "party_vote": next((party_vote[(b, f)] for f in own_f if (b, f) in party_vote), None)}
                      for b, s in sorted(bills.items(), key=lambda x: -x[1])[:5]]
        best = p["own"][0]["score"] if p["own"] else 0
        # calibrated by reading samples: ≥0.70 is usually about the same thing, 0.60–0.70 the same area
        p["match"] = "strong" if best >= 0.70 else "some" if best >= 0.60 else "none"


def main() -> None:
    progs = json.loads((INDEX / "programmes.json").read_text(encoding="utf-8"))
    promises = extract(progs)
    evidence(promises)
    (INDEX / "promises.json").write_text(json.dumps(promises, ensure_ascii=False), encoding="utf-8")
    c = Counter((p["term"], p["match"]) for p in promises)
    print(f"promises: {len(promises)} from {len(progs)} programmes; debate matches {dict(sorted(c.items()))}")


if __name__ == "__main__":
    main()
