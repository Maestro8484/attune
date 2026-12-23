"""Where things are kept, and the route that opens one. TODO.md row 90, web/places.py.

What is held here:

  * GET /api/places names every folder and file Attune keeps something in, with the path
    the running program is really using, and says plainly when one is not there yet;
  * POST /api/places/open opens by NAME only. A path sent from the page opens nothing,
    a name that is not on the list opens nothing, and a place that is not there yet is
    neither opened nor created;
  * both stay at the PC: a computer on the home network is refused.

No Explorer window opens in a test: the opener is swapped for a list. The scratch-library
fixture redirects APPDATA and ATTUNE_ENV, so nothing of the operator's is read.
"""
from __future__ import annotations

import os
import sys

import pytest

from test_settings_routes import LOCAL, client  # noqa: F401  (pytest fixture)

LAPTOP = {"REMOTE_ADDR": "192.168.1.50", "attune.lan": True}
THERE = "http://192.168.1.20:8780"

EXPECTED = {"playlists", "library", "home", "settings", "last-session", "collections", "playlist-copies",
            "plex-copies", "handed-out", "logs", "program"}


@pytest.fixture()
def opened(client):
    """The places object with its opener swapped for a recorder."""
    places = client.application.extensions["attune_places"]
    calls = []
    keep = places.opener
    places.opener = lambda path, select=False: calls.append((path, select))
    yield calls
    places.opener = keep


def _places(client):
    r = client.get("/api/places", environ_base=LOCAL)
    assert r.status_code == 200, r.get_data(as_text=True)
    return {p["id"]: p for p in r.get_json()["places"]}


def test_every_stored_thing_is_named_with_a_real_path(client):
    got = _places(client)
    assert EXPECTED <= set(got), sorted(EXPECTED - set(got))
    cfg = os.path.normcase(os.path.normpath(client._attune_config_dir))
    for pid in ("home", "settings", "last-session", "collections", "playlist-copies", "plex-copies",
                "handed-out", "logs"):
        assert os.path.normcase(got[pid]["path"]).startswith(cfg), (pid, got[pid]["path"])
    for p in got.values():
        assert p["name"] and p["what"], p["id"]
        assert os.path.isabs(p["path"]), (p["id"], p["path"])
        assert p["kind"] in ("folder", "file"), p["id"]


def test_the_paths_are_the_ones_the_running_program_uses(client):
    got = _places(client)
    assert got["library"]["exists"] and got["library"]["path"].endswith("scratch.db")
    assert got["library"]["kind"] == "file"
    # the fixture starts the app with its tmp folder as the playlist folder
    assert got["playlists"]["exists"] and os.path.isdir(got["playlists"]["path"])


def test_a_place_that_is_not_there_yet_says_when_it_will_be(client):
    got = _places(client)
    p = got["playlist-copies"]
    assert not p["exists"]
    assert "first time" in p["missing"]
    assert got["library"]["missing"] == ""


def test_a_chosen_folder_not_yet_in_use_is_said(client):
    cfg = client.application.extensions["attune_places"].ctx
    was = cfg["settings"]
    try:
        other = os.path.join(client._attune_config_dir, "another-folder")
        cfg["settings"] = lambda: {**was(), "playlist_dir": other}
        note = _places(client)["playlists"]["note"]
        assert "next time it starts" in note and "another-folder" in note
    finally:
        cfg["settings"] = was


def test_no_playlist_folder_is_said_in_plain_words(client):
    ctx = client.application.extensions["attune_places"].ctx
    was = ctx["playlist_dir"]
    try:
        ctx["playlist_dir"] = ""
        p = _places(client)["playlists"]
        assert p["path"] == "" and not p["exists"]
        assert "No folder is chosen" in p["missing"]
    finally:
        ctx["playlist_dir"] = was


@pytest.mark.skipif(sys.platform != "win32", reason="Explorer is Windows")
def test_open_shows_a_folder_and_selects_a_file(client, opened):
    got = _places(client)
    r = client.post("/api/places/open", json={"id": "playlists"}, environ_base=LOCAL)
    assert r.status_code == 200 and r.get_json()["ok"]
    r = client.post("/api/places/open", json={"id": "library"}, environ_base=LOCAL)
    assert r.status_code == 200
    assert opened == [(got["playlists"]["path"], False), (got["library"]["path"], True)]


@pytest.mark.skipif(sys.platform != "win32", reason="Explorer is Windows")
def test_open_takes_a_name_never_a_path(client, opened):
    for body in ({"id": "C:\\Windows"}, {"path": "C:\\Windows"}, {"id": "../.."},
                 {"id": 7}, {"id": ["playlists"]}, {}):
        r = client.post("/api/places/open", json=body, environ_base=LOCAL)
        assert r.status_code in (400, 404), (body, r.status_code)
    assert opened == []


@pytest.mark.skipif(sys.platform != "win32", reason="Explorer is Windows")
def test_open_does_not_make_a_place_that_is_not_there(client, opened):
    path = _places(client)["plex-copies"]["path"]
    assert not os.path.exists(path)
    r = client.post("/api/places/open", json={"id": "plex-copies"}, environ_base=LOCAL)
    assert r.status_code == 404
    assert "first time" in r.get_json()["error"]
    assert opened == [] and not os.path.exists(path)


def test_a_home_computer_gets_neither_the_list_nor_the_door(client, opened):
    c = client.application.test_client(use_cookies=False)
    r = c.get("/api/places", environ_base=LAPTOP, base_url=THERE)
    assert r.status_code == 403
    r = c.post("/api/places/open", json={"id": "playlists"}, environ_base=LAPTOP,
               base_url=THERE, headers={"Origin": THERE})
    assert r.status_code == 403
    assert opened == []
