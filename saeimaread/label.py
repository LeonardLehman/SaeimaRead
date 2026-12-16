"""Label every speech in every parsed sitting, link it to the vote it argued
about, and score the automatic labels against the hand labels.

Label sources, best first:
  hand / api   data/annotations/<sitting>.json (pinned in sittings.json)
  rules        Latvian keyword and phrase rules below, for everything else

Outputs data/processed/<sitting>/labels.json and data/processed/label_eval.json.

Usage:  python -m saeimaread.label
"""
from __future__ import annotations

import json
import re
from collections import Counter

from .common import PROCESSED, ROOT
from .parse import fold, load_index

# ------------------------------------------------------------------ taxonomy
TOPICS = {
    "budget": ("Budget & public pay", ["budžet", "fiskāl", "deficīt", "valsts parād", "atlīdzīb", "algu iesaldē", "iesaldē", "ietaupī", "finanšu ministr", "nodrošinājuma rezerv"]),
    "tax": ("Taxes", ["nodok", "nodokļ", "akcīz", "pievienotās vērtības", "iedzīvotāju ienākuma", "valsts ieņēmumu dienest", "VID"]),
    "economy": ("Economy & business", ["ekonomik", "uzņēm", "investīc", "eksport", "konkurētspēj", "inflāc", "tautsaimniec", "bank", "kredīt", "biznes", "ražot"]),
    "energy": ("Energy & fuel", ["enerģ", "elektrīb", "elektroenerģ", "dabasgāz", "gāzes", "apkur", "degviel", "dīzeļ", "naftas", "Latvenergo", "vēja park", "atjaunojam"]),
    "transport": ("Transport & state companies", ["airBaltic", "Air Baltic", "Rail Baltica", "lidost", "satiksm", "transport", "dzelzceļ", "autoceļ", "kapitālsabiedrīb", "aviokompān"]),
    "defence": ("Defence & security", ["aizsardzīb", "NATO", "armij", "bruņot", "drošīb", "zemessardz", "robežsard", "robež", "militār", "hibrīd", "kritiskās infrastruktūr"]),
    "foreign": ("Foreign affairs, Ukraine & Russia", ["Ukrain", "Krievij", "Baltkrievij", "sankcij", "agresor", "Eiropas Savienīb", "ārlietu", "ārpolitik", "Eiropas Komisij", "Kremļ"]),
    "migration": ("Migration & citizenship", ["migrāc", "imigrāc", "migrant", "patvērum", "uzturēšanās atļauj", "vīz", "pilsonīb", "trešo valstu"]),
    "health": ("Health", ["veselīb", "slimnīc", "mediķ", "ārst", "pacient", "onkoloģ", "farmāc", "medicīn", "diabēt"]),
    "social": ("Social welfare & pensions", ["pensij", "sociāl", "pabalst", "invaliditāt", "nabadzīb", "senior", "labklājīb", "minimālā alg", "minimālās alg"]),
    "family": ("Family, gender & values", ["ģimen", "demogrāf", "dzimstīb", "laulīb", "dzimum", "Stambulas", "viendzimum", "partnerīb", "vērtīb"]),
    "education": ("Education & science", ["izglītīb", "skolēn", "skolotāj", "skol", "augstskol", "universitāt", "student", "zinātn", "akreditāc", "akadēmisk"]),
    "language": ("Language, culture & media", ["valsts valod", "latviešu valod", "krievu valod", "divvalodīb", "kultūr", "autortiesīb", "mediju", "plašsaziņ", "teātr", "film", "radio"]),
    "justice": ("Justice, courts & crime", ["tiesnes", "tiesu sistēm", "tiesu var", "prokur", "krimināl", "noziedz", "policij", "cietum", "ieslodz", "apcietin", "korupc", "KNAB", "ieroč"]),
    "environment": ("Environment, forests & climate", ["vides", "dabas", "dabu", "mež", "klimat", "aizsargājam", "mikroliegum", "Natura", "biodaudzveid", "emisij", "zaļā kurs", "energoefektivit", "ērgļ", "putn"]),
    "agriculture": ("Agriculture & rural areas", ["lauksaimn", "zemnie", "lauku saimniec", "pārtik", "zivsaimn", "biškop", "lopkop"]),
    "regional": ("Municipalities & regions", ["pašvaldīb", "reģion", "novad", "administratīvi teritoriāl", "Latgal", "dzīvesviet"]),
    "governance": ("State administration & democracy", ["valsts pārvald", "ierēdn", "civildienest", "birokrāt", "vēlēšan", "kārtības rull", "ētikas kodeks", "Valsts kancelej", "referendum"]),
}
TOPIC_LABELS = {k: v[0] for k, v in TOPICS.items()} | {"other": "Other / procedure"}
TOPIC_RE = {k: re.compile(r"(?<![\wāčēģīķļņšūž])(?:" + "|".join(re.escape(w) for w in v[1]) + ")", re.I) for k, v in TOPICS.items()}

