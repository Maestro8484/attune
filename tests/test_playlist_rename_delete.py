"""Rename and delete a saved playlist file, from a right-click in the side column. Joe
2026-12-21: "build rename and delete".

Held here: this PC gets an answer, a computer on the home network is refused, a playlist
can only be one the Playlists list could show, a rename never writes over another file or
leaves its folder, and a delete keeps a copy first.
"""
from __future__ import annotations
import importlib.util
import os
import sys

import pytest

from test_settings_routes import APP_PY, _build_scratch_db

EXT = ".m3u8"
LAPTOP = {"REMOTE_ADDR": "192.168.1.50"}
THERE = "http://192.168.1.10:8780"
BODY = "#EXTM3U\n#EXTINF:1,a - b\nC:/x.mp3\n"


@pytest.fixture()
def env(tmp_path):
    if not os.path.exists(APP_PY):
        pytest.skip(f"web/app.py not found at {APP_PY}")
    mp = pytest.MonkeyPatch()
    cfg_home = tmp_path / "config"
    cfg_home.mkdir()
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("", encoding="utf-8")
    mp.setenv("APPDATA", str(cfg_home))
    mp.setenv("XDG_CONFIG_HOME", str(cfg_home))
    mp.setenv("ATTUNE_ENV", str(empty_env))
    lib = tmp_path / "library"
    lib.mkdir()
    dbp = _build_scratch_db(str(lib))
    pl = tmp_path / "playlists"
    (pl / "sub").mkdir(parents=True)
    (pl / ("one" + EXT)).write_text(BODY, encoding="utf-8")
    (pl / ("two" + EXT)).write_text(BODY, encoding="utf-8")
    (pl / "sub" / ("three" + EXT)).write_text(BODY, encoding="utf-8")
    (pl / "notes.txt").write_text("not a playlist", encoding="utf-8")
    (tmp_path / ("outside" + EXT)).write_text(BODY, encoding="utf-8")
    web_dir = os.path.dirname(APP_PY)
    added = web_dir not in sys.path
    if added:
        sys.path.insert(0, web_dir)
    try:
        spec = importlib.util.spec_from_file_location("attune_app_plrd", APP_PY)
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
    yield flask_app.test_client(), pl, tmp_path
    mp.undo()


def test_a_playlist_is_renamed_in_its_folder(env):
    client, pl, _ = env
    r = client.post("/api/playlist/rename", json={"name": "one" + EXT, "to": "first"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["rel"] == "first" + EXT
    assert not (pl / ("one" + EXT)).exists()
    assert (pl / ("first" + EXT)).read_text(encoding="utf-8") == BODY


def test_a_playlist_in_a_subfolder_stays_in_it(env):
    client, pl, _ = env
    r = client.post("/api/playlist/rename", json={"name": "sub/three" + EXT, "to": "3rd"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["rel"] == "sub/3rd" + EXT
    assert (pl / "sub" / ("3rd" + EXT)).exists()


def test_a_rename_never_writes_over_another_playlist(env):
    client, pl, _ = env
    r = client.post("/api/playlist/rename", json={"name": "one" + EXT, "to": "two"})
    assert r.status_code == 409
    assert (pl / ("one" + EXT)).exists() and (pl / ("two" + EXT)).exists()


@pytest.mark.parametrize("to", ["../escaped", "sub/moved", "..", "   ", ""])
def test_a_rename_cannot_leave_the_folder(env, to):
    client, pl, tmp = env
    r = client.post("/api/playlist/rename", json={"name": "one" + EXT, "to": to})
    if r.status_code == 200:
        # a slash or dots are cleaned out of the name: the file stays beside where it was
        assert os.path.dirname(os.path.join(str(pl), r.get_json()["rel"])) == str(pl)
    else:
        assert r.status_code == 400
        assert (pl / ("one" + EXT)).exists()
    assert not (tmp / ("escaped" + EXT)).exists()


@pytest.mark.parametrize("route", ["/api/playlist/rename", "/api/playlist/delete"])
@pytest.mark.parametrize("name", ["../outside" + EXT, "nothing" + EXT, "notes.txt", "", "sub"])
def test_a_file_the_list_could_not_show_is_refused(env, route, name):
    client, pl, tmp = env
    r = client.post(route, json={"name": name, "to": "renamed"})
    assert r.status_code == 400, (r.status_code, r.get_json())
    assert (tmp / ("outside" + EXT)).exists() and (pl / "notes.txt").exists()


def test_a_delete_keeps_a_copy_first(env):
    client, pl, tmp = env
    r = client.post("/api/playlist/delete", json={"name": "sub/three" + EXT})
    assert r.status_code == 200, r.get_json()
    kept = r.get_json()["kept"]
    assert not (pl / "sub" / ("three" + EXT)).exists()
    assert os.path.isfile(kept) and open(kept, encoding="utf-8").read() == BODY
    assert os.path.dirname(kept) == str(tmp / "config" / "Attune" / "playlist-backups")


@pytest.mark.parametrize("route", ["/api/playlist/rename", "/api/playlist/delete"])
def test_a_home_network_computer_is_refused(env, route):
    client, pl, _ = env
    r = client.post(route, json={"name": "one" + EXT, "to": "renamed"},
                    environ_overrides=dict(LAPTOP), base_url=THERE,
                    headers={"Origin": THERE})
    assert r.status_code == 403, (r.status_code, r.get_data(as_text=True))
    assert "Attune machine itself" in r.get_data(as_text=True)
    assert (pl / ("one" + EXT)).exists()
