"""Every audio playlist on Plex, opened and edited from Attune's window (2026-12-18).

Nearly all playlist editing happens on the PC, in Attune's window, so a change made there
saves itself to the playlist on Plex, and a change made in Plexamp or Plex shows up here.

So there is no Save step for a Plex playlist. Each edit in the window is one call here,
the call changes the playlist on the server at once, and the answer is the playlist READ
BACK off the server, so what the window shows afterwards is what Plex holds, not what was
sent. Attune keeps no copy of a Plex playlist: every open reads it fresh, which is what
makes a change made in Plexamp show up here (the window also asks every 30 seconds
whether any playlist's `updated` stamp moved).

  GET  /api/plex/lists                     every audio playlist: key, title, smart, count, updated
  GET  /api/plex/list?key=K                one playlist's songs, matched to the library
  POST /api/plex/list/add     {key, ids}   append library songs, in order
  POST /api/plex/list/remove  {key, pids}  take slots out
  POST /api/plex/list/move    {key, pid, after}  one slot to just after another (none = top)
  POST /api/plex/list/order   {key, rks}   the whole running order at once (a column sort)
  POST /api/plex/list/rename  {key, title}
  POST /api/plex/list/delete  {key}

Rules held here, not in the window:
  * A smart playlist (Plex builds it from a rule) is refused for every write. It has no
    slots to edit; its songs are whatever the rule finds.
  * Before a whole-list replace or a delete, the list's songs are written to a file under
    <config_dir>/plex-backups/, title and Plex file path in order, so nothing that cannot
    be undone in Plex is lost.
  * Writes are this-machine only, the same rule /api/export/plex and the folder mirror use.
"""
import os
import re
import time

from flask import Blueprint, jsonify, request


