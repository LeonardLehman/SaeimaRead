"""Which bill a speech is about.

A transcript names the bill on the floor by its title, and several bills often share one: "Grozījumi likumā
“Par iedzīvotāju ienākuma nodokli”" can be on the same agenda two or three times. So a sitting is cut into
segments (one bill on the floor at a time), and a title that fits several bills is settled by, in this order:

    number     the chair read the number: "… (Nr. 115/Lp15)"
    votes      the result read out equals the result of one of them on the agenda (par 83, pret 6, atturas 0)
    joint      a bill and the committee's alternative to it, debated together: the alternative
    stage      a motion to change the agenda, a referral to committee, a first, second or third reading
    submitter  the chair said who submitted it
    continued  the debate goes on after a break
    only       the one number the chair read for this title anywhere in the sitting
    order      none of these: the next one in agenda order
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .parse import RULE39, VOTE_RESULT, fold

NUMBER = re.compile(r"^\d+/[A-Za-z]+\d+$")
# agenda motions: "Par likumprojekta TITLE (78/Lp15), nodošana komisijām iekļaušanu Saeimas sēdes darba kārtībā"
MOTION = re.compile(r"^Par (?:likumprojekta|lēmuma projekta|likuma|pieprasījuma|jautājuma)\s+(.*?)\s*\(\d+/[A-Za-z]+\d+\)")
TOTALS = re.compile(r"par (\d+), pret (\d*), atturas (\d*)")
READ = re.compile(r"\((?:Nr\.\s*)?(\d+/[A-Za-z]+\d+)\)")
NEW_ITEM = re.compile(r"nākam|darba kārtībā\s*[–-]|prezidijs (?:ierosina|rosina)|lūdz |rosina ", re.I)
AGENDA_CHANGE = re.compile(r"(?:grozīt|grozījum\w*|izmaiņas)[^.]{0,80}darba kārtīb|iekļaut|izslēgt no|pārcelt", re.I)
READING = [(2, re.compile(r"pirm(?:ais|ajā|ajam|o) lasījum", re.I)), (3, re.compile(r"otr(?:ais|ajā|ajam|o)\b[^.]{0,20} lasījum", re.I)),
           (4, re.compile(r"treš(?:ais|ajā|ajam|o) lasījum", re.I))]


def norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", fold(RULE39.sub(" ", re.sub(r"\(Saeimas kārtības ruļļa 39\.\s?p\. kārtībā\)", " ", t or "")))).strip()


def item_title(it: dict) -> str:
    m = MOTION.match(it["title"]) if it.get("motion") else None
    return m.group(1) if m else it["title"]


def candidates(title: str, items: list[dict]) -> list[dict]:
    """The agenda items a transcript title can mean: those with exactly this title, else those closest to it."""
    n = norm(title)
    if not n:
        return []
    scored = []
    for it in items:
        m = norm(item_title(it))
        if m == n:
            s = 1.0
        elif len(m) > 15 and (m in n or n in m):
            s = 0.95
        else:
            sm = SequenceMatcher(None, n, m)
            s = sm.ratio() if sm.real_quick_ratio() >= 0.88 and sm.quick_ratio() >= 0.88 else 0.0
        scored.append((s, it))
    top = max((s for s, _ in scored), default=0.0)
    return [it for s, it in scored if s == top] if top >= 0.88 else []


def match_bill(title: str, items: list[dict]) -> str | None:
    """The bill number of a title on its own (the first one, when several bills share it)."""
    c = candidates(title, items)
    return c[0]["bill"] if c else None


def _squash(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def _title_at(text: str, title: str) -> int:
    """Where the chair last says the title (its own closing quotes may differ), or -1."""
    return text.rfind(_squash(title).rstrip("”“\" "))


def _votes(text: str) -> list[tuple[int, int, int, int]]:
    num = lambda x: 0 if x in (None, "nav") else int(x)
    return [(m.start(), int(m.group("par")), num(m.group("pret")), num(m.group("att"))) for m in VOTE_RESULT.finditer(text)]


def segments(turns: list[dict]) -> list[dict]:
    """Stretches of a sitting with one bill on the floor. A turn: kind, agenda, doc_nr, text."""
    out: list[dict] = []
    for i, t in enumerate(turns):
        key = norm(t["agenda"])
        text = _squash(t["text"]) if t["kind"] == "chair" else ""
        at = _title_at(text, t["agenda"] or "") if text else -1
        nr = t["doc_nr"] if NUMBER.match(t["doc_nr"] or "") else None
        seg = out[-1] if out else None
        opens = at >= 0 and bool(NEW_ITEM.search(text[max(0, at - 220):at]))
        if not seg or seg["key"] != key or (nr and seg["nr"] and nr != seg["nr"]) or (opens and not (nr and nr == seg["nr"])):
            if seg and text:  # the chair closes one item and opens the next in the same turn
                seg["votes"] += [v[1:] for v in _votes(text[:at] if at >= 0 else text)]
                text = text[at:] if at >= 0 else ""
            seg = {"key": key, "title": t["agenda"], "nr": None, "turns": [], "votes": [], "open": "", "fresh": opens,
                   "chair": ""}
            if at >= 0:
                full = _squash(t["text"])
                seg["open"], seg["after"] = full[max(0, at - 260):at], full[at:at + 420]
            out.append(seg)
        seg["turns"].append(i)
        seg["nr"] = seg["nr"] or nr
        if text:
            seg["votes"] += [v[1:] for v in _votes(text)]
            seg["chair"] += " " + text
    return out


def stage_of(seg: dict) -> str | int | None:
    """What was being done with the bill: "motion", 1 (referral), 2-4 (readings)."""
    before, after = seg["open"], seg.get("after", "")
    tail = after.split(".")[0] + "." + ".".join(after.split(".")[1:3])
    for n, rx in READING:
        if rx.search(tail):
            return n
    if re.search(r"\bnodo(?:t|šanu)\b", tail + before[-80:]):
        return 1
    if AGENDA_CHANGE.search(before + " " + after[:160]):
        return "motion"
    return None


def _stage(it: dict) -> str | int | None:
    return "motion" if it.get("motion") else int(it["stage"]) if str(it.get("stage") or "").isdigit() else None


def _totals(it: dict) -> tuple | None:
    m = TOTALS.search(it.get("result") or "")
    return tuple(int(x or 0) for x in m.groups()) if m else None


def _submitter(before: str, items: list[dict]) -> str | None:
    """The bill whose submitter the chair names ("deputātu Pavļuta, Pleša … iesniegto likumprojektu")."""
    said = fold(before)
    score: dict[str, float] = {}
    for it in items:
        words = {w[:6] for w in re.findall(r"[a-z]{4,}", fold(it.get("submitter") or "").replace("deputati", ""))}
        if words:
            score[it["bill"]] = max(score.get(it["bill"], 0), sum(w in said for w in words) / len(words))
    best = sorted(score.items(), key=lambda x: -x[1])
    return best[0][0] if best and best[0][1] >= 0.4 and (len(best) == 1 or best[0][1] - best[1][1] >= 0.2) else None


def link_sitting(turns: list[dict], pools: list[list[dict]], titles: dict[str, set] | None = None,
                 use_numbers: bool = True) -> list[tuple[str | None, str | None]]:
    """(bill, how it was settled) for every turn. pools: the sitting's own agenda first, then fallbacks;
    titles: every title a bill number had on any agenda of the term."""
    titles = titles or {}
    segs = segments(turns)
    cands: dict[tuple, list[dict]] = {}
    for s in segs:
        # bills left over from the previous Saeima are announced as such ("Saeimas kārtības ruļļa 39. pants")
        old = "ruļļa 39" in s["open"] + s.get("after", "") if s["open"] else None
        s["find"] = (s["key"], old)
        if s["find"] not in cands:
            some = lambda items: [it for it in items if old is None or ("ruļļa 39" in it["title"]) == old]
            cands[s["find"]] = next((c for p in pools for c in (candidates(s["title"], some(p)), candidates(s["title"], p)) if c), [])
    said = {n for t in turns if t["kind"] == "chair" for n in READ.findall(t["text"])} if use_numbers else set()
    last: dict[str, str] = {}
    used: dict[str, set] = {}
    prev = None
    out: list[tuple[str | None, str | None]] = []
    for s in segs:
        cs = cands[s["find"]]
        bills = list(dict.fromkeys(c["bill"] for c in cs))
        nr = s["nr"] if use_numbers else None
        if nr and (nr in bills or not bills or s["key"] in titles.get(nr, ())):
            bill, how = nr, "number"
        elif not bills:
            bill = how = None
        elif len(bills) == 1:
            # a number typed into the transcript is occasionally wrong, so the title decides
            bill, how = bills[0], "title"
        else:
            bill, how = _settle(s, cs, said, prev, last, used.setdefault(s["key"], set()))
        if bill:
            last[s["key"]] = bill
        s["bill"] = bill
        prev = s
        out += [(bill, how)] * len(s["turns"])
    return out


def _settle(s: dict, cs: list[dict], said: set, prev: dict | None, last: dict, used: set) -> tuple[str, str]:
    """One bill out of several with the same title."""
    names = lambda items: list(dict.fromkeys(c["bill"] for c in items))
    if "alternatīv" in s["open"]:
        both = [c for c in cs if _stage(c) == 2] or cs
        return (names([c for c in both if _totals(c) in s["votes"]]) or names(both))[-1], "joint"
    voted = [c for c in cs if _totals(c) and _totals(c) in s["votes"]]
    if len(names(voted)) == 1:
        return voted[0]["bill"], "votes"
    left = voted or cs
    stage = stage_of(s)
    # a motion whose recorded result is not among the votes read out is another motion
    same = [c for c in left if _stage(c) == stage and not (s["votes"] and stage == "motion" and _totals(c) and c not in voted)]
    if stage is not None and same:
        left = same
    if len(names(left)) == 1:
        return left[0]["bill"], "stage"
    if stage in (1, "motion") and (by := _submitter(s["open"], left)):
        return by, "submitter"
    if prev and prev["key"] == s["key"] and not s["fresh"] and prev["bill"] in names(left):
        return prev["bill"], "continued"
    if not s["open"] and last.get(s["key"]) in names(left):
        return last[s["key"]], "continued"
    read = [b for b in names(left) if b in said]
    if len(read) == 1:
        return read[0], "only"
    fresh = [b for b in names(left) if (b, stage) not in used]
    bill = (fresh or names(left))[0]
    used.add((bill, stage))
    return bill, "order"
