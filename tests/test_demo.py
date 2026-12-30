"""The browser demo has its own copy of the house and the safety rules. These check that it behaves like the real one."""

import itertools
import json
import shutil
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from boma.app import create_app
from boma.catalog import COMMANDS, Action, check, describe
from boma.config import Settings
from boma.house import Device
from boma.practice import _FOUND, _furniture
from boma.rules import Rule, describe_rule, problems

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("demo")
    subprocess.run([sys.executable, ROOT / "scripts/build_demo.py", out], check=True, capture_output=True)

    def ask(**questions):
        done = subprocess.run(["node", ROOT / "tests/demo_check.mjs", out], input=json.dumps(questions), text=True,
                              capture_output=True, timeout=30)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    ask.folder = out
    return ask


def devices():
    extra = [Device(f"{kind}.{name.lower().replace(' ', '_')}", name, kind, "off", room, None, device_class)
             for kind, name, room, device_class in [
                 ("switch", "Heater plug", "Lounge", None), ("switch", "Plug 3", None, None), ("light", "Heat lamp", None, None),
                 ("switch", "Mlango wa mbele", None, None), ("switch", "Garage light", "Garage", None),
                 ("switch", "Routers", "Hall", None), ("fan", "Oxygen fan", None, None), ("cover", "Roller blind", "Study", "blind"),
                 ("cover", "Door curtain", None, "curtain"), ("valve", "Garden tap", None, None), ("scene", "Film night", None, None),
                 ("script", "Reset", None, None), ("button", "Bell", None, None), ("siren", "Siren", None, None),
                 ("alarm_control_panel", "Alarm", None, None), ("humidifier", "Humidifier", None, None),
                 ("lawn_mower", "Mower", "Garden", None), ("water_heater", "Geyser", None, None),
                 ("input_boolean", "Guest mode", None, None), ("camera", "Porch", None, None)]]
    cooling = Device("climate.cooler", "Cooler", "climate", "cool", details={"modes": ["off", "cool", "dry", "heat"]})
    more = [Device("select.empty", "Empty list", "select", "unknown"), Device("remote.den", "Den remote", "remote", "on"),
            Device("input_select.wash", "Wash", "input_select", "Wool", details={"options": ["Wool", "eco_wash"]}),
            Device("number.level", "Level", "number", "5", "Shed", details={"min": 1, "max": 10.5, "step": 0.25, "unit": "bar"}),
            Device("input_number.loose", "Loose", "input_number", "5"), Device("input_button.go", "Go", "input_button", "unknown"),
            Device("weather.home", "Home", "weather", "partlycloudy")]
    return [*_furniture(), *(d for _, d in _FOUND.values()), *extra, cooling, *more]


SETTINGS = [
    {}, {"choice": "Wool"}, {"choice": "HDMI 1"}, {"choice": "eco_wash"}, {"value": 5}, {"value": 7.25}, {"value": 500},
    {"button": "volume_up"}, {"button": "a; b"}, {"brightness_percent": 40}, {"brightness_percent": 101}, {"color": "teal"}, {"color": "#ff8800"}, {"color": "mud"},
    {"warmth_kelvin": 2700}, {"warmth_kelvin": 100}, {"temperature": 21.5}, {"temperature": 99}, {"temperature": 21, "mode": "cool"},
    {"temperature": 21, "mode": "heat"}, {"mode": "cool"}, {"mode": "heat"}, {"mode": "party"}, {"mode": "no way"},
    {"volume_percent": 12.5}, {"position_percent": 0}, {"position_percent": 60}, {"speed_percent": 30}, {"humidity_percent": 45},
]


