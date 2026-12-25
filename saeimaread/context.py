"""Official context: election programmes, sitting agendas, bills and their explanatory memos.

    programmes  CVK election programmes of the lists that won seats (2018, 2022, 2026)  -> data/index/programmes.json
    agendas     Titania agenda of every sitting: which bill (e.g. 22/Lp15) each item is  -> data/index/agendas.json
    bills       Titania bill pages: stages, dates, results, committee, documents, likumi.lv link
    memos       the explanatory memo (anotācija) text from the bill's first document (PDF/DOCX/EDOC)

Bill pages and memos are fetched for the 15th Saeima during an update and on demand (when a bill is opened
or exported in the app) for older terms, so a full crawl does not download thousands of PDFs.

Usage:  python -m saeimaread.context [--terms 15 14 13 12] [--bills]
"""
from __future__ import annotations

import argparse
import html as htmllib
import io
import json
import re
import urllib.parse
import zipfile
from datetime import date, timedelta
from pathlib import Path

from .common import RAW, ROOT, TITANIA, _session, fetch, throttle
from .crawl import still_changing
from .parse import fold

INDEX = ROOT / "data" / "index"
BILLS = RAW / "bills"
BILL_NR = re.compile(r"^\d+/(?:Lp|Lm|P|J|I|Pl)\d+$")


def strip_tags(fragment: str) -> str:
    t = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</tr>", "\n", fragment, flags=re.I)
    t = htmllib.unescape(re.sub(r"<[^>]+>", " ", t)).replace("\xa0", " ")
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in t.splitlines()).strip()


# ------------------------------------------------------------------ election programmes
CVK26 = "https://dati.cvk.lv/SV2026/"
ARCHIVE = "https://archive.cvk.lv"
ELECTION_YEAR = {13: 2018, 14: 2022, 15: 2026}
# list name (folded) -> faction code used in the transcripts
LIST_CODES = [
    (r"apvienotais saraksts", "AS"), (r"pirmaja vieta", "LPV"), (r"suverena vara|jaunlatviesi", "SV/AJ"),
    (r"nacionala\w* apvienib", "NA"), (r"progresivie", "PRO"), (r"jauna vienotiba", "JV"),
    (r"zalo un zemnieku", "ZZS"), (r"stabilitatei", "ST!"), (r"konservativ", "JK"), (r"kpv", "KPV LV"),
    (r"attistibai\s*/\s*par", "AP!"), (r"saskana", "SASKAŅA"),
]
# a party renamed mid-term appears under several codes in the transcripts
FACTION_GROUP = {"JK": ["JK", "Konservatīvie"]}


def list_code(name: str) -> str | None:
    f = fold(name)
    return next((code for rx, code in LIST_CODES if re.search(rx, f)), None)


def _programmes_2026() -> list[dict]:
    idx = fetch(CVK26 + "kandidatu-saraksti/", RAW / "cvk" / "saraksti.html").decode("utf-8", "replace")
    out = []
    for href in sorted(set(re.findall(r'href="(?:\.\./)*(kandidatu-saraksti/[\w-]+/)"', idx))):
        if re.search(r"/(riga|vidzeme|latgale|kurzeme|zemgale)/$", href):
            continue  # region pages
        page = fetch(CVK26 + href, RAW / "cvk" / (re.sub(r"\W+", "_", href) + ".html")).decode("utf-8", "replace")
        i, j = page.find('id="prog-tab-pane"'), page.find('id="statistics-tab-pane"')
        if i < 0:
            continue
        name = re.search(r'<h3 class="mt-3 mb-3">\s*(?:\d+\.)?\s*(.*?)</h3>', page, re.S)  # "5. Nacionālā apvienība …"
        text = strip_tags(page[page.find(">", i) + 1:j])
        out.append({"list": strip_tags(name.group(1)) if name else href.split("/")[-2].replace("-", " "),
                    "slug": href.split("/")[-2], "text": text, "url": CVK26 + href})
    return out


