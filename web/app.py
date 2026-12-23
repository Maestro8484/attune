"""Attune Web — a tiny browser front-end for the V2 hybrid engine.

Search your library, click a song, get a playlist that sounds like it.
This talks straight to HybridEngine (attune/src/hybrid.py) — no MusicIP, no
external services. Everything runs locally.

Run (--db is required):
    python -m attune.web.app --db path/to/mixer.db
    # or, from the attune/ dir:
    python web/app.py --db ../mixer-ng/data/mixer.db

Then open http://127.0.0.1:8778 in a browser.

Point --db at a library that has been analyzed AND CLAP-embedded (see
scan.py / embed.py): the hybrid engine needs a populated `clap` table and
refuses to start without one. The library is loaded ONCE at startup, so
point --db at a database that is not being actively written (e.g. mid
analyze/embed) — newly-added tracks only appear after a restart.
"""
import argparse
import functools
import importlib.util
import json
import math
import mimetypes
import os
import re
import sqlite3
import threading
from urllib.parse import urlsplit

import numpy as np
from flask import (Flask, Response, g, jsonify, redirect, render_template_string,
                   request, send_file)

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")


def app_version():
    """Which version of Attune this is, read from the VERSION file at the root of the
    attune tree: the same one-line file the installer and the release tool read. The
    desktop build copies it in beside web/ (desktop/build.py GUI_DATA). A copy that has
    lost the file says "unknown" and still starts."""
    try:
        with open(os.path.join(os.path.dirname(HERE), "VERSION"), encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"

# weights exposed as sliders in the UI (a subset of HybridEngine's full weight dict --
# "key" stays fixed at its configured/default value, not user-tunable here). V2-only.
SLIDER_KEYS = ("clap", "lib", "genre", "bpm", "era", "loud")

# MusicIP-native controls exposed instead of the weight sliders when --engine musicip.
# Defaults match musicip_engine.MIX_DEFAULTS (style=40, variety=5).
MUSICIP_STYLE_DEFAULT = 40
MUSICIP_VARIETY_DEFAULT = 5

# The style dial is NOT 0-100. Measured against the live engine (TEACHER_MECHANICS.md B.6,
# in the private MusicIP research folder, not in this repository): the eligible pool is
# flat (~14,810 tracks) from style 0 to ~400 while the ORDERING keeps changing, then a
# hard threshold bites between 845 and 846 and the pool collapses -- at style
# >= 950 the only survivors are the seed's own artist. Clamping to 100 discarded ~88% of the
# usable range. 845 is the last value that still returns a workable pool.
MUSICIP_STYLE_MAX = 845
MUSICIP_VARIETY_MAX = 9

# extensions the library actually contains (mp3/flac); fall back to mimetypes.guess_type
# for anything else so /audio still serves a sane Content-Type.
_AUDIO_MIME_OVERRIDES = {
    ".mp3": "audio/mpeg", ".flac": "audio/flac", ".m4a": "audio/mp4",
    ".ogg": "audio/ogg", ".wav": "audio/wav", ".aac": "audio/aac",
}


def _audio_mimetype(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in _AUDIO_MIME_OVERRIDES:
        return _AUDIO_MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def _load_hybrid():
    """Import hybrid.py by path so this works whether or not attune is installed."""
    spec = importlib.util.spec_from_file_location("hybrid", os.path.join(SRC, "hybrid.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_describe():
    """Import describe.py (src/describe.py) by path: songs by a description in words."""
    spec = importlib.util.spec_from_file_location("attune_describe", os.path.join(SRC, "describe.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_engine_iface():
    """Import engine.py (src/engine.py) by path -- the common Engine/V2Engine/MusicIPAdapter
    interface search() and mix() route through, so the shell doesn't care which concrete
    engine produced a result (see engine.py's module docstring)."""
    import sys
    spec = importlib.util.spec_from_file_location("engine", os.path.join(SRC, "engine.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["engine"] = mod    # engine.py's @dataclass needs its module registered
    spec.loader.exec_module(mod)
    return mod


def _label(eng, path):
    m = eng.meta.get(path, {})
    return f"{m.get('artist') or '?'} - {m.get('title') or os.path.basename(path)}"


def _load_db_module():
    """Import src/db.py by path -- the ONE place the library schema is written.

    db.py does a bare `from features import FEATURE_DIM`, so features.py is loaded by
    path first and registered in sys.modules, the same trick _load_engine_iface() uses
    below for `engine`. features.py imports librosa lazily (inside extract()), so at
    module scope it needs only numpy and is safe to load in the lean GUI bundle. Both
    files are already listed in desktop/build.py's GUI_DATA, so nothing new has to be
    bundled for this to work in the frozen app.
    """
    import sys
    if "features" not in sys.modules:
        fspec = importlib.util.spec_from_file_location("features",
                                                       os.path.join(SRC, "features.py"))
        fmod = importlib.util.module_from_spec(fspec)
        fspec.loader.exec_module(fmod)
        sys.modules["features"] = fmod
    spec = importlib.util.spec_from_file_location("attune_db", os.path.join(SRC, "db.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ensure_db(db_path):
    """Make db_path into a usable Attune library file, creating an empty one if absent.

    A first run on a machine that has never seen Attune has no database at all, and a
    database that exists but has not been scanned yet has no `clap` table. BOTH are
    normal states, not errors -- the whole point of the first-run wizard is to fill an
    empty library, and it lives inside the window this function used to prevent from
    opening. This previously SystemExited whenever the clap table was empty or missing,
    told the user to run `python attune/src/embed.py` (a file an installed copy does not
    have and a stranger has no Python for), and left them with a dead-end message.

    The schema comes from src/db.py's own DDL, never a second copy of it here, so a
    database created on first run is the same shape the scanner later writes into.

    CREATION IS NOT UNCONDITIONAL. Only ONE path is ever created on demand: the app's
    own library in the user's data folder. Any other path was chosen deliberately -- by
    --db, by ATTUNE_DB, or by picking a library in Preferences -- and conjuring an empty
    one there would turn a typo, an external disk that is not plugged in, or a network
    share that has not come back yet into "all your music is gone". Those refuse, loudly,
    and say what to do. (Raised against this design by the Codex read, 2026-09-20.)
    """
    db_path = os.path.abspath(db_path)
    cfgmod = _load_config()
    default_path = os.path.abspath(os.path.join(cfgmod.config_dir(), "mixer.db"))

    if os.path.normcase(db_path) == os.path.normcase(default_path):
        # LOOK BEFORE WRITING, even at our own path. db.py's connect() runs the DDL, an
        # ALTER and a one-time backfill BEFORE it checks the schema version, so calling
        # it first would write to a library and only then refuse it. Read-only
        # validation comes first and a real library returns here untouched; the DDL runs
        # only for a file that is absent or has no track list yet.
        # (Raised by the Codex audit of this change, 2026-09-20.)
        if os.path.exists(db_path) and not _verify_library_readable(db_path,
                                                                    allow_empty=True):
            return
        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        existed = os.path.exists(db_path)
        # Every statement in the DDL is CREATE ... IF NOT EXISTS, so running it on a
        # file that exists but holds no tables heals one left half-written by an
        # interrupted first run. That case is invisible otherwise: a zero-byte file is a
        # perfectly VALID empty SQLite database, so no reader downstream would have
        # caught it, they would just have failed on "no such table: tracks" much later.
        _load_db_module().connect(db_path).close()
        if not existed:
            print(f"New library: created an empty database at {db_path}")
        return

    if not os.path.exists(db_path):
        raise SystemExit(
            f"No music library at: {db_path}\n"
            f"If that drive or folder is not available right now, reconnect it and start "
            f"Attune again.")
    _verify_library_readable(db_path)


def _readonly_uri(path):
    """file: URI for a read-only open, with the path ESCAPED.

    `f"file:{path}?mode=ro"` is wrong for any path holding a '#' or a '?': SQLite reads
    the '#' as the start of a fragment and silently opens a brand-new empty database
    somewhere else, so a real library reads as having no tracks in it. hybrid.py's
    _connect_readonly already does this properly with as_uri(); this is the same thing.
    The other nine web/ and src/ modules that built the URI by hand each carry their
    own local copy of this same fix (same name, same fix, pointing back at this
    docstring) rather than importing this one: nothing under web/ imports another
    web/ module or src/db.py, and the frozen build loads every web/ and src/ module
    by explicit path, not via sys.path, so sharing this one would need build.py/
    Attune.spec updated to ship a new module -- out of scope for that fix.
    (Raised by the cold Fable audit of this change, 2026-09-20; propagated 2026-09-21.)"""
    from pathlib import Path
    return Path(os.path.abspath(path)).as_uri() + "?mode=ro"


def _verify_library_readable(db_path, allow_empty=False):
    """Read-only sanity check on a library. Returns True if the file is a valid SQLite
    database that holds no Attune tables yet, which only the app's own default path is
    allowed to treat as "fill me in"; every other outcome either returns False (a real
    library, validated) or raises SystemExit.

    Read-only on purpose: this runs against the operator's production library on every
    single launch, and nothing about opening a file to look at it should be able to
    write to it. Three refusals, all fail-closed, all named in words a person can act on:
    the file is not a SQLite database, it is a database but not an Attune library, or it
    is an Attune library from a build whose schema this one cannot read.

    Before the empty-library work this function's job was done accidentally: the engine
    SystemExited on any library it could not mix from, which happened to cover a wrong
    file too. Now that an empty library boots normally, a mismatched one would have
    booted silently empty instead -- the exact "quiet wrong answer" this project refuses.
    """
    dbmod = _load_db_module()
    try:
        con = sqlite3.connect(_readonly_uri(db_path), uri=True)
    except sqlite3.DatabaseError as e:
        raise SystemExit(f"{db_path} is not a readable library file ({e}).")
    try:
        try:
            names = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.DatabaseError as e:
            raise SystemExit(
                f"{db_path} is not a readable library file ({e}).\n"
                f"Open Preferences and pick a different library under Library.")
        if "tracks" not in names:
            if allow_empty and not names:
                return True          # nothing in it at all: our own file, half-written
            raise SystemExit(
                f"{db_path} is a file Attune can open but not an Attune music library "
                f"(it has no track list).\n"
                f"Open Preferences and pick a different library under Library.")
        meta = {}
        if "meta" in names:
            meta = {k: v for k, v in con.execute("SELECT key, value FROM meta")}
    finally:
        con.close()
    # A library written before these stamps existed carries neither, and db.py
    # grandfathers it in rather than refusing; only a stamp that DISAGREES is a refusal.
    sv, fd = meta.get("schema_version"), meta.get("feature_dim")
    if (sv is not None and str(sv) != str(dbmod.SCHEMA_VERSION)) or \
       (fd is not None and str(fd) != str(dbmod.FEATURE_DIM)):
        raise SystemExit(
            f"{db_path} was built by a different version of Attune "
            f"(library format {sv}/{fd}, this build reads "
            f"{dbmod.SCHEMA_VERSION}/{dbmod.FEATURE_DIM}).\n"
            f"Install the matching version of Attune, or open Preferences and pick a "
            f"different library under Library.")
    return False          # a real library, validated without writing a byte to it


def _load_studio():
    path = os.path.join(HERE, "studio.py")
    spec = importlib.util.spec_from_file_location("attune_studio", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_config():
    """Import config.py (src/config.py) by path — the one settings store every entry
    point (web, desktop, analyzer) reads. See config.py's module docstring."""
    spec = importlib.util.spec_from_file_location("attune_config", os.path.join(SRC, "config.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_lanaccess():
    """Import lanaccess.py (sibling): who may do what, this PC or a computer on the
    home network. TODO.md row 86."""
    spec = importlib.util.spec_from_file_location("attune_lanaccess",
                                                  os.path.join(HERE, "lanaccess.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_ledger():
    """Import ledger.py (sibling): the hands-out record -- one jsonl line per mix
    served / export written (ruling B1, RULINGS_SHEET_2026-08-04.md)."""
    spec = importlib.util.spec_from_file_location("attune_ledger",
                                                  os.path.join(HERE, "ledger.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_libreload():
    path = os.path.join(HERE, "libreload.py")
    spec = importlib.util.spec_from_file_location("attune_libreload", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_lastsession():
    path = os.path.join(HERE, "lastsession.py")
    spec = importlib.util.spec_from_file_location("attune_lastsession", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_libverify():
    path = os.path.join(HERE, "libverify.py")
    spec = importlib.util.spec_from_file_location("attune_libverify", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _migrate_env_roots_once(cfgmod, settings, env_cfg):
    """One-time carryover: the three export roots used to live only in .env; settings.json
    is their home now (PROPOSAL_EXPORT_ROOTS_2026-07-28.md, rulings 1 and 4). If a settings
    key is still empty and .env has the matching value, copy it in once so an operator's
    working setup survives the move. Idempotent after the first run: once settings.json
    holds a value this is a no-op, and env still outranks settings.json day to day (see
    export.mapper_from_settings), so nothing changes for someone who keeps editing .env
    by hand. Returns True if it wrote anything."""
    patch = {}
    for env_key, setting_key in (("LOCAL_LIBRARY_ROOT", "local_library_root"),
                                 ("UNC_LIBRARY_ROOT", "unc_library_root"),
                                 ("PLEX_LIBRARY_ROOT", "plex_library_root")):
        if not settings.get(setting_key) and env_cfg.get(env_key):
            patch[setting_key] = env_cfg[env_key]
    if patch:
        try:
            cfgmod.update(patch)
        except OSError as e:          # unreadable settings file: same reasoning as the
            print(f"Export-root carryover skipped this time: {e}")   # Plex one below
            return False
    return bool(patch)


def _migrate_plex_env_once(cfgmod, settings, env_cfg):
    """One-time carryover for the FOUR Plex connection values (contract
    CONNECT_2026-09-20 E2) -- gated on a REAL flag, unlike _migrate_env_roots_once above.
    That function's "copy whenever the settings key is empty" pattern is wrong for a
    secret: a person who clears plex_token in Preferences would get it handed straight
    back from .env on the very next launch. plex_env_migrated is set True whether or not
    anything was actually copied, so this runs its copy at most once per machine, ever --
    a machine with no .env at all is a no-op that still sets the flag. Never prints, logs
    or echoes the token."""
    if settings.get("plex_env_migrated"):
        return False
    patch = {}
    for env_key, setting_key in (("PLEX_URL", "plex_url"),
                                 ("PLEX_ACCOUNT_TOKEN", "plex_token"),
                                 ("PLEX_SECTION_KEY", "plex_section_key"),
                                 ("PLEX_MACHINE_ID", "plex_machine_id"),
                                 ("PLEX_SERVER_NAME", "plex_server_name")):
        if not settings.get(setting_key) and env_cfg.get(env_key):
            patch[setting_key] = env_cfg[env_key]
    patch["plex_env_migrated"] = True
    try:
        cfgmod.update(patch)
    except OSError as e:
        # The settings file is there and could not be read. This function is the ONLY
        # write a stranger's cold start performs, so before config.update() learned to
        # refuse, a file held for a moment by a backup agent or an antivirus scanner was
        # replaced by pure defaults here and the owner lost every preference. Skipping
        # costs nothing: the flag is still False, so the copy simply happens on the next
        # launch that can read the file.
        print(f"Plex settings carryover skipped this time: {e}")
        return False
    return True


def create_app(db_path, engine_name="musicip", musicip_url="http://localhost:10002",
               playlist_dir=None, profile=None):
    """`profile` (2026-10-06) names the hybrid engine's scoring profile (hybrid.PROFILES);
    None lets the library decide, as it always has. The one way to run the MusicIP-taught
    head until it is ruled the default."""
    _ensure_db(db_path)
    hybrid = _load_hybrid()
    print(f"Loading library from {db_path} ...")
    # search + mix are routed through the common engine interface (src/engine.py) so the
    # concrete engine (our CLAP/librosa hybrid, or a live MusicIP Mixer) is swappable.
    eng_iface = _load_engine_iface()
    libreload = _load_libreload()

    # HybridEngine loads regardless of --engine: playback (/audio), .m3u8/Plex export, and
    # dedup all key off of ITS pool indices (eng.paths/eng.meta) -- MusicIPAdapter resolves
    # its own results into that same pool, so meta/playback/export don't have to know which
    # engine picked the tracks. hybrid.py never imports torch (it only reads precomputed CLAP
    # vectors already in the DB), so this stays torch-free either way.
    #
    # Construction is factored into libreload.build_engine_bundle() so POST /api/lib/reload
    # (the hot-reload endpoint -- rebuilds this exact bundle from the DB, in a background
    # thread, without restarting the app) shares this code instead of duplicating it.
    eng, labels, labels_lc, active = libreload.build_engine_bundle(
        hybrid, eng_iface, db_path, engine_name, musicip_url, log=print, profile=profile)
    print(f"Ready — {len(eng.paths):,} songs in the mixable pool.")
    is_musicip = engine_name == "musicip"
    # how many songs the library holds, pool or not, for the first tile of the funnel;
    # the same number /api/lib/stats reports as db_tracks
    try:
        eng.library_total = len(getattr(eng, "meta", {}) or {})
    except Exception:
        eng.library_total = 0
    if is_musicip and not active.mip.alive():
        raise SystemExit(
            f"--engine musicip requires a live MusicIP Mixer at {musicip_url}; "
            f"it did not respond. Start MusicIP Mixer's web API, or run with --engine v2.")
    if is_musicip:
        print(f"MusicIP engine ready at {musicip_url}.")

    # engine_lock guards every read of eng/active/labels/labels_lc/lib/ud: POST
    # /api/lib/reload reinitializes those SAME objects in place from a background
    # thread (see libreload.py's module docstring for why in-place, not a rebind), and
    # every route below that touches any of them is wrapped with @_locked so a request
    # never sees a torn mix of pre-/post-reload state. The lock is only ever held for
    # the fast "install" step of a reload (the slow DB read happens off-lock against a
    # throwaway instance) or for the duration of a single request -- reload's install
    # simply waits for an in-flight request to finish on the old state, exactly the
    # "in-flight requests finish on the old object" behaviour the feature calls for.
    engine_lock = threading.RLock()

    def _locked(fn):
        @functools.wraps(fn)
        def _wrapper(*a, **kw):
            with engine_lock:
                return fn(*a, **kw)
        return _wrapper

    # export: path-map (+ optional Plex). The three roots live in settings.json
    # (Preferences -> Playlists and export) with .env still winning as a dev override;
    # see PROPOSAL_EXPORT_ROOTS_2026-07-28.md and its "RULING 2 AMENDED" section for why
    # the unc default did not change. The Plex CONNECTION no longer works that way: as
    # of CONNECT (2026-09-20) its four values live in settings.json and the web app
    # never reads them from .env again after the one-time carryover, so a key cleared in
    # Preferences stays cleared. The CLI still reads .env for its own connection.
    exp_spec = importlib.util.spec_from_file_location("attune_export", os.path.join(SRC, "export.py"))
    export = importlib.util.module_from_spec(exp_spec)
    exp_spec.loader.exec_module(export)
    # plexmatch.resolve_title is the one expander every playlist-naming route shares
    # (contract CONNECT_2026-09-20 §G, expand_playlist_name below) -- loaded the same way
    # export.py is, just above.
    pm_spec = importlib.util.spec_from_file_location("attune_plexmatch", os.path.join(SRC, "plexmatch.py"))
    plexmatch = importlib.util.module_from_spec(pm_spec)
    pm_spec.loader.exec_module(plexmatch)
    cfgmod = _load_config()             # also reused below by the /api/settings routes
    cfg = export.load_env()             # .env: dev override for the 3 export roots (CLI-only for Plex now)
    ledger = _load_ledger()
    ledger.init(cfgmod.config_dir())    # <config_dir>/ledger.jsonl (ruling B1)
    settings = cfgmod.load()
    _migrate_env_roots_once(cfgmod, settings, cfg)
    settings = cfgmod.load()            # re-read: the roots migration may have just written roots
    _migrate_plex_env_once(cfgmod, settings, cfg)
    settings = cfgmod.load()            # re-read again: the Plex migration may have just written keys
    mapper = export.mapper_from_settings(settings, cfg)

    _NAME_OK = lambda c: c.isalnum() or c in " -_"

    def _sanitize_stem(s, cap=60):
        # Character filter + 60-char cap + "mix" fallback, EXACTLY what the m3u download
        # route has always applied to a seed title alone (never to a whole assembled
        # name) -- see expand_playlist_name's docstring for why that distinction is load
        # bearing.
        safe = "".join(c for c in (s or "") if _NAME_OK(c)).strip()[:cap]
        return safe or "mix"

    def _setting_flavor():
        """The stored 'how paths are written' choice, read fresh. Not a restart key, so
        a Preferences save takes effect on the very next export."""
        return cfgmod.load().get("path_flavor") or "unc"

    def expand_playlist_name(template, seed_title, artist=None):
        """One shared expander for all three playlist-naming routes (contract
        CONNECT_2026-09-20 §G): download .m3u8, save-to-folder, copy-to-folder. {seed}
        and {artist} are sanitized and capped BEFORE they are substituted into the
        template -- this is what keeps the default template "like-{seed}" byte-identical
        to the name Attune has always written for every seed: capping the ASSEMBLED name
        afterward would truncate the literal "like-" prefix off a title already at the
        60-char limit, five characters nobody exporting today has ever lost. The one
        filter pass over the assembled result, below, only removes illegal characters a
        CUSTOM template's own literal text might contain -- a no-op on the default
        template, whose only literal text ("like-") is already legal.

        It deliberately does NOT strip the assembled name. _sanitize_stem already strips
        the seed BEFORE capping it, so a title longer than 60 characters whose cap lands
        inside a run of spaces has always produced a name ending in those spaces. Ugly,
        and four tracks in the operator's own 21,255-track library hit it (measured
        2026-09-20 against a scratch copy: "Mendelssohn - Violin Concerto in E minor, Op.
        64 - Vivace Non Troppo" and three others). Tidying it here would silently rename
        four of his existing exports, which is exactly the drift the byte-identical rule
        exists to stop. The name stays as it has always been.
        """
        safe_seed = _sanitize_stem(seed_title)
        safe_artist = _sanitize_stem(artist) if artist else ""
        expanded = plexmatch.resolve_title(template, extra={"seed": safe_seed, "artist": safe_artist},
                                           strip=False)
        final = "".join(c for c in expanded if _NAME_OK(c))
        return final or "mix"
    # A candidate local root to SHOW in the UI when the operator has not set one. Never
    # applied to a rewrite (ruling (a), MORNING_REPORT §5.1) -- it exists so the notice on
    # a refused export can name a folder instead of only saying "not configured". '' when
    # the library has no single prefix, which is the honest answer often enough to matter.
    root_suggestion = export.suggest_local_root(eng.paths, settings.get("library_folders"))
    # How much of the library the configured local root actually covers. A root that is
    # SET but wrong (typed a level too deep, say) rewrites every path it does cover and
    # gets every one of them wrong -- refusing to guess cannot catch that, counting can.
    # Measured once here over the whole pool; a prefix test per track.
    root_coverage = mapper.coverage(eng.paths) if mapper.local_root else {"ok": 0, "total": len(eng.paths)}
    plex_holder = {}                    # lazily-built PlexExporter (indexes Plex on first
                                        # use); cleared whenever a Plex settings key
                                        # changes (POST /api/settings, /api/plex/test,
                                        # /api/plex/forget) -- contract E5.

    def _plex_configured():
        """Read fresh on every call: Plex can be tested and saved without a restart
        (contract CONNECT_2026-09-20 E5), so a bool computed once at startup would keep
        reporting "not configured" for the rest of the run even after Preferences ->
        Plex succeeds."""
        s = cfgmod.load()
        return bool(s.get("plex_url") and s.get("plex_token") and s.get("plex_machine_id")
                   and mapper.plex_root)

    DEDUP_FIELDS = ("song", "title", "file")   # what counts as a "duplicate"

    def _dupkey(path, field):
        m = eng.meta.get(path, {})
        if field == "song":
            return f"{(m.get('artist') or '').lower()}|{(m.get('title') or '').lower()}"
        if field == "title":
            return (m.get("title") or os.path.basename(path)).lower()
        if field == "file":
            return os.path.basename(path).lower()
        return None

    def _ban_args():
        """Tracks and artists the listener has thrown OUT of the mix.

        ban=<pool index>       repeatable, and comma-joined is accepted for compactness
        ban_artist=<name>      repeatable ONLY -- never comma-split, because artist names
                               legitimately contain commas ("Earth, Wind & Fire").
        Raises ValueError on a malformed index (caller returns 400).
        """
        ban_i = set()
        for raw in request.args.getlist("ban"):
            for part in raw.split(","):
                part = part.strip()
                if not part:
                    continue
                bi = int(part)                       # ValueError -> 400 upstream
                if 0 <= bi < len(eng.paths):
                    ban_i.add(bi)
        ban_art = {a.strip().lower() for a in request.args.getlist("ban_artist") if a.strip()}
        return ban_i, ban_art

    def _drop_banned(picks, ban_i, ban_art):
        """Filter banned tracks/artists out of a list of pool PATHS."""
        if not ban_i and not ban_art:
            return picks
        out = []
        for p in picks:
            pi = eng.idx.get(p)
            if pi is None or pi in ban_i:
                continue
            if ban_art and (eng.artist[pi] or "").strip().lower() in ban_art:
                continue
            out.append(p)
        return out

    def _banned_headroom(pool_size, ban_i, ban_art):
        """Over-fetch so a ban REPLACES a track instead of shortening the mix. Banning an
        artist can remove many picks at once, so headroom scales rather than adding a
        fixed pad. Capped: eng.mix() ranks the whole pool anyway, the cost is the walk."""
        if not ban_i and not ban_art:
            return pool_size
        return min(max(pool_size * 3, pool_size + 60), 400)

    # ---- collections and the fit line (2026-09-30) -------------------------------
    # A collection is a saved subset of the library (web/collections.py), applied to
    # every walk as a mask over the one full-library pool. The fit line turns the
    # asked-for count into a MAXIMUM: the walk stops when the next-best song sits
    # below it. Both are per-request, sent by the window like the dials are; nothing
    # here is server-side state. With neither sent, every route answers exactly as
    # it did before, which is what the byte-identical regression gate relies on.
    coll_holder = {"resolver": None}     # filled when collections.py registers, below

    def _collection_only_arg(source=None):
        """(mask, info) from ?collection=<id> (or a POST body's "collection"). No
        collection means the full library. Raises ValueError on an unknown id."""
        src = source if source is not None else request.args
        cid = str(src.get("collection") or "").strip()
        if not cid:
            return None, {"id": "", "name": "Full library", "size": len(eng.paths),
                          "missing": 0}
        r = coll_holder["resolver"]
        m, info = r.mask(cid) if r is not None else (None, None)
        if m is None:
            raise ValueError(f"no collection called {cid!r}")
        return m, info

    # ---- the mix filter (2026-12-19, TODO.md row 75) ---------------------------------
    # "Only songs where": a rule set in the shape auto-playlists already use
    # (web/smartlists.py), sent with the request as rules=<json>. It marks the songs a pick
    # may come from BEFORE any picking, the way a collection does, so a seed that sits far
    # from the rule still gets a full list (a filter applied after ranking can come back
    # empty). Three things make it differ from a collection:
    #   - the seed is never tested against it: it only supplies the sound. The rows that
    #     head a list and do not pass are named in collection.filter.outside, so the window
    #     can mark them and leave them out of what is saved or sent;
    #   - an ingredient that tests the same thing as the rule gets no say for that request
    #     (FILTER_SILENCES): under "year is 2011 or more" the year ingredient would fill the
    #     list with 2011, the nearest allowed year, whatever it sounds like;
    #   - nothing is stored: the rule is evaluated on each request.
    # With no rules sent every route answers exactly as it did before.
    FILTER_SILENCES = {"year": "era", "genre": "genre"}

    def _rules_arg(source=None):
        """The rule set sent with this request, or None. Raises ValueError on a bad one."""
        src = source
        if src is None:
            src = request.args if request.args.get("rules") else (request.get_json(silent=True) or {})
        raw = src.get("rules") if hasattr(src, "get") else None
        if not raw:
            return None
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raise ValueError("rules must be a rule set in JSON")
        if not isinstance(raw, dict) or not isinstance(raw.get("conditions") or [], list):
            raise ValueError("rules must be a rule set with a list of conditions")
        # Every rule is tried against every song while the window waits, and a GET can be
        # sent by anything that can reach this address: 700 rules held a 21,183-song
        # library for 19 to 28 seconds (ISSUES.md row 172). An auto-playlist kept in the
        # library is not sent this way and has no limit.
        smartlists.check_size(raw)
        return raw if raw.get("conditions") else None

    def _collection_arg(source=None):
        """(mask, info) for this request: the collection if one is named, narrowed by the
        mix filter if rules are sent. No collection and no rules means the full library
        (mask None). The collection's own mask is remembered for _seed_outside, which holds
        a seed to the collection and never to the filter."""
        cmask, info = _collection_only_arg(source)
        g.attune_seed_mask = cmask
        g.attune_filter = None
        rules = _rules_arg(source)
        if rules is None:
            return cmask, info
        fmask = np.zeros(len(eng.paths), dtype=bool)
        idxs = [i for i in smartlists.evaluate(lib, rules) if i < len(fmask)]
        fmask[idxs] = True
        mask = fmask if cmask is None else (cmask & fmask)
        words = smartlists.describe(rules)
        silenced = sorted(FILTER_SILENCES[f] for f in smartlists.fields_used(rules) if f in FILTER_SILENCES)
        info = dict(info)
        info["filter"] = {"words": words, "leaves": int(mask.sum()), "of": int(info["size"]),
                          "silenced": silenced, "outside": []}
        info["name"] = f"songs where {words}" if not info["id"] else f"{info['name']}, where {words}"
        info["size"] = int(mask.sum())
        g.attune_filter = (fmask, info["filter"])
        return mask, info

    def _fit_arg(source=None, clap_only=False):
        """The fit line for this request, or None for today's quota behaviour.
        max=1 turns the count into a maximum at the PROVISIONAL default line
        (hybrid.FIT_LINE_DEFAULT, or CLAP_LINE_DEFAULT for the CLAP-only walks);
        min_fit=<0..1> moves the line. No flag, no line: the regression gate and
        every older caller send none. Raises ValueError on a bad number."""
        src = source if source is not None else request.args
        if str(src.get("max") or "").lower() not in ("1", "true", "on"):
            return None
        # the engine knows where the line sits for this library: the scale it scores on and
        # the weights its fingerprints came from both move it (hybrid.FIT_LINE_SOUND)
        default = (getattr(eng, "clap_line", hybrid.CLAP_LINE_DEFAULT) if clap_only
                   else getattr(eng, "fit_line", hybrid.FIT_LINE_DEFAULT))
        raw = src.get("min_fit")
        if raw in (None, ""):
            return default
        v = float(raw)
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError("min_fit must be a number between 0 and 1")
        return max(0.0, min(1.0, v))

    def _floor_arg(source, size, min_fit):
        """How many songs a walk with a line still takes, past the line if it must, so
        a list is never empty (2026-10-02, TODO.md row 51). `floor=<0..1>` is the share
        of the count asked for; absent, hybrid.FLOOR_SHARE. None without a line: a
        quota walk has no floor to keep. floor=0 switches it off, which is the
        behaviour before 2026-10-02 (none with a reason)."""
        if min_fit is None:
            return None
        src = source if source is not None else request.args
        raw = src.get("floor")
        share = hybrid.FLOOR_SHARE if raw in (None, "") else float(raw)
        if share != share or share in (float("inf"), float("-inf")):
            raise ValueError("floor must be a number between 0 and 1")
        share = max(0.0, min(1.0, share))
        if share <= 0:
            return None
        return max(1, int(math.ceil(size * share)))

    def _scale_floor(floor, size, want):
        """The walk's floor when it is asked for `want` songs so that `size` survive
        bans and dedup: the floor plus the same headroom, never more than the ask. The
        songs carried past the line are a TAIL the caller uses only when too few
        fitting songs survive; see _build_mix."""
        if floor is None or want <= size:
            return floor
        return min(want, floor + (want - size))

    def _split_carried(report, picks):
        """(fitting picks, carried picks): the walk's list split by its own past_line."""
        carried_ids = {j for j, _ in (report.get("past_line") or [])}
        if not carried_ids:
            return picks, []
        return ([p for p in picks if eng.idx.get(p) not in carried_ids],
                [p for p in picks if eng.idx.get(p) in carried_ids])

    def _past_delivered(report, picks):
        """Keep only the carried (past the line) songs that are on the list delivered,
        so the sentence and the window's marks describe the list on screen."""
        delivered = {eng.idx[p] for p in picks if p in eng.idx}
        report["past_line"] = [(j, f) for j, f in (report.get("past_line") or [])
                               if j in delivered]

    def _seed_outside(mask, *seeds):
        """The first seed index that is not in the collection, or None. A seed becomes
        row one of the playlist, so a seed from outside the collection would put a
        song from outside it into the list."""
        # The filter never refuses a seed; it only notes which of them do not pass, for the
        # window to mark (see the mix filter block above).
        flt = getattr(g, "attune_filter", None)
        if flt is not None:
            fmask, finfo = flt
            for s in seeds:
                if not fmask[s] and int(s) not in finfo["outside"]:
                    finfo["outside"].append(int(s))
            mask = getattr(g, "attune_seed_mask", None)      # the collection alone
        if mask is None:
            return None
        for s in seeds:
            if not mask[s]:
                return s
        return None

    def _stop_info(report, requested, returned, cinfo, min_fit):
        """_stop_info_plain, and under a mix filter that leaves fewer songs than were asked
        for, the sentence opens by saying so: the filter is never the silent reason a list
        is short."""
        out = _stop_info_plain(report, requested, returned, cinfo, min_fit)
        f = cinfo.get("filter")
        if f is not None and f["leaves"] < requested:
            n = f["leaves"]
            out["sentence"] = (f"Only {n:,} song{'' if n == 1 else 's'} pass{'es' if n == 1 else ''} "
                               f"the filter ({f['words']}). " + out["sentence"])
        return out

    def _stop_info_plain(report, requested, returned, cinfo, min_fit):
        """Why the list stopped where it did, in one plain sentence plus the numbers
        behind it. Pool size sits beside every number (LAW 3). `report` is the
        engine walk's own account (hybrid._walk); None when the engine has no line."""
        pool, name = cinfo["size"], cinfo["name"]
        where = f"{name} ({pool:,} song{'' if pool == 1 else 's'})"

        def _song(t):
            if not t:
                return None
            j, fit = t
            return {"i": int(j), "label": labels[int(j)], "fit": round(float(fit), 3)}

        out = {"requested": requested, "returned": returned, "pool": pool,
               "collection": name, "line": min_fit, "provisional": min_fit is not None,
               "weakest_kept": None, "strongest_left": None}
        if min_fit is None:
            out["reason"] = "quota"
            out["sentence"] = (f"{returned} of {requested} asked for, from {where}. "
                               f"Stop when songs stop fitting is off, so the count is a quota.")
            return out
        if report is None or "stopped" not in report:
            out["reason"] = "no_line"
            out["sentence"] = (f"{returned} of {requested} from {where}. This engine has no "
                               f"fit line, so the count is a quota.")
            return out
        wk, sl = _song(report.get("weakest_kept")), _song(report.get("strongest_left"))
        # When Radio's coins passed over songs that fit, the strongest song left out is
        # the best of THOSE, not the first song below the line (Codex, round two).
        if report.get("coin_skipped") and report.get("coin_left"):
            sl = _song(report["coin_left"])
            sl["passed_over"] = True
        out["weakest_kept"], out["strongest_left"] = wk, sl
        line = f"the provisional fit line of {min_fit:.2f}"
        stopped = report.get("stopped")
        skipped = report.get("skipped_stops")
        if skipped is not None:                      # an adventure path
            ran_out = report.get("ran_out")
            if skipped:
                out["reason"] = "fit"
                out["sentence"] = (f"{returned} stops instead of {requested}: {skipped} had no song in "
                                   f"{where} within {line} of the path"
                                   + (f"; nearest left out, {sl['label']} at {sl['fit']:.3f}" if sl else "")
                                   + (f", and {where} then ran out of unused songs." if ran_out else "."))
            elif ran_out:
                # the pool had fewer unused songs than stops asked for (cold reader,
                # round two: this used to read "All N stops")
                out["reason"] = "exhausted"
                out["sentence"] = (f"Only {returned} stop{'s' if returned != 1 else ''} of {requested}: {where} ran out of unused songs "
                                   f"before the path reached its end.")
            else:
                out["reason"] = "size"
                out["sentence"] = (f"All {requested} stops, from {where}"
                                   + (f"; the farthest stop kept sits at {wk['fit']:.3f}, line {min_fit:.2f} (provisional)." if wk else "."))
            return out
        # The floor (2026-10-02): songs taken past the line so the list is never empty.
        # Listed by index for the window to mark; the sentence says how many fit and
        # how many were carried past the line.
        past = report.get("past_line") or []
        out["past_line"] = [{"i": int(j), "fit": round(float(f), 3)} for j, f in past]
        out["floor"] = report.get("floor")
        out["passed_over"] = report.get("coin_skipped") or 0
        if past:
            first = _song(past[0])
            fit_n = max(0, returned - len(past))
            thinned = report.get("coin_skipped") or 0
            back = report.get("coin_taken") or 0
            out["reason"] = "floor"
            out["sentence"] = (f"{fit_n} of {requested} fit the line of {min_fit:.2f} in {where}; "
                               f"{len(past)} more past it keep the mix going, marked in the list"
                               + (f" (the first, {first['label']}, at {first['fit']:.3f})" if first else "")
                               + "."
                               + (f" Radio's variety passed over {thinned} that fit"
                                  + (f", {back} of them taken back for the floor" if back else "")
                                  + "." if thinned else ""))
            return out
        # The walk over-fetches for dedup, bans and the near-twin re-pick, so it can
        # meet the line AFTER it already had enough: that is a full list, not a short
        # one, and is judged first.
        if returned >= requested:
            stopped = "size"
        thinned = report.get("coin_skipped") or 0
        out["passed_over"] = thinned
        bl = _song(report.get("strongest_left"))      # the first song below the line
        if returned == 0 and thinned:
            # Radio's variety coin passed over songs that DID fit; "none fit" would be
            # untrue. Say what happened.
            out["reason"] = "thinned"
            out["sentence"] = (f"Radio's variety passed over {thinned} song{'s' if thinned != 1 else ''} "
                               f"that fit in {where}"
                               + (f", the best being {sl['label']} at {sl['fit']:.3f}," if sl else ",")
                               + " and nothing else fits"
                               + (f"; the next, {bl['label']}, sits at {bl['fit']:.3f}, below {line}." if bl else "."))
        elif returned == 0:
            out["reason"] = "none_fit" if stopped == "fit" else "empty"
            if sl:
                out["sentence"] = (f"No song in {where} fits this seed under the current recipe: "
                                   f"the closest, {sl['label']}, sits at {sl['fit']:.3f}, below {line}.")
            else:
                out["sentence"] = f"Nothing in {where} could be taken for this seed."
        elif stopped == "fit":
            out["reason"] = "fit"
            # Radio's coins can pass over songs that fit before the walk meets the
            # line; then the shortfall is the variety, not the line, and the sentence
            # must say so (raised by both auditors, 2026-09-30).
            if thinned:
                out["sentence"] = (f"Stopped at {returned} of {requested}: Radio's variety passed over {thinned} "
                                   f"songs in {where} that fit"
                                   + (f", the best being {sl['label']} at {sl['fit']:.3f}," if sl else ",")
                                   + (f" and the next song, {bl['label']}, sits at {bl['fit']:.3f}, below {line}." if bl else " and nothing else fits.")
                                   + (f" Weakest kept: {wk['label']} at {wk['fit']:.3f}." if wk else ""))
            else:
                out["sentence"] = (f"Stopped at {returned} of {requested}: the next-best song in {where}, "
                                   f"{sl['label']}, sits at {sl['fit']:.3f}, below {line}."
                                   + (f" Weakest kept: {wk['label']} at {wk['fit']:.3f}." if wk else ""))
        elif returned < requested and stopped == "size":
            out["reason"] = "trimmed"
            out["sentence"] = (f"{returned} of {requested}: the walk took its {report.get('walked', 'full')} "
                               f"that fit, then duplicates, near-twins or blocked songs were dropped; "
                               f"more may fit beyond the songs it looked at. From {where}.")
        elif returned < requested:
            out["reason"] = "exhausted"
            out["sentence"] = (f"Only {returned} of {requested}: {where} ran out of songs that could be "
                               f"taken (artist spacing, songs already used) before any fell below {line}."
                               + (f" Radio's variety passed over {thinned} that fit." if thinned else ""))
        else:
            out["reason"] = "size"
            nxt = (f"; next best left out for count, {sl['label']} at {sl['fit']:.3f}"
                   if sl and report.get("left_for") == "count" else "")
            out["sentence"] = (f"All {requested} asked for, from {where}"
                               + (f"; the weakest kept, {wk['label']}, sits at {wk['fit']:.3f}, line {min_fit:.2f} (provisional)" if wk else "")
                               + nxt + ".")
        return out

    # ---- the trace (2026-10-05): what the engine did, from its own records ---------
    # The walk keeps each song's place and score and names every song it reached and
    # did not take (hybrid._walk's report); the route adds what it did after the walk
    # (bans, duplicates, the near-twin re-pick, flow). _trace() turns that into one
    # structure the window draws. Nothing in it is inferred or generated: every count
    # is one the code kept, every song named is one the walk reached, and a stage the
    # code did not run is not listed. The MusicIP engine gets None: Attune cannot see
    # inside it and will not pretend to.
    TERM_LABELS = {"clap": "Sound fingerprint", "lib": "Timbre", "genre": "Genre tags",
                   "bpm": "Tempo", "era": "Year", "key": "Key", "artist": "Artist links",
                   "earfeel": "Earfeel", "loud": "Loudness"}

    def _recipe():
        """The score's ingredients as the engine holds them at this moment, with the
        weights in force (a request's dial overrides are applied by _with_weights, so
        this is read inside it). Only ingredients that act are listed: a weight of 0,
        or a term whose data this library lacks, is left out rather than shown as 0."""
        w = getattr(eng, "w", {}) or {}
        terms = []
        for k in ("clap", "lib", "genre", "bpm", "era", "key", "artist", "earfeel", "loud"):
            wk = float(w.get(k) or 0.0)
            if not wk:
                continue
            if k == "lib" and not getattr(eng, "use_lib", False):
                continue
            if k == "earfeel" and getattr(eng, "earfeel", None) is None:
                continue
            if k == "artist" and not getattr(eng, "similar", None):
                continue
            if k == "loud" and getattr(eng, "lufs", None) is None:
                continue
            label = TERM_LABELS[k]
            if k == "clap" and getattr(eng, "clap_space", "raw") == "head":
                label += (" (through the MusicIP-taught head)"
                          if getattr(eng, "profile", "v2") == "musicip"
                          else " (through the trained head)")
            terms.append({"id": k, "label": label, "weight": round(wk, 3)})
        return {"profile": getattr(eng, "profile", "v2"),
                "fusion": getattr(eng, "fusion", "raw"),
                "space": getattr(eng, "clap_space", "raw"), "terms": terms}

    # The verdict (2026-10-05). The mix header used to read "41 of 100 fit the line of
    # 0.54" and "the first song at 0.539", which told a listener nothing about what the
    # line is or what the number means.
    # The same facts in a listener's words, three parts in this order: what the number
    # means (a count of songs you own, or a share of a twin's score), what it did to the
    # list, which control changes it. Every number stays in the trace; this only words it,
    # and a clause is written only when the count behind it was kept. The window shows
    # the headline and body over the list and the levers as buttons.
    def _share(f):
        """Fit as a listener reads it: the share of the score an identical song would get."""
        return f"{int(round(float(f) * 100))}%"

    def _gap_words(f, line):
        """How far under the cut-off a song sat, in words, never in a third decimal."""
        d = float(line) - float(f)
        return "by a hair" if d <= 0.02 else ("by a little" if d <= 0.10 else "by a long way")

    def _against_line(f, line):
        """A song's share beside the cut-off, or, when the two round to the same number,
        one phrase that says which side it fell on."""
        a, b = _share(f), _share(line)
        if a == b:
            return f"just under the cut-off of {b}" if float(f) < float(line) else f"right at the cut-off of {b}"
        return f"{a} of a twin's score; the cut-off is {b}"

    def _title_of(j):
        """The song's title alone for a headline; the label carries the artist too."""
        try:
            t = eng.meta.get(eng.paths[int(j)], {}).get("title")
            return t or labels[int(j)]
        except Exception:
            return labels[int(j)]

    def _verdict(kind, reason, stop, seeds, cinfo, requested, delivered_n, n_fit, past_n,
                 first_past, counts, reach_depth, min_fit, left, votes=None, rank_map=None):
        stop = stop or {}
        report_rank = rank_map or {}
        where = cinfo["name"]
        own = "you own" if where == "Full library" else f"in {where}"
        if cinfo.get("filter") and not cinfo["id"]:       # a mix filter on the whole library
            own = f"where {cinfo['filter']['words']}"
        if kind == "blend" and len(seeds) >= 2:
            names = [_title_of(j) for j in seeds]
            like = f"{names[0]} and {names[1]}" if len(names) == 2 else f"{names[0]} and {len(names) - 1} more"
        elif kind == "steer":
            like = f"{_title_of(seeds[0])}, as steered" if seeds else "the steered target"
        elif kind == "radio":
            like = "the song playing"
        else:
            like = _title_of(seeds[0]) if seeds else "the seed"
        line_pct = _share(min_fit) if min_fit is not None else None
        wk, sl = stop.get("weakest_kept"), stop.get("strongest_left")
        n_art, n_rec = counts.get("artist", 0), counts.get("recording", 0)
        best_held = next((d for d in left if d.get("why") == "artist"), None)
        spacing = ""
        if n_art:
            spacing = (f" On the way, {n_art} close song{'s were' if n_art != 1 else ' was'} held back so no "
                       f"artist repeats within three songs")
            if n_rec:
                spacing += f", and {n_rec} because the same recording was already on the list"
            if best_held:
                spacing += f"; the closest of them was {best_held['label']}"
            spacing += "."
        elif n_rec:
            spacing = f" {n_rec} song{'s were' if n_rec != 1 else ' was'} held back because the same recording was already on the list."
        levers = []

        def lever(i, label):
            levers.append({"id": i, "label": label})

        def plural(n, one, many):
            return one if n == 1 else many

        headline, body = "", ""
        if stop.get("skipped_stops") is not None or kind == "adventure":
            # the songs between the two ends; delivered_n also holds the ending song, which
            # read "99 stops of 98" on a full path
            n_stops = stop.get("returned", delivered_n)
            headline = f"{n_stops} stop{plural(n_stops, '', 's')} of {requested}."
            body = stop.get("sentence") or ""
        elif kind == "radio":
            reached = reach_depth or 0
            headline = (f"Radio found {n_fit} that fit {like}, out of the {reached:,} closest it checked."
                        if min_fit is not None else f"Radio took the {delivered_n} closest to {like}.")
            if past_n:
                body = f"The batch of {delivered_n} is filled {past_n} past the cut-off so the queue keeps going."
            if counts.get("variety") or counts.get("energy"):
                n = counts.get("variety", 0) + counts.get("energy", 0)
                body += (f" Radio passed over {n} {'fitting ' if min_fit is not None else ''}song{plural(n, '', 's')} "
                         f"on purpose, for variety and a steady loudness.")
            lever("variety", "Variety")
        elif reason in ("quota", "no_line"):
            headline = f"{delivered_n} of {requested}, as asked."
            body = ("Stop when songs stop fitting is off, so the count is a quota." if reason == "quota"
                    else "This engine has no cut-off, so the count is a quota.") + spacing
            lever("line", "Turn the cut-off on")
        elif reason == "floor":
            if n_fit:
                headline = f"Only {n_fit} song{plural(n_fit, '', 's')} {own} sound{plural(n_fit, 's', '')} enough like {like}."
            else:
                headline = f"Nothing {own} sounds enough like {like}."
            body = (f"You asked for {requested}. Attune kept going to {delivered_n} so you have something to play; "
                    f"the {past_n} marked ~ {plural(past_n, 'is', 'are')} past the cut-off.")
            if first_past:
                body += (f" The best of those, {first_past['label']}, missed it {_gap_words(first_past['fit'], min_fit)} "
                         f"({_against_line(first_past['fit'], min_fit)}).")
            body += spacing
            lever("line", "Lower the cut-off")
            if delivered_n < requested:
                lever("count", f"Ask for {delivered_n} instead")
        elif reason == "fit":
            if counts.get("variety") or counts.get("energy"):
                n = counts.get("variety", 0) + counts.get("energy", 0)
                headline = f"Radio skipped {n} fitting song{plural(n, '', 's')} for variety's sake."
                body = (f"{delivered_n} of {requested} taken." + (f" The best it skipped was {sl['label']}." if sl else "")
                        + " Below those, nothing else fits.")
                lever("variety", "Turn Variety down")
            else:
                headline = f"{delivered_n} song{plural(delivered_n, '', 's')} {own} sound{plural(delivered_n, 's', '')} enough like {like}."
                body = f"You asked for {requested}."
                if sl:
                    body += (f" The next closest, {sl['label']}, missed the cut-off {_gap_words(sl['fit'], min_fit)} "
                             f"({_against_line(sl['fit'], min_fit)}).")
                body += spacing
                lever("line", "Lower the cut-off")
                lever("count", f"Ask for {delivered_n} instead")
        elif reason == "size":
            headline = f"All {delivered_n} sound enough like {like}."
            if wk and wk.get("i") is not None:
                r = None
                try:
                    r = (report_rank or {}).get(int(wk["i"]))
                except Exception:
                    r = None
                body = (f"Even the last one in, {wk['label']}, "
                        + (f"is closer to {like} than all but {int(r) - 2:,} other songs {own} " if r and int(r) > 2 else "")
                        + f"({_share(wk['fit'])} of a twin's score).")
            body += spacing
            lever("count", "Ask for more")
        elif reason in ("none_fit", "empty"):
            headline = f"Nothing {own} sounds enough like {like}."
            if sl:
                body = f"The nearest, {sl['label']}, scores {_against_line(sl['fit'], min_fit)}."
            else:
                body = "Nothing could be taken for this seed."
            if counts.get("variety") or counts.get("energy"):
                n = counts.get("variety", 0) + counts.get("energy", 0)
                body += f" Radio passed over {n} that fit, for variety's sake."
            lever("line", "Lower the cut-off")
        elif reason == "exhausted":
            headline = f"Only {delivered_n}: the rest close enough are by artists already on the list."
            body = (f"No artist repeats within three songs" + (f"; {n_art} songs were held back for that" if n_art else "")
                    + (f", and {n_rec} because the same recording was already on the list" if n_rec else "") + ".")
            if counts.get("variety") or counts.get("energy"):
                n = counts.get("variety", 0) + counts.get("energy", 0)
                body += f" Radio also passed over {n} that fit."
        elif reason == "trimmed":
            n_dup = counts.get("duplicate", 0) + counts.get("near-twin", 0)
            n_gone = counts.get("removed", 0) + counts.get("blocked", 0)
            headline = f"{delivered_n} of {requested}."
            parts = []
            if n_dup:
                parts.append(f"{n_dup} came out as {plural(n_dup, 'a duplicate', 'duplicates')} or near-twins of songs already on the list")
            if n_gone:
                parts.append(f"{n_gone} {plural(n_gone, 'was', 'were')} removed or by a blocked artist")
            body = ("; ".join(parts) + ". " if parts else "") + f"More may fit; Attune looked at the closest {reach_depth:,} and stopped."
        else:
            headline = f"{delivered_n} of {requested}."
            body = stop.get("sentence") or ""
        if kind == "steer" and min_fit is not None:
            v = votes or {}
            nl, nd = len(v.get("liked") or []), len(v.get("disliked") or [])
            body += (f" After a vote the list is judged on fingerprint closeness alone, so the cut-off is {line_pct}"
                     f" (+{nl} More like this, -{nd} Less like this).")
            lever("undo", "Clear the votes")
        lever("magic", "Show the magic")
        return {"headline": headline, "body": body.strip(), "levers": levers, "like": like}

    def _trace(kind, report, picks_i, requested, cinfo, min_fit, stop=None, head=(),
               seeds=(), votes=None, flow=False, variety=False, walk_asked=None):
        """One account of how this list came to be. `picks_i` are the pool indices the
        route delivers (without the seeds); `head` the songs the window pins in front
        of them (the seed, a Blend's seeds), so the transitions run over the list as
        shown. See the note above TERM_LABELS for what this is and is not."""
        if report is None:
            return None
        pool = cinfo["size"]
        ceiling = float(report.get("ceiling") or 1.0) or 1.0
        rank = report.get("rank") or {}
        score = report.get("score") or {}
        fit = report.get("fit") or {}
        past = {int(j) for j, _ in (report.get("past_line") or [])}
        delivered = [int(j) for j in picks_i]
        dset = set(delivered)

        def _fit_of(j, sc):
            if j in fit:
                return float(fit[j])
            return (float(sc) / ceiling) if sc is not None else None

        songs = {}
        for j in delivered:
            sc = score.get(j)
            f = _fit_of(j, sc)
            songs[j] = {"rank": rank.get(j),
                        "score": round(float(sc), 4) if sc is not None else None,
                        "fit": round(f, 3) if f is not None else None,
                        "past": j in past}
        # every song the walk reached and did not deliver, best first, with the reason
        left, seen = [], set()

        def _leave(j, place, sc, why, f=None):
            j = int(j)
            if j in dset or j in seen:
                return
            seen.add(j)
            if f is None:
                f = _fit_of(j, sc)
            left.append({"i": j, "label": labels[j], "rank": place,
                         "fit": round(float(f), 3) if f is not None else None, "why": why})
        for j, place, sc, why in (report.get("dropped") or []):
            _leave(j, place, sc, why)
        for j, why in (report.get("post") or []):
            if j is not None:
                _leave(j, rank.get(int(j)), score.get(int(j)), why)
        for j, place, sc in (report.get("next") or []):
            f = _fit_of(int(j), sc)
            _leave(j, place, sc, "line" if (min_fit is not None and f is not None
                                           and f < min_fit) else "count")
        for key in ("strongest_left", "coin_left"):
            t = report.get(key)
            if t:
                j, f = t
                _leave(j, rank.get(int(j)), score.get(int(j)),
                       "variety" if key == "coin_left" else
                       ("line" if (min_fit is not None and f < min_fit) else "count"),
                       f=f)
        left.sort(key=lambda d: (-(d["fit"] if d["fit"] is not None else -9), d["rank"] or 1e9))
        left = left[:40]
        # The field (2026-10-05, TODO.md row 58): every song the walk reached, in rank
        # order, each with what happened to it, so the window can show the population
        # behind each number instead of a count. Statuses: kept, kept-past (on the list,
        # taken past the line), carried (taken past the line, not needed), then the
        # walk's own reasons (artist, recording, variety, energy), the route's (removed,
        # blocked, duplicate, near-twin), count (taken, cut for the count), next (the
        # ten it would have reached next). Capped at 600 rows: the walk asks for at
        # most 400 and passes over what it passes over; a run that reaches further is
        # cut at the tail, which is the least fitting end.
        status = {}
        for j in rank:
            status[int(j)] = "kept" if int(j) in dset else "carried"
        for j in past:
            status[j] = "kept-past" if j in dset else "carried"
        for j, _place, _sc, why in (report.get("dropped") or []):
            status[int(j)] = why
        for j, why in (report.get("post") or []):
            if j is not None and int(j) not in dset:
                status[int(j)] = why
        for j in rank:
            if int(j) not in dset and status.get(int(j)) == "carried" and int(j) not in past:
                status[int(j)] = "count"
        field = []
        dscore = {int(j): sc for j, _pl, sc, _w in (report.get("dropped") or [])}
        for j, st in status.items():
            sc = score.get(j, dscore.get(j))
            f = _fit_of(j, sc)
            field.append({"i": j, "label": labels[j], "rank": rank.get(j) or next(
                (pl for jj, pl, _s, _w in (report.get("dropped") or []) if int(jj) == j), None),
                "fit": round(f, 3) if f is not None else None, "status": st})
        for j, place, sc in (report.get("next") or []):
            if int(j) not in status:
                f = _fit_of(int(j), sc)
                field.append({"i": int(j), "label": labels[int(j)], "rank": place,
                              "fit": round(f, 3) if f is not None else None, "status": "next"})
        field.sort(key=lambda d: (d["rank"] or 1e9))
        field = field[:600]
        reach_depth = max([(d["rank"] or 0) for d in field if d["status"] != "next"] or [0])
        counts = {}
        for d in (report.get("dropped") or []):
            counts[d[3]] = counts.get(d[3], 0) + 1
        for _j, why in (report.get("post") or []):
            counts[why] = counts.get(why, 0) + 1

        # the chain of stages, in the order the code ran them, with the count that
        # left each one; `on` marks the stage that decided where the list ended
        reason = (stop or {}).get("reason")
        n_seeds = len(seeds)
        if kind == "blend":
            first = {"id": "seeds", "n": n_seeds, "label": f"{n_seeds} seeds blended",
                     "note": "ranked against the seeds' shared centre, sound alone"}
        elif kind == "adventure":
            first = {"id": "seeds", "n": 2, "label": "from one song to another",
                     "note": f"{max(requested, 0)} stops along the straight line between them, sound alone"}
        elif kind == "steer":
            v = votes or {}
            first = {"id": "seeds", "n": n_seeds,
                     "label": f"steered +{len(v.get('liked') or [])} -{len(v.get('disliked') or [])}",
                     "note": "the seed's sound pulled toward the liked songs and away from the disliked"}
        elif kind == "radio":
            first = {"id": "seeds", "n": 1, "label": "from the song playing",
                     "note": "the next batch for the queue"}
        else:
            first = {"id": "seeds", "n": n_seeds or 1, "label": "1 seed",
                     "note": "every song in the pool scored against it"}
        stages = [first,
                  {"id": "pool", "n": pool, "label": f"{pool:,} in {cinfo['name']}",
                   "note": f"{pool:,} songs the walk could choose from, every one scored"}]
        # the walk runs before the line can stop it: it looks at candidates best first,
        # passes over some (same artist within 3, the same recording, radio's coins),
        # and the line ends it; so the stages sit in that order
        reached = len(rank) + len(report.get("dropped") or [])
        walk_note = []
        if counts.get("artist"):
            walk_note.append(f"{counts['artist']} passed over, same artist within 3")
        if counts.get("recording"):
            walk_note.append(f"{counts['recording']} the same recording twice")
        if counts.get("variety") or counts.get("energy"):
            walk_note.append(f"Radio's coins passed over {counts.get('variety', 0) + counts.get('energy', 0)}")
        stages.append({"id": "walk", "n": reached, "label": f"looked at {reached:,}",
                       "note": "best first; " + ("; ".join(walk_note) or "nothing passed over on the way")})
        if min_fit is not None:
            n_fit = sum(1 for j, f in fit.items() if f >= min_fit)
            stages.append({"id": "line", "n": n_fit, "label": f"{n_fit} fit the line {min_fit:.2f}",
                           "note": f"{n_fit} of the songs taken sit at or above the fit line"
                           + (f"; {len(past)} taken past it so the list is not empty" if past else "")})
        else:
            stages.append({"id": "line", "n": None, "label": "count is a quota",
                           "note": "no fit line: the list is filled to the count asked for"})
        post_note = []
        if counts.get("removed"):
            post_note.append(f"{counts['removed']} removed by you")
        if counts.get("blocked"):
            post_note.append(f"{counts['blocked']} by a blocked artist")
        if counts.get("duplicate"):
            post_note.append(f"{counts['duplicate']} duplicates")
        if variety:
            post_note.append(f"{counts.get('near-twin', 0)} near-twins set aside for variety")
        if post_note:
            stages.append({"id": "after", "n": len(delivered), "label": f"thinned to {len(delivered)}",
                           "note": "; ".join(post_note)})
        if flow:
            stages.append({"id": "flow", "n": len(delivered), "label": "arranged for flow",
                           "note": "each song placed after the one it sounds closest to"})
        stages.append({"id": "result", "n": len(delivered),
                       "label": f"{len(delivered)} of {requested}",
                       "note": (stop or {}).get("sentence") or ""})
        decider = {"size": "result", "quota": "result", "fit": "line", "floor": "line",
                   "none_fit": "line", "thinned": "walk", "exhausted": "pool",
                   "trimmed": "after", "empty": "pool", "no_line": "result"}.get(reason, "result")
        for st in stages:
            st["on"] = st["id"] == decider

        # how each song leads into the next, over the list as the window shows it: the
        # cosine between neighbours in the space the engine scores in
        order_i = [int(j) for j in head] + delivered
        trans = []
        if len(order_i) >= 2 and getattr(eng, "X", None) is not None and len(eng.X):
            try:
                M = eng._clap_matrix(getattr(eng, "clap_space", "raw")) if kind == "mix" else eng.X
                rows = M[order_i].astype(np.float64)
                trans = [round(float(rows[k] @ rows[k + 1]), 3) for k in range(len(order_i) - 1)]
            except Exception:
                trans = []
        if kind in ("blend", "adventure", "steer"):
            recipe = {"profile": getattr(eng, "profile", "v2"), "fusion": "raw", "space": "raw",
                      "terms": [{"id": "clap", "label": "Sound fingerprint", "weight": 1.0}],
                      "sound_only": True}
        else:
            recipe = report.get("recipe") or _recipe()
        # the loudness axis Radio's arc steers by, per song on the list, for the arc view;
        # and for a plain mix, which ingredient carried the list: each term's mean weighted
        # say over the delivered songs, as a share
        energy = {}
        if getattr(eng, "energy", None) is not None:
            for j in [int(x) for x in head] + delivered:
                if 0 <= j < len(eng.energy):
                    e = float(eng.energy[j])
                    energy[j] = None if e != e else round(e, 2)
        say = {}
        if kind == "mix" and seeds and delivered and hasattr(eng, "_terms"):
            try:
                si = int(seeds[0])
                for name, wk, g in eng._terms(si):
                    contrib = wk * eng._fuse(g)
                    say[name] = float(np.mean(np.abs(contrib[delivered])))
                tot = sum(say.values()) or 1.0
                say = {k: round(v / tot, 3) for k, v in say.items()}
            except Exception:
                say = {}
        n_lib = int(getattr(eng, "library_total", 0) or 0) or None
        n_taken = len(rank)
        n_fit = sum(1 for j, f in fit.items() if f >= min_fit) if min_fit is not None else n_taken
        funnel = [{"id": "lib", "n": n_lib, "label": "in the library",
                   "note": "everything Attune holds; the Library view"}] if n_lib else []
        funnel += [
            {"id": "pool", "n": pool, "label": "to choose from" if cinfo["name"] == "Full library" else f"in {cinfo['name']}",
             "note": (f"{pool:,} mixable songs, every one scored against the seed" if cinfo["name"] == "Full library"
                      else f"{pool:,} songs pass the filter ({cinfo['filter']['words']}), every one scored" if cinfo.get("filter")
                      else f"the collection {cinfo['name']}: {pool:,} songs, every one scored")},
            {"id": "reach", "n": len([d for d in field if d["status"] != "next"]), "label": "looked at, best first",
             "note": f"Attune stopped looking at #{reach_depth:,}; every song ranked past it was never considered"},
            {"id": "taken", "n": n_taken, "label": "taken by the walk",
             "note": "; ".join(walk_note) if walk_note else "nothing passed over on the way"},
        ]
        if min_fit is not None:
            funnel.append({"id": "fit", "n": n_fit, "label": f"fit the line {min_fit:.2f}",
                           "note": (f"{len(past)} filled in past the cut-off ({int(round(min_fit * 100))}%) so the list is not empty"
                                    if past else f"the cut-off ({int(round(min_fit * 100))}% of a twin's score) ended the walk")})
        funnel.append({"id": "list", "n": len(delivered), "label": f"on the list of {requested}",
                       "note": (stop or {}).get("sentence") or ""})
        # the verdict: the facts above in a listener's words (see _verdict)
        first_past = None
        if past:
            pf = [(int(j), float(f)) for j, f in (report.get("past_line") or [])]
            if pf:
                first_past = {"i": pf[0][0], "label": labels[pf[0][0]], "fit": round(pf[0][1], 3)}
        verdict = _verdict(kind, reason, stop, list(seeds), cinfo, requested, len(delivered),
                           n_fit if min_fit is not None else len(delivered), len(past), first_past,
                           counts, reach_depth, min_fit, left, votes, rank_map=rank)
        lit = {"size": "list", "quota": "list", "fit": "fit", "floor": "fit", "none_fit": "fit",
               "thinned": "taken", "exhausted": "pool", "trimmed": "list", "empty": "pool",
               "no_line": "list"}.get(reason, "list")
        for t in funnel:
            t["on"] = t["id"] == lit
        out = {"kind": kind, "recipe": recipe, "field": field, "reach_depth": reach_depth,
               "energy": energy, "say": say, "funnel": funnel, "verdict": verdict,
               "pool": pool, "collection": cinfo["name"], "line": min_fit,
               "floor": report.get("floor"), "ceiling": round(ceiling, 4),
               "requested": requested, "returned": len(delivered),
               "walk_asked": walk_asked, "decider": decider, "reason": reason,
               "stages": stages, "songs": songs, "left_out": left,
               "transitions": trans, "order": order_i,
               "seeds": [{"i": int(j), "label": labels[int(j)]} for j in seeds]}
        if kind == "blend" and seeds and delivered:
            # how close each delivered song sits to each seed, sound alone
            SV = eng.X[[int(j) for j in seeds]].astype(np.float64)
            C = eng.X[delivered].astype(np.float64) @ SV.T
            for r, j in enumerate(delivered):
                songs[j]["seeds"] = [round(float(x), 3) for x in C[r]]
        if kind == "steer" and votes and delivered:
            for key in ("liked", "disliked"):
                ids = [int(j) for j in (votes.get(key) or [])][:12]
                if not ids:
                    continue
                C = eng.X[delivered].astype(np.float64) @ eng.X[ids].astype(np.float64).T
                for r, j in enumerate(delivered):
                    songs[j].setdefault("votes", {})[key] = [round(float(x), 3) for x in C[r]]
            out["votes"] = {key: [{"i": int(j), "label": labels[int(j)]}
                                  for j in (votes.get(key) or [])][:12]
                            for key in ("liked", "disliked")}
        return out

    def _build_mix(i, size, field=None, variety=False, flow=False, bans=None,
                   mask=None, min_fit=None, report=None, floor=None):
        """Return (seed_path, picks). With a dedup field, over-fetch then collapse
        same-key tracks (and any that duplicate the seed), so you still get `size`.

        mask / min_fit / report (2026-09-30): the collection mask, the fit line and
        the walk's own account of why it stopped, handed straight to eng.mix(). With
        a line, the over-fetch below simply ends at the line, so dedup and MMR only
        ever choose among songs that fit, and fewer than `size` may come back.

        bans=(ban_i, ban_art): tracks/artists the listener removed. Applied to the raw
        candidate list BEFORE dedup/mmr/flow, with extra over-fetch, so a removal is
        backfilled from the next-best candidates rather than leaving a hole.

        variety=True: over-fetch a much larger candidate pool (up to 200; a 4x
        over-fetch like dedup uses isn't enough headroom for MMR to substitute
        genuinely different picks -- verified empirically) and pick the final
        `size` via eng.mmr() (MMR diversity re-ranking, lambda_=0.3 favors
        diversity over plain relevance) instead of plain top-N, trusting mix()'s
        relevance order (mmr's query=None mode). Composes with dedup: the
        field-collapse above runs first, so mmr only ever sees already-deduped
        candidates.

        flow=True: reorder the final `size` picks via eng.order_by_flow() (greedy
        nearest-neighbour on CLAP vectors) for smoother track-to-track transitions.
        Same set of tracks, different order -- applied last so it doesn't fight mmr.
        """
        seed = eng.paths[i]
        ban_i, ban_art = bans or (set(), set())
        if variety:
            pool_size = 200
        elif field:
            pool_size = min(size * 4, 200)
        else:
            pool_size = size
        pool_size = _banned_headroom(pool_size, ban_i, ban_art)
        # The floor is a share of the count delivered; the walk is asked for more than
        # the count (dedup, bans, variety), so the floor it is given scales the same
        # way, or bans and dedup strip the carried songs with nothing to backfill
        # them (cold reader, 2026-10-02).
        walk_floor = _scale_floor(floor, size, pool_size)
        rep = report if report is not None else {}
        picks = eng.mix(seed, size=pool_size, allowed=mask, min_fit=min_fit,
                        report=rep, floor=walk_floor) or []
        # for the trace: the recipe in force, and every song this route drops after the
        # walk with the reason (rep["post"]); see _trace()
        rep["recipe"] = _recipe()
        rep["walk_asked"] = pool_size
        post = rep.setdefault("post", [])

        def _note(gone, why):
            for p in gone:
                pi = eng.idx.get(p)
                if pi is not None:
                    post.append((pi, why))
        # The songs carried past the line are a tail: bans, dedup, variety and flow run
        # over the fitting songs alone, and the tail is appended, best first, only when
        # fewer than the floor survive. So a carried song never displaces a fitting one.
        picks, carried = _split_carried(rep, picks)
        before = picks
        picks = _drop_banned(picks, ban_i, ban_art)
        kept = set(picks)
        for p in before:
            if p not in kept:
                pi = eng.idx.get(p)
                post.append((pi, "removed" if pi in ban_i else "blocked"))
        seen = {_dupkey(seed, field)} if field else None
        if field:
            uniq = []
            for p in picks:
                k = _dupkey(p, field)
                if k in seen:
                    post.append((eng.idx.get(p), "duplicate"))
                    continue
                seen.add(k)
                uniq.append(p)
            picks = uniq
        if variety:
            before = picks
            picks = eng.mmr(picks, k=size, lambda_=0.3)
            chosen = set(picks)
            _note([p for p in before if p not in chosen], "near-twin")
        else:
            picks = picks[:size]
        if flow:
            picks = eng.order_by_flow(picks)
        if floor and len(picks) < floor and carried:
            tail = []
            for p in _drop_banned(carried, ban_i, ban_art):
                if field:
                    k = _dupkey(p, field)
                    if k in seen:
                        continue
                    seen.add(k)
                tail.append(p)
                if len(picks) + len(tail) >= floor:
                    break
            picks = picks + tail
        # The walk's "weakest kept" is the last song IT took; dedup, bans and the
        # near-twin re-pick above can drop that song, so the boundary the listener
        # gets is recomputed over the songs actually delivered (both auditors, round
        # one, 2026-09-30). `walked` is how many fitting songs the walk looked at.
        if report is not None and report.get("fit"):
            _past_delivered(report, picks)
            report["walked"] = len(report["fit"])
            kept = [(eng.idx[p], report["fit"][eng.idx[p]]) for p in picks
                    if eng.idx.get(p) in report["fit"]]
            report["weakest_kept"] = min(kept, key=lambda t: t[1]) if kept else None
            # The strongest song left out is the best FITTING song the walk took and
            # the list then dropped (the near-twin re-pick keeps 50 of up to 200), not
            # the song past the over-fetch boundary (cold reader, round two). Songs the
            # listener banned, and duplicates of a song already in the list, are not
            # "left out" in that sense and are not named.
            delivered = {eng.idx[p] for p in picks}
            keys = {_dupkey(p, field) for p in picks} | {_dupkey(seed, field)} if field else set()
            dropped = [(j, f) for j, f in report["fit"].items()
                       if j not in delivered and j not in ban_i
                       and not (ban_art and (eng.artist[j] or "").strip().lower() in ban_art)
                       and not (field and _dupkey(eng.paths[j], field) in keys)]
            if dropped:
                report["strongest_left"] = max(dropped, key=lambda t: t[1])
                report["left_for"] = "count"
        return seed, picks

    def _active_mix_indices(i, size, field=None, mask=None, min_fit=None, report=None,
                            floor=None):
        """Pool indices of the mix picks for seed index `i` via the ACTIVE engine, applying
        the same controls /api/mix parses from the request. Does NOT include the seed.
        Raises ValueError on bad control args (caller returns 400).

        This is the single source of truth both /api/mix and the export routes build their
        track list from, so an exported playlist always equals the mix the user is viewing
        under whichever engine is active (musicip or v2).

        mask / min_fit / report (2026-09-30): the collection and the fit line. Under the
        MusicIP engine there is no score to hold a line against, so the line is ignored
        there and `report` stays empty (the window then says the count is a quota); the
        collection still holds, by dropping anything MusicIP returns from outside it."""
        ban_i, ban_art = _ban_args()
        if is_musicip:
            style = min(max(int(request.args.get("style", MUSICIP_STYLE_DEFAULT)), 0), MUSICIP_STYLE_MAX)
            variety = min(max(int(request.args.get("variety", MUSICIP_VARIETY_DEFAULT)), 0), MUSICIP_VARIETY_MAX)
            pool_size = min(size * 4, 200) if field else size
            pool_size = _banned_headroom(pool_size, ban_i, ban_art)
            seed_ref = eng_iface.Ref(pool_i=i, label=labels[i])
            refs = active.similar(seed_ref, size=pool_size, style=style, variety=variety)
            if mask is not None:
                refs = [r for r in refs if mask[r.pool_i]]
            if ban_i or ban_art:
                refs = [r for r in refs if r.pool_i not in ban_i
                        and (eng.artist[r.pool_i] or "").strip().lower() not in ban_art]
            if field:
                seen, uniq = {_dupkey(eng.paths[i], field)}, []
                for r in refs:
                    k = _dupkey(eng.paths[r.pool_i], field)
                    if k in seen:
                        continue
                    seen.add(k)
                    uniq.append(r)
                refs = uniq
            return [r.pool_i for r in refs[:size]]
        overrides = _weight_overrides()
        variety = (request.args.get("variety") or "").lower() in ("1", "true", "on")
        flow = (request.args.get("flow") or "").lower() in ("1", "true", "on")
        _seed, picks = _with_weights(
            overrides, lambda: _build_mix(i, size, field, variety, flow,
                                          bans=(ban_i, ban_art), mask=mask,
                                          min_fit=min_fit, report=report, floor=floor))
        return [eng.idx[p] for p in picks]

    def _active_mix_tracks(i, size, field=None):
        """[seed_path] + pick paths, picks chosen by the ACTIVE engine (the same selection
        /api/mix returns). Export routes build their track list from this so the exported
        m3u/Plex playlist matches the mix on screen regardless of engine. A collection
        and a fit line on the request (?collection=, ?max=1) hold here too, so an export
        built from the seed alone can never reach outside the collection either."""
        # The two POST export routes (save to folder, copy to USB) carry the seed and
        # size in a JSON body, so the collection and the flag are read from there
        # when there is one, and from the query string otherwise (cold reader, round
        # one, 2026-09-30).
        body = request.get_json(silent=True) if request.method == "POST" else None
        src = body if isinstance(body, dict) and body.get("collection") is not None else None
        mask, cinfo = _collection_arg(src)
        min_fit = _fit_arg(src)
        if _seed_outside(mask, i) is not None:
            raise ValueError(f"the seed is not in the collection {cinfo['name']!r}")
        picks_i = _active_mix_indices(i, size, field, mask=mask, min_fit=min_fit,
                                      floor=_floor_arg(src, size, min_fit))
        # A seed the mix filter does not pass heads the list on screen but is left out of
        # what is saved or sent (the mix filter block near _collection_arg).
        flt = getattr(g, "attune_filter", None)
        head = [] if (flt is not None and i in flt[1]["outside"]) else [eng.paths[i]]
        return head + [eng.paths[pi] for pi in picks_i]

    def _dedup_arg():
        f = request.args.get("dedup") or None
        return f if f in DEDUP_FIELDS else None

    # eng.w is process-wide shared state that mix()/_score() read directly; HybridEngine
    # has no per-call weights param, so per-request slider overrides are applied by
    # temporarily patching eng.w, running the mix, then restoring it -- serialized via a
    # lock so two overlapping requests can't see each other's half-applied weights.
    weights_lock = threading.Lock()

    def _weight_overrides():
        out = {}
        for k in SLIDER_KEYS:
            v = request.args.get(k)
            if v is None:
                continue
            try:
                out[k] = max(0.0, min(float(v), 5.0))
            except ValueError:
                pass
        # The mix filter: an ingredient that tests what the rule tests gets no say.
        try:
            rules = _rules_arg()
        except ValueError:
            rules = None                 # the route's own _collection_arg reports a bad rule
        if rules is not None:
            for f in smartlists.fields_used(rules):
                if f in FILTER_SILENCES:
                    out[FILTER_SILENCES[f]] = 0.0
        return out

    def _with_weights(overrides, fn):
        # ALL mixes go through the lock, overrides or not: a no-override request
        # used to run unlocked, so it could read eng.w mid-mutation while a
        # concurrent overridden request had its temporary weights applied.
        with weights_lock:
            if not overrides:
                return fn()
            saved = dict(eng.w)
            eng.w.update(overrides)
            try:
                return fn()
            finally:
                eng.w = saved

    # static_folder MUST be explicit. Flask(__name__) derives it from the import name,
    # and app.py is exec'd by importlib (desktop/app_desktop.py::_load_create_app) without
    # being registered in sys.modules -- so Flask fell back to the CURRENT WORKING
    # DIRECTORY. In dev that was harmless (__name__ == "__main__" -> this folder), but in
    # the frozen build every /static/*.js 404'd: boot.js, player.js, prefs.js, smartlist.js.
    # With boot.js missing NOTHING initialized -- that is the packaged app opening with a
    # dead UI (no transport, no preferences, no library). Anchor to this file, exactly as
    # the /studio, /studio.js and /studio.css routes in studio.py already do.
    # OBSERVED 2026-07-22: 404 in Attune.exe, 200 on the dev server, same commit.
    app = Flask(__name__, static_folder=os.path.join(HERE, "static"),
                static_url_path="/static")

    # ONE guard for every state-changing request, ISSUES.md row 4 (ruled the first change
    # of 0.1.1). The inline `request.remote_addr` checks it replaces were copied route by
    # route, and seventeen of thirty-six POST routes had forgotten them. A before_request
    # hook cannot be forgotten: it runs for every route, including any added later, so a
    # caller on another machine (only possible with --host 0.0.0.0) can read and play but
    # never change anything. tests/test_local_only_guard.py walks the whole URL map to hold
    # it there. The older inline checks are left in place; they are now redundant, not wrong.
    #
    # A web page open in the person's own browser also arrives from this machine, so the
    # caller's address alone cannot tell it from Attune's window (stranger-use audit,
    # 2026-12-19). Two headers the browser sets, and a page cannot change, do. Host is the
    # name the caller thinks it is talking to: another site's name pointed at 127.0.0.1
    # (DNS rebinding) shows up there, and is refused for reads as well, since that page
    # could otherwise read every answer. Origin is the page a state-changing request came
    # from: any page but Attune's own is refused. A caller that sends no Origin (the
    # window's own reads, a script on this machine) is not a web page and is let through.
    # This is the usual guard for a server that listens on this machine only.
    #
    # Since 2026-12-20 (TODO.md row 86) the same hook also decides for a browser on the
    # home network: it gets the routes named in lanaccess.HOME, with no code to type,
    # and everything else stays at this PC. The rules for this PC above are unchanged and live in lanaccess.decide now,
    # beside the network rules, so the two cannot drift apart. Every inline check below
    # reads the verdict this hook leaves (request.environ["attune.caller"]) rather than
    # the caller's address: through the network door, even 127.0.0.1 is not this PC.
    lan = _load_lanaccess()
    lan.register(app, cfgmod)

    @app.before_request
    def _who_may_do_what():
        return lan.decide(request)

    @app.get("/")
    def index():
        return redirect("/studio")

    @app.get("/classic")
    @_locked
    def classic():
        return render_template_string(
            PAGE, count=len(eng.paths), plex=_plex_configured(), engine=engine_name,
            weights={k: eng.w.get(k, 0.0) for k in SLIDER_KEYS},
            musicip_style=MUSICIP_STYLE_DEFAULT, musicip_variety=MUSICIP_VARIETY_DEFAULT,
            musicip_style_max=MUSICIP_STYLE_MAX)

    @app.get("/api/search")
    @_locked
    def search():
        q = (request.args.get("q") or "").strip().lower()
        if not q:
            return jsonify(results=[])
        field = _dedup_arg()
        # with a dedup field, over-fetch generously so 50 UNIQUE hits can still surface
        # (matches the old scan-till-50-unique behaviour) instead of capping pre-dedup.
        limit = 5000 if field else 50
        out, seen = [], set()
        for r in active.search(q, limit=limit):
            if field:
                k = _dupkey(eng.paths[r.pool_i], field)
                if k in seen:
                    continue
                seen.add(k)
            out.append({"i": r.pool_i, "label": r.label})
            if len(out) >= 50:
                break
        return jsonify(results=out, truncated=len(out) >= 50)

    @app.get("/api/mix/leaves")
    def mix_leaves():
        """How many songs a mix filter leaves to pick from, for the count the window shows
        beside the filter before any mix is made: {leaves, of, words, silenced}. `of` is the
        collection's size when one is named, else the mixable library."""
        try:
            mask, cinfo = _collection_arg()
        except ValueError as e:
            return jsonify(error=str(e)), 400
        f = cinfo.get("filter")
        if f is None:
            return jsonify(leaves=int(cinfo["size"]), of=int(cinfo["size"]), words="", silenced=[])
        return jsonify(leaves=f["leaves"], of=f["of"], words=f["words"], silenced=f["silenced"])

    @app.get("/api/mix")
    @_locked
    def mix():
        try:
            i = int(request.args.get("i", ""))
            size = min(max(int(request.args.get("size", 100)), 20), 150)
        except ValueError:
            return jsonify(error="bad request"), 400
        if not (0 <= i < len(eng.paths)):
            return jsonify(error="unknown seed"), 404
        field = _dedup_arg()
        try:
            mask, cinfo = _collection_arg()
            min_fit = _fit_arg()
        except ValueError as e:
            return jsonify(error=str(e)), 400
        if _seed_outside(mask, i) is not None:
            return jsonify(error=f"the seed is not in the collection {cinfo['name']!r}"), 400

        report = {}
        try:
            picks_i = _active_mix_indices(i, size, field, mask=mask, min_fit=min_fit,
                                          report=report, floor=_floor_arg(None, size, min_fit))
        except ValueError:
            return jsonify(error="bad request"), 400
        tracks = [{"i": pi, "label": labels[pi]} for pi in picks_i]
        ledger.record("mix", seed=labels[i], seed_i=i, n=len(tracks))
        stop = _stop_info(report if not is_musicip else None, size, len(tracks), cinfo, min_fit)

        if is_musicip:
            style = min(max(int(request.args.get("style", MUSICIP_STYLE_DEFAULT)), 0), MUSICIP_STYLE_MAX)
            variety = min(max(int(request.args.get("variety", MUSICIP_VARIETY_DEFAULT)), 0), MUSICIP_VARIETY_MAX)
            return jsonify(
                seed=labels[i], seed_i=i, tracks=tracks, style=style, variety=variety,
                stop=stop, collection=cinfo, trace=None)

        overrides = _weight_overrides()
        effective = {k: overrides.get(k, eng.w.get(k)) for k in SLIDER_KEYS}
        # The trace's "say" (which ingredient carried the list) scores the seed again, so it
        # runs under the same dials the mix ran under. It used to run under the saved ones:
        # a mix asked with the year dial at 0 was told year carried a fifth of it
        # (2026-12-19, tests/test_say_follows_the_dials.py).
        trace = _with_weights(overrides, lambda: _trace(
            "mix", report, picks_i, size, cinfo, min_fit, stop=stop, head=[i],
            seeds=[i],
            flow=(request.args.get("flow") or "").lower() in ("1", "true", "on"),
            variety=(request.args.get("variety") or "").lower() in ("1", "true", "on"),
            walk_asked=report.get("walk_asked")))
        return jsonify(seed=labels[i], seed_i=i, tracks=tracks, weights=effective,
                       stop=stop, collection=cinfo, trace=trace)

    @app.get("/api/radio/next")
    @_locked
    def radio_next():
        """Journey/Radio mode: the next batch of an infinite queue, seeded from Now
        Playing. Stateless -- the CLIENT tracks `exclude` (already played/queued pool
        indices) and `pos` (progress through the energy arc) across repeated calls; see
        hybrid.HybridEngine.radio_next() for the mechanism itself: MusicIP's actual
        variety mechanism (i.i.d. Bernoulli thinning of a fixed similarity ranking, per
        TEACHER_MECHANICS.md B.1/B.7, private research folder -- NOT a diversity/packing
        walk) plus an energy-arc corridor MusicIP never had. Shares this route's
        weight-override/lock plumbing with /api/mix (_weight_overrides/_with_weights) rather than re-parsing dials.

        V2-only for now (gated on the 'radio' capability, same pattern as /api/refine
        and /api/explain below) -- the mechanism is a HybridEngine ranking walk, and
        neither the live-MusicIP adapter nor the learned-metric engine expose one."""
        if "radio" not in active.capabilities:
            return jsonify(error=f"radio not supported by the '{active.name}' engine"), 501
        try:
            i = int(request.args.get("seed", ""))
            n = min(max(int(request.args.get("n", 20)), 1), 100)
            variety = max(0.0, float(request.args.get("variety", 0)))
            pos = max(0, int(request.args.get("pos", 0)))
        except ValueError:
            return jsonify(error="bad request"), 400
        if not (0 <= i < len(eng.paths)):
            return jsonify(error="unknown seed"), 404
        arc = request.args.get("arc", "flat")
        if arc not in ("flat", "rise", "fall", "wave"):
            arc = "flat"

        # exclude=<csv pool indices>, repeatable -- same comma-split convention as
        # _ban_args()'s `ban` (never applied to ban_artist: names legitimately contain
        # commas, but these are always integers).
        exclude = []
        for raw in request.args.getlist("exclude"):
            for part in raw.split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    ei = int(part)
                except ValueError:
                    return jsonify(error="bad request"), 400
                if 0 <= ei < len(eng.paths):
                    exclude.append(ei)

        # optional rng seed, for reproducible tests -- radio otherwise varies call to
        # call by design (a fresh np.random.default_rng() when absent).
        rng = None
        raw_rng = request.args.get("rng")
        if raw_rng is not None:
            try:
                rng = np.random.default_rng(int(raw_rng))
            except ValueError:
                return jsonify(error="bad request"), 400

        # A collection and the fit line. Radio's seed is whatever is playing, which may
        # sit outside the collection; only the songs it QUEUES must come from inside,
        # and the mask holds that. Radio shares Create Mix's line: the variety and
        # energy coins then choose among songs that fit, and when none is left the
        # batch comes back empty with the reason, which is the radio ending.
        try:
            mask, cinfo = _collection_arg()
            min_fit = _fit_arg()
            floor = _floor_arg(None, n, min_fit)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        report = {}
        overrides = _weight_overrides()
        try:
            refs = _with_weights(overrides, lambda: active.radio_next(
                i, n=n, exclude=exclude, variety=variety, arc=arc, pos=pos, rng=rng,
                allowed=mask, min_fit=min_fit, report=report, floor=floor))
        except AttributeError:
            return jsonify(error=f"radio not supported by the '{active.name}' engine"), 501
        tracks = [{"i": r.pool_i, "label": r.label} for r in refs]
        stop = _stop_info(report, n, len(tracks), cinfo, min_fit)
        trace = _trace("radio", report, [r.pool_i for r in refs], n, cinfo, min_fit,
                       stop=stop, head=[i], seeds=[i])
        return jsonify(seed=labels[i], seed_i=i, tracks=tracks,
                       variety=variety, arc=arc, pos=pos, stop=stop, collection=cinfo,
                       trace=trace)

    @app.get("/api/mix/blend")
    @_locked
    def mix_blend():
        """Blend mix (ruling A1, PROPOSAL_MULTISEED_2026-08-04.md): 2+ seed indices,
        repeat i= per seed, ranked against their CLAP centroid. Acoustic-only by
        design (ruling A3) -- weight overrides deliberately NOT plumbed in, because
        mix_from_vector ranks by CLAP cosine alone and pretending the dials apply
        would lie. `cohesion` = the seeds' mean pairwise cosine, surfaced so the UI
        can warn instead of quietly serving a centroid of nothing (ruling A4)."""
        if "multiseed" not in active.capabilities:
            return jsonify(error=f"multiseed not supported by the '{active.name}' engine"), 501
        try:
            seeds = [int(x) for raw in request.args.getlist("i")
                     for x in raw.split(",") if x.strip()]
            size = min(max(int(request.args.get("size", 100)), 20), 150)
        except ValueError:
            return jsonify(error="bad request"), 400
        if len(seeds) < 2:
            return jsonify(error="need at least two seed indices (repeat i=)"), 400
        for s in seeds:
            if not (0 <= s < len(eng.paths)):
                return jsonify(error="unknown seed"), 404
        # Blend is CLAP-only, so its line is the plain cosine to the seeds' centre
        # (CLAP_LINE_DEFAULT unless min_fit= says otherwise). The seeds head the list
        # the window shows, so every seed must sit inside the collection.
        try:
            mask, cinfo = _collection_arg()
            min_fit = _fit_arg(clap_only=True)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        outside = _seed_outside(mask, *seeds)
        if outside is not None:
            return jsonify(error=f"{labels[outside]} is not in the collection {cinfo['name']!r}"), 400
        report = {}
        try:
            refs, cohesion = active.mix_multi(seeds, size=size, allowed=mask,
                                              min_fit=min_fit, report=report,
                                              floor=_floor_arg(None, size, min_fit))
        except ValueError as e:
            return jsonify(error=str(e)), 400
        except AttributeError:
            return jsonify(error=f"multiseed not supported by the '{active.name}' engine"), 501
        if refs is None:
            return jsonify(error="unknown seed"), 404
        tracks = [{"i": r.pool_i, "label": r.label} for r in refs]
        ledger.record("blend", seeds=[labels[s] for s in seeds], n=len(tracks),
                      cohesion=round(cohesion, 3))
        stop = _stop_info(report, size, len(tracks), cinfo, min_fit)
        trace = _trace("blend", report, [r.pool_i for r in refs], size, cinfo, min_fit,
                       stop=stop, head=seeds, seeds=seeds)
        if trace is not None:
            trace["cohesion"] = round(float(cohesion), 3)
            # the seeds' agreement opens the verdict: how alike the seeds are decides
            # whether the middle they aim at is a real place (cohesion = their mean
            # pairwise cosine, 1 the same sound, 0 unrelated)
            c = float(cohesion)
            word = "agree strongly" if c >= 0.7 else ("agree somewhat" if c >= 0.4 else "barely agree")
            v = trace.get("verdict") or {}
            v["body"] = (f"The seeds {word} ({int(round(c * 100))}% alike), so the middle they aim at "
                         + ("is a real place. " if c >= 0.4 else "may sound like neither. ") + v.get("body", "")).strip()
            trace["verdict"] = v
        return jsonify(seeds=[{"i": s, "label": labels[s]} for s in seeds],
                       tracks=tracks, cohesion=cohesion, stop=stop, collection=cinfo,
                       trace=trace)

    @app.get("/api/mix/adventure")
    @_locked
    def mix_adventure():
        """Ordered A-to-B path (ruling A1; the Plexamp Sonic Adventure shape on our
        own stored CLAP vectors, zero cloud). Tracks INCLUDE both endpoints, in
        order. Deterministic for (a, b, size); CLAP-only like blend."""
        if "multiseed" not in active.capabilities:
            return jsonify(error=f"multiseed not supported by the '{active.name}' engine"), 501
        try:
            a = int(request.args.get("a", ""))
            b = int(request.args.get("b", ""))
            size = min(max(int(request.args.get("size", 25)), 3), 100)
        except ValueError:
            return jsonify(error="bad request"), 400
        if not (0 <= a < len(eng.paths)) or not (0 <= b < len(eng.paths)):
            return jsonify(error="unknown seed"), 404
        # Adventure is built to wander, so its line is per STOP (how close the chosen
        # song sits to its waypoint), never against either end; see hybrid.adventure().
        try:
            mask, cinfo = _collection_arg()
            min_fit = _fit_arg(clap_only=True)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        outside = _seed_outside(mask, a, b)
        if outside is not None:
            return jsonify(error=f"{labels[outside]} is not in the collection {cinfo['name']!r}"), 400
        report = {}
        try:
            refs = active.adventure(a, b, size=size, allowed=mask, min_fit=min_fit,
                                    report=report)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        except AttributeError:
            return jsonify(error=f"multiseed not supported by the '{active.name}' engine"), 501
        if refs is None:
            return jsonify(error="unknown seed"), 404
        tracks = [{"i": r.pool_i, "label": r.label} for r in refs]
        ledger.record("adventure", a=labels[a], b=labels[b], n=len(tracks))
        # requested/returned count the STOPS between the two ends, which is what the
        # line acts on; the two ends are always there.
        stop = _stop_info(report, size - 2, len(tracks) - 2, cinfo, min_fit)
        trace = _trace("adventure", report, [r.pool_i for r in refs[1:]], size - 2, cinfo,
                       min_fit, stop=stop, head=[a], seeds=[a, b])
        return jsonify(a={"i": a, "label": labels[a]}, b={"i": b, "label": labels[b]},
                       tracks=tracks, stop=stop, collection=cinfo, trace=trace)

    @app.post("/api/refine")
    @_locked
    def refine():
        """Thumbs up/down relevance feedback: Rocchio-refine the seed's CLAP vector
        toward liked and away from disliked pool-indices, then re-rank by cosine to
        that vector. Indices only -- never accepts a raw path from the client."""
        if "refine" not in active.capabilities:
            return jsonify(error=f"refine not supported by the '{active.name}' engine"), 501
        data = request.get_json(silent=True) or {}
        try:
            i = int(data.get("i"))
            size = min(max(int(data.get("size", 100)), 20), 150)
        except (TypeError, ValueError):
            return jsonify(error="bad request"), 400
        if not (0 <= i < len(eng.paths)):
            return jsonify(error="unknown seed"), 404

        def _idx_list(key):
            vals = data.get(key) or []
            if not isinstance(vals, list):
                raise ValueError(f"{key} must be a list")
            out = []
            for x in vals:
                xi = int(x)
                if not (0 <= xi < len(eng.paths)):
                    raise ValueError(f"{key} index out of range: {xi}")
                out.append(xi)
            return out

        def _name_list(key):
            vals = data.get(key) or []
            if not isinstance(vals, list):
                raise ValueError(f"{key} must be a list")
            return {str(v).strip().lower() for v in vals if str(v).strip()}

        # "More/Less like this ARTIST": the browser knows a NAME, not which pool rows
        # belong to it, so expand here. Capped per artist -- a prolific artist would
        # otherwise dominate the Rocchio centroid and turn a taste nudge into a
        # single-artist mix. Pool order is stable, so the cap is deterministic.
        ARTIST_VOTE_CAP = 8

        def _artist_idx(names):
            if not names:
                return []
            hits, seen = [], {}
            for pi, a in enumerate(eng.artist):
                key = (a or "").strip().lower()
                if key and key in names and seen.get(key, 0) < ARTIST_VOTE_CAP:
                    seen[key] = seen.get(key, 0) + 1
                    hits.append(pi)
            return hits

        try:
            liked = _idx_list("liked")
            disliked = _idx_list("disliked")
            ban_i = set(_idx_list("ban"))
            ban_art = _name_list("ban_artist")
            liked_art = _artist_idx(_name_list("liked_artists"))
            disliked_art = _artist_idx(_name_list("disliked_artists"))
            # Steering keeps a Blend a Blend and an Adventure an Adventure (2026-10-01).
            # Before this every steered list was re-ranked around `i` alone, so a Blend
            # lost the sound of its other seeds and an Adventure lost its walk.
            # seeds: a Blend's seed songs (2+), ranked from their shared centre.
            # adventure: {"a", "b", "size"}, the walk rebuilt with the votes bending it.
            blend_seeds = _idx_list("seeds")
            adv = data.get("adventure")
            if adv is not None:
                if not isinstance(adv, dict):
                    raise ValueError("adventure must be {a, b, size}")
                adv_a, adv_b = int(adv.get("a")), int(adv.get("b"))
                if not (0 <= adv_a < len(eng.paths) and 0 <= adv_b < len(eng.paths)):
                    raise ValueError("adventure ends out of range")
                adv_size = min(max(int(adv.get("size", 25)), 3), 100)
        except (TypeError, ValueError) as e:
            return jsonify(error=str(e)), 400

        # Steering is CLAP-only (a re-rank against the nudged vector), so its line is the
        # plain cosine, like blend's. The body carries collection / max / min_fit the way
        # the GET routes carry them on the query string.
        try:
            mask, cinfo = _collection_arg(data)
            min_fit = _fit_arg(data, clap_only=True)
        except (TypeError, ValueError) as e:
            return jsonify(error=str(e)), 400
        if _seed_outside(mask, i, *blend_seeds) is not None:
            return jsonify(error=f"the seed is not in the collection {cinfo['name']!r}"), 400
        # A liked song is pinned into the list by the window, so a vote from outside
        # the collection would put an outside song on screen; refuse it here.
        # A vote is not a seed, so the mix filter holds for it too: `mask` here is the
        # collection and the filter together.
        outside = next((s for s in liked + disliked if mask is not None and not mask[s]), None)
        if outside is not None:
            cm = getattr(g, "attune_seed_mask", None)
            if cinfo.get("filter") and (cm is None or bool(cm[outside])):
                return jsonify(error=f"{labels[outside]} does not pass the filter "
                                     f"({cinfo['filter']['words']})"), 400
            return jsonify(error=f"{labels[outside]} is not in the collection {cinfo['name']!r}"), 400
        report = {}
        if adv is not None:
            outside = _seed_outside(mask, adv_a, adv_b)
            if outside is not None:
                return jsonify(error=f"{labels[outside]} is not in the collection {cinfo['name']!r}"), 400
            # Removed songs, blocked artists' songs and "less like this" songs never
            # stand on the path; "more like this" songs stay on it, placed where they
            # sound closest; every vote (artist votes too) bends the waypoints.
            excl = set(ban_i) | set(disliked)
            if ban_art:
                excl |= {pi for pi, ar in enumerate(eng.artist)
                         if (ar or "").strip().lower() in ban_art}
            excl -= {adv_a, adv_b}
            kept = [x for x in liked if x not in excl and x not in (adv_a, adv_b)]
            try:
                refs = active.adventure(
                    adv_a, adv_b, size=adv_size, allowed=mask, min_fit=min_fit,
                    report=report, liked=liked + liked_art,
                    disliked=disliked + disliked_art,
                    keep=kept, exclude=sorted(excl))
            except ValueError as e:
                return jsonify(error=str(e)), 400
            except AttributeError:
                return jsonify(error=f"multiseed not supported by the '{active.name}' engine"), 501
            if refs is None:
                return jsonify(error="unknown seed"), 404
            tracks = [{"i": r.pool_i, "label": r.label} for r in refs]
            # liked songs ride on top of the stops, the way a steered mix pins them on
            # top of its count, so the "N of M" sentence counts stops only
            on_path = sum(1 for t in tracks if t["i"] in set(kept))
            stop = _stop_info(report, adv_size - 2, len(tracks) - 2 - on_path, cinfo, min_fit)
            trace = _trace("adventure", report, [r.pool_i for r in refs[1:]], adv_size - 2,
                           cinfo, min_fit, stop=stop, head=[adv_a], seeds=[adv_a, adv_b],
                           votes={"liked": liked + liked_art, "disliked": disliked + disliked_art})
            return jsonify(seed=labels[adv_a], seed_i=adv_a, kind="adventure",
                           tracks=tracks, stop=stop, collection=cinfo, trace=trace)
        try:
            # Artist votes STEER the query vector but are not excluded from the result.
            # Per-track votes keep their existing exclude semantics (you already have
            # that track). Excluding artist-expanded rows made "More Like This Artist"
            # return ZERO tracks by that artist -- the exact opposite of the ask.
            # Hard removal is what "Block This Artist" (ban_artist) is for.
            # A Blend starts from the centre of all its seeds, as /api/mix/blend does.
            start = (eng.X[blend_seeds].astype(np.float64).mean(axis=0)
                     if len(blend_seeds) >= 2 else i)
            q = eng.refine(start, liked_idx=liked + liked_art,
                           disliked_idx=disliked + disliked_art)
            # Over-fetch when bans are active so a removal is BACKFILLED rather than
            # leaving the mix short (same rule as _banned_headroom on the /api/mix path).
            want = _banned_headroom(size, ban_i, ban_art)
            floor = _floor_arg(data, size, min_fit)
            picks = eng.mix_from_vector(
                q, size=want, exclude=[i] + blend_seeds + liked + disliked + sorted(ban_i),
                allowed=mask, min_fit=min_fit, report=report,
                floor=_scale_floor(floor, size, want))
            # carried songs are a tail, as in _build_mix
            picks, carried = _split_carried(report, picks)
            picks = _drop_banned(picks, ban_i, ban_art)[:size]
            if floor and len(picks) < floor and carried:
                picks = picks + _drop_banned(carried, ban_i, ban_art)[:floor - len(picks)]
            if report.get("fit"):        # boundary over the songs delivered, as in _build_mix
                report["walked"] = len(report["fit"])
                _past_delivered(report, picks)
                kept = [(eng.idx[p], report["fit"][eng.idx[p]]) for p in picks]
                report["weakest_kept"] = min(kept, key=lambda t: t[1]) if kept else None
        except ValueError as e:
            return jsonify(error=str(e)), 400

        stop = _stop_info(report, size, len(picks), cinfo, min_fit)
        head = blend_seeds if len(blend_seeds) >= 2 else [i]
        trace = _trace("steer", report, [eng.idx[p] for p in picks], size, cinfo, min_fit,
                       stop=stop, head=head + [x for x in liked if x not in head],
                       seeds=head,
                       votes={"liked": liked + liked_art, "disliked": disliked + disliked_art})
        return jsonify(
            seed=labels[i],
            seed_i=i,
            kind="blend" if len(blend_seeds) >= 2 else "mix",
            tracks=[{"i": eng.idx[p], "label": _label(eng, p)} for p in picks],
            stop=stop, collection=cinfo, trace=trace,
        )

    @app.get("/api/explain")
    @_locked
    def explain():
        """Per-term score breakdown for one (seed, candidate) pair -- backs the
        "why?" affordance per mix row."""
        if "explain" not in active.capabilities:
            return jsonify(error=f"explain not supported by the '{active.name}' engine"), 501
        try:
            si = int(request.args.get("seed", ""))
            ci = int(request.args.get("cand", ""))
        except ValueError:
            return jsonify(error="bad request"), 400
        if not (0 <= si < len(eng.paths)) or not (0 <= ci < len(eng.paths)):
            return jsonify(error="unknown track"), 404
        try:
            comp = eng.explain(si, ci)
        except ValueError as e:
            return jsonify(error=str(e)), 400

        def _csv(key):
            out = []
            for raw in request.args.getlist(key):
                for part in raw.split(","):
                    part = part.strip()
                    if not part:
                        continue
                    try:
                        v = int(part)
                    except ValueError:
                        continue
                    if 0 <= v < len(eng.paths):
                        out.append(v)
            return out[:25]

        def _close(ids):
            # plain cosine between the candidate's fingerprint and each song's: the
            # number a Blend ranks on and a steer pulls with, nothing more
            if not ids:
                return []
            C = eng.X[ids].astype(np.float64) @ eng.X[ci].astype(np.float64)
            return [{"i": j, "label": labels[j], "cos": round(float(c), 3)} for j, c in zip(ids, C)]
        extras = {"recipe": _recipe(),
                  "to_seeds": _close(_csv("seeds")),
                  "to_liked": _close(_csv("liked")),
                  "to_disliked": _close(_csv("disliked"))}
        seeds = _csv("seeds")
        if len(seeds) >= 2:
            centre = eng.X[seeds].astype(np.float64).mean(axis=0)
            centre = centre / max(float(np.linalg.norm(centre)), 1e-9)
            extras["to_centre"] = round(float(eng.X[ci].astype(np.float64) @ centre), 3)
        return jsonify(seed=labels[si], cand=labels[ci], **comp, **extras)

    @app.get("/api/explain/absent")
    @_locked
    def explain_absent():
        """Why a song is not on the list on screen (2026-10-05, TODO.md row 58). The
        window first looks in its own trace (the field says if the walk reached the song
        and what happened); this answers the rest from the same ranking: the song's place
        and fit against the run's target, against how deep the walk reached. The target
        is the seed (seed=), a Blend's seeds (seeds=), or a steer (seed= plus liked= and
        disliked=), exactly as the routes build it. Nothing is re-walked.
          kind: 'not-mixable' | 'outside' | 'never-reached' | 'below-line' | 'reached'
        """
        if "explain" not in active.capabilities:
            return jsonify(error=f"explain not supported by the '{active.name}' engine"), 501
        try:
            ci = int(request.args.get("cand", ""))
        except ValueError:
            return jsonify(error="bad request"), 400
        if not (0 <= ci < len(eng.paths)):
            return jsonify(kind="not-mixable", cand=None)

        def _csv(key):
            out = []
            for raw in request.args.getlist(key):
                for part in raw.split(","):
                    part = part.strip()
                    if part.isdigit() and 0 <= int(part) < len(eng.paths):
                        out.append(int(part))
            return out[:25]
        seeds, liked, disliked = _csv("seeds"), _csv("liked"), _csv("disliked")
        try:
            si = int(request.args.get("seed", "")) if request.args.get("seed") else None
        except ValueError:
            return jsonify(error="bad request"), 400
        try:
            mask, cinfo = _collection_arg()
        except ValueError as e:
            return jsonify(error=str(e)), 400
        if mask is not None and not mask[ci]:
            return jsonify(kind="outside", cand=labels[ci], collection=cinfo["name"])
        try:
            reach = int(request.args.get("reach") or 0)
        except ValueError:
            reach = 0
        line = request.args.get("line")
        line = float(line) if line not in (None, "") else None
        if len(seeds) >= 2 or liked or disliked:
            # sound alone, as the Blend and the steer rank
            if len(seeds) >= 2:
                q = eng.X[seeds].astype(np.float64).mean(axis=0)
            else:
                if si is None or not (0 <= si < len(eng.paths)):
                    return jsonify(error="bad request"), 400
                q = eng.refine(si, liked_idx=liked, disliked_idx=disliked)
            q = q / max(float(np.linalg.norm(q)), 1e-9)
            sc = eng.X.astype(np.float64) @ q
            ceiling = 1.0
            excl = set(seeds) | set(liked) | set(disliked) | ({si} if si is not None else set())
        else:
            if si is None or not (0 <= si < len(eng.paths)):
                return jsonify(error="bad request"), 400
            sc = eng._score(si)
            ceiling = float(sc[si]) if sc[si] > 1e-9 else 1.0
            excl = {si}
        order = np.argsort(-sc)
        place = int(np.nonzero(order == ci)[0][0]) + 1
        fit = float(sc[ci]) / ceiling
        if reach and place > reach:
            kind = "never-reached"
        elif line is not None and fit < line:
            kind = "below-line"
        else:
            kind = "reached"
        return jsonify(kind=kind, cand=labels[ci], rank=place, pool=int(mask.sum()) if mask is not None else len(eng.paths),
                       fit=round(fit, 3), reach=reach, line=line, excluded=ci in excl)

    @app.get("/audio")
    def audio():
        """Range-streams the audio file for a pool index -- index into eng.paths
        ONLY, never a raw client-supplied path.

        Deliberately NOT @_locked for the whole handler: a big waveform fetch or a
        slow-network (SMB) transfer can hold this response open for a while, and
        engine_lock serializes every other reload-sensitive route (see app.py's
        threaded=True comment on why concurrent /audio must never block a mix). Only
        the bounds-check + path lookup is a shared-state read, so only THAT is locked
        -- a fraction of a microsecond, not the whole streamed transfer."""
        try:
            i = int(request.args.get("i", ""))
        except ValueError:
            return jsonify(error="bad request"), 400
        with engine_lock:
            if not (0 <= i < len(eng.paths)):
                return jsonify(error="unknown track"), 404
            path = eng.paths[i]
        if not os.path.isfile(path):
            return jsonify(error="audio file missing on disk"), 404
        return send_file(path, mimetype=_audio_mimetype(path), conditional=True)

    def _seed_index():
        """Parse + bounds-check the ?i / ?size args shared by the export routes. Mix length
        is capped at 150 to match /api/mix (a playlist longer than that is the 'too long'
        case we deliberately don't generate)."""
        i = int(request.args.get("i", ""))
        size = min(max(int(request.args.get("size", 100)), 1), 150)
        if not (0 <= i < len(eng.paths)):
            raise IndexError
        return i, size

    def _explicit_tracks(raw):
        """The rows the window is showing, as pool ids in screen order, turned into paths.
        None when the caller sent no list (then the route builds the mix from the seed,
        exactly as it always has); ValueError when the list is malformed. Added 2026-09-22
        so Download and Create Plex playlist carry a re-ordered or edited mix the way
        Save, Save as new and Copy to USB already did (ISSUES.md row 72)."""
        if not raw:
            return None
        out = []
        for x in raw:
            k = int(x)
            if not (0 <= k < len(eng.paths)):
                raise ValueError("unknown track")
            out.append(eng.paths[k])
        return out

    @app.get("/api/export/m3u")
    @_locked
    def export_m3u():
        try:
            i, size = _seed_index()
        except ValueError:
            return jsonify(error="bad request"), 400
        except IndexError:
            return jsonify(error="unknown seed"), 404
        try:
            explicit = _explicit_tracks(request.args.getlist("ids"))
        except (TypeError, ValueError):
            return jsonify(error="bad ids"), 400
        # An explicit ?flavor wins; with none, the SETTING answers, and only then the
        # built-in default. Until this read existed, path_flavor was a field the window
        # showed and no Python ever consulted: it seeded the export dropdown at page
        # load and nothing else, so saving a new value in Preferences did nothing to any
        # export made in that same session. (Cold Fable audit, 2026-09-20.) The
        # regression gate passes ?flavor=unc on every call, so its 16/16 is unaffected
        # either way -- see tools/regression_gate.py:152.
        flavor = request.args.get("flavor") or _setting_flavor()
        if flavor not in ("local", "unc", "plex"):
            flavor = "unc"
        if explicit is not None:
            tracks = explicit          # the list as shown; the seed only names the file
        else:
            try:
                tracks = _active_mix_tracks(i, size, _dedup_arg())
            except ValueError:
                return jsonify(error="bad request"), 400
        oneline = lambda s: (s or "").replace("\r", " ").replace("\n", " ")
        # convert_all() never raises: a path it cannot rewrite honestly keeps its LOCAL
        # form and is counted in the report (ruling (a), MORNING_REPORT §5.1). The body
        # below is the playlist file itself, not JSON, so the report goes out as response
        # headers -- which is why the client fetches this URL instead of navigating to it
        # (a plain navigation cannot read them; MORNING_REPORT §5.2).
        converted, report = mapper.convert_all(tracks, flavor)
        lines = ["#EXTM3U"]
        for p, out in zip(tracks, converted):
            m = eng.meta.get(p, {})
            artist = oneline(m.get("artist") or "?")
            title = oneline(m.get("title") or os.path.basename(p))
            lines.append(f"#EXTINF:-1,{artist} - {title}")
            lines.append(out)
        body = "\n".join(lines) + "\n"
        sm = eng.meta.get(eng.paths[i], {})
        template = cfgmod.load().get("playlist_name_template") or "like-{seed}"
        name_stem = expand_playlist_name(template, sm.get("title"), sm.get("artist"))
        ledger.record("export_m3u", seed=labels[i], dest="download",
                      name=f"{name_stem}.m3u8", flavor=report["used"], n=len(tracks),
                      tracks=[labels[eng.idx[p]] for p in tracks if p in eng.idx])
        resp = Response(body, mimetype="audio/x-mpegurl",
                        headers={"Content-Disposition": f'attachment; filename="{name_stem}.m3u8"'})
        resp.headers["X-Attune-Export-Flavor-Requested"] = report["requested"]
        resp.headers["X-Attune-Export-Flavor-Used"] = report["used"]
        resp.headers["X-Attune-Export-Fallback"] = "1" if report["fallback"] else "0"
        resp.headers["X-Attune-Export-Fallback-Count"] = str(report["fallback_count"])
        resp.headers["X-Attune-Export-Total"] = str(report["total"])
        # header values must be single-line and latin-1-encodable (werkzeug's own rule):
        # the sentence is ours (see PathMapper) but it quotes a library path, which can
        # hold anything, so normalise rather than trust it.
        if report["reason"]:
            resp.headers["X-Attune-Export-Fallback-Reason"] = (
                report["reason"].replace("\r", " ").replace("\n", " ")
                .encode("latin-1", "replace").decode("latin-1"))
        return resp

    @app.post("/api/export/plex")
    @_locked
    def export_plex():
        # Same rule the folder mirror already applies to itself (plexsyncjob._guard) and
        # the copy export applies to itself: writing to the household Plex server is a
        # this-machine action. It matters more now that the server address is a setting
        # rather than a line in the developer's own .env -- belt to the braces of the
        # guard on POST /api/settings above. A browser on the home network may
        # send too (Joe's yes to item 5, 2026-12-20): the key and the server address
        # stay on this PC and are read from its settings, never from the request.
        if lan.caller(request) not in ("pc", "home"):
            return jsonify(ok=False, error="only available on the Attune machine "
                                           "itself"), 403
        try:
            i, size = _seed_index()
        except ValueError:
            return jsonify(ok=False, error="bad request"), 400
        except IndexError:
            return jsonify(ok=False, error="unknown seed"), 404
        body = request.get_json(silent=True) or {}
        try:
            explicit = _explicit_tracks(body.get("ids"))
        except (TypeError, ValueError):
            return jsonify(ok=False, error="bad ids"), 400
        if explicit is not None:
            tracks = explicit
        else:
            try:
                tracks = _active_mix_tracks(i, size, _dedup_arg())
            except ValueError:
                return jsonify(ok=False, error="bad request"), 400
        try:
            if "plex" not in plex_holder:
                plex_holder["plex"] = export.plex_from_settings(cfgmod.load(), cfg, mapper)
        except SystemExit as e:
            return jsonify(ok=False, error=str(e)), 400
        except ValueError as e:
            return jsonify(ok=False, error=str(e)), 400
        # A list that is not a mix (an opened playlist, the queue) is named for itself,
        # not "like" its first song. One line, at most 100 characters.
        named = " ".join(str(body.get("title") or "").split())[:100]
        title = f"Attune — {named}" if named else f"Attune — like {labels[i]}"
        try:
            res = plex_holder["plex"].create_playlist(title, tracks)
        except ValueError as e:
            # a refused path rewrite is a configuration problem, not a Plex outage --
            # don't dress it up as a 502 (ruling (a), MORNING_REPORT §5.1). There is no
            # local-path fallback to offer here: a Plex playlist is only meaningful in
            # paths Plex itself can resolve.
            return jsonify(ok=False, error=str(e)), 400
        except Exception as e:                      # network / Plex API failure
            return jsonify(ok=False, error=f"Plex error: {e}"), 502
        ledger.record("export_plex", seed=labels[i], dest="plex", name=title,
                      n=len(tracks),
                      tracks=[labels[eng.idx[p]] for p in tracks if p in eng.idx])
        # don't leak full local library paths in the HTTP response — basenames only
        if isinstance(res.get("missed"), list):
            res["missed"] = [os.path.basename(p) for p in res["missed"]]
        return jsonify(res)

    # ---- Settings: the one config source of truth (src/config.py). GET hands the
    # client its server-side settings; POST merges a partial update and reports which
    # keys need a process restart to take effect (honestly, instead of pretending).
    # cfgmod is already loaded above (it also builds the export mapper) -- reused here.

    # settings keys a .env can shadow, and the .env name that does it. A dev .env OUTRANKS
    # settings.json by design (see export.mapper_from_settings) -- but nothing said so, so
    # on a machine with a .env the Preferences root fields could be edited, saved, and have
    # no effect: clear one, restart, it comes back (MORNING_REPORT §5.2). GET reports which
    # keys are currently shadowed so the panel can say it on the field itself.
    ENV_SHADOWED = (("local_library_root", "LOCAL_LIBRARY_ROOT"),
                    ("unc_library_root", "UNC_LIBRARY_ROOT"),
                    ("plex_library_root", "PLEX_LIBRARY_ROOT"))

    # The five Plex connection keys -- POST /api/settings clears the cached PlexExporter
    # (plex_holder) whenever any of these changes, so the very next export or test uses
    # what was just saved instead of a connection built from what used to be there.
    _PLEX_KEYS = ("plex_url", "plex_token", "plex_section_key",
                 "plex_machine_id", "plex_server_name")

    def _bundled_ffmpeg(meipass, exe_dir):
        """Where a built Attune keeps its own ffmpeg, most likely first."""
        return (os.path.join(exe_dir, "analyzer", "_internal", "attune", "bin", "ffmpeg.exe"),
                os.path.join(meipass, "attune", "bin", "ffmpeg.exe"))

    def _find_ffmpeg():
        """The ffmpeg the ANALYSIS step would actually use, for a read-only status line
        (contract CONNECT_2026-09-20 B -- ffmpeg_path was dropped from Preferences
        because nothing reads a setting for it; desktop/worker_entry.py:52 always puts
        the bundled copy ahead of PATH). Frozen build: check that same bundled location
        first. Dev run: there is no bundle, so this is just whatever PATH resolves."""
        import shutil
        import sys
        if getattr(sys, "frozen", False):
            # The copy that comes with Attune sits with the analyzer program, not with the
            # window: looking only beside the window said "not found" on a PC with no
            # ffmpeg of its own, while songs were being read with the bundled one
            # (seen in a clean Windows Sandbox, 2026-12-23).
            for bundled in _bundled_ffmpeg(getattr(sys, "_MEIPASS", ""),
                                           os.path.dirname(sys.executable)):
                if os.path.isfile(bundled):
                    return bundled
        return shutil.which("ffmpeg") or ""

    def _public_settings(s):
        """The settings dict as the browser is allowed to see it (contract B/H): never
        the Plex key itself, plus two DERIVED read-only fields the client cannot compute
        on its own -- whether a key is stored at all, and where ffmpeg was found."""
        out = dict(s)
        out["plex_token_set"] = bool(out.pop("plex_token", ""))
        out["ffmpeg_found"] = _find_ffmpeg()
        # A settings file written by an earlier build can hold engine "learned", which
        # Preferences no longer offers (ISSUES.md row 16). Reported as-is, the window's
        # <select> would find no matching option, fall back to an EMPTY value, and send
        # that empty string on the next save -- which the check below refuses, so every
        # save in Preferences would fail, on any tab, with nothing on screen saying why.
        # Reporting "auto" instead means the window shows a real choice and heals the
        # stored value the first time anything is saved. Caught by the cold audit of
        # 2026-09-21, which is exactly the kind of defect removing a menu option causes.
        if out.get("engine") == "learned":
            out["engine"] = "auto"
        return out

    @app.get("/api/settings")
    def get_settings():
        s = cfgmod.load()
        out = dict(settings=_public_settings(s), path=cfgmod.settings_path(),
                   version=app_version(),
                   restart_keys=sorted(cfgmod.RESTART_KEYS),
                   env_overrides={sk: cfg[ek] for sk, ek in ENV_SHADOWED if cfg.get(ek)},
                   # offered beside "As this PC sees it" in Preferences, Plex, with a
                   # button; never applied by itself (ruling (a)). trim_settings drops it
                   # for a laptop on the home network, like every other path.
                   local_suggested=root_suggestion)
        if lan.caller(request) != "pc":
            out = lan.trim_settings(out)      # no paths or Plex address for the laptop
        return jsonify(**out)

    def _layout_shape_ok(key, value):
        """Is this layout item the shape the window expects? Lists of names, sizes by
        name (whole pixels, a sane number of them), a yes/no, a set of filter fields."""
        def names(v):
            return isinstance(v, list) and all(isinstance(x, str) for x in v)

        def sizes(v):
            return isinstance(v, dict) and all(
                isinstance(n, int) and not isinstance(n, bool) and 0 < n <= 10000
                for n in v.values())
        return {"cols": names, "secFold": names, "colW": sizes, "secH": sizes,
                "colsTrackOff": lambda v: isinstance(v, bool),
                "mixFilter": lambda v: isinstance(v, dict)}[key](value)

    # Where the window was when it closed: the queue, the song and second, the open view
    # (web/lastsession.py). `lib` is made further down; it exists by the first request.
    last_session = _load_lastsession().register(
        app, cfgmod.config_dir(), lambda: lib.paths,
        lambda req: lan.caller(req) == "pc")

    @app.get("/api/window-layout")
    def layout_js():
        """The saved window layout as a script the page loads BEFORE studio.js, so the
        columns, widths, list heights and filter are there when studio.js first reads
        them (it reads at load, before any fetch could come back). Never cached: the
        next start must see what the last one saved. json.dumps writes plain ASCII, so
        nothing in a saved name can end the statement."""
        if lan.caller(request) != "pc":
            # A browser on the home network keeps its own layout in its own storage,
            # which survives there; the PC window's layout is the PC window's. The flag
            # tells studio.js it is on another computer (TODO.md row 86).
            r = Response("window.ATTUNE_LAYOUT = {}; window.ATTUNE_REMOTE = true;",
                         mimetype="text/javascript")
            r.headers["Cache-Control"] = "no-store"
            return r
        lay = cfgmod.load().get("window_layout")
        if not isinstance(lay, dict):
            lay = {}
        # An item of the wrong shape is left out, so the window falls back to its own
        # default for it. Handed over as-is, a hand-edited "cols": 5 stopped the page's
        # script at its first lines and left a dead window on every start.
        lay = {k: v for k, v in lay.items()
               if k in cfgmod.LAYOUT_KEYS and _layout_shape_ok(k, v)}
        # The desktop program says it has a window of its own to close, so File, Exit is
        # offered there and not in a browser tab (web/static/menubar.js).
        shell = " window.ATTUNE_SHELL = true;" if app.extensions.get("attune_close") else ""
        # Everything else the window remembers, as it was at the last close. A failure
        # here costs the resume and nothing else.
        try:
            sess = (json.dumps(last_session.for_window()) + "; window.ATTUNE_SESSION_LIB = "
                    + json.dumps(last_session.library()))
        except Exception as e:                                  # noqa: BLE001
            print(f"[session] could not be read back: {e}")
            sess = "{}"
        r = Response("window.ATTUNE_LAYOUT = " + json.dumps(lay) + ";"
                     + " window.ATTUNE_SESSION = " + sess + ";" + shell,
                     mimetype="text/javascript")
        r.headers["Cache-Control"] = "no-store"
        # A script can be pulled into any web page by its address. This tells the browser
        # to hand it to Attune's own page only.
        r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        return r

    @app.post("/api/settings")
    def post_settings():
        # This-machine only, and this guard is NEW WITH the Plex connection move.
        # Before it, PLEX_URL came solely from .env, so nothing a client could send
        # changed where the key was sent. Now plex_url is an ordinary settings key, and
        # on a deliberately LAN-bound server (--host 0.0.0.0, see the bottom of this
        # file) any machine on the network could have pointed it at a host of its own
        # and then asked for a Plex export, putting the owner's key on the wire to a
        # stranger. Two requests, no action by the owner. Reading settings stays open
        # (GET never returns the key); WRITING them is a Preferences action, and
        # Preferences already only works on this machine because its folder picker does
        # (/api/fs/dirs). Raised by the cold Fable audit of this change, 2026-09-20.
        if lan.caller(request) != "pc":
            return jsonify(ok=False, error="settings can only be changed on the Attune "
                                           "machine itself"), 403
        patch = request.get_json(silent=True)
        if not isinstance(patch, dict):
            return jsonify(ok=False, error="expected a JSON object"), 400
        patch.pop("settings_version", None)          # managed by config.py, not the client
        if "plex_token" in patch and not patch["plex_token"]:
            # A present-but-empty token is IGNORED, not stored (contract H). GET never
            # returns the real token, so the field is always blank when the window opens
            # -- an ordinary save would otherwise wipe a working key every single time.
            patch.pop("plex_token")
        unknown = sorted(k for k in patch if k not in cfgmod.DEFAULTS)
        if unknown:
            return jsonify(ok=False, error=f"unknown settings: {', '.join(unknown)}"), 400
        # Normalise and refuse here, not only in the browser. The window's own hints are
        # guidance for a person typing; they are not a check, because this endpoint is
        # also reachable from a script, and a value stored now is read by the export
        # path much later, where a bad one is far harder to explain.
        if "plex_url" in patch:
            raw = (patch["plex_url"] or "").strip()
            if raw:
                clean = export.valid_plex_url(raw)
                if clean is None:
                    return jsonify(ok=False, error="That does not look like a server "
                                   "address. It should look like "
                                   "http://192.168.1.50:32400."), 400
                patch["plex_url"] = clean        # trailing slash stripped, as contract B says
            else:
                patch["plex_url"] = ""
        if "plex_section_key" in patch:
            k = str(patch["plex_section_key"] or "").strip()
            if k and not k.isdigit():
                return jsonify(ok=False, error="A Plex library is chosen from the list, "
                               "not typed."), 400
            patch["plex_section_key"] = k
        # "learned" is refused here, and this is the cheap half of ISSUES.md row 16 --
        # the broken CHOICE goes, the engine stays (release ruling 10). Picking it did
        # not select it: _active_mix_indices has one engine branch, `if is_musicip`, and
        # everything else falls through to the built-in hybrid, so every mix came out
        # V2 regardless. Worse, Radio, Blend, Adventure, thumbs-up steering and Explain
        # are all gated on capabilities the learned engine does not claim, so the
        # setting quietly removed five things that worked and delivered nothing it
        # promised. Wiring it properly is a day's work and needs an ear test under
        # LAW 1, so it is not done here and must not be done casually.
        # --engine learned on the command line is deliberately still allowed: that is a
        # developer choosing it knowingly, and the launch config uses it.
        if patch.get("engine") == "learned":
            return jsonify(ok=False, error="The learned metric is not ready to be "
                           "chosen here yet. Picking it would give you ordinary mixes "
                           "and switch off Radio, Blend, Adventure, thumbs-up steering "
                           "and Explain. Attune V2 is the one to use."), 400
        for key, allowed in (("path_flavor", ("local", "unc", "plex")),
                             ("copy_layout", ("flat", "tree")),
                             ("engine", ("auto", "v2", "musicip"))):
            if key in patch and patch[key] not in allowed:
                return jsonify(ok=False,
                               error=f"{key} must be one of: {', '.join(allowed)}"), 400
        if "playlist_name_template" in patch:
            t = str(patch["playlist_name_template"] or "").strip()
            if not t:
                return jsonify(ok=False, error="Give your playlists a name pattern."), 400
            bad = sorted({c for c in t if c in '<>:"/\\|?*'})
            if bad:
                return jsonify(ok=False, error="The characters "
                               + ", ".join(f'"{c}"' for c in bad)
                               + " are not allowed in a file name."), 400
            patch["playlist_name_template"] = t
        if "lan_open" in patch and not isinstance(patch["lan_open"], bool):
            return jsonify(ok=False, error="lan_open must be true or false"), 400
        if "window_layout" in patch:
            lay = patch["window_layout"]
            if (not isinstance(lay, dict)
                    or any(k not in cfgmod.LAYOUT_KEYS for k in lay)
                    or not all(_layout_shape_ok(k, v) for k, v in lay.items())
                    or len(json.dumps(lay)) > 20000):
                return jsonify(ok=False, error="window_layout is not a window layout"), 400
            # Laid over what is stored, never in its place. A window that started while the
            # settings file could not be read holds an empty layout, and its first save
            # would otherwise wipe every width, height and fold kept before (cold read,
            # 2026-12-20). The window never needs to take an item away.
            stored = cfgmod.load().get("window_layout")
            patch["window_layout"] = {**(stored if isinstance(stored, dict) else {}), **lay}
        if any(k in patch for k in _PLEX_KEYS):
            plex_holder.clear()
        try:
            s, needs_restart = cfgmod.update(patch)
        except OSError as e:
            # Say it rather than reporting a save that did not happen. The old settings
            # are intact on disk; nothing was lost.
            return jsonify(ok=False, error=str(e)), 503
        if any(k in patch for k in _ROOT_KEYS):
            _apply_roots(s)
        if "lan_open" in patch:
            # The home-network door opens or closes now, no restart (Joe 2026-12-20,
            # "Build all three"). Only the desktop program has a door to open; the
            # developer's server answers on whatever --host it was given.
            door = app.extensions.get("attune_door")
            if door is not None:
                try:
                    door.set(s.get("lan_open") is True)
                except Exception as e:      # the save itself still stands
                    os.environ["ATTUNE_LAN_STATUS"] = f"The home-network door could not open: {e}"
        return jsonify(ok=True, settings=_public_settings(s), needs_restart=needs_restart)

    _ROOT_KEYS = ("local_library_root", "unc_library_root", "plex_library_root")

    def _apply_roots(s):
        """The three music folders take effect on Save, no restart (ISSUES.md row 148).
        Every route holds this one mapper object, so its roots are changed in place, built
        the same way startup builds them (a .env still wins). The Plex exporter cached
        with the old roots is dropped, and the coverage count the export panel shows is
        counted again; plexlists.py rebuilds its own lookup when it sees new roots."""
        fresh = export.mapper_from_settings(s, cfg)
        mapper.local_root, mapper.unc_root, mapper.plex_root = (
            fresh.local_root, fresh.unc_root, fresh.plex_root)
        plex_holder.clear()
        root_coverage.clear()
        root_coverage.update(mapper.coverage(eng.paths) if mapper.local_root
                             else {"ok": 0, "total": len(eng.paths)})

    @app.post("/api/plex/test")
    def plex_test():
        """Try a Plex address/key without saving anything (contract E4). Loopback-guarded
        like /api/fs/dirs -- the address and key travel in the POST body, not in
        werkzeug's request log the way a query string would."""
        if lan.caller(request) != "pc":
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        body = request.get_json(silent=True) or {}
        url = (body.get("url") or "").strip()
        token = (body.get("token") or "").strip()
        if not token:
            token = cfgmod.load().get("plex_token") or ""     # blank field = "use the stored one"
        bad_url = ("That does not look like a server address. "
                  "It should look like http://192.168.1.50:32400.")
        if export.valid_plex_url(url) is None:
            return jsonify(ok=False, error=bad_url), 400
        # A test can be tried against a DIFFERENT address/key than what's currently
        # saved -- drop any cached exporter so the next real export doesn't reuse a
        # connection built from what used to be there (contract E5).
        plex_holder.clear()
        try:
            res = export.probe_plex(url, token)
        except ValueError:
            return jsonify(ok=False, error=bad_url), 400
        except export.PlexUnreachable:
            return jsonify(ok=False, error="Could not reach a Plex server at that "
                                           "address. Is the server switched on, and is "
                                           "the address right?"), 400
        except export.PlexAuthError:
            return jsonify(ok=False, error="Plex refused that key. Check you copied "
                                           "all of it."), 400
        except Exception as e:
            return jsonify(ok=False, error=f"Plex answered, but something went wrong: "
                                           f"{e.__class__.__name__}."), 400
        return jsonify(ok=True, server_name=res["server_name"], machine_id=res["machine_id"],
                      libraries=res["libraries"])

    @app.post("/api/plex/forget")
    def plex_forget():
        """The only way to clear a saved Plex connection (contract H). Loopback-guarded
        like /api/plex/test."""
        if lan.caller(request) != "pc":
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        try:
            cfgmod.update({"plex_url": "", "plex_token": "", "plex_section_key": "",
                          "plex_machine_id": "", "plex_server_name": ""})
        except OSError as e:
            return jsonify(ok=False, error=str(e)), 503
        plex_holder.clear()
        return jsonify(ok=True)

    # Plex's own instructions for finding a key. The ONE thing in the whole of
    # Preferences a person cannot read off their own screen or pick from a list, so it is
    # the one place a pointer outward is worth having.
    PLEX_KEY_HELP_URL = ("https://support.plex.tv/articles/"
                        "204059436-finding-an-authentication-token-x-plex-token/")

    @app.post("/api/help/plex-key")
    def help_plex_key():
        """Open Plex's "finding an authentication token" page in the real browser.

        Server-side `webbrowser.open` for the same reason /api/plexsync/open is: Attune's
        shipped surface is a pywebview window, where a plain external link can land in
        the embedded view or nowhere at all.

        It takes NO url from the caller. /api/plexsync/open has to accept one and guards
        it by refusing anything that is not a link to the configured Plex server; this
        one has a single destination known at import time, so there is nothing to guard
        and nothing that could turn it into an open-anything hole.
        """
        if lan.caller(request) != "pc":
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        try:
            import webbrowser
            webbrowser.open(PLEX_KEY_HELP_URL)
        except Exception as e:                                  # noqa: BLE001
            return jsonify(ok=False, error=str(e), url=PLEX_KEY_HELP_URL), 500
        return jsonify(ok=True, url=PLEX_KEY_HELP_URL)

    # The two pages Help in the menu bar opens (TODO.md row 95). The caller names one of
    # them by its key and never hands over an address, so this cannot be made to open
    # anything else. web/static/menubar.js holds the same two for a browser on the home
    # network, which opens them itself; tests/test_menu_bar.py keeps the two in step.
    HELP_PAGES = {"project": "https://github.com/Maestro8484/attune",
                  "releases": "https://github.com/Maestro8484/attune/releases"}

    @app.post("/api/help/open")
    def help_open():
        """Open Attune's page on the web, or its list of versions, in the real browser,
        for the same reason /api/help/plex-key does: a link inside the program's own
        window can land nowhere."""
        if lan.caller(request) != "pc":
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        url = HELP_PAGES.get(str((request.get_json(silent=True) or {}).get("page") or ""))
        if not url:
            return jsonify(ok=False, error="no such help page"), 400
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:                                  # noqa: BLE001
            return jsonify(ok=False, error=str(e), url=url), 500
        return jsonify(ok=True, url=url)

    @app.post("/api/window/close")
    def window_close():
        """File, Exit in the menu bar: close the program's own window, exactly as the X
        in its corner does. Only the desktop program has a window to close; it hands the
        way to close it over as app.extensions["attune_close"]. Anywhere else (the
        developer's server in a browser tab) there is nothing to close and it says so."""
        if lan.caller(request) != "pc":
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        closer = app.extensions.get("attune_close")
        if closer is None:
            return jsonify(ok=False, error="this copy of Attune has no window of its own to close"), 501
        # a moment later, so this answer reaches the page before the window goes
        t = threading.Timer(0.25, closer)
        t.daemon = True
        t.start()
        return jsonify(ok=True)

    # ---- Folder picker: a read-only local directory browser for the first-run wizard
    # and Preferences -> Library. Attune is local-first — the server already reads audio
    # from arbitrary on-disk paths and streams files by absolute path — so listing folder
    # NAMES adds no new exposure. Dirs only, never file contents. This one endpoint gives a
    # real folder picker in BOTH the browser and the desktop (pywebview) window, with no
    # native-dialog bridge, and it returns absolute paths the analyzer can actually use.
    @app.get("/api/fs/dirs")
    def fs_dirs():
        # Local-first guard: folder browsing exists for the wizard/Preferences on THIS
        # machine. When the server is deliberately LAN-bound (--host 0.0.0.0), other
        # machines must not be able to enumerate this machine's directory tree.
        if lan.caller(request) != "pc":
            return jsonify(error="folder browsing is only available on the Attune machine itself"), 403
        raw = (request.args.get("path") or "").strip()
        # Empty path = the top level. On Windows that's the set of existing drive roots;
        # on POSIX it's "/". Choosing this top level itself is disallowed client-side.
        if not raw:
            if os.name == "nt":
                drives = [{"name": f"{c}:\\", "path": f"{c}:\\"}
                          for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                          if os.path.exists(f"{c}:\\")]
                return jsonify(path="", parent=None, dirs=drives)
            raw = "/"
        path = os.path.abspath(raw)
        if not os.path.isdir(path):
            return jsonify(error=f"not a folder: {path}"), 404
        dirs = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            dirs.append({"name": e.name, "path": e.path})
                    except OSError:
                        pass          # unreadable entry — skip, don't fail the whole listing
        except OSError as ex:
            return jsonify(error=f"cannot read folder: {ex}"), 403
        dirs.sort(key=lambda d: d["name"].lower())
        parent = os.path.dirname(path)
        # A drive root ("C:\") is its own dirname on Windows — send the user back to the
        # drive list ("") rather than looping; "/" on POSIX has no parent (None).
        if parent == path:
            parent = "" if os.name == "nt" else None
        return jsonify(path=path, parent=parent, dirs=dirs)

    # ---- Folder picker: New Folder + rename, mini-file-explorer style. Same
    # loopback guard as /api/fs/dirs (a this-machine action); same containment proof
    # studio.py._safe_out and exportjob.py._resolve_target already use for writes
    # under a user-picked root — sanitise the ONE new path component, then verify on
    # the REALPATH that it still resolves inside its parent (sanitising alone is not a
    # containment proof: 8.3 short names, symlinks/junctions can point elsewhere).
    _FS_NAME_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

    def _fs_safe_name(name):
        """One path component (a folder name) — basename only, so a value like
        "..\\..\\x" or an absolute path can never smuggle in a directory change; illegal
        NTFS/FAT chars replaced; trailing dots/spaces stripped (Windows silently drops
        them, which would desync the created name from what the caller sees). "", "."
        and ".." all collapse to "" so the caller rejects them."""
        base = os.path.basename(str(name or "").strip())
        base = _FS_NAME_ILLEGAL.sub("_", base).strip(" .")
        return "" if base in ("", ".", "..") else base

    def _fs_resolve_child(parent, name):
        """`name` sanitised to one safe component, joined under `parent`, proven
        contained on the realpath. Raises ValueError with a user-facing message."""
        safe = _fs_safe_name(name)
        if not safe:
            raise ValueError("invalid folder name")
        root = os.path.realpath(parent)
        if not os.path.isdir(root):
            raise ValueError(f"not a folder: {parent}")
        target = os.path.realpath(os.path.join(root, safe))
        if target == root or os.path.commonpath([root, target]) != root:
            raise ValueError("invalid folder name")
        return target, safe

    @app.post("/api/fs/mkdir")
    def fs_mkdir():
        if lan.caller(request) != "pc":
            return jsonify(error="folder browsing is only available on the Attune machine itself"), 403
        body = request.get_json(silent=True) or {}
        parent = (body.get("path") or "").strip()
        if not parent:
            return jsonify(error="missing path"), 400
        try:
            target, safe = _fs_resolve_child(parent, body.get("name"))
        except ValueError as e:
            return jsonify(error=str(e)), 400
        if os.path.lexists(target):
            return jsonify(error="a file or folder with that name already exists"), 409
        try:
            os.mkdir(target)
        except OSError as e:
            return jsonify(error=f"cannot create folder: {e}"), 403
        return jsonify(ok=True, name=safe, path=target)

    @app.post("/api/fs/rename")
    def fs_rename():
        if lan.caller(request) != "pc":
            return jsonify(error="folder browsing is only available on the Attune machine itself"), 403
        body = request.get_json(silent=True) or {}
        path = (body.get("path") or "").strip()
        if not path or not os.path.isdir(path):
            return jsonify(error="folder not found"), 404
        src = os.path.realpath(path)
        parent = os.path.dirname(src)
        if not parent or parent == src:
            return jsonify(error="cannot rename a drive root"), 400
        try:
            target, safe = _fs_resolve_child(parent, body.get("name"))
        except ValueError as e:
            return jsonify(error=str(e)), 400
        if os.path.lexists(target) and os.path.realpath(target) != src:
            return jsonify(error="a file or folder with that name already exists"), 409
        try:
            os.rename(src, target)
        except OSError as e:
            return jsonify(error=f"cannot rename: {e}"), 403
        return jsonify(ok=True, name=safe, path=target)

    # ---- Attune Studio: the MusicIP-shaped desktop view. Adds library facets, the
    # playlist-folder browser, album art and save-to-folder export. It reuses the routes
    # above rather than reimplementing them; _active_mix_tracks is handed over so an
    # exported playlist always equals the mix on screen.
    # studio_mod is kept (not just its .register() return value) because libreload.py
    # needs the LibraryIndex class itself to build a throwaway instance off-lock.
    studio_mod = _load_studio()
    describe_mod = _load_describe()
    lib = studio_mod.register(app, {
        "db_path": db_path,
        "eng": eng,
        "labels": labels,
        "mapper": mapper,
        "root_suggestion": root_suggestion,
        "root_coverage": root_coverage,
        "playlist_dir": playlist_dir,
        "engine_name": engine_name,
        "plex_configured": _plex_configured,
        "cfgmod": cfgmod,
        "expand_playlist_name": expand_playlist_name,
        "active_mix_tracks": _active_mix_tracks,
        "ledger": ledger.record,
        "locked": _locked,
        # songs by a description in words (src/describe.py). The model file may sit in
        # the program's own models folder or in a models folder beside the settings.
        "describe_mod": describe_mod,
        "describer": describe_mod.Describer(
            extra_dirs=[os.path.join(cfgmod.config_dir(), "models")]),
    })

    # ---- user data: ratings / play counts / tag editor / ReplayGain (userdata.py).
    # A tag edit must also refresh the precomputed search labels here and inside the
    # active V2 engine, or search would keep matching the OLD artist/title.
    kept_info = {}                 # audioinfo.py's AudioInfo, once it is registered below

    def _on_tags_changed(i):
        if kept_info.get("info") is not None:
            try:                   # the track number the library file keeps follows the edit
                kept_info["info"].reread_track(eng.paths[i])
            except Exception:
                pass               # the row falls back to reading the file, as before
        labels[i] = _label(eng, eng.paths[i])
        labels_lc[i] = labels[i].lower()
        if hasattr(active, "_labels"):
            active._labels[i] = labels[i]
            active._labels_lc[i] = labels_lc[i]

    ud_spec = importlib.util.spec_from_file_location(
        "attune_userdata", os.path.join(HERE, "userdata.py"))
    userdata = importlib.util.module_from_spec(ud_spec)
    ud_spec.loader.exec_module(userdata)
    _plex_rate_lock = threading.Lock()

    def _plex_rate(path, stars):
        """Send a star rating to the Plex server, when one is set up and the switch in
        Preferences is on (TODO.md row 54). Plex rates 0 to 10 over PUT /:/rate (the
        Plex developer docs and forum, read 2026-10-02); a cleared rating is sent as -1,
        which is what Plex's own apps send. Runs off the request thread; a failure is a
        log line, never an error in the window."""
        s = cfgmod.load()
        if s.get("ratings_to_plex") is False or not _plex_configured():
            return
        with _plex_rate_lock:                     # one index build, however many ratings land at once
            if "plex" not in plex_holder:
                plex_holder["plex"] = export.plex_from_settings(s, cfg, mapper)
            px = plex_holder["plex"]
            if px._index is None:
                px.build_index()
        keys, _missed = px.match([path])
        if not keys:
            raise ValueError("not in the Plex library: " + os.path.basename(path))
        px._put("/:/rate", {"identifier": "com.plexapp.plugins.library", "key": keys[0],
                            "rating": stars * 2 if stars else -1})

    def _art_changed(path):
        cache = getattr(lib, "art_cache", None)
        if cache is not None:
            cache.drop(os.path.dirname(path).lower())

    ud = userdata.register(app, {"db_path": db_path, "eng": eng, "lib": lib,
                                 "engine_lock": engine_lock, "locked": _locked,
                                 "on_tags_changed": _on_tags_changed,
                                 "plex_rate": _plex_rate, "on_art_changed": _art_changed})

    # ---- library verification: missing-file detection + manual relink (libverify.py).
    # Registered right after userdata, whose ud instance and read/write-tags path it
    # reuses for relink's tag refresh.
    libverify = _load_libverify()
    verify_handles = libverify.register(app, {
        "db_path": db_path, "lib": lib, "eng": eng, "ud": ud,
        "engine_lock": engine_lock, "locked": _locked,
    })

    # ---- audio file detail: real bitrate / sample rate / channels read off the file
    # headers with mutagen (audioinfo.py). Registered beside libverify because it is the
    # same additive-table + attach-columns-to-lib shape, and its fill pass auto-starts
    # here when rows are missing.
    ai_spec = importlib.util.spec_from_file_location(
        "attune_audioinfo", os.path.join(HERE, "audioinfo.py"))
    audioinfo = importlib.util.module_from_spec(ai_spec)
    ai_spec.loader.exec_module(audioinfo)
    ai_handles = audioinfo.register(app, {
        "db_path": db_path, "lib": lib, "locked": _locked,
    })
    kept_info["info"] = ai_handles["info"]

    # ---- hot pool reload: POST /api/lib/reload rebuilds eng/active/labels/lib/ud from
    # the DB in a background thread and installs them without restarting the app
    # (libreload.py). Registered last among the state-touching modules so its ctx can
    # hand back libverify's `filestate` (re-attached to `lib` after every reload).
    reload_ctx = {
        "db_path": db_path, "engine_name": engine_name, "musicip_url": musicip_url,
        "profile": profile,
        "hybrid_mod": hybrid, "eng_iface_mod": eng_iface, "studio_mod": studio_mod,
        "eng": eng, "active": active, "labels": labels, "labels_lc": labels_lc,
        "lib": lib, "ud": ud, "engine_lock": engine_lock,
        "filestate": verify_handles["filestate"],
        "audioinfo": ai_handles["info"],
        # Filled in after scanjob registers further down -- libreload holds this dict by
        # reference, so a later key is visible to it. A reload that runs while a scan is
        # mid-flight would read a half-written library and publish a pool missing
        # whatever the scan had not committed yet, so libreload refuses during one.
        "scan_job": None,
    }
    libreload.register(app, reload_ctx)

    # ---- auto-playlists: user-defined smart-playlist rules (smartlists.py). Registered
    # AFTER userdata so lib already carries rating/plays/loved/date_added columns the
    # rule evaluator reads.
    sl_spec = importlib.util.spec_from_file_location(
        "attune_smartlists", os.path.join(HERE, "smartlists.py"))
    smartlists = importlib.util.module_from_spec(sl_spec)
    sl_spec.loader.exec_module(smartlists)
    smartlists.register(app, {"db_path": db_path, "lib": lib, "locked": _locked})

    # ---- every Plex playlist, opened and edited in the window (plexlists.py, TODO.md
    # row 71). Shares plex_holder with /api/export/plex and the ratings, so the one
    # library index Plex is paged into is built once and dropped when Plex settings change.
    def _get_px():
        try:
            if "plex" not in plex_holder:
                plex_holder["plex"] = export.plex_from_settings(cfgmod.load(), cfg, mapper)
            return plex_holder["plex"]
        except (SystemExit, ValueError) as e:
            raise RuntimeError(str(e))

    pxl_spec = importlib.util.spec_from_file_location(
        "attune_plexlists", os.path.join(HERE, "plexlists.py"))
    plexlists = importlib.util.module_from_spec(pxl_spec)
    pxl_spec.loader.exec_module(plexlists)
    plexlists.register(app, {"eng": eng, "lib": lib, "locked": _locked, "get_px": _get_px,
                             "mapper": mapper, "plex_key": export.plex_key,
                             "config_dir": cfgmod.config_dir})

    # ---- mix recipes: named, saved mix-param bundles for Studio/Genius (recipes.py).
    # Registered after smartlists, before scanjob -- no ordering dependency on either,
    # just keeping the additive-table modules grouped together.
    rc_spec = importlib.util.spec_from_file_location(
        "attune_recipes", os.path.join(HERE, "recipes.py"))
    recipes = importlib.util.module_from_spec(rc_spec)
    rc_spec.loader.exec_module(recipes)
    recipes.register(app, {"db_path": db_path, "lib": lib, "cfg": cfgmod, "locked": _locked,
                            "allowed": lambda: _collection_arg()[0]})

    # ---- collections: a saved subset of the library to draw mixes from
    # (collection.py). Files under <config_dir>/collections/, never a table in the
    # library database. The resolver is handed back to the mix routes above through
    # coll_holder, since they were defined before `lib` existed.
    cl_spec = importlib.util.spec_from_file_location(
        "attune_collection", os.path.join(HERE, "collection.py"))
    collections_mod = importlib.util.module_from_spec(cl_spec)
    cl_spec.loader.exec_module(collections_mod)
    coll_holder["resolver"] = collections_mod.register(
        app, {"cfgmod": cfgmod, "eng": eng, "lib": lib, "locked": _locked})

    # ---- structured logging, first slice (applog.py) -- AUDIT_FABLE_2026-07-28.md S2
    # item 9. Loaded here, before scanjob's registration, so the ScanJob instance gets
    # its logger from the start (see scanjob.py's register() docstring for why the
    # logger is handed in rather than scanjob loading applog itself). The read-only
    # /api/diag/logs* HTTP routes this same module defines are registered separately,
    # in their own block at the very end of this function.
    al_spec = importlib.util.spec_from_file_location(
        "attune_applog", os.path.join(HERE, "applog.py"))
    applog = importlib.util.module_from_spec(al_spec)
    al_spec.loader.exec_module(applog)
    scan_logger = applog.configure_scan_logger(cfgmod.config_dir())

    # ---- rescan: the existing incremental pipeline behind a button (scanjob.py)
    sj_spec = importlib.util.spec_from_file_location(
        "attune_scanjob", os.path.join(HERE, "scanjob.py"))
    scanjob = importlib.util.module_from_spec(sj_spec)
    sj_spec.loader.exec_module(scanjob)
    scan_job = scanjob.register(app, {"db_path": db_path, "load_settings": cfgmod.load,
                                      "logger": scan_logger,
                                      # the kind of fingerprint this build makes, for the
                                      # Sound fingerprints row in Preferences
                                      "fingerprint_weights": hybrid.TRAINED_CLAP_WEIGHTS})
    reload_ctx["scan_job"] = scan_job       # see the note where reload_ctx is built
    # Flask's own per-app registry, so a test can reach the live scan job (to hold its
    # start lock, or mark it running) without a module-level global or a route for it.
    app.extensions["attune_scan_job"] = scan_job

    # ---- auto-scan: honors scan_on_launch (previously dead) and, if `watchdog` is
    # installed, live-watches library_folders so new/changed audio triggers the same
    # incremental pipeline without a manual Rescan click (autoscan.py).
    as_spec = importlib.util.spec_from_file_location(
        "attune_autoscan", os.path.join(HERE, "autoscan.py"))
    autoscan = importlib.util.module_from_spec(as_spec)
    as_spec.loader.exec_module(autoscan)
    autoscan.register(app, {"job": scan_job, "load_settings": cfgmod.load})

    # ---- export-copy: "Take It With You" — copies the mix's ACTUAL audio files +
    # a relative-path m3u8 into a folder/USB so it plays on a dumb device (exportjob.py).
    # Consumes _active_mix_tracks (never alters mix selection); loopback-guarded.
    ej_spec = importlib.util.spec_from_file_location(
        "attune_exportjob", os.path.join(HERE, "exportjob.py"))
    exportjob = importlib.util.module_from_spec(ej_spec)
    ej_spec.loader.exec_module(exportjob)
    exportjob.register(app, {"eng": eng, "active_mix_tracks": _active_mix_tracks,
                             "locked": _locked, "ledger": ledger.record,
                             "cfgmod": cfgmod, "expand_playlist_name": expand_playlist_name})

    # ---- folder -> Plex playlist mirror (plexsyncjob.py). The other Plex route
    # (/api/export/plex, above) exports a MIX and resolves each track by swapping the
    # library root out of its path. This one takes a FOLDER of loose copies that lives
    # outside the library root -- a hand-built car roster -- where a prefix swap cannot
    # work at all, and resolves by tags and duration instead (src/plexmatch.py). Two
    # endpoints on purpose: preview parks an answer, apply writes only that parked
    # answer. Loopback-guarded; reads its Plex connection from settings.json now
    # (Preferences -> Plex), the same settings-first source /api/export/plex uses --
    # see export.plex_from_settings() and plexsyncjob.py's own _connect().
    px_spec = importlib.util.spec_from_file_location(
        "attune_plexsyncjob", os.path.join(HERE, "plexsyncjob.py"))
    plexsyncjob = importlib.util.module_from_spec(px_spec)
    px_spec.loader.exec_module(plexsyncjob)
    plexsyncjob.register(app, {"cfg": cfgmod, "locked": _locked})

    # ==================================================================================
    # ---- diagnostics: read-only structured-log viewer (applog.py) -- AUDIT_FABLE_
    # 2026-07-28.md S2 item 9, "prove the pattern on one path before spreading." The
    # scan logger itself was already built and handed to scanjob.register() above; this
    # is only the two GET routes that read it back. Kept in its own block at the very
    # end of create_app() on purpose, so a parallel stream editing the settings/export
    # routes elsewhere in this file doesn't collide here.
    applog.register(app, {"config_dir": cfgmod.config_dir})
    # ==================================================================================

    # ---- where things are kept (places.py, TODO.md row 90): the list Preferences writes
    # out, and the one route that opens a folder from it. This PC only.
    import sys
    pl_spec = importlib.util.spec_from_file_location(
        "attune_places", os.path.join(HERE, "places.py"))
    places_mod = importlib.util.module_from_spec(pl_spec)
    pl_spec.loader.exec_module(places_mod)
    places_mod.register(app, {
        "config_dir": cfgmod.config_dir, "settings": cfgmod.load,
        "db_path": db_path, "playlist_dir": playlist_dir or "",
        "program_dir": (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
                        else os.path.dirname(HERE))})

    # The first mix's one-time work, started now that everything above has loaded, so the
    # first mix does not wait for it (web/libreload.py start_warm, 2026-12-19).
    libreload.start_warm(eng)
    return app


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Attune</title>
<style>
  :root {
    --bg: #fafafa; --fg: #1a1a1a; --muted: #6b7280; --line: #e5e7eb;
    --accent: #4f46e5; --card: #ffffff; --hover: #f3f4f6;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0f1115; --fg: #e8e8ea; --muted: #9095a0; --line: #262b36;
      --accent: #818cf8; --card: #161a22; --hover: #1c2230;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font: 15px/1.5 -apple-system, Segoe UI, Roboto, sans-serif;
    background: var(--bg); color: var(--fg);
  }
  .wrap { max-width: 720px; margin: 0 auto; padding: 32px 20px 80px; }
  h1 { font-size: 28px; margin: 0 0 4px; letter-spacing: -0.5px; }
  .sub { color: var(--muted); margin: 0 0 24px; font-size: 14px; }
  input[type=search] {
    width: 100%; padding: 12px 14px; font-size: 16px; border-radius: 10px;
    border: 1px solid var(--line); background: var(--card); color: var(--fg);
  }
  input[type=search]:focus { outline: 2px solid var(--accent); border-color: transparent; }
  .opts { display: flex; align-items: center; gap: 12px; margin-top: 10px; font-size: 13px; color: var(--muted); flex-wrap: wrap; }
  .opts .chk { display: flex; align-items: center; gap: 6px; cursor: pointer; }
  .opts select {
    font-size: 13px; padding: 4px 8px; border-radius: 6px;
    border: 1px solid var(--line); background: var(--card); color: var(--fg);
  }
  .opts select:disabled { opacity: .45; }
  .row {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 10px 12px; border-radius: 8px; cursor: pointer; border: 1px solid transparent;
  }
  .row:hover { background: var(--hover); }
  .results { margin-top: 10px; }
  .results .row { border-bottom: 1px solid var(--line); border-radius: 0; }
  .go {
    font-size: 12px; color: var(--accent); border: 1px solid var(--line);
    padding: 3px 10px; border-radius: 20px; white-space: nowrap;
  }
  .mix { margin-top: 28px; }
  .mix h2 { font-size: 15px; color: var(--muted); font-weight: 600; margin: 0 0 8px; }
  .mix .seed { font-size: 18px; font-weight: 600; margin: 0 0 14px; }
  ol { margin: 0; padding: 0; list-style: none; counter-reset: t; }
  ol li {
    counter-increment: t; padding: 9px 12px 9px 40px; position: relative;
    border-bottom: 1px solid var(--line);
  }
  ol li::before {
    content: counter(t); position: absolute; left: 12px; color: var(--muted);
    font-variant-numeric: tabular-nums; font-size: 13px;
  }
  .hint { color: var(--muted); font-size: 13px; }
  .spin { color: var(--muted); font-size: 14px; padding: 12px; }
  .bar { display: flex; gap: 8px; margin: 14px 0 2px; flex-wrap: wrap; }
  .btn {
    font-size: 13px; padding: 7px 14px; border-radius: 8px; border: 1px solid var(--line);
    background: var(--card); color: var(--fg); cursor: pointer;
  }
  .btn:hover { border-color: var(--accent); color: var(--accent); }
  .btn:disabled { opacity: .5; cursor: default; }
  .status { font-size: 13px; color: var(--muted); margin: 8px 0 4px; min-height: 18px; }
  details.weights { margin-top: 10px; font-size: 13px; color: var(--muted); }
  details.weights summary { cursor: pointer; user-select: none; }
  .wsliders { display: grid; grid-template-columns: 56px 1fr 34px; gap: 6px 10px; align-items: center; margin-top: 10px; }
  .wsliders label { font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }
  .wsliders input[type=range] { width: 100%; }
  .wsliders .wval { font-size: 12px; font-variant-numeric: tabular-nums; text-align: right; }
  .player-bar {
    position: sticky; top: 0; z-index: 5; display: none; gap: 10px; align-items: center;
    background: var(--card); border: 1px solid var(--line); border-radius: 10px;
    padding: 8px 12px; margin: -8px 0 16px; box-shadow: 0 2px 8px rgba(0,0,0,.06);
  }
  .player-bar.active { display: flex; }
  .player-bar audio { flex: 1; min-width: 0; height: 32px; }
  .player-bar .nowplaying { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 40%; }
  ol li {
    display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
  }
  ol li .tlabel { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tbtn {
    font-size: 12px; line-height: 1; padding: 5px 7px; border-radius: 6px; border: 1px solid var(--line);
    background: var(--card); color: var(--fg); cursor: pointer;
  }
  .tbtn:hover { border-color: var(--accent); color: var(--accent); }
  .tbtn.on.up { color: #16a34a; border-color: #16a34a; }
  .tbtn.on.down { color: #dc2626; border-color: #dc2626; }
  .why-panel {
    flex-basis: 100%; font-size: 12px; color: var(--muted); background: var(--hover);
    border-radius: 6px; padding: 6px 10px; margin-top: 2px;
  }
  .why-panel code { font-variant-numeric: tabular-nums; }
</style>
</head>
<body>
<div class="wrap">
  <h1>Attune</h1>
  <p class="sub">{{ "{:,}".format(count) }} songs · type a song or artist, click one to hear-alike</p>
  <div class="player-bar" id="playerBar">
    <audio id="player" controls preload="none"></audio>
    <span class="nowplaying" id="nowPlaying"></span>
  </div>
  <input type="search" id="q" placeholder="e.g. black dog, beatles, miles davis" autocomplete="off" autofocus>
  <div class="opts">
    <label class="chk"><input type="checkbox" id="dedup"> Filter duplicates</label>
    <select id="dedupField" disabled title="what counts as a duplicate">
      <option value="song">same song (artist + title)</option>
      <option value="title">same title</option>
      <option value="file">same file name</option>
    </select>
    {% if engine != 'musicip' %}
    <label class="chk" title="Pick a less samey set via MMR diversity re-ranking">
      <input type="checkbox" id="variety"> Variety
    </label>
    <label class="chk" title="Reorder the mix for gentler track-to-track transitions">
      <input type="checkbox" id="flow"> Smooth flow
    </label>
    {% endif %}
  </div>
  {% if engine == 'musicip' %}
  <details class="weights">
    <summary>MusicIP mix controls</summary>
    <div class="wsliders">
      <label for="mip_style">style</label>
      <input type="range" id="mip_style" min="0" max="{{ musicip_style_max }}" step="1" value="{{ musicip_style }}">
      <span class="wval" id="mip_style_v">{{ musicip_style }}</span>
      <label for="mip_variety">variety</label>
      <input type="range" id="mip_variety" min="0" max="9" step="1" value="{{ musicip_variety }}">
      <span class="wval" id="mip_variety_v">{{ musicip_variety }}</span>
    </div>
  </details>
  {% else %}
  <details class="weights">
    <summary>Mix weights</summary>
    <div class="wsliders">
      <label for="w_clap">clap</label>
      <input type="range" id="w_clap" min="0" max="2" step="0.05" value="{{ weights['clap'] }}">
      <span class="wval" id="w_clap_v">{{ weights['clap'] }}</span>
      <label for="w_lib">lib</label>
      <input type="range" id="w_lib" min="0" max="2" step="0.05" value="{{ weights['lib'] }}">
      <span class="wval" id="w_lib_v">{{ weights['lib'] }}</span>
      <label for="w_genre">genre</label>
      <input type="range" id="w_genre" min="0" max="2" step="0.05" value="{{ weights['genre'] }}">
      <span class="wval" id="w_genre_v">{{ weights['genre'] }}</span>
      <label for="w_bpm">bpm</label>
      <input type="range" id="w_bpm" min="0" max="2" step="0.05" value="{{ weights['bpm'] }}">
      <span class="wval" id="w_bpm_v">{{ weights['bpm'] }}</span>
      <label for="w_era">era</label>
      <input type="range" id="w_era" min="0" max="2" step="0.05" value="{{ weights['era'] }}">
      <span class="wval" id="w_era_v">{{ weights['era'] }}</span>
    </div>
  </details>
  {% endif %}
  <div class="results" id="results"></div>
  <div class="mix" id="mix"></div>
</div>
<script>
const q = document.getElementById('q');
const results = document.getElementById('results');
const mixEl = document.getElementById('mix');
const PLEX = {{ 'true' if plex else 'false' }};
const ENGINE = {{ (engine == 'musicip') | tojson }};
const dedupCk = document.getElementById('dedup');
const dedupSel = document.getElementById('dedupField');
const varietyCk = document.getElementById('variety');
const flowCk = document.getElementById('flow');
const player = document.getElementById('player');
const playerBar = document.getElementById('playerBar');
const nowPlaying = document.getElementById('nowPlaying');
const SLIDER_KEYS = ['clap', 'lib', 'genre', 'bpm', 'era'];
let timer = null, seq = 0;
let cur = { i: null, size: 15, liked: new Set(), disliked: new Set() };

function dedupParam() { return dedupCk.checked ? '&dedup=' + dedupSel.value : ''; }

function varietyParam() { return (varietyCk && varietyCk.checked) ? '&variety=1' : ''; }
function flowParam() { return (flowCk && flowCk.checked) ? '&flow=1' : ''; }

function weightParams() {
  return SLIDER_KEYS.map(k => '&' + k + '=' + document.getElementById('w_' + k).value).join('');
}

function musicipParams() {
  const style = document.getElementById('mip_style').value;
  const variety = document.getElementById('mip_variety').value;
  return '&style=' + style + '&variety=' + variety;
}

if (ENGINE) {
  ['mip_style', 'mip_variety'].forEach(id => {
    const el = document.getElementById(id);
    const out = document.getElementById(id + '_v');
    el.addEventListener('input', () => { out.textContent = el.value; });
    el.addEventListener('change', () => { if (cur.i !== null) makeMix(cur.i); });
  });
} else {
  SLIDER_KEYS.forEach(k => {
    const el = document.getElementById('w_' + k);
    const out = document.getElementById('w_' + k + '_v');
    el.addEventListener('input', () => { out.textContent = el.value; });
    el.addEventListener('change', () => { if (cur.i !== null) makeMix(cur.i); });
  });
}

function refresh() {
  const term = q.value.trim();
  if (term) runSearch(term);
  if (cur.i !== null) makeMix(cur.i);
}
dedupCk.addEventListener('change', () => { dedupSel.disabled = !dedupCk.checked; refresh(); });
dedupSel.addEventListener('change', refresh);
if (varietyCk) varietyCk.addEventListener('change', refresh);
if (flowCk) flowCk.addEventListener('change', refresh);

q.addEventListener('input', () => {
  clearTimeout(timer);
  const term = q.value.trim();
  if (!term) { results.innerHTML = ''; return; }
  timer = setTimeout(() => runSearch(term), 180);
});

async function runSearch(term) {
  const mine = ++seq;
  const r = await fetch('/api/search?q=' + encodeURIComponent(term) + dedupParam());
  if (mine !== seq) return;               // a newer keystroke already fired
  const data = await r.json();
  if (!data.results.length) { results.innerHTML = '<div class="spin">No matches.</div>'; return; }
  results.innerHTML = data.results.map(x =>
    `<div class="row" data-i="${x.i}"><span>${esc(x.label)}</span><span class="go">make mix →</span></div>`
  ).join('') + (data.truncated ? '<div class="hint" style="padding:8px 12px">Showing first 50 — narrow your search.</div>' : '');
  results.querySelectorAll('.row').forEach(el =>
    el.addEventListener('click', () => makeMix(el.dataset.i, el.querySelector('span').textContent)));
}

async function makeMix(i, label) {
  cur.i = i;
  cur.liked = new Set();
  cur.disliked = new Set();
  mixEl.innerHTML = '<div class="spin">Building a playlist that sounds like it…</div>';
  const extra = ENGINE ? musicipParams() : (weightParams() + varietyParam() + flowParam());
  const r = await fetch('/api/mix?i=' + i + '&size=' + cur.size + dedupParam() + extra);
  const data = await r.json();
  if (data.error || !data.tracks || !data.tracks.length) {
    mixEl.innerHTML = '<div class="spin">Couldn\\'t build a mix for that one.</div>'; return;
  }
  renderMix(data.seed, data.tracks);
}

function renderMix(seedLabel, tracks) {
  let bar = '<button class="btn" id="dlM3u">⬇ Download .m3u8</button>';
  if (PLEX) bar += '<button class="btn" id="toPlex">＋ Send to Plex</button>';
  mixEl.innerHTML = '<div class="mix">'
    + '<h2>Sounds like</h2>'
    + '<p class="seed">' + esc(seedLabel) + '</p>'
    + '<div class="bar">' + bar + '</div>'
    + '<div class="status" id="xstatus"></div>'
    + '<ol>' + tracks.map(renderTrackRow).join('') + '</ol></div>';
  document.getElementById('dlM3u').addEventListener('click', exportM3u);
  if (PLEX) document.getElementById('toPlex').addEventListener('click', sendPlex);
  wireTrackRows();
  mixEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderTrackRow(t) {
  if (ENGINE) {
    // musicip engine: no thumbs/refine or why/explain -- those need our CLAP vectors.
    return `<li data-i="${t.i}">`
      + `<button class="tbtn play" title="Play">▶</button>`
      + `<span class="tlabel">${esc(t.label)}</span>`
      + `</li>`;
  }
  const up = cur.liked.has(t.i) ? 'on up' : '';
  const down = cur.disliked.has(t.i) ? 'on down' : '';
  return `<li data-i="${t.i}">`
    + `<button class="tbtn play" title="Play">▶</button>`
    + `<span class="tlabel">${esc(t.label)}</span>`
    + `<button class="tbtn up ${up}" title="More like this">👍</button>`
    + `<button class="tbtn down ${down}" title="Less like this">👎</button>`
    + `<button class="tbtn why" title="Why this track?">?</button>`
    + `<div class="why-panel" style="display:none"></div>`
    + `</li>`;
}

function wireTrackRows() {
  mixEl.querySelectorAll('ol li').forEach(li => {
    const i = parseInt(li.dataset.i, 10);
    li.querySelector('.play').addEventListener('click', () => playTrack(i, li.querySelector('.tlabel').textContent));
    if (ENGINE) return;    // no refine/explain controls to wire in musicip mode
    li.querySelector('.up').addEventListener('click', () => rate(i, 'liked'));
    li.querySelector('.down').addEventListener('click', () => rate(i, 'disliked'));
    li.querySelector('.why').addEventListener('click', () => toggleWhy(i, li));
  });
}

function playTrack(i, label) {
  player.src = '/audio?i=' + i;
  playerBar.classList.add('active');
  nowPlaying.textContent = label;
  player.play().catch(() => {});
}

async function rate(i, kind) {
  if (cur.i === null) return;
  const other = kind === 'liked' ? cur.disliked : cur.liked;
  other.delete(i);
  const set = kind === 'liked' ? cur.liked : cur.disliked;
  if (set.has(i)) set.delete(i); else set.add(i);

  const st = document.getElementById('xstatus');
  if (st) st.textContent = 'Refining…';
  try {
    const r = await fetch('/api/refine', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        i: cur.i, size: cur.size,
        liked: Array.from(cur.liked), disliked: Array.from(cur.disliked),
      }),
    });
    const data = await r.json();
    if (data.error || !data.tracks) { if (st) st.textContent = '✗ ' + (data.error || 'refine failed'); return; }
    renderMix(data.seed, data.tracks);
  } catch (e) {
    if (st) st.textContent = '✗ ' + e;
  }
}

async function toggleWhy(i, li) {
  const panel = li.querySelector('.why-panel');
  if (panel.style.display !== 'none') { panel.style.display = 'none'; return; }
  panel.style.display = 'block';
  panel.textContent = 'Loading…';
  try {
    const r = await fetch('/api/explain?seed=' + cur.i + '&cand=' + i);
    const d = await r.json();
    if (d.error) { panel.textContent = '✗ ' + d.error; return; }
    const parts = ['clap', 'lib', 'genre', 'bpm', 'key', 'era']
      .map(k => k + '=<code>' + d[k].toFixed(3) + '</code>').join('  ');
    panel.innerHTML = parts + '  &nbsp;→&nbsp; total=<code>' + d.total.toFixed(3) + '</code>';
  } catch (e) {
    panel.textContent = '✗ ' + e;
  }
}

async function exportM3u() {
  if (cur.i === null) return;
  const st = document.getElementById('xstatus');
  // the export routes rebuild the mix from these args -- omit them and you export a
  // DIFFERENT mix than the one on screen.
  const extra = ENGINE ? musicipParams() : (weightParams() + varietyParam() + flowParam());
  const url = '/api/export/m3u?i=' + cur.i + '&size=' + cur.size + dedupParam() + extra;
  // fetch instead of a plain navigation so a root-not-configured fallback (server falls
  // back to local paths rather than 400ing -- see X-Attune-Export-Fallback) is visible
  // here instead of silently downloading paths the operator didn't ask for.
  try {
    const r = await fetch(url);
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      if (st) st.textContent = '✗ ' + (d.error || 'export failed');
      return;
    }
    const blob = await r.blob();
    const dispo = r.headers.get('Content-Disposition') || '';
    const m = /filename="([^"]+)"/.exec(dispo);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = m ? m[1] : 'like-mix.m3u8';
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(a.href);
    const usedFlavor = r.headers.get('X-Attune-Export-Flavor-Used');
    if (st) st.textContent = r.headers.get('X-Attune-Export-Fallback') === '1'
      ? `Exported with ${usedFlavor} paths (the requested flavor's root isn't configured yet).`
      : '';
  } catch (e) {
    if (st) st.textContent = '✗ ' + e;
  }
}

async function sendPlex() {
  if (cur.i === null) return;
  const btn = document.getElementById('toPlex'), st = document.getElementById('xstatus');
  btn.disabled = true;
  st.textContent = 'Sending to Plex (indexing the library on first use — a few seconds)…';
  try {
    const extra = ENGINE ? musicipParams() : (weightParams() + varietyParam() + flowParam());
    const r = await fetch('/api/export/plex?i=' + cur.i + '&size=' + cur.size + dedupParam() + extra,
                          { method: 'POST' });
    const d = await r.json();
    st.textContent = d.ok
      ? '✓ Added to Plex — ' + d.matched + ' tracks'
        + (d.missed && d.missed.length ? ' (' + d.missed.length + ' not in Plex)' : '') + '.'
      : '✗ ' + (d.error || 'Plex export failed');
  } catch (e) {
    st.textContent = '✗ ' + e;
  } finally {
    btn.disabled = false;
  }
}

function esc(s) {
  return s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
</script>
</body>
</html>"""


def main():
    ap = argparse.ArgumentParser(description="Attune web front-end.")
    ap.add_argument("--db", default=None,
                    help="path to an analyzed+CLAP-embedded mixer SQLite DB (see scan.py / "
                         "embed.py). Falls back to ATTUNE_DB, then settings.json.")
    ap.add_argument("--host", default="127.0.0.1", help="bind host (default: 127.0.0.1; use 0.0.0.0 for LAN)")
    ap.add_argument("--port", type=int, default=8778, help="port (default: 8778)")
    ap.add_argument("--engine", choices=("musicip", "v2", "learned", "auto"), default=None,
                    help="mix engine: 'musicip' drives a live MusicIP Mixer for search/mix; "
                         "'v2' uses our own CLAP/librosa HybridEngine with the full "
                         "weights/refine/mmr/flow UI; 'learned' uses the distilled-metric "
                         "ONNX head (selectable only -- not default until it wins a blind "
                         "ear test); 'auto' probes MusicIP and falls back "
                         "to v2. Falls back to settings.json (default: auto).")
    ap.add_argument("--musicip-url", default=None,
                    help="MusicIP Mixer HTTP API base URL (only used with --engine musicip)")
    ap.add_argument("--profile", choices=("v2", "sound", "musicip"), default=None,
                    help="the hybrid engine's scoring profile. Left out, the library decides "
                         "(the sound profile for trained-weight fingerprints, else V2). "
                         "'musicip' is the MusicIP-taught head (2026-10-06), selectable here "
                         "only; it refuses a library of the earlier fingerprint kind.")
    ap.add_argument("--playlists", default=None,
                    help="folder of .m3u/.m3u8 playlists to browse, and the ONLY folder "
                         "'Save to playlist folder' can write into. Falls back to "
                         "ATTUNE_PLAYLIST_DIR, then settings.json.")
    args = ap.parse_args()

    # CLI > env > settings.json > default — the one precedence chain (config.py).
    cfgmod = _load_config()
    settings = cfgmod.load()
    db = cfgmod.effective(args.db, "ATTUNE_DB", "db_path", settings)
    engine = cfgmod.effective(args.engine, "ATTUNE_ENGINE", "engine", settings) or "auto"
    # A STORED "learned" is the broken choice, not a deliberate one: it produced
    # ordinary V2 mixes anyway and switched off Radio, Blend, Adventure, thumbs-up
    # steering and Explain (ISSUES.md row 16). Anyone left holding it from an earlier
    # build starts on auto instead, and is told why rather than finding five features
    # missing. An EXPLICIT --engine learned still wins, because that is somebody
    # choosing it knowingly, which release ruling 10 keeps.
    if engine == "learned" and args.engine != "learned":
        print("Your saved engine was 'Learned metric', which never actually changed "
              "your mixes and switched off Radio, Blend, Adventure, thumbs up/down and "
              "Explain. Starting on Auto instead. Preferences no longer offers it.")
        engine = "auto"
    musicip_url = cfgmod.effective(args.musicip_url, "ATTUNE_MUSICIP_URL",
                                   "musicip_url", settings)
    playlists = cfgmod.effective(args.playlists, "ATTUNE_PLAYLIST_DIR",
                                 "playlist_dir", settings)
    if not db:
        # Same first-run fallback the desktop shell takes: no library configured
        # anywhere is a starting point, not an error, and the answer is the same file in
        # the same place whichever way Attune was started. This used to name a flag, an
        # environment variable and a settings file -- three things, none of them a
        # button. (Raised by the cold Fable audit of this change, 2026-09-20.)
        db = os.path.join(cfgmod.config_dir(), "mixer.db")
        print(f"No library configured — starting a new one at {db}")
    if engine == "auto":
        # same probe the desktop launcher does: use MusicIP if it's live, else v2.
        # A short-timeout socket pre-check comes FIRST: measured 2026-07-22, with
        # MusicIP not running port 10002 drops the SYN rather than refusing it, so
        # urllib against "localhost" (::1 then 127.0.0.1) burned 4.13s on every
        # single launch before falling back to v2. See desktop/app_desktop.py.
        import socket
        import urllib.request
        from urllib.parse import urlsplit
        u = urlsplit((musicip_url or "http://localhost:10002"))
        host, port_ = u.hostname or "127.0.0.1", u.port or 10002
        engine = "v2"
        try:
            with socket.create_connection((host, port_), timeout=0.25):
                pass
            with urllib.request.urlopen(f"http://{host}:{port_}/api/version",
                                        timeout=2.0) as r:
                engine = "musicip" if b"MusicIP" in r.read(64) else "v2"
        except Exception:
            engine = "v2"
        print(f"engine=auto -> {engine}")
    app = create_app(db, engine_name=engine, musicip_url=musicip_url,
                     playlist_dir=playlists or None, profile=args.profile)
    print(f"Serving on http://{args.host}:{args.port} (engine={engine}"
          + (f", profile={args.profile}" if args.profile else "") + ")")
    # threaded=True is REQUIRED for a media player: the default single-threaded dev server
    # serializes every request, so while the browser fetches a whole track to decode its
    # waveform (a big transfer over /audio) or computes a mix, the CURRENTLY PLAYING audio's
    # range requests queue behind it and playback stutters. Safe here: per-request SQLite
    # connections (check_same_thread satisfied), eng.w patched under weights_lock, writes under
    # UserData/ArtCache locks, and all other shared state is read-only or GIL-atomic.
    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
