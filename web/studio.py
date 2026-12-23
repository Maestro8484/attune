"""Attune Studio — the MusicIP-Mixer-shaped desktop view, modernised.

This module adds ONLY what app.py lacks. It does not duplicate mix, export, refine,
explain, or audio streaming: those already exist and are passed in via `ctx`.

What the original MusicIP Mixer GUI gives you, and where it comes from here:

  MusicIP GUI element              -> this module
  ------------------------------------------------------------------------------
  Genres | Artists | Albums panes  -> GET /api/lib/facets     (cascading, with counts)
  centre track table              -> GET /api/lib/tracks      (sort, page, filter)
  Track # column                  -> lazily read from tags (mutagen), cached
  album art + transport           -> GET /api/art             (folder art, then embedded)
  Filters/Playlists tree          -> GET /api/playlists       (a real folder on disk)
  a saved playlist's contents     -> GET /api/playlist
  "Send To" / export              -> POST /api/export/m3u_dir (writes into that folder)
  status bar counts               -> GET /api/lib/stats

Everything is read-only against mixer.db. The single write target is the configured
playlist directory, and nothing outside it can be written (see _safe_out).
"""
from __future__ import annotations

import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from collections import Counter, defaultdict

from flask import Blueprint, Response, has_request_context, jsonify, request, send_file

# ----------------------------------------------------------------------- helpers

# A filename's leading digits are a track number only if they look like one:
#   "07 - Title.mp3"  -> 7      "001 Nirvana - ....mp3" -> 1
#   "112 - Peaches & Cream.mp3" -> NOT a track number; that is the band *112*.
# So: 1-2 digits, or 3 digits with a leading zero (the compilation-rip convention),
# and always followed by a separator.
_TRACKNO_RE = re.compile(r"^\s*(0\d{2}|\d{1,2})(?=[\s._\-])")
_ART_NAMES = ("cover", "folder", "front", "album", "albumart", "thumb")
_ART_EXT = (".jpg", ".jpeg", ".png", ".webp")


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


def _relkey(path):
    """Mirror-invariant key for a track: the tail of the path below the library root,
    lowercased with separators normalised, so the same file reached through a UNC share,
    a mapped drive, or a Linux mount collapses to one key.

    We do not know the roots for certain, so we key on the LAST THREE components
    (artist-ish / album-ish / file), which is stable across every mirror of a library
    and is exactly the `relkey` idea musicip_engine.build_reconciler() already relies on.
    """
    p = str(path).replace("/", "\\").rstrip("\\")
    parts = [x for x in p.split("\\") if x]
    return "\\".join(parts[-3:]).lower()


def _seconds_to_len(s):
    s = int(s or 0)
    return f"{s // 60}:{s % 60:02d}"


def _ext(path):
    """File format as the operator would say it: MP3, FLAC. Taken off the filename,
    which costs nothing -- the real codec name from the header lands separately via
    audioinfo.py, and on this library the two agree (20,455 mp3 + 800 flac)."""
    return os.path.splitext(path)[1].lstrip(".").upper()


