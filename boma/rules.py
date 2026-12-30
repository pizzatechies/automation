"""Saved rules: what one may contain, how it reads, and how it is stored in Home Assistant."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from .catalog import Action, check, describe, label, to_service
from .house import Device

Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", description="24-hour time, for example 06:30")]
Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = dict(mon="Monday", tue="Tuesday", wed="Wednesday", thu="Thursday", fri="Friday", sat="Saturday",
                 sun="Sunday")


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)


class AtTime(_Part):
    """Starts at a time of day."""
    kind: Literal["time"]
    at: Clock


class AtSun(_Part):
    """Starts at sunrise or sunset, or some minutes before (negative) or after (positive)."""
    kind: Literal["sun"]
    event: Literal["sunrise", "sunset"]
    offset_minutes: int = Field(0, ge=-720, le=720)


class WhenPerson(_Part):
    """Starts when a person gets home or leaves."""
    kind: Literal["person"]
    person_id: str
    event: Literal["arrives", "leaves"]


class WhenDevice(_Part):
    """Starts when a device or sensor changes to a state, optionally after staying there for some minutes."""
    kind: Literal["device"]
    device_id: str
    becomes: str
    for_minutes: float | None = Field(None, gt=0, le=1440)


class WhenNumber(_Part):
    """Starts when a sensor's number crosses above or below a value."""
    kind: Literal["number"]
    device_id: str
    above: float | None = None
    below: float | None = None


class IfDaylight(_Part):
    """Only when it is dark, or only when it is light, outside."""
    kind: Literal["daylight"]
    is_: Literal["dark", "light"] = Field(alias="is")


class IfTime(_Part):
    """Only between two times. May run past midnight."""
    kind: Literal["time_between"]
    after: Clock
    before: Clock


class IfDays(_Part):
    """Only on some days of the week."""
    kind: Literal["days"]
    days: list[Day] = Field(min_length=1, max_length=7)


class IfDevice(_Part):
    """Only while a device, sensor or person is in a state."""
    kind: Literal["device"]
    device_id: str
    is_: str = Field(alias="is")


class IfNumber(_Part):
    """Only while a sensor's number is above or below a value."""
    kind: Literal["number"]
    device_id: str
    above: float | None = None
    below: float | None = None


class Do(_Part):
    """Send commands to devices."""
    kind: Literal["do"]
    actions: list[Action] = Field(min_length=1, max_length=50)


class Wait(_Part):
    """Pause before the next step."""
    kind: Literal["wait"]
    seconds: int = Field(ge=1, le=86400)


Trigger = Annotated[Union[AtTime, AtSun, WhenPerson, WhenDevice, WhenNumber], Field(discriminator="kind")]
Condition = Annotated[Union[IfDaylight, IfTime, IfDays, IfDevice, IfNumber], Field(discriminator="kind")]
Step = Annotated[Union[Do, Wait], Field(discriminator="kind")]


class Rule(_Part):
    name: str = Field(min_length=1, max_length=80, description="Short name a person would recognise")
    triggers: list[Trigger] = Field(max_length=20, description="Any one of these starts the rule")
    conditions: list[Condition] = Field([], max_length=20, description="All of these must be true, or it does nothing")
    steps: list[Step] = Field(max_length=30, description="Done in order")


KNOWN_STATES: dict[str, tuple[str, ...]] = {
    "light": ("on", "off"),
    "switch": ("on", "off"),
    "input_boolean": ("on", "off"),
    "fan": ("on", "off"),
    "humidifier": ("on", "off"),
    "siren": ("on", "off"),
    "binary_sensor": ("on", "off"),
    "person": ("home", "not_home"),
    "cover": ("open", "closed", "opening", "closing"),
    "valve": ("open", "closed", "opening", "closing"),
    "lock": ("locked", "unlocked", "locking", "unlocking", "jammed"),
    "media_player": ("on", "off", "idle", "playing", "paused", "standby", "buffering"),
    "vacuum": ("cleaning", "docked", "returning", "paused", "idle", "error"),
}

SENSOR_WORDS = {
    "motion": ("motion", "no motion"),
    "occupancy": ("somebody there", "nobody there"),
    "presence": ("somebody there", "nobody there"),
    "door": ("open", "closed"),
    "garage_door": ("open", "closed"),
    "window": ("open", "closed"),
    "opening": ("open", "closed"),
    "moisture": ("water", "no water"),
    "smoke": ("smoke", "no smoke"),
    "gas": ("gas", "no gas"),
    "battery": ("a low battery", "a good battery"),
}


