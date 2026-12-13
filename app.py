#!/usr/bin/env python3
"""
The tool with a face on it.   python3 tennis.py app

Everything here already existed at the command line.  What did not exist was
a way to *look around*: to see who the model rates highly before deciding
whose price to ask for, to check that a name resolved to the player you
meant, or to compare a player's clay rating with their hard-court rating
without running three commands and holding the numbers in your head.

    python3 app.py                  serve on 127.0.0.1:8765 and open a browser
    python3 app.py --port 9000      somewhere else
    python3 app.py --no-open        just serve

Design rules, all of them consequences of what this project has already
learned:

  * **It computes nothing of its own.**  Every number on the page comes from
    price.py, weights.py, features.py, confidence.py or fastgames.py.  A
    second implementation of the pricing arithmetic is a second thing that
    can be wrong, and the two would drift silently -- which is exactly how
    the calibration writeback bug survived two sessions.
  * **The canonical CLI text ships with every answer.**  Each price and each
    simulation carries the *actual* output of `price.report` / `simulate.report`
    in a panel you can open.  If the pretty layout ever disagrees with the
    tool, you can see it disagree.
  * **Standard library only.**  The project depends on numpy because the
    model needs it.  A web framework would be a dependency the model does
    not need, for a viewer that runs on one machine.
  * **Localhost only.**  The data is CC BY-NC-SA 4.0: personal, non-commercial.
    Binding to 0.0.0.0 would be republishing it.  And only to itself: a
    request whose Host is not this server's own address is refused (DNS
    rebinding), and the two writes -- POST /api/news, which stores a report,
    and POST /api/record, which adds a price that used one to the news log
    -- must come from this page: same origin, JSON, and the per-run token
    the page is served with, or any website open in the same browser could
    store a report that blocks a player or moves a price.  A GET writes
    nothing.

The state is loaded once into the process, so every request after the first
is instant.  The one slow derivation -- features.build, nine seconds over
64,000 player-match rows -- runs in a background thread, and the endpoints
that need it say "not ready yet" rather than blocking the page.
"""

import argparse
import collections
import datetime as dt
import io
import json
import math
import os
import secrets
import sys
import threading
import traceback
import webbrowser
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote

HERE = os.path.dirname(os.path.abspath(__file__)) or "."
WEB = os.path.join(HERE, "web")
sys.path.insert(0, HERE)

import price as P                                              # noqa: E402
import players as PL                                           # noqa: E402
import features as F                                           # noqa: E402
import venues as V                                             # noqa: E402
from fastmatch import win_prob                                 # noqa: E402


# --------------------------------------------------------------- the state

