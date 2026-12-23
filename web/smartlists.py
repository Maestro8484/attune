"""Attune auto-playlists — user-defined smart-playlist RULES (MusicBee parity).

Studio already has fixed Smart Views (loved / top-rated / recent / …). This adds the
open-ended version: a rule set the user builds and saves, evaluated live against the
library every time it's opened, so it stays current as ratings/plays change.

A rule set is JSON:
    {
      "match": "all" | "any",            # AND vs OR across conditions
      "conditions": [ {field, op, value}, ... ],
      "sort": "<field>", "desc": bool,   # optional
      "limit": int                        # optional (0/absent = no cap)
    }

Evaluation runs over the SAME in-memory LibraryIndex arrays studio.py/userdata.py fill
(rating, plays, loved, date_added, last_played, year, genre tags, artist, album, title,
seconds, analyzed) — no per-row DB or tag I/O, so a 21k-track library evaluates in a few ms.

Saved sets live in a `smartlists` table, additive and OUTSIDE db.py's SCHEMA_VERSION guard
(same rationale as usermeta: user data must survive a features rebuild).

Endpoints:
  GET  /api/smartlist/list                 -> [{id,name,rules}]
  POST /api/smartlist/save {id?,name,rules}-> {id}
  POST /api/smartlist/delete {id}
  POST /api/smartlist/preview {rules}       -> {rows,total}   (evaluate without saving)
  GET  /api/smartlist/open?id=              -> {name,rules,rows,total}
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time

from flask import Blueprint, jsonify, request

# field -> (kind, accessor(lib, i)).  kind drives which operators are legal + how compared.
FIELDS = {
    "rating":      ("num",  lambda lib, i: lib.rating[i]),
    "plays":       ("num",  lambda lib, i: lib.plays[i]),
    "year":        ("num",  lambda lib, i: lib.year[i]),
    "length":      ("num",  lambda lib, i: lib.seconds[i]),          # seconds
    "loved":       ("bool", lambda lib, i: bool(lib.loved[i])),
    "analyzed":    ("bool", lambda lib, i: bool(lib.analyzed[i])),
    "missing":     ("bool", lambda lib, i: bool(lib.missing[i])),
    "added":       ("date", lambda lib, i: lib.date_added[i]),       # epoch secs
    "last_played": ("date", lambda lib, i: lib.last_played[i]),
    "artist":      ("text", lambda lib, i: lib.artist[i]),
    "album":       ("text", lambda lib, i: lib.album[i]),
    "title":       ("text", lambda lib, i: lib.title[i]),
    "genre":       ("tags", lambda lib, i: lib.gtags[i]),            # list of tag strings
    # a song rated high or loved and not played in a year, or ever: the index's own test
    # (studio.LibraryIndex.rediscover), so the side column's list and a rule agree
    "rediscover":  ("bool", lambda lib, i: bool(lib.rediscover(i))),
}

# The Earfeel units (Pulse, Glow, Heat, Voice, Grain, or whatever the engine's file names)
# are rule fields too: "earfeel:heat". Their value is where the song sits in this library,
# 0 to 100, the number the song list's Earfeel columns show. They are not in FIELDS because
# which units exist is the library's business, not this module's; a library with no Earfeel
# scores has none, and under a rule on one no song passes.
EARFEEL_PREFIX = "earfeel:"
_EARFEEL_NAME = re.compile("^[a-z][a-z0-9_]{0,23}$")


def _earfeel_get(name):
    def get(lib, i):
        ef = getattr(lib, "earfeel", None)
        names = getattr(lib, "earfeel_names", None) or []
        if ef is None or name not in names:
            return None
        return int(round(float(ef[i][names.index(name)]) * 100))
    return get


def _field(field):
    """(kind, getter) for a rule field, or None when there is no such field."""
    if not isinstance(field, str):
        return None
    if field in FIELDS:
        return FIELDS[field]
    if (isinstance(field, str) and field.startswith(EARFEEL_PREFIX)
            and _EARFEEL_NAME.match(field[len(EARFEEL_PREFIX):])):
        return ("feel", _earfeel_get(field[len(EARFEEL_PREFIX):]))
    return None

NUM_OPS = {"eq", "ne", "gte", "lte", "gt", "lt", "between"}
TEXT_OPS = {"is", "is_not", "contains", "not_contains", "starts", "ends"}
BOOL_OPS = {"is"}
DATE_OPS = {"in_last_days", "not_in_last_days", "before_days", "gte", "lte"}


def _readonly_uri(path):
    """file: URI for a read-only sqlite3 connect (mode=ro), with the path ESCAPED.
    f"file:{path}?mode=ro" is wrong for any path holding a '#' or a '?': sqlite3
    reads the '#' as the start of a fragment and silently opens a brand-new empty
    database somewhere else, so a real library reads as having no tracks in it.
    Same fix as web/app.py's _readonly_uri (web/app.py:175); duplicated here, not
    imported, because this module is self-contained by design (no intra-web imports,
    nothing under web/ imports src/db.py) and the frozen build loads every web/ and
    src/ module by explicit path, not via sys.path, so a new shared module would need
    build.py/Attune.spec updated to ship it -- out of scope for this fix."""
    from pathlib import Path
    return Path(os.path.abspath(path)).as_uri() + "?mode=ro"


def _ensure_schema(db_path):
    con = sqlite3.connect(db_path, timeout=30)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("""CREATE TABLE IF NOT EXISTS smartlists (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            name    TEXT UNIQUE,
            rules   TEXT,
            created INTEGER
        )""")
        con.commit()
    finally:
        con.close()


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


MAX_RULES = 60          # rules in one rule set sent with a request
MAX_VALUES = 300        # values in all its "any of" lists together


def check_size(rules):
    """Raise ValueError when a rule set sent with a request is too big to try against every
    song while the window waits. Not applied to an auto-playlist kept in the library."""
    conds = rules.get("conditions") or []
    if len(conds) > MAX_RULES:
        raise ValueError(f"a filter takes at most {MAX_RULES} rules, and this one has {len(conds)}")
    values = sum(len(c.get("value")) for c in conds
                 if isinstance(c, dict) and isinstance(c.get("value"), (list, tuple)))
    if values > MAX_VALUES:
        raise ValueError(f"a filter takes at most {MAX_VALUES} values in its lists, and this one has {values}")


def _limit(v):
    """The "limit" of a rule set as a whole number, 0 for none. Raises ValueError."""
    if v in (None, "", False):
        return 0
    try:
        f = float(v)
        if f != f or f in (float("inf"), float("-inf")):
            raise ValueError
        return int(f)
    except (TypeError, ValueError):
        raise ValueError("limit must be a whole number")


def _make_num(field, op, val, get):
    if op not in NUM_OPS:
        raise ValueError(f"op {op!r} not valid for {field}")
    if op == "between":
        lo, hi = (val if isinstance(val, (list, tuple)) and len(val) == 2 else (0, 0))
        lo, hi = _num(lo), _num(hi)
        return lambda lib, i: lo <= get(lib, i) <= hi
    rhs = _num(val)
    cmp = {"eq": lambda x: x == rhs, "ne": lambda x: x != rhs,
           "gte": lambda x: x >= rhs, "lte": lambda x: x <= rhs,
           "gt": lambda x: x > rhs, "lt": lambda x: x < rhs}[op]
    return lambda lib, i: cmp(get(lib, i))


def _make_predicate(cond):
    """Compile one condition dict into a fn(lib, i)->bool. Raises ValueError on a bad rule."""
    if not isinstance(cond, dict):
        raise ValueError("each rule must have a field, an op and a value")
    field = cond.get("field")
    op = cond.get("op")
    val = cond.get("value")
    found = _field(field)
    if found is None:
        raise ValueError(f"unknown field: {field!r}")
    kind, get = found

    if kind == "feel":
        # a number like any other, except that a song with no score never passes
        inner = _make_num(field, op, val, get)
        return lambda lib, i: get(lib, i) is not None and inner(lib, i)

    if kind == "num":
        return _make_num(field, op, val, get)

    if kind == "bool":
        want = val in (True, "true", "1", 1, "yes")
        return lambda lib, i: get(lib, i) == want

    if kind == "date":
        # values are "days ago" style; compare against now at eval time.
        days = _num(val)
        if op in ("in_last_days", "not_in_last_days"):
            neg = op == "not_in_last_days"
            def pred(lib, i, days=days, neg=neg):
                t = get(lib, i)
                if not t:
                    return neg              # never-played counts as "not in last N"
                within = (time.time() - t) <= days * 86400
                return (not within) if neg else within
            return pred
        if op == "before_days":            # older than N days
            return lambda lib, i: bool(get(lib, i)) and (time.time() - get(lib, i)) > days * 86400
        # gte/lte on raw epoch (rarely used directly)
        rhs = _num(val)
        return (lambda lib, i: get(lib, i) >= rhs) if op == "gte" \
            else (lambda lib, i: get(lib, i) <= rhs)

    if kind == "tags":
        # A list of values means any of them (2026-12-19, for the mix filter's "Genre is any
        # of"); one value is what it always was.
        needles = ([str(v or "").casefold() for v in val] if isinstance(val, (list, tuple))
                   else [str(val or "").casefold()])
        if op in ("contains", "is"):
            # membership / substring across the multi-valued genre tags
            def pred(lib, i, needles=needles, exact=(op == "is")):
                for t in get(lib, i):
                    tc = t.casefold()
                    for needle in needles:
                        if (tc == needle) if exact else (needle in tc):
                            return True
                return False
            return pred
        if op == "not_contains":
            inner = _make_predicate({"field": "genre", "op": "contains", "value": val})
            return lambda lib, i: not inner(lib, i)
        raise ValueError(f"op {op!r} not valid for genre")

    # text
    if op not in TEXT_OPS:
        raise ValueError(f"op {op!r} not valid for {field}")
    needle = str(val or "").casefold()
    def tpred(lib, i, op=op, needle=needle):
        s = str(get(lib, i) or "").casefold()
        if op == "is":            return s == needle
        if op == "is_not":        return s != needle
        if op == "contains":      return needle in s
        if op == "not_contains":  return needle not in s
        if op == "starts":        return s.startswith(needle)
        if op == "ends":          return s.endswith(needle)
        return False
    return tpred


def fields_used(rules):
    """The set of fields a rule set tests."""
    return {c.get("field") for c in (rules.get("conditions") or []) if isinstance(c, dict)}


_OP_WORDS = {"eq": "is {v}", "ne": "is not {v}", "gte": "is {v} or more", "lte": "is {v} or less",
             "gt": "is over {v}", "lt": "is under {v}", "is": "is {v}", "is_not": "is not {v}",
             "contains": "contains {v}", "not_contains": "does not contain {v}",
             "starts": "starts with {v}", "ends": "ends with {v}",
             "in_last_days": "in the last {v} days", "not_in_last_days": "not in the last {v} days",
             "before_days": "more than {v} days ago"}
_FIELD_WORDS = {"plays": "play count", "added": "date added", "last_played": "last played",
                "length": "length in seconds"}
# a yes-or-no field that reads better as a clause of its own than as "<name>" or "not <name>"
_BOOL_WORDS = {"rediscover": ("it is a favorite not played in a year",
                              "it is not a favorite left unplayed for a year")}


def describe(rules):
    """A rule set in plain words, for the mix bar and for the sentence that says why a list
    stopped: "year is 2011 or more and rating is 4 or more"."""
    def num(v):
        f = _num(v)
        return str(int(f)) if f == int(f) else str(f)

    parts = []
    for c in rules.get("conditions") or []:
        if not isinstance(c, dict):
            continue
        field, op, v = c.get("field"), c.get("op"), c.get("value")
        kind = (_field(field) or ("text",))[0]
        name = _FIELD_WORDS.get(field, str(field))
        if kind == "feel":
            kind, name = "num", field[len(EARFEEL_PREFIX):].capitalize()
        if kind == "bool":
            yes = v in (True, "true", "1", 1, "yes")
            if field in _BOOL_WORDS:
                parts.append(_BOOL_WORDS[field][0 if yes else 1])
            else:
                parts.append(name if yes else f"not {name}")
            continue
        if field == "year":
            # a year reads as a year: "2011 or later", and a range that starts at 1 is how
            # "up to 1979" is asked without letting in the songs that have no year (0)
            if op == "between" and isinstance(v, (list, tuple)) and len(v) == 2 and _num(v[0]) <= 1:
                parts.append(f"year is {num(v[1])} or earlier")
                continue
            if op in ("gte", "lte") and not isinstance(v, (list, tuple)):
                parts.append(f"year is {num(v)} or " + ("later" if op == "gte" else "earlier"))
                continue
        if op == "between" and isinstance(v, (list, tuple)) and len(v) == 2:
            parts.append(f"{name} is {num(v[0])} to {num(v[1])}")
            continue
        if isinstance(v, (list, tuple)):
            shown = " or ".join(str(x) for x in v)
        else:
            shown = num(v) if kind in ("num", "date") else str(v)
        parts.append(f"{name} " + _OP_WORDS.get(op, str(op) + " {v}").format(v=shown))
    joiner = " or " if (rules.get("match") or "all") == "any" else " and "
    words = joiner.join(parts) or "every song"
    if int(rules.get("limit") or 0) > 0:
        words += f", the first {int(rules['limit'])}"
    return words


def evaluate(lib, rules):
    """Return a list of pool indices matching `rules`, sorted+limited. Raises ValueError."""
    conds = rules.get("conditions") or []
    if not isinstance(conds, list):
        raise ValueError("conditions must be a list")
    preds = [_make_predicate(c) for c in conds]
    match_any = (rules.get("match") or "all") == "any"

    if not preds:
        idxs = list(range(lib.n))
    else:
        idxs = []
        for i in range(lib.n):
            if match_any:
                ok = any(p(lib, i) for p in preds)
            else:
                ok = all(p(lib, i) for p in preds)
            if ok:
                idxs.append(i)

    # Sort on the RAW field value with honest asc/desc — NOT lib.SORTS, whose rating/plays/
    # added keys are negated so the library table shows "best first" by default; reusing them
    # here would invert the editor's explicit ascending/descending choice.
    sort = rules.get("sort")
    found = _field(sort) if isinstance(sort, str) else None
    if found:
        kind, get = found
        if kind == "feel":                    # a song with no score goes last, either way round
            worst = -1 if rules.get("desc") else 101
            keyf = lambda i: (worst if get(lib, i) is None else get(lib, i))
        elif kind == "tags":
            keyf = lambda i: (get(lib, i)[0].casefold() if get(lib, i) else "￿")
        elif kind == "text":
            keyf = lambda i: (str(get(lib, i)) or "￿").casefold()
        else:                                  # num / date / bool: sort on the number itself
            keyf = lambda i: get(lib, i)
        idxs.sort(key=keyf, reverse=bool(rules.get("desc")))
    elif isinstance(sort, str) and sort in lib.SORTS:                     # any other saved key: fall back to table order
        idxs.sort(key=lambda i: lib.SORTS[sort](lib, i), reverse=bool(rules.get("desc")))
    limit = _limit(rules.get("limit"))
    if limit > 0:
        idxs = idxs[:limit]
    return idxs


def register(app, ctx):
    """ctx: dict(db_path, lib, locked)."""
    lib = ctx["lib"]
    db_path = ctx["db_path"]
    locked = ctx["locked"]
    _ensure_schema(db_path)
    bp = Blueprint("smartlists", __name__)

    def _rows(idxs):
        return [lib.row(i) for i in idxs]

    @bp.get("/api/smartlist/list")
    def sl_list():
        con = sqlite3.connect(_readonly_uri(db_path), uri=True)
        try:
            out = [{"id": r[0], "name": r[1], "rules": json.loads(r[2] or "{}")}
                   for r in con.execute("SELECT id,name,rules FROM smartlists ORDER BY name")]
        finally:
            con.close()
        return jsonify(smartlists=out)

    @bp.post("/api/smartlist/preview")
    @locked
    def sl_preview():
        body = request.get_json(silent=True) or {}
        rules = body.get("rules")
        if not isinstance(rules, dict):
            return jsonify(error="expected {rules:{...}}"), 400
        try:
            idxs = evaluate(lib, rules)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        cap = min(len(idxs), 500)
        return jsonify(total=len(idxs), rows=_rows(idxs[:cap]),
                       ids=idxs)       # full id list so the client can queue/export all

    @bp.get("/api/smartlist/open")
    @locked
    def sl_open():
        try:
            sid = int(request.args.get("id", ""))
        except ValueError:
            return jsonify(error="bad id"), 400
        con = sqlite3.connect(_readonly_uri(db_path), uri=True)
        try:
            row = con.execute("SELECT name,rules FROM smartlists WHERE id=?", (sid,)).fetchone()
        finally:
            con.close()
        if not row:
            return jsonify(error="not found"), 404
        rules = json.loads(row[1] or "{}")
        try:
            idxs = evaluate(lib, rules)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        cap = min(len(idxs), 500)
        return jsonify(id=sid, name=row[0], rules=rules,
                       total=len(idxs), rows=_rows(idxs[:cap]), ids=idxs)

    @bp.post("/api/smartlist/save")
    @locked
    def sl_save():
        body = request.get_json(silent=True) or {}
        name = (body.get("name") or "").strip()
        rules = body.get("rules")
        if not name or not isinstance(rules, dict):
            return jsonify(ok=False, error="name and rules required"), 400
        try:
            evaluate(lib, rules)          # validate the rules before persisting
        except ValueError as e:
            return jsonify(ok=False, error=str(e)), 400
        rj = json.dumps(rules)
        con = sqlite3.connect(db_path, timeout=30)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            sid = body.get("id")
            if sid:
                con.execute("UPDATE smartlists SET name=?, rules=? WHERE id=?",
                            (name, rj, int(sid)))
            else:
                # Deliberately NOT "INSERT OR REPLACE": a name collision on a brand-new
                # smart list most likely means the user meant to edit an EXISTING one
                # (and should pick it from the list / pass its id), not silently blow
                # away whatever already had that name. Surface a clear 400 instead.
                try:
                    cur = con.execute(
                        "INSERT INTO smartlists(name,rules,created) VALUES(?,?,?)",
                        (name, rj, int(time.time())))
                except sqlite3.IntegrityError:
                    return jsonify(ok=False,
                                    error=f"a smart playlist named {name!r} already exists"), 400
                sid = cur.lastrowid
            con.commit()
        except sqlite3.Error as e:
            return jsonify(ok=False, error=str(e)), 500
        finally:
            con.close()
        return jsonify(ok=True, id=int(sid))

    @bp.post("/api/smartlist/delete")
    def sl_delete():
        body = request.get_json(silent=True) or {}
        try:
            sid = int(body.get("id"))
        except (TypeError, ValueError):
            return jsonify(ok=False, error="bad id"), 400
        con = sqlite3.connect(db_path, timeout=30)
        try:
            con.execute("DELETE FROM smartlists WHERE id=?", (sid,))
            con.commit()
        finally:
            con.close()
        return jsonify(ok=True)

    app.register_blueprint(bp)
