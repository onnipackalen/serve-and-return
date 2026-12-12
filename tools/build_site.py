#!/usr/bin/env python3
"""Build the public, static copy of the app: the model's own Python running in
the visitor's browser (Pyodide), on a snapshot of the state app.py loads.

    python3 tools/build_site.py [OUT]        default OUT: ../Tennis-site

Nothing here computes a number.  It loads the State exactly as app.py does,
asks every route a spread of questions so the modules fill their caches, and
pickles the State and those caches.  In the browser, site/web_boot.py
restores them and answers the page's /api/... calls with app.ROUTES -- the
same functions the local server calls (app.py's first design rule).

What is published, so it is a decision rather than an accident: the model's
ratings, the match log the app reads (results and serve totals, from Jeff
Sackmann's archive, CC BY-NC-SA 4.0, and rows rebuilt from tennisabstract.com),
and the weather around the as-of date.  The page credits them and is
read-only (POST routes answer an error).  This writes to OUT, never into
this repository: the code repository holds no data (NOTICE).

What is NOT published: the player news on file (data/news.json holds the
reports its owner pasted in, which NOTICE grants nothing to publish -- the
copy ships an empty store, its questions are asked without them, and its
page hides the news panel it could not use), and nothing the build asks is
written to the news log.  The copy runs with price.STATIC set, so its text
names no command a visitor could not run; the questions here are asked the
same way, so the checked answers are the copy's own.

Also writes cache/tennis-site-golden.json: the local answers to a fixed set
of questions, for checking the browser copy against them.
"""
import base64
import datetime as dt
import gzip
import json
import os
import pickle
import shutil
import sys
import time
from urllib.parse import parse_qs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "..", "Tennis-site"))
HERE = os.path.dirname(os.path.abspath(__file__))
SITE_SRC = os.path.join(HERE, "site")
WEATHER_DAYS = 60          # weather kept around the as-of date (prices are for now)

import app                                                      # noqa: E402
import news as N                                                # noqa: E402
import price as P                                               # noqa: E402

# the copy's own conditions (see the docstring): no command line, no news
P.STATIC = True
_NEWS_ON_FILE = len(N._load())
N._load = lambda: {}
N.log_applied = lambda row: False

t0 = time.time()
app.STATE = app.State(verbose=False)
while app.STATE.feats is None and app.STATE.feats_error is None:
    time.sleep(0.2)
S = app.STATE
print(f"state: {len(S.book.names):,} players, {len(S.matches):,} matches, "
      f"as of {P.asof_date(S.book)} ({time.time() - t0:.0f}s)")

# ---- the ratings a live price at a running event is priced from (price.
# Book.before): the browser has no archive to derive them, so every event
# still running as of the as-of day ships its own -- with serve stats or
# without, since every pair at a running event prices from before it began
import collections                                              # noqa: E402
import features as F                                            # noqa: E402
_starts = collections.Counter()
for m in S.matches:
    d = F._day(m.tourney_date)
    if 0 <= S.book.asof - d <= 21:
        _starts[d] += 1
for d in sorted(_starts):
    S.book.before(d)
print(f"pre-event ratings shipped for {len(S.book._before)} event start(s): "
      + ", ".join(str(P.asof_date(b)) for b in S.book._before.values()))

# ---- questions: warm every cache a route can fill, and record the answers
top = [r["id"] for r in S.roster if r["pts"] >= 1500][:8]
thin = [r["id"] for r in S.roster if r["pts"] < 50][:2]
venues = ["Wimbledon", "Roland Garros", "Australian Open", "Us Open", "Paris"]
qs = [("/api/meta", ""), ("/api/variables", ""),
      ("/api/players", "min_pts=1500&limit=400"), ("/api/players", "min_pts=0&limit=400"),
      ("/api/players", "q=sinner&min_pts=1500"), ("/api/players", "q=alkaraz&min_pts=1500"),
      ("/api/players", "surface=clay&sort=serve&min_pts=500")]
for pid in top + thin:
    qs += [("/api/player", f"id={pid}"), ("/api/player", f"id={pid}&at=Wimbledon"),
           ("/api/news", f"id={pid}")]
pairs = list(zip(top[0::2], top[1::2])) + ([(thin[0], top[0])] if thin else [])
for a, b in pairs:
    for surf, bo, at in [("hard", 3, ""), ("clay", 5, "Roland Garros"), ("grass", 5, "Wimbledon"),
                         ("", 3, ""), ("hard", 3, "Paris")]:
        q = f"a={a}&b={b}&surface={surf}&best_of={bo}" + (f"&at={at}" if at else "")
        qs += [("/api/price", q), ("/api/price", q + "&curves=0"), ("/api/sim", q)]
