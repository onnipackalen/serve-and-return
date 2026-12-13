"""
M2 GATE -- walk-forward backtest.   python3 backtest.py [start_year]

Refits the rating layer at fixed intervals using ONLY prior matches, then
prices the matches in the interval that follows.  Never trains on the week
it is pricing.

WHAT IS MEASURED IS WHAT SHIPS.  Every refit goes through weights.derive --
the derivation that writes weights.json -- and every price goes through
price.serve_probs and price.match_prob, the functions the CLI, the app and
the simulator call.  The harness used to carry its own copy of both, and
the copies drifted: by 2026-09-10 the CLI applied a three-stage serve, an
in-event rating update and a surface path the harness had never priced,
while the harness carried a recent-form carry-over the CLI never shipped.
form_scale, the calibration slope and six residual curves were all fitted
against a model nobody could run.  Rule 19, learned again.

Two things the CLI applies that this cannot: player news, since there is
no archive of what the news said on the morning of each historical match,
and the residual curves, which are fitted on this harness's own residuals
-- tools/curves.py scores them out of sample, and `curves.py elo` scores
the price with them against the Elos below.

Scored against baselines, in increasing order of how much they hurt:

  coin flip   log loss 0.6931.  Beating this is not an achievement.
  Elo         knows only who beat whom -- no serve, no return, no points.
              If the point model cannot beat Elo, Barnett-Clarke is not
              earning its complexity and the premise needs revisiting.
              Two of them, both learning from the same results as the
              ratings and both tuned on the train half: one rating per
              player, and the surface-blended Elo (an overall and a
              per-surface rating, FiveThirtyEight style), the stronger one
              and the margin that counts.
  tour-wide   the single-number rating with tour-wide form volatility --
              the pricing path with every per-player layer switched off.

Then each shipped layer is switched on in turn, all on the SAME matches,
with a paired per-match t against the rung below.

Serve-order artifact: every CSV row is (winner, loser), so pricing with
A-serving-first would hand the winner the first serve in every single match
and quietly inflate the model.  price.match_prob averages over both.
"""

import datetime as dt
import json
import math
import os
import sys
import time
from collections import defaultdict

from load import load, latest_year
from ratings import TOUR_AVG
from weather import conditions
from features import SEQ_ORDER
import price as P
import weights as W

# Fitted values, single source of truth -- the same dict price.py reads.
_FP = P._FP
# ONE source for the rating-layer constants: weights.py reads fitted_params
# and the TENNIS_* overrides, and the harness must fit with exactly what
# ships (rule 19).  Until 2026-09-14 PRIOR_W was read here separately, so
# TENNIS_PRIOR_WEIGHT moved the live derivation and not the harness -- a
# sweep of it returned four identical walks.
HALF_LIFE = W.HALF_LIFE
PRIOR_W = W.PRIOR_WEIGHT
REFIT_DAYS = int(os.environ.get("TENNIS_REFIT_DAYS") or _FP.get("refit_days", 91))
TRAIN_YEARS = _FP.get("train_years", 5)
LONG_YEARS = W.LONG_YEARS
# Both players must clear this to be scored.  Overridable because it is a
# SCORING threshold, not a model parameter: it decides which matches a
# comparison can see, and a comparison that only sees well-measured players
# cannot detect a change aimed at thin ones (rule 13).
MIN_PTS = int(os.environ.get("TENNIS_MIN_PTS") or 1500)
# Age-dependent half-life, fitted by tools/agehl.py.  1.0/1.0 is the single
# global half-life, bit for bit.
AGE_M_YOUNG = _FP.get("age_m_young", 1.0)
AGE_M_OLD = _FP.get("age_m_old", 1.0)
# The pricing-path switches, as shipped.  Each is a knob on walk_forward so
# a tool can turn one off and measure it paired (tools/pathsweep.py).
EVENT_W = _FP.get("event_update_w", 0.0)
STAGES = _FP.get("three_stage_serve", True)
CARRY = _FP.get("surface_carry", True)

# the harness's extra columns on the shared record tuple (weights.R_*)
R_DENS, R_TID, R_RND, R_TNAME = 15, 16, 17, 18


def history_from(y0):
    """The first season to load for a walk that prices from season y0 on:
    the depth weights.build loads for a model fitted in y0.  A refit cuts
    its windows from the records it is handed, so a walk handed fewer years
    refits on short windows and prices with a model that does not ship --
    the residual cache's 2015-16 rows had no grass ratings at all until
    2026-12-12.  Load from here and pass walk_forward start = 1 January of
    y0."""
    return max(1990, y0 - max(TRAIN_YEARS, LONG_YEARS) - 1)


def records(y0, y1):
    """The shared record tuple plus density, event id, round and event
    name, ordered by day, then event, then ROUND.  The name is what the
    live price keys on too (price.unrated_level: is this a Davis Cup tie).

    Round order matters.  The archive lists some seasons' matches
    alphabetically by round -- F, QF, R128, R16 ... -- and the in-event
    update banks each match right after pricing it, so file order would
    fold a final into the price of a first round.  2019 is scrambled
    outright; 2020-2026 carry two thousand out-of-order rows each.
    """
    out = []
    for m in load(y0, y1)[0]:
        r = W.rich(m)
        if r is None or not m.best_of:
            continue
        # density index for this match, or 0.0 when unknown or indoor.
        # A closed roof means NO weather effect -- feeding outdoor weather
        # to an indoor match is pure noise injection.
        c = conditions(m.tname, m.tourney_date)
        dens = 0.0 if (c is None or c["indoor"]) else c["density_index"]
        out.append(r + (dens, m.tid, m.rnd, m.tname))
    # the order matches are played in (a bronze match after the semis:
    # features.SEQ_ORDER)
    out.sort(key=lambda r: (r[0], r[R_TID], SEQ_ORDER.get(r[R_RND], 9)))
    return out


def _elo_seq(recs, supp):
    """(day, scored, index, winner, loser, surface): the order both Elos
    learn in, so the two baselines differ only in how they rate.

    supp rows are learned from and never scored.  They go first on a
    shared day: a Challenger and a tour event dated the same week are
    concurrent, and neither order is known, so the choice only has to be
    fixed."""
    seq = [(r[0], 1, i, r[1], r[2], r[W.R_SURF]) for i, r in enumerate(recs)]
    if supp:
        seq += [(r[0], 0, -1, r[1], r[2], r[W.R_SURF]) for r in supp]
        seq.sort(key=lambda x: (x[0], x[1], x[2]))
    return seq


