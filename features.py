"""
Tier 2 -- workload, derived from the match log rather than fetched.

    python3 features.py             coverage + distributions
    python3 features.py Alcaraz     one player's recent workload

Nothing here needs a new source.  Every value is computed from matches
already loaded, which is the whole appeal: no scrape to break, no join to
get wrong.

WHAT tourney_date COSTS US, stated up front.  The archive dates a match by
when its TOURNAMENT started, not when it was played, so two players meeting
in a final and a first round carry the same date.  That makes some things
exact and others merely approximate, and they must not be mixed up:

  exact        matches and minutes played EARLIER IN THIS EVENT.  Round
               order gives the sequence with certainty -- a quarter-final
               is always after a round of 16.
  approximate  days since the previous event.  Measured start-to-start, so
               it is right to within the length of a tournament.  Useful for
               "came straight off a Masters" vs "took three weeks off";
               useless for "played a 4-hour match yesterday".

So the within-event quantities are the ones to trust, and they are also the
ones fatigue arguments actually turn on.

Every value defaults to a neutral 0 for a player with no history, and
nothing here changes a price on its own -- backtest.py fits a weight for it
first, exactly as it did for style and h2h (both of which fitted to zero).
"""

import math
import re
import sys

from venues import distance_km
from collections import defaultdict
from load import incomplete

# Round order within an event.  RR/BR are round-robin and bronze matches,
# which do not sit in the knockout sequence; they are treated as first.
ROUND_ORDER = {"RR": 0, "BR": 0, "R128": 1, "R64": 2, "R32": 3, "R16": 4,
               "QF": 5, "SF": 6, "F": 7}
# The order matches are PLAYED in, for walking an event forward.  The same
# as ROUND_ORDER (which is also a fitted feature, round_order, and stays as
# it is) except that a bronze-medal match is played after both semi-finals.
# Until 2026-12-10 it sorted first, so the Olympics banked the bronze match
# before the first round and every earlier row of both bronze players
# carried its result (2016 Rio: an R64 row read one match already played).
SEQ_ORDER = {**ROUND_ORDER, "BR": 6.5}
# entry codes, as integers so the curve harness can bucket them
ENTRY = {"": 0, "Q": 1, "WC": 2, "LL": 3, "PR": 4, "SE": 5}


_DAYS = {}


def _ymd(day):
    """YYYYMMDD from days since 2000-01-01: _day's inverse."""
    import datetime as dt
    return (dt.date(2000, 1, 1) + dt.timedelta(days=day)).strftime("%Y%m%d")


def _day(yyyymmdd):
    """Days since 2000-01-01 from a YYYYMMDD string.

    Memoised: build() calls this inside every per-player history loop --
    four million times for a single season -- and there are only a couple
    of thousand distinct dates.  Parsing each call made the full-archive
    build with EXTRA_FEATURES take 48 minutes; cached it takes under two.
    """
    s = str(yyyymmdd)
    d = _DAYS.get(s)
    if d is None:
        import datetime as dt
        d = _DAYS[s] = (dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
                        - dt.date(2000, 1, 1)).days
    return d


def score_parts(score, winner_side):
    """(sets_won, sets_lost, games_won, games_lost) for one side of a match.

    A run is not just a count of wins: reaching a quarter-final in straight
    sets says something different about a player than scraping there in five,
    and it costs a different amount.  A match not played to a finish
    (load.incomplete: retirements, walkovers, defaults, abandoned) returns
    zeros rather than a guess -- until 2026-12-12 an abandoned ("ABD")
    match was counted as played.
    """
    if not score or incomplete(score):
        return 0, 0, 0, 0
    sw = sl = gw = gl = 0
    for tok in score.split():
        m = re.match(r"^(\d+)-(\d+)", tok)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if not winner_side:
            a, b = b, a
        gw += a
        gl += b
        sw += a > b
        sl += b > a
    return sw, sl, gw, gl


def key(tid, rnd, pid, opp):
    """The key of one player's row in build(): one per player per MATCH.

    Until 2026-12-10 it was (tid, round, player), which is one per player
    per ROUND -- and in a round-robin a player plays several 'RR' matches
    at one event.  Each later one overwrote the earlier, and the survivor
    was computed after the earlier ones had been banked, so 837 rows of
    Tour Finals, Davis Cup and United/ATP Cup carried their OWN result in
    event_gwp and event_sets_lost.  The curve layer read -0.00539 with the
    leak and -0.00396 without it.
    """
    return (tid, rnd, pid, opp)


def row(feats, m, pid):
    """build()'s row for this player in this match, or {}."""
    opp = m.l_id if pid == m.w_id else m.w_id
    return feats.get(key(m.tid, m.rnd, pid, opp), {})


# Qualifying and Challenger matches, for the workload COUNTS only.  build()
# is fed the main tour and live_workload the main-tour match log, so until
# 2026-12-12 matches_28d, days_rest and comeback never saw a qualifying or
# Challenger match: a player coming off two Challengers read as cold (the
# curve's coldest bucket) and as back from a layoff.  They now count, dated
# d-28..d-1 for an event starting on day d -- so the event's OWN qualifying,
# which the archive dates as the event (d), counts in neither path.  Paired
# on 23,085 identical matches of the 2026-12-12 cache (the restored data,
# Challenger quarter-finals counted), each side's six curves refitted on
# rolling folds: -0.00092 nats against the main-tour count (t 3.95,
# event-week clustered 3.92; halves -0.00107 / -0.00077 at t 3.27 / 2.32;
# -0.00202 on matches with a Q or LL entrant, t 3.23).  First measured on
# 22,994 matches before the data restore, with the quarter-finals dropped:
# -0.00095 (t 4.1; halves t 3.3 / 2.5; -0.00210 with a Q or LL entrant;
# 4 folds of 4).  Counting the event's own qualifying as
# well (d-28..d) adds only -0.00020, t 1.8, first half alone (rule 32), and
# a live price made before the start cannot see it.
#
# Challenger QUALIFYING is left out.  The archive's coverage of it swings
# sevenfold between seasons (687 rows in 2015, 4,110 in 2016, 905 in 2019,
# ~4,000 a season since 2022), so a count that includes it means different
# things in different years, and it carries none of the gain: leaving it out
# is -0.00002 (t 0.4).  Tour-level qualifying and Challenger main draws
# count.  Qualifying is the round codes in load.QUAL_ROUNDS (Q1-Q4), the
# one list tools/ta/build.py and emit.py read too.  Until 2026-12-12 the
# test was a "Q" prefix, which also took every Challenger QUARTER-FINAL out
# (10,449 of the 83,762 Challenger main-draw rows since 2011; 6,886 of the
# 66,832 build() player-rows on the 2015+ match log read a different
# matches_28d); the first measurement above was made with that, the
# restated one without it.
#
# These matches join nothing else -- not the run at this event, not
# form_spw, not the injury marks -- and build() and live_workload read them
# from this one table, through qc_count / qc_last (rule 19).
QC_Y0 = 2011            # first season read; every row the curves score is 2015+
_QC = {}                # pid -> sorted days of their counted Q/C matches
_QC_EV = {}             # pid -> aligned with _QC: the event of a tour-level
                        # qualifying row, "" for a Challenger
_QC_LOADED = False      # an empty table (main-tour files only) is loaded too


def qc_days():
    """pid -> sorted days of that player's qualifying and Challenger
    matches, Challenger qualifying left out, loaded once per process from
    load(qual_chall=True) -- the archive's files and whatever results
    supplement load() merges into them, so live counts are only as fresh as
    those rows."""
    global _QC_LOADED
    if not _QC_LOADED:
        from load import load, QUAL_ROUNDS
        per = {}
        for m in load(QC_Y0, None, qual_chall=True)[0]:
            # the qualifying round codes, never a "Q" prefix: a Challenger
            # QF is main draw and counts
            if m.level == "C" and m.rnd in QUAL_ROUNDS:
                continue
            # a tour-level qualifying row is dated, and named, as its event
            # (qc_event_start reads the event's start off it)
            ev = m.tname if m.level != "C" else ""
            d = _day(m.tourney_date)
            per.setdefault(m.w_id, []).append((d, ev))
            per.setdefault(m.l_id, []).append((d, ev))
        days, evs = {}, {}
        for pid, v in per.items():
            v.sort()
            days[pid] = [d for d, _ev in v]
            evs[pid] = [ev for _d, ev in v]
        # filled before the flag is set, so a second thread never reads a
        # half-built table (it builds its own instead)
        _QC_EV.update(evs)
        _QC.update(days)
        _QC_LOADED = True
    return _QC


def qc_count(pid, lo, hi):
    """Qualifying/Challenger matches this player played dated lo..hi."""
    from bisect import bisect_left, bisect_right
    v = qc_days().get(pid)
    return (bisect_right(v, hi) - bisect_left(v, lo)) if v else 0


def qc_last(pid, hi):
    """The day of their latest qualifying/Challenger match dated on or
    before hi, or None."""
    from bisect import bisect_right
    v = qc_days().get(pid)
    i = bisect_right(v, hi) if v else 0
    return v[i - 1] if i else None


