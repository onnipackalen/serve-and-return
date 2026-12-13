"""
Price a matchup from as many pre-match variables as you can supply.

    python3 price.py "Sinner" "Alcaraz" --surface Clay --best-of 5
    python3 price.py Djokovic Alcaraz --surface Grass --date 2025-07-01
    python3 price.py --list Medvedev

Every variable in docs/notebook.md is accepted.  Only some of them currently
move the number, and the output says which -- a tool that silently ignored
--temp-c would be worse than one that refused it.  As tiers get fitted,
variables graduate from RECORDED to LIVE and nothing else has to change.

Ratings are opponent-adjusted (ratings.fit_iterative) and computed strictly
from matches BEFORE --date, so a historical date gives the price you would
have had on the day, not one informed by the result.  At an event (--at)
they stop before it began, and --round says which of its matches came
before the one priced: the archive dates every round of an event alike.
"""

import argparse
import datetime as dt
import hashlib
import math
import json
import os
import re
import sys
import threading
from collections import defaultdict

import players
from fastmatch import win_prob
from load import (load, tour_avg, data_asof, supplement_lag,
                  SUPPLEMENT_LAG_DAYS)
from ratings import fit_iterative, TOUR_AVG
from fit import to_day, name_map

CACHE_DIR = os.path.join(os.path.dirname(__file__) or ".", "cache")
SURFACE_SHRINK = 4000.0     # service points before a surface rating stands alone
# Fitted by backtest.py on the training half; see fitted_params.json.
try:
    with open(os.path.join(os.path.dirname(__file__) or ".",
                           "fitted_params.json")) as _fh:
        _FP = json.load(_fh)
except OSError:
    _FP = {}
# (fitted_params "form_sd" is the TOUR-WIDE ladder rung's sd, which nothing
# prices with; the volatility a player without his own estimate is priced
# at is weights.json's tour_form_sd -- Book.tour_form_sd.  review #78)

# Nonlinear residual curves (tools/curves.py).  Separate from
# fitted_params.json because these are shapes, not scalars: a single weight
# fitted to "wins banked at this event" returns ~zero because the effect is
# a hump, and declaring it absent was the wrong answer.
try:
    with open(os.path.join(os.path.dirname(__file__) or ".",
                           "fitted_curves.json")) as _fh:
        _FC = json.load(_fh)
except OSError:
    _FC = {"curves": {}, "buckets": {}}
# The magnitude the curves are applied at: a log-odds shift of 4*k*adj.
# k=1 is the natural value (A moves by what its curve says, B by the
# negative); tools/curves.py measures k on rolling folds and writes the
# adopted value into fitted_curves.json, so this file and the harness read
# one number.
CURVE_K = float(_FC.get("k", 1.0))
# entry codes, for --entry and the report line
F_ENTRY = {"": 0, "Q": 1, "WC": 2, "LL": 3, "PR": 4, "SE": 5}
ENTRY_CHOICES = ("main", "Q", "WC", "LL", "PR", "SE")

# A player with no rating at all -- nothing in the five-year main fit or the
# qualifying/Challenger supplement -- is priced at the centre of the rated
# pool, (TOUR_AVG, 1 - TOUR_AVG), some 0.04 below an average 1,500-point
# regular on each side.  At a Davis Cup tie that is far too high: the small
# nations' players the fit has never seen were priced at 43% on average and
# won 17% of 157 rubbers, 2016-24 (review #50).  So at a Davis Cup tie an
# unrated player sits UNRATED_DC below the centre on serve AND on return
# (fitted_params unrated_dc, fitted on the train half; 0 = off).  Keyed on
# the event: elsewhere unrated players have become rare (160 in the 2008-17
# train half, 18 in the 2017-26 test half -- too few to confirm a level
# on).  Only Book.rating moves; event_bank measures the in-event evidence
# against serve_probs with the same level, so the step corrects toward the
# price it is added to (since the in-event fix of 2026-12-12 the bank is
# that price; the walk never banks a Davis Cup rubber, all coded RR).
UNRATED_DC = float(os.environ.get("TENNIS_UNRATED_DC")
                   or _FP.get("unrated_dc", 0.0))


def davis_cup(tournament):
    """Is this event a Davis Cup tie?  The one test both the live price (the
    typed event) and the walk-forward (the archive's tourney_name) make, so
    the two cannot key the unrated level differently (rule 19).

    Read off the name as the event matcher reads it (features.norm_event:
    letters and digits only), so every spelling that resolves to a Davis
    Cup event is one.  Until 2026-12-12 it was the raw text's prefix, and
    "Davis-Cup Finals", "DavisCup WG2 ..." or a doubled space found the
    event, its venue and its in-event update but priced an unrated player
    at the pool centre (0.72 where the archive's spelling gave 0.90).
    Every archive name keeps its flag."""
    import features as F
    return F.norm_event(str(tournament or "")).startswith("daviscup")


def unrated_level(tournament, d=None):
    """(serve, ret) for a player with no rating at this event, or None for
    the pool centre.  `d` overrides UNRATED_DC (the harness sweeps it)."""
    d = UNRATED_DC if d is None else d
    if d and davis_cup(tournament):
        return (TOUR_AVG - d, 1.0 - TOUR_AVG - d)
    return None


def _bucket(name, v):
    edges = _FC.get("buckets", {}).get(name)
    if not edges or v is None:
        return None
    for i in range(len(edges) - 1):
        if edges[i] <= v < edges[i + 1]:
            return i
    return None


def player_curve_adj(work):
    """Sum of the fitted residual curves for one player's workload.

    A curve of a MATCH-level covariate -- one number per match that each
    side sees with its own sign, as rank_gap is -- is odd, so adj_a - adj_b
    would apply it twice.  tools/curves.py lists such curves under
    "match_level" when it writes one, and applies them at half weight, once
    per match (curves.pair_adj); so does this.  None ships today, and
    `curves.py selftest` (a gate) checks the two agree.
    """
    half = _FC.get("match_level", ())
    tot = 0.0
    for name, curve in _FC.get("curves", {}).items():
        b = _bucket(name, work.get(name))
        if b is not None and str(b) in curve:
            v = curve[str(b)]
            tot += 0.5 * v if name in half else v
    return tot


class Unavailable(LookupError):
    """A player the news says is not playing.  Refuse rather than price."""


def news_day(book, asof_day=None):
    """The day a news report is judged against: today for a live price (the
    match is now, and a report filed since the last refit is news for it),
    else the dated price's own day.

    Until 2026-12-12 a live price measured a report's age from the refit
    day, so its decay was understated by however long ago that was.
    """
    if getattr(book, "live", False):
        return (dt.date.today() - dt.date(2000, 1, 1)).days
    return book.asof if asof_day is None else asof_day


def news_effect(book, pid, asof_day=None):
    """(report, d_serve, d_ret, detail) for one player's report on file, as
    a price on this Book weighs it -- or None when there is none, or it was
    filed after the day being priced (it did not exist yet).

    THE one place a report is weighed: news_adjust (the price) and the
    app's Player tab both call it, so the tab shows what a price applies.
    Until 2026-12-12 the tab weighed it apart, its age to the refit day and
    with no matches since, and drifted from the price a day at a time.

    news.weight at news_w, with the age measured to news_day and the
    matches played since filing: live, the log's growth since then
    (news.completed against the count stored with the report); dated, or
    with no stored count, the completed matches dated from filing to the
    day.  An "available: false" report is weighed like any other; refusing
    the price is news_adjust's.
    """
    import news as N
    import features as F
    rec = N.get(pid)
    if not rec:
        return None
    day = news_day(book, asof_day)
    try:
        since = N._day(rec["as_of"])
    except Exception:                                          # noqa: BLE001
        since = day
    if since > day:
        return None                     # filed after the day being priced
    now = N.completed(pid) if book.live else None
    if now is not None and rec.get("_matches") is not None:
        # live: the matches logged since the report was filed
        played = max(0, now - rec["_matches"])
    else:
        played = sum(1 for m in F.match_log()
                     if pid in (m.w_id, m.l_id) and m.completed
                     and since <= F._day(m.tourney_date) <= day)
    ds, dr, det = N.weight(rec, book.form_sd(pid), day, played_since=played,
                           scale=_FP.get("news_w", 1.0))
    return rec, ds, dr, det


def news_adjust(book, a_id, b_id, asof_day):
    """(per-player rating deltas, detail) from data/news.json, or (None, None).

    The one input here that is not derived from the archive, so it is the one
    that gets validated on the way in (news.validate) and logged on the way
    out (news.log_applied). Everything else in this model can be re-derived
    from the CSVs; this cannot, which is exactly why it is the channel worth
    having -- and exactly why it is held to a stricter standard.

    A report exists from the day it was filed.  A dated price skips any
    report filed after its day -- an "available: false" one included, so it
    cannot refuse the price either -- and counts the player's matches only
    up to that day; age is measured to news_day.  Until 2026-12-12 a report
    filed today moved, or refused, a price for any earlier date at full
    weight.  A live price counts the matches completed since filing as the
    log's growth since (news.completed), when the report stored its count.
    Each player's report is weighed by news_effect, which the app's Player
    tab calls too.
    """
    if not _FP.get("news_w", 0.0):
        return None, None
    try:
        import news as N                                       # noqa: F401
    except Exception:                                          # noqa: BLE001
        return None, None
    out, detail = {}, {}
    for pid in (a_id, b_id):
        got = news_effect(book, pid, asof_day)
        if got is None:
            continue
        rec, ds, dr, det = got
        if not rec.get("available", True):
            raise Unavailable(book.names.get(pid, pid))
        if det and (ds or dr or det["retire"] or det["var_x"] > 1.0):
            # three levers: the rating shift (serve_probs), the volatility
            # multiplier and the retirement risk (both applied in price)
            out[pid] = {"d_serve": ds, "d_ret": dr,
                        "var_x": det["var_x"], "retire": det["retire"]}
            detail[pid] = dict(det, name=book.names.get(pid, pid))
    return (out or None), (detail or None)


# The rounds a price accepts: the archive's own codes (features.SEQ_ORDER),
# Q1-Q4 for qualifying, and KO -- "a knockout match, exact round unknown",
# which is what the app's round control sends.
ROUND_CODES = ("RR", "R128", "R64", "R32", "R16", "QF", "SF", "F", "BR",
               "Q1", "Q2", "Q3", "Q4", "KO")
# what people type for them, compared with spaces, hyphens and case removed
_ROUND_ALIASES = {"FINAL": "F", "SEMI": "SF", "SEMIFINAL": "SF",
                  "QUARTER": "QF", "QUARTERFINAL": "QF",
                  "GROUP": "RR", "ROUNDROBIN": "RR"}
# qualifying is played before the draw, in this order (load.qc_records)
_QUAL_ORDER = {"Q1": -4, "Q2": -3, "Q3": -2, "Q4": -1}
ROUND_HELP = ("RR (group), R128, R64, R32, R16, QF, SF, F, BR (bronze), "
              "Q1-Q4 (qualifying), or KO (a knockout match, exact round "
              "unknown); final, semi, quarter and group work too; blank "
              "works it out from the matches already played there")


def normalise_round(text):
    """A typed round -> its code (one of ROUND_CODES), or None if none given.

    THE one place a round enters: the --round flag, the prompt's `round`
    command and the app's round argument all come through here, and so does
    every function below that takes `rnd`.  Raises ValueError naming the
    accepted spellings for anything else.  Slam-style R1-R4 are refused, not
    guessed: a first round is R128 at a Slam and R32 or R64 elsewhere.

    Until 2026-12-12 an unknown spelling -- "final", " SF", R1, or the app's
    own KO on a dated price -- became cap 9 and banked every round at the
    event, the priced match included, with no word of it; and the CLIs and
    the app read the round apart: "group" was silently a knockout match at
    the CLI, 3 points from the group price at the Davis Cup Finals, while
    the app refused it (#43).  price --round, sim --round (round_arg) and
    the app's round= (app._round) now all come through here, so the three
    accept the same words.
    """
    if text is None:
        return None
    s = str(text).strip().upper()
    if not s:
        return None
    if s in ROUND_CODES:
        return s
    k = re.sub(r"[\s_-]+", "", s)
    if k in ROUND_CODES:
        return k
    if k in _ROUND_ALIASES:
        return _ROUND_ALIASES[k]
    raise ValueError(f"unknown round {str(text)!r}; use {ROUND_HELP}")


def round_cap(rnd):
    """Where a round sits in the order an event is played (features.
    SEQ_ORDER; qualifying before the draw), or None for KO and no round --
    which say nothing about which of the event's matches came first."""
    import features as F
    rnd = normalise_round(rnd)
    if rnd is None or rnd == "KO":
        return None
    return F.SEQ_ORDER.get(rnd, _QUAL_ORDER.get(rnd))


def round_robin_only(rows, live):
    """Does a DATED price's event code every match it logged RR?

    Every Davis Cup tie does (2,641 rubbers of 2,641), the 2026 Davis Cup
    Finals included, knockout ties and all, and so does the Laver Cup.  RR
    sorts before every knockout round, so a knockout round's cap kept all of
    them -- the rubber being priced and every later one -- where the walk
    banks none: it banks a group only at the event's first knockout-coded
    row, which never comes (backtest.walk_forward), and build() reads each
    of them as a group match.  Until 2026-12-12 a dated `--round F` at the
    2026 Davis Cup Finals banked the final itself, Musetti v Jodar 0.5653
    where the walk prices 0.5017.  Such a price now gets the walk's
    treatment: nothing banked (event_context), none of the event's rows in
    the curve inputs (workload_inputs).

    Dated only: a dated log holds the whole event, so "every row RR" says
    the event has no knockout-coded row at all.  Live it says only that the
    groups are all that has been played -- a Tour Finals before its
    semi-finals, whose group the walk banks at the first SF -- so a live
    price keeps the round's cap (a knockout price there banks the group, and
    one at a running Davis Cup Finals the earlier ties)."""
    return (not live) and bool(rows) and all(m.rnd == "RR" for m in rows)


