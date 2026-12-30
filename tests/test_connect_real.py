"""Connecting systems through a real Home Assistant. Start one with scripts/test-with-home-assistant.sh."""

import asyncio
import json

import aiohttp
import pytest

from boma.home_assistant import HomeAssistantHouse
from boma.house import HouseError, NeedsMore
from tests.test_home_assistant import TOKEN, URL, real

pytestmark = real


@pytest.fixture
async def house():
    house = HomeAssistantHouse(URL, TOKEN)
    yield house
    for row in await house.connector.connections():
        if row["system"] == "boma_test" and row["title"] not in ("Test Lamp",):
            await house.connector.disconnect(row["id"])
    await house.close()


@pytest.fixture
def connector(house):
    house.connector.address = "http://192.168.1.5:8123"
    return house.connector


async def choose(connector, way):
    menu = await connector.connect("boma_test")
    assert (menu["type"], menu["title"]) == ("menu", "Pick a way")
    assert {"value": "kinds", "label": "Every kind of question"} in menu["options"]
    return await connector.answer(menu["key"], {"choice": way})


def field(page, id):
    return next(f for f in page["fields"] if f["id"] == id)


def option(page, id, label):
    return next(o["value"] for o in field(page, id)["options"] if o["label"] == label)


async def test_every_kind_of_question_is_asked_and_answered(connector):
    page = await choose(connector, "kinds")
    assert (page["type"], page["title"], page["system"]) == ("form", "Set up Test 3000", "Boma test devices")
    assert page["text"] == "Read [the guide](https://example.com/guide) for your **Test 3000**."
    kinds = {f["id"]: f["kind"] for f in page["fields"]}
    assert kinds == {"host": "text", "password": "secret", "port": "number", "note": "long", "region": "choice",
                     "name_it": "text", "rooms": "choices", "old_list": "choice", "level": "number", "secure": "yesno",
                     "country": "choice", "every": "text", "place": "text", "lamp": "choice", "more.channel": "number",
                     "more.tag": "text"}
    assert field(page, "host") == {"id": "host", "kind": "text", "label": "Address", "help": "The address of your Test 3000",
                                   "group": "", "required": True, "value": "10.0.0.2"}
    assert (field(page, "more.channel")["group"], field(page, "more.channel")["label"]) == ("Advanced", "Radio channel")
    assert field(page, "name_it")["value"] == "Mine" and field(page, "name_it")["suggestions"] == ["Hub", "Bridge"]
    assert field(page, "every")["value"] == "0:05:00"
    answers = {"host": "10.0.0.9", "password": "wrong", "port": "8080", "note": "a\nb", "secure": False, "level": "2.5",
               "region": option(page, "region", "Europe"), "name_it": "Shed", "rooms": ["1", "2"], "every": "1:30",
               "old_list": option(page, "old_list", "Two"), "country": option(page, "country", "KE"),
               "place": "-1.2864, 36.8172", "lamp": option(page, "lamp", "Bed Light"), "more.channel": "1", "more.tag": ""}

    empty = await connector.answer(page["key"], answers | {"host": " ", "port": "many", "place": "home"})
    assert set(empty["errors"]) == {"host", "port", "place"}
    page = await connector.answer(page["key"], answers)
    assert page["errors"] == {"": "That password is wrong"} and field(page, "host")["value"] == "10.0.0.9"
    page = await connector.answer(page["key"], answers | {"password": "right one"})
    assert page["errors"] == {"more.channel": "That channel is taken"}
    done = await connector.answer(page["key"], answers | {"password": "right one", "more.channel": "15"})
    assert done["type"] == "done"
    assert json.loads(done["title"]) == {
        "host": "10.0.0.9", "password": "*********", "port": 8080, "note": "a\nb", "region": "eu", "name_it": "Shed",
        "rooms": ["lounge", "study"], "old_list": 2, "level": 2.5, "secure": False, "country": "KE",
        "every": {"hours": 1, "minutes": 30, "seconds": 0}, "place": {"latitude": -1.2864, "longitude": 36.8172},
        "lamp": "light.bed_light", "more": {"channel": 15}}


