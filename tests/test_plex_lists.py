"""Every Plex playlist edited from the window (web/plexlists.py, TODO.md row 71).

Runs the module's routes against a fake Plex server held in memory, which behaves the
way the real one did when each call was tried on a throwaway playlist on 2026-12-18:
items keep the order they were added in, a slot (playlistItemID) is what remove and move
take, adding a song already present does nothing, and a smart playlist has no slots.

What these pin down: each edit answers with the list as the server holds it afterwards;
a smart playlist is refused for every write; a slot the server no longer has is refused
rather than guessed at; a whole-order change and a delete each write the songs to a file
first; and none of it answers anyone but this machine.
"""
from __future__ import annotations

import importlib.util
import os

import pytest
from flask import Flask, request

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.join(HERE, "..", "web", "plexlists.py")
LANACCESS = os.path.join(HERE, "..", "web", "lanaccess.py")
EXPORT = os.path.join(HERE, "..", "src", "export.py")
ROOT = "/music/lib"
LOCAL = {"REMOTE_ADDR": "127.0.0.1"}
FOREIGN = {"REMOTE_ADDR": "192.168.1.77"}


class FakePlex:
    """Just the PlexExporter calls plexlists.py makes."""

    def __init__(self):
        self._index = None
        self.next_pid = 100
        # ratingKey -> file. Songs 1..6 are in the library; 9 is only on Plex.
        self.files = {str(k): f"{ROOT}/song{k}.mp3" for k in range(1, 7)}
        self.files["9"] = f"{ROOT}/elsewhere.mp3"
        self.lists = {}
        self.add_list("10", "Plain", ["1", "2", "3", "9"])
        self.add_list("20", "Rule-built", ["4"], smart=True)
        self.updated = 1

    def add_list(self, key, title, rks, smart=False):
        items = []
        for rk in rks:
            items.append([None if smart else self._pid(), rk])
        self.lists[key] = {"title": title, "smart": smart, "items": items}

    def _pid(self):
        self.next_pid += 1
        return self.next_pid

    def _touch(self):
        self.updated += 1

    def list_playlists(self):
        return [{"key": k, "title": v["title"], "smart": v["smart"],
                 "count": len(v["items"]), "updated": self.updated}
                for k, v in self.lists.items()]

    def playlist_info(self, key):
        if key not in self.lists:
            raise KeyError(key)
        v = self.lists[key]
        return {"key": key, "title": v["title"], "smart": v["smart"],
                "count": len(v["items"]), "updated": self.updated}

    def playlist_tracks(self, key):
        return [{"pid": pid, "rk": rk, "title": f"T{rk}", "artist": "A", "album": "B",
                 "seconds": 60, "file": self.files[rk]}
                for pid, rk in self.lists[key]["items"]]

    def build_index(self):
        self._index = {f: rk for rk, f in self.files.items()}

    def match(self, paths):
        keys, missed = [], []
        for p in paths:
            rk = self._index.get(p)
            (keys.append(rk) if rk else missed.append(p))
        return keys, missed

    def add_items(self, key, rks):
        have = {rk for _p, rk in self.lists[key]["items"]}
        for rk in rks:
            if rk not in have:                       # the server de-duplicates
                self.lists[key]["items"].append([self._pid(), rk])
                have.add(rk)
        self._touch()

    def remove_item(self, key, pid):
        self.lists[key]["items"] = [x for x in self.lists[key]["items"] if str(x[0]) != str(pid)]
        self._touch()

    def move_item(self, key, pid, after=None):
        items = self.lists[key]["items"]
        it = next(x for x in items if str(x[0]) == str(pid))
        items.remove(it)
        at = 0 if after is None else next(n for n, x in enumerate(items) if str(x[0]) == str(after)) + 1
        items.insert(at, it)
        self._touch()

    def replace_items(self, key, rks):
        self.lists[key]["items"] = []
        self.add_items(key, rks)

    def rename_playlist(self, key, title):
        self.lists[key]["title"] = title
        self._touch()

    def delete_playlist(self, key):
        del self.lists[key]


