"""M4 -- the gate.  Does the model beat the bookmaker's closing line?

    python3 tools/odds/m4.py 2025

Everything else in this project is measured against Elo, which knows only
who beat whom.  Closing odds are the real benchmark: they are the market's
final word, they already contain the information Elo lacks, and if the model
cannot match them then no further feature will save it.

Method, and the parts that matter:

  * model prices are WALK-FORWARD.  Each match is priced from a fit derived
    only from matches before it, exactly as backtest.py does.  Nothing here
    sees a result before pricing it.
  * the book's price is DEVIGGED.  Raw decimal odds sum to more than 1 in
    probability; the margin is removed proportionally so the comparison is
    against the market's opinion rather than its markup.
  * both sides are scored on the SAME matches, oriented the same way
    (probability assigned to the player who actually won), so log loss is
    directly comparable.
  * the matches are the ones the walk-forward headline scores: both
    players with backtest.MIN_PTS (1,500) service points behind their
    ratings at match time, and serve stats in the archive.  A joined match
    outside that is DROPPED, and so is one that two odds rows joined, whose
    own closing price is then unknown; the drops are counted by cause,
    printed and saved beside the gap -- a market check that only covers the
    well-measured players has to say so.

Beating closing on log loss is a strong claim and unlikely.  Matching it
would already be notable.  Losing to it by a little tells you where the gap
is; losing by a lot tells you the premise needs work.
"""

import collections
import datetime as dt
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import backtest as B
from fit import to_day
from join import archive_matches, join
from load_odds import load_season, devig


# why a joined match was not scored, in the order they are tested
DROPS = {
    "duplicate_join": "two or more odds rows joined it (the join's date "
                      "window reached another event's match), so which "
                      "closing price is its own is not known",
    "under_min_pts": f"a player under {B.MIN_PTS:,} service points at match "
                     "time (backtest.MIN_PTS, the headline's floor)",
    "walkover": "a walkover: no match was played",
    "no_stats": "no usable serve stats in the archive, so no rating row",
    "no_price": "no usable closing price",
}


def record(year, rows, buckets, joined, dropped):
    """Leave the headline where the app can read it: data/market_check.json,
    one entry per season, overwritten each time the season is re-scored.
    joined is how many archive matches the odds rows found (two rows on one
    match count once); dropped counts the joined matches not scored, by
    DROPS key, so n + the drops = joined."""
    path = os.path.join(ROOT, "data", "market_check.json")
    # the causes the page lists beside price.market_record's left_out
    # (joined - n) must add up to it; checked here, where it holds by
    # construction, rather than where the app reads the file
    kept = {k: dropped[k] for k in DROPS if dropped.get(k)}
    if len(rows) + sum(kept.values()) != joined:
        sys.exit(f"m4: {len(rows):,} scored + {sum(kept.values()):,} dropped "
                 f"({kept}) is not the {joined:,} joined -- a drop cause "
                 f"outside DROPS? {path} not written")
    try:
        with open(path) as fh:
            cur = json.load(fh)
    except (OSError, ValueError):
        cur = {}
    mps = [r[0] for r in rows]
    bps = [r[1] for r in rows]
    cur[str(year)] = {
        "n": len(rows), "model": logloss(mps), "closing": logloss(bps),
        "gap": logloss(mps) - logloss(bps),
        "buckets": {b: {"n": len(v),
                        "model": logloss([x[0] for x in v]),
                        "closing": logloss([x[1] for x in v])}
                    for b, v in buckets.items() if v},
        "joined": joined,
        "min_pts": B.MIN_PTS,
        "dropped": kept,
        "computed": dt.date.today().isoformat(),
        "note": "walk-forward model before the residual curves and news, "
                "against Pinnacle closing devigged proportionally; buckets "
                "are |model - closing|. Scored only where both players "
                f"have {B.MIN_PTS:,}+ service points at match time "
                "(backtest.MIN_PTS, as the walk-forward headline is), "
                "the match has serve stats and one odds row joined it: of "
                "`joined` archive matches, `dropped` counts those left "
                "out, by cause",
    }
    with open(path, "w") as fh:
        json.dump(cur, fh, indent=2)
    return path


def logloss(ps):
    return -sum(math.log(max(min(p, 1 - 1e-12), 1e-12)) for p in ps) / len(ps)


def brier(ps):
    return sum((1.0 - p) ** 2 for p in ps) / len(ps)