def event_context(book, a_id, b_id, asof_day, tournament, weight=None,
                  rnd=None, surface=True):
    """How this event so far should move both players' ratings, before pricing.

    Returns (shift, base, why).  `shift` is event_shift's dict or None;
    `base` is the Book to PRICE FROM -- ratings that stop before the event
    started, whenever the event has logged anything; `why` says why nothing
    was banked when a run exists ("no serve stats", "historical", "group
    stage", "round robin only"), else None.  `rnd` is the round being
    priced (normalise_round): it decides whether this is a group match
    (features.group_match), and a round with a place in the order caps what
    is banked at the rounds before it, live or dated.  A dated price needs
    one to bank anything; KO, or no round, is enough only live.  A dated
    price at an event that codes every match RR banks nothing whatever the
    round (round_robin_only), and a qualifying round (Q1-Q4) never banks:
    it prices from ratings that stop before the event's qualifying, which
    load.qual_day fits at its start - 1.

    `surface` is the surface the price the shift lands on is computed on.
    A surface name, or True (the default), banks each match against its own
    surface's pre-event price, as the walk-forward's shipped path does;
    None -- an all-surfaces price, a --at with no --surface -- banks
    against the overall ratings, as the walk's no-surface-split path does.
    Either way the step corrects toward the price it is added to
    (event_bank).

    Ratings are refit weekly, so inside a tournament nobody's rating
    moves.  A player who has already won three matches here has shown
    something the price does not know -- measured at +0.0195, 3.7 SE, for
    underdogs with wins banked (tools/round_effect.py).

    The update is a posterior step on the OPPONENT-ADJUSTED residual: a
    player who won 65% of serve points against a weak returner has not shown
    what a player who did it against a good one has, and comparing raw rates
    to a tour average would mostly measure the draw.  The residual is taken
    against the pre-event price of each banked match itself, surface and
    all (event_bank), and the step is weighed against the rating's whole
    effective sample, its service points plus the prior's pseudo-points
    (event_shift): a long record barely moves, and a thin one moves toward
    what it showed here but never past it.

    The weight is swept by `python3 tools/pathsweep.py event_w`.  As of
    2026-12-12 w = 2 is worth -0.00130 against no update at a paired t of
    +5.04 on the 22,390 test matches, and -0.00124 at t +4.83 with every
    player scored (TENNIS_MIN_PTS=0), where the step this replaced was no
    better than no update at all (+0.00042, t -0.68).  The train half peaks
    between w = 1.5 and 2.5; the test half keeps gaining to w = 3 and 4
    (-0.00161, -0.00165) at the default MIN_PTS but not with every player
    scored.  w = 2.5 and 3 win the test half (t 3.2 and 2.7 against w = 2)
    but only tie the train half (t 0.7, 0.1) and lose it with every player
    scored, so 2 stays (rule 32).  (tools/inevent.py's -0.00267 at t +6.82
    was the single-number model with the event banked in file order --
    superseded.)

    What the harness prices, and so what this must reproduce: ratings from a
    block that ends before the event started, plus every earlier match here
    banked -- except that a round-robin (group) match is priced without its
    group's other matches, because a group has no usable order, and the
    whole group is banked from the first knockout match on
    (features.group_match).  Until 2026-12-10 the live path differed three
    ways.  It decided "historical" by comparing the as-of day with the WALL
    CLOCK, so from the second day after a weekly refit (and on the public
    site always) it returned nothing.  When it did run it banked the event's
    matches on top of weights.json, which -- built as of the refresh --
    already holds them, so they counted twice.  And it priced a group match
    with the group banked.  Now a Book knows whether it is live from how it
    was built (Book.live), and a live price at a running event is priced
    from Book.before(event start) -- for every pair, whether or not either
    has played here yet -- which is the block the harness uses, one week
    fresher at most.  `why` is "group stage" when the group rule held the
    update back.

    Until 2026-12-12 a dated price differed two more ways.  A date on or
    after the newest event's start counted as live, so it banked the priced
    match and every later round; and a dated price that banked nothing (an
    opening round, a group match, an event without serve stats) priced from
    the dated Book, whose ratings hold the whole event.  Now only an undated
    Book is live, every Book picks its base by event, and the round cap
    applies whenever the round has a place in the order.

    A live Book also sees an edition that started after its own day: the
    log can be newer than weights.json (update.py run, the refit not yet),
    and until 2026-12-12 such an event banked nothing, its matches logged
    or not, and said nothing.  Book.before(start) is then the Book itself,
    whose ratings stop before the event, so nothing counts twice.
    """
    rnd = normalise_round(rnd)
    if not tournament:
        return None, book, None
    import features as F
    # live: the log holds only what has been played (features.event_rows)
    rows = F.event_rows(tournament, asof_day, live=book.live)
    if rnd in _QUAL_ORDER:
        # A QUALIFYING match.  load.qual_day fits an event's whole
        # qualifying, every round alike, at its start - 1, the last day of
        # Book.before(start) -- so a qualifying price prices from ratings
        # that stop the day before that, or a dated one holds the match
        # being priced and the winner's later rounds (until 2026-12-12:
        # Gaubas v Sakamoto, Madrid 2026 Q2, 0.4020 with the match in the
        # fit, 0.3823 without; the base held the match for all 790 tour
        # qualifying matches of 2026 with stats, priced on any day from
        # start - 1 to start + 10).  The start is the draw's, or,
        # before the draw has logged anything, the players' own qualifying
        # there (features.qc_event_start; a Book that stops before start - 1
        # holds none of it).  The log holds no qualifying, so nothing is
        # banked.
        start = (min(F._day(m.tourney_date) for m in rows) if rows else
                 F.qc_event_start(a_id, tournament, asof_day + 1)
                 or F.qc_event_start(b_id, tournament, asof_day + 1))
        return None, (book.before(start - 1) if start else book), None
    if not rows:
        return None, book, None
    # every pair at an event that has logged anything prices from the
    # ratings before it began, as the harness prices from a block that ends
    # before it -- whether or not anything is banked, and live or dated: a
    # dated Book holds the whole event, the match being priced included
    base = book.before(min(F._day(m.tourney_date) for m in rows))
    w = _FP.get("event_update_w", 0.0) if weight is None else weight
    if not w:
        return None, base, None
    run = [m for m in rows if m.w_id in (a_id, b_id) or m.l_id in (a_id, b_id)]
    if F.group_match(rnd, rows):
        return None, base, ("group stage" if run else None)
    if round_cap(rnd) is not None and round_robin_only(rows, book.live):
        # dated, at an event that codes every match RR (a Davis Cup tie):
        # no round orders them, and the walk banks none (round_robin_only)
        return None, base, ("round robin only" if run else None)
    # LEAKAGE GUARD.  The archive dates a match by when its TOURNAMENT
    # started, not when the match was played, so "matches at this event
    # before today" cannot be expressed as a date filter -- every round of
    # Wimbledon carries the same date.  So the round decides: matches played
    # at or after it are dropped.  Live this changes nothing while the match
    # being priced is not logged yet, and keeps it out once it is.
    cap = round_cap(rnd)
    if cap is not None:
        run = [m for m in run if F.SEQ_ORDER.get(m.rnd, 9) < cap]
    elif not book.live and run:
        # dated, with no round or KO: nothing says which of the logged
        # matches came before this one, so none is banked
        return None, base, "historical"
    if not run:
        return None, base, None
    here = [m for m in run if m.has_stats]
    if not here:
        return None, base, "no serve stats"
    acc = {}
    # the level a player with no rating is priced at here (a Davis Cup tie):
    # his evidence is measured against the price it will be added to
    un = unrated_level(tournament)
    for m in here:
        for pid, opp, svpt, won, osv, own in (
                (m.w_id, m.l_id, m.w_svpt, m.w_won, m.l_svpt, m.l_won),
                (m.l_id, m.w_id, m.l_svpt, m.l_won, m.w_svpt, m.w_won)):
            if pid in (a_id, b_id):
                event_bank(base, acc, pid, opp, svpt, won, osv, own,
                           m.surface if surface else None, unrated=un)
    return event_shift(base, acc, w), base, None


def event_bank(book, acc, pid, opp, svpt, won, osv, own, surface=None,
               stages=None, carry=None, unrated=None):
    """Fold one completed match into `acc`, the running evidence at an event.

    acc[pid] = [serve pts, serve residual, return pts, return residual,
    matches], residuals against what the pre-event price of THIS match
    expected on the pricing path the shift will be added to:
    serve_probs(book, pid, opp, surface, stages=stages, carry=carry,
    unrated=unrated).
    `surface` is the banked match's own -- the surface ratings and
    tour_avg(surface) when both players have a surface split, the overall
    ratings and TOUR_AVG when not -- or None for a path with no surface
    split (an all-surfaces price); `stages` / `carry` are the path's
    switches, serve_probs's defaults (what ships) when None; `unrated` is
    the event's level for a player with no rating (unrated_level: below the
    pool centre at a Davis Cup tie, None elsewhere), as the price uses it.
    That is the expectation the price the shift lands on starts from, so
    the step corrects toward the price it is added to.

    Until 2026-12-12 it was always the overall ratings and TOUR_AVG, on
    every path, so on the shipped one at a clay or grass event the
    surface's base rate, and each player's surface specialty, were in the
    price already and counted again through the residual: the in-event
    prices on clay moved both serve probabilities down by 0.0017 on
    average, on grass up by 0.0027 (now -0.0003 and +0.0001).  Worth
    -0.00010 nats at a paired t of 2.3 on the scored matches, the same on
    both halves, and -0.00016 at t 3.0 with every player scored.  With
    event_shift's fix of the same day, -0.00011 before the curves and
    -0.00006 (t 0.8) once they are refitted on top (rule 33; the residual
    cache, 2015 on).

    It still leaves out the air-density shift, which match_prob applies
    after serve_probs.  Taking that in too moved the scored log loss by
    nothing at five decimals (2026-12-12): it is a symmetric shift, so if it
    matters anywhere it is the totals, which nobody has measured.

    The live path (event_context) banks the event's matches from the log;
    backtest.walk_forward banks each match right after pricing it, into one
    bank per pricing path among its configs.  Same arithmetic, one function
    -- rule 19.  Until 2026-12-12 the walk kept a single bank for every
    config, so all but one were stepped toward an expectation their own
    price does not use (rule 25).  With that bank the shipped path's (as it
    was for part of that day), tools/pathsweep.py all read switching the
    surface split off, the carry-over off and the three-stage serve on as
    0.00043, 0.00107 and 0.00037 nats costlier than they are, paired on
    identical matches at t 7.1, 11.2 and 6.2 on the test half (6.8, 10.7
    and 6.4 on the train half).
    """
    if svpt <= 0 or osv <= 0:
        return
    sp = serve_probs(book, pid, opp, surface, stages=stages, carry=carry,
                     unrated=unrated)
    e = acc.setdefault(pid, [0.0, 0.0, 0.0, 0.0, 0])
    e[0] += svpt
    e[1] += won - sp["pa"] * svpt
    e[2] += osv
    e[3] += (osv - own) - (1 - sp["pb"]) * osv
    e[4] += 1


def event_shift(book, acc, weight):
    """acc (see event_bank) -> {pid: {d_serve, d_ret, pts, matches}}, or None.

    A posterior step.  A rating is a weighted mean of `den` service points
    and `prior_weight` pseudo-points of prior (ratings.fit_iterative), so
    its effective sample is den + prior_weight; the event's points count
    `weight` times each, being the newest.  The serve rating moves by

        weight * residual / (den + prior_weight + weight * points here)

    and the return rating likewise: a long record barely moves, and a thin
    one moves toward its own per-point residual at the event but never past
    it.  `weight` is the one free parameter (event_update_w).

    Until 2026-12-12 the step was weight * residual / (den + points): the
    prior's pseudo-points left out and the weight in the numerator only, so
    whenever den < points it was not shrinkage but amplification, twice the
    observed residual for an unrated player.  Karim Bennani at Marrakech
    2026 had 9 rated points; one 102-point win moved his serve +0.197 and
    priced Hanfmann at 0.064 against him, 0.936 with no update on the same
    pre-event ratings.  Hanfmann won.  Now the step is +0.060 and the price
    0.715.  (The --date Book's 0.799 is no "no update" price: built as of
    the 30th, it already holds the whole event, this match included.)  The
    headline never saw it -- MIN_PTS 1500 excludes every such match, and
    there the change measures -0.00001 -- but over every match with stats
    (TENNIS_MIN_PTS=0) the old step cost 0.0059 nats a match (t 6.2), 168
    prices in 19 years stepping past the player's own residual, one of them
    P(Alcaraz) 1e-5 against Oliver Tarvet at Wimbledon 2025.
    """
    if not weight or not acc:
        return None
    den_all = book.overall["den"]
    import weights as W
    pw = book.w.get("prior_weight", W.PRIOR_WEIGHT)
    out = {}
    for pid, (spts, sres, rpts, rres, n) in acc.items():
        eff = den_all.get(pid, 0.0) + pw          # the rating's own sample
        ds = weight * sres / (eff + weight * spts) if spts else 0.0
        dr = weight * rres / (eff + weight * rpts) if rpts else 0.0
        if spts or rpts:
            out[pid] = {"d_serve": ds, "d_ret": dr, "pts": spts, "matches": n}
    return out or None


def workload_inputs(a_id, b_id, asof_day, tournament, rnd, live, entry):
    """(log, entry, start) for features.live_workload on this price: the
    match log it may read (None: all of it), each player's entry code, and
    the event's start day (None: nothing logged there yet).

    A dated price reads the log as it stood that day: no later event, and
    at the event itself only the rounds before the one priced -- the rows
    event_context banks -- and none of them without a round (or with KO),
    since the archive dates every round of an event alike.  A live price
    reads all of it (the log holds only what has been played), capped at
    the round when one is given, as event_context is.  Until 2026-12-12 a
    dated final counted itself in its run (event matches, games won, sets
    lost) and later events in the rest and layoff, as the in-event update
    banked it.  How a player got into the draw is known before the first
    match and is on every archive row, so a player's code is read off the
    whole event when the caller gives none -- a blank one, on a player
    with rows there, is the main draw, as build() reads it.

    The start is read off the event's rows before the cap drops any: every
    window of the curve inputs is anchored there, as build() anchors them
    (features.live_workload), and an opening-round price keeps none of the
    event's rows.  Live, an edition that started after asof_day counts
    (features.event_rows).

    A dated price at an event that codes every match RR (a Davis Cup tie)
    keeps none of its rows, whatever the round (round_robin_only): build()
    reads each of them as a group match, without the group's others.  Until
    2026-12-12 a knockout round kept them all, the rubber priced included.
    """
    import features as F
    if not tournament and live:
        return None, entry, None
    rows = (F.event_rows(tournament, asof_day, live=live)
            if tournament else [])
    start = min((F._day(m.tourney_date) for m in rows), default=None)
    # the cap event_context applies; none (every row dropped) where it
    # banks none for want of an order
    cap = None if round_robin_only(rows, live) else round_cap(rnd)
    if live and cap is None:
        return None, entry, start
    drop = {id(m) for m in rows
            if cap is None or F.SEQ_ORDER.get(m.rnd, 9) >= cap}
    log = [m for m in F.match_log() if id(m) not in drop
           and (live or F._day(m.tourney_date) <= asof_day)]
    codes = list(entry) if entry else [None, None]
    for i, pid in enumerate((a_id, b_id)):
        if codes[i] is not None:
            continue
        his = [m.w_entry if m.w_id == pid else m.l_entry
               for m in rows if pid in (m.w_id, m.l_id)]
        if his:
            # the code his rows carry; none at all is a direct entrant
            codes[i] = next((c for c in his if c), "")
    return log, tuple(codes), start


def curve_adjustment(a_id, b_id, asof_day, tournament=None, entry=None,
                     surface=None, rnd=None, live=True):
    """(net shift for A, per-player detail).

    ANTISYMMETRIC by construction.  The curves were fitted per player, but a
    match's two probabilities must sum to one, so an adjustment given to A
    has to be taken from B.  Applying each side's raw adjustment
    independently scores better on winner-oriented rows and is nonsense:
    it adds probability mass without removing any.

    The magnitude used to be (adj_a - adj_b)/2.  Any k(adj_a - adj_b) is
    antisymmetric, so the 1/2 was never required -- it was a conservative
    choice that halved every fitted effect on top of the shrinkage
    fit_curve already applies.  Measured out of sample on rolling folds
    (`tools/curves.py antisym --logit`), k=1 beats k=1/2 on 4 folds of 4:
    -0.00335 against -0.00205.  The optimum is flat from k=0.75 to k=1.5,
    so k=1 is both the natural value -- A moves by exactly what the curve
    says, and B by the negative, which is all coherence demands -- and
    inside the measured plateau.  No new tunable.

    `rnd` is the round being priced (normalise_round); live_workload reads
    from it whether this is a group match, and, for a player with no logged
    match at the event, whether he has played one there already
    (features.round_says_played).  `live` is Book.live: a dated price reads
    only the matches before it (workload_inputs).  Either way every date
    window is anchored at the event's start, as build() anchors it, not at
    asof_day -- which for a live price is weights.json's day.
    """
    rnd = normalise_round(rnd)
    if not _FC.get("curves"):
        return 0.0, None
    import features as F
    log, entry, start = workload_inputs(a_id, b_id, asof_day, tournament,
                                        rnd, live, entry)
    ea, eb = entry if entry else (None, None)
    wa = F.live_workload(a_id, asof_day, tournament, matches=log, entry=ea,
                         surface=surface, rnd=rnd, live=live, start=start)
    wb = F.live_workload(b_id, asof_day, tournament, matches=log, entry=eb,
                         surface=surface, rnd=rnd, live=live, start=start)
    # the ranking gap needs both players; derived here exactly as build()
    # derives it (log10 own rank minus log10 opponent rank)
    la, lb = wa.get("log_rank"), wb.get("log_rank")
    wa["rank_gap"] = (la - lb) if (la is not None and lb is not None) else None
    wb["rank_gap"] = (lb - la) if (la is not None and lb is not None) else None
    adj_a, adj_b = player_curve_adj(wa), player_curve_adj(wb)
    return adj_a - adj_b, (wa, wb, adj_a, adj_b)

# name -> (status, what it does / what it is waiting on)
VARIABLES = {
    "player_a":    ("LIVE", "required"),
    "player_b":    ("LIVE", "required"),
    "date":        ("LIVE", "ratings decay to this date; nothing after it is used"),
    "surface":     ("LIVE", "surface-specific ratings, shrunk toward overall"),
    "best_of":     ("LIVE", "3 or 5 -- changes variance, favourite gains in Bo5"),
    "form_sd":     ("LIVE", "match-day ability spread; widens the distribution"),
    # the sizes are filled in from fitted_curves.json below (_entry_note)
    "entry_a/b":   ("LIVE", "how each player got into the draw -- Q, WC, LL, "
                            "PR, SE or main. Known from a player's second "
                            "match at an event; for the first it is asked "
                            "(--entry-a/-b)"),
    "indoor":      ("LIVE", "closed roof zeroes every weather term"),
    "temp_c":      ("LIVE", "folds into air density with elevation + humidity"),
    "elevation_m": ("LIVE", "air density; symmetric, about 0.0001 nats on "
                            "the moneyline"),
    "humidity":    ("LIVE", "air density; sign is empirical, ball beats physics"),
    "wind_kph":    ("RECORDED", "M5 -- raises DFs, lowers 1st-serve %"),
    "roof_closed": ("RECORDED", "M5 -- if closed, weather terms must be zeroed"),
    "level":       ("RECORDED", "M2b -- G/M/A/D/F/C"),
    "round":       ("LIVE",     "the stage at a running event (--round RR, "
                                "KO, R32 ... F; blank works it out): decides "
                                "which of the event's logged matches the "
                                "price sees -- the in-event update and the "
                                "curve and band inputs. A group match (RR) "
                                "sees none of its group (features."
                                "group_match); a knockout round sees the "
                                "rounds before it. KO (exact round unknown) "
                                "sees every logged round live and none on a "
                                "dated price, which needs the exact round to "
                                "bank the event at all. As a covariate it "
                                "cancels to EXACTLY zero -- both players "
                                "share the round"),
    "rest_days_a": ("RECORDED", "M6 -- 0-1 tired, 2-4 optimal, 14+ rusty"),
    "rest_days_b": ("RECORDED", "M6 -- same"),
    "minutes_a":   ("RECORDED", "M6 -- cumulative load this tournament"),
    "minutes_b":   ("RECORDED", "M6 -- same"),
    "h2h":         ("IGNORED",  "near-zero once ability is controlled"),
}


class Unknown(LookupError):
    """No player matched.  Carries the nearest names for the error message."""

    def __init__(self, query, suggestions=()):
        super().__init__(query)
        self.query = query
        self.suggestions = list(suggestions)

    def __str__(self):
        s = players.suggest_line(self.suggestions)
        return (f"no player matching {self.query!r}"
                + (f"  --  did you mean: {s}?" if s else
                   "  --  try a surname, or `tennis.py find <name>`"))


