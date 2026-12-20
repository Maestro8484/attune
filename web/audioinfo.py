r"""Attune audio-file detail -- real bitrate, sample rate, channels, codec.

WHY THIS EXISTS AT ALL: `tracks` stores path/artist/album/title/genre/year/seconds/
bytes/mtime and nothing about the encoding. Windows Explorer and MusicBee both show a
bitrate column without breaking a sweat, and Attune could not, so the library browser
could not answer "is this the 320 rip or the 128 one?".

WHY NOT bytes*8/seconds: because that is an AVERAGE over the whole file including the
ID3 tag and any embedded cover art, so a 2 MB jacket on a four-minute track inflates it
by ~66 kbps. It is also useless for telling CBR from VBR. This module reads the real
header instead, which is what every other player does.

PRIOR ART, stated per CLAUDE.md section 7: the existing solution is **mutagen**, which
is ALREADY a dependency of the lean runtime venv (1.48.1, verified 2026-08-07) and
already used by userdata.py for tag writes. Using it, not ffprobe. That matters twice
over: no new dependency, and no entanglement with ruling B5, which wants ffmpeg/ffprobe
dropped from the packaged bundle. Timed on the operator's own NAS library: 5.0 ms per
file over SMB, 200 files in 1.00 s, so a full 21k backfill is ~1.8 min single-threaded.

`audioinfo` is a NEW table, additive and OUTSIDE db.py's SCHEMA_VERSION guard -- same
rationale as filestate/usermeta/smartlists/recipes (see their module docstrings): this
is app-derived bookkeeping read back off the files, not analysis data, so a features
rebuild must never wipe it and its absence must never refuse a DB load.

THE JOB NEVER RUNS IN A REQUEST THREAD. libverify.py's docstring makes the rule
explicit and it applies identically here: the library is on an SMB share, so every read
happens on a background thread and a slow share degrades to "the bitrate column fills
in over the next minute", never to a blocked page render. Columns read blank until the
row lands, which is why row() emits None rather than 0 for an unread track -- 0 kbps is
a claim, blank is the truth.

NOT LOOPBACK-GUARDED, and this docstring used to say they were. Until 2026-09-21 the
three lines below claimed both POST endpoints refused a caller from another machine.
They never did, and they still do not: no route in this file reads `request.remote_addr`
at all -- the only mentions of it anywhere in this file are in this paragraph. The `@locked`
decorator on them is the library-swap lock, which serialises against a pool reload and
says nothing at all about who is calling. A reader auditing this file found a written
guarantee and no code behind it, which is worse than a missing guard, so the claim is
withdrawn here rather than quietly left. Adding the guard itself is `ISSUES.md` row 4,
which covers all seventeen routes that forgot it and wants one decorator rather than an
eighteenth hand-copied line.

Endpoints:
  POST /api/lib/audioinfo          starts a fill pass; library-lock only, NO caller check
  GET  /api/lib/audioinfo/status   {running, read, total, failed, started, finished}
  POST /api/lib/audioinfo/cancel   library-lock only, NO caller check
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time

from flask import Blueprint, jsonify, request

_START_LOCK = threading.Lock()   # scanjob.py / libverify.py pattern: module-level

# Written in batches rather than libverify's one-transaction-per-file: that pass does a
# single os.stat per row and its cost is the stat, while this one already pays 5 ms of
# SMB header read per file, so 21k separate WAL commits on top would dominate. Same
# 3-attempt retry though -- the transient "readonly database" that aborted a verify
# pass at 16,671/21,236 on 2026-08-04 is a property of the WAL handle, not of libverify.
_BATCH = 200


def _readonly_uri(path):
    """file: URI for a read-only sqlite3 connect (mode=ro), with the path ESCAPED.
    f"file:{path}?mode=ro" is wrong for any path holding a '#' or a '?': sqlite3
    reads the '#' as the start of a fragment and silently opens a brand-new empty
    database somewhere else, so a real library reads as having no tracks in it.
    Same fix as web/app.py's _readonly_uri (web/app.py:175); duplicated here, not
    imported, because this module is self-contained by design (no intra-web imports,
    nothing under web/ imports src/db.py) and the frozen build loads every web/ and
    src/ module by explicit path, not via sys.path, so a new shared module would need
    build.py/Attune.spec updated to ship it -- out of scope for this fix."""
    from pathlib import Path
    return Path(os.path.abspath(path)).as_uri() + "?mode=ro"


def _ensure_schema(db_path):
    con = sqlite3.connect(db_path, timeout=30)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("""CREATE TABLE IF NOT EXISTS audioinfo (
            path        TEXT PRIMARY KEY,
            bitrate     INTEGER,
            sample_rate INTEGER,
            channels    INTEGER,
            mode        TEXT,
            codec       TEXT,
            read_at     INTEGER
        )""")
        # The track number each file's tag says (2026-12-19), so a row of the song list never
        # has to open the song file for it. Added to a table that already exists; an older
        # Attune names its columns and never sees this one. NULL = not read yet, 0 = the tag
        # has none.
        if "track" not in {r[1] for r in con.execute("PRAGMA table_info(audioinfo)")}:
            con.execute("ALTER TABLE audioinfo ADD COLUMN track INTEGER")
        con.commit()
    finally:
        con.close()


def _probe(path):
    """Read one file's header. Returns (bitrate_kbps, sample_rate, channels, mode,
    codec) or None if the file is unreadable / unrecognised.

    `mode` is mutagen's bitrate_mode where the format reports one. On this library it
    is often UNKNOWN, because an mp3 only advertises CBR/VBR when a Xing or LAME header
    is present and plenty of older rips have neither. That is why the UI shows the mode
    as a suffix ONLY when it is actually known -- inventing "CBR" for a file that never
    said so would be a fabrication, and the bitrate number itself is correct either way.
    """
    try:
        import mutagen
        f = mutagen.File(path)
        if f is None or not getattr(f, "info", None):
            return None
        i = f.info
        br = int(getattr(i, "bitrate", 0) or 0) // 1000
        sr = int(getattr(i, "sample_rate", 0) or 0)
        ch = int(getattr(i, "channels", 0) or 0)
        # mutagen's BitrateMode LOOKS like a stdlib enum -- repr is `<BitrateMode.CBR: 1>`
        # -- but it is a bare `int` subclass with NO `.name` attribute (checked against
        # mutagen 1.48.1, 2026-08-07: `BitrateMode.__mro__` is (BitrateMode, int, object)
        # and `isinstance(BitrateMode, enum.EnumMeta)` is False). Reading `.name` off it
        # silently yields None for every file, which is exactly the bug this comment
        # exists to stop coming back. `str()` gives "BitrateMode.CBR", so split that;
        # the four defined members are UNKNOWN/CBR/VBR/ABR (ints 0-3).
        mode = getattr(i, "bitrate_mode", None)
        mode = str(mode).rsplit(".", 1)[-1] if mode is not None else ""
        if mode not in ("CBR", "VBR", "ABR"):
            mode = ""      # UNKNOWN, or a format that reports no mode at all (flac)
        codec = type(i).__module__.rsplit(".", 1)[-1]
        return (br, sr, ch, mode, codec)
    except Exception:
        return None


class AudioInfo:
    """Attaches lib.bitrate / sample_rate / channels / brmode / codec from the
    `audioinfo` table -- the same "attach columns to LibraryIndex" pattern userdata.py's
    UserData and libverify.py's FileState use, applied to encoding detail."""

    def __init__(self, db_path, lib):
        self.db_path = db_path
        self.lib = lib
        _ensure_schema(db_path)
        self._load()

    def _load(self):
        lib = self.lib
        n = lib.n
        # None, not 0: an unread track has no bitrate, and 0 kbps would render as a
        # number the file never claimed. studio.py's row() passes these straight out.
        lib.bitrate = [None] * n
        lib.sample_rate = [None] * n
        lib.channels = [None] * n
        lib.brmode = [""] * n
        lib.codec = [""] * n
        lib.tracktag = [None] * n
        idx = {p: i for i, p in enumerate(lib.paths)}
        con = sqlite3.connect(_readonly_uri(self.db_path), uri=True)
        try:
            for p, br, sr, ch, mode, codec, track in con.execute(
                    "SELECT path, bitrate, sample_rate, channels, mode, codec, track FROM audioinfo"):
                i = idx.get(p)
                if i is not None:
                    lib.tracktag[i] = track
                    lib.bitrate[i] = br
                    lib.sample_rate[i] = sr
                    lib.channels[i] = ch
                    lib.brmode[i] = mode or ""
                    lib.codec[i] = codec or ""
        except sqlite3.OperationalError:
            pass        # table not created yet -- every column stays blank, no crash
        finally:
            con.close()

    def reload(self):
        """Re-run after libreload.py swaps `self.lib`'s __dict__ for a freshly sized
        instance -- same contract as FileState.reload()."""
        self._load()

    def unread_paths(self):
        """Pool paths with no audioinfo row yet, in pool order."""
        have = set()
        con = sqlite3.connect(_readonly_uri(self.db_path), uri=True)
        try:
            have = {p for (p,) in con.execute("SELECT path FROM audioinfo")}
        except sqlite3.OperationalError:
            pass
        finally:
            con.close()
        return [p for p in self.lib.paths if p not in have]

    def untracked_paths(self):
        """Pool paths whose row holds no track number yet, or whose file the scan has seen
        change since the row was read, in pool order. On a library made before 2026-12-19
        that is every song, once."""
        want = set()
        con = sqlite3.connect(_readonly_uri(self.db_path), uri=True)
        try:
            want = {p for (p,) in con.execute(
                """SELECT a.path FROM audioinfo a LEFT JOIN tracks t ON t.path = a.path
                   WHERE a.track IS NULL OR (t.mtime IS NOT NULL AND a.read_at IS NOT NULL
                                             AND t.mtime > a.read_at)""")}
        except sqlite3.OperationalError:
            pass
        finally:
            con.close()
        return [p for p in self.lib.paths if p in want]

    def write_tracks(self, rows):
        """rows: [(path, track)], for songs whose row is already there. One transaction,
        retried, then mirrored into the live list so the column fills in without a reload."""
        if not rows:
            return
        now = int(time.time())
        for attempt in (1, 2, 3):
            con = sqlite3.connect(self.db_path, timeout=30)
            try:
                con.execute("PRAGMA journal_mode=WAL")
                con.executemany("UPDATE audioinfo SET track=?, read_at=? WHERE path=?",
                                [(t, now, p) for p, t in rows])
                con.commit()
                break
            except sqlite3.OperationalError:
                if attempt == 3:
                    raise
                time.sleep(0.2 * attempt)
            finally:
                con.close()
        self._mirror_tracks(rows)

    def _mirror_tracks(self, rows):
        lib, idx = self.lib, self.lib.idx
        for p, t in rows:
            i = idx.get(p)
            if i is not None and i < len(lib.tracktag):
                lib.tracktag[i] = t
                lib._trackno.pop(i, None)

    def reread_track(self, path):
        """Read one song's track number again and keep it; called when its tags were edited."""
        if os.path.isfile(path):
            self.write_tracks([(path, type(self.lib).tag_trackno(path))])

    def write_batch(self, rows):
        """rows: [(path, br, sr, ch, mode, codec, track)]. One transaction, retried."""
        if not rows:
            return
        now = int(time.time())
        for attempt in (1, 2, 3):
            con = sqlite3.connect(self.db_path, timeout=30)
            try:
                con.execute("PRAGMA journal_mode=WAL")
                con.executemany(
                    """INSERT INTO audioinfo(path, bitrate, sample_rate, channels,
                                             mode, codec, track, read_at)
                       VALUES(?,?,?,?,?,?,?,?)
                       ON CONFLICT(path) DO UPDATE SET bitrate=excluded.bitrate,
                         sample_rate=excluded.sample_rate, channels=excluded.channels,
                         mode=excluded.mode, codec=excluded.codec, track=excluded.track,
                         read_at=excluded.read_at""",
                    [(p, br, sr, ch, mode, codec, track, now)
                     for p, br, sr, ch, mode, codec, track in rows])
                con.commit()
                break
            except sqlite3.OperationalError:
                if attempt == 3:
                    raise
                time.sleep(0.2 * attempt)
            finally:
                con.close()
        # mirror into the live arrays so the columns fill in without a reload
        idx = self.lib.idx
        self._mirror_tracks([(r[0], r[6]) for r in rows])
        for p, br, sr, ch, mode, codec, _track in rows:
            i = idx.get(p)
            if i is not None and i < len(self.lib.bitrate):
                self.lib.bitrate[i] = br
                self.lib.sample_rate[i] = sr
                self.lib.channels[i] = ch
                self.lib.brmode[i] = mode or ""
                self.lib.codec[i] = codec or ""