def _programmes_2022() -> list[dict]:
    base = f"{ARCHIVE}/sv2022/Api/"
    ver = json.loads(fetch(base + "DataVersions", RAW / "cvk" / "2022" / "versions.json"))["candidateListsVersion"]["id"]
    lists = json.loads(fetch(f"{base}{ver}/CandidateLists", RAW / "cvk" / "2022" / "lists.json"))["candidateLists"]
    out = []
    for cl in lists:
        d = json.loads(fetch(f"{base}{ver}/CandidateList/{cl['id']}", RAW / "cvk" / "2022" / f"{cl['id']}.json"))["candidateList"]
        out.append({"list": d["name"], "text": (d.get("electionProgram") or "").replace("\r\n", "\n").strip(),
                    "url": f"{ARCHIVE}/sv2022/kandidatu-saraksti/{cl['id']}"})
    return out


def _post_cached(url: str, params: dict, dest: Path) -> bytes:
    if dest.exists():
        return dest.read_bytes()
    throttle()
    r = _session().post(url, params=params, data=b"", timeout=120)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return r.content


def _programmes_2018() -> list[dict]:
    base = f"{ARCHIVE}/sv2018/"
    key = json.loads(fetch(base + "Api/Versions", RAW / "cvk" / "2018" / "versions.json"))["candidateListKey"]
    lists = json.loads(_post_cached(base + "CandidateLists", {"versionKey": key}, RAW / "cvk" / "2018" / "lists.json"))["candidateLists"]
    out = []
    for n, cl in enumerate(lists):
        d = json.loads(_post_cached(base + "CandidateLists/CandidateList", {"id": cl["id"], "versionKey": key},
                                    RAW / "cvk" / "2018" / f"list{n}.json"))["candidateList"]
        out.append({"list": d["name"].strip('"'), "text": (d.get("electionProgram") or "").replace("\r\n", "\n").strip(),
                    "url": f"{ARCHIVE}/sv2018/"})
    return out


def fetch_programmes(factions_by_term: dict[int, set[str]]) -> list[dict]:
    """Programmes of the lists whose deputies sat in each term (12th Saeima: CVK archive has no programmes)."""
    out = []
    for term, fn in ((15, _programmes_2026), (14, _programmes_2022), (13, _programmes_2018)):
        try:
            lists = fn()
        except Exception as e:  # optional: the promise tracker just lacks that term
            print(f"  ! programmes {term}: {type(e).__name__}: {e}")
            continue
        for p in lists:
            code = list_code(p["list"]) or list_code(p.get("slug", "").replace("-", " "))
            if code and p["text"] and set(FACTION_GROUP.get(code, [code])) & factions_by_term.get(term, set()):
                out.append({"term": term, "year": ELECTION_YEAR[term], "code": code, **p})
    return out


# ------------------------------------------------------------------ agendas
def _dk(term: int) -> str:
    return f"{TITANIA}/LIVS{term}/saeimalivs2_dk.nsf" if term >= 15 else f"{TITANIA}/LIVS{term}/SaeimaLIVS2_DK.nsf"


def agenda_ids(term: int) -> dict[str, list[str]]:
    """date -> agenda ids, from the term's sitting calendar."""
    h = fetch(f"{_dk(term)}/DK?ReadForm&calendar=1", RAW / "agendas" / f"calendar{term}.html", refresh=True).decode("utf-8", "replace")
    out: dict[str, list[str]] = {}
    for y, m, d, nr in re.findall(r'dCC\("\d+","(\d{4})","(\d{1,2})","(\d{1,2})","\d*","\d*","([0-9a-f-]{36})"\)', h):
        day = f"{y}-{int(m):02d}-{int(d):02d}"
        if nr not in out.setdefault(day, []):
            out[day].append(nr)
    return out


ITEM = re.compile(r'drawDKP_Pr\("[^"]*","[^"]*","(?P<title>.*?)","(?P<bill>\d+/[A-Za-z]+\d+)","[^"]*","(?P<unid>[0-9A-F]{32})",'
                  r'"(?P<submitter>[^"]*)","(?P<committee>[^"]*)","(?P<result>[^"]*)"(?:,"(?P<stage>\d*)")?')


