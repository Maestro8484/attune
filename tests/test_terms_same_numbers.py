"""The genre and artist-links terms give the same numbers as the per-song loops they replaced.

On 2026-12-19 both terms became array work, because a mix scored every song in the library with
two Python loops (0.045 s of a 0.1 s mix at 21,000 songs, more than a second at 500,000). A speed
change must not move one song, so this file keeps the two loops exactly as they were written and
compares every number, bit for bit, on a library built to hit the corners:

  songs with no genre, with one, with several, and with the same tag in another case;
  songs with no artist id, with one and with two;
  an artist with links, an artist with none, a link written in one direction only;
  the two-tier genre credit on and off; the copy "before the catalog", whose lists are replaced.
"""
from __future__ import annotations
import os
import sqlite3
import sys
import time

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

import db as dbm                     # noqa: E402
from features import FEATURE_DIM     # noqa: E402
import hybrid                        # noqa: E402
import enrich                        # noqa: E402

GENRES = ["Punk", "Punk; Ska", "", None, "Rock, Punk", "punk", "Jazz; Bebop; Swing", "Electronic",
          "House; Electronic", "Zydeco", "Rock", "Ska"]
STYLES = [None, "Hardcore", None, "Ambient", None, None, "Cool Jazz", None, "Deep House", None, "", "2 Tone"]
ARTISTS = [["a1"], ["a1", "a2"], [], ["a3"], ["a2"], ["a4"], ["a5", "a1"], [], ["a6"], ["a7"], ["a3", "a6"], ["a2"]]
LINKS = [("a1", "a2", 0.8), ("a1", "a3", 0.25), ("a4", "a1", 0.6), ("a5", "a6", 0.4), ("a2", "a3", 0.9),
         ("a2", "a9", 0.7)]
FAMILIES = [("punk", "rock"), ("ska", "rock"), ("rock", "rock"), ("hardcore", "rock"), ("2 tone", "rock"),
            ("jazz", "jazz"), ("bebop", "jazz"), ("cool jazz", "jazz"), ("electronic", "electronic"),
            ("house", "electronic"), ("deep house", "electronic")]


@pytest.fixture(scope="module")
def eng(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("terms"))
    dbp = os.path.join(d, "lib.db")
    conn = dbm.connect(dbp)
    rng = np.random.default_rng(5)
    now = int(time.time())
    conn.execute(enrich.CATALOG_DDL)
    conn.execute(enrich.SIMILARITY_DDL)
    conn.execute(enrich.FAMILY_DDL)
    for i, g in enumerate(GENRES):
        p = os.path.join(d, f"t{i:02d}.mp3")
        v = rng.normal(size=512)
        v = v / np.linalg.norm(v)
        conn.execute("INSERT INTO tracks(path, artist, album, title, genre, year, seconds, bytes, mtime) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", (p, f"Artist {i}", "Album", f"Title {i}", g, 1990 + i, 200, 1, now))
        conn.execute("INSERT INTO features(path, vec, dim, error, src_mtime, tempo) VALUES(?,?,?,?,?,?)",
                     (p, rng.normal(size=FEATURE_DIM).astype(np.float32).tobytes(), FEATURE_DIM, None, now, 120.0))
        conn.execute("INSERT INTO clap(path, vec, dim) VALUES(?,?,?)", (p, v.astype(np.float32).tobytes(), 512))
        conn.execute("INSERT INTO catalog_ids VALUES(?,?,?,?,?)",
                     (p, f"rec{i}", "; ".join(ARTISTS[i]), None, STYLES[i]))
    conn.executemany("INSERT INTO artist_similarity VALUES(?,?,?,?)", [(a, b, "test", s) for a, b, s in LINKS])
    conn.executemany("INSERT INTO genre_family VALUES(?,?)", FAMILIES)
    conn.commit()
    conn.close()
    return hybrid.HybridEngine(dbp, weights={"artist": 0.12}, profile="v2")


def loop_genre(e, si):
    """_genre_closeness as it was written before 2026-12-19, kept word for word."""
    st = e.genre_tags[si]
    jac = np.array([len(st & g) / len(st | g) if st and g else 0.0
                    for g in e.genre_tags])
    if e.family_credit and e.genre_fams is not None:
        sf = e.genre_fams[si]
        fam = np.array([1.0 if sf & g else 0.0 for g in e.genre_fams])
        jac = jac + e.family_credit * (1.0 - jac) * fam
    return jac


def loop_artist(e, si):
    """_artist_affinity as it was written before 2026-12-19, kept word for word."""
    seed = e.artist_ids[si]
    near = {}
    for a in seed:
        near[a] = 1.0
        for b, sc in e.similar.get(a, {}).items():
            if sc > near.get(b, 0.0):
                near[b] = sc
    return np.array([max((near.get(a, 0.0) for a in ids), default=0.0)
                     for ids in e.artist_ids])


def same_bits(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()


def test_the_library_hits_the_corners(eng):
    sizes = {len(t) for t in eng.genre_tags}
    assert 0 in sizes and 1 in sizes and max(sizes) >= 3
    assert {len(a) for a in eng.artist_ids} == {0, 1, 2}
    assert eng.genre_fams is not None and eng.similar


def test_genre_term_is_the_loop_bit_for_bit(eng):
    for si in range(len(eng.paths)):
        assert same_bits(eng._genre_closeness(si), loop_genre(eng, si)), si


def test_genre_term_with_family_credit_is_the_loop_bit_for_bit(eng):
    was = eng.family_credit
    try:
        for credit in (0.25, 0.5, 1.0):
            eng.family_credit = credit
            for si in range(len(eng.paths)):
                assert same_bits(eng._genre_closeness(si), loop_genre(eng, si)), (credit, si)
    finally:
        eng.family_credit = was


def test_artist_term_is_the_loop_bit_for_bit(eng):
    for si in range(len(eng.paths)):
        assert same_bits(eng._artist_affinity(si), loop_artist(eng, si)), si


def test_a_copy_with_other_lists_does_not_read_this_ones_arrays(eng):
    # without_catalog() replaces the three lists on a copy; the copy must score from its own
    # lists and leave the source engine's numbers where they were
    before = [eng._genre_closeness(si).copy() for si in range(len(eng.paths))]
    plain = eng.without_catalog()
    for si in range(len(plain.paths)):
        assert same_bits(plain._genre_closeness(si), loop_genre(plain, si)), si
        assert same_bits(plain._artist_affinity(si), loop_artist(plain, si)), si
    assert any(not same_bits(plain._genre_closeness(si), before[si]) for si in range(len(eng.paths)))
    for si in range(len(eng.paths)):
        assert same_bits(eng._genre_closeness(si), before[si]), si


def test_a_replaced_list_is_read_again(eng):
    e = eng.without_catalog()
    e._genre_closeness(0)
    e.genre_tags = [set(t) | {"extra"} for t in e.genre_tags]
    for si in range(len(e.paths)):
        assert same_bits(e._genre_closeness(si), loop_genre(e, si)), si


def test_whole_score_is_unchanged_by_the_array_terms(eng):
    # the score is the sum the terms feed; with the loops swapped back in it must be the same
    for si in range(len(eng.paths)):
        now = eng._score(si)
        real_g, real_a = eng._genre_closeness, eng._artist_affinity
        eng._genre_closeness = lambda i: loop_genre(eng, i)
        eng._artist_affinity = lambda i: loop_artist(eng, i)
        try:
            then = eng._score(si)
        finally:
            eng._genre_closeness, eng._artist_affinity = real_g, real_a
        assert same_bits(now, then), si