class State:
    """Everything the pages read, loaded once.

    Threading matters here.  The handler is threaded so a slow simulation
    cannot block someone else's page load, and the model modules cache into
    module globals on first use (fastmatch's grid, fastgames' table,
    features' match log).  Those caches are warmed here, on one thread,
    before the server accepts anything -- lazily racing two threads into
    `_load()` is the kind of bug that shows up once a month and never
    reproduces.  Two slow ones are built in the background instead, each
    once: features.build, which only the player page reads, and the
    pre-event ratings of every running event (Book.before), which a price
    there that arrives first waits for under price._DERIVE_LOCK.
    """

    def __init__(self, verbose=True):
        say = (lambda s: print(s, file=sys.stderr)) if verbose else (lambda s: None)
        from load import require_data
        require_data("the app")
        say("loading weights ...")
        self.book = P.Book()
        if not self.book.names:
            raise SystemExit(
                "the model rates zero players, so the app would serve an empty\n"
                "page that looks like a working one. Run `python3 tennis.py fit`\n"
                "first; if that also fails, the match archive is missing (NOTICE).")
        say(f"  {len(self.book.names):,} players, as of {P.asof_date(self.book)}")
        say("loading match log ...")
        self.matches = F.match_log()
        say(f"  {len(self.matches):,} matches")

        # warm the lazily-built caches on this thread
        win_prob(0.65, 0.65, 3)
        F.qc_days()        # qualifying/Challenger days: matches_28d, layoff
        try:
            import fastgames as FG
            FG.distribution(0.65, 0.65, 3)
        except Exception:                                      # noqa: BLE001
            pass

        self.staleness = P.staleness(self.book)
        self.supp_staleness = P.supplement_staleness(self.book)
        self.roster = self._roster()
        say(f"  {len(self.roster):,} players with a rating")
        self.events = self._events()
        self.venue_list = self._venue_list()

        # 9s over 64k rows, and only the player page needs it
        self.feats = None
        self.feats_error = None
        threading.Thread(target=self._build_feats, daemon=True).start()
        # every price at a running event is priced from the ratings before
        # it began (price.Book.before), a derivation of ~5 s the first time
        # after a refit.  Until 2026-12-12 the first price there paid it,
        # holding the derivation lock; tools/build_site.py ships the same
        threading.Thread(target=self._warm_before, daemon=True).start()

    def _warm_before(self):
        """Book.before for each event that started in the 21 days to the
        ratings' day (features.event_rows' window), oldest first."""
        try:
            for d in sorted({F._day(m.tourney_date) for m in self.matches
                             if 0 <= self.book.asof - F._day(m.tourney_date)
                             <= 21}):
                self.book.before(d)
        except Exception:                                      # noqa: BLE001
            traceback.print_exc()

    def _build_feats(self):
        try:
            self.feats = F.build(self.matches)
        except Exception as e:                                 # noqa: BLE001
            self.feats_error = str(e)
            traceback.print_exc()

    def _events(self):
        """Every event in the match log, keyed by features.event_key -- the
        key the price path matches a typed tournament with (the in-event
        update; the curves' home flag, the entry code the archive logged
        there and the 28-day count's anchor; the venue's weather) -- with
        the surface and format its newest edition was played on.

        Naming a tournament should set the two controls people forget, and
        it must set them for the event the price will actually use: until
        2026-12-12 the page looked the text up in a table keyed by venue
        name, so "Rome", "Madrid", "Monte-Carlo" or "Queen's" set nothing
        while the server priced them as those events -- after Wimbledon,
        "Rome" priced on grass, best of 5 (#27).
        """
        acc = {}
        for m in self.matches:
            # a live Book sees an edition that started after its own day as
            # the running one, as the price path does (features.event_rows
            # live=): the log can be newer than weights.json
            if not m.tname or (not self.book.live
                               and F._day(m.tourney_date) > self.book.asof):
                continue
            ed = acc.setdefault(F.event_key(m.tname), {}).setdefault(
                m.tourney_date, (collections.Counter(), collections.Counter()))
            ed[0][(m.surface, m.best_of)] += 1
            ed[1][m.tname.strip()] += 1
        out = {}
        for k, editions in acc.items():
            last = max(editions)
            fmt, names = editions[last]
            (surface, bo), _n = fmt.most_common(1)[0]
            # the name the log uses most for that edition; between equals
            # the better-capitalised one ("US Open" over "Us Open")
            title = max(names, key=lambda n: (names[n],
                                              sum(c.isupper() for c in n), n))
            out[k] = {"title": title, "surface": (surface or "").lower() or None,
                      "best_of": bo, "last": last,
                      "matches": sum(fmt.values())}
        return out

    def venue(self, text):
        """What a typed tournament resolves to, for /api/venue: the same
        features.event_key the price path uses, so the page sets surface and
        format for exactly the event the call is priced at."""
        out = {"ok": False, "query": text, "title": None, "key": None,
               "surface": None, "best_of": None, "indoor": None,
               "event_start": None, "why": ""}
        if not text:
            out["why"] = "no tournament named"
            return out
        k = F.event_key(text)
        vkey = k[1] if k[0] == "venue" else None
        e = self.events.get(k)
        key = ":".join(x for x in k if x)
        if vkey:
            out["indoor"] = bool(V.VENUES[vkey][3])
        if e:
            start = f"{e['last'][:4]}-{e['last'][4:6]}-{e['last'][6:]}"
            # event_rows' window: started in the 21 days to the ratings'
            # day, or after it on a live Book
            ago = self.book.asof - F._day(e["last"])
            running = ago <= 21 and (ago >= 0 or self.book.live)
            note = next((v for n, v in FORMAT_NOTE.items()
                         if n in F.norm_event(e["title"])), None)
            out.update(ok=True, title=e["title"], key=key,
                       surface=e["surface"], best_of=e["best_of"],
                       event_start=start)
            out["why"] = (
                f"{e['title']}: {e['surface'] or 'surface unknown'}, best of "
                f"{e['best_of']}, as "
                + (f"in the edition running now (started {start})" if running
                   else f"last played (the edition of {start})")
                + ("" if vkey else
                   " -- no venue on file, so no weather or home advantage")
                + (f". Played with {note}, which the model does not price: "
                   f"it prices standard sets" if note else ""))
        elif vkey:
            out.update(ok=True, title=vkey.title(), key=key)
            out["why"] = (f"{vkey.title()}: a venue on file (weather and home "
                          f"country apply), but the match log has no edition "
                          f"of it -- set the surface and format yourself")
        else:
            out["why"] = (f"no tournament matching {text!r} in the match log "
                          f"or the venue table -- it sets nothing and adds no "
                          f"weather, home advantage or in-event update; check "
                          f"the spelling, or set surface and format yourself")
        return out

    def _venue_list(self):
        """The tournament list the page offers: the events of the last two
        seasons, each under the name the log gives it, and only names that
        resolve back to their own event -- "Nextgen Finals" was offered and
        found none of the logged "Next Gen Finals" matches (#17).  A team tie
        ("... ARG vs GER") is a match, not a tournament anyone names.  A
        one-off from years ago is not offered either: "Melbourne" set best
        of 3 for an Australian Open match, and "Rio Olympics" sat beside
        "Rio De Janeiro" (2026-12-12).  A name not listed still prices when
        typed.

        What a typed name sets is /api/venue's answer (State.venue), the
        price path's own matcher; the page has no table of its own.  (Until
        2026-12-12 /api/meta also sent one, venue_hints -- three quarters of
        its bytes, and nothing read it once the page asked /api/venue.)
        """
        return sorted({e["title"] for k, e in self.events.items()
                       if self.book.asof - F._day(e["last"]) <= 730
                       and " vs " not in e["title"].lower()
                       and F.event_key(e["title"]) == k})

    def _roster(self):
        """Every player with any rating, with one comparable summary number.

        Ranking players needs a scalar, and this model does not have one --
        it has a serve rating and a return rating, which trade off.  The
        honest scalar is the model's own answer to "what would this player do
        against a tour-average opponent": price.vs_tour_average, the pricing
        arithmetic itself with an opponent sitting exactly at tour average on
        both sides.  It is not a new quantity, it is the model evaluated at a
        fixed reference.  (Until 2026-12-12 this was a second formula that
        skipped form_scale; ranks moved two places on average, #34/#74.)
        The opponent has no form estimate of his own, so the scale is
        best of three's default (price.format_scale), and the tour-wide
        volatility is the one derived per refit (weights.json tour_form_sd).
        """
        b = self.book
        ta = P.TOUR_AVG
        out = []
        for pid, name in b.names.items():
            sv, rt, n, _w, _ns = b.rating(pid, None)
            if not n:
                continue
            fm = b.form.get(pid, {})
            p_vs_avg = P.vs_tour_average(b, pid, None, 3)
            surf = b.surface.get(pid, {})
            out.append({
                "id": pid, "name": name,
                "serve": sv, "ret": rt, "pts": n,
                "edge": (sv - ta) + (rt - (1 - ta)),
                "p_vs_avg": p_vs_avg,
                "form_sd": b.form_sd(pid),
                "raw_sd": fm.get("raw_sd"),
                "matches": fm.get("matches", 0),
                "surfaces": sorted(surf, key=lambda s: -surf[s]["n"]),
            })
        out.sort(key=lambda r: -r["p_vs_avg"])
        for i, r in enumerate(out, 1):
            r["rank"] = i
        return out


