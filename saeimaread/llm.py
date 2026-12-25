"""LLM round trip: export a bill or a party's promises as one self-contained file for any chat LLM with
web search, then import its JSON answer, validated, as "LLM context" shown next to the data.

The export puts the official context first (the bill's explanatory memo and Titania status), tells the model
to summarise from it, to use the web only for what happened outside the Saeima, to cite a source for every
statement, and to answer in one JSON format. The import checks that format, that every speech id and bill
number exists, that quotes appear verbatim in the speech, and that every claim has a source. Imports are
kept as files in data/enrichments/ (they survive database rebuilds) and never overwrite hand or rule labels.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Container
from datetime import date, datetime, timezone
from pathlib import Path

from .common import ROOT

FORMAT = "saeimaread-enrichment/1"
STORE = ROOT / "data" / "enrichments"
OFFICIAL_IDS = {"OFFICIAL:memo", "OFFICIAL:titania", "OFFICIAL:likumi", "OFFICIAL:programme"}
STANCES = {"for", "against", "mixed", "unclear"}
VERDICTS = {"supported", "disputed", "false", "unverifiable"}
STATUSES = {"kept", "partly_kept", "in_progress", "not_kept", "broken", "no_action", "unclear"}
SOURCE_TYPES = {"official", "media", "other"}

LANG = {"en": "English", "lv": "Latvian"}  # the language of the answer: that of the interface
SOURCE_RULES = """\
## Rules for sources (read before you search)
1. The OFFICIAL CONTEXT section below is the primary source: the Saeima's own records{memo}. Summarise
   what is proposed and why from it first, and cite it as "OFFICIAL:memo", "OFFICIAL:titania" or "OFFICIAL:likumi".
2. Search the web only for what these records cannot show: what happened outside the Saeima (government
   decisions, court rulings, audits, stakeholder statements, media coverage) and what happened later.
3. Prefer sources in this order: official (saeima.lv, titania.saeima.lv, likumi.lv, vestnesis.lv, mk.gov.lv,
   tapportals.mk.gov.lv, ministries, courts, the State Audit Office lrvk.gov.lv, csp.gov.lv), public media
   (lsm.lv), the news agency LETA, then established outlets (delfi.lv, tvnet.lv, la.lv, diena.lv, nra.lv, db.lv).
   Never use anonymous social media posts, forums or AI-generated pages as evidence.
4. Cite every statement. List each web source once under "sources" with an id S1, S2, … and its real URL,
   publisher and date. Never invent or guess a URL: if you cannot find a source, say "unverifiable".
5. A speech is cited as "SPEECH:<id>" using the ids below. Quotes must be copied exactly from the speech text.
6. Use neutral language and the same standard for every party and person. Separate facts from claims.
7. Write in {lang}. Keep Latvian names, party names and law titles as they are.
8. Put citations only in the "sources" lists of the JSON, never inside the text: no [1], no links, no URLs in
   any "text", "event", "claim" or "explanation". Give each source's final address (the page itself), not a
   redirect from a search tool such as vertexaisearch.cloud.google.com or google.com/url.
