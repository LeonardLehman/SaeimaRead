"""Discover and download sittings for several Saeima terms.

  15th Saeima: every sitting page -> edited transcript(s) or the unedited live
               transcript, Titania agenda with per-deputy votes.
  12th-14th:   every edited transcript in the term's transcript list (text only;
               the per-deputy votes are a long download of their own: see votes.py).
  Deputies:    term lists for 15 and 14, plus each 15th-Saeima deputy's profile
               (it lists the other terms they served in -> new vs returning).

Writes data/index/sittings.json and data/index/deputies.json; raw files are cached
in data/raw/ (1 request/second). Settings for single sittings (keep the unedited
transcript, download audio) live in sittings.json.

Usage:  python -m saeimaread.crawl [--terms 15 14] [--limit N] [--audio]
"""
from __future__ import annotations

import argparse
import html as htmllib
import json
import re
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from . import common
from .common import RAW, ROOT, SAEIMA, TITANIA, fetch

INDEX = ROOT / "data" / "index"
INDEX.mkdir(parents=True, exist_ok=True)

MONTHS = {"janv": 1, "febr": 2, "mart": 3, "apr": 4, "maij": 5, "jūn": 6, "jun": 6, "jūl": 7, "jul": 7,
          "aug": 8, "sept": 9, "okt": 10, "nov": 11, "dec": 12}
# "2023. gada 8. un 9. martā" is a sitting over two days: the first one counts
DATE_RE = re.compile(r"(\d{4})\s*\.?\s*(?:gada|g\.)\s*(\d{1,2})\s*\.?\s*(?:(?:un|,|–)\s*\d{1,2}\s*\.?\s*)*([a-zāčēģīķļņšūž]{3,})", re.I)