UT_ITEM = re.compile(r'drawDKP_UT\("[^"]*","[^"]*","([^"]*)"(?:(?:,"[^"]*"){5},"([^"]*)")?')


def parse_agenda(h: str) -> list[dict]:
    """Agenda items; motions to change the agenda ("…iekļaušanu darba kārtībā") come along marked as motions,
    since they name bills (with their numbers) that a sitting then debated. Stage: 1 = referral to committee,
    2, 3, 4 = first, second, third reading."""
    items, seen = [], set()
    for m in UT_ITEM.finditer(h):
        text = htmllib.unescape(urllib.parse.unquote(m.group(1)))
        nr = re.search(r"\((\d+/[A-Za-z]+\d+)\)", text)
        if nr and (nr.group(1), text) not in seen:
            seen.add((nr.group(1), text))
            items.append({"title": text, "bill": nr.group(1), "submitter": "", "committee": "",
                          "result": strip_tags(htmllib.unescape(urllib.parse.unquote(m.group(2) or ""))), "motion": True})
    dec = lambda v: htmllib.unescape(urllib.parse.unquote(v) if re.search(r"%[0-9A-F]{2}", v) else v).strip()
    for m in ITEM.finditer(h):
        title = dec(m.group("title"))
        result = strip_tags(dec(m.group("result")))
        key = (m.group("bill"), result, m.group("stage"))
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": title, "bill": m.group("bill"), "submitter": dec(m.group("submitter")),
                      "committee": dec(m.group("committee")).replace("(atbildīgā)", "").replace("¤", "; ").strip(),
                      "result": result, "stage": m.group("stage") or None})
    return items


def fetch_agendas(terms: list[int], sittings: list[dict]) -> list[dict]:
    """One record per agenda item of every loaded sitting day: date, bill number, title, outcome."""
    out = []
    days = {(s["term"], s["date"]) for s in sittings if s.get("date") and s["term"] in terms}
    for term in sorted(terms):
        try:
            cal = agenda_ids(term)
        except Exception as e:
            print(f"  ! agenda calendar {term}: {type(e).__name__}: {e}")
            continue
        for _, day in sorted(d for d in days if d[0] == term):
            for nr in cal.get(day, []):
                page = RAW / "votes" / str(term) / nr / "agenda.html"
                try:
                    h = fetch(f"{_dk(term)}/DK?ReadForm&nr={nr}", page, refresh=still_changing(page, day)).decode("utf-8", "replace")
                except Exception as e:
                    print(f"  ! agenda {term} {day}: {type(e).__name__}: {e}")
                    continue
                out += [{"term": term, "date": day, "agenda_nr": nr, **it} for it in parse_agenda(h)]
    return out


# ------------------------------------------------------------------ bills
def _livs(term: int) -> str:
    return f"{TITANIA}/LIVS{term}/saeimalivs{term}.nsf"


def bill_dir(term: int, bill: str) -> Path:
    return BILLS / str(term) / bill.replace("/", "_")


def _lmp(term: int) -> str:
    return f"{TITANIA}/LIVS{term}/saeimalivs_lmp.nsf"  # draft decisions, requests, questions


def _find_unid(term: int, bill: str, d: Path, refresh: bool) -> tuple[str, str]:
    """(database, document id) of a bill, draft decision, request or question in Titania."""
    kind = (re.match(r"\d+/([A-Za-z]+)\d+$", bill) or [None, "Lp"])[1]
    dbs = [("livs", _livs(term)), ("lmp", _lmp(term))]
    if kind != "Lp":
        dbs.reverse()
    pat = re.compile(r'"' + re.escape(bill) + r'","([0-9A-F]{32})"')
    for name, db in dbs:
        view = fetch(f"{db}/webSasaiste?OpenView&restricttocategory={bill}", d / f"view_{name}.html", refresh=refresh).decode("utf-8", "replace")
        m = pat.search(view)
        if m:
            return db, m.group(1)
    # requests and questions are not always in that view: look them up in the term's list
    lst = {"P": "WEB_requests", "J": "WEB_questions"}.get(kind)
    if lst:
        path = BILLS / str(term) / f"_{lst}.html"
        view = fetch(f"{_lmp(term)}/{lst}?OpenView&Count=5000", path, refresh=_older(path, hours=20)).decode("utf-8", "replace")
        m = pat.search(view)
        if m:
            return _lmp(term), m.group(1)
    raise LookupError(f"{bill} not found in Titania")


