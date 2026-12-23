"""Where Attune keeps things, and a way to open each one. TODO.md row 90.

Joe, 2026-12-21: "the locations of different playlists and where things are stored such
as default playlist location and everything else in the my preferences and settings needs
to be made clear". Preferences asks this module for the list and writes each path out
with an Open folder button beside it.

Two routes, both this-PC-only (neither is named in lanaccess.HOME, and each checks the
caller itself as well):

  GET  /api/places          every stored thing: its name, what it holds, its real path,
                            whether it is there yet, and which Preferences page changes it
  POST /api/places/open     {id}  open that folder in Explorer, or show that file selected

The open route takes a NAME from the list above, never a path. The page cannot ask for a
folder the server did not offer, so this can never become an open-anything door. It
opens Explorer only: nothing is run, made, moved or deleted. A place that is not there
yet is not created to be shown; the answer says when Attune makes it.

The list is built from what the running program is actually using (the library file and
playlist folder it started with), not only what the settings file says, because those
two take effect at the next start and the gap between them is exactly what confuses.
"""
from __future__ import annotations

import os
import subprocess
import sys

from flask import Blueprint, jsonify, request

AT_THE_PC = "only available on the Attune machine itself"


def _norm(p):
    return os.path.normpath(os.path.abspath(p)) if p else ""


def _same(a, b):
    return os.path.normcase(_norm(a)) == os.path.normcase(_norm(b))


def _explorer(path, select=False):
    """Explorer on a folder, or on a file's folder with the file selected."""
    if select:
        subprocess.Popen(["explorer", "/select,", path])
    else:
        subprocess.Popen(["explorer", path])


