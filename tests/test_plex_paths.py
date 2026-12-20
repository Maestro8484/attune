"""How Attune finds a song on Plex (ISSUES.md rows 148, 155 and 156, 2026-12-20).

A song is found on Plex by rewriting its path on this PC into the path Plex keeps,
then looking that up in Plex's own list of files. Three things broke that for a
stranger, and these pin each one:

  * a Plex server on Windows keeps backslash paths, and the rewrite always joined with
    a forward slash, so not one song matched (row 156);
  * the lookup was exact text, so one capital letter or slash different failed a song
    (row 155);
  * the two music folders needed a restart before they took effect, and Test
    connection never said which folder Plex keeps the library in (row 148).

Nothing here talks to a real Plex server or reads the real library: the server is a
stand-in that answers with the shapes a real one returns, and the app is stood up on a
throwaway twelve-song database with its settings in a scratch folder.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT = os.path.join(HERE, "..", "src", "export.py")
BS = chr(92)                      # one backslash, written so no tool can double it


@pytest.fixture(scope="module")
def ex():
    spec = importlib.util.spec_from_file_location("attune_export_paths", EXPORT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def win(*parts):
    return BS.join(parts)


# ----------------------------------------------------------------- the rewrite itself

def test_a_windows_plex_root_gives_a_windows_path(ex):
    m = ex.PathMapper(win("D:", "Music"), plex_root=win("E:", "Plex Music"))
    got = m.to_plex(win("D:", "Music", "Abba", "Gold", "01 x.mp3"))
    assert got == win("E:", "Plex Music", "Abba", "Gold", "01 x.mp3")


def test_a_nas_plex_root_still_gives_forward_slashes(ex):
    m = ex.PathMapper(win("M:", "Music"), plex_root="/volume1/music")
    assert m.to_plex(win("M:", "Music", "Abba", "01 x.mp3")) == "/volume1/music/Abba/01 x.mp3"


def test_a_trailing_backslash_on_the_plex_root_is_not_doubled(ex):
    m = ex.PathMapper(win("D:", "Music"), plex_root=win("D:", "Music") + BS)
    assert m.to_plex(win("D:", "Music", "a.mp3")) == win("D:", "Music", "a.mp3")


def test_paths_compare_whatever_their_slashes_and_capitals(ex):
    assert ex.plex_key(win("D:", "Music", "Abba", "a.mp3")) == ex.plex_key("d:/music/ABBA/a.mp3")
    assert ex.plex_key("/music/Abba/a.mp3") != ex.plex_key("/music/Abba/b.mp3")


# ------------------------------------------------------- matching against Plex's list

class _FakeSection:
    """Plex's answer to GET /library/sections/<key>/all, one page."""

    def __init__(self, files):
        self.files = files

    def __call__(self, path, params=None):
        meta = [{"ratingKey": str(n), "Media": [{"Part": [{"file": f}]}]}
                for n, f in enumerate(self.files, start=1)]
        return {"MediaContainer": {"Metadata": meta, "totalSize": len(meta)}}


def _exporter(ex, mapper, plex_files):
    px = ex.PlexExporter("http://127.0.0.1:32400", "k", "1", "m", mapper)
    px._get = _FakeSection(plex_files)
    return px


def test_a_plex_server_on_windows_matches_songs(ex):
    """The case that matched nothing before: Plex on the same Windows PC."""
    root = win("D:", "Music")
    mapper = ex.PathMapper(root, plex_root=root)
    plex_files = [win("D:", "Music", "Abba", "Gold", "01 Dancing Queen.mp3"),
                  win("D:", "Music", "Abba", "Gold", "02 Waterloo.mp3")]
    px = _exporter(ex, mapper, plex_files)
    keys, missed = px.match(list(plex_files))
    assert keys == ["1", "2"] and missed == []


def test_one_capital_letter_does_not_fail_a_song(ex):
    mapper = ex.PathMapper(win("M:", "Music"), plex_root="/volume1/music")
    px = _exporter(ex, mapper, ["/volume1/music/Abba/Gold/01 x.mp3"])
    keys, missed = px.match([win("M:", "Music", "abba", "Gold", "01 x.mp3")])
    assert keys == ["1"] and missed == []


def test_a_song_plex_does_not_have_is_still_missed(ex):
    mapper = ex.PathMapper(win("M:", "Music"), plex_root="/volume1/music")
    px = _exporter(ex, mapper, ["/volume1/music/Abba/01 x.mp3"])
    keys, missed = px.match([win("M:", "Music", "Abba", "02 y.mp3")])
    assert keys == [] and len(missed) == 1


# ------------------------------------------------- Test connection names Plex's folder

def test_test_connection_reports_the_folder_plex_keeps_each_library_in(ex, monkeypatch):
    answers = {
        "/identity": {"MediaContainer": {"machineIdentifier": "abc"}},
        "/library/sections": {"MediaContainer": {"Directory": [
            {"key": "3", "title": "Music", "type": "artist", "count": 5,
             "Location": [{"id": 1, "path": win("D:", "Music")}]},
            {"key": "4", "title": "Films", "type": "movie",
             "Location": [{"id": 2, "path": win("D:", "Films")}]},
        ]}},
        "/": {"MediaContainer": {"friendlyName": "Den PC"}},
    }

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        path = req.full_url.split(":32400", 1)[1] or "/"
        return _Resp(json.dumps(answers[path]).encode())

    monkeypatch.setattr(ex.urllib.request, "urlopen", fake_urlopen)
    res = ex.probe_plex("http://127.0.0.1:32400", "k")
    assert res["libraries"] == [{"key": "3", "title": "Music", "count": 5,
                                 "locations": [win("D:", "Music")]}]