"""


def _con(db: Path):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _fence(obj: dict) -> str:
    return "```json\n" + json.dumps(obj, ensure_ascii=False, indent=1) + "\n```"


# ------------------------------------------------------------------ export: bill
def same_title(term: int, bill: str, db: Path) -> list[dict]:
    """Other bills of the term with the same title, the debated ones first."""
    from .bills import norm

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute("SELECT bill, title, speeches, last_date, submitter FROM bills WHERE term=?", (term,)).fetchall()
    con.close()
    want = next((norm(r[1]) for r in rows if r[0] == bill), "")
    same = [r for r in rows if r[0] != bill and want and norm(r[1]) == want]
    same.sort(key=lambda r: r[3] or "", reverse=True)
    same.sort(key=lambda r: not r[2])
    return [{"bill": r[0], "speeches": r[2], "last_date": r[3], "submitter": r[4]} for r in same]


BILL_TEMPLATE = {
    "format": FORMAT, "kind": "bill", "term": 15, "bill": "22/Lp15",
    "model": "the AI model you are, e.g. Claude Opus 5.5", "created": "YYYY-MM-DD",
    "summary": {"text": "3-6 plain-language sentences: what the bill does and why", "sources": ["OFFICIAL:memo"]},
    "what_changes": [{"text": "one concrete change", "sources": ["OFFICIAL:memo"]}],
    "who_is_affected": [{"text": "a group and how", "sources": ["OFFICIAL:memo", "S1"]}],
    "background": [{"text": "context outside the Saeima", "sources": ["S1"]}],
    "timeline": [{"date": "YYYY-MM-DD", "event": "what happened", "sources": ["OFFICIAL:titania"]}],
    "arguments": [{"id": "A1", "side": "for | against | other", "text": "one argument in a sentence",
                   "parties": ["faction codes as in the speeches"], "speeches": ["speech ids"]}],
    "speeches": [{"id": "speech id", "stance": "for | against | mixed | unclear",
                  "quote": "the sentence that best shows the stance, copied exactly", "arguments": ["A1"],
                  "claims": [{"claim": "a checkable factual claim made in the speech",
                              "verdict": "supported | disputed | false | unverifiable",
                              "explanation": "one or two sentences", "sources": ["S1"]}]}],
    "outcome": {"text": "what became of the bill so far", "sources": ["OFFICIAL:titania", "OFFICIAL:likumi"]},
    "sources": [{"id": "S1", "title": "article or document title", "publisher": "e.g. LSM", "date": "YYYY-MM-DD",
                 "url": "https://…", "type": "official | media | other"}],
}


MAX_WORDS = 60_000  # of speeches in one file: about 160,000 tokens, which every AI the app offers can read


def word_cap(lengths: list[int], budget: int = MAX_WORDS) -> int | None:
    """The length at which speeches must be cut so that all of them fit the budget; None if they fit whole.
    Speeches shorter than that leave their room to the longer ones."""
    if sum(lengths) <= budget:
        return None
    left = budget
    for i, n in enumerate(sorted(lengths)):
        cap = left // (len(lengths) - i)
        if n > cap:
            return max(cap, 1)
        left -= n
    return None


def shortened(lengths: list[int], budget: int = MAX_WORDS) -> dict | None:
    """What an AI does not get to read of a long debate, for the page; None if it reads everything."""
    cap = word_cap(lengths, budget)
    return cap and {"words": sum(lengths), "sent": sum(min(n, cap) for n in lengths), "speeches": sum(n > cap for n in lengths), "cap": cap}


def export_bill(term: int, bill: str, db: Path, context: dict | None, max_words: int = MAX_WORDS,
                lang: str = "en") -> str:
    con = _con(db)
    b = con.execute("SELECT * FROM bills WHERE term=? AND bill=?", (term, bill)).fetchone()
    if not b:
        raise KeyError(f"{bill} is not in the database")
    sp = con.execute("""SELECT id, date, speaker, faction, role, position, words, text, vote_cast FROM speeches
                        WHERE term=? AND bill=? AND kind='member' ORDER BY date, seq""", (term, bill)).fetchall()
    votes = con.execute("""SELECT v.time, v.motive, v.par, v.pret, v.atturas FROM votes v
                           WHERE v.id IN (SELECT vote_id FROM speeches WHERE term=? AND bill=?) OR (v.term=? AND v.doc_nr=?)
                           ORDER BY v.time""", (term, bill, term, bill)).fetchall()
    con.close()
    template = {**BILL_TEMPLATE, "term": term, "bill": bill}
    memo = (context or {}).get("memo") or {}
    out = [f"# SaeimaRead export: {bill} – {b['title']}",
           f"Format {FORMAT} · {b['kind']} · {term}th Saeima · exported {date.today().isoformat()} · {len(sp)} deputy speeches", "",
           "## Your task",
           "You are helping a citizen understand a debate in the Latvian parliament (Saeima). Using the official",
           "context and the speeches below, plus web search where the rules allow, explain what this bill does, the",
           "main arguments for and against and who made them, each deputy's stance, whether checkable factual claims",
           "hold up, and what became of the bill. Then return ONE JSON object in the format at the end, and nothing else.", "",
           SOURCE_RULES.format(lang=LANG.get(lang, "English"), memo=", above all the explanatory memo (anotācija) written by whoever proposed the bill"
                               if memo.get("kind") == "memo" else ""),
           *([f"Note: {', '.join(twins[:8])} {'have' if len(twins) > 1 else 'has'} the same title as {bill}. Keep them apart, above all in web",
              "sources that give only the title; if a speech below is about one of those instead, say so and mark its stance unclear.", ""]
             if (twins := [x["bill"] for x in same_title(term, bill, db)]) else []),
           "## OFFICIAL CONTEXT", "### Titania (the Saeima's legislative database) – OFFICIAL:titania"]
    if context:
        out.append(f"Page: {context.get('url')}")
        for k, label in (("committee", "Responsible committee"), ("rapporteur", "Rapporteur"), ("submitters", "Submitted by")):
            if context.get(k):
                out.append(f"- {label}: {context[k]}")
        for st in context.get("stages", []):
            out.append(f"- {st['stage']}: {st.get('date') or '–'} {st.get('result') or ''}".rstrip())
        if context.get("likumi_url"):
            out.append(f"- Law in force (OFFICIAL:likumi): {context['likumi_url']}")
    else:
        out.append("(Titania page not available offline; use the events below.)")
    for e in json.loads(b["events"] or "[]"):
        out.append(f"- Sitting {e['date']}: {e['result']}")
    out.append("")
    if memo.get("text"):
        what = "Explanatory memo (anotācija)" if memo["kind"] == "memo" else "Bill text (no separate memo found)"
        out += [f"### {what} – OFFICIAL:memo", f"Source: {memo['url']}", "", memo["text"].strip(), ""]
        if memo.get("length", 0) > len(memo["text"]):
            out += [f"[The document goes on: these are the first {len(memo['text']):,} of its {memo['length']:,} characters. The rest is at the source above.]", ""]
    else:
        out += ["### Explanatory memo – not available", f"({memo.get('error') or 'not fetched'}). Find it on Titania via the page above if you can.", ""]
    if votes:
        out.append("### Recorded votes")
        out += [f"- {v['time'][:16].replace('T', ' ')} {v['motive']}: for {v['par']}, against {v['pret']}, abstained {v['atturas']}" for v in votes]
        out.append("")
    lengths = [len(x["text"].split()) for x in sp]
    cap, cut = word_cap(lengths, max_words), shortened(lengths, max_words)
    out += ["## SPEECHES", f"{len(sp)} speeches by deputies, in order." +
            (f" The debate is too long to include whole: this file holds {cut['sent']:,} of its {cut['words']:,} words. {cut['speeches']} speeches are cut"
             f" to their first {cap} words, marked […]. Do not take something for unsaid because a cut speech does not show it, and say in the"
             " summary that you read a shortened debate." if cap else ""), ""]
    for x in sp:
        words = x["text"].split()
        text = " ".join(words[:cap]) + " […]" if cap and len(words) > cap else x["text"]
        auto = f" · automatic position: {x['position']}" if x["position"] and x["position"] != "unclear" else ""
        voted = f" · voted: {x['vote_cast']}" if x["vote_cast"] else ""
        out += [f"### SPEECH:{x['id']} · {x['date']} · {x['speaker']} ({x['faction'] or '?'}) · {x['role']}{auto}{voted}", text, ""]
    out += ["## RETURN FORMAT", "Return exactly one JSON object like this (replace every value; keep the keys; empty lists are fine):",
            _fence(template)]
    return "\n".join(out)


# ------------------------------------------------------------------ export: promises
PROMISES_TEMPLATE = {
    "format": FORMAT, "kind": "promises", "term": 14, "party": "NA",
    "model": "the AI model you are", "created": "YYYY-MM-DD",
    "promises": [{"id": "promise id from the list", "status": "kept | partly_kept | in_progress | not_kept | broken | no_action | unclear",
                  "explanation": "two or three sentences: what was done, by whom, and when",
                  "evidence": ["SPEECH:<id>", "BILL:<number>", "S1"]}],
    "sources": [{"id": "S1", "title": "…", "publisher": "…", "date": "YYYY-MM-DD", "url": "https://…", "type": "official | media | other"}],
}
STATUS_HELP = """\
Statuses: kept = done as promised; partly_kept = some of it done; in_progress = formally under way (a bill in
the Saeima, a government plan with a date); not_kept = the term ended (or is far along) and it was not done;
broken = the party acted against it (voted or governed the other way); no_action = nothing found either way;
unclear = the promise is too vague to judge. Remember that a party in opposition cannot pass laws alone:
say in the explanation whether it was in government, and judge what it did (proposals, votes, speeches)."""


def export_promises(term: int, party: str, promises: list[dict], db: Path, lang: str = "en") -> str:
    mine = [p for p in promises if p["term"] == term and p["code"] == party]
    if not mine:
        raise KeyError(f"no promises for {party} in the {term}th Saeima")
    template = {**PROMISES_TEMPLATE, "term": term, "party": party}
    out = [f"# SaeimaRead export: election promises of {mine[0]['list']} ({party}), {mine[0]['year']} election, {term}th Saeima",
           f"Format {FORMAT} · promises · exported {date.today().isoformat()} · {len(mine)} promises", "",
           "## Your task",
           f"Judge, for each promise in the party's {mine[0]['year']} election programme, whether it was kept during the",
           f"{term}th Saeima. The programme is OFFICIAL:programme ({mine[0]['source']}). For each promise you get",
           "the closest passages from the party's own deputies' speeches (found by a local semantic search, so some are",
           "only loosely related) and the bills those debates were about, with the party's vote where it was recorded.",
           "Most promises are kept or broken by the government and the ministries, not in debates: search the web for",
           "laws adopted (likumi.lv), cabinet decisions (mk.gov.lv, tapportals.mk.gov.lv) and reliable reporting.",
           "Then return ONE JSON object in the format at the end, and nothing else.", "",
           SOURCE_RULES.format(lang=LANG.get(lang, "English"), memo=""), STATUS_HELP, "", "## PROMISES"]
    for p in mine:
        out += [f"### {p['id']} · topic: {p['topic']}", p["text"]]
        for h in p.get("own", [])[:4]:
            out.append(f"- SPEECH:{h['speech']} · {h['date']} · {h['speaker']} · similarity {h['score']:.2f}"
                       + (f" · bill {h['bill']}" if h.get("bill") else "") + f": “{h['passage'][:400]}”")
        for bl in p.get("bills", [])[:4]:
            vote = f" · party voted {bl['party_vote']}" if bl.get("party_vote") else ""
            out.append(f"- BILL:{bl['bill']} {bl.get('title') or ''}{vote}")
        out.append("")
    out += ["## RETURN FORMAT", "Return exactly one JSON object like this (one entry per promise id above):", _fence(template)]
    return "\n".join(out)


# ------------------------------------------------------------------ import
class ImportError_(ValueError):
    pass


# citations some chat models put inside the text: [[1](https://…)], [1](…), 【1†source】, [cite: 1], bare URLs
INLINE_CITES = [
    re.compile(r"\s*\[\[\d+\]\([^)\s]*\)\]"),
    re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]\([^)\s]*\)"),
    re.compile(r"\s*【[^】]*】"),
    re.compile(r"\s*\[cite[^\]]*\]", re.I),
    re.compile(r"\s*\[\d+(?:\s*[,–-]\s*\d+)*\](?!\()"),
    re.compile(r"\s*\(?https?://[^\s)\]]+\)?"),
]
MD_LINK = re.compile(r"\[([^\]]+)\]\(https?://[^)\s]+\)")
REDIRECT = re.compile(r"^https?://(?:[\w-]+\.)*(?:vertexaisearch\.cloud\.google\.com|google\.[a-z.]+/url|bing\.com/ck|t\.co)/", re.I)


def clean_text(text: str) -> tuple[str, int]:
    """Text without inline citations and links (the answer cites through its sources lists); and how many went."""
    n = 0
    text = str(text or "")
    for i, rx in enumerate(INLINE_CITES):
        if i == 2:  # numbered citation links first, then ordinary links keep their words
            text, k = MD_LINK.subn(r"\1", text)
            n += k
        text, k = rx.subn("", text)
        n += k
    text = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", text)).strip()
    return text, n


TEXT_KEYS = ("text", "event", "claim", "explanation")


def clean_answer(data: dict) -> int:
    """Clean every text field in place (idempotent, so stored answers are cleaned when read as well);
    mark sources whose link is a search tool's redirect. Returns how many inline citations were removed."""
    removed = 0

    def walk(o):
        nonlocal removed
        if isinstance(o, dict):
            for k, v in o.items():
                if k in TEXT_KEYS and isinstance(v, str):
                    o[k], n = clean_text(v)
                    removed += n
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk({k: v for k, v in data.items() if k != "sources"})
    for s in data.get("sources") or []:
        if isinstance(s, dict):
            s["redirect"] = bool(REDIRECT.match(str(s.get("url") or "")))
    return removed


