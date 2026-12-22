"""The menu bar across the top of the window: File, Edit, View, Controls, Tools, Help.
TODO.md row 95, Joe 2026-12-21. web/static/menubar.js builds it; this holds what it must
keep being true.

  * The row is in the page, above the top bar, six names in the Windows order, each with
    hover help, and the build carries its script.
  * Every item has a name, hover help and something to run; an id no other item has; and a
    keyboard shortcut only where the window really has that key.
  * The laptop rule. An item says which server routes it needs. Walked the way
    test_lan_access.py walks every route: an item a home-network browser is shown needs
    only routes that browser is let into, and every item marked for this PC only is
    refused there by the guard itself (web/lanaccess.py), not by the menu's say-so. So the
    menu cannot offer the laptop what the laptop is refused, and cannot hide from it what
    it may do.
  * The two routes the menu added (Help's two pages, File's Exit) stay at the PC and
    cannot be pointed anywhere else.

The tree is read out of menubar.js itself under node, with the window stubbed, so the
test walks the real list and not a copy of it. A machine without node skips; CI has it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time

import pytest

from test_settings_routes import LOCAL, client  # noqa: F401  (pytest fixture)
from test_lan_access import LAPTOP, THERE, _bare, _call, _guard_refused, lan

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATIC = os.path.join(ROOT, "web", "static")

MENUS = ["file", "edit", "view", "controls", "tools", "help"]


def read(name):
    with open(os.path.join(STATIC, name), encoding="utf-8") as f:
        return f.read()


HARNESS = r"""
const fs = require('fs');
const studio = fs.readFileSync(process.argv[2], 'utf8');
const src = fs.readFileSync(process.argv[3], 'utf8').replace("'use strict';", '');
function grab(name) {
  const at = studio.indexOf('function ' + name + '(');
  if (at < 0) throw new Error('no function ' + name);
  let i = studio.indexOf('{', studio.indexOf(')', at)), depth = 0;
  for (; i < studio.length; i++) {
    if (studio[i] === '{') depth++;
    else if (studio[i] === '}' && --depth === 0) break;
  }
  return studio.slice(at, i + 1);
}
// anything the tree only names (a function it would call on a click) is this
const U = new Proxy(function () {}, {
  get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? function* () {} : k === 'then' ? undefined : U,
  apply: () => U, construct: () => U,
});
const el = () => ({ hidden: false, disabled: false, checked: false, value: '0.5', textContent: '',
  classList: { contains: () => false }, querySelector: () => ({ hidden: false }), click() {},
  getBoundingClientRect: () => ({ left: 0, top: 0 }) });