# One lock around every load-or-derive below.  The app answers on several
# threads (ThreadingHTTPServer), and two first prices at a running event
# each derived the same pre-event Book and wrote the same file.  Re-entrant,
# because Book.before holds it while it builds the Book it keeps; module
# state rather than an attribute, so a pickled Book (the site) holds no lock.
_DERIVE_LOCK = threading.RLock()

# The TENNIS_* overrides a derivation reads: weights.py's constants,
# ratings.AGE_KNOTS and load.DATA_DIR.  The others (TENNIS_REFIT_DAYS,
# TENNIS_MIN_PTS, TENNIS_POOL, TENNIS_TRAIT_K, TENNIS_TRAIT_MIN,
# TENNIS_EXTRA) belong to the harness and the sweeps; W.build never sees
# them.  A new override read by these modules belongs here too.
DERIVATION_ENV = ("TENNIS_SURFACE_HL", "TENNIS_PRIOR_WEIGHT",
                  "TENNIS_PRIOR_MODE", "TENNIS_PRIOR_AGE",
                  "TENNIS_PRIOR_EVIDENCE", "TENNIS_LONG_YEARS",
                  "TENNIS_CARRY_CAP", "TENNIS_SURFACE_POOL",
                  "TENNIS_AGE_KNOTS", "TENNIS_DATA")
# ... and the code it runs (W.build and what it imports)
DERIVATION_CODE = ("weights.py", "ratings.py", "load.py", "fit.py")
_CODE_HASH = []         # of DERIVATION_CODE, read once: the code running


def cache_signature():
    """What a dated derivation (cache/weights_<day>.json) is made from,
    besides its day: the shipped weights.json (a refit -- new data or new
    constants -- retires every derivation made before it), fitted_params.
    json, the data files (sizes and mtimes, as load keys the birthday cache),
    the TENNIS_* overrides the derivation reads (DERIVATION_ENV) and a hash
    of its code (DERIVATION_CODE).  W.build stores it in the file and
    _load_weights re-derives on a mismatch.

    Until 2026-12-12 a dated file was trusted whatever made it, and only
    Book.before compared anything (the file's mtime with weights.json's): a
    run under TENNIS_PRIOR_WEIGHT=600 left a derivation that every later
    default price reused -- P(Sinner) 0.6354 against 0.6717 on 2026-06-01.
    Only the overrides W.build reads are signed: a shell carrying a sweep's
    or the harness's setting (TENNIS_MIN_PTS, TENNIS_POOL) must not
    re-derive, and overwrite, a file that setting cannot change.

    The data are the archive's CSVs and manual_matches.csv (load.
    _archive_stamp, the birthday table's key) and, on their own entry, the
    qualifying/Challenger reconstruction W.build also reads (load.MANUAL_QC,
    through qc_records and fit.name_map).  Until 2026-12-12 that file was
    not signed, so a change to it alone, with no refit, left every dated
    derivation in force on the old supplement.  It is not added to
    _archive_stamp: the birthday table does not read it.
    """
    import weights as W
    from load import _archive_stamp, MANUAL_QC

    def stamp(p):
        try:
            st = os.stat(p)
        except OSError:
            return None
        return [st.st_size, st.st_mtime_ns]

    if not _DATA_END:
        _DATA_END.append(data_asof())
    here = os.path.dirname(__file__) or "."
    if not _CODE_HASH:
        h = hashlib.sha256()
        for f in DERIVATION_CODE:
            with open(os.path.join(here, f), "rb") as fh:
                h.update(fh.read())
        _CODE_HASH.append(h.hexdigest()[:16])
    return {"weights": stamp(W.CACHE),
            "params": stamp(os.path.join(here, "fitted_params.json")),
            "data_asof": _DATA_END[0],
            "data": _archive_stamp(),
            "supplement": stamp(MANUAL_QC),
            "env": sorted([k, os.environ[k]] for k in DERIVATION_ENV
                          if k in os.environ),
            "code": _CODE_HASH[0]}


def _load_weights(day, path, dated, rebuild=False, verbose=False, note=None):
    """The weights for one day: the file at `path` when it is sound -- and,
    for an explicit day, made from what is in force now (cache_signature) --
    else a fresh derivation, which W.build writes atomically.  `note` is a
    one-line message for when it has to derive and `verbose` is off."""
    import weights as W
    with _DERIVE_LOCK:
        sig = cache_signature() if dated else None
        w = None
        if not rebuild:
            try:
                w = W.load_weights(path)
            except ValueError:
                # truncated or corrupt: a write killed half-way, from before
                # writes were atomic.  weights.json itself is not re-derived
                # behind your back; a dated file is only a cache.
                if not dated:
                    raise
                print(f"  {path} is unreadable -- deriving it again",
                      file=sys.stderr)
        # a weights file from before the shared derivation (2026-09-11) has
        # no long-window block; pricing from it would silently drop the
        # surface carry-over, so treat it as stale and re-derive
        if w is not None and "long" not in w:
            w = None
        if w is not None and dated and w.get("sig") != sig:
            w = None
        if w is None:
            if verbose:
                print(f"deriving weights as of day {day} (one-off) ...",
                      file=sys.stderr)
            elif note:
                print(note, file=sys.stderr, flush=True)
            w = W.build(day, verbose=verbose, path=path, sig=sig)
        return w


ACTIVE_PTS = 500.0      # recency-weighted service points that make a player active


def name_prominence(form, den, pid):
    """How likely this is the player someone meant by a shared name: the
    tie-break players.search applies inside a match tier.

    Active players first, then the matches behind their form estimate (the
    rating window, not a career), then recency-weighted service points
    (`den`).  "Active" is ACTIVE_PTS of
    those points: they decay with the 270-day half-life, so a player who has
    stopped falls below it within a year or two, and a historical --date
    Book judges activity as of its own day.  Points ALONE would hand
    "Murray" to whichever Murray played last, and between two active
    namesakes to the less established one ("Wu", "Harris").  Until
    2026-12-12 there was no activity flag, so a bare "Bellucci" gave Thomaz
    (retired 2023, 11 points) instead of Mattia (3,009), and Ymer, Gomez,
    Smith and Arnaboldi went the same way (finding #32).  "Murray" is still
    Andy: no other Murray is active.  One function, because the name gate
    in players.py ranks with it too.
    """
    d = den.get(pid, 0.0)
    return ((1e9 if d >= ACTIVE_PTS else 0.0)
            + form.get(pid, {}).get("matches", 0) * 1000.0 + d)


class Book:
    """Everything needed to price, loaded from weights.json.

    weights.py is the single fitting entry point -- overall ratings,
    per-player surface abilities and per-player form volatility all come
    from one derivation, so pricing never refits and never disagrees with
    the weights you can inspect.
    """

    @staticmethod
    def cache_path(asof_day=None):
        """Where the weights for this day live.  A historical date needs its
        own derivation, or the ratings would contain matches played after the
        date being priced."""
        import weights as W
        today = (dt.date.today() - dt.date(2000, 1, 1)).days
        if asof_day is None:
            return today, W.CACHE
        # An explicit day gets its own derivation, ALWAYS.  Until 2026-12-10
        # any day within a week of today took weights.json, whatever ITS
        # as-of day was -- so a Book meant to stop before an event could
        # silently hold the event.  It is re-derived whenever what it was
        # made from changes (cache_signature).
        return asof_day, os.path.join(CACHE_DIR, f"weights_{asof_day}.json")

    def __init__(self, asof_day=None, rebuild=False, verbose=False,
                 weights=None, note=None):
        # Fail here rather than deep inside a fit. Without this the price path
        # printed a full, confident matchup built from the prior alone -- a
        # fabricated number, which is far worse than an error.
        if weights is None:
            from load import require_data
            require_data("pricing")
        if weights is not None:
            # a derivation handed over directly -- this is how the
            # walk-forward harness prices every historical block through
            # exactly this class, so it cannot drift from the CLI
            w = weights
        else:
            day, path = self.cache_path(asof_day)
            os.makedirs(CACHE_DIR, exist_ok=True)
            w = _load_weights(day, path, asof_day is not None, rebuild,
                              verbose, note)
        self.w = w
        self.asof = w["asof"]
        # A price for NOW, from the shipped weights.json -- decided by how
        # this Book was built, never by the clock: the public site runs
        # days after its build, in the visitor's time zone.  Pickled with
        # the app's State, so the site inherits it.  event_context and
        # ratings_age read it.  Only a Book built with no date is live:
        # until 2026-12-12 an explicit date on or after the newest event's
        # START counted as well, so a dated price at that event banked the
        # match being priced and every later round, and was told the weekly
        # refresh was overdue.
        self.live = weights is None and asof_day is None
        self.verbose = bool(verbose)  # before() notes a derivation if set
        self._before = {}            # event start day -> Book, see before()
        self.overall = w["overall"]
        # long-window overall rating, for carrying recent form onto the
        # surface rating; absent from a weights.json older than 2026-09-11
        self.long = w.get("long")
        self.names = w.get("names", {})
        self.form = w["form"]
        self.surface = w["surface"]
        import weights as W
        self.tour_form_sd = w.get("tour_form_sd", W.TOUR_FORM_SD)
        # carry the recent form shift onto the surface rating (Book.rating).
        # An attribute rather than a constant so the harness can switch it
        # off and measure what it is worth.
        self.carry = _FP.get("surface_carry", True)

    def before(self, day, verbose=None):
        """A Book whose ratings stop before `day` -- self when they already
        do, else one derived as of day - 1 (once: kept here, and on disk
        under cache/, re-derived when what it was made from changes --
        cache_signature).  Every price at an event that has logged anything
        prices from this, as the harness prices from a block that ends
        before the event.

        Under _DERIVE_LOCK, so concurrent first prices at an event derive it
        once and share the Book.  `verbose` (default: as this Book was
        built) prints a one-line note when it has to derive.
        """
        if self.asof < day:
            return self
        b = self._before.get(day)
        if b is None:
            with _DERIVE_LOCK:
                b = self._before.get(day)
                if b is None:
                    if verbose is None:
                        verbose = getattr(self, "verbose", False)
                    when = dt.date(2000, 1, 1) + dt.timedelta(days=day - 1)
                    note = (f"deriving ratings as of {when}, before the "
                            f"event (one-off, a few seconds) ..."
                            if verbose else None)
                    b = self._before[day] = Book(asof_day=day - 1, note=note)
        return b

    def prominence(self, pid):
        """How likely this is the player someone meant, for tie-breaking.
        See name_prominence."""
        return name_prominence(self.form, self.overall["den"], pid)

    def candidates(self, query, limit=8):
        """Ranked matches for a typed name.  See players.search."""
        out = players.search(self.names, query, self.prominence, limit=limit)
        for c in out:
            c["pts"] = self.overall["den"].get(c["id"], 0.0)
            c["matches"] = self.form.get(c["id"], {}).get("matches", 0)
        return out

    def resolve(self, query):
        """(id, name, [runners-up]) from anything a person would type.

        Surname, full name, initials, reversed order and typos all resolve;
        ties break on activity, so "Zverev" is Alexander.  Raises Unknown
        (with suggestions attached) rather than exiting, so the prompt can
        offer a retry instead of dying.
        """
        c = self.candidates(query)
        if not c:
            raise Unknown(query, players.nearest(
                self.names, query, self.prominence))
        return c[0]["id"], c[0]["name"], [x["name"] for x in c[1:4]]

    def rating(self, pid, surface=None, carry=None, unrated=None):
        """(serve, ret, n, surface_weight, on_surface_n).

        `unrated` is the (serve, ret) a player absent from the fit is priced
        at -- unrated_level(), the Davis Cup default -- or None for the
        centre of the rated pool, (TOUR_AVG, 1 - TOUR_AVG).

        Surface ability is the empirical-Bayes combination derived in
        weights.py -- on-surface record combined with off-surface record,
        weighted by how precisely each is measured.  No hand-picked constant.

        It is measured on a LONG window (1,095-day half-life, thin data), so
        it is not substituted for the current rating -- that discards the
        whole point of the fitted 270-day half-life and measured WORSE than
        tour-wide (t = -3.14).  Each player's recent form shift, the current
        overall rating minus the long-window one, is carried onto their
        surface ability instead (t = +4.54).  The backtest always priced this
        way; the CLI did not until 2026-09-11, which is the drift rule 19
        warns about.
        """
        o = self.overall
        s0, r0 = unrated or (TOUR_AVG, 1 - TOUR_AVG)
        s = o["serve"].get(pid, s0)
        r = o["ret"].get(pid, r0)
        n = o["den"].get(pid, 0.0)
        e = self.surface.get(pid, {}).get(surface) if surface else None
        if not e:
            return s, r, n, 0.0, 0.0
        carry = self.carry if carry is None else carry
        ds = dr = 0.0
        if carry and self.long:
            import weights as W
            cap = W.CARRY_CAP
            ds = max(-cap, min(cap, s - self.long["serve"].get(pid, s)))
            dr = max(-cap, min(cap, r - self.long["ret"].get(pid, r)))
        return e["serve"] + ds, e["ret"] + dr, n, e["w_serve"], e["n"]

    def stage_serve(self, a, b):
        """Serve rate for A against B from the THREE-STAGE decomposition.

        A serve is two decisions, not one: does the first land, and is the
        point won -- and the second-serve point is a different game again.
        Each stage carries its own opponent adjustment, so a returner who is
        differentially good against second serves can be expressed, which a
        single additive number cannot do at any weight.

        Returns None when the stages are absent (an older weights.json) OR
        when either player has no stage rating, so the caller falls back to
        the single-number path rather than guessing.  Substituting the tour
        average for a missing stage rating -- which this did until
        2026-09-11 -- wipes out the player's level exactly when the single
        number knows it, and cost +0.0068 nats in the shipped path.
        """
        st = self.w.get("stages")
        if not st or len(st) < 3:
            return None
        out = {}
        for name in ("land", "first", "second"):
            m = st.get(name)
            if not m or a not in m["serve"] or b not in m["ret"]:
                return None
            avg = m["avg"]
            sa = m["serve"][a]
            rb = m["ret"][b]
            out[name] = min(max(avg + (sa - avg) - (rb - (1 - avg)),
                                0.02), 0.99)
        f = out["land"]
        return f * out["first"] + (1 - f) * out["second"]

    def measured(self, pid):
        """Does this player have his own derived form_sd?  Without one he
        is priced at the fit's tour-wide value, and format_scale keeps the
        default form_scale for his match."""
        return bool(self.form.get(pid, {}).get("form_sd"))

    def unscaled_form_sd(self, pid):
        """The player's own derived form_sd, or this fit's tour-wide value
        when he has none -- before form_scale.  The walk-forward yields the
        two parts (own estimate or None, and the block's tour value), so
        the harness falls back to the same per-refit number the live price
        does."""
        return self.form.get(pid, {}).get("form_sd") or self.tour_form_sd

    def form_sd(self, pid, scale=1.0, floor=0.015):
        return scaled_form_sd(self.unscaled_form_sd(pid), scale,
                              self.tour_form_sd, floor)


def scaled_form_sd(f, scale, tour_sd, floor=0.015):
    """A player's match-day volatility as the recursion consumes it: their
    own derived form_sd (or the tour's, when they have none) times the
    fitted form_scale, floored.  Both are in the same pre-scale units."""
    return max((f if f else tour_sd) * scale, floor)


def format_scale(best_of, measured=True):
    """form_scale for a best-of-`best_of` match: fitted_params
    form_scale_bo<n> where the format has its own and BOTH players have
    their own derived form_sd (`measured`, Book.measured), else form_scale.

    Best of five has its own since 2026-12-12 (review #110): the measured
    volatility the recursion draws over-disperses a five-set match between
    two established players.  A player with no estimate of his own -- a
    qualifier, a wildcard, a small nation's Davis Cup player -- is priced
    at the tour-wide value, which stands in for what the model does not
    know about him, and five sets do not shrink that.  Those matches are
    over-confident already at form_scale (on the walk at MIN_PTS 0 the
    favourite was priced 0.78 / 0.74 on the two halves and won 0.72 /
    0.71), and best of five's scale on them cost +0.017 and +0.012 a match
    (t -3.3 and -2.4).  So such a match keeps form_scale for both
    players.  backtest.price_player reads it here too, with the same test,
    so the two cannot differ (rule 19)."""
    if measured and f"form_scale_bo{best_of}" in _FP:
        return _FP[f"form_scale_bo{best_of}"]
    return _FP.get("form_scale", 1.0)


DENS_CAP = 0.03             # clamp on the symmetric air-density shift


def _clamp(p):
    return min(max(p, .35), .90)


