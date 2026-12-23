"""The time capsules: a library made by any published version still works in today's code.

Joe's hard rule, 2026-12-21: "previous scans and fingerprinting shall never be broken in
future updates or releases" (workspace CLAUDE.md, section 1a; TODO.md row 91).

tests/fixtures/capsules/ holds one small library per published version, written by that
version's own code (tools/make_library_capsules.py). For each one, today's code must:

  1. open it, with no refusal and no "delete it and scan again";
  2. keep every song, every sound number, every fingerprint and every star and play count
     exactly as they were;
  3. keep the fingerprint kind it was made with, never swap it;
  4. make a mix from it.

And every version named in CHANGELOG.md before the one being built must have a capsule, so a
new version cannot go out without one being made for it.
"""
from __future__ import annotations

import glob
import hashlib
import importlib.util
import os
import re
import shutil
import sqlite3
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import db as dbm                                                # noqa: E402
from test_collections_fit import APP_PY                         # noqa: E402
import hybrid                                                   # noqa: E402

CAPSULES = sorted(glob.glob(os.path.join(HERE, "fixtures", "capsules", "library-v*.sql")))


def _ver(s):
    return tuple(int(x) for x in s.split("."))


def _name(p):
    return os.path.basename(p)[len("library-"):-len(".sql")]


def _contents(path):
    """Everything the rule protects, as fingerprints of the rows."""
    con = sqlite3.connect(path)
    try:
        out = {}
        for table, cols in (("tracks", "path, artist, album, title, genre, year, seconds"),
                            ("features", "path, dim, vec, tempo"),
                            ("clap", "path, dim, vec")):
            rows = con.execute(f"SELECT {cols} FROM {table} ORDER BY path").fetchall()
            out[table] = (len(rows), hashlib.sha256(repr(rows).encode()).hexdigest())
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "usermeta" in have:
            out["usermeta"] = con.execute(
                "SELECT path, rating, loved, play_count, skip_count, last_played, date_added "
                "FROM usermeta ORDER BY path").fetchall()
        row = con.execute("SELECT value FROM meta WHERE key='clap_weights'").fetchone()
        out["clap_weights"] = row[0] if row else None
        return out
    finally:
        con.close()


@pytest.fixture(params=CAPSULES, ids=[_name(p) for p in CAPSULES])
def library(request, tmp_path):
    """A fresh library file rebuilt from the capsule, so the capsule itself is never touched."""
    dest = str(tmp_path / "library.db")
    con = sqlite3.connect(dest)
    with open(request.param, encoding="utf-8") as fh:
        con.executescript(fh.read())
    con.close()
    return dest


def test_there_are_capsules():
    assert CAPSULES, "no capsules in tests/fixtures/capsules: run tools/make_library_capsules.py"


def test_every_earlier_version_has_a_capsule():
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as fh:
        building = _ver(fh.read().strip())
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as fh:
        named = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", fh.read(), re.M)
    have = {_name(p)[1:] for p in CAPSULES}
    owed = sorted((v for v in named if _ver(v) < building and v not in have), key=_ver)
    assert not owed, (f"no time capsule for {owed}: after tagging a version, run "
                      f"tools/make_library_capsules.py (docs/RELEASING.md)")


def test_it_opens_and_loses_nothing(library):
    before = _contents(library)
    conn = dbm.connect(library)          # today's open: no refusal, only additive changes
    conn.close()
    after = _contents(library)
    assert after == before


def test_it_keeps_its_fingerprint_kind(library):
    kind = _contents(library)["clap_weights"]
    eng = hybrid.HybridEngine(library)
    assert hybrid._fingerprint_weights(library) == kind
    assert len(eng.paths) == 40


def test_it_makes_a_mix(library):
    eng = hybrid.HybridEngine(library)
    picks = eng.mix(eng.paths[0], size=10)
    assert len(picks) == 10
    assert eng.paths[0] not in picks
    # the three songs nearest the start are from its own sound-alike group (songs 0 to 12)
    group = {p for p in eng.paths if "/A/" in p}
    assert sum(p in group for p in picks[:3]) == 3, picks[:3]


def test_the_whole_program_opens_it_and_loses_nothing(library, tmp_path, monkeypatch):
    """The checks above open a capsule with the scanner's and the mixer's own code. A person
    opens it with the whole program, which also reads the stars and plays, the saved lists and
    the fingerprint kind, and writes its own additions. Found too narrow by a cold read of
    0.3.0 (2026-12-23): start the app on each capsule, list it, mix from it, and compare."""
    cfg = tmp_path / "config"; cfg.mkdir()
    env = tmp_path / "empty.env"; env.write_text("", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(cfg)); monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("ATTUNE_ENV", str(env))
    before = _contents(library)
    web_dir = os.path.dirname(APP_PY)
    monkeypatch.syspath_prepend(web_dir)
    spec = importlib.util.spec_from_file_location("attune_app_capsule", APP_PY)
    appmod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(appmod)
    app = appmod.create_app(library, engine_name="v2", playlist_dir=str(tmp_path))
    app.config["TESTING"] = True
    c = app.test_client()

    stats = c.get("/api/lib/stats").get_json()
    assert stats["songs"] == 40, stats
    rows = c.get("/api/lib/tracks?limit=100").get_json()["rows"]
    assert len(rows) == 40
    stars = {r["i"]: r.get("rating") for r in rows}
    kept = {path: rating for path, rating, *_ in before.get("usermeta", []) if rating}
    assert sorted(v for v in stars.values() if v) == sorted(kept.values())
    mix = c.get("/api/mix?i=0&size=10")
    assert mix.status_code == 200, mix.get_data(as_text=True)
    assert len(mix.get_json()["tracks"]) >= 10
    assert c.get("/api/lib/failures").status_code == 200

    after = _contents(library)
    for table in ("tracks", "features", "clap", "clap_weights"):
        assert after[table] == before[table], table
    was = {r[0]: r for r in before.get("usermeta", [])}
    now = {r[0]: r for r in after.get("usermeta", [])}
    for path, row in was.items():
        assert now.get(path) == row, path
