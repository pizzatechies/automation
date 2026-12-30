import asyncio
import json

import anthropic
import httpx
import pytest

from boma.app import create_app
from boma.config import Settings
from tests.fake_claude import FakeClaude, text, tools

BRAND = "https://pizzatechnologies.dpdns.org"


@pytest.fixture
async def claude():
    async with FakeClaude() as fake:
        yield fake


@pytest.fixture
async def app(claude, tmp_path):
    app = create_app(Settings(data=tmp_path, password="open sesame"),
                     client=anthropic.AsyncAnthropic(api_key="test", base_url=claude.url, max_retries=0))
    app.state.steward._settle = 0.2
    async with app.router.lifespan_context(app):
        yield app


def browser(app, ip="10.0.0.5"):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app, client=(ip, 1)), base_url="http://boma.local",
                             headers={"X-Boma": "1"})


@pytest.fixture
async def page(app):
    async with browser(app) as page:
        assert (await page.post("/api/sign-in", json={"password": "open sesame"})).status_code == 200
        yield page


def lines(reply):
    return [json.loads(line) for line in reply.text.splitlines()]


async def test_every_door_is_locked_until_you_sign_in(app):
    async with browser(app) as stranger:
        routes = [(m.upper(), path) for path, ways in app.openapi()["paths"].items() for m in ways
                  if path.startswith("/api/")]
        assert len(routes) > 12
        for method, path in routes:
            if path in ("/api/sign-in", "/api/session"):
                continue
            reply = await stranger.request(method, path.replace("{device_id}", "light.hall"), json={})
            assert reply.status_code == 401, (method, path)
        assert (await stranger.get("/api/session")).json() == {"signed_in": False}


async def test_other_websites_cannot_press_buttons(page):
    reply = await page.post("/api/ai", json={"enabled": False}, headers={"X-Boma": ""})
    assert reply.status_code == 403
    assert (await page.get("/api/overview")).json()["ai"]["enabled"] is True


async def test_guessing_the_password_is_slowed_for_that_device_only(app):
    async with browser(app) as guesser:
        for _ in range(5):
            assert (await guesser.post("/api/sign-in", json={"password": "guess"})).status_code == 401
        assert (await guesser.post("/api/sign-in", json={"password": "open sesame"})).status_code == 429
    async with browser(app, ip="10.0.0.6") as other:
        assert (await other.post("/api/sign-in", json={"password": "open sesame"})).status_code == 200


async def test_the_session_cookie_is_protected_and_sign_out_ends_it(page):
    cookie = (await page.post("/api/sign-in", json={"password": "open sesame"})).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    old = dict(page.cookies)
    await page.post("/api/sign-out", json={})
    page.cookies.clear()
    assert (await page.get("/api/overview", cookies=old)).status_code == 401


async def test_changing_the_password_signs_everyone_out(page, claude, tmp_path):
    again = create_app(Settings(data=tmp_path, password="new one"), client=None)
    async with again.router.lifespan_context(again), browser(again) as same_phone:
        same_phone.cookies = page.cookies
        assert (await same_phone.get("/api/overview")).status_code == 401


async def test_a_password_is_made_up_when_none_is_set(tmp_path):
    first, second = Settings(data=tmp_path).resolve_password(), Settings(data=tmp_path).resolve_password()
    assert first == second and len(first) >= 12
    assert (tmp_path / "password.txt").stat().st_mode & 0o077 == 0


async def test_chat_streams_what_happens(page, claude):
    claude.script = [tools(("control_devices", {"actions": [
        {"device_id": "light.hall", "command": "turn_on"}, {"device_id": "lock.front_door", "command": "unlock"}]})),
        text("The hall light is on. The door is waiting for your OK.")]
    events = lines(await page.post("/api/chat", json={"text": "hall light on and unlock the door"}))
    assert [e["type"] for e in events] == ["doing", "approval", "reply"]
    overview = (await page.get("/api/overview")).json()
    [card] = overview["approvals"]
    assert card["title"] == "Unlock Front door (Hall)" and "payload" not in card

    done = (await page.post(f"/api/approvals/{card['id']}", json={"approve": True})).json()
    assert done["status"] == "done"
    again = await page.post(f"/api/approvals/{card['id']}", json={"approve": True})
    assert again.status_code == 409 and "already answered" in again.json()["error"]


async def test_a_phone_that_drops_off_does_not_stop_the_work(app, page, claude):
    thinking, go_on = asyncio.Event(), asyncio.Event()

    async def slow():
        thinking.set()
        await go_on.wait()
    claude.on_request = slow
    claude.script = [tools(("control_devices", {"actions": [{"device_id": "light.hall", "command": "turn_on"}]})),
                     text("The hall light is on.")]
    request = asyncio.create_task(page.post("/api/chat", json={"text": "hall light on"}))
    await asyncio.wait_for(thinking.wait(), 5)
    request.cancel()
    await asyncio.sleep(0.05)
    assert (await page.get("/api/overview")).json()["busy"] is True
    go_on.set()
    for _ in range(100):
        overview = (await page.get("/api/overview")).json()
        if not overview["busy"]:
            break
        await asyncio.sleep(0.02)
    assert overview["chat"][-1]["text"] == "The hall light is on."
    assert (await app.state.steward.device("light.hall")).state == "on"


