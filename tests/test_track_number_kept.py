"""The track number each song's tag says is kept in the library file, so a row of the song list
never opens the song file for it (TODO.md row 80, Joe's yes 2026-12-19).

Before this, a page of 200 songs not shown before took 1.6 seconds with the Track column on,
all of it opening 200 files. The number now sits beside bitrate and format in the `audioinfo`
table, filled by the background pass that already opens every file once.
"""
import os
import sqlite3
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "web"))
import audioinfo          # noqa: E402
import studio             # noqa: E402

OLD_TABLE = """CREATE TABLE audioinfo (path TEXT PRIMARY KEY, bitrate INTEGER, sample_rate INTEGER,
               channels INTEGER, mode TEXT, codec TEXT, read_at INTEGER)"""


class Lib:
    """As much of LibraryIndex as the kept details touch."""
    tag_trackno = staticmethod(studio.LibraryIndex.tag_trackno)
    trackno = studio.LibraryIndex.trackno

    def __init__(self, paths):
        self.paths, self.n = list(paths), len(paths)
        self.idx = {p: i for i, p in enumerate(paths)}
        self.fno = [40 + i for i in range(self.n)]
        self._trackno, self._trackno_lock = {}, threading.Lock()
        self.tracktag = [None] * self.n


@pytest.fixture()
def opened(monkeypatch):
    """Every file the code opens, split by which reader asked. Each tag says track 5 of 9."""
    import mutagen
    seen = {"tag": [], "header": []}

    def fake(path, easy=False):
        seen["tag" if easy else "header"].append(path)
        return {"tracknumber": ["5/9"]} if easy else None

    monkeypatch.setattr(mutagen, "File", fake)
    return seen


@pytest.fixture()
def library(tmp_path):
    """A library made before the change: three songs, the first two with a row already,
    the third a file that is not there."""
    songs = [str(tmp_path / f"{n}.mp3") for n in ("a", "b", "gone")]
    for s in songs[:2]:
        open(s, "wb").close()
    db = str(tmp_path / "lib.db")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE tracks (path TEXT PRIMARY KEY, mtime INTEGER)")
    con.executemany("INSERT INTO tracks VALUES (?, ?)", [(s, 1000) for s in songs])
    con.execute(OLD_TABLE)
    con.executemany("INSERT INTO audioinfo VALUES (?, 320, 44100, 2, 'CBR', 'mp3', 2000)", [(s,) for s in songs])
    con.commit(); con.close()
    return db, songs


def _run(job):
    job.start()
    if job.thread is not None:
        job.thread.join(30)
    assert not job.running and job.error == ""


def test_an_older_library_gains_the_column_and_one_pass_fills_it(library, opened):
    db, songs = library
    lib = Lib(songs)
    info = audioinfo.AudioInfo(db, lib)
    assert lib.tracktag == [None, None, None] and lib.bitrate == [320, 320, 320]
    assert info.unread_paths() == [] and info.untracked_paths() == songs

    job = audioinfo.AudioInfoJob(info)
    _run(job)
    assert job.total == 3 and job.read == 3
    assert opened["header"] == []                     # bitrate and format were there: not read again
    assert opened["tag"] == songs[:2]                 # one open a song, and none for the missing file
    con = sqlite3.connect(db)
    assert dict(con.execute("SELECT path, track FROM audioinfo")) == {songs[0]: 5, songs[1]: 5, songs[2]: None}
    assert con.execute("SELECT COUNT(*) FROM audioinfo WHERE bitrate = 320").fetchone()[0] == 3
    con.close()
    assert lib.tracktag == [5, 5, None]               # mirrored, so the column fills without a reload

    # a second start finds only the missing file to look at, and writes nothing for it
    opened["tag"].clear()
    assert info.untracked_paths() == [songs[2]]
    _run(job)
    assert opened["tag"] == []
    # and a library loaded afterwards starts with the numbers
    lib2 = Lib(songs)
    audioinfo.AudioInfo(db, lib2)
    assert lib2.tracktag == [5, 5, None]


def test_a_row_uses_the_kept_number_and_opens_no_file(opened):
    lib = Lib(["x.mp3", "y.mp3", "z.mp3"])
    lib.tracktag = [3, 0, None]
    assert lib.trackno(0) == 3 and lib.trackno(1) == 41     # a tag with no number: the file name's digits
    assert opened["tag"] == []
    assert lib.trackno(2) == 5                              # not read yet: the file, as before
    assert opened["tag"] == ["z.mp3"]


def test_a_new_song_gets_its_number_with_its_other_details(library, opened):
    db, songs = library
    con = sqlite3.connect(db); con.execute("DELETE FROM audioinfo WHERE path = ?", (songs[0],)); con.commit(); con.close()
    lib = Lib(songs)
    info = audioinfo.AudioInfo(db, lib)
    assert info.unread_paths() == [songs[0]]
    _run(audioinfo.AudioInfoJob(info))
    assert opened["header"] == [songs[0]]             # the new song's header is read
    con = sqlite3.connect(db)
    assert con.execute("SELECT track FROM audioinfo WHERE path = ?", (songs[0],)).fetchone()[0] == 5
    con.close()


def test_a_file_the_scan_saw_change_is_read_again(library, opened):
    db, songs = library
    lib = Lib(songs)
    info = audioinfo.AudioInfo(db, lib)
    _run(audioinfo.AudioInfoJob(info))
    con = sqlite3.connect(db)
    con.execute("UPDATE tracks SET mtime = (SELECT read_at FROM audioinfo WHERE path = ?) + 60 WHERE path = ?", (songs[1], songs[1]))
    con.commit(); con.close()
    assert info.untracked_paths() == [songs[1], songs[2]]


def test_an_edit_of_the_tags_is_kept_too(library, opened, monkeypatch):
    db, songs = library
    lib = Lib(songs)
    info = audioinfo.AudioInfo(db, lib)
    _run(audioinfo.AudioInfoJob(info))
    lib.trackno(0)                                    # the row was shown: 5 sits in the row cache
    import mutagen
    monkeypatch.setattr(mutagen, "File", lambda path, easy=False: {"tracknumber": ["8"]})
    info.reread_track(songs[0])
    assert lib.tracktag[0] == 8 and lib.trackno(0) == 8
    con = sqlite3.connect(db)
    assert con.execute("SELECT track FROM audioinfo WHERE path = ?", (songs[0],)).fetchone()[0] == 8
    con.close()