def serve_probs(book, a_id, b_id, surface=None, stages=None, ev=None,
                nws=None, carry=None, unrated=None):
    """The two serve-point probabilities the recursion consumes, and how.

    THE ONE PLACE the rating layer becomes a matchup.  backtest.walk_forward
    prices every historical match through this function too, so the harness
    cannot drift from what ships (rule 19).  Everything that moves a rating
    happens here, in this order:

      1. surface        the empirical-Bayes surface rating with the recent
                        form shift carried onto it (Book.rating); both
                        players on it or neither, never one of each
      2. news           a shift to both ratings (news.py, a prior)
      3. the event      the run so far, as a posterior step on residuals
                        against this function's own pre-event answer
                        (event_bank / event_shift)
      4. three stages   the level comes from the recombined stage fits;
                        everything above is kept as a delta on top of it.
                        OFF since 2026-09-11: worth -0.00195 alone, it
                        costs +0.00552 in company (2026-12-12 path sweep,
                        t -10.26; fitted_params three_stage_serve) -- but
                        the stage fits get no own/age prior, so that cost
                        is confounded (review #67); `stages` defaults to
                        the flag

    `stages` / `carry` default to what fitted_params.json ships, so the
    CLI, the app, the simulator and the harness all read the same switch.
    `unrated` is where a player with no rating at all sits (unrated_level:
    below the pool centre at a Davis Cup tie, else None for the centre);
    the live price and the walk-forward both pass unrated_level(event).
    """
    if stages is None:
        stages = _FP.get("three_stage_serve", False)
    sa, ra, na, wa, nsa = book.rating(a_id, surface, carry, unrated)
    sb, rb, nb, wb, nsb = book.rating(b_id, surface, carry, unrated)
    if surface and not (wa and wb):
        # both on the surface split, or neither.  One player on a
        # long-window surface rating against another on the current overall
        # rating is not a fair matchup, and the harness never priced one;
        # the CLI did, until 2026-09-11.
        sa, ra, na, wa, nsa = book.rating(a_id, None, unrated=unrated)
        sb, rb, nb, wb, nsb = book.rating(b_id, None, unrated=unrated)
    ta = tour_avg(surface) if (surface and wa and wb) else TOUR_AVG
    rbar = 1 - ta
    pa = _clamp(ta + (sa - ta) - (rb - rbar))
    pb = _clamp(ta + (sb - ta) - (ra - rbar))

    # player news, folded in exactly as the in-event update is: a shift to
    # the two ratings, before the stage decomposition
    if nws:
        # NOT na/nb: those are the two players' service-point counts,
        # unpacked from book.rating above and returned at the bottom.
        n_a, n_b = nws.get(a_id, {}), nws.get(b_id, {})
        pa = _clamp(pa + n_a.get("d_serve", 0.0) - n_b.get("d_ret", 0.0))
        pb = _clamp(pb + n_b.get("d_serve", 0.0) - n_a.get("d_ret", 0.0))

    # the event so far, folded into both ratings
    if ev:
        da, db = ev.get(a_id, {}), ev.get(b_id, {})
        pa = _clamp(pa + da.get("d_serve", 0.0) - db.get("d_ret", 0.0))
        pb = _clamp(pb + db.get("d_serve", 0.0) - da.get("d_ret", 0.0))

    # The three-stage serve supplies the LEVEL; surface, news and the event
    # stay a delta on top of it.  Done this way the surface machinery --
    # empirical Bayes over a 1,095-day half-life -- is untouched, and the
    # decomposition replaces only the quantity it was measured against.
    stage_pa = stage_pb = None
    if stages:
        t3a, t3b = book.stage_serve(a_id, b_id), book.stage_serve(b_id, a_id)
        if t3a is not None and t3b is not None:
            o = book.overall
            oa = o["serve"].get(a_id, TOUR_AVG)
            ob = o["serve"].get(b_id, TOUR_AVG)
            ora = o["ret"].get(a_id, 1 - TOUR_AVG)
            orb = o["ret"].get(b_id, 1 - TOUR_AVG)
            base_a = TOUR_AVG + (oa - TOUR_AVG) - (orb - (1 - TOUR_AVG))
            base_b = TOUR_AVG + (ob - TOUR_AVG) - (ora - (1 - TOUR_AVG))
            stage_pa, stage_pb = t3a, t3b
            pa = _clamp(t3a + (pa - base_a))
            pb = _clamp(t3b + (pb - base_b))
    return {"pa": pa, "pb": pb, "tour_avg": ta,
            "stage_serve": (stage_pa, stage_pb),
            "a": (sa, ra, na, wa, nsa), "b": (sb, rb, nb, wb, nsb)}


def match_prob(pa, pb, best_of, fa, fb, dens=0.0, dens_w=None):
    """(P(A), pa, pb, density shift, dens_w): the recursion, after air density.

    `dens` is venues.density_index -- negative means thin air.  It shifts
    BOTH serve probabilities by the same amount because the conditions are
    shared: less drag, a faster ball, both players hold more easily.  Being
    symmetric it barely moves the moneyline (worth ~0.00006); it is carried
    because the games-total model needs the same plumbing.  Shared with
    backtest.price_player, where dens_w is the thing being fitted.
    """
    dw = _FP.get("dens_w", 0.0) if dens_w is None else dens_w
    shift = 0.0
    if dw and dens:
        shift = max(-DENS_CAP, min(DENS_CAP, dw * dens))
        pa = _clamp(pa - shift)                  # negative index -> serve up
        pb = _clamp(pb - shift)
    return win_prob(pa, pb, best_of, form_sd=fa, form_sd_b=fb), pa, pb, shift, dw


def calibrated(p_raw):
    """(p, slope): the fitted calibration slope applied in log-odds, or
    (p_raw, None) when there is none.  b == 1.0 is the identity transform,
    i.e. calibration deliberately off: reporting it as "applied" made the
    output claim a layer moved the number when it provably did nothing."""
    b = _FP.get("calibration_b")
    if b is not None and abs(b - 1.0) < 1e-9:
        b = None
    if not b:
        return p_raw, None
    z = math.log(min(max(p_raw, 1e-9), 1-1e-9) /
                 (1 - min(max(p_raw, 1e-9), 1-1e-9)))
    return 1.0 / (1.0 + math.exp(-b * z)), b


def price(book, a_id, b_id, surface=None, best_of=3, form_scale=None,
          calibrate=True, dens=0.0, curve_adj=0.0, stages=None, ev=None,
          nws=None, dens_w=None, unrated=None):
    """Fair probability for A: serve_probs -> match_prob -> curves -> calibration.

    Every layer that moves a number lives in one of the two shared functions
    above, which the backtest prices through as well.  What is left here is
    the two layers that are FITTED ON the backtest's output and so cannot be
    inside it: the residual curves and the calibration slope.  `unrated` is
    unrated_level(tournament) -- the caller knows the event, this does not.
    `form_scale` None is the fitted one for this format and these two
    players, format_scale().
    """
    scale = (format_scale(best_of, book.measured(a_id) and book.measured(b_id))
             if form_scale is None else form_scale)
    sp = serve_probs(book, a_id, b_id, surface, stages=stages, ev=ev, nws=nws,
                     unrated=unrated)
    fa, fb = book.form_sd(a_id, scale), book.form_sd(b_id, scale)
    if nws:
        # a fitness doubt is a WIDER range of outcomes, not only a lower
        # mean: the report's variance multiplier widens the form draw
        fa *= nws.get(a_id, {}).get("var_x", 1.0)
        fb *= nws.get(b_id, {}).get("var_x", 1.0)
    p_raw, pa, pb, shift, dw = match_prob(sp["pa"], sp["pb"], best_of, fa, fb,
                                          dens, dens_w)
    ta = sp["tour_avg"]
    stage_pa, stage_pb = sp["stage_serve"]
    sa, ra, na, wa, nsa = sp["a"]
    sb, rb, nb, wb, nsb = sp["b"]
    # The curves were fitted on residuals of exactly this quantity -- after
    # density, before calibration -- so this is where they belong.
    #
    # They are applied as a shift in LOG-ODDS, not added to the probability.
    # Additive cannot be right in the tails: a -0.038 shift on a 3.3%
    # underdog takes the price NEGATIVE, and the old clamp then quoted
    # 1e-6 -- fair odds of a million to one.  That is not a hypothetical;
    # one such match cost 13.8 nats and by itself made a whole test fold
    # prefer a weaker adjustment.  dp/dz = p(1-p) = 1/4 at p = 0.5, so a
    # log-odds shift of 4*adj reproduces the fitted residual where the
    # curves were fitted and tapers toward the tails, which is what a
    # bucket-average residual should do.  Measured: -0.00205 against
    # -0.00170 additive at the same magnitude, 4 folds of 4.
    p_before = p_raw
    if curve_adj:
        z = math.log(min(max(p_raw, 1e-9), 1 - 1e-9) /
                     (1 - min(max(p_raw, 1e-9), 1 - 1e-9)))
        p_raw = 1.0 / (1.0 + math.exp(-(z + curve_logit(curve_adj))))
    p, b = calibrated(p_raw)
    if not calibrate:
        p = p_raw
    # retirement risk, folded in LAST: it is an event outside the point
    # model, not a residual of it, so the curves and the calibration slope
    # must not see it.  A retirement is a loss.
    r_a = r_b = 0.0
    p_cal = p
    if nws:
        r_a = nws.get(a_id, {}).get("retire", 0.0) or 0.0
        r_b = nws.get(b_id, {}).get("retire", 0.0) or 0.0
        if r_a or r_b:
            p = (1 - r_a) * (1 - r_b) * p + (1 - r_a) * r_b + 0.5 * r_a * r_b
    return {"p_a": p, "p_raw": p_raw, "p_cal": p_cal, "pa_serve": pa,
            "pb_serve": pb, "retire": (r_a, r_b),
            "tour_avg": ta, "form": (fa, fb), "cal_b": b if calibrate else None,
            "dens": dens, "dens_shift": shift, "dens_w": dw,
            "curve_adj": curve_adj, "curve_dp": p_raw - p_before,
            "stage_serve": (stage_pa, stage_pb), "event_update": ev,
            "news": nws,
            "a": (sa, ra, na, wa, nsa), "b": (sb, rb, nb, wb, nsb)}


def vs_tour_average(book, pid, surface=None, best_of=3):
    """P(this player beats an opponent sitting exactly at the tour average,
    on serve and on return): the app's roster rank and its "against a tour
    average" figures, overall and per surface.

    price()'s own arithmetic -- serve_probs' surface rule and clamp,
    form_scale on BOTH sides' volatility, the recursion, the calibration --
    with the opponent's ratings at the tour average and its volatility the
    tour's.  Not price() with a pseudo-player: serve_probs falls back to the
    overall ratings unless both players carry a surface weight, which a
    pseudo-player never does, so every surface figure would silently be the
    overall one.  Until 2026-12-12 the app ran a second formula without
    form_scale or the clamp: 0.019 off on average at 1,500+ points, ranks
    two places off on average and up to 14 (findings #34, #74).
    """
    sv, rt, _n, w, _ns = book.rating(pid, surface)
    if surface and not w:
        # serve_probs' rule: on the surface split, or on the overall rating
        sv, rt, _n, w, _ns = book.rating(pid, None)
    ta = tour_avg(surface) if (surface and w) else TOUR_AVG
    # the reference opponent has no form estimate of his own, so the match
    # keeps the default scale in either format (format_scale's rule)
    scale = format_scale(best_of, False)
    p_raw, _pa, _pb, _shift, _dw = match_prob(
        _clamp(sv), _clamp(ta - (rt - (1 - ta))), best_of,
        book.form_sd(pid, scale), scaled_form_sd(None, scale, book.tour_form_sd))
    return calibrated(p_raw)[0]


# ----------------------------------------------------------- presentation

ODDS_HELP = ("decimal odds for both players (1.65 and 2.30), American with "
             "the sign (+150, -180) or fractional (5/2)")
ODDS_MAX = 1000.0              # decimal; no book quotes a longer price
MARGIN_RANGE = (-0.10, 0.30)   # overround a real two-way book can carry


def parse_odds(v):
    """(decimal odds, None), or (None, why) for one typed price.

    Decimal is the default.  American odds carry their sign (+150 is 2.50,
    -150 is 1.667): unsigned, 150 is a decimal 150.0, which the margin check
    then rejects as two American prices missing their signs.  Fractional is
    a/b (5/2 is 3.50).  A decimal comma is read as a point.
    """
    s = str(v if v is not None else "").strip().replace("\u2212", "-")
    s = s.replace(",", ".").replace(" ", "")
    if not s:
        return None, "missing"
    if "/" in s:
        num, _, den = s.partition("/")
        try:
            n, d = float(num), float(den)
        except ValueError:
            return None, f"{s!r} is not a fraction like 5/2"
        if not (math.isfinite(n) and math.isfinite(d)) or n <= 0 or d <= 0:
            return None, f"{s!r} is not a fraction like 5/2"
        o = 1.0 + n / d
    elif s[0] in "+-":
        try:
            a = float(s)
        except ValueError:
            return None, f"{s!r} is not a number"
        if not math.isfinite(a) or abs(a) < 100:
            return None, (f"{s} is not American odds (those are +100 or more, "
                          f"or -100 or less)")
        o = 1.0 + a / 100.0 if a > 0 else 1.0 + 100.0 / -a
    else:
        try:
            o = float(s)
        except ValueError:
            return None, f"{s!r} is not a number"
        if not math.isfinite(o):
            return None, f"{s!r} is not a number"
        if o <= 1.0:
            return None, (f"{s} is not above 1.00 (decimal odds include the "
                          f"stake: evens is 2.00)")
    if o > ODDS_MAX:
        return None, f"{s} is longer than {ODDS_MAX:g} to 1"
    return o, None


def market_view(p_a, odds_a, odds_b):
    """(comparison, why, bad) -- the model's price beside a bookmaker's two
    odds.

    The margin is removed proportionally -- the same devig tools/odds/m4.py
    scores against -- so `edge_a` is the model minus the market's OPINION,
    in probability, and `overround` is the markup that was removed.  It is
    a comparison, not a stake: against Pinnacle closing the model has been
    measured ~0.02 nats BEHIND, most of it where the two disagree most, so
    a large edge here is a question to look into, not money.

    (None, None, ()) when no odds were typed.  When they cannot be used,
    (None, why, bad): `why` says what is wrong and names the formats
    accepted (ODDS_HELP), and `bad` the sides at fault -- each one whose
    own text is not a price (not a number, not finite, 1.00 or below,
    beyond ODDS_MAX), or both when the two together imply a margin outside
    MARGIN_RANGE.  One side typed and the other still blank is not a
    fault: (None, hint, ()), a hint to type the other.  Until 2026-12-12
    rejected odds came back as plain None and the comparison vanished
    without a word, while "+150" was read as decimal 150 and inf produced
    an edge; the first fix then called half-typed odds an error and marked
    both boxes invalid while the second was being typed.
    """
    raw = [(odds_a if odds_a is not None else ""),
           (odds_b if odds_b is not None else "")]
    typed = [bool(str(x).strip()) for x in raw]
    if not any(typed):
        return None, None, ()
    got = [parse_odds(x) for x in raw]
    bad = [(k, why) for k, t, (o, why) in zip("AB", typed, got)
           if t and o is None]
    if bad:
        return None, (f"odds not compared ("
                      + "; ".join(f"{k}: {why}" for k, why in bad)
                      + f"). Use {ODDS_HELP}."), tuple(k for k, _ in bad)
    if not all(typed):
        return None, (f"type {'AB'[typed.index(False)]}'s odds too, to "
                      f"compare them with the call"), ()
    oa, ob = got[0][0], got[1][0]
    qa, qb = 1.0 / oa, 1.0 / ob
    margin = qa + qb - 1.0
    if not MARGIN_RANGE[0] <= margin <= MARGIN_RANGE[1]:
        # an unsigned 100 or more is a decimal price no book quotes on a
        # tennis match, and exactly what American odds look like unsigned
        bare = [str(x).strip() for x in raw
                if str(x).strip()[:1] not in "+-\u2212" and "/" not in str(x)
                and (parse_odds(x)[0] or 0) >= 100]
        hint = ""
        if margin < MARGIN_RANGE[0] and bare:
            hint = (f" -- {' and '.join(bare)} look{'s' if len(bare) == 1 else ''}"
                    f" like American odds without the sign (+150, -180)")
        return None, (f"odds not compared: {oa:.4g} and {ob:.4g} imply a "
                      f"{margin:+.0%} margin, and a real book carries "
                      f"{MARGIN_RANGE[0]:+.0%} to {MARGIN_RANGE[1]:+.0%}{hint}. "
                      f"Use {ODDS_HELP}."), ("A", "B")
    ia = qa / (qa + qb)
    return {"odds_a": oa, "odds_b": ob, "implied_a": ia, "implied_b": 1.0 - ia,
            "overround": margin,
            "edge_a": p_a - ia, "edge_b": (1.0 - p_a) - (1.0 - ia)}, None, ()


# ---- what the app's text quotes from the fitted files.  Every figure a
# sentence on the page states is worked out here, from the file the price
# reads, so it moves with every refit: typed into the page, "qualifiers beat
# their price by about two points" stood beside a fitted +3.5, and "all of
# that gap lives where the two disagree by more than 10 points" beside a
# file that put 60% (2025) and 71% (2024) there (#36, #71, #97).

def curve_logit(curve_adj):
    """The log-odds shift for a net curve adjustment: price() applies this
    one, and the report and the page print it, so the three cannot part."""
    return 4.0 * CURVE_K * curve_adj