# and one pair at the newest event with serve stats, so the in-event update
# (priced from the shipped pre-event ratings) is among the checked answers.
# Asked without a round it is priced as the event's group stage when every
# row there is labelled RR (the Davis Cup Finals are), which banks nothing;
# asked as a knockout match it must bank the run, or the update is broken
# (#37).  The Totals tab is asked too: it prices from the same inputs.
_ev = [m for m in S.matches if m.has_stats and _starts and F._day(m.tourney_date) == max(_starts)]
_banked = None
if _ev:
    _n = collections.Counter(p for m in _ev for p in (m.w_id, m.l_id))
    (_a, _), (_b, _) = _n.most_common(2)
    if _a in S.book.names and _b in S.book.names:
        from urllib.parse import quote
        _q = f"a={_a}&b={_b}&surface=hard&best_of=3&at={quote(_ev[0].tname)}"
        _banked = _q + "&round=KO&curves=0"
        qs += [("/api/price", _q), ("/api/price", _q + "&curves=0"),
               ("/api/price", _banked), ("/api/sim", _q + "&round=KO")]
# the tournament box: every name the page must resolve as the price does
# (#27), the two spellings of one event (#17), a miss and a blank
from urllib.parse import quote                                  # noqa: E402
for _at in ["Rome", "Indian Wells", "Miami", "Monte Carlo", "Madrid", "Canada",
            "Cincinnati", "Shanghai", "Paris", "Roland-Garros", "Monte-Carlo",
            "Queen's", "'s-Hertogenbosch", "Winston-Salem", "Halle Open",
            "Nextgen Finals", "Next Gen Finals", "Davis Cup Finals",
            "Atlantis Open", ""]:
    qs.append(("/api/venue", f"at={quote(_at)}"))
golden = []
for path, q in qs:
    try:
        out = app.ROUTES[path](parse_qs(q))
        golden.append({"path": path, "q": q, "ok": True,
                       "json": json.loads(json.dumps(out, default=float))})
    except Exception as e:                                      # noqa: BLE001
        golden.append({"path": path, "q": q, "ok": False, "error": f"{type(e).__name__}: {e}"})
print(f"asked {len(qs)} questions ({sum(not g['ok'] for g in golden)} errors)")
if _banked:
    _g = next(g for g in golden if g["path"] == "/api/price" and g["q"] == _banked)
    assert _g["ok"] and _g["json"].get("event_update"), (
        f"the knockout question at the running event banked nothing: {_g}")
_miss = [g["q"] for g in golden if g["path"] == "/api/venue"
         and not (g["ok"] and (g["json"]["ok"]
                               or g["json"]["query"] in ("Atlantis Open", "")))]
assert not _miss, f"tournament names /api/venue does not resolve: {_miss}"

# ---- the snapshot: the State plus every module cache those questions filled
SKIP = {("price", "_FP"), ("price", "_FC"), ("weights", "_FP")}   # read from the shipped json
caches = {}
for name, mod in sorted(sys.modules.items()):
    f = getattr(mod, "__file__", None) or ""
    if not f.startswith(ROOT + os.sep) or os.path.dirname(f) != ROOT:
        continue
    # every module-level container, not only the _private caches: some tables
    # filled from the archive are public names (load.BIRTHDAYS), and a
    # constant restored to its own value is a no-op
    for k, v in vars(mod).items():
        if (not k.startswith("__") and (name, k) not in SKIP
                and isinstance(v, (dict, list, set)) and len(v)):
            caches.setdefault(name, {})[k] = v
# the copy ships neither file these two tables are read from (#44), so they
# must be in the snapshot: the questions above fill both
assert caches.get("load", {}).get("BIRTHDAYS"), "the questions left load.BIRTHDAYS empty"
assert (caches.get("features", {}).get("_TRAITS")
        or not os.path.exists("data/player_traits.json")), \
    "the questions never read data/player_traits.json into features._TRAITS"
w = caches.get("weather", {}).get("_C")
if w:
    asof = P.asof_date(S.book)
    lo = (asof - dt.timedelta(days=WEATHER_DAYS)).strftime("%Y%m%d")
    hi = (asof + dt.timedelta(days=WEATHER_DAYS)).strftime("%Y%m%d")

    def trim(node):
        if isinstance(node, dict):
            keys = list(node)
            datey = [k for k in keys if isinstance(k, str) and len(k.replace("-", "")) == 8
                     and k.replace("-", "").isdigit()]
            if datey and len(datey) > len(keys) / 2:
                return {k: v for k, v in node.items()
                        if not (k in datey and not lo <= k.replace("-", "") <= hi)}
            return {k: trim(v) for k, v in node.items()}
        return node
    caches["weather"]["_C"] = trim(w)

