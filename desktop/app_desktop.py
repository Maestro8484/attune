"""Attune desktop — a native window wrapping Attune Studio (no browser tab).

Run in place:
    python attune/desktop/app_desktop.py
Build a one-click .exe:
    python attune/desktop/build.py         (writes dist/Attune/Attune.exe)

Self-contained by design. The bundled app needs NO external service to run:
  * Engine: it probes for a live MusicIP Mixer on localhost:10002 and uses it if present,
    otherwise it falls back to the built-in V2 engine (CLAP/librosa vectors already stored
    in mixer.db — no torch, no librosa, no network). So it always starts and always mixes.
  * Library DB (mixer.db): the path saved in settings.json, else ATTUNE_DB, else next to
    the program, else by walking up the repo tree. If none of those finds one — the first
    run on a machine that has never had Attune — an empty library is created in the user's
    own data folder and the first-run wizard in the window fills it. A missing library is
    a starting point, not an error.
  * Playlist folder: ATTUNE_PLAYLIST_DIR, or a "Playlists" folder next to the program.
  * Analyzing new music: the packaged app carries its own analyzer program in an
    analyzer\\ subfolder beside this exe (web/scanjob.py launches it), so scanning works
    with no Python and no second environment to install.

What it CANNOT do standalone (stated honestly, not hidden):
  * bundle or launch MusicIP Mixer itself — it is closed third-party software.
  * analyze anything in THIS process: the GUI bundle deliberately ships without
    librosa/onnxruntime/the CLAP encoder, which is why the analyzer is a separate
    program. A source run analyzes in-process instead (see _run_worker).
  * play audio whose files aren't present at their stored paths (the music itself is not
    bundled; the app streams it live from disk).
"""
import importlib.util
import os
import sys
import threading
import time
import urllib.request

from werkzeug.serving import make_server

# app.py loads hybrid.py / engine.py / musicip_engine.py / export.py / studio.py by file
# path (importlib), so PyInstaller's static analysis can't see their imports — pull the
# heavy runtime deps in here explicitly so they get bundled.
import json          # noqa: F401
import sqlite3       # noqa: F401
import flask         # noqa: F401
import numpy         # noqa: F401
import mutagen       # noqa: F401
import requests      # noqa: F401  (MusicIP adapter + Plex export)
import webview

import onecopy       # one window per settings folder
import worker_entry  # shared with analyzer_main.py (AttuneAnalyzer.exe)


