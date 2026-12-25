"""What became of a bill, and what a vote was about, worked out from Titania's own words.

A bill's agenda items carry a stage: 1 = sending it to a committee, 2, 3, 4 = first, second, third reading, 5 = the
President has sent the law back, 6 = the Saeima votes on it again. "Pieņemts" is the result of a reading that is not
the last one, "Likums" of the one that made it law (the second for an urgent bill).
"""
from __future__ import annotations

import re

RESULT = re.compile(r"^par (\d*), pret (\d*)(?:, atturas (\d*))?\s*")


def totals(result: str | None) -> tuple[int, int, int] | None:
    m = RESULT.match(result or "")
    return (int(m[1] or 0), int(m[2] or 0), int(m[3] or 0)) if m else None


def bill_state(kind: str, events: list[dict]) -> dict:
    """{"state", "reading", "date"} of a bill, draft decision or request after all its sittings (oldest first).

    law · returned (by the President) · passed (reading n) · committee · rejected (in reading n; 0 = not even sent to a
    committee) · withdrawn · dropped · adopted · dealt · none. Being taken off an agenda or moved to another day
    changes nothing about how far a bill has come."""
    out = {"state": "none", "reading": None, "date": None}
    for e in events:
        word, stage = RESULT.sub("", e.get("result") or "").strip(), int(e.get("stage") or 0)
        reading = stage - 1 if kind == "bill" and 1 <= stage <= 4 else None
        if word == "Likums":
            new = ("law", None)
        elif word == "Noraidīts":
            new = ("rejected", reading)
        elif word in ("Pieņemts", "Paziņojums"):
            new = ("passed", reading or None) if kind == "bill" else ("adopted", None)
        elif word in ("Nod. kom.", "Nodots komisijai", "Nodots Pieprasījumu komisijai"):
            # voted on in a reading and sent to the committee: it passed that reading
            new = ("returned", None) if stage == 5 else ("passed", reading) if reading and totals(e["result"]) else ("committee", None)
        elif word == "Atsaukts":
            new = ("withdrawn", None)
        elif word == "Nav izskatāms":
            new = ("dropped", None)
        elif word in ("Izskatīts", "Atbildēts"):
            new = ("dealt", None)
        else:
            continue
        out = {"state": new[0], "reading": new[1], "date": e.get("date")}
    return out


def open_state(state: str) -> bool:
    """Still on its way: neither law nor turned down."""
    return state in ("none", "committee", "passed", "returned")


PROPOSAL = re.compile(r"^(?:par\s+)?(?:\d+\.\s*)?priekšlikum", re.I)
URGENT = re.compile(r"atzīšanu par steidzam|steidzamības", re.I)
AGENDA = re.compile(r"darba kārtīb(?:ā|as|u)\b", re.I)
ORDER = re.compile(r"klātbūtnes reģistrācij|kvoruma pārbaud|pārtraukum|sēdes turpināšan|runas laik|debašu laik|debašu pārtraukšan|balsojuma rezultāt"
                   r"|priekšlikumu iesniegšanas termiņ|atbildīgās komisijas maiņ", re.I)
READING = re.compile(r"(\d)\.\s*lasījum\w*(?:,\s*steidzam\w*)?\s*$", re.I)


def vote_kind(motive: str | None) -> tuple[str, int | None]:
    """What a vote decided, and in which reading: reading · proposal (one amendment) · referral (to a committee) ·
    decision (appointments, confidence, statements) · procedure (agenda, urgency, breaks)."""
    m = (motive or "").strip()
    if URGENT.search(m) or AGENDA.search(m) or ORDER.search(m):
        return "procedure", None
    r = READING.search(m)
    if PROPOSAL.search(m):
        return "proposal", int(r[1]) if r else None
    if r:
        return "reading", int(r[1])
    if "otrreizēja caurlūkošana" in m:
        return "reading", None
    return ("referral" if re.search(r"\bnodošan", m, re.I) else "decision"), None


def passed(v: dict) -> bool:
    """More votes for than against and abstained together. Titania's own result says the same in all but 2 of the
    12,776 votes that carry one."""
    return v["par"] > v["pret"] + v["atturas"]
