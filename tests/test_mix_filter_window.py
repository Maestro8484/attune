"""The window's half of the mix filter (TODO.md row 75, 2026-12-19), run from studio.js itself
under node: the rule set the three fields stand for, the words on the pill, the count
sentence, and what a save or a send leaves out. The server's half is tests/test_mix_filter.py.
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO_JS = os.path.join(os.path.dirname(HERE), "web", "static", "studio.js")
STUDIO_HTML = os.path.join(os.path.dirname(HERE), "web", "static", "studio.html")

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
const names = ['filterRules', 'filterWords', 'keepIds', 'leavesSentence'];
// filterRules and filterWords read the Earfeel units the library has (feelUnits(), from
// S.stats.earfeel); a call may set them first with ['setUnits', [...]]
const ctx = vm.createContext({ S: { stats: { earfeel: [] } } });
vm.runInContext('const FEEL_LOW = 33, FEEL_HIGH = 67;\n'
  + (src.includes('function feelUnits(') ? grab('feelUnits') : '') + '\n'   // absent in trace.js
  + 'this.setUnits = u => { S.stats.earfeel = u; return u.length; };\n'
  + names.map(grab).join('\n') + '\n' + names.map(n => 'this.' + n + ' = ' + n + ';').join('\n'), ctx);
const calls = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
console.log(JSON.stringify(calls.map(c => ctx[c[0]](...c.slice(1)))));
"""

F = {"yf": "", "yt": "", "rating": "", "genres": [], "smart": "", "smartName": "", "smartRules": None}


