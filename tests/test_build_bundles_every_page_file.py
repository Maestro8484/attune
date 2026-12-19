"""Every script and stylesheet the Studio page loads must be in the desktop build's file
list. desktop/build.py names them one by one, and a file left off it is not a build
error: the built app opens with that file answering 404. It has happened once already
(a dead window, 2026-07-22), and a new page script was added on 2026-09-22 (tips.js),
which is exactly when a hand-kept list goes out of date.
"""
from __future__ import annotations
import ast
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _gui_data():
    src = open(os.path.join(ROOT, "desktop", "build.py"), encoding="utf-8").read()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "GUI_DATA"
                                                for t in node.targets):
            return {a.value for a, _ in (e.elts for e in node.value.elts)}
    raise AssertionError("GUI_DATA not found in desktop/build.py")


def test_every_file_the_page_loads_is_bundled():
    html = open(os.path.join(ROOT, "web", "static", "studio.html"), encoding="utf-8").read()
    refs = re.findall(r'<(?:script|link)[^>]+(?:src|href)="(/[^"]+\.(?:js|css))"', html)
    assert refs, "found no scripts in studio.html"
    wanted = {"web/static/" + r.rsplit("/", 1)[-1] for r in refs}
    missing = sorted(wanted - _gui_data())
    assert not missing, f"loaded by studio.html but not in desktop/build.py GUI_DATA: {missing}"


def test_every_web_module_is_bundled():
    """Every module under web/ is loaded by path at runtime (app.py and the modules it
    pulls in import by file, never by package), so one left off GUI_DATA is not a build
    error: the built app opens, says "Couldn't start the engine: No such file or
    directory ... tagfile.py", and stops. That happened on 2026-10-05 with the tag
    editor's file layer, three days after it was added (ISSUES.md row 98). There is no
    dev-only module under web/, so the rule is simple: all of them, by name."""
    have = _gui_data()
    web = sorted("web/" + f for f in os.listdir(os.path.join(ROOT, "web")) if f.endswith(".py"))
    assert web, "found no modules under web/"
    missing = [f for f in web if f not in have]
    assert not missing, f"under web/ but not in desktop/build.py GUI_DATA: {missing}"


def test_the_version_file_is_bundled_and_the_window_shows_it():
    """The window and /api/boot read the VERSION file. Left off the build's list, the
    built app would say "unknown" where a bug report needs a number (ISSUES.md row 31)."""
    assert "VERSION" in _gui_data(), "VERSION is not in desktop/build.py GUI_DATA"
    html = open(os.path.join(ROOT, "web", "static", "studio.html"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "web", "static", "prefs.js"), encoding="utf-8").read()
    assert 'id="appVersion"' in html, "Preferences has nowhere to show the version"
    assert "j.version" in js, "prefs.js never fills the version in"


def test_boot_says_which_version_this_is():
    """/api/boot is what a clean-PC proof reads, so it names the version too."""
    import json
    import sys
    import pytest
    pytest.importorskip("webview", reason="the desktop shell needs pywebview")
    desktop = os.path.join(ROOT, "desktop")
    sys.path.insert(0, desktop)
    try:
        import app_desktop
    finally:
        sys.path.remove(desktop)
    sent = {}
    body = app_desktop._BootGate()(
        {"PATH_INFO": "/api/boot"},
        lambda status, headers: sent.update(status=status))
    answer = json.loads(b"".join(body).decode("utf-8"))
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as fh:
        want = fh.read().strip()
    assert sent["status"].startswith("200")
    assert answer["version"] == want
    assert answer["ready"] is False