async def test_the_house_tab(page):
    devices = {d["id"]: d for d in (await page.get("/api/devices")).json()["devices"]}
    assert devices["light.hall"]["button"] == {"command": "turn_on", "words": "Turn on"}
    assert devices["sensor.lounge_temperature"]["button"] is None
    assert devices["person.amina"]["pretend"] == {"state": "home", "words": "at home"}
    report = (await page.post("/api/devices/light.hall", json={"command": "turn_on"})).json()
    assert report["status"] == "done"
    report = (await page.post("/api/devices/switch.oven", json={"command": "turn_on"})).json()
    assert report["status"] == "waiting"
    assert (await page.post("/api/devices/light.hall", json={"command": "x", "nope": 1})).status_code == 422
    assert (await page.post("/api/pretend", json={"device_id": "lock.front_door", "state": "unlocked"})).status_code == 409


async def test_the_rules_tab(app, page):
    from boma.rules import Rule
    await app.state.steward.house.save_rule("boma_1", Rule.model_validate({
        "name": "Dusk", "triggers": [{"kind": "sun", "event": "sunset"}],
        "steps": [{"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on"}]}]}))
    assert (await page.get("/api/rules")).json()["rules"][0]["lines"] == ["When it is sunset", "Turn on Hall light"]
    assert (await page.post("/api/rules/boma_1", json={"do": "pause"})).json()["status"] == "done"
    assert (await page.get("/api/rules")).json()["rules"][0]["enabled"] is False
    assert (await page.post("/api/rules/boma_1", json={"do": "delete"})).json()["status"] == "done"
    assert (await page.get("/api/rules")).json()["rules"] == []


async def test_adding_a_found_device_by_hand(page):
    found = (await page.get("/api/new-devices")).json()["devices"]
    assert (await page.post(f"/api/new-devices/{found[0]['id']}", json={})).json()["status"] == "done"
    assert len((await page.get("/api/new-devices")).json()["devices"]) == len(found) - 1


async def test_connecting_a_system_in_the_practice_house(page):
    found = (await page.get("/api/systems", params={"q": "hue"})).json()
    assert found["systems"][0]["id"] == "hue" and found["practice"] is True
    step = (await page.post("/api/systems/hue")).json()
    assert step["type"] == "form" and "practice house" in step["text"]
    assert (await page.post(f"/api/connecting/{step['key']}", json={"answers": {}})).json()["type"] == "done"
    assert "Philips Hue lamp" in [d["name"] for d in (await page.get("/api/devices")).json()["devices"]]
    [row] = (await page.get("/api/connections")).json()["connections"]
    assert row["name"] == "Philips Hue" and row["ok"]
    assert (await page.post(f"/api/connections/{row['id']}", json={"do": "disconnect"})).status_code == 200
    assert (await page.get("/api/connections")).json()["connections"] == []
    assert "Philips Hue lamp" not in [d["name"] for d in (await page.get("/api/devices")).json()["devices"]]
    log = [e["what"] for e in (await page.get("/api/log")).json()["entries"]]
    assert log[:2] == ["Disconnect Philips Hue", "Connect Philips Hue"]


async def test_connecting_is_locked_and_wrong_requests_are_explained(app, page):
    async with browser(app) as stranger:
        for path in ("/api/systems?q=hue", "/api/connections", "/api/connecting/practice:hue"):
            assert (await stranger.get(path)).status_code == 401
        for path in ("/api/systems/hue", "/api/connecting/practice:hue", "/api/connections/hue", "/api/connecting/practice:hue/close"):
            assert (await stranger.post(path, json={})).status_code == 401
    assert (await page.post("/api/systems/nothing")).json()["error"] == "Boma doesn't know that system."
    assert (await page.post("/api/connections/hue", json={"do": "explode"})).status_code == 422


async def test_the_off_switch(page, claude):
    await page.post("/api/ai", json={"enabled": False})
    [event] = lines(await page.post("/api/chat", json={"text": "hello"}))
    assert event["type"] == "problem" and claude.requests == []
    assert (await page.get("/api/log")).json()["entries"][0]["what"] == "Turned the AI off"


async def test_the_page_carries_the_brand_and_needs_no_internet(app):
    async with browser(app) as visitor:
        home = await visitor.get("/")
        assert home.text.count(f'href="{BRAND}"') >= 2 and "Powered by" in home.text
        manifest = (await visitor.get("/manifest.webmanifest")).json()
        assert manifest["name"] == "Boma"
        for icon in manifest["icons"]:
            assert (await visitor.get(icon["src"])).headers["content-type"] == "image/png"
        for path in ("/style.css", "/app.js"):
            body = await visitor.get(path)
            assert body.status_code == 200
            assert "http://" not in body.text and "https://" not in body.text.replace(BRAND, "")
        assert "default-src 'self'" in home.headers["content-security-policy"]


async def test_a_house_that_cannot_be_reached_is_explained(tmp_path):
    app = create_app(Settings(data=tmp_path, password="x", ha_url="http://127.0.0.1:9", ha_token="t"), client=None)
    async with app.router.lifespan_context(app), browser(app) as page:
        await page.post("/api/sign-in", json={"password": "x"})
        reply = await page.get("/api/devices")
        assert reply.status_code == 409 and "can't reach Home Assistant" in reply.json()["error"]
        overview = (await page.get("/api/overview")).json()
        assert overview["house"]["practice"] is False and overview["ai"]["ready"] is False
