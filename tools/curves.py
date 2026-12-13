"""Fit EFFECT CURVES, not effect coefficients.

    python3 tools/curves.py build          compute + cache walk-forward residuals
    python3 tools/curves.py fit            fit every covariate's curve
    python3 tools/curves.py fit event_matches
    python3 tools/curves.py antisym --logit  score the shipped set (ADOPTED) as price.py applies it
    python3 tools/curves.py add <names>      each candidate alone onto the shipped set
    python3 tools/curves.py loo              the cost of dropping each shipped curve
    python3 tools/curves.py write            write fitted_curves.json (keeps
                                             elo_after_curves unless a curve
                                             value moved)
    python3 tools/curves.py selftest         synthetic check of the paired application
    python3 tools/curves.py elo              the shipped price, curves and all,
                                             against backtest's two Elos

Why curves.  Every adjustment in this project so far is a single number
multiplied by a feature -- style_w, h2h_w, dens_w.  That shape can only ever
say "more of this is more of that", and several of the things worth modelling
are not like that:

  wins banked at this event   rises to ~2 wins, then REVERSES at 4+
  days of rest                the VARIABLES table already says 0-1 tired,
                              2-4 optimal, 14+ rusty -- an inverted U
  minutes on court            costless early, punishing late

A linear weight fitted to a hump returns something near zero and the effect
is declared absent.  That is not a measurement, it is the wrong basis.

Method:
  * bucket the covariate, take the mean residual in each bucket
  * SHRINK each bucket toward zero by n/(n+k) -- rule 4, per-bucket means on
    a few hundred rows are noise dressed as structure
  * split TRAIN/TEST BY TIME and score the curve out of sample.  A curve
    fitted and judged on the same rows will always look good.

Residuals come from walk-forward prices, so nothing here saw its own match
(rule 5).  Building the cache is the slow part and only has to happen when
the model or the data changes.
"""

import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

CACHE = os.path.join(HERE, "residuals.json")

# covariate -> bucket edges.  Chosen to keep every bucket populated rather
# than to be round numbers; a bucket with 200 rows tells you nothing.
BUCKETS = {
    "event_matches":  [0, 1, 2, 3, 4, 99],
    "event_minutes":  [0, 1, 120, 240, 360, 480, 9999],
    "event_sets_lost": [0, 1, 2, 3, 4, 99],
    "event_5setters": [0, 1, 2, 99],
    "days_rest":      [0, 2, 4, 8, 15, 29, 60, 9999],
    "matches_28d":    [0, 2, 4, 6, 9, 99],
    "event_gwp":      [0.0, .45, .50, .53, .56, .60, 1.01],
    # injury proxies -- no column names them, but a retirement or a
    # withdrawal identifies a hurt player exactly, and a long layoff
    # identifies one who may not be match-sharp on return
    "ret_90d":        [0, 1, 2, 99],
    "wo_90d":         [0, 1, 2, 99],
    "comeback":       [0, 1, 2],
    "layoff_days":    [0, 1, 30, 60, 120, 240, 9999],
    # burdens that fall between events rather than inside them
    "travel_km":      [0, 1, 500, 1500, 4000, 8000, 99999],
    "elev_change_m":  [-9999, -500, -100, 100, 500, 9999],
    "surface_switch": [0, 1, 2],
    # playing in your own country.  The raw win rate at home is 46%, because
    # home players are disproportionately wildcards -- which is exactly why
    # this has to be measured on the model's RESIDUAL and not on results.
    "home":           [0, 1, 2],
    # the graded version: 0 is your own country, then how far away.  A binary
    # flag cannot see that Monte Carlo is nearly home for a Frenchman, or
    # that half the field at a South American event is one border away.
    # Three buckets, each with a mechanism: near home (own country or one
    # border away -- crowd, no travel, no time zones), the ordinary middle,
    # and long-haul.  A six-bucket version of this fitted the wiggles in
    # between and lost out of sample; the edges here come from the TRAIN
    # half's fitted shape, which is what report() prints.
    "home_km":        [0, 800, 10000, 99999],
    # things the model has never seen.  Edges sit near the 5th/95th
    # percentile of each so no bucket is a handful of rows.
    "age":            [0, 21, 24, 27, 30, 33, 99],
    "form_spw":       [-1, -0.03, -0.01, 0.01, 0.03, 0.06, 1],
    "bp_form":        [-1, -0.06, -0.02, 0.02, 0.06, 1],
    "event_opp_rank": [0, 1.5, 1.8, 2.1, 2.4, 9],
    # controls for the age finding, and the trend age might only be proxying
    "career_matches": [0, 10, 30, 80, 180, 350, 99999],
    "career_pts":     [0, 300, 1000, 2500, 4500, 7000, 999999],
    "rank_change":    [-9, -0.5, -0.2, -0.05, 0.05, 0.2, 0.5, 9],
    "peak_gap":       [-9, 0.02, 0.10, 0.30, 0.60, 1.0, 9],
    # opponent CALIBRE, which the style interaction deliberately strips out:
    # it keeps the opponent's shape and throws away their level, on the
    # grounds that level is what the base model handles.  Whether the base
    # model handles it EQUALLY WELL FOR EVERY PLAYER is a separate claim,
    # and it has never been tested.
    "vs_quality":     [-1, -0.004, -0.0015, 0, 0.0015, 0.004, 1],
    "opp_log_rank":   [0, 1.0, 1.4, 1.7, 2.0, 2.3, 9],
    "opp_faced_mean": [0, 1.5, 1.7, 1.9, 2.1, 9],
    # Round. Both players share it, so it CANNOT move an antisymmetric price
    # -- it is here to be measured as a confidence input and as the base of
    # an interaction.
    "round_order":    [0, 3, 4, 5, 6, 7, 8, 9],
    "wins_to_title":  [1, 2, 3, 4, 5, 8],
    "draw_size":      [0, 33, 65, 129],
    # a run of wins, signed by which side of the price the player is on
    "run_vs_price":   [-9, -0.6, -0.2, 0, 0.2, 0.6, 9],
    "price_only":     [-9, -0.25, -0.1, 0, 0.1, 0.25, 9],
    # --- 2026-09-11: columns the loader never read, and per-player traits
    # how the player got into the draw: 0 main, 1 Q, 2 WC, 3 LL, 4 PR
    # (protected ranking -- back from injury), 5 special exempt, 6 other
    "entry":          [0, 1, 2, 3, 4, 5, 6, 7],
    "seeded":         [0, 1, 2],
    "log_rank":       [0, 1.0, 1.4, 1.7, 2.0, 2.3, 9],
    "rank_gap":       [-9, -1.0, -0.5, -0.2, 0, 0.2, 0.5, 1.0, 9],
    "opp_lefty":      [0, 1, 2],
    # Elo's opinion against the point model's, in log-odds.  Elo reads only
    # who won; if closing out matches is a trait the point rates miss, it
    # lives here.  price_only is the control, as for run_vs_price.
    "elo_vs_model":   [-9, -0.5, -0.2, -0.05, 0.05, 0.2, 0.5, 9],
    # PER-PLAYER TRAITS from the player's own PRIOR walk-forward residuals,
    # shrunk by n/(n+TRAIT_K): does this player beat the point model, and
    # does that differ in best-of-five?  Rule 17 first -- `reliability`.
    "resid_prior":    [-1, -0.04, -0.015, -0.005, 0.005, 0.015, 0.04, 1],
    "bo5_resid_prior": [-1, -0.05, -0.02, 0, 0.02, 0.05, 1],
    "bo_diff_prior":  [-1, -0.05, -0.02, 0, 0.02, 0.05, 1],
    # 2026-09-12: the trend-shaped versions of the trait.  resid_365 is the
    # same mean over the last 365 days only (a player who has STARTED beating
    # the model), resid_surface the mean on this row's surface only.
    "resid_365":      [-1, -0.06, -0.025, -0.005, 0.005, 0.025, 0.06, 1],
    "resid_surface":  [-1, -0.04, -0.015, -0.005, 0.005, 0.015, 0.04, 1],
    # 2026-12-12: does this player win more matches than their own points in
    # them imply?  annotate_conv.
    "conv":           [-1, -0.03, -0.015, -0.005, 0.005, 0.015, 0.03, 1],
}
SHRINK_K = 400.0        # rows before a bucket mean stands mostly on its own
TRAIT_K = float(os.environ.get("TENNIS_TRAIT_K") or 40.0)   # matches before a player's own residual mean counts
TRAIT_MIN = int(os.environ.get("TENNIS_TRAIT_MIN") or 15)   # fewer prior matches than this: no read (None)
RECENT_K, RECENT_MIN = 20.0, 8      # the 365-day version: fewer rows, stronger prior


def annotate_traits(rows):
    """Add the per-player residual traits to every cached row, from that
    player's PRIOR rows only.

    Rows are processed a day at a time and a player's running sums are
    updated only after the whole day is done, so a match never sees itself
    or another match from the same event day (rule 5, and rule 14 -- every
    round of an event carries one date).  The mean is shrunk toward zero
    by n/(n+TRAIT_K), a population estimate plus a shrunk deviation, as
    every per-player value here is (rule 4).
    """
    rows = sorted(rows, key=lambda r: r["day"])
    tot = collections.defaultdict(lambda: [0.0, 0])       # all matches
    b5 = collections.defaultdict(lambda: [0.0, 0])        # best-of-five only
    b3 = collections.defaultdict(lambda: [0.0, 0])
    surf = collections.defaultdict(lambda: [0.0, 0])      # (pid, surface)
    recent = collections.defaultdict(list)                # pid -> [(day, res)]
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["day"] == rows[i]["day"]:
            j += 1
        day = rows[i]["day"]
        for r in rows[i:j]:
            pid = r.get("pid")
            s, n = tot[pid]
            r["f"]["resid_prior"] = (s / n) * (n / (n + TRAIT_K)) if n >= TRAIT_MIN else None
            s5, n5 = b5[pid]
            s3, n3 = b3[pid]
            r["f"]["bo5_resid_prior"] = (s5 / n5) * (n5 / (n5 + TRAIT_K)) if n5 >= TRAIT_MIN else None
            r["f"]["bo_diff_prior"] = (((s5 / n5) - (s3 / n3)) * (n5 / (n5 + TRAIT_K))
                                       if (n5 >= TRAIT_MIN and n3 >= TRAIT_MIN) else None)
            ss, ns = surf[(pid, r.get("surf"))]
            r["f"]["resid_surface"] = (ss / ns) * (ns / (ns + TRAIT_K)) if ns >= TRAIT_MIN else None
            rec = [x for _d, x in recent[pid] if day - _d <= 365]
            nr = len(rec)
            r["f"]["resid_365"] = ((sum(rec) / nr) * (nr / (nr + RECENT_K))
                                   if nr >= RECENT_MIN else None)
        for r in rows[i:j]:
            pid = r.get("pid")
            res = r["y"] - r["p"]
            tot[pid][0] += res; tot[pid][1] += 1
            side = b5 if r.get("bo") == 5 else b3
            side[pid][0] += res; side[pid][1] += 1
            surf[(pid, r.get("surf"))][0] += res
            surf[(pid, r.get("surf"))][1] += 1
            recent[pid].append((day, res))
            if len(recent[pid]) > 200:
                recent[pid] = recent[pid][-200:]
        i = j
    return rows


