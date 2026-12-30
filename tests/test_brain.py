import json

import anthropic
import pytest

from boma.brain import TOOLS, Brain
from boma.practice import PracticeHouse
from boma.steward import AI, Steward
from boma.store import Store
from tests.fake_claude import FakeClaude, error, text, tools


@pytest.fixture
async def claude():
    async with FakeClaude() as fake:
        yield fake


@pytest.fixture
async def brain(claude, tmp_path):
    house = PracticeHouse()
    client = anthropic.AsyncAnthropic(api_key="test", base_url=claude.url, max_retries=0)
    yield Brain(Steward(house, Store(tmp_path / "boma.db"), settle=0.2), client=client)
    await house.close()


async def ask(brain, words="hi"):
    return [e async for e in brain.ask(words)]


def reply(events):
    return events[-1]["text"]


def on(device_id):
    return ("control_devices", {"actions": [{"device_id": device_id, "command": "turn_on"}]})


async def test_it_looks_then_acts_then_answers(brain, claude):
    claude.script = [tools(("look_at_house", {"floor": "Downstairs"})),
                     tools(("control_devices", {"actions": [
                         {"device_id": "light.lounge", "command": "turn_off"},
                         {"device_id": "light.kitchen", "command": "turn_off"}]})),
                     text("Both lights downstairs are off.")]
    events = await ask(brain, "turn the lights off downstairs")
    assert reply(events) == "Both lights downstairs are off."
    assert [e["text"] for e in events if e["type"] == "doing"] == ["Turn off Lounge lamp", "Turn off Kitchen light"]
    looked = claude.results(1)[0]
    assert {d["floor"] for d in looked["devices"]} == {"Downstairs"}
    assert [r["status"] for r in claude.results(2)[0]] == ["done", "done"]
    assert (await brain.steward.device("light.kitchen")).state == "off"
    claude.assert_append_only()
    assert [c["role"] for c in brain.steward.store.transcript()] == ["you", "doing", "doing", "boma"]


async def test_the_request_is_what_the_model_accepts(brain, claude):
    claude.script = [text("Hello")]
    await ask(brain)
    sent = claude.requests[0]
    body = sent["body"]
    assert body["model"] == "claude-opus-5-6"
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in sent["headers"]["anthropic-beta"]
    assert body["output_config"] == {"effort": "medium"}
    assert "tool_choice" not in body and "temperature" not in body and body.get("thinking") is None
    assert "discriminator" not in json.dumps(TOOLS)
    assert all(t["input_schema"]["type"] == "object" for t in TOOLS)


async def test_risky_things_wait_for_a_person_and_the_ai_hears_the_outcome(brain, claude):
    claude.script = [tools(("control_devices", {"actions": [{"device_id": "lock.front_door", "command": "unlock"}]})),
                     text("I've asked for your OK.")]
    events = await ask(brain, "unlock the front door")
    [card] = [e["approval"] for e in events if e["type"] == "approval"]
    assert card["title"] == "Unlock Front door (Hall)" and "payload" not in card
    [result] = claude.results(1)[0]
    assert result["status"] == "waiting" and "not happened" in result["detail"]
    assert (await brain.steward.device("lock.front_door")).state == "locked"

    await brain.steward.answer(card["id"], True)
    claude.script = [text("You're welcome.")]
    await ask(brain, "thanks")
    assert "approved: Unlock Front door" in json.dumps(claude.requests[-1]["body"]["messages"][-1])
    claude.assert_append_only()


async def test_no_tool_can_approve_anything():
    assert not [t["name"] for t in TOOLS if "approv" in t["name"] or "answer" in t["name"]]


async def test_a_rule_becomes_a_card(brain, claude):
    rule = {"name": "Welcome home", "triggers": [{"kind": "person", "person_id": "person.amina", "event": "arrives"}],
            "conditions": [{"kind": "daylight", "is": "dark"}],
            "steps": [{"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on"}]}]}
    claude.script = [tools(("suggest_rule", {"rule": rule})), text("Here is the rule.")]
    events = await ask(brain, "when Amina gets home after dark turn on the hall light")
    [card] = [e["approval"] for e in events if e["type"] == "approval"]
    assert card["lines"] == ["When Amina arrives home", "Only if it is dark outside", "Turn on Hall light"]