def run(calls, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"; h.write_text(HARNESS, encoding="utf-8")
    c = tmp_path / "calls.json"; c.write_text(json.dumps(calls), encoding="utf-8")
    out = subprocess.run([node, str(h), STUDIO_JS, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_rule_set_the_fields_stand_for(tmp_path):
    list_rules = {"match": "any", "conditions": [{"field": "plays", "op": "gte", "value": 3}], "limit": 50}
    got = run([
        ["filterRules", F],
        ["filterRules", {**F, "yf": "2011"}],
        ["filterRules", {**F, "yt": "1979"}],
        ["filterRules", {**F, "yf": "2020", "yt": "2011"}],
        ["filterRules", {**F, "rating": "4", "genres": ["Jazz", "Blues"]}],
        ["filterRules", {**F, "yf": "2011", "smart": "7", "smartName": "Often played", "smartRules": list_rules}],
        ["filterRules", {**F, "smart": "7", "smartName": "Empty", "smartRules": {"conditions": []}}],
        ["filterRules", {**F, "yf": "abc", "rating": "0"}],
    ], tmp_path)
    assert got[0] is None
    assert got[1] == {"match": "all", "conditions": [{"field": "year", "op": "gte", "value": 2011}]}
    # "up to 1979" starts at 1, so a song with no year (stored as 0) does not pass
    assert got[2] == {"match": "all", "conditions": [{"field": "year", "op": "between", "value": [1, 1979]}]}
    assert got[3]["conditions"] == [{"field": "year", "op": "between", "value": [2011, 2020]}]
    assert got[4]["conditions"] == [{"field": "rating", "op": "gte", "value": 4},
                                    {"field": "genre", "op": "is", "value": ["Jazz", "Blues"]}]
    assert got[5] == list_rules            # an auto-playlist's rules are used as they are, the fields ignored
    assert got[6] is None and got[7] is None


def test_the_words_on_the_pill(tmp_path):
    got = run([
        ["filterWords", F],
        ["filterWords", {**F, "yf": "2011"}],
        ["filterWords", {**F, "yt": "1979", "rating": "5"}],
        ["filterWords", {**F, "yf": "1966", "yt": "1966", "rating": "3", "genres": ["Jazz", "Blues"]}],
        ["filterWords", {**F, "smart": "7", "smartName": "Often played", "smartRules": {"conditions": [{"field": "plays", "op": "gte", "value": 3}]}}],
    ], tmp_path)
    assert got == ["", "2011 or later", "1979 or earlier, 5 stars", "1966, 3 stars or more, Jazz or Blues",
                   "the rules of Often played"]


def test_what_a_save_or_a_send_leaves_out(tmp_path):
    got = run([
        ["keepIds", [5, 9, 12, 30], [5]],
        ["keepIds", [5, 9, 12, 30], []],
        ["keepIds", [5, 9, 12, 30], None],
        ["keepIds", [5, 9, 12, 30], [5, 30]],
    ], tmp_path)
    assert got == [[9, 12, 30], [5, 9, 12, 30], [5, 9, 12, 30], [9, 12]]


def test_the_count_sentence(tmp_path):
    got = run([
        ["leavesSentence", {"leaves": 2204, "of": 21183, "silenced": ["era"]}, 100, True, False],
        ["leavesSentence", {"leaves": 27, "of": 21183, "silenced": []}, 100, True, False],
        ["leavesSentence", {"leaves": 27, "of": 21183, "silenced": []}, 100, False, False],
        ["leavesSentence", {"leaves": 0, "of": 21183, "silenced": ["era", "genre"]}, 100, True, True],
    ], tmp_path)
    assert got[0] == ("Leaves 2,204 of 21,183 songs. The filter decides year, so the year ingredient sits out of these mixes.")
    assert got[1] == "Leaves 27 of 21,183 songs. That is fewer than the 100 asked for, so a list will be that short."
    assert got[2] == "Leaves 27 of 21,183 songs."          # a length in minutes is not a count to fall short of
    assert got[3].startswith("Leaves none of 21,183 songs: nothing can be picked. The filter decides year and genre, "
                             "so the year and genre ingredients sit out of these mixes.")
    assert got[3].endswith("MusicIP picks first and the filter is applied after, so a list can come back short.")


def test_every_mix_request_and_every_save_goes_through_the_filter():
    with open(STUDIO_JS, encoding="utf-8") as f:
        src = f.read()
    # one place attaches the rule to a request, beside the collection
    at = src.index("function fitParams(")
    assert "out.rules = JSON.stringify(rules)" in src[at:at + 700]
    # the buttons that save, export or send never take the bare list of a mix
    for fn in ("async function sendPlexNow(", "async function sendUsbNow(", "async function saveNew(", "function paintSendBar("):
        body = src[src.index(fn):src.index(fn) + 900]
        assert "sendIds()" in body and "listIds()" not in body, fn
    # the export panel: the selection or the whole mix, through the filter either way
    # (tests/test_export_takes_the_selection.py runs it)
    assert "return keepIds(sel.length ? sel : S.mix, S.outside);" in src[src.index("function currentExportIds("):][:200]
    # the fields the script reads exist in the page
    with open(STUDIO_HTML, encoding="utf-8") as f:
        html = f.read()
    for i in ("mfYearFrom", "mfYearTo", "mfRating", "mfGenre", "mfGenreList", "mfGenreChips", "mfSmart",
              "mfLeaves", "mfClear", "filterPill", "filterPillText", "filterPillX", "mixFilter"):
        assert f'id="{i}"' in html, i


def test_the_reveal_counts_a_filter_in_a_sentence(tmp_path):
    """The server names a filter on the whole library "songs where ...". The reveal used to
    print "2,204 in songs where year is 2011 or later"; a collection is a place, a filter is not."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    trace_js = os.path.join(os.path.dirname(HERE), "web", "static", "trace.js")
    h = tmp_path / "h.js"; h.write_text(HARNESS.replace(
        "const names = ['filterRules', 'filterWords', 'keepIds', 'leavesSentence'];", "const names = ['inWhat'];"), encoding="utf-8")
    c = tmp_path / "calls.json"
    c.write_text(json.dumps([["inWhat", "songs where year is 2011 or later"], ["inWhat", "Road trip"],
                             ["inWhat", "songs where year is 2011 or later", True], ["inWhat", "Road trip", True],
                             ["inWhat", "Road trip, where genre is Jazz"]]), encoding="utf-8")
    out = subprocess.run([node, str(h), trace_js, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["where year is 2011 or later", "in Road trip", "songs where year is 2011 or later",
                                      "songs in Road trip", "in Road trip, where genre is Jazz"]
    with open(trace_js, encoding="utf-8") as f:
        src = f.read()
    assert "in ${coll}," not in src and "` in ${t.collection}`" not in src


def test_the_reveal_still_says_songs_on_the_whole_library(tmp_path):
    """0.2.4's first build printed "Scoring all 21,183 against ..." on an ordinary mix: the
    word had moved into the collection's name, and the whole library has none (a cold reader,
    2026-12-20). The noun follows the count whatever the mix drew from."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    trace_js = os.path.join(os.path.dirname(HERE), "web", "static", "trace.js")
    h = tmp_path / "h.js"; h.write_text(HARNESS.replace(
        "const names = ['filterRules', 'filterWords', 'keepIds', 'leavesSentence'];",
        "const names = ['inWhat', 'poolNoun'];"), encoding="utf-8")
    c = tmp_path / "calls.json"
    c.write_text(json.dumps([["poolNoun", None], ["poolNoun", "Full library"], ["poolNoun", "Road trip"],
                             ["poolNoun", "songs where year is 2011 or later"]]), encoding="utf-8")
    out = subprocess.run([node, str(h), trace_js, str(c)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["songs", "songs", "songs in Road trip", "songs where year is 2011 or later"]
    with open(trace_js, encoding="utf-8") as f:
        src = f.read()
    assert "toLocaleString()} ${poolNoun(t.collection)} against" in src
