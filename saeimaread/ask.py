"""Ask Claude directly: send the same export a chat LLM would get to Claude (with web search), check the
answer exactly like an import, and store it next to the answers of other AIs.

Two engines, chosen in the app's Claude settings (data/settings/claude.json):
- "code" (the default): Claude Code on this computer, with your Claude login: the run counts toward your
  Claude plan's usage limits and uses no API tokens. See claude_code.py and tools/claude-bridge.ps1.
- "api": the Anthropic API, paid per token. Credentials, first found wins: a key saved from the Claude
  settings (data/secrets/, git-ignored), ANTHROPIC_API_KEY (a .env file next to docker-compose.yml, also
  git-ignored), or, outside Docker, a sign-in with `ant auth login`.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from . import archive, claude_code, llm
from .common import ROOT

# the models to choose from, strongest first, with list prices in $ per million tokens (Claude docs, December 2026)
MODELS = {
    "claude-fable-5-2": {"input": 8.0, "output": 40.0, "cache_write": 10.0, "cache_read": 0.20},
    "claude-opus-5-6": {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20},
    "claude-sonnet-5-6": {"input": 2.0, "output": 10.0, "cache_write": 2.5, "cache_read": 0.10},
    # requests over 100,000 tokens cost five times as much: see _price
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
}
MODEL = claude_code.MODEL
EFFORTS = ("low", "medium", "high", "xhigh", "max")
AUTO_EFFORT = {"bill": "high", "promises": "high", "archive": "medium"}  # "auto": what each kind of question needs
# rough tokens written, few and many, per effort: runs at high wrote 10,000–50,000
WRITES = {"low": (3000, 12000), "medium": (5000, 25000), "high": (8000, 45000), "xhigh": (12000, 80000), "max": (20000, 128000)}
NAMES = {"claude-opus-5-6": "Claude Opus 5.6", "claude-sonnet-5-6": "Claude Sonnet 5.6", "claude-opus-5-5": "Claude Opus 5.5", "claude-opus-5": "Claude Opus 5", "claude-opus-4-8": "Claude Opus 4.8",
         "claude-sonnet-5-5": "Claude Sonnet 5.5", "claude-sonnet-5": "Claude Sonnet 5", "claude-haiku-5-5": "Claude Haiku 5.5",
         "claude-fable-5-2": "Claude Fable 5.2"}
SEARCH_PRICE = 0.01  # $ per web search
MAX_SEARCHES = 8
MAX_TOKENS = 64000  # the most the API lets it think and write; twice that at the two highest efforts
TOOLS = [{"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_SEARCHES}]
SYSTEM = """You are a careful, neutral research assistant for SaeimaRead, a tool that helps citizens understand
the Latvian parliament. The user message is an export file with instructions, official records and a JSON
return format. Follow its rules exactly: official context first, the web only where the rules allow, a source
for every statement, the same standard for every party. Search the web when the rules call for it.
Your final message must be the JSON object in the return format and nothing else."""


KEY_FILE = ROOT / "data" / "secrets" / "anthropic-api-key"
SETTINGS = ROOT / "data" / "settings" / "claude.json"
ENGINES = {"code": "Claude Code on this computer (your Claude plan)", "api": "Anthropic API key (paid per token)"}


def _settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    return s if isinstance(s, dict) else {}


def _save_settings(**new) -> None:
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps({**_settings(), **new}), encoding="utf-8")
    os.replace(tmp, SETTINGS)


def engine() -> str:
    e = _settings().get("engine")
    return e if e in ENGINES else "code"


def set_engine(e: str) -> dict:
    if not isinstance(e, str) or e not in ENGINES:
        raise ValueError("engine must be code or api")
    _save_settings(engine=e)
    return status()


def choice() -> tuple[str, str]:
    """The model and effort chosen in the app; effort "auto" depends on the kind of question."""
    s = _settings()
    m, e = s.get("model"), s.get("effort")
    return m if m in MODELS else MODEL, e if e in EFFORTS else "auto"


def set_choice(model: str | None = None, effort: str | None = None) -> dict:
    """Remember a model and/or effort for the next runs; runs that are going keep theirs."""
    if model is not None and model not in MODELS:
        raise ValueError("unknown model")
    if effort is not None and effort != "auto" and effort not in EFFORTS:
        raise ValueError("unknown effort")
    new = {k: v for k, v in (("model", model), ("effort", effort)) if v is not None}
    if new:
        _save_settings(**new)
    return status()


def status() -> dict:
    """Which engine runs Ask Claude and whether it is ready, for the settings and the Ask dialog."""
    e, api, b = engine(), configured(), claude_code.bridge()
    code = {"ready": bool(b["running"] and b.get("claude")), "running": b["running"], "claude": bool(b.get("claude")),
            "version": b.get("version")}
    ready = code["ready"] if e == "code" else api["configured"]
    via = (f"Claude Code {code['version'] or ''} on this computer (your Claude plan)".replace("  ", " ") if e == "code"
           else api["via"])
    return {"engine": e, "engines": ENGINES, "configured": ready, "via": via if ready else None, "code": code, "api": api,
            "model": NAMES[choice()[0]], "model_id": choice()[0], "effort": choice()[1],
            "models": [{"id": m, "name": NAMES[m]} for m in MODELS], "efforts": ["auto", *EFFORTS], "auto_effort": AUTO_EFFORT}


def saved_key() -> str | None:
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def configured() -> dict:
    """Whether the server has credentials for the Claude API (without calling it), and where they come from.
    Only the key's last four characters ever leave the server."""
    key = saved_key()
    if key:
        return {"configured": True, "via": "key saved in the app", "hint": "…" + key[-4:], "saved": True}
    env = os.environ.get("ANTHROPIC_API_KEY") or ""
    if env or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return {"configured": True, "via": "ANTHROPIC_API_KEY on the server", "hint": "…" + env[-4:] if env else None, "saved": False}
    if os.environ.get("ANTHROPIC_PROFILE") or (Path.home() / ".config" / "anthropic").is_dir():
        return {"configured": True, "via": "ant sign-in", "hint": None, "saved": False}
    return {"configured": False, "via": None, "hint": None, "saved": False}


