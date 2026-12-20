"""The lists in the side column can be made taller or shorter by a drag (TODO.md row 84,
2026-12-19). Two halves: every list has its edge in the page, pointing at it; and the
height a drag asks for is held between a floor and what the window can give.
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

LISTS = ["folderTree", "slList", "collList", "plList", "plxList"]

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
const names = ['sectionHeight', 'sizeSection'];
const ctx = vm.createContext({});
vm.runInContext(names.map(grab).join('\n') + '\n' + names.map(n => 'this.' + n + ' = ' + n + ';').join('\n'), ctx);
const calls = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
console.log(JSON.stringify(calls.map(c => {
  if (c[0] !== 'sizeSection') return ctx[c[0]](...c.slice(1));
  const ul = {style: {flex: 'x', maxHeight: 'x', minHeight: 'x'}};
  ctx.sizeSection(ul, c[1]);
  return ul.style;
})));
"""


def run(calls, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"; h.write_text(HARNESS, encoding="utf-8")
    c = tmp_path / "calls.json"; c.write_text(json.dumps(calls), encoding="utf-8")
    out = subprocess.run([node, str(h), STUDIO_JS, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_every_side_list_has_its_edge_right_under_it():
    with open(os.path.join(STATIC, "studio.html"), encoding="utf-8") as fh:
        page = fh.read()
    for lid in LISTS:
        # the edge is the very next thing after the list, or the stylesheet rule that hides
        # it with a hidden list (.tree[hidden] + .secsplit) would not reach it
        assert re.search(r'<ul id="%s"[^>]*></ul>\s*<div class="hsplit secsplit" data-for="%s"' % (lid, lid),
                         page), "no drag edge straight after #" + lid
    assert page.count('class="hsplit secsplit"') == len(LISTS)


def test_the_edge_goes_with_a_hidden_list_and_stays_under_an_empty_one():
    """An empty list keeps its edge. Playlists given a height and then left with no playlists
    held that height as blank space with nothing to drag it back by (a cold reader, 2026-12-20)."""
    with open(os.path.join(STATIC, "studio.css"), encoding="utf-8") as fh:
        css = fh.read()
    assert ".tree[hidden] + .secsplit" in css and ":empty + .secsplit" not in css


def test_the_window_starts_the_edges():
    with open(STUDIO_JS, encoding="utf-8") as fh:
        src = fh.read()
    assert src.count("initSecResize()") == 2, "defined once and started once"


def test_the_height_a_drag_asks_for(tmp_path):
    got = run([
        ["sectionHeight", 500, 300, 600],     # pointer 200 under the list's top
        ["sectionHeight", 310, 300, 600],     # dragged almost shut: about a row and a half stays
        ["sectionHeight", 100, 300, 600],     # dragged above the list's own top
        ["sectionHeight", 2000, 300, 600],    # dragged off the bottom: it stops at the room there is
        ["sectionHeight", 500, 300, 10],      # no room at all still gives the floor
    ], tmp_path)
    assert got == [200, 40, 40, 600, 40]


def test_a_set_height_is_held_and_none_hands_it_back(tmp_path):
    got = run([["sizeSection", 180], ["sizeSection", 0], ["sizeSection", None]], tmp_path)
    # 0 0 180px: neither grows nor gives way. A first try used 0 1 and a list asked to be
    # 104 high came out 78, squeezed by its neighbor (seen in the window, 2026-12-19).
    assert got[0] == {"flex": "0 0 180px", "maxHeight": "none", "minHeight": "40px"}
    assert got[1] == got[2] == {"flex": "", "maxHeight": "", "minHeight": ""}


def test_the_column_scrolls_when_set_heights_do_not_fit():
    with open(os.path.join(STATIC, "studio.css"), encoding="utf-8") as fh:
        css = fh.read()
    rule = css[css.index(".treepane {"):]
    assert "overflow-y:auto" in rule[:rule.index("}")]


# ---- the compact column (2026-12-20): folding headings, heading-only empty sections

def test_every_side_list_has_a_heading_that_folds_it():
    with open(os.path.join(STATIC, "studio.html"), encoding="utf-8") as fh:
        html = fh.read()
    with open(os.path.join(STATIC, "studio.css"), encoding="utf-8") as fh:
        css = fh.read()
    for lid in ["slList", "collList", "plList", "plxList"]:
        assert re.search(r'class="grouphead foldhead" data-fold="%s"' % lid, html), lid
        assert "body.fold-%s #%s" % (lid, lid) in css, lid
        assert 'body.fold-%s .secsplit[data-for="%s"]' % (lid, lid) in css, lid
    assert ".plFilterRow" not in css.split("body.fold-slList #slList")[1].split("{")[0], (
        "the find field narrows On Plex too, so it stays when Playlists is folded")


def test_an_empty_section_is_its_heading_only():
    with open(os.path.join(STATIC, "studio.css"), encoding="utf-8") as fh:
        css = fh.read()
    assert "#slList:has(.empty-tree), #collList:has(.empty-tree)" in css
    assert ".tree:has(.empty-tree) + .secsplit { display:none; }" in css


def test_the_window_starts_the_folds_and_keeps_them():
    with open(STUDIO_JS, encoding="utf-8") as fh:
        src = fh.read()
    assert src.count("initSecFold()") == 2, "defined once and started once"
    assert "store.set('secFold', secFold)" in src
    assert "'secFold'" in src.split("const KEPT =")[1].split(";")[0]


def test_a_click_folds_and_a_second_click_opens(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    with open(STUDIO_JS, encoding="utf-8") as fh:
        src = fh.read()
    at = src.index("function foldedAfter(")
    fn = src[at:src.index("function paintFolds(")]
    h = tmp_path / "f.js"
    h.write_text(fn + ";console.log(JSON.stringify([foldedAfter([], 'plxList'),"
                 " foldedAfter(['plxList'], 'plList'), foldedAfter(['plxList', 'plList'], 'plxList')]));",
                 encoding="utf-8")
    r = subprocess.run([node, str(h)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [["plxList"], ["plxList", "plList"], ["plList"]]


def test_collections_takes_only_the_rows_it_has():
    with open(os.path.join(STATIC, "studio.css"), encoding="utf-8") as fh:
        css = fh.read()
    assert "#collList { flex:0 1 auto; max-height:30vh; }" in css