# hand-label topics (first prototype) -> this taxonomy
HAND_TOPIC = {"aviation": "transport", "pay": "budget", "tax": "tax", "language": "language", "values": "family",
              "climate": "environment", "nature": "environment", "justice": "justice", "migration": "migration",
              "ukraine": "foreign", "culture": "language", "security": "defence", "social": "social", "governance": "governance"}

# ------------------------------------------------------------------ rules
# (?<!…) = start of a word, so "atbalstīšu" does not match inside "neatbalstīšu"
WB = r"(?<![\wāčēģīķļņšūž])"
SUPPORT = re.compile(WB + r"(?:aicin\w* (?:jūs |visus |kolēģus |saeimu )*(?:atbalstīt|balsot “?par”?|nobalsot “?par|pieņemt|nodot)|"
                     r"balsošu “?par|balsosim “?par|atbalstīsim|atbalstīšu|lūdzu atbalstīt|mēs atbalstām|es atbalstu|aicinu “?par”?)", re.I)
OPPOSE = re.compile(WB + r"(?:aicin\w* (?:jūs |visus |kolēģus |saeimu )*(?:ne ?atbalstīt|ne ?balsot|balsot “?pret|noraidīt|neapstiprināt|nepārņemt)|"
                    r"balsošu “?pret|balsosim “?pret|neatbalstīsim|neatbalstīšu|esam (?:kategoriski )?pret|esmu pret|aicinu “?pret)", re.I)
# "Ja mēs šo neatbalstīsim, tad aicinu noraidīt visu likumprojektu" is a fallback ("if this fails, then reject
# the whole bill") from someone who supports the item; such a call says nothing about the speaker's own position
IF_NOT = re.compile(WB + r"ja(?![\wāčēģīķļņšūž])[^.!?,]{0,160}?" + WB +
                    r"(?:ne ?atbalst|netiks (?:atbalst|pieņem|apstiprin)|noraid|nepieņem|nenobalso|nebalso|neizdosies|neiziet)[^.!?,]*", re.I)
THIS = re.compile(WB + r"(?:šo|šis|šī|šā|šim|šai|šie|šos|šīs)(?![\wāčēģīķļņšūž])", re.I)
IN_IF = re.compile(WB + r"ja(?![\wāčēģīķļņšūž])[^.!?,;:–]*$", re.I)  # "Ja mēs šo neatbalstīsim…" is a condition, not a call
AT_LEAST = re.compile(WB + r"(?:vismaz|tad jau)", re.I)  # "then at least support this one" is about the item itself
OTHERWISE = re.compile(WB + r"(?:pretējā gadījumā|(?<!visādi )citādi)", re.I)  # "visādi citādi" = "in all other respects"
RAPPORTEUR = re.compile(r"komisijas vārdā|komisija (?:\d+\.|šā gada|izskatīja|ir izskatījusi|atbalstīja|aicina|ierosina)", re.I)
PROCEDURAL = re.compile(r"^(?:Priekšlikumu iesniegšanas termiņ|Paldies\.?$|Jā\.?$|Kolēģi, reģistrējuš|\d{1,2}\.|.*\bpulcēties\b|.*\bsanāksm)", re.I)
INSULT = re.compile(r"(?<![\wāčēģīķļņšūž])(?:meli|melo|absurd|teātr|murg|brāķ|kaun|nekrietn|aroganc|arogant|izšķērd|apkaunoj|muļķ|ņirg|cinism|liekulīb)", re.I)
NEG = re.compile(r"(?<![\wāčēģīķļņšūž])(?:slikt|meli|absurd|izšķērd|kaun|neefektīv|problēm|kļūd|nepieņemam|nekvalitatīv|brāķ|murg|krīz|bankrot|zaudējum|katastrof|nožēl|skandal|nekrietn|arogan|bezatbildīg|neizdarīb|nolemt|apdraud|trūkst|diemžēl|pret)", re.I)
POS = re.compile(r"(?<![\wāčēģīķļņšūž])(?:atbalst|paldies|labi|veiksm|lepn|pateic|svarīg|ceru|kopīg|sadarbīb|izdevies|uzlabo|attīstīb|taisnīg|drošāk|apsveicam|vienoti)", re.I)

