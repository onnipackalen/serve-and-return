"""Refresh results past the archive's cutoff, from tennisabstract.com.

    python3 tools/ta/refresh.py            fetch what is missing, rebuild the CSVs
    python3 tools/ta/refresh.py --seeds N  how deep into the rankings to seed
    python3 tools/ta/refresh.py --rebuild-only   re-emit from cached pages

Why this exists: Jeff Sackmann's GitHub repos are deleted and the
`Aneeshers` mirror stopped at 2026-06-25 (data to 2026-05-25; qualifying and
Challengers to 2026-06-01).  His own site is still live and current, so
results after the cutoff come from there: main-tour matches land in
data/manual_matches.csv, which load() merges, and qualifying and Challenger
matches in data/manual_qual_chall.csv, which load(qual_chall=True) merges
into the supplement the ratings are fitted on.

Every page row of every level is first merged into data/ta_raw_rows.csv
(ledger.py), before anything is fetched: a page lists only its player's
newest ~20 matches and a fetch overwrites it, so a row that scrolls off is
otherwise gone.  The qualifying/Challenger emit reads that ledger.

What it costs in fidelity, stated plainly: the site publishes serve
*percentages*, not counts.  All five rates share one unknown denominator, so
brute-forcing the denominator against every rate at once recovers the counts
exactly -- verified 53/53 against matches the archive already had, and every
emitted row is re-checked against the site's published dominance ratio, which
is a function of BOTH players' totals and is never fed to the solver.

Matches whose stats the site has not published yet (a tournament still in
progress) are still written, with the score and blank stat columns.  load.py
accepts those and excludes them from ratings by design.

The fetch is polite (0.7s apart) and fully resumable: it skips pages already
on disk, so killing it loses nothing.

Every data path follows load.py's: with TENNIS_DATA set, the CSVs and the
ledger are written two folders above the archive it names, where load()
reads them.  Without an archive there it refuses (exit 1) before reading or
writing anything: every player would be minted a new id.  It refuses too
while the CSVs or the ledger are still in the repository's data/ and not
there (load.stranded): they are merged into, never rebuilt, so a refresh
would start them over from the pages.  Move them, or pass --fresh to start
them empty.  Afterwards the next step is the refit chain,
`sh tools/refit_chain.sh <log>`, which ends with every gate.
"""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

RANK_URL = "https://www.tennisabstract.com/jsplayers/curr_rank_atp.js"


def refresh_rankings():
    """The seed list -- who to fetch first.  Cheap, so always take a fresh one."""
    path = os.path.join(HERE, "rank.js")
    subprocess.run(["curl", "-sL", "-m", "60", RANK_URL, "-o", path],
                   check=False)
    return os.path.exists(path) and os.path.getsize(path) > 10000


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seeds", type=int, default=400,
                    help="how far down the rankings to seed the crawl")
    ap.add_argument("--rebuild-only", action="store_true",
                    help="skip the network; re-emit from cached pages")
    ap.add_argument("--fresh", action="store_true",
                    help="rebuild the CSVs from their sources alone -- the "
                         "pages for the main tour, the raw-row ledger for "
                         "qualifying/Challengers -- discarding rows those no "
                         "longer show (default: merge with the existing "
                         "CSVs -- pages only list recent matches); also "
                         "how to start them, and the ledger, empty beside "
                         "an archive TENNIS_DATA moved")
    a = ap.parse_args()

    os.chdir(ROOT)
    # before anything is read or written: every path below follows
    # TENNIS_DATA (load.py), and without the archive every player would be
    # minted a new id (exit 1, with what to do)
    from build import require_archive
    require_archive("tools/ta/refresh.py")
    # and with the archive moved, the files a refresh merges into must have
    # moved with it: none found there, it would start all three over from
    # the pages and silently lose every row kept so far (exit 1)
    from load import stranded_message
    left = stranded_message("tools/ta/refresh.py")
    if left and not a.fresh:
        sys.exit(left)
    import ledger
    # what the pages show NOW, before a fetch overwrites them (rule 34 on the
    # raw source: the emits keep only the rows they use)
    ledger.merge([ledger.FRAGS])
    if not a.rebuild_only:
        if not refresh_rankings():
            sys.exit("could not fetch the ranking list -- is the site up?")
        import fetch
        from fetch import fetch as get, key_of, ranked
        os.makedirs(os.path.join(HERE, "frags"), exist_ok=True)
        names = ranked(a.seeds)
        print(f"seeding from the top {len(names)} ranked players")
        ok = sum(get(key_of(n)) for n in names)
        print(f"  {ok}/{len(names)} pages")

        # opponents are the point: whoever beat a seed in round one is often
        # ranked well outside any seed list, and both players' pages are
        # needed to reconstruct both sides of a match
        import expand_lib
        expand_lib.close(get)
        ledger.merge([ledger.FRAGS])            # and what they show now

    import emit
    emit.main_emit(keep=not a.fresh)
    emit.main_emit_qc(keep=not a.fresh)
    # the refit chain, not `tennis.py gates && tennis.py fit`: backtest.py
    # --gate re-derives the OLD weights.json from the new data and fails on
    # any refreshed row dated before its as-of day, so `&&` skipped the fit
    print("\nnow run:  sh tools/refit_chain.sh /tmp/chain.log   (refit, then "
          "every gate; the log ends with ALL GATES PASS and == DONE)")


if __name__ == "__main__":
    main()
