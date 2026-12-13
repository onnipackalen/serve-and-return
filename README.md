# Serve & Return

A tennis match pricing model. Give it two players and it returns a fair
probability for each, plus a distribution over total games.

It works at the **point** level rather than the match level. Elo learns one bit
per match — who won. A tennis match contains around 150 service points, and the
archive records how many each player served and how many they won, so modelling
the point multiplies the usable information by two orders of magnitude without
collecting anything new. From two point probabilities, the rest is exact
combinatorics: point to game, game to set, set to match (Barnett–Clarke).

Illustrative output, as of 2026-12-12 (the ratings move every week):

```
$ python3 tennis.py
[bo3] > Sinner vs Alcaraz clay bo5

Jannik Sinner  vs  Carlos Alcaraz
----------------------------------------------------------------
  as of 2026-12-12   Clay   best of 5
  Jannik Sinner            serve 0.7699  return 0.5100  form_sd 0.0273  surface w=90% on 6,532 pts
  Carlos Alcaraz           serve 0.7194  return 0.5169  form_sd 0.0242  surface w=92% on 8,737 pts
  ...
  confidence  LOW  (measured deficit vs closing line ~+0.059 nats; close matchup)
              2,441 service pts on the thinner side, 0 recent matches, a player returning from layoff

  P(Jannik Sinner)  0.6380    fair 1.567
  P(Carlos Alcaraz)  0.3620    fair 2.762
```

## Does it work?

Walk-forward, refitting every 7 days on prior matches only and never training on
the week it prices. With main-tour data through 2026-11-24 (the Davis Cup Finals)
and qualifying and Challengers through 2026-12-07, the walk prices 43,553
matches; the earlier half fits the handful of global constants and the later
half, 22,484 matches, is the test:

| | log loss |
|---|---|
| coin flip | 0.69315 |
| Elo on main-tour results (K 16, tuned on the earlier half) | 0.62762 |
| Elo on the same results the ratings see, qualifying and Challengers included (K 20) | 0.61779 |
| that Elo blended with a surface-specific one | 0.61133 |
| **this model** | **0.60741** |

Elo is the fair baseline: it learns from who won. Given the same matches the
model beats it by 0.0104 nats (paired t +7.9) and the surface-blended Elo by
0.0039 (t +3.3); with its residual curves, which are worth another 0.0044 out of
sample, by 0.0148 and 0.0083 (t +10.8 and +6.7). Until 2026-12-10 this table
read "tuned Elo 0.66323": the Elo loser update had a bug that made every K but
the smallest run away, so the published margin was five to six times too large.
Against the model that shipped before 2026-12-12, on 28,736 identical matches,
this one is better by 0.0020 nats before the curves and, on the 22,989 of them
the curves are scored on, 0.0022 after (t +6.1 and +5.3, and on both halves of
the walk); on grass, where the night's last change lands (a player's grass
rating is now judged against his hard and carpet record only, no longer his
clay one as well), by 0.0083 and 0.0065 (t +3.2 and +2.5).

Against the market, on matches joined to Pinnacle's closing line, it loses: on
2,393 matches of the 2025 season it scores 0.61981 to the closing line's 0.60363,
and 2024 is the same story (0.60363 to 0.58509 on 2,516); those are prices
before the curves, which close roughly a quarter of the gap. Nor does it help as a
second opinion: blended with the closing line, fitted on one season and scored
on the other, the model gets no positive weight (slightly negative, within one
standard error of zero) and the blend does no better than the market alone
(`tools/odds/blend.py`). No
amount of recalibration helps: an optimal rescaling of the model's log-odds
closes almost none of the gap. Most of the loss sits where the model and the
market disagree most, but any noisy copy of the market would show the same, so
that says little about why.

That is the honest headline. It beats an Elo that learns from the same results,
clearly, by about a hundredth of a nat; it beats a surface-aware Elo by less;
and it does not beat a bookmaker.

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
This project does not host or redistribute that data — if you have a
legitimate copy, the layout above is all you need. Everything the
model does is reproducible from it; nothing here depends on a particular
distribution of it.

Then:

```bash
python3 update.py --check     # verify the data loaded
python3 tennis.py fit         # derive player weights (seconds)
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
python3 tennis.py gates                # nine correctness gates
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