def _fold(s):
    """accent/case-insensitive compare key for search + sort."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def _split_genres(g):
    """Genre tags are FREE TEXT and often multi-valued: 'Soul; Female Vocalists; British'.

    MusicIP's own Genres pane lists the whole raw string as one entry ("Alt-Country,
    Americana, Singer-Songwriter" is a single row in the screenshots), and we match that:
    splitting on ',' shreds legitimate names and yields garbage facets ("Rock, & Country"
    -> "& Country"). Splitting only on ';' is safe -- no genre name contains a semicolon --
    so we get the useful multi-tag case without the artifacts.
    """
    if not g:
        return []
    return [p.strip() for p in str(g).split(";") if p.strip()]


# ------------------------------------------------------------------- the three states

# The Status column had exactly two values, "Analyzed" and "Not analyzed", and the
# second was doing the work of two completely different situations: a song Attune has
# not reached yet, and a song Attune tried and cannot use. They looked identical, so the
# list could not separate what needs patience from what needs attention. These are the
# three words that were asked for, a listener's words rather than the code's.
#
# No new column and no new query. `features.error` and `features.vec` have always
# carried the distinction; only the collapsed two-state answer was ever read out of
# them. Counted on the real library 2026-09-21: 21,237 analyzed, 19 unanalyzable, 0
# pending -- pending is a state a library passes THROUGH during a scan, which is
# exactly when somebody looks at this column.
ANALYZED = "Analyzed"
PENDING = "Pending"
UNANALYZABLE = "Unanalyzable"

# What is done, then what is coming, then what needs a decision.
STATUS_ORDER = {ANALYZED: 0, PENDING: 1, UNANALYZABLE: 2}


def _status_of(err, hasvec, dim, has_clap=True):
    """Which of the three states a track is in.

    A stored error means Attune tried and cannot use it. A stored vector and no error
    means analyzed -- unless the vector is the wrong width, which means an older build
    wrote it and this one cannot read it, so it needs a rescan rather than patience.
    Neither means it has not been reached yet.

    `has_clap` is the sound-fingerprint half. A track that analyzed cleanly but has no
    fingerprint yet is PENDING, not analyzed: the work is genuinely unfinished and one
    more scan finishes it. That is patience, not attention, which is the whole line the
    three states are drawn along.
    """
    if err:
        return UNANALYZABLE
    if not hasvec:
        return PENDING
    if dim and dim != 79:
        return UNANALYZABLE
    return ANALYZED if has_clap else PENDING


def _earlier_kind(con, has_fingerprints):
    """True for a library whose fingerprints were made by Attune 0.1.0 to 0.1.2: it holds
    fingerprints and does not say which weights made them (src/embed_onnx.py)."""
    if not has_fingerprints:
        return False
    try:
        return con.execute("SELECT 1 FROM meta WHERE key='clap_weights'").fetchone() is None
    except sqlite3.OperationalError:          # no meta table at all: the same answer
        return True


def _why_sentences(err, hasvec, dim, has_clap, earlier=False):
    """The plain-English reason, or "" for a track with nothing to explain.

    PLAIN ENGLISH, and the stored reason VERBATIM when there is one. The analyzer writes
    its failures as sentences meant for a person, so the old "librosa analysis failed: "
    prefix was jargon AND a second sentence opening in the middle of the first: a
    stranger read "librosa analysis failed: .m4a files need ffmpeg, which Attune does
    not carry." (Raised by the bundle-diet stream, 2026-09-20.) The name of the library
    that did the work is ours to know, not theirs to read.

    Factored out of _load_failures on 2026-09-21 so the main song list and the Not
    Mixable view say the same sentence about the same track instead of one of them
    saying nothing at all.
    """
    why = []
    analysis_ok = hasvec and not err and (not dim or dim == 79)
    if not hasvec:
        if err:
            why.append(err)
        else:
            why.append("Not analyzed yet. Rescan the library to try again.")
    elif err:
        why.append(err)
    elif dim and dim != 79:
        why.append(f"Analyzed by an older version of Attune ({dim} numbers wide, "
                   f"this build reads 79). Rescan the library to redo it.")
    # Only worth saying when the analysis half actually succeeded. On a track that
    # failed to decode, both halves are missing and the decode error is the whole
    # story -- repeating "and no fingerprint either" adds nothing but a second
    # line to read.
    if analysis_ok and not has_clap:
        if earlier:
            # A library from Attune 0.1: new songs are read but cannot be fingerprinted into
            # it, and a rescan changes nothing. The sentence used to say to rescan.
            why.append("Analyzed, and waiting: this library's sound fingerprints are of the "
                       "earlier kind, so new songs cannot join it yet. Preferences, Library, "
                       "Sound fingerprints brings the library across.")
        else:
            why.append("Analyzed, but Attune has not made its sound fingerprint yet. "
                       "Rescan the library to finish that last step.")
    return " ".join(why)


# ----------------------------------------------------------------------- library index

class LibraryIndex:
    """An in-memory, read-only projection of mixer.db over the engine's pool order.

    Row i here == pool index i in app.py (eng.paths[i]) so every id crossing the wire is
    the SAME integer the existing /api/mix, /audio and export routes already speak.
    """

    def __init__(self, db_path, paths, meta, earfeel=None, earfeel_names=(), earfeel_labels=()):
        self.paths = paths
        self.n = len(paths)
        # The engine's Earfeel scores (hybrid._load_earfeel): one 0..1 percentile per score per
        # pool track, same row order as `paths`. None when the engine has no Earfeel file,
        # which is the shipped state; the song list then offers no Earfeel columns at all.
        ok = earfeel is not None and getattr(earfeel, "shape", (0,))[0] == self.n
        self.earfeel = earfeel if ok else None
        self.earfeel_names = list(earfeel_names) if ok else []
        self.earfeel_labels = list(earfeel_labels) if ok else []
        self.idx = {p: i for i, p in enumerate(paths)}
        self.by_relkey = {}
        for i, p in enumerate(paths):
            self.by_relkey.setdefault(_relkey(p), i)
        self.by_base = defaultdict(list)
        for i, p in enumerate(paths):
            self.by_base[os.path.basename(p).lower()].append(i)

        self.artist = [""] * self.n
        self.album = [""] * self.n
        self.title = [""] * self.n
        self.genre = [""] * self.n
        self.year = [0] * self.n
        self.seconds = [0] * self.n
        for i, p in enumerate(paths):
            m = meta.get(p) or {}
            self.artist[i] = m.get("artist") or ""
            self.album[i] = m.get("album") or ""
            self.title[i] = m.get("title") or os.path.splitext(os.path.basename(p))[0]
            self.genre[i] = m.get("genre") or ""
            self.year[i] = int(m.get("year") or 0)

        con = sqlite3.connect(_readonly_uri(db_path), uri=True)
        idx = {p: i for i, p in enumerate(paths)}
        # bytes/mtime were already in `tracks` and were only ever SUMmed for the
        # footer total; they cost one wider SELECT to become File size / File date
        # columns. 21,255 rows, zero nulls in either (checked 2026-08-07).
        self.bytes = [0] * self.n
        self.mtime = [0] * self.n
        for p, sec, by, mt in con.execute(
                "SELECT path, seconds, bytes, mtime FROM tracks"):
            i = idx.get(p)
            if i is not None:
                self.seconds[i] = int(sec or 0)
                self.bytes[i] = int(by or 0)
                self.mtime[i] = int(mt or 0)
        # BPM was computed by librosa during analysis and stored for every mixable
        # track (21,237 rows with tempo > 0, checked 2026-08-07) and had never once
        # been shown in the app. It is read here, not recomputed.
        self.tempo = [0.0] * self.n
        for p, tempo in con.execute(
                "SELECT path, tempo FROM features WHERE tempo IS NOT NULL"):
            i = idx.get(p)
            if i is not None:
                self.tempo[i] = float(tempo or 0.0)
        # One pass over `features` now gives all three states instead of a bool. The
        # older query asked only "error IS NULL AND vec IS NOT NULL", which answered
        # "analyzed or not" and threw away the difference between not-yet and cannot.
        # `self.analyzed` keeps its exact old meaning, because real callers read it and
        # none of them wants a third value: recipes.py's three seed tiers (:153, :158,
        # :162), smartlists.py's "analyzed" rule (:45) and the stats footer (:683).
        # (An earlier version of this comment also named userdata.py and "several
        # sorts"; neither reads it. Cold audit, 2026-09-21.)
        #
        # A pool track with NO row in `features` at all falls through the loop below, so
        # its defaults have to be the honest answer for that case rather than a blank:
        # nothing has reached it yet, and the reason must be the same sentence the Not
        # Mixable view would give, or the two views disagree about one situation.
        self.analyzed = [False] * self.n
        self.state = [PENDING] * self.n
        self.why = [_why_sentences("", False, None, False)] * self.n
        clap_paths = set()
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='clap'"
                       ).fetchone():
            clap_paths = {p for (p,) in
                          con.execute("SELECT path FROM clap WHERE vec IS NOT NULL")}
        for p, err, hasvec, dim in con.execute(
                "SELECT path, error, vec IS NOT NULL, dim FROM features"):
            i = idx.get(p)
            if i is None:
                continue
            err, hasvec = err or "", bool(hasvec)
            self.analyzed[i] = hasvec and not err
            self.state[i] = _status_of(err, hasvec, dim, p in clap_paths)
            self.why[i] = _why_sentences(err, hasvec, dim, p in clap_paths)
        self.db_tracks = con.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        self.failures = self._load_failures(con, set(paths))
        con.close()

        # per-track genre TAGS (multi-valued) + folded sort/search keys
        self.gtags = [_split_genres(g) for g in self.genre]
        # a handful of pool tracks have no row in `tracks` (CLAP-only strays): sort them
        # last rather than letting empty strings head every alphabetical view.
        last = "￿"
        self.f_artist = [_fold(a) if a else last for a in self.artist]
        self.f_album = [_fold(a) if a else last for a in self.album]
        self.f_title = [_fold(t) for t in self.title]
        self.f_all = [f"{a} {b} {c}" for a, b, c in zip(self.f_artist, self.f_album, self.f_title)]

        # Cheap track number: the leading digits of the filename, computed with zero I/O.
        # This library is almost entirely named "07 - Title.mp3", so it is nearly always
        # right, and it is the ONLY thing library-wide sorts are allowed to touch --
        # sorting 21k rows by a tag would mean 21k mutagen reads per request.
        self.fno = [0] * self.n
        for i, p in enumerate(paths):
            m = _TRACKNO_RE.match(os.path.basename(p))
            if m:
                v = int(m.group(1))
                self.fno[i] = v if v <= 999 else 0

        # user columns (ratings / play counts) — zeros until userdata.py loads the
        # real values from `usermeta` and overwrites these lists in place.
        self.rating = [0] * self.n
        self.loved = [False] * self.n
        self.plays = [0] * self.n
        self.last_played = [0] * self.n
        self.date_added = [0] * self.n
        # file-presence columns — zeros until libverify.py's FileState loads the real
        # values from `filestate` and overwrites these lists in place (same pattern
        # as the user columns just above).
        self.missing = [False] * self.n
        self.checked_at = [0] * self.n
        # encoding columns — None until audioinfo.py's AudioInfo loads the real values
        # from `audioinfo` and overwrites these in place (same pattern again). None
        # rather than 0 on purpose: a track whose header has not been read yet has no
        # bitrate, and "0 kbps" would be a number the file never claimed.
        self.bitrate = [None] * self.n
        self.sample_rate = [None] * self.n
        self.channels = [None] * self.n
        self.brmode = [""] * self.n
        self.codec = [""] * self.n
        # the track number each file's tag says, kept in the library file by audioinfo.py:
        # None until it has been read, 0 when the tag has none
        self.tracktag = [None] * self.n

        self._trackno = {}
        self._trackno_lock = threading.Lock()
        self.total_seconds = sum(self.seconds)
        self.total_bytes = 0
        con = sqlite3.connect(_readonly_uri(db_path), uri=True)
        row = con.execute("SELECT SUM(bytes) FROM tracks").fetchone()
        con.close()
        self.total_bytes = int(row[0] or 0)

    # -- analysis failures: the tracks the library holds that never reached the mix pool.
    @staticmethod
    def _load_failures(con, pool):
        """Every `tracks` row whose path is NOT in the mixable pool, newest DB order kept.

        MEMBERSHIP IS THE FACT, the reason is a best-effort hint. The pool is built by
        hybrid.py (CLAP vectors intersected with 79-dim librosa vectors, plus finiteness
        and dimension checks this module deliberately does not duplicate -- pool contents
        are mix semantics and gated by LAW 1). So "not in `pool`" is read straight off the
        engine's own path list, and `why` is then reconstructed from the DB columns, with
        an honest "cannot tell from the tables" when they look fine.

        These rows were invisible everywhere before this: absent from the browser, the
        counts, the facets, the folder tree and every smart view, while /api/lib/stats
        reported a 100%-analyzed library because both its numbers came from the pool
        (MORNING_REPORT_2026-07-29.md §4.1 -- 217 tracks on the operator's own library).

        Read ONCE at construction, not per request: it needs a full pass over `tracks`,
        and a freshly scanned track only shows up after a library reload in any case --
        libreload.py rebuilds this whole index, so the list rebuilds with it."""
        feat = {}
        for p, err, hasvec, dim in con.execute(
                "SELECT path, error, vec IS NOT NULL, dim FROM features"):
            feat[p] = (err or "", bool(hasvec), dim)
        # No 'clap' table means the library has never been embedded -- a brand-new
        # install, or one scanned by a build older than this one -- and every track then
        # truthfully reads as having no sound fingerprint yet. Asked about rather than
        # caught, so a clap table of the wrong shape still raises instead of quietly
        # reporting every track as unembedded. (Codex audit, 2026-09-20.)
        clap = set()
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='clap'"
                       ).fetchone():
            clap = {p for (p,) in con.execute("SELECT path FROM clap WHERE vec IS NOT NULL")}
        earlier = _earlier_kind(con, bool(clap))
        out = []
        for p, artist, album, title, genre, year, secs in con.execute(
                "SELECT path, artist, album, title, genre, year, seconds FROM tracks"):
            if p in pool:
                continue
            err, hasvec, dim = feat.get(p, ("", False, 0))
            # The sentences and the state both come from the shared helpers at the top
            # of this module, so this view and the main song list can never drift into
            # describing the same track two different ways.
            why = _why_sentences(err, hasvec, dim, p in clap, earlier)
            state = _status_of(err, hasvec, dim, p in clap)
            # MEMBERSHIP IS THE FACT, as this function's docstring says. Every row here
            # is one the engine left out of the pool, so a row the DB columns cannot
            # explain is still not usable -- hybrid.py also drops verified-missing files
            # (ruling C6) and non-finite vectors, and neither leaves a trace in `error`.
            # Calling such a row "Analyzed" would print that word inside a view named
            # Not Mixable, and the route's count would file it under "cannot use"
            # anyway. It needs attention, so it says so. (Cold audit, 2026-09-21.)
            if state == ANALYZED:
                state = UNANALYZABLE
            out.append({
                "path": p,
                "file": os.path.basename(p),
                "artist": artist or "",
                "album": album or "",
                "title": title or os.path.splitext(os.path.basename(p))[0],
                "genre": genre or "",
                "year": int(year or 0) or None,
                "seconds": int(secs or 0),
                "length": _seconds_to_len(secs),
                "state": state,
                "why": why or "Attune cannot tell from the library why this "
                              "one is not mixable.",
            })
        return out

    # -- track number: not in mixer.db. Read from tags on demand, only for rows the user
    #    is actually looking at (<=200 at a time), then cache. Falls back to the leading
    #    digits of the filename, which is how most of this library is named anyway.
    def trackno(self, i):
        """The number shown in the Track column. Reads the real tag (cached), falling back
        to the filename's leading digits.

        The filename is NOT trustworthy on its own: `112 - Peaches & Cream.mp3` is by the
        band *112*, not track 112. So the tag wins whenever it exists, and `fno` -- which
        library-wide sorting uses because it costs no I/O -- is only the fallback. Only the
        ~200 rows actually on screen ever pay for a tag read.
        """
        if i in self._trackno:
            return self._trackno[i]
        # The number the library file keeps (audioinfo.py, since 2026-12-19) costs nothing;
        # the song file is opened only while that has not been read yet.
        kept = self.tracktag[i] if i < len(self.tracktag) else None
        n = self.tag_trackno(self.paths[i]) if kept is None else kept
        if not n:
            n = self.fno[i]
        with self._trackno_lock:
            self._trackno[i] = n
        return n

    @staticmethod
    def tag_trackno(path):
        """The track number a song file's own tag says, or 0 when it says none or cannot be
        read. The one reader of that tag: a row uses it, and so does the background pass
        that keeps the number in the library file, so the two can never disagree."""
        try:
            import mutagen
            f = mutagen.File(path, easy=True)
            if f is not None:
                m = re.match(r"\s*(\d+)", str((f.get("tracknumber") or [""])[0]))
                if m:
                    return int(m.group(1))
        except Exception:
            pass
        return 0

    # -- filtering ------------------------------------------------------------
    def select(self, genres=(), artists=(), albums=(), q=""):
        """Cascading AND across panes, OR within a pane — exactly the MusicIP behaviour."""
        gset = {g.casefold() for g in genres}
        aset = {a.casefold() for a in artists}
        bset = {b.casefold() for b in albums}
        fq = _fold(q)
        out = []
        for i in range(self.n):
            if gset and not any(t.casefold() in gset for t in self.gtags[i]):
                continue
            if aset and self.artist[i].casefold() not in aset:
                continue
            if bset and self.album[i].casefold() not in bset:
                continue
            if fq and fq not in self.f_all[i]:
                continue
            out.append(i)
        return out

    def facets(self, rows):
        g, a, b = Counter(), Counter(), Counter()
        for i in rows:
            for t in self.gtags[i]:
                g[t] += 1
            if self.artist[i]:
                a[self.artist[i]] += 1
            if self.album[i]:
                b[self.album[i]] += 1
        srt = lambda c: sorted(c.items(), key=lambda kv: _fold(kv[0]))
        return srt(g), srt(a), srt(b)

    # Library-wide sorts use `fno` (zero I/O), never `trackno()` (a tag read per row).
    SORTS = {
        "track": lambda s, i: (s.fno[i], s.f_title[i]),
        "title": lambda s, i: s.f_title[i],
        "artist": lambda s, i: (s.f_artist[i], s.f_album[i], s.fno[i]),
        "album": lambda s, i: (s.f_album[i], s.fno[i]),
        "genre": lambda s, i: (_fold(s.genre[i]) or "￿", s.f_artist[i]),
        "length": lambda s, i: s.seconds[i],
        "year": lambda s, i: s.year[i],
        "rating": lambda s, i: (-s.rating[i], s.f_artist[i], s.f_album[i], s.fno[i]),
        "plays": lambda s, i: (-s.plays[i], -s.last_played[i]),
        "added": lambda s, i: -s.date_added[i],
        # Three states now, so the old "analyzed first, everything else second" is not
        # an order any more: analyzed, then pending, then unanalyzable -- done, coming,
        # needs a decision.
        "status": lambda s, i: (STATUS_ORDER.get(s.state[i], 9), s.f_artist[i]),
        # New file/encoding sorts. Unread bitrate and missing BPM sort LAST rather
        # than as zero, so "sort by bitrate" does not park every not-yet-read row at
        # the top and read as "these are all 0 kbps".
        "bpm": lambda s, i: (-s.tempo[i] if s.tempo[i] else 1, s.f_artist[i]),
        "bitrate": lambda s, i: (-s.bitrate[i] if s.bitrate[i] else 1, s.f_artist[i]),
        "size": lambda s, i: -s.bytes[i],
        "filedate": lambda s, i: -s.mtime[i],
        "format": lambda s, i: (_ext(s.paths[i]), s.f_artist[i]),
        "path": lambda s, i: _fold(s.paths[i]),
    }

    def update_row(self, i, fields):
        """Apply edited tag fields to the in-memory index (userdata.write_tags mirrors
        the same values into `tracks`), keeping folded search/sort keys in step."""
        last = "￿"
        if "artist" in fields:
            self.artist[i] = fields["artist"] or ""
            self.f_artist[i] = _fold(self.artist[i]) if self.artist[i] else last
        if "album" in fields:
            self.album[i] = fields["album"] or ""
            self.f_album[i] = _fold(self.album[i]) if self.album[i] else last
        if "title" in fields:
            self.title[i] = fields["title"] or os.path.splitext(
                os.path.basename(self.paths[i]))[0]
            self.f_title[i] = _fold(self.title[i])
        if "genre" in fields:
            self.genre[i] = fields["genre"] or ""
            self.gtags[i] = _split_genres(self.genre[i])
        if "year" in fields and fields["year"]:
            self.year[i] = int(fields["year"])
        self.f_all[i] = f"{self.f_artist[i]} {self.f_album[i]} {self.f_title[i]}"
        self._trackno.pop(i, None)
        if i < len(self.tracktag):
            self.tracktag[i] = None      # the tags changed: read the file again, not the kept number

    def row(self, i, with_trackno=None):
        # The Track column is off in the window unless someone turns it on (since
        # 2026-09-22), and its number is the one thing in a row that is not in RAM: it is
        # read from the song file's tags, about 9 ms a file the first time. A window that is
        # not showing the column says so with tn=0 on the request, and the read is skipped:
        # a page of 200 unseen songs went from about 1.9 s to 35 ms (2026-12-19,
        # tests/test_track_number_on_request.py). Any caller that does not say gets the
        # number, as before.
        if with_trackno is None:
            with_trackno = not (has_request_context() and request.args.get("tn") == "0")
        return {
            "i": i,
            "track": self.trackno(i) if with_trackno else 0,
            "title": self.title[i],
            "artist": self.artist[i],
            "album": self.album[i],
            "genre": self.genre[i],
            "year": self.year[i] or None,
            "length": _seconds_to_len(self.seconds[i]),
            "seconds": self.seconds[i],
            "rating": self.rating[i],
            "loved": self.loved[i],
            "plays": self.plays[i],
            "added": self.date_added[i] or None,
            # One of Analyzed / Pending / Unanalyzable. "Not analyzed" was two
            # situations wearing one word; see the three-states block at the top.
            "status": self.state[i],
            # The reason, for a row that has one. Blank for an ordinary analyzed track,
            # which is almost all of them. The front end hangs it on the Status cell's
            # own tooltip -- the same per-cell mechanism the File path column already
            # uses -- rather than on the row tooltip, which already means "the path".
            "why": self.why[i],
            "missing": bool(self.missing[i]),
            # file + encoding detail. `path` was always in RAM and simply never sent.
            # bitrate/sample_rate/channels are None until audioinfo.py has read that
            # file's header; the UI renders None as blank, never as 0.
            "path": self.paths[i],
            "bytes": self.bytes[i] or None,
            "mtime": self.mtime[i] or None,
            "format": _ext(self.paths[i]),
            "bpm": round(self.tempo[i]) if self.tempo[i] else None,
            "bitrate": self.bitrate[i],
            "sample_rate": self.sample_rate[i],
            "channels": self.channels[i],
            "brmode": self.brmode[i] or "",
            # the five Earfeel scores as 0 to 100 (where this song sits in the library), in
            # the order /api/lib/stats names them; None without an Earfeel file
            "earfeel": ([int(round(float(v) * 100)) for v in self.earfeel[i]]
                     if self.earfeel is not None else None),
        }

    # Rediscover: a song its owner rated high or loved and has not played in a year, or
    # ever. One definition, used by the side column's list here and by the rule field of
    # the same name in smartlists.py (the mix filter and auto-playlists).
    REDISCOVER_STARS = 4
    REDISCOVER_DAYS = 365

    def rediscover(self, i, now=None):
        if not (self.rating[i] >= self.REDISCOVER_STARS or self.loved[i]):
            return False
        t = self.last_played[i]
        return (not t) or ((now or time.time()) - t) > self.REDISCOVER_DAYS * 86400

    def earfeel_sort(self, sort):
        """Sort key for an Earfeel column ("earfeel:<name>"), highest first like BPM; None for
        any other column or when there are no Earfeel scores."""
        if self.earfeel is None or not sort.startswith("earfeel:"):
            return None
        name = sort.split(":", 1)[1]
        if name not in self.earfeel_names:
            return None
        k = self.earfeel_names.index(name)
        return lambda s, i: (-float(s.earfeel[i][k]), s.f_artist[i])


# ----------------------------------------------------------------------- album art

class ArtCache:
    def __init__(self, limit=400):
        self.d = {}
        self.limit = limit
        self.lock = threading.Lock()

    def get(self, key):
        return self.d.get(key)

    def put(self, key, val):
        with self.lock:
            if len(self.d) >= self.limit:
                self.d.clear()
            self.d[key] = val

    def drop(self, key):
        """Forget one folder's art, after a cover was written into a song there."""
        with self.lock:
            self.d.pop(key, None)


def _folder_art(path):
    d = os.path.dirname(path)
    try:
        names = os.listdir(d)
    except OSError:
        return None
    lower = {n.lower(): n for n in names}
    for stem in _ART_NAMES:
        for ext in _ART_EXT:
            n = lower.get(stem + ext)
            if n:
                return os.path.join(d, n)
    for n in names:                                 # any image at all, as a last resort
        if os.path.splitext(n)[1].lower() in _ART_EXT:
            return os.path.join(d, n)
    return None


def _embedded_art(path):
    try:
        import mutagen
        f = mutagen.File(path)
        if f is None:
            return None
        tags = getattr(f, "tags", None)
        if tags:
            for k in tags.keys():
                if str(k).startswith("APIC"):
                    return tags[k].data, tags[k].mime
        pics = getattr(f, "pictures", None)          # FLAC
        if pics:
            return pics[0].data, pics[0].mime
    except Exception:
        return None
    return None


# ----------------------------------------------------------------------- playlists

_M3U_EXT = (".m3u", ".m3u8")


def _safe_out(playlist_dir, name):
    """Resolve `name` to a path that is provably inside playlist_dir.

    Filenames only — no directories, no traversal, no absolute paths, no device
    namespaces. We sanitise first, then verify containment on the REAL path, because
    sanitising alone is not a containment proof (8.3 short names, symlinks).
    """
    base = os.path.basename(str(name or "").strip())
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base)
    base = base.strip(" .") or "mix"
    if not base.lower().endswith(_M3U_EXT):
        base += ".m3u8"
    root = os.path.realpath(playlist_dir)
    dest = os.path.realpath(os.path.join(root, base))
    if os.path.commonpath([root, dest]) != root:
        raise ValueError("refusing to write outside the playlist folder")
    return dest