def trait_reliability(rows, min_n=40, seed=0):
    """Split-half reliability of the per-player residual mean (rule 17).

    Each player's rows are split at random into two halves; the two half
    means are correlated across players.  If the halves are uncorrelated
    there is no trait to shrink toward and no curve can be honest.
    """
    import random
    rng = random.Random(seed)
    by = collections.defaultdict(list)
    for r in rows:
        by[r.get("pid")].append(r["y"] - r["p"])
    out = {}
    for label, sel in (("all matches", lambda r: True),
                       ("best-of-five", lambda r: r.get("bo") == 5)):
        by = collections.defaultdict(list)
        for r in rows:
            if sel(r):
                by[r.get("pid")].append(r["y"] - r["p"])
        xs, ys = [], []
        for pid, v in by.items():
            if len(v) < min_n:
                continue
            v = v[:]
            rng.shuffle(v)
            h = len(v) // 2
            xs.append(sum(v[:h]) / h)
            ys.append(sum(v[h:]) / (len(v) - h))
        n = len(xs)
        if n < 10:
            out[label] = (n, None, None)
            continue
        mx, my = sum(xs) / n, sum(ys) / n
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        r_ = sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0
        # Spearman-Brown: reliability of the full-sample mean
        full = 2 * r_ / (1 + r_) if r_ > -1 else 0.0
        out[label] = (n, r_, full)
    return out


# --- conv: wins beyond the match's own points (2026-12-12) -----------------
#
# resid_prior asks whether a player beats the PRICE, which mixes how well
# the ratings knew them with how they turn points into matches.  conv asks
# the second question directly: c = y - P_iid(the match's own serve-point
# rates), the result minus what an iid point model gives for the points the
# two players actually won -- break points and tiebreaks converted, scoreboard
# pressure.  Per match its mean square is 0.060 (debiased, 457,666 terms
# since 1991) against 0.209 for y - p in the residual cache, and it can be
# read on every match with serve stats, qualifying and Challengers
# included, which resid_prior (priced main-tour rows only) never sees.
#
# DEBIASED.  Under a pure iid model c is not zero on average: the realised
# rates are noisy, P_iid is concave above 0.5, so a favourite collects
# E[c] = h(f) > 0 from the arithmetic alone (+0.055 at f = 0.85) and the raw
# trait reads "is usually the favourite".  Each match's c has h(f) taken
# off, with f the pre-match chance from an Elo over every main, qualifying
# and Challenger result, which knows nothing about the match's own points.
#
# MEASURED 2026-12-12 AND NOT ADOPTED: it is computed into the cache so it
# can be re-asked, and written to data/player_traits.json only once it is in
# the written set.  Replacing resid_prior on the six curves (matches_28d
# counting qualifying and Challenger matches, features.qc_days), paired on
# 22,994 matches: -0.00073, t 2.20 (event-week clustered 2.21), but halves
# -0.00056 / -0.00090 at t 1.1 / 2.0, folds -0.00120 / +0.00007 / -0.00022
# / -0.00159, and fitted before 2020 and scored after -0.00054 (t 1.4).
# Undebiased -0.00075 (t 2.3; halves t 1.2 / 2.1); beside resid_prior
# -0.00052 (t 1.5).  Its gain over resid_prior is the qualifying and
# Challenger terms: built from main-tour terms alone it scores the same as
# resid_prior (-0.00000, t 0.0), and adding the other levels' terms is
# -0.00073 (t 2.8; halves t 0.8 / 3.1).
# Those rows stop on 2026-06-01 in the archive: re-ask it once they are
# restored -- as a REPLACEMENT (`loo` on the set with conv for
# resid_prior), never with `add`, which puts it beside resid_prior.
CONV_K = 80.0          # the per-player mean is shrunk by n/(n+K)
CONV_MIN = 10          # fewer prior matches than this: no read (None)
CONV_Y0 = 1991         # first season whose matches count
CONV_ELO_Y0 = 1985     # the debiasing Elo starts earlier, so 1991 is not cold
CONV_MIN_SVPT = 20     # both players served at least this many points
# h(f, best_of) = E[y - P_iid(realised rates)] for the player whose true
# pre-match chance is f >= 0.5, by simulation: points played iid at serve
# levels 0.62 and 0.66 (averaged; they differ by less than the noise), 60,000
# best-of-three and 40,000 best-of-five matches per row, seed 7 (the
# 2026-12-11 review: cache/review-20261211/evidence/v-acc-structure-2-refute/
# htable.py, git-ignored).  h(1 - f) = -h(f).
IID_BIAS = {
    3: ((0.5, 0.0), (0.5496, 0.0107), (0.5985, 0.0187), (0.6458, 0.0275),
        (0.6909, 0.0345), (0.7333, 0.0432), (0.7726, 0.0474), (0.8082, 0.0528),
        (0.8403, 0.0547), (0.8931, 0.0560), (0.9319, 0.0535), (0.9587, 0.0478),
        (0.9822, 0.0358), (0.9932, 0.0241), (0.9989, 0.0107)),
    5: ((0.5, 0.0), (0.5619, 0.0118), (0.6224, 0.0240), (0.6799, 0.0363),
        (0.7334, 0.0428), (0.7818, 0.0474), (0.8248, 0.0554), (0.8618, 0.0544),
        (0.8932, 0.0548), (0.9397, 0.0513), (0.9685, 0.0421), (0.9848, 0.0320),
        (0.9956, 0.0190), (0.9989, 0.0096), (0.9999, 0.0025)),
}


def _iid_bias(f, bo):
    """h(f, bo) for an array of pre-match chances f (see IID_BIAS)."""
    import numpy as np
    fs, hs = zip(*IID_BIAS[bo])
    hi = np.where(f >= 0.5, f, 1.0 - f)
    h = np.interp(hi, fs, hs)
    return np.where(f >= 0.5, h, -h)


def _elo_in_format(p, bo):
    """An Elo chance, which pools every format, in this match's format:
    the serve gap (around 0.64) that gives p over three sets, priced over
    `bo` sets."""
    import numpy as np
    from fastmatch import win_prob
    if bo == 3:
        return p
    gaps = np.linspace(-0.4, 0.4, 801)
    f3 = np.array([win_prob(0.64 + g / 2, 0.64 - g / 2, 3) for g in gaps])
    fb = np.array([win_prob(0.64 + g / 2, 0.64 - g / 2, bo) for g in gaps])
    return np.interp(np.interp(p, f3, gaps), gaps, fb)


def conv_events(y1=None):
    """pid -> (days, cum): the days of a player's conv terms, in order, and
    the running sum of the terms (cum[i] = sum of the first i), over every
    completed main-tour, qualifying and Challenger match since CONV_Y0 with
    serve stats (both players CONV_MIN_SVPT+ points).

    The Elo walks a day at a time and predicts every match of a day before
    it learns any of them, so no term's debiasing saw its own result."""
    import numpy as np
    from fastmatch import win_prob
    from fit import to_day
    from load import load
    ms = [(to_day(m.tourney_date), m) for qc in (False, True)
          for m in load(CONV_ELO_Y0, y1, qual_chall=qc)[0]]
    ms.sort(key=lambda x: x[0])            # stable: main before qual/Chall
    d0 = to_day(f"{CONV_Y0}0101")
    R = collections.defaultdict(lambda: 1500.0)
    N = collections.defaultdict(int)
    obs = []                               # (day, w, l, P_iid, Elo p, bo)
    i = 0
    while i < len(ms):
        day = ms[i][0]
        j = i
        while j < len(ms) and ms[j][0] == day:
            j += 1
        upd = []
        for _d, m in ms[i:j]:
            if not m.completed or m.best_of not in (3, 5):
                continue
            pw = 1.0 / (1.0 + 10 ** ((R[m.l_id] - R[m.w_id]) / 400.0))
            upd.append((m.w_id, m.l_id, pw))
            if (day >= d0 and m.has_stats and m.w_svpt >= CONV_MIN_SVPT
                    and m.l_svpt >= CONV_MIN_SVPT):
                obs.append((day, m.w_id, m.l_id,
                            win_prob(m.w_won / m.w_svpt, m.l_won / m.l_svpt,
                                     m.best_of), pw, m.best_of))
        for w, l, pw in upd:
            # FiveThirtyEight's K: big steps while a player is new
            R[w] += 250.0 / (N[w] + 5) ** 0.4 * (1.0 - pw)
            R[l] -= 250.0 / (N[l] + 5) ** 0.4 * (1.0 - pw)
            N[w] += 1
            N[l] += 1
        i = j
    c = np.array([1.0 - o[3] for o in obs])     # the winner's y - P_iid
    pe = np.array([o[4] for o in obs])
    bo = np.array([o[5] for o in obs])
    for b in (3, 5):
        s = bo == b
        c[s] -= _iid_bias(_elo_in_format(pe[s], b), b)
    per = collections.defaultdict(list)
    for (day, w, l, *_rest), x in zip(obs, c.tolist()):
        per[w].append((day, x))
        per[l].append((day, -x))
    out = {}
    for pid, v in per.items():
        cum = [0.0]
        for _d, x in v:
            cum.append(cum[-1] + x)
        out[pid] = ([d for d, _x in v], cum)
    return out


def annotate_conv(rows, ev=None):
    """r["f"]["conv"]: the player's mean debiased conv term over matches on
    strictly EARLIER days, shrunk by n/(n+CONV_K); None under CONV_MIN.
    Every round of an event carries its start date, so a row never sees its
    own event -- a qualifier's qualifying included (rule 14)."""
    import bisect
    ev = conv_events() if ev is None else ev
    for r in rows:
        days, cum = ev.get(r["pid"], ((), (0.0,)))
        n = bisect.bisect_left(days, r["day"])
        r["f"]["conv"] = (cum[n] / (n + CONV_K)) if n >= CONV_MIN else None
    return rows


