# HANDOFF — read this first

Tennis match pricing model. Point-based (Barnett–Clarke) with opponent-adjusted
serve/return ratings, per-player surface and volatility weights, walk-forward
validated, and measured against the bookmaker's closing line.

**New session: read this, then `docs/notebook.md`.** That is the running
lab notebook — every finding, every dead end, in order.

**State on handover (2026-12-12).** **The second review's fixes, the
qualifying/Challenger supplement restored, and a refit — on branch
`overnight-20261212`, committed locally, not pushed and not merged into
main: the user decides both** (Next steps item 0). Overnight, with the user
asleep ("find flaws, improve, don't ask"), the 128 findings of the second
flaw review were worked in twelve groups, each in its own clone and branch,
reviewed and squash-merged; the merged tree was refit (339d83f), a final
review of the whole diff confirmed 7 defects (all fixed in 85f98dc), and it
was refit again (6dd6f4d). Last, **review finding #115 shipped**: the grass
surface contrast is taken against hard and carpet only (a293532), and the
chain ran a third time (65a6701). Every finding's status is in
`docs/review-20261211.md` (the table at its end): fixed 101, partly 10,
not adopted 2, open 6, refuted 2, not worth it 6, explainer 1. **0.60741 on
22,484 test matches** (43,553 scorable; Brier 0.21089, accuracy 0.6567;
0.60787 and 0.21110 before #115) — not comparable to 0.60905 on 22,390; the
paired number is. **Tonight against what shipped (f3a65ae), on 28,736
identical matches: −0.00204 before the curves (t 6.12, week-clustered 6.70;
halves −0.00226 at t 4.17 and −0.00182 at t 4.69) and −0.00219 after them
(t 5.33, week 6.07; halves −0.00218 at t 3.57 and −0.00219 at t 4.00).**
With a qualifier or lucky loser in the match −0.00371 before and −0.00399
after (t 5.11 / 4.37); on grass −0.00826 before (t 3.15) and −0.00653 after
(t 2.47); best of five −0.00523 before (t 4.42) and −0.00340 after (t 2.74,
but halves t 1.59 / 2.30); the second half of 2026 alone (no grass match in
it) is not significant (−0.00029 / −0.00069, t 0.26 / 0.45). **ALL GATES
PASS — nine gates now** (`check`, `ratings`, `load`,
`venues --gate`, `players`, `features`, `tools/curves.py selftest`, `price
--gate`, `backtest --gate`). What changed in the model: **(1) the
qualifying/Challenger supplement is back** (the old Next step 0, done):
`data/manual_qual_chall.csv`, 4,176 rows emitted from the tennisabstract
pages and merged, never regenerated (newest 2026-12-07, no lag), and tour
qualifying is dated at its event's start − 1 (`load.qual_day`), so a
qualifier's wins reach his main-draw price; rated players at ≥ 1,500 service
points 269 → 356. **(2) The in-event update is a posterior step**, `ds =
w·res / (den + prior_weight + w·pts)` with w 2 and the residuals taken
against the surface's `serve_probs`; the old step could move a thin player by
twice his own residual and counted the surface twice (#47, #49). **(3)
`form_scale` per format, per match**: 0.50 for best of five when both
players have their own form_sd, else 0.70 (#110); the tour-wide form sd is
derived at each refit (0.0536; it was a hand-set 0.035, #48, #78); a Davis
Cup player with no rating prices `unrated_dc` 0.035 below the tour average on
serve and on return instead of at it (#50). **(4) The workload counts every
level**: `matches_28d`, `days_rest` and `comeback` count tour-level
qualifying and Challenger main-draw matches dated d−28..d−1 (Challenger
qualifying left out), in the cache and live: −0.00092 after the curves (t
3.95; halves t 3.27 / 2.32; #113). **(5) The confidence band is fitted on
that every-level workload**: GOOD / FAIR / LOW surprise −0.0006 / +0.0049 /
+0.0492 on 14,431, but GOOD and FAIR do not separate on the closing line
(0.0172 and 0.0164, se 0.0049; a tie at 0.0170 before #115). **(6) The
grass contrast (#115)**: a player's grass rating is shrunk toward his hard
and carpet rating plus the tour's grass offset, no longer toward all his
other surfaces (for a clay-heavy record, mostly clay); `surface_pool`
"Grass:Hard+Carpet", and only grass prices move. Paired against the old
pool: backtest's full walk −0.00045 (t 2.89, week 3.41; train −0.00044 at t
2.61, test −0.00046 at t 1.79), grass −0.00411 (t 2.90); the chain's
residual cache −0.00040 before the curves (t 1.91, week 2.42) and −0.00044
after (t 1.68, week 2.15) — on its own that instrument is borderline. Clay
against hard and carpet as well was rejected (rule 32). Its caveats are in
Known problems. Elo given the same results (K 20): margin +0.01038 before
the curves (t 7.88) and +0.01480 after (t 10.78); **a surface-blended Elo,
the fair baseline (#18): +0.00392 (t 3.28; t > 2 on both halves now) and
+0.00834 (t 6.72)**; main-tour Elo (K 16) +0.02021 / +0.02462. Six curves,
−0.00440, 4/4 folds. Market gap before the curves: 2025 +0.01619 (2,393
matches), 2024 +0.01855 (2,516). No fitted constant moved, before #115 or
after it (the flat-optimum rule; notebook, Session 2026-12-12). A late
polish the same night changed text and tooling only: the band panel no longer
says the closing-line check sorts all three bands, the k 1.25 figure is
re-measured on the cache of the time (6dd6f4d: −0.00014 at t −1.1; after
#115 the grid shows the same small edge), and `curves.py write` keeps
`elo_after_curves` when no curve value moves. A final check after #115
(eafe6c9) corrected notes and passages that still quoted the numbers before
it. The static site is rebuilt
from this branch on a branch of the same name in `../Tennis-site`, also local:
one commit on origin/main, dfbc797, built on 2026-12-13 from eafe6c9, after
#115 (136 golden questions, 0 errors; 82 of the 136 golden hashes differ from
the pre-#115 build's — every price and player page, 4 Wimbledon simulations,
3 player lists, meta and variables — and `cache/overnight-20261212/sitecheck.js`
carries the new ones). **Its browser check has not run yet** (the commit
message says "Browser check: pending"; Next steps 0). The explainer was
refreshed after #115 on 2026-12-13 and quotes 0.60741; what it still leaves
stale is in Known problems. Known problems and Next steps list every item
left open. **Start at Next steps item 0.**

**Earlier handover (2026-12-10).** **A review, and the fixes it asked
for.** The user asked for the project's flaws: 74 findings, each checked by a
skeptic (`cache/review-20261210/summary.md`). The live-path items were fixed
the same day, the diff was itself reviewed (14 of 16 findings held and were
fixed), and the chain ran again: **ALL GATES PASS** (seven now, with
`price.py --gate`). **0.60905 on 22,390 test matches** (43,362 scorable).
Four results change what this project says about itself. **(1) The Elo
baseline was broken**: its loser update read the winner's expected score, so
"beats a tuned Elo by 0.054" was the bug. Corrected, an Elo given the same
results the ratings see scores 0.61801 (K 20) and **the model's margin is
0.0090 at t +6.9** (0.0186 over a main-tour-only Elo). **(2) The curve layer
is six curves, −0.00403**: `event_gwp` and `event_sets_lost` earned their
place only through a round-robin leak (rows keyed per player per ROUND) and
were dropped; what ships now is +0.00142 against what shipped before on
identical matches, which is the leak's value going away. **(3) The live
in-event update ran two days in seven and double-counted**; a live price at a
running event now prices from the ratings before it began plus its matches,
exactly as the walk does, and a group match without its group. **(4) The year
2026 was hard-coded** in ~20 callers; the first 2027 refresh would have fed
2027 to the ratings and nothing else. Also: minted player ids were unstable
and shared between people (re-keyed; 4 players still minted), 21 rated players
had no name, and the app's second match kept the first one's entry codes and
odds. Not fixed, and now Next steps 0, 2 and 3: **the qualifying/Challenger
supplement stopped on 2026-06-01** (worth ~0.02 nats on scorable matches and
growing), `--date` prices that include the event's later rounds, and the
totals plumbing. Snapshots: `cache/before-fix-20261210/` (everything as it
was), `cache/after-fix1-20261210/` (between the two chain runs). Committed
afterwards as f3a65ae on main and pushed, with the site as db520a1.

**Earlier handover (2026-11-11).** **The model did not change; the data
did, and three things around it were fixed.** Data now runs through **2026-11-08**
(Stockholm; Almaty, Brussels, Lyon, Basel, Vienna and the Paris Masters
are in), and the full chain ran on it with **ALL GATES PASS**: **0.60937
on 22,379 test matches** (43,303 scorable) against tuned Elo's 0.66350 —
not comparable to 0.60852 (2026-10-17) or 0.60885 (2026-09-15), because
the scorable set moved. Every fitted constant refit to the same value
(`form_scale` 0.70, `form_sd` 0.040, `dens_w` 0.40, calibration OFF at
slope 1.010), every layer of the path sweep has the same sign and size,
the eight curves are worth **−0.00530** and all still earn their place,
the band sorts (GOOD / FAIR / LOW surprise **+0.0014 / +0.0056 /
+0.0178** on 14,342), and the market check is unchanged (2025 +0.01857,
2024 +0.02012 — the odds files end in 2025). Three fixes, each found on
the way: **(1) the results refresh was losing data.** A player's page on
tennisabstract lists only their last ~40–80 matches, and
`tools/ta/emit.py` rebuilt `data/manual_matches.csv` from the pages
alone, so every refresh silently dropped whatever had scrolled off them.
Today's first pass dropped 214 June–August rows and the stats of 205
more (Wimbledon 62 rows with stats → 22); the 2026-10-17 refresh had
already lost **105 rows and 164 with stats** the same way, unnoticed and
**not recoverable** from disk. The emit now **merges** with the existing
file (`merge_previous`; `refresh.py --fresh` for the old behaviour), and
the refresh was re-run through it: 1,377 rows, 1,036 with stats.
**(2) live `matches_28d` meant something else than the fitted one** —
it counted the current event and counted from today, where `build`
excludes the event and counts from its start, so a player three rounds
in read as match-fit live and cold in the residuals (rule 19). Fixed in
`features.live_workload`, and the workload gate now checks it (216/216).
**(3) the confidence band never looked at form or layoff when the curves
were off** (the app's toggle, `use_curves=False`), so a player back from
six months out read GOOD; and **below 1,500 service points it said
"assumes the worst" and showed FAIR**. `price.band_workload` now feeds
the band either way, and `unmeasured` carries 3 (LOW on its own); the
refit band file is byte-identical, since no fitted row is below the
floor. The app also no longer drops keystrokes typed fast after Enter.
Details in "What happened on 2026-10-17 and 2026-11-11" below; the
2026-09-16 state this paragraph used to describe is in its own section.
**Start at Next steps item 0.**

---

## The headline, and it is not flattering

**The model does NOT beat the market.** Re-run 2026-11-11 with identical
results (the odds files end with 2025, and the walk-forward prices for
2024–25 do not depend on later data); first run 2026-09-15 on the
shipped path in its final configuration — 7-day refit cadence, carry cap
0.08, age multipliers (0.50, 0.85), the age-dependent prior (`prior_mode`
age, `prior_age` (2, 0)), on the archive refreshed 2026-09-14 —
walk-forward, nothing tuned on odds, before the curve layer:

| season | matches | model | Pinnacle closing (devig) | gap |
|---|---|---|---|---|
| 2025 | 2,388 | 0.62230 | **0.60373** | +0.01857 (was +0.02027 with the flat own prior, +0.02159 with the tour-average prior, +0.02252 at 21 days, +0.02201 at 14, +0.0248 at 91) |
| 2024 | 2,512 | 0.60568 | **0.58556** | +0.02012 (was +0.02230 with the flat own prior, +0.02228 with the tour-average one — flat; +0.02382 at 21 days, +0.02325 at 14, +0.0293 at 91) |

**The age-dependent prior improved both seasons**, where the flat own
prior had helped 2025 and left 2024 where it was. The paired walk-forward
number ((2, 0) vs (1, 1) −0.00175 at t +6.94 on 43,075 identical matches,
and −0.00181 at t +7.17 on the ratings when the two residual caches are
paired) is the measurement; the market checks are two seasons
of it, and they are taken **before** the curve layer, which is exactly
where the gain is not hidden (rule 33). The curve layer, applied
downstream, is worth −0.0044 on the walk-forward set (six curves,
2026-12-12; −0.0040 on 2026-12-10, and the −0.0053 of the eight before it
was leak-inflated), so the live gap is roughly **+0.012** in 2025 — an
estimate: the gap is measured before the curves (Next steps item 5).
**Re-run 2026-12-12, after #115** (the grass contrast): 2025 **+0.01619**
on 2,393 (0.61981 against 0.60363), 2024 **+0.01855** on 2,516 (0.60363
against 0.58509). Earlier the same night (the restored supplement and the
night's fixes): 2025 +0.01641 (0.62004 against 0.60363), 2024 +0.01891
(0.60399 against 0.58509). Re-run 2026-12-10: 2025 +0.01833
(0.62206 against 0.60373), 2024 +0.02011 (0.60567 against 0.58556). `tools/odds/m4.py` writes
`data/market_check.json` (per season: n, model, closing, gap, the buckets
below), which is what the app's "the model" tab shows; re-run `python3
tools/odds/m4.py 2025` before quoting.

**Recalibration will not close the gap**, and most of it sits where the
model and the market disagree most — which any noisy copy of the market
would also show (review #70; read the paragraph after the table). By how far
the model departs from the market, 2025 / 2024 (the 2026-09-15 run; the
current buckets are in `data/market_check.json`):

| split | n | deficit 2025 | deficit 2024 |
|---|---|---|---|
| within 2% of the market | 510 / 555 | +0.0005 | −0.0019 |
| 2–5% | 697 / 718 | +0.0058 | +0.0043 |
| 5–10% | 686 / 742 | +0.0196 | +0.0173 |
| **10%+** | 495 / 497 | **+0.0537** | **+0.0718** |

The 10%+ bucket, where most of the gap lives (about half of it in 2025 and
two thirds in 2024 on 2026-12-12; not all of it), shrank again under the
age-dependent prior — **555 → 495** matches in 2025 and **540 → 497** in
2024 (under the flat own prior it had gone 602 → 555 and 597 → 540). (With
the flat own prior, 2026-09-14: within 2% 488 / 507 at +0.0004 / −0.0001;
2–5% 666 / 704 at +0.0078 / +0.0012; 5–10% 679 / 761 at +0.0211 / +0.0164;
10%+ 555 / 540 at +0.0516 / +0.0791. With the tour-average prior,
2026-09-12 late: within 2% 480 / 475 at −0.0003 / −0.0001; 2–5% 629 / 672
at +0.0096 / −0.0001; 5–10% 677 / 768 at +0.0244 / +0.0176; 10%+ 602 / 597
at +0.0484 / +0.0712.) Where the model agrees with the market it *is* the
market — in 2024 the within-2% bucket is now a shade *ahead* of the
closing line (−0.0019 on 555 matches). An
optimal rescaling of the log-odds closes 2% of the gap (measured at M4); do
not spend time on calibration layers.

**What the buckets do not show (review #70, 2026-12-11).** A
direction-random null — each model log-odds moved by ±|logit(model) −
logit(close)| with equal chance, the close as truth — loses about as much:
2025 +0.0182 against the null's +0.0164, and in the 10%+ bucket +0.0518
against +0.0544; 2024 +0.0204 against +0.0147, 10%+ +0.0728 against
+0.0495. Only the 5–10% bucket (both seasons) and 2024's 10%+ bucket lose
more than the null. Convexity puts any noisy copy's loss in its large
disagreements, and the rescaling test passes for one too (its optimal slope
closes 3–22% of the gap, the model's 0–7%). So "ordering, not calibration"
is not shown by these tables; the practical half stands: recalibration will
not close the gap.

**Nor is the model worth anything as a second opinion beside the closing
line** (2026-12-07, `tools/odds/blend.py`). The two-term logistic blend
`a·logit(closing) + b·logit(model)`, fitted on one season and scored on the
other, gives the model **no positive weight**: b = −0.137 ± 0.123 fitted on
2024 and −0.052 ± 0.114 fitted on 2025, each within about one standard error
of zero; pooled over both seasons −0.095 ± 0.084 (95% interval −0.26 to
+0.07, likelihood-ratio p 0.26). Out of sample the blend is **no better**
than the market alone — +0.00083 (t −1.03) on 2025's 2,388 and +0.00020 (t
−0.79) on 2024's 2,512, both noise — and no more than re-fitting the market's
own scale costs (the rescaled market alone is +0.00081 and +0.00037; against
it the model term is +0.00002 at t −0.05 and −0.00017 at t +1.04). Read the
sign as zero: given the close, the model's price adds nothing measurable, and
a small positive weight is not ruled out. So feeding the closing line in did
not produce a price that beats it. That is the rating-path price before the
curves, as in M4; the shipped price with the curves (−0.00440 on rolling time
folds, 2026-12-12 after #115) has not been tried as an input. Whether the model could beat an
*earlier*, softer price is untested, and the odds files hold no earlier price
(Known problems; Next steps item 10).

---

## Current state

**2026-12-12:** the second review's fixes and the restored
qualifying/Challenger supplement, refit twice (339d83f, then 6dd6f4d after
the final review), then review finding #115 (the grass contrast against hard
and carpet only, a293532) and a third refit (65a6701); branch
`overnight-20261212`, not pushed. **ALL GATES PASS, nine gates.** **0.60741
on 22,484 test matches** (43,553 scorable, train 21,069; Brier 0.21089;
0.60787 and 0.21110 before #115). Ladder: tour-wide 0.61340; + calibration
0.61327 (−0.00014, t 3.04); per-player surface + form (`form_scale` 0.70,
0.50 for best of five) 0.60898; + in-event update **0.60748** (−0.00150, t
5.63); + air density 0.60741 (−0.00006, t 3.32); calibration measured 1.016
per player (tour rung 0.982), OFF (+0.00010 at t −2.62). Path sweep on
43,553 (test 22,484): three-stage on +0.00548 (t −10.18), in-event update off
+0.00148 (t −5.55), both +0.00679 (t −11.53), carry-over off +0.01695 (t
−13.72), no surface split +0.00392 (t −4.60). Elo on the test half (margin =
Elo minus the price, before / after the curves; the Elos did not move, the
price did): same results K 20 0.61779, +0.01038 (t 7.88, week 7.56) /
+0.01480 (t 10.78); surface-blended (350/(n+5)^0.5, w 0.4) 0.61133, +0.00392
(t 3.28, week 3.19) / +0.00834 (t 6.72), halves +0.00394 (t 2.26) / +0.00390
(t 2.38) before and +0.00820 (t 4.51) / +0.00848 (t 5.03) after; main tour K
16 0.62762, +0.02021 (t 12.91) / +0.02462 (t 15.19). Curves: **six,
−0.00440** (0.60663 → 0.60223, 4/4 folds; x2.5 −0.00451, k stays 1); cost of
dropping `matches_28d` +0.00167, `age` +0.00087, `resid_prior` +0.00080,
`entry` +0.00028, `form_spw` +0.00023, `home` +0.00013; `event_gwp` +0.00000
and `event_sets_lost` +0.00008 re-added. Band (every-level workload) GOOD /
FAIR / LOW surprise −0.0006 / +0.0049 / +0.0492 on 5,894 / 8,210 / 327
(later half, 14,431; no match changed band with #115); `MEASURED_DEFICIT`
copied as 0.0172 / 0.0164 / 0.0594. Market gap 2025 +0.01619 (2,393), 2024
+0.01855 (2,516); the 10%+ bucket holds about half of it in 2025 and two
thirds in 2024. Rated players at ≥ 300 / 1,500 / 3,000 service points 755 /
356 / 117 (were 732 / 269 / 68); tour form sd 0.0536; 451 players carry a
grass rating (456 before #115). #115 itself, paired against the old pool on
the chain's residual cache (28,856 matches, 2,801 prices differ, all of them
grass): −0.00040 before the curves (t 1.91, week 2.42; halves −0.00025 at t
0.83 / −0.00056 at t 1.86), −0.00044 after (t 1.68, week 2.15); grass
−0.00380 before (t 1.91, week 2.73; 9 of 11 seasons) and −0.00414 after;
clay and hard identical before the curves. The paired comparison with what
shipped is in the state paragraph at the top; the night, group by group, is
in the notebook (Session 2026-12-12, and Session 2026-12-12, later, for
#115); the record with every log is `cache/overnight-20261212/measure-final.md`
(its "#115 adopted" section first).

**2026-12-10:** a review and its fixes, no new data. The chain ran twice (once
after the first fixes, stopped when a review of the diff found more; once
after those): **ALL GATES PASS**, seven gates. **0.60905 on 22,390 test
matches** (43,362 scorable). Elo, corrected: same results K 20 **0.61801**
(margin 0.0090, t +6.9), main tour only K 16 0.62767. `form_scale` 0.70,
`dens_w` 0.40, tour `form_sd` 0.035, calibration 1.019 OFF (+0.00014 at t
−2.99). Path sweep on 22,390: three-stage on +0.00495 (t −8.06; confounded, rule
23), in-event
update off **+0.00122** (t −4.18; +0.00132 before the walk stopped banking a
round-robin group into its own matches), both +0.00584, carry-over off
+0.01761 (t −13.40), no surface split +0.00333. Curves: **six, −0.00403**,
4/4 folds, all earn their place (entry +0.00097, age +0.00090, resid_prior
+0.00080, matches_28d +0.00079, form_spw +0.00017, home +0.00014);
`event_gwp` / `event_sets_lost` dropped (re-added: −0.00001 / +0.00008).
Paired against the original cache (`cache/review-20261210/fixes/curvepair.py`,
rule 33): before the curves +0.00010 at t +2.3 on 28,730 identical matches,
all of it in the 1,130 round-robin and bronze matches (+0.00255; the other
27,600 +0.00000); after the curves, what ships now against what shipped
+0.00142 at t +7.4 on 22,984 (both halves) — the leak's value going away.
Band surprise GOOD / FAIR / LOW +0.0007 / +0.0042 / +0.0185 on 14,371;
`MEASURED_DEFICIT` GOOD 0.0131 → 0.0130 copied, band re-fit. Market gap 2025
+0.01833, 2024 +0.02011. What was fixed, file by file, is in the notebook
(Session 2026-12-10). `data/manual_matches.csv` was re-keyed twice (ids only:
36 player-ids, then Jack Kennedy's 2026 US Open row and one double-spaced
name); the original is in `cache/before-fix-20261210/`.

**2026-12-07:** weekly refresh, model unchanged. Data now runs through the
**Davis Cup Finals (dated 2026-11-24)**: 1,419 reconstructed rows (+14, all with
stats) and serve stats back-filled for 21 rows of the September Davis Cup ties
(1,105 with stats, was 1,070); the per-event diff against the snapshot found 11
events gained and **none lost**. Davis Cup venues do not resolve
(`venues.lookup` → None), exactly as for every Davis Cup tie in the archive,
so those rows carry no density; not new. The chain ran with **ALL GATES
PASS**: **0.60906 on 22,383 test matches** (43,355 scorable; Elo 0.66323), not
comparable to 0.60924 because the set moved. `form_scale` 0.70, `dens_w` 0.40,
`prior_evidence` 150 survived the write-back; calibration measured 1.019, OFF.
Path sweep: every layer the same sign and size (carry-over off +0.01760 at t
−13.40). Curves −0.00539, 4/4 folds, all eight earn their place (`event_gwp`
+0.00097 now edges `entry` +0.00096). Band GOOD / FAIR / LOW surprise +0.0005 /
+0.0047 / +0.0155 on 14,368. Market gap 2025 +0.01841, 2024 +0.02005
(unchanged: those walk-forward prices do not depend on later data). **The
market as an input, measured** (the user asked): `tools/odds/blend.py`, see
the headline section — given the closing line the model gets no positive
weight (pooled b −0.095 ± 0.084, indistinguishable from zero). **Pinnacle is
gone from the 2026 odds file** (Known problems). Also
fixed: the 2026-11-28 refresh had updated none of README, `measurements.md`,
the hand notes in `fitted_params.json`, the curves note template or the
explainer; all now lead with today's numbers. And `confidence.MEASURED_DEFICIT`
(what a price prints as the band's typical deficit to the closing line) was
copied from `disagree.py bands` as its comment asks — GOOD 0.0132 → 0.0131,
LOW 0.0314 → 0.0307; the 2026-11-28 chain had printed the same and it was
not copied — and `confidence.py fit` re-run so `confidence_model.json`
carries it (only those two numbers changed). The `disagree.py` cache now
records each row's season (`year`) and names the tournament field `tname`
(it was stored as `surface`, which nothing read). The app was checked in the
browser pane (type-and-Enter flow, model tab reads 0.60906 / 22,383, no
console or server errors): Sinner prices **LOW** because he has not played
since the 2026 Wimbledon final — his own tennisabstract page, fetched today,
ends there too, so it is the band reading a five-month layoff, not a feed
gap. Backups and logs: `cache/before-refresh-20261207/`. The public page was
rebuilt locally (`../Tennis-site`; committed and pushed afterwards as
8c10a3e) and its 112
answers checked in the browser against the local ones: all equal. Everything
written today then went through a review workflow (four reviewers, a skeptic
per finding): 15 corrections applied, 7 findings refuted; see the notebook.

**2026-11-28:** weekly refresh, model unchanged. Data now runs through the
**Tour Finals (dated 2026-11-15)**: 1,405 reconstructed rows (+28: Stockholm's
late rounds and all 15 Tour Finals matches), and no event lost rows
(the source renamed "Paris" to "Paris Masters", the same 55 matches and the same
venue). The chain ran with **ALL GATES PASS**: **0.60924 on 22,406 test
matches** (43,330 scorable; Elo 0.66341), not comparable to 0.60935 because the
set moved. `form_scale` 0.70, `dens_w` 0.40, `prior_evidence` 150 survived,
calibration OFF. Curves help 4/4 folds (about −0.005); the band sorts (GOOD / FAIR / LOW
surprise +0.0005 / +0.0051 / +0.0155); market gap 2025 +0.01841, 2024
+0.02005. Backups and logs are in `cache/before-refresh-20261128/`. The public page was
rebuilt and pushed (`../Tennis-site` f396732, as of 2026-11-28).

**2026-11-15:** the prior is shrunk by its own evidence (`prior_evidence`
150, rule 35): the official backtest is **0.60935** on the same 22,379 test
matches (0.60937 before; Elo 0.66350), and the roster no longer opens with
two players who have 3 and 25 service points. The app is also public, as a
static copy in the browser (see "What happened on 2026-11-15").

**2026-11-11:** data runs through **Stockholm, dated 2026-11-08** (the
archive dates a match by its tournament, rule 14): 1,377 reconstructed
rows from tennisabstract, 1,036 with full serve stats; 80,604 main-tour
matches since 2000 plus 104,806 qualifying and Challenger matches. The
walk prices **43,303** (22,379 test) and `weights.json` rates **2,711**
players as of 2026-11-11. The rest of this section is the 2026-09-15
record unless it says otherwise.

Data ran through the **2026 US Open** (dated 2026-08-31; refreshed
2026-09-14 from tennisabstract: 969 reconstructed rows, 782 with full
serve stats): 80,150 main-tour matches plus 104,806 qualifying and
Challenger matches that supplement the rating fit. The model priced **43,075** of them walk-forward
at the 7-day refit cadence (on the archive before the refresh: 42,997 at 7
days, 43,003 at 3, 42,901 at 14, 42,838 at 21, 42,169 at 91 — the scorable
set moves with the archive and the cadence, as it moved from 43,514 to
42,169 with the age multipliers: a scoring artefact, not a model cost) and
rates **2,742** players on the five-year window (`weights.json` `overall`,
rebuilt 2026-09-15; it was 4,555 on the ten-year window `weights.build`
used to load; the harness always used five, and now both do).

**Official backtest, 2026-11-11** (same path and constants; 20,924 train /
**22,379 test**, 43,303 scorable): coin flip 0.69315; Elo K=4 0.66350;
tour-wide single rating 0.61423 (+ calibration 0.61430, +0.00007 at t
−2.48); per-player surface + form 0.61106; + in-event update 0.60946
(−0.00160, t +5.26); + air density **0.60937** (−0.00008, t +4.05); +
calibration 0.60945 (+0.00007, t −3.08 — off); three-stage serve ON
0.61559 (+0.00622 vs shipped, t −8.94). Beats Elo by 0.0541. The 09-15
table:

**Official backtest, shipped path end to end** (one walk at the 7-day
cadence with the age-dependent prior, on the refreshed archive; 20,648
train / **22,427 test** matches, 43,075 scorable; 634 refits in the walk;
the train half fitted `form_scale`, `dens_w`, calibration):

| model | log loss | vs above | paired t |
|---|---|---|---|
| coin flip | 0.69315 | | |
| Elo, K=4 (results only) | 0.66280 | | |
| tour-wide single rating (form_sd 0.040) | 0.61418 | | |
| + calibration | 0.61425 | +0.00007 | −2.70 |
| per-player surface + form (scale 0.70) | 0.61066 | | |
| + in-event update (w=2) | 0.60893 | −0.00173 | +5.67 |
| + air density (w=0.40) | **0.60885** | −0.00009 | +4.04 |
| + calibration (slope 1.009 measured) — **off, by its own test** | 0.60891 | +0.00007 | −3.09 |
| three-stage serve ON (measured, not shipped) | 0.61499 | +0.00615 vs shipped | −8.85 |

The headline is **0.60885**. Calibration measured slope 1.009 and is
**off**: applying it costs +0.00007 at t −3.09 on the shipped path and
+0.00007 (t −2.70, 0.61418 → 0.61425) on the tour-wide single rating.
(With the flat own prior the slope was 1.007 and off, +0.00007 at t −3.68;
with the tour-average prior at 7 days it was 1.012 and off; at 21 days
0.997, identity, and the switch was on; at 91 days 1.012 had hurt and it
was off.) It follows the model; leave the switch alone. The model beats
Elo by **0.0540** on the same 22,427 matches. `form_scale` stays at
**0.70** and the tour-wide `form_sd` at 0.040 under the age-dependent
prior, as under the flat own prior (0.50 / 0.030 under the tour-average
prior, where 0.50 held at every cadence from 21 days down and 0.60 at 91).
The curve layer is scored separately (below): **−0.00541**, 4 folds of 4.

⚠️ **0.60885 is not comparable to any earlier headline** (**0.61059** was
the same 22,427 test matches on the same archive with the **flat own
prior**; **0.61140** was 22,420 test matches on the archive **before the
refresh**, with the tour-average prior; 0.61295 was 22,344 at the 21-day
cadence; 0.61227 was 22,385 at 14 days; 0.61720 was 22,012 at 91; before
that 0.61797, 0.61929, 0.61400, 0.61791 …). The scorable set moves with
the archive and the cadence. The honest numbers for the prior are the
paired ones — **age (2, 0) vs the flat own prior −0.00175 at t +6.94 on
43,075 identical matches** (`tools/knobsweep.py run prior_age`, fourteen
walks) and, on the residual caches, **−0.00181 at t +7.17 on the ratings
and +0.00016 at t −0.80 after the curves** (rule 33); before it, **own vs
tour −0.00091 at t +2.92 on the same 43,075** (`tools/knobsweep.py run
prior_mode own`, two walks on the refreshed archive) — and for the cadence
the paired steps — **14 vs 21 −0.00074 at t +2.74, 7 vs 14 −0.00080 at t
+3.72, 3 vs 7 −0.00023 at t +5.38** (`tools/knobsweep.py compare
refit_days`, each on ~41,800 common matches of the old archive) — with the
full ladder against 7 on 41,801 common (the cadence table below). Judge
any change with a paired tool, never with two headline numbers.

Current fitted state, all in `fitted_params.json`. The values are current.
The writeback carries `carry_cap`, `surface_half_life_days`, `refit_days`,
since 2026-09-14 `prior_mode` and since 2026-09-15 `prior_age`, so a swept
value survives the next refit (rule 7), and since 2026-09-12 (late) also
`test_matches` (22,427) and `elo_log_loss` (0.66280), which the app's "the
model" tab reads. `prior_age_note` is new (2026-09-15) and carries the
whole fourteen-value sweep, the both-halves guard and the both-ways
result; `test_log_loss_note`, `three_stage_note`, `event_update_note` and
`surface_carry_note` were rewritten on 2026-09-15 for the age-dependent
prior and keep the flat-own-prior, tour-prior, 21-day and 91-day numbers
as history; `prior_mode_note` and `trait_k_note` are 2026-09-14 and still
the record; **`curves_note` (and `fitted_curves.json`'s `_note`) still
read −0.00738 on the 2026-09-14 cache** — the backtest writeback runs
before `curves.py` in the chain, so they need the hand edit rule 7 asks
for; the curve numbers below come from `chain_age.log`. `refit_days_note`
and `knob_sweep_note` still describe the 2026-09-12 sweeps on the old
archive (untouched); `carry_cap_note`, `age_hl_note` and `qc_note` record
91-day-era sweeps that were not re-run and are still the record; the
weight sweep inside `event_update_note` (w = 0.5 … 4) is the 2026-09-11
sweep at (0.70, 0.85), never re-run. **2026-11-11:** `test_log_loss_note`,
`curves_note` and the `_note` in `fitted_curves.json` (its template is in
`tools/curves.py write`, so it now survives a refit) lead with today's
numbers and keep the 09-15 record after them. **2026-12-12:** the table
below re-checked against `fitted_params.json`; `test_log_loss_note`,
`curves_note`, `event_update_note`, `bo5_scale_note`, `prior_age_note`,
`prior_evidence_note` and `three_stage_note` rewritten or amended, and
`unrated_dc_note` and `tour_form_sd_note` added; later the same night
`surface_pool` and `surface_pool_note` came with #115, and
`test_log_loss_note` and `curves_note` were brought to its refit (65a6701).
Every key ending `_note` survives the write-back (`backtest.py` carries them over; only `note` and
`harness_note` are regenerated). Refresh a note — re-run `tennis.py
backtest`, then edit by hand whatever it does not rewrite — before quoting
it:

| | |
|---|---|
| `half_life_days` / `prior_weight` / `train_years` / `long_years` | 270 / 150 (re-swept 2026-09-14 under the own prior: stays) / 5 / 12 |
| `prior_mode` | **age** (adopted 2026-09-15: the prior is the player's own long-window rating blended back toward the tour average at the ends of a career; was `own`, the flat player-specific prior, from 2026-09-14, and `tour`, the tour average, before that) |
| `prior_age` | **(2, 0)** (adopted 2026-09-15: double the deviation at 22 and under, own level at 28, tour average at 34+; (1, 1) was exactly `prior_mode` own until `prior_evidence` (2026-11-15), which shrinks under `age` only (#87); −0.00175 at t +6.94 on 43,075 identical matches, −0.00181 at t +7.17 on the ratings and +0.00016 at t −0.80 after the curves) |
| `age_m_young` / `age_m_old` | 0.50 / 0.85 (adopted 2026-09-11; was 0.70 / 0.85) |
| `qc_supplement` / `qc_level_k` | on / 1.0 |
| `surface_carry` / `carry_cap` | on / **0.08** (adopted 2026-09-12; was 0.05, chosen not fitted) |
| `surface_half_life_days` | 1095 (swept 2026-09-12, flat, stays) |
| `refit_days` | **7** (adopted 2026-09-12, late, via 21 and 14 — each measured paired and rebuilt; was 91 by convenience; 3 measured and not adopted, rule 30) |
| `event_update_w` | 2.0 — the weight of a posterior step since 2026-12-12: `ds = w·res / (den + prior_weight + w·pts)`, residuals against the surface's `serve_probs` (#47, #49) |
| `prior_evidence` | 150 (adopted 2026-11-15, rule 35: the long-window rating the prior reads is shrunk to the tour average by d / (d + 150); under `prior_mode` age only) |
| `unrated_dc` | 0.035 (2026-12-12, #50: a Davis Cup player with no rating sits this far below the tour average on serve and on return; 0 = the pool centre) |
| `surface_pool` | **Grass:Hard+Carpet** (adopted 2026-12-12, late, #115: grass's contrast is taken against the player's hard and carpet record only; clay and hard keep all the other surfaces; `all`, every surface against all the others, was the derivation before; −0.00045 at t 2.89 on backtest's full walk, grass −0.00411 at t 2.90) |
| `three_stage_serve` | **off** (rejected in company, see below) |
| `form_scale` / `form_scale_bo5` | **0.70** / **0.50** (best of five, per match when both players have their own form_sd, since 2026-12-12, #110; 0.70 was unchanged by the age-dependent prior; refit from 0.50 under the flat own prior; 0.50 under the tour-average prior at every cadence from 21 days down, 0.60 at 91) |
| tour-wide form sd | **derived at each refit** since 2026-12-12 (`weights.derive_form_sd`, 0.0536; #48, #78); `form_sd` 0.035 in `fitted_params.json` is the ladder's tour-wide rung, and was 0.040 before 2026-12-07 |
| `dens_w` | 0.40 |
| `calibration_b` | **1.0 = off** (measured **1.016** per player on 2026-12-12 after #115, tour rung 0.982; applying it costs +0.00010 at t −2.62; before #115 the same night 1.018, +0.00011 at t −2.46; on 2026-09-15 1.009, +0.00007 at t −3.09; with the flat own prior 1.007, +0.00007 at t −3.68, off; with the tour-average prior at 7 days 1.012 was off too; at 21 days the measured 0.997 was identity and on; the 91-day run's 1.012 had hurt and was off on 2026-09-11) |
| `news_w` | 1.0 (a prior, not a fit) |
| `test_matches` / `elo_log_loss` | 22,484 / 0.61779 on 2026-12-12 (the corrected Elo, K 20, same results; `elo_main_log_loss` 0.62762, `elo_surface_log_loss` 0.61133); 22,390 / 0.61801 on 2026-12-10; 22,379 / 0.66350 on 2026-11-11 with the Elo bug (22,427 / 0.66280 on 2026-09-15; writeback since 2026-09-12 late, for the app's model tab) |
| `scorable_matches` | 43,553 on 2026-12-12 (43,362 on 2026-12-10, 43,303 on 2026-11-11, 43,075 on 2026-09-15; the walk prices these; the later half is the test) |

Six residual curves (since 2026-12-10): `matches_28d`, `age`,
`resid_prior`, `entry`, `form_spw`, `home`. `event_gwp` and
`event_sets_lost` were dropped: they had earned their place through a
round-robin leak.

---

## What happened on 2026-11-15

**The roster's top two were a bug.** Looking at the app, the user found the
list (1500+ filter) starting at 3, and Oliver Ojakaar priced 58.9% against
Alcaraz. Ojakaar (3 service points in the 270-day window) and Iliyan Radulov
(25) were ranked first and second: the own/age prior is the long-window
rating, fitted with `CONTRAST_PW` 20 pseudo-points (near-unshrunk, chosen for
the surface contrast), so a few lucky old matches became the prior; the age
ramp doubled it at 22 and under; three points could not pull it back. Rule 4,
broken since 2026-09-14, invisible because the headline never scores below
`MIN_PTS` (rule 35).

`weights.PRIOR_EVIDENCE` (`prior_evidence` in `fitted_params.json`,
`TENNIS_PRIOR_EVIDENCE`) shrinks the prior's deviation by
`d / (d + prior_evidence)`, d the long window's service points; 0 is the old
prior exactly (the baseline rebuild reproduced `weights.json` byte for byte).
`tools/knobsweep.py run prior_evidence`, paired, 7-day cadence: at MIN_PTS
300 (who it is for; 48,288 matches) 150 is **-0.00046 at t +2.60** on test
and -0.00061 at t +3.47 on train; at the headline 1,500 the sweep showed a
test-only +0.00023 (t -2.00, train flat) with `form_scale` refitting to
0.60, but the official backtest after the refit chain, shipped path end to
end, is 0.60935 against 0.60937. 150 ships (smallest value, highest test t;
the orders disagree inside the plateau, rule 32). Ojakaar is now 0.680 /
0.388, Radulov 0.648 / 0.395. The sweep caches are in
`tools/_knobsweep/prior_evidence` (MIN_PTS 1500) and
`tools/_knobsweep/prior_evidence_minpts300`; the files the chain overwrote
are in `cache/before-prior-evidence-20261115/`.

The first refit chain then **dropped the knob** (rule 7, again):
`backtest.py` writes `fitted_params.json` back from a fresh dict of the keys
it knows, `prior_evidence` was not one, so every step after the backtest ran
on the old prior and the final gate failed -- harness derivation against the
shipped `weights.json`, overall serve off by 0.19. The gate did its job.
`prior_evidence` is in the write-back now and the chain was re-run. **Any new
`fitted_params` knob must be added to that dict**, or the next refit loses it.

**The roster's rank** was the place among ALL rated players, so a filter
left gaps; `app._ranks` ranks among the rows shown, and a thin player found
by name shows "–".

**Public, at the user's request.** https://onnipackalen.github.io/tennis/ is
the app with no server: `tools/build_site.py` loads the State as `app.py`
does, asks every route its golden questions so the modules fill their caches,
pickles the State and those caches (`state.pkl.gz`, ~7 MB; 8.4 MB since
2026-12-12) and ships the
code (`model.json`); in the browser, Pyodide restores them and
`tools/site/web_boot.py` answers the page's `/api/...` calls with
`app.ROUTES` -- the same functions, so the "computes nothing of its own" rule
holds. Its answers are checked against the local ones
(`cache/tennis-site-golden.json`: 114 questions on 2026-12-10, all 114 matched the local build that day; 136 since the 2026-12-12 build, all 136 matched in the browser that night). It is read-only (POST answers
an error), credits the sources and states the share-alike licence on the
page and in its README. The user chose this knowing the app was local-only
by design ("Binding to 0.0.0.0 would be republishing it"): the code repo
still holds no data; the site repo `onnipackalen/tennis` does. Rebuild it
after each refit: `python3 tools/build_site.py`, then commit and push in
`../Tennis-site`.

## What happened on 2026-10-17 and 2026-11-11

**2026-10-17 — published.** The code went public as
`onnipackalen/serve-and-return` (MIT; `NOTICE` explains why no data
ships: the archive is CC BY-NC-SA and share-alike reaches derived
per-player and per-match sets, so `weights.json`, `tools/residuals.json`,
`data/*`, the scraped pages, the odds workbooks and the weather cache are
ignored **by path**). A fresh clone has no data, so `load.require_data`
/ `NoData` stop every entry point with instructions instead of a stack
trace or an empty model, and `load.DATA_DIR` is anchored to the file
(`TENNIS_DATA` overrides). `tools/ta/build.py` derives `CUT` from the
last archive date with **usable stats**, because the mirror froze
mid-Roland Garros with all 127 matches stat-less. Refreshed to
2026-10-07 and rebuilt: 0.60852 on 22,317 (43,120 scorable), Elo
0.66254. **Not noticed then:** that refresh lost 105 rows (164 with
stats) — see below.

**2026-11-11 — refreshed to 2026-11-08, and three fixes.**

1. **The refresh was deleting history.** `update.py` → `tools/ta/refresh.py`
   → `emit.main_emit` wrote `data/manual_matches.csv` from the cached
   player pages alone. A page carries only the player's most recent
   ~40–80 matches (Sinner's runs 2026-03-27 to 07-12, Alcaraz's 03-14 to
   11-07), so each refresh drops whatever has scrolled off. Diffed against
   the snapshot in `cache/logs/before_2026-11-11/`: 214 rows gone, 205
   more lost their stats, no row corrected; Shanghai had been renamed
   "Shanghai Masters" at the source. **Fix:** `emit.merge_previous` —
   keyed on (date, round, winner, loser), never on the event name; keeps
   rows the pages no longer show, prefers the version with stats (the
   newer when both have them), carries a source rename to the whole event,
   fills blank seed/entry codes; idempotent (verified by running it
   twice). `refresh.py --fresh` rebuilds from the pages alone, for when the
   reconstruction itself changes. Result: 1,377 rows, 1,036 with stats,
   0 duplicate keys, one id per event, `update.py --check` VERIFY PASS. The
   rows the 2026-10-17 refresh lost (969 → 864 through the US Open; 782 →
   618 with stats) are gone from every copy on disk.
2. **Live `matches_28d` ≠ fitted `matches_28d`.** Found by the catch-up
   review. `build` counts matches at *other* events in the 28 days before
   *this event started*; `live_workload` counted every match in the 28
   days before *today*, this event's included. The live value fed both
   the `matches_28d` curve and the band's `cold` term. Now computed the
   build way (ref = the current event's start date when the player has a
   run there, else today), and `features._gate` asserts agreement:
   **216/216**. This changes live prices mid-event, not any measured
   number (the harness always used `build`).
3. **The band with the curves off, and below the floor.** With the
   curves off, `report` and `app._confidence` scored nobody cold and
   nobody returning (GOOD for a six-month layoff); `price.band_workload`
   now reads `live_workload` directly when there is no curve detail.
   Below 1,500 service points every page said the band "assumes the
   worst" while `score` added 2 (FAIR); it adds 3 now, and the CLI labels
   the price unmeasured. `confidence.py fit` re-run: byte-identical.
4. **Smaller.** The app's search box cleared itself after a network
   round-trip, eating keystrokes typed straight after Enter, and a second
   Enter could race the first: now one Enter at a time, clearing only the
   picked name. `renderNews` threw when a newer player page replaced its
   box mid-load. README: the sample output (serve 0.7199, 61.0%) matched
   no code path — even October's weights print 0.7715 / 69.0% — and
   "Scored on 43,120" was the priced set, not the 22,317 the headline is
   scored on; both fixed. Doc pointers to `data_plan.md` / `HANDOFF.md`
   updated to `docs/notebook.md` / `docs/handoff.md` (the dated notebook
   text keeps the old names). `fitted_curves.json`'s note template
   updated in `tools/curves.py` so a refit stops writing 09-15 numbers.

The chain (`cache/logs/chain_2026-11-11.log`, gitignored, with
`update_2026-11-11.log`, `rebuild_merge_2026-11-11.log` and the before
snapshot): weights 2,711 rated · gate PASS · backtest 0.60937 / 22,379 ·
pathsweep carry-over off +0.01785 (t −13.96), no surface split +0.00362
(−4.35), event update off +0.00157 (−5.18), three-stage on +0.00514
(−8.66), both +0.00613 (−9.79) · curves −0.00530, LOO entry +0.00100,
event_gwp +0.00092, age +0.00084, resid_prior +0.00084, matches_28d
+0.00080, event_sets_lost +0.00026, form_spw +0.00024, home +0.00013 ·
band +0.0014 / +0.0056 / +0.0178 (n 3,070 / 10,060 / 1,212) · deficits
re-measured identical · m4 unchanged · **ALL GATES PASS**.

The catch-up review that found (2) and (3) was cut off by a usage limit:
of six subsystem readers only the confidence reader finished. The
estimator, pricing, curves, data and app/tools code has not had the same
read.

## What happened on 2026-09-16

Five things, in order. **The model did not change**: no refit chain was
run, and `weights.json`, the `fitted_params` ladder, the `fitted_curves`
values and `data/market_check.json` are all as the day before left them.

1. **Two caches were lying about their inputs.** The band's job is "how far
   to trust this price", and it was fitted by `confidence.fit` on the
   residual cache — which carried no service-point count, so the fit
   **substituted a recent-match count** for "how well measured is this
   player" and **pinned the volatility term to the constant 1**. The
   resulting score could not reach its own top band: HIGH was unreachable,
   `n = 0` in `confidence_model.json`, and the band being measured was not
   the band a live price computes — rule 19, one level below where it was
   written. FIX: `backtest.walk_forward` takes an optional `book_out` dict
   and sets it to the block each match was priced from, so a caller can
   read the service points behind each rating **as of that match**;
   `tools/curves.py build` now stores `den` and `form_sd` on every cache
   row. Cache rebuilt (**56,910 rows**), and the eight curve values are
   **byte-identical** afterwards, verified. The SAME bug sat one level down
   in `tools/odds/disagree.py`, whose cache read service points out of the
   shipped `weights.json` — today's numbers, for a match played two years
   ago — which put well-measured players in the thin bucket. Same fix,
   cache rebuilt (**4,966 joined matches**).
2. **The derivation, with the target chosen first.** SURPRISE: the loss
   minus the entropy of the model's own price. Raw log loss cannot be the
   target (rule 16 — a coin flip scores badly for everyone) and the market
   deficit cannot be either, because it is a difference between two models
   and the band describes only one of them, which is exactly how the old
   ordering broke; the deficit is kept as the out-of-sample **check**. Its
   blind spot is stated in the docs: surprise does not punish
   under-confidence. `comeback` survived and is now the **count** rather
   than a flag; `cold` survived, weak and monotone; `thin`, `form_sd` and
   `best_of` were dropped with their numbers (the Confidence bands section
   has the table). Scratchpad `bandfit_final.py` is the derivation.
3. **Three levels, not four.** `score = cold + 2*comeback + 2*unmeasured`,
   `BANDS = [(0,0,"GOOD"), (1,2,"FAIR"), (3,99,"LOW")]`. The fourth level
   claimed a resolution the data does not support — on the test half the
   old top two bands sat within 0.004 nats of each other and in the wrong
   order. Out of sample on 14,228 matches the three sort in surprise
   (**+0.0007 / +0.0068 / +0.0198**) and, independently, on the closing
   line (**+0.0132 / +0.0201 / +0.0314**, re-measured by
   `tools/odds/disagree.py bands` on the rebuilt cache, n 996 / 3,518 /
   452). The raw log loss is **flat** across them (0.6088 / 0.6084 /
   0.6136), which is rule 16 in one line. What is left of `thin` is a
   **floor, not a fit**: below 1,500 points the harness never scores a
   match, so a live price there gets +2 on the score and is labelled
   unmeasured.
4. **A finding worth more than the band: best-of-five.** Five-setters carry
   **−0.0212** surprise against **+0.0112** for best-of-three, and it
   survives conditioning on how well measured the players are (within the
   thinnest bucket: best-of-three +0.0225, best-of-five −0.0177). The model
   is systematically **under-confident over five sets** — a calibration
   error to fix in the model, not a trust level to report in a band, so it
   was kept out of the band and tested directly on the shipped walk's
   cached predictions (no new walk). `form_scale` fitted per format on the
   train half: **best of 3 → 0.70, best of 5 → 0.50**. On 21,584 held-out
   matches, paired: one scale 0.60927, scale per format **0.60899**
   (**−0.00028 at t +2.14**); best of 3 (17,375) unchanged at −0.00000, t
   +0.00; best of 5 (4,209) 0.53321 → 0.53177, **−0.00144 at t +2.14**.
   **NOT SHIPPED**: `form_scale` is a scalar read by `price.scaled_form_sd`
   and `backtest.price_player`, so a format-dependent one touches the live
   pricing path and wants its own pass — plumbing, writeback, refit chain
   and the both-ways check of rule 33. Recorded in `fitted_params.json` as
   `bo5_scale_note`, and it is Next steps item 0.
5. **The app.** The band panel now **leads with the surprise** ("on 1,217
   held-out matches this band came out +0.0198 nats worse than the model's
   own confidence implied"), because raw log loss does not sort across
   bands; the deficit against closing is printed underneath, described as
   the **independent check** rather than the target; and the "thinner side"
   row says plainly that above 1,500 points it no longer moves the band and
   below it the band assumes the worst. **All six gates pass**; the app was
   restarted and verified.

---

## What happened on 2026-09-15

Seven things, in order — all of them one knob, measured from every side.

1. **The idea** (Next steps item 1 of the previous list). On 2026-09-14
   the 270-day rating started being shrunk toward the player's **own**
   long-window rating instead of the tour average (`prior_mode` own),
   which won −0.00091 at t +2.92. It also made the age curve **bigger**
   (youngest minus oldest +0.075 → +0.085), and the mechanism was plain:
   the 12-year window holds a declining player's peak and a rising
   player's junior years, and the prior bites hardest exactly where the
   270-day window is thin. At the shipped as-of day, **263 of the 292
   rated players past 34** are under 1,500 service points, and **421 of
   the 436 under 22**. So blend the own prior back toward the tour average
   at the ends of a career, and leave the prime alone.
2. **The knob, and its self-check.** `weights.PRIOR_AGE = (young, old)`:
   how much of a player's own **deviation** from the tour average survives
   into the prior at each end of a career — `prior = tour + w(age) · (own
   − tour)`. The ramp between them is `ratings.age_multiplier` with
   `AGE_KNOTS` (22, 28, 34), **pinned to 1.0 at the prime**, so the knob
   only ever changes the ends and there is ONE definition of young /
   prime / old in the project (rule 19). A player with no birthday keeps
   the own prior, the same fallback the age-dependent half-life makes.
   **(1, 1) is exactly `prior_mode` own — verified to 0.0 before any walk
   ran**, which is rule 31 made a habit: the baseline of a nested sweep
   must reproduce the shipped model bit for bit, or the sweep is measuring
   the wiring. Env override `TENNIS_PRIOR_AGE`; written back by
   `backtest.py` (rule 7); swept by `tools/knobsweep.py run prior_age`.
3. **The sweep** (fourteen values, one walk each, paired on 43,075
   identical matches, test 22,427, against the shipped (1, 1)):

   | value (young, old) | vs (1, 1) | t |
   |---|---|---|
   | 0, 0 | +0.00083 | −3.42 |
   | 0.5, 0.5 | +0.00033 | −2.90 |
   | 0.5, 0 | −0.00007 | +0.36 |
   | 1, −1 | −0.00094 | +2.62 |
   | 1, −0.5 | −0.00095 | +3.63 |
   | 1, 0.5 | −0.00032 | +3.06 |
   | 1, 0 | −0.00075 | +4.31 |
   | **1, 1** | shipped until today | |
   | 1.5, 0 | −0.00121 | +5.76 |
   | 2, −0.5 | −0.00174 | +5.20 |
   | **2, 0** | **−0.00175** | **+6.94** ← adopted |
   | 2.5, 0 | −0.00191 | +5.97 |
   | 3, 0 | −0.00189 | +4.73 |
   | 4, 0 | −0.00198 | +3.84 |

   Damping the **old** end helps; damping the **young** end hurts, and the
   young end wants **amplification** — the opposite of what "shrink the
   ends" would have guessed.
4. **Both edges probed until they turned over (rule 26).** A grid optimum
   on the edge is a flag, not a result, so the young end was walked out to
   4 and the old end past zero to −1. The loss flattens from 2 upward
   while the t falls away and `form_scale` starts climbing (0.85 at
   (4, 0), against 0.70 at (2, 0)) — the sign of a rating layer being
   compensated elsewhere. The plateau therefore begins at 2, and **the
   smallest change with the highest t ships**, exactly as `carry_cap` did
   on 2026-09-12. **Adopted (2, 0)**: double the deviation at 22 and
   under, own level at 28, tour average at 34 and over.
5. **The guard — both halves, now automatic (rule 32, new).** Fourteen
   values chosen by held-out log loss is fourteen draws from one test
   half. `tools/knobsweep.py compare` now scores every value on **both**
   halves and flags a value that wins only on test. Every value that won
   on test also won on train, **in the same order**; the only "TEST ONLY"
   row was (0.5, 0) at −0.00007 (train +0.00021 at t −1.60), which is
   noise and not a candidate. The sweep's choice is not read off the half
   it is scored on.
6. **The honest result — measured BOTH ways (rule 33, new).** The curves
   are fitted on the residuals of whatever rating layer ships, so they
   correct what it gets wrong; improve the ratings and the curves have
   less to do, not the price. Measured on the two residual caches,
   22,759 identical matches (scratchpad `curvepair.py`):

   | | own prior | age prior | vs | t |
   |---|---|---|---|---|
   | ratings alone | 0.61068 | 0.60887 | **−0.00181** | **+7.17** |
   | + the eight curves | 0.60330 | 0.60346 | **+0.00016** | **−0.80** |

   The curves were already correcting most of what the prior fixes, so the
   moneyline price barely moves. "The price moved" would have been false.
7. **It ships anyway, and the chain was rebuilt.** For what the curves do
   not cover: the **market gap** improved on both seasons (2025 +0.02027 →
   +0.01857, 2024 +0.02230 → +0.02012) and the 10%+ disagreement bucket
   shrank in both (555 → 495, 540 → 497); the **totals path** takes the
   serve probabilities directly and never sees the curves; the
   **correction layer shrank** from −0.00738 to −0.00541, so less of the
   answer is a fitted residual shape; and the **age curve** — the thing
   that prompted this — fell from a +0.085 spread costing +0.00227 to
   drop, to +0.056 costing +0.00091. A model that needs less correction is
   the point. `tools/refit_chain.sh` (log `chain_age.log`): headline
   **0.60885 on 22,427 test matches** (train 20,648; 43,075 scorable; 634
   refits in the walk, 445 s for the path-sweep walk), Elo 0.66280 (the
   model beats it by 0.0540), `form_scale` 0.70 / tour `form_sd` 0.040,
   calibration off (slope 1.009); the flip-one-knob table, the eight
   curves (**−0.00541** on 56,910 player-rows), the confidence bands and
   the market check re-measured (their sections below); **all six gates
   PASS, `== DONE`**. Rebuilt, in order: `weights.json`,
   `fitted_params.json` (+ `prior_age_note`, and the `test_log_loss`,
   `three_stage`, `event_update` and `surface_carry` notes),
   `tools/_pathsweep/all.json`, `tools/residuals.json`,
   `fitted_curves.json` + `data/player_traits.json`,
   `confidence_model.json`, `data/market_check.json`.

## What happened on 2026-09-14

Seven things, in order.

1. **The weekly refresh (rule 30, item 0).** `python3 update.py` at 21:57:
   the Sackmann mirror is still dead ("nothing new upstream" — a no-op);
   `tools/ta/refresh.py` fetched 427 player pages from tennisabstract.com
   and rebuilt `data/manual_matches.csv`: **969 rows** (was 965), **782
   with full serve stats** (was 701 — the 2026 US Open now has 127 rows, 91
   with stats), dated 2026-05-25 .. 2026-08-31 (the US Open is dated by its
   start, rule 14). The weather cache was extended to 2026-09-14.
   Provenance re-verified: 80,150 matches, 91.1% pass the arithmetic
   identities, tour average serve 0.6320, **VERIFY PASS**. Then the whole
   refit chain (`tools/refit_chain.sh`) on the refreshed archive — item 6.
2. **Entry codes now come from the feed.** Tennis Abstract prints each
   player's draw prefix in the result cell exactly as the archive records
   it — "(10)Jacquet", "(Q)Jacquet", "(WC)Gabriel Diallo [CAN]", "(LL)",
   "(Alt)" — and `tools/ta/build.py` had been stripping it. Now
   `build.prefix_of()` reads it (digits → seed; letters → entry code, `Alt`
   kept as the archive spells it), `split_result_full()` carries both
   sides' prefixes, `build.main()` stores seed / entry / opp_seed /
   opp_entry per side, and `emit.py` fills `winner_seed` / `winner_entry` /
   `loser_seed` / `loser_entry` (a player's own page first, else what the
   opponent's page printed about them). Re-emitted (`refresh.py
   --rebuild-only`): **341 of 969 rows carry an entry code** on at least
   one side (Q on 196 sides, WC 112, LL 51, PR 14, SE 3), **579 rows carry a seed**;
   `load.py` reads them unchanged (same column names) and
   `features.live_workload` returns entry Q for the 2026 US Open
   qualifiers from their archive rows at the event. Consequence: the
   `entry` curve no longer needs the flag for any player who has already
   played a match at the event — only for a player's **first** match there
   (the draw is not in the archive until it is played). The `--entry`
   flags, the prompt commands and the app selects stay for that case. The
   curves cache (`features.build` → `tools/curves.py build`) now sees entry
   codes on the reconstructed rows too.
3. **`TRAIT_K` / `TRAIT_MIN` swept — flat, stays (40, 15)** (item 4 of the
   previous list). `tools/traitsweep.py` (new) re-annotates the cached
   residual rows in memory per (K, MIN), refits the eight curves per fold
   and scores the shipped antisymmetric log-odds application at k=1,
   paired per-match t on 22,697 identical matches (56,754 player-rows, the
   7-day cache before the refresh; ~10 s a value, no walk). K in {10, 20,
   40, 80, 160, 320} × MIN in {5, 10, 15, 25, 40}: everything within noise
   of the shipped (40, 15); best cell (40, 10) −0.00007 at t +1.07; MIN =
   40 costs +0.0002 .. +0.0003 at t −1 .. −1.5 for every K; K = 320 costs
   +0.00013 .. +0.00032. Recorded in `trait_k_note`; the grid is in the
   constants section. The last chosen constants of the correction layer
   are now measured.
4. **A player-specific prior — measured and adopted** (item 1 of the
   previous list, "per-player prior weight"). `prior_mode` in `weights.py`
   (`TENNIS_PRIOR_MODE` / `fitted_params` `prior_mode`; `tour` shipped):
   with `own`, the 270-day rating is shrunk (by the same `prior_weight`
   150) toward the player's **own** long-window rating — the 12-year,
   1,095-day-half-life fit that already exists for the surface carry-over
   — instead of the tour average, so a player back from a layoff is pulled
   toward who they were, not toward the middle of the tour.
   `ratings.fit_iterative` and `fit_iterative_reference` take an optional
   `priors={pid: (serve, ret)}`; the vectorised-equals-reference gate now
   includes a priors case (max diff 1.5e-11, PASS). The long fit moved
   before the main fit inside `weights.derive` (same numbers; the harness
   == `weights.json` gate is in the chain). `backtest.py` writes
   `prior_mode` back (rule 7); `tools/knobsweep.py` sweeps it. **Result**
   (`tools/knobsweep.py run prior_mode own`; two walks on the refreshed
   archive at the shipped 7-day cadence, cap 0.08, 43,075 identical
   matches, train 20,648 / test 22,427): **own −0.00091 at t +2.92**
   against tour; `form_scale` refits from 0.50 to 0.70 under the own
   prior. **Adopted** (`prior_mode` "own" in `fitted_params.json`).
   Follow-up: `prior_weight` (150, fitted against the tour-average prior)
   re-swept under the own prior (`TENNIS_PRIOR_MODE=own tools/knobsweep.py
   run prior_weight 100 300 600`): 100 −0.00002 (t +0.39); 150 shipped;
   300 +0.00053 (t −4.71); 600 +0.00118 (t −5.58) — **150 stays** (all
   four on the same 43,075 matches, own prior).
5. **A mistake found on the way — the harness had its own prior weight
   (rule 31).** `backtest.py` read `PRIOR_W` (and `HALF_LIFE`) from
   `fitted_params` itself instead of from `weights.py`, so the new
   `TENNIS_PRIOR_WEIGHT` override moved the live derivation and not the
   harness: the first `prior_weight` sweep returned four **identical**
   walks (0.61059, t 0.00 for 100 / 150 / 300 / 600). Fixed the same day:
   `backtest.HALF_LIFE = weights.HALF_LIFE` and `backtest.PRIOR_W =
   weights.PRIOR_WEIGHT` — one source for the rating-layer constants (rule
   19); the harness == `weights.json` gate (`backtest.py --gate`) still
   passes. Rule 31 (new): a sweep whose values all score identically is a
   broken knob, not a flat one — check that the override reaches the code
   that fits.
6. **The chain rebuilt on the refreshed archive with the own prior**
   (`tools/refit_chain.sh`, 2026-09-14, log `chain_own.log`): headline
   **0.61059 on 22,427 test matches** (train 20,648; 43,075 scorable), Elo
   0.66280 (the model beats it by 0.0522), `form_scale` 0.70 / tour
   `form_sd` 0.040, calibration off (slope 1.007); 634 refits in the walk;
   the flip-one-knob table, the eight curves (**−0.00738** on 56,910
   player-rows), the confidence bands and the market check re-measured
   (their sections below); **all six gates PASS, `== DONE`**. Rebuilt, in
   order: `weights.json`, `fitted_params.json` (+ notes: `prior_mode_note`
   and `trait_k_note` new; `test_log_loss_note`, `three_stage_note`,
   `event_update_note`, `surface_carry_note`, `curves_note` rewritten;
   `knob_sweep_note` and `refit_days_note` untouched),
   `tools/_pathsweep/all.json`, `tools/residuals.json`,
   `fitted_curves.json` + `data/player_traits.json`,
   `confidence_model.json`, `data/market_check.json`.
7. **The app names entry codes.** Restarted on the final model; the match
   view says "entered as qualifier" and the player page's "entered as" row
   reads the code from the archive's rows at the event ("the results feed
   carries the draw prefix since 2026-09-14") — `ENTRY_NAMES` in
   `web/app.js`: main draw, qualifier, wild card, lucky loser, protected
   ranking, special exempt — or says it is unknown until they have played
   here, or until you say.

## What happened on 2026-09-12

Eight things, in order.

1. **Entry type went live and became the eighth curve** (the curves
   section has the numbers and the plumbing).
2. **Two trend-shaped traits were measured and rejected** as substitutes
   for `resid_prior`: `resid_365` (the player's residual over the last 365
   days only, K=20, min 8) is −0.00131 alone but **+0.00092** when added to
   the seven; `resid_surface` (the residual on this row's surface only) is
   −0.00038 alone, **+0.00119** added. Both are still computed into
   `data/player_traits.json` (`resid_365`, `surf`) and supplied live, so
   they can be re-measured.
3. **The constants that had been chosen rather than fitted were swept**
   (the next section): the refit cadence moved from 91 to 21 days
   (−0.00413 at t +7.06) and the carry cap from 0.05 to 0.08 (−0.00047 at
   t +2.17); surface half-life, long window, age knots and the curve
   magnitude k stayed. The chain was rebuilt at 21 days: headline 0.61295
   on 22,344 test matches.
4. **The cadence was walked below 21, one step at a time**, each step
   paired (`tools/knobsweep.py`) against the value that had just shipped:
   **14 vs 21 −0.00074 at t +2.74** (41,816 common / 21,902 test; cap
   0.08), **7 vs 14 −0.00080 at t +3.72** (41,803 / 21,899), **3 vs 7
   −0.00023 at t +5.38** (41,801 / 21,898). 14 was adopted and the chain
   rebuilt (for the record, superseded the same day: headline 0.61227 on
   22,385 test, train 20,516; Elo 0.66292; calibration off, 0.61227
   uncalibrated vs 0.61230 calibrated; m4 2025 2,386 matches 0.62606 vs
   0.60405, gap +0.02201; 2024 2,500 matches 0.60912 vs 0.58587, gap
   +0.02325; all six gates passed). Then 7 was adopted and the chain
   rebuilt again — headline 0.61140 on 22,420 test matches with the tour-average prior, superseded on 2026-09-14 by the rebuild on the refreshed archive with the own prior (0.61059), and that in turn on 2026-09-15 by the age-dependent prior (0.60885 — the state this document describes).
5. **7 ships; 3 is measured and not adopted — rule 30.** The 3-day gain is
   real (t 5.4) and 0.0002 nats. The cadence is a promise: the measured
   headline assumes the live ratings are never staler than the cadence,
   i.e. `update.py` at that rhythm, and the results mirror has been frozen
   (847 rows since), so weekly is the cadence the tool can actually keep.
   Switching is one refit chain (`refit_days` in `fitted_params.json` or
   `TENNIS_REFIT_DAYS=3`).
6. **The app (`app.py` + `web/`) was rebuilt around "type a name, Enter,
   twice"**:
   - the search box: Enter puts the highlighted match into the next empty
     slot, ↑↓ move the highlight, Esc clears; a typed name searches
     *everyone* (the data filter no longer hides the player you asked for;
     thin ratings are marked "thin data"); the slot that will be filled
     next is marked "next";
   - a guided empty state with a "show me an example" button (the two
     highest-rated players);
   - a one-line reading under the call ("Sinner 60.7%, a lean — fair odds
     1.65; confidence LOW") with "copy the call";
   - naming a tournament sets surface and best-of from the archive's most
     recent edition at that venue (`State._venue_hints`, keyed like the
     venue list), with a note saying so; both can be changed;
   - bookmaker odds A/B inputs: `price.market_view()` (new, in `price.py`)
     removes the margin proportionally — the same devig as
     `tools/odds/m4.py` — and the page shows market vs model and the
     difference in points, with the measured caveat (the model is ~0.02
     nats behind closing; a disagreement is a question, not an edge).
     Compared with the call, never used in it;
   - the address bar carries the match
     (`#a=&b=&surface=&best_of=&at=&entry_a=&entry_b=&odds_a=&odds_b=`),
     restored on load;
   - a phone layout (≤ 760px): the index sits above the match and folds
     away once both players are in; "change players" brings it back;
   - a "the model" tab that reads `test_log_loss` / `elo_log_loss` /
     `test_matches` / `refit_days` / `carry_cap` from `fitted_params.json`
     and the market check from `data/market_check.json`. The typed-in
     numbers the tab used to carry were stale within a day;
   - stale CSS variable names in `app.js` fixed (`--a` / `--warn` /
     `--dimmer` never existed); the player page shows the player's own
     residual against the point model (`resid_prior`) and the entry code
     when the archive has it;
   - `.claude/launch.json` added so the app can be previewed; the stray
     `app.py` on :8765 (old model) was killed and the server restarted on
     the final model after the refit.
7. **`tools/odds/m4.py` now writes `data/market_check.json`** (per season:
   n, model, closing, gap, buckets by |model − closing|), which is what the
   app's model tab shows instead of typed-in copies.
8. **`backtest.py`'s writeback now also carries `test_matches` and
   `elo_log_loss`** in `fitted_params.json`, for the same tab.

## Constants that were chosen, now measured

`tools/knobsweep.py` runs one full walk-forward per value in its own
subprocess (the constants are module-level, read once at import, so a
process per value is the honest way to vary them), scores every value on
the intersection of what they all price, fits `form_scale` on the train half
per value, and pairs each against the shipped value with a per-match t
(rule 1), and, since 2026-09-15, prints **both halves** so that a value
winning on test must also win on train, in the same order — a wide sweep
read off one half is a wide set of chances to be lucky (rule 32). The
`TENNIS_*` environment overrides — `TENNIS_SURFACE_HL`,
`TENNIS_LONG_YEARS`, `TENNIS_CARRY_CAP`, `TENNIS_REFIT_DAYS`,
`TENNIS_AGE_KNOTS`, `TENNIS_TRAIT_K`, `TENNIS_TRAIT_MIN`, since
2026-09-14 `TENNIS_PRIOR_MODE` and `TENNIS_PRIOR_WEIGHT`, since
2026-09-15 `TENNIS_PRIOR_AGE`, since 2026-11-15 `TENNIS_PRIOR_EVIDENCE`,
and since 2026-12-12 `TENNIS_UNRATED_DC` (#50) and `TENNIS_SURFACE_POOL`
(#115; `price.DERIVATION_ENV` signs it, as it signs every override the
derivation reads) — exist for it (an override must reach the code that
fits, rule 31), and the backtest writeback now carries `carry_cap`,
`surface_half_life_days`, `refit_days`, `prior_mode`, `prior_age`,
`prior_evidence`, `surface_pool` and `unrated_dc`, so a swept value
survives the next refit (rule 7). The
four constant sweeps below ran at the 91-day cadence, before it changed;
the cadence itself was then walked down one step at a time; the prior and its
weight were swept on 2026-09-14 (7-day cadence, refreshed archive), the
age ramp of the prior on 2026-09-15 on the same archive, and
the trait constants on 2026-09-14 on the 7-day residual cache from before
the refresh (56,754 player-rows). "vs shipped" is the cost (negative is better); t is
signed for the candidate.

**Surface half-life** (`surface_half_life_days`; 42,169 common matches):

| value | vs shipped | t |
|---|---|---|
| 730 | +0.00015 | −0.74 |
| **1095** | shipped | |
| 1460 | −0.00006 | +0.84 |
| 2190 | +0.00006 | −0.39 |

Flat. Stays.

**Long window** (`long_years`; 42,169):

| value | vs shipped | t |
|---|---|---|
| 8 | +0.00004 | −0.45 |
| **12** | shipped | |
| 16 | +0.00004 | −0.95 |

Flat. Stays.

**Age knots** (`AGE_KNOTS`; 40,960 common):

| value | vs shipped | t |
|---|---|---|
| (20, 26, 32) | +0.00044 | −2.94 |
| **(22, 28, 34)** | shipped | |
| (24, 30, 36) | +0.00005 | −0.42 |

Stays.

**Carry cap** (`carry_cap`; 42,169):

| value | vs 0.05 | t |
|---|---|---|
| 0.03 | +0.00157 | −3.98 |
| 0.05 | shipped until 2026-09-12 | |
| **0.08** | **−0.00047** | **+2.17** ← adopted |
| 0.10 | −0.00049 | +2.01 |
| 0.12 | −0.00051 | +1.96 |
| no cap | −0.00053 | +1.90 |

A plateau from 0.08 up; the smallest change with the highest t ships.

**Refit cadence** (`refit_days`). First the sweep against 91 (40,374
common / 21,378 test), then, below 21, one step at a time with each value
paired against the one that had just shipped (`form_scale` fitted per value
on the train half; cap 0.08 throughout the steps):

| value | paired against | delta | t | common / test |
|---|---|---|---|---|
| 182 | 91 | +0.00410 | −5.38 | 40,374 / 21,378 |
| 91 | shipped until 2026-09-12 | | | |
| 45 | 91 | −0.00135 | +2.61 | 40,374 / 21,378 |
| 30 | 91 | −0.00252 | +4.54 | 40,374 / 21,378 |
| 21 | 91 | −0.00413 | +7.06 | 40,374 / 21,378 |
| 14 | 21 | −0.00074 | +2.74 | 41,816 / 21,902 |
| **7** | 14 | **−0.00080** | **+3.72** | 41,803 / 21,899 |
| 3 | 7 | −0.00023 | +5.38 | 41,801 / 21,898 |

21 was adopted, then 14, then 7, each with the chain rebuilt; **7 ships**;
3 is measured and not adopted. The full ladder against the shipped 7
(`tools/knobsweep.py compare refit_days`, 2026-09-12 on the archive before
the refresh with the tour-average prior — the 7 row's 0.61112 / 0.50 /
42,997 are that run's values, not today's 0.60885 / 0.70 / 43,075; 41,801
common matches, train 19,903 / test 21,898):

| value | form_scale | test log loss | vs 7 | t | prices alone |
|---|---|---|---|---|---|
| 3 | 0.50 | 0.61089 | −0.00023 | +5.38 | 43,003 |
| **7** | 0.50 | **0.61112** | shipped | | 42,997 |
| 14 | 0.50 | 0.61192 | +0.00080 | −3.72 | 42,901 |
| 21 | 0.50 | 0.61266 | +0.00154 | −5.49 | 42,838 |
| 91 | 0.60 | 0.61672 | +0.00560 | −9.30 | 42,169 |

Monotone all the way down: 91 → 21 was −0.00413 (the largest single gain
of the day), 21 → 7 another −0.00154, 7 → 3 −0.00023 more — the smallest
step measured. `form_scale` was 0.50 at every cadence from 21 days down
(0.60 at 91) under the tour-average prior — fresher ratings need less
volatility; it refits to 0.70 under the own prior. Cost: a refit lands on the first tournament day at or past the due date,
and tournaments start weekly, so the counts are what the logs show — 72
refits at 91 days, 258 at 21, 372 at 14, 633 at 7 (392 s contended; 634 on
the archive refreshed 2026-09-14, 389 s), 708 at 3 (598 s); a 3-day
cadence buys only the mid-week starts, which is why
it costs half again as much as 7 rather than twice, and gains a fifth as
much. The cadence is a model parameter, not a convenience — it
decides how stale every rating is between refits (rule 29).

**Why 3 does not ship (rule 30).** The 3-day gain is real (t 5.4) and
worth 0.0002 nats, and the cadence is also a commitment: the measured
headline assumes the shipped ratings are never staler than the cadence, so
the number only holds if the live ratings are refreshed at that rhythm
(`update.py`). The results mirror has been frozen (969 reconstructed rows since, as of the 2026-09-14 refresh), and
weekly is the cadence the tool can actually keep. Ship the cadence you will
refresh at. Switching is one refit chain: set `refit_days` in
`fitted_params.json` (or `TENNIS_REFIT_DAYS=3`) and rebuild in order.

**Prior mode** (`prior_mode`; 2026-09-14, `tools/knobsweep.py run
prior_mode own`: two walks at the 7-day cadence on the refreshed archive,
cap 0.08, 452 s each; 43,075 common matches, train 20,648 / test 22,427).
What the 270-day rating is shrunk toward by `prior_weight`: `tour`, the
tour average, or `own`, the player's own long-window rating — the 12-year,
1,095-day-half-life fit that already exists for the surface carry-over —
so a player back from a layoff is pulled toward who they were rather than
toward the middle of the tour:

| value | form_scale | test log loss | vs shipped (tour) | t |
|---|---|---|---|---|
| **own** | 0.70 | **0.61059** | **−0.00091** | **+2.92** ← adopted |
| tour | 0.50 | 0.61151 | shipped until 2026-09-14 | |

Adopted, and the chain rebuilt on it (the state of 2026-09-14, superseded
on 2026-09-15 by the age-dependent prior below, which keeps `own` as its
prime and blends it back toward `tour` at the ends of a career).
`form_scale` refits from 0.50 to 0.70 under the own prior.

**Prior weight, re-swept under the own prior** (`prior_weight`, fitted at
150 against the tour-average prior; `TENNIS_PRIOR_MODE=own
tools/knobsweep.py run prior_weight 100 300 600`; the same 43,075 matches):

| value | form_scale | test log loss | vs 150 | t |
|---|---|---|---|---|
| 100 | 0.70 | 0.61057 | −0.00002 | +0.39 |
| **150** | 0.70 | **0.61059** | shipped | |
| 300 | 0.60 | 0.61112 | +0.00053 | −4.71 |
| 600 | 0.60 | 0.61177 | +0.00118 | −5.58 |

100 is within noise; heavier shrinkage costs. **150 stays.** The first run
of this sweep returned four identical walks at 0.61059 — the harness was
reading `PRIOR_W` from `fitted_params` itself, so the override never
reached it (rule 31); fixed, re-run, this is the re-run.

**Prior age — the ramp on the prior** (`prior_age`; 2026-09-15,
`tools/knobsweep.py run prior_age`, fourteen values, one walk each at the
7-day cadence on the refreshed archive; 43,075 common matches, train
20,648 / test 22,427, paired against the shipped (1, 1)). `PRIOR_AGE =
(young, old)` is how much of a player's own **deviation** from the tour
average survives into the prior at each end of a career — `prior = tour +
w(age) · (own − tour)` — ramped by `ratings.age_multiplier` with
`AGE_KNOTS` (22, 28, 34) and **pinned to 1.0 through the prime**, so the
knob only ever moves the ends and `prior_mode` own is exactly (1, 1)
(verified to 0.0 before any walk ran, rule 31). So **(2, 0) reads: double
the player's deviation at 22 and under, their own level at 28, the tour
average at 34 and over** — and no setting turns the prior into `tour` for
everyone. A player with no birthday keeps the own prior, the same fallback
the age-dependent half-life makes. The train column is the rule 32 guard,
not a second measurement:

| value | form_scale | test log loss | vs (1, 1) | t | on train | t |
|---|---|---|---|---|---|---|
| 0, 0 | 0.60 | 0.61142 | +0.00083 | −3.42 | +0.00087 | −4.98 |
| 0.5, 0.5 | 0.60 | 0.61092 | +0.00033 | −2.90 | +0.00034 | −3.24 |
| 0.5, 0 | 0.60 | 0.61052 | −0.00007 | +0.36 | +0.00021 | −1.60 ← **test only, flagged** |
| 1, −1 | 0.60 | 0.60966 | −0.00094 | +2.62 | −0.00026 | +1.08 |
| 1, −0.5 | 0.60 | 0.60964 | −0.00095 | +3.63 | −0.00033 | +1.82 |
| 1, 0.5 | 0.60 | 0.61027 | −0.00032 | +3.06 | −0.00017 | +1.46 |
| 1, 0 | 0.60 | 0.60984 | −0.00075 | +4.31 | −0.00030 | +2.21 |
| **1, 1** | 0.70 | **0.61059** | shipped until 2026-09-15 | | | |
| 1.5, 0 | 0.60 | 0.60938 | −0.00121 | +5.76 | −0.00067 | +3.70 |
| 2, −0.5 | 0.60 | 0.60886 | −0.00174 | +5.20 | −0.00096 | +3.52 |
| **2, 0** | **0.70** | **0.60885** | **−0.00175** | **+6.94** ← adopted | **−0.00096** | **+4.85** |
| 2.5, 0 | 0.70 | 0.60868 | −0.00191 | +5.97 | −0.00116 | +4.41 |
| 3, 0 | 0.70 | 0.60870 | −0.00189 | +4.73 | −0.00122 | +3.68 |
| 4, 0 | 0.85 | 0.60861 | −0.00198 | +3.84 | −0.00107 | +2.47 |

Damping the **old** end helps; damping the **young** end hurts, and the
young end wants **amplification**. Both edges were probed until they
turned over (rule 26): out to 4 on the young side, past zero to −1 on the
old. **Why (2, 0) and not (4, 0)**, which scores 0.00023 better: the loss
flattens from 2 upward while the t falls away (+6.94 → +5.97 → +4.73 →
+3.84) and `form_scale` starts climbing (0.70 at 2, 0.85 at 4) — a rating
layer being compensated by more volatility is not a better rating layer.
The plateau begins at 2, and the smallest change with the highest t ships,
exactly as `carry_cap` did. **Adopted (2, 0)**, and the chain rebuilt on
it (the state this document describes). `form_scale` stays at 0.70, where
the flat own prior had put it.

**The guard (rule 32).** Fourteen values chosen by held-out log loss is
fourteen draws from one test half, so `tools/knobsweep.py compare` now
scores every value on **both** halves and flags a value that wins only on
test. Every value that won on test also won on train, in the same order;
the only **TEST ONLY** row was (0.5, 0), −0.00007 on test at t +0.36 and
+0.00021 on train at t −1.60 — noise, and not a candidate.

**And the honest result (rule 33).** Against the flat own prior on the two
residual caches, 22,759 identical matches (scratchpad `curvepair.py`): the
age-dependent prior is **−0.00181 at t +7.17 on the ratings** and
**+0.00016 at t −0.80 once the eight curves are applied**. It ships for
what the curves do not cover — the market gap, the totals path, a smaller
correction layer, a halved age curve — and the session section above says
why in full.

**`TRAIT_K` / `TRAIT_MIN`** (`resid_prior`'s shrinkage n/(n+K) and its
floor, fewer prior rows than MIN → no read; `tools/traitsweep.py`,
2026-09-14, on the 7-day cache before the refresh — 56,754 player-rows.
Each (K, MIN) re-annotates the cached rows in memory, refits the eight
curves on each fold's train half and scores the shipped antisymmetric
log-odds application at k=1; paired per-match t on 22,697 identical
matches; ~10 s a value, no walk). Cells are vs the shipped (40, 15), t in
brackets:

| K ↓ / MIN → | 5 | 10 | 15 | 25 | 40 |
|---|---|---|---|---|---|
| 10 | +0.00001 (−0.08) | −0.00002 (+0.18) | +0.00001 (−0.12) | +0.00001 (−0.04) | +0.00015 (−0.78) |
| 20 | +0.00005 (−0.37) | +0.00002 (−0.12) | +0.00005 (−0.44) | +0.00001 (−0.06) | +0.00017 (−0.94) |
| **40** | −0.00002 (+0.17) | −0.00007 (+1.07) | **shipped** (0.60431) | −0.00000 (+0.04) | +0.00018 (−1.15) |
| 80 | +0.00007 (−0.44) | +0.00008 (−0.51) | +0.00011 (−0.77) | +0.00012 (−0.72) | +0.00031 (−1.54) |
| 160 | −0.00003 (+0.18) | −0.00005 (+0.30) | +0.00001 (−0.07) | +0.00004 (−0.23) | +0.00023 (−1.08) |
| 320 | +0.00016 (−0.91) | +0.00013 (−0.73) | +0.00015 (−0.86) | +0.00018 (−0.94) | +0.00032 (−1.48) |

Flat. The best cell, (40, 10), is −0.00007 at t +1.07; MIN = 40 costs
+0.0002 .. +0.0003 at t −1 .. −1.5 for every K (a 15-row floor reads
49,533 rows, a 40-row floor 41,434); K = 320 costs +0.00013 .. +0.00032.
**(40, 15) stays.** The last chosen constants of the correction layer are
measured (`trait_k_note`).

Adopted: `refit_days` 7 (via 21 and 14) and `carry_cap` 0.08 on
2026-09-12; `prior_mode` own on 2026-09-14; `prior_mode` age with
`prior_age` (2, 0) on 2026-09-15; everything else stays.
Nothing in the rating or correction layer is now chosen rather than
measured. `MIN_PTS = 1500` is a scoring threshold, not a model parameter.

---

## What happened on 2026-09-11 — item 0, and what it exposed

That day's Next steps item 0 was: `backtest.price_player` and `price.price` had
diverged. Closing that gap meant one derivation and one pricing function,
and the gate that now enforces it found **six** divergences, three of which
nobody had recorded:

| divergence | harness had | CLI had | fixed by |
|---|---|---|---|
| three-stage serve | no | yes | one `serve_probs`; measured; **switched off** |
| in-event rating update | no | yes | one `event_bank` / `event_shift`; harness banks after pricing |
| player news | no | yes | cannot be modelled historically; documented |
| **surface carry-over** | yes (t +4.54) | **no** | `Book.rating` carries the recent shift; worth **0.015** |
| form volatility half-life | 1,095 d on 12 y | 270 d on 10 y | `weights.derive`, one window |
| surface path with one player unsplit | both or neither | mixed | `serve_probs` falls back for both |

**The mechanism.** `weights.derive` is the one derivation (main fit with the
supplement, age-decayed; long-window overall; surface contrast; form
volatility; the stage fits). `weights.build` calls it for `weights.json`;
`backtest._fit_block` calls it at every refit and wraps the result in the
same `Book` the CLI reads. `price.serve_probs` is the one matchup function
(surface → news → event → stages); `price.match_prob` is density + the
recursion. `backtest.walk_forward` prices every historical match through
both, and `python3 backtest.py --gate` derives one block through the harness
as of `weights.json`'s day and asserts every quantity agrees (it does, to
1e-15). It is the sixth gate in `tennis.py gates`.

**Bugs the unification surfaced, all fixed:**

1. **The birthday table depended on which files were loaded last.**
   `fill_ages` rebuilt `BIRTHDAYS` from whatever `load()` had just parsed, and
   the last call won — `weights.build` ended up with the 2013+ *qualifying*
   files' birthdays, the harness with 2005+; a player missing from the table
   silently got the base half-life instead of the age-decayed one. Decayed
   point counts disagreed by hundreds. `load.birthdays()` now derives the
   table once from every row in the archive (26,300 players), cached to
   `data/birthdays.json` keyed on the files' sizes and mtimes.
2. **Rounds inside a tournament are not in file order.** Some seasons of the
   archive list rounds alphabetically — F, QF, R128, R16 … — and
   `tools/inevent.py` / `tools/combo.py` banked matches in file order, so an
   early-round price had the final folded in. The published in-event gain
   (−0.00267) was leak-inflated; re-measured clean it is −0.00130.
   `backtest.records` orders every event by `ROUND_ORDER`.
3. **The stage fits saw different records from the main fit.** Stages were
   fitted on main-tour matches; the overall rating had the supplement; ~2,000
   players rated from Challenger points had no stage rating and
   `stage_serve` priced them at the tour average — +0.0068 nats of damage
   hidden inside the shipped CLI. The supplement rows now carry stage
   counts, the stages fit on the same records, and a missing stage rating
   falls back to the single path.
4. **`tools/agehl.py`'s "(1.0, 1.0) baseline" was the shipped config.** With
   `half_life_fn=None` meaning "what ships", the baseline silently ran
   (0.70, 0.85) and matched itself bit for bit. It now passes an explicit
   global-half-life function.
5. **One refit block took 15 minutes.** The pure-Python estimator needed
   ~3,000 sweeps on a poorly connected early block. `ratings.fit_iterative`
   is now two `numpy.bincount` products per sweep; the loop is kept as
   `fit_iterative_reference` and the estimator gate asserts they agree to
   1e-9. A full walk-forward became **~90 s** at the 91-day cadence (was
   ~6 min per config), which is what made the rest of that session — and
   the constant sweeps of the next — possible. At 21 days a walk is 258
   refits, a few minutes; at the shipped 7 days 633 refits, ~6.5 min
   contended (634 on the archive refreshed 2026-09-14, 389 s).
6. **`price.price` defaulted `stages=True` regardless of the parameter
   file.** Now every switch — stages, carry — defaults to `fitted_params`.

**The three-stage serve, measured in company, does not earn its place.**
Alone, on the single-number model, it was −0.00195 at t +12.32. Inside the
shipped path — surface split, carry-over, in-event update — it costs
**+0.00505 at t −8.54** (`tools/pathsweep.py all`, final configuration at
the 7-day cadence with the age-dependent prior on the refreshed archive;
+0.00315 at t −5.81 with the flat own prior, +0.00209 at t −8.92 with the
tour-average prior, +0.00206 at t −8.65 at 21 days, +0.00200 at t −8.76 at
91). Same pattern as `home_km` against `home` and
`rank_change` against
`age`: a near-substitute for something the surface layer already carries.
It ships off; the code stays as a knob.

**Every knob of the shipped path, measured paired** (`tools/pathsweep.py
all`, final configuration, re-run 2026-09-15 at the 7-day cadence with
the age-dependent prior on the refreshed archive; 43,075 scorable matches,
22,427 test; one walk, six configs, 445 s):

| flip one knob | cost | t | (was, flat own prior) |
|---|---|---|---|
| three-stage serve ON | +0.00505 | −8.54 | +0.00315, t −5.81 |
| in-event update OFF | +0.00170 | −5.60 | +0.00194, t −6.25 |
| both of those flipped | +0.00621 | −9.92 | +0.00446, t −7.81 |
| **surface carry-over OFF** | **+0.01789** | **−14.00** | +0.01584, t −13.29 |
| no surface split at all | +0.00400 | −4.75 | +0.00398, t −4.69 |

The surface carry-over is still the largest layer in the model, and
**every layer costs more to remove than it did**: a better rating layer
makes the structure around it matter more, which is the same reading as
the curve layer shrinking. The in-event update is the one row that moved
the other way — +0.00194 → +0.00170 to switch off — and its weight has not
been re-swept since 2026-09-11. (With the
tour-average prior at 7 days on the archive before the refresh, 22,420
test, 3,711 s contended, the same rows read +0.00209 / +0.00159 / +0.00359
/ +0.01508 / +0.00329; at the 21-day cadence, 22,344 test, +0.00206 /
+0.00164 / +0.00355 / +0.01531 / +0.00314; at 91 days, 22,012 test,
+0.00200 / +0.00170 / +0.00363 / +0.01522 / +0.00257.)

In-event weight sweep (measured 2026-09-11 at (0.70, 0.85), not re-run
after the age change or the cadence change): w=0.5 −0.00048 (t 7.0), w=1
−0.00075 (t 5.3), **w=2 −0.00130 (t 4.9)**, w=4 −0.00093 (t 1.7). Interior.

**Age half-life, re-fitted with the complete birthday table and a real
baseline** (`tools/agehl.py`, nine configs, 40,181 common test matches,
paired vs one global half-life):

| m_young | m_old | vs baseline | t |
|---|---|---|---|
| 0.40 | 0.70 | −0.00163 | +3.86 |
| 0.40 | 0.85 | −0.00161 | +4.11 |
| 0.50 | 0.70 | −0.00163 | +4.75 |
| **0.50** | **0.85** | **−0.00183** | **+6.32** ← adopted, shipped |
| 0.50 | 1.00 | −0.00171 | +6.28 |
| 0.60 | 0.70 | −0.00143 | +5.06 |
| 0.70 | 0.85 | −0.00129 | +7.88 ← previously shipped |
| 0.85 | 1.00 | −0.00060 | +9.09 |
| 1.00 | 1.00 | baseline | |

Head to head against the previously shipped (0.70, 0.85), same 40,181
matches: **(0.50, 0.85) −0.00053 at t +3.95** ← adopted; (0.50, 1.00)
−0.00042 (t 2.84); (0.50, 0.70) −0.00034 (t 1.77); (0.40, 0.70) −0.00034
(t 1.25); (0.40, 0.85) −0.00032 (t 1.27); (0.60, 0.70) −0.00013 (t 0.96).
Interior in both directions: 0.40 is no better than 0.50 at lower t, and
0.70 on the old side is worse than 0.85. The adopted pair prices 42,169
matches instead of 43,514 at the 91-day cadence — a shorter young memory
qualifies fewer players.

**Challenger supplement**, re-measured in the shipped path at MIN_PTS 300
(2026-09-11 at (0.70, 0.85); not re-run since): **−0.00450 at t +4.48**.

**Curves**, refitted on residuals from the shipped path with (0.50, 0.85):
a seventh curve, `resid_prior`, was adopted. The set of seven was worth
**−0.00941** at k=1, 4 folds of 4, on the 91-day cache (the six-curve set
on the same cache: −0.00775). The eight-curve set is −0.00807 on the
21-day cache, −0.00735 on the 7-day cache with the tour-average prior,
−0.00738 with the flat own prior and **−0.00541** on the shipped 7-day
cache with the age-dependent prior on the refreshed
archive (see the curves section); the magnitude stays at k=1 on all of
them.

---

## How it works

```
data/sackmann/atp/*.csv + data/manual_matches.csv (tools/ta/: results, seeds, entry codes)
        │  load.py            parse + arithmetic validation; birthdays() once
        │
   weights.derive(records, asof, supplement)      ONE derivation
        │   long-window overall (12 y) — since 2026-09-14 the prior the main fit shrinks toward,
        │                                 since 2026-09-15 blended toward the tour average by age
        │   main fit (+ qual/Challenger, age-decayed)  ratings.fit_iterative(priors=…)
        │   surface contrast, form volatility, stages
        ├── weights.build  → weights.json           ← what the CLI reads
        └── backtest._fit_block → Book(weights=…)    ← every refit
        │
   price.serve_probs(book, a, b, surface, ev, nws)  ONE matchup function
   price.match_prob(pa, pb, bo, fa, fb, dens)       density + recursion
        ├── price.price  → curves → calibration      the CLI, app, simulator
        └── backtest.walk_forward → price_player     the harness, m4, curves
```

### File map

| file | role |
|---|---|
| `tennis.py` | front door — `app`, `price`, `sim`, `find`, `weights`, `workload`, `vars`, `update`, `fit`, `backtest`, `gates` |
| `price.py` | `Book`, `serve_probs`, `match_prob`, `event_bank`/`event_shift`, `price`, the prompt; `market_view` (devigs a bookmaker's pair of odds proportionally, the same as `tools/odds/m4.py` — the app's odds check, never in the price) |
| `weights.py` | **`derive` — the one derivation** (the long fit runs first and, with `prior_mode` own or age, is what the main fit is shrunk toward); `HALF_LIFE` / `PRIOR_WEIGHT` / `PRIOR_MODE` / `PRIOR_AGE`, the one source of the rating-layer constants (`TENNIS_PRIOR_MODE` / `TENNIS_PRIOR_WEIGHT` / `TENNIS_PRIOR_AGE` override them); the prior itself is one function — `tour`, `own`, or `age`, which ramps each player's deviation from the tour average by `ratings.age_multiplier(age, *PRIOR_AGE)` and so is `own` at (1, 1) only with `PRIOR_EVIDENCE` 0 (the evidence shrink applies under `age` only, #87); since 2026-12-12 `SURFACE_POOL` (`surface_pool`, `TENNIS_SURFACE_POOL`; `parse_surface_pool` / `surface_pool_spec`) names what each surface's contrast is taken against — grass against hard and carpet (#115), the rest against all the other surfaces — one pool feeding both the off-surface fit and its n_eff; `build` writes weights.json; record layout `R_*`, `rich`, `window` |
| `backtest.py` | walk-forward harness through the shipped path; `config()` knobs; `--gate`; writes `fitted_params.json` (since 2026-09-12 late also `test_matches`, `elo_log_loss`; since 2026-09-14 `prior_mode`; since 2026-09-15 `prior_age`; since 2026-11-15 `prior_evidence`; since 2026-12-12 `unrated_dc` and `surface_pool`); takes `HALF_LIFE` and `PRIOR_W` from `weights.py` since 2026-09-14 — it used to read them from `fitted_params` itself, which is how the first `prior_weight` sweep came back flat (rule 31). Since 2026-09-16 `walk_forward` takes an optional **`book_out`** dict and sets it to `{"book": book}` before every yield, so a caller can read the block a match was priced from — the service points behind each rating **as of that match** — which is what `confidence.py` needs to fit the band on the inputs a live price feeds it |
| `ratings.py` | the estimator (numpy) + reference loop + gates; both fits take `priors={pid: (serve, ret)}` since 2026-09-14 and the vectorised-equals-reference gate has a priors case; `age_multiplier` / `AGE_KNOTS` (22, 28, 34) is the one age ramp in the project — the rating half-life and, since 2026-09-15, the prior's blend both read it (rule 19) |
| `load.py` | CSV parsing, validation, `birthdays()`, `qc_records` (rich rows) |
| `news.py` | injury and player news: prompt, schema, weights, applied log |
| `app.py`, `web/` | browser view; computes nothing of its own. Rebuilt 2026-09-12 late around "type a name, Enter, twice": Enter fills the next empty slot and a typed name searches everyone; a tournament name auto-fills surface and best-of from the archive (`State._venue_hints`); bookmaker odds A/B (`price.market_view`, compared with the call, never used in it); the match in the address bar (`#a=&b=&surface=&best_of=&at=&entry_a=&entry_b=&odds_a=&odds_b=`); phone layout ≤ 760px; a "the model" tab that reads `fitted_params.json` and `data/market_check.json`. `.claude/launch.json` starts it for the preview pane. Since 2026-09-14 it names entry codes (`ENTRY_NAMES` in `web/app.js`: "entered as qualifier"), read from the archive's rows at the event or from the selects |
| `simulate.py` | point-by-point simulator, totals |
| `features.py` | workload / curve inputs; `live_workload` for a price today (reads `data/player_traits.json` for `resid_prior`; takes `entry` from the flag, the app, or an archive row at the event — which the reconstructed feed carries since 2026-09-14, so only a player's first match at an event needs the flag) |
| `data/player_traits.json` | per-player traits (386 players on 2026-12-12), written by `tools/curves.py write`: `resid_prior` (the live source of the seventh curve's input) plus `resid_365` and `surf`, supplied live but rejected as curves |
| `data/market_check.json` | the closing-line check per season (2025, 2024: n, model, closing, gap, buckets by how far model and closing differ), written by `tools/odds/m4.py`, read by the app's model tab |
| `confidence.py` | how much to trust one price — **rewritten 2026-09-16**: `features` / `score` / `BANDS` (three levels) / `MEASURED_DEFICIT` / `fit`, fitted against **surprise** on the same inputs a live price feeds it (rule 19; `matches_28d` made identical live and fitted on 2026-11-11, and `price.band_workload` feeds it whether or not the curves ran), with the deficit kept as the check. `fit` writes `confidence_model.json`, which since 2026-09-16 also stores the **surprise** per band and the deficits alongside the log loss and accuracy |
| `tools/pathsweep.py` | **one knob of the shipped path, paired, in one walk** (`all`, `event_w`, `carry`) |
| `tools/knobsweep.py` | **a chosen constant, one walk per value in a subprocess, paired on the intersection** (`run <knob> <values…>`, `compare <knob>`; knobs `surface_hl`, `long_years`, `carry_cap`, `refit_days`, `age_knots`, since 2026-09-14 `prior_mode`, `prior_weight`, since 2026-09-15 `prior_age`, then `prior_evidence`, and since 2026-12-12 `unrated_dc` and `surface_pool`; cache in `tools/_knobsweep/`). Since 2026-09-15 `compare` always reports **both halves** and tags a value that wins on test but not on train `TEST ONLY -- flag` (rule 32); the shipped baseline is read from the modules, so an adopted value is the baseline of the next sweep |
| `tools/traitsweep.py` | **`TRAIT_K` × `TRAIT_MIN` on the residual cache, paired, no walk** (new 2026-09-14; the grid, or explicit `K,MIN` pairs; re-annotates the cached rows, refits the adopted curves per fold, scores the shipped application at k=1; ~10 s a value) |
| `tools/refit_chain.sh` | the whole refit after a model change, in dependency order — `weights.py --rebuild`, `backtest.py --gate`, `backtest.py`, `pathsweep.py all`, `curves.py build` / `loo` / `antisym` / `fit` / `write`, `confidence.py fit`, `m4.py 2025` / `2024`, `tennis.py gates` — logged to `$1`, ending `ALL GATES PASS` / `== DONE`; ~25 min at 7 days uncontended (`chain_age.log`, 2026-09-15, is the current one; `chain_own.log` ran 22:52 → 23:18 the day before; the path sweep is the slow step, 445 s in the latest chain and 383 s in the one before, and the chain takes ~1.5 h when other walks run alongside). In the repo since 2026-09-13 |
| `tools/agehl.py` | age half-life configs, paired |
| `tools/qcthin.py` | the supplement at the thin-player threshold |
| `tools/curves.py` | residual cache, curve fits, `antisym`, `add` (forward selection onto the shipped set), `loo`, `reliability` (split-half, rule 17), `write` (curves + `data/player_traits.json`); `--k=` on `loo`/`write`. Since 2026-09-16 `build` reads the pricing block through `walk_forward(book_out=…)` and stores **`den`** (the service points behind that player's rating as of that match) and **`form_sd`** on every cache row — before that the cache had neither, and the confidence band was fitted on proxies for both |
| `tools/odds/` | odds join, `m4.py` vs closing line (writes `data/market_check.json`), `disagree.py`. Since 2026-09-16 the `disagree.py` cache carries **match-time** service points (`den_w` / `den_l`, read from `walk_forward(book_out=…)`) instead of reading them out of the shipped `weights.json` — today's numbers for a two-year-old match, which had been putting well-measured players in the thin bucket; its **`bands`** command (added 2026-09-15, run by the chain) iterates the shipped `confidence.BANDS` and prints the re-measured deficits beside `MEASURED_DEFICIT`, a literal in `confidence.py` that is copied by hand when they differ (2026-11-11: identical; 2026-12-07: copied, GOOD 0.0131, LOW 0.0307 — **check the "new dict" line after every chain**). Since 2026-12-07 each cache row carries its season (`year`), and `blend.py` fits the closing-line + model blend on one season and scores the other |
| `update.py` | the weekly refresh (rule 30): the mirror (dead since 2026-05-25 — a no-op), results from tennisabstract via `tools/ta/`, the weather cache, provenance re-verified (`VERIFY PASS`) |
| `tools/ta/` | `refresh.py` fetches the player pages and rebuilds `data/manual_matches.csv` (`--rebuild-only` re-emits from the cache); `build.py` parses the result cells — since 2026-09-14 `prefix_of` keeps the draw prefix (digits → seed, letters → entry code) and `split_result_full` carries both sides'; `emit.py` fills `winner_seed` / `winner_entry` / `loser_seed` / `loser_entry` |
| `tools/inevent.py`, `tools/combo.py`, `tools/twostage.py` | the single-number-model tools; superseded by `pathsweep`, kept with their caveats in the docstrings |
| `docs/notebook.md` | the lab notebook (was `data_plan.md`) |

---

## Rules — all learned the hard way

1. **Score every config on the SAME matches.** `tools/pathsweep.py`, one
   walk, many configs, paired.
2. **Never trust an unconverged fit.** `walk_forward` counts unconverged
   blocks and prints them.
3. **A miscalibrated model punishes real improvements.**
4. **Per-player values are ALWAYS shrunk.**
5. **Don't measure an effect on the data that fitted the ratings.**
6. **Derive shrinkage from measured reliability, not an analytic formula.**
7. **Write back what was actually used.** The backtest writes every switch
   it ran with, and keeps every `*_note`.
8. **Long-window quantities must not replace short-window ones.** The
   surface carry-over is this rule made numeric: 0.015 nats.
9. **ORIENTATION LEAKS.** Adjustments must be antisymmetric.
10. **An additive probability adjustment can leave (0,1).** Log-odds.
11. **Measure how an adjustment is APPLIED, not only what it contains.**
12. **A single-split score cannot adopt a curve.** Leave-one-out decides.
13. **The intersection you score on is itself a choice.** Ask who the change
    is for before choosing MIN_PTS.
14. **The archive dates a match by its TOURNAMENT.** Use `ROUND_ORDER`.
15. **A match-level covariate cancels to EXACTLY zero.**
16. **Raw log loss cannot tell "the model is bad here" from "this is hard
    for anyone".**
17. **Reliability first, feature second.**
18. **Never rebind a module attribute other modules import.** Mutate in place.
19. **Two derivations of one quantity WILL drift.** Now there is one
    derivation and one matchup function, and a gate. When you add a layer,
    add it to `serve_probs` and nowhere else.
20. **A `pgrep` wait-loop matches itself.** Wait on a file.
21. **Module state that depends on call order is a bug waiting for a second
    caller.** `BIRTHDAYS` was rebuilt by every `load()`; the two callers got
    two tables. Derive such tables once, from everything, and cache them.
22. **File order is not chronological order.** Rounds are alphabetical in
    several seasons. Anything that "banks after pricing" must sort by round.
23. **A layer measured ALONE is not measured.** The three-stage serve was
    +12 t alone and −8.5 t in company (`tools/pathsweep.py all`, final
    configuration at the 7-day cadence with the age-dependent prior on the
    refreshed archive: +0.00505 at t −8.54; the ladder rung is +0.00615 at
    t −8.85; with the flat own prior +0.00315 at t −5.81 / rung +0.00418
    at t −6.41;
    with the tour-average prior at 7 days +0.00209 at t −8.92 / rung
    +0.00229 at t −7.95; at 21 days +0.00206 at t −8.65 / t −7.56, at 91
    days +0.00200 at t −8.76 / t −7.32). The −6.5 quoted
    earlier was the 2026-09-11 measurement at (0.70, 0.85) on 22,736 test
    matches (+0.00137, t −6.50), superseded by the age change.
    Measure every structural change with the other layers present, i.e.
    `pathsweep`, before shipping it. (2026-12-12, review #67: the
    three-stage numbers are confounded — the stage fits never received the
    own/age prior, so they measure three-stage *without* it; +0.00552 at t
    −10.26 tonight, +0.00548 at t −10.18 after #115. The review's skeptic fed the stages the same prior on
    10,041 matches of 2023–26: neutral, −0.00037 at t −1.6, the missing
    prior accounting for +0.00519 at t +6.0. Re-test it in the walk before
    calling it dead.)
24. **Two fits composed as a delta must see the same records.** `stages +
    (single − base)` isolates the decomposition only if both fits had the
    supplement. A missing rating must fall back, never default to the mean.
25. **A "baseline" that reads the shipped defaults is not a baseline.** Pass
    the null explicitly and check the baseline differs from the candidate.
26. **A grid optimum on the edge is a flag, not a result.** `form_scale`
    landed on 0.50 at the edge; the widened grid put it at 0.60, interior.
27. **A candidate pool is not a forward selection.** Leave-one-out over
    overlapping candidates makes every one look harmful; add each alone to
    the shipped set (`tools/curves.py add`), then leave-one-out the result.
28. **A curve a live price cannot evaluate must not ship.** Entry type
    waited a day for `--entry-a/-b` and the app control; the workload gate
    is what enforces this (live pricing must supply all six curve inputs;
    eight until 2026-12-10).
29. **A walk-forward's refit cadence is a model parameter, not a
    convenience** — it decides how stale every rating is between refits.
    91 → 21 days was −0.00413 at t +7.06, the largest single gain of
    2026-09-12, sitting in a constant nobody had swept; 21 → 14 → 7 added
    −0.00154 more, one paired step at a time.
30. **The refit cadence is also a commitment.** The measured number
    assumes the shipped ratings are never staler than the cadence, so ship
    the cadence you will actually refresh at (`update.py`). 3 days is
    −0.00023 at t +5.38 against 7 and does not ship: with the results
    mirror frozen, weekly is what the tool can keep.
31. **A sweep whose values all score IDENTICALLY is a broken knob, not a
    flat one.** The first `prior_weight` sweep returned four walks at the
    same 0.61059 to five places: `backtest.py` was reading the constant
    from `fitted_params` itself, so the `TENNIS_PRIOR_WEIGHT` override
    moved the live derivation and not the harness. Check that an override
    reaches the code that fits before reading a sweep as flat.
32. **A wide sweep is a wide set of chances to be lucky.** `prior_age` was
    fourteen values chosen by held-out log loss, which is fourteen draws
    from the same test half. The guard is cheap and now automatic:
    `tools/knobsweep.py compare` scores every value on BOTH halves, and a
    value that wins on test must also win on train, in the same order. A
    "TEST ONLY" row is a flag, not a result.
33. **A fitted corrector hides an improvement underneath it.** The
    age-dependent prior is −0.00181 at t +7.17 on the ratings and
    **+0.00016 at t −0.80 once the eight curves are applied**: the curves
    were already correcting what it fixes. Measure a rating-layer change
    both ways before claiming it, and say which number the claim is. It
    still ships — the market gap and the totals path see a gain the curves
    hide, and a model that needs less correction is the point — but "the
    price moved" would have been false.
34. **A refresh that reports only what it added cannot notice what it
    lost.** The tennisabstract rebuild wrote a perfect file from pages
    that only list recent matches, so each run silently dropped what had
    scrolled off — 105 rows on 2026-10-17, unseen for a month. Snapshot
    the data before a refresh and diff the per-event counts after; a
    derived file is merged into, never regenerated from a partial source.

35. **A prior is a per-player value too (rule 4), and the harness cannot see
    the players it decides.** The own prior reused a long-window fit chosen
    to be near-unshrunk (`CONTRAST_PW` 20, for the surface contrast); the age
    ramp doubled it; and a player with 3 recent service points stood first
    in the roster for two months. No measurement caught it because the
    headline never scores below `MIN_PTS` (rule 13). After a rating change,
    read the TOP of the roster and the thinnest players' prices, not only
    the log loss (`prior_evidence`, 2026-11-15).

36. **Never decide "live or historical" by the wall clock.** The in-event
    update asked whether its as-of day was before yesterday, so it was on
    two days in every seven at the weekly cadence, and off on the public
    site from the second day after its build (it reads the visitor's
    clock); and
    when it did run it banked the event on top of ratings that already held
    it. A thing knows it is live from how it was built (`Book.live`), and
    a live price must reproduce the harness's block, not approximate it:
    every pair at a running event prices from the ratings before it began,
    and a group match without its group's other results, as the walk does
    (`price --gate` prices a knockout and a group match, moves the clock,
    and asks for the same answer).
37. **A key must identify one thing; count the rows.** `features.build`
    keyed rows by (event, round, player), which is one row per player per
    ROUND, and a round robin has several matches per round: later rows
    overwrote earlier ones and 837 rows carried their own result. Two rows
    per match is now a gate. The same week found a second key of the same
    kind: a reconstructed player's id was their position in one build's
    list, so one id named three people.
38. **Check the baseline the way you check the model.** Elo's loser update
    read the winner's expected score, nobody looked because the model won
    by a lot, and "beats tuned Elo by 0.054" was three to five times the
    real margin for three months. A baseline that loses badly is a reason
    to read its code, not to quote it.
39. **Review your own fix before you measure it.** The 2026-12-10 fixes
    were handed, as a diff, to four reviewers and four skeptics before the
    chain's numbers were trusted: 14 of 16 findings held, among them a new
    rule-19 drift the fix itself created (the harness stopped banking a
    round-robin group, the live price did not), a resolver that picked the
    stale one of two archive ids, and an app highlight that skipped from
    "Sinner" to "Steiner". The chain ran once more, after them.
40. **Test membership, never a prefix.** `features.qc_days` left out
    Challenger qualifying with `rnd.startswith("Q")`, and "QF" starts with
    a Q: 10,449 Challenger quarter-finals fell out of the workload until the
    final review of 2026-12-12 caught it. `price.davis_cup` had the same
    shape on a raw name ("Davis-Cup" missed). Test against the set the codes
    come from (`load.QUAL_ROUNDS`) or the normalised name
    (`features.norm_event`).
41. **Moving a date moves every cut that reads it.** Tour qualifying moved
    to its event's start − 1 (`load.qual_day`), so `Book.before(start)`
    then held a dated qualifying price's own result, and `tools/eloterm.py
    --late`'s half-day shift still put qualifying before its draw — the
    "late" Elo equalled the standard one on every match. Both were found by
    the final review. When a row's date changes, list every cut on that
    date before measuring.

---

## Tested and DO NOT work

- **Head-to-head** (`h2h_w` → 0), **opponent style** (`style_w` → 0). Both
  measured at zero for the life of the project and no longer swept: neither
  is in the pricing path, and the harness now only measures what can ship.
- **The three-stage serve, in company.** −0.00195 alone, **+0.00505** in
  the shipped path (t −8.54 at 7 days with the age-dependent prior;
  +0.00315 at t −5.81 with the flat own prior; +0.00209 at t −8.92
  with the tour-average prior; +0.00206 at t −8.65 at 21). Off. See above.
  2026-12-12: +0.00552 at t −10.26, and +0.00548 at t −10.18 after #115.
  **Confounded** (review #67): the stage
  fits never get the own/age prior (`weights.derive` fits them without
  `priors=`), so this is three-stage without the prior. Re-test with it
  (Next steps item 5) before treating it as dead.
- **Logistic calibration.** 2026-12-12, after #115: slope **1.016** per
  player (tour rung 0.982), off: applying it costs +0.00010 at t −2.62
  (0.60741 → 0.60751); before #115 the same night 1.018, +0.00011 at t
  −2.46 (0.60787 → 0.60798). Measured slope **1.009** on 2026-09-15 (7 days,
  age-dependent prior, refreshed archive) and **off** by its own test:
  applying it costs +0.00007 at t −3.09 (0.60885 → 0.60891). The 7-day run
  with the flat own prior measured 1.007, +0.00007 at t −3.68 (0.61059 →
  0.61066), off; the 7-day run with the
  tour-average prior measured 1.012, +0.00007 at t −2.32 (0.61140 →
  0.61147), off; the 21-day run's 0.997 was identity to three decimals
  (−0.00002 at t +2.43), on and doing nothing; the 91-day run's 1.012
  (2026-09-11) made the test loss worse (0.61720 → 0.61728, t −2.87) and
  was off. It follows the model; leave the switch alone.
- **Height, ranking.** Inside the ratings. Rank *trend* is carried by `age`.
- **Raw wins banked at an event** (`event_matches`). Margin, not count.
- **Injury proxies** — retirements, walkovers, comebacks, layoff length. All
  ≈0 out of sample. The market knows something the log does not; `news.py`
  is the channel for it.
- **Travel, elevation change, surface switch.** ≈0.
- **`home_km`.** Cancels exactly against `home`.
- **Recalibration of any kind.** Closes 2% of the market gap.
- **Substituting the long-window surface rating for the current one.** The
  CLI did this until 2026-09-11; it costs 0.015 nats.
- **Detrending `form_sd`** (review #69). Centring per player removes only
  the mean, so a long-term trend counts as volatility (Sinner 0.0537 raw,
  0.0354 detrended); measured as a null, −0.00001 at t 0.27. The docstring
  says so now; not worth the code.
- **From the second review, measured and below the bar (2026-12-11):**
  `form_spw` as one clipped line instead of six buckets (#15: −0.00023 on
  rolling folds, weaker on a 2024+ holdout, t 1.3); the six curves fitted
  jointly by one ridge regression (#111: −0.0003 to −0.0006, week-clustered
  t 1.25, the gain from `entry` alone); serve-dominant players against
  return-dominant ones on grass (#92: at most 0.00017); air density carried
  as a condition-dependent form-sd multiplier (#120: not significant, the
  halves disagree).

---

## What DOES work: nonlinear curves

**Current (2026-12-12, after #115): six curves, −0.00440** at k=1, 4 folds
of 4 (no curves 0.60663 → 0.60223; 57,722 player-rows = 28,861 matches of
the cache the shipped path built on the restored data with the grass
contrast; x2.5 −0.00451, so k stays 1 — before #115 the same night −0.00441,
0.60707 → 0.60266, x2.5 −0.00454, and k 1.25 against k 1, measured paired on
that cache's 23,089 test matches, −0.00014 at t −1.1, week t −1.0, halves t
−1.0 / −0.5). "Alone" is each curve's own out-of-sample fit; "cost of
dropping" is leave-one-out from the six (before #115 in brackets):

| covariate | alone | **cost of dropping** | what it is |
|---|---|---|---|
| **`matches_28d`** | −0.00083 | **+0.00167** (+0.00171) | rust: cold players underperform — every level counted since 2026-12-12 (tour qualifying and Challenger main draw, d−28..d−1) |
| `age` | −0.00053 | +0.00087 (+0.00084) | a decaying rating lags a rising player |
| `resid_prior` | −0.00034 | +0.00080 (+0.00083) | the player's own prior residual: do they beat the point model? |
| `entry` | −0.00017 | +0.00028 (+0.00029) | how the player got into the draw (+0.00097 on 2026-12-10; a qualifier's own wins now reach his main-draw price, which is likely where the rest went) |
| `form_spw` | −0.00020 | +0.00023 (+0.00022) | 28d serve level vs their own 365d |
| `home` | −0.00008 | +0.00013 (+0.00012) | playing in your own country |

`event_gwp` and `event_sets_lost` left the set on 2026-12-10: they had
earned their place only through a round-robin leak (rows keyed per player
per round), and re-added on the clean cache they are worth −0.00000 and
+0.00008 (+0.00000 and +0.00008 after #115). **Everything below is the 2026-09-15 record of the eight-curve
set and the history before it.**

`fitted_curves.json` holds **shapes, not weights**, fitted on walk-forward
residuals of the shipped path (`tools/residuals.json`, rebuilt 2026-09-15
at the 7-day cadence with the age-dependent prior on the refreshed
archive, carry cap 0.08: **56,910 player-rows = 28,455 matches**, priced
with (0.50, 0.85)), shrunk by n/(n+400), applied
antisymmetrically in log-odds as `4·k·(adj_a − adj_b)` with k=1. **Eight
curves** (the eighth, `entry`, adopted 2026-09-12; the seventh,
`resid_prior`, 2026-09-11). "Alone" is a single split on the final cache;
"cost of dropping" is leave-one-out from the eight-set, 4 folds; the table
is ordered by what it costs to drop, and the order has changed — `entry`
is now the largest and `age`, which the prior took over from, has halved:

| covariate | alone | **cost of dropping** | what it is |
|---|---|---|---|
| **`entry`** | −0.00045 | **+0.00100** | how the player got into the draw: qualifiers beat their price; doubled once the reconstructed rows carried codes (2026-09-14) |
| **`age`** | −0.00060 | **+0.00091** | a decaying rating lags a rising player; was −0.00148 / +0.00227 under the flat own prior, and the age-dependent prior took half of it |
| `event_gwp` | −0.00083 | +0.00090 | games-won share so far at this event |
| `resid_prior` | −0.00045 | +0.00088 | the player's own prior residual: do they beat the point model? |
| `matches_28d` | −0.00040 | +0.00083 | rust: cold players underperform |
| `form_spw` | −0.00026 | +0.00026 | 28d serve level vs their own 365d |
| `event_sets_lost` | −0.00017 | +0.00022 | |
| `home` | −0.00010 | +0.00015 | playing in your own country |

Set of eight: **−0.00541 at k=1, 4 folds of 4** (no curves 0.60883 →
0.60341). It was **−0.00738** on the 7-day cache with the flat own prior
(no curves 0.61064 → 0.60326; leave-one-out there: age +0.00227, entry
+0.00105, resid_prior +0.00093, event_gwp +0.00091, matches_28d +0.00085,
form_spw +0.00027, event_sets_lost +0.00021, home +0.00015; alone, in the
same order: −0.00148, −0.00040, −0.00066, −0.00080, −0.00050, −0.00031,
−0.00019, −0.00009). On the 7-day cache with the tour-average prior (56,754 rows,
2026-09-12 late) the same eight were worth −0.00735 (no curves 0.61161 →
0.60426; leave-one-out there: age +0.00183, resid_prior +0.00152,
matches_28d +0.00118, event_gwp +0.00086, entry +0.00049, form_spw
+0.00029, event_sets_lost +0.00019, home +0.00011; alone, in the same
order: −0.00127, −0.00091, −0.00077, −0.00074, −0.00014, −0.00031,
−0.00019, −0.00006); on the 21-day cache −0.00807
(leave-one-out there: age +0.00185, resid_prior +0.00153, matches_28d
+0.00144, event_gwp +0.00087, entry +0.00051, form_spw +0.00048,
event_sets_lost +0.00018, home +0.00013; alone, in the same order:
−0.00126, −0.00086, −0.00092, −0.00077, −0.00014, −0.00055, −0.00019,
−0.00007), and on the 91-day cache −0.00999 (leave-one-out: age +0.00250,
resid_prior +0.00178, matches_28d +0.00167, event_gwp +0.00091, form_spw
+0.00075, entry +0.00058, event_sets_lost +0.00016, home +0.00016; the
seven without `entry`, −0.00941). A better rating layer absorbs part of
what the curves corrected — the expected direction, and the same thing the
age half-life did in 2026-09-09 and the refit cadence did in 2026-09-12.
The flat own prior left the total where it was (−0.00735 → −0.00738) and
moved it between curves: `entry`'s cost of dropping doubled once the
reconstructed rows carried codes, and `age`'s grew because a declining
player was shrunk toward a better past. **The age-dependent prior then
took a quarter of the whole layer** (−0.00738 → −0.00541), and the biggest
single fall is `age` (+0.00227 → +0.00091 to drop): the prior now does
what the curve was doing. Every curve still earns its place — the
smallest, `home`, is +0.00015 to drop — and every one of the eight
improves its own single split.

**Magnitude — k stays 1.** The `antisym` grid on the final (7-day,
age-dependent prior) cache: x2 (k=1) −0.00541, x2.5 (k=1.25) −0.00564, x3
(k=1.5) −0.00543, x4 (k=2) −0.00372 and only 3 folds of 4. Every fold's
train half picked x3, and that choice scores 0.60340 on test against
0.60341 at the shipped k=1 — **one hundred-thousandth of a nat, which does
not buy a new tunable** — so k stays
1.0 and "no new tunable" holds; every earlier cache said the same. The
7-day cache with the flat own prior: k=1 −0.00738, k=1.25 −0.00763, k=1.5
−0.00727, k=2 −0.00475, train-chosen 0.60327 against 0.60326; the 7-day
cache with the tour-average prior: x2.5 −0.00752, x3 −0.00706, x4 −0.00427,
train-chosen 0.60440 against 0.60426; the 21-day cache: x2.5 −0.00818, x3
−0.00756, x4 −0.00421, train-chosen 0.60552 against 0.60522; and the
91-day cache: x2.5 −0.01014, x3 −0.00940, x4 −0.00536, train-chosen
0.60787 against 0.60771. On the six-curve set the train
halves had preferred k=1.5; the seventh curve absorbed what the larger
magnitude was compensating for. The grid's "x2" column is the shipped k=1
(its label used to say x1; fixed).

Rejected, each because it makes the set worse or adds nothing:
`event_matches`, `bp_form`, `event_opp_rank`, `career_matches`,
`career_pts`, `home_km`, `rank_change`, `peak_gap`, `vs_quality`,
`opp_log_rank`, `opp_faced_mean`, `round_order`, `run_vs_price`; on
2026-09-11 `rank_gap`, `log_rank`, `seeded`, `bo5_resid_prior`; and on
2026-09-12 **`resid_365`** (the player's residual over the last 365 days
only, K=20, min 8: −0.00131 alone, **+0.00092** when added to the seven)
and **`resid_surface`** (the residual on this row's surface only: −0.00038
alone, **+0.00119** added) — both substitutes for `resid_prior`, both still
computed into `data/player_traits.json` (`resid_365`, `surf`) and supplied
live so they can be re-measured. The 2026-09-11 candidates are in their own
subsection below.

### `resid_prior` — does this player beat the point model?

**Definition.** The player's own mean walk-forward residual (y − p) over
their *prior* cached rows, shrunk by n/(n+40); no value until 15 prior rows
(both constants swept 2026-09-14 by `tools/traitsweep.py` and flat — the
constants section); rows of the same day never see each other. It asks whether the point model
systematically under- or over-prices this player, and carries the answer
forward.

**Reliability first (rule 17).** Split-half on the 2026-09-11 cache: all
matches r +0.243, full-sample 0.391, 286 players with 40+ rows. Best-of-five
only: r +0.083 / 0.153 (97 players) — too weak to carry a curve of its own,
which is why `bo5_resid_prior` was measured and rejected (below).

**Curve shape.** On 2026-12-12 after #115, shrunk, `fitted_curves.json`
carries **−0.024** (bucket below −0.04, 4,026 rows) to **+0.024** (above
+0.04, 11,866), rising apart from two dips, of 0.001 and 0.004 (before #115
the same night −0.026 on 4,021 rows to +0.023 on 11,588, dips of about
0.002). On the 7-day cache with
the age-dependent prior (2026-09-15) it read −0.028 to +0.024, monotone
apart from a flat middle (the same cache with the
flat own prior read −0.033 to +0.028; with the
tour-average prior −0.032 to +0.035; the 21-day cache −0.035 to
+0.036; the 91-day cache −0.039 to +0.036).

**Live source.** Live prices read the trait from `data/player_traits.json`
(386 players on 2026-12-12, written by `tools/curves.py write`);
`features.live_workload` supplies it, and the workload gate asserts that
live pricing supplies all six curve inputs (eight until 2026-12-10).

**Extremes (shrunk trait, 21-day cache; not re-listed at 7 days — the
current values are in `data/player_traits.json`).** Flavio Cobolli +0.116 (n 173),
Learner Tien +0.108 (101), Alexander Bublik +0.107 (370), Daniel Merida
Aguilar +0.098 (25); Hugo Dellien −0.133 (89), Rogerio Dutra Silva −0.121
(60), Facundo Bagnis −0.113 (117), Blaz Kavcic −0.109 (24).

### `entry` — how the player got into the draw (adopted 2026-09-12)

**Definition.** The archive's entry code for the player at this event: main
draw, `Q` (qualifier), `WC` (wild card), `LL` (lucky loser), `PR` (protected
ranking, back from injury), `SE` (special exempt). It is the one curve input
that is a fact about the draw rather than about the player's history.

**Buckets (shrunk, 7-day cache, age-dependent prior, refreshed archive).**
Main draw −0.005 (n 46,743), Q **+0.036** (5,740), WC +0.005 (2,582), LL
−0.009 (1,218), PR +0.006 (369, thin), SE −0.001 (189), other −0.005 (69).
Qualifiers still beat their price by 3.6 points (3.7 under the flat own
prior, 2.3 before that): the prior shrinks a qualifier toward a thin, low
history and the curve corrects it. (On the 7-day cache with the flat own
prior: main −0.005 on the same n, Q +0.037, WC +0.004, LL −0.009, PR
+0.000, SE −0.001; on the 7-day cache
with the tour-average prior: main −0.002 on n 46,813, Q +0.023 (5,619), WC
−0.004 (2,526), LL −0.018 (1,182) — lucky losers missed by 1.8 — PR +0.005
(362, thin), SE −0.004 (186); on the 21-day cache: main −0.002 on n 46,715,
Q +0.023 (5,588), WC −0.003 (2,497), LL −0.020 (1,177), PR +0.005 (354,
thin), SE +0.003 (186); on the 91-day cache: main −0.003, Q +0.020 on n
2,825, WC +0.011, LL −0.011, PR −0.003 (thin), SE +0.004.)

**Measured.** Forward selection onto the seven: **−0.00058** (adds);
leave-one-out on the eight: +0.00058 to drop; −0.00013 alone — all on the
91-day cache. On the 21-day cache it costs +0.00051 to drop; on the 7-day
cache with the tour-average prior +0.00049 to drop, −0.00014 alone; on the
7-day cache with the flat own prior, where the reconstructed rows carry
codes, +0.00105 to drop, −0.00040 alone; and on the shipped 7-day cache
with the age-dependent prior **+0.00100** to drop, −0.00045 alone — **the
largest of the eight**, now that the prior has taken most of `age`
(2026-09-15; on the six of 2026-12-12 it is +0.00028, and `matches_28d`,
+0.00167, is the largest; +0.00029 and +0.00171 before #115).

**Why it needs a flag, and since 2026-09-14 mostly does not.** Until
2026-09-14 the reconstructed results feed carried no entry column (847 rows,
0 with a code), so a live price could not learn it from the data at all;
that is why it was measured and not adopted on 2026-09-11 (rule 28), and
why it shipped with a way to say it. Tennis Abstract in fact prints every
player's draw prefix in the result cell — "(10)Jacquet", "(Q)Jacquet",
"(WC)Gabriel Diallo [CAN]", "(LL)", "(Alt)" — exactly as the archive
records it, and `tools/ta/build.py` had been stripping it. It now reads it
(`prefix_of`: digits → seed, letters → entry code), carries both sides'
prefixes through `split_result_full`, and `emit.py` fills
`winner_seed` / `winner_entry` / `loser_seed` / `loser_entry` (a player's own
page first, else what the opponent's page printed). Re-emitted: 341 of 969
reconstructed rows carry a code on at least one side, 579 a seed;
`load.py` reads them unchanged and `features.live_workload` returns the code
for the 2026 US Open qualifiers from their rows at the event. So the flag is
needed only for a player's **first** match at an event — the draw is not in
the archive until it is played.

**Live plumbing.** `tennis.py price A B --entry-a Q` / `--entry-b WC`
(choices `main`, `Q`, `WC`, `LL`, `PR`, `SE`); in the prompt `entry a Q`,
`entry b WC`, `entry off` (clears both); in the app two selects, "A entered
as" / "B entered as", which swap with the players; and when an archive row
at the event already carries the player's code, `features.live_workload`
takes it from there. Otherwise the entry is **unknown and no adjustment is
made** — it is never guessed as "main draw" — and the price's report line
says so (`entry Q` / `entry unknown`).

### Candidates measured and rejected (2026-09-11)

Forward selection onto the six shipped curves (the 2026-09-11 cache,
`tools/curves.py add <candidate>`, each candidate added alone to the
shipped set):

| candidate | added to the six | verdict |
|---|---|---|
| **`resid_prior`** | **−0.00166** | adds — **adopted** |
| `entry` | −0.00047 | adds; could not be evaluated live that day — **adopted 2026-09-12** once the flag existed (its subsection above) |
| `log_rank` | −0.00012 | nothing worth a stale live input |
| `rank_gap` | +0.00077 | hurts |
| `seeded` | +0.00035 | hurts |
| `bo5_resid_prior` | +0.00007 | hurts |

Single-split "alone" scores on the old cache (57,404 rows), for the record:
`rank_gap` −0.00080, `log_rank` −0.00036, `seeded` −0.00032, `entry`
−0.00014 (Q +0.020 on n 2,825; WC +0.011; LL −0.011; PR — protected
ranking, back from injury — −0.003, thin; SE +0.004), `bo5_resid_prior` −0.00037,
`bo_diff_prior` +0.00005, `elo_vs_model` +0.00006 (a perfectly
antisymmetric ±0.022 curve that still hurts out of sample), `opp_lefty`
+0.00008.

**The pool trap.** Leave-one-out over the six shipped curves *plus* all six
candidates put the set at 0.61400 against 0.60912 for the six alone — 0.005
*worse* — and every ranking-shaped candidate looked "harmful":
near-substitutes cancelling. A candidate pool is not a forward selection: add
each alone to the shipped set, then leave-one-out the result (rule 27).

**Entry type.** Real (−0.00047 in company that day) and not adopted then,
because a live price could not know it (rule 28). The flag, the prompt
command and the app control landed on 2026-09-12 and it is the eighth curve
— see its subsection above.

**Plumbing that stayed.** `load.Match` parses winner/loser entry, seed and
hand; `features.build` emits `entry`, `seeded`, `log_rank`, `rank_gap`,
`opp_lefty`; `live_workload` supplies `log_rank`, `resid_prior`,
`bo5_resid_prior` and, since 2026-09-12, `entry`, `resid_365` and the
per-surface residual; `price.curve_adjustment` derives `rank_gap`.
`TENNIS_EXTRA=1` re-measures the rejected opponent-calibre covariates
(`features.build` ~2 min without it, ~15 min with).

### `age` — halved by the prior it prompted

Bucket residuals on the 7-day cache with the age-dependent prior, shrunk,
as written to `fitted_curves.json` `age`: under 21 **+0.036** (n 3,736),
21–24 +0.019 (9,613), 24–27 +0.005 (13,864), 27–30 −0.009 (14,196), 30–33
−0.016 (8,744), 33+ **−0.019** (6,757). Monotone. Youngest minus oldest is
**+0.056**, from **+0.085** on the same cache with the flat own prior
(+0.050 (3,736), +0.030 (9,613), +0.008 (13,864), −0.011 (14,196), −0.024
(8,744), −0.035 (6,757)) — and it was +0.075 on the 7-day cache with the
tour-average prior
(+0.047 (3,730), +0.029 (9,576), +0.006 (13,831), −0.012 (14,146), −0.021
(8,720), −0.028 (6,751)), +0.078 on the 21-day cache (+0.049 (3,709),
+0.029 (9,520), +0.006 (13,798), −0.012 (14,120), −0.022 (8,705), −0.028
(6,730)), +0.097 on the 91-day cache and +0.123 before the age half-life.
The age-dependent half-life ((0.50, 0.85)) removed part of it, fresher
ratings removed more, the flat own prior put 0.010 of it back — a
declining player was shrunk toward a better past — and **the
age-dependent prior has now taken a third of what was left**: the prior
absorbs what the curve was correcting, which is the same thing the age
half-life did on 2026-09-09 and the refit cadence did on 2026-09-12. The
cost of dropping `age` fell with it, +0.00227 → **+0.00091**, and `entry`
is now the largest curve in the layer. The curve keeps the rest; it has
not been rejected, and every curve that ships still earns its place (six
since 2026-12-10; `age` +0.00087 to drop on 2026-12-12 after #115, +0.00084
before).

### Player news — the channel for what the log cannot see

`tennis.py news --prompt "Name"` / `--add report.json` / `news`. Rebuilt
2026-09-11 around **three levers, each in its own unit**: *level* (points
of serve and return rate the problem costs, entering where the ratings do),
*uncertainty* (a multiplier on the player's form_sd) and *retirement risk*
(folded in last; a retirement is a loss). The prompt hands the assistant
the model's sensitivities — 1 point of serve rate ≈ 4.4 win-probability
points at a coin-flip bo3, 5.2 at bo5 — and asks for an `impact` block in
those units. A report without one falls back to severity anchors solved to
move a reference match by exactly 2/6/13 points. The old design scaled the
level by the player's form_sd, which mixed the epistemic lever into the
physical one. Still a **prior, not a fit**; every application is logged to
`data/news_applied.jsonl`; `available: false` refuses to price; it is the
one layer the harness cannot model because no historical archive exists.

### Confidence bands — re-derived 2026-09-16

**2026-12-12: the band is fitted on the every-level workload.**
`matches_28d` and `comeback` count qualifying and Challenger matches (in the
cache and live, Challenger quarter-finals included), and the band was refit
on them: later half, 14,431 matches, GOOD / FAIR / LOW n 5,894 / 8,210 /
327, surprise −0.0012 / +0.0042 / +0.0490 (earlier half −0.0070 / +0.0056 /
+0.0138: monotone on both). On the closing line (4,976 odds-joined matches)
GOOD and FAIR **tie**, +0.01703 against +0.01705 (se 0.0049), LOW +0.0593:
the band sorts the model's own surprise, not its deficit to the market.
**After #115, later the same night**, no match changed band (the band reads
service points, matches in 28 days and comebacks, none of which it touches);
only the log losses moved: surprise −0.0006 / +0.0049 / +0.0492 (earlier
half −0.0065 / +0.0059 / +0.0170, still monotone on both), and on the
closing line GOOD +0.01722, FAIR +0.01640, LOW +0.05943 — FAIR now 0.00082
below GOOD (se 0.0049), the wrong way round but inside the noise, as the tie
was. `MEASURED_DEFICIT` reads GOOD 0.0172, FAIR 0.0164, LOW 0.0594 (0.0170 /
0.0170 / 0.0593 before). What follows is the 2026-09-16 derivation.

**What the band is for**, and it is the only question it answers: *how far
to trust this particular price*. It is not a probability that the pick is
right — a 60% favourite in a GOOD band is still a 60% favourite; the band
says the 60% is trustworthy.

**What it was fitted on until today was not what a live price computes.**
`confidence.fit` read the residual cache, which carried no service-point
count, so it **substituted a recent-match count** for "how well measured is
this player" and **pinned the volatility term to the constant 1**. The
resulting score could not reach its own top band: HIGH was unreachable, `n
= 0` in `confidence_model.json`. That is rule 19 one level below where it
was written — the band being measured was not the band that ships. The same
bug sat one level down in `tools/odds/disagree.py`, whose cache read
service points out of the shipped `weights.json` — today's numbers for a
match played two years ago — which put well-measured players in the thin
bucket. Both caches now carry their real inputs and were rebuilt before
anything was fitted (see the 2026-09-16 section).

**The target, decided before anything was fitted: SURPRISE**, the loss
minus the entropy of the model's own price, `−log p(outcome) − H(p)`. Zero
when the model is calibrated at whatever confidence it chose, positive when
it was more confident than it deserved. **Raw log loss cannot be the
target** — rule 16, a coin flip scores badly for everyone. **The market
deficit cannot be either**: it is a difference between two models and the
band describes only one of them, which is exactly how the old ordering
broke. So the deficit is kept as the out-of-sample **check**, not the
target. Surprise has one blind spot, stated plainly: **it does not punish
under-confidence.**

**What survived, measured on the held-out half:**

| term | measured | verdict |
|---|---|---|
| `comeback` | +0.0053 / +0.0185 / +0.0304 for none / one / both | **kept** — the heaviest term, and now the COUNT rather than a flag |
| `cold` | +0.0007 / +0.0053 / +0.0102 for 4+ / 2–3 / 0–1 matches in 28 days on the thinner side | **kept** — weak, monotone |
| `thin` | above the harness's 1,500-point floor it does not sort: +0.0120 (best measured), −0.0016, +0.0134 | **DROPPED** |
| `best_of` | −0.0212 surprise over five sets against +0.0112 over three | **DROPPED from the band** — a calibration error to fix in the model, not a trust level to report; see below |
| `form_sd` | sign backwards: +0.0248 at .030–.040 against −0.0004 at .055+ | **DROPPED** — steady players carry MORE surprise, which is the model's own volatility term already working inside the price, not a signal about it |

`thin` was also measured against a scale the model no longer has: its
thresholds (6,000 / 3,000 / 1,000) predate the current rating layer, and
the **thinner** of two players now runs 1,501 to 6,978 with a 99th
percentile of 5,934, so "well measured" almost never fired. That is the
second reason HIGH was unreachable. What remains in its place is **not a
fitted claim but a floor**: below 1,500 points the harness never scores a
match, so a live price there gets +3 on the score — LOW on its own — and
the command line labels it unmeasured (since 2026-11-11; it was +2, which
put a thin, match-fit pair in FAIR beside FAIR's measured numbers).

**The band that ships — THREE levels, not four:**

```
features(min_pts, matches_28d_min, comeback) -> {unmeasured, cold, comeback}
score = cold + 2*comeback + 2*unmeasured
BANDS = [(0, 0, "GOOD"), (1, 2, "FAIR"), (3, 99, "LOW")]
```

The fourth level claimed a resolution the data does not support: on the
test half the old top two bands sat **within 0.004 nats of each other and
in the wrong order**. The three that remain are monotone on **both** halves
of the residual cache and, independently, on the closing line (on
2026-12-12 GOOD and FAIR tie there, and after #115 FAIR sits a hair below
GOOD; see above).

`confidence.py fit`, out of sample on 14,228 matches (the later half of
28,455):

| band | n | log loss | surprise | accuracy | vs closing |
|---|---|---|---|---|---|
| GOOD | 3,051 | 0.60880 | **+0.0007** | 0.6536 | +0.0132 |
| FAIR | 9,960 | 0.60841 | **+0.0068** | 0.6588 | +0.0201 |
| LOW | 1,217 | 0.61355 | **+0.0198** | 0.6311 | +0.0314 |

**The raw log loss is FLAT across the bands** — 0.6088 / 0.6084 / 0.6136.
That is rule 16 in one line, and it is why the app no longer leads with it.

`MEASURED_DEFICIT` was re-measured by `tools/odds/disagree.py bands` on the
rebuilt cache: GOOD **+0.0132** (n 996), FAIR **+0.0201** (3,518), LOW
**+0.0314** (452) — the shipped constants reproduce it exactly, and the
check sorts.

**The app's trust panel leads with the surprise** ("on 1,217 held-out
matches this band came out +0.0198 nats worse than the model's own
confidence implied"), because raw log loss does not sort across bands. The
deficit against closing is printed **underneath, as the independent check**
rather than as what the band was fitted to. The "thinner side" row now says
plainly that **above 1,500 points it no longer moves the band**, and that
below 1,500 the harness never scores a match so the band assumes the worst.

**SUPERSEDED — the four-band version (2026-09-15 and earlier).** Realised
log loss per band on the final residuals (`confidence.py fit`, 2026-09-15,
7-day cadence, age-dependent prior, refreshed archive): GOOD **0.58777** (n
10,238), FAIR **0.64113** (3,280), LOW **0.76531** (710) — monotone, and
HIGH absent because it was unreachable. (With the flat own prior at 7 days:
GOOD 0.59021 (10,238), FAIR 0.64117 (3,280), LOW 0.76423 (710); with the
tour-average prior at 7 days: GOOD 0.59458 (10,227), FAIR 0.63616 (3,252),
LOW 0.74471 (710); at 21 days: GOOD 0.59677 (10,181), FAIR 0.63391 (3,251),
LOW 0.74335 (714).) `confidence.MEASURED_DEFICIT` — the four numbers a
price printed beside its band — had carried the M4-era odds study through
every model change since, because nothing in the refit chain re-measured
them; `tools/odds/disagree.py bands` was added on 2026-09-15 and the chain
runs it. **Its deficit did not sort**, on the pre-fix cache (4,966 joined
matches, 2024–2026):

| band | n | model | market | deficit | was |
|---|---|---|---|---|---|
| HIGH | 479 | 0.6023 | 0.5800 | **+0.0223** | +0.0143 |
| GOOD | 2,570 | 0.6250 | 0.6061 | **+0.0190** | +0.0225 |
| FAIR | 1,552 | 0.5993 | 0.5814 | **+0.0179** | +0.0307 |
| LOW | 365 | 0.6203 | 0.5900 | **+0.0303** | +0.0627 |

Every deficit was smaller than the M4-era numbers — the model improved —
but the clean 4.4× from HIGH to LOW was gone: LOW was still the worst and
still the band to distrust, and HIGH was no longer the best. **The rebuilt
cache did not rescue it**: re-measured on match-time service points the old
band still failed to sort — HIGH +0.0232 (586), GOOD +0.0179 (2,342), FAIR
+0.0190 (1,662), LOW +0.0296 (376) — so the non-sorting was the target, not
the cache. Two things move a deficit and the band controls one: the model's
error, and how sharp the MARKET is. HIGH was well-measured, match-fit
players, which is to say the marquee matches Pinnacle prices hardest. That
is rule 16 one level up — raw log loss cannot separate "the model is bad
here" from "this is hard", and the deficit cannot separate "the model is
bad here" from "the market is unusually good here". Which is why the band
above is fitted to surprise and only checked against the deficit.

---

## Totals — the promising direction

Unchanged: ordering good, level bias fixed and validated out of sample
(`BIAS = {3: 0.53, 5: 1.59}` in `fastgames.py`). **BLOCKER: there are no
totals odds** — needs an account or payment decision.
`tools/odds/totals_market.py` will run the moment a CSV exists.

One thing did change on 2026-09-15: this path takes the serve
probabilities **directly** and never sees the curves, so a
rating-layer gain the curves hide on the moneyline is not hidden here
(rule 33). The age-dependent prior's −0.00181 at t +7.17 on the ratings is
a gain this path inherits — unmeasured against totals prices, because
there are still none.

---

## Known problems

One line each: what, where, why it is open. Every finding of the second
review (2026-12-11) that is not fixed is here, with its number; the full
list, with a status per finding, is the table at the end of
`docs/review-20261211.md`.

**From the second review — partly fixed, not adopted, or open:**

- **#12, #66, #108 (partly) — the Elo term after the curves is measured,
  not shipped** (`tools/curves.py`, `tools/eloterm.py`). The harness now
  applies a match-level covariate once (#109), and `elo_vs_model` once is
  worth −0.00073 (t 2.49); shipping it needs a live Elo state in
  `weights.json` built exactly like the cache's (rule 28). Next steps 3.
- **#21 (partly) — the walks' history starts in 2005**: the residual
  cache, `disagree.py` and `m4.py` now load the history the shipped model
  loads (`backtest.history_from`), but `backtest.py` itself and the walk
  tools paired with it (`pathsweep`, `knobsweep`, `qcthin`, `agehl`, …)
  still start at 2005, so their refits before 2017 have a short 12-year
  window. Next steps 8.
- **#110 (partly) — best of three is over-confident, and stays so**: best
  of five's `form_scale` 0.50 ships per match (its own gain after the curves
  t 1.91, halves 1.12 / 1.62), but the finding's main point — the test half
  wants best of three at 0.85–0.90 — has no fix that held (three forms
  measured, none adopted). Next steps 4.
- **#14 (partly) — a bye looks like a first match**
  (`features.round_says_played`): the round now says a player has played at
  an event the log lacks, except one round after the opener, which is also
  a seed's first match after a bye. Next steps 8.
- **#40 (partly) — the public site's wording**: the stale flag, the model
  tab, start-up failures and the weather and ratings-age lines say nothing
  local-only (`price.STATIC`, `web/app.js`); the rest of the page was not
  audited for it. Next steps 8.
- **#76 (partly) — team events keep one date and 'RR' for every tie**
  (`tools/ta/emit.py`): the ids no longer collide (#19, #58) and the Davis
  Cup re-date guards shipped, but the Davis Cup Finals stages are not
  emitted as QF / SF / F. Next steps 8.
- **#90 (partly) — `confidence.MEASURED_DEFICIT` is copied by hand** from
  `disagree.py bands` (`confidence.py`, `tools/refit_chain.sh`); the chain
  now backs up its outputs, skips absent odds steps and always gates. Next
  steps 8.
- **#121 (partly) — Almaty and São Paulo are outdoor at altitude, and a roof
  cannot change by edition** (`venues.py`; Belgrade in November, Lyon in
  October): "indoor" means density 0, which would discard the elevation.
  Next steps 8.
- **#114 (not adopted) — a "wins beyond points" trait in place of
  `resid_prior`** (`tools/curves.py`): −0.00073 (t 2.20) but halves t 1.14
  / 2.03, so it fails rule 32. Next steps 7.
- **#125 (not adopted) — `resid_prior` from result-only matches**: −0.00001
  (t 0.09). Next steps 7.
- **#126 (open; recorded, not done) — one-sided pages are thrown away**
  (`tools/ta/emit.py`); with the published DR they would give near-exact
  stats for about 120 of 2026's result-only rows. Next steps 2.
- **#118, #119 (open) — totals and air density** (`price.py`): the density
  index is not centred and indoor or unknown venues sit at the 20 °C
  sea-level reference, so totals order indoor and outdoor wrongly; `dens_w`
  0.40 is a moneyline grid edge, 1.6–3.3× the serve effect measured on
  points and games. Next steps 6.
- **#123, #124, #128 (open) — result-only matches**: 17% of 2026 has a score
  and no serve stats, so it never reaches the ratings, the in-event update
  banks nothing at such an event, and the walk never scores it. Measured
  results with nothing to fix in place: imputing serve points from the
  score is worth about 0.0009 nats in a 2026-like season and about 75% of
  the in-event value. Next steps 2.
- **Closed without a change** (the reasons are in the review's table):
  refuted #23 (name resolution; the skeptic refuted it) and #26
  (`tools/compare.py`, deleted); not worth it #15 (`form_spw` as one line,
  holdout t 1.3), #111 (the curves fitted jointly, week t 1.25), #92 (at most
  0.00017), #120 (density as a form-sd multiplier, halves disagree), #69
  (detrended form_sd, −0.00001 at t 0.27) and #86 (the carry cap binds 3
  high and 2 low; part of the `carry_cap` re-sweep, Next steps 5); #105 is
  the explainer's, handled with it.

**#115, the grass contrast — shipped 2026-12-12, late (a293532, refit
65a6701); what it leaves behind** (notebook, Session 2026-12-12, later):

- **Thin clay specialists' grass ratings fall a lot** (rule 35;
  `weights.derive_surface_weights`): their thin hard record is a weaker
  prior than their clay record was, so the weight on their own grass record
  rises. Serve + return on grass: Llamas Ruiz −0.0795 (w_serve 0.08 →
  0.26), Burruchaga −0.0726 (0.07 → 0.32), Taberner −0.0619, Moller −0.0535
  (0.10 → 0.51), Varillas, Dellien and Napolitano about −0.05; the largest
  rise Meligeni Alves +0.0346. Over the 194 grass-rated players with ≥ 1,500
  service points the median move is −0.0019. Top players move ≤ 0.002
  (Sinner −0.0007, Alcaraz +0.0006, Djokovic −0.0007, Medvedev +0.0019), but
  clay-leaning ones more (Ruud −0.0113, Musetti −0.0053, Darderi −0.0247),
  and a single price can move a lot: Giron v Darderi on grass, the week of
  2025-06-23, Giron 0.532 → 0.705 (Giron won). The gain is measured on grass
  as a whole (13 of 15 walk seasons); read the thin clay players' grass
  prices before trusting one.
- **Five players lose their grass rating** (`weights.SURFACE_POOL`): the
  contrast reads the long window's main-tour record only (no qualifying or
  Challengers), and theirs has grass and clay but no hard or carpet, so the
  Hard+Carpet pool is empty — Zdenek Kolar (3,490 rated service points,
  mostly qualifying/Challenger; 4 clay and 1 grass match in that record),
  Louis Wessels (607), Mats Moraing (46), N Sriram Balaji (8) and Viktor
  Galovic (0). On grass they now price at their overall rating, without the
  grass mean offset their rated opponents carry (the existing fallback for a
  missing surface entry). 451 players carry a grass rating, 456 before.
- **The train/test order differs across the two variants** (rule 32,
  recorded as `prior_evidence`'s "orders disagree" was): V2, clay against
  hard and carpet as well, leads on train (−0.00069 against V1's −0.00044),
  V1 on test (−0.00046 against −0.00038); V2 minus V1 is −0.00025 (t 2.51)
  on train and +0.00008 (t 0.76) on test. V1 ships because V2's only
  difference, the clay change, fails on test (+0.00026) and on the residual
  cache (+0.00034; first half +0.00084 at t 2.21), not because V1 read
  better on the test half.
- **The cache instrument alone is borderline**: on the chain's residual
  cache (2015–26) #115 is −0.00040 before the curves at t 1.91 per match
  (only the week-clustered t, 2.42, clears 2; halves t 0.83 / 1.86) and
  −0.00044 after them (t 1.68, week 2.15). The clear pass is the full walk's
  (t 2.89, week 3.41), whose extra power comes from the 2011–14 grass
  seasons the cache does not reach (−0.0064 to −0.0079 per grass match); on
  the span both instruments share, backtest's test half, both read −0.00046
  at t 1.79 (week 2.21).
- **After the curves #115 moves prices on every surface, and one can jump**
  (`fitted_curves.json`, `data/player_traits.json`): only grass prices move
  before the curves, but the six curves and the traits are refit on the new
  residuals and `resid_prior` reads y − p over grass matches too — on the
  cache clay +0.00013 (t 0.90) and hard −0.00006 after the curves. A price
  jumps where a player's `resid_prior` crosses a bucket edge of that
  step-shaped curve: Zverev v Fritz on hard, curves on, 0.5992 → 0.6154,
  Zverev's `resid_prior` 0.03999 → 0.04078 across the 0.04 edge (+0.0067 →
  +0.0240). In the site's golden answers every hard and clay price with the
  curves on moved, by up to 0.009 apart from Zverev's (0.016 on hard, 0.012
  on clay), and none with them off. A property of a bucketed curve, which
  any refit can trigger, not a fault of #115.

**From the night's final review and its reports (2026-12-12):**

- **A live knockout price at an all-round-robin event still banks the
  logged rubbers** (`price.event_context`; the live half of the final
  review's finding 1). The dated path banks none since 85f98dc; the live
  one needs a signal other than "every logged row is RR", which is also a
  Tour Finals between its groups and its semi-finals — a design change
  nobody has reviewed. Next steps 8.
- **A qualifying price banks nothing in-event** (`price.event_context`;
  the alternative the final review's finding 2 named): a qualifier's
  earlier Q rounds at the event are not banked, and a live Q2 price drops
  that event's Q1 results without banking them instead. Next steps 8.
- **351 of 4,468 opening-round rows are off `build()` at start − 1**
  (`features.live_workload`): a direct entrant in a live opening round on a
  `weights.json` older than the event still takes the as-of fallback;
  qualifiers and lucky losers are anchored since 85f98dc. Next steps 8.
- **`m4.record` exits when scored + dropped ≠ joined** (`tools/odds/m4.py`):
  a future drop cause outside `DROPS` would fail the chain's m4 step rather
  than be counted. Next steps 8.
- **`features._gate_qc_table` fails on any new Challenger round code**
  (`features.py`): by design, but the next refresh that brings one stops the
  gates until the code is classified. Next steps 8.
- **Every `cache/weights_<day>.json` re-derives once** (`price.cache_signature`
  hashes `weights.py`, `ratings.py`, `load.py` and `fit.py`, and stamps
  `fitted_params.json` and the supplement); the site's `Book.before(start)`
  books re-derive too. Time only. #115 changed `weights.py` (a293532), and
  its docs pass (87fc9c9) and the final check (eafe6c9) edit notes in
  `fitted_params.json`, so it happens once more (the site build of eafe6c9
  re-derived its one pre-event book: equal to the previous build's but for
  the signature).
- **Event ids re-key when a venue is added** (`tools/ta/emit.py`,
  `features.event_key`): an id is md5 over (start, event key), and the key
  turns from ("name", …) to ("venue", …) when the venue is placed —
  Brussels, the Davis Cup Finals and Florence CH (2026) re-keyed tonight.
  Harmless after a rebuild (the event-id gate: 3,821 events, 3,821 ids),
  but an id is not stable across a `VENUES` edit. Next steps 8.
- **San Diego (2021–22), Marbella and Parma (2021) are out of the venue
  table until a networked `weather.py fetch`** (`venues.py`): placed, they
  would read no weather. Re-add them with a paired density check. Next
  steps 1.
- **Best of five after the curves holds on one half only**: −0.00340
  against what shipped since #115 (t 2.74, week 3.44), but its halves read
  t 1.59 / 2.30, against −0.00523 (t 4.42) before the curves; before #115
  it was −0.00151 (t 1.78; halves t 0.21 / 2.50). The per-format scale
  (0.50) was fitted on the train half and kept by the flat-optimum rule;
  after the curves a third of the best-of-five gain is gone, and about half
  of what is left is #115's (−0.00185 on best of five after the curves, t
  2.04, all of it on grass: Wimbledon is best of five). Next steps 4.
- **GOOD and FAIR do not separate on the closing line**: they tied at
  0.0170 (FAIR − GOOD +0.00002, se 0.0049), and since #115 FAIR sits below
  GOOD, 0.0164 against 0.0172 (FAIR − GOOD −0.00082, se 0.0049) — noise, but
  the order is now the wrong way round. The band sorts the walk's surprise
  on both halves, not the market deficit. Next steps 5.
- **Resolved 2026-12-12, late: the page no longer says the closing-line
  check sorts the bands.** The band panel in `web/app.js` said "it sorts the
  same way", `app.py`'s comment beside `C.MEASURED_DEFICIT` "it sorts by band
  too" and `confidence.py`'s docstring "the band below sorts it" (its `BANDS`
  comment too: "monotone … on the closing line"). Now the panel says LOW
  comes out clearly worse on the check but GOOD and FAIR level, so the step
  between those two rests on the band's own measurement, and the comments
  say the same. The site was rebuilt from the polish commit: 136 questions,
  0 errors, and 0 of the 136 golden hashes changed (text only).
- **Resolved 2026-12-12, late: `elo_after_curves`' own note said
  `curves.py write` drops it.** True until the late polish, which kept the
  block byte for byte on purpose (no curve value moved); the #115 chain's
  `python3 tools/curves.py elo` (65a6701) wrote the new text: `write` drops
  it only when it moves a curve value.
- **Calibration is switched on or off on the test half** (`backtest.py`:
  `use_cal = ll_cal < ll_uncal` on test numbers) — a look at the test set
  inside a shipped decision. It has said OFF at every refit since 2026-09-11.
  Next steps 5.
- **The second half of 2026 is not significant anywhere** (889 matches, no
  grass match among them): −0.00029 before the curves, −0.00069 after (t
  0.26 / 0.45; −0.00065 at t 0.42 before #115). The supplement's value
  should accrue as 2027 comes in; nothing yet shows it on the newest data.
- **Laver Cup and United Cup are coded 'D' in the reconstruction**
  (`tools/ta/build.py` `level_of`; the archive codes both 'A'): the 7 Laver
  Cup 2026 rows read as Davis Cup to the best-of recoding, the rubber
  re-dating guards and `emit.merge_previous`'s rubber matching, and the
  first reconstructed United Cup (2027) will. Next steps 8.
- **The site must be built from 65a6701 or later** (`tools/build_site.py`):
  an older build carries the old fits, the old in-event step and, before
  65a6701, the old grass contrast. The site branch `overnight-20261212` in
  `../Tennis-site` is one commit on origin/main, dfbc797, built on 2026-12-13
  from eafe6c9 (136 questions, 0 errors; every embedded code and fitted file
  equals this branch's). Against the pre-#115 build (6ad78e8, browser-checked
  136 of 136 on 2026-12-12) 82 of the 136 golden hashes changed: all 53
  prices, all 20 player pages, 4 of 26 simulations (Wimbledon), 3 of 5 player
  lists (two players lose "Grass" from their surfaces), meta and variables;
  with the curves off only grass prices moved. **Its browser check is
  pending** (Next steps 0): the regenerated `cache/overnight-20261212/sitecheck.js`
  should read 136 of 136 (the 6ad78e8 snippet, kept as `sitecheck-6ad78e8.js`,
  would miss 82); `sitecheck_selftest.py` passes against the new build. The
  snippet's header note names dfbc797: amending the site commit again (to
  record the check) changes its id and leaves that note stale, not its hash
  list. The public site still serves the 2026-12-10 build (114 questions),
  which the explainer's §18 no longer describes.
- **Two of the night's figures come from an earlier cache**: the in-event
  weight sweep (`tools/_pathsweep/event_w.json`: w 3 and 4 beat 2 on the
  test half, 2.5 and 3 tie the train half, so `event_update_w` stays 2) on
  the event-shift branch's 22,390 test matches, before the data were
  restored; and the entry curve's fall (+0.00097 → +0.00029 to drop) is put
  down to the re-dated qualifying and the every-level workload without a
  measured split. Re-run them on the final cache. Next steps 5. **The third
  was re-run on 2026-12-12, late**: k 1.25 against k 1, which `curves_note`
  and `fitted_curves.json`'s note quoted from acc-qc's cache (−0.00015 at t
  −1.1), is −0.00014 at t −1.1 on 6dd6f4d's final cache (week t −1.0,
  halves t −1.0 / −0.5, 23,089 test matches; k 1.5 +0.00011, t 0.4), and
  both notes quote that; on the cache after #115 the antisym grid shows the
  same small edge (x2.5 −0.00451 against −0.00440), not re-run paired
  (`cache/overnight-20261212/kcheck-final.txt`).
- **The explainer was refreshed after #115** (2026-12-13, version
  1797138266-bf0f: 0.60741, the Elo margins, the curves, the layer tables,
  the band table with FAIR a hair below GOOD on the closing line, the market
  buckets, and a §04 paragraph on the grass contrast).
  **What it still carries that nobody re-measured**, for its next refresh:
  §06's trait examples (Cobolli +0.116 over 173 rows, Tien, Bublik, Shelton,
  Dellien, Bagnis) differ from `data/player_traits.json` (Cobolli 0.102 over
  188 now), and did before #115 — check whether the file stores the shrunk
  value before replacing them; §15's "Accuracy is 2.9 percentage points
  worse" (the 2026-12-12 m4 reads 1.5 points in 2025, 0.6519 against 0.6669,
  and 2.6 in 2024); the `blend.py` weights and "closes 2% of the gap", which
  the chain does not run; the paired k 1.25 figure (0.00015 at t 1.1, an
  earlier cache's); §11's layoff, cold-form and thin terms, from the
  2026-09-16 derivation; and the dated `matches_28d` history "(−0.019 to
  −0.039)", whose coldest bucket now reads −0.038. §07 calls age the widest
  curve by 0.055 against `matches_28d`'s 0.053, which a refit can flip; the
  stamp sets 80,652 main-tour matches beside 135k qualifying/Challenger rows
  with stats (195,539 in all), and §09 keeps the dated "105,000" on
  purpose; §18 says the public copy is a snapshot of the last refit and asks
  136 golden questions, true of the public site only after the push. The
  page shows the unpushed `overnight-20261212` numbers: if that branch is
  dropped or changed, bring the page back in line with main.
- **Scratch clones of the night can be deleted**:
  `/private/tmp/claude-501/s/192650824298/scratchpad/clones/` (refit-b,
  docs-pass, the per-group clones, and #115's grass115* and docs115),
  `/private/tmp/claude-501/s/192650824298/scratchpad/refit-b/`,
  `/private/tmp/claude-501/s/192650824298/scratchpad/work/grass115/` and
  `/private/tmp/claude-501/s/192650824298/scratchpad/work/grass115-verify/`
  (#115's caches, pairings and logs, 236 MB; what is worth keeping was
  copied to `cache/overnight-20261212/grass115/`), and the site rebuild's
  and the final check's scratch,
  `/private/tmp/claude-501/s/192650824298/scratchpad/site115/` and
  `/private/tmp/claude-501/s/192650824298/scratchpad/final115/`; the scratchpad is wiped after about
  three idle days anyway, and everything kept is in
  `cache/overnight-20261212/`.
- Resolved in the docs commit, listed so the reports' concerns can be
  traced: the stale acc-qc figures in `features.py`'s comment and in the
  curves note's template (now −0.00092 on 23,085, t 3.95), and the
  2026-12-10 notes in `fitted_params.json`.

**Older, still open:**

- **A group-stage price without a round is a guess at one boundary.** With no
  `--round` (the app's round control on auto), an event that has logged only
  group matches is taken to be in its group stage, so the first knockout
  match after it (a Tour Finals semi-final) prices without the group banked
  until a knockout match is logged. Pass the round.
- **`features.build` with `TENNIS_EXTRA=1` takes ~15 min; the default build
  is ~2 min.** The extra covariates (the rejected opponent-calibre set)
  rescan every per-player history for every match; they are off by default,
  so `tools/curves.py build` is now ~2 min. Turn them on only to re-measure
  a rejected candidate.
- **105 reconstructed rows of June–August 2026 are lost** (164 with
  stats), dropped by the 2026-10-17 refresh before `emit.merge_previous`
  existed; no copy on disk has them. Roland Garros went 118 → 72 rows.
  Recoverable only by re-scraping (tournament pages, or the archive if
  the mirror ever moves again) — Next steps item 1.
- **Roland Garros 2026: 2 of 127 rows carry serve stats** (since the
  2026-11-28 refresh; review #127). The source published them only in
  November, after most players' pages (about 20 rows) had moved past the
  event, so this is "not yet published" when the pages were read, as with
  the US Open (91 of its 127 rows with stats since the 2026-09-14 refresh),
  not absent at the source. The 2026-12-07 pages carry one player's serve
  line and the DR for 28 more matches, which only a one-sided
  reconstruction could use (#126). Davis Cup ties carry stats in most years
  (2016–18, 2021 and 2024 nearly all; none in 2014, 2015 and 2025). The
  in-event update has nothing to bank at an event without stats, and the
  price says so.
- **The confidence band's term below 1,500 service points is a floor, not
  a measurement.** The harness never scores a match where either player is
  under `MIN_PTS`, so there is no held-out evidence about those matches at
  all: the `unmeasured` term is +3 on the score — LOW on its own — by
  assumption, chosen to err in the only safe direction (it was +2, i.e.
  FAIR, until 2026-11-11), and it is the one part of the band that was
  not fitted. Above 1,500 points the service-point count does not sort
  the surprise (+0.0120 / −0.0016 / +0.0134) and no longer moves the band.
- **Pinnacle is gone from the 2026 odds file.** tennis-data.co.uk's
  `2026.xlsx` has a Pinnacle price (`PSW`/`PSL`) on **71 of 2,023** matches,
  against 2,534 of 2,644 in 2025 and 2,691 of 2,703 in 2024; the Betfair
  Exchange price (`BFEW`/`BFEL`) appears instead (from 2025-08-17: 651 in
  2025, **1,919** in 2026). Pinnacle thins from October 2025 and its last
  2026 price is on 2026-01-13 — Pinnacle closed its public API on 2025-07-23
  (its own API docs; football-data.co.uk, the sister site, says the same),
  which is the likely cause, though tennis-data does not say so. So M4
  cannot be run on Pinnacle for 2026: the 2026 benchmark has to be the
  exchange (or the bookmaker average). Today `m4.py`, `disagree.py` (and so
  `blend.py`) and `join.py` keep only rows with `psw`/`psl`;
  `load_odds.load_season` already carries the average (`avgw`/`avgl`) but not
  the exchange. The copy on disk ends 2026-08-29 (downloaded 2026-09-08; the
  site said "Data Updated: 22nd November 2026" on 2026-12-07). Every file
  carries **one price per bookmaker per match** — tennis-data's notes say the
  odds "generally represent the most recent before play starts", so in effect
  closing prices — with no opening line, no timestamp, no line movement, and
  main tour only (no Challengers or qualifying). Its terms are personal use
  only.
- **`sim` excludes the curves.** `price` and `sim` differ by the curve amount.
- **Sackmann's repos are deleted**; the mirror is frozen at 2026-05-25
  (`update.py` still tries it: a no-op); results after come from
  tennisabstract via `tools/ta/` (373/373 exact; 1,425 rows as of
  2026-12-12, refreshed weekly, and 4,176 qualifying/Challenger rows in
  `data/manual_qual_chall.csv`, merged the same way). A page only lists a player's recent
  matches, so the rebuild **merges** with the existing CSV — never run
  `refresh.py --fresh` without a reason and a backup.
- **Entry type is known only once a player has played at the event.**
  The reconstructed feed carries the draw prefix since 2026-09-14 (341 of
  969 rows with a code), so the `entry` curve applies from a player's second
  match at an event; for the first match the user says it (`--entry-a`, the
  prompt, the app), otherwise it is unknown and skipped, never guessed.
- **Licence** — CC BY-NC-SA 4.0. Personal, non-commercial use.

---

## Next steps

The second review's full list, with a status per finding, is
`docs/review-20261211.md`; every item below that came from it carries its
number. Most valuable first.

0. **Review, merge and push — the user's call.** Two local branches:
   `overnight-20261212` here (main f3a65ae plus the night's commits, the
   last of them #115 and its refit, a293532 and 65a6701, then the docs pass
   87fc9c9 and the final check eafe6c9) and
   `overnight-20261212` in `../Tennis-site` (the static site: one commit on
   origin/main, dfbc797, built on 2026-12-13 from eafe6c9, after #115; its
   golden hashes and the snippet are regenerated). **Its browser check has
   not run yet**: before the push, run it as below and expect 136 of 136,
   then let the site commit's message say so (it reads "Browser check:
   pending"). Look first at (a) the state paragraph at the top
   and the status table at the end of `docs/review-20261211.md`; (b) the measurement record,
   `cache/overnight-20261212/measure-final.md`, which has every number above
   with its log (its "#115 adopted" section first); (c) the changes that
   move prices most — the in-event
   posterior step (`price.event_shift`, `price.event_bank`), the
   qualifying/Challenger path (`load.qual_day`, `load(qual_chall=True)`,
   `features.qc_days`), the per-format `form_scale`
   (`price.format_scale`, `backtest.fit_scales`) and, on grass only, the
   grass contrast (`weights.SURFACE_POOL`; its caveats are in Known
   problems); then `git log main..overnight-20261212`, one
   squash commit per group, each naming its findings. Price a few names in
   the app (`python3 tennis.py app`) and on the site branch's page side by
   side, a thin clay specialist on grass among them. The band panel's "it
   sorts the same way" was reworded on
   2026-12-12, late (Known problems: resolved), and the site rebuilt and its
   hashes and snippet regenerated from that commit (all 136 hashes as before).
   The site's browser check of 6ad78e8, the build before #115, ran on
   2026-12-12 and passed (136 of 136 in 123 s, the page served from
   127.0.0.1); the rebuilds after #115 (f1cc081 from 87fc9c9, then dfbc797
   from eafe6c9, whose 136 answers are identical to f1cc081's) have not been
   checked in a browser. To repeat it after any rebuild: serve
   `../Tennis-site` on 127.0.0.1 (a temporary `site` entry in the tracked
   `.claude/launch.json`, `python3 -m http.server 8766`, restored after;
   `crypto.subtle` needs localhost, and the page fetches Pyodide 0.27.7
   from cdn.jsdelivr.net, so it needs the network), evaluate
   `cache/overnight-20261212/sitecheck.js` in the loaded page and poll
   `window.__sc` until `done === ok === 136`, `bad` empty and `err` null
   (114 questions took 122 s on 2026-12-10). If only the `/api/players`
   answers miss, look at `pts` and `edge` first: 4 golden floats sit within
   1e-4 of a 10th-digit rounding boundary, so a last-bit difference shows
   there before a model error would. After any rebuild, regenerate the
   hashes and the snippet (`golden_hashes.py`, `make_sitecheck.py` beside
   it; `sitecheck_selftest.py` re-checks the JS hashing against Python).
   The site commit's message names the commit it was built from (eafe6c9;
   a rebuild names its own) and says "Browser check: pending" until the
   check passes. Then merge both into
   their mains and push both; nothing
   was pushed overnight. After the push the same hashes (the regenerated
   ones) check the public URL; the 2026-12-10 hashes are obsolete (all 69
   questions asked both days changed).
1. **A networked refresh, then the weekly rhythm.** `python3 weather.py
   fetch` (`python3 update.py` fetches weather too), then put San Diego
   (2021–22), Marbella and Parma (2021) back in `venues.VENUES`, measure the
   density change paired on both halves, and run `sh tools/refit_chain.sh`.
   Every week after: `python3 update.py`, then the chain (rule 30);
   snapshot `data/manual_matches.csv` and `data/manual_qual_chall.csv`
   first and diff per event after. **Recover the 105 lost June–August rows**
   (Known problems) if a source turns up. 3 days is measured (−0.00023 at t
   +5.38 against 7) and one chain away if the feed ever supports it.
2. **Result-only matches (#123, #124, #128, with #126).** 17% of 2026 has a
   score and no serve stats. Impute serve points from the score into the
   ratings and the in-event bank (about −0.0009 nats in a 2026-like season,
   and about 75% of the in-event value at events without stats), add a
   scored set of result-only matches so the claim can be measured, and
   rebuild one-sided pages from the DR (#126, about 120 of 2026's rows).
3. **The Elo term after the curves (#108, #66, #12).** `z += λ(logit Elo −
   logit p_raw)` after the curves, λ ≈ 0.23 fitted on the residuals, worth
   −0.0007 to −0.0010; `elo_vs_model` applied once −0.00073 (t 2.49). Screen
   it on the week-clustered t, rolling folds and both halves; ship a
   per-player Elo state in `weights.json` built exactly like the cache's
   (K, supplement, same-day order, round-robin groups deferred) so the live
   term is the fitted one (rule 28); switch it off while the supplement
   trails the main feed by more than 14 days.
4. **Format calibration (#110's open half).** Best of five after the curves
   is −0.00340 against what shipped (t 2.74, but halves t 1.59 / 2.30; it
   was −0.00151 at t 1.78 before #115, which added most of the difference on
   grass), and best of three drifts (the test half wants `form_scale` 0.85–0.90 — the
   review's and the acc-form branch's figure, not re-measured on the final
   cache; start there). Test the
   iid / point-importance explanation on the unused Grand Slam
   point-by-point data (`data/sackmann/slam_pointbypoint`, 2011–2024) before
   another scalar.
5. **Validation that matches the claims.** Adopt on the week-clustered t,
   now printed beside the naive one; decide calibration on the train half,
   not the test half (`backtest.py`); re-sweep `carry_cap` with knobsweep's
   both-halves block, with #86 (the cap binds 3 high and 2 low); fit the
   band on the price after the curves and re-check it on the closing line
   (GOOD and FAIR tie, FAIR a hair below GOOD since #115); publish the
   market gap after the curves; start a
   frozen, timestamped forward price log at a git tag; re-test the
   three-stage serve with the own/age prior its stage fits never got (#67);
   re-run on the final cache the two figures that came from an earlier one
   (the `event_w` sweep and the entry curve's split — Known problems; the
   third, k 1.25 against 1, was re-run on 2026-12-12, late: −0.00014, t
   −1.1, k stays 1; after #115 the grid's edge is the same, x2.5 −0.00451
   against −0.00440).
6. **Totals, before buying totals odds** (#118, #119, and the first
   review's #9). Centre the density index and price indoor at the venue's
   conditioned air; measure the serve shift on points and games instead of
   reusing the moneyline `dens_w`. `tools/odds/totals_market.py` prices
   history from today's `weights.json` (worth 0.025–0.035 nats on the
   moneyline, more than the market deficit); the games table and the
   simulator always let A serve first and integrate form with 12 seed-0
   draws, so P(over) changes when the players are swapped; `BIAS` cannot be
   reproduced by `tools/totals.py`. An exact set-level DP over both first
   servers with `win_prob`'s 5×5 Gauss–Hermite rule, then re-measure the
   bias inside the walk.
7. **The candidates not adopted, as the data grows**: #114 (wins beyond
   points in place of `resid_prior`: failed one half) and #125
   (`resid_prior` from result-only matches: nothing). Re-measure when 2027
   is in.
8. **Engineering, from the night.** The bye in #14 (ask, or read the
   seeding); `backtest.py` and the walk tools loading the shipped history
   (#21); the rest of #40's static wording; #76's Davis Cup Finals stages
   as QF / SF / F; #90's deficit read from a file; #121's indoor at the
   venue's elevation; an event id that survives a `VENUES` edit; the live
   knockout at an all-round-robin event and the qualifier's Q rounds (the
   final review's two open halves), with the live Q2 price that drops Q1;
   the as-of fallback for direct entrants (351 of 4,468 opening-round rows);
   `m4.record`'s drop causes; `_gate_qc_table`'s round codes; Laver Cup and
   United Cup coded 'D' (the band panel's sorting claim, listed here before,
   was reworded on 2026-12-12, late);
   one list for the Q1–Q4 codes (`price._QUAL_ORDER`, `price.ROUND_CODES`
   and `load.qc_records`' order map keep their own beside
   `load.QUAL_ROUNDS` — order maps, not prefix tests, so the final review's
   fix left them).
9. **Where the gap lives.** Clay and grass carry 61–81% of the deficit to
   the closing line on the shipped price (hard courts are within
   ~0.004–0.010); report it by surface in every chain. A rolling per-player
   market-residual trait (logit close − logit model, prior event-days only;
   split-half reliability 0.75) measured −0.0005 on market-covered matches,
   significant in 2024 only (λ = 1, half-life 120 days, K 80; use the
   bookmaker average, Pinnacle is gone from 2026). A draw feed for a
   player's first match at an event is still the missing `entry` input.
10. **Re-base the market check for 2026 on the Betfair Exchange** (Known
    problems: Pinnacle is gone from the 2026 file). Download the current
    `2026.xlsx` (the copy on disk ends 2026-08-29), teach `load_odds` to read
    `BFEW`/`BFEL` beside `PSW`/`PSL`, measure exchange vs Pinnacle on the 568
    matches of 2025 that carry a usable price from both (651 carry the
    exchange price; 569 also have a Pinnacle cell, one of them 0/0), so the
    two benchmarks can be compared, then run `m4.py 2026` on the exchange.
    Half a day. (What `BFE` is exactly — back price or last traded, before or
    after commission — is not stated in the tennis notes; check before
    treating it as Pinnacle's equal.) The same files cannot answer "can the
    model beat the price you can actually bet": they hold closing prices
    only. That needs timestamped pre-match prices, opening and intermediate.
    Sources, checked 2026-12-07: **Betfair's historical exchange data**
    (historicdata.betfair.com; tennis from 2016; the Basic tier is free and
    carries the last traded price once a minute, enough to compare an early
    price with the close; finer tiers are paid and need an account) — about
    3–5 days to download, parse and join on date and names, no fee; **The
    Odds API** (snapshots from mid-2020, paid plans, Grand Slams / 1000s /
    500s only); OddsPortal has opening odds and moves on its match pages but
    its terms forbid scraping. Pinnacle's API is closed to the public. The
    2026-12-07 blend sets the expectation: given the closing line the model's
    weight is indistinguishable from zero, so any edge would have to come
    from prices set *before* the market settles — untested.
11. **Fit `news_w`** from `data/news_applied.jsonl` once a few hundred
    matches carry news.
12. **Engineering, from the review.** A failed refresh looks like a quiet
    week (`tools/ta/fetch.py` counts an expired page that failed to download
    as success; exit non-zero below 95% fresh); `merge_previous` keys on
    (date, round, names), so a corrected winner or relabelled round keeps both
    rows; Next Gen Finals (Fast4) and Laver Cup are priced as standard sets;
    a missing `fitted_params.json` silently falls back to old defaults, and
    `player_traits.json` is git-ignored, so a clean checkout prices without
    `resid_prior`; no automated tests (`cache/tennis-site-golden.json` is a
    ready oracle); the public site republishes all reconstructed rows under
    a CC BY-NC-SA label NOTICE says cannot apply to them; site builds record
    no commit hash.
13. **Or accept it as a study.** Beating an Elo that learns from the same
    results by 0.010 nats (t 7.9) before the curves, and a surface-blended
    Elo by 0.0039 (t 3.3, and t > 2 on both halves) before them and 0.0083
    (t 6.7) after, is a real result, and the honest one.

Deliberately *not* next: more scalar Tier-2 features, and re-measuring
anything with a tool that prices the single-number model —
`tools/pathsweep.py` is the yardstick now.

---

## Commands

```bash
python3 tennis.py                       # interactive prompt
python3 tennis.py app                   # browse it: type a name, Enter, twice (.claude/launch.json starts it for the preview pane)
python3 tennis.py price Sinner Alcaraz clay bo5 --at "US Open"
python3 tennis.py price A B --entry-a Q  # entry type is asked, never guessed (main, Q, WC, LL, PR, SE; also --entry-b)
python3 tennis.py sim Sinner Alcaraz clay bo5
python3 tennis.py news --prompt "Alcaraz"
python3 tennis.py gates                 # 9 gates, ~1 min
python3 tennis.py fit                   # weights.json, ~3 s
python3 tennis.py backtest              # the ladder + fitted_params (incl. test_matches, elo_log_loss, prior_mode, prior_age, prior_evidence, surface_pool, unrated_dc); a walk at 7 days is 634 refits on the refreshed archive, 389 s (633 before it, ~6.5 min contended)
python3 backtest.py --gate              # harness derivation == weights.json
python3 tools/pathsweep.py all          # flip each shipped layer, paired (445 s at 7 days)
python3 tools/pathsweep.py event_w 0 0.5 1 2 4
python3 tools/knobsweep.py run refit_days 3 && python3 tools/knobsweep.py compare refit_days   # one walk per value, paired on the intersection (cache in tools/_knobsweep/); compare prints BOTH halves (rule 32)
python3 tools/knobsweep.py run prior_mode own && python3 tools/knobsweep.py compare prior_mode   # the prior: own vs tour, two walks (~452 s each at 7 days), paired
TENNIS_PRIOR_MODE=own python3 tools/knobsweep.py run prior_weight 100 300 600   # a knob under another knob's override — check the override reaches the harness (rule 31)
TENNIS_PRIOR_AGE=2,0 python3 tennis.py price A B --date 2026-12-12   # the age ramp on the prior, as an override -- on a DATED price only: an undated price reads weights.json, which no override reaches (price.Book; only a running event's pre-event ratings, Book.before, are derived; the same holds for TENNIS_SURFACE_POOL and the rest of price.DERIVATION_ENV); (1,1) is prior_mode own only with TENNIS_PRIOR_EVIDENCE=0
TENNIS_PRIOR_MODE=age python3 tools/knobsweep.py run prior_age 1,1 1,0 2,0 2.5,0 && python3 tools/knobsweep.py compare prior_age   # the 2026-09-15 sweep: young,old — run (1,1) first with TENNIS_PRIOR_EVIDENCE=0, it must reproduce prior_mode own to 0.0 (rule 31)
python3 tools/knobsweep.py run surface_pool all Grass:Hard+Carpet,Clay:Hard+Carpet && python3 tools/knobsweep.py compare surface_pool   # #115, the 2026-12-12 sweep: what each surface's contrast is taken against; the shipped Grass:Hard+Carpet runs first, then all (the derivation before #115) and clay too (rejected, rule 32); three walks side by side took ~15 min on 2026-12-12
python3 tools/traitsweep.py             # TRAIT_K x TRAIT_MIN on the residual cache, paired, ~10 s a value, no walk (or explicit pairs: 40,15 80,15)
python3 tools/agehl.py run 1.0 1.0 0.7 0.85 && python3 tools/agehl.py compare
TENNIS_MIN_PTS=300 python3 tools/qcthin.py run none 1.0 && TENNIS_MIN_PTS=300 python3 tools/qcthin.py compare
python3 tools/curves.py build           # ~2 min (features.build; TENNIS_EXTRA=1 for ~15 min with the rejected covariates), then:
python3 tools/curves.py add <candidates>   # forward selection: each candidate alone onto the shipped set
python3 tools/curves.py reliability     # split-half reliability of the per-player traits (rule 17)
python3 tools/curves.py loo && python3 tools/curves.py write   # write also refreshes data/player_traits.json; --k= on both
python3 tools/curves.py elo             # elo_after_curves into fitted_params.json; `write` keeps it when no curve value moves (a note-only rewrite) and drops it, saying so, when one does -- then run this
python3 tools/curves.py antisym --logit   # the shipped six by default: matches_28d home age form_spw resid_prior entry
python3 confidence.py fit
python3 tools/odds/m4.py 2025           # vs the closing line; writes data/market_check.json for the app's model tab (also 2024)
python3 tools/odds/blend.py             # does the model add anything to the closing line? fit on one season, score the other (reads the disagree.py cache; rebuild it with disagree.py build)
python3 update.py                       # the weekly refresh (rule 30): mirror (dead, a no-op) + tennisabstract results incl. seeds and entry codes + weather; ends with VERIFY PASS
sh tools/refit_chain.sh /tmp/chain.log  # then the whole chain in order (~25 min at 7 days uncontended, ~1.5 h with other walks alongside); the log ends with ALL GATES PASS and == DONE
```

The weekly rhythm is `python3 update.py` then `sh tools/refit_chain.sh`.
After **any** model change the same chain, which runs `tennis.py fit`,
`backtest.py --gate`, `tennis.py backtest`, `tools/pathsweep.py all`,
`tools/curves.py build` (~2 min) / `loo` / `antisym` / `fit` / `write`,
`confidence.py fit`, `tools/odds/m4.py 2025` / `2024` (the app's model tab
reads its output) and `tennis.py gates`, in that order (`tools/curves.py
add` is separate: forward selection of a candidate curve). A constant that
was chosen rather than fitted goes through `tools/knobsweep.py run` /
`compare` first (one walk per value; ~7.5 minutes each at 7 days on the
refreshed archive) — and the value must win on **both** halves, not just
the test one (rule 32) — a constant of the correction layer through
`tools/traitsweep.py` (no walk). A change to the rating layer is also
measured **both ways**, before and after the curves, before it is claimed
(rule 33).

The explainer artifact is **Serve and Return**:
(an internal explainer page, link removed) —
refresh it to match the code at the end of every session.
