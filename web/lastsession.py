r"""Where the window was when Attune closed, so the next start opens on the same thing.

The window already wrote down its queue, the song and second it was on, the open mix
and its player switches, through `store` in web/static/studio.js. It wrote them into the
browser's own storage, and the installed program opens on a new address and a clean
browser profile every start, so all of it was gone by the next one (ISSUES.md row 144
moved six layout items to the settings file for the same reason). This module is the
rest: every other `store` item is kept in `session.json` beside the settings file,
handed to the page before its scripts run, and sent back as it changes.

It is a file of its own and not part of settings.json because it changes every second
while a song plays and can hold a long queue. Settings are read and rewritten whole by
Preferences; a file written that often does not belong inside them.

SONG NUMBERS. The window names a song by its place in the loaded library (its pool
index). That place can move between starts: a scan adds songs, a removal takes one
away. So beside the state this keeps the file path of every song the state names, and a
fingerprint of the whole library's order. Same fingerprint at the next start: the state
is handed over untouched. Different: each song is found again by its path and renumbered,
and one that is no longer in the library drops out. If a song cannot be traced at all
(a queue too long to keep paths for), the song-naming items are left out and the window
opens with its switches and layout but no queue. Never a queue of the wrong songs.

Nothing here is required for Attune to work. An unreadable file is an empty one, and a
write that fails is tried again at the next change.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import re
import tempfile
import threading
import time

FILE = "session.json"
VERSION = 1
MAX_BYTES = 4_000_000          # the whole kept state, as JSON
MAX_PATHS = 5000               # songs it will keep a path for (a queue is rarely over 200)
WRITE_EVERY = 5.0              # seconds between writes to disk while changes keep coming
KEY_OK = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")

# The six layout items live in the settings file (config.LAYOUT_KEYS) and the window
# does not send them here. The items below name songs by pool index and are renumbered
# when the library moved.
MIX_LISTS = ("seeds", "seedTail", "mix", "outside", "ban", "liked", "disliked")
SONG_KEYS = ("queue", "qpos", "seekTrack", "seekTime", "lastMix")


def _is_index(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def refs(state):
    """Every pool index the state names."""
    found = []
    q = state.get("queue")
    if isinstance(q, list):
        found.extend(q)
    found.append(state.get("seekTrack"))
    lm = state.get("lastMix")
    if isinstance(lm, dict):
        found.append(lm.get("seed"))
        for k in MIX_LISTS:
            if isinstance(lm.get(k), list):
                found.extend(lm[k])
        if isinstance(lm.get("banLabel"), dict):
            for k in lm["banLabel"]:
                if _is_number_key(k):
                    found.append(int(k))
    # a hand-edited file or a bad sender can put anything in those places
    return {i for i in found if _is_index(i)}


def _is_number_key(k):
    """A song number written as a key: plain digits only. str.isdigit() also says yes to a
    superscript two, which int() refuses; one such key stopped every later save."""
    return isinstance(k, str) and k.isascii() and k.isdigit()


def remap(state, new_of):
    """The state with every pool index replaced through new_of (old -> new). A song
    missing from new_of is dropped. Returns a new dict; the given one is not changed."""
    s = dict(state)
    have = lambda i: _is_index(i) and i in new_of          # noqa: E731
    q = s.get("queue")
    if isinstance(q, list):
        pos = s.get("qpos")
        kept_before = 0          # songs still here ahead of the one that was playing
        new_q = []
        for n, i in enumerate(q):
            if have(i):
                if isinstance(pos, int) and n < pos:
                    kept_before += 1
                new_q.append(new_of[i])
        s["queue"] = new_q
        if isinstance(pos, int) and not isinstance(pos, bool) and 0 <= pos < len(q):
            # the same song if it is still here, otherwise the next one that is
            s["qpos"] = min(kept_before, len(new_q) - 1)
        else:
            s["qpos"] = -1
    st = s.get("seekTrack")
    if have(st):
        s["seekTrack"] = new_of[st]
    elif "seekTrack" in s:
        s.pop("seekTrack", None)
        s.pop("seekTime", None)
    lm = s.get("lastMix")
    if isinstance(lm, dict):
        if not have(lm.get("seed")):
            s["lastMix"] = None
        else:
            m = dict(lm)
            m["seed"] = new_of[lm["seed"]]
            for k in MIX_LISTS:
                if isinstance(lm.get(k), list):
                    m[k] = [new_of[i] for i in lm[k] if have(i)]
            if isinstance(lm.get("banLabel"), dict):
                m["banLabel"] = {str(new_of[int(k)]): v for k, v in lm["banLabel"].items()
                                 if _is_number_key(k) and int(k) in new_of}
            # the engine's account of the run names songs by their old numbers
            m["trace"] = None
            m["stop"] = None
            s["lastMix"] = m
    return s


class LastSession:
    """The kept state, in memory, written to disk a few seconds behind.

    paths_fn() returns the loaded library's file paths in pool order (a list). It is
    called at each read and write, so a library reloaded while Attune is open is seen.
    """

    def __init__(self, folder, paths_fn, write_every=WRITE_EVERY):
        self.path = os.path.join(folder, FILE)
        self._paths_fn = paths_fn
        self._every = write_every
        self._lock = threading.RLock()
        self._wlock = threading.Lock()           # one write to disk at a time, in order
        self._timer = None
        self._dirty = False
        self._wrote_at = 0.0
        self._sig_cache = (None, None, None)     # (id of the list, its length, fingerprint)
        self.state, self.sig, self.paths = {}, None, {}
        self._read()

    # ---- the library's order, as one short string
    def _pool(self):
        try:
            p = self._paths_fn()
        except Exception:                                    # noqa: BLE001
            return []
        return p if isinstance(p, list) else list(p or [])

    def _signature(self, pool):
        key = (id(pool), len(pool))
        if self._sig_cache[:2] != key:
            h = hashlib.sha1("\n".join(pool).encode("utf-8", "surrogatepass")).hexdigest()
            self._sig_cache = (key[0], key[1], h)
        return self._sig_cache[2]

    # ---- disk
    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(d, dict) or not isinstance(d.get("state"), dict):
            return
        self.state = {k: v for k, v in d["state"].items()
                      if isinstance(k, str) and KEY_OK.match(k)}
        self.sig = d.get("library") if isinstance(d.get("library"), str) else None
        p = d.get("paths")
        self.paths = ({k: v for k, v in p.items() if isinstance(v, str)}
                      if isinstance(p, dict) else {})

    def _write(self):
        # The timer and the close can both arrive here. Taken one at a time, each writes
        # the state as it is when its turn comes, so the newer one is never overwritten.
        with self._wlock:
            with self._lock:
                if not self._dirty:
                    return
                body = json.dumps({"version": VERSION, "library": self.sig,
                                   "paths": self.paths, "state": self.state})
                self._dirty = False
                self._wrote_at = time.monotonic()
            d = os.path.dirname(self.path)
            tmp = None
            try:
                os.makedirs(d, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(body)
                os.replace(tmp, self.path)
                tmp = None
            except OSError:
                with self._lock:
                    self._dirty = True              # tried again at the next change
            finally:
                if tmp and os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

    def _schedule(self):
        """Write now if the last write is old enough, otherwise once it is."""
        with self._lock:
            self._dirty = True
            if self._timer is not None:
                return
            wait = self._every - (time.monotonic() - self._wrote_at)
            if wait <= 0:
                wait = 0.05
            t = threading.Timer(wait, self._timed)
            t.daemon = True
            self._timer = t
            t.start()

    def _timed(self):
        with self._lock:
            self._timer = None
        self._write()

    def flush(self):
        """Write what is waiting. Called as the window closes and as the program ends."""
        with self._lock:
            t, self._timer = self._timer, None
        if t is not None:
            t.cancel()
        self._write()

    # ---- song numbers follow the library
    def _settle(self):
        """Bring the kept state onto the library that is loaded now: after it, self.state
        names songs by today's numbers and self.sig says so. With no library loaded
        (empty, or it could not be asked) nothing is touched and this returns False: an
        empty library must never read as "every song is gone"."""
        pool = self._pool()
        if not pool:
            return False
        cur = self._signature(pool)
        if self.sig == cur:
            return True
        need = refs(self.state)
        if all(str(i) in self.paths for i in need):
            where = {p: i for i, p in enumerate(pool)}
            new_of = {i: where[self.paths[str(i)]] for i in need
                      if self.paths[str(i)] in where}
            self.state = remap(self.state, new_of)
        else:
            for k in SONG_KEYS:
                self.state.pop(k, None)
        self._stamp(pool, cur)
        self._schedule()
        return True

    def _stamp(self, pool, cur):
        need = refs(self.state)
        self.sig = cur
        if len(need) <= MAX_PATHS:
            self.paths = {str(i): pool[i] for i in need if i < len(pool)}
        else:
            self.paths = {}

    # ---- what the routes call
    def library(self):
        """The loaded library's fingerprint, which the page sends back with each change
        so numbers from before a reload are told apart from numbers after it."""
        pool = self._pool()
        return self._signature(pool) if pool else ""

    def for_window(self):
        """The state to hand the page at start."""
        with self._lock:
            if self._settle():
                return dict(self.state)
            return {k: v for k, v in self.state.items() if k not in SONG_KEYS}

    def put(self, patch, library=None):
        """Lay a change over the kept state. A value of None takes the item away.
        Returns None when taken, or a sentence saying why it was not.

        `library` is the fingerprint the page was given at its start. The page does not
        renumber its queue when the library is reloaded under it, so after a reload its
        song items carry the old numbers; those are left out here and the kept ones,
        already moved to the new numbers, stand. Its other items are taken as usual."""
        if not isinstance(patch, dict) or not patch:
            return "expected the changed items"
        bad = [k for k in patch if not (isinstance(k, str) and KEY_OK.match(k))]
        if bad:
            return "not a window item: " + ", ".join(map(str, bad[:5]))
        with self._lock:
            settled = self._settle()
            stale = library is not None and library != self.sig
            if not settled or stale:
                patch = {k: v for k, v in patch.items() if k not in SONG_KEYS}
                if not patch:
                    return None
            new = dict(self.state)
            for k, v in patch.items():
                if v is None:
                    new.pop(k, None)
                else:
                    new[k] = v
            try:
                size = len(json.dumps(new))
            except (TypeError, ValueError):
                return "not something that can be kept"
            if size > MAX_BYTES:
                return "too much to keep"
            self.state = new
            if settled:
                pool = self._pool()
                if pool:
                    self._stamp(pool, self._signature(pool))
            self._schedule()
        return None


def register(app, folder, paths_fn, caller_is_pc):
    """POST /api/session, this machine only. The read side is part of
    /api/window-layout (web/app.py), which the page loads before its own scripts.
    Returns the LastSession so that route can ask it for the state."""
    from flask import jsonify, request

    kept = LastSession(folder, paths_fn)
    app.extensions["attune_session"] = kept
    atexit.register(kept.flush)

    @app.post("/api/session")
    def session_put():
        # The PC's own window only. A browser on the home network keeps its own state in
        # its own storage, which lasts there, and must not move the PC window's.
        if not caller_is_pc(request):
            return jsonify(ok=False, error="kept on the Attune machine itself"), 403
        body = request.get_json(silent=True)
        lib_sig = body.get("lib") if isinstance(body, dict) else None
        why = kept.put(body.get("set") if isinstance(body, dict) else None,
                       lib_sig if isinstance(lib_sig, str) else None)
        if why:
            return jsonify(ok=False, error=why), 400
        return jsonify(ok=True)

    return kept
