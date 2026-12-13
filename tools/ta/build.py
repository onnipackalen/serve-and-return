"""Turn Tennis Abstract fragments into Sackmann-schema rows for the gap.

Only matches after the archive's last tournament date with stats (CUT) are
emitted: the archive's own rows win before it.  load() still keys its merge,
so an overlap is deduplicated rather than counted twice.
"""
import csv, glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
from parse_frag import parse
from recon import solve, best, games
# QUAL_ROUNDS: the qualifying round codes, the one list load, features
# (the workload's qualifying/Challenger table) and emit read
from load import DATA_DIR, MANUAL, NoData, QUAL_ROUNDS

S = os.path.dirname(os.path.abspath(__file__))
FRAGS = os.path.join(S, "frags")
# load.py's: the archive's directory, which TENNIS_DATA moves.  Until
# 2026-12-12 this was fixed to the repository's data/ (anchored to this file,
# after a working-directory-relative path read nothing and every player was
# minted), so with the archive elsewhere the rebuild minted every id again
# and wrote a file load() did not read.
SACK = DATA_DIR


def _archive_cut(root=None):
    """The last tournament date the archive has USABLE STATS for, or None
    when there is no archive there at all (require_archive says so).

    Not the last date it has rows for.  The mirror was snapshotted while
    Roland Garros 2026 was in progress, so the archive holds all 127 of its
    matches as results with every stat column blank -- and a cut based on
    "the last date present" skipped the event on the grounds that the
    archive already had it.  127 matches of a Grand Slam, absent from the
    ratings, because the boundary event is exactly the one a mid-tournament
    freeze breaks.

    Deriving it from the data means the next freeze cannot repeat this.
    Until 2026-12-12 a missing archive silently gave a hard-coded 20260525,
    a week late, and a rebuild with no previous file lost Roland Garros.
    """
    import csv as _csv
    import glob as _glob
    root = root or SACK
    best_date = "00000000"
    for fn in _glob.glob(os.path.join(root, "atp_matches_2*.csv")):
        try:
            with open(fn, newline="", encoding="utf-8") as fh:
                for r in _csv.DictReader(fh):
                    if (r.get("w_svpt") or "").strip() and \
                            r["tourney_date"] > best_date:
                        best_date = r["tourney_date"]
        except OSError:
            continue
    return best_date if best_date > "00000000" else None


CUT = os.environ.get("TA_CUT") or _archive_cut()


def require_archive(what="the tennisabstract rebuild"):
    """Refuse, loudly, when the archive is not where load() reads it.

    Without it every player is minted a new id (nothing to resolve names
    against) and there is no cut to rebuild from -- a rebuild that exits 0
    having written a file of strangers.  Raises load.NoData (exit status 1)
    with what to do."""
    if CUT and os.path.exists(os.path.join(SACK, "atp_players.csv")):
        return CUT
    raise NoData(
        f"no match archive, so {what} cannot run.\n\n"
        f"  looked in : {SACK}\n"
        "  expected  : atp_matches_<year>.csv with serve stats, and "
        "atp_players.csv\n\n"
        "  The rebuild resolves every name against the archive and starts "
        "where its\n  stats stop; without it every player would get a new id.  "
        "Set TENNIS_DATA\n  to the archive's atp/ folder (load.py reads the "
        "same variable); the manual\n  files and the raw-row ledger then live "
        "two folders above it.")


COLUMNS = ("tourney_id,tourney_name,surface,draw_size,tourney_level,"
           "tourney_date,match_num,winner_id,winner_seed,winner_entry,"
           "winner_name,winner_hand,winner_ht,winner_ioc,winner_age,loser_id,"
           "loser_seed,loser_entry,loser_name,loser_hand,loser_ht,loser_ioc,"
           "loser_age,score,best_of,round,minutes,w_ace,w_df,w_svpt,w_1stIn,"
           "w_1stWon,w_2ndWon,w_SvGms,w_bpSaved,w_bpFaced,l_ace,l_df,l_svpt,"
           "l_1stIn,l_1stWon,l_2ndWon,l_SvGms,l_bpSaved,l_bpFaced,winner_rank,"
           "winner_rank_points,loser_rank,loser_rank_points").split(",")

