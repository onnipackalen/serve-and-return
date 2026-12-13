"""Write the reconstructed gap matches as Sackmann-schema CSVs: main-tour
matches to data/manual_matches.csv (main_emit), qualifying and Challenger
matches to data/manual_qual_chall.csv (main_emit_qc) -- load.MANUAL and
load.MANUAL_QC, which follow TENNIS_DATA.

    python3 tools/ta/emit.py              both emits, merged into the files
    python3 tools/ta/emit.py --migrate    the files on disk, in place: ids,
                                          nationality, RET, ranks (migrate)

Two tiers of row, and the counts are reported separately because they are
not the same thing:

  full     both players' rates recovered into exact counts -- these are what
           the ratings actually train on
  result   a genuine result with no serve stats (the source has not published
           them, or only one player's page was reachable).  load.py accepts
           these and excludes them from ratings by design.

Validation that does not depend on the fields used to reconstruct: Tennis
Abstract also publishes DR (dominance ratio), a function of BOTH players'
totals that was never fed to the solver.  If the reconstructed counts
reproduce the published DR, the two independently-solved sides agree.
"""
import csv, datetime as dt, hashlib, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build import (COLUMNS, CUT, QUAL_ROUNDS, is_minted, level_of, main,
                   minutes_of, observed_iocs, page_rows)
from recon import solve, best, games
from load import MANUAL, MANUAL_QC, incomplete

S = os.path.dirname(os.path.abspath(__file__))
# load.py's, so TENNIS_DATA moves them with the archive: until 2026-12-12
# these were fixed to the repository's data/, and with the archive elsewhere
# the rebuild wrote a file load() never read
OUT = MANUAL


