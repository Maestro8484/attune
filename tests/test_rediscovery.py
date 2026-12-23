"""Three ways to find music without remembering a song to start from (TODO.md row 100,
Joe's "Build 1, 2 and 3", 2026-12-22):

  1. Describe it: /api/lib/tracks?describe=<words> gives the songs nearest a description,
     best match first, among what the panes and a side-column list select;
  2. Rediscover: songs rated 4 stars or more, or loved, and not played in a year, as a
     side-column list and as a yes-or-no rule field;
  3. Earfeel units as rule fields ("earfeel:heat"), 0 to 100, for the mix filter and
     auto-playlists.

The description model itself is half a gigabyte and is not in the repository, so the route
tests put a stand-in describer in its place; one test runs the real file when it is there.
"""
from __future__ import annotations
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import types
import urllib.parse

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "web"))

from test_collections_fit import build_db, APP_PY      # noqa: E402
import describe                                        # noqa: E402
import smartlists                                      # noqa: E402

STUDIO_JS = os.path.join(ROOT, "web", "static", "studio.js")
STUDIO_HTML = os.path.join(ROOT, "web", "static", "studio.html")
SMARTLIST_JS = os.path.join(ROOT, "web", "static", "smartlist.js")
TRAINED = "music_audioset_epoch_15_esc_90.14"


# ------------------------------------------------------------------ describe.py alone

