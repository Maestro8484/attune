"""One press from an idea to a playing mix (TODO.md row 106, Joe 2026-12-23): words,
Rediscover, one end of an Earfeel unit.

None of the three is a new kind of mix. Words go down Blend's road, aimed between the few
best matches of the description; the other two set the mix filter the way its own fields
do and then take Genius's road, with the starting song picked among the songs the filter
passes. So what is checked here is the one new thing on the server (the starting-song pick
held to a rule) and the small pieces of the window that choose and say things.
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import sys
import urllib.parse

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from test_rediscovery import _client          # noqa: E402

STUDIO_JS = os.path.join(ROOT, "web", "static", "studio.js")
STUDIO_HTML = os.path.join(ROOT, "web", "static", "studio.html")
STUDIO_CSS = os.path.join(ROOT, "web", "static", "studio.css")
REDISCOVER = {"match": "all", "conditions": [{"field": "rediscover", "op": "is", "value": True}]}


def q(rules):
    return "rules=" + urllib.parse.quote(json.dumps(rules))


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    client = _client(tmp_path_factory, True)
    yield client
    client._mp.undo()


# ------------------------------------------------------------------ the starting song

def test_genius_asked_plainly_answers_as_it_always_did(c):
    j = c.get("/api/recipe/genius_seed").get_json()
    assert set(j) == {"i", "tier"} and 0 <= j["i"] < 40


def test_with_no_favorites_the_answer_is_none_and_a_count_not_an_error(c):
    r = c.get("/api/recipe/genius_seed?" + q(REDISCOVER))
    assert r.status_code == 200 and r.get_json() == {"i": None, "tier": None, "of": 0}


def test_the_starting_song_is_one_the_rule_passes(c):
    for i in (21, 22, 23, 24):
        assert c.post("/api/track/loved", json={"i": i, "loved": True}).status_code == 200
    assert c.post("/api/track/played", json={"i": 24}).status_code == 200      # played just now: not forgotten
    got = set()
    for _ in range(40):
        j = c.get("/api/recipe/genius_seed?" + q(REDISCOVER)).get_json()
        assert j["of"] == 3
        got.add(j["i"])
    assert got and got <= {21, 22, 23}                 # never a song outside the rule
    assert len(got) > 1                                # and not the same one every press
    # the mix made from it under the same rule holds to the same songs
    i = next(iter(got))
    mix = c.get(f"/api/mix?i={i}&size=20&" + q(REDISCOVER)).get_json()
    assert mix["tracks"] and {t["i"] for t in mix["tracks"]} <= {21, 22, 23} - {i}
    assert mix["collection"]["filter"]["outside"] == []         # the starting song passes too


def test_a_feel_end_picks_from_that_end(c):
    units = c.get("/api/lib/stats").get_json()["earfeel"]
    if not units:
        pytest.skip("this test library has no Earfeel scores")
    uid = units[0]["id"]
    k = 0
    rules = {"match": "all", "conditions": [{"field": "earfeel:" + uid, "op": "gte", "value": 67}]}
    leaves = c.get("/api/mix/leaves?" + q(rules)).get_json()["leaves"]
    seen = set()
    for _ in range(25):
        j = c.get("/api/recipe/genius_seed?" + q(rules)).get_json()
        assert j["of"] == leaves and j["i"] is not None
        seen.add(j["i"])
    rows = c.get("/api/lib/rows?" + "&".join(f"i={i}" for i in seen)).get_json()["rows"]
    assert rows and all(r["earfeel"][k] >= 67 for r in rows)


def test_a_bad_rule_is_refused_in_words(c):
    r = c.get("/api/recipe/genius_seed?rules=not-json")
    assert r.status_code == 400 and "rule" in r.get_json()["error"]


# ------------------------------------------------------------------ the window, under node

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
const names = ['feelUnits', 'normFilter', 'filterRules', 'filterWords', 'bestFew', 'feelMix'];
const far = src.match(/const FEEL_FAR_LOW = [0-9]+, FEEL_FAR_HIGH = [0-9]+;/)[0];
const ctx = vm.createContext({ S: { stats: { earfeel: [] } } });
vm.runInContext("const FEEL_LOW = 33, FEEL_HIGH = 67;\n" + far + "\n"
  // feelMix() hands ruleMix the filter and the narrower rule the starting song comes from
  + "function ruleMix(filter, none, startRules) { return [filter, startRules]; }\n"
  + "const FILTER_NONE = { yf: '', yt: '', rating: '', genres: [], feel: {}, redisc: false, smart: '', smartName: '', smartRules: null };\n"
  + names.map(grab).join('\n') + '\n' + names.map(n => 'this.' + n + ' = ' + n + ';').join('\n')
  + "\nthis.set = o => { S.stats.earfeel = o.earfeel; return true; };"
  // what ruleMix() turns a button into: the filter it sets, the rule it sends, the words it says
  + "\nthis.press = f => { const n = normFilter({ ...FILTER_NONE, ...f }); return [filterRules(n), filterWords(n), n]; };", ctx);
const calls = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
console.log(JSON.stringify(calls.map(c => ctx[c[0]](...c.slice(1)))));
"""