def page_text(h: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", h))).replace("\xa0", " ").strip()


def parse_date(text: str, last: bool = True) -> str | None:
    found = []
    text = re.sub(r"(20\d)\s(?=\d\s*\.?\s*gada)", r"\1", text.replace("-", " ").replace("\xa0", " "))  # "202 6 . gada"
    for y, d, m in DATE_RE.findall(text):
        mm = next((v for k, v in MONTHS.items() if m.lower().startswith(k)), None)
        if mm:
            found.append(f"{int(y):04d}-{mm:02d}-{int(d):02d}")
    if not found:
        return None
    return found[-1] if last else found[0]


def sitting_date(title: str) -> str | None:
    """The day of a sitting from its title. A date in brackets is of the agenda or of an earlier plan:
    "sēde 2023. gada 16. martā (2023. gada 9. marta darba kārtība)"."""
    return parse_date(re.sub(r"\([^)]*\)", " ", title)) or parse_date(title)


def kind_of(title: str) -> str:
    t = title.lower()
    if "jautājum" in t or "jautajum" in t:
        return "questions"
    if "svinīg" in t or "sviniga" in t:
        return "ceremonial"
    if "ārkārtas" in t or "arkartas" in t:
        return "extraordinary"
    if "turpinājum" in t or "turpinajum" in t:
        return "continuation"
    return "regular"


def h1(h: str) -> str:
    m = re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
    return page_text(m.group(1)) if m else ""


def slug(url: str) -> str:
    return url.rstrip("/").split("/")[-1]


# ------------------------------------------------------------------ term 15: sitting pages
# The lists of sittings must come from the site: with the saved copies an update without a connection would end well and
# say that the newest data is in.
def discover_15(limit: int | None) -> list[dict]:
    lst = fetch(f"{SAEIMA}/lv/sasaukumi/15-saeima/saeimas-sedes/", RAW / "index" / "15-sedes.html", refresh=True, saved_ok=False).decode()
    pages = sorted(set(re.findall(r'href="(/lv/sasaukumi/15-saeima/saeimas-sedes/[^"/]+/)"', lst)))
    out = []
    for p in pages[: limit or None]:
        try:
            h = fetch(SAEIMA + p, RAW / "index" / "15" / f"{slug(p)}.html", refresh=True).decode()
        except Exception as e:  # a new sitting whose page fails joins at the next update; it does not stop this one
            print(f"  ! {SAEIMA + p}: {type(e).__name__}: {e}", flush=True)
            continue
        nr = re.search(r"saeimalivs2_dk\.nsf/DK\?ReadForm&(?:amp;)?nr=([0-9a-f-]{36})", h)
        edited = sorted(set(re.findall(r'href="(/lv/sasaukumi/15-saeima/stenogrammas/[^"]+/)"', h)))
        unedited = sorted(set(re.findall(r'href="(/lv/neredigeta-stenogramma/[^"]+/)"', h)))
        title = h1(h)
        base = {"term": 15, "sitting_page": SAEIMA + p, "sitting_title": title,
                "agenda_nr": nr.group(1) if nr else None, "kind": kind_of(title)}
        if edited:
            for e in edited:
                out.append({**base, "transcript": SAEIMA + e, "source": "edited"})
        for u in unedited:
            out.append({**base, "transcript": SAEIMA + u, "source": "unedited"})
        if not edited and not unedited:
            out.append({**base, "transcript": None, "source": None})
    return out


# ------------------------------------------------------------------ earlier terms: the term's transcript list
def discover_edited(term: int, limit: int | None) -> list[dict]:
    lst = fetch(f"{SAEIMA}/lv/sasaukumi/{term}-saeima/stenogrammas/", RAW / "index" / f"{term}-stenogrammas.html", refresh=True, saved_ok=False).decode()
    pages = sorted(set(re.findall(rf'href="(/lv/sasaukumi/{term}-saeima/stenogrammas/[^"/]+/)"', lst)))
    return [{"term": term, "sitting_page": None, "sitting_title": None, "agenda_nr": None, "kind": None,
             "transcript": SAEIMA + p, "source": "edited"} for p in pages[: limit or None]]


# ------------------------------------------------------------------ transcripts
def transcript_path(s: dict) -> Path:
    return RAW / "transcripts" / str(s["term"]) / (slug(s["transcript"]) + (".json" if s["source"] == "unedited" else ".html"))


@contextmanager
def as_before_on_error(*paths: Path):
    """A page fetched anew that turns out to be unusable must not replace the good copy that the known data refers to."""
    before = {p: p.read_bytes() for p in paths if p.exists()}
    try:
        yield
    except Exception:
        for p, content in before.items():
            p.write_bytes(content)
        raise


def fetch_transcript(s: dict) -> None:
    with as_before_on_error(transcript_path(s), RAW / "transcripts" / "pages" / (slug(s["transcript"]) + ".html")):
        _fetch_transcript(s)


def _fetch_transcript(s: dict) -> None:
    dest = transcript_path(s)
    if s["source"] == "unedited":
        fresh = not s.get("freeze")  # a frozen copy keeps speech numbers stable for hand labels and audio
        page = fetch(s["transcript"], RAW / "transcripts" / "pages" / (slug(s["transcript"]) + ".html"), refresh=fresh).decode()
        m = re.search(r'data-lt-src="([^"]+\.json)"', page)
        if not m:
            raise RuntimeError("no live-transcript JSON on " + s["transcript"])
        fetch(SAEIMA + m.group(1), dest, refresh=fresh)
        t = json.loads(dest.read_text(encoding="utf-8"))
        s["date"] = t["parts"][0]["start"][:10]
        s["title"] = page_text(re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S).group(1)) if "<h1" in page else s["sitting_title"]
        s["updated"] = t.get("updated")
    else:
        h = fetch(s["transcript"], dest).decode()
        s["title"] = h1(h)
        # a title without a date: the chair opens with "Sāksim izskatīt 2019. gada 6. jūnija sēdes darba kārtību"
        s["date"] = sitting_date(s["title"]) or parse_date(slug(s["transcript"])) \
            or parse_date(page_text(h.split("<article", 1)[-1])[:1500], last=False)
        if not s["date"]:
            raise ValueError(f"no date in the title or the opening words: {s['title']!r}")
    s["kind"] = s["kind"] if s.get("kind") not in (None, "regular") else kind_of(s["title"] or "")
    s["path"] = str(dest.relative_to(ROOT)).replace("\\", "/")


# ------------------------------------------------------------------ votes
def still_changing(page: Path, day: str, days: int = 14) -> bool:
    """Titania adds votes and results to an agenda during the sitting and in the days after it, so a copy saved
    before that is over must be fetched again, however late the next update runs."""
    return page.exists() and date.fromtimestamp(page.stat().st_mtime) <= date.fromisoformat(day) + timedelta(days=days)


