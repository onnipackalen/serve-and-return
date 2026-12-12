"""Join bookmaker rows to archive matches, and report honestly on the misses.

    python3 tools/odds/join.py 2025

Matching is on PLAYERS, DATE and ROUND, never on the result:

  * the archive dates a match by when its TOURNAMENT started, the odds sheet
    by the day it was played, so the two differ by up to a fortnight: a
    window, not an equality.  It is one-sided, from the day before the start
    to 16 days after it, because a match is never played before its event
    begins.  Until 2026-12-12 it was +/-20 days, and a late round joined the
    same pair's match at the NEXT event: the 2025 Rome final went to the
    Roland Garros final and Cincinnati's to the US Open's (3 rows in 2024,
    7 in 2025).
  * the same pair can meet twice in a few weeks, so the round has to agree
    before the date decides: QF/SF/F/RR exactly, and the sheet's numbered
    early rounds (R1-R4, counted from the first round played, whatever the
    draw size) never to a QF/SF/F/RR row.  Then the nearest date.
  * each archive match joins at most one odds row, taken in play-date order.

A join is only trustworthy if you know what it dropped, so the report breaks
the failures down by cause instead of printing one percentage.
"""

import collections
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import csv
import glob
import players
from load_odds import load_season, devig, resolve, odds_name_key

# play date minus the archive's tournament start, in days: the day before
# the listed start (Sunday first rounds) to a two-week event's final plus a
# rain day.  2024-2025 joins use -1..13.
WINDOW = (-1, 16)
POOL_DAYS = 20      # name disambiguation: players seen within this many days
EXACT = {"QF", "SF", "F", "RR"}     # the sheet and the archive name these alike
EARLY = {"R1", "R2", "R3", "R4"}    # the sheet's numbering, not the draw size's


def round_fits(odds_round, arch_round):
    """Could the sheet's round be this archive row's round?"""
    if odds_round in EXACT:
        return arch_round == odds_round
    if odds_round in EARLY:
        return arch_round not in EXACT
    return True


def archive_matches(y0, y1):
    """Archive rows with ids, names and dates -- the CSV directly, because
    load.Match drops player names and this join needs them to be audited."""
    out = []
    files = [f"data/sackmann/atp/atp_matches_{y}.csv" for y in range(y0, y1 + 1)]
    files = [f for f in files if os.path.exists(os.path.join(ROOT, f))]
    if os.path.exists(os.path.join(ROOT, "data/manual_matches.csv")):
        files.append("data/manual_matches.csv")
    for f in files:
        for r in csv.DictReader(open(os.path.join(ROOT, f))):
            d = r["tourney_date"]
            if not (d and len(d) == 8):
                continue
            y = int(d[:4])
            if not (y0 <= y <= y1):
                continue
            out.append({
                "date": dt.date(int(d[:4]), int(d[4:6]), int(d[6:])),
                "w_id": r["winner_id"], "l_id": r["loser_id"],
                "w_name": r["winner_name"], "l_name": r["loser_name"],
                "tname": r["tourney_name"], "round": r["round"],
                "tid": r["tourney_id"], "score": r["score"],
                "has_stats": bool(r["w_svpt"] and r["l_svpt"]),
            })
    return out


def name_table(matches):
    t = {}
    for m in matches:
        t[m["w_id"]] = m["w_name"]
        t[m["l_id"]] = m["l_name"]
    return t


def build_prominence(matches):
    c = collections.Counter()
    for m in matches:
        c[m["w_id"]] += 1
        c[m["l_id"]] += 1
    return lambda pid: c.get(pid, 0)


def join(odds_rows, matches, window=WINDOW):
    """[(odds_row, archive_match)] plus a breakdown of what failed.

    `window` is (lo, hi): play date minus tournament start, in days.  Pairs
    come back in the order of `odds_rows`.
    """
    lo, hi = window
    names = name_table(matches)
    prom = build_prominence(matches)
    by_pair = collections.defaultdict(list)
    for m in matches:
        by_pair[(m["w_id"], m["l_id"])].append(m)

    # players seen around each date, to disambiguate a shared surname+initial
    by_date = collections.defaultdict(set)
    for m in matches:
        by_date[m["date"]].add(m["w_id"])
        by_date[m["date"]].add(m["l_id"])

    def pool_for(d):
        pool = set()
        for k in range(-POOL_DAYS, POOL_DAYS + 1):
            pool |= by_date.get(d + dt.timedelta(days=k), set())
        return pool

    def in_window(o, m):
        return lo <= (o["date"] - m["date"]).days <= hi

    chosen, taken, fails = {}, set(), collections.Counter()
    unresolved = collections.Counter()
    # play-date order, so a row the same pair played earlier claims its
    # archive match first
    order = sorted(range(len(odds_rows)), key=lambda i: odds_rows[i]["date"])
    for i in order:
        o = odds_rows[i]
        pool = pool_for(o["date"])
        w = resolve(o["winner"], names, prom, pool)
        l = resolve(o["loser"], names, prom, pool)
        if not w or not l:
            fails["name did not resolve"] += 1
            if not w:
                unresolved[o["winner"]] += 1
            if not l:
                unresolved[o["loser"]] += 1
            continue
        if w["id"] == l["id"]:
            fails["both names resolved to one player"] += 1
            continue
        near = [m for m in by_pair.get((w["id"], l["id"]), [])
                if in_window(o, m)]
        if not near:
            # the pair may exist but with the archive recording the other
            # winner, which would be a genuine data disagreement worth seeing
            rev = by_pair.get((l["id"], w["id"]), [])
            if any(in_window(o, m) for m in rev):
                fails["winner disagrees with archive"] += 1
            else:
                fails["no archive match for this pair+date"] += 1
            continue
        fit = [m for m in near if round_fits(o["round"], m["round"])]
        if not fit:
            fails["round disagrees with archive"] += 1
            continue
        free = [m for m in fit if id(m) not in taken]
        if not free:
            fails["archive match already joined"] += 1
            continue
        m = min(free, key=lambda m: abs((o["date"] - m["date"]).days))
        taken.add(id(m))
        chosen[i] = m
    pairs = [(odds_rows[i], chosen[i]) for i in sorted(chosen)]
    return pairs, fails, unresolved


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2025
    path = os.path.join(HERE, "data", f"{year}.xlsx")
    if not os.path.exists(path):
        sys.exit(f"missing {path}")
    odds = [o for o in load_season(path) if o["psw"] and o["psl"]]
    matches = archive_matches(year - 1, year + 1)
    print(f"odds rows with Pinnacle closing : {len(odds):,}")
    print(f"archive matches {year-1}-{year+1}        : {len(matches):,}")

    pairs, fails, unresolved = join(odds, matches)
    print(f"\njoined                          : {len(pairs):,}  "
          f"({len(pairs)/len(odds):.1%})")
    for k, v in fails.most_common():
        print(f"  {k:<34} {v:,}")
    if unresolved:
        print("\n  most common unresolved names:")
        for n, c in unresolved.most_common(8):
            print(f"    {n!r:26} {c}")

    # audit: the join must not be silently pairing the wrong people
    print("\n  sample joins:")
    for o, m in pairs[:5]:
        print(f"    {o['date']}  {o['winner']:<16} d. {o['loser']:<16} -> "
              f"{m['date']}  {m['w_name']} d. {m['l_name']}  ({m['tname']})")
    stats = sum(1 for _o, m in pairs if m["has_stats"])
    print(f"\n  joined matches the model can price (have serve stats): "
          f"{stats:,}/{len(pairs):,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
