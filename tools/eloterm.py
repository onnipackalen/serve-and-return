"""Is Elo worth a term AFTER the curves?  Paired, on the residual cache.

    python3 tools/eloterm.py                     # the cache's own elo_p
    python3 tools/eloterm.py --late              # also an Elo that has not
                                                 # seen its own event's
                                                 # qualifying (or a same-day
                                                 # Challenger)
    python3 tools/eloterm.py --cache PATH        # another residual cache

No walk.  The cache carries the walk-forward Elo of every match (elo_p:
backtest.elo_baseline at fitted_params' elo_k, the qualifying/Challenger
supplement interleaved, supplement first on a shared day).  Two ways of
adding it on top of the shipped curves (curves.ADOPTED at the shipped k),
each fitted on a fold's TRAIN matches only and scored on its test matches
against the shipped curves alone, match by match (rule 1):

  curve  the elo_vs_model bucket curve, applied once per match
         (curves.match_level) -- what `tools/curves.py add elo_vs_model`
         scores, on the same folds
  term   z += lambda * (logit elo_p - logit p), lambda the train MLE given
         the train curves -- the 2026-12-11 review's form (#108)

Schemes: roll4 is the harness's own four rolling folds (antisym), also
reported on each half of what they score; fwd fits on the earlier half of
the matches and scores the later, bwd the other way round (rule 32), the
halves cut on a day boundary.  Every line gives the
mean change in log loss (new minus the curves alone, nats: negative is
better), the naive paired t and the t clustered by event-week, both with
the sign of the change.  Subsets: matches with a qualifier, wild card or
lucky loser on either side (Elo has read the event's qualifying rounds,
which load.qual_day dates the day before the event's start, so before its
main draw) against the rest, and the knockout
matches alone (no round-robin or bronze rows: Elo updates on a group in
file order, the walk banks it after the group).  After the table, the
share of each gain that sits on the Q/WC/LL matches, per scheme: it is
not one number (on the 2026-12-12 caches 54-80% on roll4 and fwd, 17-22%
on bwd, where the rest carries t -2.5 to -3.8), so read it from the run,
not from here.

--late recomputes Elo from the records with the supplement walked AFTER
the main draw it would otherwise precede: tour qualifying half a day after
its EVENT'S start (load.qual_day dates it the day before), every other row
half a day after its own date, so no price has seen its own event's
qualifying, nor a Challenger dated the same day.  Until 2026-12-12 every
row went half a day after its own date, which once qual_day moved tour
qualifying to start - 1 still put it before the draw: the late Elo equalled
the standard one on every match, and the control could not fail.  It now
stops with an error if the two are equal.  That is a current
supplement minus same-event qualifying: it still learns from every
qualifying and Challenger match of earlier days, which a live Elo cannot
while the feed carries none (the output says where the supplement on disk
ends), so it is not what a live Elo would know either -- that would be
weaker still, by an amount this cache cannot measure.  It first checks that
the standard recomputation reproduces the cache's elo_p, so the two differ
in that ordering and nothing else.

Nothing here ships.  A live price has no Elo: see "To ship it" in the
output for what that would take.
"""

import datetime as dt
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import curves as C            # noqa: E402

QWL = {1, 2, 3}               # features.ENTRY: Q, WC, LL


def week(day):
    """Event-week of a cache day: 2000-01-03 (day 2) was a Monday."""
    return (day - 2) // 7


def date(day):
    """A cache day (days since 2000-01-01) as an ISO date."""
    return (dt.date(2000, 1, 1) + dt.timedelta(days=day)).isoformat()


def supplement_end(pairs):
    """The last day of the qualifying/Challenger supplement an Elo learns
    from (backtest._supplement reads load.qc_records) in the cache's last
    three seasons, or None: what a live Elo could have read."""
    import backtest as B
    if not B._FP.get("qc_supplement", True):
        return None
    from load import qc_records
    y1 = int(date(max(w["day"] for w, _l in pairs))[:4])
    return max((r[0] for r in qc_records(y1 - 2, y1)), default=None)


