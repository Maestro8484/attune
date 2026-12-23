"""Who may do what once Attune is opened to the home network. TODO.md row 86.

Two kinds of caller, decided in one place, `decide()`, which web/app.py runs before
every request:

  * THIS PC. Attune's own window, on 127.0.0.1 and the window's own port. Everything, under
    the Host and Origin rules web/app.py has carried since the stranger-use audit of
    2026-12-19.
  * A computer on the home network. It may use the routes named in HOME below, and
    nothing else. No code, no login: the home network is trusted, the way Ollama and
    Plex's "allowed without auth" networks trust it. Joe 2026-12-20, "Build all three",
    after a first version that asked each browser for a pairing code.

What still holds, and costs the person at the laptop nothing: only home addresses get an
answer, a page from any other site can neither change anything nor be pointed at this PC
by name (the Host and Origin checks), and the Plex key, the settings, the folder browser
and scans stay at the PC.

A request is a network caller when it came in through the network door (NetworkDoor
below marks it) or from any address that is not this machine's loopback, which covers
the developer's `app.py --host 0.0.0.0` road as well. Through the door, even 127.0.0.1 is
not "this PC": the door answers on every address of this machine, port 8780 included.

HOME is a list of route names, not a list of exceptions. A route added later and not
named here is this-PC-only on the day it is added, and tests/test_lan_access.py walks
every route to hold that.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import threading
from urllib.parse import urlsplit

LAN_MARK = "attune.lan"          # set by NetworkDoor on every request it carries
CALLER = "attune.caller"         # set by decide(): "pc" or "home"

HOME_NETS = tuple(ipaddress.ip_network(n) for n in
                  ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
LOOPBACK = ("127.0.0.1", "::1")
NAME_SUFFIXES = ("", ".local", ".lan", ".home", ".localdomain", ".home.arpa")
EASY_NAME = "attune.local"       # the name announced while the door is open; row 96

# The words each refusal carries. The tests recognise the guard's own refusal by them.
OUTSIDE = "only computers on this home network can reach Attune"
NOT_OURS = "that address is not Attune's own"
AT_THE_PC = "only available on the Attune machine itself"
OWN_WINDOW = "only Attune's own window can change things"
OWN_PAGE = "only Attune's own page can change things"
OTHER_SITE = "a page from another web site cannot ask Attune for anything"
GUARD_WORDS = ("home network can reach", "not Attune's own",
               "Attune machine itself", "own window can change", "own page can change",
               "another web site cannot ask")

HOME = frozenset({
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

# Settings a home-network browser never reads: paths and addresses on this PC, the Plex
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
    if h == EASY_NAME:
        return True                 # a .local name only ever resolves inside the house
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


# ---------------------------------------------------------------- the one decision

def _refuse(words, code=403):
    from flask import jsonify
    return jsonify(ok=False, error=words), code


def from_another_site(request):
    """True when the browser itself says this request to /api/ was made by a page from
    another web site. Sec-Fetch-Site is set by the browser on reads as well as writes and a
    page cannot change it, so it closes what Origin leaves open: a GET carries no Origin,
    and a page from anywhere could send one blind (a long rule set held the window for 19
    to 28 seconds, a description search loaded the 501 MB model; ISSUES.md row 172). Our
    own page says same-origin, a typed address says none, and a caller that is not a
    browser sends nothing, so none of them is touched. Browsers send the header only to
    an address they trust, which 127.0.0.1 and localhost are and a plain home-network
    address is not: there the size limit on a rule set (web/app.py) is the bound."""
    return (request.path.startswith("/api/")
            and (request.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site")


def is_network_caller(request):
    return bool(request.environ.get(LAN_MARK)) or request.remote_addr not in LOOPBACK


def decide(request):
    """None to let the request through, or the refusal to send. Sets CALLER on the way."""
    env = request.environ
    method = request.method
    if not is_network_caller(request):
        # this PC: the rules of 2026-12-19, unchanged
        if not names_this_machine(request.host):
            return _refuse(NOT_OURS)
        if from_another_site(request):
            return _refuse(OTHER_SITE)
        if method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
                return _refuse(OWN_WINDOW)
        env[CALLER] = "pc"
        return None

    # A computer on the home network. No code to type: these three checks are what keep a
    # stranger out, and none of them asks anything of the person at the laptop.
    if not is_home_address(request.remote_addr):
        return _refuse(OUTSIDE)
    if not names_us_on_the_network(request.host):
        return _refuse(NOT_OURS)                  # another site's name pointed at this PC
    if from_another_site(request):
        return _refuse(OTHER_SITE)
    if method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin is None or urlsplit(origin).netloc.lower() != request.host.lower():
            return _refuse(OWN_PAGE)              # a page from another site
    endpoint = request.endpoint
    if endpoint is None:
        return None                               # Flask answers 404
    if endpoint not in HOME:
        return _refuse(AT_THE_PC)
    env[CALLER] = "home"
    return None


def caller(request):
    return request.environ.get(CALLER)


def trim_settings(payload):
    """GET /api/settings as a home-network browser sees it: no paths, no Plex address."""
    s = {k: v for k, v in (payload.get("settings") or {}).items()
         if k not in SETTINGS_KEPT_AT_PC}
    return {"settings": s, "version": payload.get("version"),
            "restart_keys": payload.get("restart_keys", [])}


# ---------------------------------------------------------------- routes

def register(app, cfgmod):
    """GET /api/lan/state, for the Home network page in Preferences."""
    from flask import jsonify

    def state():
        s = cfgmod.load()
        port = getattr(cfgmod, "LAN_PORT", 8780)
        # The name, and the address Windows routes the home network through. Other private
        # addresses on this PC are usually virtual adapters (Hyper-V, WSL) a laptop
        # cannot reach, so they are not offered.
        names = ([machine_name().upper()] if machine_name() else []) + own_addresses()[:1]
        if os.environ.get(NAME_ENV):
            names.insert(0, EASY_NAME)             # the easy one first
        return jsonify(on=bool(s.get("lan_open")), port=port,
                       door=os.environ.get("ATTUNE_LAN_STATUS", ""),
                       addresses=[f"http://{n}:{port}" for n in names])

    app.add_url_rule("/api/lan/state", "lan_state", state, methods=["GET"])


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


CLOSED = "closed"
STATUS_ENV = "ATTUNE_LAN_STATUS"     # what Preferences says about the door; same process
NAME_ENV = "ATTUNE_LAN_NAME"         # set while attune.local is announced; same process
NO_NAME_ENV = "ATTUNE_NO_LAN_NAME"   # set to anything: never announce (the tests set it)


class NameAnnouncer:
    """Answers to the name attune.local on the home network while the door is open, so
    the address to type is http://attune.local:8780 and not a PC name or a row of
    numbers. TODO.md row 96, Joe 2026-12-21: "easier to type in lan address ... like esp32
    wifi identifiers". It is the same mechanism his ESP32 boards use, mDNS, through the
    zeroconf library, which answers the name with this PC's home-network address.

    Nothing here can stop the door. With the library missing, no home-network address,
    or the name already taken by another PC running Attune, the name is simply not
    offered and Preferences shows the PC's own name and address as before. Announcing
    takes a second or two (the name is checked for a clash first), so it runs beside the
    Save that opened the door, not inside it."""

    SERVICE = "_http._tcp.local."

    def __init__(self):
        self.zc = None
        self.info = None
        self.wanted = 0              # raised by every start and stop; a late thread checks it
        self.lock = threading.Lock()

    def start(self, port):
        if os.environ.get(NO_NAME_ENV):
            return False
        addrs = own_addresses()[:1]
        if not addrs:
            return False
        try:
            import zeroconf  # noqa: F401
        except Exception:
            return False
        with self.lock:
            self.wanted += 1
            mine = self.wanted
        os.environ[NAME_ENV] = EASY_NAME
        threading.Thread(target=self._announce, args=(port, addrs[0], mine), daemon=True,
                         name="attune-network-name").start()
        return True

    def _announce(self, port, addr, mine):
        zc = info = None
        try:
            from zeroconf import IPVersion, ServiceInfo, Zeroconf
            zc = Zeroconf(interfaces=[addr], ip_version=IPVersion.V4Only)
            info = ServiceInfo(self.SERVICE, "Attune." + self.SERVICE,
                               addresses=[socket.inet_aton(addr)], port=port,
                               server=EASY_NAME + ".", properties={"path": "/"})
            zc.register_service(info)
        except Exception:
            # the name is taken, or the network would not carry it: go without
            self._close(zc, None)
            with self.lock:
                if self.wanted == mine:
                    os.environ.pop(NAME_ENV, None)
            return
        with self.lock:
            if self.wanted == mine:
                self.zc, self.info = zc, info
                return
        self._close(zc, info)        # the door was closed while the name was going out

    @staticmethod
    def _close(zc, info):
        try:
            if zc is not None and info is not None:
                zc.unregister_service(info)
        except Exception:
            pass
        try:
            if zc is not None:
                zc.close()
        except Exception:
            pass

    def stop(self):
        with self.lock:
            self.wanted += 1
            zc, info, self.zc, self.info = self.zc, self.info, None, None
        os.environ.pop(NAME_ENV, None)
        if zc is not None:
            # saying goodbye to the network takes a moment; Save does not wait for it
            threading.Thread(target=self._close, args=(zc, info), daemon=True,
                             name="attune-network-name-off").start()


class DoorKeeper:
    """Opens and closes the network door while Attune runs, so the switch in Preferences
    takes effect the moment it is saved, with no restart. The desktop program makes one
    at start and hands it to the web app (app.extensions["attune_door"]) once the app is
    built; POST /api/settings calls set() when the switch changes."""

    def __init__(self, gate, port):
        self.gate, self.port = gate, port
        self.srv = None
        self.name = NameAnnouncer()
        self.lock = threading.Lock()
        os.environ[STATUS_ENV] = CLOSED
        os.environ.pop(NAME_ENV, None)

    def set(self, on):
        with self.lock:
            if on and self.srv is None:
                self.srv, words = open_door(self.gate, self.port)
                os.environ[STATUS_ENV] = words
                if self.srv is not None:
                    self.name.start(self.port)
            elif not on and self.srv is not None:
                srv, self.srv = self.srv, None
                self.name.stop()
                srv.shutdown()
                srv.server_close()
                os.environ[STATUS_ENV] = CLOSED
            elif not on:
                os.environ[STATUS_ENV] = CLOSED
            return os.environ[STATUS_ENV]