UNITS = [{"id": "heat", "label": "Heat", "low": "cool", "high": "fiery"},
         {"id": "voice", "label": "Voice", "low": "wordless", "high": "sung"}]


def run(calls, tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    h = tmp_path / "h.js"; h.write_text(HARNESS, encoding="utf-8")
    cf = tmp_path / "calls.json"; cf.write_text(json.dumps(calls), encoding="utf-8")
    out = subprocess.run([node, str(h), STUDIO_JS, str(cf)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_few_best_matches_are_by_different_artists(tmp_path):
    rows = [{"i": 1, "artist": "The Piano Guys"}, {"i": 2, "artist": "the piano guys "},
            {"i": 3, "artist": "Liszt"}, {"i": 4, "artist": ""}, {"i": 5, "artist": ""},
            {"i": 6, "artist": "Liszt"}, {"i": 7, "artist": "Beethoven"}, {"i": 8, "artist": "Satie"}]
    got = run([["bestFew", rows, 5], ["bestFew", rows[:2], 5], ["bestFew", [], 5], ["bestFew", rows, 2]], tmp_path)
    assert got[0] == [1, 3, 4, 5, 7]        # best first, one an artist; a song with no artist is its own
    assert got[1] == [1]                    # one artist only: the window makes a plain mix from it
    assert got[2] == [] and got[3] == [1, 3]


def test_what_a_press_sets_sends_and_says(tmp_path):
    got = run([
        ["set", {"earfeel": UNITS}],
        ["press", {"feel": {"heat": "high"}}],
        ["press", {"feel": {"voice": "low"}}],
        ["press", {"redisc": True}],
    ], tmp_path)
    rules, words, f = got[1]
    assert rules == {"match": "all", "conditions": [{"field": "earfeel:heat", "op": "gte", "value": 67}]}
    assert words == "Heat fiery"
    # the press is the whole filter: no year, rating, genre or other end rides along
    assert f["feel"] == {"heat": "high"} and not (f["yf"] or f["yt"] or f["rating"] or f["genres"] or f["redisc"] or f["smart"])
    assert got[2][0]["conditions"] == [{"field": "earfeel:voice", "op": "lte", "value": 33}] and got[2][1] == "Voice wordless"
    assert got[3][0] == REDISCOVER and got[3][1] == "favorites not played in a year"


def test_an_earfeel_press_starts_from_the_far_end(tmp_path):
    """The mix is held to the third at that end, as the choice in Options is; the starting
    song is looked for in the far tenth first, so the song a "wordless" mix opens with is a
    wordless one. Read on the real library 2026-12-23: from anywhere in the third it was
    often a sung song."""
    got = run([["feelMix", "voice", "low"], ["feelMix", "heat", "high"], ["feelMix", "heat", "middle"]], tmp_path)
    assert got[0] == [{"feel": {"voice": "low"}},
                      {"match": "all", "conditions": [{"field": "earfeel:voice", "op": "lte", "value": 10}]}]
    assert got[1] == [{"feel": {"heat": "high"}},
                      {"match": "all", "conditions": [{"field": "earfeel:heat", "op": "gte", "value": 90}]}]
    assert got[2] is None
    js = open(STUDIO_JS, encoding="utf-8").read()
    body = js[js.index("async function ruleMix("):js.index("function rediscoverMix(")]
    # nothing in the far tenth (a small library): the starting song comes from the third itself
    assert "if (!j || j.i == null) j = await jget('/api/recipe/genius_seed?' + p);" in body


def test_the_far_tenth_is_inside_the_third(c):
    units = c.get("/api/lib/stats").get_json()["earfeel"]
    if not units:
        pytest.skip("this test library has no Earfeel scores")
    uid = units[0]["id"]
    far = {"match": "all", "conditions": [{"field": "earfeel:" + uid, "op": "gte", "value": 90}]}
    third = {"match": "all", "conditions": [{"field": "earfeel:" + uid, "op": "gte", "value": 67}]}
    a = c.get("/api/recipe/genius_seed?" + q(far)).get_json()
    b = c.get("/api/recipe/genius_seed?" + q(third)).get_json()
    assert 0 < a["of"] < b["of"] and a["i"] is not None
    assert c.get(f"/api/lib/rows?i={a['i']}").get_json()["rows"][0]["earfeel"][0] >= 90


def test_the_three_controls_are_in_view_where_each_feature_lives():
    html = open(STUDIO_HTML, encoding="utf-8").read()
    js = open(STUDIO_JS, encoding="utf-8").read()
    css = open(STUDIO_CSS, encoding="utf-8").read()
    # Rediscover: a button on its own row of the side column, so the list need not be opened
    row = html[html.index('<li data-smart="rediscover">'):]
    row = row[:row.index("</li>")]
    assert 'id="rediscoverMix"' in row and "Mix</button>" in row
    # Earfeel: a heading under it, shown only when the library has the scores, rows made by the script
    assert html.index('data-smart="rediscover"') < html.index('id="feelHead"') < html.index('id="smartHead"')
    assert 'id="feelHead" data-fold="feelMix" hidden' in html
    assert "body.fold-feelMix #tree li.feelRow { display:none; }" in css
    # words: the button is the FIRST thing in the described list's line, which a narrow
    # window cuts short from its end
    at = js.index('id="describeMix"')
    line = js[js.rindex("\n", 0, at):js.index("\n", at)]
    assert "innerHTML = '<button" in line and line.index('id="describeMix"') < line.index("esc(said)")
    # each button does its own thing and nothing else answers the click first
    assert "if (e.target.id === 'describeMix') { describeMix(); return; }" in js
    tree = js[js.index("$('tree').addEventListener('click'"):]
    assert tree.index("#rediscoverMix") < tree.index("li[data-smart]") and tree.index(".feelend") < tree.index("li[data-smart]")


def test_a_press_that_makes_no_mix_leaves_the_filter_as_it_was():
    js = open(STUDIO_JS, encoding="utf-8").read()
    body = js[js.index("async function ruleMix("):js.index("function rediscoverMix(")]
    # nothing passes: said, and the filter is not touched (the return comes before setFilter)
    assert body.index("if (j.i == null) {") < body.index("return offer(say ||") < body.index("setFilter(f);")
    # the mix failed: back to the filter that was there
    assert body.index("} else {") < body.index("setFilter(was);")
    # songs pass but too few for a mix (one favorite waiting, 2026-12-23): the mix on screen
    # is never replaced by an empty list, and the press says why
    assert "const o = { unlessEmpty: true };" in body and "await doMix(j.i, o);" in body
    assert "if (o.empty) {" in body and "offer(say.msg, say.links);" in body
    mixfrom = js[js.index("async function mixFrom("):js.index("function noteStop(")]
    keeps = mixfrom.index("if (held && !(j.tracks || []).some(x => x.i !== seedI))")
    assert keeps < mixfrom.index("S.seed = seedI;") and keeps < mixfrom.index("S.mix = ")
    # Rediscover with favorites that were all played lately says that, not "go and love songs"
    assert "return ruleMix({ redisc: true }, rediscoverNone, null, i => ({" in js
    none = js[js.index("async function rediscoverNone("):js.index("const FEEL_FAR_LOW")]
    assert "played " in none and "/api/mix/leaves?" in none and "JSON.stringify(FAVORITES)" in none
    # music starts only for the mix this press made
    assert "S.mix !== before && S.mix.length && S.mix[0] === j.i" in body
    words = js[js.index("async function describeMix("):js.index("async function ruleMix(")]
    assert "if (S.mix !== before && S.mix.length) Player.playList(S.mix, 0);" in words


def test_the_describe_hint_fits_the_box_and_its_examples_leave_with_describe():
    """Found by a cold read of 0.3.0: the hint was longer than the box at the window's ordinary
    size. It is short now, with the examples on hover, and the hover words must not stay on the
    plain search box once Describe is off (tips.js keeps a hovered title in data-tip)."""
    with open(STUDIO_JS, encoding="utf-8") as fh:
        js = fh.read()
    paint = js[js.index("function paintDescribe()"):js.index("function setDescribe(")]
    assert "S.describe ? 'Describe a sound' :" in paint
    assert "$('q').title = S.describe ?" in paint
    assert paint.index("delete $('q').dataset.tip;") > paint.index("$('q').title = ")


def test_a_one_press_notice_is_not_red_and_carries_a_link():
    """Joe 2026-12-23: "there shoudl be no red error mesages such as "not enough ___ (rated,
    etc) songs to do ____" - if an error message or notice is warranted, give clickable link
    to resolve the matter (help) and or link to skip requisites and see results even if they
    are poor or sparse." So the notices of the three one-press mixes go through offer(), in
    the ordinary colour, each with a link that fixes the cause or one that mixes anyway."""
    with open(STUDIO_JS, encoding="utf-8") as fh:
        js = fh.read()
    offer = js[js.index("function offer(msg, links) {"):js.index("/* ---", js.index("function offer(msg, links) {"))]
    assert "t.className = 'toast ask'" in offer and "err" not in offer
    body = js[js.index("async function ruleMix("):js.index("async function mixAnyway(")]
    words = js[js.index("async function describeMix("):js.index("async function ruleMix(")]
    none = js[js.index("async function rediscoverNone("):js.index("const FEEL_FAR_LOW")]
    # the only red left in the three is a real failure of the request itself
    for part in (body, words, none):
        for line in part.splitlines():
            if "toast(" in line and ", true)" in line:
                assert "toast(e.message, true)" in line, line
    # no music: a link to where the folder is added
    assert "label: 'Open Preferences', run: () => Prefs.open()" in body
    # too few pass: a link that mixes from the nearest song anyway
    assert "label: 'Mix from the nearest song anyway'" in body and "mixAnyway(j.i," in body
    # Rediscover: where to rate, and a mix anyway, for each way it can come up empty
    assert "label: 'Rate songs in Library'" in none
    assert "mixAnywayFrom(UNPLAYED_A_YEAR," in none and "mixAnywayFrom(FAVORITES," in none
    assert "label: 'Mix from one of them anyway'" in js
    # the mix made anyway never leaves an empty list: one song alone plays by itself
    anyway = js[js.index("async function mixAnyway("):js.index("async function mixAnywayFrom(")]
    assert "const o = { unlessEmpty: true };" in anyway and "Player.playList([i], 0)" in anyway
    with open(os.path.join(ROOT, "web", "static", "studio.css"), encoding="utf-8") as fh:
        css = fh.read()
    assert ".toast.ask { pointer-events:auto;" in css