def test_every_command_gets_the_same_answer(demo):
    house = {d.id: d for d in devices()}
    names = sorted({name for commands in COMMANDS.values() for name in commands} | {"toggle", "constructor"})
    grid = [({"device_id": d, "command": c, **s}, alone)
            for d, c, s, alone in itertools.product(house, names, SETTINGS, (False, True))]
    theirs = demo(devices=[d.as_dict() for d in house.values()], actions=grid)["actions"]
    ours = []
    for given, alone in grid:
        action, device = Action.model_validate(given), house[given["device_id"]]
        verdict = check(device, action, unattended=alone)
        ours.append([verdict.level, verdict.reason, "" if verdict.level == "refuse" else describe(device, action)])
    assert len(grid) > 30_000 and {o[0] for o in ours} == {"allow", "ask", "refuse"}
    different = [(g, o, t) for g, o, t in zip(grid, ours, theirs, strict=True) if o != t]
    assert different == [], f"{len(different)} of {len(grid)} differ"


def test_every_rule_reads_the_same(demo):
    on = [{"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on"}]}]
    triggers = [
        {"kind": "time", "at": "06:30"}, {"kind": "sun", "event": "sunset"}, {"kind": "sun", "event": "sunrise", "offset_minutes": -90},
        {"kind": "sun", "event": "sunset", "offset_minutes": 60}, {"kind": "person", "person_id": "person.amina", "event": "arrives"},
        {"kind": "person", "person_id": "light.hall", "event": "leaves"}, {"kind": "person", "person_id": "person.x", "event": "leaves"},
        {"kind": "device", "device_id": "binary_sensor.hall_motion", "becomes": "on"},
        {"kind": "device", "device_id": "binary_sensor.hall_motion", "becomes": "off", "for_minutes": 5},
        {"kind": "device", "device_id": "lock.front_door", "becomes": "unlocked", "for_minutes": 0.5},
        {"kind": "device", "device_id": "light.hall", "becomes": "purple"},
        {"kind": "number", "device_id": "sensor.lounge_temperature", "above": 25.5},
        {"kind": "number", "device_id": "sensor.lounge_temperature", "above": 10, "below": 25},
        {"kind": "number", "device_id": "light.hall", "above": 1}, {"kind": "number", "device_id": "sensor.lounge_temperature"}]
    conditions = [
        {"kind": "daylight", "is": "dark"}, {"kind": "time_between", "after": "22:00", "before": "06:00"},
        {"kind": "days", "days": ["mon"]}, {"kind": "days", "days": ["sat", "sun", "wed"]},
        {"kind": "device", "device_id": "person.amina", "is": "not_home"}, {"kind": "device", "device_id": "light.hall", "is": "blue"},
        {"kind": "number", "device_id": "sensor.lounge_temperature", "below": 18}]
    steps = [[], [{"kind": "wait", "seconds": 90}], [*on, {"kind": "wait", "seconds": 3600}, {"kind": "wait", "seconds": 1}],
             [{"kind": "do", "actions": [{"device_id": "lock.front_door", "command": "unlock"}, {"device_id": "x.y", "command": "z"}]}]]
    rules = [{"name": "R", "triggers": [t], "steps": on} for t in triggers]
    rules += [{"name": "R", "triggers": triggers[:2], "conditions": [c], "steps": on} for c in conditions]
    rules += [{"name": "R", "triggers": t, "steps": s} for s in steps for t in (triggers[:1], [])]
    house = {d.id: d for d in devices()}
    theirs = demo(devices=[d.as_dict() for d in house.values()], rules=rules)["rules"]
    for given, their in zip(rules, theirs, strict=True):
        rule = Rule.model_validate(given)
        wrong = problems(rule, house)
        assert their == [wrong, [] if wrong else describe_rule(rule, house)], given


def plain(answer):
    """An answer without the parts that are different every time."""
    if isinstance(answer, dict):
        return {k: plain(v) for k, v in answer.items()
                if k not in ("id", "at", "created", "expires", "approval_id", "last_ran", "note", "examples", "ready", "chat")
                or (k == "id" and "." in str(v))}
    return [plain(v) for v in answer] if isinstance(answer, list) else answer


