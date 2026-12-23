"""Two things a stranger met on a clean PC, found by the stranger-install reader 2026-12-23.

1. The portable zip, downloaded with a browser and unzipped with Windows itself, never
   opened: Windows marks every unzipped file as downloaded, .NET refuses the marked
   Python.Runtime.dll, and the person saw "Unhandled exception in script" and a traceback.
   Attune now looks for the mark before it starts the window and says what to do.
2. Preferences said the audio reader (ffmpeg) was "not found" on a PC with no ffmpeg of its
   own, while songs were being read with the copy Attune carries: the line looked beside
   the window, and the copy sits with the analyzer program.
"""
from __future__ import annotations
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from test_settings_routes import LOCAL, client  # noqa: E402,F401  (pytest fixture)

windows_only = pytest.mark.skipif(os.name != "nt", reason="the downloaded mark is a Windows thing")


def _shell():
    sys.path.insert(0, os.path.join(ROOT, "desktop"))
    return pytest.importorskip("app_desktop", reason="pywebview is not installed here")


def _mark(path, zone):
    try:
        with open(path + ":Zone.Identifier", "w", encoding="utf-8") as f:
            f.write(f"[ZoneTransfer]\nZoneId={zone}\nHostUrl=https://example.invalid/Attune.zip\n")
    except OSError:
        pytest.skip("this disk keeps no such marks")


@windows_only
def test_a_file_windows_marked_as_downloaded_is_recognised(tmp_path):
    shell = _shell()
    dll = str(tmp_path / "Python.Runtime.dll")
    open(dll, "wb").close()
    assert shell._marked_as_downloaded(dll) is False              # an installed copy: no mark
    _mark(dll, 3)
    assert shell._marked_as_downloaded(dll) is True               # the internet zone
    _mark(dll, 4)
    assert shell._marked_as_downloaded(dll) is True
    _mark(dll, 1)
    assert shell._marked_as_downloaded(dll) is False              # the home network: .NET loads it
    assert shell._marked_as_downloaded(str(tmp_path / "gone.dll")) is False


@windows_only
def test_the_mark_is_looked_for_before_the_window_and_never_taken_off(tmp_path, monkeypatch):
    shell = _shell()
    src = open(os.path.join(ROOT, "desktop", "app_desktop.py"), encoding="utf-8").read()
    main = src[src.index("def main():"):]
    assert main.index("if _marked_as_downloaded():") < main.index("gate = _BootGate()")
    assert "_say_marked_as_downloaded()\n        return" in main
    # said in words a person can act on, and it names the installer as the other way
    say = src[src.index("def _say_marked_as_downloaded"):src.index("def _say_webview2_missing")]
    assert "Unblock" in say and "Properties" in say and "installer" in say
    # Attune does not strip the mark itself
    assert "os.remove(" not in src[src.index("def _runtime_dll"):src.index("def _say_webview2_missing")]
    # run from source there is nothing to look at; a test run can switch the look off
    assert shell._marked_as_downloaded() is False
    dll = str(tmp_path / "x.dll")
    open(dll, "wb").close()
    _mark(dll, 3)
    monkeypatch.setenv("ATTUNE_IGNORE_DOWNLOAD_MARK", "1")
    assert shell._marked_as_downloaded(dll) is False


def test_the_start_up_answer_is_only_given_under_this_machines_own_name():
    """Found by the home-network-door reader: with another site's name pointed at this PC the
    window program still said its version and its start-up error."""
    import json
    shell = _shell()
    gate = shell._BootGate()
    def ask(host):
        sent = {}
        env = {"PATH_INFO": "/api/boot"}
        if host is not None:
            env["HTTP_HOST"] = host
        body = gate(env, lambda status, headers: sent.update(status=status))
        return sent["status"][:3], json.loads(b"".join(body).decode("utf-8"))
    for own in (None, "127.0.0.1:51234", "localhost:51234", "LOCALHOST:8", "[::1]:51234", "127.0.0.1"):
        code, said = ask(own)
        assert code == "200" and "version" in said, own
    for other in ("evil.example:51234", "evil.example", "127.0.0.1.evil.example:80", "192.168.1.20:51234"):
        code, said = ask(other)
        assert code == "403" and "version" not in said and "phase" not in said, other


def test_preferences_finds_the_audio_reader_attune_carries(client, tmp_path, monkeypatch):  # noqa: F811
    exe_dir = tmp_path / "Attune"
    carried = exe_dir / "analyzer" / "_internal" / "attune" / "bin"
    carried.mkdir(parents=True)
    (carried / "ffmpeg.exe").write_bytes(b"x")
    (exe_dir / "_internal").mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(exe_dir / "_internal"), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "Attune.exe"))
    monkeypatch.setenv("PATH", str(tmp_path))                     # a PC with no ffmpeg of its own
    found = client.get("/api/settings", environ_base=LOCAL).get_json()["settings"]["ffmpeg_found"]
    assert found == str(carried / "ffmpeg.exe")


def test_a_click_beside_the_welcome_box_does_not_put_it_away():
    """Found by the cold audit of 0.3.0: a click beside the Welcome box closed it for good, even
    while its scan was running, and the Start mixing button it ends with never came up."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "web", "static", "prefs.js")
    with open(path, encoding="utf-8") as fh:
        js = fh.read()
    beside = js[js.index("document.querySelectorAll('.modalwrap').forEach("):js.index("function init()")]
    assert "if (w.id === 'wizWrap') return;" in beside
    assert "wizardSkipped" not in beside
    # the X and Skip for now still close it, and that is remembered
    assert "if (b.dataset.close === 'wizWrap') store.set('wizardSkipped', true);" in js
