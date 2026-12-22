"""The easy name: attune.local, announced while the home-network door is open.

TODO.md row 96. Joe 2026-12-21: "easier to type in lan address ... like esp32 wifi
identifiers in browser-based webui". web/lanaccess.py NameAnnouncer answers to the name
through the zeroconf library; DoorKeeper starts it when the door opens and stops it when
the door closes; the guard accepts the name; Preferences is told to show it first.

Nothing here touches the network: zeroconf is replaced by a stand-in that records what it
was asked to do. Whether a phone really finds the name is a thing to see on a phone.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time
import types

import pytest

from test_settings_routes import LOCAL, client  # noqa: F401  (pytest fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), "web")


def _load():
    spec = importlib.util.spec_from_file_location("attune_lanaccess_name_t",
                                                  os.path.join(WEB, "lanaccess.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lan = _load()
LAPTOP = {"REMOTE_ADDR": "192.168.1.50", "attune.lan": True}


class _FakeZeroconf:
    made = []

    def __init__(self, interfaces=None, ip_version=None):
        self.interfaces, self.registered, self.closed = interfaces, [], False
        _FakeZeroconf.made.append(self)

    def register_service(self, info):
        if _FakeZeroconf.refuse:
            raise RuntimeError("name already on the network")
        self.registered.append(info)

    def unregister_service(self, info):
        self.registered.remove(info)

    def close(self):
        self.closed = True


class _Info:
    def __init__(self, type_, name, addresses=None, port=None, server=None, properties=None):
        self.type, self.name, self.addresses = type_, name, addresses
        self.port, self.server = port, server


@pytest.fixture
def fake_zeroconf(monkeypatch):
    _FakeZeroconf.made, _FakeZeroconf.refuse = [], False
    mod = types.ModuleType("zeroconf")
    mod.Zeroconf, mod.ServiceInfo = _FakeZeroconf, _Info
    mod.IPVersion = types.SimpleNamespace(V4Only="v4")
    monkeypatch.setitem(sys.modules, "zeroconf", mod)
    monkeypatch.delenv(lan.NO_NAME_ENV, raising=False)
    monkeypatch.delenv(lan.NAME_ENV, raising=False)
    monkeypatch.setattr(lan, "own_addresses", lambda: ["192.168.1.20"])
    return _FakeZeroconf


def _settle(test, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.01)
    return test()


def test_the_name_goes_out_with_this_pcs_address_and_the_doors_port(fake_zeroconf):
    a = lan.NameAnnouncer()
    assert a.start(8780) is True
    assert os.environ[lan.NAME_ENV] == "attune.local"       # offered at once
    assert _settle(lambda: a.zc is not None)
    zc = fake_zeroconf.made[0]
    info = zc.registered[0]
    assert zc.interfaces == ["192.168.1.20"]
    assert info.server == "attune.local." and info.port == 8780
    assert info.addresses == [bytes([192, 168, 1, 20])]
    a.stop()
    assert lan.NAME_ENV not in os.environ
    assert _settle(lambda: zc.closed and not zc.registered)  # taken back off the network


def test_a_name_somebody_else_holds_is_not_offered(fake_zeroconf):
    fake_zeroconf.refuse = True
    a = lan.NameAnnouncer()
    assert a.start(8780) is True
    assert _settle(lambda: lan.NAME_ENV not in os.environ)
    assert a.zc is None and fake_zeroconf.made[0].closed


def test_without_the_library_or_an_address_the_door_still_opens(monkeypatch, fake_zeroconf):
    monkeypatch.setattr(lan, "own_addresses", lambda: [])
    assert lan.NameAnnouncer().start(8780) is False          # no home-network address
    monkeypatch.setattr(lan, "own_addresses", lambda: ["192.168.1.20"])
    monkeypatch.setitem(sys.modules, "zeroconf", None)       # import zeroconf now fails
    assert lan.NameAnnouncer().start(8780) is False
    assert lan.NAME_ENV not in os.environ


def test_the_switch_for_the_tests_keeps_the_name_off_the_network(monkeypatch, fake_zeroconf):
    monkeypatch.setenv(lan.NO_NAME_ENV, "1")
    assert lan.NameAnnouncer().start(8780) is False
    assert fake_zeroconf.made == []


def test_closing_the_door_while_the_name_is_going_out_leaves_nothing_behind(fake_zeroconf):
    a = lan.NameAnnouncer()
    a.start(8780)
    a.stop()                                                 # before or after it lands
    assert _settle(lambda: fake_zeroconf.made and fake_zeroconf.made[0].closed)
    assert a.zc is None and lan.NAME_ENV not in os.environ


def test_the_keeper_announces_on_open_and_stops_on_close(monkeypatch, fake_zeroconf):
    class _Srv:
        def shutdown(self):
            pass

        def server_close(self):
            pass

    calls = []
    monkeypatch.setattr(lan, "open_door", lambda gate, port: (_Srv(), "open"))
    k = lan.DoorKeeper(object(), 8780)
    monkeypatch.setattr(k.name, "start", lambda port: calls.append(("start", port)))
    monkeypatch.setattr(k.name, "stop", lambda: calls.append(("stop",)))
    k.set(True)
    k.set(True)
    k.set(False)
    assert calls == [("start", 8780), ("stop",)]


def test_a_busy_port_announces_nothing(monkeypatch, fake_zeroconf):
    monkeypatch.setattr(lan, "open_door", lambda gate, port: (None, "Port 8780 is already taken"))
    k = lan.DoorKeeper(object(), 8780)
    k.set(True)
    assert fake_zeroconf.made == [] and lan.NAME_ENV not in os.environ


def test_the_guard_takes_the_easy_name_and_still_refuses_a_strangers():
    assert lan.names_us_on_the_network("attune.local:8780")
    assert lan.names_us_on_the_network("ATTUNE.LOCAL:8780")
    for other in ("attune.local.evil.example:8780", "evil.example:8780",
                  "notattune.local:8780", "attune.lan:8780"):
        assert not lan.names_us_on_the_network(other), other


def test_a_laptop_that_typed_the_easy_name_gets_the_page_and_may_make_a_mix(client):
    c = client.application.test_client(use_cookies=False)
    there = "http://attune.local:8780"
    assert c.get("/studio", base_url=there, environ_overrides=LAPTOP).status_code == 200
    r = c.post("/api/settings", base_url=there, environ_overrides=LAPTOP,
               headers={"Origin": there}, json={"theme": "bee"})
    assert r.status_code == 403                               # settings stay at the PC
    r = c.post("/api/refine", base_url=there, environ_overrides=LAPTOP,
               headers={"Origin": "http://evil.example"}, json={})
    assert r.status_code == 403                               # another site's page


def test_preferences_is_told_the_easy_name_first_only_while_it_is_announced(client, monkeypatch):
    monkeypatch.delenv(lan.NAME_ENV, raising=False)
    before = client.get("/api/lan/state", environ_base=LOCAL).get_json()["addresses"]
    assert not any("attune.local" in a for a in before)
    monkeypatch.setenv(lan.NAME_ENV, "attune.local")
    after = client.get("/api/lan/state", environ_base=LOCAL).get_json()["addresses"]
    assert after[0] == "http://attune.local:8780" and after[1:] == before