SKIP_VOTE = re.compile(r"atzīšanu par steidzamu|iesniegšanas termiņu|klātbūtnes", re.I)
SENTENCE = re.compile(r"[^.!?…\n]+(?:[.!?…]+|$)")
GREETING = re.compile(r"^(?:(?:augsti |ļoti )?(?:cienījam|godājam|godāt|dārg)\w*|kolēģi|labdien|labrīt|labvakar|paldies)", re.I)


def calls(text: str, rx: re.Pattern) -> list[int]:
    """Offsets of the calls to vote that state the speaker's own position (fallback calls left out)."""
    out = []
    for m in rx.finditer(text):
        sent = next((x for x in SENTENCE.finditer(text) if x.start() <= m.start() < x.end()), None)
        if sent:
            before, after = text[sent.start():m.start()], text[m.end():sent.end()]
            cond = IF_NOT.search(before)  # an "if" after the call is a caveat, not a fallback
            # "if this one fails, then reject the whole bill": the condition is about this item, the call about another
            if cond and THIS.search(cond.group(0)) and not AT_LEAST.search(after[:40]) or OTHERWISE.search(before) \
                    or IN_IF.search(before):
                continue
        out.append(m.start())
    return out


def pick_quote(text: str, topic: str, call_pos: int) -> str | None:
    """The sentence that best states the speech: the one holding the call to vote, else the most on-topic,
    sharpest sentence. Returned verbatim, so it can be found (and highlighted) in the text."""
    best, best_score = None, 0.0
    for m in SENTENCE.finditer(text):
        sent = m.group(0).strip().lstrip(")”» ").strip()  # fragments after "(Aplausi.)" start with ")"
        if call_pos >= 0 and m.start() <= call_pos < m.end() and len(sent) >= 15:
            return sent[:400]  # the sentence with the call to vote wins, whatever it starts with
        if not 35 <= len(sent) <= 320 or (GREETING.match(sent) and len(sent) < 70):
            continue
        score = (len(TOPIC_RE[topic].findall(sent)) if topic in TOPIC_RE else 0) * 2 + len(INSULT.findall(sent)) \
            + sent.count("!") * 0.5 + min(len(sent), 200) / 400
        if score > best_score:
            best, best_score = sent, score
    return best


