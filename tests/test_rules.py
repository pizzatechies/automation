import pytest
from pydantic import ValidationError

from boma.rules import Rule, describe_rule, problems, to_home_assistant
from tests.helpers import device

HOUSE = {d.id: d for d in [
    device("light.hall", "Hall light", can=["brightness"]),
    device("person.amina", "Amina", state="not_home", room=None, floor=None),
    device("binary_sensor.hall_motion", "Hall motion", device_class="motion"),
    device("sensor.lounge_temp", "Lounge temperature", state="21.4", unit="°C"),
    device("lock.front", "Front door", state="locked"),
    device("climate.lounge", "Lounge AC", state="cool"),
]}


def rule(**changes):
    base = dict(
        name="Welcome home",
        triggers=[{"kind": "person", "person_id": "person.amina", "event": "arrives"}],
        conditions=[{"kind": "daylight", "is": "dark"}],
        steps=[{"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on"}]}],
    )
    return Rule.model_validate(base | changes)


def test_the_example_rule_reads_plainly_and_compiles_exactly():
    r = rule()
    assert problems(r, HOUSE) == []
    assert describe_rule(r, HOUSE) == ["When Amina arrives home", "Only if it is dark outside", "Turn on Hall light"]
    assert to_home_assistant(r, HOUSE) == {
        "alias": "Welcome home",
        "description": "When Amina arrives home. Only if it is dark outside. Turn on Hall light.",
        "mode": "single",
        "triggers": [{"trigger": "state", "entity_id": "person.amina", "to": "home",
                      "not_from": ["unavailable", "unknown"]}],
        "conditions": [{"condition": "state", "entity_id": "sun.sun", "state": "below_horizon"}],
        "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}, "data": {},
                     "continue_on_error": True}],
    }


def test_every_kind_of_part_compiles():
    r = rule(
        triggers=[
            {"kind": "time", "at": "06:30"},
            {"kind": "sun", "event": "sunset", "offset_minutes": -30},
            {"kind": "device", "device_id": "binary_sensor.hall_motion", "becomes": "off", "for_minutes": 5},
            {"kind": "number", "device_id": "sensor.lounge_temp", "above": 28},
            {"kind": "person", "person_id": "person.amina", "event": "leaves"},
        ],
        conditions=[
            {"kind": "days", "days": ["mon", "tue"]},
            {"kind": "time_between", "after": "22:00", "before": "06:00"},
            {"kind": "device", "device_id": "light.hall", "is": "off"},
            {"kind": "number", "device_id": "sensor.lounge_temp", "below": 30},
        ],
        steps=[
            {"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_on", "brightness_percent": 20}]},
            {"kind": "wait", "seconds": 300},
            {"kind": "do", "actions": [{"device_id": "light.hall", "command": "turn_off"}]},
        ])
    assert problems(r, HOUSE) == []
    out = to_home_assistant(r, HOUSE)
    assert out["mode"] == "restart"
    assert out["triggers"] == [
        {"trigger": "time", "at": "06:30:00"},
        {"trigger": "sun", "event": "sunset", "offset": "-00:30:00"},
        {"trigger": "state", "entity_id": "binary_sensor.hall_motion", "to": "off",
         "not_from": ["unavailable", "unknown"], "for": {"minutes": 5}},
        {"trigger": "numeric_state", "entity_id": "sensor.lounge_temp", "above": 28.0},
        {"trigger": "state", "entity_id": "person.amina", "from": "home", "not_to": ["unavailable", "unknown"]},
    ]
    assert out["conditions"] == [
        {"condition": "time", "weekday": ["mon", "tue"]},
        {"condition": "time", "after": "22:00:00", "before": "06:00:00"},
        {"condition": "state", "entity_id": "light.hall", "state": "off"},
        {"condition": "numeric_state", "entity_id": "sensor.lounge_temp", "below": 30.0},
    ]
    assert out["actions"][1] == {"delay": {"seconds": 300}}
    words = describe_rule(r, HOUSE)
    assert words[0] == ("When it is 06:30, or it is 30 minutes before sunset, or Hall motion has shown no motion for "
                        "5 minutes, or Lounge temperature goes above 28 °C, or Amina leaves home")
    assert "Wait 5 minutes" in words


@pytest.mark.parametrize("changes, words", [
    ({"steps": [{"kind": "do", "actions": [{"device_id": "lock.front", "command": "unlock"}]}]}, "your OK"),
    ({"steps": [{"kind": "do", "actions": [{"device_id": "climate.lounge", "command": "set_temperature",
                                            "temperature": 25}]}]}, "your OK"),
    ({"steps": [{"kind": "do", "actions": [{"device_id": "light.ghost", "command": "turn_on"}]}]}, "light.ghost"),
    ({"steps": [{"kind": "wait", "seconds": 5}]}, "do something"),
    ({"triggers": []}, "start"),
    ({"triggers": [{"kind": "device", "device_id": "light.hall", "becomes": "glowing"}]}, "on, off"),
    ({"triggers": [{"kind": "person", "person_id": "light.hall", "event": "arrives"}]}, "not a person"),
    ({"triggers": [{"kind": "number", "device_id": "sensor.lounge_temp"}]}, "above or below"),
    ({"triggers": [{"kind": "number", "device_id": "light.hall", "above": 3}]}, "number"),
])
def test_bad_rules_are_explained(changes, words):
    assert any(words in p for p in problems(rule(**changes), HOUSE)), problems(rule(**changes), HOUSE)


@pytest.mark.parametrize("changes", [
    {"triggers": [{"kind": "time", "at": "25:00"}]},
    {"triggers": [{"kind": "webhook", "id": "x"}]},
    {"steps": [{"kind": "wait", "seconds": 0}]},
    {"steps": [{"kind": "do", "actions": [], "extra": 1}]},
    {"name": ""},
])
def test_malformed_rules_never_parse(changes):
    with pytest.raises(ValidationError):
        rule(**changes)