snap = {"STATE": S, "caches": caches, "built": dt.datetime.now().isoformat(timespec="seconds"),
        "python": sys.version.split()[0]}
os.makedirs(OUT, exist_ok=True)
raw = pickle.dumps(snap, protocol=5)
with gzip.open(os.path.join(OUT, "state.pkl.gz"), "wb", compresslevel=9) as fh:
    fh.write(raw)
print(f"snapshot: {len(raw) / 1e6:.1f} MB raw, "
      f"{os.path.getsize(os.path.join(OUT, 'state.pkl.gz')) / 1e6:.1f} MB gzipped; caches "
      + ", ".join(f"{m}.{k}" for m, d in caches.items() for k in d))

# ---- the code and the small files it reads at import or per request
text, binary = {}, {}
for fn in sorted(os.listdir(ROOT)):
    if fn.endswith(".py"):
        text[fn] = open(fn, encoding="utf-8").read()
# Not data/birthdays.json or data/player_traits.json: the snapshot already
# holds both tables (load.BIRTHDAYS, features._TRAITS), and their loaders
# return early when those are filled -- 1.7 MB of every first visit (#44).
for fn in ["fitted_params.json", "fitted_curves.json", "tour_avg.json", "confidence_model.json",
           "gamesgrid.json", "data/market_check.json"]:
    if os.path.exists(fn):
        text[fn] = open(fn, encoding="utf-8").read()
text["data/news.json"] = "{}"           # never the owner's reports (docstring)
if _NEWS_ON_FILE:
    print(f"news: {_NEWS_ON_FILE} report(s) on file stay local; the copy ships none")
for fn in ["matchgrid.npz"]:
    binary[fn] = base64.b64encode(open(fn, "rb").read()).decode("ascii")
text["web_boot.py"] = open(os.path.join(SITE_SRC, "web_boot.py"), encoding="utf-8").read()
with open(os.path.join(OUT, "model.json"), "w") as fh:
    json.dump({"text": text, "binary": binary, "built": snap["built"]}, fh)

# ---- the page: web/ as served by app.py, with paths made relative, the
# fetch shim in front of app.js, and the credits
html = open("web/index.html", encoding="utf-8").read()
html = html.replace('href="/style.css"', 'href="style.css"')
html = html.replace('<script src="/app.js"></script>',
                    '<script src="static-api.js"></script>\n<script src="app.js"></script>')
assert 'src="static-api.js"' in html, "web/index.html no longer loads /app.js the way this expects"
credits = open(os.path.join(SITE_SRC, "credits.html"), encoding="utf-8").read()
html = html.replace("</body>", credits + "\n</body>")
# the news panel stores a report on its owner's machine; here it could only
# end in the 405 static-api.js answers, after the visitor had filled it in
# (two rules: a browser without :has() drops a whole rule that uses it)
html = html.replace("</head>", "<style>#newsbox { display: none !important; }\n"
                    "h3:has(+ #newsbox) { display: none !important; }</style>\n"
                    "</head>", 1)
assert "#newsbox" in html, "web/index.html has no </head> to put the copy's style in"
open(os.path.join(OUT, "index.html"), "w", encoding="utf-8").write(html)
for fn in ("style.css", "app.js"):
    shutil.copy(os.path.join("web", fn), os.path.join(OUT, fn))
for fn in ("static-api.js", "worker.js"):
    shutil.copy(os.path.join(SITE_SRC, fn), os.path.join(OUT, fn))
open(os.path.join(OUT, ".nojekyll"), "w").close()
with open(os.path.join(OUT, "README.md"), "w", encoding="utf-8") as fh:
    fh.write(f"""# Serve & Return, in the browser

A tennis match pricing model you can use without installing anything:
**https://onnipackalen.github.io/tennis/**. Type two players and it prices
the match. The model's own Python runs in your browser (Pyodide), on a
snapshot of its ratings as of {P.asof_date(S.book)}.

This repository is the built site only. It is made by `tools/build_site.py`
in the code repository, https://github.com/onnipackalen/serve-and-return,
so don't edit these files by hand.

## Licences

- Code: MIT, from serve-and-return.
- Data: `state.pkl.gz` and `model.json` hold ratings and match records
  derived from Jeff Sackmann's ATP archive, which is licensed CC BY-NC-SA 4.0
  (https://creativecommons.org/licenses/by-nc-sa/4.0/). They are shared under
  the same licence: free, non-commercial, with credit. Recent results come
  from tennisabstract.com and weather from Open-Meteo (ERA5).

For study only. Not betting advice.
""")
with open(os.path.join(ROOT, "cache", "tennis-site-golden.json"), "w") as fh:
    json.dump(golden, fh)
print(f"wrote {OUT} ({time.time() - t0:.0f}s)")