async def test_a_visit_goes_the_same_way(demo, tmp_path):
    post = [
        ("devices/light.hall", {"command": "turn_on"}), ("devices/light.study", {"command": "turn_on"}),
        ("devices/lock.front_door", {"command": "unlock"}), ("devices/lock.front_door", {"command": "unlock"}),
        ("approvals/{ask}", {"approve": True}), ("devices/switch.oven", {"command": "turn_on"}),
        ("approvals/{ask}", {"approve": False}), ("approvals/gone", {"approve": True}),
        ("devices/cover.lounge_curtains", {"command": "close"}), ("devices/cover.lounge_curtains", {"command": "stop"}),
        ("devices/cover.lounge_curtains", {"command": "set_position", "position_percent": 40}),
        ("devices/climate.lounge", {"command": "set_mode", "mode": "cool"}), ("devices/vacuum.robot", {"command": "start"}),
        ("devices/vacuum.robot", {"command": "return_to_base"}), ("devices/media_player.tv", {"command": "set_volume", "volume_percent": 5}),
        ("devices/light.nothing", {"command": "turn_on"}), ("pretend", {"device_id": "person.amina", "state": "home"}),
        ("pretend", {"device_id": "light.hall", "state": "on"}), ("new-devices/found_lock", {}), ("new-devices/found_lock", {}),
        ("devices/select.washing_machine", {"command": "choose", "choice": "Wool"}), ("approvals/{ask}", {"approve": True}),
        ("devices/media_player.tv", {"command": "choose_source", "choice": "HDMI 1"}),
        ("devices/media_player.tv", {"command": "choose_source", "choice": "VHS"}),
        ("systems/hue", {}), ("connecting/practice:hue", {"answers": {}}), ("connecting/practice:hue/close", {}),
        ("connections/hue", {"do": "retry"}), ("connections/hue", {"do": "disconnect"}), ("connections/hue", {"do": "disconnect"}),
        ("systems/aqara%2Bzigbee", {}), ("connecting/practice:aqara%2Bzigbee", {"answers": {}}), ("systems/familyhub", {}),
        ("systems/nothing", {}), ("connecting/practice:familyhub", {"answers": {}}), ("rules/none", {"do": "run"}), ("devices/switch.fridge", {"command": "turn_off"}), ("ai", {"enabled": False}), ("ai", {"enabled": True})]
    looks = ["overview", "devices", "new-devices", "rules", "log", "connections", "connecting/practice:hue"]
    looks += [f"systems?q={words}" for words in (
        "", "hue", "tapo", "Smart%20Life", "google%20home", "sonoff%20switch", "ring", "ikea", "tr%C3%A5dfri", "e", "zz", "a.%20o",
        "homekit", "aqara", "lamp", "tapo%20plugs", "ring%20doorbell", "my%20smart%20lights", "zz%20lights", "tv", "%2B")]
    calls = [("GET", look, None) for look in looks]
    for path, body in post:
        calls += [("POST", path, body), ("GET", "devices", None), ("GET", "overview", None), ("GET", "log", None),
                  ("GET", "connections", None)]
    calls += [("GET", look, None) for look in looks]
    theirs = demo(calls=calls)["calls"]

    app = create_app(Settings(data=tmp_path, password="test"), client=None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://boma", headers={"X-Boma": "1"}) as page:
        await page.post("/api/sign-in", json={"password": "test"})
        for (method, path, body), (status, answer) in zip(calls, theirs, strict=True):
            if "{ask}" in path:
                path = path.replace("{ask}", app.state.steward.approvals()[0].id)
            ours = await page.request(method, f"/api/{path}", json=body)
            assert (status, plain(answer)) == (ours.status_code, plain(ours.json())), (method, path, body)


# What someone says, a part of the reply, what changes, and what is asked for.
SAID = [
    ("Turn everything off downstairs", "Done. I left the fridge on",
     {"light.lounge": "off", "media_player.tv": "off", "light.kitchen": "off"}, []),
    ("turn off everything", "I left the fridge on",
     {"light.lounge": "off", "media_player.tv": "off", "light.kitchen": "off", "light.bedroom": "off"}, []),
    ("Can you turn off the TV please?", "Done.", {"media_player.tv": "off"}, []),
    ("Boma, switch the kitchen light off", "Done.", {"light.kitchen": "off"}, []),
    ("turn off the lounge lamp and the TV", "Done.", {"light.lounge": "off", "media_player.tv": "off"}, []),
    ("turn off the TV and turn on the hall light", "Done.", {"media_player.tv": "off", "light.hall": "on"}, []),
    ("turn on the light in the hall", "Done.", {"light.hall": "on"}, []),
    ("turn off all the lights upstairs", "Done.", {"light.bedroom": "off"}, []),
    ("turn off the lights", "Done.", {"light.lounge": "off", "light.kitchen": "off", "light.bedroom": "off"}, []),
    ("turn off the lights outside", "already off", {}, []),
    ("turn on the garden lights", "Done.", {"light.garden": "on"}, []),
    ("turn on the study light", "Study light is offline", {}, []),
    ("dim the hall light to 20%", "Done.", {"light.hall": "on"}, []),
    ("make the lounge lamp blue", "Done.", {}, []),
    ("make the hall light blue", "can't change colour", {}, []),
    ("close the curtains", "Done.", {"cover.lounge_curtains": "closed"}, []),
    ("start the vacuum", "Done.", {"vacuum.robot": "cleaning"}, []),
    ("turn the fan on", "Done.", {"fan.bedroom": "on"}, []),
    ("set the TV volume to 10", "Done.", {}, []),
    ("Unlock the front door", "waiting for your OK", {}, ["Unlock Front door (Hall)"]),
    ("lock the front door", "Done.", {}, []),
    ("open the garage", "waiting for your OK", {}, ["Open Garage door"]),
    ("turn on the oven", "waiting for your OK", {}, ["Turn on Oven (Kitchen)"]),
    ("turn off the fridge", "waiting for your OK", {}, ["Turn off Fridge (Kitchen)"]),
    ("set the heating to 22", "waiting for your OK", {}, ["Set Lounge heater to 22°"]),
    ("add the bedside lamp", "waiting for your OK", {}, ["Add Bedside lamp"]),
    ("connect my Philips Hue", "press Connect a system", {}, []),
    ("add my tapo plugs", "To connect Tapo", {}, []),
    ("connect smart life", "To connect Tuya and Smart Life", {}, []),
    ("connect to google home", "Speakers and Chromecasts connect with Google Cast", {}, []),
    ("add a swimming pool", "I haven't found “swimming pool”", {}, []),
    ("What’s still on?", "The lounge lamp, the TV, the kitchen light, the fridge and the bedroom light are on.", {}, []),
    ("what's on upstairs?", "The bedroom light is on upstairs.", {}, []),
    ("is the front door locked?", "The front door is locked.", {}, []),
    ("is Amina home?", "Amina is away.", {}, []),
    ("Have you found any new devices?", "a bedside lamp, a back door lock and a kitchen speaker", {}, []),
    ("what's the temperature?", "21.5 °C", {}, []),
    ("hello", "Hello.", {}, []),
    ("lights off", "Done.", {"light.lounge": "off", "light.kitchen": "off", "light.bedroom": "off"}, []),
    ("dim the lights", "Done.", {}, []),
    ("hall light on", "Done.", {"light.hall": "on"}, []),
    ("are the curtains open?", "The lounge curtains are open.", {}, []),
    ("turn on all the lights", "Done, except for one thing. Study light is offline.",
     {"light.hall": "on", "light.garden": "on"}, []),
    # Not understood in full, so nothing may happen.
    ("turn off the TV in an hour", "At home, Boma uses Claude", {}, []),
    ("turn on the hall light for ten minutes", "only works in a rule", {}, []),
    ("turn off the lounge lamp unless Amina is home", "At home, Boma uses Claude", {}, []),
    ("don't turn off the TV", "At home, Boma uses Claude", {}, []),
    ("turn off everything except the TV", "At home, Boma uses Claude", {}, []),
    ("never unlock the front door", "At home, Boma uses Claude", {}, []),
    ("turn off the swimming pool", "I don't know “the swimming pool”", {}, []),
    ("turn off the TV and the swimming pool", "swimming pool", {}, []),
    ("order me a pizza", "I changed nothing", {}, []),
    ("", "I changed nothing", {}, []),
]


def test_the_demo_does_what_it_is_told_or_nothing(demo):
    answers = demo(chats=[[words] for words, *_ in SAID])["chats"]
    for (words, reply, changed, asks), [answer] in zip(SAID, answers, strict=True):
        assert reply in answer["reply"], (words, answer["reply"])
        assert (answer["changed"], [a[0] for a in answer["asks"]]) == (changed, asks), words


RULES = [
    ("When Amina gets home after dark, turn on the hall light",
     ["When Amina arrives home", "Only if it is dark outside", "Turn on Hall light"]),
    ("when Amina gets home, turn on the hall light for ten minutes",
     ["When Amina arrives home", "Turn on Hall light", "Wait 10 minutes", "Turn off Hall light"]),
    ("At sunset, turn on the garden lights", ["When it is sunset", "Turn on Garden lights"]),
    ("30 minutes before sunset close the curtains", ["When it is 30 minutes before sunset", "Close Lounge curtains"]),
    ("turn off the TV at 10pm", ["When it is 22:00", "Turn off TV (Lounge)"]),
    ("every weekday at 6:30 am turn on the bedroom light",
     ["When it is 06:30", "Only if it is Monday, Tuesday, Wednesday, Thursday or Friday", "Turn on Bedroom light"]),
    ("lock the front door every night at 11", ["When it is 23:00", "Lock Front door (Hall)"]),
    ("when there is motion in the hall at night, turn on the hall light",
     ["When Hall motion shows motion", "Only if it is dark outside", "Turn on Hall light"]),
    ("when there's no motion in the hall for 5 minutes, turn off the hall light",
     ["When Hall motion has shown no motion for 5 minutes", "Turn off Hall light"]),
    ("if the temperature goes above 26, turn on the fan", ["When Lounge temperature goes above 26 °C", "Turn on Bedroom fan"]),
    ("when the front door is unlocked turn on the hall light", ["When Front door becomes unlocked", "Turn on Hall light"]),
    # Every light, not just the ones that are on while you write the rule.
    ("when Amina leaves home, lock the front door and turn off the lights",
     ["When Amina leaves home", "Lock Front door (Hall)", "Turn off Hall light", "Turn off Lounge lamp",
      "Turn off Kitchen light", "Turn off Bedroom light", "Turn off Study light", "Turn off Garden lights"]),
    ("When Amina leaves, turn off the lights downstairs",
     ["When Amina leaves home", "Turn off Hall light", "Turn off Lounge lamp", "Turn off Kitchen light"]),
]


def test_the_demo_writes_rules(demo):
    answers = demo(chats=[[words] for words, _ in RULES])["chats"]
    for (words, lines), [answer] in zip(RULES, answers, strict=True):
        assert answer["asks"] and answer["asks"][0][1:] == lines, (words, answer)
        assert answer["changed"] == {}


def test_rules_in_the_demo_run_and_stay_safe(demo):
    unsafe, safe = demo(chats=[
        ["When Amina gets home, unlock the front door"],
        ["When Amina gets home after dark, turn on the hall light", "[approve]", "[person.amina=home]", "[person.amina=not_home]",
         "[sun.sun=below_horizon]", "[person.amina=home]"]])["chats"]
    assert unsafe[0]["asks"] == [] and "can't save that" in unsafe[0]["reply"]
    assert safe[1]["reply"] == "Saved"
    assert [s["state"]["light.hall"] for s in safe[1:]] == ["off", "off", "off", "off", "on"]


def test_the_demo_keeps_everything_in_the_browser(demo):
    page = (demo.folder / "index.html").read_text()
    assert "default-src 'self'" in page and page.count('href="https://pizzatechnologies.dpdns.org"') >= 2
    assert 'src="/' not in page and 'href="/' not in page  # it lives in a folder, not at the top of the site
    for name in ("app.js", "chat.js", "house.js", "main.js", "style.css"):
        text = (demo.folder / name).read_text()
        assert "http://" not in text and "https://" not in text and 'url("/' not in text
