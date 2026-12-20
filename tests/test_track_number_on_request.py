"""A row's track number is read from the song file only when the window is showing it.

The Track column has been off by default since 2026-09-22, but every list page still opened
all 200 of its song files to read the number for it: about 1.9 s for a page of songs not seen
before, against 35 ms for everything else on the page (measured 2026-12-19 on the 21,183-song
library, _build-log/vetting/profile-before-21k.txt). Now the window says when the column is not
shown (tn=0) and the server skips the read. Held here:

  1. with tn=0 no song file is opened, the number comes back 0 and the rest of each row is
     what it was;
  2. without tn the number is read as before, for the routes the window asks rows from;
  3. the window adds tn=0 to the routes that answer with rows, only when the column is off,
     and never to any other route (run from studio.js itself, under node).
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
STUDIO_JS = os.path.join(os.path.dirname(HERE), "web", "static", "studio.js")

from test_collections_fit import client      # noqa: E402,F401


def _pass_finished(client):
    """Wait for the background pass that keeps each song's details (web/audioinfo.py)."""
    import time
    for _ in range(200):
        if not client.get("/api/lib/audioinfo/status").get_json()["running"]:
            return
        time.sleep(0.05)
    raise AssertionError("the background pass did not finish")


@pytest.fixture()
def tag_reads(monkeypatch, client):
    """Every tag read the server makes from here on, as the list of files opened; each file
    says track 7. The background pass is let finish first, so what is counted is what rows read."""
    _pass_finished(client)
    import mutagen
    opened = []

    def fake(path, easy=False):
        if not easy:
            return None        # the background bitrate pass (audioinfo.py), not a row's read
        opened.append(path)
        return {"tracknumber": ["7/12"]}

    monkeypatch.setattr(mutagen, "File", fake)
    return opened


def test_no_file_is_opened_when_the_column_is_off(client, tag_reads):
    off = client.get("/api/lib/tracks?limit=10&tn=0").get_json()
    assert len(off["rows"]) == 10
    assert tag_reads == []
    assert all(r["track"] == 0 for r in off["rows"])

    # Column on. Since 2026-12-19 the library file keeps each song's track number, read once by
    # the background pass, so these rows open no file either (tests/test_track_number_kept.py
    # holds the other half: a song not read yet is still read from its file).
    on = client.get("/api/lib/tracks?limit=10").get_json()
    assert tag_reads == []
    assert all(isinstance(r["track"], int) for r in on["rows"])
    strip = lambda rows: [{k: v for k, v in r.items() if k != "track"} for r in rows]
    assert strip(on["rows"]) == strip(off["rows"])
    assert {k: v for k, v in on.items() if k != "rows"} == {k: v for k, v in off.items() if k != "rows"}

    # a window with the column off is still told 0: what a row says must not depend on what
    # somebody looked at earlier
    again = client.get("/api/lib/tracks?limit=10&tn=0").get_json()
    assert all(r["track"] == 0 for r in again["rows"])


def test_the_rows_a_mix_is_shown_with_follow_the_same_rule(client, tag_reads):
    off = client.get("/api/lib/rows?i=20&i=21&i=22&tn=0").get_json()["rows"]
    assert [r["i"] for r in off] == [20, 21, 22] and tag_reads == []
    assert all(r["track"] == 0 for r in off)
    on = client.get("/api/lib/rows?i=20&i=21&i=22").get_json()["rows"]
    assert tag_reads == [] and all(isinstance(r["track"], int) for r in on)


HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
function grab(name) {
  const at = src.search(new RegExp('\\nfunction ' + name + '[(]'));
  if (at < 0) throw new Error('studio.js has no function ' + name);
  let j = src.indexOf('{', src.indexOf(')', at)), depth = 0;
  for (; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}' && --depth === 0) break;
  }
  return src.slice(at, j + 1);
}
const routes = src.match(/\nconst ROW_ROUTES = \[[^\]]*\];/);
if (!routes) throw new Error('studio.js has no ROW_ROUTES list');
const ctx = {};
vm.createContext(ctx);
vm.runInContext(routes[0] + '\n' + grab('rowsUrl') + '\nthis.rowsUrl = rowsUrl; this.routes = ROW_ROUTES;', ctx);
const asks = JSON.parse(process.argv[2]);
console.log(JSON.stringify({ routes: ctx.routes,
  off: asks.map(u => ctx.rowsUrl(u, false)), on: asks.map(u => ctx.rowsUrl(u, true)) }));
"""

ASKS = ["/api/lib/tracks?sort=title&limit=200", "/api/lib/rows?i=1&i=2", "/api/lib/folders?path=",
        "/api/collection/open?id=3", "/api/smartlist/open?id=4", "/api/playlist?name=a%20b",
        "/api/plex/list?key=9", "/api/lib/tracks",
        "/api/lib/tracks?limit=5&tn=1",
        "/api/plex/lists", "/api/lib/stats", "/api/mix?i=3&size=100", "/api/lib/facets?q=tn",
        "/api/collection/list", "/api/lib/albums"]


def test_the_window_says_so_only_for_rows_and_only_when_the_column_is_off():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("node is not on PATH on the CI runner; the track-number test cannot run")
        pytest.skip("node not installed on this machine")
    r = subprocess.run([node, "-e", HARNESS, STUDIO_JS, json.dumps(ASKS)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["on"] == ASKS                      # column shown: every request is what it was
    off = dict(zip(ASKS, got["off"]))
    for u in ASKS[:7]:
        assert off[u] == u + "&tn=0", u
    assert off["/api/lib/tracks"] == "/api/lib/tracks?tn=0"
    for u in ASKS[8:]:
        assert off[u] == u, u                     # said already, or not a route that answers rows


def test_every_route_the_window_names_exists_and_answers_rows():
    """The window's list is the server's: a route renamed on one side fails here."""
    web = os.path.join(os.path.dirname(HERE), "web")
    served = ""
    for name in ("studio.py", "collection.py", "smartlists.py", "plexlists.py"):
        with open(os.path.join(web, name), encoding="utf-8") as fh:
            served += fh.read()
    with open(STUDIO_JS, encoding="utf-8") as fh:
        js = fh.read()
    start = js.index("const ROW_ROUTES = [")
    routes = json.loads(js[start + len("const ROW_ROUTES = "):js.index("];", start) + 1].replace("'", '"'))
    assert len(routes) == 7
    for route in routes:
        assert f'@bp.get("{route}")' in served, route