function build(remote) {
  const real = {
    REMOTE: remote, $: el, esc: s => String(s),
    S: { rows: [], view: 'library', smart: '', folder: null, viewMode: 'list', stats: { plex: false }, mix: [] },
    Player: { currentPool: () => -1, q: [] },
    History: { canUndo: false, canRedo: false, undoLabel: '', redoLabel: '' },
    firstSelected: () => null, selectedIds: () => [], removeHereWords: () => '', curCollection: '',
    COLS: [{ id: 'pos', label: '#' }, { id: 'track', label: 'Track' }, { id: 'title', label: 'Title' }, { id: 'artist', label: 'Artist' }],
    visCols: new Set(['title', 'artist']),
    SMART_LABELS: { loved: 'Loved', missing: 'Missing Files' },
    sideMenuFor: () => [{ label: 'Fold every list shut', fn() {} }, { label: 'Open every list', off: true, fn() {} }],
    window: { ATTUNE_SHELL: true }, document: { body: { classList: { contains: () => false } } },
  };
  const scope = new Proxy(real, {
    has: (t, k) => typeof k === 'string' && (k in t || !(k in globalThis)),
    get: (t, k) => typeof k === 'symbol' ? undefined : (k in t ? t[k] : U),
  });
  real.menuShown = new Function('scope', 'with (scope) { ' + grab('menuShown') + '\n return menuShown; }')(scope);
  const MenuBar = new Function('scope', 'with (scope) { ' + src + '\n return MenuBar; }')(scope);
  const flat = (list, menu, out) => {
    for (const it of list) {
      if (!it || it === '-') continue;
      out.push({ id: it.id, menu, label: it.label, tip: it.tip || '', keys: it.keys || '', pc: !!it.pc,
                 routes: it.routes || [], fn: typeof it.fn === 'function', sub: !!it.items,
                 kids: it.items ? it.items.filter(x => x && x !== '-').length : 0 });
      if (it.items) flat(it.items, menu, out);
    }
    return out;
  };
  const tree = MenuBar.tree();
  const all = [], shown = [];
  for (const m of tree) {
    flat(m.items, m.id, all);
    flat(MenuBar.ready(m.items, remote), m.id, shown);
  }
  return { menus: tree.map(m => [m.id, m.label]), all, shown, pages: MenuBar.PAGES };
}
console.log(JSON.stringify({ pc: build(false), home: build(true) }));
"""


@pytest.fixture(scope="module")
def menu(tmp_path_factory):
    node = shutil.which("node")
    if not node:
        if os.environ.get("CI"):
            pytest.fail("node is not installed on the CI runner")
        pytest.skip("node is not installed")
    h = tmp_path_factory.mktemp("menu") / "h.js"
    h.write_text(HARNESS, encoding="utf-8")
    out = subprocess.run([node, str(h), os.path.join(STATIC, "studio.js"),
                          os.path.join(STATIC, "menubar.js")],
                         capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def leaves(side):
    return [it for it in side if not it["sub"]]


# ---- the row is in the page ------------------------------------------------------------

def test_the_row_is_in_the_page_above_the_top_bar():
    html = read("studio.html")
    bar = html.index('<nav id="menubar"')
    assert bar < html.index('<header id="toolbar">'), "the menu row is not above the top bar"
    row = html[bar:html.index("</nav>", bar)]
    names = re.findall(r'<button type="button" role="menuitem" data-m="(\w+)"[^>]*title="([^"]+)"[^>]*>(.*?)</button>', row)
    assert [n[0] for n in names] == MENUS
    assert [re.sub(r"</?u>", "", n[2]) for n in names] == ["File", "Edit", "View", "Controls", "Tools", "Help"]
    for key, tip, shown in names:
        assert len(tip) > 20, f"{key} has no hover help"
        # the underlined letter is the one Alt opens it with, and the hover help says so
        letter = re.search(r"<u>(\w)</u>", shown).group(1)
        assert f"(Alt+{letter})" in tip, key
    assert len({re.search(r"<u>(\w)</u>", n[2]).group(1) for n in names}) == 6


def test_the_page_loads_and_starts_it_and_the_build_carries_it():
    html = read("studio.html")
    assert html.index('src="/static/menubar.js"') < html.index('src="/static/boot.js"')
    assert "MenuBar.init()" in read("boot.js")
    build = open(os.path.join(ROOT, "desktop", "build.py"), encoding="utf-8").read()
    assert '"web/static/menubar.js"' in build


def test_one_menu_system():
    # the side column's menus and the menu bar are tidied and drawn by the same two
    # functions, and a song is acted on by the same one the right-click menu uses
    js, bar = read("studio.js"), read("menubar.js")
    assert "items = menuShown(list);" in js and "m.innerHTML = menuHtml(items);" in js
    assert "menuShown(done, remote)" in bar and "menuHtml(items, true)" in bar
    assert "songAct(li.dataset.act, ctxOn, e.clientX, e.clientY);" in js
    assert "songAct(a, on, ...near())" in bar


# ---- every item ------------------------------------------------------------------------

def test_the_six_menus_in_the_windows_order(menu):
    assert [m[0] for m in menu["pc"]["menus"]] == MENUS
    assert [m[1] for m in menu["pc"]["menus"]] == ["File", "Edit", "View", "Controls", "Tools", "Help"]
    for key in MENUS:
        assert sum(1 for it in menu["pc"]["all"] if it["menu"] == key) >= 5, key


def test_every_item_has_a_name_hover_help_and_something_to_run(menu):
    items = menu["pc"]["all"]
    ids = [it["id"] for it in items]
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
    assert len(leaves(items)) >= 90          # the window has 120: this stand-in has 4 columns
    for it in items:
        assert it["id"] and it["label"], it
        assert len(it["tip"]) >= 12, f'{it["id"]} has no hover help'
        if it["sub"]:
            assert it["kids"] >= 2, f'{it["id"]} is a submenu with nothing in it'
        else:
            assert it["fn"], f'{it["id"]} runs nothing'
    labels = " ".join(it["label"].lower() for it in items)
    assert "coming soon" not in labels and "not yet" not in labels


def test_a_shortcut_is_shown_only_where_the_window_has_that_key(menu):
    js = read("studio.js")
    named = {"Ctrl+M": "k === 'm' && !e.shiftKey", "Ctrl+G": "k === 'g'", "Ctrl+Z": "k === 'z') { e.preventDefault(); History.undo()",
             "Ctrl+Y": "k === 'y'", "Ctrl+A": "k === 'a'", "Ctrl+,": "k === ','", "Ctrl+Shift+M": "e.shiftKey && k === 'm'",
             "/": "e.key === '/'", "F2": "e.key === 'F2'", "Del": "e.key === 'Delete'", "Space": "e.key === ' '"}
    for it in menu["pc"]["all"]:
        k = it["keys"]
        if not k:
            continue
        if k in named:
            assert named[k] in js, (it["id"], k)
        elif k.isdigit():
            assert "e.key >= '0' && e.key <= '5'" in js and 0 <= int(k) <= 5, it["id"]
        else:
            assert len(k) == 1 and f"k === '{k.lower()}'" in js, (it["id"], k)


def test_what_the_window_already_did_is_all_reachable(menu):
    # the things a Windows user looks for under each name
    want = {"file": ["file.mix", "file.genius", "file.saveas", "file.plex", "file.usb", "file.export", "file.exit"],
            "edit": ["edit.undo", "edit.redo", "edit.selectall", "edit.tags", "edit.prefs"],
            "view": ["view.library", "view.nowplaying", "view.mix", "view.magic", "view.columns", "view.mini"],
            "controls": ["ctl.play", "ctl.stop", "ctl.prev", "ctl.next", "ctl.shuffle", "ctl.repeat",
                         "ctl.radio", "ctl.volup", "ctl.voldown"],
            "tools": ["tools.scan", "tools.verify", "tools.ratings", "tools.plexsetup", "tools.places"],
            "help": ["help.web", "help.new", "help.about"]}
    have = {it["id"]: it["menu"] for it in menu["pc"]["all"]}
    for key, ids in want.items():
        for i in ids:
            assert have.get(i) == key, f"{i} is not under {key}"


# ---- the laptop rule -------------------------------------------------------------------

def _rules(app):
    by = {}
    for rule in app.url_map.iter_rules():
        url = re.sub(r"<(?:[^:<>]+:)?[^<>]+>", "0", rule.rule)
        for m in sorted((rule.methods or set()) - {"HEAD", "OPTIONS"}):
            by.setdefault(rule.endpoint, []).append((m, url))
    return by


def test_every_route_an_item_names_is_a_real_route(client, menu):
    have = _rules(client.application)
    for side in ("pc", "home"):
        for it in menu[side]["all"]:
            for r in it["routes"]:
                assert r in have, f'{it["id"]} names the route {r}, which does not exist'


def test_every_address_the_menu_script_calls_is_named_by_an_item(client, menu):
    # an address typed into menubar.js itself must be on some item's list of routes, so
    # the walk below sees it
    app = client.application
    named = {r for it in menu["pc"]["all"] for r in it["routes"]}
    adapter = app.url_map.bind("127.0.0.1")
    for url in sorted(set(re.findall(r"'(/api/[a-z/-]+)'", read("menubar.js")))):
        ends = set()
        for method in ("GET", "POST"):
            try:
                ends.add(adapter.match(url, method=method)[0])
            except Exception:                                   # noqa: BLE001
                pass
        assert ends, f"menubar.js calls {url}, which is not a route"
        assert url == "/api/settings" or ends & named, f"{url} is called but no item names it"


def test_the_laptop_is_offered_only_what_it_is_let_into(client, menu):
    c, have = _bare(client), _rules(client.application)
    wrong = []
    for it in leaves(menu["home"]["shown"]):
        for r in it["routes"]:
            if r not in lan.HOME:
                wrong.append(f'{it["id"]} is offered on the laptop but needs {r}, which stays at the PC')
                continue
            for method, url in have[r]:
                if _guard_refused(_call(c, method, url)):
                    wrong.append(f'{it["id"]}: {method} {url} is refused to a home computer')
    assert not wrong, "\n".join(wrong)


def test_every_pc_only_item_is_refused_by_the_guard_itself(client, menu):
    c, have = _bare(client), _rules(client.application)
    pc = [it for it in leaves(menu["pc"]["all"]) if it["pc"]]
    assert len(pc) >= 15
    loose = []
    for it in pc:
        kept = [r for r in it["routes"] if r not in lan.HOME]
        if not kept:
            loose.append(f'{it["id"]} is marked for this PC only but names no route the guard keeps there')
            continue
        for r in kept:
            for method, url in have[r]:
                resp = _call(c, method, url)
                if resp.status_code != 403:
                    loose.append(f'{it["id"]}: {method} {url} answered {resp.status_code} to a home computer')
    assert not loose, "\n".join(loose)


def test_an_item_that_needs_the_pc_is_marked_for_it(menu):
    # the other direction: nothing that needs a PC-only route is left unmarked
    # (Help's two pages are the one case with two roads: at the PC the server opens the
    # page, on a laptop the laptop's own browser does, and the walk above holds that road)
    home = {it["id"]: it for it in menu["home"]["shown"]}
    for it in leaves(menu["pc"]["all"]):
        kept = [r for r in it["routes"] if r not in lan.HOME]
        if kept and it["id"] in home and not home[it["id"]]["routes"]:
            assert it["id"] in ("help.web", "help.new"), it["id"]
            continue
        if kept:
            assert it["pc"], f'{it["id"]} needs {kept} and is not marked for this PC only'


def test_the_laptop_menu_leaves_out_every_pc_only_item(menu):
    shown = {it["id"] for it in menu["home"]["shown"]}
    pc_only = {it["id"] for it in menu["pc"]["all"] if it["pc"]}
    assert not (shown & pc_only), sorted(shown & pc_only)
    # what the Home network page promises stays at the PC
    for i in ("edit.prefs", "tools.scan", "file.usb", "tools.plexmirror", "tools.places",
              "file.exit", "edit.unlib", "help.logs"):
        assert i in pc_only and i not in shown, i
    # and the laptop keeps the rest: every menu still has something in it
    for key in MENUS:
        assert sum(1 for it in menu["home"]["shown"] if it["menu"] == key) >= 2, key
    for i in ("file.mix", "file.saveas", "file.plex", "edit.undo", "edit.tags", "view.columns",
              "ctl.play", "ctl.radio", "tools.plexrefresh", "help.web", "help.about"):
        assert i in shown, i
    # on the PC nothing is left out
    assert {it["id"] for it in menu["pc"]["shown"]} == {it["id"] for it in menu["pc"]["all"]}


# ---- the two routes the menu added -----------------------------------------------------

def test_help_opens_only_its_own_two_pages(client, menu, monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url) or True)
    pages = menu["pc"]["pages"]
    assert set(pages) == {"project", "releases"}
    for key, url in pages.items():
        r = client.post("/api/help/open", json={"page": key}, environ_base=LOCAL)
        assert r.status_code == 200 and r.get_json()["url"] == url, key
    assert opened == list(pages.values()), "the page and the server disagree about the two addresses"
    for bad in ({"page": "https://example.com"}, {"page": ""}, {"url": "https://example.com"}, {}):
        r = client.post("/api/help/open", json=bad, environ_base=LOCAL)
        assert r.status_code == 400, bad
    assert len(opened) == 2
    r = _call(_bare(client), "POST", "/api/help/open", json={"page": "project"})
    assert _guard_refused(r) and len(opened) == 2


def test_exit_closes_the_window_only_where_there_is_one(client):
    app = client.application
    app.extensions.pop("attune_close", None)
    # the developer's server in a browser tab: nothing to close, File has no Exit
    assert client.post("/api/window/close", json={}, environ_base=LOCAL).status_code == 501
    assert "ATTUNE_SHELL" not in client.get("/api/window-layout", environ_base=LOCAL).get_data(as_text=True)
    closed = []
    app.extensions["attune_close"] = lambda: closed.append(1)
    try:
        assert "window.ATTUNE_SHELL = true;" in client.get("/api/window-layout", environ_base=LOCAL).get_data(as_text=True)
        # a home computer is never told there is a window, and cannot close it
        c = _bare(client)
        assert "ATTUNE_SHELL" not in _call(c, "GET", "/api/window-layout").get_data(as_text=True)
        assert _guard_refused(_call(c, "POST", "/api/window/close"))
        assert not closed
        assert client.post("/api/window/close", json={}, environ_base=LOCAL).status_code == 200
        for _ in range(40):
            if closed:
                break
            time.sleep(0.05)
        assert closed == [1]
    finally:
        app.extensions.pop("attune_close", None)


def test_the_desktop_program_hands_over_the_way_to_close_its_window():
    src = open(os.path.join(ROOT, "desktop", "app_desktop.py"), encoding="utf-8").read()
    assert 'app.extensions["attune_close"] = lambda: window.destroy()' in src