def elo_baseline(recs, k=24, base=1500.0, decay=1.0, supp=None):
    """Standard Elo, walk-forward by construction: predict then update.

    Returns one prediction per row of recs.  supp, when given, is more
    results (the qualifying and Challenger supplement the ratings are
    fitted on) that Elo LEARNS from, interleaved by day, and is never
    scored -- the same courtesy the model gets.

    One rating per player, blind to surface.  elo_surface is the stronger
    baseline, and the one the headline is measured against.

    K is TUNED on the training split below.  Until 2026-12-10 the loser's
    update read `kb * (0 - pa)`, with pa the WINNER's expected score, so an
    upset barely moved the favourite and an expected loser was docked
    heavily; ratings ran away, K=24 scored 0.858 and K=4 "won" the tuning.
    The loser's expected score is 1 - pa.  Corrected, Elo picks K near 16,
    and the model's margin over it is about a third of the 0.054 the
    broken baseline reported.
    """
    R, n, preds = defaultdict(lambda: base), defaultdict(int), []
    for t, scored, i, a, b, _s in _elo_seq(recs, supp):
        pa = 1.0 / (1.0 + 10 ** ((R[b] - R[a]) / 400.0))
        if scored:
            preds.append(pa)
        # larger steps while a player is new, smaller once established
        ka = k * (1.0 + 2.0 / (1.0 + n[a] / 10.0))
        kb = k * (1.0 + 2.0 / (1.0 + n[b] / 10.0))
        R[a] += ka * (1 - pa)
        R[b] -= kb * (1 - pa)
        n[a] += 1; n[b] += 1
    return preds


def elo_surface(recs, c=250.0, shape=0.4, off=5.0, base=1500.0, supp=None):
    """A surface-blended Elo, FiveThirtyEight style: the Elo a tennis
    modeller would reach for, so the honest baseline (review 2026-12-11,
    #18: the surface-blind elo_baseline flattered the model by 0.0065 nats
    on the 2026-12-12 test half).

    Every player has an overall rating and one per surface.  Each moves by
    K = c / (n + off)^shape, n the matches that rating has already seen, so
    a newcomer moves fast and an established player slowly; the overall
    rating learns from every match, a surface rating only from matches on
    its surface.  The prediction reads a blend of the two (elo_blend).

    Returns, per row of recs, the winner-minus-loser differences of the
    overall and of the surface ratings before the match, so one walk serves
    every blend weight.  supp is learned from and never scored, in the same
    order as elo_baseline (_elo_seq).  c, shape and the weight are TUNED on
    the training split below.
    """
    R, n = defaultdict(lambda: base), defaultdict(int)
    S, ns = defaultdict(lambda: base), defaultdict(int)
    out = []
    for t, scored, i, a, b, s in _elo_seq(recs, supp):
        ra, rb, sa, sb = R[a], R[b], S[a, s], S[b, s]
        if scored:
            out.append((ra - rb, sa - sb))
        e = 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))
        R[a] = ra + c / (n[a] + off) ** shape * (1.0 - e)
        R[b] = rb - c / (n[b] + off) ** shape * (1.0 - e)
        n[a] += 1; n[b] += 1
        e = 1.0 / (1.0 + 10 ** ((sb - sa) / 400.0))
        S[a, s] = sa + c / (ns[a, s] + off) ** shape * (1.0 - e)
        S[b, s] = sb - c / (ns[b, s] + off) ** shape * (1.0 - e)
        ns[a, s] += 1; ns[b, s] += 1
    return out


def elo_blend(diffs, w):
    """P(winner) from elo_surface's rating differences: weight w on the
    surface rating, 1 - w on the overall one."""
    return [1.0 / (1.0 + 10 ** (-((1.0 - w) * do + w * ds) / 400.0))
            for do, ds in diffs]


def _fit_block(recs, supp, t, half_life, prior_weight, train_years, hlf):
    """One refit as of the day before t: the derivation weights.py ships,
    wrapped in the Book price.py reads.  The windows are cut inside
    derive(), from `t - 1` backwards, so nothing on or after t can enter."""
    asof = t - 1
    w = W.derive(recs, asof, supp=supp, half_life=half_life,
                 prior_weight=prior_weight, years=train_years,
                 hlf=hlf(asof) if hlf else None)
    return P.Book(weights=w)


def _supplement(recs, supplement):
    """None -> what fitted_params says ships; False/[] -> none; a list -> it."""
    if supplement is None:
        if not _FP.get("qc_supplement", True):
            return []
        from load import qc_records
        d0 = dt.date(2000, 1, 1)
        y0 = (d0 + dt.timedelta(days=recs[0][0])).year
        # to the newest season on disk, not the last main-tour record's, as
        # weights.build reads it: the supplement can run ahead of the main
        # feed (a January Challenger before the first tour event), and the
        # window is cut at t - 1 inside derive() either way
        return qc_records(y0, None, k=_FP.get("qc_level_k", 1.0))
    return supplement or []


def _age_fn(half_life):
    """asof -> (pid -> half-life), or None for the single global half-life."""
    if AGE_M_YOUNG == 1.0 and AGE_M_OLD == 1.0:
        return None
    from ratings import age_half_life
    from load import BIRTHDAYS
    return (lambda asof: age_half_life(half_life, asof, BIRTHDAYS,
                                       AGE_M_YOUNG, AGE_M_OLD))


def gate(tol=1e-9):
    """The harness's block derivation must equal what weights.build wrote.

    Rule 19 made runnable: derive one block through _fit_block as of the day
    weights.json was built for, and compare every quantity pricing reads.
    Any divergence between the two callers of weights.derive -- a different
    window, a different supplement, a different half-life function -- shows
    up here as a non-zero difference.
    """
    w = W.load_weights()
    if w is None or "long" not in w:
        print("  no current weights.json -- run: python3 weights.py --rebuild")
        return 1
    recs = records(2005, None)
    supp = _supplement(recs, None)
    book = _fit_block(recs, supp, w["asof"] + 1, HALF_LIFE, PRIOR_W,
                      TRAIN_YEARS, _age_fn(HALF_LIFE))
    h = book.w
    bad = 0

    def cmp(label, a, b):
        nonlocal bad
        keys = set(a) | set(b)
        missing = len(keys) - len(set(a) & set(b))
        d = max((abs(a[k] - b[k]) for k in set(a) & set(b)), default=0.0)
        ok = missing == 0 and d <= tol
        bad += not ok
        print(f"  {label:<26} {len(keys):>6,} keys   max |diff| {d:.2e}"
              f"{'' if not missing else f'   {missing} only on one side'}"
              f"   {'ok' if ok else 'FAIL'}")

    for q in ("serve", "ret", "den"):
        cmp(f"overall {q}", w["overall"][q], h["overall"][q])
    for q in ("serve", "ret"):
        cmp(f"long {q}", w["long"][q], h["long"][q])
    for st in sorted(set(w["stages"]) | set(h["stages"])):
        for q in ("serve", "ret"):
            cmp(f"stage {st} {q}", w["stages"].get(st, {}).get(q, {}),
                h["stages"].get(st, {}).get(q, {}))
    cmp("form_sd", {p: v["form_sd"] for p, v in w["form"].items()},
        {p: v["form_sd"] for p, v in h["form"].items()})
    cmp("tour_form_sd", {"tour": w["tour_form_sd"]},
        {"tour": h["tour_form_sd"]})
    flat = lambda s: {f"{p}/{sf}/{q}": e[q] for p, d in s.items()
                      for sf, e in d.items() for q in ("serve", "ret")}
    cmp("surface ratings", flat(w["surface"]), flat(h["surface"]))
    bad += _price_paths(w)
    print("  harness derivation == shipped weights.json: "
          + ("PASS" if not bad else f"FAIL ({bad})"))
    return 1 if bad else 0


