"""Open location, from a right-click in the side column (asked for 2026-12-21).

POST /api/open-location opens Explorer on a saved playlist, on the playlist folder or one
folder inside it, or on a folder of the library. Three things are held here: this PC gets
an answer, a computer on the home network is refused, and the caller cannot make it open
a place of its own choosing. Explorer itself is never started: subprocess.Popen is
replaced, and what it was asked to open is what the tests read.
"""
from __future__ import annotations
import importlib.util
import os
import subprocess
import sys

import pytest

from test_settings_routes import APP_PY, _build_scratch_db

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Explorer is Windows-only")

LAPTOP = {"REMOTE_ADDR": "192.168.1.50"}
THERE = "http://192.168.1.10:8780"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    if not os.path.exists(APP_PY):
        pytest.skip(f"web/app.py not found at {APP_PY}")
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("attune-openloc")
    cfg_home = tmp / "config"
    cfg_home.mkdir()
    empty_env = tmp / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    mp.setenv("APPDATA", str(cfg_home))
    mp.setenv("XDG_CONFIG_HOME", str(cfg_home))
    mp.setenv("ATTUNE_ENV", str(empty_env))
    lib = tmp / "library"
    lib.mkdir()
    dbp = _build_scratch_db(str(lib))
    pl = tmp / "playlists"
    (pl / "sub").mkdir(parents=True)
    (pl / "one.m3u8").write_text("#EXTM3U\n", encoding="utf-8")
    (pl / "sub" / "two.m3u8").write_text("#EXTM3U\n", encoding="utf-8")
    (pl / "notes.txt").write_text("not a playlist", encoding="utf-8")
    (tmp / "outside.m3u8").write_text("#EXTM3U\n", encoding="utf-8")
    web_dir = os.path.dirname(APP_PY)
    added = web_dir not in sys.path
    if added:
        sys.path.insert(0, web_dir)
    try:
        spec = importlib.util.spec_from_file_location("attune_app_openloc", APP_PY)
        appmod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(appmod)
        flask_app = appmod.create_app(dbp, engine_name="v2", playlist_dir=str(pl))
    except Exception as e:          # pragma: no cover - environment-dependent
        mp.undo()
        pytest.skip(f"the app could not be stood up: {type(e).__name__}: {e}")
    finally:
        if added and web_dir in sys.path:
            sys.path.remove(web_dir)
    flask_app.config["TESTING"] = True
    opened = []
    mp.setattr(subprocess, "Popen", lambda args, *a, **k: opened.append(list(args)))
    yield flask_app.test_client(), pl, lib, opened
    mp.undo()


def _ask(env, **body):
    client, _pl, _lib, opened = env
    del opened[:]
    r = client.post("/api/open-location", json=body)
    return r, list(opened)


def test_a_playlist_opens_with_its_file_selected(env):
    r, opened = _ask(env, kind="playlist", name="one.m3u8")
    assert r.status_code == 200, r.get_json()
    assert opened == [["explorer", "/select,", os.path.realpath(env[1] / "one.m3u8")]]


def test_a_playlist_in_a_subfolder_opens_too(env):
    r, opened = _ask(env, kind="playlist", name="sub/two.m3u8")
    assert r.status_code == 200, r.get_json()
    assert opened[0][2] == os.path.realpath(env[1] / "sub" / "two.m3u8")


def test_the_playlist_folder_and_a_folder_inside_it_open(env):
    r, opened = _ask(env, kind="playlists", name="")
    assert r.status_code == 200 and opened == [["explorer", os.path.realpath(env[1])]]
    r, opened = _ask(env, kind="playlists", name="sub")
    assert r.status_code == 200 and opened == [["explorer", os.path.realpath(env[1] / "sub")]]


def test_a_library_folder_opens(env):
    r, opened = _ask(env, kind="folder", name=str(env[2]))
    assert r.status_code == 200, r.get_json()
    assert len(opened) == 1 and os.path.normcase(opened[0][1]) == os.path.normcase(str(env[2]))


@pytest.mark.parametrize("body", [
    {"kind": "playlist", "name": "../outside.m3u8"},      # out of the playlist folder
    {"kind": "playlist", "name": "nothing-here.m3u8"},    # no such file
    {"kind": "playlist", "name": "notes.txt"},            # a file, not a playlist
    {"kind": "playlist", "name": ""},                     # the folder is not a playlist
    {"kind": "playlists", "name": ".."},
    {"kind": "playlists", "name": "no-such-folder"},
    {"kind": "folder", "name": ""},
    {"kind": "folder", "name": "C:/Windows"},             # a real folder, not the library's
    {"kind": "elsewhere", "name": "C:/"},
    {},
])
def test_a_place_the_server_does_not_know_is_refused(env, body):
    r, opened = _ask(env, **body)
    assert r.status_code in (400, 404), (r.status_code, r.get_json())
    assert opened == []


def test_a_library_folder_is_not_opened_by_part_of_its_name(env):
    # "…\libr" is the start of "…\library" as text, and no folder of the library
    r, opened = _ask(env, kind="folder", name=str(env[2])[:-3])
    assert r.status_code == 404 and opened == []


def test_a_home_network_computer_is_refused(env):
    client, _pl, _lib, opened = env
    del opened[:]
    r = client.post("/api/open-location", json={"kind": "playlists", "name": ""},
                    environ_overrides=dict(LAPTOP), base_url=THERE,
                    headers={"Origin": THERE})
    assert r.status_code == 403, (r.status_code, r.get_data(as_text=True))
    assert "Attune machine itself" in r.get_data(as_text=True)
    assert opened == []


def test_playing_a_folder_takes_the_songs_of_its_subfolders(env):
    """An artist's folder holds album folders and no song of its own. Play and Add to queue
    on it ask with deep=1; the folder tree's own question still lists one level."""
    client, _pl, lib, _opened = env
    parent = str(lib.parent)
    j = client.get("/api/lib/folders", query_string={"path": parent}).get_json()
    assert j["rows"] == [] and [f["n"] for f in j["folders"]] == [12]
    j = client.get("/api/lib/folders", query_string={"path": parent, "deep": 1}).get_json()
    assert j["total"] == 12 and sorted(j["ids"]) == list(range(12))
    j = client.get("/api/lib/folders", query_string={"path": str(lib)[:-3], "deep": 1}).get_json()
    assert j["total"] == 0 and j["ids"] == []
