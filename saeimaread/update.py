"""Run the whole pipeline: crawl -> context -> parse -> label -> audio -> db -> embed -> promises.

Usage:  python -m saeimaread.update [--terms 15 14] [--audio] [--force]
"""
from __future__ import annotations

import argparse
import sys

from . import audio, common, context, crawl, db, embed, label, lock, parse, promises


# steps that add to the data; when they fail the rest still runs
OPTIONAL = {"context", "audio", "embed", "promises"}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terms", nargs="+", default=["15", "14", "13", "12"])
    ap.add_argument("--audio", action="store_true", help="download audio for pinned sittings (slow host)")
    ap.add_argument("--force", action="store_true", help="replace the data even if much of what was there is missing now")
    args = ap.parse_args(argv)
    steps = [
        ("crawl", lambda: crawl.main(["--terms", *args.terms] + (["--audio"] if args.audio else []) + (["--force"] if args.force else []))),
        ("parse", lambda: parse.main([])),
        # programmes, agendas (bill numbers), and the 15th Saeima's bill pages and memos
        ("context", lambda: context.main(["--terms", *args.terms] + (["--bills"] if "15" in args.terms else []))),
        ("label", label.main),
        ("audio", audio.main),
        ("db", lambda: db.build(args.force)),
        ("embed", embed.build),  # only new or changed speeches are embedded
        ("promises", promises.main),
    ]
    common.PATIENT = True
    try:
        with lock.hold():
            run(steps)
    except lock.Busy:
        sys.exit("An update is already running (in the app, or in another window). Wait until it ends, then try again.")


def run(steps: list) -> None:
    failed = []
    for name, fn in steps:
        print(f"== {name}", flush=True)
        try:
            fn()
        except Exception as e:
            if name not in OPTIONAL:
                raise
            # Titania down, no network for the model…: keep going, so the new transcripts still go live
            failed.append(name)
            print(f"  ! {name} failed and was skipped: {type(e).__name__}: {e}", flush=True)
    print("done" + (f", except: {', '.join(failed)}" if failed else "") + ": reload the page to see the new data")


if __name__ == "__main__":
    sys.exit(main())