def _norm(s: str) -> str:
    s = s.replace("“", '"').replace("”", '"').replace("„", '"').replace("’", "'").replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def parse_answer(raw: str) -> dict:
    """The JSON object from an LLM answer: a bare object, or the first ```json block in a longer reply."""
    raw = raw.strip().lstrip("﻿")
    if raw.startswith("# SaeimaRead export") or "\n## RETURN FORMAT\n" in raw:
        raise ImportError_("this is the export itself, not an answer: give it to the AI, then import what the AI replies")
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.S)
    try:
        return json.loads(m.group(1) if m else raw[raw.find("{"): raw.rfind("}") + 1])
    except json.JSONDecodeError as e:
        raise ImportError_(f"not valid JSON: {e}") from None


def _list(v) -> list:
    """A field that should hold a list, as AIs fill it in: one value without the brackets is a list of one."""
    return v if isinstance(v, list) else [v] if isinstance(v, (str, dict)) and v else []


def _check_sources(data: dict, warnings: list[str]) -> set[str]:
    ids = set()
    good = []
    for s in _list(data.get("sources")):
        if not isinstance(s, dict) or not s.get("id"):
            continue
        s = {k: None if s.get(k) is None else str(s[k]) for k in ("id", "title", "publisher", "date", "url", "type")}
        if not re.match(r"^https?://[^\s/]+\.[^\s]+$", str(s.get("url") or "")):
            warnings.append(f"source {s.get('id')} has no valid URL and was dropped")
            continue
        if s.get("type") not in SOURCE_TYPES:
            s["type"] = "other"
        ids.add(s["id"])
        good.append(s)
    data["sources"] = good
    return ids


