"""A version that has Describe cannot be built or packaged without the file Describe needs
(ISSUES.md row 165 item 1, closed for 0.3.0).

The description model, src/models/clap_text.onnx, is 501 MB and not in the repository, so a
fresh clone or a second copy of the code never has it. Until 0.3.0 the build only printed
that it was building without it. Both refusals are held here on folders made in tmp_path;
nothing is built.
"""
from __future__ import annotations
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESKTOP = os.path.join(ROOT, "desktop")
sys.path.insert(0, DESKTOP)

import build             # noqa: E402
import build_installer   # noqa: E402


def _sparse(path, size):
    """A file of `size` bytes that takes no room on disk worth speaking of."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)


def test_the_build_refuses_when_the_file_is_missing_or_cut_short(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build, "ATT", str(tmp_path))
    with pytest.raises(SystemExit) as e:
        build.check_text_model(False)
    said = str(e.value)
    assert "REFUSING" in said and "clap_text.onnx is missing" in said and "NOTHING has been deleted" in said
    assert "--no-describe" in said and "RELEASING" in said

    path = os.path.join(str(tmp_path), *build.GUI_TEXT_MODEL[0].split("/"))
    _sparse(path, 5_000_000)                                   # a download that stopped early
    with pytest.raises(SystemExit, match="not the whole file"):
        build.check_text_model(False)

    build.check_text_model(True)                               # meant: allowed, and said
    assert "building WITHOUT" in capsys.readouterr().out

    _sparse(path, build.TEXT_MODEL_MIN_BYTES)
    build.check_text_model(False)                              # the whole file: no complaint


def test_the_refusal_comes_before_anything_is_removed():
    src = open(os.path.join(DESKTOP, "build.py"), encoding="utf-8").read()
    main = src[src.index("def main("):]
    assert main.index("check_text_model(a.no_describe)") < main.index("build_gui(dist, work)")


def test_the_release_refuses_a_build_without_it(tmp_path, capsys):
    dist = str(tmp_path)
    with pytest.raises(SystemExit, match="description model is not in it"):
        build_installer.assert_has_description_model(dist)
    path = os.path.join(dist, build_installer.TEXT_MODEL_IN_BUILD)
    _sparse(path, 5_000_000)
    with pytest.raises(SystemExit, match="not the whole file"):
        build_installer.assert_has_description_model(dist)
    build_installer.assert_has_description_model(dist, allow_missing=True)
    assert "WITHOUT the description model" in capsys.readouterr().out
    _sparse(path, build_installer.TEXT_MODEL_MIN_BYTES)
    build_installer.assert_has_description_model(dist)


def test_the_release_script_asks(tmp_path):
    src = open(os.path.join(ROOT, "tools", "make_release.py"), encoding="utf-8").read()
    refusals = src[src.index("Every refusal runs before"):src.index("os.makedirs(out, exist_ok=True)")]
    assert "assert_has_description_model(dist, allow_missing=args.no_describe)" in refusals


def test_where_the_build_puts_it_is_where_the_release_looks():
    dest = build.GUI_TEXT_MODEL[1].split("/") + [os.path.basename(build.GUI_TEXT_MODEL[0])]
    assert os.path.join("_internal", *dest) == build_installer.TEXT_MODEL_IN_BUILD