def curve_effects():
    """{curve: {"buckets", "span", "rank"}} from fitted_curves.json.

    Each bucket is {"i", "lo", "hi", "points"}: the bucket's index and its
    edges (lo <= input < hi), and what it does to a price at evens against
    an opponent the curves leave at zero -- price()'s own arithmetic, a
    shift of curve_logit(value) in log-odds -- in probability.  `span` is
    the largest bucket's shift minus the smallest's, and `rank` 1 is the
    curve with the widest span.  The entry curve also carries `by_code`, its
    points under the codes the page and --entry use ("main", "Q", "WC",
    "LL", "PR", "SE", "other").
    """
    out = {}
    for name, curve in _FC.get("curves", {}).items():
        edges = _FC.get("buckets", {}).get(name) or []
        rows = []
        for b in sorted(curve, key=int):
            i = int(b)
            rows.append({"i": i,
                         "lo": edges[i] if i < len(edges) else None,
                         "hi": edges[i + 1] if i + 1 < len(edges) else None,
                         "points": 1.0 / (1.0 + math.exp(
                             -curve_logit(curve[b]))) - 0.5})
        if not rows:
            continue
        pts = [r["points"] for r in rows]
        out[name] = {"buckets": rows, "span": max(pts) - min(pts)}
        if name == "entry":
            codes = {v: (k or "main") for k, v in F_ENTRY.items()}
            out[name]["by_code"] = {codes.get(r["i"], "other"): r["points"]
                                    for r in rows}
    for i, name in enumerate(sorted(out, key=lambda n: -out[n]["span"]), 1):
        out[name]["rank"] = i
    return out


def market_record(path=None):
    """data/market_check.json (tools/odds/m4.py), with what the page quotes
    worked out: {season: {"n", "model", "closing", "gap", "computed", "note",
    "joined", "dropped", "left_out", "buckets": [...]}}, or None without the
    file.

    Each bucket -- matches where the model and the closing line differ by
    `lo` to `hi` points of probability (`hi` None: no upper end), widest
    first -- carries its own log losses, `gap` (model minus closing, nats per
    match) and `share`, its part of the season's whole gap (n * gap over the
    season's n * gap; the shares add to one).

    `left_out` is how many of the `joined` matches were not scored, joined
    minus n -- m4 counts each joined match once, scored or under one cause
    in `dropped`, so the causes add up to it -- or None for a season scored
    before m4 counted its drops.  Until 2026-12-12 the page worked it out
    itself (k.joined - k.n), against the rule that it computes nothing.
    """
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "data", "market_check.json")
    try:
        with open(path) as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        return None
    out = {}
    for season, s in raw.items():
        whole = s["n"] * s["gap"]
        rows = []
        for name, b in (s.get("buckets") or {}).items():
            m = re.match(r"\s*([\d.]+)\s*(?:-\s*([\d.]+))?\s*%", name)
            gap = b["model"] - b["closing"]
            rows.append({"name": name,
                         "lo": float(m.group(1)) if m else None,
                         "hi": float(m.group(2)) if m and m.group(2) else None,
                         "n": b["n"], "model": b["model"],
                         "closing": b["closing"], "gap": gap,
                         "share": b["n"] * gap / whole if whole else None})
        rows.sort(key=lambda r: -(r["lo"] if r["lo"] is not None else -1))
        left = s["joined"] - s["n"] if s.get("joined") is not None else None
        out[season] = dict(s, buckets=rows, left_out=left)
    return out


def _entry_note():
    """The VARIABLES row for the entry codes, sizes from fitted_curves.json.
    Typed, it said "protected-ranking entrants miss it" beside a fit that
    has them beat their price by half a point (#97, #99), and that the
    results feed cannot say, though it has the code from a player's second
    match at an event (#99)."""
    by = curve_effects().get("entry", {}).get("by_code") or {}
    sizes = ", ".join(f"{c} {100 * p:+.1f}" for c, p in
                      sorted(by.items(), key=lambda kv: -kv[1]) if c != "other")
    return ("how each player got into the draw -- Q, WC, LL, PR, SE or main. "
            + (f"The fitted entry curve, in points at evens: {sizes}. "
               if sizes else "No entry curve is fitted. ")
            + "Known from a player's second match at an event; for the "
              "first it is asked (--entry-a/-b)")


VARIABLES["entry_a/b"] = ("LIVE", _entry_note())


SURFACES = {"hard": "Hard", "clay": "Clay", "grass": "Grass",
            "carpet": "Carpet"}
# accepted, printed and not used ("RECORDED ONLY").  Not the round (moved
# out on 2026-12-12): it decides how a running event's matches are banked
# (normalise_round)
RECORDED_KEYS = ("wind_kph", "level", "rest_days_a", "rest_days_b",
                 "minutes_a", "minutes_b")


def _truthy(v):
    """--indoor yes / true / 1 all mean the roof is shut."""
    return str(v).strip().lower() in ("1", "true", "yes", "y", "closed") \
        if v is not None else False


def asof_date(book):
    return dt.date(2000, 1, 1) + dt.timedelta(days=book.asof)


# venue key -> the start days of its logged editions, and venue key ->
# (density, temp_c, humidity, editions) over the first week of its last
# CLIMATE_EDITIONS editions.  Filled once, together, from the whole log and
# the whole weather cache; module state, so tools/build_site.py ships them
# with the snapshot (its weather is cut to the weeks around the as-of day).
_EDITIONS = {}
_CLIMATE = {}
CLIMATE_EDITIONS = 5
SEASON_BEFORE, SEASON_AFTER = 14, 21   # days around an edition's start
WEATHER_LAG_DAYS = 7    # the newest cached day stands in for at most this


def _ymd(day):
    return (dt.date(2000, 1, 1) + dt.timedelta(days=day)).strftime("%Y%m%d")


def _weather(row, elevation_m):
    """(density, temp_c, humidity 0-1, wind_kph) from one cached weather
    row, the arithmetic weather.conditions uses, or None without a temp."""
    import venues
    if not row or row[0] is None:
        return None
    rh = row[2] / 100.0 if row[2] is not None else 0.5
    return (venues.density_index(row[0], elevation_m, rh), row[0], rh,
            row[3])


def _venue_seasons():
    """Fill _EDITIONS and _CLIMATE (once) from the match log and the cache."""
    if _EDITIONS:
        return
    import features as F
    import venues
    from weather import venue_rows
    keys, seen = {}, {}
    for m in F.match_log():
        if m.tname not in keys:
            keys[m.tname] = venues.lookup_key(m.tname)
        k = keys[m.tname]
        if k:
            seen.setdefault(k, set()).add(F._day(m.tourney_date))
    climate = {}
    for k, starts in seen.items():
        v = venues.VENUES[k]
        rows = venue_rows(k) or {}
        got = []
        for s in sorted(starts, reverse=True):
            week = [_weather(rows.get(_ymd(s + i)), v[2]) for i in range(7)]
            week = [x for x in week if x]
            if week:
                got.append(week)
            if len(got) == CLIMATE_EDITIONS:
                break
        days = [x for wk in got for x in wk]
        if days and not v[3]:
            climate[k] = (sum(x[0] for x in days) / len(days),
                          sum(x[1] for x in days) / len(days),
                          sum(x[2] for x in days) / len(days), len(got))
    _CLIMATE.update(climate)
    _EDITIONS.update({k: sorted(v) for k, v in seen.items()})


def _in_season(day, starts):
    """Is `day` within SEASON_BEFORE days before to SEASON_AFTER days after
    the anniversary of one of the venue's last few editions?  A venue with
    no logged edition has no known season: every day counts."""
    recent = [s for s in starts if s <= day + 366][-CLIMATE_EDITIONS:]
    if not recent:
        return True
    for s in recent:
        off = day - s
        off -= round(off / 365.2425) * 365.2425
        if -SEASON_BEFORE <= off <= SEASON_AFTER:
            return True
    return False


def resolve_conditions(tournament, day, temp_c=None, elevation_m=None,
                       humidity=None, indoor=None, live=False):
    """(density index, one-line explanation) for a match.

    Two ways in.  Name a tournament and the venue table plus the cached
    weather supply everything.  Or give the numbers directly, which is what
    you want for a venue the table has never seen, or to ask what a hotter
    afternoon would do to the same match.

    Indoor is not a small correction -- a closed roof means there is no
    weather effect at all, so feeding outdoor conditions to an indoor match
    is pure noise.  Those return 0.0 and say so.

    Which day's weather, for a named outdoor venue.  An event that has
    logged matches in the 21 days to `day` takes the weather on its first
    day, as the harness does for every match of an event.  Otherwise the
    weather on `day`, if the venue is in season then (_in_season).  When
    the cache stops short of the day -- it ends at the last `weather.py
    fetch`, which a refit can follow by days -- or the venue is out of
    season, it falls back in order to: the newest cached day, if it is in
    season and at most WEATHER_LAG_DAYS old; the venue's climatology, the
    mean over the first week of its last CLIMATE_EDITIONS editions; and the
    elevation alone, at 20C and 50% humidity.  The explanation names the
    source.  Until 2026-12-12 a day missing from the cache priced every
    venue at index 0, elevation included (Gstaad as if at sea level), and
    an out-of-season day read that day's weather (Roland Garros in
    December).

    `live` is Book.live, as event_context reads it.  A live price's `day`
    is weights.json's, and the log can hold an event that started after it
    (update.py run, the refit not yet): that is the running event, and its
    first day's weather is the one the walk used (features.event_rows).
    A dated price leaves it off -- its log runs past its day.  Until
    2026-12-12 the weather was the one input of such a live price not read
    at the event's start: Wimbledon 2025 on ratings as of 2025-06-27 took
    that day's weather, density -0.0104, where the walk used its first
    day's, -0.0298.
    """
    import venues
    if temp_c is not None and elevation_m is not None:
        rh = 0.5 if humidity is None else (
            humidity / 100.0 if humidity > 1 else humidity)
        if indoor:
            return 0.0, f"indoor -- weather ignored ({elevation_m:.0f} m)"
        d = venues.density_index(temp_c, elevation_m, rh)
        return d, (f"{temp_c:.0f}C, {rh:.0%} rh, {elevation_m:.0f} m "
                   f"-> density {d:+.4f}")
    if not tournament:
        return 0.0, None
    v = venues.lookup(tournament)
    if not v:
        return 0.0, f"no venue on file for {tournament!r}"
    # the roof first: an indoor venue's weather is never read, so a day with
    # none cached is no reason to refuse it (the prompt refused Brussels and
    # the Davis Cup Finals until a fetch, 2026-12-12)
    if v[3]:
        return 0.0, f"{tournament}: indoor -- weather ignored"
    import features as F
    from weather import venue_rows
    el = v[2]
    rows = venue_rows(tournament) or {}
    _venue_seasons()
    key = venues.lookup_key(tournament)
    starts = _EDITIONS.get(key, [])

    def iso(d):
        return (dt.date(2000, 1, 1) + dt.timedelta(days=d)).isoformat()

    def said(x, source):
        # wind is shown but does NOT move the number: it acts through a
        # different mechanism than density (it disrupts the ball toss rather
        # than changing drag) and has no fitted weight yet.  Reporting it
        # without using it is the point -- see VARIABLES.
        d, t, rh, wind = x
        return d, (f"{tournament}: {t:.0f}C, {rh:.0%} rh, {el:.0f} m "
                   f"-> density {d:+.4f}  ({source})"
                   + (f"   [wind {wind:.0f} km/h, recorded only]"
                      if wind else ""))

    ev = F.event_rows(tournament, day, live=live)
    if ev:
        s = min(F._day(m.tourney_date) for m in ev)
        x = _weather(rows.get(_ymd(s)), el)
        if x:
            return said(x, f"weather on {iso(s)}, the event's first day")
    seasonal = _in_season(day, starts)
    if seasonal:
        x = _weather(rows.get(_ymd(day)), el)
        if x:
            return said(x, f"weather on {iso(day)}")
        ymd = _ymd(day)
        newest = max((k for k, r in rows.items() if k <= ymd and r[0] is not None),
                     default=None)
        if newest:
            nd = to_day(newest)
            if day - nd <= WEATHER_LAG_DAYS and _in_season(nd, starts):
                return said(_weather(rows[newest], el),
                            f"no weather cached for {iso(day)}; the newest "
                            f"cached day, {iso(nd)}")
    gap = (f"no weather cached for {iso(day)}" if seasonal else
           f"{iso(day)} is outside its season")
    c = _CLIMATE.get(key)
    if c:
        d, t, rh, n = c
        eds = (f"its last {n} editions' first weeks" if n > 1 else
               "its last edition's first week")
        return d, (f"{tournament}: {t:.0f}C, {rh:.0%} rh, {el:.0f} m -> "
                   f"density {d:+.4f}  ({gap}: the mean of {eds})")
    d = venues.density_index(20.0, el, 0.5)
    return d, (f"{tournament}: {el:.0f} m at an assumed 20C and 50% rh -> "
               f"density {d:+.4f}  ({gap}, nor for its past editions)")


_DATA_END = []          # cached; the CSV scan is cheap but not free

# True in the public browser copy (tools/site/web_boot.py, and the site
# build's own questions): no command line stands behind it, so the text
# says what is missing without telling a visitor to run something (#40)
STATIC = False


def staleness(book):
    """How far the price runs past the last match in the data, or None.

    A historical date is never stale -- the data is ahead of it.  A price for
    today is only as fresh as the mirror, and the mirror stopped in May 2026,
    so this is the difference between a number you can use and a number that
    has not seen a Grand Slam.
    """
    if not _DATA_END:
        _DATA_END.append(data_asof())
    end = _DATA_END[0]
    if not end:
        return None
    gap = (asof_date(book) - dt.date.fromisoformat(end)).days
    return (end, gap) if gap > 21 else None


_SUPP_LAG = []          # cached like _DATA_END


def supplement_staleness(book):
    """(the date the qualifying/Challenger supplement stops, days short of
    this price) when it stops more than SUPPLEMENT_LAG_DAYS before both this
    price's date and the end of the main results, else None -- so a date the
    supplement covers is never flagged.  (None, None): no supplement at all.

    staleness() reads the main results only, and the supplement stopped
    unseen from 2026-06-01 to 2026-12-12, every thin player rated on a
    frozen half-year of Challengers (replayed a year earlier, six to ten
    months of it cost 0.005-0.02 nats).
    """
    if not _FP.get("qc_supplement", True):
        return None
    if not _SUPP_LAG:
        _SUPP_LAG.append(supplement_lag())
    lag = _SUPP_LAG[0]
    if not lag:
        return None
    supp, main, _gap = lag
    if not supp:
        return None, None
    upto = min(asof_date(book), dt.date.fromisoformat(main))
    short = (upto - dt.date.fromisoformat(supp)).days
    return (supp, short) if short > SUPPLEMENT_LAG_DAYS else None


def supplement_line(sq):
    """supplement_staleness's warning, as one line."""
    if sq[0] is None:
        return ("no qualifying/Challenger results on disk -- thin players "
                "are rated on main-draw matches alone")
    return (f"qualifying/Challenger results end {sq[0]}, {sq[1]} days before "
            f"the rest of the data -- thin players' recent matches are "
            f"missing (python3 update.py)")


# The weekly refresh is a commitment (rule 30): the headline assumes the
# shipped ratings are never more than a week old.  Three days of slack for
# the feed's lag before a price says so.
STALE_RATINGS_DAYS = 10


def ratings_age(book):
    """Days from a LIVE Book's as-of day to today when past
    STALE_RATINGS_DAYS, else None -- always None for a dated price, whose
    ratings are as of the date asked for and which a refresh cannot make
    fresher (until 2026-12-12 a date on or after the newest event's start
    counted as live and was told the weekly refresh was overdue).

    staleness() compares the ratings with the data; nothing compared either
    with today, so a refresh five weeks late -- or the public copy, frozen
    at its build -- priced with no word of it (2026-12-10).  Returns None
    while fresh, so an answer only changes when the warning is due.
    """
    if not getattr(book, "live", False):
        return None
    age = (dt.date.today() - asof_date(book)).days
    return age if age > STALE_RATINGS_DAYS else None


def band_workload(a_id, b_id, asof_day, tournament=None, detail=None,
                  rnd=None, live=True):
    """The confidence band's two live inputs: (fewest recent matches, how
    many of the two players are back from a 60+ day layoff).

    Read off the curve detail when the curves ran, and straight from
    features.live_workload when they did not.  Until 2026-11-11 a price with
    the curves off (the app's toggle, use_curves=False, or no
    fitted_curves.json) never looked: it scored nobody cold and nobody
    returning, so a player back from six months out was reported GOOD.
    """
    if detail:
        wa, wb = detail[0], detail[1]
    else:
        import features as F
        rnd = normalise_round(rnd)
        # the log as curve_adjustment reads it (workload_inputs)
        log, _e, start = workload_inputs(a_id, b_id, asof_day, tournament,
                                         rnd, live, None)
        wa = F.live_workload(a_id, asof_day, tournament, matches=log, rnd=rnd,
                             live=live, start=start)
        wb = F.live_workload(b_id, asof_day, tournament, matches=log, rnd=rnd,
                             live=live, start=start)
    m28 = min(wa["matches_28d"], wb["matches_28d"])
    cb = (wa.get("comeback") or 0) + (wb.get("comeback") or 0)
    return m28, cb


def round_moved(book, a_id, b_id, tournament, rnd, ev, cadj, entry=None,
                surface=None, use_curves=True, base=None):
    """Did the round move this price?  True when the in-event update (`ev`,
    event_context's), the ratings it prices from (`base`, event_context's,
    when given) or the curve adjustment (`cadj`, curve_adjustment's)
    differs from what the same price gives with no round: the group rule
    fired on it, its cap kept or dropped logged rounds, or a qualifying
    round priced from ratings that stop before the event's qualifying.
    report() lists the round under "moved the number" only then.

    Until 2026-12-12 it was listed whenever the price came from ratings
    before the event: a dated price with KO, which banks nothing, said the
    round moved it, and a live one on weights.json older than the event
    (base is the Book itself), which the round does move, did not.
    """
    if not rnd or not tournament:
        return False
    # banked on the same path as `ev` (live_inputs passes the price's
    # surface), so only the round can make the two differ
    ev0, base0, _why = event_context(book, a_id, b_id, book.asof, tournament,
                                     surface=surface)
    if ev0 != ev or (base is not None and base0.asof != base.asof):
        return True
    if not use_curves:
        return False
    return curve_adjustment(a_id, b_id, book.asof, tournament, entry=entry,
                            surface=surface, live=book.live)[0] != cadj


