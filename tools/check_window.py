#!/usr/bin/env python3
"""check_window.py - nothing in Attune's window points at something that is not there.

    python tools/check_window.py           # the repo this script lives in
    python tools/check_window.py <path>    # another checkout

check_links.py does the same job for the Markdown. This one reads the window itself
(web/static/studio.html and the scripts it loads) and the server (web/*.py), and checks
every place one of them names a thing in another. Written for TODO.md row 90, Joe
2026-12-21: "ensure no broken links". Exits 1 if anything is dead, and prints how many
things it checked, so "zero dead" always comes with its count. Reads files only: no
server, no network.

What it checks:
  1. page files    every <script src>, <link href>, <img src> and <a href> in the page
                   is a file under web/static or a route the server has
  2. pages         every Preferences button (data-tab) has its page (data-page), and
                   every page has its button
  3. ids           every id a script looks up, $('x') or getElementById('x'), exists in
                   the page or is made by a script; no id is used twice in the page
  4. closers       every data-close and every <label for> names an id that exists
  5. hover tips    every #id and every data-tab in a tips.js selector exists
  6. server calls  every /api/... address a script calls is a route the server has

A hover tip whose control is gone is how this script earned its place: until 2026-12-21
the tip on "Show log files" said it opened the folder of log files, and it did not.

Stdlib only.
"""
from __future__ import annotations

import os
import re
import sys

ID_IN_HTML = re.compile(r"""\bid\s*=\s*["']([^"'${}<>\s]+)["']""")
ID_SET_IN_JS = re.compile(r"""\.id\s*=\s*['"]([\w-]+)['"]""")
ID_LOOKUP = re.compile(r"""(?:\$|getElementById)\(\s*['"]([\w-]+)['"]\s*\)""")
PAGE_FILE = re.compile(r"""<(?:script|link|img|a|source)\b[^>]*?\b(?:src|href)\s*=\s*["']([^"']+)["']""",
                       re.IGNORECASE)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
ROUTE = re.compile(r"""(?:@\w+\.(?:get|post|put|patch|delete|route)|\.add_url_rule)"""
                   r"""\(\s*["'](/[^"']*)["']""")
API_CALL = re.compile(r"""['"`](/api/[A-Za-z0-9_\-/.]*)""")
TIP_ROW = re.compile(r"""^\s*\[\s*'((?:[^'\\]|\\.)*)'\s*,""", re.MULTILINE)


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _routes(web_dir):
    """Every route rule the server registers, as a list of regexes."""
    rules = set()
    for name in sorted(os.listdir(web_dir)):
        if name.endswith(".py"):
            rules.update(ROUTE.findall(_read(os.path.join(web_dir, name))))
    return rules


def _rule_matches(rules, path):
    """Is `path` a route, or the fixed start of one that goes on with a <part>?
    A script builds '/api/plex/list/' + key, so a call may stop where the rule's
    variable part begins."""
    path = path.rstrip("/") or "/"
    for rule in rules:
        if rule.rstrip("/") == path:
            return True
        fixed = rule.split("<", 1)[0].rstrip("/")
        if "<" in rule and fixed == path:
            return True
    return False


def check(root):
    """(checked, problems). problems is a list of (where, what, why)."""
    web = os.path.join(root, "web")
    static = os.path.join(web, "static")
    page_path = os.path.join(static, "studio.html")
    page = _read(page_path)
    live = HTML_COMMENT.sub("", page)
    rules = _routes(web)
    checked = 0
    problems = []

    def bad(where, what, why):
        problems.append((where, what, why))

    # 1. the files the page loads
    scripts = []
    for target in PAGE_FILE.findall(live):
        if target.startswith(("data:", "mailto:", "#", "javascript:")):
            continue
        checked += 1
        if target.startswith(("http://", "https://", "//")):
            bad("studio.html", target, "the window must not load anything from the internet")
            continue
        clean = target.split("?", 1)[0].split("#", 1)[0]
        if clean.endswith(".js"):
            scripts.append(os.path.basename(clean))
        on_disk = os.path.join(static, os.path.basename(clean))
        if clean.startswith("/static/"):
            on_disk = os.path.join(static, clean[len("/static/"):].replace("/", os.sep))
            if not os.path.isfile(on_disk):
                bad("studio.html", target, "no such file under web/static")
        elif not (_rule_matches(rules, clean) or os.path.isfile(on_disk)):
            bad("studio.html", target, "neither a route nor a file under web/static")

    js = {}
    for name in sorted(set(scripts)):
        p = os.path.join(static, name)
        if os.path.isfile(p):
            js[name] = _read(p)

    # 2. Preferences buttons and pages
    tabs = re.findall(r'<button[^>]*\bdata-tab="([\w-]+)"', live)
    pages = re.findall(r'class="tabpage"[^>]*\bdata-page="([\w-]+)"', live)
    for t in tabs:
        checked += 1
        if t not in pages:
            bad("studio.html", f'data-tab="{t}"', "a Preferences button with no page behind it")
    for p in pages:
        checked += 1
        if p not in tabs:
            bad("studio.html", f'data-page="{p}"', "a Preferences page no button opens")

    # 3. ids
    html_ids = ID_IN_HTML.findall(live)
    seen = set()
    for i in html_ids:
        checked += 1
        if i in seen:
            bad("studio.html", f'id="{i}"', "the same id twice in the page")
        seen.add(i)
    made = set(seen)
    for text in js.values():
        made.update(ID_IN_HTML.findall(text))
        made.update(ID_SET_IN_JS.findall(text))
    for name, text in js.items():
        for i in sorted(set(ID_LOOKUP.findall(text))):
            checked += 1
            if i not in made:
                bad(name, f"$('{i}')", "a script looks up an id nothing in the page has")

    # 4. closers and labels
    for attr in ("data-close", "for"):
        for i in re.findall(rf'\b{attr}="([\w-]+)"', live):
            checked += 1
            if i not in made:
                bad("studio.html", f'{attr}="{i}"', "names an id that does not exist")

    # 5. hover tips
    tips = js.get("tips.js", "")
    for sel in TIP_ROW.findall(tips):
        sel = sel.replace("\\'", "'")
        for i in re.findall(r"#([A-Za-z][\w-]*)", sel):
            checked += 1
            if i not in made:
                bad("tips.js", sel, f"a hover tip for #{i}, which does not exist")
        for t in re.findall(r'data-tab="([\w-]+)"', sel):
            checked += 1
            if t not in tabs:
                bad("tips.js", sel, f'a hover tip for the "{t}" page, which does not exist')
    if tips:
        for t in tabs:
            checked += 1
            if f'data-tab="{t}"' not in tips:
                bad("tips.js", f'data-tab="{t}"', "a Preferences page with no hover tip")

    # 6. server calls
    for name, text in js.items():
        for call in sorted(set(API_CALL.findall(text))):
            checked += 1
            if not _rule_matches(rules, call):
                bad(name, call, "a script calls an address the server does not have")

    return checked, problems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = os.path.abspath(argv[0]) if argv else os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    checked, problems = check(root)
    print("check_window: %d things checked in the window under %s" % (checked, root))
    if not problems:
        print("check_window: OK, nothing points at something that is not there")
        return 0
    for where, what, why in problems:
        print("  %s  %s  ->  %s" % (where, what, why))
    print("check_window: %d DEAD" % len(problems))
    return 1


if __name__ == "__main__":
    sys.exit(main())