def _scan_playlists(playlist_dir):
    out = []
    if not playlist_dir or not os.path.isdir(playlist_dir):
        return out
    for dirpath, _dirnames, filenames in os.walk(playlist_dir):
        depth = os.path.relpath(dirpath, playlist_dir).count(os.sep)
        if depth > 1:
            continue
        for fn in filenames:
            if os.path.splitext(fn)[1].lower() not in _M3U_EXT:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, playlist_dir).replace("\\", "/")
            try:
                st = os.stat(full)
            except OSError:
                continue
            out.append({"name": rel, "mtime": int(st.st_mtime), "bytes": st.st_size})
    out.sort(key=lambda r: -r["mtime"])
    return out


def _read_playlist(full, lib):
    """Resolve an m3u/m3u8's entries back to pool indices. Missing entries are reported,
    never silently dropped — a playlist viewer that lies about its contents is useless."""
    rows, missing = [], []
    try:
        # utf-8-sig: many .m3u8 writers (including Windows tools) prepend a BOM, which would
        # otherwise turn the leading "#EXTM3U" into "﻿#EXTM3U" -- not a comment, and so
        # reported as a missing track.
        with open(full, "r", encoding="utf-8-sig", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError as e:
        raise ValueError(str(e))
    for ln in lines:
        ln = ln.strip().lstrip("﻿")
        if not ln or ln.startswith("#"):
            continue
        i = lib.by_relkey.get(_relkey(ln))
        if i is None:
            cands = lib.by_base.get(os.path.basename(ln.replace("/", "\\")).lower(), [])
            i = cands[0] if len(cands) == 1 else None
        if i is None:
            missing.append(os.path.basename(ln))
        else:
            rows.append(i)
    return rows, missing


# ----------------------------------------------------------------------- blueprint

def register(app, ctx):
    """ctx: dict(db_path, eng, labels, mapper, playlist_dir, engine_name, plex_configured,
                 active_mix_tracks=callable(i,size,field)->[paths])"""
    eng = ctx["eng"]
    lib = LibraryIndex(ctx["db_path"], eng.paths, eng.meta, getattr(eng, "earfeel", None),
                       getattr(eng, "earfeel_names", ()), getattr(eng, "earfeel_labels", ()))
    art = ArtCache()
    lib.art_cache = art        # so a cover written by userdata.py can drop the folder's entry
    bp = Blueprint("studio", __name__)
    playlist_dir = ctx.get("playlist_dir") or ""
    locked = ctx["locked"]
    # hands-out record (ruling B1); absent in older callers, so no-op fallback
    ledger = ctx.get("ledger") or (lambda *_a, **_k: None)
    _cfgmod = ctx.get("cfgmod")
    # songs by a description in words; absent in older callers and in tests that do not
    # pass one, where the answer is simply "not here"
    describe_mod = ctx.get("describe_mod")
    describer = ctx.get("describer")
    DESCRIBE_N = 100               # how many songs a description brings back

    def _earfeel_ends(names):
        """The two end words of each Earfeel unit ("still", "driving"), for the window's
        filter; plain "low" and "high" for a unit the engine has no words for."""
        ends = getattr(eng, "earfeel_ends", None) or {}
        return [tuple(ends.get(n) or ("low", "high")) for n in names]

    def _describe_ok():
        if describer is None or describe_mod is None:
            return False, "Songs cannot be found by description in this copy of Attune."
        try:
            ok, why = describer.available(bool(getattr(eng, "trained_fingerprints", False)))
            # A library with nothing scanned has no fingerprints of either kind, and it says
            # nothing about which kind it holds until the first one is written. Telling its
            # owner the fingerprints are "the earlier kind" would send them to a Preferences
            # row that is not shown for an empty library.
            if not ok and why == describe_mod.NOT_TRAINED and not any(lib.analyzed):
                return False, describe_mod.NO_SONGS
            return ok, why
        except Exception:                 # /api/lib/stats, which the window needs to start
            return False, "Songs cannot be found by description in this copy of Attune."

    def _template():
        # Read fresh, never cached: playlist_name_template is not a restart key, so a
        # Preferences save should take effect on the very next export (contract §G).
        if not _cfgmod:
            return "like-{seed}"
        return _cfgmod.load().get("playlist_name_template") or "like-{seed}"

    @bp.get("/api/lib/stats")
    @locked
    def lib_stats():
        analyzed = sum(lib.analyzed)
        return jsonify(
            songs=lib.n, analyzed=analyzed,
            missing=sum(lib.missing),
            # `songs` is the MIXABLE POOL and always was; these two say so out loud.
            # db_tracks is what the library actually holds, failed is the difference --
            # tracks that never made the pool. Reporting only the pool made a library with
            # 217 unusable tracks read as "21,236 songs, 21,236 analyzed", i.e. perfect
            # (MORNING_REPORT §4.1). The UI shows both whenever they disagree.
            pool=lib.n, db_tracks=lib.db_tracks, failed=len(lib.failures),
            # how many tracks have ever been looked for on disk (libverify.py fills
            # checked_at). 0 means the Missing Files view is empty because nobody has
            # run the check, NOT because every file is present -- the view could not say
            # which, since nothing in the window started a check (MORNING_REPORT §4.2).
            verified=sum(1 for t in lib.checked_at if t),
            hours=round(lib.total_seconds / 3600.0, 1),
            seconds=int(lib.total_seconds),     # the status line shows hours:minutes and days
            gb=round(lib.total_bytes / 1e9, 1),
            genres=len({t for g in lib.gtags for t in g}),
            artists=len({a for a in lib.artist if a}),
            albums=len({a for a in lib.album if a}),
            engine=ctx["engine_name"],
            plex=ctx["plex_configured"](),
            playlist_dir=playlist_dir,
            # the actual library roots, read from .env at startup. Kept out of tracked
            # source (leak_check) and handed to the UI here so the export dropdown can
            # show the user where their playlist paths will point.
            roots={
                "local": getattr(ctx["mapper"], "local_root", "") or "",
                "unc": getattr(ctx["mapper"], "unc_root", "") or "",
                "plex": getattr(ctx["mapper"], "plex_root", "") or "",
                # a candidate for an UNSET local root, to show and let the operator accept.
                # Never applied by itself -- ruling (a), MORNING_REPORT §5.1. Empty when the
                # library has no single folder every track sits under.
                "local_suggested": ctx.get("root_suggestion") or "",
            },
            # {"ok": n, "total": n} -- how many pool tracks the local root can actually
            # rewrite. ok < total means the root is set but does not cover the library, so
            # some paths will silently keep their local form on every export.
            root_coverage=ctx.get("root_coverage") or {},
            # the Earfeel scores the song list can show as optional columns; empty without
            # an Earfeel file, so no column is offered
            earfeel=[{"id": n, "label": l, "low": lo, "high": hi}
                     for n, l, (lo, hi) in zip(lib.earfeel_names, lib.earfeel_labels,
                                               _earfeel_ends(lib.earfeel_names))],
            # whether a description in words can be searched for here, and if not, the
            # sentence that says why (src/describe.py); how many songs one brings back
            describe=dict(zip(("ok", "why"), _describe_ok()), n=DESCRIBE_N),
            # the engine's own numbers for the five mix dials, for the library loaded, and
            # which recipe it starts from ("v2", or "sound" for a library with
            # trained-weight fingerprints). The window starts its dials from these. The page
            # is written with the V2 numbers and the window sends the dials with every mix,
            # so without this a sound-profile library was mixed in the window with V2's
            # numbers on top of the sound profile's scale, a recipe nobody chose.
            # `loud` is the measured-loudness ingredient (hybrid.LOUD_SCALE); the window has
            # no dial for it yet, and `loudness` says whether this library has measurements
            weights={k: eng.w.get(k, 0.0) for k in ("clap", "lib", "genre", "bpm", "era", "loud")},
            loudness=(sum(1 for v in eng.lufs if v == v) if getattr(eng, "lufs", None) is not None else 0),
            profile=getattr(eng, "profile", "v2"),
            # where "count as a maximum" draws its line for this library, for the same
            # reason: the window sends its two boxes with every mix, and a box left at the
            # V2 starting value (0.990 for the sound-alike walks) cuts a library with
            # trained-weight fingerprints to almost nothing
            fit_line=getattr(eng, "fit_line", None),
            clap_line=getattr(eng, "clap_line", None),
        )

    @bp.get("/api/lib/failures")
    @locked
    def lib_failures():
        """The tracks the library holds that never made the mixable pool.

        Loopback-only, and for the same reason app.py's /api/fs/dirs and applog.py's
        /api/diag/logs are: the rows carry full local file paths. Naming the file IS the
        point of this view -- these tracks appear nowhere else, so "which file is it" is
        the one question it has to answer -- and the LAN server must not answer it for
        another machine (app.py's Plex route strips paths for exactly this reason)."""
        if request.environ.get("attune.caller") != "pc":
            return jsonify(error="only available on the Attune machine itself"), 403
        # pending / unanalyzable counted separately, because the whole point of the
        # three states is that "not mixable" was two different situations and the view
        # could not say which was which.
        pending = sum(1 for r in lib.failures if r.get("state") == PENDING)
        return jsonify(total=len(lib.failures), pool=lib.n, db_tracks=lib.db_tracks,
                       pending=pending, unanalyzable=len(lib.failures) - pending,
                       earlier=any("earlier kind" in (r.get("why") or "") for r in lib.failures),
                       rows=lib.failures)

    def _multi(key):
        v = request.args.getlist(key)
        return [x for x in v if x]

    @bp.get("/api/lib/facets")
    @locked
    def lib_facets():
        """Counts are computed against the OTHER panes' selection, so each pane shows what
        is still reachable — the cascade the MusicIP panes actually perform."""
        g, a, b = _multi("genre"), _multi("artist"), _multi("album")
        q = request.args.get("q", "")
        gl, _, _ = lib.facets(lib.select(genres=(), artists=a, albums=b, q=q))
        _, al, _ = lib.facets(lib.select(genres=g, artists=(), albums=b, q=q))
        _, _, bl = lib.facets(lib.select(genres=g, artists=a, albums=(), q=q))
        cap = lambda xs: [{"name": n, "n": c} for n, c in xs[:4000]]
        return jsonify(genres=cap(gl), artists=cap(al), albums=cap(bl))

    # Smart views: predicate over the user columns userdata.py fills in. Kept here (not in
    # LibraryIndex.select) because they read live rating/loved/plays that change at runtime.
    SMART = {
        "loved":     lambda i: lib.loved[i],
        "toprated":  lambda i: lib.rating[i] >= 4,
        "unrated":   lambda i: lib.rating[i] == 0,
        "mostplayed": lambda i: lib.plays[i] > 0,
        "neverplayed": lambda i: lib.plays[i] == 0,
        "recent":    lambda i: bool(lib.date_added[i]),
        "missing":   lambda i: lib.missing[i],
        "rediscover": lambda i: lib.rediscover(i),
    }
    # default sort per smart view, so "Recently Added" actually shows newest first etc.
    SMART_SORT = {"mostplayed": ("plays", False), "recent": ("added", False),
                  "toprated": ("rating", False), "rediscover": ("rating", False)}

    @bp.get("/api/lib/tracks")
    @locked
    def lib_tracks():
        g, a, b = _multi("genre"), _multi("artist"), _multi("album")
        q = request.args.get("q", "")
        smart = request.args.get("smart") or ""
        sort = request.args.get("sort", "artist")
        earfeel_key = lib.earfeel_sort(sort)
        if sort not in LibraryIndex.SORTS and earfeel_key is None:
            sort = "artist"
        desc = (request.args.get("desc") or "").lower() in ("1", "true", "on")
        try:
            offset = max(0, int(request.args.get("offset", 0)))
            limit = min(max(1, int(request.args.get("limit", 200))), 500)
        except ValueError:
            return jsonify(error="bad request"), 400

        # A description in words (src/describe.py): the songs that sound most like it,
        # best match first. It takes the place of the text search, so q is not read; the
        # three panes and a side-column list still narrow what it looks among.
        said = " ".join((request.args.get("describe") or "").split())
        if said:
            q = ""
        rows = lib.select(genres=g, artists=a, albums=b, q=q)
        if smart in SMART:
            pred = SMART[smart]
            rows = [i for i in rows if pred(i)]
            # honour an explicit sort; otherwise use the view's natural order
            if request.args.get("sort") is None and smart in SMART_SORT:
                sort, desc = SMART_SORT[smart]
        match = None
        if said:
            ok, why = _describe_ok()
            if not ok:
                return jsonify(error=why), 409
            try:
                vec = describer.vector(said)
            except ValueError:
                return jsonify(error="Type a description first."), 400
            except RuntimeError as e:                   # describe.py's own sentence
                return jsonify(error=str(e)), 500
            except Exception:                           # a library's own message: paths and jargon
                return jsonify(error="The file that reads descriptions would not load, so "
                                     "songs cannot be found by description right now."), 500
            try:
                ranked = describe_mod.rank(getattr(eng, "X", None), vec, among=rows, n=DESCRIBE_N)
            except Exception:                           # a model that is not this library's
                return jsonify(error="The file that reads descriptions does not match this "
                                     "library's sound fingerprints."), 500
            rows = [i for i, _s in ranked]
            match = {i: s for i, s in ranked}
            if request.args.get("sort") is None:
                page = rows[offset:offset + limit]
                return jsonify(total=len(rows), offset=offset,
                               seconds=sum(lib.seconds[i] for i in rows),
                               described=said,
                               rows=[dict(lib.row(i), match=round(match[i], 4)) for i in page])
        # `track` and `status` sorts need the tag read; only pay for it on the page we
        # return unless the sort itself needs it library-wide.
        keyf = earfeel_key or LibraryIndex.SORTS[sort]
        rows.sort(key=lambda i: keyf(lib, i), reverse=desc)
        page = rows[offset:offset + limit]
        secs = sum(lib.seconds[i] for i in rows)
        if match is not None:
            return jsonify(total=len(rows), offset=offset, seconds=secs, described=said,
                           rows=[dict(lib.row(i), match=round(match[i], 4)) for i in page])
        return jsonify(
            total=len(rows), offset=offset,
            seconds=secs,
            rows=[lib.row(i) for i in page])

    @bp.get("/api/lib/rows")
    @locked
    def lib_rows():
        """Hydrate an arbitrary list of pool indices (used by Mix view + playlist view)."""
        try:
            ids = [int(x) for x in request.args.getlist("i")][:500]
        except ValueError:
            return jsonify(error="bad request"), 400
        ids = [i for i in ids if 0 <= i < lib.n]
        return jsonify(rows=[lib.row(i) for i in ids])

    @bp.get("/api/lib/albums")
    @locked
    def lib_albums():
        """Album-grid data: group the (facet/smart-filtered) selection by album, one card
        each with an art seed (a representative track index), artist, track count, length.
        Sorted by album-artist then album so the grid reads like a shelf."""
        g, a, b = _multi("genre"), _multi("artist"), _multi("album")
        q = request.args.get("q", "")
        rows = lib.select(genres=g, artists=a, albums=b, q=q)
        albums = {}
        for i in rows:
            key = (lib.album[i] or "").casefold() + "|" + os.path.dirname(lib.paths[i]).casefold()
            d = albums.get(key)
            if d is None:
                albums[key] = d = {"album": lib.album[i] or "(no album)",
                                   "artist": lib.artist[i], "seed": i,
                                   "n": 0, "seconds": 0, "year": lib.year[i] or None,
                                   "ids": []}
            d["n"] += 1
            d["seconds"] += lib.seconds[i]
            d["ids"].append(i)
            # prefer a track that actually resolves album art: the one whose folder has art
            # is unknowable cheaply, so keep the first — good enough, art falls back to embedded.
        out = sorted(albums.values(),
                     key=lambda d: (_fold(d["artist"]) or "￿", _fold(d["album"])))
        for d in out:
            d["length"] = _seconds_to_len(d["seconds"])
        return jsonify(total=len(out), albums=out)

    @bp.get("/api/lib/folders")
    @locked
    def lib_folders():
        """One level of the folder tree. `?path=` (empty = roots): returns immediate child
        folders under it, each with a recursive track count, plus the pool indices of tracks
        that live DIRECTLY in this folder. Lazy by design — never walks the whole 21k tree."""
        base = request.args.get("path", "")
        base_n = base.rstrip("\\/").lower()
        if request.args.get("deep") and base_n:
            # Play and Add to queue from a right-click on a folder: the songs of the whole
            # folder, its subfolders included, album by album. An artist's folder usually
            # holds no song of its own, only album folders.
            under = []
            for i, p in enumerate(lib.paths):
                d = os.path.dirname(p).rstrip("\\/").lower()
                if d == base_n or d.startswith((base_n + "\\", base_n + "/")):
                    under.append((d, lib.fno[i], lib.f_title[i], i))
            under.sort()
            return jsonify(path=base, ids=[u[3] for u in under[:500]], total=len(under))
        children = {}        # child-folder-name -> [count, full_child_path]
        here = []              # indices of tracks directly in `base`
        for i, p in enumerate(lib.paths):
            d = os.path.dirname(p)
            dl = d.lower()
            if base == "":
                # roots = the drive/UNC head of each path
                norm = p.replace("/", "\\")
                head = norm.split("\\", 1)[0] + "\\" if "\\" in norm else norm
                c = children.get(head.lower())
                if c is None:
                    children[head.lower()] = [1, head]
                else:
                    c[0] += 1
                continue
            if dl == base_n:
                here.append(i)
                continue
            if dl.startswith(base_n + "\\") or dl.startswith(base_n + "/"):
                rest = d[len(base):].lstrip("\\/")
                seg = rest.replace("/", "\\").split("\\", 1)[0]
                full = os.path.join(base, seg)
                c = children.get(full.lower())
                if c is None:
                    children[full.lower()] = [1, full]
                else:
                    c[0] += 1
        kids = sorted(({"name": os.path.basename(v[1].rstrip("\\/")) or v[1],
                        "path": v[1], "n": v[0]} for v in children.values()),
                      key=lambda x: _fold(x["name"]))
        here.sort(key=lambda i: (lib.fno[i], lib.f_title[i]))
        return jsonify(path=base, folders=kids, rows=[lib.row(i) for i in here[:500]])

    @bp.get("/api/art")
    @locked
    def art_route():
        try:
            i = int(request.args.get("i", ""))
        except ValueError:
            return jsonify(error="bad request"), 400
        if not (0 <= i < lib.n):
            return jsonify(error="unknown track"), 404
        path = eng.paths[i]
        key = os.path.dirname(path).lower()
        hit = art.get(key)
        if hit == "none":
            return Response(status=404)
        if hit:
            data, mime = hit
            return Response(data, mimetype=mime, headers={"Cache-Control": "public, max-age=3600"})
        fa = _folder_art(path)
        if fa:
            art.put(key, None)                       # don't cache big files in RAM
            return send_file(fa, conditional=True)
        emb = _embedded_art(path)
        if emb:
            art.put(key, emb)
            return Response(emb[0], mimetype=emb[1],
                            headers={"Cache-Control": "public, max-age=3600"})
        art.put(key, "none")
        return Response(status=404)

    # ---------------- playlists on disk ----------------
    @bp.get("/api/playlists")
    def playlists():
        return jsonify(dir=playlist_dir, playlists=_scan_playlists(playlist_dir))

    @bp.get("/api/playlist")
    @locked
    def playlist():
        name = request.args.get("name", "")
        if not playlist_dir:
            return jsonify(error="no playlist folder configured"), 400
        try:
            # Only a playlist file: a home-network browser may call this, and any other
            # file's lines would come back to it in `missing`.
            full = _own_playlist(name)[1]
            ids, missing = _read_playlist(full, lib)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        return jsonify(name=name, rows=[lib.row(i) for i in ids], missing=missing)

    @bp.post("/api/export/m3u_dir")
    @locked
    def export_m3u_dir():
        """Write the current mix (or an explicit id list) as an .m3u8 INTO the configured
        playlist folder. The only write path in this app."""
        if not playlist_dir or not os.path.isdir(playlist_dir):
            return jsonify(ok=False, error="no playlist folder configured"), 400
        body = request.get_json(silent=True) or {}
        # An explicit flavor wins; with none, the stored Preferences choice answers.
        # Same change and same reason as /api/export/m3u in web/app.py.
        flavor = body.get("flavor") or (
            _cfgmod.load().get("path_flavor") if _cfgmod else "") or "unc"
        if flavor not in ("local", "unc", "plex"):
            flavor = "unc"
        ids = body.get("ids")
        if isinstance(ids, list) and ids:
            try:
                tracks = [eng.paths[int(x)] for x in ids if 0 <= int(x) < lib.n]
            except (ValueError, TypeError):
                return jsonify(ok=False, error="bad ids"), 400
            # An id list on its own is a hand-picked selection: not a mix "like"
            # anything, so the template does not govern it and the name stays what the
            # client has always sent for this case.
            #
            # But the window ALWAYS sends ids, even when what is on screen is a mix
            # (studio.js currentExportIds), so without the `seed` below this branch
            # swallowed every Save-to-folder and the name pattern in Preferences
            # governed the Download button alone while the window claimed it governed
            # every playlist. (Cold Fable audit, 2026-09-20.) `seed` names the mix these
            # rows came from; it is used for the NAME only, never for the contents,
            # which stay exactly the rows the person is looking at.
            seed = body.get("seed")
            default_name = "Attune mix"
            try:
                si = int(seed)
            except (TypeError, ValueError):
                si = None
            if si is not None and 0 <= si < lib.n:
                sm = eng.meta.get(eng.paths[si], {})
                stem = (sm.get("title")
                        or os.path.splitext(os.path.basename(eng.paths[si]))[0]).strip()
                default_name = ctx["expand_playlist_name"](_template(), stem,
                                                           sm.get("artist"))
        else:
            try:
                i = int(body.get("i"))
                size = min(max(int(body.get("size", 25)), 1), 200)
            except (TypeError, ValueError):
                return jsonify(ok=False, error="bad request"), 400
            if not (0 <= i < lib.n):
                return jsonify(ok=False, error="unknown seed"), 404
            try:
                tracks = ctx["active_mix_tracks"](i, size, body.get("dedup") or None)
            except ValueError as e:        # a seed outside the body's collection
                return jsonify(ok=False, error=str(e)), 400
            # Default name comes from the shared template expander (contract §G), which
            # reproduces the operator's own 2021 convention (ruling C9) -- "like-<seed>".
            # The expander sanitises harder than the old inline stem did (letters,
            # digits, space, hyphen, underscore, capped at 60), so a title with an
            # apostrophe comes out slightly shorter than it used to. The route with a
            # sealed baseline behind it is the .m3u8 download, not this one. An explicit
            # client name still wins (see below).
            sm = eng.meta.get(eng.paths[i], {})
            seed_name = (sm.get("title")
                         or os.path.splitext(os.path.basename(eng.paths[i]))[0]).strip()
            default_name = ctx["expand_playlist_name"](_template(), seed_name, sm.get("artist"))
        if not tracks:
            return jsonify(ok=False, error="empty playlist"), 400
        # Two ways the song list saves itself (the window's "Save as new" and "Save",
        # asked for 2026-09-22). `replace` names a playlist the person OPENED from the
        # Playlists list and is writing back in place, subfolder and all, resolved the same
        # way GET /api/playlist resolves it so it can only ever be a file that route could
        # have shown. `new` refuses to write over a file that already exists: a person
        # typing a name for a new playlist must never lose an old one of the same name.
        # Neither flag set is the export panel: it writes over a playlist of that name, and
        # keeps the old file in playlist-backups first (below).
        replace = body.get("replace")
        if replace:
            try:
                root = os.path.realpath(playlist_dir)
                dest = os.path.realpath(os.path.join(root, str(replace).replace("/", os.sep)))
                if (os.path.commonpath([root, dest]) != root or not os.path.isfile(dest)
                        or not dest.lower().endswith(_M3U_EXT)):
                    raise ValueError("not a playlist in the configured folder")
            except ValueError as e:
                return jsonify(ok=False, error=str(e)), 400
        else:
            try:
                dest = _safe_out(playlist_dir, body.get("name") or default_name)
            except ValueError as e:
                return jsonify(ok=False, error=str(e)), 400
            if body.get("new") and os.path.exists(dest):
                return jsonify(ok=False, exists=True,
                               error=f'A playlist called "{os.path.basename(dest)}" '
                                     "already exists. Pick another name."), 409

        oneline = lambda s: (s or "").replace("\r", " ").replace("\n", " ")
        # Same one call the download route uses (app.py's /api/export/m3u), so the two
        # buttons cannot disagree about the same mix any more (MORNING_REPORT §5.2). It
        # never raises: a path Attune cannot rewrite honestly keeps its LOCAL form and is
        # counted in `report`, which goes back to the client as `fallback` (ruling (a),
        # §5.1). This route used to 400 the whole save instead.
        converted, report = ctx["mapper"].convert_all(tracks, flavor)
        lines = ["#EXTM3U"]
        for p, out in zip(tracks, converted):
            m = eng.meta.get(p, {})
            lines.append(f"#EXTINF:{lib.seconds[eng.idx[p]] if p in eng.idx else -1},"
                         f"{oneline(m.get('artist') or '?')} - "
                         f"{oneline(m.get('title') or os.path.basename(p))}")
            lines.append(out)
        kept = None
        if replace or os.path.isfile(dest):
            # The file about to be written over may be one another program made, and this
            # writes every path in Attune's own style and drops any line it does not know.
            # So the file as it stood is kept first, once a day per playlist, in
            # playlist-backups beside Attune's settings. No copy, no write. The export panel
            # writing over a playlist of the same name keeps one every time, because what
            # it writes is another list, not the next edit of this one.
            try:
                d = os.path.join(ctx["cfgmod"].config_dir(), "playlist-backups")
                os.makedirs(d, exist_ok=True)
                stem, ext = os.path.splitext(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(replace or os.path.basename(dest))))
                when = "%Y-%m-%d" if replace else "replaced %Y-%m-%d %H%M%S"
                copy = os.path.join(d, f"{stem} {time.strftime(when)}{ext}")
                if not os.path.exists(copy):
                    shutil.copyfile(dest, copy)
                    kept = copy
            except OSError as e:
                return jsonify(ok=False, error=f"could not keep a copy of the playlist "
                                               f"first, so nothing was changed: {e}"), 500
        try:
            with open(dest, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("\n".join(lines) + "\n")
        except OSError as e:
            return jsonify(ok=False, error=f"write failed: {e}"), 500
        ledger("export_dir", dest=dest, name=os.path.basename(dest),
               n=len(tracks), flavor=report["used"],
               tracks=[f"{(eng.meta.get(p, {}).get('artist') or '?')} - "
                       f"{(eng.meta.get(p, {}).get('title') or os.path.basename(p))}"
                       for p in tracks])
        # `rel` is the name the Playlists list and GET /api/playlist use for this file, so
        # the window can open what it just saved.
        rel = os.path.relpath(dest, os.path.realpath(playlist_dir)).replace(os.sep, "/")
        return jsonify(ok=True, path=dest, name=os.path.basename(dest), rel=rel,
                       count=len(tracks), fallback=report, kept=kept)

    def _own_playlist(name):
        """The full path of a saved playlist named the way GET /api/playlist names it, or
        ValueError. Only a playlist file inside the configured folder answers."""
        if not playlist_dir or not os.path.isdir(playlist_dir):
            raise ValueError("no playlist folder configured")
        root = os.path.realpath(playlist_dir)
        full = os.path.realpath(os.path.join(root, str(name or "").replace("/", os.sep)))
        if (os.path.commonpath([root, full]) != root or not os.path.isfile(full)
                or not full.lower().endswith(_M3U_EXT)):
            raise ValueError("not a playlist in the configured folder")
        return root, full

    @bp.post("/api/playlist/rename")
    @locked
    def playlist_rename():
        """Give a saved playlist file a new name, in the same folder. Asked for 2026-12-21
        (Joe: "build rename and delete"). The new name is a file name only: it is cleaned
        the way a new playlist's name is, and a file already called that is never written
        over. This PC only (not in lanaccess.HOME)."""
        body = request.get_json(silent=True) or {}
        try:
            root, full = _own_playlist(body.get("name"))
        except ValueError as e:
            return jsonify(ok=False, error=str(e)), 400
        to = os.path.basename(str(body.get("to") or "").strip())
        to = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", to).strip(" .")
        if not to:
            return jsonify(ok=False, error="type a new name"), 400
        if not to.lower().endswith(_M3U_EXT):
            to += os.path.splitext(full)[1]
        dest = os.path.realpath(os.path.join(os.path.dirname(full), to))
        if os.path.commonpath([root, dest]) != root or os.path.dirname(dest) != os.path.dirname(full):
            return jsonify(ok=False, error="refusing to move the playlist out of its folder"), 400
        if os.path.exists(dest) and os.path.normcase(dest) != os.path.normcase(full):
            return jsonify(ok=False, exists=True,
                           error=f'A playlist called "{to}" already exists. Pick another name.'), 409
        try:
            os.rename(full, dest)
        except OSError as e:
            return jsonify(ok=False, error=f"could not rename: {e}"), 500
        rel = os.path.relpath(dest, root).replace(os.sep, "/")
        ledger("playlist_rename", src=full, dest=dest)
        return jsonify(ok=True, rel=rel, name=os.path.basename(dest))

    @bp.post("/api/playlist/delete")
    @locked
    def playlist_delete():
        """Delete a saved playlist file. A copy goes into playlist-backups beside Attune's
        settings first, the same folder an overwrite keeps its copy in; no copy, no
        delete. Asked for 2026-12-21. This PC only (not in lanaccess.HOME)."""
        body = request.get_json(silent=True) or {}
        try:
            root, full = _own_playlist(body.get("name"))
        except ValueError as e:
            return jsonify(ok=False, error=str(e)), 400
        rel = os.path.relpath(full, root)
        try:
            d = os.path.join(ctx["cfgmod"].config_dir(), "playlist-backups")
            os.makedirs(d, exist_ok=True)
            stem, ext = os.path.splitext(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", rel))
            copy = os.path.join(d, f"{stem} deleted {time.strftime('%Y-%m-%d %H%M%S')}{ext}")
            shutil.copyfile(full, copy)
        except OSError as e:
            return jsonify(ok=False, error=f"could not keep a copy of the playlist "
                                           f"first, so nothing was deleted: {e}"), 500
        try:
            os.remove(full)
        except OSError as e:
            return jsonify(ok=False, error=f"could not delete: {e}", kept=copy), 500
        ledger("playlist_delete", src=full, kept=copy)
        return jsonify(ok=True, kept=copy)

    @bp.post("/api/open-location")
    @locked
    def open_location():
        """Open Explorer on something in the side column: a saved playlist (the file
        selected), the playlist folder or one folder inside it, or a folder of the
        library. Asked for 2026-12-21 ("open location" on a right-click).

        The caller never hands over a place of its own to open. A playlist is named the
        way GET /api/playlist names it and must be a file that route could have shown; a
        library folder must be one a song of this library sits in or under. This PC only:
        the route is not in lanaccess.HOME, and the window it opens is on this machine."""
        if sys.platform != "win32":
            return jsonify(ok=False, error="opening a folder is Windows-only"), 501
        body = request.get_json(silent=True) or {}
        kind = str(body.get("kind") or "")
        name = str(body.get("name") or "")
        if kind in ("playlist", "playlists"):
            if not playlist_dir or not os.path.isdir(playlist_dir):
                return jsonify(ok=False, error="no playlist folder configured"), 400
            try:
                root = os.path.realpath(playlist_dir)
                full = os.path.realpath(os.path.join(root, name.replace("/", os.sep)))
                if os.path.commonpath([root, full]) != root:
                    raise ValueError("outside")
            except ValueError:
                return jsonify(ok=False, error="not in the playlist folder"), 400
            if kind == "playlist":
                if not os.path.isfile(full) or not full.lower().endswith(_M3U_EXT):
                    return jsonify(ok=False, error="not a playlist in the configured folder"), 404
                subprocess.Popen(["explorer", "/select,", full])
                return jsonify(ok=True, path=full)
            if not os.path.isdir(full):
                return jsonify(ok=False, error="no such folder in the playlist folder"), 404
            subprocess.Popen(["explorer", full])
            return jsonify(ok=True, path=full)
        if kind == "folder":
            bs = "\\"
            base = name.replace("/", bs).rstrip(bs).lower()
            if not base:
                return jsonify(ok=False, error="bad request"), 400
            known = False
            for p in lib.paths:
                pl = p.replace("/", bs).lower()
                if pl.startswith(base + bs):
                    known = True
                    break
            if not known:
                return jsonify(ok=False, error="not a folder of this library"), 404
            target = os.path.normpath(name.replace("/", bs).rstrip(bs) + bs)
            if not os.path.isdir(target):
                return jsonify(ok=False, error="that folder is not on disk right now"), 404
            subprocess.Popen(["explorer", target])
            return jsonify(ok=True, path=target)
        return jsonify(ok=False, error="bad request"), 400

    @bp.get("/studio")
    def studio():
        return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "static", "studio.html"))

    @bp.get("/studio.js")
    def studio_js():
        return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "static", "studio.js"), mimetype="text/javascript")

    @bp.get("/studio.css")
    def studio_css():
        return send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "static", "studio.css"), mimetype="text/css")

    app.register_blueprint(bp)
    return lib