def fetch_votes(s: dict) -> None:
    if not s.get("agenda_nr"):
        return
    base = f"{TITANIA}/LIVS{s['term']}/saeimalivs2_dk.nsf"
    adir = RAW / "votes" / str(s["term"]) / s["agenda_nr"]
    page = adir / "agenda.html"
    html = fetch(f"{base}/DK?ReadForm&nr={s['agenda_nr']}", page, refresh=still_changing(page, s["date"])).decode("utf-8", "replace")
    unids = sorted(set(re.findall(r'addVotesLink\("[0-9A-F]{32}","([0-9A-F]{32})"', html)))
    missing = 0
    for u in unids:  # one page that fails must not cost the sitting its other votes
        try:
            fetch(f"{base}/0/{u}?OpenDocument", adir / f"{u}.html")
        except Exception as e:
            missing += 1
            print(f"  ! vote {u} of {s['date']}: {type(e).__name__}: {e}", flush=True)
    if missing:
        s["votes_error"] = f"{missing} of {len(unids)} vote pages could not be downloaded; the next update tries again"
    s["votes_dir"] = str(adir.relative_to(ROOT)).replace("\\", "/")
    s["vote_records"] = len(unids)


# ------------------------------------------------------------------ deputies
def fetch_deputies(terms: list[int]) -> list[dict]:
    from .parse import parse_deputies

    deps = []
    for t in sorted(set(terms) | {15}):
        dest = RAW / f"deputies_{t}.html"
        # the sitting Saeima changes: substitutes come, members leave or change party
        def count() -> int:
            try:
                return len(parse_deputies(t))
            except ValueError:  # not even text
                return 0

        before, n = (dest.read_bytes(), count()) if dest.exists() else (None, 0)
        fetch(f"{SAEIMA}/lv/sasaukumi/{t}-saeima/deputati/", dest, refresh=t == 15)
        if n and count() < .9 * n:
            print(f"  ! the list of the {t}th Saeima's deputies has only {count()} people, {n} before: the earlier list is kept", flush=True)
            dest.write_bytes(before)
        elif not count():
            dest.unlink()  # or the next update would take this page for the list
            raise PageChanged(f"no deputies found on the page of the {t}th Saeima")
        seen = set()
        for d in parse_deputies(t):  # the page renders each card twice (grid and list views)
            if d["id"] in seen:
                continue
            seen.add(d["id"])
            d["term"] = t
            deps.append(d)
    # each person's latest profile lists their other terms with exact dates ("14. Saeima 01.11.2022.–03.11.2026.")
    from .parse import fold

    latest = {}
    for d in deps:
        k = fold(d["name"])
        if d.get("url") and (k not in latest or d["term"] > latest[k]["term"]):
            latest[k] = d
    for d in deps:
        src = latest.get(fold(d["name"]))
        if not src:
            continue
        h = fetch(src["url"], RAW / "profiles" / f"{src['id']}.html").decode()
        txt = page_text(h)
        other_txt = txt.split("Darbība citos sasaukumos", 1)[1].split("Visi parlamenta sasaukumi", 1)[0] if "Darbība citos sasaukumos" in txt else ""
        d["periods"] = [{"term": int(t), "from": a, "to": b} for t, a, b in
                        re.findall(r"(\d{1,2})\.\s*Saeima\s+(\d{2}\.\d{2}\.\d{4})\.?\s*[–-]\s*(\d{2}\.\d{2}\.\d{4})", other_txt)]
        if d["term"] != 15:
            continue
        other = txt.split("Darbība citos sasaukumos", 1)[1] if "Darbība citos sasaukumos" in txt else ""
        other = other.split("Visi parlamenta sasaukumi", 1)[0]
        d["other_terms"] = sorted({int(x) for x in re.findall(r"(\d{1,2})\.\s*Saeima", other)} - {15})
        d["new"] = not d["other_terms"]
        m = re.search(r"Ievēlēt[sa] no (?:saraksta )?(.+?)(?: Vēlēšanu| Kontakt| Frakcija| Komisij|$)", txt)
        d["elected_from"] = m.group(1).strip()[:120] if m else None
        m = re.search(r"Datums (\d{2}\.\d{2}\.\d{4})\.", txt)
        d["mandate_from"] = m.group(1) if m else None
    return deps


