"""Runs against a real Home Assistant. Start one with scripts/test-with-home-assistant.sh."""

import asyncio
import os

import pytest

from boma.catalog import Action
from boma.home_assistant import HomeAssistantHouse, _name_of
from boma.house import HouseError
from boma.rules import Rule
from boma.steward import Steward
from boma.store import Store

URL, TOKEN = os.getenv("BOMA_TEST_HA_URL"), os.getenv("BOMA_TEST_HA_TOKEN")
real = pytest.mark.skipif(not (URL and TOKEN), reason="needs a real Home Assistant")


@pytest.fixture
async def steward(tmp_path):
    house = HomeAssistantHouse(URL, TOKEN)
    yield Steward(house, Store(tmp_path / "boma.db"))
    for rule in await house.rules():
        await house.delete_rule(rule.id)
    await house.close()


def act(device_id, command, **settings):
    return Action(device_id=device_id, command=command, **settings)


async def approve(steward, report):
    assert report.status == "waiting", report
    return await steward.answer(report.approval_id, True)


@real
async def test_a_light_is_really_changed(steward):
    await steward.act([act("light.bed_light", "turn_off")], "You")
    assert (await steward.device("light.bed_light")).state == "off"
    [report] = await steward.act([act("light.bed_light", "turn_on", brightness_percent=40, color="teal")], "You")
    assert report.status == "done", report
    lamp = await steward.device("light.bed_light")
    assert lamp.state == "on" and abs(lamp.details["brightness_percent"] - 40) <= 1


@real
async def test_unlocking_waits_for_an_ok_then_really_unlocks(steward):
    await steward.act([act("lock.front_door", "lock")], "You")
    [report] = await steward.act([act("lock.front_door", "unlock")], "Boma AI")
    assert (await steward.device("lock.front_door")).state == "locked"
    assert (await approve(steward, report)).status == "done"
    assert (await steward.device("lock.front_door")).state == "unlocked"


@real
async def test_the_kinds_of_device_in_a_real_house(steward):
    reports = await steward.act([
        act("cover.living_room_window", "close"), act("fan.living_room_fan", "turn_on", speed_percent=66),
        act("media_player.living_room", "set_volume", volume_percent=20), act("switch.decorative_lights", "turn_off"),
        act("climate.hvac", "set_temperature", temperature=20),
    ], "You")
    assert [r.status for r in reports] == ["done"] * 5, reports
    devices = {d.id: d for d in await steward.house.devices()}
    assert devices["media_player.living_room"].details["volume_percent"] == 20
    assert devices["climate.hvac"].details["temperature"] == 20
    assert not any("latitude" in d.details for d in devices.values())


@pytest.mark.parametrize("entry, hardware, name", [
    ({"original_name": None}, {"name": "Porch lamp"}, "Porch lamp"), ({"original_name": "Power"}, {"name": "Plug"}, "Plug Power"),
    ({"original_name": "Plug power"}, {"name": "Plug"}, "Plug power"), ({"name": "Mine", "original_name": "x"}, {"name": "Plug"}, "Mine"),
    ({"original_name": None}, {"name": "Plug", "name_by_user": "Kettle"}, "Kettle"), ({}, {}, "")])
def test_an_offline_device_keeps_a_readable_name(entry, hardware, name):
    assert _name_of(entry, hardware) == name


@real
async def test_lists_numbers_and_sources_can_be_set(steward):
    waiting = await steward.act([act("select.speed", "choose", choice="light_speed"), act("number.temperature_setting", "set_value", value=24)],
                                "Boma AI")
    assert [r.what for r in waiting] == ["Set Speed to light speed", "Set Temperature setting to 24 °C"]
    assert [(await approve(steward, r)).result for r in waiting] == ["Done", "Done"]
    assert (await steward.device("select.speed")).state == "light_speed"
    assert float((await steward.device("number.temperature_setting")).state) == 24
    [report] = await steward.act([act("media_player.lounge_room", "choose_source", choice="youtube")], "You")
    assert report.status == "done", report
    assert (await steward.device("media_player.lounge_room")).details["source"] == "youtube"
    refused = await steward.act([act("select.speed", "choose", choice="warp"), act("number.temperature_setting", "set_value", value=99)], "You")
    assert [r.status for r in refused] == ["refused", "refused"]
    kinds = {d.kind for d in await steward.house.devices()}
    assert {"weather", "camera", "button"} <= kinds


