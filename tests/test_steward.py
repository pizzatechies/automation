import asyncio
from dataclasses import replace

import pytest

from boma.catalog import Action
from boma.house import HouseError
from boma.practice import PracticeHouse
from boma.rules import Rule
from boma.steward import Steward
from boma.store import Store


@pytest.fixture
async def steward(tmp_path):
    house = PracticeHouse()
    yield Steward(house, Store(tmp_path / "boma.db"), settle=0.3)
    await house.close()


def act(device_id, command, **settings):
    return Action(device_id=device_id, command=command, **settings)


async def state(steward, device_id):
    return (await steward.device(device_id)).state


async def test_safe_actions_run_and_are_logged(steward):
    [report] = await steward.act([act("light.hall", "turn_on")], "Boma AI")
    assert report.status == "done"
    assert await state(steward, "light.hall") == "on"
    entry = steward.store.entries()[0]
    assert (entry["who"], entry["what"], entry["result"]) == ("Boma AI", "Turn on Hall light", "Done")


async def test_risky_actions_wait_then_run_once(steward):
    [report] = await steward.act([act("lock.front_door", "unlock")], "Boma AI")
    assert report.status == "waiting"
    assert await state(steward, "lock.front_door") == "locked"

    answers = await asyncio.gather(
        *(steward.answer(report.approval_id, True) for _ in range(2)), return_exceptions=True)
    assert sorted(type(a).__name__ for a in answers) == ["Approval", "HouseError"]
    assert await state(steward, "lock.front_door") == "unlocked"
    assert "approved" in steward.take_news()[0]
    assert steward.take_news() == []


async def test_declining_does_nothing(steward):
    [report] = await steward.act([act("cover.garage_door", "open")], "Boma AI")
    assert (await steward.answer(report.approval_id, False)).status == "declined"
    assert await state(steward, "cover.garage_door") == "closed"
    assert steward.store.entries()[0]["result"] == "Declined"


async def test_asking_twice_makes_one_card(steward):
    first = await steward.act([act("lock.front_door", "unlock")], "Boma AI")
    second = await steward.act([act("lock.front_door", "unlock")], "Boma AI")
    assert first[0].approval_id == second[0].approval_id
    assert len(steward.store.waiting()) == 1


async def test_a_device_that_vanishes_or_goes_offline_after_asking_is_never_reported_as_done(steward):
    [gone] = await steward.act([act("lock.front_door", "unlock")], "Boma AI")
    steward.house._devices.pop("lock.front_door")
    result = await steward.answer(gone.approval_id, True)
    assert result.status == "failed" and "no longer" in result.result

    [off] = await steward.act([act("cover.garage_door", "open")], "Boma AI")
    steward.house.pretend("cover.garage_door", "unavailable")
    result = await steward.answer(off.approval_id, True)
    assert result.status == "failed" and "offline" in result.result


async def test_a_command_the_device_ignores_is_reported_as_unconfirmed(steward):
    async def ignored(device, action):
        return None
    steward.house.perform = ignored
    [report] = await steward.act([act("light.hall", "turn_on")], "Boma AI")
    assert report.status == "unconfirmed"
    assert "still reports off" in report.detail
    assert steward.store.entries()[0]["result"].startswith("Sent, but")


async def test_one_failure_does_not_stop_the_rest(steward):
    reports = await steward.act(
        [act("light.ghost", "turn_on"), act("light.study", "turn_on"), act("light.hall", "turn_on")], "Boma AI")
    assert [r.status for r in reports] == ["refused", "refused", "done"]
    assert "offline" in reports[1].detail


async def test_commands_for_the_same_device_keep_their_order(steward):
    await steward.act([act("light.hall", "turn_on"), act("light.hall", "turn_off")], "Boma AI")
    assert await state(steward, "light.hall") == "off"


async def test_rules_are_saved_only_after_approval_and_can_be_replaced(steward):
    rule = Rule.model_validate({
        "name": "Welcome home", "triggers": [{"kind": "sun", "event": "sunset"}],
        "steps": [{"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on"}]}]})
    report = await steward.suggest_rule(rule, "Boma AI")
    assert report.status == "waiting" and await steward.house.rules() == []
    [card] = steward.store.waiting()
    assert card.lines == ["When it is sunset", "Turn on Hall light"]
    await steward.answer(card.id, True)
    [saved] = await steward.house.rules()
    assert saved.id.startswith("boma_") and saved.enabled

    changed = rule.model_copy(update={"name": "Evening light"})
    report = await steward.suggest_rule(changed, "Boma AI", replaces=saved.id)
    await steward.answer(report.approval_id, True)
    assert [(r.id, r.name) for r in await steward.house.rules()] == [(saved.id, "Evening light")]

    await steward.house.set_rule_enabled(saved.id, False)
    report = await steward.suggest_rule(changed, "Boma AI", replaces=saved.id)
    [card] = steward.store.waiting()
    assert card.lines[-1] == "It is paused now, and this turns it back on"
    await steward.answer(card.id, True)
    [saved] = await steward.house.rules()
    assert saved.enabled

    report = await steward.suggest_delete_rule(saved.id, "Boma AI")
    await steward.answer(report.approval_id, True)
    assert await steward.house.rules() == []


async def test_a_rule_with_a_risky_step_is_refused(steward):
    rule = Rule.model_validate({
        "name": "Open up", "triggers": [{"kind": "time", "at": "08:00"}],
        "steps": [{"kind": "do", "actions": [{"device_id": "lock.front_door", "command": "unlock"}]}]})
    report = await steward.suggest_rule(rule, "Boma AI")
    assert report.status == "refused" and "your OK" in report.detail
    assert steward.store.waiting() == []


async def test_turning_the_ai_off_cancels_what_it_was_waiting_for(steward):
    [ai] = await steward.act([act("lock.front_door", "unlock")], "Boma AI")
    [mine] = await steward.act([act("cover.garage_door", "open")], "You")
    steward.set_ai(False)
    assert [a.id for a in steward.store.waiting()] == [mine.approval_id]
    with pytest.raises(HouseError):
        await steward.answer(ai.approval_id, True)


async def test_adding_a_found_device_needs_an_ok(steward):
    found = (await steward.house.new_devices())[0]
    report = await steward.suggest_add_device(found.id, "Boma AI")
    assert report.status == "waiting"
    assert (await steward.answer(report.approval_id, True)).status == "done"
    assert found.id not in {f.id for f in await steward.house.new_devices()}
