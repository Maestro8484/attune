"""One Attune window per settings folder (TODO.md row 79, Joe's yes 2026-12-19): a second
copy asks the first to come forward and closes. desktop/onecopy.py.

Why: two copies on one settings folder both write settings.json; with two writers at full
speed 130 of 600 setting saves failed (_build-log/vetting/two-copies.txt).

Held here, with real processes:

  1. the first copy on a settings folder gets the lock, a second one does not;
  2. the second copy's start is what makes the first one come forward;
  3. a copy on another settings folder is a different Attune and starts;
  4. when the first copy ends, however it ends, the next start is the first copy again;
  5. the desktop program asks before it reads or writes anything, and a worker never asks.
"""
from __future__ import annotations
import os
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DESKTOP = os.path.join(ROOT, "desktop")
sys.path.insert(0, DESKTOP)

import onecopy          # noqa: E402

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the lock is Windows' own machinery")

# A stand-in first copy: takes the lock, writes "first" or "second" to a file, and when it is
# the first, appends a line to another file each time it is asked to come forward.
FIRST = """
import sys, time
sys.path.insert(0, sys.argv[1])
import onecopy
held = onecopy.first_copy(sys.argv[2])
open(sys.argv[3], 'w').write('second' if held is None else 'first')
if held is not None:
    onecopy.answer(held, lambda: open(sys.argv[4], 'a').write('asked\\n'))
    time.sleep(60)
"""


def _wait_for(path, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if os.path.exists(path) and os.path.getsize(path):
            return open(path).read()
        time.sleep(0.05)
    return None


def _start(tmp_path, settings, tag):
    said, asked = tmp_path / f"{tag}.said", tmp_path / f"{tag}.asked"
    p = subprocess.Popen([sys.executable, "-c", FIRST, DESKTOP, str(settings), str(said), str(asked)])
    return p, said, asked


def test_a_second_copy_closes_and_the_first_is_asked_to_come_forward(tmp_path):
    settings = tmp_path / "Attune"
    a, a_said, a_asked = _start(tmp_path, settings, "a")
    b = c = None
    try:
        assert _wait_for(a_said) == "first"
        b, b_said, _ = _start(tmp_path, settings, "b")
        assert _wait_for(b_said) == "second"
        assert b.wait(10) == 0                       # it closed by itself
        assert _wait_for(a_asked) == "asked\n"       # and the first copy heard it
        # a second ring is heard too
        c, c_said, _ = _start(tmp_path, settings, "c")
        assert _wait_for(c_said) == "second" and c.wait(10) == 0
        end = time.time() + 10
        while time.time() < end and open(a_asked).read() != "asked\nasked\n":
            time.sleep(0.05)
        assert open(a_asked).read() == "asked\nasked\n"
        assert a.poll() is None                      # the first copy is untouched
    finally:
        for p in (a, b, c):
            if p is not None and p.poll() is None:
                p.kill()


def test_another_settings_folder_is_another_attune(tmp_path):
    a, a_said, a_asked = _start(tmp_path, tmp_path / "one" / "Attune", "a")
    b = None
    try:
        assert _wait_for(a_said) == "first"
        b, b_said, _ = _start(tmp_path, tmp_path / "two" / "Attune", "b")
        assert _wait_for(b_said) == "first"
        time.sleep(0.5)
        assert not os.path.exists(a_asked)           # and nobody was asked to come forward
    finally:
        for p in (a, b):
            if p is not None and p.poll() is None:
                p.kill()


def test_when_the_first_copy_dies_the_next_start_is_first_again(tmp_path):
    settings = tmp_path / "Attune"
    a, a_said, _ = _start(tmp_path, settings, "a")
    b = None
    try:
        assert _wait_for(a_said) == "first"
        a.kill()                                     # no clean-up runs, as in a crash
        a.wait(10)
        b, b_said, _ = _start(tmp_path, settings, "b")
        assert _wait_for(b_said) == "first"
    finally:
        for p in (a, b):
            if p is not None and p.poll() is None:
                p.kill()


def test_the_names_follow_the_settings_folder():
    m1, e1 = onecopy.names("D:/data/Settings/Attune")
    m2, e2 = onecopy.names("d:/DATA/settings/attune/")                     # the same folder, written another way
    m3, _ = onecopy.names("D:/scratch/Attune")
    assert m1 != e1 and m1.startswith("Local") and e1.startswith("Local")
    assert onecopy.names("D:/data/Settings/Attune/.")[0] == m1
    assert m1 != m3
    assert (m2, e2) == (m1, e1)


def test_the_desktop_program_asks_first_and_a_worker_never_asks():
    with open(os.path.join(DESKTOP, "app_desktop.py"), encoding="utf-8") as f:
        src = f.read()
    main = src[src.index("def main():"):]
    worker, ask, load = main.index("_run_worker()"), main.index("onecopy.first_copy("), main.index("settings = cfg.load()")
    assert worker < ask < load                       # a worker returns before the lock; nothing is read before it
    assert main.index("onecopy.answer(held)") < main.index("webview.start(")