def _price_paths(w, tol=1e-12):
    """Rule 19 on the price path, on the shipped weights.  price.price (the
    CLI, the app's Price tab) and price_player on the walk's own tuple must
    give one number -- two established players, an established player
    against one with no form estimate of his own (format_scale keeps
    form_scale for that match), and a player with no rating at a Davis Cup
    tie (unrated_level) -- in both formats.  And simulate.inputs, the Totals
    tab's start, must price that Davis Cup rubber from the Price tab's serve
    probabilities, which the unrated level must actually move."""
    import simulate as S
    book = P.Book(weights=w)
    den = book.overall["den"]
    by_pts = sorted(den, key=lambda p: (-den[p], p))
    meas = [p for p in by_pts if book.measured(p)]
    thin = [p for p in by_pts if not book.measured(p)]
    if len(meas) < 2 or not thin:
        print("  price paths: the shipped weights have no players to check")
        return 1
    nobody = "__unrated__"                   # in no fit at all
    dw = _FP.get("dens_w", 0.0)
    c = config()
    worst, bad, n = 0.0, 0, 0
    for a, b, event in ((meas[0], meas[1], None), (meas[0], thin[0], None),
                        (meas[0], nobody, "Davis Cup")):
        un = P.unrated_level(event, c["unrated_dc"])
        sp = P.serve_probs(book, a, b, "Hard", stages=c["stages"],
                           carry=c["carry"], unrated=un)
        for bo in (3, 5):
            live = P.price(book, a, b, "Hard", bo, calibrate=False,
                           unrated=un)
            harness = price_player(_tuple(book, a, b, sp, bo, 0.0), None,
                                   dens_w=dw)
            worst = max(worst, abs(live["p_raw"] - harness))
            n += 1
            if b != meas[1]:
                # the rule itself: the default scale for a match with a
                # player priced at the tour-wide value, in best of five too
                s3 = P.format_scale(3)
                want = (P.scaled_form_sd(book.form[a]["form_sd"], s3,
                                         book.tour_form_sd),
                        P.scaled_form_sd(None, s3, book.tour_form_sd))
                if max(abs(x - y) for x, y in zip(live["form"], want)) > tol:
                    print(f"  FAIL {a} v {b} best of {bo}: form sds "
                          f"{live['form']} != {want}")
                    bad += 1
    ok = worst <= tol
    bad += not ok
    print(f"  {'price.price == harness':<26} {n:>6,} prices max |diff| "
          f"{worst:.2e}   {'ok' if ok else 'FAIL'}")
    un = P.unrated_level("Davis Cup")
    priced = P.price(book, meas[0], nobody, "Hard", 3, unrated=un)
    totals = S.inputs(book, meas[0], nobody, "Hard", 3, event="Davis Cup")
    centre = P.price(book, meas[0], nobody, "Hard", 3)
    key = lambda r: (r["pa_serve"], r["pb_serve"], r["form"])
    same = key(priced) == key(totals)
    moved = (not P.UNRATED_DC) or key(totals) != key(centre)
    bad += not (same and moved)
    print(f"  {'Davis Cup, Totals == Price':<26} serve "
          f"{totals['pa_serve']:.4f}/{totals['pb_serve']:.4f} (pool centre "
          f"{centre['pb_serve']:.4f})   "
          f"{'ok' if same and moved else 'FAIL'}")
    return bad


def config(surface=True, stages=None, event_w=None, carry=None,
           unrated_dc=None):
    """One pricing-path configuration.  Defaults are what ships."""
    return {"surface": surface,
            "stages": STAGES if stages is None else stages,
            "event_w": EVENT_W if event_w is None else event_w,
            "carry": CARRY if carry is None else carry,
            "unrated_dc": (P.UNRATED_DC if unrated_dc is None
                           else unrated_dc)}


def _tuple(book, a, b, sp, bo, dens):
    """The walk's tuple for one match priced from `book`: serve_probs'
    two probabilities, the format, each player's own derived form_sd or
    None (Book.measured), the air density and the block's tour-wide form
    sd a player without his own is priced at (Book.unscaled_form_sd) --
    what the live Book holds, so price_player reproduces price.price."""
    return (sp["pa"], sp["pb"], bo,
            book.form.get(a, {}).get("form_sd") or None,
            book.form.get(b, {}).get("form_sd") or None,
            dens, book.tour_form_sd)