def _refs(items, valid: set[str], speech_ids: Container[str], warnings: list[str], where: str) -> list[str]:
    out = []
    for r in _list(items):
        r = str(r)
        if r in valid or r in OFFICIAL_IDS or (r.startswith("SPEECH:") and r[7:] in speech_ids) or r.startswith("BILL:"):
            out.append(r)
        else:
            warnings.append(f"{where}: unknown source {r!r} dropped")
    return out


class _AnySpeech(dict):
    """For an answer that comes back from a backup: it was checked when it came in, and what it cites may since have moved
    to another bill. That is shown with the answer; it is no reason to lose a part of it."""

    def __contains__(self, key):
        return True


def validate(data: dict, db: Path, promises: list[dict] | None = None, restoring: bool = False) -> tuple[dict, list[str]]:
    """Check an imported answer against the database; returns the cleaned answer and warnings."""
    con = _con(db)
    try:
        return _validate(data, con, promises, restoring)
    except ImportError_:
        raise
    except (TypeError, AttributeError, ValueError, OverflowError):  # a list where a text belongs, and the like
        raise ImportError_("a part of the answer is not in the format the export asks for") from None
    finally:
        con.close()


def _validate(data: dict, con, promises: list[dict] | None, restoring: bool = False) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    for k in [k for k in data if k.startswith("_")]:  # the app's own fields (cost, source, …) cannot be imported
        data.pop(k)
    if data.get("format") != FORMAT:
        raise ImportError_(f'"format" must be "{FORMAT}" (is the file from a SaeimaRead export?)')
    kind = data.get("kind")
    if kind not in ("bill", "promises"):
        raise ImportError_('"kind" must be "bill" or "promises"')
    try:
        term = int(data.get("term"))
    except (TypeError, ValueError, OverflowError):
        raise ImportError_('"term" must be a number') from None
    if not 0 <= term <= 99:
        raise ImportError_('"term" must be a number')
    data["term"] = term
    src = _check_sources(data, warnings)
    removed = clean_answer(data)
    if removed:
        warnings.append(f"removed {removed} citation links written inside the text (sources are cited through the sources lists)")
    redirects = sum(1 for x in data["sources"] if x.get("redirect"))
    if redirects:
        warnings.append(f"{redirects} sources link to a search tool's redirect, not the page itself: they may stop working")
    if kind == "bill":
        bill = str(data.get("bill") or "")
        if not con.execute("SELECT 1 FROM bills WHERE term=? AND bill=?", (term, bill)).fetchone():
            raise ImportError_(f"bill {bill!r} of the {term}th Saeima is not in the database")
        texts = {r[0]: r[1] for r in con.execute("SELECT id, text FROM speeches WHERE term=? AND bill=? AND kind='member'", (term, bill))}
        if restoring:
            texts = _AnySpeech(texts)
        for key in ("summary", "outcome"):
            v = data.get(key)
            if isinstance(v, str):
                v = {"text": v, "sources": []}
            elif v and not isinstance(v, dict):
                warnings.append(f"{key} is not in the format asked for and was dropped")
                v = None
            data[key] = {"text": str((v or {}).get("text") or ""), "sources": _refs((v or {}).get("sources"), src, texts, warnings, key)} if v else None
        for key in ("what_changes", "who_is_affected", "background"):
            data[key] = [{"text": str(x.get("text") or ""), "sources": _refs(x.get("sources"), src, texts, warnings, key)}
                         for x in _list(data.get(key)) if isinstance(x, dict) and x.get("text")]
        data["timeline"] = [{"date": str(x.get("date") or ""), "event": str(x.get("event") or ""),
                             "sources": _refs(x.get("sources"), src, texts, warnings, "timeline")}
                            for x in _list(data.get("timeline")) if isinstance(x, dict) and x.get("event")]
        args = []
        for a in _list(data.get("arguments")):
            if not isinstance(a, dict) or not a.get("text"):
                continue
            named = [str(s).removeprefix("SPEECH:") for s in _list(a.get("speeches"))]
            unknown = [s for s in named if s not in texts]
            if unknown:
                warnings.append(f"argument {a.get('id')}: {len(unknown)} unknown speech ids dropped")
            args.append({"id": str(a.get("id") or f"A{len(args) + 1}"), "side": a.get("side") if a.get("side") in ("for", "against", "other") else "other",
                         "text": str(a["text"]), "parties": [str(p) for p in _list(a.get("parties"))],
                         "speeches": [s for s in named if s in texts]})
        data["arguments"] = args
        speeches = []
        for s in _list(data.get("speeches")):
            if isinstance(s, dict):  # the export writes the ids as SPEECH:<id>
                s["id"] = str(s.get("id") or "").removeprefix("SPEECH:")
            if not isinstance(s, dict) or s["id"] not in texts:
                warnings.append(f"speech {s.get('id') if isinstance(s, dict) else s!r} is not part of this bill and was dropped")
                continue
            quote = str(s.get("quote") or "")
            text = texts.get(s["id"])
            quote_ok = bool(quote) and (_norm(quote) in _norm(text) if text is not None else bool(s.get("quote_ok")))
            if quote and not quote_ok:
                warnings.append(f"speech {s['id']}: quote not found word for word in the speech (kept, marked unverified)")
            claims = []
            for c in _list(s.get("claims")):
                if not isinstance(c, dict) or not c.get("claim"):
                    continue
                verdict = c.get("verdict") if c.get("verdict") in VERDICTS else "unverifiable"
                refs = _refs(c.get("sources"), src, texts, warnings, f"claim in {s['id']}")
                if verdict != "unverifiable" and not [r for r in refs if not r.startswith("SPEECH:")]:
                    warnings.append(f"speech {s['id']}: a '{verdict}' claim has no source, so it is shown as unverifiable")
                    verdict = "unverifiable"
                claims.append({"claim": str(c["claim"]), "verdict": verdict, "explanation": str(c.get("explanation") or ""), "sources": refs})
            speeches.append({"id": s["id"], "stance": s.get("stance") if s.get("stance") in STANCES else "unclear",
                             "quote": quote or None, "quote_ok": quote_ok, "arguments": [str(a) for a in _list(s.get("arguments"))], "claims": claims})
        data["speeches"] = speeches
        key = f"{term}-{bill.replace('/', '_')}"
    else:
        party = str(data.get("party") or "")
        known = {p["id"]: p for p in promises or [] if p["term"] == term and p["code"] == party}
        if not known:
            raise ImportError_(f"no promises of {party!r} in the {term}th Saeima")
        items = []
        for p in _list(data.get("promises")):
            if not isinstance(p, dict) or str(p.get("id")) not in known:
                warnings.append(f"promise {p.get('id') if isinstance(p, dict) else p!r} is unknown and was dropped")
                continue
            ev = []
            for r in _list(p.get("evidence")):
                r = str(r)
                if r.startswith("SPEECH:") and not restoring and not con.execute("SELECT 1 FROM speeches WHERE id=?", (r[7:],)).fetchone():
                    warnings.append(f"{p['id']}: unknown speech {r} dropped")
                elif r.startswith("BILL:") and not con.execute("SELECT 1 FROM bills WHERE bill=?", (r[5:],)).fetchone():
                    warnings.append(f"{p['id']}: unknown bill {r} dropped")
                elif r.startswith(("SPEECH:", "BILL:")) or r in src or r in OFFICIAL_IDS:
                    ev.append(r)
                else:
                    warnings.append(f"{p['id']}: unknown source {r!r} dropped")
            status = p.get("status") if p.get("status") in STATUSES else "unclear"
            if status not in ("unclear", "no_action") and not ev:
                warnings.append(f"{p['id']}: '{status}' has no evidence, so it is shown as unclear")
                status = "unclear"
            items.append({"id": p["id"], "status": status, "explanation": str(p.get("explanation") or ""), "evidence": ev})
        missing = len(known) - len(items)
        if missing:
            warnings.append(f"{missing} of {len(known)} promises have no verdict in the answer")
        data["promises"] = items
        data["party"] = party
        key = f"{term}-{re.sub(r'[^A-Za-z]', '', party).lower()}"
    if not _has_content(data):
        raise ImportError_("the answer holds nothing usable (no verdict, summary or stance survived the checks)")
    model = str(data.get("model") or "").strip()
    data["model"] = (model if model and not model.lower().startswith("the ai model you are") else "unknown model")[:80]
    data["_key"] = key
    return data, warnings