def _base_dir():
    """Root of the bundled 'attune' tree (frozen) or the real attune/ dir (source)."""
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "attune")
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _app_version():
    """Which version of Attune this is, from the VERSION file at the root of the attune
    tree (bundled by desktop/build.py). Same file and same answer as web/app.py's
    app_version(); read here too because /api/boot answers before that module loads."""
    try:
        with open(os.path.join(_base_dir(), "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"


def _home_dir():
    """Folder the program lives in (next to the .exe when frozen)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.getcwd()


def _walk_up_for(start, rel, levels=8):
    d = start
    for _ in range(levels):
        cand = os.path.join(d, rel)
        if os.path.exists(cand):
            return os.path.abspath(cand)
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def _find_db():
    home = _home_dir()
    for c in (os.environ.get("ATTUNE_DB"),
              os.path.join(home, "mixer.db"),
              os.path.join(home, "data", "mixer.db")):
        if c and os.path.exists(c):
            return os.path.abspath(c)
    for start in (home, os.path.dirname(os.path.abspath(__file__))):
        hit = _walk_up_for(start, os.path.join("mixer-ng", "data", "mixer.db"))
        if hit:
            return hit
    return None


## ---- WebView2, the one Windows component the window cannot do without ---------------
# pywebview draws the window with Microsoft's WebView2 runtime. When that runtime is
# absent it falls back, silently, to the legacy Windows browser control, which renders
# the boot page's static text and cannot run the script that polls readiness: the window
# opens, says "Starting..." and never says anything else, on top of a server that is
# completely healthy. Observed 2026-09-21 in Windows Sandbox (Windows 11 Enterprise
# 26100 with no WebView2), ISSUES.md row 5. So the runtime is checked HERE, before any
# window exists, and its absence is said in one plain sentence with the place to get it.
# The registry locations are the ones Microsoft documents for detecting the Evergreen
# runtime: the machine-wide client key (under WOW6432Node on 64-bit Windows) and the
# per-user one. ATTUNE_IGNORE_WEBVIEW2=1 skips the check, for someone running a
# fixed-version runtime that registers nowhere.
_WEBVIEW2_CLIENT_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_SEP = chr(92)                     # one backslash, spelled out so no reader has to count
_WEBVIEW2_KEYS = (
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients" + _SEP + _WEBVIEW2_CLIENT_ID),
    ("HKEY_LOCAL_MACHINE", r"SOFTWARE\Microsoft\EdgeUpdate\Clients" + _SEP + _WEBVIEW2_CLIENT_ID),
    ("HKEY_CURRENT_USER",  r"Software\Microsoft\EdgeUpdate\Clients" + _SEP + _WEBVIEW2_CLIENT_ID),
)
WEBVIEW2_DOWNLOAD = "https://developer.microsoft.com/microsoft-edge/webview2/"


def _webview2_present():
    if os.name != "nt" or os.environ.get("ATTUNE_IGNORE_WEBVIEW2") == "1":
        return True
    import winreg
    for root_name, path in _WEBVIEW2_KEYS:
        try:
            with winreg.OpenKey(getattr(winreg, root_name), path) as k:
                pv, _kind = winreg.QueryValueEx(k, "pv")
        except OSError:
            continue
        if pv and str(pv).strip() not in ("", "0.0.0.0"):
            return True
    return False


## ---- a zip that Windows marked as downloaded ------------------------------------------
# A zip downloaded with a browser carries a mark (the Zone.Identifier stream), Explorer's
# own unzip copies that mark onto every file, and .NET then refuses to load the marked
# Python.Runtime.dll: Attune never opened, and all the person saw was a box titled
# "Unhandled exception in script" with a Python traceback (seen 2026-12-23 in a clean
# Windows Sandbox, on the portable zip of 0.3.0). The installer's files are never marked.
# Attune does not take the mark off itself: a program that strips that mark from its own
# files is doing what Windows put the mark there to stop. It says what to do instead.

def _runtime_dll():
    return os.path.join(getattr(sys, "_MEIPASS", ""), "pythonnet", "runtime", "Python.Runtime.dll")


def _marked_as_downloaded(path=None):
    """True when Windows has marked this file as coming from the internet or a restricted
    site (zone 3 or 4). False for an unmarked file, a missing one, or a disk that keeps no
    such marks."""
    if os.name != "nt" or os.environ.get("ATTUNE_IGNORE_DOWNLOAD_MARK") == "1":
        return False
    if path is None:
        if not getattr(sys, "frozen", False):
            return False
        path = _runtime_dll()
    try:
        with open(path + ":Zone.Identifier", "r", encoding="utf-8", errors="replace") as f:
            mark = f.read(2000)
    except OSError:
        return False
    for line in mark.splitlines():
        name, _eq, value = line.partition("=")
        if name.strip().lower() == "zoneid" and value.strip().isascii() and value.strip().isdigit():
            return int(value.strip()) >= 3
    return False


def _say_marked_as_downloaded():
    text = ("Windows has marked Attune's files as downloaded from the internet, and it "
            "will not let the window start while they are marked. This happens when the "
            "zip is unzipped with Windows itself.\n\n"
            "To fix it: delete this unzipped folder. Right-click the zip you downloaded, "
            "choose Properties, tick Unblock at the bottom, and press OK. Then unzip it "
            "again and start Attune.\n\n"
            "The installer (AttuneSetup) does not have this step.")
    print("Attune desktop - the unzipped files carry Windows' downloaded mark; "
          "unblock the zip and unzip it again")
    try:
        import ctypes
        MB_OK, MB_ICONWARNING, MB_SETFOREGROUND = 0x0, 0x30, 0x10000
        ctypes.windll.user32.MessageBoxW(
            0, text, "Attune's files need unblocking", MB_OK | MB_ICONWARNING | MB_SETFOREGROUND)
    except Exception:              # no user32 for some reason: the print above stands
        pass


def _say_webview2_missing():
    text = ("Attune needs a Windows component that is not installed on this computer: "
            "Microsoft Edge WebView2 Runtime. It draws Attune's window.\n\n"
            "It is free, it comes from Microsoft, and it is already part of Windows 11 "
            "and most up-to-date Windows 10 machines.\n\n"
            "Get the \"Evergreen\" runtime here, install it, then start Attune again:\n"
            + WEBVIEW2_DOWNLOAD)
    print("Attune desktop — WebView2 runtime not found; " + WEBVIEW2_DOWNLOAD)
    try:
        import ctypes
        MB_OK, MB_ICONWARNING, MB_SETFOREGROUND = 0x0, 0x30, 0x10000
        ctypes.windll.user32.MessageBoxW(
            0, text, "Attune needs one Windows component", MB_OK | MB_ICONWARNING | MB_SETFOREGROUND)
    except Exception:              # no user32 for some reason: the print above stands
        pass


def _find_playlists():
    home = _home_dir()
    for c in (os.environ.get("ATTUNE_PLAYLIST_DIR"),
              os.path.join(home, "Playlists")):
        if c and os.path.isdir(c):
            return os.path.abspath(c)
    return None


## ---- window geometry (crash/restart safety, slice 1) ------------------------------
# The existing solution is src/config.py's settings.json -- the ONE settings store
# already shared by the desktop app, the LAN server, and the analyzer (see
# _load_config below) -- and this reuses it rather than inventing a second store.
# It is NOT the browser's localStorage `store` that player.js/studio.js use for
# in-page UI state: window geometry is native OS window chrome, set before the page
# exists and read after the window (and its JS) is gone, so it has to be saved from
# Python. config.py's own docstring already carves out desktop-only settings (the
# "theme" key is the precedent) as fair game for this file.

_DEFAULT_GEOMETRY = (None, None, 1360, 880)   # x, y, width, height -- pywebview's own
                                               # OS-placed default; same size main()
                                               # used before this feature existed.
_MIN_W, _MIN_H = 900, 620                      # matches webview.create_window's min_size


def _load_window_geometry(settings):
    """Turn settings['window_geometry'] into (x, y, width, height) for
    webview.create_window, or the built-in default if it is missing, malformed, or
    would open off every attached screen (monitor unplugged, resolution shrank, or a
    stale (-32000, -32000) minimized-to-taskbar position). Pure w.r.t. any live
    window -- callable and testable without ever opening one; only reads
    webview.screens, which pywebview answers without a window existing.
    """
    geo = settings.get("window_geometry") if isinstance(settings, dict) else None
    if not isinstance(geo, dict):
        return _DEFAULT_GEOMETRY
    try:
        x, y, w, h = geo["x"], geo["y"], geo["width"], geo["height"]
    except (KeyError, TypeError):
        return _DEFAULT_GEOMETRY
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y, w, h)):
        return _DEFAULT_GEOMETRY
    w = max(_MIN_W, min(w, 8000))
    h = max(_MIN_H, min(h, 8000))
    try:
        screens = webview.screens
    except Exception:
        screens = []
    # "On screen" = the saved rect overlaps at least one attached monitor's bounds, so
    # the title bar is always somewhere grabbable. Off every screen -> fall back rather
    # than opening invisibly.
    on_screen = any(x < s.x + s.width and x + w > s.x and
                     y < s.y + s.height and y + h > s.y
                     for s in screens)
    if not on_screen:
        print(f"  window_geometry {geo} is off every attached screen -- using defaults")
        return _DEFAULT_GEOMETRY
    return x, y, w, h


def _current_geometry(window):
    """The live OS window rect, in the same shape saved to settings.json."""
    return {"x": window.x, "y": window.y, "width": window.width, "height": window.height}


def _bind_geometry_persistence(window, cfg):
    """Save geometry on resize/move (throttled) and once more, unconditionally, on
    close -- crash/restart slice 1's "persist on close/resize".

    pywebview 6.2.1's Window exposes events.resized / events.moved / events.closing
    (webview/event.py, webview/window.py) -- this uses that surface directly rather
    than polling. events.closing is built with should_lock=True, so its handlers run
    SYNCHRONOUSLY on the thread that is already closing the window (a final geometry
    read is guaranteed to land before the window is gone); events.resized/moved are
    NOT should_lock, so pywebview dispatches each firing on its own new thread --
    WinForms fires Resize repeatedly through a drag, so multiple handler threads can
    be in flight concurrently. A lock plus a minimum interval keeps that from turning
    into a write per pixel of drag; a failed save is swallowed so it can never block
    the window from closing.
    """
    lock = threading.Lock()
    state = {"last": 0.0}
    min_interval = 0.8

    def _save(force=False):
        with lock:
            now = time.monotonic()
            if not force and now - state["last"] < min_interval:
                return
            state["last"] = now
        try:
            cfg.update({"window_geometry": _current_geometry(window)})
        except Exception as e:
            print(f"  window geometry save failed: {e}")

    window.events.resized += lambda *_a: _save()
    window.events.moved += lambda *_a: _save()
    window.events.closing += lambda *_a: _save(force=True)


def _port_open(host, port, timeout=0.25):
    """Cheap 'is anything listening' pre-check.

    MEASURED (2026-07-22, this machine): with MusicIP not running, port 10002 does
    not REFUSE the connection -- the SYN is silently dropped -- so every connect
    burns its full timeout. urllib against "localhost" then does it twice (::1 and
    127.0.0.1), which cost 4.13s on EVERY launch, probing for software that wasn't
    running. A short-timeout socket probe bounds that to <=2*timeout; a MusicIP that
    IS running answers a loopback connect in single-digit ms, so 0.25s is generous.
    """
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _musicip_alive(url="http://localhost:10002", timeout=2.0):
    """True only if a live MusicIP Mixer answers. Fast-fails when nothing listens."""
    from urllib.parse import urlsplit
    u = urlsplit(url if "//" in url else "//" + url, scheme="http")
    host, port = u.hostname or "127.0.0.1", u.port or 10002
    if not _port_open(host, port):
        return False
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/version", timeout=timeout) as r:
            return b"MusicIP" in r.read(64)
    except Exception:
        return False


def _load_create_app(base):
    path = os.path.join(base, "web", "app.py")
    spec = importlib.util.spec_from_file_location("attune_web_app", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.create_app


def _load_config(base):
    """config.py is the one settings store shared with the web app + analyzer."""
    path = os.path.join(base, "src", "config.py")
    spec = importlib.util.spec_from_file_location("attune_config", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_lanaccess(base):
    """web/lanaccess.py: the home-network door and who may use it (TODO.md row 86)."""
    path = os.path.join(base, "web", "lanaccess.py")
    spec = importlib.util.spec_from_file_location("attune_lanaccess_door", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _open_network_door(gate, settings, cfg):
    """The keeper of the home-network door (web/lanaccess.py DoorKeeper). With "Let other
    computers on my home network open Attune" on, it listens on every address of this PC
    at the fixed port as well, through the same boot gate and so the same library in
    memory; Preferences can open or close it later without a restart. What Preferences
    says about it goes in ATTUNE_LAN_STATUS, which the web app reads. Off (the default),
    nothing listens beyond 127.0.0.1. Returns the keeper, or None if it could not be made."""
    port = getattr(cfg, "LAN_PORT", 8780)
    try:
        keeper = _load_lanaccess(_base_dir()).DoorKeeper(gate, port)
    except Exception as e:                  # the window must open whatever happens here
        os.environ["ATTUNE_LAN_STATUS"] = f"The home-network door could not open: {e}"
        return None
    if settings.get("lan_open") is True:    # only a real "on", never a stray value
        try:
            words = keeper.set(True)
        except Exception as e:
            words = f"The home-network door could not open: {e}"
            os.environ["ATTUNE_LAN_STATUS"] = words
        print(f"  home network: {words} (port {port})")
    return keeper


_SPLASH_HTML = """<!doctype html><meta charset="utf-8"><title>Attune</title>
<style>
 html,body{margin:0;height:100%;background:#0e1014;color:#e7e9ee;
   font-family:'Segoe UI',system-ui,sans-serif;overflow:hidden}
 .w{height:100%;display:flex;flex-direction:column;align-items:center;
   justify-content:center;gap:18px}
 .logo{font-size:34px;font-weight:600;color:#f0a92e;letter-spacing:.5px}
 .bar{width:260px;height:3px;background:#23262e;border-radius:2px;overflow:hidden}
 .bar i{display:block;height:100%;width:40%;background:#f0a92e;border-radius:2px;
   animation:slide 1.1s ease-in-out infinite}
 @keyframes slide{0%{transform:translateX(-110%)}100%{transform:translateX(360%)}}
 .msg{font-size:13px;color:#8b93a3;min-height:18px}
 .err{color:#ff6b6b;max-width:520px;text-align:center;line-height:1.6;font-size:14px}
</style>
<div class="w">
  <div class="logo">&#9670; Attune</div>
  <div class="bar"><i></i></div>
  <div class="msg" id="m">Starting&hellip;</div>
</div>
<script>
(async function(){
  const m = document.getElementById('m');
  for(;;){
    try{
      const r = await fetch('/api/boot', {cache:'no-store'});
      const j = await r.json();
      if(j.error){
        document.querySelector('.bar').style.display='none';
        m.className='err'; m.textContent = j.error; return;
      }
      m.textContent = j.phase || 'Loading\\u2026';
      if(j.ready){ location.replace('/studio'); return; }
    }catch(e){ /* server not up yet */ }
    await new Promise(r=>setTimeout(r,150));
  }
})();
</script>
"""


class _BootGate:
    """WSGI gate so the WINDOW can open before the library is loaded.

    Prior art, not invention: this is werkzeug's DispatcherMiddleware shape (a WSGI
    callable that delegates to another app) plus a readiness endpoint -- the same
    pattern the web launcher already uses when it polls /api/lib/stats before opening
    a browser. Until the real Flask app exists, every request gets the splash and
    /api/boot reports progress; afterwards every request is delegated unchanged, so
    the app's own routes are untouched.

    Why it matters: the old code called create_app() BEFORE create_window(), so the
    user saw nothing at all until the whole library was in memory -- the single
    biggest reason Attune did not feel like a normal desktop app.
    """

    def __init__(self):
        self.real = None
        self.phase = "Starting…"
        self.error = None

    def _text(self, start_response, body, ctype, status="200 OK"):
        data = body.encode("utf-8")
        start_response(status, [("Content-Type", ctype),
                                ("Content-Length", str(len(data))),
                                ("Cache-Control", "no-store")])
        return [data]

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path == "/api/boot":
            # Only under this machine's own name: a page that had another site's name
            # pointed at this PC could read the version and the start-up error here, while
            # the app behind the gate refused it everything else (seen 2026-12-23).
            host = (environ.get("HTTP_HOST") or "").strip().lower()
            name = host.rsplit(":", 1)[0].strip("[]") if not host.endswith("]") else host.strip("[]")
            if name not in ("", "127.0.0.1", "localhost", "::1"):
                return self._text(start_response, json.dumps(
                    {"ok": False, "error": "that address is not Attune's own"}),
                    "application/json", status="403 FORBIDDEN")
            payload = {"ready": self.real is not None,
                       "phase": self.phase, "error": self.error,
                       "version": _app_version()}
            return self._text(start_response, json.dumps(payload), "application/json")
        if self.real is not None:
            return self.real(environ, start_response)
        return self._text(start_response, _SPLASH_HTML, "text/html; charset=utf-8")


# _message_html() and _fail() used to live here to paint one dead end: "No music
# database found". That dead end is gone (see main()), it was the only caller either
# function ever had, and replacing the whole app with a paragraph is not something
# Attune should be able to do any more. Removed rather than left sitting here waiting
# to be reused for something they were never written for.


def _run_worker():
    """Re-enter this exe as a headless analyzer worker.

    Invoked as: Attune.exe --attune-worker <tool> <tool argv...>
    tool is one of "scan" / "embed_onnx" — the module under attune/src whose main()
    we call. This is the DEV path (a source run has the whole analyzer stack
    importable); the FROZEN GUI bundle deliberately ships without librosa/
    onnxruntime/the CLAP model, so there the analyzer is its own program,
    analyzer\\AttuneAnalyzer.exe, and web/scanjob.py launches that instead. The
    contract is unchanged for callers — same tool names, same argv tail — and the
    dispatch body itself is shared with the analyzer exe (worker_entry.run), so
    the two cannot drift. An analyzer import that fails inside the lean bundle
    exits 2 with an honest message rather than a bare traceback.
    """
    worker_entry.run(sys.argv[2], sys.argv[3:], _base_dir(),
                     os.path.join(os.path.dirname(os.path.abspath(__file__)), "ffbin"))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--attune-worker":
        _run_worker()
        return

    cfg = _load_config(_base_dir())
    # One Attune per settings folder: a second copy asks the first to come forward and
    # closes, before it reads or writes anything (desktop/onecopy.py says why).
    held = onecopy.first_copy(cfg.config_dir())
    if held is None:
        print("Attune is already open; its window has been asked to come forward")
        return
    settings = cfg.load()

    # DB: settings.json first (the one source of truth), then ATTUNE_DB, then the legacy
    # walk-up discovery. Whatever we discover, write it back so the next launch is instant.
    db = cfg.effective(None, "ATTUNE_DB", "db_path", settings) or _find_db()
    if not db:
        # FIRST RUN on a machine that has never seen Attune. Having no library yet is a
        # normal state, not a failure: the window is the place a person sets one up. This
        # used to open a dead message window telling them to "open Preferences" inside an
        # app that had not started, which is where every stranger's first run ended.
        # Now we name a library in their own user data folder and carry straight on to
        # the ordinary boot. web/app.py's _ensure_db creates the file itself from
        # src/db.py's schema, and the first-run wizard inside the window fills it.
        #
        # The user data folder, not next to the .exe: the program folder is replaced on
        # upgrade and deleted on uninstall, while the installer already promises to leave
        # the data folder alone (desktop/installer/attune.iss, closing comment).
        db = os.path.join(cfg.config_dir(), "mixer.db")
        print(f"Attune desktop — first run, new library will be created at {db}")
    if db and settings.get("db_path") != db:
        try:
            cfg.update({"db_path": db})
        except OSError:
            pass

    want_engine = cfg.effective(None, "ATTUNE_ENGINE", "engine", settings) or "auto"
    playlists = cfg.effective(None, "ATTUNE_PLAYLIST_DIR", "playlist_dir", settings) \
        or _find_playlists()
    mip_url = cfg.effective(None, "ATTUNE_MUSICIP_URL", "musicip_url", settings) \
        or "http://localhost:10002"
    print(f"Attune desktop — db={db}")
    print(f"  playlists={playlists or '(none configured)'}")

    # Before a window exists: without WebView2 the window would open and say "Starting..."
    # forever (see _webview2_present). One sentence and out beats a dead window.
    if not _webview2_present():
        _say_webview2_missing()
        return
    if _marked_as_downloaded():
        _say_marked_as_downloaded()
        return

    # ---- window first, library second -------------------------------------------------
    # Serve a boot gate immediately on a free loopback port, open the window against it,
    # and do ALL slow work (MusicIP probe, engine load) on a worker thread. The user sees
    # Attune within a second instead of staring at nothing until the library is in memory.
    gate = _BootGate()
    srv = make_server("127.0.0.1", 0, gate, threaded=True)
    port = srv.server_port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    door = _open_network_door(gate, settings, cfg)

    def _load():
        try:
            # Engine: 'auto' (default) probes MusicIP and falls back to V2; an explicit
            # 'musicip'/'v2' is honoured as-is. Deliberately NOT on the window's critical
            # path -- see _port_open: a dropped-SYN probe used to cost 4.13s per launch.
            if want_engine == "auto":
                gate.phase = "Looking for MusicIP…"
                engine = "musicip" if _musicip_alive(mip_url) else "v2"
                print(f"  engine=auto -> {engine}")
            else:
                engine = want_engine
            gate.phase = "Loading your library…"
            create_app = _load_create_app(_base_dir())
            try:
                app = create_app(db, engine_name=engine, musicip_url=mip_url,
                                 playlist_dir=playlists)
            except SystemExit as e:
                # If MusicIP vanished between the probe and load, or the DB is unusable,
                # try one clean fall back to V2 before giving up.
                if engine == "musicip":
                    app = create_app(db, engine_name="v2", playlist_dir=playlists)
                else:
                    raise
            if door is not None:
                app.extensions["attune_door"] = door   # Preferences opens and closes it
            # File, Exit in the menu bar closes the window the way its X does
            app.extensions["attune_close"] = lambda: window.destroy()
            # As the window closes, write down where it was (web/lastsession.py) before
            # the program goes. The closing event runs its handlers to the end first.
            kept = app.extensions.get("attune_session")
            if kept is not None:
                window.events.closing += lambda *_a: kept.flush()
            gate.real = app                     # publish last: readiness flips atomically
            gate.phase = "Ready"
        except SystemExit as e:
            # A SystemExit out of create_app is a REFUSAL we wrote on purpose (see
            # _ensure_db in web/app.py): the library is on a drive that is not plugged
            # in, or the file is not a library at all. It already says what happened and
            # what to do, so it is shown as written. Wrapping it in "Couldn't start the
            # engine" made a plain sentence about a missing drive read like a crash.
            # (Cold Fable audit, 2026-09-20.)
            gate.error = str(e)
        except BaseException as e:              # anything genuinely unexpected
            gate.error = f"Couldn't start the engine: {e}"

    win_x, win_y, win_w, win_h = _load_window_geometry(settings)
    window = webview.create_window("Attune Studio", f"http://127.0.0.1:{port}/",
                          width=win_w, height=win_h, x=win_x, y=win_y,
                          min_size=(_MIN_W, _MIN_H))
    _bind_geometry_persistence(window, cfg)
    onecopy.answer(held)      # from here a second copy's ring brings this window forward
    # webview.start(func) runs func on a worker thread only AFTER the GUI is up --
    # pywebview's own documented idiom. Starting the loader any earlier makes it
    # contend for the GIL with window creation and delays the very thing we want
    # on screen first (measured: ~4s later when loaded before create_window).
    webview.start(_load)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
