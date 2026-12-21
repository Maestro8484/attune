"""Nothing in the window or the docs points at something that is not there.

Runs the two checkers the way a person would, without the network:

  * tools/check_window.py  the window: page files, Preferences pages, ids scripts look
                           up, hover tips, and every server address a script calls
  * tools/check_links.py   the Markdown: every relative link, image and same-file anchor

Web links are not asked here (a test that needs the internet fails on a train); run
`tools/check_links.py --http` for those. TODO.md row 90, Joe 2026-12-21: "ensure no
broken links".
"""
from __future__ import annotations

import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tool(name):
    spec = importlib.util.spec_from_file_location(
        "attune_tool_" + name, os.path.join(ROOT, "tools", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_nothing_in_the_window_points_at_something_that_is_not_there():
    checked, problems = _tool("check_window").check(ROOT)
    assert checked > 500, f"only {checked} things checked: the checker has gone blind"
    assert not problems, "\n".join("%s  %s  ->  %s" % p for p in problems)


def test_the_window_check_does_catch_a_dead_one(tmp_path):
    # A copy of the page with one Preferences page removed must fail, or the test
    # above proves nothing.
    import shutil
    web = tmp_path / "web"
    shutil.copytree(os.path.join(ROOT, "web"), web,
                    ignore=shutil.ignore_patterns("__pycache__"))
    page = web / "static" / "studio.html"
    text = page.read_text(encoding="utf-8")
    assert 'data-page="places"' in text
    page.write_text(text.replace('data-page="places"', 'data-page="gone"'), encoding="utf-8")
    _checked, problems = _tool("check_window").check(str(tmp_path))
    said = " ".join(p[2] for p in problems)
    assert "no page behind it" in said and "no button opens" in said


def test_every_relative_link_in_the_docs_resolves(capsys):
    assert _tool("check_links").main([ROOT]) == 0, capsys.readouterr().out