def state_words(device: Device, state: str) -> str:
    """A state as a person would say it: 'motion' rather than 'on'."""
    if device.kind == "binary_sensor" and state in ("on", "off"):
        return SENSOR_WORDS.get(device.device_class or "", ("on", "off"))[state == "off"]
    if device.kind == "person":
        return {"home": "at home", "not_home": "away"}.get(state, f"at {state}")
    if device.kind == "sun":
        return {"above_horizon": "daytime", "below_horizon": "night"}.get(state, state)
    if device.kind == "weather":
        return {"partlycloudy": "partly cloudy"}.get(state, state.replace("-", " "))
    return state.replace("_", " ")


def _length(seconds: float) -> str:
    for size, unit in ((3600, "hour"), (60, "minute"), (1, "second")):
        if seconds >= size and seconds % size == 0:
            n = int(seconds // size)
            return f"{n} {unit}{'' if n == 1 else 's'}"
    return f"{seconds:g} seconds"


def _join(parts: list[str], word: str) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} {word} {parts[-1]}"


def _number_words(part: WhenNumber | IfNumber, device: Device, verb: str) -> str:
    unit = device.details.get("unit", "")
    unit = f" {unit}" if unit and unit != "%" else unit
    limits = [f"{word} {value:g}{unit}" for word, value in (("above", part.above), ("below", part.below))
              if value is not None]
    return f"{label(device)} {verb} {' and '.join(limits)}"


def _trigger_words(t: Trigger, devices: dict[str, Device]) -> str:
    match t:
        case AtTime():
            return f"it is {t.at}"
        case AtSun():
            if not t.offset_minutes:
                return f"it is {t.event}"
            side = "before" if t.offset_minutes < 0 else "after"
            return f"it is {_length(abs(t.offset_minutes) * 60)} {side} {t.event}"
        case WhenPerson():
            return f"{devices[t.person_id].name} {'arrives' if t.event == 'arrives' else 'leaves'} home"
        case WhenDevice():
            device = devices[t.device_id]
            words, verb = state_words(device, t.becomes), "shows" if device.kind == "binary_sensor" else "becomes"
            if t.for_minutes:
                verb = "has shown" if verb == "shows" else "has been"
                return f"{device.name} {verb} {words} for {_length(t.for_minutes * 60)}"
            return f"{device.name} {verb} {words}"
        case WhenNumber():
            device = devices[t.device_id]
            return _number_words(t, Device(device.id, device.name, device.kind, device.state, details=device.details),
                                 "goes")
    raise AssertionError(t)


def _condition_words(c: Condition, devices: dict[str, Device]) -> str:
    match c:
        case IfDaylight():
            return f"it is {c.is_} outside"
        case IfTime():
            return f"it is between {c.after} and {c.before}"
        case IfDays():
            return f"it is {_join([DAY_NAMES[d] for d in c.days], 'or')}"
        case IfDevice():
            device = devices[c.device_id]
            verb = "shows" if device.kind == "binary_sensor" else "is"
            return f"{device.name} {verb} {state_words(device, c.is_)}"
        case IfNumber():
            return _number_words(c, devices[c.device_id], "is")
    raise AssertionError(c)


def describe_rule(rule: Rule, devices: dict[str, Device]) -> list[str]:
    """The rule in plain words, one line per part. This is what a person approves."""
    lines = ["When " + ", or ".join(_trigger_words(t, devices) for t in rule.triggers)]
    lines += [f"Only if {_condition_words(c, devices)}" for c in rule.conditions]
    for step in rule.steps:
        if isinstance(step, Wait):
            lines.append(f"Wait {_length(step.seconds)}")
        else:
            lines += [describe(devices[a.device_id], a) for a in step.actions]
    return lines


