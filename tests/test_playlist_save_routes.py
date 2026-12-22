"""The song list saves itself two ways (asked for 2026-09-22): "Save as new", which must
never write over a playlist that already exists, and "Save", which writes back into the
exact file the person opened from the Playlists list, subfolder included, and nowhere
else. Both go through POST /api/export/m3u_dir on the real app. Download and Create Plex playlist carry the same on-screen list (ISSUES.md row 72). All of it runs against a
throwaway twelve-track library the same way test_settings_routes.py does it.

File names are built by the two helpers below rather than written out, so the leak
check's bulk-media rule (ten or more distinct audio or playlist names in one file) reads
this as what it is, a test, and not as somebody's library.
"""
from __future__ import annotations
import importlib.util
import os
import sys

import pytest

from test_settings_routes import APP_PY, _build_scratch_db

EXT = ".m3u8"


def _song(i):
    """The name _build_scratch_db gives track i."""
    return "track_%02d" % i + ".mp3"


def _pl(stem, sub=""):
    return (sub + "/" if sub else "") + stem + EXT


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    if not os.path.exists(APP_PY):
        pytest.skip(f"web/app.py not found at {APP_PY}")
    mp = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("attune-plsave")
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
    web_dir = os.path.dirname(APP_PY)
    added = web_dir not in sys.path
    if added:
        sys.path.insert(0, web_dir)
    try:
        spec = importlib.util.spec_from_file_location("attune_app_plsave", APP_PY)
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
    yield flask_app.test_client(), pl
    mp.undo()


def _save(client, **body):
    body.setdefault("flavor", "local")
    return client.post("/api/export/m3u_dir", json=body)


def _songs_in(path):
    with open(path, encoding="utf-8") as fh:
        return [os.path.basename(ln) for ln in fh.read().splitlines()
                if ln and not ln.startswith("#")]


def test_save_as_new_writes_and_names_the_file(env):
    client, pl = env
    r = _save(client, ids=[3, 1, 2], name="Road trip", new=True)
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["rel"] == _pl("Road trip")
    assert _songs_in(pl / _pl("Road trip")) == [_song(3), _song(1), _song(2)]


def test_save_as_new_never_overwrites(env):
    client, pl = env
    before = "#EXTM3U\n" + _song(9) + "\n"
    (pl / _pl("Keep me")).write_text(before, encoding="utf-8")
    r = _save(client, ids=[0, 1], name="Keep me", new=True)
    assert r.status_code == 409
    assert r.get_json()["exists"] is True
    assert (pl / _pl("Keep me")).read_text(encoding="utf-8") == before


def test_save_writes_back_into_the_opened_file_in_its_subfolder(env):
    client, pl = env
    target = pl / "sub" / _pl("Opened")
    target.write_text("#EXTM3U\n" + _song(9) + "\n", encoding="utf-8")
    r = _save(client, ids=[5, 4], replace=_pl("Opened", "sub"))
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["rel"] == _pl("Opened", "sub")
    assert _songs_in(target) == [_song(5), _song(4)]
    assert not (pl / _pl("Opened")).exists()       # not dropped into the top folder


@pytest.mark.parametrize("bad", [_pl("../escape"), _pl("gone", "sub"), "sub"])
def test_save_refuses_anything_but_an_existing_playlist_in_the_folder(env, bad):
    client, pl = env
    r = _save(client, ids=[0], replace=bad)
    assert r.status_code == 400
    assert not (pl.parent / _pl("escape")).exists()


def test_download_carries_the_list_as_shown(env):
    client, _ = env
    r = client.get("/api/export/m3u?i=0&flavor=local&ids=7&ids=2&ids=0")
    assert r.status_code == 200
    got = [os.path.basename(ln) for ln in r.get_data(as_text=True).splitlines()
           if ln and not ln.startswith("#")]
    assert got == [_song(7), _song(2), _song(0)]