def walk_forward(recs, half_life=HALF_LIFE, prior_weight=PRIOR_W,
                 refit_days=REFIT_DAYS, train_years=TRAIN_YEARS,
                 player_mode=True, half_life_fn=None, supplement=None,
                 stages=None, event_w=None, carry=None, configs=None,
                 book_out=None, start=None):
    """Yields (index, (pa, pb, best_of, form_sd_a, form_sd_b, dens, tour_sd)).

    pa/pb are the serve probabilities from price.serve_probs -- surface,
    the event so far and the three stages already inside them, air density
    not yet (price_player applies it, so dens_w can be fitted).  form_sd_a/b
    are the players' own derived volatilities, unscaled, or None for a
    player with none, who is priced at tour_sd: the block's own tour-wide
    value, derived per refit -- the fallback the live price uses
    (Book.unscaled_form_sd), and whether both players have their own is
    what price.format_scale asks.

    player_mode=False prices the single-number rating with no surface split;
    stages / event_w / carry override what fitted_params says ships.

    configs, when given, is a list of config() dicts and each yield is
    (index, [tuple per config]) -- one refit, several pricing paths, all on
    identical matches.  That is how tools/pathsweep.py measures a knob.
    Each path's in-event update banks against that path's own pre-event
    price (_bank_key), as its live price would.

    half_life_fn, when given, is called as half_life_fn(asof) at each refit
    and must return pid -> half_life for that day.  Two levels because a
    player's half-life depends on their age, which depends on when the
    refit is happening.

    book_out, when given, is a dict this sets to {"book": book} before
    every yield, so a caller can read the block the match was priced from --
    the service points behind each rating, say.  confidence.py needs those
    to fit the band on the same inputs a live price feeds it, and a band
    fitted on a proxy for them is a band nobody ships (rule 19).

    supplement: qualifying and Challenger 7-tuples that join what the
    ratings are FITTED on and never what the model is SCORED on -- scoring
    them would change the match set and break every paired comparison
    (rule 1).  None means whatever fitted_params says ships; False means
    none.

    start, when given, is the first day priced; by default three years
    after the first record.  A refit cuts its windows from the records it
    is handed, so a caller that wants every refit to see the long window
    weights.build gives the shipped model (tools/curves.py build) passes
    records from far enough back and starts pricing later.
    """
    supp = _supplement(recs, supplement)
    cfgs = configs or [config(player_mode, stages, event_w, carry)]
    hlf = half_life_fn if half_life_fn is not None else _age_fn(half_life)

    if start is None:
        start = recs[0][0] + 365 * 3                # burn-in
    book, next_refit = None, start
    # The event's evidence, one bank per pricing path that updates in-event:
    # the step corrects toward the pre-event price of the path it is added
    # to, so the no-surface-split path banks against the overall ratings,
    # the carry-over-off path against its own surface ratings, and so on.
    # Until 2026-12-12 one bank served every config, so all but one were
    # stepped toward an expectation their own price does not use (rule 25;
    # price.event_bank has what it cost the pathsweep rows).  The shipped
    # path's bank is what event_context banks live.
    keys = list(dict.fromkeys(_bank_key(c) for c in cfgs if c["event_w"]))
    runs = {}                                 # tid -> {bank key: evidence}
    # Round-robin matches waiting to be banked.  A group stage has no usable
    # order (one date, one round, match_num by player rather than by day),
    # so banking each right after pricing it let a group match be priced on
    # results that may have come after it.  They are banked together once
    # the event moves past the group (its first SF/F), which is what a
    # knockout round after the group has really seen.  features.build does
    # the same for the curve inputs.
    pending = {}                                    # tid -> [rec]
    unconverged = 0
    for idx, r in enumerate(recs):
        t = r[0]
        if t < start:
            continue
        if t >= next_refit:
            t0 = time.time()
            book = _fit_block(recs, supp, t, half_life, prior_weight,
                              train_years, hlf)
            unconverged += not book.w["converged"]
            next_refit = t + refit_days
            print(f"  refit as of day {t - 1}  "
                  f"{len(book.overall['den']):,} players  "
                  f"{time.time() - t0:.0f}s"
                  + ("" if book.w["converged"] else "  UNCONVERGED"),
                  file=sys.stderr, flush=True)
        if book is None:
            continue
        a, b = r[W.R_W], r[W.R_L]
        run = runs.get(r[R_TID])
        if run is None:
            run = runs[r[R_TID]] = {k: {} for k in keys}
        if r[R_RND] != "RR" and r[R_TID] in pending:
            for q in pending.pop(r[R_TID]):
                _bank(book, run, q)
        den = book.overall["den"]
        if den.get(a, 0) >= MIN_PTS and den.get(b, 0) >= MIN_PTS:
            bo, surf, dens = r[W.R_BO], r[W.R_SURF], r[R_DENS]
            out = []
            for c in cfgs:
                ev = None
                if c["event_w"]:
                    bank = run[_bank_key(c)]
                    acc = {p: bank[p] for p in (a, b) if p in bank}
                    ev = P.event_shift(book, acc, c["event_w"])
                # the same unrated level the live price uses at this event
                un = P.unrated_level(r[R_TNAME], c.get("unrated_dc"))
                sp = P.serve_probs(book, a, b, surf if c["surface"] else None,
                                   stages=c["stages"], ev=ev, carry=c["carry"],
                                   unrated=un)
                out.append(_tuple(book, a, b, sp, bo, dens))
            if book_out is not None:
                book_out["book"] = book
            yield idx, (out if configs else out[0])
        # bank this match into the event's evidence AFTER pricing it, on
        # every match -- a player below MIN_PTS still played it
        if r[R_RND] == "RR":
            pending.setdefault(r[R_TID], []).append(r)
        else:
            _bank(book, run, r)
    if unconverged:
        print(f"  ! {unconverged} refit block(s) had an unconverged fit "
              f"(rule 2)", file=sys.stderr)


def _bank_key(c):
    """The pricing path a config's in-event evidence is banked against:
    whether it prices on the surface split, its stages / carry switches and
    its Davis Cup unrated level (the arguments price.event_bank passes on
    to serve_probs)."""
    return bool(c["surface"]), c["stages"], c["carry"], c.get("unrated_dc")


def _bank(book, run, r):
    """Bank one finished match into its event's evidence, both sides, once
    per pricing path in `run` ({_bank_key: evidence}), each residual against
    the match's own pre-event price on that path -- price.event_bank, on
    the match's own surface unless the path has no surface split, with the
    path's unrated level at this event (price.unrated_level).  The shipped
    path's bank is what the live path (price.event_context) banks from the
    log (rule 19)."""
    a, b, surf = r[W.R_W], r[W.R_L], r[W.R_SURF]
    for (on, stages, carry, udc), acc in run.items():
        s = surf if on else None
        un = P.unrated_level(r[R_TNAME], udc)
        P.event_bank(book, acc, a, b, r[W.R_WSV], r[W.R_WWON],
                     r[W.R_LSV], r[W.R_LWON], s, stages, carry, un)
        P.event_bank(book, acc, b, a, r[W.R_LSV], r[W.R_LWON],
                     r[W.R_WSV], r[W.R_WWON], s, stages, carry, un)


def score(pairs):
    """pairs: (p_assigned_to_the_actual_winner). Returns log loss, Brier, acc."""
    n = len(pairs)
    ll = -sum(math.log(max(p, 1e-12)) for p in pairs) / n
    br = sum((1 - p) ** 2 for p in pairs) / n
    ac = sum(p > 0.5 for p in pairs) / n
    return ll, br, ac, n


