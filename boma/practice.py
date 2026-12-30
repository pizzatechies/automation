"""A simulated house, so everything can be tried without touching a real device."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from .catalog import Action
from .connect import PracticeConnector
from .house import Device, HouseError, NewDevice, SavedRule
from .rules import (AtSun, AtTime, Condition, Do, IfDaylight, IfDays, IfDevice, IfNumber, IfTime, Rule, Trigger,
                    WhenDevice, WhenNumber, WhenPerson, describe_rule)

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _d(id: str, name: str, room: str | None, floor: str | None, state: str, device_class: str | None = None,
       **details: Any) -> Device:
    return Device(id, name, id.partition(".")[0], state, room, floor, device_class, details)


def _furniture() -> list[Device]:
    down, up, out = "Downstairs", "Upstairs", "Outside"
    dim = {"can": ["brightness"], "brightness_percent": 100}
    colour = {"can": ["brightness", "colour", "warmth"], "brightness_percent": 80}
    return [
        _d("person.amina", "Amina", None, None, "not_home"),
        _d("sun.sun", "Sun", None, None, "above_horizon"),
        _d("light.hall", "Hall light", "Hall", down, "off", **dim),
        _d("lock.front_door", "Front door", "Hall", down, "locked"),
        _d("binary_sensor.hall_motion", "Hall motion", "Hall", down, "off", "motion"),
        _d("light.lounge", "Lounge lamp", "Lounge", down, "on", **colour),
        _d("media_player.tv", "TV", "Lounge", down, "playing", volume_percent=30, source="Live TV",
           sources=["Live TV", "HDMI 1", "YouTube", "Netflix"]),
        _d("cover.lounge_curtains", "Lounge curtains", "Lounge", down, "open", "curtain", position_percent=100),
        _d("climate.lounge", "Lounge heater", "Lounge", down, "off", temperature=20, current_temperature=21,
           min_temperature=7, max_temperature=30, modes=["off", "heat", "cool"]),
        _d("sensor.lounge_temperature", "Lounge temperature", "Lounge", down, "21.5", "temperature", unit="°C"),
        _d("light.kitchen", "Kitchen light", "Kitchen", down, "on", **dim),
        _d("switch.oven", "Oven", "Kitchen", down, "off"),
        _d("switch.fridge", "Fridge", "Kitchen", down, "on"),
        _d("select.washing_machine", "Washing machine program", "Kitchen", down, "Cotton 40",
           options=["Cotton 40", "Cotton 60", "Quick wash", "Wool", "Rinse and spin"]),
        _d("light.bedroom", "Bedroom light", "Bedroom", up, "on", **colour),
        _d("fan.bedroom", "Bedroom fan", "Bedroom", up, "off", can=["speed"], speed_percent=50),
        _d("light.study", "Study light", "Study", up, "unavailable", **dim),
        _d("vacuum.robot", "Robot vacuum", "Landing", up, "docked"),
        _d("cover.garage_door", "Garage door", "Garage", out, "closed", "garage", position_percent=0),
        _d("light.garden", "Garden lights", "Garden", out, "off", can=[]),
    ]


_FOUND = {
    "found_lamp": (NewDevice("found_lamp", "Bedside lamp", "Bluetooth bulb", "Bluetooth"),
                   _d("light.bedside", "Bedside lamp", "Bedroom", "Upstairs", "off", can=["brightness"])),
    "found_lock": (NewDevice("found_lock", "Back door lock", "Bluetooth lock", "Bluetooth"),
                   _d("lock.back_door", "Back door", "Kitchen", "Downstairs", "locked")),
    "found_speaker": (NewDevice("found_speaker", "Kitchen speaker", "Network speaker", "your network"),
                      _d("media_player.kitchen", "Kitchen speaker", "Kitchen", "Downstairs", "idle", volume_percent=25)),
}

PRETEND = {  # what a person may pretend happened, and the choices for each
    "person": ("home", "not_home"),
    "sun": ("above_horizon", "below_horizon"),
    "binary_sensor": ("on", "off"),
}


@dataclass
class _Rule:
    rule: Rule
    enabled: bool = True
    last_ran: str | None = None
    running: asyncio.Task[None] | None = None


class PracticeHouse:
    name = "Practice house"
    practice = True

    def __init__(self) -> None:
        self._devices = {d.id: d for d in _furniture()}
        self._rules: dict[str, _Rule] = {}
        self._found = dict(_FOUND)
        self._tasks: set[asyncio.Task[None]] = set()
        self._ticker: asyncio.Task[None] | None = None
        self.connector = PracticeConnector(self)

    def start(self) -> None:
        """Let clock-based rules run by themselves."""
        self._ticker = asyncio.create_task(self._clock())

    async def _clock(self) -> None:
        last = datetime.now().replace(second=0, microsecond=0)
        while True:
            await asyncio.sleep(5)
            now = datetime.now().replace(second=0, microsecond=0)
            if now != last:
                last = now
                self.tick(now)

    async def close(self) -> None:
        for task in [*self._tasks, *([self._ticker] if self._ticker else [])]:
            task.cancel()

    # --- devices ------------------------------------------------------

    async def devices(self) -> list[Device]:
        return list(self._devices.values())

    async def perform(self, device: Device, action: Action) -> None:
        current = self._devices.get(device.id)
        if current is None:
            raise HouseError(f"{device.name} is no longer in the house.")
        if current.offline:
            raise HouseError(f"{device.name} is offline.")
        states = {
            "turn_on": {"climate": "heat", "media_player": "idle"}.get(device.kind, "on"),
            "turn_off": "off", "open": "open", "close": "closed", "lock": "locked", "unlock": "unlocked",
            "play": "playing", "pause": "paused", "start": "cleaning", "return_to_base": "docked",
            "stop": "idle" if device.kind == "media_player" else current.state,
        }
        state = states.get(action.command, current.state)
        details = current.details | {k: v for k, v in action.settings().items() if k in current.details}
        if action.mode:
            state = action.mode
        if action.choice is not None and device.kind == "media_player":
            details["source"] = action.choice
        elif action.choice is not None:
            state = action.choice
        if action.value is not None:
            state = f"{action.value:g}"
        if device.kind == "cover":
            position = {"open": 100, "close": 0}.get(action.command, action.position_percent)
            if position is not None:
                details["position_percent"] = position
                state = "open" if position else "closed"
        self._change(replace(current, state=state, details=details))

    def pretend(self, device_id: str, state: str) -> None:
        """Make something happen in the practice house, such as a person coming home."""
        if device_id not in self._devices:
            raise HouseError("There is nothing like that in the practice house.")
        self._change(replace(self._devices[device_id], state=state))

    def bring_in(self, device: Device) -> None:
        """A pretend system was connected, and this came with it."""
        self._devices[device.id] = device

    def take_out(self, device_id: str) -> None:
        self._devices.pop(device_id, None)

    def _change(self, after: Device) -> None:
        before = self._devices[after.id]
        self._devices[after.id] = after
        if before.state != after.state:
            self._start_rules(lambda t: self._triggered(t, before, after))

    # --- rules --------------------------------------------------------

    def _rule(self, rule_id: str) -> _Rule:
        if rule_id not in self._rules:
            raise HouseError("That rule no longer exists.")
        return self._rules[rule_id]

    async def rules(self) -> list[SavedRule]:
        return [SavedRule(i, r.rule.name, describe_rule(r.rule, self._devices), r.enabled, r.last_ran)
                for i, r in self._rules.items()]

    async def save_rule(self, rule_id: str, rule: Rule) -> None:
        if old := self._rules.get(rule_id):
            self._stop(old)
        self._rules[rule_id] = _Rule(rule)

    async def set_rule_enabled(self, rule_id: str, enabled: bool) -> None:
        saved = self._rule(rule_id)
        saved.enabled = enabled
        if not enabled:
            self._stop(saved)

    async def run_rule(self, rule_id: str) -> None:
        self._run(self._rule(rule_id))

    async def delete_rule(self, rule_id: str) -> None:
        self._stop(self._rule(rule_id))
        del self._rules[rule_id]

    @staticmethod
    def _stop(saved: _Rule) -> None:
        if saved.running:
            saved.running.cancel()

    def tick(self, now: datetime) -> None:
        """One minute of the clock has passed."""
        self._start_rules(lambda t: isinstance(t, AtTime) and t.at == f"{now:%H:%M}", now)

    def _start_rules(self, started: Any, now: datetime | None = None) -> None:
        for saved in list(self._rules.values()):
            if not saved.enabled:
                continue
            for trigger in saved.rule.triggers:
                if not started(trigger):
                    continue
                if isinstance(trigger, WhenDevice) and trigger.for_minutes:
                    self._spawn(self._later(saved, trigger))
                elif self._allowed(saved.rule, now or datetime.now()):
                    self._run(saved)
                    break

    async def _later(self, saved: _Rule, trigger: WhenDevice) -> None:
        since = self._devices[trigger.device_id]
        await asyncio.sleep((trigger.for_minutes or 0) * 60)
        unchanged = self._devices.get(trigger.device_id) is since
        if unchanged and saved.enabled and saved in self._rules.values() and self._allowed(saved.rule, datetime.now()):
            self._run(saved)

    @staticmethod
    def _triggered(t: Trigger, before: Device, after: Device) -> bool:
        if before.offline or after.offline:
            return False
        match t:
            case WhenPerson():
                was, now = before.state == "home", after.state == "home"
                return t.person_id == after.id and was != now and now == (t.event == "arrives")
            case WhenDevice():
                return t.device_id == after.id and after.state == t.becomes
            case WhenNumber():
                return t.device_id == after.id and _within(t, after.state) and not _within(t, before.state)
            case AtSun():
                return after.id == "sun.sun" and after.state == {
                    "sunset": "below_horizon", "sunrise": "above_horizon"}[t.event]
        return False

    def _allowed(self, rule: Rule, now: datetime) -> bool:
        return all(self._true(c, now) for c in rule.conditions)

    def _true(self, c: Condition, now: datetime) -> bool:
        match c:
            case IfDaylight():
                return (self._devices["sun.sun"].state == "below_horizon") == (c.is_ == "dark")
            case IfTime():
                clock = f"{now:%H:%M}"
                if c.after <= c.before:
                    return c.after <= clock < c.before
                return clock >= c.after or clock < c.before
            case IfDays():
                return DAYS[now.weekday()] in c.days
            case IfDevice():
                return c.device_id in self._devices and self._devices[c.device_id].state == c.is_
            case IfNumber():
                return c.device_id in self._devices and _within(c, self._devices[c.device_id].state)
        return False

    def _run(self, saved: _Rule) -> None:
        self._stop(saved)
        saved.last_ran = datetime.now().astimezone().isoformat()
        saved.running = self._spawn(self._steps(saved.rule))

    async def _steps(self, rule: Rule) -> None:
        for step in rule.steps:
            if isinstance(step, Do):
                for action in step.actions:
                    device = self._devices.get(action.device_id)
                    if device and not device.offline:
                        await self.perform(device, action)
            else:
                await asyncio.sleep(step.seconds)

    def _spawn(self, work: Any) -> asyncio.Task[None]:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    # --- new devices --------------------------------------------------

    async def new_devices(self) -> list[NewDevice]:
        return [new for new, _ in self._found.values()]

    async def add_device(self, new_device_id: str) -> str:
        if new_device_id not in self._found:
            raise HouseError("That device is no longer nearby.")
        _, device = self._found.pop(new_device_id)
        self._devices[device.id] = device
        return device.name


def _within(part: WhenNumber | IfNumber, state: str) -> bool:
    try:
        value = float(state)
    except ValueError:
        return False
    return (part.above is None or value > part.above) and (part.below is None or value < part.below)
