"""Who may do what once Attune is opened to the home network. TODO.md row 86.

Three kinds of caller, and every route the app has falls to one of them:

  * this PC (Attune's own window, 127.0.0.1 on the window's own port): everything;
  * a browser on the home network that has been paired with the code the PC shows:
    the routes named in web/lanaccess.py PAIRED, and nothing else;
  * any other caller from the home network: the pairing page and nothing else, reads
    included, because the audio route plays any song in the library to whoever asks.

A route added tomorrow and not named in PAIRED is this-PC-only on the day it is added,
and the walk below says so by name. The tests reuse the scratch-library fixture from
test_settings_routes.py, which redirects APPDATA, XDG_CONFIG_HOME and ATTUNE_ENV so
nothing of the operator's is ever opened.
"""
from __future__ import annotations

import importlib.util
import json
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
    """A client with no cookie jar, so each call carries exactly the cookie it is given."""
    return client.application.test_client(use_cookies=False)


def _call(c, method, url, cookie=None, env=LAPTOP, base=THERE, headers=None, **kw):
    h = dict(headers or {})
    if cookie:
        h["Cookie"] = f"{lan.COOKIE}={cookie}"
    if method in WRITES and "Origin" not in h and env is LAPTOP:
        h.update(SAME_PAGE)
    kw.setdefault("json", {} if method in WRITES else None)
    if kw["json"] is None:
        kw.pop("json")
    return c.open(url, method=method, environ_base=env, base_url=base, headers=h, **kw)


def _pc_code(c):
    r = c.post("/api/lan/code", json={}, environ_base=LOCAL)
    assert r.status_code == 200, r.get_json(silent=True)
    return r.get_json()["code"]


def _pair(c, name="Test laptop"):
    code = _pc_code(c)
    r = _call(c, "POST", "/api/pair", json={"code": code, "name": name})
    assert r.status_code == 200, r.get_json(silent=True)
    m = re.search(lan.COOKIE + r"=([^;]+)", r.headers.get("Set-Cookie", ""))
    assert m, r.headers
    return m.group(1)


def _guard_refused(r):
    body = r.get_json(silent=True) or {}
    return r.status_code == 403 and any(w in str(body.get("error", ""))
                                        for w in lan.GUARD_WORDS)


# ---- the lists name real routes --------------------------------------------------------

def test_every_name_on_the_lists_is_a_real_route(client):
    have = {r.endpoint for r in client.application.url_map.iter_rules()}
    stale = sorted((lan.PAIRED | lan.OPEN) - have)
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
                 "lan_state", "lan_code", "lan_forget"}
    assert not (must_stay & lan.PAIRED), sorted(must_stay & lan.PAIRED)


# ---- an unpaired browser on the home network gets nothing ------------------------------

def test_an_unpaired_browser_reaches_nothing_but_the_pairing_page(client):
    c = _bare(client)
    let_in = []
    for method, url, endpoint in _routes(client.application):
        if endpoint in lan.OPEN:
            continue
        r = _call(c, method, url)
        refused = r.status_code == 403 or (r.status_code == 302 and
                                           r.headers.get("Location", "").endswith("/pair"))
        if not refused:
            let_in.append(f"{method} {url} ({endpoint}) -> {r.status_code}")
    assert not let_in, "an unpaired browser got in:\n" + "\n".join(let_in)


def test_the_page_itself_sends_an_unpaired_browser_to_pairing(client):
    c = _bare(client)
    for url in ("/", "/studio"):
        r = _call(c, "GET", url)
        assert r.status_code == 302 and r.headers["Location"].endswith("/pair"), url
    r = _call(c, "GET", "/pair")
    assert r.status_code == 200 and b"code" in r.data.lower()
    # the pairing page stands alone: it loads no script or style from the app
    assert b"/static/" not in r.data and b"studio.js" not in r.data


def test_a_caller_outside_the_home_network_is_refused_even_the_pairing_page(client):
    c = _bare(client)
    for addr in ("8.8.8.8", "100.64.1.2", "127.0.0.1"):
        env = {"REMOTE_ADDR": addr, "attune.lan": True}
        assert _call(c, "GET", "/pair", env=env).status_code == 403, addr
        assert _call(c, "GET", "/api/lib/stats", env=env).status_code == 403, addr


def test_the_network_door_on_this_pc_is_not_this_pc(client):
    # The network listener also answers on 127.0.0.1:8780. A request that came in
    # through it is never "this PC", whatever its address says.
    c = _bare(client)
    env = {"REMOTE_ADDR": "127.0.0.1", "attune.lan": True}
    r = _call(c, "POST", "/api/settings", env=env, base="http://127.0.0.1:8780",
              json={"playlist_name": "x"}, headers={"Origin": "http://127.0.0.1:8780"})
    assert r.status_code == 403


