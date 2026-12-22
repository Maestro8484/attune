"""Who may do what once Attune is opened to the home network. TODO.md row 86.

Two kinds of caller, and every route the app has falls to one of them:

  * this PC (Attune's own window, 127.0.0.1 on the window's own port): everything;
  * a computer on the home network: the routes named in web/lanaccess.py HOME, and
    nothing else. No code and no login (Joe 2026-12-20, "Build all three"); what keeps a
    stranger out is the home-address check, the Host check and the Origin check.

A route added tomorrow and not named in HOME is this-PC-only on the day it is added,
and the walk below says so by name. The tests reuse the scratch-library fixture from
test_settings_routes.py, which redirects APPDATA, XDG_CONFIG_HOME and ATTUNE_ENV so
nothing of the operator's is ever opened.
"""
from __future__ import annotations

import importlib.util
import os
import re

import pytest

from test_settings_routes import LOCAL, client  # noqa: F401  (pytest fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), "web")


def _load_lanaccess():
    spec = importlib.util.spec_from_file_location("attune_lanaccess_t",
                                                  os.path.join(WEB, "lanaccess.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lan = _load_lanaccess()

THERE = "http://192.168.1.20:8780"                 # the address the laptop typed
LAPTOP = {"REMOTE_ADDR": "192.168.1.50", "attune.lan": True}
SAME_PAGE = {"Origin": THERE}
WRITES = ("POST", "PUT", "PATCH", "DELETE")


def _concrete(rule):
    return re.sub(r"<(?:[^:<>]+:)?[^<>]+>", "0", rule.rule)


def _routes(app):
    out = []
    for rule in app.url_map.iter_rules():
        for m in sorted((rule.methods or set()) - {"HEAD", "OPTIONS"}):
            out.append((m, _concrete(rule), rule.endpoint))
    return out


def _bare(client):
    """A client with no cookie jar: the door asks for none, and none should matter."""
    return client.application.test_client(use_cookies=False)


def _call(c, method, url, env=LAPTOP, base=THERE, headers=None, **kw):
    h = dict(headers or {})
    if method in WRITES and "Origin" not in h and env is LAPTOP:
        h.update(SAME_PAGE)
    kw.setdefault("json", {} if method in WRITES else None)
    if kw["json"] is None:
        kw.pop("json")
    return c.open(url, method=method, environ_base=env, base_url=base, headers=h, **kw)


def _guard_refused(r):
    body = r.get_json(silent=True) or {}
    return r.status_code == 403 and any(w in str(body.get("error", ""))
                                        for w in lan.GUARD_WORDS)


# ---- the list names real routes --------------------------------------------------------

def test_every_name_on_the_list_is_a_real_route(client):
    have = {r.endpoint for r in client.application.url_map.iter_rules()}
    stale = sorted(lan.HOME - have)
    assert not stale, f"named in lanaccess.py but no such route: {stale}"


def test_the_pc_only_list_is_what_the_design_says(client):
    # The design Joe approved (HANDOFF_LAN_BROWSER.md) keeps these at the PC. If one of
    # them turns up on the laptop's list, that is a change to put to him, not a fix.
    must_stay = {"post_settings", "fs_dirs", "fs_mkdir", "fs_rename", "libverify.fs_files",
                 "scanjob.scan_start", "scanjob.scan_cancel", "scanjob.fingerprints_renew",
                 "libreload.reload_start", "libverify.verify_start", "libverify.relink",
                 "audioinfo.start_fill", "userdata.delete", "userdata.reveal",
                 "exportjob.copy_start", "exportjob.copy_status", "userdata.ratings_import",
                 "applog.diag_logs", "applog.diag_logs_tail", "studio.lib_failures",
                 "plex_test", "plex_forget", "help_plex_key",
                 "plexsyncjob.ps_preview", "plexsyncjob.ps_apply", "plexsyncjob.ps_status",
                 "plexsyncjob.ps_open", "plexsyncjob.ps_rescan", "plexsyncjob.ps_cancel",
                 "lan_state", "studio.open_location", "studio.playlist_rename",
                 "studio.playlist_delete", "places.places_list", "places.places_open",
                 "help_open", "window_close"}
    assert not (must_stay & lan.HOME), sorted(must_stay & lan.HOME)


def test_the_pairing_is_gone(client):
    have = {r.rule for r in client.application.url_map.iter_rules()}
    assert not ({"/pair", "/api/pair", "/api/lan/code", "/api/lan/forget"} & have)


# ---- a computer on the home network: the laptop's list, no code, nothing else ----------

def test_a_home_computer_opens_the_page_straight_away(client):
    c = _bare(client)
    for url in ("/", "/studio", "/api/lib/stats"):
        r = _call(c, "GET", url)
        assert r.status_code in (200, 302), (url, r.status_code)
        assert "/pair" not in r.headers.get("Location", ""), url


def test_a_home_computer_reaches_the_laptop_list(client):
    c = _bare(client)
    wrongly = []
    for method, url, endpoint in _routes(client.application):
        if endpoint not in lan.HOME:
            continue
        r = _call(c, method, url)
        if _guard_refused(r):
            wrongly.append(f"{method} {url} ({endpoint})")
    assert not wrongly, "refused to a home computer:\n" + "\n".join(wrongly)


def test_a_home_computer_is_refused_everything_else(client):
    c = _bare(client)
    let_in = []
    for method, url, endpoint in _routes(client.application):
        if endpoint in lan.HOME:
            continue
        r = _call(c, method, url)
        if r.status_code != 403:
            let_in.append(f"{method} {url} ({endpoint}) -> {r.status_code}")
    assert not let_in, "a home computer reached a PC-only route:\n" + "\n".join(let_in)


def test_a_caller_outside_the_home_network_gets_nothing(client):
    c = _bare(client)
    for addr in ("8.8.8.8", "100.64.1.2", "169.254.1.1", "127.0.0.1"):
        env = {"REMOTE_ADDR": addr, "attune.lan": True}
        for url in ("/studio", "/api/lib/stats", "/audio/0"):
            assert _call(c, "GET", url, env=env).status_code == 403, (addr, url)


def test_the_network_door_on_this_pc_is_not_this_pc(client):
    # The network listener also answers on 127.0.0.1:8780. A request that came in
    # through it is never "this PC", whatever its address says.
    c = _bare(client)
    env = {"REMOTE_ADDR": "127.0.0.1", "attune.lan": True}
    r = _call(c, "POST", "/api/settings", env=env, base="http://127.0.0.1:8780",
              json={"playlist_name": "x"}, headers={"Origin": "http://127.0.0.1:8780"})
    assert r.status_code == 403


def test_another_sites_name_is_refused_on_the_network_door(client):
    # DNS rebinding: another site's name pointed at this PC, so a page on that site
    # could read the answers. The Host check refuses it.
    c = _bare(client)
    for there in ("http://some-other-site.example:8780", "http://8.8.8.8:8780",
                  "http://192.168.1.20.nip.io:8780"):
        assert _call(c, "GET", "/api/lib/stats", base=there).status_code == 403, there
    for here in ("http://192.168.1.20:8780", "http://10.1.2.3:8780",
                 f"http://{lan.machine_name()}:8780"):
        assert _call(c, "GET", "/api/lib/stats", base=here).status_code == 200, here


def test_changes_must_come_from_attunes_own_page(client):
    c = _bare(client)
    for headers in ({"Origin": "http://some-other-site.example"}, {"Origin": "null"},
                    {"Origin": "http://192.168.1.20:9999"}):
        r = _call(c, "POST", "/api/refine", headers=headers)
        assert _guard_refused(r), headers
    # no Origin at all is not a page of Attune's either, from the network
    r = c.open("/api/refine", method="POST", json={}, environ_base=LAPTOP, base_url=THERE)
    assert _guard_refused(r)


def test_the_laptop_keeps_its_own_layout(client):
    c = _bare(client)
    body = _call(c, "GET", "/api/window-layout").get_data(as_text=True)
    assert "window.ATTUNE_LAYOUT = {};" in body and "window.ATTUNE_REMOTE = true;" in body
    r = c.get("/api/window-layout", environ_base=LOCAL)
    assert "ATTUNE_REMOTE" not in r.get_data(as_text=True)


def test_the_laptop_reads_settings_without_this_pcs_paths(client):
    c = _bare(client)
    j = _call(c, "GET", "/api/settings").get_json()
    assert "path" not in j and "env_overrides" not in j
    for k in lan.SETTINGS_KEPT_AT_PC:
        assert k not in j["settings"], k
    assert "ffmpeg_found" not in j["settings"] and "ffmpeg_found" not in j
    assert "path_flavor" in j["settings"]


# ---- the old --host 0.0.0.0 road gets the same rules -----------------------------------

def test_the_command_line_network_road_has_the_same_rules(client):
    # A request from another machine with no network-door mark (app.py --host 0.0.0.0)
    # is a network caller all the same.
    c = _bare(client)
    env = {"REMOTE_ADDR": "192.168.1.51"}
    assert _call(c, "GET", "/api/lib/stats", env=env).status_code == 200
    assert _call(c, "GET", "/api/fs/dirs", env=env).status_code == 403
    assert _call(c, "GET", "/api/lib/stats", env={"REMOTE_ADDR": "8.8.8.8"}).status_code == 403


# ---- the switch: Save opens and closes the door, no restart ----------------------------

class _Keeper:
    def __init__(self):
        self.calls = []

    def set(self, on):
        self.calls.append(on)
        return "open" if on else "closed"


def test_saving_the_switch_opens_and_closes_the_door_at_once(client):
    keeper = _Keeper()
    client.application.extensions["attune_door"] = keeper
    try:
        for on in (True, False):
            r = client.post("/api/settings", json={"lan_open": on}, environ_base=LOCAL)
            assert r.status_code == 200, r.get_json()
            assert "lan_open" not in (r.get_json().get("needs_restart") or [])
        assert keeper.calls == [True, False]
        # a save that does not touch the switch leaves the door alone
        client.post("/api/settings", json={"playlist_name_template": "{seed}"},
                    environ_base=LOCAL)
        assert keeper.calls == [True, False]
    finally:
        client.application.extensions.pop("attune_door", None)


def test_the_keeper_opens_once_and_closes(monkeypatch):
    opened, closed = [], []

    class _Srv:
        def shutdown(self):
            closed.append(1)

        def server_close(self):
            pass

    monkeypatch.setattr(lan, "open_door", lambda gate, port: (opened.append(port) or _Srv(), "open"))
    k = lan.DoorKeeper(object(), 8780)
    assert os.environ[lan.STATUS_ENV] == "closed"
    assert k.set(True) == "open" and k.set(True) == "open"
    assert opened == [8780]                       # a second "on" does not open a second door
    assert k.set(False) == "closed" and closed == [1]
    assert k.set(False) == "closed" and closed == [1]


def test_a_busy_port_is_said_and_the_switch_can_be_tried_again(monkeypatch):
    monkeypatch.setattr(lan, "open_door", lambda gate, port: (None, "Port 8780 is already taken"))
    k = lan.DoorKeeper(object(), 8780)
    assert k.set(True).startswith("Port 8780")
    assert k.srv is None


def test_only_a_real_on_opens_the_network_door_at_start(monkeypatch):
    import sys
    pytest.importorskip("webview", reason="the desktop shell needs pywebview")
    desktop = os.path.join(os.path.dirname(HERE), "desktop")
    sys.path.insert(0, desktop)
    try:
        import app_desktop
    finally:
        sys.path.remove(desktop)
    made = []

    class _K(_Keeper):
        def __init__(self, gate, port):
            super().__init__()
            made.append(self)
            os.environ["ATTUNE_LAN_STATUS"] = "closed"

    monkeypatch.setattr(app_desktop, "_load_lanaccess",
                        lambda base: type("L", (), {"DoorKeeper": _K}))
    for stray in (None, False, "false", "true", 1, "yes"):
        keeper = app_desktop._open_network_door(object(), {"lan_open": stray}, None)
        assert keeper is made[-1] and keeper.calls == []
        assert os.environ.get("ATTUNE_LAN_STATUS") == "closed"
    keeper = app_desktop._open_network_door(object(), {"lan_open": True}, None)
    assert keeper.calls == [True]


# ---- the door in front of the app, before the library is loaded ------------------------

class _Gate:
    def __init__(self, real=None, error=None):
        self.real, self.error = real, error


def _door_get(door, path):
    from werkzeug.test import Client
    return Client(door).get(path, environ_base={"REMOTE_ADDR": "192.168.1.50"})


def test_the_door_says_only_starting_before_the_library_is_in(client):
    door = lan.NetworkDoor(_Gate())
    for path in ("/api/boot", "/studio"):
        r = _door_get(door, path)
        assert r.status_code == 503, path
        assert b"phase" not in r.data and b"version" not in r.data, path
    door = lan.NetworkDoor(_Gate(error=r"No library at D:/Music/secret.db"))
    r = _door_get(door, "/api/boot")
    assert r.status_code == 503 and b"secret" not in r.data


def test_the_door_marks_what_it_carries(client):
    seen = {}

    def app(environ, start_response):
        seen.update(environ)
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    r = _door_get(lan.NetworkDoor(_Gate(real=app)), "/api/boot")
    assert r.status_code == 200 and seen.get(lan.LAN_MARK) is True