def build_cache(y0=2015, y1=None):
    import backtest as B
    import features as F
    # The measured-and-rejected opponent-calibre covariates are off in
    # production and cost ~15 minutes of features.build (every player
    # history is rescanned per match).  TENNIS_EXTRA=1 switches them on for
    # a re-measurement; the default build takes about two minutes.
    F.EXTRA_FEATURES = bool(os.environ.get("TENNIS_EXTRA"))
    from fit import to_day
    from load import load

    matches, _bad = load(y0 - 3, y1)
    matches = [m for m in matches if m.tourney_date >= f"{y0-3}0101"]
    feats = F.build(matches)
    # keyed by the MATCH, round included: the same two players can meet
    # twice at one event (a group match and the final), and keying on
    # (day, winner, loser) gave one of them the other's feature row -- the
    # final's, with the group match's own result in it (2024 Tour Finals).
    # The Davis Cup's verbatim repeats still share a key; they are one match.
    meta = {}
    for m in matches:
        meta.setdefault((to_day(m.tourney_date), m.tid, m.rnd, m.w_id, m.l_id),
                        []).append(m)

    # The residuals these curves correct must come from THE MODEL THAT
    # SHIPS, or every curve corrects errors the shipped estimator does not
    # make.  walk_forward with the shipped defaults is exactly that: every
    # refit through weights.derive, every price through price.serve_probs,
    # with the supplement, the three-stage serve, the in-event update and
    # the surface carry-over as fitted_params says they ship.  Until
    # 2026-09-11 it was the rating layer only, and the curves were fitted
    # against a model worse than the one that applied them.
    #
    # And with the history the shipped model has.  weights.build loads
    # max(TRAIN_YEARS, LONG_YEARS) + 1 years before its as-of day
    # (backtest.history_from), and a refit cuts its windows from whatever
    # records it is handed.  Until 2026-12-12 these records began at
    # y0 - 3, so every refit before 2024 had a short 12-year window and the
    # 2015-16 refits a short 5-year one too: as of 2015-07-01 no player had
    # a grass rating at all (456 with the full history) and hard and clay
    # about half the usual number.
    # Now the records reach back as far as weights.build's, Elo burns in
    # over the same span, and pricing starts on 1 January of y0, so the
    # rows are the same matches as before.
    print("pricing walk-forward (slow, cached afterwards) ...", flush=True)
    recs = B.records(B.history_from(y0), y1)
    scale = None              # each format's shipped form_scale (price.format_scale)
    dens_w = B._FP.get("dens_w", 0.0)
    # Elo on the same records, walk-forward by construction, so its opinion
    # of every match can be held against the point model's (elo_vs_model)
    supp = B._supplement(recs, None)
    elo = B.elo_baseline(recs, k=B._FP.get("elo_k", 16), supp=supp)
    # and the surface-blended Elo (backtest.elo_surface) at the constants
    # backtest.py tuned on its train half, the stronger of the two
    # baselines: elo_s_p, so an Elo term can be screened against it as well
    # (review #108).  None until backtest.py has tuned one.
    fs = B._FP
    elo_s = (B.elo_blend(B.elo_surface(recs, fs["elo_surface_k"],
                                       fs["elo_surface_shape"], supp=supp),
                         fs["elo_surface_blend"])
             if fs.get("elo_surface_k") is not None else [None] * len(recs))
    rows = []
    blk = {}                       # the block each match was priced from
    for idx, tup in B.walk_forward(recs, book_out=blk,
                                   start=to_day(f"{y0}0101")):
        day, w_id, l_id = recs[idx][0], recs[idx][1], recs[idx][2]
        cand = meta.get((day, recs[idx][B.R_TID], recs[idx][B.R_RND],
                         w_id, l_id))
        if not cand:
            continue
        m = cand[0]
        p_w = B.price_player(tup, scale, style_w=0.0, h2h_w=0.0, dens_w=dens_w)
        # service points behind each rating AS OF THIS MATCH, not as of
        # today: the confidence band's "how well measured is this player"
        # input, which it had been approximating with a recent-match count
        den = blk["book"].overall["den"]
        # and the model's own volatility estimate for each player, which the
        # walk already yields: the band has never been allowed to read the
        # model saying "I am unsure about this one"
        sd = {w_id: tup[3], l_id: tup[4]}
        es = elo_s[idx]
        for pid, p, actual, e, e_s in (
                (w_id, p_w, 1, elo[idx], es),
                (l_id, 1 - p_w, 0, 1 - elo[idx], None if es is None else 1 - es)):
            f = F.row(feats, m, pid)
            # the player's id, so anything PER-PLAYER can be measured on this
            # cache instead of guessed at from proxies.  confidence.py has a
            # comment apologising for its absence; a per-player slope cannot
            # be estimated without it at all.
            rows.append({"day": day, "p": p, "y": actual, "pid": pid,
                         "bo": m.best_of, "elo_p": e, "elo_s_p": e_s,
                         "surf": m.surface,
                         "den": den.get(pid, 0.0), "form_sd": sd.get(pid),
                         "f": {k: f.get(k) for k in BUCKETS}})
    annotate_traits(rows)
    annotate_conv(rows, conv_events(y1))
    with open(CACHE, "w") as fh:
        json.dump(rows, fh)
    print(f"  cached {len(rows):,} player-rows -> {CACHE}")
    print("\n  These residuals are priced through price.serve_probs and")
    print("  price.match_prob -- the CLI's own code -- with the pricing path")
    print(f"  as fitted_params ships it: three-stage serve "
          f"{'on' if B.STAGES else 'off'}, in-event update w={B.EVENT_W:g}, "
          f"surface carry-over {'on' if B.CARRY else 'off'},")
    print(f"  qual/Challenger supplement "
          f"{'on' if B._FP.get('qc_supplement', True) else 'off'}, "
          f"form_scale {B.P.format_scale(3):g} (best of five "
          f"{B.P.format_scale(5):g} between two players with their own "
          f"form sd), dens_w {dens_w:g};")
    print(f"  every refit and the Elo see records from {B.history_from(y0)}, "
          f"as weights.build would, and pricing starts in {y0}.")
    print("  NOT modelled: player news (no historical archive exists) and")
    print("  the curves themselves, which are what this cache fits.")
    return rows


def load_cache():
    if not os.path.exists(CACHE):
        sys.exit("no cache -- run: python3 tools/curves.py build")
    with open(CACHE) as fh:
        return json.load(fh)


# Covariates computed FROM a cached row rather than stored on it, because
# they combine a feature with the model's own price -- which features.py
# never sees.  round_effect.py found that a run of wins at an event moves
# underdogs and favourites in OPPOSITE directions, which is exactly why the
# raw count fitted to zero: pooled, the two halves cancel.
def _logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


DERIVED = {
    # the control: the price ALONE, with no run attached.  If run_vs_price is
    # really re-learning the global calibration slope, this absorbs it.
    # Match-level (the loser's value is minus the winner's), so the paired
    # sites apply it once per match (match_level); run_vs_price is not.
    "price_only": lambda r: 0.5 - r["p"],
    "run_vs_price": lambda r: (
        None if r["f"].get("event_matches") is None
        else r["f"]["event_matches"] * (0.5 - r["p"])),
    # Elo minus the point model, in log-odds; antisymmetric row to row, so
    # match-level too
    "elo_vs_model": lambda r: (
        None if r.get("elo_p") is None else _logit(r["elo_p"]) - _logit(r["p"])),
}


def value_of(name, r):
    """The covariate for this row, stored or derived."""
    if name in DERIVED:
        return DERIVED[name](r)
    return r["f"].get(name)


def bucket_of(name, v):
    if v is None:
        return None
    edges = BUCKETS[name]
    for i in range(len(edges) - 1):
        if edges[i] <= v < edges[i + 1]:
            return i
    return None


def fit_curve(rows, name, shrink_k=SHRINK_K):
    """{bucket: shrunk mean residual} from these rows."""
    acc = collections.defaultdict(lambda: [0.0, 0])
    for r in rows:
        b = bucket_of(name, value_of(name, r))
        if b is None:
            continue
        acc[b][0] += r["y"] - r["p"]
        acc[b][1] += 1
    return {b: (s / n) * (n / (n + shrink_k)) for b, (s, n) in acc.items()}, \
           {b: n for b, (_s, n) in acc.items()}


def apply_curve(p, adj):
    """Nudge a probability by an additive residual, staying in (0,1)."""
    return min(max(p + adj, 1e-6), 1 - 1e-6)


def apply_logit(p, adj):
    """The same nudge as a shift in LOG-ODDS, normalised to match at p=0.5.

    Additive-in-probability cannot be right in the tails: a -0.038 shift on
    a 3.3% underdog takes the price NEGATIVE, and the clamp then prices it
    at 1e-6 -- fair odds of a million to one.  One such row costs 13.8 nats
    and on its own made an entire test fold prefer a smaller adjustment.
    price.py has the same clamp and can emit the same absurd price.

    A constant log-odds shift cannot leave (0,1) and shrinks toward the
    tails, which is the behaviour a bucket-average residual should have:
    "this group wins 1 point more often than priced" is a statement about
    matches near the middle, where the bucket's mass is, not about 3%
    underdogs.

    dp/dz = p(1-p), which is 1/4 at p = 0.5, so a log-odds shift of 4*adj
    reproduces the fitted residual exactly where the curves were fitted and
    tapers away from there.  The factor is a change of units, not a free
    parameter -- the scale sweep is what measures magnitude.
    """
    p = min(max(p, 1e-9), 1 - 1e-9)
    z = math.log(p / (1 - p)) + 4.0 * adj
    return 1.0 / (1.0 + math.exp(-z)) if z > -700 else 1e-300


def logloss(rows, curve=None, name=None):
    tot = 0.0
    for r in rows:
        p = r["p"]
        if curve is not None:
            b = bucket_of(name, value_of(name, r))
            if b in curve:
                p = apply_curve(p, curve[b])
        tot -= math.log(max(min(p, 1 - 1e-12), 1e-12)) if r["y"] else \
            math.log(max(min(1 - p, 1 - 1e-12), 1e-12))
    return tot / len(rows)


