"""Every state-changing route refuses a caller from another machine. ISSUES.md row 4.

Measured 2026-09-21: seventeen of the app's thirty-six POST routes let a foreign caller
into the handler, because the guard was a line each route had to remember. It is now one
before_request hook in web/app.py. This test does not keep a list of routes: it walks the
app's own URL map, so a route added tomorrow is covered the day it is added, and a route
that somehow escapes the hook fails here by name.

It reuses the scratch-library fixture from test_settings_routes.py, which redirects
APPDATA, XDG_CONFIG_HOME and ATTUNE_ENV so nothing of the operator's is ever opened.
"""
from __future__ import annotations

import re

from test_settings_routes import FOREIGN, LOCAL, client  # noqa: F401  (pytest fixture)

WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def _concrete(rule):
    """Fill any <converter:name> part with a harmless value so the URL can be called."""
    return re.sub(r"<(?:[^:<>]+:)?[^<>]+>", "0", rule.rule)


def _write_routes(app):
    out = []
    for rule in app.url_map.iter_rules():
        for m in sorted((rule.methods or set()) & set(WRITE_METHODS)):
            out.append((m, _concrete(rule), rule.endpoint))
    return out


def test_there_are_state_changing_routes_to_check(client):
    # The 2026-09-21 count was 36 POST routes; far fewer means the walk found the wrong app.
    assert len(_write_routes(client.application)) >= 30


def test_every_state_changing_route_refuses_another_machine(client):
    let_in = []
    for method, url, endpoint in _write_routes(client.application):
        r = client.open(url, method=method, json={}, environ_base=FOREIGN)
        if r.status_code != 403:
            let_in.append(f"{method} {url} ({endpoint}) -> {r.status_code}")
    assert not let_in, "reachable from another machine:\n" + "\n".join(let_in)


def test_the_guard_does_not_refuse_this_machine(client):
    # Control: the same calls from 127.0.0.1 must never come back with the guard's 403.
    # (A route may still refuse bad input with 400, or 403 for its own reason; the
    # guard's refusal is recognised by its exact message.)
    wrongly_refused = []
    for method, url, endpoint in _write_routes(client.application):
        if url.startswith(("/api/scan/start", "/api/lib/reload", "/api/lib/verify",
                           "/api/lib/audioinfo", "/api/export/copy", "/api/plexsync",
                           "/api/reveal", "/api/fs/", "/api/track/delete",
                           "/api/track/tags", "/api/plex/", "/api/export/plex",
                           "/api/help/plex-key", "/api/settings")):
            continue    # these start real work or touch the disk or network; the refusal
                        # path above is the part under test, and settings has its own tests
        r = client.open(url, method=method, json={}, environ_base=LOCAL)
        body = r.get_json(silent=True) or {}
        if r.status_code == 403 and "Attune machine itself" in str(body.get("error", "")):
            wrongly_refused.append(f"{method} {url}")
    assert not wrongly_refused, "refused from 127.0.0.1:\n" + "\n".join(wrongly_refused)


def test_another_machine_reads_only_by_this_pcs_own_name(client):
    # Another machine on the home network may read (TODO.md row 86, no code since Joe's
    # "Build all three" 2026-12-20), but only when it asked for this PC by an address or
    # name of its own; "localhost" from another machine is someone else's name for it.
    # tests/test_lan_access.py walks every route for it.
    r = client.get("/api/lib/stats", environ_base=FOREIGN)
    assert r.status_code == 403
    r = client.get("/api/lib/stats", environ_base=FOREIGN, base_url="http://10.0.0.2:8780")
    assert r.status_code == 200


# ---- a web page on this machine is not Attune's window (stranger-use audit 2026-12-19)
#
# A page open in the person's own browser reaches 127.0.0.1 too, and arrives from this
# machine. The browser names the page in Origin and the address it asked for in Host, and
# a page cannot change either. These hold the guard to both.

GUARD_WORDS = ("Attune machine itself", "not Attune's own", "own window can change",
               "another web site cannot ask")


def _guard_refused(r):
    body = r.get_json(silent=True) or {}
    return r.status_code == 403 and any(w in str(body.get("error", "")) for w in GUARD_WORDS)


def test_a_web_page_on_this_machine_cannot_change_anything(client):
    let_in = []
    for origin in ("http://some-other-site.example", "http://127.0.0.1:9999", "null"):
        for method, url, endpoint in _write_routes(client.application):
            r = client.open(url, method=method, json={}, environ_base=LOCAL,
                            headers={"Origin": origin})
            if not _guard_refused(r):
                let_in.append(f"{origin}: {method} {url} ({endpoint}) -> {r.status_code}")
    assert not let_in, "a page other than Attune's own got through:\n" + "\n".join(let_in)


def test_another_sites_name_pointed_at_this_machine_is_refused_even_to_read(client):
    there = "http://some-other-site.example:8778"
    assert _guard_refused(client.get("/api/lib/stats", environ_base=LOCAL, base_url=there))
    assert _guard_refused(client.get("/studio", environ_base=LOCAL, base_url=there))
    let_in = []
    for method, url, endpoint in _write_routes(client.application):
        r = client.open(url, method=method, json={}, environ_base=LOCAL, base_url=there)
        if not _guard_refused(r):
            let_in.append(f"{method} {url} ({endpoint}) -> {r.status_code}")
    assert not let_in, "reached under another site's name:\n" + "\n".join(let_in)


def test_attunes_own_window_is_let_through_under_each_name_for_this_machine(client):
    for here in ("http://127.0.0.1:8778", "http://localhost:8778", "http://[::1]:8778",
                 "http://127.0.0.1:53011"):
        r = client.get("/api/lib/stats", environ_base=LOCAL, base_url=here)
        assert r.status_code == 200, here
        # the window's own state-changing request carries its own address as Origin;
        # a script on this machine (no Origin at all) is let through as well
        for headers in ({"Origin": here}, {}):
            r = client.post("/api/settings", json={"playlist_name": "x"}, environ_base=LOCAL,
                            base_url=here, headers=headers)
            assert not _guard_refused(r), (here, headers, r.get_json(silent=True))


# ---------------------------------------------------- a read sent blind by another site
# Found 2026-12-23 by the home-network-door reader: a GET carries no Origin, so a page from
# any web site could send one to Attune without seeing the answer, and one such GET with a
# long rule set held the window for 19 to 28 seconds on a 21,183-song library. The browser
# says where a request came from in Sec-Fetch-Site, on reads too.

def _api_reads(app):
    return [_concrete(r) for r in app.url_map.iter_rules()
            if "GET" in (r.methods or ()) and r.rule.startswith("/api/")]


def test_a_page_from_another_site_cannot_read_or_ask_anything(client):
    reads = _api_reads(client.application)
    assert len(reads) > 20, "the URL map lost its reads"
    let_in = [u for u in reads
              if not _guard_refused(client.get(u, environ_base=LOCAL,
                                               headers={"Sec-Fetch-Site": "cross-site"}))]
    assert not let_in, "answered a page from another site:\n" + "\n".join(let_in)
    r = client.get("/api/lib/stats", environ_base=LOCAL, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and "another web site" in r.get_json()["error"]


def test_attunes_own_page_a_typed_address_and_a_script_still_read(client):
    for said in ("same-origin", "none", "same-site", None):
        headers = {"Sec-Fetch-Site": said} if said else {}
        r = client.get("/api/lib/stats", environ_base=LOCAL, headers=headers)
        assert r.status_code == 200, said
    # the page itself may be opened by a link on another site: only /api/ is closed
    r = client.get("/studio", environ_base=LOCAL, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 200