def _client(key: str | None = None):
    import anthropic

    key = key or saved_key()
    return anthropic.Anthropic(timeout=900, max_retries=2, **({"api_key": key} if key else {}))


KEY_RX = re.compile(r"^[A-Za-z0-9_\-]{20,300}$")


def save_key(key: str) -> dict:
    """Check a key against the API (listing models is free), then keep it in data/secrets/."""
    key = key.strip() if isinstance(key, str) else ""
    if not KEY_RX.match(key):
        raise ValueError("that does not look like an API key (letters, digits, - and _ only)")
    try:
        _client(key).models.list(limit=1)
        checked = True
    except Exception as e:
        import anthropic

        if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            raise ValueError(f"the API refused this key: {_explain(e)}") from None
        checked = False  # offline: keep it, it is tried on the next run
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = KEY_FILE.with_suffix(".tmp")
    tmp.write_text(key, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, KEY_FILE)
    return {**configured(), "checked": checked}


def forget_key() -> dict:
    KEY_FILE.unlink(missing_ok=True)
    return configured()


def _request(text: str, system: str = SYSTEM, effort: str = "high", web: bool = True, model: str = MODEL) -> dict:
    return dict(model=model, max_tokens=MAX_TOKENS * (2 if effort in ("xhigh", "max") else 1), system=system, **({"tools": TOOLS} if web else {}),
                messages=[{"role": "user", "content": [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]}],
                output_config={"effort": effort})


def _price(model: str, prompt_tokens: int) -> dict:
    p = MODELS.get(model) or MODELS[MODEL]
    return {k: v * 5 for k, v in p.items()} if model == "claude-haiku-5-5" and prompt_tokens > 100_000 else p