def report(rows, name):
    rows = [r for r in rows if value_of(name, r) is not None]
    if len(rows) < 2000:
        print(f"  {name}: too few rows ({len(rows)})")
        return
    rows.sort(key=lambda r: r["day"])
    cut = len(rows) // 2
    train, test = rows[:cut], rows[cut:]

    curve, counts = fit_curve(train, name)
    base = logloss(test)
    with_c = logloss(test, curve, name)
    edges = BUCKETS[name]

    print(f"\n  {name}   (train {len(train):,} / test {len(test):,})")
    print(f"    {'bucket':>14} {'n':>7} {'raw resid':>10} {'shrunk':>9}")
    raw, rawn = fit_curve(train, name, shrink_k=0.0)
    for b in sorted(curve):
        lo, hi = edges[b], edges[b + 1]
        lbl = f"{lo:g}-{hi:g}" if hi < 999 else f"{lo:g}+"
        bar = "#" * int(abs(curve[b]) * 700)
        print(f"    {lbl:>14} {counts[b]:>7,} {raw.get(b,0):>+10.4f} "
              f"{curve[b]:>+9.4f}  {bar}")
    d = with_c - base
    verdict = "IMPROVES" if d < -1e-5 else "no help" if d < 1e-5 else "HURTS"
    print(f"    out-of-sample log loss {base:.5f} -> {with_c:.5f}  "
          f"({d:+.5f}, {verdict})")
    return d


def combined(rows, names, folds=4):
    """Fit several curves together and score them on rolling time folds.

    Two separate wins can be the same win counted twice -- matches_28d and
    days_rest are near-substitutes, and event_gwp only exists for players
    who already played here.  Applying them jointly, on folds the curves
    never saw, is the only way to know what is actually left.
    """
    rows = sorted(rows, key=lambda r: r["day"])
    n = len(rows)
    edges = [int(n * i / (folds + 1)) for i in range(folds + 2)]
    base_tot = new_tot = 0.0
    seen = 0
    for i in range(1, folds + 1):
        train = rows[:edges[i]]
        test = rows[edges[i]:edges[i + 1]]
        if not test:
            continue
        curves = {nm: fit_curve(train, nm)[0] for nm in names}
        b = nw = 0.0
        for r in test:
            p = r["p"]
            adj = 0.0
            for nm in names:
                bkt = bucket_of(nm, value_of(nm, r))
                if bkt in curves[nm]:
                    adj += curves[nm][bkt]
            q = apply_curve(p, adj)
            if r["y"]:
                b -= math.log(max(p, 1e-12)); nw -= math.log(max(q, 1e-12))
            else:
                b -= math.log(max(1 - p, 1e-12))
                nw -= math.log(max(1 - q, 1e-12))
        base_tot += b
        new_tot += nw
        seen += len(test)
        print(f"    fold {i}  n={len(test):>6,}  base {b/len(test):.5f}  "
              f"with curves {nw/len(test):.5f}  {(nw-b)/len(test):+.5f}")
    print(f"    ALL      n={seen:>6,}  base {base_tot/seen:.5f}  "
          f"with curves {new_tot/seen:.5f}  {(new_tot-base_tot)/seen:+.5f}")
    return (new_tot - base_tot) / seen


def match_pairs(rows):
    """Rebuild matches from the cache.

    build_cache appends the winner's row and then the loser's row from the
    SAME walk-forward price, so they are adjacent and p_l == 1 - p_w.  A
    stable sort by day keeps them adjacent because both carry the same day.
    Verified here rather than assumed -- a silent off-by-one would pair each
    winner with the next match's loser and every number below would be noise.
    """
    rows = sorted(rows, key=lambda r: r["day"])
    out, bad = [], 0
    for i in range(0, len(rows) - 1, 2):
        w, l = rows[i], rows[i + 1]
        if w["y"] != 1 or l["y"] != 0 or abs(w["p"] + l["p"] - 1) > 1e-9:
            bad += 1
            continue
        out.append((w, l))
    if bad:
        print(f"    ! {bad:,} rows did not pair -- cache may be stale")
    return out


def match_level(pairs, names, tol=1e-9, share=0.99):
    """The names that are ONE number per match, seen from either side: the
    loser's value is exactly minus the winner's.  elo_vs_model, price_only
    and rank_gap are; every per-player covariate, run_vs_price included,
    is not.

    It matters because of how the paired sites apply a curve.  A per-player
    covariate fits c(x) on each player's own value, and the match shift is
    c(x_w) - c(x_l).  A match-level covariate's loser row sits in the
    mirrored bucket with the opposite residual, so its fitted curve is odd
    and c(x_w) - c(x_l) is 2*c(x_w): TWICE the residual it fitted.  It is
    applied at half weight, 0.5*(c(x_w) - c(x_l)), which is once per match
    (pair_adj).  Until 2026-12-12 every paired site applied it twice, and
    `add elo_vs_model` printed +0.00048 HURTS for a -0.00073 gain.

    Detected from the pairs rather than kept as a list.  A name qualifies
    when, on the pairs where both sides have a value and at least one is
    non-zero, x_l == -x_w (within tol) on at least `share` of them.  A pair
    of zeros says nothing (0 == -0): wo_90d, entry and home are zero for
    both players in most matches and are per-player all the same.
    run_vs_price mirrors on only about 60% of the pairs where it is not
    zero, because event_matches differs between the players, and is not
    halved; the three match-level ones mirror on all of them, and no other
    cached covariate on more than 5%.  Values only, never results, so
    detecting on every pair leaks nothing.
    """
    out = set()
    for nm in names:
        seen = mirror = 0
        for w, l in pairs:
            a, b = value_of(nm, w), value_of(nm, l)
            if a is None or b is None or (a == 0 and b == 0):
                continue
            seen += 1
            mirror += abs(a + b) <= tol
        if seen and mirror >= share * seen:
            out.add(nm)
    return out


def pair_adj(w, l, curves, names, half=()):
    """The winner's net curve shift for one match, before the scale:
    c(x_w) - c(x_l) for a per-player covariate, half that for a
    match-level one (match_level), so each is applied once per match."""
    adj = 0.0
    for nm in names:
        d = (curves[nm].get(bucket_of(nm, value_of(nm, w)), 0.0)
             - curves[nm].get(bucket_of(nm, value_of(nm, l)), 0.0))
        adj += 0.5 * d if nm in half else d
    return adj


def antisym(rows, names, folds=4, mode="add", quiet=False,
            scales=(0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0), half=None,
            detail=None):
    """Score the curves the way price.py actually APPLIES them, and ask
    whether the way it applies them is right.

    combined() nudges each player's row on its own.  price.py cannot do that
    -- two probabilities must sum to one -- so it applies k*(adj_a - adj_b)
    to A and the negative to B.  Antisymmetry is required (rule 9); the
    magnitude k is a separate claim, and this is where it is measured.  The
    grid below is in units where x1 is k = 1/2 (the original conservative
    choice) and x2 is k = 1, which is what price.py ships.

    Because the adjustment is antisymmetric it maps 0.5 -> 0.5 and one row
    per match is enough: the loser's row is 1 minus the winner's by
    construction, so scoring both would be scoring the same number twice.
    That is exactly the condition rule 9 demands before a winner-oriented
    evaluation is legitimate.

    A match-level covariate (match_level: elo_vs_model, price_only,
    rank_gap) enters at half weight, once per match, so every name is
    measured at the size it fitted and the scale grid means the same thing
    for all of them.  `half` overrides the detection: selftest passes an
    empty set to show the double count it guards against.

    Curves are fitted on each fold's TRAIN half only; the scale is read off
    the training rows too, and the honest column is the last one.

    `detail`, a dict when given, is filled with what was applied and what
    it scored, so a caller reports the harness's own numbers rather than
    recomputing them: "half" (the names applied once per match), "fixed"
    (scale -> log loss over every fold's test matches at that fixed scale),
    "matches" (how many that is), "pairs" (every match paired) and "q": for
    every match of match_pairs(rows), in that order, the winner's curved
    price at the LAST scale of the grid -- the shipped one when called with
    scales=(0, 2k), as loo, add and elo_after_curves call it -- from the
    curves fitted on the matches before its fold; None in the first block,
    which no fold tests.  They are the prices every fold-test number here
    is scored from, so a caller that pairs them with another price match by
    match uses this application, not a copy of it (rule 19).
    """
    pairs = match_pairs(rows)
    say = (lambda *_a, **_k: None) if quiet else print
    say(f"    application: {mode}")
    n = len(pairs)
    say(f"    {n:,} matches paired from {len(rows):,} player-rows")
    if half is None:
        half = match_level(pairs, names)
    if half:
        say(f"    match-level, applied once per match: {sorted(half)}")
    edges = [int(n * i / (folds + 1)) for i in range(folds + 2)]

    put = apply_logit if mode == "logit" else apply_curve

    def prices_at(chunk, curves, scale):
        # the winner's price in each match, k*(adj_w - adj_l) applied, a
        # match-level curve once per match (pair_adj)
        out = []
        for w, l in chunk:
            out.append(put(w["p"],
                           scale * pair_adj(w, l, curves, names, half) / 2.0))
        return out

    def nll(qs):
        tot = 0.0
        for q in qs:
            tot -= math.log(max(q, 1e-12))
        return tot / max(len(qs), 1)

    def loss_at(chunk, curves, scale):
        return nll(prices_at(chunk, curves, scale))

    hdr = "  ".join(f"x{s:g}".rjust(8) for s in scales)
    say(f"    {'fold':>6} {'n':>7}  {hdr}   {'best on train':>14}  {'that scale on test':>18}")
    tot_base = tot_half = tot_fitted = 0.0
    seen = 0
    per_fold = [[] for _ in scales]
    sizes = []
    if detail is not None:
        detail["q"] = [None] * n
    for i in range(1, folds + 1):
        train, test = pairs[:edges[i]], pairs[edges[i]:edges[i + 1]]
        if not test:
            continue
        curves = {nm: fit_curve([r for pr in train for r in pr], nm)[0]
                  for nm in names}
        qs = [prices_at(test, curves, s) for s in scales]
        cells = [nll(x) for x in qs]
        if detail is not None:
            detail["q"][edges[i]:edges[i + 1]] = qs[-1]
        best = min(scales, key=lambda s: loss_at(train, curves, s))
        on_test = loss_at(test, curves, best)
        for si, c in enumerate(cells):
            per_fold[si].append(c)
        sizes.append(len(test))
        row = "  ".join(f"{c:8.5f}" for c in cells)
        say(f"    {i:>6} {len(test):>7,}  {row}   {best:>14g}  {on_test:>18.5f}")
        tot_base += cells[scales.index(0.0)] * len(test)
        tot_half += loss_at(test, curves, 2.0) * len(test)      # k = 1
        tot_fitted += on_test * len(test)
        seen += len(test)
    # A per-fold scale chosen on train can sit at the edge of the grid while
    # one fold quietly disagrees, so also report every FIXED scale summed
    # over all folds, with how many folds it actually helps.  A constant
    # that helps 4/4 is a result; one that helps 3/4 by more is a coin toss.
    say()
    say(f"    {'fixed scale':>12} {'all folds':>10} {'vs x0':>9} {'folds helped':>13}")
    fixed = {}
    for si, sc in enumerate(scales):
        tot = sum(per_fold[si][j] * sizes[j] for j in range(len(sizes))) / seen
        fixed[sc] = tot
        helped = sum(1 for j in range(len(sizes))
                     if per_fold[si][j] < per_fold[scales.index(0.0)][j])
        say(f"    {sc:>12g} {tot:>10.5f} {tot - tot_base / seen:>+9.5f} "
              f"{helped:>10}/{len(sizes)}")
    if detail is not None:
        detail.update(half=set(half), fixed=fixed, matches=seen, pairs=n)
    say()
    say(f"    no curves                             {tot_base / seen:.5f}")
    say(f"    curves as price.py applies them (x2)  {tot_half / seen:.5f}"
          f"   ({(tot_half - tot_base) / seen:+.5f})")
    say(f"    scale chosen on train                 {tot_fitted / seen:.5f}"
          f"   ({(tot_fitted - tot_base) / seen:+.5f})")
    if quiet:
        # the last scale in the grid, which loo sets to the shipping one
        return sum(per_fold[-1][j] * sizes[j] for j in range(len(sizes))) / seen
    return (tot_half - tot_base) / seen, (tot_fitted - tot_base) / seen