STATE = None            # set by main(); one process, one model


# ------------------------------------------------------------------ the API

# events the log records with a best_of the model prices as standard sets
# although they are not (docs/handoff.md, Next steps, "Engineering, from the
# review")
FORMAT_NOTE = {"nextgen": "Fast4 sets (first to four games)",
               "lavercup": "a match tiebreak in place of a deciding set"}


def _cand(pid):
    """The candidate dict price.report expects, built from an id.

    The CLI reaches these through a typed name; the app already knows which
    player was clicked, so there is nothing to resolve and nothing ambiguous
    to warn about.
    """
    return {"id": pid, "name": STATE.book.names.get(pid, pid),
            "typed": STATE.book.names.get(pid, pid), "alts": [], "why": "picked"}


def _surface(q):
    """The surface key the model actually stores.

    weights.json keys surfaces as "Hard"/"Clay"; the CLI maps a typed "hard"
    through price.SURFACES before it ever reaches Book.rating.  Passing the
    lowercase string straight through does not raise -- it silently finds no
    surface split and prices the match on the overall rating, which is a
    wrong number with no error attached.  Every surface entering this module
    goes through here; anything that is not a surface is a 400.
    """
    v = _text(q, "surface").lower()
    if v and v not in P.SURFACES:
        raise ValueError(f"surface {v!r} is not one of: "
                         f"{', '.join(sorted(P.SURFACES))} (or blank for all)")
    return P.SURFACES.get(v)


# ---- what the API accepts.  A value outside it is a 400 with a sentence,
# never a 500 or a silently different price: best_of=4 was a KeyError trace,
# round=xyz was priced as a knockout, and a 3,000-character name took 13 s
# to search (#43).

MAX_TEXT = 100          # characters in a typed name or tournament


def _text(q, k):
    v = (q.get(k, [""])[0] or "").strip()
    if len(v) > MAX_TEXT:
        raise ValueError(f"{k} is {len(v):,} characters long; the limit is "
                         f"{MAX_TEXT}")
    return v


def _best_of(q):
    v = _text(q, "best_of") or "3"
    if v not in ("3", "5"):
        raise ValueError(f"best_of must be 3 or 5, not {v!r}")
    return int(v)


def _round(q):
    """The round being priced: None (blank: work it out from the matches
    already played there), RR (a group match), KO (a knockout one), or a
    round code (BR, R128 ... F, Q1-Q4), in any case, with the spellings
    price.normalise_round takes (final, semi, group ...) -- the one round
    parser, which the CLI's --round and sim's --round use too.  Anything
    else is a 400."""
    return P.normalise_round(_text(q, "round"))


def _entry(q, k):
    """How a player got into the draw: None (unknown) or one of
    price.ENTRY_CHOICES, in any case."""
    v = _text(q, k)
    if not v:
        return None
    for c in P.ENTRY_CHOICES:
        if v.upper() == c.upper():
            return c
    raise ValueError(f"{k} {v!r} is not one of: {', '.join(P.ENTRY_CHOICES)} "
                     f"(or blank for unknown)")


def _num(q, k, lo, hi, default=None, integer=False):
    """A finite number in [lo, hi], or `default` when blank."""
    v = _text(q, k)
    if not v:
        return default
    try:
        x = int(v) if integer else float(v)
    except ValueError:
        raise ValueError(f"{k} {v!r} is not a{'n integer' if integer else ' number'}")
    if not math.isfinite(x):
        raise ValueError(f"{k} {v!r} is not a finite number")
    if not lo <= x <= hi:
        raise ValueError(f"{k} {v} is outside {lo:g}..{hi:g}")
    return x


def _supp(sq):
    """price.supplement_staleness as JSON: {end, days}, end null when there
    is no qualifying/Challenger file at all; None when current."""
    return {"end": sq[0], "days": sq[1]} if sq else None


def api_meta(_q):
    b = STATE.book
    end, gap = STATE.staleness or (P.data_asof(), 0)
    return {
        "asof": str(P.asof_date(b)),
        "players": len(b.names),
        "rated": len(STATE.roster),
        "matches": len(STATE.matches),
        "tour_avg": P.TOUR_AVG,
        "tour_form_sd": b.tour_form_sd,
        "data_end": end, "stale_days": gap,
        # the qualifying/Challenger results, when they end well before the
        # rest (price.supplement_staleness); null when they are current
        "supplement_stale": _supp(STATE.supp_staleness),
        "ratings_age_days": P.ratings_age(b),
        "surfaces": sorted(P.SURFACES),
        # the tournament list: names that resolve to a logged event of the
        # last two seasons (State._venue_list); /api/venue resolves any text
        "venues": STATE.venue_list,
        "calibration": (None if P._FP.get("calibration_b") is None else
                        P._FP.get("calibration_b")),
        "calibration_measured": P._FP.get("calibration_b_measured"),
        "form_scale": P._FP.get("form_scale"),
        # best of five's own, between two players with their own estimate
        # (price.format_scale), and where a Davis Cup tie puts a player
        # with no rating at all (price.unrated_level)
        "form_scale_bo5": P._FP.get("form_scale_bo5"),
        "unrated_dc": P.UNRATED_DC,
        "dens_w": P._FP.get("dens_w"),
        "curves": sorted(P._FC.get("curves", {})),
        # what the page's sentences about the curves quote (the qualifier
        # and home sizes, the age curve's range), read from the fitted file
        "curve_effects": P.curve_effects(),
        "feats_ready": STATE.feats is not None,
        "odds_help": P.ODDS_HELP,
        # the public copy (tools/build_site.py) sets price.STATIC: no
        # command line behind it, and no news can be stored there
        "static": P.STATIC,
        "headline": _headline(),
    }


