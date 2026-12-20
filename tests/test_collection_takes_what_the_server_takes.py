"""The window's "save what's on screen as a collection" takes as many songs as the server will
keep, each song once, and says so when the screen held more (TODO.md row 82, 2026-12-19).

Before this the window took the first 500 while the server keeps 5,000, and for a filtered
library larger than the cap it never said anything, because it only fetched the cap."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO_JS = os.path.join(HERE, "..", "web", "static", "studio.js")
sys.path.insert(0, os.path.join(HERE, "..", "web"))

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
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
const ctx = vm.createContext({});
vm.runInContext(grab('collectionTake') + '\nthis.collectionTake = collectionTake;', ctx);
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify(cases.map(c => ctx.collectionTake(c.ids, c.total, c.max))));
"""


def _source():
    with open(STUDIO_JS, encoding="utf-8") as f:
        return f.read()


def test_the_window_takes_what_the_server_keeps():
    import collection
    m = re.search(r"const COLLECTION_MAX = (\d+);", _source())
    assert m and int(m.group(1)) == collection.MAX_SONGS


def test_the_window_asks_no_more_rows_than_the_list_route_answers():
    # web/studio.py lib_tracks answers at most 500 rows a request; a larger page would be cut
    # short without a word and the collection would be missing songs.
    m = re.search(r"const COLLECTION_PAGE = (\d+);", _source())
    assert m and int(m.group(1)) <= 500
    with open(os.path.join(HERE, "..", "web", "studio.py"), encoding="utf-8") as f:
        assert 'int(request.args.get("limit", 200))), 500)' in f.read()


def test_each_song_once_at_most_the_cap_and_it_says_when_there_were_more():
    node = shutil.which("node")
    if node is None:
        if os.environ.get("CI"):
            pytest.fail("node is not on PATH on the CI runner; the collection test cannot run")
        pytest.skip("node not installed on this machine")
    # Small caps here so the lists fit on a command line; the cap is an argument of the function.
    cases = [
        {"ids": [3, 1, 3, 2, 1], "total": 5, "max": 5000},            # repeats: each song once, no note
        {"ids": list(range(1200)), "total": 1200, "max": 1000},        # a long list held in the window
        {"ids": list(range(1000)), "total": 52896, "max": 1000},       # only the cap was fetched of a big filter
        {"ids": [], "total": 0, "max": 5000},
    ]
    r = subprocess.run([node, "-e", HARNESS, STUDIO_JS, json.dumps(cases)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    a, b, c, d = json.loads(r.stdout)
    assert a == {"ids": [3, 1, 2], "note": ""}
    assert len(b["ids"]) == 1000 and b["ids"][:3] == [0, 1, 2]
    assert "the first 1,000 of 1,200" in b["note"] and "at most 1,000 songs" in b["note"]
    assert len(c["ids"]) == 1000 and "the first 1,000 of 52,896" in c["note"]
    assert d == {"ids": [], "note": ""}
