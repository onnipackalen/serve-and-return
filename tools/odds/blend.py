"""Does the model add anything to the closing line?

    python3 tools/odds/blend.py          (reads tools/odds/disagree_cache.json;
                                          rebuild it with disagree.py build)

M4 says the model is behind Pinnacle's closing line.  That leaves one way the
model could still be worth something against the market: as a second opinion
combined with it.  This fits the two-term logistic blend

    logit P(win) = a * logit(closing) + b * logit(model)

on one season and scores it on the other (no intercept: each row is the
winner's side, and logit(1 - p) = -logit(p), so the fit is antisymmetric by
construction).  If the model carries information the closing line does not,
b comes out positive and the blend beats the market out of sample.  The
market alone (a = 1, b = 0) and the market rescaled (b = 0, a fitted) are the
baselines; every comparison is paired, match by match, on the held-out
season.  b is printed with its standard error from the fit's Hessian, and a
final fit pools every season for the tightest interval on b (in-sample, so
it says how large b could be, not how well a blend would score).

Read b against its standard error before reading its sign: a b within a
standard error or two of zero says the model adds nothing measurable given
the close, not that its departures point the wrong way.

The model price here is the walk-forward rating path before the residual
curves, priced the way M4 prices it: the two walks refit on the same 7-day
schedule, from the history weights.build loads (backtest.history_from), and
score the same matches, so "model alone" is m4's figure (2025: 0.62193 on
2,388 matches in both, 2026-12-12).  Until 2026-12-12 they differed in the
fourth decimal (0.62201 here, 0.62214 in m4, 2026-12-07): disagree.py's
records started in 2013 and m4.py's ten years before the season scored, so
the 12-year long window inside weights.derive (the rating behind the prior,
the surface contrast and the form volatility) was short in every m4 refit
and in disagree.py's first season.
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "disagree_cache.json")


def logit(p):
    p = min(max(p, 1e-9), 1 - 1e-9)
    return math.log(p / (1 - p))


def losses(w, X):
    """Per-match log loss of the winner's side."""
    return np.logaddexp(0.0, -(X @ w))


def fit(X):
    """Newton's method on the mean log loss (convex, converges in a few steps).

    Returns the weights and their standard errors (the inverse of the summed
    Hessian at the optimum, i.e. the usual logistic-regression errors).
    """
    w = np.ones(X.shape[1]) / X.shape[1]
    for _ in range(100):
        s = 1.0 / (1.0 + np.exp(X @ w))
        g = -(X * s[:, None]).mean(0)
        H = (X * (s * (1 - s))[:, None]).T @ X / len(X)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-10:
            break
    s = 1.0 / (1.0 + np.exp(X @ w))
    H = (X * (s * (1 - s))[:, None]).T @ X
    se = np.sqrt(np.diag(np.linalg.inv(H)))
    return w, se


def paired(a, b):
    """Mean of a - b and its paired t (t > 0: b is better)."""
    d = a - b
    return d.mean(), d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))


def main():
    if not os.path.exists(CACHE):
        sys.exit("no cache: run  python3 tools/odds/disagree.py build  first")
    rows = json.load(open(CACHE))
    if rows and "year" not in rows[0]:
        sys.exit("the cache predates the season field: re-run  "
                 "python3 tools/odds/disagree.py build")
    by = {}
    for r in rows:
        by.setdefault(r["year"], []).append((logit(r["bp"]), logit(r["mp"])))
    seasons = sorted(y for y in by if len(by[y]) >= 500)
    print(f"seasons with >= 500 matches joined to Pinnacle closing: "
          + ", ".join(f"{y} ({len(by[y]):,})" for y in seasons))
    if len(seasons) < 2:
        sys.exit("need two seasons: fit on one, score on the other")
    print()
    for tr in seasons:
        for te in seasons:
            if te == tr:
                continue
            Xtr, Xte = np.array(by[tr]), np.array(by[te])
            market = losses(np.array([1.0]), Xte[:, [0]])
            model = losses(np.array([1.0]), Xte[:, [1]])
            a, _ = fit(Xtr[:, [0]])
            rescaled = losses(a, Xte[:, [0]])
            w, se = fit(Xtr)
            blend = losses(w, Xte)
            d_r, t_r = paired(market, rescaled)
            d_b, t_b = paired(market, blend)
            d_m, t_m = paired(rescaled, blend)
            print(f"fit {tr}, score {te}  ({len(Xte):,} matches)")
            print(f"  market alone            {market.mean():.5f}")
            print(f"  model alone             {model.mean():.5f}   "
                  f"({model.mean() - market.mean():+.5f} vs market)")
            print(f"  market rescaled         {rescaled.mean():.5f}   "
                  f"a = {a[0]:.3f}          {-d_r:+.5f} vs market, t {t_r:+.2f}")
            print(f"  market + model blend    {blend.mean():.5f}   "
                  f"a = {w[0]:.3f}, b = {w[1]:+.3f}  {-d_b:+.5f} vs market, t {t_b:+.2f}")
            print(f"    b = {w[1]:+.3f} +- {se[1]:.3f} (z {w[1] / se[1]:+.2f}) on the {tr} fit;"
                  f" the model term vs the rescaled market: {-d_m:+.5f}, t {t_m:+.2f}")
            print()
    X = np.vstack([np.array(by[y]) for y in seasons])
    w, se = fit(X)
    a, _ = fit(X[:, [0]])
    n = len(X)
    lr = 2 * n * (losses(a, X[:, [0]]).mean() - losses(w, X).mean())
    p = math.erfc(math.sqrt(max(lr, 0.0) / 2))          # chi-square, 1 df
    print(f"pooled, all {len(seasons)} seasons in sample ({n:,} matches): "
          f"a = {w[0]:.3f}, b = {w[1]:+.3f} +- {se[1]:.3f} "
          f"(95% {w[1] - 1.96 * se[1]:+.2f} to {w[1] + 1.96 * se[1]:+.2f}); "
          f"likelihood ratio for b = 0: {lr:.2f}, p {p:.2f}")
    print()
    print("b is the model's weight given the market: positive would mean the model "
          "knows something the closing line does not.\n"
          "vs market: negative is better; t > 0 means better than the market alone.")


if __name__ == "__main__":
    main()
