# Serve & Return

A tennis match pricing model. Give it two players and it returns a fair
probability for each, plus a distribution over total games.

It works at the **point** level rather than the match level. Elo learns one bit
per match — who won. A tennis match contains around 150 service points, and the
archive records how many each player served and how many they won, so modelling
the point multiplies the usable information by two orders of magnitude without
collecting anything new. From two point probabilities, the rest is exact
combinatorics: point to game, game to set, set to match (Barnett–Clarke).

```
$ python3 tennis.py
[bo3] > Sinner vs Alcaraz clay bo5

Jannik Sinner  vs  Carlos Alcaraz
----------------------------------------------------------------
  as of 2026-11-11   Clay   best of 5
  Jannik Sinner            serve 0.7696  return 0.5086  form_sd 0.0376  surface w=90% on 6,532 pts
  Carlos Alcaraz           serve 0.7138  return 0.5150  form_sd 0.0325  surface w=92% on 8,737 pts
  ...
  confidence  LOW  (measured deficit vs closing line ~+0.031 nats; close matchup)
              2,671 service pts on the thinner side, 0 recent matches, a player returning from layoff

  P(Jannik Sinner)  0.6756    fair 1.480
  P(Carlos Alcaraz)  0.3244    fair 3.082
```

## Does it work?

Walk-forward, refitting every 7 days on prior matches only and never training on
the week it prices. With data through 2026-11-24 (the Davis Cup Finals) the walk
prices 43,362 matches; the earlier half fits the handful of global constants and
the later half, 22,390 matches, is the test:

| | log loss |
|---|---|
| coin flip | 0.69315 |
| Elo on main-tour results (K 16, tuned on the earlier half) | 0.62767 |
| Elo on the same results the ratings see, qualifying and Challengers included (K 20) | 0.61801 |
| **this model** | **0.60905** |

Elo is the fair baseline: it learns from who won, and given the same matches the
model beats it by 0.0090 nats (paired t +6.9). Until 2026-12-10 this table read
"tuned Elo 0.66323": the Elo loser update had a bug that made every K but the
smallest run away, so the published margin was five to six times too large.

Against the market, on matches joined to Pinnacle's closing line, it loses: on
2,388 matches of the 2025 season it scores 0.62214 to the closing line's 0.60373,
and 2024 is the same story (0.60561 to 0.58556 on 2,512). Nor does it help as a
second opinion: blended with the closing line, fitted on one season and scored
on the other, the model gets no positive weight (slightly negative, within one
standard error of zero) and the blend does no better than the market alone
(`tools/odds/blend.py`). The
gap is **ordering, not calibration** — an optimal rescaling of the model's
log-odds closes about 2% of it, so no amount of recalibration helps. Where the
model agrees with the market it *is* the market; essentially all of the loss is
concentrated in confident disagreement.

That is the honest headline. It beats an Elo that learns from the same results,
clearly but by less than a hundredth of a nat, and it does not beat a bookmaker.

The repository is as much a record of **what did not work** as what did.
Head-to-head, opponent style, height, ranking, clutch (break points saved),
travel, elevation change, surface switch, and "does he play better against good
players" were all built, measured out of sample, and rejected.
[docs/measurements.md](docs/measurements.md) has the numbers.

## Setup

Python 3.10+ and one dependency.

```bash
pip install -r requirements.txt
```

### The data

**No tennis data is in this repository and none can be** — see [NOTICE](NOTICE).

The model reads Jeff Sackmann's ATP match files: one `atp_matches_<year>.csv`
per season, carrying the result plus serve counts (`w_svpt`, `w_1stIn`,
`w_1stWon`, `w_2ndWon`, and the loser's equivalents). Put them here:

```
data/sackmann/atp/atp_matches_1968.csv
data/sackmann/atp/atp_matches_1969.csv
...
```

**Sackmann withdrew his repositories in 2026** and the canonical source is gone.
This project does not host that data, mirror it, or point you at a mirror — if
you have a legitimate copy, the layout above is all you need. Everything the
model does is reproducible from it; nothing here depends on a particular
distribution of it.

Then:

```bash
python3 update.py --check     # verify the data loaded
python3 tennis.py fit         # derive player weights (a few minutes)
python3 tennis.py gates       # prove nothing is broken
```

Run commands from the repository root. Without data, every command says so and
exits — it will not quietly produce a price from nothing.

## Using it

```bash
python3 tennis.py                      # interactive prompt
python3 tennis.py app                  # browse it: roster, player pages, prices
python3 tennis.py price Sinner Alcaraz clay bo5 --at "Roland Garros"
python3 tennis.py sim Sinner Alcaraz clay bo5    # totals and set scores
python3 tennis.py gates                # five correctness gates
```

Names are forgiving — a surname, initials, `Alcaraz, Carlos`, or a typo all
resolve, and an unmatched name suggests the nearest ones.

`tennis.py app` serves a local page on `127.0.0.1` only.

## How it is built

```
archive CSVs ──> load.py ──> ratings.py ──> weights.py ──> price.py
                  parse +     opponent-      surface +      P(win),
                  validate    adjusted       volatility     total games
                              serve/return
```

The core problem the ratings solve is circular: a player's serve percentage
depends on the returners they faced, and those returners' quality depends on the
servers *they* faced. One correction pass is worse than none (it recovers the
true rating at slope 0.61 against a known answer); alternating both sides to
convergence recovers it at 1.03.

On top sit a small number of residual corrections, each a bucketed *curve*
rather than a coefficient — several of these effects are humps, and a straight
line fitted to a hump reports zero. They are applied antisymmetrically, in
log-odds.

## Reading further

- **[docs/measurements.md](docs/measurements.md)** — every measurement, every
  rejected idea, and why.
- **[docs/handoff.md](docs/handoff.md)** — working notes: current state, the
  rules that keep the measurements honest, and the traps already fallen into.
- **[docs/notebook.md](docs/notebook.md)** — the full lab notebook, in order,
  including the dead ends. Both are written to a future self and read like it.

## Licence

Code is MIT ([LICENSE](LICENSE)). Data is not distributed here and belongs to
its sources — read [NOTICE](NOTICE) before using this for anything beyond
personal study. The match data's own licence is non-commercial.
