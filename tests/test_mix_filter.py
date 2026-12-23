"""The mix filter: "Only songs where" (TODO.md row 75, Joe's yes 2026-12-19).

A rule set in the shape auto-playlists use, sent with a mix request as rules=<json>. What is
held here:

  1. with no rules every route answers as it did, and nothing about a filter is in the answer;
  2. a pick never comes from outside the rule, on every kind of mix;
  3. the starting song is never refused for sitting outside the rule; it is named in
     collection.filter.outside so the window can mark it, and a file built from the seed
     alone leaves it out;
  4. a collection still refuses a seed that is not in it, filter or no filter;
  5. a rule on year gives the year ingredient no say for that request, and a rule on genre
     does the same to genre;
  6. a rule that leaves little gives a short list that says so, never a dropped filter;
  7. the count route says what a rule leaves before any mix is made.

The library is the forty songs of test_collections_fit: 0-14 genre A, 15-29 B, 30-38 C, 39 alone.
"""
from __future__ import annotations
import json
import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "web"))

from test_collections_fit import client, coll, INSIDE, LONER      # noqa: E402,F401

B = set(range(15, 30))
ONLY_B = {"match": "all", "conditions": [{"field": "genre", "op": "is", "value": "B"}]}
B_OR_C = {"match": "all", "conditions": [{"field": "genre", "op": "is", "value": ["B", "C"]}]}
ANY_YEAR = {"match": "all", "conditions": [{"field": "year", "op": "gte", "value": 1990}]}


def q(rules):
    return "rules=" + urllib.parse.quote(json.dumps(rules))


def ids(j):
    return [t["i"] for t in j["tracks"]]


def test_no_rules_changes_nothing(client):
    plain = client.get("/api/mix?i=0&size=20").get_json()
    empty = client.get("/api/mix?i=0&size=20&" + q({"match": "all", "conditions": []})).get_json()
    assert plain == empty
    assert "filter" not in plain["collection"] and plain["collection"]["name"] == "Full library"


def test_picks_stay_inside_the_rule_and_the_seed_is_free_to_sit_outside(client):
    r = client.get("/api/mix?i=0&size=20&" + q(ONLY_B))
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    assert ids(j) and set(ids(j)) <= B
    f = j["collection"]["filter"]
    assert f["outside"] == [0] and f["leaves"] == 15 and f["of"] == 40
    assert f["words"] == "genre is B" and j["collection"]["size"] == 15
    # the headline names the rule the way a person would say it
    none = client.get("/api/mix?i=0&size=20&max=1&min_fit=0.999&floor=0&" + q(ONLY_B)).get_json()
    assert none["trace"]["verdict"]["headline"].startswith("Nothing where genre is B sounds enough like")
    # a seed that passes is not named
    inside = client.get("/api/mix?i=16&size=20&" + q(ONLY_B)).get_json()
    assert inside["collection"]["filter"]["outside"] == [] and set(ids(inside)) <= B


def test_any_of_several_genres(client):
    j = client.get("/api/mix?i=0&size=40&" + q(B_OR_C)).get_json()
    got = set(ids(j))
    assert got <= B | set(range(30, 39)) and got & B and got & set(range(30, 39))
    assert j["collection"]["filter"]["words"] == "genre is B or C"


def test_every_kind_of_mix_holds_the_rule(client):
    r = q(ONLY_B)
    blend = client.get(f"/api/mix/blend?i=0&i=1&size=50&{r}&min_fit=0").get_json()
    assert set(ids(blend)) - {0, 1} and set(ids(blend)) - {0, 1} <= B
    assert sorted(blend["collection"]["filter"]["outside"]) == [0, 1]
    adv = client.get(f"/api/mix/adventure?a=0&b=31&size=6&{r}&min_fit=0").get_json()
    assert set(ids(adv)) - {0, 31} <= B
    radio = client.get(f"/api/radio/next?seed=0&n=50&variety=1&rng=3&{r}&min_fit=0").get_json()
    assert radio["tracks"] and set(ids(radio)) <= B
    steer = client.post("/api/refine", json={"i": 0, "size": 50, "liked": [16], "rules": ONLY_B}).get_json()
    assert set(ids(steer)) - {0} and set(ids(steer)) - {0} <= B


def test_a_vote_is_held_to_the_rule(client, coll):
    # a liked song is pinned into the list, so one from outside the rule is refused by name
    r = client.post("/api/refine", json={"i": 0, "size": 50, "liked": [1], "rules": ONLY_B})
    assert r.status_code == 400 and r.get_json()["error"].endswith("does not pass the filter (genre is B)")
    r = client.post("/api/refine", json={"i": 0, "size": 50, "liked": [16], "rules": ONLY_B})
    assert r.status_code == 200 and r.get_json()["collection"]["filter"]["outside"] == [0]
    # outside the collection is still said as that
    r = client.post("/api/refine", json={"i": 0, "size": 50, "liked": [20], "collection": coll, "rules": ONLY_B})
    assert r.status_code == 400 and "not in the collection" in r.get_json()["error"]


