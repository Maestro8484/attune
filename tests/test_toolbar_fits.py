"""The top bar fits a 1024-wide window with Preferences on screen (ISSUES.md row 157; Joe
2026-12-21: "Build 1 and 2"). Measured in the window that day: before, the row was 1174px
wide at 1024 and Preferences sat at 1082 to 1173, reachable only by Ctrl+,. After, the row
is 1024 wide with or without the mix filter pill, Preferences at 925 to 1016.

What makes the room, each pinned here so a later edit cannot quietly undo it: in a window
under 1180 wide the "Studio" word and the Undo and Redo words step aside (the glyphs and
hover text stay); the two pills may shrink, cut short with "..."; the search box gives first.
"""
from __future__ import annotations
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(os.path.dirname(HERE), "web", "static")


def read(name):
    with open(os.path.join(STATIC, name), encoding="utf-8") as f:
        return f.read()


def test_preferences_keeps_its_word():
    html = read("studio.html")
    assert re.search(r'<button id="btnPrefs"[^>]*>[^<]*Preferences</button>', html)
    # the words that step aside are in their own span, so the glyph stays
    assert '↶<span class="tlbl"> Undo</span>' in html
    assert '↷<span class="tlbl"> Redo</span>' in html


def test_narrow_window_rules():
    css = read("studio.css")
    at = css.index("@media (max-width:1180px)")
    block = css[at:css.index("\n}", at)]
    assert ".brand .sub, #toolbar .tlbl { display:none; }" in block
    # everything but the search box and the two pills is pinned at its width
    assert "#toolbar > *:not(.search):not(#fromPill):not(#filterPill) { flex-shrink:0; }" in css
    assert re.search(r"#fromPill, #filterPill \{[^}]*min-width:44px[^}]*text-overflow:ellipsis", css)
    assert "#toolbar > .search { flex-shrink:1000; }" in css
