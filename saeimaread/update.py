"""Run the whole pipeline: crawl -> parse -> label -> audio -> db.

Usage:  python -m saeimaread.update [--terms 15 14] [--audio]
"""
from __future__ import annotations

import argparse
import sys

from . import audio, crawl, db, label, parse


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--terms", nargs="+", default=["15", "14", "13", "12"])
    ap.add_argument("--audio", action="store_true", help="download audio for pinned sittings (slow host)")
    args = ap.parse_args(argv)
    steps = [
        ("crawl", lambda: crawl.main(["--terms", *args.terms] + (["--audio"] if args.audio else []))),
        ("parse", lambda: parse.main([])),
        ("label", label.main),
        ("audio", audio.main),
        ("db", db.build),
    ]
    for name, fn in steps:
        print(f"== {name}", flush=True)
        fn()
    print("done: restart the web container (or reload the page) to see the new data")


if __name__ == "__main__":
    sys.exit(main())