def main():
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2025
    path = os.path.join(HERE, "data", f"{year}.xlsx")
    if not os.path.exists(path):
        sys.exit(f"missing {path}")

    print(f"M4: model vs Pinnacle closing, {year}\n")

    odds = [o for o in load_season(path) if o["psw"] and o["psl"]]
    matches = archive_matches(year - 1, year + 1)
    pairs, fails, _unres = join(odds, matches)
    print(f"joined {len(pairs):,}/{len(odds):,} odds rows to archive matches")
    # One archive match, one odds row.  A date window can hand the same
    # pair's match at the next event a second row (review #75: the 2025
    # Rome final's odds on Roland Garros's final); which closing price is
    # that match's own is then unknown, so it is not scored.  `joined`
    # counts archive matches, not odds rows.
    claims = collections.Counter(id(m) for _o, m in pairs)
    joined = len(claims)
    if joined < len(pairs):
        print(f"  ! {len(pairs) - joined:,} of those rows joined an archive "
              f"match another row had joined: "
              f"{sum(1 for c in claims.values() if c > 1):,} matches, left "
              f"out below")

    # walk-forward model prices, from the model that ships: every refit sees
    # the history weights.build loads (backtest.history_from).  Until
    # 2026-12-12 the records began ten years before the season, two short of
    # the 12-year long window behind the prior, the surface contrast and
    # form_sd.  Pricing starts a season early, since a season's first events
    # start in late December (2024-12-30 for 2025).
    y0 = B.history_from(year - 1)
    print(f"pricing walk-forward from {year - 1}, records from {y0} "
          f"(this is the slow part) ...", flush=True)
    recs = B.records(y0, year + 1)
    scale = None              # each format's shipped form_scale (price.format_scale)
    dens_w = B._FP.get("dens_w", 0.0)
    model_p = {}
    for idx, tup in B.walk_forward(recs, player_mode=True,
                                   start=to_day(f"{year - 1}0101")):
        day, w_id, l_id = recs[idx][0], recs[idx][1], recs[idx][2]
        # keyed by the match, round included: a group match and a final
        # between the same two players share (day, winner, loser)
        model_p[(day, recs[idx][B.R_TID], recs[idx][B.R_RND],
                 w_id, l_id)] = B.price_player(
            tup, scale, style_w=0.0, h2h_w=0.0, dens_w=dens_w)
    print(f"  priced {len(model_p):,} matches")

    # every match the walk could price.  One of these it did not price had
    # a player under MIN_PTS: past its burn-in, that is walk_forward's only
    # filter.  A joined match not in here has no serve stats.
    rated = {(r[0], r[B.R_TID], r[B.R_RND], r[1], r[2]) for r in recs}
    rows, dropped, seen = [], collections.Counter(), set()
    for o, m in pairs:
        if claims[id(m)] > 1:
            if id(m) not in seen:
                seen.add(id(m))
                dropped["duplicate_join"] += 1
            continue
        key = (to_day(m["date"].strftime("%Y%m%d")), m["tid"], m["round"],
               m["w_id"], m["l_id"])
        mp = model_p.get(key)
        if mp is None:
            dropped["under_min_pts" if key in rated else
                    "walkover" if "W/O" in m["score"].upper() else
                    "no_stats"] += 1
            continue
        bp = devig(o["psw"], o["psl"])
        if bp is None:
            dropped["no_price"] += 1
            continue
        rows.append((mp, bp, o, m))

    if not rows:
        sys.exit("nothing to score -- the model priced none of the joined matches")

    mps = [r[0] for r in rows]
    bps = [r[1] for r in rows]
    print(f"\nscored on {len(rows):,} of the {joined:,} joined matches "
          f"(both a model price and a closing price); dropped "
          f"{sum(dropped.values()):,}:")
    for k, why in DROPS.items():
        if dropped.get(k):
            print(f"  {dropped[k]:>6,}  {why}")
    print()

    print(f"  {'':<26} {'log loss':>9} {'brier':>8} {'acc':>7}")
    for nm, ps in (("model (walk-forward)", mps),
                   ("Pinnacle closing (devig)", bps)):
        acc = sum(1 for p in ps if p > 0.5) / len(ps)
        print(f"  {nm:<26} {logloss(ps):>9.5f} {brier(ps):>8.5f} {acc:>7.4f}")
    gap = logloss(mps) - logloss(bps)
    print(f"\n  gap: {gap:+.5f} nats "
          f"({'model is WORSE' if gap > 0 else 'model is BETTER'})")

    # where the disagreement lives
    print("\n  by how far the model departs from the market:")
    buckets = collections.defaultdict(list)
    for mp, bp, _o, _m in rows:
        d = abs(mp - bp)
        b = "0-2%" if d < .02 else "2-5%" if d < .05 else \
            "5-10%" if d < .10 else "10%+"
        buckets[b].append((mp, bp))
    for b in ("0-2%", "2-5%", "5-10%", "10%+"):
        v = buckets.get(b, [])
        if not v:
            continue
        m_ = logloss([x[0] for x in v])
        k_ = logloss([x[1] for x in v])
        print(f"    {b:<7} n={len(v):>5}   model {m_:.4f}   closing {k_:.4f}   "
              f"gap {m_-k_:+.4f}")

    print(f"\n  recorded in "
          f"{os.path.relpath(record(year, rows, buckets, joined, dropped), ROOT)}")

    # flat-stake test: bet when the model thinks the price is wrong
    print("\n  flat-stake betting on model edge (1 unit, closing price):")
    print(f"    {'edge':>6} {'bets':>6} {'won':>6} {'ROI':>8}")
    for thr in (0.02, 0.05, 0.08, 0.12):
        stake = won = ret = 0
        for mp, bp, o, _m in rows:
            # back the winner's side if the model likes it more than the book
            if mp - bp > thr:
                stake += 1
                won += 1
                ret += o["psw"] - 1
            # or the loser's side, where the model is lower than the book
            elif (1 - mp) - (1 - bp) > thr:
                stake += 1
                ret -= 1
        if stake:
            print(f"    {thr:>6.0%} {stake:>6} {won:>6} "
                  f"{ret/stake:>+8.2%}")
    print("\n  (a positive ROI at closing prices would be a real edge; "
          "at these sample sizes treat it as a hint, not a result)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