def paired(d, clusters):
    """(mean, naive t, week-clustered t, n, weeks) of per-match changes."""
    d = np.asarray(d, float)
    n = len(d)
    mu = d.mean()
    sd = d.std(ddof=1)
    t = mu / (sd / math.sqrt(n)) if sd > 0 else 0.0
    uniq, inv = np.unique(np.asarray(clusters), return_inverse=True)
    g = len(uniq)
    sums = np.bincount(inv, weights=d - mu)
    var = (sums ** 2).sum() / n ** 2 * (g / (g - 1)) if g > 1 else 0.0
    tc = mu / math.sqrt(var) if var > 0 else 0.0
    return mu, t, tc, n, g


def fit_lambda(x, z):
    """MLE of lam in P(winner) = sigmoid(z + lam*x), every row a winner --
    legitimate because the application is antisymmetric (rule 9)."""
    lam = 0.0
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-(z + lam * x)))
        step = (x * (1 - p)).sum() / (x * x * p * (1 - p)).sum()
        lam += step
        if abs(step) < 1e-12:
            break
    return lam


def splits(pairs, folds=4):
    """scheme -> [(train idx, test idx)].  roll4 is antisym's own folds."""
    n = len(pairs)
    edges = [int(n * i / (folds + 1)) for i in range(folds + 2)]
    out = {"roll4": [(np.arange(0, edges[i]), np.arange(edges[i], edges[i + 1]))
                     for i in range(1, folds + 1)]}
    h = n // 2
    while h < n and pairs[h][0]["day"] == pairs[h - 1][0]["day"]:
        h += 1
    a, b = np.arange(0, h), np.arange(h, n)
    out["fwd"] = [(a, b)]
    out["bwd"] = [(b, a)]
    return out


def score(pairs, elo_ps, k, names):
    """scheme -> per-match test losses: "base" (the shipped curves alone),
    "curve" (plus the elo_vs_model curve once per match) and one term per
    Elo in elo_ps, with the fold of each match and the fitted lambdas."""
    pw = np.clip(np.array([w["p"] for w, _l in pairs]), 1e-9, 1 - 1e-9)
    z0 = np.log(pw / (1 - pw))
    xs = {}
    for lbl, e in elo_ps.items():
        e = np.clip(np.asarray(e, float), 1e-6, 1 - 1e-6)
        xs[lbl] = np.log(e / (1 - e)) - z0       # Elo minus the model, winner's side
    plus = names + ["elo_vs_model"]
    half = C.match_level(pairs, plus)

    def loss(i, adj):
        # exactly antisym's application: a log-odds shift of 4*k*adj
        return -math.log(max(C.apply_logit(pairs[i][0]["p"], k * adj), 1e-12))

    res = {}
    for scheme, folds in splits(pairs).items():
        out = {"idx": [], "fold": [], "base": [], "curve": [], "lam": {}}
        for lbl in xs:
            out[lbl], out["lam"][lbl] = [], []
        for f, (tr, te) in enumerate(folds):
            rows = [r for i in tr for r in pairs[i]]
            cur = {nm: C.fit_curve(rows, nm)[0] for nm in plus}
            adj_tr = np.array([C.pair_adj(*pairs[i], cur, names, half)
                               for i in tr])
            adj_te = [C.pair_adj(*pairs[i], cur, names, half) for i in te]
            out["idx"] += te.tolist()
            out["fold"] += [f + 1] * len(te)
            out["base"] += [loss(i, a) for i, a in zip(te, adj_te)]
            out["curve"] += [loss(i, C.pair_adj(*pairs[i], cur, plus, half))
                             for i in te]
            ztr = z0[tr] + 4.0 * k * adj_tr
            for lbl, x in xs.items():
                lam = fit_lambda(x[tr], ztr)
                out["lam"][lbl].append(lam)
                # z + 4*k*adj + lam*x, through the same clamp as antisym
                out[lbl] += [loss(i, a + lam * x[i] / (4.0 * k))
                             for i, a in zip(te, adj_te)]
        res[scheme] = {key: (v if key == "lam" else np.asarray(v))
                       for key, v in out.items()}
    return res