def qc_event_start(pid, tournament, asof_day, live=False):
    """The start day of the edition of `tournament` that began in the 21
    days up to asof_day (event_rows' window), read off this player's own
    qualifying there -- the archive dates qualifying as its event -- or
    None if he played none.  Only tour-level qualifying is read: a
    Challenger can share a tour event's venue key ("Lyon CH", "Lyon").

    `live` (event_rows' flag): an edition that started up to 21 days AFTER
    asof_day counts too -- a live Book's asof_day is weights.json's day,
    which can predate the event while his qualifying there is on file
    (update.py run, the refit not yet).  Until 2026-12-12 it did not, so a
    qualifier's or lucky loser's live opening round fell back to asof_day
    and his matches_28d, form_spw, rest and layoff were cut on windows
    build() never uses (24 of 803 such rows since 2025 at start - 1, 505 at
    start - 7).  Bounded, unlike event_rows, because this table is never cut
    at a price's day the way a live log is: on history it holds the next
    edition's qualifying too."""
    from bisect import bisect_left, bisect_right
    v = qc_days().get(pid)
    ev = _QC_EV.get(pid)
    if not v or not ev or len(ev) != len(v) or not tournament:
        return None
    k = event_key(tournament)
    for i in range(bisect_right(v, asof_day + (21 if live else 0)) - 1,
                   bisect_left(v, asof_day - 21) - 1, -1):
        if ev[i] and event_key(ev[i]) == k:
            return v[i]
    return None


def build(matches):
    """{key(tourney_id, round, player_id, opponent_id): workload} for
    every match -- two rows per match, see key().

    workload keys:
      event_matches   matches this player already played at this event  (exact)
      event_minutes   minutes already played at this event              (exact)
      event_sets_lost sets dropped so far at this event                 (exact)
      event_gwp       share of games won so far at this event           (exact)
      event_5setters  matches here that went the distance               (exact)
      days_rest       days since the previous event started, qualifying
                      and Challengers included (qc_days)       (approximate)
                      -- this event's own qualifying is not "previous"
      matches_28d     matches in the 28 days before this event: main
                      tour, plus qualifying and Challenger matches dated
                      d-28..d-1 (qc_days), so not this event's own
                      qualifying, which is dated d               (approximate)
      home            playing in their own country, or None         (exact)
      round_order     0 (RR) to 8 (final)                          (exact)
      wins_to_title   matches still to win for the title           (exact)
      draw_size       32, 64, 128 ...                              (exact)
      age             years, back-filled by arithmetic when blank   (exact)
      form_spw        28d serve level minus their own 365d level    (exact)
      bp_form         180d break points saved minus their own 730d  (exact)
      event_opp_rank  mean log10 rank of opponents beaten here      (exact)
      vs_quality      their own slope on opponent calibre, applied  (derived)
      opp_log_rank    this opponent's log10 rank                    (exact)
      opp_faced_mean  mean calibre their own rating was built on    (derived)
      home_km         km from their country to this venue, own = 0  (approximate)

    The dominance terms exist to separate two things that both rise with
    wins: INFORMATION (this player is better than rated) and FATIGUE (this
    player is tired).  Counting wins alone confounds them.
    """
    # order every match, then walk each player's career forward
    seq = sorted(matches, key=lambda m: (m.tourney_date,
                                         SEQ_ORDER.get(m.rnd, 9)))
    xbar, tour_b = _quality_gradient(seq) if EXTRA_FEATURES else (1.651, 0.0)
    per = defaultdict(list)     # player -> [(date, tid, rnd, mins, parts)]
    out = {}
    for m in seq:
        for pid in (m.w_id, m.l_id):
            hist = per[pid]
            if m.rnd == "RR":
                # A round-robin stage has no usable order: every match
                # shares the event's start date and round, the archive's
                # match_num runs by player rather than by day (2025 Tour
                # Finals: 374-376 are Sinner's three), and the
                # reconstruction has none.  So a group match sees nothing
                # of its own group's other matches -- any of them may have
                # been played after it.  Knockout rounds after the group
                # (SF, F) see all of it, which is correct.
                hist = [h for h in hist if not (h[1] == m.tid
                                                and h[2] == "RR")]
            d = _day(m.tourney_date)
            my_rank = m.w_rank if pid == m.w_id else m.l_rank
            my_opp_rank = m.l_rank if pid == m.w_id else m.w_rank
            here = [h for h in hist if h[1] == m.tid]
            ev_matches = len(here)
            ev_minutes = sum(h[3] or 0 for h in here)
            sets_lost = sum(h[4][1] for h in here)
            gw = sum(h[4][2] for h in here)
            gl = sum(h[4][3] for h in here)
            fives = sum(1 for h in here if h[4][0] + h[4][1] >= 5)
            prev = [h for h in hist if h[1] != m.tid]
            # the last match before this event at ANY level, and the count
            # in the 28 days before it: qualifying and Challenger matches
            # (qc_days) dated d-28..d-1, which leaves out this event's own
            # qualifying -- the archive dates it d, and a live price made
            # before the start cannot see it (live_workload does the same)
            last = _day(prev[-1][0]) if prev else None
            ql = qc_last(pid, d - 1)
            if ql is not None and (last is None or ql > last):
                last = ql
            days_rest = (d - last) if last is not None else None
            m28 = (sum(1 for h in prev if 0 <= d - _day(h[0]) <= 28)
                   + qc_count(pid, d - 28, d - 1))
            # injury history: retirements and withdrawals in the recent past,
            # and whether this is a first match back from a long absence
            ret90 = sum(1 for h in hist
                        if 0 <= d - _day(h[0]) <= 90 and h[5][0])
            wo90 = sum(1 for h in hist
                       if 0 <= d - _day(h[0]) <= 90 and h[5][1])
            layoff = days_rest if days_rest is not None else 0
            # travel and conditions CHANGE between events -- a flight
            # across eight time zones or a jump from sea level to altitude
            # is a burden the ratings cannot see, and both fall out of the
            # venue table for nothing
            prev_ev = prev[-1] if prev else None
            travel = elev_ch = None
            surf_switch = 0
            if prev_ev is not None and ev_matches == 0:
                va = _venue(prev_ev[6])
                vb = _venue(m.tname)
                if va and vb:
                    travel = distance_km((va[0], va[1]), (vb[0], vb[1]))
                    elev_ch = vb[2] - va[2]
                surf_switch = 1 if (prev_ev[7] and m.surface
                                    and prev_ev[7] != m.surface) else 0
            win = pid == m.w_id
            my_entry = m.w_entry if win else m.l_entry
            my_seed = m.w_seed if win else m.l_seed
            opp_hand = m.l_hand if win else m.w_hand
            out[key(m.tid, m.rnd, pid, m.l_id if win else m.w_id)] = {
                # How the player got into the draw (ENTRY codes) and whether
                # they were seeded.  A protected ranking is the archive's
                # one explicit injury mark; a qualifier arrives with three
                # wins banked; a wild card is usually a weak local.  None of
                # this was ever read before 2026-09-11.
                "entry": ENTRY.get(my_entry or "", 6),
                "seeded": 1 if my_seed else 0,
                # the player's OWN ranking, as a residual: rank is a
                # results-based aggregate over 52 weeks, and "already inside
                # the ratings" had been asserted, never measured
                "log_rank": math.log10(my_rank) if my_rank else None,
                "rank_gap": ((math.log10(my_rank) - math.log10(my_opp_rank))
                             if (my_rank and my_opp_rank) else None),
                # facing a left-hander: the lefty's own edge is in their
                # rating; whether opponents under-perform against it beyond
                # that is a separate, per-player question
                "opp_lefty": (1 if opp_hand == "L" else
                              0 if opp_hand == "R" else None),
                # Round, three ways, because the label alone is ambiguous.
                # Both players share all three, so they cancel exactly in the
                # antisymmetric price adjustment -- these exist to be tested
                # as CONFIDENCE inputs and as interaction terms.
                "round_order": ROUND_ORDER.get(m.rnd, 9),
                "wins_to_title": _wins_to_title(m.rnd),
                "draw_size": m.draw_size,
                "age": (m.w_age if pid == m.w_id else m.l_age),
                "form_spw": _form_spw(hist, d),
                # rejected covariates, kept measurable but not paid for on
                # every build -- see EXTRA_FEATURES
                "bp_form": _bp_form(hist, d) if EXTRA_FEATURES else None,
                "event_opp_rank": _opp_rank(here) if EXTRA_FEATURES else None,
                # controls: is `age` really age, or is it thin data wearing
                # an age mask?  A 19-year-old has few service points, so the
                # rating shrinks him toward the tour mean -- and tour-level
                # 19-year-olds are better than the tour mean.
                "vs_quality": (_vs_quality(hist, d, my_opp_rank, xbar, tour_b)
                               if EXTRA_FEATURES else None),
                "opp_log_rank": (math.log10(my_opp_rank)
                                 if my_opp_rank else None),
                "opp_faced_mean": (_opp_faced_mean(hist, d)
                                   if EXTRA_FEATURES else None),
                "career_matches": len(hist),
                "career_pts": (_decayed_pts(hist, d)
                               if EXTRA_FEATURES else None),
                # trend measured directly rather than proxied by age; both
                # real alone, both hurt the set once `age` is in it
                "rank_change": (_rank_change(hist, d, my_rank)
                                if EXTRA_FEATURES else None),
                "peak_gap": (_peak_gap(hist, my_rank)
                             if EXTRA_FEATURES else None),
                "travel_km": travel,
                "elev_change_m": elev_ch,
                "surface_switch": surf_switch,
                "ret_90d": ret90,
                "wo_90d": wo90,
                "comeback": 1 if (ev_matches == 0 and layoff >= 60) else 0,
                "layoff_days": layoff if ev_matches == 0 else 0,
                "event_matches": ev_matches,
                "event_minutes": ev_minutes,
                "event_sets_lost": sets_lost,
                "event_gwp": (gw / (gw + gl)) if (gw + gl) else None,
                "event_5setters": fives,
                "days_rest": days_rest,
                "matches_28d": m28,
                "home": home_flag(m, pid),
                "home_km": home_km(m, pid) if EXTRA_FEATURES else None,
            }
        # append AFTER computing, so a match never counts itself.  Index 8
        # is a dict rather than more positions: the tuple is already eight
        # long and read by index in five places.
        per[m.w_id].append((m.tourney_date, m.tid, m.rnd, m.minutes,
                            score_parts(m.score, True),
                            injury_marks(m, m.w_id), m.tname, m.surface,
                            {"svpt": m.w_svpt if m.has_stats else 0,
                             "swon": m.w_won if m.has_stats else 0,
                             "bps": m.w_bps, "bpf": m.w_bpf,
                             "opp_rank": m.l_rank, "my_rank": m.w_rank}))
        per[m.l_id].append((m.tourney_date, m.tid, m.rnd, m.minutes,
                            score_parts(m.score, False),
                            injury_marks(m, m.l_id), m.tname, m.surface,
                            {"svpt": m.l_svpt if m.has_stats else 0,
                             "swon": m.l_won if m.has_stats else 0,
                             "bps": m.l_bps, "bpf": m.l_bpf,
                             "opp_rank": m.w_rank, "my_rank": m.l_rank}))
    return out