def bp(s):
    m = re.match(r"^(\d+)\s*/\s*(\d+)$", (s or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else ("", "")


def counts(row):
    if not (row["ace_pct"] or "").strip():
        return None
    return best(solve(row["ace_pct"], row["df_pct"], row["first_in"],
                      row["first_pct"], row["second_pct"]), row["score"])


def dr_check(w, l, published):
    """Does the reconstruction reproduce TA's published dominance ratio?"""
    try:
        pub = float(published)
    except (TypeError, ValueError):
        return None
    w_sv, l_sv = w[0], l[0]
    w_won, l_won = w[4] + w[5], l[4] + l[5]
    if not (w_sv and l_sv):
        return None
    spl = (w_sv - w_won) / w_sv
    if spl == 0:
        return None
    return abs(round(((l_sv - l_won) / l_sv) / spl, 2) - pub) <= 0.02


BLANK = {c: "" for c in COLUMNS}


def event_id(date, tname, level):
    """The tourney_id of a reconstructed event: YYYY-TA (a tour event, its
    qualifying included -- the archive gives tour qualifying its event's id)
    or YYYY-TC (a Challenger), then twelve hex digits of md5 over the start
    date and features.event_key, the key a live price finds an event by.

    So one event is one id, as the live path sees one event: features.build
    and the walk group a player's matches by tourney_id, and a rename the
    venue table already knows ("Shanghai" -> "Shanghai Masters") keeps it.
    Until 2026-12-12 the id was four digits of a hash of the name alone (six
    for a Challenger), a tour event's in 9,000 slots a year: with 120-160
    event names a season two collide with P 0.55-0.76 (the archive's own
    names collide in 8 of 17 seasons, Madrid and the London Olympics in
    2012), and a collision merges two events' in-event runs in the walk and
    in features.build.  A name alone also split an event the site prints
    two ways ("Bogota (Los Lagartos) CH" and "Bogota Los Lagartos CH");
    two names event_key does not fold ("Chisinau CH" and "Chisinau Indoors
    CH") are joined first, by fold_events.  48 bits do not collide in
    practice, and tid_gate refuses a file where one does.
    md5, not hash(): Python randomises string hashing per process.
    """
    from features import event_key
    k = event_key(tname)
    h = hashlib.md5("|".join((date,) + tuple(k)).encode()).hexdigest()[:12]
    return f"{date[:4]}-{'TC' if level == 'C' else 'TA'}{h}"


def unfinished(score, best_of):
    """A score that stops before the match did, with no marker to say so.

    tennisabstract prints some retirements as the bare score -- five
    Wimbledon 2026 rows end mid-match ("6-3 4-0", "4-6 3-6 6-2 3-0") -- and
    load.py reads a score with no marker as a completed match.  Unfinished
    when the last set is short of six games after a set that reached six (a
    short set alone is a Fast4 format, and a [10-8] match tie-break is a
    finished set), or when neither player has the sets best_of needs.  A
    score whose LOSER has them is a source error, not a retirement, and is
    left alone (one Davis Cup rubber, "3-6 6-4 [8-10]", on both pages).
    """
    if not score or incomplete(score):
        return False
    try:
        need = int(best_of) // 2 + 1
    except (TypeError, ValueError):
        return False
    won = lost = 0
    regular, last = False, None
    for tok in score.split():
        m = re.match(r"^(\[?)(\d+)-(\d+)", tok)
        if not m:
            continue
        a, b = int(m.group(2)), int(m.group(3))
        won += a > b
        lost += b > a
        if not m.group(1):
            regular |= max(a, b) >= 6
        last = (m.group(1), a, b)
    if last is None:
        return False
    short = not last[0] and max(last[1], last[2]) < 6 and regular
    return short or (won < need and lost < need)


def row_for(date, tname, rnd, wname, lname, wrow, lrow, ids, wc, lc):
    """One CSV row.  `wrow` is the winner's page row and its rk / vrk the
    winner's and loser's ranks (reconstruct orients a one-page match)."""
    lev, bo = level_of(tname)
    g = games(wrow["score"]) or 0
    wg, lg = ((g + 1) // 2, g // 2) if g else ("", "")
    r = dict(BLANK)
    r.update({
        "tourney_id": event_id(date, tname, lev),
        "tourney_name": tname,
        "surface": wrow["surface"] or "Unknown",
        "tourney_level": lev, "tourney_date": date,
        "winner_id": ids.get(wname, ""), "winner_name": wname,
        "loser_id": ids.get(lname, ""), "loser_name": lname,
        "score": wrow["score"], "best_of": bo, "round": rnd,
        "minutes": minutes_of(wrow["time"]),
        "winner_rank": wrow["rk"], "loser_rank": wrow["vrk"],
    })
    if wc and lc:
        wbs, wbf = bp(wrow["bpsvd"])
        lbs, lbf = bp(lrow["bpsvd"])
        r.update({
            "w_ace": wc[1], "w_df": wc[2], "w_svpt": wc[0], "w_1stIn": wc[3],
            "w_1stWon": wc[4], "w_2ndWon": wc[5], "w_SvGms": wg,
            "w_bpSaved": wbs, "w_bpFaced": wbf,
            "l_ace": lc[1], "l_df": lc[2], "l_svpt": lc[0], "l_1stIn": lc[3],
            "l_1stWon": lc[4], "l_2ndWon": lc[5], "l_SvGms": lg,
            "l_bpSaved": lbs, "l_bpFaced": lbf})
    return r


def _key(r):
    # one player cannot play two events in one week, so the event name is
    # not needed -- and it must not be, because the site renames events
    # after the fact ("Shanghai" became "Shanghai Masters" in 2026-11)
    return (r["tourney_date"], r["round"], r["winner_name"], r["loser_name"])


def _rubber(r):
    """A Davis Cup rubber without its date or round (load._rubber): the
    site printed the 2026 Finals week as one "Davis Cup Finals" on
    2026-11-24, where its 2025 pages and the archive date each tie by its
    own day and name it by its round, so a re-label moves the date _key
    needs.  Two players meet once in a tie."""
    return (r["winner_name"], r["loser_name"],
            re.sub(r"\s+RET$", "", r["score"].strip()))


def _days_apart(a, b):
    d = lambda s: dt.date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    return abs((d(a) - d(b)).days)


def recanon(rows, names):
    """Every row's two players through build.Names: the archive's spelling
    and id.  Applied to the rows kept from the previous file too, so a
    player's id never depends on which build first saw them."""
    for r in rows:
        for who in ("winner", "loser"):
            n, i = names.canon(r[f"{who}_name"])
            r[f"{who}_name"], r[f"{who}_id"] = n, i
    return rows


def id_gate(rows):
    """No id carries two names, no name two ids.  Returns the problems."""
    by_id, by_name = {}, {}
    for r in rows:
        for who in ("winner", "loser"):
            i, n = r[f"{who}_id"], r[f"{who}_name"]
            by_id.setdefault(i, set()).add(n)
            by_name.setdefault(n, set()).add(i)
    return ([f"id {i}: {sorted(v)}" for i, v in by_id.items() if len(v) > 1]
            + [f"{n}: ids {sorted(v)}" for n, v in by_name.items() if len(v) > 1])


def _entries(rows, event):
    """load.player_day_splits' entries for CSV rows, an event being
    event(row); Davis Cup (level D) left out."""
    for r in rows:
        if r["tourney_level"] != "D":
            e = event(r)
            yield r["tourney_date"], r["winner_name"], e, r["round"]
            yield r["tourney_date"], r["loser_name"], e, r["round"]


def tid_gate(rows):
    """The problems with the rows' tourney ids, write_checked refusing any:
      - one id over two events (start date, features.event_key, Challenger
        or not): a collision of event_id's 48 bits;
      - one player in the main draws of two events that start the same
        day (load.player_day_splits): one event under two ids.
    finish() gives every row event_id, so an event cannot have two ids by
    its key; the second check is the one that sees an event the pages
    print under two names the key does not fold.  fold_events joins those
    first, so what is left is a pair it must not join -- a Challenger and
    a tour event, say -- or a fault in it.  As first written (2026-12-12)
    this checked only the key, so it could not fail, and the Chisinau
    split (fold_events) went to disk."""
    from features import event_key
    from load import player_day_splits
    by_tid = {}
    for r in rows:
        e = (r["tourney_date"], event_key(r["tourney_name"]),
             r["tourney_level"] == "C")
        by_tid.setdefault(r["tourney_id"], set()).add(e)
    name = {r["tourney_id"]: r["tourney_name"] for r in rows}
    split = player_day_splits(_entries(rows, lambda r: r["tourney_id"]))
    return ([f"tourney_id {t}: {sorted(v)}" for t, v in by_tid.items()
             if len(v) > 1]
            + [f"{p} in two events of {d}: "
               + ", ".join(f"{t} {name[t]}" for t in sorted(v))
               for (d, p), v in sorted(split.items())])


def fold_events(rows):
    """One event the pages print under two names, under one name.

    The pages do not agree on an event's name -- Daniel Rincon's printed
    "Chisinau CH" for the event every other page printed as "Chisinau
    Indoors CH" (2026-11-30) -- and where features.event_key does not fold
    the two, event_id gave the event two ids: Blancaneaux beat Rincon in
    the quarter-final under one and lost the semi-final under the other.
    A player is in one event's draw a week (load.player_day_splits, which
    leaves qualifying out), so two names of one start date and one kind --
    both Challengers, or neither -- with a player in both main draws are
    one event.  Every row of it takes the name most of them carry (then the
    longer, then the later alphabetically).  Returns how many rows it
    renamed."""
    from load import player_day_splits
    ev = lambda r: (r["tourney_date"], r["tourney_name"],
                    r["tourney_level"] == "C")
    up = {}

    def root(x):
        while up.get(x, x) != x:
            x = up[x]
        return x
    for _k, evs in player_day_splits(_entries(rows, ev)).items():
        for ch in (False, True):            # never a Challenger and a tour event
            same = sorted(e for e in evs if e[2] == ch)
            for e in same[1:]:
                a, b = root(e), root(same[0])
                if a != b:
                    up[a] = b
    if not up:
        return 0
    size = {}
    for r in rows:
        size[ev(r)] = size.get(ev(r), 0) + 1
    groups = {}
    for e in set(up) | set(up.values()):
        groups.setdefault(root(e), []).append(e)
    to = {}
    for members in groups.values():
        best = max(members, key=lambda e: (size.get(e, 0), len(e[1]), e[1]))
        to.update({e: best[1] for e in members if e != best})
    n = 0
    for r in rows:
        nm = to.get(ev(r))
        if nm:
            r["tourney_name"] = nm
            n += 1
    return n


def finish(rows, iocs):
    """What every row of either file gets after the merge, the rows kept
    from earlier builds included, so a file never mixes two conventions:
      - one name for an event the pages print under two (fold_events)
      - tourney_id from event_id (re-keys rows written under an older id)
      - a blank nationality from the [CTY] tags (build.observed_iocs)
      - " RET" after a score that stops before the match did (unfinished)
      - the two ranks of a row written swapped before 2026-12-12
        (orient_ranks): a row that has scrolled off the pages since is
        never rebuilt, so only this reaches it
    Idempotent: a second pass changes nothing.  Returns how many rows it
    renamed, scores it marked RET, nationalities it filled and rank pairs
    it swapped."""
    folded = fold_events(rows)
    ret = ioc = 0
    for r in rows:
        r["tourney_id"] = event_id(r["tourney_date"], r["tourney_name"],
                                   r["tourney_level"])
        for who in ("winner", "loser"):
            if not r[f"{who}_ioc"] and iocs.get(r[f"{who}_name"]):
                r[f"{who}_ioc"] = iocs[r[f"{who}_name"]]
                ioc += 1
        if unfinished(r["score"], r["best_of"]):
            r["score"] = r["score"].rstrip() + " RET"
            ret += 1
    return folded, ret, ioc, orient_ranks(rows)


def write_checked(rows, path, names):
    """Gate the rows, then write them to `path` through a temporary file.
    Writes nothing when a player id or a tourney id is inconsistent, or
    when most players are minted -- the archive's names did not load, and
    every id would be new."""
    bad = id_gate(rows)
    if bad:
        # one person under two ids splits their rating; two under one id
        # merges two careers into a phantom -- write nothing either way
        sys.exit("player ids are inconsistent, nothing written:\n  "
                 + "\n  ".join(bad[:20]))
    bad = tid_gate(rows)
    if bad:
        # one event under two ids is two events to the walk and the
        # features; two under one id is one
        sys.exit("tourney ids are inconsistent, nothing written:\n  "
                 + "\n  ".join(bad[:20]))
    everyone = {r[f"{w}_name"] for r in rows for w in ("winner", "loser")}
    minted, _listed = minted_report(rows, names)
    if everyone and len(minted) > len(everyone) / 2:
        sys.exit(f"{len(minted)} of {len(everyone)} players would get a "
                 f"minted id -- the archive's names did not load (is "
                 f"TENNIS_DATA right?).  Nothing written to {path}.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def minted_report(rows, names):
    """(players with a minted id, those of them the archive's player file
    also lists).  The second should be empty: Names only mints a listed name
    when its ids tie on activity, and such a player is printed as a warning,
    since the id will split from the real one once the archive moves."""
    minted = sorted({r[f"{w}_name"] for r in rows for w in ("winner", "loser")
                     if is_minted(r[f"{w}_id"])})
    return minted, [f"{n} (atp_players.csv: {sorted(names.candidates(n))})"
                    for n in minted if names.candidates(n)]


def merge_previous(rows, path, names=None):
    """Union of this build and the file already on disk.

    A player page lists only that player's recent matches, so a rebuild
    from freshly fetched pages silently loses everything that has scrolled
    off them: on 2026-11-11 a plain rebuild dropped 214 June-August rows
    and the serve stats of 205 more (Wimbledon 62 rows with stats -> 22).
    So nothing already reconstructed is thrown away:
      - a row the pages no longer show is kept as it was
      - a row both have keeps whichever version carries serve stats, the
        new one when both do (the newest reconstruction wins)
      - an event the site has renamed takes its new name and id
      - a Davis Cup rubber the site has re-dated (same players and score
        within two weeks, _rubber) takes its new date, round and name
      - blank seed / entry codes are filled from the other version
    Start from an empty file (refresh.py --fresh) to rebuild from the pages
    alone, e.g. after changing the reconstruction itself.
    """
    has = lambda r: r["w_svpt"] != ""
    old = list(csv.DictReader(open(path, encoding="utf-8")))
    if names is not None:
        recanon(old, names)

    # this build can list one match twice under two names; keep the one
    # with stats, else the one under the name the rest of the event uses
    size = {}
    for r in rows:
        e = (r["tourney_date"], r["tourney_name"])
        size[e] = size.get(e, 0) + 1
    rank = lambda r: (has(r), size[(r["tourney_date"], r["tourney_name"])])
    by = {}
    for r in rows:
        k = _key(r)
        if k not in by or rank(r) > rank(by[k]):
            by[k] = r

    # renames, learned from matches present under both names
    rename, ident = {}, {}
    for r in by.values():
        ident[(r["tourney_date"], r["tourney_name"])] = r["tourney_id"]
    for o in old:
        n = by.get(_key(o))
        if n and n["tourney_name"] != o["tourney_name"]:
            rename[(o["tourney_date"], o["tourney_name"])] = n["tourney_name"]

    rubbers = {}
    for r in by.values():
        if r["tourney_level"] == "D":
            rubbers.setdefault(_rubber(r), []).append(r)

    kept = restored = 0
    for o in old:
        o = {c: o.get(c, "") for c in COLUMNS}
        nm = rename.get((o["tourney_date"], o["tourney_name"]))
        if nm:
            o["tourney_name"] = nm
            o["tourney_id"] = ident.get((o["tourney_date"], nm), o["tourney_id"])
        k = _key(o)
        n = by.get(k)
        if n is None and o["tourney_level"] == "D":
            n = next((r for r in rubbers.get(_rubber(o), ())
                      if _days_apart(r["tourney_date"], o["tourney_date"]) <= 14),
                     None)
            if n is not None:           # re-dated: the new labelling wins
                k = _key(n)
                o["tourney_date"], o["round"] = n["tourney_date"], n["round"]
        if n is None:
            by[k] = o
            kept += 1
            continue
        better, other = (o, n) if (has(o) and not has(n)) else (n, o)
        if better is o:
            restored += 1
            o["tourney_name"], o["tourney_id"] = n["tourney_name"], n["tourney_id"]
        for c in ("winner_seed", "winner_entry", "loser_seed", "loser_entry"):
            if not better[c]:
                better[c] = other[c]
        by[k] = better
    return list(by.values()), kept, restored


def reconstruct(by_player):
    """(winner, loser, winner's row, loser's row, counts w, counts l, DR
    disagreed) for one match from its players' page rows, or None when the
    two pages disagree on who won.  Counts are None unless both pages are
    there and reproduce the published dominance ratio.  The winner's row's
    rk / vrk are the winner's and the loser's ranks, either way."""
    winners = [n for n, v in by_player.items() if v["won"]]
    if len(by_player) == 2:
        if len(winners) != 1:
            return None
        wname = winners[0]
        lname = [n for n in by_player if n != wname][0]
        wrow, lrow = by_player[wname]["row"], by_player[lname]["row"]
    else:
        # only one page reachable: still a real result, just no stats
        (only, v), = by_player.items()
        wname, lname = (only, v["opp"]) if v["won"] else (v["opp"], only)
        wrow = lrow = v["row"]
        if not v["won"]:
            # a page's rk is its OWN player's rank: here the loser's.
            # Until 2026-12-12 a match seen only on the loser's page was
            # written with the two ranks swapped ("Juan Manuel Cerundolo 1
            # d. Jannik Sinner 56"): 75 of the 318 stats-less main-tour
            # rows and 788 of the 2,373 qualifying/Challenger ones
            wrow = dict(wrow, rk=wrow["vrk"], vrk=wrow["rk"])

    wc = lc = None
    bad = False
    if len(by_player) == 2:
        wc, lc = counts(wrow), counts(lrow)
        if wc and lc and dr_check(wc, lc, wrow["dr"]) is False:
            bad = True
            wc = lc = None              # sides disagree; keep the result only
    return wname, lname, wrow, lrow, wc, lc, bad


def entry_codes(r, by_player, wname, lname):
    """How each player got into the draw: their own page's prefix first,
    else what the other side's page printed about them."""
    for who, name in (("winner", wname), ("loser", lname)):
        for k in ("seed", "entry"):
            own = by_player.get(name, {}).get(k, "")
            seen = next((v.get("opp_" + k, "") for n, v in by_player.items()
                         if n != name and v.get("opp") == name), "")
            r[f"{who}_{k}"] = own or seen
    return r


def all_iocs(names):
    """observed_iocs over the raw-row ledger and today's pages."""
    import ledger
    return observed_iocs(ledger.read() + page_rows(), names)


def main_emit(keep=True):
    sides, ids, _stats = main()
    names = _stats["names"]
    rows = []
    full = result_only = dr_bad = 0

    for (date, tname, rnd, _pair), by_player in sorted(sides.items()):
        rec = reconstruct(by_player)
        if rec is None:
            continue
        wname, lname, wrow, lrow, wc, lc, bad = rec
        dr_bad += bad
        if wc and lc:
            full += 1
        else:
            result_only += 1
        r = row_for(date, tname, rnd, wname, lname, wrow, lrow, ids, wc, lc)
        rows.append(entry_codes(r, by_player, wname, lname))

    kept = restored = 0
    if keep and os.path.exists(OUT):
        rows, kept, restored = merge_previous(rows, OUT, names)
        full = sum(1 for r in rows if r["w_svpt"] != "")
        result_only = len(rows) - full

    folded, marked, _filled, swapped = finish(rows, all_iocs(names))
    rows.sort(key=lambda r: (r["tourney_date"], r["tourney_name"], r["round"]))
    write_checked(rows, OUT, names)

    print(f"\nwrote {len(rows)} matches to {OUT}")
    if keep:
        print(f"  kept from the previous file, gone from the pages now : {kept}")
        print(f"  serve stats kept from the previous file              : {restored}")
    print(f"  with full serve stats (train the ratings) : {full}")
    print(f"  result only (source has no stats yet)     : {result_only}")
    print(f"  dropped stats on DR disagreement          : {dr_bad}")
    print(f"  score stops mid-match, marked RET         : {marked}")
    print(f"  renamed: event printed under two names    : {folded}")
    print(f"  ranks swapped back (written swapped)      : {swapped}")
    print(f"  player-slots with no nationality          : "
          f"{sum(1 for r in rows for w in ('winner', 'loser') if not r[w + '_ioc'])}")
    minted, listed = minted_report(rows, names)
    print(f"  players with a minted id                  : {len(minted)}")
    for w in listed:
        print(f"  ! minted, but the archive's player file has: {w}")
    ev = {}
    for r in rows:
        k = (r["tourney_date"], r["tourney_name"])
        ev.setdefault(k, [0, 0])
        ev[k][0] += 1
        ev[k][1] += 1 if r["w_svpt"] != "" else 0
    print(f"\n  {'event':<38} {'matches':>8} {'with stats':>11}")
    for k in sorted(ev):
        n, s = ev[k]
        print(f"    {k[0]}  {k[1]:<26} {n:5} {s:10}")
    return rows


# ------------------------------------------- qualifying and Challengers

OUT_QC = MANUAL_QC


def archive_qc(y0):
    """(date, round, {winner id, loser id}) -> has stats, for every match
    the archive's own qualifying/Challenger files hold from season y0 on."""
    import glob
    from build import SACK
    out = {}
    for p in sorted(glob.glob(os.path.join(
            SACK, "atp_matches_qual_chall_[0-9][0-9][0-9][0-9].csv"))):
        if int(os.path.basename(p)[-8:-4]) < y0:
            continue
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                k = (r["tourney_date"], r["round"],
                     frozenset((r["winner_id"], r["loser_id"])))
                st = all((r[c] or "0").strip() not in ("", "0")
                         for c in ("w_svpt", "l_svpt"))
                out[k] = out.get(k, False) or st
    return out


def main_emit_qc(keep=True):
    """Qualifying and Challenger matches past the archive, into
    data/manual_qual_chall.csv -- load(qual_chall=True) merges it the way
    load() merges manual_matches.csv, and the ratings are fitted on it
    (load.qc_records).

    The archive's own qualifying/Challenger file stops at 2026-06-01, and
    until 2026-12-12 nothing replaced it: players at 1,500+ rated points fell
    from 452 to 274 in a year (replayed a year earlier, six to ten months of
    it cost 0.005-0.02 nats).  The rows come from
    the raw-row ledger (ledger.py), not today's pages, so a match whose rows
    scrolled off a page since an earlier refresh is still here.  Chosen
    positively by build.qc_level (a Challenger, or qualifying at a tour
    event), after the same cut as main_emit; a match the archive already
    holds is left to the archive, unless only this one has serve stats.
    Merged into the file on disk, never regenerated (rule 34).
    """
    import ledger
    from build import Names, previous_names, qc_sides
    names = Names(seed=previous_names() + previous_names(OUT_QC))
    sides, ids, n = qc_sides(ledger.read(), names)
    arch = archive_qc(int(CUT[:4]))
    rows = []
    dup = upgraded = dr_bad = 0
    for (date, rnd, pair), by_player in sorted(
            sides.items(), key=lambda kv: (kv[0][0], kv[0][1], sorted(kv[0][2]))):
        rec = reconstruct(by_player)
        if rec is None:
            continue
        wname, lname, wrow, lrow, wc, lc, bad = rec
        dr_bad += bad
        k = (date, rnd, frozenset((ids[wname], ids[lname])))
        if k in arch:
            if arch[k] or not (wc and lc):
                dup += 1
                continue
            upgraded += 1            # load() keeps the row that has stats
        # the event's name and level as the newest page prints them
        side = max(by_player.values(), key=lambda v: v["row"]["last_seen"])
        tname, (lev, bo) = side["row"]["tourney"], side["level"]
        r = row_for(date, tname, rnd, wname, lname, wrow, lrow, ids, wc, lc)
        # tour qualifying shares its event's id, as in the archive and as
        # that event's main-draw rows in manual_matches.csv carry it
        r.update({"tourney_level": lev, "best_of": bo,
                  "tourney_id": event_id(date, tname, lev)})
        rows.append(entry_codes(r, by_player, wname, lname))

    kept = restored = 0
    if keep and os.path.exists(OUT_QC):
        rows, kept, restored = merge_previous(rows, OUT_QC, names)
    folded, marked, _filled, swapped = finish(rows, all_iocs(names))
    rows.sort(key=lambda r: (r["tourney_date"], r["tourney_name"], r["round"]))
    write_checked(rows, OUT_QC, names)

    full = sum(1 for r in rows if r["w_svpt"] != "")
    print(f"\nwrote {len(rows)} qualifying/Challenger matches to {OUT_QC}")
    if keep:
        print(f"  kept from the previous file, gone from the ledger : {kept}")
        print(f"  serve stats kept from the previous file           : {restored}")
    print(f"  with full serve stats (join the ratings) : {full}")
    print(f"  result only                              : {len(rows) - full}")
    print(f"  already in the archive, left to it       : {dup}")
    print(f"  in the archive without stats, added      : {upgraded}")
    print(f"  dropped stats on DR disagreement         : {dr_bad}")
    print(f"  score stops mid-match, marked RET        : {marked}")
    print(f"  renamed: event printed under two names   : {folded}")
    print(f"  ranks swapped back (written swapped)     : {swapped}")
    print(f"  player-slots with no nationality         : "
          f"{sum(1 for r in rows for w in ('winner', 'loser') if not r[w + '_ioc'])}")
    minted, listed = minted_report(rows, names)
    print(f"  players with a minted id                 : {len(minted)}")
    for w in listed:
        print(f"  ! minted, but the archive's player file has: {w}")
    by = {}
    for r in rows:
        # QUAL_ROUNDS, not a "Q" prefix: a Challenger QF is main draw
        kind = ("C" if r["tourney_level"] == "C" else "T") + \
            ("Q" if r["round"] in QUAL_ROUNDS else "")
        e = by.setdefault(r["tourney_date"][:6], {})
        c = e.setdefault(kind, [0, 0])
        c[0] += 1
        c[1] += r["w_svpt"] != ""
    print(f"\n  {'month':<8} {'Challenger':>16} {'CH qualifying':>16} "
          f"{'tour qualifying':>16}   (matches / with stats)")
    for m in sorted(by):
        cells = [by[m].get(k, [0, 0]) for k in ("C", "CQ", "TQ")]
        print(f"  {m:<8} " + " ".join(f"{a:>9} / {b:<4}" for a, b in cells))
    return rows


def orient_ranks(rows):
    """Swap back the ranks of rows written before the one-page fix
    (reconstruct): a stats-less row whose winner_rank is the loser's rank at
    the event, or whose loser_rank is the winner's, by the rows that carry
    serve stats -- two pages each, so oriented.  Rows on today's pages are
    rewritten by the next emit anyway; this reaches the ones that scrolled
    off, and runs in every emit (finish), so a file from before the fix
    needs no --migrate first.  A correctly oriented row is never swapped,
    so a second pass swaps none.  Returns how many it swapped."""
    rank = {}
    for r in rows:
        if r["w_svpt"] != "":
            e = (r["tourney_date"], r["tourney_name"])
            for who in ("winner", "loser"):
                if r[f"{who}_rank"]:
                    rank[(e, r[f"{who}_name"])] = r[f"{who}_rank"]
    swapped = 0
    for r in rows:
        if r["w_svpt"] != "" or r["winner_rank"] == r["loser_rank"]:
            continue
        e = (r["tourney_date"], r["tourney_name"])
        tw, tl = rank.get((e, r["winner_name"])), rank.get((e, r["loser_name"]))
        right = (tw and r["winner_rank"] == tw) or (tl and r["loser_rank"] == tl)
        wrong = (tl and r["winner_rank"] == tl) or (tw and r["loser_rank"] == tw)
        if wrong and not right:
            r["winner_rank"], r["loser_rank"] = r["loser_rank"], r["winner_rank"]
            swapped += 1
    return swapped


def migrate():
    """Bring both files on disk to this file's conventions, in place, and
    nothing else: finish() on every row (one name per event, the
    2026-12-12 tourney ids, the nationalities, the RET markers, the ranks).
    A copy of each file goes to cache/before-migrate-<today>/ first.  Every
    emit (`refresh.py`, `--rebuild-only` included) applies the same
    finish() to every row it writes, so a refresh needs no migrate first;
    this is for a file that should not be rebuilt, or a check that the two
    agree."""
    import datetime as dt
    import shutil
    from build import Names, previous_names
    root = os.path.dirname(os.path.dirname(S))
    bak = os.path.join(root, "cache", "before-migrate-"
                       + dt.date.today().strftime("%Y%m%d"))
    os.makedirs(bak, exist_ok=True)
    names = Names(seed=previous_names() + previous_names(OUT_QC))
    iocs = all_iocs(names)
    for path in (OUT, OUT_QC):
        if not os.path.exists(path):
            continue
        keep = os.path.join(bak, os.path.basename(path))
        if not os.path.exists(keep):           # the first copy is the original
            shutil.copy2(path, keep)
        with open(path, newline="", encoding="utf-8") as fh:
            rows = [{c: r.get(c, "") for c in COLUMNS}
                    for r in csv.DictReader(fh)]
        before = [dict(r) for r in rows]
        _folded, _marked, _filled, swapped = finish(rows, iocs)
        write_checked(rows, path, names)
        diff = {c: sum(1 for a, b in zip(before, rows) if a[c] != b[c])
                for c in COLUMNS}
        print(f"{path}: {len(rows)} rows (backup {keep})")
        for c, k in diff.items():
            if k:
                print(f"  {c:<14} changed on {k} rows")
        print(f"  ranks swapped back: {swapped}")


if __name__ == "__main__":
    from load import stranded_message
    left = stranded_message("tools/ta/emit.py", fresh="run "
                            "tools/ta/refresh.py --rebuild-only --fresh")
    if left:
        # no previous file beside the moved archive: an emit would write
        # one from today's pages alone, every kept row lost (exit 1)
        sys.exit(left)
    if "--migrate" in sys.argv[1:]:
        migrate()
    else:
        main_emit()
        main_emit_qc()