def test_rank_is_nearest_first_and_can_be_held_to_some_rows():
    rng = np.random.default_rng(5)
    X = rng.normal(size=(50, 512)).astype(np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    got = describe.rank(X, X[7], n=5)
    assert got[0][0] == 7 and got[0][1] == pytest.approx(1.0, abs=1e-5)
    assert [s for _i, s in got] == sorted((s for _i, s in got), reverse=True) and len(got) == 5
    among = describe.rank(X, X[7], among=[1, 2, 3], n=10)
    assert sorted(i for i, _s in among) == [1, 2, 3]            # never a row outside, never more than there are
    assert describe.rank(X, X[7], among=[], n=10) == []
    assert describe.rank(np.zeros((0, 512), np.float32), X[7]) == []


def test_available_says_why_not(tmp_path):
    d = describe.Describer(extra_dirs=[str(tmp_path)])
    real_dir = describe.MODELS_DIR
    describe.MODELS_DIR = str(tmp_path / "nothing-here")
    try:
        ok, why = describe.Describer(extra_dirs=[str(tmp_path)]).available(True)
        assert not ok and why == describe.NO_MODEL
        # what this copy lacks is said before what the library lacks: nobody should move a
        # whole library to the newer fingerprints only to learn the file was never here
        ok, why = describe.Describer(extra_dirs=[str(tmp_path)]).available(False)
        assert not ok and why == describe.NO_MODEL
        here = tmp_path / "with-files"; here.mkdir()
        (here / describe.MODEL_FILE).write_bytes(b"0" * 1_000_001)
        (here / describe.TOKENIZER_FILE).write_text("{}", encoding="utf-8")
        ok, why = describe.Describer(extra_dirs=[str(here)]).available(False)
        # the files are here and the library is the earlier kind. A PC without the package that
        # splits a description into words (GitHub's own check machine, 2026-12-23) is told that
        # first, for the same reason: what this copy lacks comes before what the library lacks
        try:
            import tokenizers  # noqa: F401
            want = describe.NOT_TRAINED
        except ImportError:
            want = describe.NO_TOKENIZERS
        assert not ok and why == want
        with pytest.raises(RuntimeError):
            describe.Describer(extra_dirs=[str(tmp_path)]).vector("calm piano")
    finally:
        describe.MODELS_DIR = real_dir
    with pytest.raises(ValueError):
        d.vector("   ")


def test_a_stub_of_a_model_file_is_not_a_model(tmp_path):
    (tmp_path / describe.MODEL_FILE).write_bytes(b"version https://git-lfs.github.com/spec/v1")
    (tmp_path / describe.TOKENIZER_FILE).write_text("{}", encoding="utf-8")
    real_dir = describe.MODELS_DIR
    describe.MODELS_DIR = str(tmp_path / "nothing-here")
    try:
        assert describe.find_files([str(tmp_path)]) == (None, None)
    finally:
        describe.MODELS_DIR = real_dir


def test_a_damaged_model_file_says_what_to_do(tmp_path):
    """A file cut short passes the size look and used to fail with a sentence that named no
    next step (ISSUES.md row 165 item 4). It now says the file is damaged and what puts a
    good one back, and never a path or the library's own jargon."""
    pytest.importorskip("onnxruntime"); pytest.importorskip("tokenizers")
    (tmp_path / describe.MODEL_FILE).write_bytes(b"not a model " * 100_000)
    (tmp_path / describe.TOKENIZER_FILE).write_text("{}", encoding="utf-8")
    d = describe.Describer(extra_dirs=[str(tmp_path)])
    assert d.available(True) == (True, "")             # looking at files cannot tell
    with pytest.raises(RuntimeError) as e:
        d.vector("calm piano")
    assert str(e.value) == describe.DAMAGED
    assert "Installing Attune again" in describe.DAMAGED and str(tmp_path) not in str(e.value)
    assert not d.loaded()


def test_the_real_model_when_it_is_here():
    model, tok = describe.find_files()
    if not model:
        pytest.skip("src/models/clap_text.onnx is not in this checkout")
    pytest.importorskip("tokenizers")
    pytest.importorskip("onnxruntime")
    d = describe.Describer()
    a, b = d.vector("calm instrumental piano"), d.vector("fast aggressive heavy metal")
    assert a.shape == (512,) and np.linalg.norm(a) == pytest.approx(1.0, abs=1e-4)
    assert float(a @ b) < 0.9                       # two unlike descriptions are not one direction
    assert d.vector("  calm   instrumental piano ") is a      # the same words, kept


# ------------------------------------------------------------------ the rules, on a stand-in library

class FakeLib:
    SORTS = {}

    def __init__(self):
        self.n = 6
        self.rating = [5, 4, 3, 0, 5, 0]
        self.loved = [False, False, False, True, False, False]
        now = time.time()
        self.last_played = [0, now - 400 * 86400, 0, 0, now - 10 * 86400, 0]
        self.plays = [0, 2, 0, 0, 9, 0]
        self.earfeel_names = ["pulse", "heat"]
        self.earfeel = np.array([[0.10, 0.90], [0.50, 0.50], [0.99, 0.00],
                                 [0.33, 0.67], [0.34, 0.66], [0.00, 1.00]], np.float32)

    def rediscover(self, i, now=None):
        if not (self.rating[i] >= 4 or self.loved[i]):
            return False
        t = self.last_played[i]
        return (not t) or ((now or time.time()) - t) > 365 * 86400


def rule(*conds, match="all"):
    return {"match": match, "conditions": list(conds)}


def test_rediscover_as_a_rule():
    lib = FakeLib()
    # 0: five stars never played; 1: four stars last played 400 days ago; 3: loved, never played.
    # 2 is three stars, 4 was played ten days ago, 5 is neither rated nor loved.
    assert smartlists.evaluate(lib, rule({"field": "rediscover", "op": "is", "value": True})) == [0, 1, 3]
    assert smartlists.evaluate(lib, rule({"field": "rediscover", "op": "is", "value": False})) == [2, 4, 5]
    assert smartlists.describe(rule({"field": "rediscover", "op": "is", "value": True})) \
        == "it is a favorite not played in a year"


def test_the_index_and_the_rule_share_one_test():
    import studio
    lib = FakeLib()
    # the real method, called on the stand-in's columns
    lib.REDISCOVER_STARS, lib.REDISCOVER_DAYS = studio.LibraryIndex.REDISCOVER_STARS, studio.LibraryIndex.REDISCOVER_DAYS
    assert [i for i in range(lib.n) if studio.LibraryIndex.rediscover(lib, i)] == [0, 1, 3]
    just_under = time.time() - 364 * 86400
    lib.last_played[1] = just_under
    assert not studio.LibraryIndex.rediscover(lib, 1)


def test_earfeel_units_are_rule_fields():
    lib = FakeLib()
    ev = lambda *c, **k: smartlists.evaluate(lib, rule(*c, **k))
    assert ev({"field": "earfeel:heat", "op": "gte", "value": 67}) == [0, 3, 5]
    assert ev({"field": "earfeel:pulse", "op": "lte", "value": 33}) == [0, 3, 5]
    assert ev({"field": "earfeel:pulse", "op": "between", "value": [34, 60]}) == [1, 4]
    assert ev({"field": "earfeel:pulse", "op": "gte", "value": 90},
              {"field": "earfeel:heat", "op": "lte", "value": 10}) == [2]
    # a unit the library does not have: no song passes, on either side of the number
    assert ev({"field": "earfeel:glow", "op": "gte", "value": 0}) == []
    assert ev({"field": "earfeel:glow", "op": "lte", "value": 100}) == []
    lib.earfeel = None                                  # a library with no Earfeel scores at all
    assert ev({"field": "earfeel:heat", "op": "gte", "value": 0}) == []
    # sorted by a unit, both ways round (it was silently left unsorted)
    lib.earfeel = FakeLib().earfeel
    by = lambda desc: smartlists.evaluate(lib, {"match": "all", "conditions": [],
                                                "sort": "earfeel:pulse", "desc": desc})
    assert by(False) == [5, 0, 3, 4, 1, 2] and by(True) == [2, 1, 4, 3, 0, 5]
    assert smartlists.describe(rule({"field": "earfeel:heat", "op": "gte", "value": 67})) == "Heat is 67 or more"
    assert smartlists.fields_used(rule({"field": "earfeel:heat", "op": "gte", "value": 67})) == {"earfeel:heat"}


@pytest.mark.parametrize("field", ["earfeel:", "earfeel:Heat", "earfeel:he at", "earfeel:" + "x" * 40, "earfeels:heat", "nosuch"])
def test_a_field_that_is_not_one_is_refused(field):
    with pytest.raises(ValueError):
        smartlists.evaluate(FakeLib(), rule({"field": field, "op": "gte", "value": 1}))


def test_a_feel_takes_number_ops_only():
    with pytest.raises(ValueError):
        smartlists.evaluate(FakeLib(), rule({"field": "earfeel:heat", "op": "contains", "value": "x"}))


# ------------------------------------------------------------------ the routes

class StandIn:
    """In place of the description model: a description "song 7" is song 7's own
    fingerprint, so the nearest song to it is known."""
    def __init__(self, eng_holder):
        self.eng_holder = eng_holder
        self.asked = []

    def available(self, trained):
        return (True, "") if trained else (False, describe.NOT_TRAINED)

    def vector(self, text):
        text = " ".join(str(text or "").split())
        if not text:
            raise ValueError("no description")
        self.asked.append(text)
        if text == "boom":
            raise RuntimeError("the model would not load")
        if text == "crash":
            raise OSError("C:/somewhere/private/clap_text.onnx: bad protobuf")
        if text == "wrong size":
            return np.ones(256, np.float32)
        return np.asarray(self.eng_holder["eng"].X[int(text.split()[-1])], np.float32)


def _client(tmp_path_factory, trained, empty=False):
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("rediscovery")
    cfg_home = tmp / "config"; cfg_home.mkdir()
    empty_env = tmp / "empty.env"; empty_env.write_text("", encoding="utf-8")
    mp.setenv("APPDATA", str(cfg_home)); mp.setenv("XDG_CONFIG_HOME", str(cfg_home))
    mp.setenv("ATTUNE_ENV", str(empty_env))
    lib = tmp / "library"; lib.mkdir()
    if empty:                      # a first run: the library exists and nothing is scanned
        import db as dbm
        dbp = os.path.join(str(lib), "empty.db")
        dbm.connect(dbp).close()
    else:
        dbp = build_db(str(lib))
    if trained:
        con = sqlite3.connect(dbp)
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('clap_weights', ?)", (TRAINED,))
        con.commit(); con.close()
    web_dir = os.path.dirname(APP_PY)
    added = web_dir not in sys.path
    if added:
        sys.path.insert(0, web_dir)
    holder = {}
    try:
        spec = importlib.util.spec_from_file_location("attune_app_rediscovery", APP_PY)
        appmod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(appmod)
        stand_in = StandIn(holder)
        fake = types.SimpleNamespace(Describer=lambda extra_dirs=(): stand_in, rank=describe.rank,
                                     NOT_TRAINED=describe.NOT_TRAINED, NO_SONGS=describe.NO_SONGS)
        appmod._load_describe = lambda: fake
        real_load = appmod._load_hybrid

        def load_hybrid():
            mod = real_load()
            real_cls = mod.HybridEngine

            class Kept(real_cls):
                def __init__(self, *a, **k):
                    super().__init__(*a, **k)
                    holder.setdefault("eng", self)
            mod.HybridEngine = Kept
            return mod
        appmod._load_hybrid = load_hybrid
        flask_app = appmod.create_app(dbp, engine_name="v2", playlist_dir=str(tmp))
    except Exception as e:          # pragma: no cover - environment-dependent
        mp.undo()
        pytest.skip(f"the app could not be stood up: {type(e).__name__}: {e}")
    finally:
        if added and web_dir in sys.path:
            sys.path.remove(web_dir)
    flask_app.config["TESTING"] = True
    c = flask_app.test_client()
    c._stand_in = stand_in
    c._mp = mp
    return c


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    c = _client(tmp_path_factory, True)
    yield c
    c._mp.undo()


@pytest.fixture(scope="module")
def earlier(tmp_path_factory):
    c = _client(tmp_path_factory, False)
    yield c
    c._mp.undo()


def test_a_description_gives_the_nearest_songs_best_first(trained):
    assert trained.get("/api/lib/stats").get_json()["describe"] == {"ok": True, "why": "", "n": 100}
    j = trained.get("/api/lib/tracks?describe=song+7").get_json()
    rows = j["rows"]
    assert j["described"] == "song 7" and j["total"] == 40 == len(rows)     # 40 songs in all, 100 asked
    assert rows[0]["i"] == 7 and rows[0]["match"] == pytest.approx(1.0, abs=1e-3)
    assert [r["match"] for r in rows] == sorted((r["match"] for r in rows), reverse=True)
    # song 7 is in group A (0 to 14): its fourteen mates come before anything else
    assert {r["i"] for r in rows[:15]} == set(range(15))


def test_a_description_looks_only_among_what_is_selected(trained):
    j = trained.get("/api/lib/tracks?describe=song+7&genre=B").get_json()
    assert j["total"] == 15 and {r["i"] for r in j["rows"]} == set(range(15, 30))
    # the words to match are not read while a description is given
    j = trained.get("/api/lib/tracks?describe=song+7&q=zzzz-no-such-title").get_json()
    assert j["total"] == 40


def test_a_column_sort_orders_the_described_songs_and_keeps_the_match(trained):
    j = trained.get("/api/lib/tracks?describe=song+7&genre=B&sort=title&desc=1").get_json()
    titles = [r["title"] for r in j["rows"]]
    assert titles == sorted(titles, reverse=True) and all("match" in r for r in j["rows"])


def test_paging_a_description(trained):
    a = trained.get("/api/lib/tracks?describe=song+7&limit=10").get_json()
    b = trained.get("/api/lib/tracks?describe=song+7&limit=10&offset=10").get_json()
    whole = trained.get("/api/lib/tracks?describe=song+7").get_json()
    assert [r["i"] for r in a["rows"] + b["rows"]] == [r["i"] for r in whole["rows"][:20]]


def test_a_blank_description_is_no_description(trained):
    j = trained.get("/api/lib/tracks?describe=+++").get_json()
    assert "described" not in j and j["total"] == 40


def test_a_model_that_will_not_run_is_said_not_hidden(trained):
    r = trained.get("/api/lib/tracks?describe=boom")
    assert r.status_code == 500 and r.get_json()["error"] == "the model would not load"


def test_a_failure_reaches_the_window_as_a_sentence_never_a_path_or_a_crash(trained):
    r = trained.get("/api/lib/tracks?describe=crash")
    assert r.status_code == 500 and "somewhere" not in r.get_json()["error"]
    r = trained.get("/api/lib/tracks?describe=wrong+size")       # a model that is not this library's
    assert r.status_code == 500 and "does not match" in r.get_json()["error"]


def test_a_library_with_nothing_scanned_is_told_to_scan_first(tmp_path_factory):
    """A first run. The library says nothing about its fingerprints because it has none, and
    it must not be told they are "the earlier kind" (cold read 2026-12-23)."""
    c = _client(tmp_path_factory, False, empty=True)
    try:
        d = c.get("/api/lib/stats").get_json()["describe"]
        assert d["ok"] is False and d["why"] == describe.NO_SONGS
        r = c.get("/api/lib/tracks?describe=calm+piano")
        assert r.status_code == 409 and r.get_json()["error"] == describe.NO_SONGS
        assert c._stand_in.asked == []
    finally:
        c._mp.undo()


def test_the_earlier_kind_of_library_is_told_why(earlier):
    d = earlier.get("/api/lib/stats").get_json()["describe"]
    assert d["ok"] is False and d["why"] == describe.NOT_TRAINED
    r = earlier.get("/api/lib/tracks?describe=song+7")
    assert r.status_code == 409 and r.get_json()["error"] == describe.NOT_TRAINED
    assert earlier._stand_in.asked == []                  # the model was never asked
    assert earlier.get("/api/lib/tracks").get_json()["total"] == 40      # and the plain list is untouched


def test_the_rediscover_list_and_the_same_rule_in_a_mix(earlier):
    c = earlier
    assert c.get("/api/lib/tracks?smart=rediscover").get_json()["total"] == 0
    for i in (16, 17, 18, 19, 20):
        r = c.post("/api/track/loved", json={"i": i, "loved": True})
        assert r.status_code == 200, r.get_json()
    r = c.post("/api/track/played", json={"i": 20})                      # played just now: not forgotten
    assert r.status_code == 200, r.get_json()
    j = c.get("/api/lib/tracks?smart=rediscover").get_json()
    assert sorted(r["i"] for r in j["rows"]) == [16, 17, 18, 19]
    rules = {"match": "all", "conditions": [{"field": "rediscover", "op": "is", "value": True}]}
    q = "rules=" + urllib.parse.quote(json.dumps(rules))
    leaves = c.get("/api/mix/leaves?" + q).get_json()
    assert leaves["leaves"] == 4 and leaves["words"] == "it is a favorite not played in a year"
    mix = c.get("/api/mix?i=0&size=20&" + q).get_json()
    assert mix["tracks"] and {t["i"] for t in mix["tracks"]} <= {16, 17, 18, 19}
    assert mix["collection"]["filter"]["outside"] == [0]


def test_stats_name_the_two_ends_of_each_earfeel_unit(trained):
    units = trained.get("/api/lib/stats").get_json()["earfeel"]
    for u in units:                    # none on a library the shipped file does not cover; five when it does
        assert set(u) == {"id", "label", "low", "high"} and u["low"] and u["high"]


def test_a_feel_rule_reaches_the_mix(trained):
    units = trained.get("/api/lib/stats").get_json()["earfeel"]
    if not units:
        pytest.skip("this test library has no Earfeel scores")
    uid = units[0]["id"]
    rules = {"match": "all", "conditions": [{"field": "earfeel:" + uid, "op": "gte", "value": 67}]}
    q = "rules=" + urllib.parse.quote(json.dumps(rules))
    leaves = trained.get("/api/mix/leaves?" + q).get_json()
    assert 0 < leaves["leaves"] < 40 and leaves["silenced"] == []
    rows = trained.post("/api/smartlist/preview", json={"rules": rules}).get_json()
    k = [u["id"] for u in units].index(uid)
    assert rows["rows"] and all(r["earfeel"][k] >= 67 for r in rows["rows"])


# ------------------------------------------------------------------ the window, under node

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], "utf8");
function grab(name) {
  const at = src.indexOf('function ' + name + '(');
  if (at < 0) throw new Error('no function ' + name);
  let i = src.indexOf('{', at), depth = 0;
  for (; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}' && --depth === 0) break;
  }
  return src.slice(at, i + 1);
}
const names = ['feelUnits', 'normFilter', 'filterRules', 'filterWords', 'describing', 'facetQS', 'applySortParams'];
const ctx = vm.createContext({ URLSearchParams,
  S: { stats: { earfeel: [] }, q: '', describe: false, smart: '', sort: 'artist', desc: false, _userSorted: false,
       facets: { genre: new Set(), artist: new Set(), album: new Set() } } });