# The curves price.py actually applies.  Each one earned its place on the
# rolling-fold antisymmetric harness (`antisym --logit`), not on its own
# single-split number, because near-substitutes cancel: `home` and `home_km`
# are individually positive and together worth exactly nothing.
#
# event_gwp and event_sets_lost were in it until 2026-12-10, and earned their
# place only through a leak: a round-robin row was keyed per ROUND, so a
# player's later group match overwrote the earlier one with its own result
# in it (features.key).  On the leak-free cache event_gwp is dead weight
# (+0.00001 to drop) and event_sets_lost hurts the set (-0.00008).  The
# in-event RATING update (price.event_context) is a separate layer and stays.
ADOPTED = ["matches_28d", "home", "age", "form_spw", "resid_prior", "entry"]

OUT = os.path.join(ROOT, "fitted_curves.json")
TRAITS = os.path.join(ROOT, "data", "player_traits.json")
PARAMS = os.path.join(ROOT, "fitted_params.json")


def _shipped_names():
    """The curves price.py applies: fitted_curves.json's, in its order
    (ADOPTED when there is no file).  `write <names>` can ship a set other
    than ADOPTED, and what ships is what the file holds."""
    try:
        with open(OUT) as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return list(ADOPTED)
    return list(doc["curves"]) if "curves" in doc else list(ADOPTED)


def _shipped_k():
    """The magnitude price.py applies, from fitted_curves.json (1.0 if unset)."""
    try:
        with open(OUT) as fh:
            return float(json.load(fh).get("k", 1.0))
    except (OSError, ValueError):
        return 1.0


def player_traits(rows, ev=None, conv=False):
    """pid -> the per-player residual traits a LIVE price reads.

    Live pricing has no walk-forward residual for a match that has not
    happened, so the trait it consumes is the player's mean residual over
    every cached row, shrunk by n/(n+TRAIT_K).  Every cached row is
    out-of-sample with respect to the fit that priced it, and a live match
    is after all of them, so this is the same quantity annotate_traits
    gives a historical row, evaluated at the end of the log.

    With conv=True (write() passes it when the conv curve is adopted) each
    player also gets `conv`, annotate_conv's mean over every term on file
    (conv_events, recomputed from the archive when `ev` is not given), for
    every player with CONV_MIN terms -- most of whom have no cached row,
    because their matches are qualifying and Challengers.
    """
    tot = collections.defaultdict(lambda: [0.0, 0])
    b5 = collections.defaultdict(lambda: [0.0, 0])
    surf = collections.defaultdict(lambda: [0.0, 0])
    recent = collections.defaultdict(lambda: [0.0, 0])
    last = max(r["day"] for r in rows) if rows else 0
    for r in rows:
        res = r["y"] - r["p"]
        tot[r["pid"]][0] += res; tot[r["pid"]][1] += 1
        if r.get("bo") == 5:
            b5[r["pid"]][0] += res; b5[r["pid"]][1] += 1
        surf[(r["pid"], r.get("surf"))][0] += res
        surf[(r["pid"], r.get("surf"))][1] += 1
        if last - r["day"] <= 365:
            recent[r["pid"]][0] += res; recent[r["pid"]][1] += 1
    out = {}
    for pid, (s, n) in tot.items():
        if n < TRAIT_MIN:
            continue
        e = {"resid_prior": round((s / n) * (n / (n + TRAIT_K)), 6), "n": n}
        s5, n5 = b5[pid]
        if n5 >= TRAIT_MIN:
            e["bo5_resid_prior"] = round((s5 / n5) * (n5 / (n5 + TRAIT_K)), 6)
            e["n5"] = n5
        sr, nr = recent[pid]
        if nr >= RECENT_MIN:
            e["resid_365"] = round((sr / nr) * (nr / (nr + RECENT_K)), 6)
            e["n365"] = nr
        sf = {}
        for (p2, sfc), (ss, ns) in surf.items():
            if p2 == pid and sfc and ns >= TRAIT_MIN:
                sf[sfc] = round((ss / ns) * (ns / (ns + TRAIT_K)), 6)
        if sf:
            e["surf"] = sf
        out[pid] = e
    if not conv:
        return out
    ev = conv_events() if ev is None else ev
    for pid, (days, cum) in ev.items():
        n = len(days)
        if n >= CONV_MIN:
            out.setdefault(pid, {}).update(
                conv=round(cum[n] / (n + CONV_K), 6), n_conv=n)
    return out