def _has_content(data: dict) -> bool:
    if data["kind"] == "promises":
        return bool(data["promises"])
    return any(data.get(k) for k in ("summary", "outcome", "what_changes", "who_is_affected", "background", "timeline", "arguments", "speeches"))


def store(data: dict, warnings: list[str], filename: str) -> Path:
    now = datetime.now(timezone.utc)
    data["_imported"] = now.isoformat(timespec="seconds")
    data["_file"] = filename
    data["_warnings"] = warnings
    data["_source"] = data.get("_source") if data.get("_source") in SOURCES else "file"
    data.pop("_id", None)
    d = STORE / data["kind"] / data["_key"]
    d.mkdir(parents=True, exist_ok=True)
    path = d / (now.strftime("%Y%m%dT%H%M%S%f") + ".json")  # sorts after the older second-only names
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _seen["version"] = None
    return path


SOURCES = {"code": "asked through Claude Code on this computer", "api": "asked through the Claude API", "paste": "pasted from the clipboard", "file": "imported from a file"}


_seen = {"at": 0.0, "version": None}


def version() -> tuple:
    """Changes when an answer is added, changed or deleted: at once through this app, within two seconds by other means
    (in Docker, looking at each file takes a moment, so not on every request)."""
    if _seen["version"] is None or time.monotonic() - _seen["at"] > 2:
        _seen.update(at=time.monotonic(), version=tuple(sorted((f.relative_to(STORE).as_posix(), f.stat().st_mtime_ns)
                                                               for f in STORE.glob("*/*/*.json"))))
    return _seen["version"]


