"""Closing Attune and opening it again comes back to the same place (asked 2026-12-22).

The window always wrote down its queue, the song and second, the open mix and its
switches, into the browser's own storage; the installed program empties that at every
close. web/lastsession.py keeps it in session.json beside the settings file. These checks
hold the three things that matter: it survives a restart, a library that changed between
starts never turns the queue into different songs, and only the PC's own window writes it.
"""
from __future__ import annotations
import importlib.util
import json
import os
import shutil
import subprocess

import pytest

from test_settings_routes import LOCAL, client  # noqa: F401  (pytest fixture)
from test_lan_access import _bare, _call

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATIC = os.path.join(ROOT, "web", "static")


def _mod():
    spec = importlib.util.spec_from_file_location(
        "attune_lastsession_test", os.path.join(ROOT, "web", "lastsession.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


LS = _mod()
POOL = [f"M:/music/song_{n:02d}.mp3" for n in range(10)]


def _kept(tmp_path, pool):
    return LS.LastSession(str(tmp_path), lambda: pool, write_every=0)


# ------------------------------------------------------------ survives a restart

def test_what_was_kept_is_there_after_a_restart(tmp_path):
    a = _kept(tmp_path, POOL)
    assert a.put({"queue": [3, 4, 5], "qpos": 1, "seekTrack": 4, "seekTime": 61.5,
                  "vol": 0.4, "shuffle": True}) is None
    a.flush()
    b = _kept(tmp_path, list(POOL))             # a new start: the same library, a new list
    assert b.for_window() == {"queue": [3, 4, 5], "qpos": 1, "seekTrack": 4,
                              "seekTime": 61.5, "vol": 0.4, "shuffle": True}


def test_a_later_change_lays_over_the_earlier_ones(tmp_path):
    a = _kept(tmp_path, POOL)
    a.put({"queue": [1, 2], "qpos": 0, "vol": 0.4})
    a.put({"seekTrack": 1, "seekTime": 12.0})
    a.put({"vol": None})                         # taken away
    a.flush()
    assert _kept(tmp_path, POOL).for_window() == {"queue": [1, 2], "qpos": 0,
                                                  "seekTrack": 1, "seekTime": 12.0}


def test_an_unreadable_file_is_an_empty_start(tmp_path):
    (tmp_path / LS.FILE).write_text("{ not json", encoding="utf-8")
    k = _kept(tmp_path, POOL)
    assert k.for_window() == {}
    assert k.put({"vol": 0.5}) is None


def test_the_file_is_written_a_few_seconds_behind_and_at_close(tmp_path):
    k = LS.LastSession(str(tmp_path), lambda: POOL, write_every=3600)
    k.put({"vol": 0.4})
    k._timed()                                    # the first write goes at once
    k.put({"seekTime": 99.0})                     # this one waits for the timer
    on_disk = json.loads((tmp_path / LS.FILE).read_text(encoding="utf-8"))["state"]
    assert "seekTime" not in on_disk
    k.flush()                                     # the window closing
    on_disk = json.loads((tmp_path / LS.FILE).read_text(encoding="utf-8"))["state"]
    assert on_disk == {"vol": 0.4, "seekTime": 99.0}


# ------------------------------------------------- the library moved between starts

def test_songs_keep_their_identity_when_the_library_is_renumbered(tmp_path):
    a = _kept(tmp_path, POOL)
    a.put({"queue": [3, 4, 5, 6], "qpos": 2, "seekTrack": 5, "seekTime": 30.0,
           "lastMix": {"seed": 3, "seeds": [3], "seedTail": [], "mix": [3, 4, 5, 6],
                       "outside": [6], "ban": [7], "banLabel": {"7": "A - B"},
                       "liked": [4], "disliked": [], "trace": {"x": 1}, "stop": "s",
                       "kind": "mix"}})
    a.flush()
    # song_00 and song_04 were removed and a new one was scanned in at the front
    moved = ["M:/music/new.mp3"] + [p for n, p in enumerate(POOL) if n not in (0, 4)]
    got = _kept(tmp_path, moved).for_window()
    name = lambda i: moved[i]                                         # noqa: E731
    assert [name(i) for i in got["queue"]] == [POOL[3], POOL[5], POOL[6]]
    assert name(got["queue"][got["qpos"]]) == POOL[5]                 # still the same song
    assert name(got["seekTrack"]) == POOL[5] and got["seekTime"] == 30.0
    lm = got["lastMix"]
    assert name(lm["seed"]) == POOL[3]
    assert [name(i) for i in lm["mix"]] == [POOL[3], POOL[5], POOL[6]]
    assert [name(i) for i in lm["outside"]] == [POOL[6]]
    assert [name(i) for i in lm["ban"]] == [POOL[7]]
    assert {name(int(k)): v for k, v in lm["banLabel"].items()} == {POOL[7]: "A - B"}
    assert lm["liked"] == []                                          # song_04 is gone
    assert lm["trace"] is None and lm["stop"] is None                 # it named old numbers
    assert lm["kind"] == "mix"


def test_the_song_that_was_playing_is_gone_so_the_next_one_is_up(tmp_path):
    a = _kept(tmp_path, POOL)
    a.put({"queue": [3, 4, 5], "qpos": 1, "seekTrack": 4, "seekTime": 30.0})
    a.flush()
    moved = [p for n, p in enumerate(POOL) if n != 4]
    got = _kept(tmp_path, moved).for_window()
    assert [moved[i] for i in got["queue"]] == [POOL[3], POOL[5]]
    assert moved[got["queue"][got["qpos"]]] == POOL[5]
    assert "seekTrack" not in got and "seekTime" not in got           # starts at 0:00


def test_a_mix_whose_seed_is_gone_does_not_come_back(tmp_path):
    a = _kept(tmp_path, POOL)
    a.put({"lastMix": {"seed": 2, "mix": [2, 3]}, "vol": 0.3})
    a.flush()
    got = _kept(tmp_path, [p for n, p in enumerate(POOL) if n != 2]).for_window()
    assert got["lastMix"] is None and got["vol"] == 0.3


def test_songs_that_cannot_be_traced_are_left_out_never_guessed(tmp_path):
    """A file that names songs with no record of which library they were numbered in:
    the queue is dropped, the switches stay."""
    (tmp_path / LS.FILE).write_text(json.dumps({
        "version": 1, "library": "some other library", "paths": {},
        "state": {"queue": [1, 2, 3], "qpos": 0, "seekTrack": 1, "seekTime": 5,
                  "lastMix": {"seed": 1, "mix": [1, 2]}, "vol": 0.7, "repeat": "all"}}),
        encoding="utf-8")
    assert _kept(tmp_path, POOL).for_window() == {"vol": 0.7, "repeat": "all"}


def test_a_library_reloaded_while_attune_is_open_is_followed(tmp_path):
    pool = list(POOL)
    k = LS.LastSession(str(tmp_path), lambda: pool, write_every=0)
    k.put({"queue": [8, 9], "qpos": 0})
    pool = [p for n, p in enumerate(POOL) if n != 0]      # the reload installs a new list
    assert [pool[i] for i in k.for_window()["queue"]] == [POOL[8], POOL[9]]


# ------------------------------------------------------------------ what is refused

def test_only_plain_item_names_are_taken(tmp_path):
    k = _kept(tmp_path, POOL)
    assert k.put({"../x": 1}) is not None
    assert k.put({"": 1}) is not None
    assert k.put([]) is not None
    assert k.put({}) is not None
    assert k.for_window() == {}


def test_more_than_it_will_hold_is_refused_and_nothing_changes(tmp_path):
    k = _kept(tmp_path, POOL)
    k.put({"vol": 0.2})
    assert k.put({"queue": [1] * (LS.MAX_BYTES // 2)}) is not None
    assert k.for_window() == {"vol": 0.2}


# ----------------------------------------------------------------------- the routes

def _session_from_script(c):
    body = c.get("/api/window-layout", environ_base=LOCAL).get_data(as_text=True)
    head = " window.ATTUNE_SESSION = "
    assert head in body
    return json.JSONDecoder().raw_decode(body[body.index(head) + len(head):])[0]


def test_the_window_gets_back_what_it_sent(client):
    r = client.post("/api/session", json={"set": {"queue": [2, 3], "qpos": 1, "vol": 0.35}},
                    environ_base=LOCAL)
    assert r.status_code == 200 and r.get_json()["ok"] is True
    got = _session_from_script(client)
    assert got["queue"] == [2, 3] and got["qpos"] == 1 and got["vol"] == 0.35
    client.application.extensions["attune_session"].flush()
    f = os.path.join(client._attune_config_dir, LS.FILE)
    saved = json.load(open(f, encoding="utf-8"))
    assert saved["state"]["queue"] == [2, 3]
    assert sorted(saved["paths"]) == ["2", "3"]          # each song's file path beside it
    # the settings file is not where this lives
    settings = os.path.join(client._attune_config_dir, "settings.json")
    if os.path.exists(settings):
        assert "queue" not in json.load(open(settings, encoding="utf-8"))


def test_a_bad_send_is_refused(client):
    for body in ({"set": {"bad key": 1}}, {"set": 5}, {}, [1]):
        r = client.post("/api/session", json=body, environ_base=LOCAL)
        assert r.status_code == 400, body


def test_another_computer_neither_reads_nor_writes_the_pcs_session(client):
    c = _bare(client)
    client.post("/api/session", json={"set": {"vol": 0.35}}, environ_base=LOCAL)
    assert "ATTUNE_SESSION" not in _call(c, "GET", "/api/window-layout").get_data(as_text=True)
    r = _call(c, "POST", "/api/session", json={"set": {"vol": 1}})
    assert r.status_code == 403
    assert _session_from_script(client)["vol"] == 0.35


# ------------------------------------------------------------ the window's own side

HARNESS = """
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const KEPT ='), b = src.indexOf('const S = {');
const win = JSON.parse(process.argv[3]);
const ls = JSON.parse(process.argv[4]);
const sent = [];
const handlers = {};
win.addEventListener = (n, f) => { handlers[n] = f; };
const ctx = vm.createContext({
  window: win,
  localStorage: { getItem: k => (k in ls ? ls[k] : null), setItem: (k, v) => { ls[k] = v; } },
  fetch: (url, o) => { sent.push([url, JSON.parse(o.body), !!o.keepalive]); return Promise.resolve({}); },
  setTimeout, clearTimeout, JSON, Object, Promise,
});
vm.runInContext(src.slice(a, b) + ';this.store = store;', ctx);
const s = ctx.store, out = {};
out.queue = s.get('queue', []);
out.vol = s.get('vol', 0.9);
out.gone = s.get('lastMix', 'dflt');
out.colW = s.get('colW', 'none');
s.set('queue', [7, 8]); s.set('qpos', 1); s.set('seekTime', 12.5);
out.readBack = s.get('queue', []);
setTimeout(() => {
  out.batched = JSON.parse(JSON.stringify(sent));
  s.set('seekTime', 13.5);
  handlers.pagehide && handlers.pagehide();      // the window closing: no waiting
  out.atClose = sent.slice(out.batched.length);
  s.set('big', 'x'.repeat(70000)); s.flush();
  out.bigKeepalive = sent.length ? sent[sent.length - 1][2] : null;
  console.log(JSON.stringify(out));
}, 500);
"""


def _run(win, ls, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    r = subprocess.run([node, str(h), os.path.join(STATIC, "studio.js"),
                        json.dumps(win), json.dumps(ls)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_installed_window_reads_its_place_from_the_pc(tmp_path):
    out = _run({"ATTUNE_LAYOUT": {}, "ATTUNE_SESSION": {
        "queue": [4, 5, 6], "vol": 0.3, "lastMix": None, "colW": {"title": 1}}}, {}, tmp_path)
    assert out["queue"] == [4, 5, 6] and out["vol"] == 0.3
    assert out["gone"] == "dflt"                 # a null is "not kept", not a value
    assert out["colW"] == "none"                 # layout items have their own home
    assert out["readBack"] == [7, 8]


def test_changes_go_to_the_pc_in_one_send_and_at_once_on_close(tmp_path):
    out = _run({"ATTUNE_SESSION": {}}, {}, tmp_path)
    assert out["batched"] == [["/api/session",
                               {"set": {"queue": [7, 8], "qpos": 1, "seekTime": 12.5}}, True]]
    assert out["atClose"] == [["/api/session", {"set": {"seekTime": 13.5}}, True]]
    assert out["bigKeepalive"] is False          # a browser refuses keepalive on a big body


def test_a_browser_with_its_own_copy_keeps_it(tmp_path):
    out = _run({"ATTUNE_SESSION": {"queue": [4, 5, 6]}},
               {"attune.queue": json.dumps([1])}, tmp_path)
    assert out["queue"] == [1]


def test_a_browser_on_another_computer_sends_nothing(tmp_path):
    out = _run({"ATTUNE_REMOTE": True}, {}, tmp_path)
    assert out["batched"] == [] and out["atClose"] == []


def test_the_window_restores_after_the_player_and_writes_nothing_before(tmp_path):
    boot = open(os.path.join(STATIC, "boot.js"), encoding="utf-8").read()
    assert boot.index("Player.init()") < boot.index("await restorePlace()")
    js = open(os.path.join(STATIC, "studio.js"), encoding="utf-8").read()
    note = js[js.index("function noteView()"):]
    assert note.index("if (S.booting) return;") < note.index("store.set(")
    core = js[js.index("async function initCore()"):]
    assert core.index("S.booting = true;") < core.index("await loadLibrary(true)")
