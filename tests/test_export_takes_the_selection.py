"""The export panel takes the selected songs when some are selected, otherwise the whole
list, in a mix as in a playlist (ISSUES.md row 158; Joe 2026-12-21: "Build 1 and 2").
Before, a mix ignored the selection and always sent the whole mix. Run from studio.js
itself under node, the same way tests/test_mix_filter_window.py runs its functions.

And a fresh list starts with nothing selected: the seed picked in the library stayed
selected into the new mix, so the panel offered one song instead of the mix. Seen in the
window on 2026-12-21 before the fix ("1 tracks" on a 101-song mix).
"""
from __future__ import annotations
import json
import os
import re
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO_JS = os.path.join(os.path.dirname(HERE), "web", "static", "studio.js")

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
const names = ['keepIds', 'selectedIds', 'currentExportIds'];
const cases = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
console.log(JSON.stringify(cases.map(c => {
  const ctx = vm.createContext({ S: { view: c.view, mix: c.mix || [], outside: c.outside || [],
    rows: c.rows.map(i => ({ i })), sel: new Set(c.sel || []), _slIds: c.slIds || null } });
  vm.runInContext(names.map(grab).join('\n') + '\nthis.out = currentExportIds();', ctx);
  return ctx.out;
})));
"""


def run(cases, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"; h.write_text(HARNESS, encoding="utf-8")
    c = tmp_path / "cases.json"; c.write_text(json.dumps(cases), encoding="utf-8")
    out = subprocess.run([node, str(h), STUDIO_JS, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


MIX = [7, 3, 9, 12, 30]


def test_a_mix_and_a_playlist_follow_the_same_rule(tmp_path):
    got = run([
        # a mix, nothing selected: the whole mix
        {"view": "mix", "mix": MIX, "rows": MIX},
        # a mix, two selected: those two, in the order on screen
        {"view": "mix", "mix": MIX, "rows": MIX, "sel": [12, 3]},
        # a playlist, two selected: the same answer
        {"view": "playlist", "rows": MIX, "sel": [12, 3]},
        # a playlist, nothing selected: the whole list
        {"view": "playlist", "rows": MIX},
    ], tmp_path)
    assert got == [MIX, [3, 12], [3, 12], MIX]


def test_the_mix_filter_still_holds_with_a_selection(tmp_path):
    # 7 is a starting song the filter did not pass: it stays out whether the list is
    # taken whole or selected all with Ctrl+A, so both send the same songs
    got = run([
        {"view": "mix", "mix": MIX, "rows": MIX, "outside": [7]},
        {"view": "mix", "mix": MIX, "rows": MIX, "outside": [7], "sel": MIX},
        {"view": "mix", "mix": MIX, "rows": MIX, "outside": [7], "sel": [7, 9]},
    ], tmp_path)
    assert got == [[3, 9, 12, 30], [3, 9, 12, 30], [9]]


def test_a_selection_from_another_list_does_not_narrow_the_mix(tmp_path):
    # a song selected in the library that is not on screen in the mix counts for nothing
    got = run([{"view": "mix", "mix": MIX, "rows": MIX, "sel": [999]}], tmp_path)
    assert got == [MIX]


def test_a_fresh_list_starts_with_nothing_selected():
    with open(STUDIO_JS, encoding="utf-8") as f:
        src = f.read()

    def body(name):
        at = src.index("async function " + name + "(")
        nxt = re.compile(r"\n(?:async )?function ").search(src, at + 10)
        return src[at:nxt.start() if nxt else len(src)]

    # a new mix (not a re-mix from votes, which keeps what the person selected in it)
    assert "if (!(opts && opts.keepFilters)) S.sel.clear();" in body("mixFrom")
    assert "S.sel.clear();" in body("blendFrom")
    assert "S.sel.clear();" in body("adventureFrom")