# Injury leaves fingerprints in the match log even though no column names
# it.  In Sackmann data the LOSER is the one who retired or withdrew, so
# "RET" and "W/O" identify a hurt player precisely, not just an odd result.
# Opponent-calibre features are OFF by default.  They were built, measured
# and rejected (see below), and the per-player regression inside
# _vs_quality costs 33 seconds of the 42 that build() would otherwise take
# -- a 4.6x slowdown on every cache rebuild and on the app's start-up, paid
# for a covariate that measures to nothing.  They stay in the file so the
# next person can re-measure rather than rebuild; tools/curves.py switches
# them on when it builds the residual cache.
EXTRA_FEATURES = False

QUALITY_HALF_LIFE = 1095.0   # a stable trait, like surface: long memory
# Rule 6: derived from MEASURED split-half reliability, not chosen.  The
# per-player slope was split in half by match and the two halves correlated:
#
#     >=60 matches   r 0.127   full-sample reliability 0.226   -> K 205
#     >=100 matches  r 0.183                            0.309  -> K 224
#     >=250 matches  r 0.350                            0.519  -> K 232
#
# One K fits all three, which is the evidence that n/(n+K) is the right
# form and not just a convenient one.  Below about 40 matches the two halves
# are UNCORRELATED (r = -0.065): there is no trait there to shrink toward.
#
# The first version of this feature used K = 40 and a 20-match floor, and it
# hurt out of sample with a telltale shape -- both extreme buckets negative,
# the middle positive, which is what applying an over-confident estimate in
# either direction looks like.
QUALITY_SHRINK = 220.0
QUALITY_MIN_MATCHES = 50
_QGRAD = {}


def _quality_gradient(seq):
    """(mean log10 opponent rank, tour-wide slope of serve% on it).

    Everyone serves better against weaker opponents -- that is what the
    opponent adjustment in the ratings is for, and it is a POPULATION
    quantity. What this file is after is each player's DEVIATION from it,
    so the population gradient has to be measured and subtracted first.

    Two global constants, estimated over the whole era from ~60,000 rows.
    Same status as load.tour_avg, which is computed the same way and used
    everywhere: a nuisance parameter whose contribution to any one match is
    negligible, not a fitted per-player effect.
    """
    key = len(seq)
    if key in _QGRAD:
        return _QGRAD[key]
    xs = []
    for m in seq:
        if not m.has_stats:
            continue
        for svpt, swon, orank in ((m.w_svpt, m.w_won, m.l_rank),
                                  (m.l_svpt, m.l_won, m.w_rank)):
            if svpt and orank:
                xs.append((math.log10(orank), swon / svpt, svpt))
    if len(xs) < 500:
        _QGRAD[key] = (1.8, 0.0)
        return _QGRAD[key]
    wt = sum(w for _x, _y, w in xs)
    xbar = sum(x * w for x, _y, w in xs) / wt
    ybar = sum(y * w for _x, y, w in xs) / wt
    num = sum(w * (x - xbar) * (y - ybar) for x, y, w in xs)
    den = sum(w * (x - xbar) ** 2 for x, _y, w in xs)
    _QGRAD[key] = (xbar, num / den if den else 0.0)
    return _QGRAD[key]


def _vs_quality(hist, day, opp_rank_now, xbar, tour_b):
    """How much better than usual this player does against THIS calibre.

    The ratings adjust for the opponent additively: a player's edge is
    assumed to be the same shift whatever the opposition. That is an
    assumption, not a measurement, and it is the one thing the style
    interaction deliberately does not test -- it strips the opponent's
    level out on purpose and keeps only their shape.

    So: fit this player's own slope of serve rate on log opponent rank over
    their prior matches, subtract the tour-wide slope, shrink what is left,
    and multiply by how far this opponent sits from the average. Positive
    means the model is expected to under-rate them in this particular
    matchup.

    Returns None rather than 0 when the player has too little history to
    have a slope, so "no read" never enters the same bucket as "no effect".
    """
    if not opp_rank_now:
        return None
    pts = []
    for h in hist:
        x = h[8]
        gap = day - _day(h[0])
        if gap < 0 or not x["svpt"] or not x["opp_rank"]:
            continue
        w = x["svpt"] * 0.5 ** (gap / QUALITY_HALF_LIFE)
        pts.append((math.log10(x["opp_rank"]), x["swon"] / x["svpt"], w))
    if len(pts) < QUALITY_MIN_MATCHES:
        return None
    wt = sum(w for _x, _y, w in pts)
    mx = sum(x * w for x, _y, w in pts) / wt
    my = sum(y * w for _x, y, w in pts) / wt
    den = sum(w * (x - mx) ** 2 for x, _y, w in pts)
    if den <= 0:
        return None
    b = sum(w * (x - mx) * (y - my) for x, y, w in pts) / den
    # rule 4/6: a raw per-player slope is a coin flip dressed as an insight,
    # and how much of it survives is a measurement -- see QUALITY_SHRINK
    dev = (b - tour_b) * len(pts) / (len(pts) + QUALITY_SHRINK)
    return dev * (math.log10(opp_rank_now) - xbar)


def _opp_faced_mean(hist, day):
    """The average calibre this player's rating was actually built on.

    Distinct from vs_quality, and a different mechanism: that one asks
    whether a player is unusually good or bad against strong opposition,
    this one asks whether their rating is TRUSTWORTHY against one. A record
    assembled against qualifiers may be inflated in a way an additive
    opponent adjustment does not undo.
    """
    n = w = 0.0
    for h in hist:
        x = h[8]
        gap = day - _day(h[0])
        if gap < 0 or not x["svpt"] or not x["opp_rank"]:
            continue
        ww = x["svpt"] * 0.5 ** (gap / QUALITY_HALF_LIFE)
        n += math.log10(x["opp_rank"]) * ww
        w += ww
    return (n / w) if w > 0 else None


# How many more matches this player must win to take the title.  Independent
# of draw size, which ROUND_ORDER is not: "R32" is the opening round of a
# 32-draw and the third match of a 128-draw.  A final is a final everywhere.
_TO_TITLE = {"F": 1, "SF": 2, "QF": 3, "R16": 4, "R32": 5, "R64": 6,
             "R128": 7, "RR": 4, "BR": 1}


def _wins_to_title(rnd):
    return _TO_TITLE.get(rnd)


def _rate(hist, day, window, num, den, floor):
    """(numerator / denominator) over a trailing window, or None if thin."""
    n = q = 0
    for h in hist:
        if 0 <= day - _day(h[0]) <= window:
            x = h[8]
            if x[den]:
                n += x[num] or 0
                q += x[den]
    return (n / q) if q >= floor else None