def estimate(text: str, kind: str = "bill") -> dict:
    """Tokens in the export (counted by the API when it can be reached, free) and a rough cost range.
    With Claude Code there is no API cost: the run counts toward the Claude plan's usage limits."""
    model, effort = choice()
    chosen = {"model": NAMES[model], "model_id": model, "effort": effort}
    effort = AUTO_EFFORT[kind] if effort == "auto" else effort
    if engine() == "code":
        st = status()
        return {"engine": "code", "tokens": round(len(text) / 3.2), "counted": False, **chosen,
                "error": None if st["configured"] else "Claude Code is not ready: " + (
                    "start the app with launch.cmd" if not st["code"]["running"] else "the claude command was not found"),
                "version": st["code"]["version"]}
    counted, err = None, None
    try:
        r = _request(text, model=model)
        counted = _client().messages.count_tokens(model=r["model"], system=r["system"], tools=r["tools"],
                                                  messages=r["messages"]).input_tokens
    except Exception as e:  # no credentials or offline: estimate from the length
        err = _explain(e)
    tokens = counted or round(len(text) / 3.2)
    m = 1e-6
    # low: few searches, a short answer; high: every search, long search results re-read, a long answer
    p, q, writes = _price(model, tokens + 3 * 8000), _price(model, tokens + MAX_SEARCHES * 20000), WRITES[effort]
    low = tokens * p["cache_write"] * m + 3 * SEARCH_PRICE + 3 * 8000 * p["input"] * m + writes[0] * p["output"] * m
    high = (tokens * q["cache_write"] * m + tokens * 10 * q["cache_read"] * m + MAX_SEARCHES * SEARCH_PRICE
            + MAX_SEARCHES * 20000 * q["input"] * m + writes[1] * q["output"] * m)
    return {"engine": "api", "tokens": tokens, "counted": counted is not None, "error": err, "low": round(low, 2), "high": round(high, 2),
            **chosen, "max_searches": MAX_SEARCHES}


def _explain(e: Exception) -> str:
    import anthropic

    msg = getattr(e, "message", None) or str(e)
    if "resolve authentication" in msg:  # no credentials at all
        return "no API key or sign-in is set up on the server"
    if type(e) is RuntimeError:  # the app's own message
        return msg[:400]
    if isinstance(e, anthropic.AuthenticationError):
        return "the API key was refused (401): it is wrong, revoked or from another account"
    if isinstance(e, anthropic.PermissionDeniedError):
        return f"not allowed (403): {msg}"
    if isinstance(e, anthropic.RateLimitError):
        return "rate limited (429): try again in a minute"
    if isinstance(e, anthropic.APIConnectionError):
        return "could not reach the Claude API (offline?)"
    if "credit balance" in msg.lower():
        return "the Anthropic account has no API credits left (Console → Billing)"
    return f"{type(e).__name__}: {msg}"[:400]


# ------------------------------------------------------------------ jobs
class Cancelled(Exception):
    pass


_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def jobs() -> list[dict]:
    with _lock:
        return [{k: v for k, v in j.items() if not k.startswith("_")} for j in sorted(_jobs.values(), key=lambda j: -j["started"])]


def cancel(job_id: str) -> bool:
    with _lock:
        j = _jobs.get(job_id)
        if j and j["status"] == "running":
            j["_cancel"] = True
            j["phase"] = "stopping…"
            return True
    return False


def start(kind: str, key: str, label: str, text: str, check) -> dict:
    """Run in a background thread; `check(data)` validates the parsed answer and returns (data, warnings)."""
    def work(job):
        texts, model_id, usage = _call(job, text)
        _finish(job, texts, check, model_id, usage)

    return _launch(kind, key, label, "sending the file", work)


def start_archive(question: str, lang: str, db: Path, index, embed_texts) -> dict:
    """Ask the archive (see archive.py): plan the search with Claude, search here, answer with Claude."""
    question = archive.clean_question(question)
    key = archive.key_of(question, lang)

    def work(job):
        spent: dict = {}
        job["step"] = "working out what to search for"
        try:
            texts, _, used = _call(job, archive.plan_prompt(question, db), archive.PLAN_SYSTEM, "low", web=False)
            _sum(spent, used)
            raw = llm.parse_answer(texts[-1])
        except llm.ImportError_:
            raw = archive.local_plan(question, db)
        plan = archive.read_plan(raw if isinstance(raw, dict) else {}, question, db)
        job["step"] = job["phase"] = "searching the speeches"
        found = archive.find(plan, db, index(), embed_texts)
        if not found:
            raise RuntimeError("no speeches match the question" + (f" (not a deputy of the 12th–15th Saeima: {', '.join(plan['unknown_people'])})"
                                                                   if plan["unknown_people"] else ""))
        if job.get("_cancel"):
            raise InterruptedError
        job["passages"] = len(found)
        job["step"] = f"reading {len(found)} passages"
        texts, model_id, used = _call(job, archive.prompt(question, plan, found, lang), archive.ANSWER_SYSTEM, web=False)
        _sum(spent, used)
        _finish(job, texts, lambda data: archive.check(data, question, lang, plan, found, db), model_id, spent)

    return _launch("archive", key, question, "working out what to search for", work)


