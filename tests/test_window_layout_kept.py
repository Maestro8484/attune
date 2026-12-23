"""The window's own memory of its layout (ISSUES.md row 144). In the installed program the
browser's storage is empty at every start, so `store` in studio.js reads the layout items
from what the settings file handed over and sends them back when one changes. Run here in
node: the page loads /api/window-layout before studio.js, and the store prefers it.
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATIC = os.path.join(ROOT, "web", "static")
STUDIO_JS = os.path.join(STATIC, "studio.js")

HARNESS = """
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const a = src.indexOf('const KEPT ='), b = src.indexOf('const S = {');
if (a < 0 || b < a) throw new Error('store block not found');
const given = JSON.parse(process.argv[3]);
const ls = JSON.parse(process.argv[4]);
const sent = [];
const ctx = vm.createContext({
  window: given === null ? {} : { ATTUNE_LAYOUT: given },
  localStorage: { getItem: k => (k in ls ? ls[k] : null), setItem: (k, v) => { ls[k] = v; } },
  fetch: (url, o) => { sent.push([url, o.method, JSON.parse(o.body)]); return Promise.resolve({}); },
  setTimeout, clearTimeout, JSON, Object, Promise,
});
vm.runInContext(src.slice(a, b) + ';this.store = store; this.KEPT = KEPT;', ctx);
const out = {};
out.kept = ctx.KEPT;
out.colW = ctx.store.get('colW', {});
out.secH = ctx.store.get('secH', 'none');
out.vol = ctx.store.get('vol', 0.9);
ctx.store.set('vol', 0.5);
ctx.store.set('secH', { plList: 220 });
ctx.store.set('colW', { title: 300 });
setTimeout(() => {
  out.sent = sent; out.ls = ls;
  out.secHafter = ctx.store.get('secH', 'none');
  console.log(JSON.stringify(out));
}, 500);
"""


def _run(given, ls, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    r = subprocess.run([node, str(h), STUDIO_JS, json.dumps(given), json.dumps(ls)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_the_settings_file_wins_over_an_empty_browser(tmp_path):
    out = _run({"colW": {"title": 311}}, {}, tmp_path)
    assert out["colW"] == {"title": 311}
    assert out["secH"] == "none"          # not saved yet: the caller's own default
    assert out["vol"] == 0.9


def test_a_change_is_sent_once_with_the_whole_layout(tmp_path):
    out = _run({"colW": {"title": 311}, "cols": ["title"]}, {}, tmp_path)
    layout = [x for x in out["sent"] if x[0] == "/api/settings"]
    assert layout == [["/api/settings", "POST", {"window_layout": {
        "colW": {"title": 300}, "cols": ["title"], "secH": {"plList": 220}}}]]
    assert out["secHafter"] == {"plList": 220}
    assert json.loads(out["ls"]["attune.vol"]) == 0.5
    # the rest is the window's place at close and has a file of its own (test_last_session.py)
    assert [x for x in out["sent"] if x[0] != "/api/settings"] == [
        ["/api/session", "POST", {"set": {"vol": 0.5}}]]


def test_a_browser_with_its_own_copy_keeps_it_over_the_settings_file(tmp_path):
    """A browser on another computer cannot save to the settings file, so its own copy
    has to win or every change it makes is undone on reload."""
    out = _run({"colW": {"title": 311}}, {"attune.colW": json.dumps({"artist": 180})}, tmp_path)
    assert out["colW"] == {"artist": 180}


def test_a_browser_that_kept_its_own_copy_still_reads_it(tmp_path):
    """The dev server in an ordinary browser, or the first start after the update."""
    out = _run(None, {"attune.colW": json.dumps({"artist": 180})}, tmp_path)
    assert out["colW"] == {"artist": 180}


def test_the_two_lists_of_layout_items_are_the_same(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "attune_config_for_layout", os.path.join(ROOT, "src", "config.py"))
    cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg)
    assert _run({}, {}, tmp_path)["kept"] == list(cfg.LAYOUT_KEYS)
    assert cfg.DEFAULTS["window_layout"] == {}


def test_the_page_loads_the_layout_before_its_own_script():
    with open(os.path.join(STATIC, "studio.html"), encoding="utf-8") as fh:
        html = fh.read()
    assert 0 < html.index('<script src="/api/window-layout">') < html.index('<script src="/studio.js">')