class Places:
    """ctx: config_dir (-> str), settings (-> dict), db_path (the library file in use),
    playlist_dir (the playlist folder in use, '' for none), program_dir (the folder the
    program's own files are in)."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.opener = _explorer          # tests swap this, so no Explorer window opens

    def _one(self, pid, name, what, path, kind="folder", page="", note="", missing=""):
        path = _norm(path)
        there = bool(path) and (os.path.isfile(path) if kind == "file" else os.path.isdir(path))
        # `problem`: it should be there and is not (a folder of yours that cannot be
        # found), as against one of Attune's own that simply has not been made yet.
        return {"id": pid, "name": name, "what": what, "path": path, "kind": kind,
                "exists": there, "page": page, "note": note,
                "missing": "" if there else missing,
                "problem": (not there) and not missing.startswith("Not there yet")}

    def list(self):
        ctx = self.ctx
        s = ctx["settings"]() or {}
        cdir = ctx["config_dir"]()
        out = []

        # ---- your music and your playlists
        in_use = ctx.get("playlist_dir") or ""
        saved = (s.get("playlist_dir") or "").strip()
        note = ""
        if saved and not _same(saved, in_use):
            note = (f"You have chosen {_norm(saved)}. Attune switches to it the next "
                    "time it starts.")
        out.append(self._one(
            "playlists", "Saved playlists",
            "Every playlist you save from the window, one .m3u8 file each. The Playlists "
            "list on the left shows this folder.",
            in_use, page="playlists", note=note,
            missing=("No folder is chosen, so Save to playlist folder is switched off. "
                     "Choose one under Playlists and export." if not in_use else
                     "This folder cannot be found. A drive that is unplugged or a "
                     "network share that is asleep looks like this.")))
        for n, folder in enumerate(s.get("library_folders") or []):
            if not (folder or "").strip():
                continue
            out.append(self._one(
                f"music-{n}", "Music folder" if n == 0 else f"Music folder {n + 1}",
                "Your song files. Attune reads them and writes only a star rating, tags "
                "or cover art you change yourself.",
                folder, page="library",
                missing="This folder cannot be found. A drive that is unplugged or a "
                        "network share that is asleep looks like this."))
        mirror = (s.get("plex_sync_folder") or "").strip()
        if mirror:
            out.append(self._one(
                "plex-mirror", "Plex mirror folder",
                "The folder of songs Attune keeps matched onto one Plex playlist.",
                mirror, page="plex", missing="This folder cannot be found."))

        # ---- what Attune knows about your music
        db = ctx.get("db_path") or ""
        saved_db = (s.get("db_path") or "").strip()
        note = ("Copies made before a change to the sound fingerprints are kept beside "
                "it, with \"backup\" in the name.")
        if saved_db and not _same(saved_db, db):
            note = (f"You have chosen {_norm(saved_db)}. Attune switches to it the next "
                    "time it starts. ") + note
        out.append(self._one(
            "library", "Library file",
            "One file holding what Attune knows about every song: its details and sound "
            "fingerprint, your stars, hearts and play counts, your auto-playlists and "
            "your recipes. The songs themselves are not in it.",
            db, kind="file", page="advanced", note=note,
            missing="This file cannot be found."))

        # ---- Attune's own folder
        out.append(self._one(
            "home", "Attune's own folder",
            "Everything below is inside this one folder. Updating or removing the "
            "program leaves it alone. Copy it to keep a spare of your setup.",
            cdir, missing="Not there yet. Attune makes it the first time you save a setting."))
        out.append(self._one(
            "settings", "Settings file",
            "Every choice on these pages, your Plex address and key, and how you left "
            "the window. It holds the Plex key, so do not share it.",
            os.path.join(cdir, "settings.json"), kind="file",
            missing="Not there yet. Attune makes it the first time you save a setting."))
        out.append(self._one(
            "last-session", "Where you left off",
            "The queue, the song and second it stopped on, the list that was open and "
            "the mix behind it, so Attune opens where you closed it. It names those "
            "songs by their file paths.",
            os.path.join(cdir, "session.json"), kind="file",
            missing="Not there yet. Attune makes it the first time you play a song or open a list."))
        out.append(self._one(
            "collections", "Collections",
            "Each collection you save, one small file each.",
            os.path.join(cdir, "collections"),
            missing="Not there yet. Attune makes it when you save your first collection."))
        out.append(self._one(
            "playlist-copies", "Playlist safety copies",
            "A playlist file as it stood before Attune saved over it (one copy a day "
            "while you edit it) or deleted it.",
            os.path.join(cdir, "playlist-backups"),
            missing="Not there yet. Attune makes it the first time you save over an existing playlist."))
        out.append(self._one(
            "plex-copies", "Plex playlist safety copies",
            "A Plex playlist's song list as it stood before Attune removed several "
            "songs from it, put it in a new order or deleted it.",
            os.path.join(cdir, "plex-backups"),
            missing="Not there yet. Attune makes it the first time you remove several songs from a "
                    "Plex playlist, reorder one or delete one."))
        out.append(self._one(
            "handed-out", "Record of what was handed out",
            "One line for each mix Attune makes and each playlist it saves, sends to "
            "Plex or copies to a drive: when, the starting song and where it went. "
            "Never what you listened to.",
            os.path.join(cdir, "ledger.jsonl"), kind="file",
            missing="Not there yet. Attune makes it the first time you make a mix."))
        out.append(self._one(
            "logs", "Log files",
            "What a scan said while it ran. Useful when a scan stops or skips songs.",
            os.path.join(cdir, "logs"),
            missing="Not there yet. Attune makes it the first time a scan runs."))

        # ---- the program
        out.append(self._one(
            "program", "The program",
            "Attune itself, with the sound model it listens with. An update replaces "
            "this folder; nothing of yours is kept in it.",
            ctx.get("program_dir") or ""))
        return out

    def open(self, pid):
        """(ok, sentence, path). Opens nothing that is not on the list or not there."""
        for p in self.list():
            if p["id"] != pid:
                continue
            if not p["exists"]:
                return False, p["missing"] or "It is not there yet.", p["path"]
            self.opener(p["path"], select=(p["kind"] == "file"))
            return True, "", p["path"]
        return False, "Attune does not keep anything by that name.", ""


def register(app, ctx):
    places = Places(ctx)
    bp = Blueprint("places", __name__)
    app.extensions["attune_places"] = places     # reachable by tests

    def _at_the_pc():
        return request.environ.get("attune.caller") == "pc"   # set by lanaccess.decide

    @bp.get("/api/places")
    def places_list():
        if not _at_the_pc():
            return jsonify(error=AT_THE_PC), 403
        return jsonify(places=places.list(), can_open=sys.platform == "win32")

    @bp.post("/api/places/open")
    def places_open():
        if not _at_the_pc():
            return jsonify(ok=False, error=AT_THE_PC), 403
        if sys.platform != "win32":
            return jsonify(ok=False, error="Opening a folder works on Windows only."), 501
        body = request.get_json(silent=True) or {}
        pid = body.get("id")
        if not isinstance(pid, str):
            return jsonify(ok=False, error="bad request"), 400
        try:
            ok, why, path = places.open(pid)
        except OSError as e:
            return jsonify(ok=False, error=f"Windows could not open it: {e}"), 500
        if not ok:
            return jsonify(ok=False, error=why, path=path), 404
        return jsonify(ok=True, path=path)

    app.register_blueprint(bp)
    return places