class AudioInfoJob:
    """At most one fill pass at a time; status read lock-free (plain attributes,
    GIL-safe), same style as scanjob.ScanJob and libverify.VerifyJob."""

    def __init__(self, info):
        self.info = info
        self.thread = None
        self.running = False
        self.cancelled = False
        self.started = 0
        self.finished = 0
        self.read = 0
        self.failed = 0
        self.total = 0
        self.error = ""
        self.only_track = set()

    def status(self):
        return {"running": self.running, "read": self.read, "failed": self.failed,
                "total": self.total, "started": self.started,
                "finished": self.finished, "error": self.error}

    def start(self, paths=None):
        with _START_LOCK:
            if self.running:
                raise RuntimeError("an audio-info pass is already running")
            info = self.info
            self.__init__(info)
            # A song with no row gets everything read; a song whose row only lacks its track
            # number gets that alone, one file open and not two.
            self.only_track = set() if paths is not None else set(info.untracked_paths())
            todo = list(paths) if paths is not None else info.unread_paths() + sorted(
                self.only_track, key=info.lib.idx.get)
            self.total = len(todo)
            if not todo:
                self.finished = int(time.time())
                return
            self.running = True
            self.started = int(time.time())
            self.thread = threading.Thread(target=self._run, args=(todo,), daemon=True)
            self.thread.start()

    def _run(self, paths):
        try:
            batch, tracks = [], []
            tag_trackno = type(self.info.lib).tag_trackno
            for p in paths:
                if self.cancelled:
                    break
                there = os.path.isfile(p)
                # The track number is kept only for a file that is there: a missing file
                # stays unread (None), so a row still falls back as it always has.
                track = tag_trackno(p) if there else None
                if p in self.only_track:
                    if there:
                        tracks.append((p, track))
                else:
                    got = _probe(p) if there else None
                    if got is None:
                        # Row still written, with NULLs: a file that cannot be read must not
                        # be re-probed on every launch. read_at records that we looked.
                        self.failed += 1
                        batch.append((p, None, None, None, "", "", track))
                    else:
                        batch.append((p,) + got + (track,))
                self.read += 1
                if len(batch) >= _BATCH:
                    self.info.write_batch(batch)
                    batch = []
                if len(tracks) >= _BATCH:
                    self.info.write_tracks(tracks)
                    tracks = []
            self.info.write_batch(batch)
            self.info.write_tracks(tracks)
        except Exception as e:
            self.error = str(e)
        finally:
            self.running = False
            self.finished = int(time.time())