def register(app, ctx):
    """ctx: eng, lib, locked, get_px (-> PlexExporter, raises RuntimeError with a
    sentence), mapper, plex_key (export.plex_key), config_dir (-> str)."""
    eng, lib, locked = ctx["eng"], ctx["lib"], ctx["locked"]
    get_px, mapper = ctx["get_px"], ctx["mapper"]
    plex_key = ctx["plex_key"]           # export.plex_key: how two Plex paths are compared
    bp = Blueprint("plexlists", __name__)
    rev = {"n": -1, "map": {}}           # Plex file path -> pool index, rebuilt when the pool changes

    def _guard():
        return request.environ.get("attune.caller") in ("pc", "paired")   # lanaccess.decide

    def _reverse():
        """Plex's path for every library song, mapped back to the song. Built with the
        same mapper the exports use, so a song matches here exactly when an export of it
        would land on the same file. About 21,000 string rewrites; rebuilt only when the
        pool's size changes (a scan or a reload), or when either music folder is changed
        in Preferences, which now takes effect without a restart. Keys go through
        plex_key(), the same comparison PlexExporter.match() uses."""
        stamp = (len(eng.paths), mapper.local_root, mapper.plex_root)
        if rev["n"] != stamp:
            m = {}
            for i, p in enumerate(eng.paths):
                try:
                    m[plex_key(mapper.to_plex(p))] = i
                except ValueError:
                    pass
            rev["map"], rev["n"] = m, stamp
        return rev["map"]

    def _rows(px, key):
        """The playlist as the window's rows. A song the library has comes back as its
        ordinary library row; one it does not (not analyzed, or a path the mapper does not
        cover) comes back as a row of Plex's own words with i = -1. Every row carries its
        slot (pid) and Plex's song key (rk), which is what every edit sends back."""
        info = px.playlist_info(key)
        tracks = px.playlist_tracks(key)
        r = _reverse()
        rows, outside = [], 0
        for t in tracks:
            i = r.get(plex_key(t["file"]))
            if i is not None and 0 <= i < lib.n:
                row = lib.row(i)
            else:
                outside += 1
                row = {"i": -1, "track": 0, "title": t["title"], "artist": t["artist"],
                       "album": t["album"], "year": None, "genre": "",
                       "length": f"{t['seconds'] // 60}:{t['seconds'] % 60:02d}",
                       "seconds": t["seconds"], "status": "Not in Attune",
                       "rating": 0, "plays": 0, "outside": True,
                       "why": "Plex has this song but Attune's library does not."}
            row["pid"], row["rk"] = t["pid"], t["rk"]
            rows.append(row)
        return dict(ok=True, key=str(key), title=info["title"], smart=info["smart"],
                    updated=info["updated"], rows=rows, outside=outside)

    def _px():
        try:
            return get_px(), None
        except RuntimeError as e:
            return None, (jsonify(ok=False, configured=False, error=str(e)), 400)

    def _writable(px, key):
        """(info, None) when this playlist may be written, else (None, response)."""
        try:
            info = px.playlist_info(key)
        except KeyError:
            return None, (jsonify(ok=False, gone=True,
                                  error="That playlist is no longer on Plex."), 404)
        if info["smart"]:
            return None, (jsonify(ok=False, error="Plex builds this playlist from a rule, "
                                  "so its songs cannot be edited here. Change the rule "
                                  "in Plex."), 400)
        return info, None

    def _backup(px, info, why):
        """Write the list's songs to a file before a change that cannot be undone in
        Plex. Returns the file's path. Raises if it cannot, so the change does not run."""
        tracks = px.playlist_tracks(info["key"])
        d = os.path.join(ctx["config_dir"](), "plex-backups")
        os.makedirs(d, exist_ok=True)
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", info["title"]).strip()[:80] or "playlist"
        path = os.path.join(d, f"{safe} {time.strftime('%Y-%m-%d %H%M%S')} {why}.m3u8")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("#EXTM3U\n")
            f.write(f"#PLAYLIST:{info['title']}\n")
            for t in tracks:
                f.write(f"#EXTINF:{t['seconds']},{t['artist']} - {t['title']}\n{t['file']}\n")
        return path

    def _fail(e):
        return jsonify(ok=False, error=f"Plex did not take the change: {e}"), 502

    def _body():
        b = request.get_json(silent=True) or {}
        return b, str(b.get("key") or "").strip()

    @bp.get("/api/plex/lists")
    def plex_lists():
        if not _guard():
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        px, err = _px()
        if err:
            return err
        try:
            lists = px.list_playlists()
        except Exception as e:                                  # noqa: BLE001
            return jsonify(ok=False, error=f"Plex did not answer: {e}"), 502
        lists.sort(key=lambda p: p["title"].lower())
        return jsonify(ok=True, lists=lists)

    @bp.get("/api/plex/list")
    @locked
    def plex_list():
        if not _guard():
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        key = (request.args.get("key") or "").strip()
        px, err = _px()
        if err:
            return err
        try:
            return jsonify(_rows(px, key))
        except KeyError:
            return jsonify(ok=False, gone=True, error="That playlist is no longer on Plex."), 404
        except Exception as e:                                  # noqa: BLE001
            return jsonify(ok=False, error=f"Plex did not answer: {e}"), 502

    def _write(fn):
        """The shape every edit shares: guard, connect, refuse a smart or vanished list,
        run the change, answer with the list read back off the server."""
        if not _guard():
            return jsonify(ok=False, error="only available on the Attune machine itself"), 403
        body, key = _body()
        if not key:
            return jsonify(ok=False, error="no playlist named"), 400
        px, err = _px()
        if err:
            return err
        info, err = _writable(px, key)
        if err:
            return err
        try:
            extra = fn(px, key, info, body) or {}
        except ValueError as e:
            return jsonify(ok=False, error=str(e)), 400
        except Exception as e:                                  # noqa: BLE001
            return _fail(e)
        if extra.get("deleted"):
            return jsonify(ok=True, **extra)
        out = _rows(px, key)
        out.update(extra)
        return jsonify(out)

    @bp.post("/api/plex/list/add")
    @locked
    def plex_add():
        def run(px, key, info, body):
            try:
                ids = [int(x) for x in body.get("ids") or []]
            except (TypeError, ValueError):
                raise ValueError("bad ids")
            paths = [eng.paths[i] for i in ids if 0 <= i < len(eng.paths)]
            if not paths:
                raise ValueError("No songs to add.")
            if px._index is None:
                px.build_index()
            keys, missed = px.match(paths)
            if missed:
                # Plex may have scanned new music since the index was built: ask once more.
                px.build_index()
                keys, missed = px.match(paths)
            if not keys:
                raise ValueError("Plex does not have "
                                 + ("that song" if len(paths) == 1 else "those songs")
                                 + " in its library yet.")
            before = {t["rk"] for t in px.playlist_tracks(key)}
            px.add_items(key, keys)
            return {"added": len([k for k in keys if str(k) not in before]),
                    "already": len([k for k in keys if str(k) in before]),
                    "missed": [os.path.basename(p) for p in missed]}
        return _write(run)

    @bp.post("/api/plex/list/remove")
    @locked
    def plex_remove():
        def run(px, key, info, body):
            pids = [str(p) for p in body.get("pids") or [] if p is not None]
            if not pids:
                raise ValueError("No songs picked to remove.")
            have = {str(t["pid"]) for t in px.playlist_tracks(key)}
            gone = [p for p in pids if p not in have]
            if gone:
                raise ValueError("The playlist changed on Plex since it was opened. "
                                 "It has been read again; try once more.")
            # One song taken out is put back by adding it again. Several at once (Ctrl+A
            # then Delete empties a playlist) is not, so the list is saved to a file first,
            # the same as before a delete or a whole-order change.
            saved = _backup(px, info, "before remove") if len(pids) > 1 else None
            for p in pids:
                px.remove_item(key, p)
            out = {"removed": len(pids)}
            if saved:
                out["backup"] = saved
            return out
        return _write(run)

    @bp.post("/api/plex/list/move")
    @locked
    def plex_move():
        def run(px, key, info, body):
            pid = body.get("pid")
            after = body.get("after")
            have = {str(t["pid"]) for t in px.playlist_tracks(key)}
            if str(pid) not in have or (after is not None and str(after) not in have):
                raise ValueError("The playlist changed on Plex since it was opened. "
                                 "It has been read again; try once more.")
            px.move_item(key, pid, after)
            return {"moved": 1}
        return _write(run)

    @bp.post("/api/plex/list/order")
    @locked
    def plex_order():
        def run(px, key, info, body):
            rks = [str(k) for k in body.get("rks") or []]
            now = [t["rk"] for t in px.playlist_tracks(key)]
            if sorted(rks) != sorted(now):
                raise ValueError("The playlist changed on Plex since it was opened. "
                                 "It has been read again; sort it once more.")
            saved = _backup(px, info, "before reorder")
            try:
                px.replace_items(key, rks)
            except Exception as e:                              # noqa: BLE001
                # The order is saved by emptying the playlist and filling it again, so a
                # failure part way leaves it short on Plex. Say where the copy is.
                raise RuntimeError(f"{e}. The playlist may be incomplete on Plex now; "
                                   f"the songs as they were are saved in {saved}") from e
            after = [t["rk"] for t in px.playlist_tracks(key)]
            if after != rks:
                raise RuntimeError("the order read back is not the order sent; "
                                   f"the songs as they were are saved in {saved}")
            return {"backup": saved}
        return _write(run)

    @bp.post("/api/plex/list/rename")
    @locked
    def plex_rename():
        def run(px, key, info, body):
            title = " ".join(str(body.get("title") or "").split())[:200]
            if not title:
                raise ValueError("Type a name first.")
            px.rename_playlist(key, title)
            return {"renamed": title}
        return _write(run)

    @bp.post("/api/plex/list/delete")
    @locked
    def plex_delete():
        def run(px, key, info, body):
            saved = _backup(px, info, "before delete")
            px.delete_playlist(key)
            return {"deleted": True, "title": info["title"], "backup": saved}
        return _write(run)

    app.register_blueprint(bp)
