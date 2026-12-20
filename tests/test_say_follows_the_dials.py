"""A mix's "say" (which ingredient carried the list) is worked out under the dials the mix ran with.

Found 2026-12-19 while timing a mix: the route made the list under the dials the request sent,
then worked out the shares after putting the saved dials back. On the real library a mix asked
with the year dial at 0 was told year carried 20% of it. An ingredient whose dial is at 0 has no
say, so it must not be named at all; and the shares still sum to 1.

Runs on the synthetic library from test_collections_fit.py.
"""
from __future__ import annotations
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_collections_fit import client      # noqa: E402,F401


def say(client, extra=""):
    j = client.get("/api/mix?i=0&size=20&max=1" + extra).get_json()
    return j["trace"]["say"], j["weights"]


def test_a_dial_at_zero_has_no_say(client):
    plain, w = say(client)
    assert w["era"] > 0 and w["bpm"] > 0 and "era" in plain and "bpm" in plain
    got, w = say(client, "&era=0&bpm=0")
    assert w["era"] == 0 and w["bpm"] == 0
    assert "era" not in got and "bpm" not in got
    assert got and abs(sum(got.values()) - 1.0) < 0.02


def test_a_raised_dial_has_more_say(client):
    plain, _w = say(client)
    got, _w = say(client, "&genre=3")
    assert got["genre"] > plain["genre"]


def test_the_saved_dials_are_back_afterwards(client):
    before, w0 = say(client)
    say(client, "&era=0&genre=3")
    after, w1 = say(client)
    assert after == before and w1 == w0