def live_inputs(book, a_id, b_id, tournament=None, rnd=None, entry=None,
                surface=None, use_curves=True):
    """What a price layers on the ratings for THIS match, from one place.

    A dict: `base`, the Book to price from (ratings before a running event,
    event_context); `ev`, the in-event shift, and `ev_why`, why nothing was
    banked when a run exists; `nws` / `ndet`, the news shifts and their
    detail; `cadj` / `detail`, the net curve shift for A and each side's
    curve inputs (0.0 / None with use_curves False -- the simulator cannot
    use them).  Raises Unavailable when the news says a player is not
    playing.

    report, app.api_price, app.api_sim and simulate.report all take their
    inputs from here, so the call, the Totals tab and `sim` price one match
    from the same ratings, round, in-event update and news.  Until
    2026-12-12 the two totals paths priced from weights.json with no event,
    no round and no news -- up to 4 points from the call's own number at
    the running Davis Cup Finals -- and still priced a player the news said
    was not playing (#28, #64).

    `rnd` goes through normalise_round (a ValueError for a spelling it does
    not know), and the curve inputs are read as Book.live says --
    workload_inputs: a dated price reads the log as it stood.  `surface` is
    the price's own: the in-event evidence is banked against it
    (event_context), an all-surfaces price (None) on the overall ratings,
    as the walk's no-surface path does, so the step corrects toward the
    price it is added to.
    """
    rnd = normalise_round(rnd)
    nws, ndet = news_adjust(book, a_id, b_id, book.asof)
    ev, base, ev_why = event_context(book, a_id, b_id, book.asof, tournament,
                                     rnd=rnd, surface=surface)
    cadj, detail = (curve_adjustment(a_id, b_id, book.asof, tournament,
                                     entry=entry, surface=surface, rnd=rnd,
                                     live=book.live)
                    if use_curves else (0.0, None))
    return {"base": base, "ev": ev, "ev_why": ev_why, "nws": nws,
            "ndet": ndet, "cadj": cadj, "detail": detail}


def report(book, a, b, surface=None, best_of=3, form_scale=None,
           calibrate=True, recorded=None, out=sys.stdout, dens=0.0,
           dens_why=None, tournament=None, use_curves=True, entry=None,
           rnd=None, inputs=None, source="cli", log=False):
    """Print one priced matchup.  `a`/`b` are candidate dicts from Book.

    Shared by the one-shot CLI and the prompt so the two can never drift.
    `entry` is (A's entry code, B's) -- Q, WC, LL, PR, SE or "main" -- the
    one curve input the live log cannot supply for a first-round match.
    `rnd` is the round being priced (--round, the prompt's `round`, the
    app's round control), when known; normalise_round raises ValueError on
    a spelling it does not know.
    `inputs` is live_inputs' answer when the caller already has it
    (app.api_price), so the text and the caller's numbers come from one
    computation.

    `log` writes a price that applied news to the news log
    (news.log_applied), with the price before the news and the conditions;
    `source` names the caller there ("cli", "app").  Only an explicit live
    price asks for it -- the CLI's price and prompt, the app's "record this
    price" -- never a render: the app renders this text on every change of
    a control, and its first render of a pair usually comes before the
    tournament, surface and format are set (#41, #73); and never a dated
    price, which is a replay, not the morning of a match.  When asked, the
    answer carries `news_logged`, whether a row was written.
    """
    p_ = lambda s="": print(s, file=out)
    rnd = normalise_round(rnd)
    if inputs is None:
        try:
            inputs = live_inputs(book, a["id"], b["id"], tournament, rnd,
                                 entry=entry, surface=surface,
                                 use_curves=use_curves)
        except Unavailable as e:
            p_(f"\n{a['name']}  vs  {b['name']}")
            p_("-" * 64)
            p_(f"  NOT PRICED: the news on file says {e} is not playing.")
            p_("  Clear it with  tennis.py news --clear "
               f"{str(e).split()[-1]!r}  if that is stale.")
            return None
    base, ev, ev_why = inputs["base"], inputs["ev"], inputs["ev_why"]
    nws, ndet = inputs["nws"], inputs["ndet"]
    cadj, detail = inputs["cadj"], inputs["detail"]
    r = price(base, a["id"], b["id"], surface, best_of, form_scale,
              calibrate=calibrate, dens=dens, curve_adj=cadj, ev=ev, nws=nws,
              unrated=unrated_level(tournament))
    an, bn = a["name"], b["name"]

    p_(f"\n{an}  vs  {bn}")
    p_("-" * 64)
    p_(f"  as of {asof_date(book)}   {surface or 'all surfaces'}   "
       f"best of {best_of}")
    st = staleness(book)
    if st:
        p_(f"  ! newest match in the data is {st[0]} -- {st[1]} days of "
           f"results are missing")
    sq = supplement_staleness(book)
    if sq:
        p_("  ! " + supplement_line(sq))
    age = ratings_age(book)
    if age:
        p_(f"  ! ratings are as of {asof_date(book)}, {age} days ago -- "
           + ("this copy was built then, and matches played since are not "
              "in this price" if STATIC else
              "the weekly refresh is overdue (python3 update.py, then "
              "sh tools/refit_chain.sh)"))
    for side, c in (("A", a), ("B", b)):
        if c.get("why") in ("close to full name", "close to surname",
                            "close to name"):
            p_(f"  ({side}: read {c['typed']!r} as {c['name']})")
        elif c.get("alts"):
            p_(f"  ({side}: also matched {', '.join(c['alts'])}"
               f" -- type a full name to pick)")

    for nm, (sv, rt, n, w, ns), f in ((an, r["a"], r["form"][0]),
                                      (bn, r["b"], r["form"][1])):
        tag = (f"surface w={w:.0%} on {ns:,.0f} pts" if w
               else "no surface split" if surface else "")
        p_(f"  {nm:<24} serve {sv:.4f}  return {rt:.4f}  "
           f"form_sd {f:.4f}  {tag}")

    p = r["p_a"]
    p_(f"\n  tour average serve here   {r['tour_avg']:.4f}")
    if dens_why:
        p_(f"  conditions                {dens_why}")
    if r["dens_shift"]:
        p_(f"  air density               both serves {-r['dens_shift']:+.4f} "
           f"(w={r['dens_w']:.2f}, symmetric)")
    p_(f"  point win prob on serve   {r['pa_serve']:.4f} / {r['pb_serve']:.4f}")
    if r.get("stage_serve") and r["stage_serve"][0] is not None:
        p_(f"  three-stage serve         {r['stage_serve'][0]:.4f} / "
           f"{r['stage_serve'][1]:.4f}  (serve in, won on 1st, won on 2nd, "
           f"each opponent-adjusted)")
    if ndet:
        for nm, pid in ((an, a["id"]), (bn, b["id"])):
            d = ndet.get(pid)
            if not d:
                continue
            bits = [f"severity {d['severity']}"]
            if d.get("issue"):
                bits.append(d["issue"][:28])
            bits.append(d["area"])
            bits.append(d["sourcing"])
            bits.append(f"{d['age_days']}d old, decay {d['decay']:.2f}")
            if d["played_since"]:
                bits.append(f"{d['played_since']} matches since")
            p_(f"  NEWS      {nm[:20]:<20} {', '.join(bits)}")
            nn = nws.get(pid, {})
            extra = ""
            if nn.get("var_x", 1.0) > 1.0:
                extra += f", form_sd x{nn['var_x']:.2f}"
            if nn.get("retire"):
                extra += f", retire {nn['retire']:.0%}"
            p_(f"            -> serve {nn.get('d_serve', 0):+.4f}, "
               f"return {nn.get('d_ret', 0):+.4f}{extra}   "
               f"({d['sources']} source(s), from the report's "
               f"{'impact block' if d.get('how') == 'impact' else 'severity'})")
            if d.get("reasoning"):
                p_(f"            {d['reasoning'][:110]}")
    if base is not book:
        p_(f"  in-event                  ratings as of {asof_date(base)}, "
           f"before this event"
           + (", plus its matches so far:" if r.get("event_update") else ""))
    if r.get("event_update"):
        for nm, pid in ((an, a["id"]), (bn, b["id"])):
            e = r["event_update"].get(pid)
            if e:
                p_(f"  in-event  {nm[:20]:<20} {e['matches']} here, "
                   f"{e['pts']:.0f} svc pts  -> serve {e['d_serve']:+.4f}, "
                   f"return {e['d_ret']:+.4f}")
    elif ev_why == "no serve stats":
        # a run exists but none of it carries serve stats (the 2026 US Open
        # and Roland Garros publish results only), so there is nothing to
        # bank.  Say so rather than leave the line out.
        p_("  in-event                  matches here carry no serve stats "
           "-- the rating update has nothing to bank")
    elif ev_why == "historical":
        # a dated price with no round, or KO: the archive dates every round
        # of an event alike, so there is no telling which of its matches
        # came before this one -- bank none rather than the match itself
        p_("  in-event                  not applied: a dated price needs the "
           "exact round (--round SF; `round SF` at the prompt) -- the "
           "archive dates every round of an event alike, so without it "
           "(or with KO) the update cannot tell which matches came first")
    elif ev_why == "group stage":
        p_("  in-event                  group stage: a round-robin match is "
           "priced without its group's other results, as the walk-forward "
           "does (it cannot tell their order); for a knockout match give "
           "the round (--round SF; `round SF` at the prompt)")
    elif ev_why == "round robin only":
        # a dated knockout round at an event that codes every match RR (a
        # Davis Cup tie): no round orders its matches (round_robin_only)
        p_("  in-event                  not applied: every match this event "
           "logged is coded RR (a Davis Cup tie), so no round can say which "
           "came first -- priced as the walk-forward prices it, with none "
           "of them banked")
    if detail:
        wa, wb, adj_a, adj_b = detail
        for nm, w, ad in ((an, wa, adj_a), (bn, wb, adj_b)):
            # the inputs of the shipped curves (fitted_curves.json): none of
            # them reads the run at this event any more, so its games won
            # and sets lost are not shown as if they moved the price
            bits = [f"{w['matches_28d']:>2} in 28d"]
            if w.get("age") is not None:
                bits.append(f"age {w['age']:.1f}")
            if w.get("home"):
                bits.append("at home")
            if "entry" in _FC.get("curves", {}):
                codes = {v: k for k, v in F_ENTRY.items()}
                bits.append("entry unknown" if w.get("entry") is None else
                            f"entry {codes.get(w['entry'], '?') or 'main'}")
            p_(f"  form      {nm[:20]:<20} {', '.join(bits)}  -> {ad:+.4f}")
    if r["curve_adj"]:
        p_(f"  net curve adjustment      {r['curve_dp']:+.4f} "
           f"(log-odds {curve_logit(r['curve_adj']):+.4f}"
           f"{f', k={CURVE_K:g}' if CURVE_K != 1.0 else ''}; antisymmetric, "
           f"fitted shapes not weights)")
    # how much to trust THIS price, from what predicted error in the
    # odds-joined study: data thinness, match fitness, layoff
    try:
        import confidence as C
        min_pts = min(r["a"][2], r["b"][2])
        m28, cb = band_workload(a["id"], b["id"], book.asof, tournament,
                                detail, rnd=rnd, live=book.live)
        f = C.features(min_pts, m28, cb)
        bnd = C.band(f)
        p_(f"\n  confidence  {bnd}  (measured deficit vs closing line "
           f"~{C.MEASURED_DEFICIT[bnd]:+.3f} nats; {C.tightness(p)} matchup)")
        p_(f"              {min_pts:,.0f} service pts on the thinner side"
           + (" (under the 1,500 any match was ever scored at: unmeasured)"
              if min_pts < 1500 else "")
           + f", {m28 if m28 < 99 else '?'} recent matches"
           + (", a player returning from layoff" if cb else ""))
        if ndet:
            worst = max(d["severity"] for d in ndet.values())
            # reported BESIDE the band, not folded into it.  The band's
            # measured deficits were fitted before this input existed, and
            # folding an unmeasured term into a measured scale is how the
            # tightness mistake happened.
            p_(f"              a fitness report is on file (severity "
               f"{worst}) -- NOT in the band above, which was measured "
               f"before this input existed")
    except Exception:                                          # noqa: BLE001
        pass
    if r["cal_b"]:
        p_(f"  calibration               raw {r['p_raw']:.4f} -> "
           f"{r['p_cal']:.4f}  (slope {r['cal_b']:.3f})")
    ra, rb = r.get("retire", (0.0, 0.0))
    if ra or rb:
        p_(f"  retirement risk           {an[:14]} {ra:.0%} / {bn[:14]} {rb:.0%}"
           f"  -> {r['p_cal']:.4f} becomes {p:.4f}  (a retirement is a loss)")
    p_(f"\n  P({an})  {p:.4f}    fair {1/p:.3f}")
    p_(f"  P({bn})  {1-p:.4f}    fair {1/(1-p):.3f}")

    live = ["surface=" + (surface or "all"), f"best_of={best_of}",
            f"as_of={asof_date(book)}", "per-player form_sd",
            "per-player surface weights",
            "calibration" if r["cal_b"] else "calibration OFF"]
    if r["dens_shift"]:
        live.append("air density")
    if r.get("stage_serve") and r["stage_serve"][0] is not None:
        live.append("three-stage serve")
    if r.get("event_update"):
        live.append("in-event rating update")
    if r.get("news"):
        live.append("player news (a PRIOR, not a fit -- see news.py)")
    if r.get("news") and log:
        # an explicit price only (see the docstring), one row per report,
        # match, conditions and day -- the latest kept (news.log_applied)
        r["news_logged"] = False
        try:
            import news as N
            # the archive of what the news said on the morning of a match:
            # a dated price is a replay, so it stays out (until 2026-12-12
            # every one was logged)
            if book.live:
                before = price(base, a["id"], b["id"], surface, best_of,
                               form_scale, calibrate=calibrate, dens=dens,
                               curve_adj=cadj, ev=ev,
                               unrated=unrated_level(tournament))["p_a"]
                r["news_logged"] = N.log_applied({
                    "asof": str(asof_date(book)), "a": a["id"], "b": b["id"],
                    "surface": surface, "best_of": best_of,
                    "tournament": tournament, "round": rnd,
                    "entry": list(entry or (None, None)),
                    "curves": bool(use_curves), "calibrate": bool(calibrate),
                    "form_scale": form_scale, "dens": dens,
                    "event_update": bool(ev), "source": source,
                    "p_before": before, "p": r["p_a"], "news": ndet,
                    "shift": nws})
        except Exception:                                      # noqa: BLE001
            pass
    if r["curve_adj"]:
        live.append("residual curves")
    if round_moved(book, a["id"], b["id"], tournament, rnd, ev, cadj,
                   entry=entry, surface=surface, use_curves=use_curves,
                   base=base):
        # the round decided which of the event's logged matches the price
        # saw (group or knockout, and which rounds came first)
        live.append(f"round={rnd}")
    p_(f"\n  moved the number : {', '.join(live)}")
    if r.get("news_logged"):
        p_("  news log         : this price and the one without the news, "
           "with its conditions, are in data/news_applied.jsonl")
    if rnd and not tournament:
        # a round says which of an event's matches came first; with no
        # event it has nothing to act on (until 2026-12-12 it was dropped
        # without a word, and before that printed as "recorded only")
        p_(f"  round {rnd} ignored: no event named (--at X; `at X` at the "
           f"prompt) -- it decides how that event's matches are banked")
    if recorded:
        p_(f"  RECORDED ONLY    : {', '.join(recorded)}")
        p_("     ^ accepted and ignored; those tiers are not fitted yet.")
    if _FP.get("calibration_b") is None:
        p_("\n  WARNING: no fitted calibration -- run backtest.py")
    elif not r["cal_b"]:
        m = _FP.get("calibration_b_measured")
        p_(f"\n  calibration is OFF by measurement"
           + (f" (slope {m:.3f} measured; applying it made test loss worse)"
              if m else ""))
    return r


def pick(book, typed):
    """Resolve a typed name into the candidate dict report() wants."""
    cands = book.candidates(typed)
    if not cands:
        raise Unknown(typed, players.nearest(book.names, typed,
                                             book.prominence))
    top = dict(cands[0], typed=typed)
    # only call out runners-up that genuinely tie -- a shared surname.  Fuzzy
    # near-misses are noise and get the "read X as Y" line instead.
    top["alts"] = ([c["name"] for c in cands[1:4]]
                   if players.ambiguous(cands) else [])
    return top


# --------------------------------------------------------------- the prompt