def language(data: dict) -> str:
    """"lv" or "en": which language an answer is written in, by its smallest words. Latvian letters say little: an English
    answer is full of Latvian names."""
    texts = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in TEXT_KEYS and isinstance(v, str):
                    texts.append(v)
                elif k not in ("sources", "claims"):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    words = re.findall(r"\w+", " ".join(texts).lower())
    count = lambda few: sum(w in few for w in words)  # noqa: E731
    return "lv" if count({"un", "ir", "ar", "par", "no", "uz", "ka", "kas", "lai", "bet"}) > count({"the", "and", "of", "to", "in", "that", "is", "a", "it", "by"}) else "en"


_cleaned: dict[Path, tuple] = {}  # file → (its time and size, the cleaned answer as JSON)


def _load(f: Path) -> dict | None:
    try:
        s = f.stat()
        sign, kept = (s.st_mtime_ns, s.st_size), _cleaned.get(f)
        if kept and kept[0] == sign:
            return json.loads(kept[1])  # a fresh copy: callers add to it
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    clean_answer(data)  # answers imported before the cleaning existed
    data["_id"] = f.relative_to(STORE).as_posix()
    data["_source"] = data.get("_source") or "file"
    if data["_source"] in ("code", "api") and not data.get("_effort"):  # before the effort could be chosen
        data["_effort"] = "medium" if data.get("kind") == "archive" else "high"
    data["_lang"] = data.get("lang") or language(data)
    _cleaned[f] = (sign, json.dumps(data, ensure_ascii=False))
    return data


