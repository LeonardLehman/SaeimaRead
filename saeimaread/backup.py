"""All stored AI answers as one zip file, and back. They exist nowhere else: the database can be built again, they cannot."""
from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from . import llm, relink

NAME = re.compile(r"(bill|promises|archive)/([\w-]{1,80})/\d{8}T\d{6,12}\.json")
MAX_FILE, MAX_ALL, MAX_FILES = 5_000_000, 300_000_000, 20_000
EFFORTS = {"low", "medium", "high", "xhigh", "max"}


def pack() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(llm.STORE.glob("*/*/*.json")):
            z.write(f, f.relative_to(llm.STORE).as_posix())
    return out.getvalue()


def _texts(v) -> list[str]:
    return [str(x) for x in v if isinstance(x, (str, int))] if isinstance(v, list) else []


def _own_fields(d: dict) -> dict:
    """What the app itself wrote beside the answer: when it came, from which model, at what cost."""
    out = {"_file": str(d.get("_file") or "")[:120], "_warnings": _texts(d.get("_warnings")),
           "_source": d["_source"] if d.get("_source") in llm.SOURCES else "file"}
    datetime.fromisoformat(d["_imported"])
    out["_imported"] = d["_imported"]
    if d.get("_effort") in EFFORTS:
        out["_effort"] = d["_effort"]
    if d.get("_model_id"):
        out["_model_id"] = str(d["_model_id"])[:80]
    if isinstance(d.get("_usage"), dict):
        out["_usage"] = {str(k): _texts(v) if k == "models" else v for k, v in d["_usage"].items() if k == "models" or v is None or isinstance(v, (int, float))}
    return out


def _archive(d: dict) -> dict:
    """An answer of Ask the archive, field by field: what is not in the known form does not come in."""
    quotes = lambda v: [{"speech": str(q["speech"]), "quote": str(q["quote"])} for q in v or []]  # noqa: E731
    point = lambda p: {"text": str(p["text"]), "quotes": quotes(p["quotes"])}  # noqa: E731
    plan = d["plan"]
    year = lambda v: None if v is None else str(v)  # noqa: E731
    if not d["question"] or not isinstance(d["question"], str):
        raise ValueError
    return {"format": llm.FORMAT, "kind": "archive", "question": d["question"], "lang": "lv" if d["lang"] == "lv" else "en",
            "answered": d["answered"] if d["answered"] in ("yes", "partly", "no") else "partly", "short": str(d.get("short") or ""),
            "points": [point(p) for p in d["points"]], "change": point(d["change"]) if d.get("change") else None, "missing": str(d.get("missing") or ""),
            "plan": {**{k: _texts(plan.get(k)) for k in ("phrases", "words", "people_names", "parties", "unknown_people")},
                     **{k: year(plan.get(k)) for k in ("from", "to")}},
            "read": [{"speech": str(r["speech"]), "used": bool(r["used"]), "passage": str(r["passage"])} for r in d["read"]],
            "model": str(d.get("model") or "unknown model")[:80], "_key": str(d["_key"])}


def _follow(text: str, db: Path) -> str:
    """A backup can be older than the database: speeches get new numbers when a transcript is corrected. Whoever is quoted
    word for word can be found again by the quote; a number that now belongs to other words is marked as lost."""
    quoted: dict[str, str] = {}

    def walk(o):
        if isinstance(o, dict):
            sid, quote = o.get("id") or o.get("speech"), o.get("quote")
            if isinstance(sid, str) and relink.ID.fullmatch(sid) and isinstance(quote, str) and quote and o.get("quote_ok", True):
                quoted.setdefault(sid, llm._norm(quote))
            o = list(o.values())
        for v in o if isinstance(o, list) else ():
            walk(v)

    walk(json.loads(text))
    change = {}
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True) if quoted else None
    try:
        for sid, quote in quoted.items():
            real = sid.removesuffix(relink.AWAY)
            row = con.execute("SELECT text FROM speeches WHERE id=?", (real,)).fetchone()
            if row and quote in llm._norm(row[0]):
                to = real
            else:
                term, day = re.match(r"(\d+)-(\d{4}-\d\d-\d\d)", sid).groups()
                near = con.execute("SELECT id, text FROM speeches WHERE sitting_id IN (SELECT id FROM sittings WHERE term=? AND abs(julianday(date)-julianday(?))<=14)",
                                   (int(term), day)).fetchall()
                like = [i for i, t in near if quote in llm._norm(t)] if len(quote) >= 20 else []
                to = like[0] if len(like) == 1 else real + relink.LOST if row else sid
            if to != sid:
                change[sid] = to
    finally:
        if con:
            con.close()
    return relink.ID.sub(lambda m: change.get(m.group(0), m.group(0)), text) if change else text


def _checked(raw: bytes, kind: str, key: str, db: Path, promises: list[dict]) -> dict:
    try:
        d = json.loads(_follow(raw.decode("utf-8-sig"), db))
        if d["kind"] != kind:
            raise ValueError
        own = _own_fields(d)
        data = _archive(d) if kind == "archive" else llm.validate(d, db, promises, restoring=True)[0]
    except llm.ImportError_:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        raise llm.ImportError_("not an answer stored by this app") from None
    if data["_key"] != key:
        raise llm.ImportError_("not an answer stored by this app")
    return {**data, **own}


def restore(raw: bytes, db: Path, promises: list[dict]) -> dict:
    """Bring back the answers of a backup that are not here. Nothing that is here is changed."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        files = [i for i in z.infolist() if not i.is_dir()]
    except zipfile.BadZipFile:
        raise llm.ImportError_("not a zip file") from None
    if len(files) > MAX_FILES or sum(i.file_size for i in files) > MAX_ALL:
        raise llm.ImportError_("file too large")
    if not any(NAME.fullmatch(i.filename) for i in files):
        raise llm.ImportError_("no AI answers in this file")
    added, here, refused = 0, 0, []
    for i in files:
        m = NAME.fullmatch(i.filename)
        if not m:
            refused.append({"name": i.filename[:120], "why": "not an answer stored by this app"})
            continue
        path = llm.STORE / i.filename
        if path.exists():
            here += 1
            continue
        try:
            if i.file_size > MAX_FILE:
                raise llm.ImportError_("file too large")
            data = _checked(z.read(i), m[1], m[2], db, promises)
        except llm.ImportError_ as e:
            refused.append({"name": i.filename, "why": str(e)})
            continue
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):  # damaged, or locked with a password
            refused.append({"name": i.filename, "why": "damaged in the backup file"})
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        added += 1
    llm._seen["version"] = None
    return {"added": added, "here": here, "refused": refused}