def write(rows, names=None, k=None, path=None):
    """Fit the adopted curves on the whole cache and write fitted_curves.json.

    Rule 7: write back what was actually used.  Until now this file was
    maintained by hand, which meant the note inside it described a state the
    code had moved on from -- it still claimed the curves were worth
    -0.0008 and closed 3% of the market gap, both superseded.  The note's
    first sentence is measured here, on the cache the curves are fitted
    from (antisym at k against no curves), so a rewrite cannot carry
    another cache's headline; the rest is the dated record.

    `k` is the magnitude price.py applies (its log-odds shift is 4*k*adj);
    it is written into the file so price.py and this harness cannot differ.
    A match-level curve (match_level) is listed under "match_level", which
    price.py applies at half weight; the list is the one antisym reports it
    applied, it is written only when there is one, and none of the shipped
    curves is.  `path` is where the file goes, fitted_curves.json unless
    given (selftest writes a synthetic curve elsewhere and prices from it).
    Also writes data/player_traits.json, the per-player residual traits a
    live price reads (player_traits), whenever a trait curve is adopted.
    """
    import datetime as dt
    names = names or ADOPTED
    k = _shipped_k() if k is None else k
    path = path or OUT
    info = {}
    antisym(rows, names, mode="logit", scales=(0.0, 2 * k), quiet=True,
            detail=info)
    half = sorted(info["half"])
    last = dt.date(2000, 1, 1) + dt.timedelta(days=max(r["day"] for r in rows))
    base, cur = info["fixed"][0.0], info["fixed"][2 * k]
    head = (f"Measured when this file was written, on the cache it was fitted "
            f"from ({len(rows):,} player-rows, events through {last}): the "
            f"{len(names)} curves at k={k:g} are worth {cur - base:+.5f} nats "
            f"out of sample, no curves {base:.5f} -> {cur:.5f} on "
            f"{info['matches']:,} test matches (antisym --logit: 4 rolling "
            f"folds, each fitted on the matches before it). ")
    curves, counts = {}, {}
    for nm in names:
        c, n = fit_curve(rows, nm)
        curves[nm] = {str(b): round(v, 6) for b, v in sorted(c.items())}
        counts[nm] = {str(b): v for b, v in sorted(n.items())}
    if any(nm in ("resid_prior", "bo5_resid_prior", "resid_365",
                  "resid_surface", "conv") for nm in names):
        tr = player_traits(rows, conv="conv" in names)
        with open(TRAITS, "w") as fh:
            json.dump(tr, fh)
        print(f"  wrote {TRAITS}  ({len(tr):,} players)")
    doc = {
        "k": k,
        "_note": head + (
            "Residual adjustments to a player's win probability, indexed by "
            "bucket. Fitted on walk-forward residuals (never on the data "
            "that fitted the ratings), shrunk toward zero by n/(n+%g), and "
            "validated on rolling time folds with the adjustment applied "
            "ANTISYMMETRICALLY and in LOG-ODDS, which is how price.py "
            "applies them. 2026-12-12: matches_28d, days_rest and comeback count "
            "tour-level qualifying and Challenger main-draw matches dated d-28..d-1 for an "
            "event starting on day d (features.qc_days: not the event's own qualifying, "
            "which the archive dates d, and not Challenger qualifying, read off the round "
            "codes in load.QUAL_ROUNDS -- Challenger quarter-finals count since 85f98dc). "
            "Against the main-tour count that is -0.00092 paired on 23,085 identical "
            "matches of 6dd6f4d's final cache, before review #115 (t -3.95, week -3.92, "
            "halves t -3.27 / -2.32; -0.00202 with a Q or LL entrant; not re-run after "
            "#115, which moves grass prices only and none of these counts); it was first "
            "measured as -0.00096 on 22,990 "
            "(t -4.2, halves t -3.4 / -2.5) before the qualifying/Challenger data were "
            "restored and with the quarter-finals dropped. 2026-12-12, late: review #115 "
            "(surface_pool Grass:Hard+Carpet, a293532) takes a player's grass contrast "
            "against his hard and carpet record only, so grass prices moved; refitted on "
            "its cache the six are worth -0.00440 (no curves 0.60663 -> 0.60223, 4 folds "
            "of 4; x2.5 = k 1.25 -0.00451 -- k stays 1); cost of dropping matches_28d "
            "+0.00167, age +0.00087, resid_prior +0.00080, entry +0.00028, form_spw "
            "+0.00023, home +0.00013; re-added, event_gwp +0.00000 and event_sets_lost "
            "+0.00008. Before #115 the six refitted on the restored "
            "data (57,722 player-rows = 28,861 matches) were worth -0.00441 (no curves "
            "0.60707 -> 0.60266, 4 folds of 4; x2.5 = k 1.25 -0.00454, and k=1.25 against "
            "k=1 measured paired on the same 23,089 test matches -0.00014 at t -1.1, week "
            "t -1.0, halves t -1.0 / -0.5 (acc-qc's cache, earlier the same day, gave "
            "-0.00015) -- k stays 1). Cost of dropping "
            "(2026-12-12, before #115): matches_28d +0.00171, age +0.00084, resid_prior "
            "+0.00083, entry +0.00029, form_spw +0.00022, home +0.00012; re-added, "
            "event_gwp -0.00000 and "
            "event_sets_lost +0.00008. conv in place of resid_prior measured -0.00073 and "
            "was NOT adopted (t -1.1 on the first half; see conv_events). "
            "SIX curves since 2026-12-10: worth -0.00403 nats out of sample "
            "(data through 2026-11-24, 57,484 player-rows, 4 folds of 4; no curves 0.60836 -> "
            "0.60433; k=1.25 -0.00400, k=1.5 -0.00357, the train-chosen scale 0.60463 -- k "
            "stays 1). Cost of dropping (2026-12-10): entry +0.00097, age +0.00090, "
            "resid_prior +0.00080, matches_28d +0.00079, form_spw +0.00017, home +0.00014. "
            "event_gwp and event_sets_lost were dropped that day: both had earned their "
            "place only through a ROUND-ROBIN LEAK (features.key was one row per player per "
            "round, so a later group match overwrote the earlier one with its own result in "
            "it, 837 rows). On the leak-free cache event_gwp adds -0.00001 and "
            "event_sets_lost +0.00008 (re-asked every chain, `curves.py add`); dropping both "
            "is -0.00009 at t -0.8 on 22,984 identical matches. The eight-curve figures below "
            "were all measured with that leak in the cache and overstate the layer: "
            "-0.00539 (2026-12-07, data through "
            "2026-11-24, 57,470 player-rows; -0.00530 on 2026-11-11, data through 2026-11-08; "
            "-0.00541 on 2026-09-15 at the 7-day cadence "
            "with the age-dependent prior, -0.00738 with the flat own prior, "
            "-0.00807 at 21 days, -0.00999 at 91 -- each improvement to the rating layer "
            "leaves the curves less to correct) at the shipped magnitude (k=1), 4 folds "
            "of 4; the scale chosen on each fold's train half scores worse "
            "(0.60304 against 0.60296), so the natural value stays. Cost of dropping "
            "(2026-12-07): event_gwp +0.00097, entry +0.00096, age +0.00089, "
            "resid_prior +0.00083, matches_28d +0.00079, event_sets_lost +0.00028, "
            "form_spw +0.00023, home +0.00014 (2026-11-11: entry +0.00100, event_gwp "
            "+0.00092, age +0.00084, resid_prior +0.00084, matches_28d +0.00080, "
            "event_sets_lost +0.00026, form_spw +0.00024, home +0.00013; "
            "2026-09-15: entry +0.00100, age "
            "+0.00091, event_gwp +0.00090, resid_prior +0.00088, matches_28d +0.00083, "
            "form_spw +0.00026, event_sets_lost +0.00022, home +0.00015) -- entry "
            "and event_gwp are the largest and age has more than halved since the age-dependent "
            "prior, which is that prior doing what it was built to do. EIGHT curves since 2026-09-12: entry "
            "(how the player got into the draw: qualifiers beat their price, "
            "protected-ranking entrants miss it, as read then; the 2026-12-12 fit "
            "has them beating their price, +0.0042) adds -0.00058 on top of the "
            "seven and costs +0.00058 to drop; live prices take it from the "
            "--entry flag / the app control, or from the player's earlier "
            "rows at the event when the archive carries a code, else unknown "
            "and no adjustment (the reconstructed feed carries the code since 2026-09-14). "
            "Measured 2026-09-12 and REJECTED in company: resid_365 (the "
            "player's residual over the last 365 days only, -0.00131 alone, "
            "+0.00092 when added: a substitute for resid_prior) and "
            "resid_surface (the residual on this surface only, -0.00038 alone, "
            "+0.00119 when added). Refitted 2026-09-11 against "
            "residuals priced through the CLI's own path (price.serve_probs: "
            "surface with the recent-form carry-over, in-event update, air "
            "density, the qual/Challenger supplement, age multipliers "
            "(0.50, 0.85); three-stage serve OFF). SEVEN curves: the seventh, "
            "resid_prior, is the player's own mean walk-forward residual over "
            "their prior matches, shrunk by n/(n+40) -- does this player beat "
            "the point model -- split-half reliability 0.39 for players with "
            "40+ rows; it adds -0.00166 on top of the other six and costs "
            "+0.00166 to drop; live prices read it from data/player_traits.json. "
            "Cost of dropping each from the set: age +0.00255, resid_prior "
            "+0.00166, matches_28d +0.00146, event_gwp +0.00092, form_spw "
            "+0.00074, home +0.00018, event_sets_lost +0.00016. "
            "Measured 2026-09-11 and REJECTED in company: rank_gap (+0.00077 "
            "when added), seeded (+0.00035), bo5_resid_prior (+0.00007), "
            "log_rank (-0.00012, not worth a stale live input), elo_vs_model "
            "and opp_lefty (hurt alone), bo_diff_prior (hurts alone); entry "
            "type ADDS -0.00047 but cannot be known live before a player's "
            "first match at an event, so it waits for a draw source. "
            "2026-12-12: those rank_gap and elo_vs_model figures, like every "
            "match-level candidate's before that day, were measured with the "
            "curve applied twice per match (curves.match_level). Applied once "
            "onto the six: elo_vs_model -0.00073 (-0.00066 on the cache priced "
            "with the full history), which no live price can use while "
            "price.py has no Elo (tools/eloterm.py); rank_gap +0.00031 "
            "(+0.00044), still rejected. "
            "REJECTED, each because it makes the SET worse or adds nothing: "
            "event_matches (raw wins banked -- the signal is margin, not "
            "count), bp_form (break points saved: clutch is noise), "
            "event_opp_rank, career_matches, career_pts, home_km, "
            "rank_change, peak_gap. The last three are all the same trend "
            "signal `age` already carries."
            % SHRINK_K),
        "shrink_k": SHRINK_K,
        "buckets": {nm: BUCKETS[nm] for nm in names},
        "curves": curves,
        "n": counts,
    }
    if half:
        doc["match_level"] = half
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1)
    print(f"  wrote {path}")
    print(f"    the note opens with this cache's figure: {cur - base:+.5f} at "
          f"k={k:g}, no curves {base:.5f} -> {cur:.5f} on "
          f"{info['matches']:,} test matches")
    for nm in names:
        tot = sum(counts[nm].values())
        print(f"    {nm:<18} {len(curves[nm])} buckets, {tot:,} rows"
              + ("  (match-level: half weight)" if nm in half else ""))
    return doc


def forward(rows, base, cands, k=None, folds=4):
    """What does each candidate add ON TOP of the adopted set, alone?

    The complement of leave_one_out.  Dropping a candidate from a pool that
    contains its near-substitutes always looks good -- the 2026-09-11 pool
    of six candidates was 0.005 WORSE than the six adopted curves alone, and
    every ranking-shaped candidate "hurt" it -- so the question that can
    adopt one is what it adds to the shipped set by itself.

    A match-level candidate (elo_vs_model, price_only, rank_gap) is applied
    once per match, as antisym applies it; the line says so, from what
    antisym reports it applied.
    """
    k = _shipped_k() if k is None else k
    full = antisym(rows, base, folds=folds, mode="logit", scales=(0.0, 2 * k),
                   quiet=True)
    print(f"\n  {'added':<20} {'set with it':>15} {'gain from adding':>18}")
    print(f"  {'(nothing)':<20} {full:>15.5f} {'':>18}")
    out = {}
    for nm in cands:
        info = {}
        v = antisym(rows, base + [nm], folds=folds, mode="logit",
                    scales=(0.0, 2 * k), quiet=True, detail=info)
        out[nm] = v - full
        verdict = ("ADDS" if v - full < -1e-5 else
                   "nothing" if v - full < 1e-5 else "HURTS")
        print(f"  {nm:<20} {v:>15.5f} {v - full:>+18.5f}  {verdict}"
              + ("  (match-level: once per match)" if nm in info["half"]
                 else ""))
    return out


def leave_one_out(rows, names, k=None, folds=4):
    """What does each curve add ON TOP OF the others, and what does it cost
    to drop it?

    A curve that scores well alone can be worth nothing in company -- `home`
    and `home_km` are individually positive and jointly worth zero.  The
    only question that decides whether a curve ships is what the set loses
    without it.
    """
    k = _shipped_k() if k is None else k
    full = antisym(rows, names, folds=folds, mode="logit", scales=(0.0, 2 * k),
                   quiet=True)
    print(f"\n  {'dropped':<20} {'set without it':>15} {'cost of dropping':>18}")
    print(f"  {'(nothing)':<20} {full:>15.5f} {'':>18}")
    out = {}
    for nm in names:
        # dropping the only curve leaves none, which antisym scores as the
        # uncurved price (until 2026-12-12 it was taken as a loss of 0.0)
        rest = [x for x in names if x != nm]
        v = antisym(rows, rest, folds=folds, mode="logit",
                    scales=(0.0, 2 * k), quiet=True)
        out[nm] = v - full
        verdict = ("earns it" if v - full > 1e-5 else
                   "DEAD WEIGHT" if v - full > -1e-5 else "HURTS THE SET")
        print(f"  {nm:<20} {v:>15.5f} {v - full:>+18.5f}  {verdict}")
    return out