@real
async def test_a_rule_is_saved_reads_back_and_fires_by_itself(steward):
    await steward.act([act("switch.decorative_lights", "turn_off"), act("light.kitchen_lights", "turn_off")], "You")
    rule = Rule.model_validate({
        "name": "Kitchen follows the switch",
        "triggers": [{"kind": "device", "device_id": "switch.decorative_lights", "becomes": "on"},
                     {"kind": "sun", "event": "sunset", "offset_minutes": -45},
                     {"kind": "person", "person_id": "person.test", "event": "leaves"},
                     {"kind": "number", "device_id": "sensor.outside_temperature", "above": 60}],
        "conditions": [{"kind": "days", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]},
                       {"kind": "time_between", "after": "00:00", "before": "23:59"}],
        "steps": [{"kind": "wait", "seconds": 1},
                  {"kind": "do", "actions": [{"device_id": "light.kitchen_lights", "command": "turn_on",
                                              "brightness_percent": 50}]}]})
    done = await approve(steward, await steward.suggest_rule(rule, "Boma AI"))
    assert done.status == "done", done
    [saved] = await steward.house.rules()
    assert saved.name == "Kitchen follows the switch" and saved.enabled
    assert saved.lines == done.lines

    await steward.act([act("switch.decorative_lights", "turn_on")], "You")
    for _ in range(20):
        await asyncio.sleep(0.25)
        if (await steward.device("light.kitchen_lights")).state == "on":
            break
    assert (await steward.device("light.kitchen_lights")).state == "on"

    await steward.house.set_rule_enabled(saved.id, False)
    assert not (await steward.house.rules())[0].enabled


SIMPLE = Rule.model_validate({
    "name": "Paused once", "triggers": [{"kind": "time", "at": "03:00"}],
    "steps": [{"kind": "do", "actions": [{"device_id": "light.kitchen_lights", "command": "turn_off"}]}]})


@real
async def test_a_new_rule_runs_even_if_a_paused_one_with_its_name_was_deleted(steward):
    # Home Assistant remembers "paused" by name, even after the rule is gone.
    await approve(steward, await steward.suggest_rule(SIMPLE, "Boma AI"))
    [first] = await steward.house.rules()
    await steward.house.set_rule_enabled(first.id, False)
    await steward.house.delete_rule(first.id)
    await approve(steward, await steward.suggest_rule(SIMPLE, "Boma AI"))
    [second] = await steward.house.rules()
    assert second.id != first.id and second.enabled


@real
async def test_changing_a_paused_rule_turns_it_back_on(steward):
    await approve(steward, await steward.suggest_rule(SIMPLE, "Boma AI"))
    [saved] = await steward.house.rules()
    await steward.house.set_rule_enabled(saved.id, False)
    await approve(steward, await steward.suggest_rule(SIMPLE, "Boma AI", replaces=saved.id))
    [changed] = await steward.house.rules()
    assert changed.id == saved.id and changed.enabled


@real
async def test_only_bomas_own_rules_can_be_touched(steward):
    with pytest.raises(HouseError, match="made itself"):
        await steward.house.delete_rule("someone_elses")
    with pytest.raises(HouseError):
        await steward.house.delete_rule("boma_x/../../script/config/other")


@real
async def test_found_devices_are_listed_and_added(steward):
    found = {n.name: n for n in await steward.house.new_devices()}
    assert found["Test Lock"].found_by == "Bluetooth"
    if "Test Lamp" in found:  # it can be added only once per Home Assistant
        done = await approve(steward, await steward.suggest_add_device(found["Test Lamp"].id, "You"))
        assert (done.status, done.result) == ("done", "Added Test Lamp")
        assert "Test Lamp" not in {n.name for n in await steward.house.new_devices()}
    done = await approve(steward, await steward.suggest_add_device(found["Test Lock"].id, "You"))
    assert done.status == "failed" and "code" in done.result


@real
async def test_a_wrong_token_is_explained():
    house = HomeAssistantHouse(URL, "wrong")
    with pytest.raises(HouseError, match="token"):
        await house.devices()
    await house.close()


async def test_home_assistant_being_down_is_explained():
    house = HomeAssistantHouse("http://127.0.0.1:9", "x")
    with pytest.raises(HouseError, match="can't reach"):
        await house.devices()
    await house.close()