def api_venue(q):
    """What a typed tournament resolves to: {ok, query, title, key, surface,
    best_of, indoor, event_start, why}.

    The SAME resolution the price path uses -- features.event_key, which
    goes through venues.lookup_key and its aliases, over the logged events
    -- so the surface and format the page sets are those of the event the
    call is priced at, and "no record" is said only when the server has
    none either.  `ok` is whether the text names anything the price uses
    (a logged event, or a venue's weather and home country); surface,
    best_of and event_start are the newest logged edition's, None when
    there is none; `indoor` is the venue table's flag, None when no venue
    resolves; `why` is one sentence for the page to show.
    """
    return STATE.venue(_text(q, "at"))


def _headline():
    """The measured numbers the 'the model' tab shows -- read from the files
    the refit writes, never typed into the page (they went stale within a
    day when they were)."""
    fp = P._FP
    h = {k: fp.get(k) for k in ("test_log_loss", "elo_log_loss", "test_matches",
                                "scorable_matches", "refit_days", "carry_cap",
                                "fitted_on", "elo_k", "elo_main_log_loss",
                                "elo_k_main", "elo_margin_t", "elo_margin_t_week",
                                # the surface-blended Elo, the fair baseline
                                # (backtest.py), and both Elos against the
                                # price with the curves (tools/curves.py elo)
                                "elo_surface_log_loss", "elo_surface_k",
                                "elo_surface_shape", "elo_surface_blend",
                                "elo_surface_margin", "elo_surface_margin_t",
                                "elo_surface_margin_t_week", "elo_after_curves")}
    # the closing-line check, with each disagreement bucket's gap and share
    # of the season's gap worked out by price.market_record, not the page;
    # it passes m4's joined / min_pts / dropped through
    h["market"] = P.market_record(os.path.join(HERE, "data",
                                               "market_check.json"))
    return h


def _ranks(rows):
    """pid -> rank by rating among THESE rows.

    The roster's own rank counts every rated player, so with the 1500-point
    filter on, the list began at 3: the two players above Sinner were hidden
    (2026-11-15; they were also rated there by mistake, see weights.py
    PRIOR_EVIDENCE).  A rank is now a place among the players shown, and a
    thin player found by name has none."""
    return {r["id"]: i for i, r in
            enumerate(sorted(rows, key=lambda r: -r["p_vs_avg"]), 1)}


# the roster's sort keys: the field the page names, largest first, and names
# A to Z.  (A tuple of names, not a table of functions: tools/build_site.py
# pickles every module-level dict, and a lambda does not pickle.)
ROSTER_SORTS = ("p_vs_avg", "serve", "ret", "pts", "matches", "form_sd",
                "name")


def api_players(q):
    """The roster, filtered and sorted.  All of it is already in memory."""
    query = _text(q, "q")
    surface = _surface(q)
    min_pts = _num(q, "min_pts", 0, 1e7, default=0.0)
    sort = _text(q, "sort") or "p_vs_avg"
    if sort not in ROSTER_SORTS:
        raise ValueError(f"sort {sort!r} is not one of: "
                         f"{', '.join(ROSTER_SORTS)}")
    limit = _num(q, "limit", 1, 5000, default=300, integer=True)

    if query:
        # a typed name searches EVERYONE: a filter that hides the player you
        # asked for by name is a bug, not a feature.  Players under the data
        # threshold are marked thin instead of dropped.  The same resolver
        # the CLI uses, so a typo finds the same player.
        hits = PL.search(STATE.book.names, query, STATE.book.prominence,
                         limit=limit)
        order = {h["id"]: i for i, h in enumerate(hits)}
        why = {h["id"]: h["why"] for h in hits}
        rank = _ranks([r for r in STATE.roster if r["pts"] >= min_pts])
        rows = [dict(r, why=why.get(r["id"]), thin=r["pts"] < min_pts,
                     rank=rank.get(r["id"]))
                for r in STATE.roster if r["id"] in order]
        rows.sort(key=lambda r: order[r["id"]])
        return {"n": len(rows), "rows": rows[:limit]}

    rows = [r for r in STATE.roster if r["pts"] >= min_pts]
    if surface:
        rows = [r for r in rows if surface in r["surfaces"]]
    rank = _ranks(rows)
    rows = [dict(r, rank=rank[r["id"]]) for r in rows]
    rows = sorted(rows, key=(lambda r: r["name"]) if sort == "name"
                  else (lambda r: -r[sort]))
    return {"n": len(rows), "rows": rows[:limit]}


def api_player(q):
    """One player in full: ratings, surface splits, the workload and curve
    terms a price would use for them now, last matches.

    The workload is asked exactly as the call asks it for this player
    (price.curve_adjustment): the tournament, the round, the entry code the
    page has for them and the surface.  Until 2026-12-12 the card took the
    tournament only, so with a round or an entry code set it explained a
    different curve adjustment from the call's (#39)."""
    pid = _text(q, "id")
    if pid not in STATE.book.names:
        return {"error": f"unknown player id {pid!r}"}
    b = STATE.book
    base = next((r for r in STATE.roster if r["id"] == pid), None)
    tournament = _text(q, "at") or None
    rnd = _round(q)
    entry = _entry(q, "entry")
    surface = _surface(q)

    surfaces = []
    for surf, e in sorted(b.surface.get(pid, {}).items(),
                          key=lambda kv: -kv[1]["n"]):
        sv, rt, _n, w, ns = b.rating(pid, surf)
        surfaces.append({
            "surface": surf, "n": e["n"], "serve": sv, "ret": rt,
            "d_serve": e["d_serve"], "d_ret": e["d_ret"],
            "w_serve": e["w_serve"], "w_ret": e["w_ret"],
            # the same reference number the roster ranks on, on this surface
            "p_vs_avg": P.vs_tour_average(b, pid, surf, 3),
            "tour_avg": P.tour_avg(surf),
        })

    # the log, entry code and event start exactly as curve_adjustment reads
    # them for this player (price.workload_inputs: every window anchored at
    # the event's start, the round's cap on the event's rows)
    log, codes, start = P.workload_inputs(pid, pid, b.asof, tournament, rnd,
                                          b.live, (entry, entry))
    work = F.live_workload(pid, b.asof, tournament, matches=log,
                           entry=codes[0], surface=surface, rnd=rnd,
                           live=b.live, start=start)
    work["curve_adj"] = P.player_curve_adj(work)

    out = dict(base or {}, surface_splits=surfaces, workload=work,
               tournament=tournament, round=rnd, entry=entry, recent=None,
               recent_ready=STATE.feats is not None)
    if STATE.feats is not None:
        out["recent"] = _recent(pid, _num(q, "recent", 1, 200, default=12,
                                          integer=True))
    return out


