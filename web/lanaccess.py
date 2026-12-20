"""Who may do what once Attune is opened to the home network. TODO.md row 86.

Three kinds of caller, decided in one place, `decide()`, which web/app.py runs before
every request:

  * THIS PC. Attune's own window, on 127.0.0.1 and the window's own port. Everything, under
    the Host and Origin rules web/app.py has carried since the stranger-use audit of
    2026-12-19.
  * A PAIRED browser on the home network. It typed, once, the six-digit code the PC
    showed in Preferences, and holds the cookie that earned. It may use the routes named
    in PAIRED below, and nothing else.
  * Anyone else on the home network. The pairing page, and nothing else: no page, no
    library, no cover art, no audio. The audio route plays any song in the library to
    whoever asks for it, so "look but don't touch" would still hand the music out.

A request is a network caller when it came in through the network door (NetworkDoor
below marks it) or from any address that is not this machine's loopback, which covers
the developer's `app.py --host 0.0.0.0` road as well. Through the door, even 127.0.0.1 is
not "this PC": the door answers on every address of this machine, port 8780 included.

PAIRED is a list of route names, not a list of exceptions. A route added later and not
named here is this-PC-only on the day it is added, and tests/test_lan_access.py walks
every route to hold that.

The way in was borrowed, not invented (prior art, HANDOFF_LAN_BROWSER.md): off until the
owner opens it (Syncthing); a stranger changes nothing (calibre); home addresses only
(Jellyfin's LAN networks, Plex's allowed networks); a short code typed once on the new
device (Jellyfin's Quick Connect, turned round so the PC shows it).
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
from urllib.parse import urlsplit

LAN_MARK = "attune.lan"          # set by NetworkDoor on every request it carries
CALLER = "attune.caller"         # set by decide(): "pc" or "paired" (or "guest" on OPEN)
COOKIE = "attune_pair"
PAIRED_FILE = "paired_browsers.json"
CODE_SECONDS = 300               # a pairing code lasts five minutes
TRIES = 5                        # five wrong tries, from anywhere, end the code
COOKIE_SECONDS = 365 * 24 * 3600

HOME_NETS = tuple(ipaddress.ip_network(n) for n in
                  ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
LOOPBACK = ("127.0.0.1", "::1")
NAME_SUFFIXES = ("", ".local", ".lan", ".home", ".localdomain", ".home.arpa")

# The words each refusal carries. The tests recognise the guard's own refusal by them.
OUTSIDE = "only computers on this home network can reach Attune"
NOT_OURS = "that address is not Attune's own"
PAIR_FIRST = "pair this browser with Attune first"
AT_THE_PC = "only available on the Attune machine itself"
OWN_WINDOW = "only Attune's own window can change things"
OWN_PAGE = "only Attune's own page can change things"
GUARD_WORDS = ("home network can reach", "not Attune's own", "pair this browser",
               "Attune machine itself", "own window can change", "own page can change")

OPEN = frozenset({"lan_pair_page", "lan_pair"})

PAIRED = frozenset({
    # the page itself
    "index", "studio.studio", "studio.studio_js", "studio.studio_css", "static", "classic",
    "layout_js", "get_settings",
    # finding, mixing, steering, explaining, playing
    "search", "mix", "mix_leaves", "mix_adventure", "mix_blend", "radio_next", "refine",
    "explain", "explain_absent", "audio", "studio.art_route",
    # the library as the window shows it
    "studio.lib_albums", "studio.lib_facets", "studio.lib_folders", "studio.lib_rows",
    "studio.lib_stats", "studio.lib_tracks",
    # playlists: saved files, collections, recipes, auto-playlists, Plex playlists
    "export_m3u", "studio.export_m3u_dir", "studio.playlist", "studio.playlists",
    "export_plex",
    "collections.c_list", "collections.c_open", "collections.c_save", "collections.c_delete",
    "recipes.r_list", "recipes.r_genius_seed", "recipes.r_save", "recipes.r_delete",
    "smartlists.sl_list", "smartlists.sl_open", "smartlists.sl_save", "smartlists.sl_delete",
    "smartlists.sl_preview",
    "plexlists.plex_lists", "plexlists.plex_list", "plexlists.plex_add",
    "plexlists.plex_delete", "plexlists.plex_move", "plexlists.plex_order",
    "plexlists.plex_remove", "plexlists.plex_rename",
    # a song's own marks. Stars, tags and cover art write into the music file itself,
    # as they do from the window: Joe's yes to item 6, 2026-12-20.
    "userdata.rate", "userdata.loved", "userdata.played", "userdata.skipped",
    "userdata.get_tags", "userdata.set_tags", "userdata.get_gain",
    "userdata.get_cover", "userdata.set_cover", "userdata.drop_cover",
    # progress of work started at the PC, read only, so the page does not stall
    "scanjob.scan_status", "scanjob.fingerprints_state", "libreload.reload_status",
    "libverify.verify_status", "audioinfo.fill_status", "userdata.ratings_import_status",
    "autoscan.watch_status",
})

# Settings a paired browser never reads: paths and addresses on this PC, the Plex
# connection, the window's own size and layout.
SETTINGS_KEPT_AT_PC = ("db_path", "playlist_dir", "musicip_url", "library_folders",
                       "exclude_folders", "local_library_root", "unc_library_root",
                       "plex_library_root", "plex_url", "plex_section_key",
                       "plex_machine_id", "ml_venv_python", "plex_sync_folder",
                       "plex_sync_title", "window_geometry", "window_layout",
                       "ffmpeg_found")


# ---------------------------------------------------------------- addresses and names

def machine_name():
    return (socket.gethostname() or "").strip().lower()


def is_home_address(addr):
    """A private IPv4 address. An IPv4 address written the IPv6 way counts as itself."""
    try:
        ip = ipaddress.ip_address((addr or "").strip())
    except ValueError:
        return False
    if ip.version == 6:
        ip = ip.ipv4_mapped
        if ip is None:
            return False
    return any(ip in n for n in HOME_NETS)


def _host_only(netloc):
    try:
        return (urlsplit("//" + (netloc or "")).hostname or "").lower()
    except ValueError:
        return ""


def names_this_machine(netloc):
    """The window's own names for this machine (the loopback listener)."""
    return _host_only(netloc) in ("127.0.0.1", "localhost", "::1")


