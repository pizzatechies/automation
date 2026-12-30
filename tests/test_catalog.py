import pytest

from boma.catalog import Action, check, confirmed, describe, to_service
from tests.helpers import device


def level(dev, command, unattended=False, **settings):
    return check(dev, Action(device_id=dev.id, command=command, **settings), unattended=unattended).level


@pytest.mark.parametrize("dev, command, settings", [
    (device("lock.front_door", state="locked"), "unlock", {}),
    (device("cover.garage_door", device_class="garage"), "open", {}),
    (device("cover.garage_door", device_class="garage"), "set_position", {"position_percent": 10}),
    (device("cover.mystery"), "open", {}),
    (device("cover.front_gate", device_class="shutter"), "open", {}),
    (device("switch.plug_1", "Oven"), "turn_on", {}),
    (device("switch.plug_2", "Electric jiko"), "turn_on", {}),
    (device("switch.plug_3", "Bathroom geyser"), "turn_on", {}),
    (device("switch.bedroom_heater", "Plug 4"), "turn_on", {}),
    (device("switch.gate", "Main gate"), "turn_on", {}),
    (device("climate.lounge"), "turn_on", {}),
    (device("climate.lounge", state="heat"), "set_temperature", {"temperature": 22}),
    (device("climate.lounge"), "set_mode", {"mode": "heat"}),
    (device("water_heater.tank"), "turn_on", {}),
    (device("valve.gas"), "open", {}),
    (device("alarm_control_panel.home"), "disarm", {}),
    (device("script.anything"), "run", {}),
    (device("scene.anything"), "activate", {}),
    (device("button.anything"), "press", {}),
    (device("input_button.anything"), "press", {}),
    (device("select.washer", options=["Wool"]), "choose", {"choice": "Wool"}),
    (device("number.boiler", min=1, max=9), "set_value", {"value": 5}),
    (device("remote.den"), "send", {"button": "power"}),
])
def test_risky_commands_ask_first(dev, command, settings):
    assert level(dev, command, **settings) == "ask"


@pytest.mark.parametrize("dev, command, settings", [
    (device("lock.front_door", state="unlocked"), "lock", {}),
    (device("cover.garage_door", device_class="garage"), "close", {}),
    (device("cover.bedroom", "Bedroom curtains", device_class="curtain"), "open", {}),
    (device("light.hall"), "turn_on", {}),
    (device("light.oven_light"), "turn_on", {}),
    (device("switch.garage_light"), "turn_on", {}),
    (device("switch.plug_1", "Oven", state="on"), "turn_off", {}),
    (device("climate.lounge", state="heat"), "turn_off", {}),
    (device("climate.lounge", state="cool"), "set_temperature", {"temperature": 20}),
    (device("switch.environment_monitor"), "turn_on", {}),
])
def test_everyday_commands_just_run(dev, command, settings):
    assert level(dev, command, **settings) == "allow"


@pytest.mark.parametrize("name", ["Kitchen fridge", "Deep freezer", "Wi-Fi router", "Oxygen machine", "Boma computer"])
def test_turning_off_things_that_must_stay_on_asks(name):
    assert level(device("switch.plug_9", name, state="on"), "turn_off") == "ask"


def test_cooling_is_not_trusted_when_nobody_is_there():
    ac = device("climate.lounge", state="cool")
    assert level(ac, "set_temperature", unattended=True, temperature=20) == "ask"


@pytest.mark.parametrize("dev, command, settings, words", [
    (device("light.hall"), "explode", {}, "can't"),
    (device("light.hall"), "toggle", {}, "can't"),
    (device("sensor.temp"), "turn_on", {}, "can't control"),
    (device("light.hall"), "turn_on", {"temperature": 20}, "Temperature"),
    (device("light.hall", can=["brightness"]), "turn_on", {"color": "red"}, "colour"),
    (device("light.hall", can=[]), "turn_on", {"brightness_percent": 50}, "dim"),
    (device("light.hall", can=["brightness", "colour"]), "turn_on", {"color": "red; drop"}, "colour"),
    (device("light.hall", can=["brightness", "colour"]), "turn_on", {"color": "sparkly"}, "colour"),
    (device("light.hall", can=["brightness"]), "turn_on", {"brightness_percent": 140}, "0 to 100"),
    (device("climate.a"), "set_mode", {"mode": "{{ states }}"}, "mode"),
    (device("cover.x", device_class="blind"), "set_position", {}, "position"),
    (device("climate.a", min_temperature=7, max_temperature=30), "set_temperature", {"temperature": 60}, "7 to 30"),
    (device("climate.a", modes=["off", "cool"]), "set_mode", {"mode": "heat"}, "off, cool"),
    (device("light.hall", state="unavailable"), "turn_on", {}, "offline"),
])
def test_impossible_commands_are_refused_with_a_reason(dev, command, settings, words):
    verdict = check(dev, Action(device_id=dev.id, command=command, **settings))
    assert verdict.level == "refuse"
    assert words in verdict.reason


def test_service_calls_are_exact():
    lamp = device("light.hall")
    assert to_service(lamp, Action(device_id=lamp.id, command="turn_on", brightness_percent=40, color="#ff8800")) == (
        "light", "turn_on", {"brightness_pct": 40, "rgb_color": [255, 136, 0]})
    assert to_service(lamp, Action(device_id=lamp.id, command="turn_on", color="teal", warmth_kelvin=None)) == (
        "light", "turn_on", {"color_name": "teal"})
    ac = device("climate.a")
    assert to_service(ac, Action(device_id=ac.id, command="set_temperature", temperature=21.5, mode="cool")) == (
        "climate", "set_temperature", {"temperature": 21.5, "hvac_mode": "cool"})
    tv = device("media_player.tv")
    assert to_service(tv, Action(device_id=tv.id, command="set_volume", volume_percent=35)) == (
        "media_player", "volume_set", {"volume_level": 0.35})


def test_descriptions_are_plain_words():
    assert describe(device("lock.front_door", "Front door"), Action(device_id="lock.front_door", command="unlock")) == \
        "Unlock Front door (Hall)"
    assert describe(device("light.hall", "Hall light"),
                    Action(device_id="light.hall", command="turn_on", brightness_percent=40)) == \
        "Turn on Hall light, 40% brightness"


def test_confirmed_compares_what_the_device_reports():
    on = Action(device_id="light.hall", command="turn_on", brightness_percent=40)
    assert confirmed(device("light.hall", state="on", brightness_percent=40), on) is True
    assert confirmed(device("light.hall", state="on", brightness_percent=90), on) is False
    assert confirmed(device("light.hall", state="off"), on) is False
    assert confirmed(device("lock.a", state="jammed"), Action(device_id="lock.a", command="lock")) is False
    assert confirmed(device("climate.a", state="off"), Action(device_id="climate.a", command="turn_on")) is False
    assert confirmed(device("button.a"), Action(device_id="button.a", command="press")) is None