def test_a_collection_still_refuses_a_seed_that_is_not_in_it(client, coll):
    # 5 is in neither; 0 is in the collection and outside the rule
    r = client.get(f"/api/mix?i=5&size=20&collection={coll}&" + q(ONLY_B))
    assert r.status_code == 400 and "not in the collection" in r.get_json()["error"]
    j = client.get(f"/api/mix?i=0&size=20&collection={coll}&min_fit=0&" + q(ONLY_B)).get_json()
    assert set(ids(j)) == set(INSIDE) & B
    f = j["collection"]["filter"]
    assert f["leaves"] == 3 and f["of"] == len(INSIDE) and f["outside"] == [0]
    assert j["collection"]["name"] == "Ten, where genre is B"


def test_the_ingredient_the_rule_tests_gets_no_say(client):
    # `weights` in the answer is the dials the list was made under
    plain = client.get("/api/mix?i=0&size=20").get_json()
    assert plain["weights"]["genre"] > 0 and plain["weights"]["era"] > 0
    assert plain["trace"]["say"].get("genre", 0) > 0
    g = client.get("/api/mix?i=0&size=20&" + q(ONLY_B)).get_json()
    assert g["collection"]["filter"]["silenced"] == ["genre"]
    assert g["weights"]["genre"] == 0 and g["weights"]["era"] == plain["weights"]["era"]
    assert not g["trace"]["say"].get("genre")
    y = client.get("/api/mix?i=0&size=20&" + q(ANY_YEAR)).get_json()
    assert y["collection"]["filter"]["silenced"] == ["era"] and y["collection"]["filter"]["leaves"] == 40
    assert y["weights"]["era"] == 0 and y["weights"]["genre"] == plain["weights"]["genre"]
    # a dial the window sends cannot bring it back
    y2 = client.get("/api/mix?i=0&size=20&era=2&" + q(ANY_YEAR)).get_json()
    assert y2["weights"]["era"] == 0 and ids(y2) == ids(y)
    # a rule on something with no ingredient silences nothing
    t = client.get("/api/mix?i=0&size=20&" + q({"conditions": [{"field": "title", "op": "contains", "value": "Title 1"}]})).get_json()
    assert t["collection"]["filter"]["silenced"] == [] and t["weights"] == plain["weights"]


def test_a_rule_that_leaves_little_gives_a_short_list_that_says_so(client):
    alone = {"conditions": [{"field": "genre", "op": "is", "value": "loner"}]}
    j = client.get("/api/mix?i=0&size=20&" + q(alone)).get_json()
    assert ids(j) == [LONER]
    assert j["stop"]["sentence"].startswith("Only 1 song passes the filter (genre is loner). ")
    none = {"conditions": [{"field": "genre", "op": "is", "value": "no such genre"}]}
    j = client.get("/api/mix?i=0&size=20&" + q(none)).get_json()
    assert ids(j) == [] and j["stop"]["sentence"].startswith("Only 0 songs pass the filter")
    # a rule that leaves plenty says nothing extra
    j = client.get("/api/mix?i=0&size=20&" + q(B_OR_C)).get_json()
    assert not j["stop"]["sentence"].startswith("Only")


def test_the_count_before_any_mix(client, coll):
    assert client.get("/api/mix/leaves?" + q(ONLY_B)).get_json() == {
        "leaves": 15, "of": 40, "words": "genre is B", "silenced": ["genre"]}
    assert client.get(f"/api/mix/leaves?collection={coll}&" + q(ONLY_B)).get_json()["leaves"] == 3
    assert client.get("/api/mix/leaves").get_json() == {"leaves": 40, "of": 40, "words": "", "silenced": []}


def test_a_bad_rule_is_refused_not_ignored(client):
    for bad in ('{"conditions": [{"field": "nope", "op": "is", "value": 1}]}', "not json", "[1, 2]"):
        r = client.get("/api/mix?i=0&size=20&rules=" + urllib.parse.quote(bad))
        assert r.status_code == 400, bad
        assert client.get("/api/mix/leaves?rules=" + urllib.parse.quote(bad)).status_code == 400


