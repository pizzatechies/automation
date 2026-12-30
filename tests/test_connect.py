"""How set-up steps become questions, and what happens to the answers. tests/test_connect_real.py uses a real Home Assistant."""

import asyncio

import httpx
import pytest

from boma import connect
from boma.app import create_app, reachable
from boma.config import Settings
from boma.connect import Connector, known_systems, payload, questions, search
from boma.house import HouseError, NoLongerThere

SYSTEMS = known_systems()
DESCRIBED = {"core": {"integration": {
    "hue": {"name": "Philips Hue", "integration_type": "hub", "config_flow": True},
    "spotty": {"name": "Spotty", "integration_type": "service", "config_flow": True},
    "zha": {"name": "Zigbee Home Automation", "integration_type": "hub", "config_flow": True},
    "matter": {"name": "Matter", "integration_type": "hub", "config_flow": True},
    "zwave_js": {"name": "Z-Wave", "integration_type": "hub", "config_flow": True},
    "old": {"name": "Old Thing", "integration_type": "hub", "config_flow": False}}}, "custom": {}}


class FakeHouse:
    """Answers like Home Assistant, and keeps everything it was sent."""

    def __init__(self, *steps):
        self.steps, self.sent, self.asked, self.moved = list(steps), [], [], set()
        self.entries, self.devices, self.slow = [], [], asyncio.Event()
        self.slow.set()

    async def ask(self, kind, *, wait=15, **fields):
        self.asked.append((kind, fields))
        return {"integration/descriptions": DESCRIBED, "config_entries/get": self.entries, "config_entries/flow/progress": [],
                "frontend/get_translations": {"resources": {}}, "config/device_registry/list": self.devices,
                "application_credentials/config": {"integrations": {}}}.get(kind)

    async def http(self, method, path, body=None, *, wait=60, headers=None):
        self.sent.append((method, path, body))
        await self.slow.wait()
        if method == "DELETE":
            return {}
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return {"flow_id": "f1", "handler": "hue", **step}

    def forget_names(self):
        pass


def form(*schema, **more):
    return {"type": "form", "step_id": "user", "data_schema": list(schema), **more}


def names(words, connected=()):
    return [s["name"] for s in search(SYSTEMS, words, set(connected))["systems"]]


def test_brands_are_found_by_the_names_people_use():
    first = {"tapo": "Tapo", "smart life": "Tuya and Smart Life", "Philips": "Philips Hue", "echo": "Amazon Echo",
             "chromecast": "Google Cast", "zigbee": "Zigbee", "z-wave": "Z-Wave", "zigbee2mqtt": "MQTT", "trådfri": "IKEA TRÅDFRI",
             "samsung tv": "Samsung Smart TV", "siri": "Apple Home devices", "mi home": "Xiaomi Home (Mi Home)", "sonoff": "Zigbee"}
    assert {words: names(words)[0] for words in first} == first
    assert "Aqara with Zigbee" in names("aqara") and "Victron Remote Monitoring" not in names("ring")
    assert names("SmartThings") == names("smart things")


@pytest.mark.parametrize("words, name", [
    ("tapo plugs", "Tapo"), ("Philips Hue lights", "Philips Hue"), ("ring doorbell", "Ring"), ("my smart life bulbs", "Tuya and Smart Life"),
    ("nest thermostat", "Google Nest"), ("LG washing machine", "LG"), ("sonos speaker", "Sonos"), ("yale smart lock", "Yale")])
def test_everyday_words_do_not_hide_a_brand(words, name):
    assert names(words)[0].startswith(name)


def test_an_unknown_brand_gets_a_way_forward():
    found = search(SYSTEMS, "Zzyzx bulbs", set())
    assert "Matter" in found["note"] and [s["name"] for s in found["systems"]] == [
        "Matter", "Zigbee", "Z-Wave", "Apple Home devices"]