def _form_spw(hist, day):
    """Recent serve level MINUS the player's own longer-run serve level.

    The ratings decay with a 270-day half-life, so they already lean recent.
    This asks whether the last 28 days say anything on top of that -- and it
    asks it in MARGIN (points won on serve), which is where this project has
    repeatedly found the signal, rather than in match COUNT, where
    matches_28d already sits.

    Measured against the player's own baseline rather than the tour's, so
    that a career-long weak server does not read as being out of form.
    Rule 8 in the other direction: a short window ON TOP OF a long one, not
    instead of it.
    """
    short = _rate(hist, day, 28, "swon", "svpt", 150)
    long_ = _rate(hist, day, 365, "swon", "svpt", 800)
    return None if (short is None or long_ is None) else short - long_


def _bp_form(hist, day):
    """Break points saved lately minus the player's own long-run rate.

    The only clutch measurement the file contains.  Break points are the
    points that decide games, and a point model treats every point as
    identical by construction -- so if clutch exists as anything other than
    noise, this is where it would show.  Break points are sparse, so the
    windows are wider than for serve.
    """
    short = _rate(hist, day, 180, "bps", "bpf", 30)
    long_ = _rate(hist, day, 730, "bps", "bpf", 120)
    return None if (short is None or long_ is None) else short - long_


HALF_LIFE = 270.0        # the same decay weights.py fits the ratings with


def _decayed_pts(hist, day):
    """Service points behind this player's rating, decayed as the rating is.

    This is the quantity that decides how hard weights.py shrinks a player
    toward the tour mean, so it is the right control for "thin data" -- not
    a raw career count, which would call a 34-year-old who stopped playing
    two years ago well-measured.
    """
    tot = 0.0
    for h in hist:
        gap = day - _day(h[0])
        if gap >= 0:
            tot += (h[8]["svpt"] or 0) * 0.5 ** (gap / HALF_LIFE)
    return tot


def _rank_change(hist, day, rank_now):
    """log10(rank now) - log10(rank about a year ago).  Negative = improving.

    Age is a proxy for trend: young players are rising and old ones are
    falling, on average.  This measures the trend itself, so if it carries
    the signal then `age` is the crude version of it and should give way.
    """
    if not rank_now:
        return None
    old = [h for h in hist if 300 <= day - _day(h[0]) <= 450
           and h[8]["opp_rank"] is not None]
    # the player's OWN rank a year ago is not stored on their row -- but a
    # rank one year back is recoverable from the rank recorded on their
    # matches then, which is exactly what `mine_rank` below carries
    mine = [h[8]["my_rank"] for h in hist
            if 300 <= day - _day(h[0]) <= 450 and h[8].get("my_rank")]
    if not mine:
        return None
    then = sum(mine) / len(mine)
    return math.log10(rank_now) - math.log10(then)


def _peak_gap(hist, rank_now):
    """log10(rank now) - log10(best rank ever).  How far off their peak.

    A player a long way below their own ceiling is declining or hurt, and
    the ratings -- a decaying average -- take months to catch up.
    """
    if not rank_now:
        return None
    best = [h[8]["my_rank"] for h in hist if h[8].get("my_rank")]
    if not best:
        return None
    return math.log10(rank_now) - math.log10(min(best))


def _live_form_spw(hist, day):
    """_form_spw for a player being priced today, from (date, (svpt, swon))."""
    def rate(window, floor):
        n = q = 0
        for date, (svpt, swon) in hist:
            if 0 <= day - _day(date) <= window and svpt:
                n += swon
                q += svpt
        return (n / q) if q >= floor else None
    short, long_ = rate(28, 150), rate(365, 800)
    return None if (short is None or long_ is None) else short - long_


def _opp_rank(here):
    """Mean log10 rank of the opponents already beaten at this event.

    event_gwp is the strongest curve here, and its blind spot is WHO the
    margin came against: 60% of games against two qualifiers is not 60%
    against the top ten.  Log scale because the gap between rank 1 and 20
    is not the gap between 200 and 220.
    """
    rs = [h[8]["opp_rank"] for h in here if h[8]["opp_rank"]]
    return (sum(math.log10(r) for r in rs) / len(rs)) if rs else None


_VCACHE = {}


def _venue(tname):
    """Cached venue lookup -- build() calls this ~60,000 times."""
    if tname not in _VCACHE:
        from venues import lookup
        _VCACHE[tname] = lookup(tname)
    return _VCACHE[tname]


_CCACHE = {}


def _country(tname, yyyymmdd=None):
    """Cached host nation for a tournament -- same call volume as _venue.
    The date picks the edition where the host changed (venues.EDITIONS)."""
    k = (tname, yyyymmdd)
    if k not in _CCACHE:
        from venues import country
        _CCACHE[k] = country(tname, yyyymmdd)
    return _CCACHE[k]


def home_km(m, pid):
    """How far this player is from home, in km, with own country = 0.

    The binary home flag says "at home or not"; this says how far away,
    which is the version that can see a Frenchman at Monte Carlo or an
    Argentine in Santiago.  Both are emitted -- which one carries the
    signal is a measurement, not a preference.
    """
    from venues import home_distance_km
    ioc = m.w_ioc if pid == m.w_id else m.l_ioc
    return home_distance_km(ioc, m.tname, m.tourney_date)


def home_flag(m, pid):
    """1 if this player is playing in their own country, 0 if not, None if
    it cannot be established.

    None matters.  A missing IOC and a venue with no country on file are
    both "did not look", and coding them 0 would put every unknown into the
    away bucket and dilute exactly the contrast being measured.  The
    season-ending finals are None by design -- they rotate.
    """
    host = _country(m.tname, m.tourney_date)
    if not host:
        return None
    ioc = m.w_ioc if pid == m.w_id else m.l_ioc
    return None if not ioc else int(ioc == host)


RETIRED = ("RET", "RETIRED")
WALKOVER = ("W/O", "WALKOVER", "DEF")


def injury_marks(m, pid):
    """(retired_here, walked_over_here) for this player in this match."""
    s = (m.score or "").upper()
    if m.l_id != pid:
        return False, False
    return (any(t in s for t in RETIRED),
            any(t in s for t in WALKOVER))


_LOG = None
_TRAITS = None


def _traits():
    """data/player_traits.json, written by tools/curves.py write: each
    player's mean walk-forward residual, shrunk (resid_prior and its
    variants), and their mean debiased conversion term (conv) -- the live
    form of the per-player curve inputs.  Missing file means no trait,
    never an error."""
    global _TRAITS
    if _TRAITS is None:
        import json
        import os
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data",
                         "player_traits.json")
        try:
            with open(p) as fh:
                _TRAITS = json.load(fh)
        except (OSError, ValueError):
            _TRAITS = {}
    return _TRAITS


def match_log(y0=2015, y1=None):
    """The match list, loaded once per process.

    Pricing needs the same workload the curves were fitted on, and that has
    to be recomputed from matches rather than stored, because it depends on
    the as-of date being asked about.
    """
    global _LOG
    if _LOG is None:
        from load import load
        _LOG = load(y0, y1)[0]
    return _LOG


