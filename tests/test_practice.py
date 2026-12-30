import asyncio
from datetime import datetime

import pytest

from boma.catalog import Action
from boma.house import HouseError
from boma.practice import PracticeHouse
from boma.rules import Rule, problems


@pytest.fixture
async def house():
    house = PracticeHouse()
    yield house
    await house.close()


async def state(house, device_id):
    return {d.id: d for d in await house.devices()}[device_id].state


def rule(triggers, conditions=(), steps=None):
    return Rule.model_validate(dict(
        name="Test", triggers=triggers, conditions=list(conditions),
        steps=steps or [{"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on"}]}]))


ARRIVES = [{"kind": "person", "person_id": "person.amina", "event": "arrives"}]
DARK = [{"kind": "daylight", "is": "dark"}]


async def test_it_has_two_floors_and_something_risky_and_something_offline(house):
    devices = await house.devices()
    assert {d.floor for d in devices} >= {"Downstairs", "Upstairs"}
    assert {"lock", "cover", "climate", "light", "switch"} <= {d.kind for d in devices}
    assert any(d.offline for d in devices)


async def test_commands_change_the_device(house):
    lamp = next(d for d in await house.devices() if d.id == "light.lounge")
    await house.perform(lamp, Action(device_id=lamp.id, command="turn_on", brightness_percent=30))
    lamp = next(d for d in await house.devices() if d.id == "light.lounge")
    assert (lamp.state, lamp.details["brightness_percent"]) == ("on", 30)


async def test_the_example_rule_runs_only_after_dark(house):
    r = rule(ARRIVES, DARK)
    assert problems(r, {d.id: d for d in await house.devices()}) == []
    await house.save_rule("boma_1", r)
    house.pretend("person.amina", "home")
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "off"

    house.pretend("person.amina", "not_home")
    house.pretend("sun.sun", "below_horizon")
    house.pretend("person.amina", "home")
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "on"
    assert (await house.rules())[0].last_ran


async def test_a_paused_or_deleted_rule_does_nothing(house):
    await house.save_rule("boma_1", rule(ARRIVES))
    await house.set_rule_enabled("boma_1", False)
    house.pretend("person.amina", "home")
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "off"
    await house.delete_rule("boma_1")
    assert await house.rules() == []
    with pytest.raises(HouseError):
        await house.run_rule("boma_1")


async def test_number_sun_and_clock_triggers(house):
    await house.save_rule("boma_hot", rule([{"kind": "number", "device_id": "sensor.lounge_temperature", "above": 28}]))
    house.pretend("sensor.lounge_temperature", "27")
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "off"
    house.pretend("sensor.lounge_temperature", "29")
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "on"

    await house.save_rule("boma_7", rule([{"kind": "time", "at": "07:00"}], [{"kind": "days", "days": ["wed"]}], [
        {"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_off"}]}]))
    house.tick(datetime(2026, 12, 29, 7, 0))  # a Tuesday
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "on"
    house.tick(datetime(2026, 12, 30, 7, 0))  # a Wednesday
    await asyncio.sleep(0.02)
    assert await state(house, "light.hall") == "off"


async def test_a_new_device_can_be_added_once(house):
    found = await house.new_devices()
    assert any(f.found_by == "Bluetooth" for f in found)
    name = await house.add_device(found[0].id)
    assert name in {d.name for d in await house.devices()}
    assert found[0].id not in {f.id for f in await house.new_devices()}
    with pytest.raises(HouseError):
        await house.add_device(found[0].id)