def test_the_list_is_complete_and_tidy():
    assert len(SYSTEMS) > 1200 and len({s.id for s in SYSTEMS}) == len(SYSTEMS)
    assert all(s.name and s.via for s in SYSTEMS)
    ids = {s.id for s in SYSTEMS}
    assert set(connect.POPULAR) | set(connect.BY_STANDARD) | set(connect.ALSO_CALLED) | {i for n in connect.NOTES for i in n[2]} <= ids


def test_passwords_are_hidden_and_other_words_are_not():
    raw = form(*({"name": n, "type": "string"} for n in ("password", "api_key", "access_token", "wifi_psk", "keypad", "passenger")))
    kinds = {q.id: q.page["kind"] for q in questions(raw, lambda _, otherwise: otherwise, {})}
    assert kinds == {"password": "secret", "api_key": "secret", "access_token": "secret", "wifi_psk": "secret", "keypad": "text",
                     "passenger": "text"}


def test_values_that_are_not_words_survive_the_trip():
    raw = form({"name": "plug", "type": "select", "options": [[None, "None"], [False, "No"], [3, "Three"]], "required": True},
               {"name": "kind", "type": "constant", "value": 7, "required": True},
               {"name": "hidden", "type": "boolean", "default": True})
    asked = questions(raw, lambda _, otherwise: otherwise, {})
    assert payload(asked, {"plug": "2"}) == ({"plug": 3, "kind": 7, "hidden": False}, {})
    assert payload(asked, {"plug": "0", "hidden": True})[0]["plug"] is None
    for wrong in ("9", "-1", "Three"):
        assert payload(asked, {"plug": wrong}) == ({}, {"plug": "Choose one from the list."})


def test_text_from_a_system_cannot_become_part_of_the_page():
    assert connect.fill("Hi <script>x</script><b>{name}</b> {gone}", {"name": "Al"}) == "Hi xAl {gone}"
    assert not connect.web_link("javascript:alert(1)") and not connect.web_link(None) and connect.web_link("https://a.example/x?y=1")


async def test_a_slow_start_is_waited_for(monkeypatch):
    monkeypatch.setattr(connect, "PATIENCE", 0.05)
    house = FakeHouse(form({"name": "host", "type": "string", "required": True}))
    house.slow.clear()
    c = Connector(house)
    page = await c.connect("hue")
    assert (page["type"], page["key"]) == ("wait", "start:hue")
    assert (await c.step("start:hue"))["type"] == "wait"
    house.slow.set()
    page = await c.step("start:hue")
    assert (page["type"], page["key"], page["fields"][0]["label"]) == ("form", "f1", "Address")
    assert len([s for s in house.sent if s[0] == "POST"]) == 1
    with pytest.raises(HouseError, match="closed"):
        await c.step("start:hue")


async def test_closing_during_a_slow_start_leaves_nothing_open(monkeypatch):
    monkeypatch.setattr(connect, "PATIENCE", 0.05)
    house = FakeHouse(form({"name": "host", "type": "string"}))
    house.slow.clear()
    c = Connector(house)
    await c.connect("hue")
    await c.cancel("start:hue")
    house.slow.set()
    await asyncio.sleep(0.05)
    assert house.sent[-1] == ("DELETE", "config_entries/flow/f1", None)


async def test_a_makers_page_is_not_started_over_by_looking(monkeypatch):
    house = FakeHouse({"type": "external", "step_id": "auth", "url": "https://maker.example/login"}, {"type": "create_entry", "title": "Me"})
    c = Connector(house)
    page = await c.connect("spotty")
    assert (page["type"], page["url"]) == ("open", "https://maker.example/login")
    for _ in range(3):
        assert (await c.step("f1"))["type"] == "open"
    assert len(house.sent) == 1
    house.moved.add("f1")
    assert (await c.step("f1"))["type"] == "done" and house.moved == set()


async def test_an_unsafe_page_is_never_opened():
    c = Connector(FakeHouse({"type": "external", "step_id": "auth", "url": "javascript:alert(1)"}))
    page = await c.connect("spotty")
    assert page["type"] == "stop" and "url" not in page