def parse_stages(h: str) -> list[dict]:
    """The status table of a Titania page. Bills: one column per stage, rows Datums / Rezultāts / Dok. nr.
    Decisions, requests and questions: columns Iesniegts / Saeimas sēde / Dok. nr. / Rezultāts, one row per sitting."""
    table = re.search(r'id="mainInfoTable"[^>]*>(.*?)</TABLE>', h, re.S | re.I)
    if not table:
        return []
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(1), re.S | re.I)
    cells = [[strip_tags(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S | re.I)] for r in rows]
    cells = [c for c in cells if c]
    if not cells:
        return []
    if cells[0][0] and "Rezultāts" in cells[0]:  # one row per sitting
        col = {name: i for i, name in enumerate(cells[0])}
        get = lambda row, name: (row[col[name]] if name in col and col[name] < len(row) else "") or None
        out = []
        for row in cells[1:]:
            if get(row, "Iesniegts") and not out:
                out.append({"stage": "Iesniegts", "date": get(row, "Iesniegts"), "result": None, "docs": None})
            out.append({"stage": "Saeimas sēde", "date": get(row, "Saeimas sēde"), "result": get(row, "Rezultāts"), "docs": get(row, "Dok. nr.")})
        return out
    head = next((c for c in cells if not c[0]), cells[0])
    pick = lambda label: next((c for c in cells if c[0].startswith(label)), [])
    dates, results, docs = pick("Datums"), pick("Rezultāts"), pick("Dok. nr")
    return [{"stage": name, "date": (dates[i] if i < len(dates) else "") or None,
             "result": (results[i] if i < len(results) else "") or None,
             "docs": (docs[i] if i < len(docs) else "") or None} for i, name in enumerate(head[1:], 1)]


def fetch_bill(term: int, bill: str, refresh: bool = False) -> dict:
    """Stages with dates and results, committee, rapporteur, submitters, documents and the likumi.lv link."""
    d = bill_dir(term, bill)
    db, unid = _find_unid(term, bill, d, refresh)
    url = f"{db}/0/{unid}?OpenDocument"
    h = fetch(url, d / "bill.html", refresh=refresh).decode("utf-8", "replace")
    info = {"term": term, "bill": bill, "url": url}
    title = re.search(r"#\s*" + re.escape(bill) + r":\s*(.*?)<", h)
    info["title"] = strip_tags(title.group(1)) if title else None
    info["stages"] = parse_stages(h)
    text = strip_tags(h)
    labels = r"(?:Atbildīgā komisija|Referents|Iesniedzēji|Šobrīd spēkā|Saeimas sēdes dokumenti|Dokumenti|Stenogramma|Dok\. nr)"
    for key, label in (("committee", "Atbildīgā komisija"), ("rapporteur", "Referents"), ("submitters", "Iesniedzēji")):
        m = re.search(label + r":\s*(.+?)\s*(?=" + labels + r"|$)", text, re.S)
        info[key] = re.sub(r"\s+", " ", m.group(1)).strip() if m else None
    likumi = re.search(r'href="(https?://(?:www\.)?likumi\.lv/[^"]+)"', h)
    info["likumi_url"] = likumi.group(1) if likumi else None
    info["documents"] = [{"url": TITANIA + u if u.startswith("/") else u, "label": strip_tags(lbl)}
                         for u, lbl in re.findall(r'<a[^>]+href=[\'"]([^\'"]+OpenDocument)[\'"][^>]*>(.*?)</a>', h, re.S)]
    return info


# ------------------------------------------------------------------ explanatory memos
MEMO_HEAD = re.compile(r"^.{0,140}(?:anotācij|sākotnējās ietekmes novērtējuma ziņojum).{0,60}$", re.I | re.M)


