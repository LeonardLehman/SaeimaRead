"""Label a sitting's deputy speeches with Claude and save them as annotations
(the same format as the hand labels), then point sittings.json at the file.

  python -m saeimaread.analyze --sitting 15-2026-12-03-reg --dry-run   # print the first request
  python -m saeimaread.analyze --sitting 15-2026-12-03-reg             # needs `ant auth login` or ANTHROPIC_API_KEY

The rest of the pipeline (label -> db) then uses these labels instead of the rules.
"""
from __future__ import annotations

import argparse
import json
from itertools import groupby
from typing import Literal

from pydantic import BaseModel, Field

from .common import ANNOTATIONS, PROCESSED, ROOT
from .parse import load_index

TOPICS = {"aviation": "State companies & airBaltic", "pay": "Public pay & budget", "tax": "Taxes & fuel prices",
          "language": "Language, culture & media", "values": "Family, gender & values", "climate": "Climate & energy rules",
          "nature": "Nature, forests & property", "justice": "Justice, courts & safety", "migration": "Migration & universities",
          "ukraine": "Foreign affairs, Ukraine & Russia", "culture": "Culture & copyright", "security": "Defence & security",
          "social": "Social welfare, health & pensions", "governance": "Governance & procedure"}
POSITIONS = ("support", "oppose", "mixed", "unclear")
ROLES = ("debate", "rapporteur", "procedural", "announcement")
TONES = ("formal", "constructive", "critical", "combative", "sarcastic", "emotional")
MODEL = "claude-opus-5-5"


# ---------------------------------------------------------------- API labelling
class SpeechLabel(BaseModel):
    id: str = Field(description="last 4 digits of the speech id, as given")
    t: Literal[tuple(TOPICS)]  # type: ignore[valid-type]
    p: Literal[POSITIONS]  # type: ignore[valid-type]
    role: Literal[ROLES]  # type: ignore[valid-type]
    tone: Literal[TONES]  # type: ignore[valid-type]
    s: float = Field(ge=-1, le=1, description="sentiment, -1 hostile/alarmed .. +1 approving/hopeful")
    i: float = Field(ge=0, le=1, description="rhetorical heat, 0 calm .. 1 heated")
    a: list[str] = Field(description="2-4 short English argument tags")
    sum: str = Field(description="one-line English summary")
    q: str = Field(description="exact Latvian quote copied from the speech")
    vote: str | None = Field(default=None, description="substring of the vote motive this speech argues about")


class AgendaLabels(BaseModel):
    speeches: list[SpeechLabel]


SYSTEM = f"""You label speeches from the Latvian parliament (Saeima) for a research dashboard.
For each speech return:
- t: topic, one of {json.dumps(TOPICS, ensure_ascii=False)}
- p: the speaker's position on the motion being debated (support/oppose/mixed/unclear).
  Judge from what they say they will vote or ask others to vote, not from tone.
- role: rapporteur (reports for a committee), debate, procedural (dates, deadlines), announcement.
- tone, s (sentiment), i (rhetorical heat): from the words only.
- q: copy a short quote VERBATIM from the speech that best supports p and s. Never paraphrase.
- vote: if several votes follow the debate, a distinctive substring of the motive the speech is about.
Be even-handed across parties. Do not infer positions from party membership."""


def label_with_claude(sid: str, speeches: list[dict], votes: list[dict], dry_run: bool) -> dict:
    import anthropic

    client = anthropic.Anthropic()
    labels: dict[str, dict] = {}
    members = [s for s in speeches if s["kind"] == "member"]
    for agenda, group in groupby(members, key=lambda s: s["agenda_title"]):
        group = list(group)
        motives = [v["motive"] for v in votes if fold_in(agenda, v["motive"])][:6]
        body = {
            "agenda_item": agenda,
            "votes_that_followed": motives,
            "speeches": [
                {"id": s["id"][-4:], "speaker": s["speaker"], "faction": s.get("faction_on_day"),
                 "chair_announced": s.get("announced_as"), "text": s["text"]}
                for s in group
            ],
        }
        request = dict(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": json.dumps(body, ensure_ascii=False)}],
            output_format=AgendaLabels,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if dry_run:
            print(json.dumps({k: v for k, v in request.items() if k != "output_format"}, ensure_ascii=False)[:3000])
            return {}
        resp = client.beta.messages.parse(**request)
        if resp.stop_reason == "refusal":
            print(f"  refused for agenda item {agenda[:60]!r}; left unlabelled")
            continue
        for lab in resp.parsed_output.speeches:
            labels[lab.id] = lab.model_dump(exclude={"id"}, exclude_none=True)
        print(f"  labelled {len(group)} speeches: {agenda[:60]}")
    out = {"sitting": sid, "annotator": MODEL, "method": "API, one request per agenda item", "speeches": labels}
    path = ANNOTATIONS / f"{sid}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {path}; add it to sittings.json as \"annotations\" for {sid}")
    return out



def fold_in(agenda: str, motive: str | None) -> bool:
    from .parse import fold

    words = [w for w in fold(agenda).split() if len(w) > 4]
    return bool(motive) and sum(w in fold(motive) for w in words) >= max(1, len(words) // 2)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sitting", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    s = next(x for x in load_index() if x["id"] == args.sitting)
    d = PROCESSED / s["id"]
    speeches = json.loads((d / "speeches.json").read_text(encoding="utf-8"))
    votes = json.loads((d / "votes.json").read_text(encoding="utf-8"))
    label_with_claude(s["id"], speeches, votes, args.dry_run)


if __name__ == "__main__":
    main()