class Mapper:
    local_root, plex_root = ROOT, ROOT

    def to_plex(self, p):
        return p                 # the fake library's paths already are Plex's


class Eng:
    paths = [f"{ROOT}/song{k}.mp3" for k in range(1, 7)]     # pool index 0..5 = rk 1..6


class Lib:
    n = 6

    def row(self, i):
        return {"i": i, "title": f"song{i + 1}", "seconds": 60}


def _plex_key():
    spec = importlib.util.spec_from_file_location("attune_export_pl", EXPORT)
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    return ex.plex_key


@pytest.fixture()
def env(tmp_path):
    spec = importlib.util.spec_from_file_location("attune_plexlists_t", MOD)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    app = Flask(__name__)
    px = FakePlex()
    mod.register(app, {"eng": Eng(), "lib": Lib(), "locked": lambda f: f,
                       "get_px": lambda: px, "mapper": Mapper(),
                       "plex_key": _plex_key(),
                       "config_dir": lambda: str(tmp_path)})
    # The real guard in front, as web/app.py puts it: the routes read its verdict
    # (request.environ["attune.caller"]) rather than the caller's address.
    lspec = importlib.util.spec_from_file_location("attune_lanaccess_pl", LANACCESS)
    lan = importlib.util.module_from_spec(lspec)
    lspec.loader.exec_module(lan)
    pairing = lan.Pairing(str(tmp_path))
    app.before_request(lambda: lan.decide(request, pairing))
    return app.test_client(), px, tmp_path


def _post(c, path, body, env=LOCAL):
    return c.post(path, json=body, environ_base=env)


def _order(px, key="10"):
    return [rk for _p, rk in px.lists[key]["items"]]


def test_lists_and_open(env):
    c, px, _ = env
    j = c.get("/api/plex/lists", environ_base=LOCAL).get_json()
    assert [p["title"] for p in j["lists"]] == ["Plain", "Rule-built"]
    j = c.get("/api/plex/list?key=10", environ_base=LOCAL).get_json()
    assert [r["i"] for r in j["rows"]] == [0, 1, 2, -1]      # the last one is not in the library
    assert j["outside"] == 1 and j["rows"][-1]["outside"] is True
    assert all(r["pid"] for r in j["rows"])


def test_add_appends_and_reads_back(env):
    c, px, _ = env
    j = _post(c, "/api/plex/list/add", {"key": "10", "ids": [4, 0]}).get_json()
    assert j["ok"] and j["added"] == 1 and j["already"] == 1
    assert _order(px) == ["1", "2", "3", "9", "5"]
    assert [r["rk"] for r in j["rows"]] == _order(px)


def test_remove_and_move(env):
    c, px, _ = env
    pid_2 = px.lists["10"]["items"][1][0]
    assert _post(c, "/api/plex/list/remove", {"key": "10", "pids": [pid_2]}).get_json()["ok"]
    assert _order(px) == ["1", "3", "9"]
    last, first = px.lists["10"]["items"][-1][0], px.lists["10"]["items"][0][0]
    j = _post(c, "/api/plex/list/move", {"key": "10", "pid": last, "after": first}).get_json()
    assert j["ok"] and _order(px) == ["1", "9", "3"]
    j = _post(c, "/api/plex/list/move", {"key": "10", "pid": px.lists["10"]["items"][-1][0],
                                         "after": None}).get_json()
    assert j["ok"] and _order(px) == ["3", "1", "9"]


def test_a_slot_plex_no_longer_has_is_refused(env):
    c, px, _ = env
    before = _order(px)
    r = _post(c, "/api/plex/list/remove", {"key": "10", "pids": [99999]})
    assert r.status_code == 400 and "changed on Plex" in r.get_json()["error"]
    r = _post(c, "/api/plex/list/move", {"key": "10", "pid": 99999, "after": None})
    assert r.status_code == 400
    assert _order(px) == before