def report(pairs, res, forms):
    """Print the table; return (scheme, form) -> the share of the summed
    change that falls on Q/WC/LL matches (None when the change is no gain)."""
    wk = np.array([week(w["day"]) for w, _l in pairs])
    ent = np.array([(w["f"].get("entry") in QWL) or (l["f"].get("entry") in QWL)
                    for w, l in pairs])
    ko = np.array([w["f"].get("round_order") != 0 for w, _l in pairs])
    shares = {}
    print(f"  {'scheme':<7}{'form':<11}{'subset':<13}{'n':>7}{'weeks':>6}"
          f"{'shipped':>9}{'change':>10}{'t':>7}{'t_week':>8}")
    for scheme, out in res.items():
        idx = out["idx"]
        subsets = [("all", np.ones(len(idx), bool))]
        if scheme == "roll4":
            # rule 32 inside the rolling folds too: each half of what they score
            mid = np.median(idx)
            subsets += [("first half", idx < mid), ("second half", idx >= mid)]
        subsets += [("Q/WC/LL", ent[idx]), ("no Q/WC/LL", ~ent[idx]),
                    ("knockout", ko[idx])]
        for form in forms:
            d = out[form] - out["base"]
            shares[scheme, form] = (d[ent[idx]].sum() / d.sum()
                                    if d.sum() < 0 else None)
            for lbl, m in subsets:
                mu, t, tc, n, g = paired(out[form][m] - out["base"][m],
                                         wk[idx][m])
                print(f"  {scheme:<7}{form:<11}{lbl:<13}{n:>7,}{g:>6}"
                      f"{out['base'][m].mean():>9.5f}{mu:>+10.5f}{t:>+7.2f}"
                      f"{tc:>+8.2f}")
            if scheme == "roll4":
                per = [(out[form][out["fold"] == f]
                        - out["base"][out["fold"] == f]).mean() for f in range(1, 5)]
                print(f"  {'':<7}{form:<11}per fold: "
                      + "  ".join(f"{v:+.5f}" for v in per))
        for lbl, lams in out["lam"].items():
            print(f"  {'':<7}{lbl:<11}lambda: " + ", ".join(f"{v:.3f}" for v in lams))
        print()
    return shares


def late_elo(pairs, cache_elo):
    """Elo for every pair with each day's supplement after its main draw,
    recomputed from records as deep as curves.build_cache reads."""
    import backtest as B
    k = B._FP.get("elo_k", 16)
    d0 = min(w["day"] for w, _l in pairs)
    y0 = B.history_from((dt.date(2000, 1, 1) + dt.timedelta(days=d0)).year)
    recs = B.records(y0, None)
    supp = B._supplement(recs, None)
    # (day, winner, loser) is not unique -- a group match and the final of
    # one event share it -- but the cache holds its rows in walk order, so
    # the n-th cached copy of a key is the n-th record with it
    key = {}
    for i, r in enumerate(recs):
        key.setdefault((r[0], r[1], r[2]), []).append(i)
    ix = [(key.get((w["day"], w["pid"], l["pid"])) or [None]).pop(0)
          for w, l in pairs]
    if any(i is None for i in ix):
        sys.exit(f"  {sum(i is None for i in ix)} cached matches are not in "
                 "the records -- rebuild the cache (curves.py build)")
    std = np.asarray(B.elo_baseline(recs, k=k, supp=supp))[ix]
    # the same supplement, each row after the main draw it would otherwise
    # precede (elo_baseline orders by day first): a Challenger half a day
    # after its own date, tour qualifying half a day after its EVENT'S
    # START -- load.qual_day dates it the day before, so half a day after
    # that would still precede the draw.  Supplement rows carry no level or
    # round, so tour qualifying is keyed by (day, winner, loser) from the
    # load() qc_records reads; no Challenger row shares a key with one
    from load import load, qual_day, QUAL_ROUNDS
    tq = {(qual_day(m), m.w_id, m.l_id)
          for m in load(y0, None, qual_chall=True)[0]
          if m.level != "C" and m.rnd in QUAL_ROUNDS}
    late = np.asarray(B.elo_baseline(
        recs, k=k, supp=[(r[0] + (1.5 if (r[0], r[1], r[2]) in tq else 0.5),)
                         + tuple(r[1:]) for r in supp]))[ix]
    diff = np.abs(std - np.asarray(cache_elo)).max()
    print(f"  Elo recomputed from {y0} at K={k:g}: standard vs the cache's "
          f"elo_p, max |diff| {diff:.1e}"
          + ("" if diff < 1e-9 else "  -- NOT the cache's Elo, so the late "
             "line compares unlike Elos"))
    moved = int((np.abs(late - std) > 1e-12).sum())
    print(f"  the late Elo differs from it on {moved:,} of {len(ix):,} matches")
    if supp and not moved:
        sys.exit("  the late Elo equals the standard one: --late holds "
                 "nothing back (has the supplement's dating changed? "
                 "load.qual_day)")
    return late