def register(app, ctx):
    """ctx: {db_path, lib, locked}. Returns {"info": AudioInfo, "job": AudioInfoJob}
    so app.py can hand `info` to libreload for re-attachment after a pool swap."""
    db_path = ctx["db_path"]
    lib = ctx["lib"]
    locked = ctx["locked"]

    info = AudioInfo(db_path, lib)
    job = AudioInfoJob(info)

    bp = Blueprint("audioinfo", __name__)

    @bp.post("/api/lib/audioinfo")
    @locked
    def start_fill():
        """?force=1 re-reads EVERY file instead of only the ones with no row yet.
        Needed because a pass that wrote wrong values is otherwise permanent: the
        default fill skips any path that already has a row, so there would be no way
        to correct it short of hand-editing the DB."""
        force = request.args.get("force") in ("1", "true", "yes")
        try:
            job.start(list(lib.paths) if force else None)
        except RuntimeError as e:
            return jsonify(error=str(e)), 409
        return jsonify(job.status())

    @bp.get("/api/lib/audioinfo/status")
    def fill_status():
        return jsonify(job.status())

    @bp.post("/api/lib/audioinfo/cancel")
    @locked
    def cancel_fill():
        job.cancelled = True
        return jsonify(job.status())

    app.register_blueprint(bp)

    # Auto-fill once at boot when rows are missing. Explorer and MusicBee do not make
    # you press a button to see a bitrate, and this costs ~1.8 min ONCE on a cold
    # library, on a daemon thread, writing to an additive table. Subsequent launches
    # find nothing to do and start no thread at all.
    try:
        if info.unread_paths() or info.untracked_paths():
            job.start()
    except Exception:
        pass        # never let bookkeeping stop the app from serving

    return {"info": info, "job": job}