# ------------------------------------------------------------------ seating plan
def fetch_seats() -> dict:
    """The chamber's seating chart: the site's own geometry plus who sits where (current term only)."""
    h = fetch(f"{SAEIMA}/lv/deputati/deputatu-izvietojums-saeimas-sezu-zale/", RAW / "index" / "seating.html", refresh=True).decode()
    m = re.search(r'<script type="application/json" data-seatmap-data>(.*?)</script>', h, re.S)
    if not m:
        raise RuntimeError("no seat-map data on the seating page")
    data = json.loads(m.group(1))
    cfg = data["cfg"]
    by_pos = {(s["row"], s["nr"]): s for s in data.get("seats", [])}
    out = []
    # same geometry as the site's script: row r sits on radius base + r*gap; positions step 180/seats degrees
    # from the left; 'gaps' shift the angle, 'skip' marks aisles; the presidium is a straight row in front
    for i, row in enumerate(cfg["rows"]):
        r, n = i + 1, row["seats"]
        skip, gaps, labels = row.get("skip") or [], {int(k): v for k, v in (row.get("gaps") or {}).items()}, row.get("labels") or {}
        shift, u, ang = 0.0, 0, 180.0
        while ang > 1e-9:
            u += 1
            if u > n:
                break
            shift += gaps.get(u, 0)
            if u not in skip:
                import math
                a = math.radians(-ang + shift)
                rad = cfg["baseRadius"] + r * cfg["rowGap"]
                seat = by_pos.get((r, u))
                out.append({"row": r, "nr": u, "x": round(rad * math.cos(a) + cfg["xOffset"], 2), "y": round(rad * math.sin(a) + cfg["yOffset"], 2),
                            "angle": round(-ang + shift, 2), "name": seat["name"] if seat else None,
                            "url": SAEIMA + seat["url"] if seat else None, "label": None if seat else labels.get(str(u))})
            ang -= 180.0 / n
    pre = cfg["prezidijs"]
    for e in range(pre["count"]):
        seat = by_pos.get((0, e + 1))
        out.append({"row": 0, "nr": e + 1, "x": data["view"]["w"] / 2 - e * pre["gap"] + 2 * pre["gap"], "y": pre["y"], "angle": -90,
                    "name": seat["name"] if seat else None, "url": SAEIMA + seat["url"] if seat else None, "label": None})
    return {"view": data["view"], "seats": out, "source": f"{SAEIMA}/lv/deputati/deputatu-izvietojums-saeimas-sezu-zale/"}


# ------------------------------------------------------------------ birth years
CVK = "https://dati.cvk.lv/SV2026/"


def fetch_births(deps: list[dict]) -> dict:
    """Birth year per person: the CVK's 2026 candidate pages (official, self-declared) for the 15th Saeima,
    Wikidata (P569) for people who served only in earlier terms."""
    from .parse import fold

    out = {}
    want = {fold(d["name"]): d["name"] for d in deps if d["term"] == 15}
    # elected list first, then the candidate lists for substitutes who joined later
    pages = [fetch(CVK + "ieveletie-deputati/", RAW / "cvk" / "ievel.html").decode()]
    links = {}

    def collect(h):
        for href, label in re.findall(r'href="(?:\.\./)*kandidati/(\d+-[^"/]+)/?"[^>]*>\s*([^<]+?)\s*<', h):
            links.setdefault(fold(htmllib.unescape(label)), href)

    collect(pages[0])
    if any(k not in links for k in want):
        idx = fetch(CVK + "kandidatu-saraksti/", RAW / "cvk" / "saraksti.html").decode()
        for href in sorted(set(re.findall(r'href="(?:\.\./)*(kandidatu-saraksti/[^"#]+/)"', idx))):
            if all(k in links for k in want):
                break
            collect(fetch(CVK + href, RAW / "cvk" / (re.sub(r"\W+", "_", href) + ".html")).decode())
    for k, name in want.items():
        if k in links:
            h = fetch(CVK + "kandidati/" + links[k] + "/", RAW / "cvk" / "kandidati" / f"{links[k]}.html").decode()
            m = re.search(r"Dzimšanas gads:\s*(?:</[^>]+>\s*)*(?:<[^>]+>\s*)*(\d{4})", h)
            if m:
                out[k] = {"year": int(m.group(1)), "src": "CVK 2026 candidate data", "url": CVK + "kandidati/" + links[k] + "/"}
    # Wikidata for the rest (and as a check)
    import requests

    q = """SELECT DISTINCT ?p ?lv ?en ?b ?term WHERE { ?p p:P39 ?s . ?s ps:P39 wd:Q21191589 . ?p wdt:P569 ?b .
           OPTIONAL { ?s pq:P2937 ?t . ?t rdfs:label ?term FILTER(LANG(?term)="en") }
           OPTIONAL { ?p rdfs:label ?lv FILTER(LANG(?lv)="lv") } OPTIONAL { ?p rdfs:label ?en FILTER(LANG(?en)="en") } }"""
    r = requests.get("https://query.wikidata.org/sparql", params={"query": q}, timeout=120,
                     headers={"Accept": "application/sparql-results+json", "User-Agent": "SaeimaRead/0.1 (research)"})
    r.raise_for_status()
    (RAW / "wikidata").mkdir(parents=True, exist_ok=True)
    (RAW / "wikidata" / "saeima_births.json").write_text(r.text, encoding="utf-8")
    served: dict[str, set[int]] = {}
    for d in deps:
        served.setdefault(fold(d["name"]), set()).update({d["term"]}, d.get("other_terms") or [], (p["term"] for p in d.get("periods") or []))
    for k, b in match_births(r.json()["results"]["bindings"], served).items():
        out.setdefault(k, b)
    return out


