"""
Extended sweep.   PYTHONPATH=. python3 tools/tune2.py

SUPERSEDED, kept as the record of the 2026-09-08 sweep: tools/knobsweep.py
sweeps the constants now, paired and on both halves (rules 1 and 32), and
backtest.py writes fitted_params.json (rule 7).  So this prints its winner
and writes nothing: it used to write one scalar form_scale, which would now
sit beside the per-format scales backtest.py fits.

The first sweep put the optimum at the EDGE of the grid on two axes
(half_life=270, train_years=5), which means it found the boundary, not the
optimum.  This searches below both.

It also settles the old-vs-new comparison honestly.  The new config scores
fewer matches (a shorter half-life means fewer players clear MIN_PTS), so
comparing raw test log loss across configs rewards shrinking the sample.
Everything below is scored on the intersection.
"""

import time

from backtest import (records, walk_forward, price_player, logloss, score,
                      fit_calibration, apply_cal, fit_scales)

CONFIGS = [
    (730, 300, 8),      # what shipped before
    (270, 150, 5),      # winner of the first sweep
    (180, 150, 5),
    (180, 75, 5),
    (120, 150, 5),
    (120, 75, 4),
    (220, 150, 4),
    (270, 150, 3),
]
SCALES = (0.6, 0.75, 0.85, 1.0, 1.2, 1.4)


if __name__ == "__main__":
    recs = records(2005, None)
    print(f"{len(recs):,} matches\n")

    store = {}
    for hl, pw, yy in CONFIGS:
        t0 = time.time()
        store[(hl, pw, yy)] = dict(walk_forward(
            recs, half_life=hl, prior_weight=pw, train_years=yy,
            player_mode=True))
        print(f"  ran hl={hl:<5} pw={pw:<4} yrs={yy}   "
              f"{len(store[(hl,pw,yy)]):>7,} scorable   "
              f"{time.time()-t0:.0f}s", flush=True)

    common = sorted(set.intersection(*(set(v) for v in store.values())))
    span = recs[common[-1]][0] - recs[common[0]][0]
    cut = recs[common[0]][0] + span // 2
    tr = [i for i in common if recs[i][0] < cut]
    te = [i for i in common if recs[i][0] >= cut]
    print(f"\ncommon set {len(common):,}  (train {len(tr):,} / test {len(te):,})")
    print("every config scored on exactly these matches\n")

    print(f"{'half_life':>10} {'prior_w':>8} {'years':>6} {'scale':>9}"
          f"   {'train ll':>9}   {'TEST ll':>9} {'brier':>8} {'acc':>7}")
    out = []
    for (hl, pw, yy), preds in store.items():
        # form_scale on TRAIN, per format, as backtest.py fits it
        bs = fit_scales(preds, tr, grid=SCALES)
        best = logloss([price_player(preds[i], bs) for i in tr])
        b = fit_calibration([price_player(preds[i], bs) for i in tr])
        tll, tbr, tac, _ = score([apply_cal(price_player(preds[i], bs), b)
                                  for i in te])
        out.append((tll, hl, pw, yy, bs, b, best))
        tag = "  <- previous" if (hl, pw, yy) == (730, 300, 8) else ""
        print(f"{hl:>10} {pw:>8} {yy:>6} "
              f"{bs[3]:>4.2f}/{bs.get(5, bs[3]):<4.2f}   {best:>9.5f}   "
              f"{tll:>9.5f} {tbr:>8.5f} {tac:>7.4f}{tag}", flush=True)

    # selection on TRAIN, never on TEST
    out.sort(key=lambda r: r[6])
    tll, hl, pw, yy, sc, b, trll = out[0]
    prev = [r for r in out if (r[1], r[2], r[3]) == (730, 300, 8)][0]
    print(f"\n{'='*66}")
    print(f"BEST ON TRAIN   half_life={hl}  prior_weight={pw}  train_years={yy}"
          f"  form_scale={sc[3]:.2f}/{sc.get(5, sc[3]):.2f}")
    print(f"  test log loss {tll:.5f}   vs previous config {prev[0]:.5f}"
          f"   ({prev[0]-tll:+.5f})")

    # Nothing is written back.  This used to put one scalar form_scale, a
    # calibration slope and a key no other writer knows into the
    # fitted_params.json of the working directory, beside the per-format
    # scales backtest.py fits.  A winner here is adopted by setting its
    # keys in fitted_params.json and refitting with backtest.py, which
    # fits the rest and writes back what it ran with (rule 7).
    print("\nnot written: set the winner in fitted_params.json, then refit "
          "with backtest.py")