vm.runInContext("const FEEL_LOW = 33, FEEL_HIGH = 67;\n"
  + "const FILTER_NONE = { yf: '', yt: '', rating: '', genres: [], feel: {}, redisc: false, smart: '', smartName: '', smartRules: null };\n"
  + names.map(grab).join('\n') + '\n' + names.map(n => 'this.' + n + ' = ' + n + ';').join('\n')
  + "\nthis.set = o => { for (const k of Object.keys(o)) { if (k === 'earfeel') S.stats.earfeel = o[k]; else S[k] = o[k]; } return true; };"
  + "\nthis.qs = () => { const p = facetQS(); if (S.smart) p.set('smart', S.smart); applySortParams(p); return p.toString(); };", ctx);
const calls = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
console.log(JSON.stringify(calls.map(c => ctx[c[0]](...c.slice(1)))));
"""

UNITS = [{"id": "pulse", "label": "Pulse", "low": "still", "high": "driving"},
         {"id": "voice", "label": "Voice", "low": "wordless", "high": "sung"}]
F = {"yf": "", "yt": "", "rating": "", "genres": [], "feel": {}, "redisc": False,
     "smart": "", "smartName": "", "smartRules": None}


def run(calls, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"; h.write_text(HARNESS, encoding="utf-8")
    c = tmp_path / "calls.json"; c.write_text(json.dumps(calls), encoding="utf-8")
    out = subprocess.run([node, str(h), STUDIO_JS, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_filter_fields_for_feel_and_rediscover(tmp_path):
    got = run([
        ["set", {"earfeel": UNITS}],
        ["filterRules", {**F, "feel": {"pulse": "high", "voice": "low"}}],
        ["filterWords", {**F, "feel": {"pulse": "high", "voice": "low"}}],
        ["filterRules", {**F, "redisc": True, "rating": "5"}],
        ["filterWords", {**F, "redisc": True}],
        ["filterRules", {**F, "feel": {"pulse": "medium", "nosuch": "high"}}],     # neither is a choice
        ["normFilter", {"feel": {"pulse": "high", "voice": "sideways"}, "redisc": 1}],
        ["normFilter", {"feel": ["high"], "yf": "1999"}],
        ["set", {"earfeel": []}],
        ["filterRules", {**F, "feel": {"pulse": "high"}}],                          # a library without the scores
    ], tmp_path)
    assert got[1] == {"match": "all", "conditions": [{"field": "earfeel:pulse", "op": "gte", "value": 67},
                                                     {"field": "earfeel:voice", "op": "lte", "value": 33}]}
    assert got[2] == "Pulse driving, Voice wordless"
    assert got[3]["conditions"] == [{"field": "rating", "op": "gte", "value": 5},
                                    {"field": "rediscover", "op": "is", "value": True}]
    assert got[4] == "favorites not played in a year"
    assert got[5] is None
    assert got[6]["feel"] == {"pulse": "high"} and got[6]["redisc"] is True
    assert got[7]["feel"] == {} and got[7]["redisc"] is False and got[7]["yf"] == "1999"
    assert got[9] is None


def test_what_the_search_box_sends(tmp_path):
    got = run([
        ["set", {"q": "calm piano"}], ["qs"],
        ["set", {"describe": True}], ["qs"],
        ["set", {"_userSorted": True, "sort": "year", "desc": True}], ["qs"],
        ["set", {"q": "", "_userSorted": False}], ["describing"], ["qs"],
        ["set", {"q": "sad", "smart": "rediscover"}], ["qs"],
    ], tmp_path)
    assert got[1] == "q=calm+piano&sort=artist"
    assert got[3] == "describe=calm+piano"                       # best match first: no column sort is sent
    assert got[5] == "describe=calm+piano&sort=year&desc=1"      # until a column header is clicked
    assert got[7] is False and got[8] == "sort=year&desc=1"      # the switch alone, with no text, describes nothing
    assert got[10] == "describe=sad&smart=rediscover"


def test_the_controls_are_on_the_page():
    html = open(STUDIO_HTML, encoding="utf-8").read()
    js = open(STUDIO_JS, encoding="utf-8").read()
    sl = open(SMARTLIST_JS, encoding="utf-8").read()
    for needle in ('id="btnDescribe"', 'data-smart="rediscover"', 'id="mfFeel"', 'id="mfRediscover"'):
        assert needle in html, needle
    # Rediscover sits above the folded Smart Views group, not inside it
    assert html.index('data-smart="rediscover"') < html.index('id="smartHead"')
    assert 'class="smartItem"' not in html[html.index('data-smart="rediscover"') - 40: html.index('data-smart="rediscover"') + 40]
    assert "rediscover: 'Rediscover'" in js and "'rediscover'" in sl and "earfeel:" in sl
    # the view record carries the switch, so a restart comes back to a described list
    assert "describe: !!S.describe" in js
