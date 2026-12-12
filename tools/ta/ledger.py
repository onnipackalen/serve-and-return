"""Every row a tennisabstract page has ever shown, kept for good.

    python3 tools/ta/ledger.py                   merge tools/ta/frags
    python3 tools/ta/ledger.py DIR [DIR ...]     merge other folders of pages
    python3 tools/ta/ledger.py --tgz FILE.tgz    merge a tarball of pages

A page lists only its player's newest ~20 matches (median 20, at most 25),
and every refresh overwrites it (fetch.py), so a row that scrolls off is
gone unless it was written down first.  The emits keep only what they use --
main-tour rows in data/manual_matches.csv, qualifying and Challenger rows in
data/manual_qual_chall.csv -- so this file keeps EVERY parsed row of every
level, futures included: a later emit, or a fix to one, can re-read what the
pages once showed.  refresh.py merges the pages in before it fetches, so
nothing is overwritten unrecorded.  Merged, never regenerated (rule 34).

One row per (owner, date, tourney, round, opponent): the page's own player
(its url key), the date as YYYYMMDD in `day`, and the opponent's url key
(the printed opponent name when the page links none).  The parsed fields are
kept as the page printed them, so a ledger row reads like parse_frag.parse's
output.  When a page shows a row again, the version with serve stats wins,
then the one with a score, then the newer page; first_seen / last_seen are
the dates of the oldest and newest page that showed it.
"""
import csv
import datetime as dt
import glob
import os
import sys
import tarfile
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_frag import parse                                    # noqa: E402
from build import clean, split_result, ta_date                  # noqa: E402
from load import LEDGER, stranded_message                       # noqa: E402

S = os.path.dirname(os.path.abspath(__file__))
FRAGS = os.path.join(S, "frags")
# beside the manual files (load.LEDGER), so TENNIS_DATA moves it with them
PATH = LEDGER
FIELDS = ("date", "tourney", "surface", "round", "rk", "vrk", "result",
          "score", "dr", "ace_pct", "df_pct", "first_in", "first_pct",
          "second_pct", "bpsvd", "time", "opp_key")
COLUMNS = ("owner", "day") + FIELDS + ("first_seen", "last_seen")


def opponent(row):
    """The opponent as the key names them: the url key, else the name."""
    if row["opp_key"]:
        return row["opp_key"]
    sp = split_result(row["result"])
    return clean(sp[1] if sp[2] else sp[0]) if sp else row["result"]


def key(r):
    return (r["owner"], r["day"], r["tourney"], r["round"], opponent(r))


def _rank(r):
    """Which of two versions of one row to keep."""
    return (bool((r["ace_pct"] or "").strip()), bool((r["score"] or "").strip()),
            r["last_seen"])


def read(path=None):
    """The ledger's rows, oldest first; [] when there is none yet."""
    path = path or PATH
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def page_rows(folder):
    """(owner, parsed row, seen date) for every page in a folder."""
    for f in sorted(glob.glob(os.path.join(folder, "*.js"))):
        seen = dt.date.fromtimestamp(os.path.getmtime(f)).isoformat()
        owner = os.path.basename(f)[:-3]
        for row in parse(f):
            yield owner, row, seen


def merge(folders, path=None, verbose=True):
    """Merge every row of every page in `folders` into the ledger.

    Returns (rows now in the ledger, rows new to it, rows updated).  Never
    drops a row: a page that no longer shows one changes nothing.
    """
    path = path or PATH
    by = {key(r): r for r in read(path)}
    new = upd = 0
    for folder in folders:
        for owner, row, seen in page_rows(folder):
            try:
                day = ta_date(row["date"])
            except (KeyError, ValueError):
                continue                        # not a dated result row
            r = {"owner": owner, "day": day, "first_seen": seen,
                 "last_seen": seen}
            r.update({f: row.get(f, "") for f in FIELDS})
            k = key(r)
            o = by.get(k)
            if o is None:
                by[k] = r
                new += 1
                continue
            first = min(o["first_seen"], seen)
            last = max(o["last_seen"], seen)
            if _rank(r) > _rank(o) and any(r[f] != o[f] for f in FIELDS):
                o.update({f: r[f] for f in FIELDS})
                upd += 1
            o["first_seen"], o["last_seen"] = first, last
    rows = sorted(by.values(), key=lambda r: (r["day"], r["owner"],
                                              r["tourney"], r["round"]))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)
    if verbose:
        print(f"raw-row ledger {path}: {len(rows):,} rows "
              f"({new:,} new, {upd:,} updated)")
    return len(rows), new, upd


def merge_tgz(tgz, path=None, verbose=True):
    """Merge a tarball of pages (cache/frags-YYYYMMDD.tgz), extracted into a
    temporary directory: never next to tools/ta/frags, whose .gitignore
    entry is that exact path."""
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(tgz) as tf:
            tf.extractall(tmp, filter="data")
        folders = sorted({os.path.dirname(p) for p in
                          glob.glob(os.path.join(tmp, "**", "*.js"),
                                    recursive=True)})
        return merge(folders, path, verbose)


if __name__ == "__main__":
    # a ledger left in the repository's data/ while TENNIS_DATA moved the
    # archive: merging would start a new one and orphan its history (exit 1)
    left = stranded_message("tools/ta/ledger.py", fresh="run "
                            "tools/ta/refresh.py --rebuild-only --fresh")
    if left:
        sys.exit(left)
    args = sys.argv[1:]
    if args[:1] == ["--tgz"]:
        for t in args[1:]:
            merge_tgz(t)
    else:
        merge(args or [FRAGS])