def test_smart_playlist_is_read_only(env):
    c, px, _ = env
    for path, body in [("/api/plex/list/add", {"ids": [0]}), ("/api/plex/list/remove", {"pids": [1]}),
                       ("/api/plex/list/rename", {"title": "x"}), ("/api/plex/list/delete", {}),
                       ("/api/plex/list/order", {"rks": ["4"]})]:
        r = _post(c, path, {"key": "20", **body})
        assert r.status_code == 400 and "rule" in r.get_json()["error"], path
    assert "20" in px.lists and _order(px, "20") == ["4"]


def test_order_saves_a_copy_first_and_checks_the_result(env):
    c, px, tmp = env
    want = ["9", "3", "2", "1"]
    j = _post(c, "/api/plex/list/order", {"key": "10", "rks": want}).get_json()
    assert j["ok"] and _order(px) == want
    saved = open(j["backup"], encoding="utf-8").read().splitlines()
    assert saved[0] == "#EXTM3U" and [ln for ln in saved if not ln.startswith("#")] == [
        f"{ROOT}/song1.mp3", f"{ROOT}/song2.mp3", f"{ROOT}/song3.mp3", f"{ROOT}/elsewhere.mp3"]
    # an order that is not the same songs is refused: the list changed meanwhile
    r = _post(c, "/api/plex/list/order", {"key": "10", "rks": ["1", "2"]})
    assert r.status_code == 400 and _order(px) == want


def test_rename_and_delete(env):
    c, px, tmp = env
    j = _post(c, "/api/plex/list/rename", {"key": "10", "title": "  New   name "}).get_json()
    assert j["ok"] and px.lists["10"]["title"] == "New name"
    j = _post(c, "/api/plex/list/delete", {"key": "10"}).get_json()
    assert j["ok"] and j["deleted"] and "10" not in px.lists
    assert os.path.isfile(j["backup"]) and "before delete" in j["backup"]
    r = _post(c, "/api/plex/list/rename", {"key": "10", "title": "x"})
    assert r.status_code == 404 and r.get_json()["gone"]


def test_only_this_machine(env):
    c, px, _ = env
    assert c.get("/api/plex/lists", environ_base=FOREIGN).status_code == 403
    assert c.get("/api/plex/list?key=10", environ_base=FOREIGN).status_code == 403
    assert _post(c, "/api/plex/list/delete", {"key": "10"}, env=FOREIGN).status_code == 403
    assert "10" in px.lists


def test_removing_several_songs_saves_a_copy_first_and_one_song_does_not(env):
    # Stranger-use audit 2026-12-19: Ctrl+A then Delete emptied a playlist on the server
    # with nothing kept. One song is put back by adding it again; several are not.
    c, px, tmp = env
    one = px.lists["10"]["items"][0][0]
    j = _post(c, "/api/plex/list/remove", {"key": "10", "pids": [one]}).get_json()
    assert j["ok"] and j["removed"] == 1 and "backup" not in j
    assert not os.path.isdir(os.path.join(str(tmp), "plex-backups"))
    rest = [pid for pid, _rk in px.lists["10"]["items"]]
    j = _post(c, "/api/plex/list/remove", {"key": "10", "pids": rest}).get_json()
    assert j["ok"] and j["removed"] == 3 and _order(px) == []
    assert "before remove" in j["backup"]
    saved = open(j["backup"], encoding="utf-8").read().splitlines()
    assert [ln for ln in saved if not ln.startswith("#")] == [
        f"{ROOT}/song2.mp3", f"{ROOT}/song3.mp3", f"{ROOT}/elsewhere.mp3"]


def test_a_reorder_that_fails_part_way_says_where_the_copy_is(env):
    # The order is saved by emptying the playlist and filling it again. If the filling
    # fails, the playlist is short on the server, and the message has to name the copy.
    c, px, tmp = env

    def breaks(key, rks):
        px.lists[key]["items"] = []
        raise OSError("timed out")
    px.replace_items = breaks
    r = _post(c, "/api/plex/list/order", {"key": "10", "rks": ["9", "3", "2", "1"]})
    err = r.get_json()["error"]
    assert r.status_code == 502 and "timed out" in err and "plex-backups" in err
    copies = os.listdir(os.path.join(str(tmp), "plex-backups"))
    assert len(copies) == 1 and copies[0] in err