def problems(rule: Rule, devices: dict[str, Device]) -> list[str]:
    """Everything that would stop this rule from being saved, in plain words."""
    found: list[str] = []

    def known(device_id: str) -> Device | None:
        if device_id not in devices:
            found.append(f"There is no device with the id {device_id}.")
        return devices.get(device_id)

    def state_exists(device_id: str, state: str) -> None:
        device = known(device_id)
        allowed = KNOWN_STATES.get(device.kind) if device else None
        if device and allowed and state not in allowed:
            found.append(f"{device.name} is never '{state}'. It can be: {', '.join(allowed)}.")

    def has_number(part: WhenNumber | IfNumber) -> None:
        device = known(part.device_id)
        if part.above is None and part.below is None:
            found.append("A number check needs an above or below value.")
        if device and device.state not in ("unavailable", "unknown"):
            try:
                float(device.state)
            except ValueError:
                found.append(f"{device.name} doesn't report a number.")

    if not rule.triggers:
        found.append("The rule needs something to start it.")
    if not any(isinstance(s, Do) for s in rule.steps):
        found.append("The rule has to do something.")
    for t in rule.triggers:
        if isinstance(t, WhenPerson):
            person = known(t.person_id)
            if person and person.kind != "person":
                found.append(f"{person.name} is not a person.")
        elif isinstance(t, WhenDevice):
            state_exists(t.device_id, t.becomes)
        elif isinstance(t, WhenNumber):
            has_number(t)
    for c in rule.conditions:
        if isinstance(c, IfDevice):
            state_exists(c.device_id, c.is_)
        elif isinstance(c, IfNumber):
            has_number(c)
    for step in rule.steps:
        for action in step.actions if isinstance(step, Do) else ():
            if device := known(action.device_id):
                verdict = check(device, action, unattended=True)
                if verdict.level == "refuse":
                    found.append(verdict.reason)
                elif verdict.level == "ask":
                    found.append(f"'{describe(device, action)}' needs your OK every time because {verdict.reason}, "
                                 "so it can't be in a rule that runs by itself.")
    return found


def _limits(part: WhenNumber | IfNumber) -> dict[str, float]:
    return {k: v for k, v in (("above", part.above), ("below", part.below)) if v is not None}


def to_home_assistant(rule: Rule, devices: dict[str, Device]) -> dict[str, Any]:
    """The rule as a Home Assistant automation. Call `problems` first."""
    blips = ["unavailable", "unknown"]  # a device dropping off the network must not start a rule
    triggers: list[dict[str, Any]] = []
    for t in rule.triggers:
        match t:
            case AtTime():
                triggers.append({"trigger": "time", "at": f"{t.at}:00"})
            case AtSun():
                sun: dict[str, Any] = {"trigger": "sun", "event": t.event}
                if t.offset_minutes:
                    hours, minutes = divmod(abs(t.offset_minutes), 60)
                    sun["offset"] = f"{'-' if t.offset_minutes < 0 else ''}{hours:02}:{minutes:02}:00"
                triggers.append(sun)
            case WhenPerson():
                move = {"to": "home", "not_from": blips} if t.event == "arrives" else {"from": "home", "not_to": blips}
                triggers.append({"trigger": "state", "entity_id": t.person_id, **move})
            case WhenDevice():
                state = {"trigger": "state", "entity_id": t.device_id, "to": t.becomes, "not_from": blips}
                if t.for_minutes:
                    whole = t.for_minutes == int(t.for_minutes)
                    state["for"] = {"minutes": int(t.for_minutes)} if whole else {"seconds": int(t.for_minutes * 60)}
                triggers.append(state)
            case WhenNumber():
                triggers.append({"trigger": "numeric_state", "entity_id": t.device_id, **_limits(t)})
    conditions: list[dict[str, Any]] = []
    for c in rule.conditions:
        match c:
            case IfDaylight():
                conditions.append({"condition": "state", "entity_id": "sun.sun",
                                   "state": "below_horizon" if c.is_ == "dark" else "above_horizon"})
            case IfTime():
                conditions.append({"condition": "time", "after": f"{c.after}:00", "before": f"{c.before}:00"})
            case IfDays():
                conditions.append({"condition": "time", "weekday": list(c.days)})
            case IfDevice():
                conditions.append({"condition": "state", "entity_id": c.device_id, "state": c.is_})
            case IfNumber():
                conditions.append({"condition": "numeric_state", "entity_id": c.device_id, **_limits(c)})
    steps: list[dict[str, Any]] = []
    for step in rule.steps:
        if isinstance(step, Wait):
            steps.append({"delay": {"seconds": step.seconds}})
            continue
        for action in step.actions:
            domain, service, data = to_service(devices[action.device_id], action)
            steps.append({"action": f"{domain}.{service}", "target": {"entity_id": action.device_id}, "data": data,
                          "continue_on_error": True})
    return {
        "alias": rule.name,
        "description": ". ".join(describe_rule(rule, devices)) + ".",
        "mode": "restart" if any(isinstance(s, Wait) for s in rule.steps) else "single",
        "triggers": triggers,
        "conditions": conditions,
        "actions": steps,
    }