def names_us_on_the_network(netloc):
    """A name the home network may use for this PC: a private IPv4 address, or the
    machine's own name with or without the usual home-network endings. Another site's
    name pointed at this PC (DNS rebinding) is none of these."""
    h = _host_only(netloc)
    if not h:
        return False
    if is_home_address(h):
        return True
    me = machine_name()
    return bool(me) and h in {me + s for s in NAME_SUFFIXES}


def own_addresses():
    """This PC's home-network IPv4 addresses, the one with the default route first. The
    UDP connect sends nothing: it only asks Windows which interface it would use."""
    found = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.254.254.254", 1))
            found.append(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    out = []
    for a in found:
        if is_home_address(a) and a not in out:
            out.append(a)
    return out


# ---------------------------------------------------------------- pairing

def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Pairing:
    """The paired browsers, and the one pairing code that may be live at a time.

    Only a hash of each browser's token is kept, in its own file beside settings.json
    and never in it: GET /api/settings hands the settings to a paired browser, so
    anything stored there could be read back by one."""

    def __init__(self, folder):
        self.path = os.path.join(folder, PAIRED_FILE)
        self.lock = threading.Lock()
        self.clock = time.time
        self._code = None
        self._until = 0.0
        self._tries = 0
        self._rows = None

    def _load(self):
        if self._rows is None:
            try:
                with open(self.path, encoding="utf-8") as fh:
                    rows = json.load(fh)
                self._rows = [r for r in rows if isinstance(r, dict) and r.get("hash")] \
                    if isinstance(rows, list) else []
            except (OSError, ValueError):
                self._rows = []
        return self._rows

    def _save(self, rows):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1)
        os.replace(tmp, self.path)
        self._rows = rows

    def known(self, token):
        if not token or len(token) > 200:
            return None
        h = _hash(token)
        with self.lock:
            hit = None
            for r in self._load():
                if hmac.compare_digest(str(r.get("hash", "")), h):
                    hit = r
            return hit

    def new_code(self):
        with self.lock:
            self._code = f"{secrets.randbelow(10 ** 6):06d}"
            self._until = self.clock() + CODE_SECONDS
            self._tries = 0
            return self._code, int(CODE_SECONDS)

    def code_state(self):
        with self.lock:
            left = int(self._until - self.clock()) if self._code else 0
            if left <= 0:
                return {"code": None, "seconds_left": 0, "tries_left": 0}
            return {"code": self._code, "seconds_left": left, "tries_left": TRIES - self._tries}

    def redeem(self, code, name, address):
        """The token for a right code, once; None for anything else. A wrong guess
        counts against the code whoever made it, and the fifth ends it."""
        code = str(code or "").strip()
        with self.lock:
            if not self._code or self.clock() > self._until:
                self._code = None
                return None
            if not hmac.compare_digest(code.encode("utf-8"), self._code.encode("utf-8")):
                self._tries += 1
                if self._tries >= TRIES:
                    self._code = None
                return None
            self._code = None
            token = secrets.token_urlsafe(32)
            rows = list(self._load())
            rows.append({"id": secrets.token_hex(4), "hash": _hash(token),
                         "name": (str(name or "").strip() or "A browser")[:60],
                         "address": address or "",
                         "paired": time.strftime("%Y-%m-%d %H:%M")})
            self._save(rows)
            return token

    def forget(self, pid):
        with self.lock:
            rows = self._load()
            keep = [r for r in rows if r.get("id") != pid]
            if len(keep) == len(rows):
                return False
            self._save(keep)
            return True

    def listing(self):
        with self.lock:
            return [{"id": r.get("id"), "name": r.get("name"), "address": r.get("address"),
                     "paired": r.get("paired")} for r in self._load()]