async def test_messages_are_plain():
    said = {}
    for reason in (NoLongerThere("x"), {"type": "abort", "reason": "no_devices_found"}, {"type": "abort", "reason": "not_implemented"}):
        page = await Connector(FakeHouse(reason)).connect("hue")
        assert page["type"] == "stop"
        said[str(reason)] = page["text"]
    assert [w.split()[0] for w in said.values()] == ["Home", "Nothing", "This"]
    page = await Connector(FakeHouse()).connect("old")
    assert "editing a file" in page["text"] and page["links"][0]["url"].endswith("/integrations/old/")


async def test_pairing_a_zigbee_device():
    house = FakeHouse()
    house.entries = [{"domain": "zha", "entry_id": "z", "state": "loaded", "title": "Stick"}]
    house.devices = [{"id": "a", "name": "Old bulb"}]
    c = Connector(house)
    page = await c.connect("zha")
    assert (page["type"], page["found"]) == ("pair", []) and page["seconds"] > 100
    assert ("call_service", {"domain": "zha", "service": "permit", "service_data": {"duration": 120}}) in house.asked
    house.devices = [*house.devices, {"id": "b", "name": "New bulb"}]
    assert (await c.step("pair:zha"))["found"] == ["New bulb"]
    await c.cancel("pair:zha")
    assert house.asked[-1][1]["service_data"] == {"duration": 0}  # closing the page closes the network again


async def test_a_hub_that_stopped_working_is_not_called_connected():
    house = FakeHouse()
    house.entries = [{"domain": "zwave_js", "entry_id": "z", "state": "setup_retry", "title": "Stick", "reason": "Failed to connect"}]
    page = await Connector(house).connect("zwave_js")
    assert page["type"] == "stop" and "isn’t working now: Failed to connect" in page["text"]


async def test_pairing_a_matter_device():
    house = FakeHouse()
    house.entries = [{"domain": "matter", "entry_id": "m", "state": "loaded", "title": "Matter"}]
    c = Connector(house)
    page = await c.connect("matter")
    assert page["fields"][0]["label"] == "Pairing code"
    assert "code" in (await c.answer("pair:matter", {"code": "1234"}))["errors"]
    assert (await c.answer("pair:matter", {"code": "3497-011-2332"}))["type"] == "done"
    assert ("matter/commission", {"code": "34970112332", "network_only": True}) in house.asked


@pytest.mark.parametrize("address, page, seen", [
    ("http://localhost:8123", "192.168.1.5", "http://192.168.1.5:8123"), ("http://homeassistant:8123", "10.0.0.2", "http://10.0.0.2:8123"),
    ("http://127.0.0.1:8123", "boma.local", "http://boma.local:8123"), ("http://192.168.1.9:8123", "x.y", "http://192.168.1.9:8123"),
    ("https://ha.example.com", "10.0.0.2", "https://ha.example.com")])
def test_home_assistants_address_is_one_the_phone_can_open(address, page, seen):
    assert reachable(address, page) == seen


async def test_what_is_typed_is_never_written_down(tmp_path, caplog):
    caplog.set_level("DEBUG")
    app = create_app(Settings(data=tmp_path, password="door", ha_token="t"), client=None)
    house = FakeHouse(form({"name": "email", "type": "string"}, {"name": "password", "type": "string"}),
                      {"type": "create_entry", "title": "me@example.com"})
    app.state.steward.house.connector = Connector(house)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://boma", headers={"X-Boma": "1"}) as page:
        await page.post("/api/sign-in", json={"password": "door"})
        assert (await page.post("/api/systems/hue")).json()["key"] == "f1"
        reply = await page.post("/api/connecting/f1", json={"answers": {"email": "me@example.com", "password": "hunter2"}})
        assert reply.json()["type"] == "done"
        entries = (await page.get("/api/log")).json()["entries"]
    assert house.sent[-1][2] == {"email": "me@example.com", "password": "hunter2"}
    assert [(e["what"], e["result"]) for e in entries] == [("Connect Philips Hue", "Done")]
    kept = b"".join(f.read_bytes() for f in tmp_path.iterdir()) + caplog.text.encode()
    assert b"hunter2" not in kept and b"me@example.com" not in kept