def _sum(total: dict, u: dict) -> None:
    for k, v in u.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            total[k] = (total.get(k) or 0) + v
        elif isinstance(v, list):
            total[k] = sorted({*total.get(k, []), *v})
        else:
            total[k] = v


def _launch(kind: str, key: str, label: str, phase: str, work) -> dict:
    with _lock:
        if any(j["status"] == "running" and j["kind"] == kind and j["key"] == key for j in _jobs.values()):
            raise ValueError("Claude is already working on this one")
        if sum(j["status"] == "running" for j in _jobs.values()) >= 2:
            raise ValueError("two Claude runs are already going; wait for one to finish")
        for old in sorted(_jobs.values(), key=lambda j: j["started"])[:-20]:
            if old["status"] != "running":
                _jobs.pop(old["id"], None)
        eng = engine()
        model, effort = choice()
        job = {"id": uuid.uuid4().hex[:12], "kind": kind, "key": key, "label": label, "engine": eng,
               "model": NAMES[model] + (" in Claude Code" if eng == "code" else ""), "model_id": model,
               "effort": AUTO_EFFORT[kind] if effort == "auto" else effort,  # kept for the whole run
               "status": "running", "phase": phase, "step": None, "started": time.time(), "finished": None,
               "searches": 0, "passages": None, "chars": 0, "error": None, "answer": None, "warnings": [], "cost": None}
        _jobs[job["id"]] = job
    threading.Thread(target=_work, args=(job, work), daemon=True).start()
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _work(job: dict, work) -> None:
    try:
        work(job)
    except (Cancelled, InterruptedError):
        job.update(status="cancelled", phase="stopped")
    except llm.ImportError_ as e:
        job.update(status="error", phase="failed", error=f"the answer did not pass the checks: {e}")
    except Exception as e:
        job.update(status="error", phase="failed", error=_explain(e) if job["engine"] == "api" else str(e)[:400])
    finally:
        job["finished"] = time.time()


def _call(job: dict, text: str, system: str = SYSTEM, effort: str | None = None, web: bool = True) -> tuple[list[str], str, dict]:
    """One request with the job's engine, model and effort: (texts of the answer, the model that wrote it, usage)."""
    return (_call_code if job["engine"] == "code" else _call_api)(job, text, system, effort or job["effort"], web)