_VS = re.compile(r"\s+(?:vs\.?|versus|v\.?|-{1,2}|/)\s+", re.I)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_line(text, surface=None, best_of=3, date=None):
    """'Sinner vs Alcaraz clay bo5' -> (a, b, how, surface, best_of, date).

    Conditions can appear anywhere and are stripped before the names are
    split, so "clay Sinner vs Alcaraz" and "Sinner vs Alcaraz bo5 clay" both
    work.  `how` is "sep" when an explicit vs / - / separated the names,
    "bare" when two lone words were split on the guess that they are two
    surnames, and "one" when only one name was found.  The caller checks a
    "bare" split really resolves before trusting it, because "del potro" and
    "Auger Aliassime" are also two lone words.
    """
    words, keep = text.split(), []
    for w in words:
        lw = w.lower().strip(".,")
        if lw in SURFACES:
            surface = SURFACES[lw]
        elif lw in ("bo3", "bo5", "best-of-3", "best-of-5"):
            best_of = int(lw[-1])
        elif lw in ("indoor", "indoors"):
            surface = surface or "Hard"
        elif _DATE.match(lw):
            date = lw
        else:
            keep.append(w)
    line = " ".join(keep).strip()
    if not line:
        return None, None, "one", surface, best_of, date

    m = _VS.split(line, maxsplit=1)
    if len(m) == 2 and m[0].strip() and m[1].strip():
        return m[0].strip(), m[1].strip(), "sep", surface, best_of, date
    # no separator: two bare surnames is the other thing people type
    toks = line.split()
    if len(toks) == 2:
        return toks[0], toks[1], "bare", surface, best_of, date
    return line, None, "one", surface, best_of, date


PROMPT_HELP = """
  Two players, any spelling -- surname, full name, initials, typos:
      Sinner vs Alcaraz              Djokovic Nadal          alcarez v sinner
  Add conditions anywhere on the line:
      Sinner vs Alcaraz clay bo5     Federer vs Nadal grass 2008-07-06
  Conditions:  hard | clay | grass | carpet    bo3 | bo5    YYYY-MM-DD
  Commands:
      surface clay      set the default surface (`surface off` to clear)
      bo5               set the default best-of
      date 2025-07-01   price as of a past date (`date today` to clear)
      at Cincinnati     price at that event: its venue's conditions, and
                        its matches so far (`at off`)
      round SF          the round being priced: F, SF, QF, R16..R128, RR
                        (group), Q1-Q4, BR, KO (`round off`; `at` another
                        event clears it).  A group match is priced without
                        its group's other results; a dated price needs the
                        exact round to bank the rounds before it
      entry a Q         A came through qualifying (Q, WC, LL, PR, SE, main;
                        `entry off` clears both) -- the feed says so from a
                        player's second match at an event, not the first
      find murray       list players matching a name
      who Ruud          why the model rates a player as it does
      ?                 this help          q        quit
"""


def prompt(book, surface=None, best_of=3, date=None, at=None, rnd=None):
    """Interactive loop.  `date` swaps the whole Book, since ratings as of a
    past date must be derived from matches before it."""
    print(f"\n{'=' * 64}")
    print(f"  Tennis pricing      {len(book.names):,} players, "
          f"rated as of {asof_date(book)}")
    print(f"{'=' * 64}")
    st = staleness(book)
    if st:
        print(f"  ! data stops {st[0]}; a price for today is {st[1]} days "
              f"stale")
    sq = supplement_staleness(book)
    if sq:
        print("  ! " + supplement_line(sq))
    print("  Type two players, e.g.  Sinner vs Alcaraz clay bo5")
    print("  ?  help    q  quit")

    entry = [None, None]
    rnd = normalise_round(rnd)
    # the event the round was given for.  Naming a different event clears
    # it; naming the event after the round (`round SF`, then `at Davis Cup
    # Finals`), or the same event again, keeps it.  Until 2026-12-12 every
    # `at` cleared it without a word, and the semi-final asked for was
    # priced as a group match
    rnd_at = at if rnd else None
    while True:
        bits = [s for s in (surface, f"bo{best_of}", date,
                            f"@{at}" if at else None,
                            f"round {rnd}" if rnd else None,
                            (f"entry {entry[0] or '-'}/{entry[1] or '-'}"
                             if any(entry) else None)) if s]
        try:
            line = input(f"\n[{' '.join(bits)}] > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        low = line.lower()
        if low in ("q", "quit", "exit", ":q"):
            return 0
        if low in ("?", "h", "help"):
            print(PROMPT_HELP)
            continue

        cmd, _, rest = line.partition(" ")
        cmd, rest = cmd.lower(), rest.strip()
        if cmd in ("at", "venue"):
            if rest.lower() in ("off", "none", ""):
                # the round stays, still for the event it was given for
                at = None
                print("  conditions off")
            else:
                import features as F
                # kept whatever its density: the event's matches so far
                # count as well as its weather (until 2026-12-12 a venue
                # with no density on file -- or no weather for the day --
                # was dropped, and with it the in-event update)
                d, why = resolve_conditions(rest, book.asof, live=book.live)
                print(f"  {why}")
                if rnd and rnd_at and F.event_key(rnd_at) != F.event_key(rest):
                    print(f"  round {rnd} cleared (it was for {rnd_at})")
                    rnd = None
                at = rest
                rnd_at = at if rnd else None
            continue
        if cmd == "round":
            if rest.lower() in ("off", "none", "auto", ""):
                rnd = None
                print("  round cleared")
                continue
            try:
                rnd = normalise_round(rest)
                rnd_at = at
            except ValueError as e:
                print(f"  {e}")
            continue
        if cmd == "entry":
            toks = rest.split()
            if not toks or toks[0].lower() in ("off", "none"):
                entry = [None, None]
                print("  entry cleared")
            elif len(toks) == 2 and toks[0].lower() in ("a", "b") and \
                    toks[1].upper() in ENTRY_CHOICES + ("MAIN",):
                code = toks[1].upper()
                entry["ab".index(toks[0].lower())] = ("main" if code == "MAIN"
                                                      else code)
            else:
                print("  entry a Q   |   entry b WC   |   entry off   "
                      "(codes: main Q WC LL PR SE)")
            continue
        if cmd == "surface":
            if rest.lower() in ("off", "none", "all"):
                surface = None
            elif rest.lower() in SURFACES:
                surface = SURFACES[rest.lower()]
            else:
                print("  surfaces: hard, clay, grass, carpet, off")
            continue
        if cmd in ("bo", "best-of") or low in ("bo3", "bo5"):
            n = rest or low[-1]
            best_of = 5 if str(n).endswith("5") else 3
            continue
        if cmd == "date":
            want = None if rest.lower() in ("today", "now", "off") else rest
            if want and not _DATE.match(want):
                print("  date YYYY-MM-DD, or `date today`")
                continue
            try:
                book, date = rebook(want), want
            except Exception as e:                          # noqa: BLE001
                print(f"  {e}")
                continue
            print(f"  ratings now as of {asof_date(book)}")
            continue
        if cmd in ("find", "list", "search") and rest:
            show_list(book, rest)
            continue
        if cmd in ("who", "weights", "p") and rest:
            try:
                c = pick(book, rest)
            except Unknown as e:
                print(f"  {e}")
                continue
            subprocess_weights(c["name"])
            continue

        qa, qb, how, surf, bo, dt_ = parse_line(line, surface, best_of, date)
        if dt_ != date:
            try:
                book, date = rebook(dt_), dt_
            except Exception as e:                          # noqa: BLE001
                print(f"  {e}")
                continue
        try:
            a, b = resolve_pair(book, qa, qb, how, " ".join(
                w for w in line.split() if w.lower() not in ("vs", "v")))
        except (Unknown, NeedTwo) as e:
            print(f"  {e}")
            continue
        if a["id"] == b["id"]:
            print(f"  both names resolved to {a['name']} -- "
                  "name the opponent differently")
            continue
        dens, dens_why = resolve_conditions(at, book.asof, live=book.live)
        report(book, a, b, surf, bo, dens=dens, dens_why=dens_why,
               tournament=at, entry=tuple(entry), rnd=rnd, log=True)


class NeedTwo(LookupError):
    """The line named one player, not two."""

    def __init__(self, name=None):
        super().__init__(name)
        self.name = name

    def __str__(self):
        who = f"that is one player, {self.name}" if self.name else \
            "need two players"
        return f"{who} -- add an opponent, e.g. `{self.name or 'Sinner'} vs Alcaraz`"


def resolve_pair(book, qa, qb, how, whole):
    """(a, b) candidate dicts, or raise Unknown / NeedTwo.

    A "bare" two-word split is a guess, and the competing reading is that the
    two words are one player.  Whichever matches more strongly wins, so
    "Sinner Alcaraz" is a matchup and "del potro" is a request for an
    opponent -- not a spelling lecture about a player who does exist.
    """
    if not qb:
        one = book.candidates(whole, limit=1)
        raise NeedTwo(one[0]["name"] if one else None)
    if how == "bare":
        one = book.candidates(whole, limit=1)
        halves = [book.candidates(q, limit=1) for q in (qa, qb)]
        # "del potro" is an exact surname; "del" and "potro" are weak guesses.
        # Whichever reading matches more strongly is the one that was meant.
        if one and one[0]["score"] >= players.SUBSTRING and (
                not all(halves) or
                one[0]["score"] >= min(h[0]["score"] for h in halves)):
            raise NeedTwo(one[0]["name"])
    return pick(book, qa), pick(book, qb)


def rebook(date):
    """Book as of a date, quietly, with a one-line note if it has to derive.

    build() is chatty by design when you run the fit deliberately; inside the
    prompt that scrolls the price you asked for off the screen.  But a silent
    four-second pause looks like a hang, so say what is happening -- when it
    happens: Book decides (a cached file can be stale, cache_signature), so
    the note goes to it rather than a guess from the file's existence here.
    """
    day = to_day(date.replace("-", "")) if date else None
    return Book(day, verbose=False,
                note=f"  deriving ratings as of {date or 'today'} "
                     f"(one-off, a few seconds) ...")


def subprocess_weights(name):
    import subprocess
    subprocess.call([sys.executable,
                     os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "weights.py"), name])


def show_list(book, query):
    hits = book.candidates(query, limit=20)
    if not hits:
        hits = players.nearest(book.names, query, book.prominence, limit=10)
        for h in hits:
            h["matches"] = book.form.get(h["id"], {}).get("matches", 0)
            h["pts"] = book.overall["den"].get(h["id"], 0.0)
        if hits:
            print(f"  nothing matched {query!r}; nearest:")
    if not hits:
        print(f"  nothing matched {query!r}")
        return
    print(f"  {'player':<28} {'matches':>8} {'recent pts':>11}   matched on")
    for h in hits:
        print(f"  {h['name']:<28} {h['matches']:>8,} {h['pts']:>11,.0f}   "
              f"{h['why']}")


# ------------------------------------------------------------------ CLI

