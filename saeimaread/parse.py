"""Turn raw downloads into structured records, one folder per sitting.

Reads data/index/sittings.json (from crawl). Handles both transcript formats:
  unedited  live-transcript JSON: 5-minute parts with UTC start/end times
  edited    the official transcript page: one HTML document, no times
Outputs (data/processed/<sitting id>/):
  speeches.json, votes.json, transcript_votes.json, meta.json

Usage:  python -m saeimaread.parse [--only ID]
"""
from __future__ import annotations

import csv
import html as htmllib
import io
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import unquote
from zoneinfo import ZoneInfo

RIGA = ZoneInfo("Europe/Riga")  # Titania vote times are local; transcript times are UTC

from .common import PROCESSED, RAW, ROOT, SAEIMA

UP = "A-ZĀČĒĢĪĶĻŅŠŪŽ"
LO = "a-zāčēģīķļņšūž"
# "A. Vīksna (AS)."  "S. T. Levrence (PRO)."  "I. Lībiņa-Egnere (JV)."  "A. Vīksna. text…"
MARKER = re.compile(
    rf"^(?P<name>(?:(?:[{UP}]|D[zž])\.\s?){{1,2}}[{UP}][{LO}]+(?:-[{UP}][{LO}]+)?)"
    rf"(?:\s\((?P<aff>[^)]{{1,160}})\))?\.(?:\s+(?P<rest>.+))?$",
    re.S,
)
# The same with a slip in it: no full stop at the end, no space after it, a full stop inside the brackets, or a surname
# of two words ("H. Abu Meri (JV)."). Counts only when a deputy of the term has exactly this surname and initial.
INITIALS = re.compile(rf"^(?P<initials>(?:(?:[{UP}]|D[zž])\.\s?){{1,3}})(?P<rest>[{UP}].*)$", re.S)
AFTER_NAME = re.compile(rf"^\s?(?:\((?P<aff>[^)]{{1,160}})\)[\s.,]*|[.,][\s.,]*|\s(?=[{UP}])|$)(?P<rest>.*)$", re.S)
# Full-name markers ("Eduards Zivtiņš.") only count when the name is a known person.
FULLNAME = re.compile(rf"^(?P<name>[{UP}][{LO}]+ [{UP}][{LO}]+(?:-[{UP}][{LO}]+)?)\.(?:\s+(?P<rest>.+))?$", re.S)
CHAIR = re.compile(r"^Sēdes vadītāj(?:s|a)\.\s*(?P<rest>.*)$", re.S)
REACTION = re.compile(r"\((?:Starpsauciens|Starpsaucieni|Aplausi|Daži deputāti aplaudē|Zālē troksnis|Smiekli|Zālē smiekli)[^)]*\)")
VOTE_RESULT = re.compile(
    r"Par\s*–\s*(?P<par>\d+),\s*pret(?:\s*–\s*(?P<pret>\d+|nav))?(?:\s*un atturas)?(?:,\s*atturas\s*–\s*(?P<att>\d+|nav))?"
)
TITLE = re.compile(r"<strong>(.*?)</strong>(?:\s*\(Nr\.\s*(?P<nr>[\w/]+)\))?", re.S)
# Agenda changes the chair reads out without bold: "… izslēgt no tās likumprojektu “…”"
AGENDA_MOTION = re.compile(r"(?:izslēgt no tās|iekļaut tajā)\s+(?:likumprojektu|lēmuma projektu)\s+(?=“)")
# AS, NA, JV, PRO, LPV, SV/AJ, ZZS, ST!, and earlier: SASKAŅA, KPV LV, JKP, AP!, V, LRA, NSL – all capitals
FACTION_CODE = re.compile(r"[A-ZĀČĒĢĪĶĻŅŠŪŽ][A-ZĀČĒĢĪĶĻŅŠŪŽ!/ ]{0,11}")
INDEPENDENT = re.compile(r"pie frakcijām nepieder", re.I)
PARTY_NAMES = {"Konservatīvie", "PROGRESĪVIE"}  # written out instead of the code
# typos and old names in the transcripts: "SASKA ŅA", "SAKAŅA", "SC" (Saskaņas centrs) are all SASKAŅA
# and Titania's vote lists spell some codes their own way (a lone "." is a deputy outside the factions)
FACTION_ALIAS = {"SASKA ŅA": "SASKAŅA", "SAKAŅA": "SASKAŅA", "SC": "SASKAŅA",
                 "VL-TB/LNNK": "VL–TB/LNNK", "KPVLV": "KPV LV", ".": None}