async def test_connecting_a_system_is_left_to_the_person(brain, claude):
    claude.script = [tools(("find_system", {"name": "tapo"})), text("Open the House tab and press Connect a system, then choose Tapo.")]
    assert "Connect a system" in reply(await ask(brain, "connect my tapo plugs"))
    [found] = claude.results(1)
    assert found["found"][0]["name"] == "Tapo"
    assert not [t["name"] for t in TOOLS if "connect" in t["name"] or "password" in json.dumps(t)]
    assert await brain.steward.house.connector.connections() == []


async def test_mistakes_in_a_tool_call_go_back_to_the_ai(brain, claude):
    claude.script = [tools(("control_devices", {"actions": [{"device": "x"}]}), ("made_up_tool", {})), text("Sorry")]
    await ask(brain)
    results = claude.results(1)
    assert "device_id" in results[0] and "no tool" in results[1]


async def test_switching_the_ai_off(brain, claude):
    brain.steward.set_ai(False)
    assert "off" in reply(await ask(brain))
    assert claude.requests == []

    brain.steward.set_ai(True)

    async def switched_off_while_thinking():
        brain.steward.set_ai(False)
    claude.on_request = switched_off_while_thinking
    claude.script = [tools(on("light.hall"))]
    events = await ask(brain, "turn on the hall light")
    assert events[-1]["type"] == "problem" and "off" in reply(events)
    assert (await brain.steward.device("light.hall")).state == "off"
    assert len(claude.requests) == 1


@pytest.mark.parametrize("answer, words", [
    ({"stop_reason": "refusal", "content": [], "stop_details": {"type": "refusal", "category": "cyber",
                                                               "explanation": "x"}}, "declined"),
    (tools(on("light.hall"), stop_reason="max_tokens"), "cut short"),
    (tools(on("light.hall"), stop_reason="schema_enforcement_failed"), "cut short"),
    (error(401, "authentication_error", "invalid x-api-key"), "key"),
    (error(429, "rate_limit_error", "slow down"), "busy"),
    (error(529, "overloaded_error", "overloaded"), "busy"),
    (error(400, "invalid_request_error", "Your credit balance is too low"), "credit balance is too low"),
])
async def test_when_claude_cannot_answer_nothing_runs_and_the_next_message_still_works(brain, claude, answer, words):
    claude.script = [answer]
    events = await ask(brain, "turn on the hall light")
    assert events[-1]["type"] == "problem" and words in reply(events)
    assert (await brain.steward.device("light.hall")).state == "off"

    claude.script = [text("Working again")]
    assert reply(await ask(brain, "hello")) == "Working again"
    roles = [m["role"] for m in claude.requests[-1]["body"]["messages"]]
    assert roles == ["user"]


async def test_a_turn_that_breaks_half_way_remembers_what_it_did(brain, claude):
    claude.script = [tools(on("light.hall")), error(500, "api_error", "oops")]
    await ask(brain, "turn on the hall light")
    claude.script = [text("The hall light is on.")]
    await ask(brain, "did it work?")
    assert "Turn on Hall light: done" in json.dumps(claude.requests[-1]["body"]["messages"][-1])


async def test_no_internet_is_explained(tmp_path):
    house = PracticeHouse()
    client = anthropic.AsyncAnthropic(api_key="test", base_url="http://127.0.0.1:9", max_retries=0)
    brain = Brain(Steward(house, Store(tmp_path / "boma.db")), client=client)
    assert "internet" in reply(await ask(brain))


async def test_no_key_is_explained_without_calling_anyone(tmp_path):
    brain = Brain(Steward(PracticeHouse(), Store(tmp_path / "boma.db")), client=None)
    assert brain.ready is False
    assert "ANTHROPIC_API_KEY" in reply(await ask(brain))


async def test_it_gives_up_after_too_many_steps(brain, claude):
    claude.script = [tools(("list_rules", {})) for _ in range(40)]
    events = await ask(brain)
    assert events[-1]["type"] == "problem"
    assert len(claude.requests) <= 20


async def test_everything_the_ai_does_is_in_the_log(brain, claude):
    claude.script = [tools(on("light.hall")), text("Done")]
    await ask(brain)
    assert brain.steward.store.entries()[0]["who"] == AI


async def test_a_quiet_hour_starts_a_fresh_conversation(brain, claude, monkeypatch):
    claude.script = [text("one"), text("two")]
    await ask(brain, "first")
    brain._last_used -= 3601
    await ask(brain, "second")
    assert len(claude.requests[-1]["body"]["messages"]) == 1
