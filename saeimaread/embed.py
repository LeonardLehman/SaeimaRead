"""Local semantic search: every debate speech cut into short passages and embedded with a small
multilingual model that runs on the CPU (no API, no key, nothing leaves the computer).

    model     sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (Apache-2.0, 384 dimensions,
              trained on paraphrases in 50+ languages including Latvian), run with ONNX via fastembed
    passages  ~60 words, cut at sentence ends; offsets point into the speech text so a hit can be highlighted
    storage   data/embeddings/vectors.npy (float16) + passages.json; only new or changed speeches are embedded

Usage:  python -m saeimaread.embed
"""
from __future__ import annotations

import gc
import hashlib
import json
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

import numpy as np

from .common import ROOT

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIR = ROOT / "data" / "embeddings"
MODELS = ROOT / "data" / "models"
PASSAGE_WORDS = 60
SENT = re.compile(r"[^.!?…\n]+(?:[.!?…]+|$)")
# the solemn promise every deputy reads out when taking office says nothing about any debate
OATH = re.compile(r"uzņemoties Saeimas deputāta (?:amata )?pienākumus", re.I)


def passages(text: str) -> list[tuple[int, int]]:
    """(start, end) offsets of ~60-word passages that end at a sentence end."""
    out, start, words, end = [], None, 0, 0
    for m in SENT.finditer(text):
        n = len(m.group(0).split())
        if not n:
            continue
        if start is None:
            start = m.start()
        words += n
        end = m.end()
        if words >= PASSAGE_WORDS:
            out.append((start, end))
            start, words = None, 0
    if start is not None:
        if out and words < 20:  # a short tail joins the previous passage
            out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return out


_model = None
_loading = threading.Lock()


def unload() -> None:
    """Give the model's memory back (some 550 MB); the next search loads it again."""
    global _model
    _model = None
    gc.collect()
    try:  # glibc keeps freed memory for itself until told otherwise
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


def model():
    global _model
    with _loading:
        return _load()


def _load():
    global _model
    if _model is None:
        from fastembed import TextEmbedding

        MODELS.mkdir(parents=True, exist_ok=True)
        try:  # the copy on disk, without asking Hugging Face (works offline, no warning on every start)
            _model = TextEmbedding(MODEL, cache_dir=str(MODELS), local_files_only=True)
        except Exception:
            _model = TextEmbedding(MODEL, cache_dir=str(MODELS))  # first run: download (~220 MB)
    return _model