def selftest(n=30000, beta=0.06, seed=2026):
    """The harness must size a match-level curve and a per-player curve
    alike, and a live price must apply what the harness writes.  Synthetic,
    so no cache is needed, and run through the functions `antisym`, `add`,
    `loo` and `write` run -- never a copy of their arithmetic.

    Two covariates carry the SAME true effect, a log-odds shift of
    4*beta*s(x) with s a step of -1, 0 or +1.  One is per-player: each side
    has its own draw u, and the shift is 4*beta*(s(u_a) - s(u_b)).  The
    other is its match-level twin: one draw v per match, seen as +v by one
    side and -v by the other, and the shift is 4*beta*s(v).

    antisym scores each on its rolling folds (curves fitted on each fold's
    earlier matches) at every scale of its grid (x2 is k = 1).  Both must
    be best near x2, at the same scale, and antisym must report the twin,
    and only the twin, as applied once per match; forward (`add`) must
    label it so, and leave_one_out (`loo`) must charge for dropping each
    what `add` credits for adding it.  The check has teeth: told to apply
    nothing at half weight, antisym finds the twin best at x1 -- the double
    count that sat in the harness until 2026-12-12 (`add elo_vs_model`
    +0.00048 HURTS for a -0.00073 gain).

    Rule 19: write() puts each curve in a file and price.py prices from
    that file.  A's price.player_curve_adj minus B's must equal pair_adj
    with the half weight antisym applied, on every synthetic match, so a
    file that loses the "match_level" tag (and would apply the twin twice
    live) fails here.

    And `curves.py write` (write_command) must keep fitted_params.json's
    elo_after_curves byte for byte when no curve value moves, and drop it,
    saying `curves.py elo` is needed, when one does: k, or a fitted value
    at the same k -- checked on a stand-in file in a temporary directory,
    never the shipped one.
    """
    import contextlib
    import io
    import random
    import tempfile
    import price as P
    rng = random.Random(seed)
    step = (lambda x: -1.0 if x < -0.5 else 1.0 if x >= 0.5 else 0.0)
    edges = [-9, -0.5, 0.5, 9]
    names = ("_selftest_player", "_selftest_match")
    for nm in names:
        BUCKETS[nm] = edges
    shipped = dict(P._FC)            # mutated in place below, restored after
    tmp = tempfile.TemporaryDirectory()
    bad = 0

    def check(ok, msg):
        nonlocal bad
        bad += not ok
        print(f"  {msg}   {'ok' if ok else 'FAIL'}")

    try:
        best = {}
        for nm in names:
            rows = []
            for i in range(n):
                p = rng.uniform(0.4, 0.6)
                if nm == "_selftest_player":
                    xa, xb = rng.uniform(-1, 1), rng.uniform(-1, 1)
                    z = 4.0 * beta * (step(xa) - step(xb))
                else:
                    xa = rng.uniform(-1.5, 1.5)
                    xb = -xa
                    z = 4.0 * beta * step(xa)
                q = 1.0 / (1.0 + math.exp(-(_logit(p) + z)))
                a_won = rng.random() < q
                ra = {"day": i // 50, "p": p, "y": int(a_won), "pid": 2 * i,
                      "f": {nm: xa}}
                rb = {"day": i // 50, "p": 1 - p, "y": int(not a_won),
                      "pid": 2 * i + 1, "f": {nm: xb}}
                rows += [ra, rb] if a_won else [rb, ra]
            want = {nm} if nm == "_selftest_match" else set()

            # the harness itself, at every scale of its grid
            info = {}
            antisym(rows, [nm], mode="logit", quiet=True, detail=info)
            best[nm] = min(info["fixed"], key=info["fixed"].get)
            check(info["half"] == want,
                  f"{nm:<17} antisym applies it once per match: "
                  f"{bool(info['half'])!s:<5} (expected {bool(want)})")
            if want:
                twice = {}
                antisym(rows, [nm], mode="logit", quiet=True, half=set(),
                        detail=twice)
                best["doubled"] = min(twice["fixed"], key=twice["fixed"].get)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                gain = forward(rows, [], [nm], k=1.0)[nm]
            said = "(match-level: once per match)" in out.getvalue()
            check(said == bool(want),
                  f"{nm:<17} `add` labels it match-level: {said!s:<5} "
                  f"(expected {bool(want)})")
            with contextlib.redirect_stdout(io.StringIO()):
                cost = leave_one_out(rows, [nm], k=1.0)[nm]
            check(gain < 0 and abs(gain + cost) < 1e-12,
                  f"{nm:<17} `add` gains {gain:+.5f}, `loo` costs "
                  f"{cost:+.5f} to drop it")

            # the live path: price.py reading the file write() wrote
            path = os.path.join(tmp.name, "fitted_curves.json")
            with contextlib.redirect_stdout(io.StringIO()):
                write(rows, [nm], k=1.0, path=path)
            with open(path) as fh:
                doc = json.load(fh)
            P._FC.clear()
            P._FC.update(doc)
            got = {nm: {int(b): v for b, v in doc["curves"][nm].items()}}
            diff = max(abs(P.player_curve_adj(w["f"])
                           - P.player_curve_adj(l["f"])
                           - pair_adj(w, l, got, [nm], info["half"]))
                       for w, l in match_pairs(rows))
            check(diff < 1e-12,
                  f"{nm:<17} price.py from write()'s file, A - B == harness: "
                  f"max |diff| {diff:.1e}")
        gap = abs(best["_selftest_match"] - best["_selftest_player"])
        check(gap <= 0.5 and all(1.5 <= best[nm] <= 2.5 for nm in names),
              f"antisym's best scale: per-player x{best['_selftest_player']:g}"
              f", match-level x{best['_selftest_match']:g} (x2 is k = 1)")
        # and the check has teeth: the old double count must fail it
        check(best["doubled"] <= 1.0,
              f"match-level applied twice instead: best x{best['doubled']:g}"
              f" -- the double count this guards against")

        # `curves.py write` and elo_after_curves, on a stand-in
        # fitted_params.json beside the file the last name's write() just
        # wrote: the same rows and k again move no curve value, so the block
        # stays byte for byte; k 1.25 moves k, so it goes, and the command
        # says to run `curves.py elo`.  So must a write at that same k whose
        # fitted values move: the covariate's sign flipped swaps the outer
        # buckets' values (a write_command that compared k alone passed the
        # first two cases)
        params = os.path.join(tmp.name, "fitted_params.json")

        def stand_in():
            with open(params, "w") as fh:
                json.dump({"form_scale": 0.7,
                           "elo_after_curves": {"k": 1.0}}, fh, indent=2)
            with open(params, "rb") as fh:
                return fh.read()

        def dropped(rws, k):
            stand_in()
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                moved = write_command(rws, [nm], k=k, path=path,
                                      params=params)
            with open(params) as fh:
                left = json.load(fh)
            return (moved and left == {"form_scale": 0.7}
                    and "python3 tools/curves.py elo" in said.getvalue())

        was = stand_in()
        with contextlib.redirect_stdout(io.StringIO()):
            moved = write_command(rows, [nm], k=1.0, path=path, params=params)
        with open(params, "rb") as fh:
            kept = not moved and fh.read() == was
        gone = dropped(rows, 1.25)
        flipped = [dict(r, f={nm: -r["f"][nm]}) for r in rows]
        gone_v = dropped(flipped, 1.25)
        check(kept and gone and gone_v,
              f"`write` keeps elo_after_curves when no curve value moves: "
              f"{kept!s:<5} drops it and asks for `curves.py elo` when k "
              f"moves: {gone!s:<5} when a fitted value moves at the same "
              f"k: {gone_v}")
    finally:
        for nm in names:
            BUCKETS.pop(nm, None)
        P._FC.clear()
        P._FC.update(shipped)
        tmp.cleanup()
    print("  curve harness and live price apply match-level and per-player "
          "curves alike: " + ("PASS" if not bad else f"FAIL ({bad})"))
    return 1 if bad else 0