def _recent(pid, limit=12):
    """Last matches with the workload each was played under.

    features.recent() rebuilds the whole 64k-row feature table on every
    call, which is nine seconds -- fine once in a script, not fine per
    request.  This reads the table the background thread already built.
    """
    feats = STATE.feats
    seq = sorted((m for m in STATE.matches if pid in (m.w_id, m.l_id)),
                 key=lambda m: (m.tourney_date, F.SEQ_ORDER.get(m.rnd, 9)))
    rows = []
    for m in seq[-limit:][::-1]:
        f = F.row(feats, m, pid)
        won = m.w_id == pid
        opp = m.l_id if won else m.w_id
        ret, wo = F.injury_marks(m, pid)
        svpt, swon = ((m.w_svpt, m.w_won) if won else (m.l_svpt, m.l_won))
        rows.append({
            "date": m.tourney_date, "event": m.tname, "round": m.rnd,
            "surface": m.surface, "best_of": m.best_of, "score": m.score,
            "won": won, "opponent": STATE.book.names.get(opp, opp),
            "minutes": m.minutes, "has_stats": m.has_stats,
            "serve_pct": (swon / svpt) if (m.has_stats and svpt) else None,
            "days_rest": f.get("days_rest"), "matches_28d": f.get("matches_28d"),
            "retired": ret, "walkover": wo,
        })
    return rows


def _conditions(q, day):
    """Air density for this request, from a tournament or from raw numbers.
    Priced on STATE.book, which is live: a running event that started after
    its day takes its first day's weather, as event_context banks it."""
    tournament = _text(q, "at") or None
    return tournament, P.resolve_conditions(
        tournament, day, temp_c=_num(q, "temp_c", -40, 60),
        elevation_m=_num(q, "elevation_m", -500, 6000),
        humidity=_num(q, "humidity", 0, 100),
        indoor=P._truthy(q.get("indoor", [None])[0]),
        live=STATE.book.live)


def _pair(q):
    a, b = _text(q, "a"), _text(q, "b")
    if a not in STATE.book.names or b not in STATE.book.names:
        raise ValueError("pick two players")
    if a == b:
        raise ValueError("a player cannot play themselves")
    return a, b


def _live(book, a_id, b_id, tournament, rnd, entry=None, surface=None,
          curves=True):
    """price.live_inputs, with "not playing" news as the page's 400."""
    try:
        return P.live_inputs(book, a_id, b_id, tournament, rnd, entry=entry,
                             surface=surface, use_curves=curves)
    except P.Unavailable as e:
        raise ValueError(f"the news on file says {e} is not playing. "
                         f"Clear it on the Player tab if that is stale.")


def api_price(q, log=False):
    """The call.  A GET renders it and writes nothing: the page asks again
    on every change of a control.  `log` is post_record's, the page's
    "record this price" -- the one way the app adds a price that used news
    to the news log (price.report, news.log_applied)."""
    a_id, b_id = _pair(q)
    surface = _surface(q)
    best_of = _best_of(q)
    curves = _text(q, "curves") != "0"
    book = STATE.book
    tournament, (dens, dens_why) = _conditions(q, book.asof)

    a, b = _cand(a_id), _cand(b_id)
    # how each player got into the draw, when the page says.  "" is not
    # given: the code is read off the player's rows at the event (a blank
    # one there is the main draw, as build() reads it), and is unknown --
    # never guessed -- before his first match there
    # (price.workload_inputs)
    entry = (_entry(q, "entry_a"), _entry(q, "entry_b"))
    # the round being priced, read by price.normalise_round (an unknown
    # spelling is a 400): "" works the stage out (features.group_match),
    # "RR" is a group match, "KO" a knockout one whose round is not given,
    # and an exact round (R128 ... F, BR) banks only the rounds before it
    # and says whether a player with no logged match here has played one
    # already (features.round_says_played)
    rnd = _round(q)
    # live_inputs banks the in-event evidence against this price's surface
    # (event_context), so the JSON and the text (price.report) agree
    li = _live(book, a_id, b_id, tournament, rnd, entry, surface, curves)
    cadj, detail = li["cadj"], li["detail"]
    ev, base, ev_why = li["ev"], li["base"], li["ev_why"]
    nws, ndet = li["nws"], li["ndet"]
    r = P.price(base, a_id, b_id, surface, best_of, dens=dens, curve_adj=cadj,
                ev=ev, nws=nws, unrated=P.unrated_level(tournament))

    # the canonical rendering, produced by the same function the CLI calls --
    # if the panels above it ever drift, this is where you see it
    buf = io.StringIO()
    rep = P.report(book, a, b, surface, best_of, out=buf, dens=dens,
                   dens_why=dens_why, tournament=tournament,
                   use_curves=curves, entry=entry, rnd=rnd, inputs=li,
                   source="app", log=log)

    def side(cand, tup, form):
        sv, rt, n, w, ns = tup
        return {"id": cand["id"], "name": cand["name"], "serve": sv, "ret": rt,
                "pts": n, "surf_w": w, "surf_n": ns, "form_sd": form}

    out = {
        "a": side(a, r["a"], r["form"][0]),
        "b": side(b, r["b"], r["form"][1]),
        "p_a": r["p_a"], "p_b": 1 - r["p_a"], "p_raw": r["p_raw"],
        "fair_a": 1 / max(r["p_a"], 1e-9), "fair_b": 1 / max(1 - r["p_a"], 1e-9),
        "pa_serve": r["pa_serve"], "pb_serve": r["pb_serve"],
        "tour_avg": r["tour_avg"],
        "dens": r["dens"], "dens_shift": r["dens_shift"], "dens_why": dens_why,
        "curve_adj": r["curve_adj"], "curve_dp": r["curve_dp"],
        "curve_logit": P.curve_logit(r["curve_adj"]),
        "curves_on": curves,
        "surface": surface, "best_of": best_of, "tournament": tournament,
        "round": rnd,
        "asof": str(P.asof_date(book)),
        "calibration": r["cal_b"],
        "calibration_measured": P._FP.get("calibration_b_measured"),
        "text": buf.getvalue(),
    }
    if detail:
        wa, wb, adj_a, adj_b = detail
        # not the games won and sets lost at the event: no shipped curve
        # reads them since the event curves were dropped, and the page
        # listed them among the curve inputs (#106)
        keep = lambda w: {k: v for k, v in w.items()
                          if k not in ("event_gwp", "event_sets_lost")}
        out["curve_detail"] = [
            dict(keep(wa), name=a["name"], adj=adj_a),
            dict(keep(wb), name=b["name"], adj=adj_b),
        ]
    if ndet:
        out["news"] = [dict(v, id=k, d_serve=nws[k]["d_serve"],
                            d_ret=nws[k]["d_ret"],
                            var_x=nws[k].get("var_x", 1.0),
                            retire=nws[k].get("retire", 0.0))
                       for k, v in ndet.items()]
    if ev:
        out["event_update"] = [dict(v, id=k, name=book.names.get(k, k))
                               for k, v in ev.items()]
    if base is not book:
        out["event_base"] = str(P.asof_date(base))
    if ev_why:
        out["event_why"] = ev_why
    if r.get("stage_serve") and r["stage_serve"][0] is not None:
        out["stage_serve"] = list(r["stage_serve"])
    out["confidence"] = _confidence(r, detail, a_id, b_id, book.asof,
                                    tournament, rnd)
    # a bookmaker's odds, if typed: compared with the call, never used in it.
    # Odds that cannot be used say why (market_error) and which side's text
    # is at fault (market_bad) instead of vanishing; one side typed and the
    # other still blank is a hint (market_hint), not an error
    mk, why, bad = P.market_view(r["p_a"], _text(q, "odds_a"),
                                 _text(q, "odds_b"))
    if mk:
        out["market"] = mk
    elif why and bad:
        out["market_error"] = why
        out["market_bad"] = list(bad)
    elif why:
        out["market_hint"] = why
    st = STATE.staleness
    if st:
        out["stale"] = {"end": st[0], "days": st[1]}
    sq = _supp(STATE.supp_staleness)
    if sq:
        out["supplement_stale"] = sq
    age = P.ratings_age(book)
    if age:
        out["ratings_age"] = {"asof": str(P.asof_date(book)), "days": age}
    if log:
        out["news_logged"] = bool(rep and rep.get("news_logged"))
    return out