def test_another_sites_name_is_refused_on_the_network_door(client):
    c = _bare(client)
    tok = _pair(c)
    for there in ("http://some-other-site.example:8780", "http://8.8.8.8:8780"):
        r = _call(c, "GET", "/api/lib/stats", cookie=tok, base=there)
        assert r.status_code == 403, there
    for here in ("http://192.168.1.20:8780", "http://10.1.2.3:8780",
                 f"http://{lan.machine_name()}:8780"):
        r = _call(c, "GET", "/api/lib/stats", cookie=tok, base=here)
        assert r.status_code == 200, here


# ---- pairing ---------------------------------------------------------------------------

def test_pairing_gives_a_cookie_scripts_cannot_read_or_send_elsewhere(client):
    c = _bare(client)
    code = _pc_code(c)
    r = _call(c, "POST", "/api/pair", json={"code": code, "name": "Laptop"})
    assert r.status_code == 200
    sc = r.headers["Set-Cookie"]
    assert "HttpOnly" in sc and "SameSite=Strict" in sc and "Max-Age=" in sc


def test_a_wrong_code_earns_nothing_and_five_end_the_code(client):
    c = _bare(client)
    code = _pc_code(c)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(lan.TRIES):
        r = _call(c, "POST", "/api/pair", json={"code": wrong})
        assert r.status_code == 403 and "Set-Cookie" not in r.headers
    # the right code no longer works: five wrong tries, from anywhere, ended it
    r = _call(c, "POST", "/api/pair", json={"code": code})
    assert r.status_code == 403 and "Set-Cookie" not in r.headers


def test_a_code_is_used_once(client):
    c = _bare(client)
    code = _pc_code(c)
    assert _call(c, "POST", "/api/pair", json={"code": code}).status_code == 200
    assert _call(c, "POST", "/api/pair", json={"code": code}).status_code == 403


def test_a_code_runs_out(client, monkeypatch):
    c = _bare(client)
    code = _pc_code(c)
    pairing = client.application.extensions["attune_pairing"]
    real = pairing.clock
    monkeypatch.setattr(pairing, "clock", lambda: real() + lan.CODE_SECONDS + 1)
    assert _call(c, "POST", "/api/pair", json={"code": code}).status_code == 403


def test_pairing_from_another_sites_page_is_refused(client):
    c = _bare(client)
    code = _pc_code(c)
    r = _call(c, "POST", "/api/pair", json={"code": code},
              headers={"Origin": "http://some-other-site.example"})
    assert r.status_code == 403 and "Set-Cookie" not in r.headers


def test_a_made_up_cookie_is_not_a_pairing(client):
    c = _bare(client)
    assert _call(c, "GET", "/api/lib/stats", cookie="x" * 43).status_code == 403


def test_forget_ends_a_pairing(client):
    c = _bare(client)
    tok = _pair(c, name="Forget me")
    assert _call(c, "GET", "/api/lib/stats", cookie=tok).status_code == 200
    st = c.get("/api/lan/state", environ_base=LOCAL).get_json()
    pid = next(p["id"] for p in st["paired"] if p["name"] == "Forget me")
    r = c.post("/api/lan/forget", json={"id": pid}, environ_base=LOCAL)
    assert r.status_code == 200
    assert _call(c, "GET", "/api/lib/stats", cookie=tok).status_code == 403


def test_the_pairings_are_kept_apart_from_the_settings_the_laptop_can_read(client):
    c = _bare(client)
    tok = _pair(c)
    st = json.dumps(c.get("/api/settings", environ_base=LOCAL).get_json())
    assert tok not in st and "paired" not in st
    stored = open(os.path.join(client._attune_config_dir, lan.PAIRED_FILE),
                  encoding="utf-8").read()
    assert tok not in stored          # only a hash of it is kept


# ---- a paired browser: the laptop's list, and nothing else -----------------------------

def test_a_paired_browser_reaches_the_laptop_list(client):
    c = _bare(client)
    tok = _pair(c)
    wrongly = []
    for method, url, endpoint in _routes(client.application):
        if endpoint not in lan.PAIRED:
            continue
        r = _call(c, method, url, cookie=tok)
        if _guard_refused(r):
            wrongly.append(f"{method} {url} ({endpoint})")
    assert not wrongly, "refused to a paired browser:\n" + "\n".join(wrongly)


def test_a_paired_browser_is_refused_everything_else(client):
    c = _bare(client)
    tok = _pair(c)
    let_in = []
    for method, url, endpoint in _routes(client.application):
        if endpoint in lan.PAIRED or endpoint in lan.OPEN:
            continue
        r = _call(c, method, url, cookie=tok)
        if r.status_code != 403:
            let_in.append(f"{method} {url} ({endpoint}) -> {r.status_code}")
    assert not let_in, "a paired browser reached a PC-only route:\n" + "\n".join(let_in)