# ---------------------------------------------------------------- the one decision

def _refuse(words, code=403):
    from flask import jsonify
    return jsonify(ok=False, error=words), code


def is_network_caller(request):
    return bool(request.environ.get(LAN_MARK)) or request.remote_addr not in LOOPBACK


def decide(request, pairing):
    """None to let the request through, or the refusal to send. Sets CALLER on the way."""
    env = request.environ
    method = request.method
    if not is_network_caller(request):
        # this PC: the rules of 2026-12-19, unchanged
        if not names_this_machine(request.host):
            return _refuse(NOT_OURS)
        if method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
                return _refuse(OWN_WINDOW)
        env[CALLER] = "pc"
        return None

    if not is_home_address(request.remote_addr):
        return _refuse(OUTSIDE)
    if not names_us_on_the_network(request.host):
        return _refuse(NOT_OURS)
    endpoint = request.endpoint
    writes = method not in ("GET", "HEAD", "OPTIONS")
    if writes:
        origin = request.headers.get("Origin")
        if origin is None or urlsplit(origin).netloc.lower() != request.host.lower():
            return _refuse(OWN_PAGE)
    if endpoint in OPEN:
        env[CALLER] = "guest"
        return None
    if pairing.known(request.cookies.get(COOKIE)) is None:
        if method in ("GET", "HEAD") and endpoint in ("index", "studio.studio", "classic"):
            from flask import redirect
            return redirect("/pair")
        return _refuse(PAIR_FIRST)
    if endpoint is None:
        return None                               # Flask answers 404
    if endpoint not in PAIRED:
        return _refuse(AT_THE_PC)
    env[CALLER] = "paired"
    return None


def caller(request):
    return request.environ.get(CALLER)


def trim_settings(payload):
    """GET /api/settings as a paired browser sees it: no paths, no Plex address."""
    s = {k: v for k, v in (payload.get("settings") or {}).items()
         if k not in SETTINGS_KEPT_AT_PC}
    return {"settings": s, "version": payload.get("version"),
            "restart_keys": payload.get("restart_keys", [])}


# ---------------------------------------------------------------- routes

