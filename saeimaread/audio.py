"""Voice intensity per speech from the Saeima's 5-minute MP3 parts (no video).

For each deputy speech of 40+ words:
  1. Cut its estimated time window out of the part MP3s. The window comes from the
     speech's character position inside its 5-minute part, so it is approximate;
     8% is trimmed off each end to stay inside the speech.
  2. Measure, on frames that contain voice:
       loudness_db   median frame loudness (dB relative to full scale)
       dynamics_db   spread of loudness (90th - 10th percentile)
       pitch_hz      median voice pitch
       pitch_var_st  pitch variation in semitones (std) – the most mic-independent cue
  3. intensity = weighted z-score of the three, ranked to 0..1 within the sitting.

Usage:  python -m saeimaread.audio
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import numpy as np
import soundfile as sf

from .common import PROCESSED, RAW, ROOT, SAEIMA, fetch
from .parse import load_index, load_transcript

FRAME_S, HOP_S = 0.040, 0.020
FMIN, FMAX = 70.0, 400.0
TRIM = 0.08
MIN_SECONDS = 15


def load_window(sid: str, parts: dict[int, dict], start: datetime, end: datetime) -> tuple[np.ndarray, int] | None:
    chunks, sr = [], None
    for n, p in parts.items():
        a = datetime.fromisoformat(p["start"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(p["end"].replace("Z", "+00:00"))
        lo, hi = max(a, start), min(b, end)
        if lo >= hi:
            continue
        f = RAW / "audio" / sid / f"part{n:03d}.mp3"
        if not f.exists():
            return None  # not downloaded yet
        info = sf.info(str(f))
        sr = info.samplerate
        i0 = int((lo - a).total_seconds() * sr)
        i1 = int((hi - a).total_seconds() * sr)
        x, _ = sf.read(str(f), start=i0, stop=i1, dtype="float32", always_2d=True)
        chunks.append(x.mean(axis=1))
    if not chunks:
        return None
    return np.concatenate(chunks), sr


def frames(x: np.ndarray, sr: int) -> np.ndarray:
    n, h = int(FRAME_S * sr), int(HOP_S * sr)
    if len(x) < n:
        return np.empty((0, n), dtype=np.float32)
    idx = np.arange(n)[None, :] + h * np.arange(1 + (len(x) - n) // h)[:, None]
    return x[idx]


def pitch(fr: np.ndarray, sr: int) -> np.ndarray:
    """Autocorrelation pitch per frame; NaN where no clear period."""
    w = fr * np.hanning(fr.shape[1])[None, :]
    nfft = 1 << int(np.ceil(np.log2(2 * fr.shape[1])))
    spec = np.fft.rfft(w, nfft)
    ac = np.fft.irfft(np.abs(spec) ** 2, nfft)[:, : fr.shape[1]]
    ac /= np.maximum(ac[:, :1], 1e-12)
    lo, hi = int(sr / FMAX), int(sr / FMIN)
    seg = ac[:, lo:hi]
    k = seg.argmax(axis=1)
    peak = seg[np.arange(len(seg)), k]
    f0 = sr / (k + lo)
    f0[peak < 0.45] = np.nan
    return f0


def features(x: np.ndarray, sr: int) -> dict | None:
    fr = frames(x, sr)
    if len(fr) < 50:
        return None
    rms = np.sqrt((fr.astype(np.float64) ** 2).mean(axis=1)) + 1e-9
    db = 20 * np.log10(rms)
    active = db > np.median(db) - 10  # drop pauses, keep speech
    if active.sum() < 50:
        return None
    f0 = pitch(fr[active], sr)
    f0 = f0[np.isfinite(f0)]
    st = 12 * np.log2(f0 / np.median(f0)) if len(f0) > 30 else np.array([np.nan])
    st = st[np.abs(st) < 12]  # drop octave errors
    return {
        "loudness_db": round(float(np.median(db[active])), 2),
        "dynamics_db": round(float(np.percentile(db[active], 90) - np.percentile(db[active], 10)), 2),
        "pitch_hz": round(float(np.median(f0)), 1) if len(f0) > 30 else None,
        "pitch_var_st": round(float(np.std(st)), 2) if len(st) > 30 else None,
        "voiced_share": round(float(len(f0) / max(active.sum(), 1)), 2),
    }


def fetch_audio_parts(s: dict, workers: int = 4) -> None:
    """Download a sitting's 5-minute MP3 parts (unedited transcripts only; the host serves ~30 KB/s per connection)."""
    from concurrent.futures import ThreadPoolExecutor

    if s.get("source") != "unedited":
        return
    t = load_transcript(s)
    jobs = [(SAEIMA + p["audio"], RAW / "audio" / s["id"] / f"part{p['n']:03d}.mp3") for p in t["parts"] if p.get("audio")]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lambda j: fetch(*j), jobs))


def main() -> None:
    for s in load_index():
        if not s.get("audio") or s.get("source") != "unedited":
            continue
        sid = s["id"]
        t = load_transcript(s)
        parts = {p["n"]: p for p in t["parts"]}
        speeches = json.loads((PROCESSED / sid / "speeches.json").read_text(encoding="utf-8"))
        out, missing = {}, 0
        for sp in speeches:
            if sp["kind"] != "member" or sp["words"] < 40:
                continue
            a = datetime.fromisoformat(sp["est_start"])
            b = datetime.fromisoformat(sp["est_end"])
            pad = (b - a) * TRIM
            a, b = a + pad, b - pad
            if (b - a).total_seconds() < MIN_SECONDS:
                continue
            got = load_window(sid, {n: parts[n] for n in sp["audio_parts"]}, a, b)
            if got is None:
                missing += 1
                continue
            f = features(*got)
            if f:
                f["seconds"] = round((b - a).total_seconds(), 1)
                out[sp["id"]] = f
        # sitting-relative intensity
        ids = list(out)
        def z(key):
            v = np.array([out[i][key] if out[i][key] is not None else np.nan for i in ids], dtype=float)
            return (v - np.nanmean(v)) / (np.nanstd(v) or 1)
        score = np.nan_to_num(0.5 * z("loudness_db")) + np.nan_to_num(0.3 * z("pitch_var_st")) + np.nan_to_num(0.2 * z("dynamics_db"))
        ranks = score.argsort().argsort() / max(len(ids) - 1, 1)
        for i, sid_ in enumerate(ids):
            out[sid_]["intensity"] = round(float(ranks[i]), 3)
            out[sid_]["intensity_z"] = round(float(score[i]), 3)
        (PROCESSED / sid / "audio_features.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"[{sid}] audio features for {len(out)} speeches; {missing} skipped (audio not downloaded)")


if __name__ == "__main__":
    main()