def main():
    args = sys.argv[1:]
    path = args[args.index("--cache") + 1] if "--cache" in args else C.CACHE
    with open(path) as fh:
        rows = json.load(fh)
    pairs = C.match_pairs(rows)
    k = C._shipped_k()
    names = list(C.ADOPTED)
    elo = {"term": [w["elo_p"] for w, _l in pairs]}
    print(f"Elo after the curves: {len(pairs):,} matches from {path}\n"
          f"  shipped curves {names} at k={k:g}; every change is against them")
    if "--late" in args:
        elo["term_late"] = late_elo(pairs, elo["term"])
    res = score(pairs, elo, k, names)
    print()
    forms = ["curve"] + list(elo)
    shares = report(pairs, res, forms)
    print("  change: new minus the shipped curves alone, nats (negative is "
          "better); t and t_week carry its sign.\n")
    print("  Share of each gain that falls on Q/WC/LL matches (their summed "
          "change over the\n  summed change on all), per scheme.  Not one "
          "number: it moves with the half\n  that is scored, and where it "
          "is small the rest carries the gain (the no\n  Q/WC/LL lines "
          "above):")
    print(f"  {'':<11}" + "".join(f"{s:>8}" for s in res))
    for form in forms:
        print(f"  {form:<11}" + "".join(
            f"{'--':>8}" if shares[s, form] is None
            else f"{shares[s, form]:>8.0%}" for s in res))
    print()
    print("To ship it (not done): price.py has no Elo.  It would need the Elo\n"
          "state -- every player's rating and match count from elo_baseline\n"
          "over all records plus the supplement at the shipped K -- written\n"
          "into weights.json at each refit and into the site's model.json;\n"
          "advanced at price time through every logged result before the\n"
          "match, the event's finished rounds included and a round-robin\n"
          "group held back as the walk holds it; lambda fitted on this cache\n"
          "and written to fitted_curves.json; and a gate that the live Elo\n"
          "equals the cache's for a sample of matches (rules 19 and 28).\n")
    print("What a live Elo could know.  Every line above learns from the\n"
          "qualifying and Challenger supplement up to the match.  term_late\n"
          "(--late) holds back only an event's own qualifying (dated the day\n"
          "before its start) and the same day's Challengers: a current\n"
          "supplement minus same-event qualifying, not the live feed.")
    end = supplement_end(pairs)
    last = max(w["day"] for w, _l in pairs)
    if end is not None and last - end > 14:
        print(f"The supplement on disk ends on {date(end)}; the cache runs "
              f"to {date(last)}.  An\nElo advanced on that feed has read no "
              f"qualifying or Challenger match for\n{last - end} days, so a "
              f"live Elo today would be weaker than any line above, by\n"
              f"an amount this cache cannot measure (handoff Next step 0).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