PAIR_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Attune - pair this browser</title>
<style>
 html,body{margin:0;min-height:100%;background:#0e1014;color:#e7e9ee;
   font-family:'Segoe UI',system-ui,sans-serif}
 main{max-width:380px;margin:12vh auto 0;padding:0 22px}
 h1{font-size:30px;font-weight:600;color:#f0a92e;margin:0 0 6px}
 p{color:#a9aebb;line-height:1.45;font-size:15px}
 label{display:block;font-size:13px;color:#a9aebb;margin:18px 0 6px}
 input{width:100%;box-sizing:border-box;padding:12px;border-radius:8px;border:1px solid #2c303a;
   background:#171a20;color:#e7e9ee;font-size:18px}
 #code{font-size:28px;letter-spacing:8px;text-align:center}
 button{margin-top:22px;width:100%;padding:13px;border:0;border-radius:8px;background:#f0a92e;
   color:#14161b;font-size:16px;font-weight:600;cursor:pointer}
 #msg{min-height:22px;margin-top:14px;color:#f0a92e}
</style>
<main>
 <h1>Attune</h1>
 <p>On the PC, open Preferences, then Home network, and press <b>Pair a browser</b>.
 Type the six-digit code it shows here. You only do this once on this browser.</p>
 <form id="f">
  <label for="code">Code from the PC</label>
  <input id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required>
  <label for="name">Name for this browser</label>
  <input id="name" maxlength="60" placeholder="Laptop">
  <button>Pair</button>
  <div id="msg"></div>
 </form>
</main>
<script>
document.getElementById('f').addEventListener('submit', async e => {
  e.preventDefault();
  const msg = document.getElementById('msg');
  msg.textContent = '';
  try {
    const r = await fetch('/api/pair', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({code: document.getElementById('code').value,
                            name: document.getElementById('name').value})});
    const j = await r.json().catch(() => ({}));
    if (r.ok) { location.href = '/studio'; return; }
    msg.textContent = j.error || 'That did not work.';
  } catch (err) { msg.textContent = 'The PC did not answer. Is Attune running there?'; }
});
</script>
</html>"""


def register(app, cfgmod):
    """The pairing routes and the shared Pairing, on the app web/app.py builds."""
    from flask import Response, jsonify, request

    pairing = Pairing(cfgmod.config_dir())
    app.extensions["attune_pairing"] = pairing

    def pair_page():
        r = Response(PAIR_PAGE, mimetype="text/html")
        r.headers["Cache-Control"] = "no-store"
        return r

    def pair():
        if caller(request) != "guest":
            return jsonify(ok=False, error="this is the PC; it needs no pairing"), 400
        # A code and a name are a few bytes; an unpaired caller does not get to make the
        # PC read and parse anything bigger.
        if (request.content_length or 0) > 1024:
            return jsonify(ok=False, error="too much for a pairing code"), 413
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {}
        token = pairing.redeem(body.get("code"), body.get("name"), request.remote_addr)
        if token is None:
            return jsonify(ok=False, error="That code is not right, or it ran out. "
                                           "Make a new one on the PC."), 403
        r = jsonify(ok=True)
        r.set_cookie(COOKIE, token, max_age=COOKIE_SECONDS, httponly=True,
                     samesite="Strict", path="/")
        return r

    def state():
        s = cfgmod.load()
        port = getattr(cfgmod, "LAN_PORT", 8780)
        # The name, and the address Windows routes the home network through. Other private
        # addresses on this PC are usually virtual adapters (Hyper-V, WSL) a laptop
        # cannot reach, so they are not offered.
        names = ([machine_name().upper()] if machine_name() else []) + own_addresses()[:1]
        return jsonify(on=bool(s.get("lan_open")), port=port,
                       door=os.environ.get("ATTUNE_LAN_STATUS", ""),
                       addresses=[f"http://{n}:{port}" for n in names],
                       paired=pairing.listing(), code=pairing.code_state())

    def code():
        c, secs = pairing.new_code()
        return jsonify(ok=True, code=c, seconds_left=secs)

    def forget():
        pid = str((request.get_json(silent=True) or {}).get("id") or "")
        if not pairing.forget(pid):
            return jsonify(ok=False, error="no such browser"), 404
        return jsonify(ok=True)

    app.add_url_rule("/pair", "lan_pair_page", pair_page, methods=["GET"])
    app.add_url_rule("/api/pair", "lan_pair", pair, methods=["POST"])
    app.add_url_rule("/api/lan/state", "lan_state", state, methods=["GET"])
    app.add_url_rule("/api/lan/code", "lan_code", code, methods=["POST"])
    app.add_url_rule("/api/lan/forget", "lan_forget", forget, methods=["POST"])
    return pairing


# ---------------------------------------------------------------- the network door

STARTING = "Attune is starting on the PC. Try again in a moment."
FAILED = "Attune could not start on the PC. Look at the PC to see why."


class NetworkDoor:
    """What the network listener serves: the desktop's boot gate, with every request
    marked as having come in through the network. Until the library is loaded it says
    only that Attune is starting. The gate's own /api/boot answer (version, phase and
    any error, which can name a folder) is for the window on the PC, never the network."""

    def __init__(self, gate):
        self.gate = gate

    def __call__(self, environ, start_response):
        environ[LAN_MARK] = True
        real = getattr(self.gate, "real", None)
        if real is None:
            data = (FAILED if getattr(self.gate, "error", None) else STARTING).encode("utf-8")
            start_response("503 Service Unavailable",
                           [("Content-Type", "text/plain; charset=utf-8"),
                            ("Content-Length", str(len(data))), ("Retry-After", "5"),
                            ("Cache-Control", "no-store")])
            return [data]
        return real(environ, start_response)


def open_door(gate, port):
    """Listen on every address of this PC at `port`. Returns (server, words for
    Preferences). The socket refuses to share its port: http.server asks Windows for
    SO_REUSEADDR, which there lets a second program bind a port already in use, so a
    clash would pass in silence. Exclusive use makes it an error that can be reported."""
    from werkzeug.serving import ThreadedWSGIServer

    class _Exclusive(ThreadedWSGIServer):
        allow_reuse_address = False

        def server_bind(self):
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

    # werkzeug answers a taken port with sys.exit(1), not an error: caught here, or a
    # busy port would close the whole program instead of being reported.
    try:
        srv = _Exclusive("0.0.0.0", port, NetworkDoor(gate))
    except (OSError, SystemExit):
        return None, (f"Port {port} is already taken on this PC (by another program, or "
                      f"held back by Windows), so other computers cannot reach Attune.")
    threading.Thread(target=srv.serve_forever, daemon=True, name="attune-network-door").start()
    return srv, "open"