def elo_after_curves(rows, names=None, k=None, folds=4):
    """The margin over each Elo of the price that SHIPS: the walk-forward
    price WITH the residual curves, on backtest.py's test half.

    backtest.py scores the model against both Elos before the curves; the
    harness cannot apply them, since they are fitted on its residuals.
    Here the curves that ship (fitted_curves.json's) are fitted on each
    rolling fold's earlier matches and applied to the next fold at
    price.py's magnitude, so every test match has an out-of-sample curved
    price.  Those prices are antisym's own (detail["q"]), the ones
    `antisym --logit` scores, so the two cannot apply the curves
    differently (rule 19).  The Elos are backtest's own, with the
    constants it tuned on its train half (fitted_params.json), walked over
    the same records (from records_from, the year backtest.py was given),
    and joined to the cache match by match.

    Nothing is written unless the matches are backtest's test half: as
    many as its test_matches, on which both Elos score exactly its
    elo_log_loss and elo_surface_log_loss.  Otherwise the numbers would sit
    in the app beside backtest's and describe another set or another Elo.

    Writes the result to fitted_params.json as elo_after_curves.  A new
    walk can move the prices it measured, and a new cache or new curves
    the curved prices, so backtest.py and `curves.py build` drop it, and
    `curves.py write` does when it moves a curve value (write_command); the
    refit chain runs this after them.
    """
    import datetime as dt
    import backtest as B
    names = names or _shipped_names()
    k = _shipped_k() if k is None else k
    fp = B._FP
    need = ("test_cut_day", "test_matches", "elo_k", "elo_log_loss",
            "elo_surface_k", "elo_surface_shape", "elo_surface_blend",
            "elo_surface_log_loss")
    if any(fp.get(x) is None for x in need):
        sys.exit("fitted_params.json has no surface Elo or test cut -- run "
                 "backtest.py first")
    cut = fp["test_cut_day"]

    # out-of-sample curved prices, fold by fold: antisym's own, at the
    # shipped scale.  The sum is a guard that they are the prices it scored.
    pairs = match_pairs(rows)
    info = {}
    theirs = antisym(rows, names, folds=folds, mode="logit",
                     scales=(0.0, 2 * k), quiet=True, detail=info)
    q = info["q"]
    tested = [x for x in q if x is not None]
    mine = -sum(math.log(max(x, 1e-12)) for x in tested) / max(len(tested), 1)
    if len(q) != len(pairs) or abs(mine - theirs) > 1e-9:
        sys.exit(f"antisym's per-match prices ({len(q):,} for {len(pairs):,} "
                 f"matches) score {mine:.8f} on its fold tests and antisym "
                 f"reports {theirs:.8f}: they are not the prices it scored "
                 f"(rule 19)")

    # the Elos, as backtest walks them, joined to the cache in order
    y0 = fp.get("records_from", 2005)
    recs = B.records(y0, None)
    supp = B._supplement(recs, None)
    elos = {"plain": B.elo_baseline(recs, k=fp["elo_k"], supp=supp),
            "surface": B.elo_blend(
                B.elo_surface(recs, fp["elo_surface_k"],
                              fp["elo_surface_shape"], supp=supp),
                fp["elo_surface_blend"])}
    pos = collections.defaultdict(list)
    for i, r in enumerate(recs):
        pos[r[0], r[1], r[2]].append(i)
    used = collections.Counter()
    test, lost = [], 0
    for j, (w, l) in enumerate(pairs):
        key = (w["day"], w["pid"], l["pid"])
        if used[key] >= len(pos.get(key, ())):
            lost += 1
            continue
        i = pos[key][used[key]]
        used[key] += 1
        if w["day"] >= cut and q[j] is not None:
            test.append((i, w["p"], q[j]))
    early = sum(1 for j, (w, _l) in enumerate(pairs)
                if q[j] is None and w["day"] >= cut)
    if lost or early:
        print(f"    ! {lost:,} cached matches not in the records, {early:,} "
              f"test matches before the first fold (no curved price)")

    # backtest's test half and backtest's Elos, or nothing is written
    eps = {nm: [e[i] for i, _p, _q in test] for nm, e in elos.items()}
    bad = []
    if len(test) != fp["test_matches"]:
        bad.append(f"{len(test):,} test matches here, {fp['test_matches']:,} "
                   f"in backtest's test half (test_matches)")
    for nm, key in (("plain", "elo_log_loss"),
                    ("surface", "elo_surface_log_loss")):
        ll = B.logloss(eps[nm]) if eps[nm] else float("nan")
        if not abs(ll - fp[key]) <= 1e-12:
            bad.append(f"the {nm} Elo scores {ll:.12f} on them, backtest "
                       f"{fp[key]:.12f} ({key})")
    if bad:
        sys.exit("elo_after_curves NOT written: these are not backtest's "
                 "test matches and Elos.\n  " + "\n  ".join(bad) + "\n"
                 f"  Records from {y0} (records_from); rebuild the cache "
                 f"(`curves.py build`) after the backtest it is measured "
                 f"against.")

    p0 = [p for _i, p, _q in test]
    p1 = [x for _i, _p, x in test]
    wk = [recs[i][0] // 7 for i, _p, _q in test]
    half = len(test) // 2
    gain, gain_t = B.paired_t(p0, p1)
    print(f"    the shipped price against each Elo on backtest's test half "
          f"(day {cut}+): {len(test):,} matches, as many as backtest scored, "
          f"on which both Elos score its log losses")
    print(f"    model {B.logloss(p0):.5f} before the curves, "
          f"{B.logloss(p1):.5f} with them out of sample ({-gain:+.5f}, "
          f"t {gain_t:+.2f})")
    print(f"\n    {'':<22} {'log loss':>9}  {'before':>8} {'t':>6}  "
          f"{'AFTER':>8} {'t':>6} {'week t':>7}")
    out = {"test_matches": len(test), "model_log_loss": B.logloss(p0),
           "model_curves_log_loss": B.logloss(p1), "curves": names, "k": k}
    for nm, ep in eps.items():
        mb, tb = B.paired_t(ep, p0)
        ma, ta = B.paired_t(ep, p1)
        wt = B.clustered_t(ep, p1, wk)
        # both halves, before and after the curves (rules 32, 33)
        halves = []
        for s in (slice(None, half), slice(half, None)):
            hb = B.paired_t(ep[s], p0[s])
            ha = B.paired_t(ep[s], p1[s])
            halves.append({"n": len(ep[s]), "margin_before": hb[0],
                           "t_before": hb[1], "margin": ha[0], "t": ha[1]})
        out[nm] = {"log_loss": B.logloss(ep), "margin_before": mb,
                   "t_before": tb, "margin": ma, "t": ta, "t_week": wt,
                   "halves": halves}
        lbl = (f"Elo, K={fp['elo_k']}" if nm == "plain" else
               "Elo, surface-blended")
        print(f"    {lbl:<22} {B.logloss(ep):>9.5f}  {mb:>+8.5f} {tb:>+6.2f}  "
              f"{ma:>+8.5f} {ta:>+6.2f} {wt:>+7.2f}")
        for nm_h, hh in zip(("earlier", "later"), halves):
            print(f"      {nm_h + ' half':<20} {hh['n']:>9,}  "
                  f"{hh['margin_before']:>+8.5f} {hh['t_before']:>+6.2f}  "
                  f"{hh['margin']:>+8.5f} {hh['t']:>+6.2f}")
    print("\n    margin: Elo's log loss minus the price's, so t > 0 is the "
          "model ahead; AFTER is with the curves; the halves are the test "
          "half's earlier and later matches (n in the log-loss column)")
    out["computed"] = dt.date.today().isoformat()
    out["note"] = ("The price that ships (walk-forward model plus the "
                   "residual curves, fitted on earlier rolling folds and "
                   "applied out of sample at price.py's magnitude) against "
                   "each Elo on backtest's test half; margin = Elo's log "
                   "loss minus the price's, t paired, t_week clustered by "
                   "tournament week, halves = the test half's earlier and "
                   "later matches, before and after the curves. Written by "
                   "`tools/curves.py elo` only when its matches and Elos "
                   "are backtest's; backtest.py and `curves.py build` drop "
                   "it, and `curves.py write` when it moves a curve value, "
                   "since each can move what it measured.")
    path = os.path.join(ROOT, "fitted_params.json")
    with open(path) as fh:
        cur = json.load(fh)
    cur["elo_after_curves"] = out
    with open(path, "w") as fh:
        json.dump(cur, fh, indent=2)
    print(f"    wrote elo_after_curves to {path}")
    return out


def drop_elo_after_curves(why, path=None):
    """Take elo_after_curves out of fitted_params.json: it measured prices
    that `why` has just changed.  Called by the `build` command and by
    write_command when a curve value moved, never inside build_cache or
    write, so a scratch cache or a curve file written elsewhere leaves the
    shipped numbers alone.  `path` (fitted_params.json unless given) is for
    selftest.  True when there was a block to drop."""
    path = path or PARAMS
    try:
        with open(path) as fh:
            cur = json.load(fh)
    except (OSError, ValueError):
        return False
    if cur.pop("elo_after_curves", None) is None:
        return False
    with open(path, "w") as fh:
        json.dump(cur, fh, indent=2)
    print(f"  dropped elo_after_curves from {path}: {why}, so it would be "
          f"stale.  `python3 tools/curves.py elo` is needed to measure it "
          f"again.")
    return True


def _read_json(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def curve_values(doc):
    """Everything in a fitted_curves.json but its note: k, shrink_k, the
    buckets, every curve's values and row counts, and the match-level list
    -- what price.py applies and what elo_after_curves measured.  None when
    there is no file."""
    if doc is None:
        return None
    return {key: v for key, v in doc.items() if key != "_note"}


def write_command(rows, names=None, k=None, path=None, params=None):
    """`curves.py write`: write(), then keep or drop fitted_params.json's
    elo_after_curves, which measured the curved price.

    A write that moves any curve value (curve_values: k, a bucket, a fitted
    value or its row count, the set) leaves the block stale, so it is
    dropped and the command says `curves.py elo` is needed.  A write that
    leaves every curve value as it was -- the documented "edit the _note
    template, then run curves.py write", which changes only the note --
    keeps the block byte for byte: until 2026-12-12 every write dropped it,
    and the docs pass had to put it back by hand.  `path` and `params` (the
    shipped files unless given) are for selftest.  True when the curves
    changed.
    """
    path = path or OUT
    params = params or PARAMS
    before = curve_values(_read_json(path))
    write(rows, names, k=k, path=path)
    if before is not None and curve_values(_read_json(path)) == before:
        has = "elo_after_curves" in (_read_json(params) or {})
        print("  every curve value is as it was (only the note can have "
              "changed), so "
              + (f"elo_after_curves in {params} still measures these "
                 f"curves: kept" if has else
                 f"there is no elo_after_curves in {params} to keep"))
        return False
    if not drop_elo_after_curves("the curves it applied were rewritten",
                                 path=params):
        print(f"  the curves changed and {params} has no elo_after_curves: "
              f"`python3 tools/curves.py elo` is needed to measure it")
    return True


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "fit"
    if cmd == "elo":
        elo_after_curves(load_cache())
        return 0
    if cmd == "loo":
        args = sys.argv[2:]
        k = None
        for a in args:
            if a.startswith("--k="):
                k = float(a[4:])
        names = [a for a in args if not a.startswith("-")] or ADOPTED
        kk = _shipped_k() if k is None else k
        print(f"leave-one-out over {names}, at k={kk:g} (price.py's magnitude):")
        leave_one_out(load_cache(), names, k=k)
        return 0
    if cmd == "add":
        args = sys.argv[2:]
        k = None
        for a in args:
            if a.startswith("--k="):
                k = float(a[4:])
        cands = [a for a in args if not a.startswith("-")]
        kk = _shipped_k() if k is None else k
        print(f"forward selection onto {ADOPTED}, at k={kk:g}:")
        forward(load_cache(), ADOPTED, cands, k=k)
        return 0
    if cmd == "write":
        args = sys.argv[2:]
        k = None
        for a in args:
            if a.startswith("--k="):
                k = float(a[4:])
        names = [a for a in args if not a.startswith("-")] or None
        write_command(load_cache(), names, k=k)
        return 0
    if cmd == "antisym":
        rows = load_cache()
        args = sys.argv[2:]
        mode = "logit" if "--logit" in args else "add"
        # no names: the curves price.py ships.  Until 2026-12-12 the default
        # was three names, two of them dropped curves, so the documented
        # command scored a layer that does not ship (-0.00082, not -0.00403)
        names = [a for a in args if not a.startswith("-")] or list(ADOPTED)
        print(f"antisymmetric application of {names}, rolling folds:")
        antisym(rows, names, mode=mode)
        return 0
    if cmd == "combined":
        rows = load_cache()
        names = sys.argv[2:] or list(ADOPTED)
        print(f"combined curves {names}, rolling folds:")
        combined(rows, names)
        return 0
    if cmd == "build":
        build_cache()
        drop_elo_after_curves("the residual cache it measured was rebuilt")
        return 0
    if cmd == "selftest":
        return selftest()
    if cmd == "reliability":
        rows = load_cache()
        print("split-half reliability of a player's own residual mean "
              "(rule 17):")
        for lbl, (n, r_, full) in trait_reliability(rows).items():
            if r_ is None:
                print(f"  {lbl:<14} too few players ({n})")
            else:
                print(f"  {lbl:<14} {n:>5} players with 40+ rows   "
                      f"split-half r {r_:+.3f}   full-sample reliability "
                      f"{full:.3f}")
        return 0
    rows = load_cache()
    print(f"{len(rows):,} cached player-rows")
    names = sys.argv[2:] or list(BUCKETS)
    results = {}
    for n in names:
        if n not in BUCKETS:
            print(f"  unknown covariate {n!r}")
            continue
        results[n] = report(rows, n)
    print("\n  summary (out-of-sample change in log loss; negative is better)")
    for n, d in sorted((k, v) for k, v in results.items() if v is not None):
        print(f"    {n:<18} {d:+.5f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