def match_births(rows: list[dict], served: dict[str, set[int]]) -> dict[str, dict]:
    """Wikidata's birth year for each name. Namesakes (three politicians are called Andris Bērziņš) are told apart
    by the terms they served; if that doesn't settle it, no year is better than another person's."""
    from .parse import fold

    people: dict[str, dict[str, dict]] = {}
    for b in rows:
        name = (b.get("lv") or b.get("en") or {}).get("value")
        if name and re.match(r"-?\d{4}-", b["b"]["value"]):  # "unknown value" comes back as a URI
            p = people.setdefault(fold(name), {}).setdefault(b["p"]["value"], {"year": int(b["b"]["value"][:4]), "terms": set()})
            if m := re.match(r"(\d+)", (b.get("term") or {}).get("value", "")):
                p["terms"].add(int(m.group(1)))
    out = {}
    for k, mine in served.items():
        like = [(len(p["terms"] & mine) / len(p["terms"] | mine), p["year"], url) for url, p in people.get(k, {}).items()]
        best = [x for x in like if x[0] == max(like)[0]]
        if len({year for _, year, _ in best}) == 1:
            out[k] = {"year": best[0][1], "src": "Wikidata", "url": min(best)[2]}
    return out


class PageChanged(RuntimeError):
    pass


def keep_known(new: list[dict], old: list[dict], terms: list[int], force: bool = False) -> list[dict]:
    """The sittings of this crawl, plus the ones indexed before that it did not bring: a download that failed, or a sitting
    no longer listed. When many are gone, it is saeima.lv's page that changed, not the past: stop before anything is replaced."""
    name = lambda s: s.get("sitting_page") or s["transcript"]  # noqa: E731
    out = list(new)
    for t in terms:
        have = {name(s) for s in new if s["term"] == t} | {s["transcript"] for s in new if s["term"] == t}
        before = [s for s in old if s["term"] == t]
        lost = [s for s in before if name(s) not in have and s["transcript"] not in have]
        if force:
            continue
        if len(lost) > max(2, len(before) // 10):
            raise PageChanged(f"only {len(before) - len(lost)} of the {len(before)} known sittings of the {t}th Saeima were found: saeima.lv may be down or its pages "
                              "may have changed. Nothing was replaced. To accept this, run: python -m saeimaread.update --force")
        for s in lost:
            print(f"  ! {s['id']}: not found this time, the earlier download is kept", flush=True)
        out += lost
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="replace the index even if most known sittings were not found")
    ap.add_argument("--terms", nargs="+", type=int, default=[15, 14])
    ap.add_argument("--limit", type=int, default=None, help="max sittings per term (testing)")
    ap.add_argument("--audio", action="store_true", help="download audio for sittings marked audio:true in sittings.json")
    args = ap.parse_args(argv)
    common.PATIENT = True

    settings = {s["id"]: s for s in json.loads((ROOT / "sittings.json").read_text(encoding="utf-8"))}
    sittings: list[dict] = []
    if 15 in args.terms:
        sittings += discover_15(args.limit)
        # a pinned transcript the sitting page no longer links (e.g. the unedited one once the edited is out)
        for pin in settings.values():
            if pin.get("transcript") and not any(x["transcript"] == pin["transcript"] for x in sittings):
                kind = pin.get("kind", "regular")
                twin = next((x for x in sittings if x.get("kind") == kind and x.get("sitting_title")
                             and parse_date(x["sitting_title"]) == pin["date"]), {})
                sittings.append({**twin, "term": pin.get("term", 15), "kind": kind, "transcript": pin["transcript"],
                                 "source": pin["source"], "freeze": pin.get("freeze", False)})
    for t in args.terms:
        if t != 15:
            sittings += discover_edited(t, args.limit)
    print(f"discovered {len(sittings)} transcript records")

    def one(s: dict) -> dict:
        try:
            fetch_transcript(s)
        except Exception as e:  # keep going; the Sessions tab shows what failed
            s["error"] = f"{type(e).__name__}: {e}"
            print("  !", s["transcript"], s["error"], flush=True)
            return s
        s["id"] = f"{s['term']}-{s['date']}-{s['kind'][:3]}"
        if s["source"] == "unedited":
            s["id"] += "-u"
        if s["term"] == 15:
            try:
                fetch_votes(s)
            except Exception as e:
                s["votes_error"] = f"{type(e).__name__}: {e}"
        return s

    # transcript pages are large and the host is slow, so let three downloads overlap
    # (request starts stay one second apart: see common.fetch)
    from concurrent.futures import ThreadPoolExecutor

    todo = [s for s in sittings if s["transcript"]]
    done = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i, s in enumerate(pool.map(one, todo), 1):
            done.append(s)
            if i % 25 == 0:
                print(f"  {i}/{len(todo)}", flush=True)

    # one record per sitting day: prefer the edited transcript unless sittings.json pins the unedited one
    # one record per sitting: the same transcript can be linked from two sitting pages (a continuation),
    # and one sitting can have an edited and an unedited transcript; two sittings on one day stay apart
    uniq = {}
    for s in done:
        if s.get("date") and not s.get("error"):
            uniq.setdefault(s["transcript"], s)
    by_day: dict[tuple, list[dict]] = {}
    for s in uniq.values():
        by_day.setdefault((s["term"], s["date"], s.get("sitting_page") or s["transcript"]), []).append(s)
    final = []
    for key, group in by_day.items():
        pinned = next((settings[k] for k in settings if settings[k].get("date") == key[1] and settings[k].get("source")
                       and settings[k].get("kind", "regular") == group[0]["kind"]), None)
        want = pinned["source"] if pinned else "edited"
        chosen = next((g for g in group if g["source"] == want), group[0])
        chosen["alternatives"] = [g["transcript"] for g in group if g is not chosen]
        if pinned and chosen["source"] != pinned["source"]:
            print(f"  ! {key}: pinned {pinned['source']} transcript not found; hand labels and audio NOT applied")
            pinned = None
        if pinned:
            chosen["id"] = pinned["id"]
            chosen["audio"] = pinned.get("audio", False)
            chosen["annotations"] = pinned.get("annotations")
        final.append(chosen)
    old_path = INDEX / "sittings.json"
    old = json.loads(old_path.read_text(encoding="utf-8"))["sittings"] if old_path.exists() else []
    if not args.limit:
        kept = [x for x in keep_known(final, old, args.terms, args.force) if not any(x is y for y in final)]
    else:
        kept = []
    ids = {x["id"] for x in kept}
    for s in sorted(final, key=lambda s: (s["date"], s["kind"])):
        first, n = s["id"], 1
        while s["id"] in ids:
            n += 1
            s["id"] = f"{first}-{n}"
        ids.add(s["id"])
    final += kept
    final.sort(key=lambda s: s["date"])
    failed = [s for s in done if s.get("error")]
    final = [x for x in old if x["term"] not in args.terms] + final  # other terms from an earlier crawl
    final.sort(key=lambda s: s["date"])
    (INDEX / "sittings.json").write_text(json.dumps({"sittings": final, "failed": failed}, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.audio:
        from .audio import fetch_audio_parts

        for s in final:
            if s.get("audio"):
                fetch_audio_parts(s)

    # deputies of every term in the index, not just the ones crawled now (a one-term crawl must not drop the others)
    deps = fetch_deputies(sorted({s["term"] for s in final} | set(args.terms)))
    (INDEX / "deputies.json").write_text(json.dumps(deps, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, fn in (("seats", fetch_seats), ("births", lambda: fetch_births(deps))):
        try:
            (INDEX / f"{name}.json").write_text(json.dumps(fn(), ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:  # optional extras: the app works without them
            print(f"  ! {name}: {type(e).__name__}: {e}")
    new = sum(1 for d in deps if d["term"] == 15 and d.get("new"))
    print(f"indexed {len(final)} sittings ({len(failed)} failed); {len(deps)} deputy records, {new} newly elected in the 15th Saeima")


if __name__ == "__main__":
    main()