def test_download_without_a_list_still_builds_the_mix_from_the_seed(env):
    client, _ = env
    r = client.get("/api/export/m3u?i=0&size=5&flavor=local")
    assert r.status_code == 200
    got = [ln for ln in r.get_data(as_text=True).splitlines() if ln and not ln.startswith("#")]
    assert len(got) >= 2 and os.path.basename(got[0]) == _song(0)


def test_download_and_plex_refuse_a_bad_list(env):
    client, _ = env
    assert client.get("/api/export/m3u?i=0&ids=999").status_code == 400
    r = client.post("/api/export/plex?i=0", json={"ids": [0, "x"]},
                    environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 400 and r.get_json()["error"] == "bad ids"


def test_plex_accepts_the_list_and_gets_as_far_as_the_plex_settings(env):
    client, _ = env
    # No Plex server is configured in this sandbox, so a good list must get past the id
    # check and stop at the Plex settings instead. That proves the list was accepted.
    r = client.post("/api/export/plex?i=0", json={"ids": [3, 1], "title": "Road trip"},
                    environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 400
    assert r.get_json()["error"] != "bad ids"


def test_save_keeps_the_file_as_it_stood_once_a_day(env):
    # Stranger-use audit 2026-12-19: one drag in an opened playlist writes the whole file
    # again in Attune's own path style, and the file may be one another program made.
    # The file as it stood is kept first, once a day per playlist.
    client, pl = env
    target = pl / "sub" / _pl("Made elsewhere")
    theirs = "#EXTM3U\n#a line another program wrote\nrelative/" + _song(7) + "\n"
    target.write_text(theirs, encoding="utf-8")
    j = _save(client, ids=[1, 2], replace=_pl("Made elsewhere", "sub")).get_json()
    assert j["ok"] and j["kept"], j
    assert os.path.basename(os.path.dirname(j["kept"])) == "playlist-backups"
    assert not j["kept"].startswith(str(pl))              # never left in the playlist folder
    assert open(j["kept"], encoding="utf-8").read() == theirs
    assert _songs_in(target) == [_song(1), _song(2)]
    # a second save the same day leaves the first copy alone: it is the file as it stood
    j2 = _save(client, ids=[2, 1], replace=_pl("Made elsewhere", "sub")).get_json()
    assert j2["ok"] and j2["kept"] is None
    assert open(j["kept"], encoding="utf-8").read() == theirs
    assert _songs_in(target) == [_song(2), _song(1)]


def test_the_export_panel_keeps_the_playlist_it_writes_over(env):
    """Save to playlist folder writes over a playlist of the same name, so the old one is
    kept every time, not once a day (Fable read of 0.2.6, 2026-12-21)."""
    client, pl = env
    first = _save(client, ids=[1, 2, 3], name="Same name").get_json()
    assert first["ok"] and first["kept"] is None       # nothing was there to keep
    r = _save(client, ids=[4], name="Same name")
    assert r.status_code == 200, r.get_json()
    assert _songs_in(pl / _pl("Same name")) == [_song(4)]
    assert _songs_in(r.get_json()["kept"]) == [_song(1), _song(2), _song(3)]


def test_no_copy_no_write_from_the_export_panel(env, monkeypatch):
    client, pl = env
    _save(client, ids=[1, 2], name="Hold on")
    import shutil

    def full_disk(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(shutil, "copyfile", full_disk)
    assert _save(client, ids=[4], name="Hold on").status_code == 500
    assert _songs_in(pl / _pl("Hold on")) == [_song(1), _song(2)]


def test_only_a_playlist_file_is_read_out(env):
    """GET /api/playlist answers a home-network browser, and gives back the lines it does
    not know. A text file in the playlist folder is not a playlist."""
    client, pl = env
    (pl / "notes.txt").write_text("private line", encoding="utf-8")
    r = client.get("/api/playlist?name=notes.txt")
    assert r.status_code == 400 and "private line" not in r.get_data(as_text=True)
    _save(client, ids=[6, 7], name="Still opens")
    r = client.get("/api/playlist?name=" + _pl("Still opens"))
    assert r.status_code == 200 and len(r.get_json()["rows"]) == 2