def rule_labels(sp: dict, agenda_topic: str, from_title: bool = True) -> dict:
    text, words = sp["text"], max(sp["words"], 1)
    first = text.strip().split("\n")[0]
    if words < 25 or (words < 60 and PROCEDURAL.search(first)):
        role = "procedural"
    elif RAPPORTEUR.search(text[:400]):
        role = "rapporteur"
    else:
        role = "debate"
    scores = Counter({k: len(r.findall(text)) for k, r in TOPIC_RE.items()})
    best, n = scores.most_common(1)[0] if scores else ("other", 0)
    if agenda_topic != "other" and (from_title or n == 0):
        # an agenda title that names a topic is strong evidence; a broad debate (e.g. confidence in a
        # new government) has a neutral title, and then each speech is judged on its own words
        scores[agenda_topic] += max(2, words // 120) if from_title else 1
        best, n = scores.most_common(1)[0]
    topic = best if n > 0 else "other"
    sup, opp = calls(text, SUPPORT), calls(text, OPPOSE)
    last_sup, last_opp = (sup[-1] if sup else -1), (opp[-1] if opp else -1)
    position = "support" if last_sup > last_opp else "oppose" if last_opp > last_sup else "unclear"
    quote = pick_quote(text, topic, max(last_sup, last_opp)) if role != "procedural" else None
    excl = text.count("!") * 100 / words
    ques = text.count("?") * 100 / words
    ins = len(INSULT.findall(text))
    heat = min(1.0, 0.08 * excl + 0.04 * ques + 0.12 * min(sp.get("interjections", 0), 4) + 0.15 * min(ins, 4))
    neg, pos = len(NEG.findall(text)), len(POS.findall(text))
    sentiment = round((pos - neg) / (pos + neg + 4), 3)
    return {"role": role, "topic": topic, "topic_src": "rules", "position": position, "position_src": "rules",
            "quote": quote, "quote_src": "rules" if quote else None, "quote_ok": True if quote else None,
            "heat": round(heat, 3), "heat_src": "rules", "sentiment": sentiment, "sentiment_src": "rules"}


def agenda_topics(speeches: list[dict]) -> dict[str, tuple[str, bool]]:
    """Topic per agenda item from its title plus everything said under it, and whether the title itself named it."""
    out = {}
    for title in {s["agenda_title"] for s in speeches}:
        body = title * 3 + " " + " ".join(s["text"] for s in speeches if s["agenda_title"] == title and s["kind"] == "member")[:20000]
        sc = Counter({k: len(r.findall(title)) * 4 + len(r.findall(body)) for k, r in TOPIC_RE.items()})
        best, n = sc.most_common(1)[0]
        out[title] = (best if n >= 2 else "other", bool(TOPIC_RE[best].search(title)))
    return out


# ------------------------------------------------------------------ votes
def align_votes(tvotes: list[dict], votes: list[dict], date: str) -> list[tuple[dict, dict]]:
    """Pair vote results read out in the transcript with Titania's per-deputy records, in order."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    riga = ZoneInfo("Europe/Riga")
    day = [v for v in votes if v["time"] and datetime.fromisoformat(v["time"]).astimezone(riga).date().isoformat() == date
           and v["totals"]["Par"] + v["totals"]["Pret"] + v["totals"]["Atturas"] > 0]
    pairs, j = [], 0
    for tv in tvotes:
        window = day[j : j + 5]
        # exact totals first; the unedited text sometimes mishears a number, so allow ±2
        exact = [k for k, v in enumerate(window) if v["totals"]["Par"] == tv["par"] and v["totals"]["Pret"] == tv["pret"]]
        near = [k for k, v in enumerate(window) if abs(v["totals"]["Par"] - tv["par"]) <= 2 and abs(v["totals"]["Pret"] - tv["pret"]) <= 2]
        hit = (exact or near or [None])[0]
        if hit is not None:
            pairs.append((tv, window[hit]))
            j += hit + 1
    return pairs


def link(sp: dict, pairs: list[tuple[dict, dict]], hint: str | None) -> dict | None:
    later = [(tv, v) for tv, v in pairs if tv["pos"] > sp["pos"]]
    earlier = [(tv, v) for tv, v in reversed(pairs) if tv["pos"] <= sp["pos"]]
    if hint:
        anchored, h = hint.startswith("^"), fold(hint.lstrip("^"))
        for tv, v in later[:12] + earlier[:3]:
            m = fold(v["motive"] or "")
            if (m.startswith(h) if anchored else h in m) and (SKIP_VOTE.search(hint) or not SKIP_VOTE.search(v["motive"] or "")):
                return v
    for tv, v in later:
        if tv["agenda_title"] != sp["agenda_title"]:
            break
        if not SKIP_VOTE.search(v["motive"] or ""):
            return v
    for tv, v in earlier:  # reasons given after the vote ("balsošanas motīvi")
        if tv["agenda_title"] != sp["agenda_title"]:
            break
        if not SKIP_VOTE.search(v["motive"] or ""):
            return v
    return None


def consistency(position: str, vote: str | None) -> str | None:
    if position not in ("support", "oppose"):
        return None
    if vote is None:
        return "no vote record"
    want = "Par" if position == "support" else "Pret"
    return {want: "consistent", "Atturas": "partly", "Nebalsoja": "did not vote"}.get(vote, "contradicts")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def label_sitting(s: dict) -> tuple[list[dict], list[dict]]:
    d = PROCESSED / s["id"]
    speeches = json.loads((d / "speeches.json").read_text(encoding="utf-8"))
    votes = json.loads((d / "votes.json").read_text(encoding="utf-8"))
    tvotes = json.loads((d / "transcript_votes.json").read_text(encoding="utf-8"))
    hand = {}
    if s.get("annotations"):
        p = ROOT / s["annotations"]
        if p.exists():
            doc = json.loads(p.read_text(encoding="utf-8"))
            hand, annotator = doc["speeches"], doc.get("annotator")
    atopic = agenda_topics(speeches)
    pairs = align_votes(tvotes, votes, s["date"]) if votes else []
    out, evals = [], []
    for sp in speeches:
        if sp["kind"] == "chair":
            continue
        at, strong = atopic.get(sp["agenda_title"], ("other", False))
        lab = rule_labels(sp, at, strong)
        lab["agenda_topic"] = at
        h = hand.get(sp["id"][-4:])
        if h:
            evals.append({"rules": dict(lab), "hand": h, "words": sp["words"]})
            lab.update({"role": h.get("role", lab["role"]), "topic": HAND_TOPIC.get(h.get("t"), lab["topic"]), "topic_src": "hand"})
            if h.get("p"):
                lab.update({"position": h["p"], "position_src": "hand"})
            if h.get("s") is not None:
                lab.update({"sentiment": h["s"], "sentiment_src": "hand", "heat": h["i"], "heat_src": "hand",
                            "tone": h.get("tone"), "summary": h.get("sum"), "args": h.get("a", [])})
            if h.get("q"):
                lab["quote"], lab["quote_src"] = h["q"], "hand"
                lab["quote_ok"] = norm(h["q"]) in norm(sp["text"])
        if lab["role"] in ("procedural", "announcement"):
            lab["topic"] = "other" if lab["topic_src"] == "rules" else lab["topic"]
        if sp["kind"] == "member" and lab["role"] in ("debate", "rapporteur") and pairs:
            v = link(sp, pairs, (h or {}).get("vote"))
            if v:
                mine = next((r["vote"] for r in v["votes"] if fold(r["name"]) == fold(sp["speaker"])), None)
                lab.update({"vote_id": v["id"], "vote_motive": v["motive"], "vote_cast": mine,
                            "consistency": consistency(lab["position"], mine)})
        lab["id"] = sp["id"]
        out.append(lab)
    (d / "labels.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out, evals


def evaluate(evals: list[dict]) -> dict:
    """How well the rules agree with the hand labels (debate speeches)."""
    import statistics as st

    deb = [e for e in evals if e["hand"].get("role") == "debate"]
    topic_ok = sum(HAND_TOPIC.get(e["hand"]["t"]) == e["rules"]["topic"] for e in deb)
    pos_known = [e for e in deb if e["hand"].get("p") in ("support", "oppose")]
    pos_found = [e for e in pos_known if e["rules"]["position"] != "unclear"]
    pos_ok = sum(e["rules"]["position"] == e["hand"]["p"] for e in pos_found)
    role_ok = sum(e["rules"]["role"] == e["hand"].get("role") for e in evals if e["hand"].get("role"))

    def r(a, b):
        try:
            return round(st.correlation(a, b), 2)
        except Exception:
            return None

    hs = [e for e in deb if e["hand"].get("s") is not None]
    conf = Counter((HAND_TOPIC.get(e["hand"]["t"]), e["rules"]["topic"]) for e in deb
                   if HAND_TOPIC.get(e["hand"]["t"]) != e["rules"]["topic"])
    return {
        "topic_confusions": [{"hand": a, "rules": b, "n": n} for (a, b), n in conf.most_common(8)],
        "speeches": len(deb),
        "topic_accuracy": round(topic_ok / max(len(deb), 1), 2),
        "role_accuracy": round(role_ok / max(len(evals), 1), 2),
        "position_coverage": round(len(pos_found) / max(len(pos_known), 1), 2),
        "position_accuracy_when_found": round(pos_ok / max(len(pos_found), 1), 2),
        "heat_correlation": r([e["rules"]["heat"] for e in hs], [e["hand"]["i"] for e in hs]),
        "sentiment_correlation": r([e["rules"]["sentiment"] for e in hs], [e["hand"]["s"] for e in hs]),
    }


def main() -> None:
    all_evals, n = [], 0
    for s in load_index():
        if not (PROCESSED / s["id"] / "speeches.json").exists():
            continue
        labels, ev = label_sitting(s)
        all_evals += ev
        n += len(labels)
    report = evaluate(all_evals) if all_evals else {}
    (PROCESSED / "label_eval.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"labelled {n} speeches; rules vs hand labels: {report}")


if __name__ == "__main__":
    main()