MON = {m: f"{i+1:02d}" for i, m in enumerate(
    ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"])}
SLAMS = ("Australian Open", "Roland Garros", "Wimbledon", "US Open")


def ta_date(d):
    dd, mm, yy = d.split("-")
    return f"{yy}{MON[mm]}{int(dd):02d}"


def level_of(t):
    if t in SLAMS:
        return "G", 5
    if "Masters" in t or t in ("Tour Finals", "Masters Cup"):
        return ("F", 3) if "Finals" in t else ("M", 3)
    if "Davis Cup" in t or "Laver" in t or "United Cup" in t:
        return "D", 3
    return "A", 3


MAIN_ROUNDS = {"R128", "R64", "R32", "R16", "QF", "SF", "F", "RR", "BR"}
CH_MARK = re.compile(r"\bCH\b")


def is_futures(t):
    """ITF Futures: named M15/M25/M15+H on the pages."""
    return bool(re.match(r"^[MW]\d{2}\b", t.strip())) or \
        "ITF" in t or "Futures" in t


def is_challenger(t):
    """A Challenger event: the page's name carries a CH suffix ("Lyon CH",
    "San Diego 2 CH").

    Matched as a whole word.  Until 2026-12-12 the test was the substring
    " CH", which also matched "ESP vs CHI" and "NOR vs CHN", so every Davis
    Cup tie against Chile or China was dropped as a Challenger (six
    September 2026 rubbers).  A Davis Cup tie is never a Challenger, whatever
    its country codes.
    """
    t = t.strip()
    if t.startswith("Davis Cup"):
        return False
    return bool(CH_MARK.search(t)) or "Challenger" in t


def is_main_tour(t):
    """Challengers and ITF Futures are outside the model's world.

    Futures are named M15/M25/M15+H; challengers carry a CH suffix.  The
    archive's atp_matches files contain neither, so admitting them here would
    change what the tour average even means.  (Challengers and tour-level
    qualifying go to the separate supplement instead: qc_level.)
    """
    if is_futures(t) or is_challenger(t):
        return False
    return "Qualifying" not in t


def qc_level(t, rnd):
    """(tourney_level, best_of) of a qualifying or Challenger row, else None.

    Selected POSITIVELY -- a Challenger match (its qualifying included), or a
    qualifying round at a tour event -- never as "not main tour", which would
    also take Davis Cup ties, futures and anything the main filter happens to
    reject.  The levels are the archive's own: C for a Challenger, the
    event's level (A, M, G) for tour qualifying, every one best of three.
    """
    if is_futures(t) or t.strip().startswith("Davis Cup"):
        return None
    if is_challenger(t):
        return ("C", 3) if (rnd in MAIN_ROUNDS
                            or rnd in QUAL_ROUNDS) else None
    if rnd in QUAL_ROUNDS and is_main_tour(t):
        lev = level_of(t)[0]
        return (lev, 3) if lev in ("A", "M", "G") else None
    return None


def minutes_of(t):
    m = re.match(r"^(\d+):(\d+)$", (t or "").strip())
    return str(int(m.group(1)) * 60 + int(m.group(2))) if m else ""


PREFIX = re.compile(r"^\((\w{1,4})\)")


def clean(n):
    """Strip seed/entry prefixes and the country suffix from a result name."""
    n = PREFIX.sub("", n.strip())
    n = re.sub(r"\s*\[[A-Z]{3}\]\s*$", "", n).strip()
    return n


def prefix_of(n):
    """(seed, entry) from the '(3)' / '(Q)' prefix of a result name.

    The page prints how each player got into the draw exactly as the archive
    records it -- a seed number, or Q / WC / LL / PR / SE / Alt -- and the
    entry curve (features.ENTRY) reads both columns, so a reconstructed row
    carries them too.  Blanks when there is no prefix: main draw, unseeded.
    """
    m = PREFIX.match(n.strip())
    if not m:
        return "", ""
    tag = m.group(1)
    if tag.isdigit():
        return tag, ""
    return "", ("Alt" if tag.lower() == "alt" else tag.upper())


CTY = re.compile(r"\[([A-Z]{3})\]\s*$")


def cty_of(res):
    """The country code a page prints after its OPPONENT's name ("Nikola
    Slavic [SWE] d. Dahlin"), or "".  The page's own player has none."""
    if " d. " not in (res or ""):
        return ""
    for side in res.split(" d. ", 1):
        m = CTY.search(side.strip())
        if m:
            return m.group(1)
    return ""


def split_result(res):
    """(winner_text, loser_text, owner_won) from 'X d. Y'.

    Only the opponent carries a [CTY] tag, which is how the page's own player
    is identified without needing their full name.
    """
    sp = split_result_full(res)
    return sp[:3] if sp else None


def split_result_full(res):
    """split_result plus each side's (seed, entry) prefix."""
    if " d. " not in res:
        return None
    left, right = res.split(" d. ", 1)
    owner_won = "[" not in left
    return clean(left), clean(right), owner_won, prefix_of(left), prefix_of(right)


def load_sackmann():
    """name -> id for every player the archive knows.

    The main-tour and the qualifying and Challenger files since 2015, names
    with their whitespace normalised, and where one name carries two ids the
    one seen most RECENTLY wins: the archive itself splits a few players
    ("Lui Maxted" 210085, two rows in 2021; "Lui Maxted " 210747, seventeen
    to 2026, same birth date), and new matches belong to the active one.
    Until 2026-12-10 only the main tour was read, so a player whose first
    tour-level match came after the archive froze was minted a synthetic id
    -- 33 of 34 such players already had a real one with Challenger history
    (Krumich 209322, 131 rows).  The first fix read the qualifying files
    oldest first and kept the first id, which gave ten names their stale id
    (Jack Kennedy's 2026 US Open went to an id with one match in 2024).
    """
    seen = {}                                   # name -> {id: newest date}
    for pat in ("atp_matches_[0-9]*.csv", "atp_matches_qual_chall_[0-9]*.csv"):
        for p in sorted(glob.glob(os.path.join(SACK, pat))):
            if int(re.search(r"(\d{4})", os.path.basename(p)).group(1)) < 2015:
                continue
            for r in csv.DictReader(open(p)):
                d = r.get("tourney_date") or ""
                for who in ("winner", "loser"):
                    n = " ".join((r[f"{who}_name"] or "").split())
                    i = r[f"{who}_id"]
                    if n and i:
                        by = seen.setdefault(n, {})
                        if d > by.get(i, ""):
                            by[i] = d
    return {n: max(by, key=lambda i: (by[i], i)) for n, by in seen.items()}


def fold(n):
    """A name as a lookup key: case and punctuation do not identify anyone
    ("Niels Mcdonald" on one page, "Niels McDonald" in the archive)."""
    return re.sub(r"[^a-z0-9]", "", n.lower())


def load_players(path=None):
    """folded name -> {id: spelling} from the archive's player file.

    atp_players.csv lists every player the ATP ever gave an id, match or no
    match -- juniors and futures players included -- so a player new to the
    match files is usually there already.  Until 2026-12-12 the resolver read
    match files only, and a page player missing from them was minted even
    when this file had their real id: four Davis Cup players (Fu Wang Choi
    214379, Omar Kandil 214191, ...), and 58 of the 72 qualifying and
    Challenger players the supplement would have minted.
    """
    path = path or os.path.join(SACK, "atp_players.csv")
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            n = " ".join(f"{r['name_first']} {r['name_last']}".split())
            if n and r["player_id"]:
                out.setdefault(fold(n), {})[r["player_id"]] = n
    return out


def last_active():
    """id -> the newest date it appears anywhere in the archive since 2015:
    matches of every level, futures included, and the rankings.

    atp_players.csv carries no activity, so when one folded name has several
    ids (two Jakub Vrbas, 149107 last seen 2023 and 213551 ranked in 2026)
    this is what picks the one still playing.  Built only when a name is
    ambiguous: it reads about 60 MB.
    """
    act = {}

    def see(i, d):
        if i and d > act.get(i, ""):
            act[i] = d
    for p in glob.glob(os.path.join(SACK, "atp_matches_*.csv")):
        y = re.search(r"_(\d{4})\.csv$", p)
        if not y or int(y.group(1)) < 2015 or "doubles" in p:
            continue
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                d = r.get("tourney_date") or ""
                see(r.get("winner_id"), d)
                see(r.get("loser_id"), d)
    for p in glob.glob(os.path.join(SACK, "atp_rankings_*.csv")):
        if not re.search(r"_(20s|current)\.csv$", p):
            continue
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                see(r.get("player"), r.get("ranking_date") or "")
    return act


def mint_id(name):
    """A synthetic id for a player the archive has never seen: a hash of
    the folded name, so the same person gets the same id in every build.

    Until 2026-12-10 it was 900001 + the name's position in THIS build's
    sorted list of newcomers, and merge_previous keeps rows from earlier
    builds as they were -- so one debutant sorting first renumbered
    everyone, 900022 was Krumich, McDonald and Kandil at once, and six
    players were split across two ids.  Seven digits starting with 9,
    clear of the archive's six-digit ids.
    """
    import hashlib
    h = int(hashlib.sha1(fold(name).encode()).hexdigest(), 16)
    return f"9{h % 10**6:06d}"


class Names:
    """Every printed name -> (the archive's spelling, its id).  The one
    place a reconstructed row's player identity comes from, used for new
    rows and to re-key the rows kept from the previous file.

    In order: the exact name in the match files, a unique folded match in
    them, then the archive's player file (load_players), and only then a
    minted id.  Where one folded name has several ids, the one active most
    recently wins; a tie mints.  `ids=` (a test's own table) skips the
    player file unless `players=` is given too."""

    def __init__(self, ids=None, seed=(), players=None):
        self.players = (players if players is not None else
                        load_players() if ids is None else {})
        self.ids = load_sackmann() if ids is None else ids
        self._fold = {}
        for n, i in self.ids.items():
            self._fold.setdefault(fold(n), {})[i] = n
        self._act = None                     # last_active(), when needed
        # one spelling per minted player: the id is a hash of the FOLDED
        # name, so two spellings would share an id and the id gate would
        # refuse the file.  Seeded with the names already on disk, so the
        # spelling a player was first written under keeps winning.
        self._minted = {}
        for n in seed:
            self.canon(n)

    def candidates(self, name):
        """id -> spelling of every archive id this name could be."""
        k = fold(" ".join((name or "").split()))
        out = dict(self.players.get(k, {}))
        out.update(self._fold.get(k, {}))    # the match files' spelling wins
        return out

    def canon(self, name):
        name = " ".join((name or "").split())   # "Joaquin  Aguilar Cardozo "
        if name in self.ids:
            return name, self.ids[name]
        hit = self._fold.get(fold(name))
        if hit and len(hit) == 1:
            (i, n), = hit.items()
            return n, i
        cand = self.candidates(name)
        if len(cand) == 1:
            (i, n), = cand.items()
            return n, i
        if cand:
            if self._act is None:
                self._act = last_active()
            ranked = sorted(cand, key=lambda i: self._act.get(i, ""),
                            reverse=True)
            top = self._act.get(ranked[0], "")
            if top and top > self._act.get(ranked[1], ""):
                return cand[ranked[0]], ranked[0]
        name = self._minted.setdefault(fold(name), name)
        return name, mint_id(name)


def is_minted(i):
    """A synthetic id (mint_id), not one the archive issued."""
    return len(i or "") == 7 and i.startswith("9")


def key_to_name(ids):
    """TA url key -> Sackmann display name, e.g. CarlosAlcaraz -> Carlos Alcaraz."""
    return {re.sub(r"[^A-Za-z0-9]", "", n): n for n in ids}


def observed_names(rows=None):
    """TA url key -> full display name, learned from opponents' pages.

    A page prints its own player as a bare surname but prints opponents in
    full, so every player's full name is recoverable from somebody else's
    page.  Without this a player missing from the archive appears as both
    "Hewitt" and "Cruz Hewitt" and their matches split into two halves that
    never join.  `rows` (the raw-row ledger's) replaces the cached pages.
    """
    if rows is None:
        rows = (row for f in glob.glob(os.path.join(FRAGS, "*.js"))
                for row in parse(f))
    seen = {}
    for row in rows:
        k = row["opp_key"]
        if not k or k in seen:
            continue
        sp = split_result(row["result"])
        if sp:
            seen[k] = sp[1] if sp[2] else sp[0]
    return seen


def observed_iocs(rows, names):
    """Archive spelling of a player's name -> nationality, from the [CTY]
    tag every page prints after each opponent.

    The feed has no country column, and until 2026-12-12 clean() stripped
    the tag and nothing read it, so every player new since the archive froze
    had no country anywhere and the home curve skipped him (34 players, 23
    of their 54 slots at home).  A player's own page prints him bare, so his
    country comes from other pages, the same way observed_names learns his
    full name.  The newest row wins, for a player who changes federation.
    `rows` are page rows (parse_frag) or the ledger's.
    """
    rows = list(rows)
    k2n = key_to_name(names.ids)                 # archive spelling wins
    for k, n in observed_names(rows).items():    # then what other pages print
        k2n.setdefault(k, n)
    seen = {}
    for row in rows:
        tag = cty_of(row["result"])
        sp = split_result(row["result"]) if tag else None
        if not sp:
            continue
        opp = k2n.get(row["opp_key"]) or (sp[1] if sp[2] else sp[0])
        name = names.canon(opp)[0]
        d = row.get("day") or ta_date(row["date"])
        if d >= seen.get(name, ("",))[0]:
            seen[name] = (d, tag)
    return {n: t for n, (_d, t) in seen.items()}


def page_rows():
    """Every row of every cached page (tools/ta/frags), parsed."""
    return [row for f in sorted(glob.glob(os.path.join(FRAGS, "*.js")))
            for row in parse(f)]


def previous_names(path=None):
    """Every player name in the reconstruction already on disk (load.MANUAL
    unless a path is given)."""
    path = path or MANUAL
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return [r[f"{w}_name"] for r in csv.DictReader(fh)
                for w in ("winner", "loser") if r.get(f"{w}_name")]


def main():
    require_archive()
    names = Names(seed=previous_names())
    ids = names.ids
    k2n = key_to_name(ids)                       # archive spelling wins
    for k, n in observed_names().items():        # then what other pages print
        k2n.setdefault(k, n)
    sides, unknown_key, upcoming, prelim, nonmain = {}, set(), 0, 0, 0

    for f in sorted(glob.glob(os.path.join(FRAGS, "*.js"))):
        key = os.path.basename(f)[:-3]
        owner = k2n.get(key)
        if not owner:
            unknown_key.add(key)
        for row in parse(f):
            d = ta_date(row["date"])
            if d <= CUT:
                prelim += 1
                continue
            if not is_main_tour(row["tourney"]) or \
                    row["round"] not in MAIN_ROUNDS:
                nonmain += 1
                continue
            sp = split_result_full(row["result"])
            if not sp or not row["score"].strip():
                upcoming += 1
                continue
            wtxt, ltxt, owner_won, wpre, lpre = sp
            # the url key is exact; the printed name varies between pages
            opp = k2n.get(row["opp_key"]) or clean(ltxt if owner_won else wtxt)
            me = owner or clean(wtxt if owner_won else ltxt)
            opp, me = names.canon(opp)[0], names.canon(me)[0]
            mkey = (d, row["tourney"], row["round"], frozenset((me, opp)))
            mine, theirs = (wpre, lpre) if owner_won else (lpre, wpre)
            sides.setdefault(mkey, {})[me] = {
                "row": row, "won": owner_won, "opp": opp,
                "seed": mine[0], "entry": mine[1],
                "opp_seed": theirs[0], "opp_entry": theirs[1]}
    everyone = {n for v in sides.values() for n in v}
    everyone |= {s["opp"] for v in sides.values() for s in v.values()}
    ids = {n: names.canon(n)[1] for n in everyone}
    return sides, ids, dict(unknown=unknown_key, upcoming=upcoming,
                            prelim=prelim, nonmain=nonmain, names=names)


def qc_sides(rows, names, cut=None):
    """main(), for the qualifying/Challenger supplement, from the raw-row
    ledger (tools/ta/ledger.py) rather than today's pages.

    The same two-sided reconstruction, but the rows are chosen by qc_level
    and a match is keyed WITHOUT its event name: the ledger keeps rows from
    pages fetched months apart, and the site renames events in between
    ("Shanghai" became "Shanghai Masters"), so one match can sit on its two
    players' pages under two names.  Where a player's page shows a match
    twice, the newest page's version wins.  Returns (sides, ids, counts);
    each side carries the row's own tourney name and level.
    """
    cut = cut or require_archive()
    k2n = key_to_name(names.ids)                 # archive spelling wins
    for k, n in observed_names(rows).items():    # then what other pages print
        k2n.setdefault(k, n)
    sides, n = {}, dict(prelim=0, other=0, upcoming=0)
    for row in rows:
        d = row["day"]
        if d <= cut:
            n["prelim"] += 1
            continue
        lev = qc_level(row["tourney"], row["round"])
        if lev is None:
            n["other"] += 1
            continue
        sp = split_result_full(row["result"])
        if not sp or not row["score"].strip():
            n["upcoming"] += 1
            continue
        wtxt, ltxt, owner_won, wpre, lpre = sp
        opp = k2n.get(row["opp_key"]) or clean(ltxt if owner_won else wtxt)
        me = k2n.get(row["owner"]) or clean(wtxt if owner_won else ltxt)
        opp, me = names.canon(opp)[0], names.canon(me)[0]
        mkey = (d, row["round"], frozenset((me, opp)))
        old = sides.get(mkey, {}).get(me)
        if old and old["row"]["last_seen"] > row["last_seen"]:
            continue
        mine, theirs = (wpre, lpre) if owner_won else (lpre, wpre)
        sides.setdefault(mkey, {})[me] = {
            "row": row, "won": owner_won, "opp": opp, "level": lev,
            "seed": mine[0], "entry": mine[1],
            "opp_seed": theirs[0], "opp_entry": theirs[1]}
    everyone = {p for v in sides.values() for p in v}
    everyone |= {s["opp"] for v in sides.values() for s in v.values()}
    ids = {p: names.canon(p)[1] for p in everyone}
    return sides, ids, n


if __name__ == "__main__":
    sides, ids, stats = main()
    both = sum(1 for v in sides.values() if len(v) == 2)
    print(f"post-{CUT} matches seen : {len(sides)}")
    print(f"  both sides present   : {both}")
    print(f"  one side only        : {len(sides)-both}")
    print(f"  skipped (pre-cutoff) : {stats['prelim']}")
    print(f"  skipped (non-main)   : {stats['nonmain']}")
    print(f"  skipped (no score)   : {stats['upcoming']}")
    print(f"  frag keys not in Sackmann: {len(stats['unknown'])}")
    ev = {}
    for (d, t, _r, _p) in sides:
        ev[(d, t)] = ev.get((d, t), 0) + 1
    for k in sorted(ev):
        print(f"    {k[0]}  {k[1]:<28} {ev[k]:4}")
