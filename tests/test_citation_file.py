"""CITATION.cff is the file GitHub reads for its citation button. It is typed by hand, so
it is the one place a version number and a licence name can go stale without anything
noticing. These checks make the stale state fail:

  * its version is the VERSION file's (raise VERSION for a release and this fails until
    the citation's version and date are brought up with it),
  * its licence is the one the version it names went out under: MIT for 0.2.6 and
    every version before it, whatever LICENSE says today, and the licence LICENSE
    holds for any later version,
  * it carries no email address (the author's is private),
  * the fields GitHub needs are there.

Read with plain string handling on purpose: the lean runtime has no YAML package and
this file must not be the reason it gets one.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        return fh.read()


def _field(text, key):
    """The value of a top-level `key: value` line, quotes removed, or None."""
    m = re.search(rf"(?m)^{re.escape(key)}:\s*(.+?)\s*$", text)
    return m.group(1).strip().strip('"').strip("'") if m else None


def test_citation_has_what_github_needs():
    cff = _read("CITATION.cff")
    assert _field(cff, "cff-version"), "no cff-version line"
    assert _field(cff, "message"), "no message line"
    assert _field(cff, "title") == "Attune"
    assert re.search(r"(?m)^authors:\s*$", cff), "no authors list"
    assert "family-names:" in cff and "given-names:" in cff
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", _field(cff, "date-released") or ""), \
        "date-released is not a YYYY-MM-DD date"


def test_citation_version_is_the_version_file():
    want = _read("VERSION").strip()
    assert _field(_read("CITATION.cff"), "version") == want, (
        "CITATION.cff names a different version than the VERSION file. When VERSION is "
        "raised, bring the citation's version and date-released up with it.")


LAST_MIT_VERSION = (0, 2, 6)       # every version up to this one was published under MIT


def test_citation_licence_is_the_one_its_version_went_out_under():
    said = _field(_read("CITATION.cff"), "license")
    version = tuple(int(x) for x in _read("VERSION").strip().split(".")[:3])
    if version <= LAST_MIT_VERSION:
        # a published version keeps the licence it was published under, even after the
        # LICENSE file on the main branch has changed for the versions that follow
        assert said == "MIT"
        return
    text = _read("LICENSE")
    if text.lstrip().splitlines()[0].strip().startswith("MIT License"):
        assert said == "MIT"
    else:
        assert "GNU GENERAL PUBLIC LICENSE" in text[:2000].upper(), (
            "LICENSE is neither the MIT text nor the GPL text this check knows")
        assert said == "GPL-3.0-or-later"


def test_citation_carries_no_email_address():
    cff = _read("CITATION.cff")
    assert "email" not in cff.lower()
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", cff), "an address is written in CITATION.cff"