def norm_faction(code: str | None) -> str | None:
    if not code:
        return None
    code = re.sub(r"\s+", " ", code).strip()
    return FACTION_ALIAS.get(code, code) or None
RULE39 = re.compile(r"\s*\(Saeimas kārtības ruļļa 39\.\s?p\. kārtībā\)\s*")


def clean_title(t: str) -> str:
    """Strip the 'rule 39' suffix and balance the Latvian quotes."""
    t = RULE39.sub(" ", t).strip(" .,")
    t = t.strip("“”\" ")
    opens, closes = t.count("“"), t.count("”")
    if opens > closes:
        t += "”" * (opens - closes)
    elif closes > opens:
        t = "“" * (closes - opens) + t
    return t


def quoted_at(text: str, i: int) -> str | None:
    """Return the balanced “…” string starting at text[i] == '“'."""
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "“":
            depth += 1
        elif text[j] == "”":
            depth -= 1
            if depth == 0:
                return text[i + 1 : j]
    return None


def fold(s: str) -> str:
    """Lower-case, strip diacritics: 'Vīksna' -> 'viksna'."""
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def text_of(fragment: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


# ---------------------------------------------------------------- deputies
def parse_deputies(saeima: int) -> list[dict]:
    h = (RAW / f"deputies_{saeima}.html").read_text(encoding="utf-8")
    out = []
    for li in re.finditer(r"<li data-name=\"[^\"]*\"(?P<attrs>[^>]*)>(?P<body>.*?)</li>", h, re.S):
        a = dict(re.findall(r'data-([\w-]+)="([^"]*)"', li.group("attrs")))
        body = li.group("body")
        link = re.search(r'class="dep-card__name" href="([^"]+)"', body)
        img = re.search(r'<img src="([^"]+)"', body)
        first, last = htmllib.unescape(a.get("vards", "")).strip(), htmllib.unescape(a.get("uzvards", "")).strip()
        if not (first or last):
            continue  # template card without a person
        out.append(
            {
                "id": link.group(1).rstrip("/").split("/")[-1] if link else fold(first + "-" + last),
                "first": first,
                "last": last,
                "name": f"{first} {last}",
                "faction_now": a.get("frakcija-short") or ("IND" if "nepieder" in a.get("frakcija-label", "") else None),
                "faction_label": htmllib.unescape(a.get("frakcija-label", "")),
                "status": a.get("status"),
                "district": a.get("apgabals"),
                "url": SAEIMA + link.group(1) if link else None,
                "photo": SAEIMA + img.group(1) if img else None,
            }
        )
    return out


# Names in the vote lists and transcripts that the deputy lists do not have: {term: {name: name in the deputy list}}.
# Drelinga: the 14th's list has only the new surname; votes under the old one end on 2023-09-26 and those under the
# new one begin on 2023-09-28, in the same faction, and no vote has both. Kaimiņš is spelled "Arturs" in Titania.
OTHER_NAMES = {12: {"Arturs Kaimiņš": "Artuss Kaimiņš"},
               14: {"Jekaterina Dorošķeviča": "Jekaterina Drelinga", "Zane Skujiņa": "Zane Skujiņa-Rubene"}}


class Directory:
    """Resolve 'A. Vīksna' / 'S. T. Levrence' / 'Eduards Zivtiņš' to a deputy."""

    def __init__(self, deputies: list[dict]):
        self.deps = deputies
        self.by_full = {fold(d["name"]): d for d in deputies}
        self.other = [(old.split(), self.by_full[fold(new)]) for t in {d.get("term") for d in deputies}
                      for old, new in OTHER_NAMES.get(t, {}).items() if fold(new) in self.by_full]

    def slip(self, text: str) -> tuple[str, str | None, str] | None:
        """(name, affiliation, rest) of a paragraph that opens with a deputy's name but breaks the usual form."""
        m = INITIALS.match(text)
        if not m:
            return None
        for d in self.deps:
            if m["rest"].startswith(d["last"]) and _initial_fits(d, re.findall(r"\w+", m["initials"])[0]):
                a = AFTER_NAME.match(m["rest"][len(d["last"]):])
                if a:
                    return d["name"], a["aff"] and a["aff"].strip(" ."), a["rest"]
        return None

    def resolve(self, name: str, outsider: bool = False) -> dict | None:
        """outsider: the transcript gives this speaker an office outside the Saeima, so only an exact name counts
        ("A. K. Kariņš (Ministru prezidents)" is not the deputy Zariņš)."""
        name = re.sub(r"\s+", " ", name).strip()
        if fold(name) in self.by_full:
            return self.by_full[fold(name)]
        parts = name.replace(". ", ".").replace(".", ". ").split()
        initials = [p[:-1] for p in parts if p.endswith(".")]
        surname = fold(parts[-1])
        cands = [d for d in self.deps if fold(d["last"]) == surname]
        if not cands:
            cands = [d for (first, last), d in self.other if fold(last) == surname and
                     (fold(first) == fold(parts[0]) or fold(first)[:1] in map(fold, initials[:1]))]
        if not cands and initials and not outsider:  # tolerate one-letter typos such as Pertaviča/Petraviča
            cands = [d for d in self.deps if _close(fold(d["last"]), surname) and _initial_fits(d, initials[0])]
        if not cands and "-" in surname:  # married or changed names: "Ločmele-Luņova" is listed as Ločmele
            parts = surname.split("-")
            cands = [d for d in self.deps if any(fold(d["last"]) == x for x in parts) or fold(d["last"]) in (parts[0], parts[-1])]
        if not cands:  # ...or the list has the double name and the transcript one part
            cands = [d for d in self.deps if "-" in d["last"] and surname in fold(d["last"]).split("-")]
        if initials:
            narrowed = [d for d in cands if _initial_fits(d, initials[0])]
            cands = narrowed or ([] if outsider else cands)
        return cands[0] if len(cands) == 1 else None


def _initial_fits(d: dict, initial: str) -> bool:
    """"K." and "A." both fit Arturs Krišjānis Kariņš."""
    return any(fold(w).startswith(fold(initial)) for w in re.split(r"[\s-]+", d["first"]))


def outside_office(aff: str | None) -> bool:
    """The affiliation in the speaker's line is an office ("iekšlietu ministrs"), not a party or a post in the Saeima."""
    return bool(aff) and not (FACTION_CODE.fullmatch(aff.strip()) or INDEPENDENT.search(aff) or "Saeima" in aff or "eatkarīg" in aff
                              or aff.strip() in PARTY_NAMES)


def _close(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1 or len(a) < 5:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        return len(diff) <= 1 or (len(diff) == 2 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return any(l[:i] + l[i + 1 :] == s for i in range(len(l)))


# ---------------------------------------------------------------- votes
def vote_items(agenda: str) -> dict[str, dict]:
    """{vote page id: agenda item} from an agenda page."""
    vote_item = dict((v, i) for i, v in re.findall(r'addVotesLink\("([0-9A-F]{32})","([0-9A-F]{32})"', agenda))
    items = {}
    for call in re.findall(r"drawDKP_(?:Pr|UT)\((.*?)\);", agenda, re.S):
        args = next(csv.reader(io.StringIO(call), skipinitialspace=True))
        if len(args) > 5:
            items[args[5]] = {"title": unquote(args[2]).strip(), "doc_nr": args[3] or None}
    return {v: items.get(i, {}) for v, i in vote_item.items()}


def vote_time(page: str) -> str | None:
    """"12.11.2020 13:36:16", or on some pages of the 12th and 13th Saeima "11/12/2020 01:36:34 PM" (month first)."""
    m = re.search(r"Datums:\s*(?:</[^>]+>\s*)*(?:<[^>]+>\s*)*([\d./]+ [\d:]+(?: [AP]M)?)", page)
    if not m:
        return None
    fmt = "%m/%d/%Y %I:%M:%S %p" if "/" in m.group(1) else "%d.%m.%Y %H:%M:%S"
    return datetime.strptime(m.group(1), fmt).replace(tzinfo=RIGA).isoformat()


def parse_vote(unid: str, raw: str, item: dict) -> dict | None:
    """One Titania vote page (its bytes as latin-1 text): who voted how, when and on what."""
    m = re.search(r"voteFullListByNames=\[(.*?)\];", raw, re.S)
    if not m:
        return None
    rows = []
    for entry in re.findall(r'"([^"]*)"', m.group(1)):
        cells = [htmllib.unescape(unquote(x.encode("latin-1").decode("utf-8", "replace"))) for x in entry.split("\xa4")]
        if len(cells) != 4:  # e.g. elections of officials use another layout
            continue
        _, name, faction, vote = cells
        last, _, first = name.partition(" ")
        rows.append({"name": f"{first} {last}".strip(), "faction": faction, "vote": vote})
    page = htmllib.unescape(raw.encode("latin-1").decode("utf-8", "replace"))
    motive = re.search(r"Balsošanas motīvs:\s*(?:</[^>]+>\s*)*(?:<[^>]+>\s*)*([^<]+)", page)
    return {
        "id": unid,
        "time": vote_time(page),
        "motive": motive.group(1).strip() if motive else item.get("title"),
        "agenda_title": item.get("title"),
        "doc_nr": item.get("doc_nr"),
        "totals": {k: sum(r["vote"] == k for r in rows) for k in ("Par", "Pret", "Atturas", "Nebalsoja")},
        "votes": rows,
    }


def parse_votes(votes_dir) -> list[dict]:
    """The votes of one agenda: one page per vote (15th Saeima), or votes.json.gz (earlier terms, see votes.py)."""
    from .votes import read

    d = ROOT / votes_dir
    items = vote_items((d / "agenda.html").read_text(encoding="utf-8", errors="replace"))
    pages = {f.stem: f.read_bytes().decode("latin-1") for f in d.glob("*.html") if f.name != "agenda.html"} or read(d)
    # Titania can give a day's votes new ids afterwards: the pages saved under the old ones stay on disk but are no
    # longer on the agenda. A few votes are also published twice, the same second and result under two ids.
    out = {}
    for u in sorted(pages):
        if (not items or u in items) and (v := parse_vote(u, pages[u], items.get(u, {}))):
            out.setdefault((v["time"], v["motive"], *v["totals"].values()) if v["time"] else u, v)
    return sorted(out.values(), key=lambda v: v["time"] or "")


# ---------------------------------------------------------------- speeches
def edited_parts(html: str) -> dict:
    """Wrap an edited transcript page as one 'part' with no times."""
    m = re.search(r"<article[^>]*>(.*)</article>", html, re.S)
    body = m.group(1) if m else html
    body = body.split('<footer', 1)[0]
    # edited transcripts end with an appendix, "Satura rādītājs un balsojumi" (contents and vote tables);
    # it is not debate, so cut it off (the same words near the top are only a jump link)
    i = body.rfind("Satura rādītājs")
    first_turn = body.find("Sēdes vadītāj")
    # the jump link comes before the chair opens the sitting; the appendix after the debate. When nearly all speakers follow
    # it, it is no appendix: the page of 23 Feb 2021 has its heading twice, and the sitting starts after the second
    turns = lambda h: len(re.findall(rf"<p[^>]*>\s*(?:Sēdes vadītāj[sa]\.|(?:[{UP}]\.\s?){{1,2}}[{UP}][{LO}]+)", h))
    if i > first_turn >= 0 and 2 * turns(body[:i]) >= turns(body[i:]):
        body = body[: max(body.rfind("<p", 0, i), body.rfind("<h", 0, i), body.rfind("<div", 0, i), 0)]
    return {"parts": [{"n": 1, "start": None, "end": None, "audio": None, "html": body}], "updated": None}


def load_transcript(s: dict) -> dict:
    raw = (ROOT / s["path"]).read_text(encoding="utf-8")
    return json.loads(raw) if s["source"] == "unedited" else edited_parts(raw)


def parse_speeches(s: dict, directory: Directory) -> tuple[list[dict], list[dict], dict]:
    sid = s["id"]
    t = load_transcript(s)
    chair_name = None
    m = re.search(r"Sēdi vada[^<]*?(?:<br>|</h3><h3>)?\s*([^<]*?[{0}][{1}]+ [{0}][{1}]+)\.</h3>".format(UP, LO),
                  "".join(p["html"] for p in t["parts"]).replace("\xa0", " "))
    if m:
        chair_name = re.sub(r"^.*?priekšsēdētāj\w*\s*", "", text_of(m.group(1))).strip()
    speeches: list[dict] = []
    tvotes: list[dict] = []
    cur = None
    agenda = {"title": "Sēdes atklāšana", "doc_nr": None}
    pending_floor = None  # last "Vārds deputātam …" announcement
    # speakers this transcript introduces with an office; their later turns carry the name alone
    offices = {fold(m["name"]).replace(" ", "") for p in t["parts"] for raw in re.findall(r"<p[^>]*>(.*?)</p>", p["html"], re.S)
               if (m := MARKER.match(text_of(raw))) and outside_office(m["aff"])}

    def start(kind, name, aff, part, frac):
        nonlocal cur, pending_floor
        dep = directory.resolve(name, fold(name).replace(" ", "") in offices) if kind == "member" else None
        if kind == "member" and dep is None:
            kind = "other"  # ministers, officials, guests – or a name we could not match
        cur = {
            "id": f"{sid}-{len(speeches) + 1:04d}",
            "sitting": sid,
            "kind": kind,  # chair | member | other
            "speaker_raw": name,
            "affiliation_raw": aff,
            "deputy_id": dep["id"] if dep else None,
            "speaker": dep["name"] if dep else name,
            "role": aff if aff and not FACTION_CODE.fullmatch(aff) else None,
            "faction": "IND" if aff and INDEPENDENT.search(aff) else norm_faction(aff) if aff and FACTION_CODE.fullmatch(aff.strip()) else None,
            "agenda_title": agenda["title"],
            "doc_nr": agenda["doc_nr"],
            "announced_as": None,
            "paragraphs": [],
            "reactions": [],
            "_start": (part, frac),
            "_end": (part, frac),
            "pos": offset,
        }
        speeches.append(cur)
        if kind == "member" and dep and pending_floor:
            # only trust the chair's "Vārds deputātam X" if it names this speaker
            if fold(dep["last"])[:5] in fold(pending_floor):
                cur["announced_as"] = pending_floor
                pending_floor = None

    offset = 0  # running character position through the whole sitting (orders speeches and votes)
    for part in t["parts"]:
        ph = part["html"]
        timed = bool(part.get("start"))
        p_start = datetime.fromisoformat(part["start"].replace("Z", "+00:00")) if timed else None
        p_end = datetime.fromisoformat(part["end"].replace("Z", "+00:00")) if timed else None
        paras = re.findall(r"<p[^>]*>(.*?)</p>", ph, re.S)
        total = sum(len(text_of(p)) for p in paras) or 1
        pos = 0
        for raw in paras:
            txt = text_of(raw)
            frac = pos / total
            pos += len(txt)
            offset += len(txt)
            if not txt:
                continue
            ch = CHAIR.match(txt)
            mk = None if ch else MARKER.match(txt)
            fn = None
            slip = None if ch or mk else directory.slip(txt)
            if not ch and not mk and not slip:
                fn = FULLNAME.match(txt)
                if fn and not directory.by_full.get(fold(fn.group("name"))):
                    fn = None
            if ch:
                start("chair", chair_name or "Sēdes vadītājs", None, part["n"], frac)
                body = ch.group("rest")
            elif mk:
                start("member", mk.group("name"), mk.group("aff"), part["n"], frac)
                body = mk.group("rest") or ""
            elif slip:
                start("member", slip[0], slip[1], part["n"], frac)
                body = slip[2]
            elif fn:
                start("member", fn.group("name"), None, part["n"], frac)
                body = fn.group("rest") or ""
            else:
                body = txt
            if cur is None:
                continue
            cur["_end"] = (part["n"], (pos) / total)
            if not body:
                continue
            # agenda + floor announcements come from the chair
            if cur["kind"] == "chair":
                for tm in TITLE.finditer(raw):
                    title = clean_title(text_of(tm.group(1)))
                    if len(title) > 12 and not title.startswith("("):
                        agenda = {"title": title, "doc_nr": tm.group("nr")}
                        cur["agenda_title"], cur["doc_nr"] = agenda["title"], agenda["doc_nr"]
                for am in AGENDA_MOTION.finditer(body):
                    q = quoted_at(body, am.end())
                    if q and "<strong" not in raw:
                        agenda = {"title": "Darba kārtības grozīšana: " + clean_title(q), "doc_nr": None}
                        cur["agenda_title"], cur["doc_nr"] = agenda["title"], None
                fl = re.search(r"Vārds[^.]*?(?:deputāt\w+|Saeimas deputāt\w+)?\s*([{0}][{1}]+(?:\s[{0}][{1}]+)+)".format(UP, LO), body)
                if fl:
                    pending_floor = body[fl.start(): fl.start() + 160].split(".")[0]
                for vm in VOTE_RESULT.finditer(body):
                    num = lambda x: 0 if x in (None, "nav") else int(x)
                    tvotes.append(
                        {
                            "agenda_title": agenda["title"],
                            "doc_nr": agenda["doc_nr"],
                            "par": int(vm.group("par")),
                            "pret": num(vm.group("pret")),
                            "atturas": num(vm.group("att")),
                            "approx_time": (p_start + (p_end - p_start) * frac).isoformat() if timed else None,
                            "pos": offset,
                            "context": body[vm.end(): vm.end() + 120],
                        }
                    )
            cur["reactions"] += REACTION.findall(body)
            cur["paragraphs"].append(body)

    # finalise: text, word counts, estimated times
    parts = {p["n"]: p for p in t["parts"]}

    def at(pn, frac):
        p = parts[pn]
        if not p.get("start"):
            return None
        a = datetime.fromisoformat(p["start"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(p["end"].replace("Z", "+00:00"))
        return a + (b - a) * min(max(frac, 0), 1)

    for s in speeches:
        s["text"] = "\n".join(s["paragraphs"])
        del s["paragraphs"]
        s["words"] = len(re.findall(r"\w+", REACTION.sub("", s["text"])))
        s["applause"] = sum("aplaud" in r.lower() or "aplausi" in r.lower() for r in s["reactions"])
        s["interjections"] = sum("starpsauc" in r.lower() for r in s["reactions"])
        (sp, sf), (ep, ef) = s.pop("_start"), s.pop("_end")
        a, b = at(sp, sf), at(ep, ef)
        s["est_start"], s["est_end"] = (a.isoformat() if a else None), (b.isoformat() if b else None)
        s["audio_parts"] = list(range(sp, ep + 1)) if a else []
    speeches = merge_interrupted(speeches)
    meta = {"id": sid, "chair": chair_name, "transcript_updated": t.get("updated"),
            "start": t["parts"][0]["start"], "end": t["parts"][-1]["end"], "parts": len(t["parts"]), "chars": offset}
    return speeches, tvotes, meta


def merge_interrupted(turns: list[dict], max_chair_words: int = 60) -> list[dict]:
    """Join a deputy's turns that the chair only briefly interrupted
    (time warnings, "Lūdzu, pabeidziet!", a rapporteur going proposal by proposal)."""
    out: list[dict] = []
    for t in turns:
        if t["kind"] == "member" and t["deputy_id"]:
            j = len(out) - 1
            chair_words = 0
            while j >= 0 and out[j]["kind"] == "chair":
                chair_words += out[j]["words"]
                j -= 1
            prev = out[j] if j >= 0 else None
            if (prev and j < len(out) - 1 and prev["kind"] == "member" and prev["deputy_id"] == t["deputy_id"]
                    and prev["agenda_title"] == t["agenda_title"] and chair_words <= max_chair_words):
                prev["text"] += "\n" + t["text"]
                prev["words"] += t["words"]
                prev["reactions"] += t["reactions"]
                prev["applause"] += t["applause"]
                prev["interjections"] += t["interjections"]
                prev["est_end"] = t["est_end"]
                prev["audio_parts"] = sorted(set(prev["audio_parts"]) | set(t["audio_parts"]))
                prev.setdefault("merged_ids", []).append(t["id"])
                continue
        out.append(t)
    return out


def faction_on_day(votes: list[dict]) -> dict[str, str]:
    """Most frequent faction label per deputy name across this sitting's votes."""
    c: dict[str, Counter] = {}
    for v in votes:
        for r in v["votes"]:
            if r["faction"].strip():  # early in a term some deputies have no faction yet
                c.setdefault(fold(r["name"]), Counter())[norm_faction(r["faction"])] += 1
    return {k: cnt.most_common(1)[0][0] for k, cnt in c.items()}


def load_index() -> list[dict]:
    return add_until(json.loads((ROOT / "data" / "index" / "sittings.json").read_text(encoding="utf-8"))["sittings"])


def add_until(sittings: list[dict], days: int = 3) -> list[dict]:
    """s["until"]: the last day a sitting can have run to, i.e. at most `days` later and before the term's next sitting."""
    dates: dict[int, list[str]] = {}
    for s in sittings:
        dates.setdefault(s["term"], []).append(s["date"])
    for s in sittings:
        day = datetime.fromisoformat(s["date"])
        later = min((d for d in dates[s["term"]] if d > s["date"]), default=None)
        last = day + timedelta(days=days)
        if later:
            last = min(last, datetime.fromisoformat(later) - timedelta(days=1))
        s["until"] = last.date().isoformat()
    return sittings


def day_of(v: dict) -> str | None:
    return datetime.fromisoformat(v["time"]).astimezone(RIGA).date().isoformat() if v["time"] else None


def share_votes(day: list[tuple[str, list[dict]]], groups: list[list[dict]], until: str | None = None) -> dict[str, list[dict]]:
    """Give each agenda's votes to the sitting of that day (id, results read out) whose transcript they match best."""
    from .label import align_votes

    out: dict[str, list[dict]] = {sid: [] for sid, _ in day}
    for g in groups:
        date = day_of(g[0])
        best = max(day, key=lambda x: len(align_votes(x[1], g, date, until)))  # none match: the day's first sitting
        out[best[0]] += g
    return {sid: sorted(v, key=lambda x: x["time"]) for sid, v in out.items()}


def write_one(s: dict, parsed: tuple, votes: list[dict], deputies: list[dict]) -> dict:
    sid = s["id"]
    out = PROCESSED / sid
    out.mkdir(parents=True, exist_ok=True)
    speeches, tvotes, meta = parsed
    fday = faction_on_day(votes)
    by_id = {d["id"]: d for d in deputies}
    for sp in speeches:
        dep = by_id.get(sp["deputy_id"])
        sp["faction_on_day"] = (fday.get(fold(dep["name"])) if dep else None) or sp["faction"] or (dep or {}).get("faction_now")
        sp["term"] = s["term"]
        sp["date"] = s["date"]
    meta.update({k: s.get(k) for k in ("term", "date", "kind", "title", "source", "sitting_page", "transcript", "agenda_nr")})
    meta["transcript_page"] = s["transcript"]
    for name, obj in (("speeches", speeches), ("votes", votes), ("transcript_votes", tvotes), ("meta", meta)):
        (out / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    unresolved = sorted({sp["speaker_raw"] for sp in speeches if sp["kind"] == "other"})
    return {"id": sid, "turns": len(speeches), "votes": len(votes), "text_votes": len(tvotes),
            "members": sum(sp["kind"] == "member" for sp in speeches), "unresolved": unresolved}


def main(argv: list[str] | None = None) -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="parse one sitting id")
    args = ap.parse_args(argv)
    idx = json.loads((ROOT / "data" / "index" / "deputies.json").read_text(encoding="utf-8"))
    directories = {}
    for term in sorted({d["term"] for d in idx}):
        deps = [d for d in idx if d["term"] == term]
        directories[term] = (Directory(deps), deps)
    from . import votes as older
    from itertools import groupby

    report, placed = [], {}
    key = lambda s: (s["term"], s["date"])  # noqa: E731
    for (term, date), group in groupby(sorted(load_index(), key=key), key=key):
        group = list(group)  # every sitting of the day: they share out its votes
        if args.only and not any(s["id"] == args.only for s in group):
            continue
        parsed = {}
        for s in group:
            try:
                own = parse_votes(s["votes_dir"]) if s.get("votes_dir") else []
                parsed[s["id"]] = (parse_speeches(s, directories[term][0]), own)
            except Exception as e:
                report.append({"id": s["id"], "error": f"{type(e).__name__}: {e}"})
                print("  !", report[-1])
        until = group[0]["until"]
        found = older.of_sitting(term, date, until) if term in older.TERMS else []
        shared = share_votes([(sid, p[1]) for sid, (p, _) in parsed.items()], found, until) if found and parsed else {}
        placed.setdefault(term, set()).update(v["id"] for g in shared.values() for v in g)
        for s in group:
            if s["id"] in parsed:
                p, own = parsed[s["id"]]
                report.append(write_one(s, p, own or shared.get(s["id"], []), directories[term][1]))
    for term in older.TERMS if not args.only else []:
        # a day without a published transcript: the database still counts how everyone voted
        rest = older.unplaced(term, placed.get(term, set()))
        path = PROCESSED / "votes" / f"unplaced-{term}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rest, ensure_ascii=False), encoding="utf-8")
        if rest:
            days = Counter(day_of(v) or "no time given" for v in rest)
            print(f"{term}th Saeima: {len(rest)} votes on days without a transcript:", dict(days.most_common(8)))
    (PROCESSED / "parse_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = [r for r in report if "error" not in r]
    print(f"parsed {len(ok)}/{len(report)} sittings, {sum(r['members'] for r in ok)} deputy turns")
    c = Counter(n for r in ok for n in r["unresolved"])
    print("most frequent non-deputy speakers:", c.most_common(12))


if __name__ == "__main__":
    main()
