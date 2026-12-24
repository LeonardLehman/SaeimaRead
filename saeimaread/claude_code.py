"""Run Claude Code on the host computer from the app in Docker: your Claude login and plan, not API tokens.

The container cannot start programs on the host, so the two share a folder, data/claude-queue/:
  the app writes   <id>.system.txt, <id>.prompt.md, then <id>.request.json (last, so it is complete)
  the bridge       (tools/claude-bridge.ps1, started by launch.cmd) renames the request to <id>.started.json,
                   runs `claude -p` with only the web tools (or none), streams its output to <id>.out.jsonl and
                   errors to <id>.err.txt, and writes <id>.done.json when the process ends
  to stop a run    the app writes <id>.cancel
The bridge also writes bridge.json every second (time, Claude Code version), so the app knows it runs.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid

from .common import ROOT

QUEUE = ROOT / "data" / "claude-queue"
MODEL = "claude-opus-5-6"
# used by Claude Code when the chosen model is overloaded; the stored answer names the model that wrote it
FALLBACK = {"claude-fable-5-2": "claude-opus-5-6", "claude-opus-5-6": "claude-sonnet-5-6", "claude-opus-5-5": "claude-sonnet-5-6",
            "claude-sonnet-5-6": "claude-haiku-5-5", "claude-haiku-5-5": "claude-sonnet-5-6"}
WEB_TOOLS = {"WebSearch", "WebFetch"}


class CodeError(RuntimeError):
    pass


def bridge() -> dict:
    """The bridge's last heartbeat; running = written in the last 30 seconds (clocks of host and VM may differ a little)."""
    try:
        b = json.loads((QUEUE / "bridge.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"running": False, "claude": False, "version": None}
    b["running"] = abs(time.time() - float(b.get("time") or 0)) < 30
    return b


def explain(msg: str) -> str:
    low = msg.lower()
    if re.search(r"oauth|authenticat|log ?in|not logged|credential|401", low):
        return "Claude Code is not signed in on this computer: open a terminal, run claude and type /login, then try again"
    if "limit" in low:
        return f"your Claude plan's usage limit is reached ({msg.strip()[:160]})"
    return msg.strip()[:400] or "Claude Code stopped without a message"


def _cleanup(jid: str, queue=None) -> None:
    queue = queue or QUEUE
    for f in queue.glob(f"{jid}.*"):
        try:
            f.unlink()
        except OSError:
            pass  # still open on the host: removed with the next run's sweep
    for f in queue.glob("*.*"):  # leftovers of runs that ended over an hour ago (files the host still held open)
        try:
            if f.name != "bridge.json" and f.is_file() and time.time() - f.stat().st_mtime > 3600:
                f.unlink()
        except OSError:
            pass


def _stop(jid: str, wait: int = 90) -> None:
    """End a run that has not finished. The bridge looks for <id>.cancel about once a second, so the file must stay until
    the bridge reports the end; the waiting happens in the background, and the user gets the answer at once."""
    try:
        (QUEUE / f"{jid}.request.json").unlink()  # not picked up yet: it never starts
        return _cleanup(jid)
    except OSError:
        pass
    (QUEUE / f"{jid}.cancel").touch()

    def tidy(queue=QUEUE):
        end = time.time() + wait
        while time.time() < end and not (queue / f"{jid}.done.json").exists():
            time.sleep(0.5)
        if (queue / f"{jid}.done.json").exists():
            _cleanup(jid, queue)  # otherwise the signal stays for a bridge that is slow; a later run sweeps it

    threading.Thread(target=tidy, daemon=True).start()


def call(prompt: str, system: str, effort: str = "high", on_event=None, cancelled=lambda: False, timeout: int = 2400,
         web: bool = True, model: str = MODEL) -> dict:
    """Run one `claude -p` through the bridge; returns the final "result" event of the stream.
    web=False runs without any tool: the answer can only come from the prompt.
    on_event(event) gets every streamed event (assistant messages with their tool calls and text)."""
    b = bridge()
    if not b["running"]:
        raise CodeError("the Claude Code bridge is not running: start the app with launch.cmd (it starts the bridge)")
    if not b.get("claude"):
        raise CodeError("Claude Code (the claude command) was not found on this computer: install it from claude.com/claude-code")
    QUEUE.mkdir(parents=True, exist_ok=True)
    jid = uuid.uuid4().hex[:16]
    f = lambda ext: QUEUE / f"{jid}.{ext}"  # noqa: E731
    f("system.txt").write_text(system, encoding="utf-8")
    f("prompt.md").write_text(prompt, encoding="utf-8")
    tmp = f("tmp")
    tmp.write_text(json.dumps({"id": jid, "model": model, "fallback": FALLBACK.get(model, MODEL), "effort": effort, "tools": "web" if web else "none"}), encoding="utf-8")
    os.replace(tmp, f("request.json"))
    t0, pos, buf, result, gone, done = time.time(), 0, b"", None, None, False
    try:
        while True:
            if cancelled():
                raise InterruptedError
            if f("request.json").exists() and time.time() - t0 > 20:
                raise CodeError("the Claude Code bridge did not pick up the request: restart the app with launch.cmd")
            done = f("done.json").exists()
            out = f("out.jsonl")
            if out.exists():
                with open(out, "rb") as fh:
                    fh.seek(pos)
                    chunk = fh.read()
                pos += len(chunk)
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if ev.get("type") == "result":
                        result = ev
                    elif on_event:
                        on_event(ev)
            if result or done:
                break
            if not bridge()["running"]:
                gone = gone or time.time()
                if time.time() - gone > 30:
                    raise CodeError("the Claude Code bridge stopped (was the launcher window closed?)")
            else:
                gone = None
            if time.time() - t0 > timeout:
                raise CodeError(f"Claude Code did not finish within {timeout // 60} minutes")
            time.sleep(0.7)
        if not result:
            try:
                err = f("err.txt").read_text(encoding="utf-8", errors="replace")[-400:]
            except OSError:
                err = ""
            raise CodeError(explain(err or "Claude Code stopped without an answer"))
        if result.get("is_error") or result.get("subtype") != "success":
            raise CodeError(explain(str(result.get("result") or result.get("subtype") or "")))
        return result
    finally:
        if result or done:
            _cleanup(jid)
        else:  # stopped by the user, too slow, or an error here: Claude must not go on alone and use up the plan
            _stop(jid)


def model_of(result: dict, model: str = MODEL) -> str:
    """The model that wrote the answer. Claude Code also runs a small model (Haiku) to digest web pages, which
    can write more tokens than the main one, so the requested model wins, then the fallback, then the busiest."""
    usage = result.get("modelUsage") or {}
    for want in (model, FALLBACK.get(model, MODEL)):
        for m in usage:
            if m == want or m.startswith(want + "["):
                return m
    if not usage:
        return model
    return max(usage, key=lambda m: (usage[m] or {}).get("outputTokens", 0))


def web_calls(ev: dict) -> list[str]:
    """Names of the web tools an assistant message calls."""
    if ev.get("type") != "assistant":
        return []
    return [b.get("name") for b in (ev.get("message") or {}).get("content") or []
            if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in WEB_TOOLS]