async def test_signing_in_on_the_makers_page(connector):
    page = await choose(connector, "account")
    assert page["type"] == "open" and page["url"].startswith("http://127.0.0.1:8199/")
    assert (await connector.step(page["key"]))["type"] == "open"
    async with aiohttp.ClientSession() as browser, browser.get(page["url"]) as reply:
        assert reply.status == 200
    await asyncio.sleep(0.3)
    assert (await connector.step(page["key"]))["type"] == "done"  # without pressing anything


async def test_waiting_for_a_device(connector):
    page = await choose(connector, "slow")
    assert (page["type"], page["text"]) == ("wait", "Type ABCD-1234 on the device.")
    for _ in range(20):
        await asyncio.sleep(0.3)
        page = await connector.step(page["key"] or page["key"])
        if page["type"] == "done":
            break
    assert (page["type"], page["title"]) == ("done", "Finished")


async def test_a_code_to_scan(connector):
    page = await choose(connector, "picture")
    assert field(page, "qr")["kind"] == "qr" and field(page, "qr")["picture"].startswith("data:image/svg+xml")
    assert (await connector.answer(page["key"], {}))["type"] == "done"


async def test_what_boma_cannot_ask_goes_to_home_assistant(connector):
    page = await choose(connector, "odd")
    assert page["type"] == "stop"
    assert page["links"] == [{"label": "Open Home Assistant", "url": "http://192.168.1.5:8123/config/integrations/dashboard"}]


async def test_a_system_that_says_no(connector):
    page = await choose(connector, "full")
    assert (page["type"], page["text"]) == ("stop", "The hub already has 3 homes.")


async def test_closing_a_set_up_ends_it(connector):
    page = await choose(connector, "kinds")
    await connector.cancel(page["key"])
    with pytest.raises(HouseError, match="closed"):
        await connector.step(page["key"])


async def test_a_found_device_that_needs_a_code(house, connector):
    lock = next(n for n in await house.new_devices() if n.name == "Test Lock")
    with pytest.raises(NeedsMore, match="House tab"):
        await house.add_device(lock.id)
    page = await connector.step(lock.id)
    assert [f["label"] for f in page["fields"]] == ["Pin"]
    await connector.cancel(lock.id)  # closing the page mustn't forget the device
    assert "Test Lock" in {n.name for n in await house.new_devices()}


async def test_the_list_is_home_assistants_own(connector):
    found = await connector.search("boma test")
    assert found["systems"][0]["id"] == "boma_test" and found["total"] > 1200
    names = {s["name"] for s in (await connector.search("apple"))["systems"]}
    assert "Apple Home devices" in names


async def test_a_maker_that_needs_keys(house, connector):
    async def forget_keys():
        for keys in await house.ask("application_credentials/list"):
            if keys["client_id"] == "test-id":
                await house.ask("application_credentials/delete", application_credentials_id=keys["id"])

    await forget_keys()
    page = await connector.connect("google_photos")
    while page["type"] == "wait":
        page = await connector.step(page["key"])
    assert page["key"] == "keys:google_photos" and [f["id"] for f in page["fields"]] == ["client_id", "client_secret"]
    assert (await connector.answer(page["key"], {"client_id": "x"}))["errors"] == {"": "Both keys are needed."}
    page = await connector.answer(page["key"], {"client_id": "test-id", "client_secret": "test-secret"})
    while page["type"] == "wait":
        page = await connector.step(page["key"])
    assert page["type"] == "open" and "client_id=test-id" in page["url"] and "test-secret" not in page["url"]
    await connector.cancel(page["key"])
    await forget_keys()


async def test_a_system_can_be_seen_and_disconnected(house, connector):
    page = await choose(connector, "picture")
    await connector.answer(page["key"], {})
    row = next(r for r in await connector.connections() if r["title"] == "Finished")
    assert (row["name"], row["words"], row["ok"]) == ("Boma test devices", "Working", True)
    await connector.disconnect(row["id"])
    assert not [r for r in await connector.connections() if r["title"] == "Finished"]
