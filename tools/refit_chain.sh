#!/bin/sh
# The full refit after a model change, in the order the artefacts depend on
# each other.  Run from anywhere; logs to $1 (default /tmp/refit_chain.log).
#
#   sh tools/refit_chain.sh /tmp/chain.log
#
# About 25 minutes at the 7-day cadence when nothing else is running (the
# path sweep prices six configs in one walk and is the slow step: 383 s
# alone, 3,711 s with two other walks alongside -- ~1.5 hours for the chain
# when contended); ~15 minutes at 91 days.  Every step writes the file the
# next one reads, so do not reorder them.
#
# Safe to fail part way (2026-12-12):
#   - Before anything is rewritten, every file a step writes is copied to
#     cache/chain-backup-<time>/.  If a step or a gate fails, the end of the
#     log and the terminal say how to put all of them back.  A run that ends
#     "== DONE" keeps the newest three backups, its own among them, and
#     deletes the older ones (about 65 MB each, 64 MB of it residuals.json).
#   - A failed step stops the steps after it, but the gates still run, so the
#     log shows what state was left behind.  "== DONE" is written only when
#     every step ran and the log says ALL GATES PASS.  When every step ran
#     and only a gate failed, the files are all this run's: the log names
#     the gate, and the backup is there if they should not ship.
#   - The odds steps (disagree, m4) need the bookmaker workbooks in
#     tools/odds/data/, which are private and git-ignored.  Without them those
#     steps are skipped with a message, data/market_check.json and the bands'
#     re-measurement keep their last values, and the chain goes on to the
#     gates.
LOG=${1:-/tmp/refit_chain.log}
case $LOG in /*) ;; *) LOG="$(pwd)/$LOG" ;; esac
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)
ODDS=tools/odds/data
BACKUP=cache/chain-backup-$(date +%Y%m%d-%H%M%S)
# every file a step below rewrites: the shipped state and the caches it is
# derived through
OUTPUTS="weights.json fitted_params.json fitted_curves.json
confidence_model.json data/player_traits.json data/market_check.json
tools/residuals.json tools/odds/disagree_cache.json tools/_pathsweep/all.json"

FAILED=""
SKIPPED=""
step() {            # step <header> <command...>: a new "== header" line
  CUR=$1
  shift
  echo "== $CUR"
  run "$@"
}
run() {             # run <command...>: under the current header, unless an
                    # earlier step failed (each step reads what the last wrote)
  if [ -n "$FAILED" ]; then
    echo "skipped, because '$FAILED' failed: $*"
    return 0
  fi
  "$@" || FAILED=$CUR
}
skip() {            # skip <header> <why>: an odds step with no workbook
  echo "== $1"
  echo "skipped: $2"
  SKIPPED="$SKIPPED, $1"
}

RESTORE="cd '$ROOT' && cp -Rp '$BACKUP/.' ."
failed() {          # failed <what> <status> [mixed]: say so, and how to undo
                    # the run, then stop.  "mixed": a step did not finish
  echo "== FAILED: $1"
  if [ -n "$3" ]; then
    echo "The shipped files may now be a mix of this run and the last one."
    echo "To put back everything as it was before this run:"
  else
    echo "Every step completed: the shipped files are all this run's."
    echo "If the failed gate means they should not ship, put back the files"
    echo "from before this run:"
  fi
  echo "  $RESTORE"
  echo "(a file that did not exist before the run is not removed)"
  {
    echo "refit chain: FAILED -- $1 (see $LOG)"
    echo "  to put back the files from before this run:  $RESTORE"
  } >&3
  exit "${2:-1}"
}

exec 3>&1           # the terminal, for the last word
exec >"$LOG" 2>&1
echo "refit chain: log $LOG" >&3

echo "== backup"
n=0
for f in $OUTPUTS; do
  [ -f "$f" ] || continue
  if ! { mkdir -p "$BACKUP/$(dirname "$f")" && cp -p "$f" "$BACKUP/$f"; }; then
    echo "could not copy $f to $BACKUP -- stopping before anything is rewritten"
    echo "refit chain: backup FAILED, nothing was changed (see $LOG)" >&3
    exit 1
  fi
  n=$((n + 1))
done
echo "copied $n files to $BACKUP ($(du -sh "$BACKUP" 2>/dev/null | cut -f1 | tr -d " "))"
trap 'failed "interrupted" 130 mixed' INT TERM

step "weights"        python3 weights.py --rebuild
step "gate"           python3 backtest.py --gate
step "backtest"       python3 backtest.py
step "pathsweep"      python3 tools/pathsweep.py all
step "curves build"   python3 tools/curves.py build
step "curves loo"     python3 tools/curves.py loo
# the two event curves dropped on 2026-12-10, re-asked every chain
step "curves add"     python3 tools/curves.py add event_gwp event_sets_lost
step "curves antisym" python3 tools/curves.py antisym --logit matches_28d home age form_spw resid_prior entry
step "curves fit"     python3 tools/curves.py fit matches_28d home age form_spw resid_prior entry
step "curves write"   python3 tools/curves.py write
step "confidence"     python3 confidence.py fit
# bands reads the cache build writes; it runs only if build succeeded
if ls "$ODDS"/*.xlsx >/dev/null 2>&1; then
  step "disagree"     python3 tools/odds/disagree.py build
  run                 python3 tools/odds/disagree.py bands
else
  skip "disagree" "no odds workbooks in $ODDS (private, git-ignored)"
fi
for y in 2025 2024; do
  if [ -f "$ODDS/$y.xlsx" ]; then
    step "m4 $y"      python3 tools/odds/m4.py "$y"
  else
    skip "m4 $y" "$ODDS/$y.xlsx is missing (private, git-ignored)"
  fi
done
# the shipped price, curves applied out of sample, against backtest's two
# Elos: adds elo_after_curves to fitted_params.json (backtest and curves
# build drop it, curves write when it moves a curve value).  No step reads
# it (the app's model tab does), so it runs last: if
# it refuses (not backtest's matches or Elos), every refitted file is
# already written, though the chain still ends FAILED on it
step "curves elo"     python3 tools/curves.py elo
# always, even after a failure: the log must say what state was left
echo "== gates"
python3 tennis.py gates
GATES=$?

if [ -z "$FAILED" ] && [ "$GATES" -eq 0 ]; then
  [ -n "$SKIPPED" ] && echo "skipped, no odds workbooks: ${SKIPPED#, }"
  # keep the newest three backups, this run's among them; the names sort by
  # time.  A failed run never gets here, so its backup stays
  OLD=$(ls -d cache/chain-backup-[0-9]* 2>/dev/null | sort -r | tail -n +4)
  for d in $OLD; do rm -rf "$d"; done
  [ -n "$OLD" ] &&
    echo "removed $(echo "$OLD" | wc -l | tr -d ' ') older backup(s), kept three"
  echo "== DONE"
  echo "refit chain: done, ALL GATES PASS${SKIPPED:+ (skipped: ${SKIPPED#, })}" >&3
  exit 0
fi

# which gates failed, as tennis.py gates names them on its last line
GATELINE=$(grep 'GATE(S) FAILED' "$LOG" | tail -n 1)
if [ -n "$FAILED" ]; then
  WHAT="step '$FAILED' failed, so the steps after it did not run"
  [ "$GATES" -ne 0 ] &&
    WHAT="$WHAT, and the gates failed${GATELINE:+ ($GATELINE)}"
  failed "$WHAT" 1 mixed
fi
failed "every step completed, but the gates failed${GATELINE:+ ($GATELINE)}" 1