def live_workload(pid, asof_day, tournament=None, matches=None, entry=None,
                  seeded=None, surface=None, rnd=None, live=None, start=None):
    """Workload for a player being priced TODAY, not inside a stored match.

    matches_28d needs only a date.  The dominance terms need to know which
    event the player is currently in, which is what `tournament` supplies --
    the same argument that already selects the venue's conditions.  Returns
    None for anything that cannot be established rather than a zero, so the
    caller can tell "no run yet" from "did not look".

    Every date window is anchored where build() anchors it, at the START of
    the event being priced: `start` when the caller knows it (price.
    workload_inputs reads it off the event's logged rows before the round
    cap drops them), else the start of the event's logged rows -- anyone's,
    not only this player's -- else, for an opening round with nothing of
    the event logged yet, his own qualifying there, which the archive dates
    as the event (qc_event_start), else asof_day or the player's last
    logged match day, whichever is later.
    Until 2026-12-12 form_spw, age, days_rest and the layoff were anchored
    at asof_day, which for a live price is weights.json's day, and
    matches_28d at the start only once this player had a match here: a
    refit in mid-event moved the curve inputs off the ones the curves were
    fitted and scored on (rule 19).  asof_day itself only says which
    edition of the event is running (event_rows).

    matches_28d, days_rest and the layoff count qualifying and Challenger
    matches too, dated d-28..d-1 for an event starting on day d, from the
    one table build() reads (qc_days) -- so not the event's own
    qualifying, which the archive dates d.

    `entry` / `seeded` are how the player got into THIS draw, supplied by
    the caller (a --entry flag, an app control), since a first-round
    qualifier is invisible to the log until he has played.  Without them
    they are read off the player's logged rows at this event, where a blank
    code is the main draw, as build() reads it (ENTRY); with no row there
    yet, None -- never guessed.  `surface` selects the surface-specific
    residual trait.

    `rnd` is the round being priced, when known.  A round-robin match sees
    none of its own group's other matches, exactly as build() and the
    walk-forward treat it (group_match); without a round, a match at an
    event that has logged only group matches so far is taken to be one.  A
    knockout round also says whether a player with no logged match here has
    played one already (round_says_played), which decides the layoff and
    `comeback`.

    `live`: the log holds only what has been played (event_rows), so an
    edition of the event that started after asof_day is the running one --
    weights.json older than the event.  Default: True when no log is passed
    (the log as it stands is a live read), else False.
    """
    if live is None:
        live = matches is None
    matches = matches if matches is not None else match_log()
    mine = [m for m in matches if pid in (m.w_id, m.l_id)]
    rows = (event_rows(tournament, asof_day, matches, live=live)
            if tournament else [])
    group = group_match(rnd, rows)
    # this player's rows at the event, before any group filtering: how they
    # got into the draw is the same in every one of them, so a group match
    # may read it off the group's other rows (it is not a result)
    at_event = [m for m in rows if pid in (m.w_id, m.l_id)]
    # THE day of this price, for every window below: build() anchors them
    # all at its row's date, the event's start (the archive dates every
    # round of an event alike)
    if start is None and rows:
        start = min(_day(m.tourney_date) for m in rows)
    # the event is logged (round_says_played) when the start comes from its
    # rows, or from the caller, who reads it off them
    logged = start is not None
    if start is None and tournament:
        # nothing of the event logged yet: a qualifier's own qualifying
        # there, which the archive dates as the event, still says when it
        # started, so his opening round is anchored where build() anchors it
        # -- live, also an edition that started after asof_day, as
        # event_rows(live=True) admits one
        start = qc_event_start(pid, tournament, asof_day, live=live)
    if start is not None:
        ref = start
    else:
        # nothing logged at the event: the price's own day, but never
        # before the player's last logged match -- the log can be newer
        # than weights.json (update.py run, the refit not yet), and ending
        # the windows before his last event would read his rest off the
        # one before it, a false comeback
        ref = max([asof_day] + [_day(m.tourney_date) for m in mine])
    out = {"matches_28d": 0, "event_gwp": None, "event_sets_lost": None,
           "event_matches": 0, "event_minutes": 0,
           "days_rest": None, "layoff_days": 0, "comeback": 0,
           "ioc": None, "home": None, "home_km": None,
           "age": None, "form_spw": None,
           # the player's own ranking off their most recent row (stale by
           # however long since they played; build() has it fresh), and
           # the residual traits from data/player_traits.json
           "log_rank": None, "rank_gap": None,
           "resid_prior": None, "bo5_resid_prior": None,
           "resid_365": None, "resid_surface": None, "conv": None,
           "entry": None, "seeded": None}
    tr = _traits().get(pid)
    if tr:
        out["conv"] = tr.get("conv")
        out["resid_prior"] = tr.get("resid_prior")
        out["bo5_resid_prior"] = tr.get("bo5_resid_prior")
        out["resid_365"] = tr.get("resid_365")
        if surface:
            out["resid_surface"] = (tr.get("surf") or {}).get(surface)
    if entry is not None:
        out["entry"] = ENTRY.get(str(entry).upper().replace("MAIN", ""), 6)
    if seeded is not None:
        out["seeded"] = 1 if seeded else 0

    # nationality is not in weights.json -- it comes off the player's own
    # most recent match, which is where every other live quantity here comes
    # from too.  Taking the LAST one matters: a handful of players changed
    # federation mid-career and the current one is the one that decides
    # whether they are at home.
    if mine:
        # the most recent match THAT CARRIES ONE.  Until 2026-12-12 the
        # tennisabstract rows had winner_ioc/loser_ioc blank -- all 847 of
        # 2026 -- so taking simply the latest match returned None for every
        # active player, the whole population being priced; a row can still
        # lack one (load.fill_iocs fills most).
        for m in sorted(mine, key=lambda m: m.tourney_date, reverse=True):
            ioc = m.w_ioc if m.w_id == pid else m.l_ioc
            if ioc:
                out["ioc"] = ioc
                break
        for m in sorted(mine, key=lambda m: m.tourney_date, reverse=True):
            rk = m.w_rank if m.w_id == pid else m.l_rank
            if rk:
                out["log_rank"] = math.log10(rk)
                break
    if group:
        # this group's other matches may have been played after this one;
        # build() drops them from the player's history (and so from
        # form_spw, the run and the layoff), so this does too
        rr_ids = {id(m) for m in rows if m.rnd == "RR"}
        mine = [m for m in mine if id(m) not in rr_ids]
    # Age, derived exactly as build() derives it so a live price and a
    # fitted residual mean the same thing.  build() reads it off the match
    # row; here there is no match row, so it comes off the shared birthday
    # -- not one row's age: load.fill_ages takes the MEDIAN implied birthday
    # over every row that carries an age, and reading a single row instead
    # would import that row's rounding.  The birthday needs no logged match:
    # until 2026-12-12 age was set only when the player had one, so a
    # debutant, and a group player whose only rows were the group's (the
    # 2026-12-10 group filter above), had none live and one in build().
    from load import birthdays
    b = birthdays().get(pid)
    if b is not None:
        out["age"] = (ref - b) / 365.25
    elif mine:
        last = max(mine, key=lambda m: m.tourney_date)
        a = last.w_age if last.w_id == pid else last.l_age
        if a is not None:
            out["age"] = a + (ref - _day(last.tourney_date)) / 365.25
    if mine:
        # recent serve level, over build()'s windows ending at the start
        hist = [(m.tourney_date,
                 (m.w_svpt, m.w_won) if m.w_id == pid else (m.l_svpt, m.l_won))
                for m in mine if m.has_stats]
        out["form_spw"] = _live_form_spw(hist, ref)

    if tournament and out["ioc"]:
        from venues import country as _host, home_distance_km
        # the edition, dated as build() dates it: the event's start -- ref,
        # the one anchor above (the caller's start, else the event's logged
        # rows, else his own qualifying there, else the price's own day) --
        # since a host can change by edition (venues.EDITIONS)
        ymd = _ymd(ref)
        host = _host(tournament, ymd)
        if host:
            out["home"] = int(out["ioc"] == host)
        out["home_km"] = home_distance_km(out["ioc"], tournament, ymd)

    ev_ids = {id(m) for m in rows}
    here = [m for m in mine if id(m) in ev_ids]

    # Layoff, derived exactly as build() derives it: days since the previous
    # OTHER event started, and a comeback is a player with no run here who
    # has been away 60+ days.  build() has always produced these; this
    # function did not, so every LIVE price scored `comeback` as 0 -- and
    # comeback is the heaviest term in the confidence band (weight 2, and a
    # measured +0.052 deficit against the closing line, roughly double).
    # A player returning from six months out was being reported as a price
    # you could trust.
    # everything that is not part of the current run counts as "before" --
    # matching on the event NAME alone would push a previous year's edition
    # of the same tournament out of the history and overstate the layoff --
    # up to the event's start: build() has nothing later, and a row dated
    # after it (another event, logged after weights.json's day) made the
    # rest negative
    here_ids = {id(m) for m in here}
    prev = [m for m in mine
            if id(m) not in here_ids and _day(m.tourney_date) <= ref]
    # matches_28d, days_rest and the layoff exactly as build() derives them,
    # anchored where build() anchors every row: at the START of this event
    # (ref, above).  Until 2026-11-11 matches_28d counted every match in the
    # 28 days before today, this event's included, so a player three rounds
    # into an event read as match-fit on a live price and as cold in the
    # residuals the matches_28d curve and the confidence band were fitted
    # on (rule 19, again).  Main-tour matches at OTHER events dated 0..28
    # days before it, and qualifying/Challenger matches from the one table
    # build() reads (qc_days) dated 1..28 days before it -- so this event's
    # own qualifying counts in neither path
    out["matches_28d"] = (sum(1 for m in prev
                              if 0 <= ref - _day(m.tourney_date) <= 28)
                          + qc_count(pid, ref - 28, ref - 1))
    days = [_day(m.tourney_date) for m in prev]
    ql = qc_last(pid, ref - 1)
    if ql is not None:
        days.append(ql)
    if days:
        out["days_rest"] = ref - max(days)
    # the event is logged when its start is known from its rows -- or from
    # the caller, who reads it off them: an opening-round price keeps none
    # of the event's rows in the log.  His own qualifying there dates the
    # event (qc_event_start) but says nothing of the main draw's rounds
    if not here and not (tournament and round_says_played(
            rnd, logged,
            lambda: prior_edition(tournament, ref, matches))):
        out["layoff_days"] = out["days_rest"] or 0
        out["comeback"] = 1 if out["layoff_days"] >= 60 else 0

    for m in at_event:
        # entry / seed off a row at this event that carries one
        won = m.w_id == pid
        code = m.w_entry if won else m.l_entry
        seed = m.w_seed if won else m.l_seed
        if out["entry"] is None and code:
            out["entry"] = ENTRY.get(code, 6)
        if out["seeded"] is None and seed:
            out["seeded"] = 1
    if out["entry"] is None and at_event:
        # rows here and none carries a code: a direct entrant, the main
        # draw, which is what build() reads a blank code as.  Until
        # 2026-12-12 this stayed None, so after a player's first match the
        # entry curve fell back to "unknown" for the 80% of the field that
        # entered directly, and a qualifier's edge over one was c(Q) where
        # the fit has c(Q) - c(main)
        out["entry"] = ENTRY[""]
    if not here:
        return out
    gw = gl = sl = mins = 0
    for m in here:
        won = m.w_id == pid
        s = score_parts(m.score, won)
        sl += s[1]
        gw += s[2]
        gl += s[3]
        mins += m.minutes or 0
    out["event_matches"] = len(here)
    out["event_minutes"] = mins
    out["event_sets_lost"] = sl
    out["event_gwp"] = (gw / (gw + gl)) if (gw + gl) else None
    return out


