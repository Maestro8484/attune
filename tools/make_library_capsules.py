"""Make one small sample library per published version: the "time capsules".

Joe's hard rule of 2026-12-21: "previous scans and fingerprinting shall never be broken in
future updates or releases". tests/test_library_capsules.py opens every capsule with today's
code and fails if one no longer opens, loses anything, or stops making mixes.

Each capsule is written by THAT version's own src/db.py (read with `git show <tag>:...`), so
it carries the table shapes and meta stamps that version really wrote, not today's. Into it
go 40 made-up songs (three groups that sound alike plus one loner), their sound numbers and
fingerprints, and some stars and play counts. Their names carry no .mp3 ending, so the privacy
check's rule against lists of real music files stays quiet. A version from 0.2.0 on stamps the trained
fingerprint kind (`clap_weights`), as the real library was stamped; older ones do not.

Run it once for each new published version, after its tag exists (docs/RELEASING.md):

    python tools/make_library_capsules.py            # every v* tag that has no capsule yet
    python tools/make_library_capsules.py v0.2.6     # just one

An existing capsule is never rewritten: it is the record of what that version made.
"""
from __future__ import annotations

import importlib.util
import os
import re
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "fixtures", "capsules")

GROUPS = {"A": 13, "B": 13, "C": 13}        # three sound-alike groups, then one loner
STARS = {0: 5, 1: 4, 14: 3, 27: 1, 39: 5}     # song number -> stars
PLAYS = {0: 12, 5: 3, 20: 7, 39: 1}           # song number -> play count


def _git_show(tag, rel):
    r = subprocess.run(["git", "-C", ROOT, "show", f"{tag}:{rel}"],
                       capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else None


def _tags():
    r = subprocess.run(["git", "-C", ROOT, "tag", "--list", "v*"],
                       capture_output=True, text=True, check=True)
    return sorted((t.strip() for t in r.stdout.split() if t.strip()),
                  key=lambda t: tuple(int(x) for x in t[1:].split(".")))


def _unit(v):
    return v / np.linalg.norm(v)


def _old_db_module(tag, work):
    """Import that version's db.py, with that version's features.py beside it."""
    for rel in ("src/db.py", "src/features.py"):
        text = _git_show(tag, rel)
        if text is None:
            raise SystemExit(f"{tag} has no {rel}")
        with open(os.path.join(work, os.path.basename(rel)), "w", encoding="utf-8") as fh:
            fh.write(text)
    saved = sys.modules.pop("features", None)
    sys.path.insert(0, work)
    try:
        spec = importlib.util.spec_from_file_location(f"db_{tag.replace('.', '_')}",
                                                      os.path.join(work, "db.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        dim = sys.modules["features"].FEATURE_DIM
    finally:
        sys.path.remove(work)
        sys.modules.pop("features", None)
        if saved is not None:
            sys.modules["features"] = saved
    return mod, dim


def _usermeta_ddl(tag):
    text = _git_show(tag, "web/userdata.py") or ""
    m = re.search(r"CREATE TABLE IF NOT EXISTS usermeta \((.*?)\)\"\"\"", text, re.S)
    return f"CREATE TABLE IF NOT EXISTS usermeta ({m.group(1)})" if m else None


def _clap_weights(tag):
    text = _git_show(tag, "src/embed_onnx.py") or ""
    m = re.search(r'^CLAP_WEIGHTS\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else None


def make(tag):
    os.makedirs(OUT, exist_ok=True)
    dest = os.path.join(OUT, f"library-{tag}.sql")
    if os.path.exists(dest):
        print(f"{tag}: capsule already exists, left alone")
        return dest
    with tempfile.TemporaryDirectory() as work:
        dbmod, dim = _old_db_module(tag, work)
        tmp = os.path.join(work, "library.db")
        conn = dbmod.connect(tmp)
        rng = np.random.default_rng(2026_12_21)
        when = 1_766_000_000                     # a fixed date, so the file is the same each run
        centres = {g: _unit(rng.normal(size=512)) for g in GROUPS}
        songs = []
        for g, n in GROUPS.items():
            for _ in range(n):
                songs.append((g, _unit(centres[g] + 0.15 * rng.normal(size=512) / np.sqrt(512))))
        songs.append(("loner", _unit(rng.normal(size=512))))
        for i, (g, clap) in enumerate(songs):
            path = f"C:/Music/Capsule/{g}/song_{i:02d}"
            conn.execute("INSERT INTO tracks(path, artist, album, title, genre, year, seconds, "
                         "bytes, mtime) VALUES(?,?,?,?,?,?,?,?,?)",
                         (path, f"Artist {i % 7}", f"Album {g}", f"Song {i}", f"Genre {g}",
                          1980 + i, 180 + i, 4_000_000 + i, when))
            conn.execute("INSERT INTO features(path, dim, vec, tempo, analyzed_at, error, "
                         "src_mtime) VALUES(?,?,?,?,?,?,?)",
                         (path, dim, rng.normal(size=dim).astype("<f4").tobytes(),
                          90.0 + i, when, None, when))
            conn.execute("INSERT INTO clap(path, dim, vec, err) VALUES(?,?,?,?)",
                         (path, 512, clap.astype("<f4").tobytes(), None))
        weights = _clap_weights(tag)
        if weights:
            conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('clap_weights',?)",
                         (weights,))
        ddl = _usermeta_ddl(tag)
        if ddl:
            conn.execute(ddl)
            for i, (g, _) in enumerate(songs):
                path = f"C:/Music/Capsule/{g}/song_{i:02d}"
                conn.execute("INSERT OR REPLACE INTO usermeta(path, rating, play_count, "
                             "date_added) VALUES(?,?,?,?)",
                             (path, STARS.get(i, 0), PLAYS.get(i, 0), when))
        conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('capsule_of',?)", (tag,))
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.close()
        # Kept as the library's own SQL text, not as a .db file: every *.db is gitignored
        # and refused by tools/leak_check.py on purpose (a real library holds every music
        # path on the machine), and text lets that same check read every line of it.
        con = sqlite3.connect(tmp)
        with open(dest, "w", encoding="utf-8", newline="\n") as out:
            for line in con.iterdump():
                out.write(line + "\n")
        con.close()
    print(f"{tag}: wrote {os.path.relpath(dest, ROOT)} ({os.path.getsize(dest):,} bytes, "
          f"feature size {dim}, fingerprints {weights or 'the first kind'})")
    return dest


def main(argv):
    for tag in (argv or _tags()):
        make(tag)


if __name__ == "__main__":
    main(sys.argv[1:])
