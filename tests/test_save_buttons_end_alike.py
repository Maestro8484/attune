"""Both save buttons end in the same place: the playlist just saved, open on screen.
"Save as new..." always did; "Save to playlist folder" in the export box wrote the file
and left you in the mix (Codex pass 2026-12-21; Joe's go the same day, "proceed go go").
exportSaveDir is run from studio.js itself under node with stand-ins for the server and
the page, the same way tests/test_mix_filter_window.py runs its functions.

Also the Genius button's hover text: it said "pick a track you love", which reads as
something you do, but Genius picks the song itself (web/recipes.py _pick_genius_seed:
a loved song, then a 4-star one, then any analyzed song).
"""
from __future__ import annotations
import json
import os
import re
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(os.path.dirname(HERE), "web", "static")
STUDIO_JS = os.path.join(STATIC, "studio.js")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], "utf8");
function grab(name) {
  const at = src.indexOf('async function ' + name + '(');
  if (at < 0) throw new Error('no function ' + name);
  let i = src.indexOf('{', at), depth = 0;
  for (; i < src.length; i++) {
    if (src[i] === '{') depth++;
    else if (src[i] === '}' && --depth === 0) break;
  }
  return src.slice(at, i + 1);
}
const c = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const els = {};
const log = [];
const ctx = vm.createContext({
  S: { view: 'mix', seed: 4, plDirty: true },
  $: id => (els[id] = els[id] || { value: id === 'plName' ? c.name : 'local', className: '', textContent: '' }),
  currentExportIds: () => c.ids,
  fallbackNote: () => '',
  toast: (t) => log.push(['toast', t]),
  jpost: async (url, body) => { log.push(['post', url, body]); if (c.fail) throw new Error('disk full'); return c.reply; },
  loadPlaylists: async () => { log.push(['loadPlaylists']); },
  showPlaylist: async (name) => { log.push(['showPlaylist', name]); },
});
vm.runInContext(grab('exportSaveDir') + '\nthis.run = exportSaveDir;', ctx);
ctx.run().then(() => console.log(JSON.stringify({ log, msg: els.exportMsg && els.exportMsg.textContent,
  dirty: ctx.S.plDirty })));
"""


def run(case, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"; h.write_text(HARNESS, encoding="utf-8")
    c = tmp_path / "case.json"; c.write_text(json.dumps(case), encoding="utf-8")
    out = subprocess.run([node, str(h), STUDIO_JS, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_save_to_playlist_folder_opens_what_it_saved(tmp_path):
    got = run({"ids": [4, 8, 15], "name": "",
               "reply": {"count": 3, "name": "like-Dance With Me.m3u8", "rel": "like-Dance With Me.m3u8"}}, tmp_path)
    steps = [s[0] for s in got["log"]]
    assert steps == ["post", "loadPlaylists", "showPlaylist"]
    assert got["log"][0][2]["ids"] == [4, 8, 15]
    assert got["log"][2][1] == "like-Dance With Me.m3u8"
    assert got["msg"].startswith("Wrote 3 tracks")


def test_a_failed_save_stays_where_it_was(tmp_path):
    got = run({"ids": [4], "name": "x", "fail": True, "reply": None}, tmp_path)
    assert [s[0] for s in got["log"]] == ["post"]
    assert got["msg"] == "disk full"


def test_save_as_new_still_opens_what_it_saved():
    with open(STUDIO_JS, encoding="utf-8") as f:
        src = f.read()
    at = src.index("async function saveNew(")
    body = src[at:src.index("\n}", at)]
    assert "await showPlaylist(j.rel || j.name);" in body


def test_the_genius_hover_text_says_genius_picks_the_song():
    with open(os.path.join(STATIC, "studio.html"), encoding="utf-8") as f:
        html = f.read()
    title = re.search(r'<button id="btnGenius"[^>]*title="([^"]*)"', html).group(1)
    assert "Genius picks the song itself" in title
    assert "pick a track you love" not in title