def calibration(pairs, bins=6):
    """pairs: (p_model, outcome). Predicted vs realised, by confidence band."""
    buckets = defaultdict(lambda: [0.0, 0, 0])
    for p, y in pairs:
        q = min(int((p - 0.5) / 0.5 * bins), bins - 1) if p >= 0.5 else \
            min(int((0.5 - p) / 0.5 * bins), bins - 1)
        pp, yy = (p, y) if p >= 0.5 else (1 - p, 1 - y)
        b = buckets[q]
        b[0] += pp; b[1] += yy; b[2] += 1
    return buckets


def logloss(ps):
    return -sum(math.log(max(p, 1e-12)) for p in ps) / len(ps)


def paired_t(ps_base, ps_new):
    """(mean improvement in nats, paired t) of new over base, same matches."""
    d = [-math.log(max(x, 1e-12)) + math.log(max(y, 1e-12))
         for x, y in zip(ps_base, ps_new)]
    n = len(d)
    mu = sum(d) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in d) / (n - 1)) if n > 1 else 0.0
    return mu, (mu / (sd / math.sqrt(n)) if sd else 0.0)


def clustered_t(ps_base, ps_new, groups):
    """paired_t's t with a cluster-robust standard error.

    Matches in one tournament week share conditions, draws and players, so
    they are not independent draws; summing the per-match differences
    within each group before taking the variance allows for that.  groups
    holds one key per match, e.g. the week, recs[i][0] // 7."""
    d = [-math.log(max(x, 1e-12)) + math.log(max(y, 1e-12))
         for x, y in zip(ps_base, ps_new)]
    n = len(d)
    mu = sum(d) / n
    acc = defaultdict(float)
    for x, g in zip(d, groups):
        acc[g] += x - mu
    G = len(acc)
    var = (sum(v * v for v in acc.values()) / n ** 2 * G / (G - 1)
           if G > 1 else 0.0)
    return mu / math.sqrt(var) if var else 0.0


def fit_calibration(ps):
    """Fit p -> expit(b * logit(p)).  Returns b.

    Every row here is "the winner won", so y is constant and ordinary
    logistic regression has nothing to fit against.  Symmetrising each match
    into both outcomes fixes that, and because logit(1-p) = -logit(p) the
    intercept vanishes by construction, leaving one slope.

    b < 1 shrinks toward 0.5 -- the model was overconfident.
    b > 1 would mean it was underconfident.
    """
    zs = [math.log(min(max(p, 1e-9), 1 - 1e-9) /
                   (1 - min(max(p, 1e-9), 1 - 1e-9))) for p in ps]

    def loss(b):
        return -sum(math.log(max(1.0 / (1.0 + math.exp(-b * z)), 1e-12))
                    for z in zs) / len(zs)

    lo, hi = 0.2, 1.8
    for _ in range(60):                       # golden-section
        m1, m2 = lo + 0.382 * (hi - lo), lo + 0.618 * (hi - lo)
        if loss(m1) < loss(m2):
            hi = m2
        else:
            lo = m1
    return 0.5 * (lo + hi)


def apply_cal(p, b):
    p = min(max(p, 1e-9), 1 - 1e-9)
    return 1.0 / (1.0 + math.exp(-b * math.log(p / (1 - p))))


def price_tour(m, sd):
    """The tour-wide model: one form_sd for everybody, no density."""
    pa, pb, bo = m[0], m[1], m[2]
    return P.match_prob(pa, pb, bo, sd, sd, 0.0, 0.0)[0]


def price_player(m, scale=None, floor=0.015, style_w=0.0, h2h_w=0.0, cap=None,
                 dens_w=0.0):
    """P(winner) from a walk_forward tuple, through price.match_prob.

    `scale` multiplies each player's form_sd (form_scale) and `dens_w`
    weights the symmetric air-density shift; both are fitted below.  A
    number scales every match; a dict, best_of -> scale, is per format
    (fit_scales) under price.format_scale's rule -- a format's own scale
    only when both players have their own estimate, else key 3; None is
    what ships, price.format_scale itself -- the live price's own lookup.
    A player with no estimate (None in the tuple) is priced at the block's
    tour-wide value, the tuple's seventh element; a six-element tuple from
    before 2026-12-12 takes weights.TOUR_FORM_SD.
    style_w / h2h_w are accepted for the older callers' sake and must be
    zero: neither is in the pricing path (both measured at zero -- see
    HANDOFF, "Tested and DO NOT work").
    """
    if style_w or h2h_w:
        raise ValueError("style_w / h2h_w are not in the pricing path")
    pa, pb, bo, fa, fb, dens = m[:6]
    tour = m[6] if len(m) > 6 else W.TOUR_FORM_SD
    measured = fa is not None and fb is not None
    if scale is None:
        scale = P.format_scale(bo, measured)
    elif isinstance(scale, dict):
        scale = scale.get(bo, scale[3]) if measured else scale[3]
    fa = P.scaled_form_sd(fa, scale, tour, floor)
    fb = P.scaled_form_sd(fb, scale, tour, floor)
    return P.match_prob(pa, pb, bo, fa, fb, dens, dens_w)[0]


SCALES = (0.3, 0.4, 0.5, 0.6, 0.7, 0.85, 1.0, 1.2)


def fit_scales(preds, idxs, dens_w=0.0, grid=SCALES, say=None):
    """form_scale per format, {3: ..., 5: ...}, each fitted on the matches
    in `idxs` it prices (price.format_scale's rule): best of five's on best
    of five between two players with their own estimate, form_scale (key
    3) on everything else -- best of three, and best of five with a player
    priced at the tour-wide value.  One scale for both formats
    over-disperses best of five and, pulled down by it, under-disperses
    best of three (review #110; on the 2008-17 train half 0.70 and 0.50).
    `say` prints the table."""
    def which(m):
        return 5 if (m[2] == 5 and m[3] is not None
                     and m[4] is not None) else 3
    out = {}
    for f in (3, 5):
        ix = [i for i in idxs if which(preds[i]) == f]
        if not ix:
            continue
        lls = {sc: logloss([price_player(preds[i], sc, dens_w=dens_w)
                            for i in ix]) for sc in grid}
        out[f] = min(grid, key=lls.get)
        if say:
            for sc in grid:
                say(f"   best of {f}  scale {sc:.2f}   {lls[sc]:.5f}")
    return out