def test_a_paired_browsers_changes_must_come_from_attunes_own_page(client):
    c = _bare(client)
    tok = _pair(c)
    for headers in ({"Origin": "http://some-other-site.example"}, {"Origin": "null"}):
        r = _call(c, "POST", "/api/refine", cookie=tok, headers=headers)
        assert _guard_refused(r), headers
    # no Origin at all is not a page of Attune's either, from the network
    r = c.open("/api/refine", method="POST", json={}, environ_base=LAPTOP, base_url=THERE,
               headers={"Cookie": f"{lan.COOKIE}={tok}"})
    assert _guard_refused(r)


def test_the_laptop_keeps_its_own_layout(client):
    c = _bare(client)
    tok = _pair(c)
    r = _call(c, "GET", "/api/window-layout", cookie=tok)
    body = r.get_data(as_text=True)
    assert "window.ATTUNE_LAYOUT = {};" in body and "window.ATTUNE_REMOTE = true;" in body
    r = c.get("/api/window-layout", environ_base=LOCAL)
    assert "ATTUNE_REMOTE" not in r.get_data(as_text=True)


def test_the_laptop_reads_settings_without_this_pcs_paths(client):
    c = _bare(client)
    tok = _pair(c)
    j = _call(c, "GET", "/api/settings", cookie=tok).get_json()
    assert "path" not in j and "env_overrides" not in j
    for k in lan.SETTINGS_KEPT_AT_PC:
        assert k not in j["settings"], k
    assert "path_flavor" in j["settings"]


# ---- the old --host 0.0.0.0 road gets the same rules -----------------------------------

def test_the_command_line_network_road_has_the_same_rules(client):
    # A request from another machine with no network-door mark (app.py --host 0.0.0.0)
    # is a network caller all the same.
    c = _bare(client)
    env = {"REMOTE_ADDR": "192.168.1.51"}
    assert _call(c, "GET", "/api/lib/stats", env=env).status_code == 403
    assert _call(c, "GET", "/pair", env=env).status_code == 200


# ---- the door in front of the app, before the library is loaded ------------------------

class _Gate:
    def __init__(self, real=None, error=None):
        self.real, self.error = real, error


def _door_get(door, path):
    from werkzeug.test import Client
    return Client(door).get(path, environ_base={"REMOTE_ADDR": "192.168.1.50"})


def test_the_door_says_only_starting_before_the_library_is_in(client):
    door = lan.NetworkDoor(_Gate())
    for path in ("/api/boot", "/studio", "/pair"):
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


# ---- what an unpaired caller can make the pairing route do (Fable stranger-use read) ---

def test_a_strange_pairing_body_is_refused_not_a_crash(client):
    c = _bare(client)
    _pc_code(c)
    for body in ([1], "x", 7, None):
        r = _call(c, "POST", "/api/pair", json=body)
        assert r.status_code in (400, 403), (body, r.status_code)


def test_a_huge_pairing_body_is_not_read(client):
    c = _bare(client)
    code = _pc_code(c)
    r = _call(c, "POST", "/api/pair", data="{" + " " * 4096 + "}",
              headers={"Content-Type": "application/json", "Origin": THERE}, json=None)
    assert r.status_code == 413
    # and it did not use up a try: the right code still works
    r = _call(c, "POST", "/api/pair", json={"code": code, "name": "after"})
    assert r.status_code == 200


def test_a_paired_browser_is_not_told_where_ffmpeg_lives(client):
    c = _bare(client)
    cookie = _pair(c)
    got = _call(c, "GET", "/api/settings", cookie=cookie).get_json()
    assert "ffmpeg_found" not in (got.get("settings") or {})
    assert "ffmpeg_found" not in got


# ---- the switch: only a real "on" opens a second listener ------------------------------

def test_only_a_real_on_opens_the_network_door(monkeypatch):
    import sys
    pytest.importorskip("webview", reason="the desktop shell needs pywebview")
    desktop = os.path.join(os.path.dirname(HERE), "desktop")
    sys.path.insert(0, desktop)
    try:
        import app_desktop
    finally:
        sys.path.remove(desktop)
    opened = []
    monkeypatch.setattr(app_desktop, "_load_lanaccess",
                        lambda base: type("L", (), {"open_door": staticmethod(
                            lambda gate, port: opened.append(port) or (None, "x"))}))
    monkeypatch.delenv("ATTUNE_LAN_STATUS", raising=False)
    for stray in (None, False, "false", "true", 1, "yes"):
        assert app_desktop._open_network_door(object(), {"lan_open": stray}, None) is None
        assert os.environ.get("ATTUNE_LAN_STATUS") == "closed"
    assert opened == []
    app_desktop._open_network_door(object(), {"lan_open": True}, None)
    assert opened == [8780]