def _text_of_file(name: str, data: bytes) -> str:
    low = name.lower()
    if low.endswith(".pdf"):
        from pypdf import PdfReader

        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    if low.endswith((".docx", ".odt")):
        z = zipfile.ZipFile(io.BytesIO(data))
        xml = z.read("word/document.xml" if low.endswith(".docx") else "content.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>|</text:p>|</text:h>", "\n", xml)
        return htmllib.unescape(re.sub(r"<[^>]+>", "", xml))
    if low.endswith((".edoc", ".asice", ".bdoc")):  # signed container: the document is inside
        z = zipfile.ZipFile(io.BytesIO(data))
        inner = [n for n in z.namelist() if n.lower().endswith((".pdf", ".docx", ".odt")) and not n.startswith("META-INF")]
        return "\n".join(_text_of_file(n, z.read(n)) for n in inner)
    raise ValueError(f"unsupported document type: {name}")


def memo_part(text: str) -> tuple[str, bool]:
    """The memo itself, from its heading on (the file also holds a cover letter and the bill text),
    and whether a memo heading was found at all."""
    text = re.sub(r"[ \t]+\n", "\n", text)
    start = text.find("Likumprojekts")
    heads = [m for m in MEMO_HEAD.finditer(text) if m.start() > max(start, 0) and not re.search(r"\buz \d+ lp", m.group(0))]
    return (text[heads[0].start():] if heads else text).strip(), bool(heads)


def pick_docs(docs: list[dict]) -> tuple[list[dict], list[dict]]:
    """The documents to read a memo from, best first: memo-labelled ones, then the proposal's own text
    ("LP teksts", "Lēmumprojekta teksts", "Pieprasījuma teksts"…); plain copies before signed or scanned ones."""
    # "ziņojums" (report) as a word: "Paziņojums" (a notice) contains it too
    memo = [x for x in docs if re.search(r"anotācij|(?<![\wāčēģīķļņšūž])ziņojum", x["label"], re.I)]
    text = [x for x in docs if re.search(r"(?<![\wāčēģīķļņšūž])teksts(?![\wāčēģīķļņšūž])", x["label"]) and x not in memo
            and not re.sub(r"^\[Nr\.[^\]]*\]\s*", "", x["label"]).startswith(("Likuma teksts", "Paziņojuma teksts"))]
    rank = lambda x: (bool(re.search(r"parakstīts|skenēts", x["label"])), "Word" not in x["label"])
    return sorted(memo, key=rank)[:2], sorted(text, key=rank)[:2]


MEMO_CHARS = 200_000  # the longest memo so far has 50,000


def fetch_memo(info: dict, refresh: bool = False) -> dict:
    """The explanatory memo of a bill as text (kind "memo"), else the bill text itself (kind "bill_text"),
    cached next to the bill page; the downloaded file is not kept."""
    d = bill_dir(info["term"], info["bill"])
    cache = d / "memo.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text(encoding="utf-8"))
    memo_docs, text_docs = pick_docs(info.get("documents", []))
    memo = {"text": None, "kind": None, "url": None, "label": None, "error": "no bill document"}
    old = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    failed = False
    for doc in memo_docs + text_docs:
        (d / "memo_doc.html").unlink(missing_ok=True)  # the page of another document is no copy of this one
        try:
            page = fetch(doc["url"], d / "memo_doc.html", refresh=True).decode("utf-8", "replace")
            files = re.findall(r'href=[\'"]([^\'"]+/\$FILE/[^\'"]+)[\'"]', page)
            if not files:
                continue
            furl = TITANIA + files[0] if files[0].startswith("/") else files[0]
            data = fetch(furl, d / "memo.bin", refresh=True)
            text, found = memo_part(_text_of_file(urllib.parse.unquote(furl.rsplit("/", 1)[-1]), data))
            if len(text.strip()) < 40:  # a decision can be two sentences long; less than this is a scan
                memo["error"] = "no text in the document (a scan?)"
                continue
            found = found or doc in memo_docs
            new = {"text": text[:MEMO_CHARS], "length": len(text), "kind": "memo" if found else "bill_text", "url": furl, "label": doc["label"], "error": None}
            if found or memo["text"] is None:
                memo = new
            if found:
                break
        except Exception as e:
            failed = True
            if memo["text"] is None:
                memo["error"] = f"{type(e).__name__}: {e}"
        finally:
            (d / "memo.bin").unlink(missing_ok=True)
    if old.get("text") and (memo["text"] is None or failed and old.get("kind") == "memo" != memo["kind"]):
        return old  # Titania did not answer: the memo read before is still the memo
    cache.write_text(json.dumps(memo, ensure_ascii=False), encoding="utf-8")
    return memo