def cost(u: dict, model: str) -> float:
    m = 1e-6
    p = _price(model, u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"])
    return round(u["input_tokens"] * p["input"] * m + u["output_tokens"] * p["output"] * m
                 + u["cache_creation_input_tokens"] * p["cache_write"] * m + u["cache_read_input_tokens"] * p["cache_read"] * m
                 + u["web_search_requests"] * SEARCH_PRICE, 4)


def _add_usage(total: dict, usage) -> None:
    for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        total[k] += getattr(usage, k, None) or 0
    stu = getattr(usage, "server_tool_use", None)
    total["web_search_requests"] += getattr(stu, "web_search_requests", None) or 0


def _call_api(job: dict, text: str, system: str, effort: str, web: bool) -> tuple[list[str], str, dict]:
    usage = dict.fromkeys(("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "web_search_requests"), 0)
    before = job["cost"] or 0
    try:
        client = _client()
        req = _request(text, system, effort, web, job["model_id"])
        messages = req.pop("messages")
        extra: dict = {}
        msg, texts = None, []
        for _ in range(8):  # a long server-side search loop can pause; send the paused turn back to continue it
            with client.beta.messages.stream(**req, messages=messages, betas=["server-side-fallback-2026-07-01"],
                                             fallbacks="default", **extra) as stream:
                for ev in stream:
                    if job.get("_cancel"):
                        raise Cancelled()
                    if ev.type == "content_block_start":
                        t = ev.content_block.type
                        if t == "server_tool_use" and getattr(ev.content_block, "name", "") == "web_search":
                            job["searches"] += 1
                            job["phase"] = "searching the web"
                        elif t == "thinking":
                            job["phase"] = "thinking"
                        elif t == "text":
                            job["phase"] = "writing the answer"
                    elif ev.type == "content_block_delta" and ev.delta.type == "text_delta":
                        job["chars"] += len(ev.delta.text)
                msg = stream.get_final_message()
            _add_usage(usage, msg.usage)
            texts.append("".join(b.text for b in msg.content if b.type == "text"))
            if msg.stop_reason != "pause_turn":
                break
            messages = messages + [{"role": "assistant", "content": msg.content}]
            if getattr(msg, "container", None):
                extra["container"] = msg.container.id
        if msg.stop_reason == "refusal":
            raise RuntimeError("Claude declined to answer this request")
        if msg.stop_reason == "max_tokens":
            raise RuntimeError("the answer was cut off at the length limit")
        return [texts[-1], "".join(texts)], msg.model, {**usage, "cost": cost(usage, job["model_id"])}
    finally:
        job["cost"] = round(before + cost(usage, job["model_id"]), 4)  # also when it failed or was stopped


def _finish(job: dict, texts: list[str], check, model_id: str, usage: dict) -> None:
    """Parse, check and store the answer, like an import."""
    job["phase"] = "checking the answer"
    try:
        data = llm.parse_answer(texts[0])
    except llm.ImportError_:
        data = llm.parse_answer(texts[-1])
    data, warnings = check(data)
    if data["kind"] != job["kind"] or data["_key"] != job["key"]:
        raise RuntimeError(f"Claude answered for {data['_key']}, not {job['key']}")
    base = re.sub(r"\[.*\]$", "", model_id)  # "claude-opus-5-5[1m]" → "claude-opus-5-5"
    data["model"] = NAMES.get(base, model_id)
    data["_source"] = job["engine"]
    data["_model_id"] = model_id
    data["_effort"] = job["effort"]
    data["_usage"] = {**usage, "seconds": round(time.time() - job["started"])}
    path = llm.store(data, warnings, ("Claude Code" if job["engine"] == "code" else "Claude API") + f" ({model_id})")
    job.update(status="done", phase="done", answer=path.relative_to(llm.STORE).as_posix(), warnings=warnings)


def _call_code(job: dict, text: str, system: str, effort: str, web: bool) -> tuple[list[str], str, dict]:
    """The same request through Claude Code on this computer: the Claude plan, no API tokens."""
    looked = job["searches"]

    def on_event(ev):
        calls = claude_code.web_calls(ev)
        if calls:
            job["searches"] += len(calls)
            job["phase"] = "searching the web"
        elif ev.get("type") == "assistant":
            for b in (ev.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "text":
                    job["chars"] += len(b.get("text") or "")
                    job["phase"] = "writing the answer"
                elif isinstance(b, dict) and b.get("type") == "thinking":
                    job["phase"] = "thinking"
        elif ev.get("type") == "system" and ev.get("subtype") == "init":
            job["phase"] = "reading the file"

    job["phase"] = "waiting for Claude Code on this computer"
    res = claude_code.call(text, system, effort, on_event, lambda: job.get("_cancel"), web=web, model=job["model_id"],
                           timeout=7200 if effort in ("xhigh", "max") else 2400)
    u = res.get("usage") or {}
    stu = u.get("server_tool_use") or {}
    usage = {"input_tokens": u.get("input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
             "cache_creation_input_tokens": u.get("cache_creation_input_tokens", 0),
             "cache_read_input_tokens": u.get("cache_read_input_tokens", 0),
             "web_search_requests": stu.get("web_search_requests", 0), "web_fetch_requests": stu.get("web_fetch_requests", 0),
             "web_lookups": job["searches"] - looked,  # counted from the stream; Claude Code's usage does not include them
             "models": sorted(res.get("modelUsage") or {}), "cost": None, "plan": True, "api_value": res.get("total_cost_usd")}
    return [str(res.get("result") or "")], claude_code.model_of(res, job["model_id"]), usage


def test_code() -> dict:
    """A tiny Claude Code run to check that the bridge works, Claude Code is signed in and it can use the chosen model."""
    model = choice()[0]
    try:
        res = claude_code.call("Reply with the single word: ok", "Answer in one word.", "low", timeout=120, web=False, model=model)
        used = re.sub(r"\[.*\]$", "", claude_code.model_of(res, model))
        return {"ok": True, "model": NAMES.get(used, used),
                "message": "Claude Code answered: it is signed in and ready."}
    except Exception as e:
        return {"ok": False, "message": str(e)[:400]}