def test_a_file_built_from_the_seed_leaves_an_outside_seed_out(client):
    text = client.get("/api/export/m3u?i=0&size=20&flavor=local&" + q(ONLY_B)).get_data(as_text=True)
    names = [l for l in text.splitlines() if l and not l.startswith("#")]
    assert names and not any("track_00.mp3" in n for n in names)
    assert all(15 <= int(n[-6:-4]) <= 29 for n in names)
    # a seed that passes the rule heads the file as before
    text = client.get("/api/export/m3u?i=16&size=20&flavor=local&" + q(ONLY_B)).get_data(as_text=True)
    names = [l for l in text.splitlines() if l and not l.startswith("#")]
    assert "track_16.mp3" in names[0]


def test_the_words_a_rule_is_shown_as():
    import smartlists
    d = smartlists.describe
    assert d({"conditions": [{"field": "year", "op": "between", "value": [2011, 2020]},
                             {"field": "rating", "op": "gte", "value": 4}]}) == "year is 2011 to 2020 and rating is 4 or more"
    assert d({"match": "any", "conditions": [{"field": "genre", "op": "contains", "value": ["jazz", "blues"]},
                                             {"field": "loved", "op": "is", "value": True}]}) == "genre contains jazz or blues or loved"
    assert d({"conditions": [{"field": "year", "op": "lte", "value": 1979}], "limit": 50}) == "year is 1979 or earlier, the first 50"
    assert d({"conditions": [{"field": "year", "op": "gte", "value": 2011}]}) == "year is 2011 or later"
    # how "up to 1979" is asked without letting in songs with no year
    assert d({"conditions": [{"field": "year", "op": "between", "value": [1, 1979]}]}) == "year is 1979 or earlier"
    assert smartlists.fields_used({"conditions": [{"field": "year"}, {"field": "genre"}, "junk"]}) == {"year", "genre"}


# ------------------------------------------------- a rule set sent with a request has a size
# Found 2026-12-23 by the home-network-door reader: every rule is tried against every song
# while the window waits, nothing limited how many could be sent, and 700 of them held a
# 21,183-song library for 19 to 28 seconds.

def _many(n):
    return {"match": "all", "conditions": [{"field": "year", "op": "gte", "value": 0}] * n}


def test_a_rule_set_too_long_to_try_against_every_song_is_refused_in_words(client):
    import smartlists
    for url in ("/api/mix/leaves?", "/api/recipe/genius_seed?", "/api/mix?i=0&size=5&"):
        r = client.get(url + q(_many(smartlists.MAX_RULES + 1)))
        assert r.status_code == 400, url
        assert "at most" in r.get_json()["error"], r.get_json()
    assert client.get("/api/mix/leaves?" + q(_many(smartlists.MAX_RULES))).status_code == 200
    wide = {"match": "all", "conditions": [
        {"field": "genre", "op": "is", "value": ["B"] * (smartlists.MAX_VALUES + 1)}]}
    r = client.get("/api/mix/leaves?" + q(wide))
    assert r.status_code == 400 and "values" in r.get_json()["error"]


def test_an_auto_playlist_kept_in_the_library_has_no_such_limit():
    """The limit is on what a request carries. A long auto-playlist somebody saved years ago
    still opens: evaluate() takes any number of rules."""
    import smartlists

    class Lib:
        n = 3
        year = [1990, 2000, 2010]
        SORTS = {}
    got = smartlists.evaluate(Lib(), {"match": "all", "conditions": [
        {"field": "year", "op": "gte", "value": 1995}] * (smartlists.MAX_RULES * 3)})
    assert got == [1, 2]


def test_a_malformed_rule_set_is_answered_with_a_sentence_never_a_server_error(client):
    bad = [
        {"match": "all", "conditions": ["year"]},
        {"match": "all", "conditions": [None]},
        {"match": "all", "conditions": [{"field": ["year"], "op": "gte", "value": 1}]},
        {"match": "all", "conditions": [{"field": {"a": 1}, "op": "gte", "value": 1}]},
        {"match": "all", "conditions": [{"field": "year", "op": "gte", "value": 1}], "limit": [1]},
        {"match": "all", "conditions": [{"field": "year", "op": "gte", "value": 1}], "limit": "abc"},
    ]
    for rules in bad:
        for url in ("/api/mix/leaves?", "/api/recipe/genius_seed?"):
            r = client.get(url + q(rules))
            assert r.status_code == 400, (url, rules, r.status_code)
            said = r.get_json()["error"]
            assert "Traceback" not in said and "literal" not in said and "object" not in said, said
    # Infinity is not JSON a browser can send, but Python's reader takes it
    r = client.get("/api/mix/leaves?rules=" + urllib.parse.quote(
        '{"match":"all","conditions":[{"field":"year","op":"gte","value":1}],"limit":Infinity}'))
    assert r.status_code == 400 and "whole number" in r.get_json()["error"]
