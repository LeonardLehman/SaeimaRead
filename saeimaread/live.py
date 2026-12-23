"""The database file the web app reads: copied to a fast disk, with the indexes and totals its pages need.

In Docker, data/saeima.db sits in a folder of the host, which is several times slower to read than the container's
own disk, so the app serves a copy ($SAEIMA_DB). The copy is kept between starts and made again only when the
original has changed.

Usage:  python -m saeimaread.live     (the container runs this before the web server)
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from pathlib import Path

from .common import ROOT

BUILT = ROOT / "data" / "saeima.db"

# Made from the other tables. Without them each page would read whole speeches to add up word counts, or every
# word and every single vote of a term.
TUNE = """
CREATE INDEX IF NOT EXISTS sp_debate ON speeches(term, topic, faction, person, sitting_id, date, words)
  WHERE kind='member' AND role='debate';
CREATE TABLE word_totals(term INT, stem TEXT, n INT, PRIMARY KEY(term, stem)) WITHOUT ROWID;
INSERT INTO word_totals SELECT term, stem, SUM(n) FROM word_counts GROUP BY term, stem;
DROP INDEX IF EXISTS wc_stem;
-- how many votes each deputy cast while their party had a line
CREATE TABLE line_votes(term INT, year TEXT, person TEXT, n INT, PRIMARY KEY(term, year, person)) WITHOUT ROWID;
INSERT INTO line_votes SELECT v.term, COALESCE(substr(v.time,1,4), ''), c.person, COUNT(*)
  FROM votes v JOIN vote_casts c ON c.nr=v.nr JOIN party_votes p ON p.nr=c.nr AND p.faction=c.faction
  WHERE p.majority IS NOT NULL AND c.vote IN ('Par','Pret','Atturas') GROUP BY 1, 2, 3;
"""


def tune(con: sqlite3.Connection) -> bool:
    """Add what TUNE makes, once, all or nothing; False if it was there already."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='line_votes'").fetchone():
        return False
    con.commit()
    try:
        con.executescript("BEGIN;" + TUNE + "COMMIT;")
    except sqlite3.Error:
        if con.in_transaction:
            con.rollback()
        raise
    return True


def tune_file(db: Path) -> bool:
    """For a database built before TUNE existed."""
    con = sqlite3.connect(db)
    try:
        return tune(con)
    finally:
        con.close()


def _version(p: Path) -> str:
    s = p.stat()
    return f"{s.st_size} {s.st_mtime_ns}"


def copy(src: Path, dst: Path) -> bool:
    """Bring dst up to date with src; False if it already was. Pages being read keep the old file meanwhile."""
    stamp = dst.with_name(dst.name + ".from")  # which version of src dst was made from
    version = _version(src)
    if dst.exists() and stamp.exists() and stamp.read_text() == version:
        return False
    tmp = dst.with_name(dst.name + ".new")
    shutil.copyfile(src, tmp)
    tune_file(tmp)
    stamp.unlink(missing_ok=True)
    os.replace(tmp, dst)
    stamp.write_text(version)
    return True


def main() -> int:
    dst = Path(os.environ.get("SAEIMA_DB") or BUILT)
    if not BUILT.exists():
        print("No data/saeima.db yet: build it with  docker compose run --rm update  (or launch.cmd --update)", file=sys.stderr)
        return 1
    if dst.resolve() != BUILT.resolve():
        copy(BUILT, dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