def _confidence(r, detail, a_id, b_id, asof, tournament, rnd=None):
    """How much to trust this one price -- confidence.py, unchanged."""
    try:
        import confidence as C
    except Exception:                                          # noqa: BLE001
        return None
    min_pts = min(r["a"][2], r["b"][2])
    m28, cb = P.band_workload(a_id, b_id, asof, tournament, detail, rnd=rnd)
    f = C.features(min_pts, m28, cb)
    bnd = C.band(f)
    # the band's own measurement is surprise (loss minus the entropy of the
    # price), stored per band in confidence_model.json "measured" and
    # refreshed by confidence.py fit on every chain; the page leads with it.
    # The deficit against Pinnacle closing (C.MEASURED_DEFICIT) is the
    # out-of-sample check.  It sets LOW well apart, but since the 2026-12-12
    # refit GOOD and FAIR tie on it, so only the surprise sorts all three
    # (see confidence.py)
    realised = None
    try:
        with open(C.MODEL) as fh:
            realised = json.load(fh).get("measured", {}).get(bnd)
    except (OSError, ValueError):
        pass
    return {"band": bnd, "deficit": C.MEASURED_DEFICIT.get(bnd),
            "realised": realised,
            "tightness": C.tightness(r["p_a"]), "min_pts": min_pts,
            "matches_28d": None if m28 == 99 else m28, "comeback": cb,
            "parts": f}