def round_arg(text):
    """argparse type for --round (price.py and simulate.py): normalise_round,
    failing as a usage error (exit 2, with the accepted spellings) rather
    than a traceback or argparse's own message, which would hide the list."""
    try:
        return normalise_round(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def main():
    ap = argparse.ArgumentParser(
        description="Price a tennis matchup from pre-match variables.",
        epilog="With no players it opens an interactive prompt. "
               "Bare words like `clay` or `bo5` work as positional shorthand.")
    ap.add_argument("player_a", nargs="?")
    ap.add_argument("player_b", nargs="?")
    ap.add_argument("extra", nargs="*",
                    help="shorthand: clay/hard/grass/carpet, bo3/bo5, a date")
    ap.add_argument("--list", "--find", dest="list", metavar="NAME",
                    help="search players and exit")
    ap.add_argument("--variables", action="store_true",
                    help="show every accepted variable and its status")
    ap.add_argument("-i", "--interactive", action="store_true",
                    help="force the interactive prompt")
    ap.add_argument("--rebuild", action="store_true", help="re-derive weights")
    ap.add_argument("--raw", action="store_true",
                    help="skip the calibration layer")
    ap.add_argument("--no-curves", action="store_true",
                    help="skip the fitted residual curves (28-day workload, "
                         "home, age, form, prior residual, entry)")
    ap.add_argument("--surface", choices=["Hard", "Clay", "Grass", "Carpet"])
    ap.add_argument("--best-of", type=int, default=3, choices=[3, 5])
    ap.add_argument("--date", help="YYYY-MM-DD; uses only earlier matches")
    ap.add_argument("--at", metavar="TOURNAMENT",
                    help="the event (e.g. --at Cincinnati): its venue's "
                         "weather -> air density, and its matches so far "
                         "-> the in-event update (a dated price needs "
                         "--round for that)")
    ap.add_argument("--round", type=round_arg, metavar="ROUND",
                    help=f"the round being priced: {ROUND_HELP}. A group "
                         "match is priced without its group's other "
                         "results; a knockout one banks the event's "
                         "earlier rounds -- on a dated price only those "
                         "before this round, so it needs the exact one")
    ap.add_argument("--form-scale", type=float)
    ap.add_argument("--entry-a", choices=ENTRY_CHOICES,
                    help="how A got into the draw: main, Q, WC, LL, PR, SE "
                         "(the results feed has it from a player's second "
                         "match at an event, not the first)")
    ap.add_argument("--entry-b", choices=ENTRY_CHOICES)
    for f, t in (("indoor", str), ("temp-c", float), ("elevation-m", float),
                 ("humidity", float), ("wind-kph", float), ("roof-closed", str),
                 ("level", str), ("rest-days-a", float),
                 ("rest-days-b", float), ("minutes-a", float),
                 ("minutes-b", float)):
        ap.add_argument(f"--{f}", type=t)
    a = ap.parse_args()

    if a.variables:
        print(f"{'variable':<14} {'status':<9} effect")
        for k, (st, why) in VARIABLES.items():
            print(f"  {k:<12} {st:<9} {why}")
        return 0

    # Everything positional goes through the same forgiving parse the prompt
    # uses, so `price Sinner Alcaraz clay bo5`, `price "Sinner" "Alcaraz"`,
    # `price Djokovic vs Nadal` and `price Juan Martin del Potro vs Sinner`
    # all mean what they look like.  --surface / --best-of / --date still
    # work and are the defaults the shorthand overrides.
    surface, best_of, date = a.surface, a.best_of, a.date
    words, names = [w for w in [a.player_a, a.player_b] + list(a.extra) if w], []
    for w in words:
        lw = w.lower().strip(".,")
        if lw in SURFACES:
            surface = SURFACES[lw]
        elif lw in ("bo3", "bo5"):
            best_of = int(lw[-1])
        elif _DATE.match(lw):
            date = lw
        else:
            names.append(w)

    # Shell quoting already says where one name ends and the next begins, so
    # two arguments are two players even when either is multi-word.  Only when
    # that is not what was typed does the line get the prompt's guesswork.
    qa = qb = how = None
    whole = " ".join(names)
    sep = [i for i, w in enumerate(names)
           if w.lower() in ("vs", "vs.", "v", "v.", "versus", "-", "/")]
    if sep:
        i = sep[0]
        qa, qb, how = " ".join(names[:i]), " ".join(names[i + 1:]), "sep"
        whole = " ".join(names[:i] + names[i + 1:])
    elif len(names) == 2:
        qa, qb, how = names[0], names[1], "sep"
    elif len(names) == 1:
        qa, qb, how, surface, best_of, date = parse_line(
            names[0], surface, best_of, date)
    elif len(names) > 2:
        ap.error(f"could not tell which words are the two players in "
                 f"{whole!r} -- quote each name, or put `vs` between them "
                 "(and check any condition words: hard/clay/grass/carpet, "
                 "bo3/bo5, YYYY-MM-DD)")

    try:
        day = to_day(date.replace("-", "")) if date else None
    except Exception:                                       # noqa: BLE001
        ap.error(f"bad --date {date!r}; want YYYY-MM-DD")
    book = Book(day, rebuild=a.rebuild, verbose=True)

    if a.list:
        show_list(book, a.list)
        return 0

    if a.interactive or not names:
        return prompt(book, surface, best_of, date, a.at, a.round)

    try:
        pa, pb = resolve_pair(book, qa, qb, how, whole)
    except (Unknown, NeedTwo) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if pa["id"] == pb["id"]:
        print(f"error: both names resolved to {pa['name']}", file=sys.stderr)
        return 2

    recorded = [f"{k}={v}" for k, v in vars(a).items()
                if v is not None and k in RECORDED_KEYS]
    dens, dens_why = resolve_conditions(
        a.at, book.asof, a.temp_c, a.elevation_m, a.humidity,
        _truthy(a.indoor) or _truthy(a.roof_closed), live=book.live)
    report(book, pa, pb, surface, best_of, a.form_scale, dens=dens,
           dens_why=dens_why, tournament=a.at, use_curves=not a.no_curves,
           calibrate=not a.raw, recorded=recorded,
           entry=(a.entry_a, a.entry_b), rnd=a.round, log=True)
    return 0


def _gate():
    """python3 price.py --gate: the live in-event update, end to end.

    Knockout: the newest event with serve stats that has a knockout round,
    the two players with the most matches there, priced live two days after
    it started.  The update must fire, must price from ratings that stop
    before the event (no double count), and must give the identical answer
    with the clock moved 3 and 40 days forward -- the 2026-12-10 bug was a
    wall-clock test that switched it off from the second day after a
    refit, and on the public site for good.

    Group stage: the newest event with a round-robin stage, two of its group
    players, priced as a group match.  The update must NOT fire -- the
    walk-forward never banks a group into another group match, because a
    group has no usable order (features.group_match) -- and the price must
    still come from ratings that stop before the event.

    Dated knockout: the knockout event's last logged match, priced on a
    Book that is not live, at its own round.  Only the rounds before it
    may be banked -- until 2026-12-12 a date on or after the newest
    event's start counted as live, and banked the match being priced and
    every later round -- and no round, or KO, banks nothing.  A Book built
    for a date is never live, and never says the refresh is overdue.

    Dated all-RR: the newest event that codes every match RR (a Davis Cup
    tie), its last pair priced dated at QF, SF and F.  Nothing may be
    banked and none of its rows may reach the curve log, as the walk banks
    none (round_robin_only).

    Dated qualifying: the newest tour qualifying match with serve stats,
    priced dated the day before the draw and two days into it.  The
    ratings must stop before its qualifying, which load.qual_day fits at
    the event's start - 1.

    Older weights: the knockout event priced live from a Book whose ratings
    stop the day before it began, as weights.json does between update.py
    and the refit.  It must bank what the shipped Book banks, and the curve
    inputs must be the same whichever day the ratings stop on (the event's
    start anchors them, as in build()).

    Conditions: the newest outdoor event with weather on its first day.  A
    live price on ratings that stop the day before it began, and every
    price once it has, must take that day's density, the walk's
    (backtest.records); a dated price the day before must not see it.

    Rounds: the spellings normalise_round takes, and some it must refuse.

    Davis Cup: the unrated level's test (davis_cup) on spellings the event
    matcher resolves alike, and on every Davis Cup name in the log.  Cache
    signature: every match file a dated derivation reads is signed.
    """
    import features as F
    book = Book()
    if not book.live:
        print("  FAIL the shipped Book does not know it is live")
        return 1
    runs = defaultdict(list)
    for m in F.match_log():
        if m.has_stats:
            runs[m.tid].append(m)

    def newest(pred):
        ts = [t for t in runs if pred(runs[t])]
        return runs[max(ts, key=lambda t: (runs[t][0].tourney_date,
                                           len(runs[t])))] if ts else None

    def pair(ms):
        n = defaultdict(int)
        for m in ms:
            n[m.w_id] += 1
            n[m.l_id] += 1
        return sorted(n, key=lambda p: (-n[p], p))[:2]

    cases = []
    ko = newest(lambda ms: any(m.rnd != "RR" for m in ms))
    if ko:
        cases.append(("knockout", ko, pair(ko), None))
    gr = newest(lambda ms: any(m.rnd == "RR" for m in ms))
    if gr:
        rr = [m for m in gr if m.rnd == "RR"]
        cases.append(("group", gr, pair(rr), "RR"))
        if all(m.rnd == "RR" for m in gr):
            # an event that has logged only group matches: no round needed
            cases.append(("group, no round", gr, pair(rr), None))

    def run(ms, a, b, rnd):
        start = F._day(ms[0].tourney_date)
        ev, base, why = event_context(book, a, b, start + 2, ms[0].tname,
                                      rnd=rnd)
        return (sorted((k, round(v["d_serve"], 12), round(v["d_ret"], 12))
                       for k, v in (ev or {}).items()), base.asof, why)

    real = dt.date
    bad = 0
    for kind, ms, (a, b), rnd in cases:
        start = F._day(ms[0].tourney_date)
        where = f"{ms[0].tname} {ms[0].tourney_date[:4]}"
        who = f"{book.names.get(a, a)} v {book.names.get(b, b)}"
        try:
            ref = run(ms, a, b, rnd)
            for shift in (3, 40):
                class _Moved(real):
                    @classmethod
                    def today(cls, _s=shift):
                        t = real.today() + dt.timedelta(days=_s)
                        return cls(t.year, t.month, t.day)
                dt.date = _Moved
                if run(ms, a, b, rnd) != ref:
                    print(f"  FAIL the in-event update changes with the "
                          f"clock moved {shift} days ({where})")
                    bad += 1
        finally:
            dt.date = real
        if kind == "knockout" and not ref[0]:
            print(f"  FAIL no in-event update for {who} at {where} "
                  f"({ref[2] or 'nothing banked'})")
            bad += 1
        if kind != "knockout" and (ref[0] or ref[2] != "group stage"):
            print(f"  FAIL {kind} match {who} at {where}: the group was "
                  f"banked ({len(ref[0])} players shifted, why {ref[2]!r}); "
                  f"the walk-forward never does")
            bad += 1
        if ref[1] >= start:
            print(f"  FAIL {who} priced from ratings as of day {ref[1]}, "
                  f"which hold {where} (started day {start}): its matches "
                  f"would count twice")
            bad += 1
        print(f"  {kind:<16} {where}: {who}, {len(ref[0])} shifted, "
              f"ratings as of day {ref[1]} (event day {start}), same "
              f"answer with the clock +3 and +40 days")
    if ko:
        last = max(ko, key=lambda m: F.SEQ_ORDER.get(m.rnd, -1))
        a, b, rnd = last.w_id, last.l_id, last.rnd
        tname, start = ko[0].tname, F._day(ko[0].tourney_date)
        where = f"{tname} {ko[0].tourney_date[:4]}"
        who = f"{book.names.get(a, a)} v {book.names.get(b, b)}"
        cap = F.SEQ_ORDER.get(rnd, 9)
        rows = F.event_rows(tname, start + 2)
        want = {p: sum(1 for m in rows if p in (m.w_id, m.l_id)
                       and m.has_stats and F.SEQ_ORDER.get(m.rnd, 9) < cap)
                for p in (a, b)}
        dated = Book(weights=book.w)     # the shipped ratings, not live
        ev, base, why = event_context(dated, a, b, start + 2, tname, rnd=rnd)
        got = {p: (ev or {}).get(p, {}).get("matches", 0) for p in (a, b)}
        if got != want or base.asof >= start:
            print(f"  FAIL dated {rnd} {who} at {where}: banked {got}, want "
                  f"{want} (the rounds before {rnd}), ratings as of day "
                  f"{base.asof} (event day {start})")
            bad += 1
        for r in (None, "KO"):
            ev2, _b, why2 = event_context(dated, a, b, start + 2, tname, rnd=r)
            if ev2 or why2 != "historical":
                print(f"  FAIL dated {who} at {where} with round {r}: "
                      f"{len(ev2 or {})} shifted, why {why2!r} -- without "
                      f"the exact round nothing may be banked")
                bad += 1
        pre = book.before(start)         # Book(asof_day=start - 1)
        if pre.live or ratings_age(pre) is not None:
            print(f"  FAIL a Book dated day {pre.asof} counts as live")
            bad += 1
        print(f"  {'dated knockout':<16} {where}: {who} at {rnd}, banked "
              f"{got[a]}+{got[b]} (the rounds before it); no round or KO "
              f"banks none; a dated Book is not live")
    rro = newest(lambda ms: all(m.rnd == "RR" for m in ms))
    if rro:
        # a DATED knockout round at an event that codes every match RR (a
        # Davis Cup tie, the 2026 Davis Cup Finals): RR sorts before every
        # knockout round, so until 2026-12-12 its cap kept them all, the
        # rubber priced and every later one, in the bank and the curve log,
        # where the walk banks none (round_robin_only).  The dated knockout
        # case above is the Tour Finals, whose SF and F are coded, so it
        # could not see this
        m = rro[-1]
        a, b = m.w_id, m.l_id
        tname, start = rro[0].tname, F._day(rro[0].tourney_date)
        where = f"{tname} {rro[0].tourney_date[:4]}"
        who = f"{book.names.get(a, a)} v {book.names.get(b, b)}"
        dated = Book(weights=book.w)
        ids = {id(x) for x in F.event_rows(tname, start + 2)}
        wrong = []
        for r in ("QF", "SF", "F"):
            ev, _b, why = event_context(dated, a, b, start + 2, tname, rnd=r)
            log = workload_inputs(a, b, start + 2, tname, r, False, None)[0]
            kept = sum(1 for x in log if id(x) in ids)
            if ev or kept or why != "round robin only":
                wrong.append(f"{r}: {len(ev or {})} shifted, why {why!r}, "
                             f"{kept} of its rows in the curve log")
        if wrong:
            print(f"  FAIL dated knockout {who} at {where}, which codes every "
                  f"match RR: {'; '.join(wrong)} -- the walk banks none")
            bad += 1
        else:
            print(f"  {'dated all-RR':<16} {where}: {who} at QF, SF, F banks "
                  f"none and keeps none of its rows, as the walk")
    # a dated QUALIFYING price: load.qual_day fits an event's whole
    # qualifying at its start - 1, so the ratings a qualifying price reads
    # must stop before that day -- once the draw has logged (start + 2) and
    # before it has (start - 1) -- or they hold the match being priced
    from load import load as _load, qual_day, QUAL_ROUNDS
    qs = [m for m in _load(int(F._ymd(book.asof - 730)[:4]), None,
                           qual_chall=True)[0]
          if m.level != "C" and m.rnd in QUAL_ROUNDS and m.has_stats]
    if qs:
        q = max(qs, key=lambda m: (m.tourney_date, m.rnd))
        start = F._day(q.tourney_date)
        where = f"{q.tname} {q.tourney_date[:4]}"
        who = (f"{book.names.get(q.w_id, q.w_id)} d. "
               f"{book.names.get(q.l_id, q.l_id)}")
        dated = Book(weights=book.w)
        qbad = [(o, b.asof) for o in (-1, 2)
                for b in [event_context(dated, q.w_id, q.l_id, start + o,
                                        q.tname, rnd=q.rnd)[1]]
                if b.asof >= qual_day(q)]
        for o, asof in qbad:
            print(f"  FAIL dated {q.rnd} {who} at {where} (day {start}{o:+d})"
                  f": ratings as of day {asof} hold it (fitted at day "
                  f"{qual_day(q)})")
        bad += len(qbad)
        if not qbad:
            print(f"  {'dated qualifying':<16} {where}: {who} at {q.rnd}, "
                  f"ratings stop before its qualifying (day {qual_day(q)}), "
                  f"priced the day before the draw and two days into it")
    else:
        print("  dated qualifying: no tour qualifying with serve stats on "
              "file in the last two seasons, not checked")
    if ko:
        # weights.json OLDER than the event: update.py has logged it, the
        # refit has not run yet.  A live Book whose ratings stop the day
        # before it began must bank the same rounds, from the same ratings,
        # as the shipped Book -- until 2026-12-12 the event was invisible to
        # it, matches logged or not -- and the curve inputs must not move
        # with the Book's day at all: every window ends at the event's
        # start, as in build() (a mid-event refit used to move form_spw,
        # age, the rest and the layoff)
        a, b = pair(ko)
        tname, start = ko[0].tname, F._day(ko[0].tourney_date)
        where = f"{tname} {ko[0].tourney_date[:4]}"
        who = f"{book.names.get(a, a)} v {book.names.get(b, b)}"
        old = Book(weights=book.before(start).w)
        old.live = True       # standing in for a weights.json from before it
        ev, base, why = event_context(old, a, b, old.asof, tname)
        got = (sorted((k, round(v["d_serve"], 12), round(v["d_ret"], 12))
                      for k, v in (ev or {}).items()), base.asof, why)
        want = run(ko, a, b, None)
        if got != want or not got[0]:
            print(f"  FAIL {who} at {where} on ratings older than the event "
                  f"(day {old.asof}): {len(got[0])} shifted, ratings as of "
                  f"day {got[1]}, why {got[2]!r}; the shipped Book: "
                  f"{len(want[0])} shifted as of day {want[1]}")
            bad += 1
        # with no round, at the last round (the rounds before it stay in
        # the log) and at the first (none do: the start must come from
        # workload_inputs, which reads it before the cap)
        rnds = [None, max(ko, key=lambda m: F.SEQ_ORDER.get(m.rnd, -1)).rnd,
                min(ko, key=lambda m: F.SEQ_ORDER.get(m.rnd, 9)).rnd]
        days = (old.asof, start + 2, start + 7)
        lost = sorted({r or "no round" for r in rnds for d in days
                       if workload_inputs(a, b, d, tname, normalise_round(r),
                                          True, None)[2] != start})
        moved = []
        for r in rnds:
            inputs = {d: curve_adjustment(a, b, d, tname, rnd=r, live=True)[1]
                      for d in days}
            if len({repr(v) for v in inputs.values()}) > 1:
                moved.append(r or "no round")
        if lost:
            print(f"  FAIL workload_inputs does not hand live_workload the "
                  f"start of {where} (day {start}) at round "
                  f"{', '.join(lost)}")
            bad += 1
        if moved:
            print(f"  FAIL the curve inputs of {who} at {where} move with "
                  f"the ratings' day (round {', '.join(moved)}); every "
                  f"window must end at the event's start, day {start}")
            bad += 1
        if got == want and got[0] and not lost and not moved:
            print(f"  {'older weights':<16} {where}: {who} on ratings as of "
                  f"day {old.asof} (event day {start}): {len(got[0])} "
                  f"shifted, as the shipped Book; the event's start and the "
                  f"curve inputs the same from day "
                  f"{', '.join(map(str, days))} (round "
                  f"{', '.join(r or 'none' for r in rnds)})")
    # the weather, as the walk reads it: every match of an event at its
    # first day's density (backtest.records).  A live Book whose ratings
    # stop before the event -- weights.json between update.py and the
    # refit -- must see the event (resolve_conditions(live=)); until
    # 2026-12-12 it took the weather on the Book's own day
    import venues
    from weather import conditions as wx
    cond = None
    for date_, tname in sorted({(m.tourney_date, m.tname)
                                for m in F.match_log()}, reverse=True):
        v = venues.lookup(tname)
        c = wx(tname, date_) if v and not v[3] else None
        if c is not None:
            cond = (tname, date_, c["density_index"])
            break
    if cond:
        tname, date_, want = cond
        start = F._day(date_)
        where = f"{tname} {date_[:4]}"
        got = {}
        for live, offs in ((True, (-1, 0, 2)), (False, (0, 2))):
            for o in offs:
                got[f"{'live' if live else 'dated'} day {o:+d}"] = \
                    resolve_conditions(tname, start + o, live=live)[0]
        wrong = {k: v for k, v in got.items() if v != want}
        early = resolve_conditions(tname, start - 1)[1] or ""
        if wrong:
            print(f"  FAIL conditions at {where}: "
                  + ", ".join(f"{k} {v:+.4f}" for k, v in wrong.items())
                  + f"; the walk prices every match there at {want:+.4f}, "
                    f"its first day's (day {start})")
            bad += 1
        if "first day" in early:
            print(f"  FAIL a dated price at {where} the day before it began "
                  f"reads its first day's weather: {early}")
            bad += 1
        if not wrong and "first day" not in early:
            print(f"  {'conditions':<16} {where}: density {want:+.4f}, its "
                  f"first day's, live on ratings from the day before it and "
                  f"after, dated once it began; not dated the day before")
    else:
        print("  FAIL no outdoor event with weather on its first day")
        bad += 1
    rbad = 0
    for text, want in (("final", "F"), (" sf", "SF"), ("Semi-Final", "SF"),
                       ("quarter final", "QF"), ("Round Robin", "RR"),
                       ("group", "RR"), ("r16", "R16"), ("q2", "Q2"),
                       ("br", "BR"), ("ko", "KO"), ("", None), (None, None)):
        try:
            got = normalise_round(text)
        except ValueError as e:
            got = e
        if got != want:
            print(f"  FAIL round {text!r} reads as {got!r}, not {want!r}")
            rbad += 1
    for text in ("xyz", "R1", "semis", "9"):
        try:
            got = normalise_round(text)
        except ValueError:
            continue
        print(f"  FAIL round {text!r} was taken, as {got!r}")
        rbad += 1
    if not rbad:
        print(f"  {'rounds':<16} final, ' sf', quarter final, group, KO ... "
              f"read; xyz, R1 refused")
    bad += rbad
    # the Davis Cup unrated level, keyed on the name as the event matcher
    # reads it: until 2026-12-12 a spelling that found the event lost it
    dbad = [t for t, want in (
        ("Davis Cup Finals", True), ("Davis-Cup Finals", True),
        ("Davis  Cup Finals", True), ("davis cup finals", True),
        ("Davis\u00a0Cup WG2 R1: UKR vs CYP", True),
        ("DavisCup WG2 R1: UKR vs CYP", True), ("Laver Cup", False),
        ("Paris Masters", False), ("", False), (None, False))
        if davis_cup(t) != want]
    # and every name the log spells the archive's way keeps it (the walk's)
    dbad += sorted({m.tname for m in F.match_log()
                    if m.tname.strip().lower().startswith("davis cup")
                    and not davis_cup(m.tname)})[:3]
    if dbad:
        print(f"  FAIL davis_cup() reads {dbad!r} the wrong way: the unrated "
              f"level would differ from the event the name resolves to")
        bad += 1
    else:
        print(f"  {'Davis Cup':<16} the unrated level keyed on the name as the "
              f"event matcher reads it (Davis-Cup, DavisCup, a doubled space)")
    # every match file a dated derivation reads is signed (cache_signature):
    # until 2026-12-12 the qualifying/Challenger reconstruction was not, so
    # a cached derivation outlived a change to it alone
    import glob
    from load import DATA_DIR, MANUAL, MANUAL_QC
    sig = cache_signature()
    signed = {e[0] for e in sig["data"]}
    if sig.get("supplement") is not None:
        signed.add(os.path.basename(MANUAL_QC))
    need = {os.path.basename(p) for p in
            glob.glob(os.path.join(DATA_DIR, "atp_matches_*.csv"))
            + [MANUAL, MANUAL_QC] if os.path.exists(p)}
    if need - signed:
        print(f"  FAIL cache_signature does not sign "
              f"{sorted(need - signed)[:5]}: a dated derivation reads them, "
              f"and would outlive a change to them")
        bad += 1
    else:
        print(f"  {'cache signature':<16} signs all {len(need)} match files a "
              f"dated derivation reads, the qualifying/Challenger "
              f"reconstruction among them")
    if not cases:
        print("  FAIL no event with serve stats in the log")
        bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--gate"]:
        sys.exit(_gate())
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        sys.exit(130)
