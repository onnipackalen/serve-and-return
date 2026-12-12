"""Runs in the browser (Pyodide): restore the snapshot tools/build_site.py
made, then answer the page's /api/... calls with app.ROUTES -- the same
functions `python3 tennis.py app` serves.  Nothing here computes a number."""
import gzip
import json
import os
import pickle
import sys
import types
from urllib.parse import parse_qs

for _name in ("webbrowser",):          # app.py imports it to open a browser tab
    if _name not in sys.modules:
        try:
            __import__(_name)
        except Exception:               # noqa: BLE001
            sys.modules[_name] = types.ModuleType(_name)


def boot():
    import app
    with gzip.open("state.pkl.gz", "rb") as fh:
        snap = pickle.load(fh)
    app.STATE = snap["STATE"]
    for mod, attrs in snap["caches"].items():
        m = __import__(mod)
        for k, v in attrs.items():
            cur = getattr(m, k, None)
            # mutate in place where the module already holds the object:
            # other modules may have imported it (rule 18)
            if isinstance(cur, dict) and isinstance(v, dict):
                cur.clear()
                cur.update(v)
            elif isinstance(cur, list) and isinstance(v, list):
                cur[:] = v
            elif isinstance(cur, set) and isinstance(v, set):
                cur.clear()
                cur.update(v)
            else:
                setattr(m, k, v)
    # load.data_asof scans the archive CSVs, which this copy does not have;
    # its answer from the build is already in the snapshot (price._DATA_END)
    import load
    import price
    end = price._DATA_END[0] if price._DATA_END else None
    load.data_asof = price.data_asof = lambda *a, **k: end
    # no command line behind this copy (the text says what is missing, not
    # what to run), and nothing to store: /api/meta says static, /api/news
    # read_only -- as tools/build_site.py asked its checked questions
    price.STATIC = True
    import news
    news.log_applied = lambda row: False
    return json.dumps({"built": snap.get("built"), "players": len(app.STATE.book.names)})


def call(path, query):
    import app
    fn = app.ROUTES.get(path)
    if fn is None:
        return json.dumps({"status": 404, "body": {"error": "not found"}})
    try:
        body = fn(parse_qs(query or ""))
        return json.dumps({"status": 200, "body": body}, default=float)
    except ValueError as e:
        return json.dumps({"status": 400, "body": {"error": str(e)}})
    except Exception as e:              # noqa: BLE001
        return json.dumps({"status": 500, "body": {"error": f"{type(e).__name__}: {e}"}})