def _older(path: Path, hours: float) -> bool:
    import time

    return not path.exists() or time.time() - path.stat().st_mtime > hours * 3600


def bill_context(term: int, bill: str, with_memo: bool = True) -> dict:
    """Bill page plus memo, fetched now if not cached (used by the app and the LLM export)."""
    info = fetch_bill(term, bill)
    if with_memo:
        info["memo"] = fetch_memo(info)
    return info


# ------------------------------------------------------------------ main
def factions_in_transcripts() -> dict[int, set[str]]:
    """Factions that spoke in each term (deputy lists only show today's faction, and dissolved ones not at all)."""
    from collections import Counter

    from .common import PROCESSED

    seen: dict[int, Counter] = {}
    for f in PROCESSED.glob("*/speeches.json"):
        for sp in json.loads(f.read_text(encoding="utf-8")):
            if sp.get("kind") == "member" and sp.get("faction"):
                seen.setdefault(sp["term"], Counter())[sp["faction"]] += 1
    out = {t: {f for f, n in c.items() if n >= 20 and f != "IND"} for t, c in seen.items()}
    for code, group in FACTION_GROUP.items():
        for fs in out.values():
            if fs & set(group):
                fs.add(code)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terms", nargs="+", type=int, default=[15, 14, 13, 12])
    ap.add_argument("--bills", action="store_true", help="also fetch bill pages and memos of debated 15th-Saeima bills")
    args = ap.parse_args(argv)
    sittings = json.loads((INDEX / "sittings.json").read_text(encoding="utf-8"))["sittings"]
    factions = factions_in_transcripts()

    progs = fetch_programmes(factions)
    (INDEX / "programmes.json").write_text(json.dumps(progs, ensure_ascii=False, indent=1), encoding="utf-8")
    listed = ", ".join(f"{p['term']}:{p['code']}" for p in progs)
    print(f"programmes: {len(progs)} ({listed})")

    path = INDEX / "agendas.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    items = [x for x in old if x["term"] not in args.terms] + fetch_agendas(args.terms, sittings)
    path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"agendas: {len(items)} items, {len({x['bill'] for x in items})} bills/decisions")

    if args.bills and 15 in args.terms:
        last = {}
        for x in items:
            if x["term"] == 15 and "/Lp" in x["bill"]:
                last[x["bill"]] = max(last.get(x["bill"], ""), x["date"])
        recent = (date.today() - timedelta(days=21)).isoformat()
        n = 0
        for i, b in enumerate(sorted(last), 1):
            try:
                # a bill still moving through readings gets a fresh page once a day; a memo is fetched once,
                # and retried daily while the bill has none (new bills get their documents a little later)
                d = bill_dir(15, b)
                info = fetch_bill(15, b, refresh=last[b] >= recent and _older(d / "bill.html", hours=20))
                memo = d / "memo.json"
                stale = memo.exists() and not json.loads(memo.read_text(encoding="utf-8")).get("text") and _older(memo, hours=20)
                fetch_memo(info, refresh=stale)
                n += 1
            except Exception as e:
                print(f"  ! bill {b}: {type(e).__name__}: {e}", flush=True)
            if i % 25 == 0:
                print(f"  bills {i}/{len(last)}", flush=True)
        print(f"bills: {n}/{len(last)} 15th-Saeima bill pages and memos")


if __name__ == "__main__":
    main()