def answers(kind: str, key: str) -> list[dict]:
    """The newest answer of every AI (model, effort, language and how it came in) for a bill or a party, newest first.
    Older answers of the same AI stay on disk and in the Methods list, but are not shown next to the data."""
    if not re.fullmatch(r"[\w-]{1,80}", key):  # it comes from the address of a page: never a path to somewhere else
        return []
    d = STORE / kind / key
    seen, out = set(), []
    for f in sorted(d.glob("*.json"), reverse=True) if d.is_dir() else []:
        data = _load(f)
        if not data:
            continue
        who = (re.sub(r"\s+", " ", str(data.get("model") or "")).strip().lower(), data["_source"], data.get("_effort"), data["_lang"])
        if who in seen:
            continue
        seen.add(who)
        out.append(data)
    return out


def latest(kind: str, key: str) -> dict | None:
    got = answers(kind, key)
    return max(got, key=lambda a: a["_id"]) if got else None


def everything() -> list[dict]:
    """Every stored answer, newest first."""
    return [d for f in sorted(STORE.glob("*/*/*.json"), key=lambda p: p.name, reverse=True) if (d := _load(f))]


def listing() -> list[dict]:
    out = []
    for d in everything():
        out.append({"path": d["_id"], "kind": d.get("kind"), "key": d.get("_key"), "term": d.get("term"),
                    "bill": d.get("bill"), "party": d.get("party"), "question": d.get("question"), "lang": d["_lang"], "model": d.get("model"), "effort": d.get("_effort"), "imported": d.get("_imported"),
                    "file": d.get("_file"), "source": d["_source"], "cost": (d.get("_usage") or {}).get("cost"),
                    "warnings": len(d.get("_warnings") or [])})
    return out


def delete(rel: str) -> None:
    path = (STORE / rel).resolve()
    if STORE.resolve() not in path.parents or path.suffix != ".json":
        raise ImportError_("not an enrichment file")
    path.unlink()
    _seen["version"] = None
    _cleaned.pop(STORE / rel, None)
    if not any(path.parent.iterdir()):
        path.parent.rmdir()