def api_sim(q):
    """Totals and set scores.  Two views, and they are not the same view.

    The simulator plays the model out point by point; fastgames is the
    tabulated distribution with the fitted bias correction applied.  The
    correction is the validated one (84% of the bias removed out of sample),
    so the corrected mean is the number to read -- but the raw simulation is
    shown beside it because the gap between them IS the correction, and
    hiding it would make a fitted adjustment look like a fact.

    Priced from the call's own inputs (price.live_inputs): the ratings from
    before a running event plus its matches so far, the round and the news
    -- all but the residual curves.  So `p_exact` is the Price tab's p_raw
    with the curves off, and news that says a player is not playing stops
    this tab as it stops that one.
    """
    import simulate as S
    import fastgames as FG

    a_id, b_id = _pair(q)
    surface = _surface(q)
    best_of = _best_of(q)
    n = max(2000, min(60000, _num(q, "n", 1, 10**6, default=20000,
                                  integer=True)))
    book = STATE.book
    tournament, (dens, dens_why) = _conditions(q, book.asof)
    rnd = _round(q)

    a, b = _cand(a_id), _cand(b_id)
    li = _live(book, a_id, b_id, tournament, rnd, surface=surface,
               curves=False)
    # the call's own ratings, in-event shift and news (live_inputs), and the
    # event's unrated level as the Price tab prices it: one rubber at a Davis
    # Cup tie, one pair of serve probabilities on both tabs (simulate.inputs)
    r = S.inputs(li["base"], a_id, b_id, surface, best_of, dens=dens,
                 event=tournament, ev=li["ev"], nws=li["nws"])
    fa, fb = r["form"]
    s = S.simulate(r["pa_serve"], r["pb_serve"], best_of, n, form=(fa, fb))

    buf = io.StringIO()
    S.report(book, a, b, surface, best_of, n=n, dens=dens, dens_why=dens_why,
             out=buf, tournament=tournament, rnd=rnd, inputs=li)

    corrected = FG.expected_form(r["pa_serve"], r["pb_serve"], best_of, fa, fb)
    dist = FG.dist_form(r["pa_serve"], r["pb_serve"], best_of, fa, fb)
    lo = max(0, int(corrected) - 6)
    ladder = []
    for line in range(lo, lo + 13):
        half = line + 0.5
        ladder.append({
            "line": half,
            "over": sum(p for g, p in enumerate(dist) if g > half),
            "over_sim": S.over_under(s["games"], half)[0],
        })
    return {
        "a": a["name"], "b": b["name"], "n": n,
        "p_a": s["p_a"], "p_exact": r["p_raw"],
        "pa_serve": r["pa_serve"], "pb_serve": r["pb_serve"],
        "form": [fa, fb], "best_of": best_of, "surface": surface,
        "mean_games": s["mean_games"], "median_games": s["median_games"],
        "corrected_mean": corrected, "bias": FG.BIAS.get(best_of, 0.0),
        "mean_sets": s["mean_sets"], "mean_points": s["mean_points"],
        "dist": [{"games": g, "p": p} for g, p in enumerate(dist)
                 if p > 1e-4],
        "ladder": ladder,
        "scorelines": [{"a": x, "b": y, "p": c / s["n"],
                        "who": a["name"] if x > y else b["name"]}
                       for (x, y), c in s["scorelines"].most_common(8)],
        "curves_note": bool(P._FC.get("curves")),
        "tournament": tournament,
        "event_base": (str(P.asof_date(li["base"]))
                       if li["base"] is not book else None),
        "news": bool(li["nws"]),
        "text": buf.getvalue(),
    }


def api_news(q):
    """The prompt to paste into an assistant, plus whatever is on file."""
    import news as N
    pid = _text(q, "id")
    if pid not in STATE.book.names:
        return {"error": f"unknown player id {pid!r}"}
    name = STATE.book.names[pid]
    rec = N.get(pid)
    detail = None
    # what a price applies now (price.news_effect: the same age, matches
    # since and news_w).  Until 2026-12-12 this weighed the report itself,
    # aged to the refit day with no matches since.  None for a report that
    # moves nothing (a clean bill, severity 0) or is dated after today --
    # an empty effect broke the panel, which reads its decay
    got = P.news_effect(STATE.book, pid) if rec else None
    if got and got[3]:
        _rec, ds, dr, det = got
        detail = dict(det, d_serve=ds, d_ret=dr)
    return {"id": pid, "name": name,
            "prompt": N.prompt_for(name, str(P.asof_date(STATE.book))),
            "report": rec, "effect": detail,
            "severity_scale": N.SEVERITY, "sourcing": N.SOURCING,
            # the public copy stores nothing (its POST answers 405), so the
            # page shows the panel without its form there
            "read_only": P.STATIC,
            "read_only_why": ("This public copy is read-only: reports can "
                              "only be stored in the app on its owner's "
                              "computer." if P.STATIC else None)}


def post_news(body):
    """Store a report the assistant produced.  Validated before it can move
    a price -- this is the one input not derived from the archive."""
    import news as N
    raw = (body or {}).get("report")
    if isinstance(raw, str):
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            raw = raw[raw.find("{"):]
        try:
            raw = json.loads(raw)
        except ValueError as e:
            raise ValueError(f"not valid JSON: {e}")
    pid = (body or {}).get("id")
    if pid not in STATE.book.names:
        raise ValueError("pick a player first")
    if (body or {}).get("clear"):
        N.clear(pid)
        return {"ok": True, "cleared": True}
    try:
        stored = N.add(raw, pid, STATE.book.names[pid])
    except N.Invalid as e:
        raise ValueError(str(e))
    return {"ok": True, "stored": stored}


def post_record(body):
    """The page's "record this price": the call it shows -- the same
    fields /api/price takes, as JSON -- priced again and written to the
    news log with the price before the news and the conditions
    (news.log_applied).  Only a price that applied news has anything to
    record.  The app's only other write is POST /api/news; a GET writes
    nothing (#41, #73)."""
    q = {}
    for k, v in body.items():
        if k == "token" or v is None:
            continue
        if isinstance(v, bool):
            v = int(v)
        if not isinstance(v, (str, int, float)):
            raise ValueError(f"{k} must be text or a number")
        q[k] = [str(v)]
    out = api_price(q, log=True)
    if not out.get("news"):
        raise ValueError("no news on file applies to this match, so there "
                         "is nothing to record")
    if not out["news_logged"]:
        raise OSError("the news log (data/news_applied.jsonl) could not be "
                      "written")
    return {"ok": True, "logged": True, "a": out["a"]["name"],
            "b": out["b"]["name"], "p_a": out["p_a"],
            "news": [n["name"] for n in out["news"]]}


def api_variables(_q):
    """What the model accepts, and what it actually does with it."""
    return {"rows": [{"name": k, "status": v[0], "note": v[1]}
                     for k, v in P.VARIABLES.items()]}


ROUTES = {
    "/api/meta": api_meta,
    "/api/players": api_players,
    "/api/player": api_player,
    "/api/price": api_price,
    "/api/sim": api_sim,
    "/api/variables": api_variables,
    "/api/news": api_news,
    "/api/venue": api_venue,
}

POST_ROUTES = {"/api/news": post_news, "/api/record": post_record}

# The writes.  A browser lets any website POST to 127.0.0.1 -- a form, or
# a fetch with a text/plain body, needs no preflight -- and a page on a
# domain that re-resolves to 127.0.0.1 talks to this server as itself (DNS
# rebinding).  So every request must name this server's own address in
# Host, and a POST must also come from this server's own origin, as JSON,
# carrying TOKEN: the page reads it from the <meta name="tennis-token">
# tag in its own HTML (send it as the X-Tennis-Token header), and the same
# value rides in a SameSite=Strict cookie set with the page, which a
# cross-site request never carries (#33, #72).  A new one every run.
TOKEN = secrets.token_urlsafe(24)
TOKEN_HEADER = "X-Tennis-Token"