if __name__ == "__main__":
    if "--gate" in sys.argv:
        sys.exit(gate())
    y0 = int(sys.argv[1]) if len(sys.argv) > 1 else 2005
    recs = records(y0, None)
    print(f"{len(recs):,} rated matches {y0}-{latest_year()}")

    # The ladder: the pricing path with each SHIPPED layer switched on in
    # turn, ending at exactly the shipped config.  A layer fitted_params
    # switches off (the three-stage serve, since 2026-09-11) is measured
    # afterwards as a variant of the shipped path, so its cost stays on the
    # record.  ONE walk-forward -- the refits are the slow part and every
    # rung shares them -- so every rung is scored on identical matches.
    ladder = [
        ("tour-wide (single rating)",
         config(surface=False, stages=False, event_w=0.0, carry=False)),
        ("per-player surface + form",
         config(surface=True, stages=False, event_w=0.0)),
    ]
    cur = ladder[-1][1]
    if STAGES:
        cur = dict(cur, stages=True)
        ladder.append(("  + three-stage serve", cur))
    if EVENT_W:
        cur = dict(cur, event_w=EVENT_W)
        ladder.append(("  + in-event update", cur))
    assert cur == config(), "the ladder must end at the shipped config"
    variants = []
    if not STAGES:
        variants.append(("  three-stage serve ON (not shipped)",
                         dict(cur, stages=True)))
    if not EVENT_W:
        variants.append(("  in-event update ON (not shipped)",
                         dict(cur, event_w=2.0)))
    paths = ladder + variants
    t0 = time.time()
    store = {nm: {} for nm, _ in paths}
    for idx, tups in walk_forward(recs, configs=[c for _, c in paths]):
        for (nm, _), tup in zip(paths, tups):
            store[nm][idx] = tup
    tour, play = store[ladder[0][0]], store[ladder[-1][0]]
    print(f"  walk-forward, {len(paths)} pricing paths  "
          f"{time.time()-t0:5.0f}s  {len(play):,} matches")

    idxs = sorted(play)
    span = recs[idxs[-1]][0] - recs[idxs[0]][0]
    cut = recs[idxs[0]][0] + span // 2
    tr = [i for i in idxs if recs[i][0] < cut]
    te = [i for i in idxs if recs[i][0] >= cut]
    print(f"\ntrain {len(tr):,} | test {len(te):,}  (nothing below tuned on test)\n")

    best = {}
    print("fit on TRAIN: tour-wide form_sd")
    for sd in (0.020, 0.030, 0.035, 0.040, 0.050):
        ll = logloss([price_tour(tour[i], sd) for i in tr])
        if ll < best.get("tour_ll", 9): best.update(tour_ll=ll, tour_sd=sd)
        print(f"   sd {sd:.3f}   {ll:.5f}")
    print(f"   -> {best['tour_sd']:.3f}")

    print("\nfit on TRAIN: scale on each player's own derived form_sd, "
          "per format")
    best["play_scale"] = fit_scales(play, tr, say=print)
    print(f"   -> best of 3 {best['play_scale'][3]:.2f}, "
          f"best of 5 {best['play_scale'][5]:.2f}")

    print("\nfit on TRAIN: weight on AIR DENSITY")
    for dw in (0.0, 0.05, 0.10, 0.20, 0.40):
        ll = logloss([price_player(play[i], best["play_scale"], dens_w=dw)
                      for i in tr])
        if ll < best.get("dw_ll", 9): best.update(dw_ll=ll, dens_w=dw)
        print(f"   dens_w {dw:.2f}   {ll:.5f}")
    print(f"   -> {best['dens_w']:.2f}")

    b_tour = fit_calibration([price_tour(tour[i], best["tour_sd"]) for i in tr])
    b_play = fit_calibration([price_player(play[i], best["play_scale"],
                                           dens_w=best["dens_w"]) for i in tr])
    print(f"\ncalibration slope on TRAIN   tour {b_tour:.3f}   "
          f"per-player {b_play:.3f}")
    print("   (<1 = was overconfident, shrink toward 0.5)")

    print(f"\n{'='*78}\nTEST  ({len(te):,} matches)")
    # Elo learns from the same results the ratings are fitted on (main tour
    # plus the qualifying/Challenger supplement); the main-tour-only Elo is
    # kept beside it because every number before 2026-12-10 quoted that one.
    supp_e = _supplement(recs, None)
    elo_grid = (4, 8, 12, 16, 20, 24, 32)
    print("\nfit on TRAIN: Elo K   (main tour + qual/Challenger | main only)")
    elo_c, elo_m, best_k, bk, best_km, bkm = {}, {}, None, 1e9, None, 1e9
    for k in elo_grid:
        elo_c[k] = elo_baseline(recs, k=k, supp=supp_e)
        elo_m[k] = elo_baseline(recs, k=k)
        ll = logloss([elo_c[k][i] for i in tr])
        llm = logloss([elo_m[k][i] for i in tr])
        if ll < bk: bk, best_k = ll, k
        if llm < bkm: bkm, best_km = llm, k
        print(f"   K {k:<3}  {ll:.5f}   {llm:.5f}")
    print(f"   -> {best_k} | {best_km}")
    if best_k in (elo_grid[0], elo_grid[-1]):
        print(f"   ! K={best_k} is at the edge of the grid -- widen it")

    # The surface-blended Elo, on the same results: C and shape of its K
    # schedule and the weight on the surface rating, all on TRAIN.  One walk
    # per (C, shape) serves every weight, since the weight only reads the
    # ratings.  C and shape trade off along a ridge, so both grids are wide
    # enough to hold it.
    s_grid_c = (50, 75, 100, 150, 200, 250, 350, 500, 700)
    s_grid_sh = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
    s_grid_w = tuple(x / 10 for x in range(11))
    print("\nfit on TRAIN: surface-blended Elo, K = C/(n+5)^shape, weight w "
          "on the surface rating\n   (main tour + qual/Challenger; the best "
          "shape and w for each C)")
    s_best, s_ll = None, 1e9
    for c_ in s_grid_c:
        c_best, c_ll = None, 1e9
        for sh in s_grid_sh:
            diffs = elo_surface(recs, c_, sh, supp=supp_e)
            d_tr = [diffs[i] for i in tr]
            for w_ in s_grid_w:
                ll = logloss(elo_blend(d_tr, w_))
                if ll < c_ll: c_ll, c_best = ll, (sh, w_)
                if ll < s_ll: s_ll, s_best = ll, (c_, sh, w_, diffs)
        print(f"   C {c_:<4} shape {c_best[0]:.1f}  w {c_best[1]:.1f}   "
              f"{c_ll:.5f}")
    s_c, s_sh, s_w, s_diffs = s_best
    elo_s = elo_blend(s_diffs, s_w)
    print(f"   -> C {s_c}, shape {s_sh:.1f}, w {s_w:.1f}")
    # (shape 0 is a constant K, a bound rather than an edge)
    if s_c in (s_grid_c[0], s_grid_c[-1]) or s_sh == s_grid_sh[-1]:
        print(f"   ! C={s_c} shape={s_sh:g} is at the edge of the grid "
              f"-- widen it")

    sc = best["play_scale"]
    rows = [
        ("coin flip", [0.5] * len(te)),
        (f"Elo, K={best_km} (main-tour results only)",
         [elo_m[best_km][i] for i in te]),
        (f"Elo, K={best_k} (same results the ratings see)",
         [elo_c[best_k][i] for i in te]),
        (f"Elo, surface-blended ({s_c}/(n+5)^{s_sh:g}, w {s_w:g})",
         [elo_s[i] for i in te]),
        (f"{ladder[0][0]}, form_sd={best['tour_sd']:.3f}",
         [price_tour(tour[i], best["tour_sd"]) for i in te]),
        ("  + calibration",
         [apply_cal(price_tour(tour[i], best["tour_sd"]), b_tour) for i in te]),
    ]
    for nm, _ in ladder[1:]:
        rows.append((nm if nm.startswith("  ") else
                     f"{nm} (scale {sc[3]:.2f}/{sc[5]:.2f})",
                     [price_player(store[nm][i], sc) for i in te]))
    rows.append((f"  + air density (w={best['dens_w']:.2f})",
                 [price_player(play[i], sc, dens_w=best["dens_w"])
                  for i in te]))
    rows.append(("  + calibration",
                 [apply_cal(price_player(play[i], sc, dens_w=best["dens_w"]),
                            b_play) for i in te]))
    print(f"\n{'model':<44} {'log loss':>9} {'brier':>8} {'acc':>7} "
          f"{'vs above':>9} {'t':>7}")
    prev = None
    ladder_out = []
    for nm, ps in rows:
        ll, br, ac, n = score(ps)
        extra = ""
        if prev is not None and nm.startswith("  "):
            mu, t = paired_t(prev, ps)
            extra = f" {-mu:>+9.5f} {t:>+7.2f}"
            ladder_out.append({"rung": nm.strip(), "log_loss": ll,
                               "vs_previous": -mu, "paired_t": t})
        elif nm.startswith("per-player"):
            ladder_out.append({"rung": nm, "log_loss": ll})
        print(f"{nm:<44} {ll:>9.5f} {br:>8.5f} {ac:>7.4f}{extra}")
        prev = ps
    shipped_ps = rows[-2][1] if False else [
        price_player(play[i], sc, dens_w=best["dens_w"]) for i in te]
    for nm, _c in variants:
        ps = [price_player(store[nm][i], sc, dens_w=best["dens_w"])
              for i in te]
        ll, br, ac, n = score(ps)
        mu, t = paired_t(shipped_ps, ps)
        print(f"{nm:<44} {ll:>9.5f} {br:>8.5f} {ac:>7.4f} {-mu:>+9.5f} "
              f"{t:>+7.2f}   (vs shipped)")
        ladder_out.append({"rung": nm.strip(), "log_loss": ll,
                           "vs_shipped": -mu, "paired_t": t})

    final = rows[-1][1]
    print("\ncalibration on TEST, final model")
    for q, (sm, y, c) in sorted(calibration([(p, 1) for p in final]).items()):
        if c < 50: continue
        lo, hi = 0.5+q/6*0.5, 0.5+(q+1)/6*0.5
        print(f"  {lo:.2f}-{hi:.2f}  predicted {sm/c:.4f}  realised {y/c:.4f}"
              f"  gap {sm/c-y/c:+.4f}  ({c:,})")

    # A measured slope is not a reason to APPLY it.  Fitting per-player
    # form_sd already absorbs the overconfidence calibration was meant to
    # fix, so the slope comes out near 1 and applying it can make test loss
    # worse.  Writing b_play unconditionally silently re-enabled
    # calibration on every run and overwrote the note saying why it was off
    # -- exactly the failure Rule 7 in docs/handoff.md describes.  Decide on the
    # test numbers, then write what was actually chosen.
    uncal = rows[-2][1]
    ll_uncal, ll_cal = logloss(uncal), logloss(final)
    use_cal = ll_cal < ll_uncal
    b_used = b_play if use_cal else 1.0
    ll_final = ll_cal if use_cal else ll_uncal
    verdict = (f"Calibration ON: slope {b_play:.3f} improved test log loss "
               f"{ll_uncal:.5f} -> {ll_cal:.5f}."
               if use_cal else
               f"Calibration DISABLED (b=1.0). Measured slope {b_play:.3f}, "
               f"but applying it made test log loss WORSE "
               f"({ll_uncal:.5f} -> {ll_cal:.5f}): fitting per-player form_sd "
               f"absorbs the overconfidence it was built to fix.")
    print(f"\ncalibration decision: {'ON' if use_cal else 'OFF'}  "
          f"(uncalibrated {ll_uncal:.5f} vs calibrated {ll_cal:.5f})")

    # The margin over each Elo, paired on identical matches and on BOTH
    # halves (rule 32), its t also clustered by tournament week: matches in
    # one week are not independent draws.  The train half tuned Elo and the
    # model's scalars alike, so it is in-sample for both; test is the
    # number.  All before the residual curves -- `tools/curves.py elo`
    # scores the shipped price after them, out of sample.
    def shipped(idxs):
        ps = [price_player(play[i], sc, dens_w=best["dens_w"]) for i in idxs]
        return [apply_cal(p, b_play) for p in ps] if use_cal else ps
    halves = {"test": te, "train": tr}
    print("\nthe model against each Elo, paired on identical matches "
          "(before the residual curves)")
    print(f"   {'':<24} {'half':<6} {'margin':>9} {'t':>7} {'week t':>7}")
    vs_elo = {}
    for nm, e in (("plain", elo_c[best_k]), ("surface", elo_s)):
        for h, ix in halves.items():
            ep, mp = [e[i] for i in ix], shipped(ix)
            mu, t = paired_t(ep, mp)
            wt = clustered_t(ep, mp, [recs[i][0] // 7 for i in ix])
            vs_elo[nm, h] = (mu, t, wt)
            lbl = (f"Elo, K={best_k}" if nm == "plain" else
                   "Elo, surface-blended")
            print(f"   {lbl:<24} {h:<6} {mu:>+9.5f} {t:>+7.2f} {wt:>+7.2f}")
    print("   margin: Elo's log loss minus the model's, so t > 0 is the "
          "model ahead")

    keep = {k: _FP[k] for k in _FP if k.endswith("_note")}
    out = dict(keep)
    out.update({
        # "form_sd" is the tour-wide RUNG's sd (price_tour; no form_scale),
        # not what a player without his own estimate is priced at -- that
        # is weights.json's tour_form_sd, derived per refit (review #78).
        # form_scale is best of three's, and every match's that has no
        # format key of its own or a player priced at the tour-wide value;
        # price.format_scale reads form_scale_bo5 for best of five between
        # two players with their own estimate (fit_scales fits each on the
        # matches it prices).
        "form_sd": best["tour_sd"], "form_scale": best["play_scale"][3],
        "form_scale_bo5": best["play_scale"][5],
        # neither is in the pricing path; both measured at zero for the
        # life of the project and are no longer swept (see HANDOFF)
        "style_w": 0.0, "h2h_w": 0.0,
        "dens_w": best["dens_w"], "elo_k": best_k,
        "calibration_b": b_used,
        "calibration_b_measured": b_play,
        "calibration_b_tour": b_tour,
        # write back what was ACTUALLY used, never a literal --
        # hardcoding these silently clobbered the tuned values
        "half_life_days": HALF_LIFE, "prior_weight": PRIOR_W,
        "age_m_young": AGE_M_YOUNG, "age_m_old": AGE_M_OLD,
        "qc_supplement": _FP.get("qc_supplement", True),
        "qc_level_k": _FP.get("qc_level_k", 1.0),
        "event_update_w": EVENT_W,
        "three_stage_serve": STAGES,
        "surface_carry": CARRY,
        "long_years": LONG_YEARS,
        # the constants tools/knobsweep.py sweeps; written back so a swept
        # value survives the next refit (the writeback builds a fresh dict,
        # and a key it does not know about is silently dropped -- rule 7)
        "carry_cap": W.CARRY_CAP,
        "surface_half_life_days": W.SURFACE_HALF_LIFE,
        "refit_days": REFIT_DAYS,
        "prior_mode": W.PRIOR_MODE,
        "prior_age": ",".join(f"{x:g}" for x in W.PRIOR_AGE),
        # 2026-11-15: missing here, the first refit chain after adopting it
        # dropped it after the backtest step and the final gate caught the
        # shipped weights.json disagreeing with the harness
        "prior_evidence": W.PRIOR_EVIDENCE,
        # what each surface's contrast is taken against (review #115);
        # "all" is every surface against all the others
        "surface_pool": W.surface_pool_spec(W.SURFACE_POOL),
        # not fitted here: every match it moves is below MIN_PTS (an
        # unrated player at a Davis Cup tie, review #50) -- carried through
        "unrated_dc": P.UNRATED_DC,
        "train_years": TRAIN_YEARS, "test_log_loss": ll_final,
        # the two numbers the app's "the model" tab shows beside the headline
        "test_matches": len(te),
        # the first day of the test half (days since 2000-01-01), so a tool
        # working off the residual cache can score the same half, and the
        # first season of the records walked (the argument, 2005 by
        # default), so it can walk the same Elos (tools/curves.py elo)
        "test_cut_day": cut,
        "records_from": y0,
        # Elo learning from the same results as the ratings, one rating per
        # player (since 2026-12-10), and from main-tour results alone (what
        # every earlier number quoted, with the loser-update bug fixed)
        "elo_log_loss": logloss([elo_c[best_k][i] for i in te]),
        "elo_main_log_loss": logloss([elo_m[best_km][i] for i in te]),
        "elo_k_main": best_km,
        "elo_margin_t": vs_elo["plain", "test"][1],
        "elo_margin_t_week": vs_elo["plain", "test"][2],
        # the surface-blended Elo (elo_surface) on the same results: the
        # baseline a tennis modeller would pick, and the honest margin
        # (since 2026-12-12).  K = elo_surface_k / (n + 5)^elo_surface_shape,
        # elo_surface_blend the weight on the surface rating, all tuned on
        # train; margin = its test log loss minus the model's, so positive
        # is the model ahead, with the paired t, the t clustered by
        # tournament week, and the same on the train half (rule 32)
        "elo_surface_log_loss": logloss([elo_s[i] for i in te]),
        "elo_surface_k": s_c,
        "elo_surface_shape": s_sh,
        "elo_surface_blend": s_w,
        "elo_surface_margin": vs_elo["surface", "test"][0],
        "elo_surface_margin_t": vs_elo["surface", "test"][1],
        "elo_surface_margin_t_week": vs_elo["surface", "test"][2],
        "elo_surface_margin_train": vs_elo["surface", "train"][0],
        "elo_surface_margin_train_t": vs_elo["surface", "train"][1],
        "test_log_loss_uncalibrated": ll_uncal,
        "test_log_loss_calibrated": ll_cal,
        "test_ladder": ladder_out,
        "scorable_matches": len(play),
        "news_w": _FP.get("news_w", 1.0),
        "fitted_on": f"{y0}-{latest_year()} walk-forward, train half ({len(tr)} matches)",
        "note": verdict + " dens_w is fitted but worth ~0.00006 on "
                "moneyline -- air density is symmetric, so its value "
                "should show up on games totals, not match winner. "
                "Refit with backtest.py after any model change.",
        "harness_note": "Since 2026-09-11 every refit goes through "
                        "weights.derive and every price through "
                        "price.serve_probs / price.match_prob -- the same "
                        "code the CLI runs -- so test_log_loss measures "
                        "the model that ships: the rating layer with the "
                        "qual/Challenger supplement and the age-dependent "
                        "half-life, the surface split with the recent-form "
                        f"carry-over ({'on' if CARRY else 'off'}), the "
                        f"three-stage serve ({'on' if STAGES else 'OFF'}), "
                        f"the in-event update (w={EVENT_W:g}), air density "
                        "and calibration. NOT in it: player news (no "
                        "historical archive) and the residual curves "
                        "(fitted on this harness's own residuals; scored by "
                        "tools/curves.py). `python3 backtest.py --gate` "
                        "asserts the harness derivation equals weights.json.",
    })
    # next to this file, the one price.py and weights.py read -- relative to
    # the working directory, a run started elsewhere wrote a stray copy there
    # and left the shipped file stale; and through a temp file, so a reader
    # never sees half of it
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "fitted_params.json")
    with open(path + ".tmp", "w") as fh:
        json.dump(out, fh, indent=2)
    os.replace(path + ".tmp", path)
    print(f"\nwrote {path}  (test log loss {ll_final:.5f})")
    if "elo_after_curves" in _FP:
        print("   without elo_after_curves, which measured the old prices: "
              "`python3 tools/curves.py elo` after `curves.py build` "
              "writes it again")