def embed_texts(texts: list[str], batch: int = 64) -> np.ndarray:
    if not texts:
        return np.zeros((0, 384), dtype=np.float32)
    v = np.asarray(list(model().embed(texts, batch_size=batch)), dtype=np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def build(db: Path = ROOT / "data" / "saeima.db") -> None:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = con.execute("SELECT id, text FROM speeches WHERE kind='member' AND role!='procedural' AND words>=15 ORDER BY id").fetchall()
    con.close()
    rows = [r for r in rows if not OATH.search(r[1][:400])]
    DIR.mkdir(parents=True, exist_ok=True)
    old_meta = json.loads((DIR / "passages.json").read_text(encoding="utf-8")) if (DIR / "passages.json").exists() else {}
    old_vec = np.load(DIR / "vectors.npy") if (DIR / "vectors.npy").exists() and old_meta.get("model") == MODEL else None
    reuse = {}
    if old_vec is not None:
        for i, p in enumerate(old_meta["passages"]):
            reuse[(p[1], p[2], p[3])] = i  # by the text, not the speech id, which can change
    plist, texts, todo = [], [], []
    for sid, text in rows:
        h = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        for a, b in passages(text):
            key = (h, a, b)
            plist.append([sid, *key])
            if key not in reuse:
                todo.append(len(plist) - 1)
                texts.append(text[a:b])
    print(f"{len(plist)} passages from {len(rows)} speeches; {len(todo)} to embed", flush=True)
    vec = np.zeros((len(plist), 384), dtype=np.float16)
    if old_vec is not None:
        for i, p in enumerate(plist):
            j = reuse.get(tuple(p[1:]))
            if j is not None:
                vec[i] = old_vec[j]
    t0, step = time.time(), 2048
    for k in range(0, len(todo), step):
        idx = todo[k:k + step]
        vec[idx] = embed_texts(texts[k:k + step]).astype(np.float16)
        done = min(k + step, len(todo))
        rate = done / max(time.time() - t0, 1e-6)
        print(f"  {done}/{len(todo)} passages ({rate:.0f}/s, ~{(len(todo) - done) / max(rate, 1e-6) / 60:.0f} min left)", flush=True)
    tmp_v, tmp_p = DIR / "vectors.new.npy", DIR / "passages.new.json"
    np.save(tmp_v, vec)
    tmp_p.write_text(json.dumps({"model": MODEL, "passages": plist, "rows": len(plist)}), encoding="utf-8")
    tmp_p.replace(DIR / "passages.json")
    tmp_v.replace(DIR / "vectors.npy")  # the app reloads when this file changes
    print(f"wrote data/embeddings: {len(plist)} passages x 384")


def _vectors(path: Path) -> np.ndarray:
    """The float16 file as float32, piece by piece: loaded whole, both copies would be in memory at once."""
    with path.open("rb") as f:
        version = np.lib.format.read_magic(f)
        shape, _, dtype = (np.lib.format.read_array_header_1_0 if version == (1, 0) else np.lib.format.read_array_header_2_0)(f)
        out = np.empty(shape, dtype=np.float32)
        for i in range(0, shape[0], 16384):
            part = out[i:i + 16384]
            got = np.fromfile(f, dtype=dtype, count=part.size)
            if got.size != part.size:
                raise RuntimeError("the meaning index is being rebuilt (vectors.npy is incomplete)")
            part[:] = got.reshape(part.shape)
    return out


class Index:
    """The passage vectors in memory, for the web app and the promise tracker."""

    def __init__(self, directory: Path = DIR):
        meta = json.loads((directory / "passages.json").read_text(encoding="utf-8"))
        passages = meta.pop("passages")
        self.vec = _vectors(directory / "vectors.npy")
        if len(self.vec) != len(passages):
            raise RuntimeError("the meaning index is being rebuilt (vectors and passages differ)")
        self.sids = sorted({p[0] for p in passages})
        self.pos = {s: i for i, s in enumerate(self.sids)}
        # three numbers per passage instead of a list with its texts: a tenth of the memory
        self.sid_of = np.array([self.pos[p[0]] for p in passages], dtype=np.int32)
        self.span = np.array([p[2:4] for p in passages], dtype=np.int32).reshape(-1, 2)
        self.mtime = (directory / "vectors.npy").stat().st_mtime

    def search(self, qvec: np.ndarray, allowed: set[str] | None = None, k: int = 40, per_speech: int = 1) -> list[dict]:
        """Best passages for a query vector, at most `per_speech` per speech, optionally only from `allowed` speeches."""
        sims = self.vec @ qvec
        if allowed is not None:
            ok = np.zeros(len(self.sids), dtype=bool)
            ok[[self.pos[s] for s in allowed if s in self.pos]] = True
            sims = np.where(ok[self.sid_of], sims, -1.0)
        order = np.argsort(-sims)
        out, taken = [], {}
        for i in order[: max(k * 20, 400)]:
            if sims[i] <= -1.0:
                break
            sid = self.sids[self.sid_of[i]]
            if taken.get(sid, 0) >= per_speech:
                continue
            taken[sid] = taken.get(sid, 0) + 1
            out.append({"speech": sid, "start": int(self.span[i][0]), "end": int(self.span[i][1]), "score": round(float(sims[i]), 4)})
            if len(out) >= k:
                break
        return out


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    build()