# the knockout rounds, in ROUND_ORDER
KO_ROUNDS = ("R128", "R64", "R32", "R16", "QF", "SF", "F")


def prior_edition(tournament, before_day, matches=None):
    """The logged rows of this event's latest edition that started more
    than 21 days before before_day (event_rows' window), or []."""
    key = event_key(tournament)
    matches = matches if matches is not None else match_log()
    eds = defaultdict(list)
    for m in matches:
        if event_key(m.tname) == key:
            d = _day(m.tourney_date)
            if d < before_day - 21:
                eds[d].append(m)
    return eds[max(eds)] if eds else []


def round_says_played(rnd, logged, prior=()):
    """Has a player with NO logged match at this event played one here
    already, going by the round being priced?

    build() sets comeback (and the layoff) only on a player's first match at
    an event.  Live, the log often lacks the running event -- the feed is
    weekly -- and until 2026-12-12 every round was then taken for the
    player's first: comeback fired in an R16 or a quarter-final, and the
    band dropped a level, for about 6% of the matches priced in an event
    week (FAIR -> LOW).

    When the event IS logged (`logged`: it has a row, this round's or an
    earlier one's), the log says who has played, as it does for build():
    never, here -- a player in it with no row had a bye.
    When it is not, the round decides, against the opening round of the
    event's previous edition (`prior`: its rows, or a callable returning
    them, read only when needed):
      - any knockout round after the opening one: played.  One round after
        it can be a seed's first match after a bye, but with a 60-day
        layoff behind them the players that deep had mostly won the opener
        (2024-26: 159 such R16 players at 28-draws, 31 seeds with a bye);
      - a knockout round after a group stage, or a bronze match: played;
      - a quarter-final or later with no edition on file: played (the
        smallest draw opens at R32, and a bye skips one round);
      - the opening round, no round, KO, RR or qualifying: not played.
    On 2016-26 knockout rows priced from a log lacking their event, live
    comeback disagrees with build() on 275 player-rows of 55,242 instead of
    2,213 (2024-26: 47 of 15,880 instead of 576).
    """
    if logged:
        return False
    r = str(rnd).strip().upper() if rnd else ""
    if r == "BR":
        return True
    if r not in KO_ROUNDS:
        return False
    prior = prior() if callable(prior) else prior
    if any(m.rnd == "RR" for m in prior):
        return True
    ko = [ROUND_ORDER[m.rnd] for m in prior if m.rnd in KO_ROUNDS]
    if not ko:
        return r in ("QF", "SF", "F")
    return ROUND_ORDER[r] > min(ko)


def event_rows(tournament, asof_day, matches=None, live=False):
    """Every logged match at this event (event_key) whose event started in
    the 21 days up to asof_day -- the event as it stands on that day.

    `live`: the log holds only what has been played, so an edition that
    started AFTER asof_day is the running one too.  A live Book's asof_day
    is weights.json's day, and between update.py and the refit the log can
    hold an event that started after it; until 2026-12-12 that event was
    invisible to the in-event update and to the curve inputs, its matches
    logged or not, with no word of it.  A dated price must leave `live`
    off: its log runs past its day."""
    if not tournament:
        return []
    key = event_key(tournament)
    matches = matches if matches is not None else match_log()
    return [m for m in matches if event_key(m.tname) == key
            and asof_day - 21 <= _day(m.tourney_date)
            and (live or _day(m.tourney_date) <= asof_day)]


def group_match(rnd, rows):
    """Is the match being priced a round-robin (group) match?

    The round says so when it is known.  Without one, an event that has
    logged only group matches so far is in its group stage.  It matters
    because a group has no usable order (build(), backtest.walk_forward):
    the harness prices every group match without the group's other results,
    and banks the whole group only from the first knockout match.  So a
    live price must too, or it applies an in-event shift and curve inputs
    nothing was ever measured with (rule 19).  The one case the rule gets
    wrong without a round is the first knockout match after a group stage
    (a Tour Finals semi-final): pass the round.
    """
    if rnd:
        return str(rnd).strip().upper() == "RR"
    return bool(rows) and all(m.rnd == "RR" for m in rows)


