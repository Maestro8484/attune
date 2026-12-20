"""The first mix and Adventure got faster on 2026-12-19 without one number moving.

Three changes, each held here against the code it replaced, bit for bit:

  the head (the small trained layer the sound profile scores through) runs its curve a few rows
  at a time on several threads, where it ran it over the whole table in one line;
  the head's table is built when the library loads (warm()), where the first mix built it while
  the listener waited, and two askers at once build it once;
  Adventure turns the fingerprint table into 64-bit numbers once, where it did so at every stop.

A speed change must not move one song, so the old lines are kept in this file word for word.
"""
from __future__ import annotations
import os
import sys
import threading
import time

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

import db as dbm                     # noqa: E402
from features import FEATURE_DIM     # noqa: E402
import hybrid                        # noqa: E402

N = 700          # more rows than two blocks of the head's curve, and not a round number of them


def old_apply_head(h, X, L=None):
    """_apply_head as it was written before 2026-12-19, kept word for word."""
    Xc = X.astype(np.float32) - h["mean"]
    Xc /= np.maximum(np.linalg.norm(Xc, axis=1, keepdims=True), 1e-9)
    if "lib_mu" in h:
        if L is None or L.shape != (X.shape[0], h["lib_mu"].shape[0]):
            raise ValueError("this head takes the sound descriptors beside the fingerprint, "
                             "and none of the right shape were given")
        c = float(h["lib_clip"])
        sd = np.where(h["lib_sd"] < 1e-9, 1e-9, h["lib_sd"])
        LZ = np.clip((L.astype(np.float32) - h["lib_mu"]) / sd, -c, c).astype(np.float32)
        LZ[~np.isfinite(LZ)] = 0.0
        Xc = np.hstack([Xc, LZ])
    a = Xc @ h["w1"].T + h["b1"]
    a = 0.5 * a * (1.0 + np.tanh(0.7978845608028654 * (a + 0.044715 * a ** 3)))
    y = a @ h["w2"].T + h["b2"]
    return (y / np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-9)).astype(np.float32)


def same_bits(a, b):
    a, b = np.asarray(a), np.asarray(b)
    return a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()


def fingerprints(n, seed=11):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 512)).astype(np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    return X


@pytest.mark.parametrize("head_file", [hybrid.HEAD_FILE, hybrid.MUSICIP_HEAD_FILE])
@pytest.mark.parametrize("rows", [1, 2, 63, 64, 65, 257, N])
def test_the_shipped_heads_give_the_old_numbers(head_file, rows):
    h = hybrid._load_head(head_file)
    assert h is not None, head_file
    X = fingerprints(rows)
    L = None
    if "lib_mu" in h:
        L = np.random.default_rng(3).normal(size=(rows, h["lib_mu"].shape[0])).astype(np.float32) * 50
        L[0] = 0.0                                  # a song with no descriptors
    assert same_bits(hybrid._apply_head(h, X, L), old_apply_head(h, X, L))


def test_one_thread_and_many_give_the_same_numbers(monkeypatch):
    h = hybrid._load_head(hybrid.HEAD_FILE)
    X = fingerprints(N)
    many = hybrid._apply_head(h, X)
    monkeypatch.setattr(hybrid, "_HEAD_THREADS", 1)
    assert same_bits(hybrid._apply_head(h, X), many)
    monkeypatch.setattr(hybrid, "_HEAD_ROWS", 7)
    monkeypatch.setattr(hybrid, "_HEAD_THREADS", 3)
    assert same_bits(hybrid._apply_head(h, X), many)


def test_the_input_table_is_left_as_it_was():
    h = hybrid._load_head(hybrid.HEAD_FILE)
    X = fingerprints(300)
    before = X.copy()
    hybrid._apply_head(h, X)
    assert same_bits(X, before)


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    d = str(tmp_path_factory.mktemp("head"))
    dbp = os.path.join(d, "lib.db")
    conn = dbm.connect(dbp)
    rng = np.random.default_rng(8)
    now = int(time.time())
    X = fingerprints(60, seed=2)
    for i in range(60):
        p = os.path.join(d, f"t{i:02d}.mp3")
        conn.execute("INSERT INTO tracks(path, artist, album, title, genre, year, seconds, bytes, mtime) "
                     "VALUES(?,?,?,?,?,?,?,?,?)",
                     (p, f"Artist {i % 9}", "Album", f"Title {i}", ["Rock", "Jazz", "Punk"][i % 3],
                      1970 + i, 200, 1, now))
        conn.execute("INSERT INTO features(path, vec, dim, error, src_mtime, tempo) VALUES(?,?,?,?,?,?)",
                     (p, rng.normal(size=FEATURE_DIM).astype(np.float32).tobytes(), FEATURE_DIM, None, now, 120.0))
        conn.execute("INSERT INTO clap(path, vec, dim) VALUES(?,?,?)", (p, X[i].tobytes(), 512))
    conn.commit()
    conn.close()
    return dbp


def test_warm_builds_the_table_the_first_mix_would_have_built(lib):
    cold = hybrid.HybridEngine(lib, profile="sound")
    warm = hybrid.HybridEngine(lib, profile="sound")
    assert warm.clap_space == "head" and "head" not in warm._spaces
    warm.warm()
    assert "head" in warm._spaces
    assert same_bits(warm._spaces["head"], old_apply_head(warm._head, warm.X, warm._lib_raw))
    for si in (0, 7, 31, 59):
        got = warm.mix(warm.paths[si], size=20)
        assert got and got == cold.mix(cold.paths[si], size=20)
        assert same_bits(warm._score(si), cold._score(si))


def test_warm_on_a_profile_with_no_head_builds_nothing(lib):
    e = hybrid.HybridEngine(lib, profile="v2")
    e.warm()
    assert e._spaces == {}


def test_two_askers_at_once_build_the_table_once(lib, monkeypatch):
    e = hybrid.HybridEngine(lib, profile="sound")
    real, calls = hybrid._apply_head, []

    def slow(h, X, L=None):
        calls.append(1)
        time.sleep(0.2)
        return real(h, X, L)

    monkeypatch.setattr(hybrid, "_apply_head", slow)
    got = []
    ts = [threading.Thread(target=lambda: got.append(e._clap_matrix("head"))) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(calls) == 1
    assert len(got) == 4 and all(g is got[0] for g in got)


def test_adventure_is_the_path_it_was(lib, monkeypatch):
    e = hybrid.HybridEngine(lib, profile="sound")
    asks = [dict(a=0, b=41, size=12), dict(a=5, b=17, size=25, min_fit=0.05),
            dict(a=3, b=50, size=9, liked=[8, 9], disliked=[20], keep=[33], exclude=[1, 2])]
    new = [e.adventure(**k) for k in asks]

    real = hybrid.HybridEngine.mix_from_vector

    def as_it_was(self, q, *a, _x64=None, **k):      # the table turned to 64-bit at every stop
        return real(self, q, *a, **k)

    monkeypatch.setattr(hybrid.HybridEngine, "mix_from_vector", as_it_was)
    old = [e.adventure(**k) for k in asks]
    assert new == old
    assert all(p is not None and len(p) >= 3 for p in new)


def test_the_64_bit_copy_scores_bit_for_bit(lib):
    e = hybrid.HybridEngine(lib, profile="sound")
    q = e._unit(0.3 * e.X[4].astype(np.float64) + 0.7 * e.X[44].astype(np.float64))
    assert same_bits(e.X.astype(np.float64) @ q, e.X @ q)