def _local_hosts(port):
    """The Host values this server answers to: its own loopback names."""
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
    if port == 80:
        hosts |= {"127.0.0.1", "localhost", "[::1]"}
    return hosts

MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript",
        ".css": "text/css", ".svg": "image/svg+xml",
        ".ico": "image/x-icon", ".json": "application/json"}


MAX_POST = 1_000_000     # bytes; a news report is a few kilobytes


def _cookie_name(port):
    # per port: cookies are not port-scoped, and a second copy of the app
    # on another port must not overwrite this one's
    return f"tennis_token_{port}"


class Handler(BaseHTTPRequestHandler):
    server_version = "tennis"

    def log_message(self, fmt, *args):      # one line per request, not three
        if "--verbose" in sys.argv:
            sys.stderr.write("  %s\n" % (fmt % args))

    def _send(self, code, body, ctype="application/json", headers=()):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # a local viewer that caches its own HTML is a viewer that shows you
        # yesterday's page after you edit it
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _port(self):
        return self.server.server_address[1]

    def _host_ok(self):
        """Refuse a request addressed to any name but this server's own --
        what a DNS-rebinding page sends -- with 421."""
        host = (self.headers.get("Host") or "").strip().lower()
        if host in _local_hosts(self._port()):
            return True
        self._send(421, json.dumps(
            {"error": f"this server answers to 127.0.0.1:{self._port()} "
                      f"(or localhost), not {host or 'no Host'!r}"}))
        return False

    def _post_refusal(self, body):
        """(status, why) when a POST did not come from this server's page,
        else None.  See TOKEN."""
        own = {"http://" + h for h in _local_hosts(self._port())}
        origin = self.headers.get("Origin")
        referer = self.headers.get("Referer")
        if origin is not None:
            if origin.strip().lower() not in own:
                return 403, f"a POST from {origin!r} is refused: cross-origin"
        elif referer:
            r = urlparse(referer)
            if f"{r.scheme}://{r.netloc}".lower() not in own:
                return 403, "a POST from another site is refused"
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie") or "")
        except Exception:                                      # noqa: BLE001
            pass
        tok = (self.headers.get(TOKEN_HEADER)
               or (body.get("token") if isinstance(body, dict) else None)
               or (cookie[_cookie_name(self._port())].value
                   if _cookie_name(self._port()) in cookie else None))
        if not (isinstance(tok, str)
                and secrets.compare_digest(tok.encode(), TOKEN.encode())):
            return 403, (f"a POST must carry this run's token ({TOKEN_HEADER} "
                         f"header, from the page's <meta name=\"tennis-token"
                         f"\">): reload the page")
        return None

    def do_POST(self):
        if not self._host_ok():
            return
        u = urlparse(self.path)
        fn = POST_ROUTES.get(unquote(u.path))
        if fn is None:
            self._send(404, json.dumps({"error": "not found"}))
            return
        ctype = (self.headers.get("Content-Type") or "").split(";")[0]
        if ctype.strip().lower() != "application/json":
            # a form or a text/plain fetch -- the two kinds a foreign page
            # can send without asking -- never reaches a route
            self._send(415, json.dumps(
                {"error": "a POST body must be JSON (Content-Type: "
                          "application/json)"}))
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= MAX_POST:
                raise ValueError(f"a POST body is limited to {MAX_POST:,} "
                                 f"bytes")
            body = json.loads(self.rfile.read(n) or b"{}")
            bad = self._post_refusal(body)
            if bad:
                self._send(bad[0], json.dumps({"error": bad[1]}))
                return
            if not isinstance(body, dict):
                # [1, 2] or "x" is JSON too, and the routes read fields:
                # it was a 500 with a traceback
                raise ValueError("a POST body must be a JSON object")
            self._send(200, json.dumps(fn(body), default=float))
        except ValueError as e:
            self._send(400, json.dumps({"error": str(e)}))
        except Exception as e:                                 # noqa: BLE001
            traceback.print_exc()
            self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))

    def do_GET(self):
        if not self._host_ok():
            return
        u = urlparse(self.path)
        path = unquote(u.path)
        if path in ROUTES:
            try:
                body = json.dumps(ROUTES[path](parse_qs(u.query)),
                                  default=float)
                self._send(200, body)
            except ValueError as e:
                self._send(400, json.dumps({"error": str(e)}))
            except Exception as e:                             # noqa: BLE001
                traceback.print_exc()
                self._send(500, json.dumps(
                    {"error": f"{type(e).__name__}: {e}",
                     "trace": traceback.format_exc()}))
            return

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        full = os.path.normpath(os.path.join(WEB, rel))
        if not full.startswith(os.path.abspath(WEB)) or not os.path.isfile(full):
            self._send(404, "not found", "text/plain")
            return
        with open(full, "rb") as fh:
            data = fh.read()
        headers = ()
        if rel == "index.html":
            # the page carries this run's token (see TOKEN): in its HTML for
            # the script to send, and in a cookie no other site can send
            data = data.replace(
                b"</head>", b'<meta name="tennis-token" content="'
                + TOKEN.encode() + b'">\n</head>', 1)
            headers = (("Set-Cookie", f"{_cookie_name(self._port())}={TOKEN}; "
                                      f"Path=/; SameSite=Strict; HttpOnly"),)
        self._send(200, data, MIME.get(os.path.splitext(full)[1], "text/plain"),
                   headers)


def main():
    global STATE
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true",
                    help="do not launch a browser")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    STATE = State()
    url = f"http://127.0.0.1:{args.port}/"
    # 127.0.0.1, never 0.0.0.0 -- the data licence is non-commercial personal
    # use, and serving it on the LAN is redistribution
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"\n  tennis  ->  {url}\n  ctrl-c to stop\n", file=sys.stderr)
    if not args.no_open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