def norm_event(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


_EVENT_KEYS = {}


def event_key(name):
    """Which event a tournament name means -- THE matcher for "matches at
    this event", for typed names and logged ones alike.

    Venue-backed names resolve through venues.lookup_key, the matcher that
    already picks a tournament's weather and host country, so "Cincinnati"
    finds the log's "Cincinnati Masters" and "Paris" its "Paris Masters".
    Anything the venue table does not know (Davis Cup ties, Laver Cup)
    falls back to the exact normalised name.  Until 2026-12-10 the event run
    used only the exact name: `--at Cincinnati`, the CLI's own example, got
    the venue's weather and home flag and silently lost the event curves
    and the in-event update (rule 19).
    """
    k = _EVENT_KEYS.get(name)
    if k is None:
        from venues import lookup_key
        v = lookup_key(name) if name else None
        # a numbered edition is its own event: 2022 had "Adelaide 1" and
        # "Adelaide 2" in consecutive weeks, 2020 "Cologne 1" and "Cologne 2"
        ed = re.search(r"\s(\d)\s*$", name or "")
        k = _EVENT_KEYS[name] = (("venue", v, ed.group(1) if ed else "")
                                 if v else ("name", norm_event(name), ""))
    return k


def recent(matches, pid, limit=10):
    """That player's last few matches with the workload carried into each."""
    feats = build(matches)
    seq = sorted((m for m in matches if pid in (m.w_id, m.l_id)),
                 key=lambda m: (m.tourney_date, SEQ_ORDER.get(m.rnd, 9)))
    rows = []
    for m in seq[-limit:]:
        f = row(feats, m, pid)
        rows.append((m, f, m.w_id == pid))
    return rows


# ------------------------------------------------------------------- gate

def _gate_qc_table():
    """The qualifying/Challenger table (qc_days) holds what its rule says,
    player by player: every tour-level qualifying match and every
    Challenger MAIN-DRAW match -- a round in SEQ_ORDER, the quarter-final
    among them -- and no Challenger qualifying.

    The live-versus-build legs cannot see a wrong rule here: both paths
    read this one table.  Until 2026-12-12 the rule was a "Q" prefix,
    which also took every Challenger quarter-final out (10,449 rows since
    2011), and every gate passed.  This restates the rule by the draw's
    round codes rather than the qualifying ones, so a prefix test, or a
    Challenger round code the table does not expect, fails it.  Returns
    the number of failures (0 or 1)."""
    from collections import Counter
    from load import load
    want, kept, left = Counter(), Counter(), Counter()
    for m in load(QC_Y0, None, qual_chall=True)[0]:
        if m.level != "C" or m.rnd in SEQ_ORDER:
            want[m.w_id] += 1
            want[m.l_id] += 1
            if m.level == "C":
                kept[m.rnd] += 1
        else:
            left[m.rnd] += 1
    got = {pid: len(v) for pid, v in qc_days().items()}
    off = sorted(p for p in set(want) | set(got)
                 if want.get(p, 0) != got.get(p, 0))
    print(f"  qualifying/Challenger table: {sum(got.values()):,} "
          f"player-matches since {QC_Y0}; Challenger main draw counted "
          f"({', '.join(f'{r} {n:,}' for r, n in sorted(kept.items()))}), "
          f"its qualifying left out "
          f"({', '.join(f'{r} {n:,}' for r, n in sorted(left.items()))})")
    if off:
        print(f"  FAIL {len(off):,} players' qualifying/Challenger counts "
              f"are not the rule's (tour qualifying and the Challenger main "
              f"draw), e.g. "
              + ", ".join(f"{p}: {got.get(p, 0)} not {want.get(p, 0)}"
                          for p in off[:3]))
        return 1
    return 0


def _gate_opening_rounds(matches, feats, opener, per_group=40):
    """Opening rounds priced the way a live price sees them before the
    player's first match here: from the log of EARLIER events only.

    _gate's agreement check prices every row from the whole log at its
    event's start, so `here` is never empty there and live_workload's
    opening-round branch went unchecked.  On 2026-12-12 build() counted the
    event's own qualifying, which the archive dates as the event, and a
    live price made the day before could not see it: a qualifier read two
    or three matches colder live than in the fit, and this gate passed.
    Now:
      * on the start day every sampled opening round must agree with
        build() on matches_28d, days_rest and comeback;
      * a qualifier or lucky loser whose qualifying here is on file is
        anchored at the start by it (qc_event_start), so one and two days
        later the three must agree too;
      * the day before the start nothing anchors his window, so only his
        last match before the event is comparable, and it must be
        build()'s: the event's own qualifying counts in neither path;
      * a LIVE price a day and three days before the start -- weights.json
        older than the event, his qualifying here on file -- is anchored at
        the start all the same (qc_event_start's live flag), so
        matches_28d, form_spw, days_rest and comeback must be build()'s.
        Until 2026-12-12 it fell back to asof_day, and nothing here priced
        live.
    Rows are drawn evenly over the seasons the qualifying/Challenger table
    covers.  Returns the number of failures (0 or 1)."""
    from bisect import bisect_left, bisect_right
    qc_days()
    top = max((v[-1] for v in _QC.values() if v), default=None)
    if top is None:
        print("  opening rounds from earlier events: no qualifying/"
              "Challenger rows on file, not checked")
        return 0
    seq = sorted(matches, key=lambda m: (m.tourney_date,
                                         SEQ_ORDER.get(m.rnd, 9)))
    sdays = [_day(m.tourney_date) for m in seq]
    qual, other = [], []
    for m, d in zip(seq, sdays):
        if (d > top or m.rnd in ("RR", "BR")
                or ROUND_ORDER.get(m.rnd, 9) != opener.get(m.tid)):
            continue
        for pid, code in ((m.w_id, m.w_entry), (m.l_id, m.l_entry)):
            v, ev = _QC.get(pid) or [], _QC_EV.get(pid) or []
            # his own qualifying here, found by name and date -- not by
            # event_key, the matcher qc_event_start uses
            own = any(ev[i] == m.tname
                      for i in range(bisect_left(v, d), bisect_right(v, d)))
            (qual if code in ("Q", "LL") and own else other).append(
                (m, pid, d))

    def pick(xs):
        return xs[::max(1, len(xs) // per_group)][:per_group]

    qual, other = pick(qual), pick(other)
    checked, fails = 0, []
    for rows_, offs in ((qual, (-1, 0, 1, 2)), (other, (0,))):
        for m, pid, d in rows_:
            f = row(feats, m, pid)
            earlier = seq[:bisect_left(sdays, d)]
            for off in offs:
                lw = live_workload(pid, d + off, m.tname, earlier)
                checked += 1
                if off < 0:
                    got = (None if lw["days_rest"] is None
                           else d + off - lw["days_rest"])
                    want = (None if f["days_rest"] is None
                            else d - f["days_rest"])
                    ok = got == want
                else:
                    ok = all(lw[k] == f[k] for k in
                             ("matches_28d", "days_rest", "comeback"))
                if not ok:
                    fails.append((m.tourney_date, m.tname, m.rnd, pid, off,
                                  {k: (f[k], lw[k]) for k in
                                   ("matches_28d", "days_rest", "comeback")}))
            if rows_ is not qual:
                continue
            # live, on weights.json older than the event: his qualifying
            # here anchors the windows at the start, as build() does
            ks = ("matches_28d", "form_spw", "days_rest", "comeback")
            for off in (-1, -3):
                lw = live_workload(pid, d + off, m.tname, earlier,
                                   rnd=m.rnd, live=True)
                checked += 1
                if not all((f[k] is None) == (lw[k] is None)
                           and (f[k] is None or abs(f[k] - lw[k]) < 1e-9)
                           for k in ks):
                    fails.append((m.tourney_date, m.tname, m.rnd, pid,
                                  f"live {off:+d}",
                                  {k: (f[k], lw[k]) for k in ks}))
    print(f"  opening rounds priced from earlier events only, live vs build: "
          f"{checked - len(fails):,}/{checked:,} agree "
          f"({len(qual)} qualifiers/lucky losers at the start -1/0/+1/+2 "
          f"days and live at -1/-3, {len(other)} others at the start)")
    if fails:
        for x in fails[:5]:
            print(f"    {x}")
        print(f"  FAIL {len(fails)} opening-round disagreements")
        return 1
    return 0


def _gate(matches):
    """Sanity properties any correct derivation must satisfy."""
    feats = build(matches)
    bad = 0
    # A "first round" is whichever round an event actually opens with: a
    # 128-draw opens at R128, a 32-draw at R32, and in a 128-draw the R64 is
    # a SECOND match, so players there rightly have one behind them.
    opener = {}
    # one row per player per match: anything else means two different
    # matches share a key and one overwrote the other (the round-robin
    # leak).  The archive repeats two Davis Cup rubbers verbatim (2024
    # AUT-TUR, 2025 ESA-ROU); a repeated row is one match, not two.
    distinct = len({(m.tid, m.rnd, m.w_id, m.l_id) for m in matches})
    if len(feats) != 2 * distinct:
        print(f"  FAIL {len(feats):,} workload rows for {distinct:,} "
              f"distinct matches -- expected exactly two per match")
        bad += 1
    for tid, rnd, _pid, _opp in feats:
        if rnd == "BR":
            # a bronze match is played after the semi-finals; counting it
            # as round 0 made the Olympics' opener 0, and the check below
            # skipped them.  (An event with a group stage keeps RR as its
            # opener, so its knockout rows, which rightly have the group
            # behind them, are not checked.)
            continue
        o = ROUND_ORDER.get(rnd, 9)
        if tid not in opener or o < opener[tid]:
            opener[tid] = o
    # Round-robin and bronze matches are excluded: they are not a knockout
    # round at all, so a player plays SEVERAL of them at one event and having
    # earlier matches there is correct.  Davis Cup ties and the Tour Finals
    # groups are the bulk of them.
    firsts = [(k, v) for k, v in feats.items()
              if k[1] not in ("RR", "BR")
              and ROUND_ORDER.get(k[1], 9) == opener.get(k[0])]
    off = [k for k, v in firsts if v["event_matches"] > 0]
    if off:
        print(f"  FAIL {len(off)} opening-round rows claim earlier "
              f"matches at the same event")
        bad += 1
    # a final must have prior matches at the same event
    finals = [(k, v) for k, v in feats.items() if k[1] == "F"]
    off = [k for k, v in finals if v["event_matches"] == 0]
    if len(off) > len(finals) * 0.05:
        print(f"  FAIL {len(off)}/{len(finals)} finals show no earlier matches")
        bad += 1
    # minutes must never be negative, rest must never be
    if any((v["event_minutes"] or 0) < 0 or (v["days_rest"] or 0) < 0
           for v in feats.values()):
        print("  FAIL negative minutes or rest")
        bad += 1
    # --- the bug that hid for two sessions, gated
    #
    # `comeback` was emitted by build(), FITTED into confidence.py at the
    # heaviest weight it has, and never set by live_workload -- so every
    # interactive price scored it 0 and the band was blind to a layoff.  The
    # same shape of bug would silently disable any fitted curve.  So: every
    # key the fitted curves consume must exist in what live pricing produces,
    # and the two derivations must agree where they are comparable.
    import json as _json
    import os as _os
    cfile = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                          "fitted_curves.json")
    if _os.path.exists(cfile):
        need = set(_json.load(open(cfile)).get("curves", {}))
        sample = matches[-1]
        live = live_workload(sample.w_id, _day(sample.tourney_date),
                             sample.tname, matches)
        missing = sorted(need - set(live))
        if missing:
            print(f"  FAIL live_workload does not supply {missing} -- those "
                  f"curves are fitted but never applied to a live price")
            bad += 1
        else:
            print(f"  live pricing supplies all {len(need)} fitted curve "
                  f"inputs: {', '.join(sorted(need))}")

        # and they must MEAN the same thing -- every row of the window,
        # each priced from the log as it stood before it (_gate_live)
        bad += _gate_live(matches, feats)

    bad += _gate_qc_table()
    bad += _gate_opening_rounds(matches, feats, opener)

    print(f"  {len(feats):,} player-match rows derived")
    print(f"  opening rounds with no prior event matches : "
          f"{sum(1 for _k, v in firsts if v['event_matches'] == 0):,}/{len(firsts):,}")
    print(f"  finals with prior event matches            : "
          f"{len(finals) - len(off) if len(finals) else 0:,}/{len(finals):,}")
    return bad


# the inputs _gate_live compares: the six curves' (resid_prior is a file
# read, the same both ways), the band's (matches_28d, comeback), and the run
GATE_INPUTS = ("age", "home", "matches_28d", "form_spw", "entry", "days_rest",
               "comeback", "event_matches", "event_gwp", "event_sets_lost")
GATE_WINDOW = 4000      # matches, the newest


def _gate_live(matches, feats):
    """Live pricing (live_workload) against build(), on EVERY row of the
    newest GATE_WINDOW matches -- not a stride.  Until 2026-12-12 this
    sampled one match in 37, so whether it passed depended on how many rows
    the last refresh had appended: 27 of the 37 alignments held a real
    disagreement, and the run that shipped the group filter happened to
    miss all 52 of the group players it had taken the age from.

    Each match is priced from the log as a live price before it would see
    it: every match before it in build()'s order (seq).  live_workload
    reads only the player's own rows and the event's (this edition and its
    previous one), so it is handed just those; a sample is re-priced from
    the whole log to keep that true.  Four ways:
      at the start  asof = the event's start, build()'s own day;
      +3 days       a refit after the event began, as weights.json is
                    mid-event: every window must still end at the start;
      -3 days       weights.json older than the event (update.py run, the
                    refit not yet): its logged matches must still count;
      not logged    the log lacks the event, as the weekly feed does while
                    it runs: comeback, the band's input, decided by the
                    round (round_says_played).
    The +3/-3 cases need the event's start, so they take rows whose event
    has logged a match already.  The not-logged case tolerates 1% (a seed
    whose first match follows a bye cannot be told from the round); the
    others none.

    Rows the DATA leaves inconsistent are counted, not compared: a
    debutant's nationality (it is on his first row, which no live price can
    read), a player with two entry codes at one event, and a player whose
    rows at one event carry two ids (build() keys an event by id and live
    pricing by name; load.py's merge, review 2026-12-11 #16).
    """
    from bisect import bisect_left
    seq = sorted(matches, key=lambda m: (m.tourney_date,
                                         SEQ_ORDER.get(m.rnd, 9)))
    lo = max(0, len(seq) - GATE_WINDOW)
    byp, byk = defaultdict(list), defaultdict(list)
    tids, codes = defaultdict(set), defaultdict(set)
    for i, m in enumerate(seq):
        k = (event_key(m.tname), m.tourney_date)
        byp[m.w_id].append(i)
        byp[m.l_id].append(i)
        byk[k[0]].append(i)
        for pid, code in ((m.w_id, m.w_entry), (m.l_id, m.l_entry)):
            tids[k + (pid,)].add(m.tid)
            codes[k + (pid,)].add(code or "")

    def log_for(m, pid, upto):
        a, b = byp[pid], byk[event_key(m.tname)]
        idx = set(a[:bisect_left(a, upto)]) | set(b[:bisect_left(b, upto)])
        return [seq[j] for j in sorted(idx)]

    def differ(f, w, name, debutant, coded):
        a, b = f.get(name), w.get(name)
        if name == "home" and debutant:
            return False
        if name == "entry" and not coded:
            return False
        if name == "age":
            # the archive stores age to one decimal and build() reads it
            # off the row; live derives it from the birthday (fill_ages's
            # table).  A row whose age was filled from that table -- every
            # row since 2026-05-25 -- must match exactly
            tol = 0.1 if a is not None and abs(a * 10 - round(a * 10)) \
                < 1e-6 else 1e-9
            return (a is None) != (b is None) or (
                a is not None and abs(a - b) > tol)
        if name in ("form_spw", "event_gwp"):
            return (a is None) != (b is None) or (
                a is not None and abs(a - b) > 1e-9)
        if name == "event_sets_lost":
            return (a or 0) != (b or 0)     # 0 and "no run yet"
        return a != b

    n = {"start": 0, "+3": 0, "-3": 0, "stale": 0}
    off = {k: defaultdict(int) for k in n}
    ex = {}
    split, nsplit, deb, twocodes, rows_n = set(), 0, 0, set(), 0
    cover = defaultdict(int)
    guard = guard_bad = 0
    for i in range(lo, len(seq)):
        m = seq[i]
        d = _day(m.tourney_date)
        ek = (event_key(m.tname), m.tourney_date)
        start_known = any(seq[j].tourney_date == m.tourney_date
                          for j in byk[ek[0]][:bisect_left(byk[ek[0]], i)])
        for pid in (m.w_id, m.l_id):
            f = row(feats, m, pid)
            if len(tids[ek + (pid,)]) > 1:
                split.add((m.tname, m.tourney_date[:4],
                           "/".join(sorted(tids[ek + (pid,)]))))
                nsplit += 1
                continue
            rows_n += 1
            log = log_for(m, pid, i)
            debutant = not any(pid in (x.w_id, x.l_id) for x in log)
            deb += debutant
            at_ev = any(pid in (x.w_id, x.l_id) and x.tourney_date ==
                        m.tourney_date and event_key(x.tname) == ek[0]
                        for x in log)
            coded = at_ev and len(codes[ek + (pid,)]) == 1
            if at_ev and len(codes[ek + (pid,)]) > 1:
                twocodes.add((m.tname, m.tourney_date[:4], pid))
            if m.rnd == "RR":
                cover["group"] += 1
            if at_ev:
                cover["after a first match"] += 1
            if (m.level == "G" or (m.draw_size or 0) > 64) and \
                    ROUND_ORDER.get(m.rnd, 0) >= 4:
                cover["second week"] += 1
            ways = [("start", d)]
            if start_known:
                ways += [("+3", d + 3), ("-3", d - 3)]
            for way, asof in ways:
                w = live_workload(pid, asof, m.tname, log, rnd=m.rnd,
                                  live=True)
                n[way] += 1
                if way == "start" and (i - lo) % 50 == 0:
                    # the whole log as it stood must give the same answer
                    guard += 1
                    if live_workload(pid, asof, m.tname, seq[:i],
                                     rnd=m.rnd, live=True) != w:
                        guard_bad += 1
                hit = [k for k in GATE_INPUTS
                       if differ(f, w, k, debutant, coded)]
                for k in hit:
                    off[way][k] += 1
                    ex.setdefault((way, k), (m.tname, m.tourney_date,
                                             m.rnd, pid, f.get(k), w.get(k)))
                off[way]["rows"] += bool(hit)
            if m.rnd in KO_ROUNDS or m.rnd == "BR":
                stale = [x for x in log if x.tourney_date < m.tourney_date]
                w = live_workload(pid, d, m.tname, stale, rnd=m.rnd,
                                  live=True)
                n["stale"] += 1
                if (w["comeback"] or 0) != (f.get("comeback") or 0):
                    off["stale"]["comeback"] += 1
                    off["stale"]["rows"] += 1
                    ex.setdefault(("stale", "comeback"), (
                        m.tname, m.tourney_date, m.rnd, pid,
                        f.get("comeback"), w["comeback"]))
    bad = 0
    print(f"  live vs build on every row of the newest {len(seq) - lo:,} "
          f"matches ({rows_n:,} player-rows from {seq[lo].tourney_date}), "
          f"each priced from the log as it stood before it:")
    for way, what in (("start", "at the event's start"),
                      ("+3", "a refit 3 days after it"),
                      ("-3", "weights.json 3 days older than it"),
                      ("stale", "the event not logged (comeback)")):
        o = off[way]
        print(f"    {what:<34} {n[way] - o['rows']:>6,}/{n[way]:<6,} agree"
              + (f"  -- {dict((k, v) for k, v in o.items() if k != 'rows')}"
                 if o["rows"] else ""))
        limit = 0.01 * n[way] if way == "stale" else 0
        if o["rows"] > limit:
            for (w2, k), e in sorted(ex.items()):
                if w2 == way:
                    print(f"      e.g. {k}: {e[0]} {e[1]} {e[2]} player "
                          f"{e[3]}: build {e[4]!r}, live {e[5]!r}")
            print(f"  FAIL {o['rows']} live rows {what} disagree with "
                  f"build()" + (" (over 1%)" if limit else ""))
            bad += 1
    print(f"    inputs compared: {', '.join(GATE_INPUTS)}; covers "
          + ", ".join(f"{v:,} {k} rows" for k, v in sorted(cover.items()))
          + f", {deb:,} debutants")
    if guard_bad:
        print(f"  FAIL {guard_bad}/{guard} rows price differently from the "
              f"whole log than from the player's and the event's rows")
        bad += 1
    if twocodes:
        print(f"    data: {len(twocodes)} players carry two entry codes at "
              f"one event (e.g. {sorted(twocodes)[0][0]} "
              f"{sorted(twocodes)[0][1]}); their entry is not compared")
    if split:
        # data, not drift, and load.py's to fix: a manual row that replaces
        # an archive row keeps its own id (review 2026-12-11 #16)
        print(f"    data: {nsplit} rows of players whose matches at one event "
              f"carry two ids ({'; '.join(' '.join(e) for e in sorted(split))}"
              f"); build() keys an event by id and live pricing by name, so "
              f"they are not compared (load.py, review #16)")
    return bad


if __name__ == "__main__":
    from load import load
    matches, _bad = load(2015)
    matches = [m for m in matches if m.tourney_date >= "20150101"]

    if len(sys.argv) > 1:
        import price as P
        book = P.Book(verbose=False)
        c = book.candidates(" ".join(sys.argv[1:]), limit=1)
        if not c:
            sys.exit(f"no player matching {' '.join(sys.argv[1:])!r}")
        pid, name = c[0]["id"], c[0]["name"]
        print(f"\n{name} -- last matches and the workload carried into each")
        print(f"  {'date':<10} {'event':<22} {'rd':<5} {'prior':>5} "
              f"{'mins':>6} {'rest':>5} {'28d':>4}")
        for m, f, won in recent(matches, pid):
            print(f"  {m.tourney_date:<10} {m.tname[:21]:<22} {m.rnd:<5} "
                  f"{f.get('event_matches',0):>5} {f.get('event_minutes',0):>6} "
                  f"{str(f.get('days_rest','-')):>5} {f.get('matches_28d',0):>4}"
                  f"   {'W' if won else 'L'}")
        raise SystemExit(0)

    print("\nworkload derivation")
    raise SystemExit(1 if _gate(matches) else 0)
