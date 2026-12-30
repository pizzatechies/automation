"""Every command Boma knows, and which of them need a person's OK.

This is an allow-list: a command that isn't in COMMANDS cannot run, whoever asks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .house import Device


class Action(BaseModel):
    """One command for one device. Only fill in the settings the command needs."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    device_id: str = Field(description="Exact id from look_at_house, for example light.hall")
    command: str = Field(description="One of the commands listed for that device")
    brightness_percent: float | None = Field(None, description="Lights: 0 to 100")
    color: str | None = Field(None, description="Lights: a CSS colour name such as teal, or #rrggbb")
    warmth_kelvin: float | None = Field(None, description="Lights: 2000 is warm, 6500 is cool daylight")
    temperature: float | None = Field(None, description="Heating, cooling and water heaters: target temperature")
    mode: str | None = Field(None, description="Heating and cooling: one of the device's modes")
    volume_percent: float | None = Field(None, description="Speakers and TVs: 0 to 100")
    position_percent: float | None = Field(None, description="Curtains, blinds, doors: 0 closed, 100 open")
    speed_percent: float | None = Field(None, description="Fans: 0 to 100")
    humidity_percent: float | None = Field(None, description="Humidifiers: 0 to 100")
    choice: str | None = Field(None, description="Choice lists: one of the device's options. TVs and speakers: one of its "
                                                 "sources")
    value: float | None = Field(None, description="Number settings: the new value")
    button: str | None = Field(None, description="Remotes: the name of the button")

    def settings(self) -> dict[str, Any]:
        return self.model_dump(exclude={"device_id", "command"}, exclude_none=True)


@dataclass(frozen=True)
class Verdict:
    level: Literal["allow", "ask", "refuse"]
    reason: str = ""


@dataclass(frozen=True)
class Command:
    service: str
    words: str
    optional: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    result: tuple[str, ...] = ()  # states that prove it worked; "!off" means anything but off
    asks: str = ""  # why this always needs a person's OK


_LIGHT = ("brightness_percent", "color", "warmth_kelvin")
_ON = Command("turn_on", "Turn on", result=("on",))
_OFF = Command("turn_off", "Turn off", result=("off",))
_HEATS = "it can start heating"
_CHOOSE = Command("select_option", "Set", required=("choice",), asks="Boma can't tell what this setting does")
_SET_VALUE = Command("set_value", "Set", required=("value",), asks="Boma can't tell what this setting does")
_PRESS = Command("press", "Press", asks="Boma can't tell what the button does")

COMMANDS: dict[str, dict[str, Command]] = {
    "light": {"turn_on": Command("turn_on", "Turn on", optional=_LIGHT, result=("on",)), "turn_off": _OFF},
    "switch": {"turn_on": _ON, "turn_off": _OFF},
    "input_boolean": {"turn_on": _ON, "turn_off": _OFF},
    "fan": {"turn_on": Command("turn_on", "Turn on", optional=("speed_percent",), result=("on",)), "turn_off": _OFF},
    "humidifier": {
        "turn_on": _ON,
        "turn_off": _OFF,
        "set_humidity": Command("set_humidity", "Set", required=("humidity_percent",)),
    },
    "cover": {
        "open": Command("open_cover", "Open", result=("open", "opening")),
        "close": Command("close_cover", "Close", result=("closed", "closing")),
        "stop": Command("stop_cover", "Stop"),
        "set_position": Command("set_cover_position", "Move", required=("position_percent",)),
    },
    "valve": {
        "open": Command("open_valve", "Open", result=("open", "opening"), asks="it lets water or gas through"),
        "close": Command("close_valve", "Close", result=("closed", "closing")),
    },
    "lock": {
        "lock": Command("lock", "Lock", result=("locked", "locking")),
        "unlock": Command("unlock", "Unlock", result=("unlocked", "unlocking"), asks="it unlocks a door"),
    },
    "climate": {
        "turn_on": Command("turn_on", "Turn on", result=("!off",), asks=_HEATS),
        "turn_off": _OFF,
        "set_temperature": Command("set_temperature", "Set", optional=("mode",), required=("temperature",)),
        "set_mode": Command("set_hvac_mode", "Switch", required=("mode",)),
    },
    "water_heater": {
        "turn_on": Command("turn_on", "Turn on", result=("!off",), asks=_HEATS),
        "turn_off": _OFF,
        "set_temperature": Command("set_temperature", "Set", required=("temperature",), asks=_HEATS),
    },
    "media_player": {
        "turn_on": Command("turn_on", "Turn on", result=("!off",)),
        "turn_off": Command("turn_off", "Turn off", result=("off", "standby")),
        "play": Command("media_play", "Play", result=("playing", "buffering")),
        "pause": Command("media_pause", "Pause", result=("paused",)),
        "stop": Command("media_stop", "Stop"),
        "next": Command("media_next_track", "Skip to the next track on"),
        "previous": Command("media_previous_track", "Go back a track on"),
        "set_volume": Command("volume_set", "Set", required=("volume_percent",)),
        "choose_source": Command("select_source", "Switch", required=("choice",)),
    },
    "vacuum": {
        "start": Command("start", "Start", result=("cleaning",)),
        "pause": Command("pause", "Pause", result=("paused", "idle")),
        "return_to_base": Command("return_to_base", "Send home", result=("returning", "docked")),
    },
    "lawn_mower": {
        "start": Command("start_mowing", "Start", result=("mowing",), asks="it has moving blades"),
        "pause": Command("pause", "Pause", result=("paused",)),
        "dock": Command("dock", "Send home", result=("docked", "returning")),
    },
    "siren": {"turn_on": Command("turn_on", "Sound", result=("on",), asks="it is loud"), "turn_off": _OFF},
    "alarm_control_panel": {
        "arm_home": Command("alarm_arm_home", "Arm for staying in:", result=("armed_home", "arming")),
        "arm_away": Command("alarm_arm_away", "Arm for going out:", result=("armed_away", "arming")),
        "disarm": Command("alarm_disarm", "Disarm", result=("disarmed",), asks="it turns off your alarm"),
    },
    "scene": {"activate": Command("turn_on", "Activate scene", asks="a scene can change anything")},
    "script": {"run": Command("turn_on", "Run script", asks="a script can do anything")},
    "button": {"press": _PRESS},
    "input_button": {"press": _PRESS},
    "select": {"choose": _CHOOSE},
    "input_select": {"choose": _CHOOSE},
    "number": {"set_value": _SET_VALUE},
    "input_number": {"set_value": _SET_VALUE},
    "remote": {
        "turn_on": _ON,
        "turn_off": _OFF,
        "send": Command("send_command", "Press", required=("button",), asks="Boma can't tell what the button does"),
    },
}

# English first, then the Swahili and Kenyan-English names people really give their plugs.
HEAT_WORDS = (
    "heat|heater|heating|oven|stove|cooker|cooktop|hob|hotplate|hot plate|kettle|iron|toaster|grill|fryer|airfryer|"
    "boiler|geyser|furnace|fireplace|radiator|sauna|immersion|hair dryer|hairdryer|straightener|electric blanket|"
    "shower|microwave|jiko|birika|pasi|tanuri|tanuru"
)
ENTRY_WORDS = "door|garage|gate|lock|entrance|mlango|geti|lango|kufuli|gereji"
KEEP_ON_WORDS = (
    "fridge|refrigerator|freezer|friji|jokofu|router|modem|wifi|wi fi|network|server|nas|boma|home assistant|"
    "raspberry|medical|oxygen|cpap|ventilator|dialysis|nebuliser|nebulizer|alarm|aquarium|incubator|cctv|camera"
)
LIGHT_WORDS = "light|lamp|bulb|taa"
WINDOW_COVERINGS = {"blind", "curtain", "shade", "shutter", "awning"}
COOL_MODES = {"off", "cool", "dry", "fan_only"}

# The colour names Home Assistant understands.
COLOR_NAMES = frozenset("""
    aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood
    cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod
    darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon
    darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray
    dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green
    greenyellow grey honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon
    lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon
    lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen
    magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue
    mediumspringgreen mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy
    navyblue oldlace olive olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred
    papayawhip peachpuff peru pink plum powderblue purple red rosybrown royalblue saddlebrown salmon sandybrown
    seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal
    thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen
""".split())


def _mentions(device: Device, words: str) -> bool:
    text = re.sub(r"[\W_]+", " ", f"{device.name} {device.id.partition('.')[2]}".lower())
    return re.search(rf"\b(?:{words})s?\b", text) is not None


def _risk(device: Device, action: Action, command: Command, unattended: bool) -> str:
    """Why this needs a person's OK, or an empty string."""
    kind, name = device.kind, action.command
    if command.asks:
        return command.asks
    if kind == "climate":
        if name == "set_mode" and action.mode not in COOL_MODES:
            return _HEATS
        if name == "set_temperature":
            mode = action.mode or ("" if unattended else device.state)
            return "" if mode in COOL_MODES - {"off"} else _HEATS
    if kind == "cover" and (name == "open" or (name == "set_position" and action.position_percent)):
        if device.device_class not in WINDOW_COVERINGS or _mentions(device, ENTRY_WORDS):
            return "it opens a way into your home"
    if name == "turn_on":
        if _mentions(device, "heat|heater" if kind == "light" else HEAT_WORDS):
            return "it gets hot"
        if kind != "light" and _mentions(device, ENTRY_WORDS) and not _mentions(device, LIGHT_WORDS):
            return "it may open a way into your home"
    if name == "turn_off" and kind != "light" and _mentions(device, KEEP_ON_WORDS):
        return "it usually has to stay on"
    return ""


_PERCENTS = {
    "brightness_percent": "Brightness",
    "volume_percent": "Volume",
    "position_percent": "Position",
    "speed_percent": "Speed",
    "humidity_percent": "Humidity",
}
_ABILITIES = {
    "brightness_percent": ("brightness", "can't be dimmed"),
    "color": ("colour", "can't change colour"),
    "warmth_kelvin": ("warmth", "can't change how warm its white is"),
    "speed_percent": ("speed", "has no speed setting"),
}


def _impossible(device: Device, action: Action, command: Command) -> str:
    settings = action.settings()
    for name in command.required:
        if name not in settings:
            return f"{device.name} needs a {name.partition('_')[0]} for that."
    for name, value in settings.items():
        if name not in command.optional + command.required:
            return f"{name.replace('_', ' ').capitalize()} doesn't apply to '{action.command}' on {device.name}."
        ability, sorry = _ABILITIES.get(name, ("", ""))
        if ability and ability not in device.details.get("can", [ability]):
            return f"{device.name} {sorry}."
        if name in _PERCENTS and not 0 <= value <= 100:
            return f"{_PERCENTS[name]} has to be 0 to 100."
    if action.color and action.color.lower() not in COLOR_NAMES and not re.fullmatch(r"#[0-9a-fA-F]{6}", action.color):
        return "That colour isn't one Boma knows. Use a simple colour name or #rrggbb."
    if action.warmth_kelvin is not None and not 1500 <= action.warmth_kelvin <= 9000:
        return "Warmth has to be 1500 to 9000 kelvin."
    if action.temperature is not None:
        low, high = device.details.get("min_temperature", 5), device.details.get("max_temperature", 75)
        if not low <= action.temperature <= high:
            return f"{device.name} only takes {low:g} to {high:g} degrees."
    modes = device.details.get("modes")
    if action.mode and modes and action.mode not in modes:
        return f"{device.name} has no '{action.mode}' mode. It has: {', '.join(modes)}."
    if action.mode and not re.fullmatch(r"[a-z0-9_]{1,40}", action.mode):
        return f"{device.name} doesn't have that mode."
    if action.choice is not None:
        choices = device.details.get("sources" if device.kind == "media_player" else "options") or []
        if not choices:
            return f"{device.name} has nothing to choose from right now."
        if action.choice not in choices:
            return f"{device.name} has no '{action.choice}'. It has: {', '.join(choices[:30])}."
    if action.value is not None:
        low, high = device.details.get("min"), device.details.get("max")
        if low is None or high is None or not low <= action.value <= high:
            return (f"{device.name} doesn't say which numbers it takes." if low is None or high is None
                    else f"{device.name} only takes {low:g} to {high:g}.")
    if action.button is not None and not re.fullmatch(r"[A-Za-z0-9_ .+:/-]{1,60}", action.button):
        return f"{device.name} doesn't have that button."
    return ""


def check(device: Device, action: Action, *, unattended: bool = False) -> Verdict:
    """Decide whether an action runs, waits for a person, or can't happen.

    `unattended` is for saved rules: the device's state right now says nothing about
    its state when the rule runs, so nothing is allowed on the strength of it.
    """
    commands = COMMANDS.get(device.kind)
    if commands is None:
        return Verdict("refuse", f"Boma can see {device.name} but can't control it.")
    command = commands.get(action.command)
    if command is None:
        return Verdict("refuse", f"Boma can't '{action.command}' {device.name}. It can: {', '.join(commands)}.")
    if device.offline and not unattended:
        return Verdict("refuse", f"{device.name} is offline.")
    if problem := _impossible(device, action, command):
        return Verdict("refuse", problem)
    if reason := _risk(device, action, command, unattended):
        return Verdict("ask", reason)
    return Verdict("allow")


def to_service(device: Device, action: Action) -> tuple[str, str, dict[str, Any]]:
    """The exact Home Assistant service call for an action that `check` accepted."""
    data: dict[str, Any] = {}
    if action.brightness_percent is not None:
        data["brightness_pct"] = action.brightness_percent
    if action.color:
        if action.color.startswith("#"):
            data["rgb_color"] = [int(action.color[i : i + 2], 16) for i in (1, 3, 5)]
        else:
            data["color_name"] = action.color.lower()
    if action.warmth_kelvin is not None:
        data["color_temp_kelvin"] = int(action.warmth_kelvin)
    if action.temperature is not None:
        data["temperature"] = action.temperature
    if action.mode:
        data["hvac_mode"] = action.mode
    if action.volume_percent is not None:
        data["volume_level"] = action.volume_percent / 100
    if action.position_percent is not None:
        data["position"] = int(action.position_percent)
    if action.speed_percent is not None:
        data["percentage"] = int(action.speed_percent)
    if action.humidity_percent is not None:
        data["humidity"] = int(action.humidity_percent)
    if action.choice is not None:
        data["source" if device.kind == "media_player" else "option"] = action.choice
    if action.value is not None:
        data["value"] = action.value
    if action.button is not None:
        data["command"] = [action.button]
    return device.kind, COMMANDS[device.kind][action.command].service, data


def label(device: Device) -> str:
    """The device's name, with its room when the name alone doesn't say it."""
    if not device.room or device.room.lower() in device.name.lower():
        return device.name
    return f"{device.name} ({device.room})"


def describe(device: Device, action: Action) -> str:
    """Plain words for exactly what will happen. Shown on approval cards, so never written by the AI."""
    words, name = COMMANDS[device.kind][action.command].words, label(device)
    if action.command == "set_mode":
        return f"{words} {name} to {action.mode}"
    if action.command == "return_to_base" or action.command == "dock":
        return f"Send {name} home"
    if action.choice is not None:
        return f"{words} {name} to {action.choice.replace('_', ' ')}"
    if action.value is not None:
        return f"{words} {name} to {action.value:g} {device.details.get('unit') or ''}".strip()
    if action.button is not None:
        return f"{words} {action.button.replace('_', ' ')} on {name}"
    amounts = []
    if action.temperature is not None:
        amounts.append(f"{action.temperature:g}°")
    if action.position_percent is not None:
        amounts.append(f"{action.position_percent:g}% open")
    if action.volume_percent is not None:
        amounts.append(f"{action.volume_percent:g}% volume")
    if action.humidity_percent is not None:
        amounts.append(f"{action.humidity_percent:g}% humidity")
    if amounts:
        mode = f", {action.mode} mode" if action.mode else ""
        return f"{words} {name} to {amounts[0]}{mode}"
    extras = []
    if action.brightness_percent is not None:
        extras.append(f"{action.brightness_percent:g}% brightness")
    if action.color:
        extras.append(action.color)
    if action.warmth_kelvin is not None:
        extras.append(f"{action.warmth_kelvin:g}K white")
    if action.speed_percent is not None:
        extras.append(f"{action.speed_percent:g}% speed")
    return ", ".join([f"{words} {name}", *extras])


def confirmed(device: Device, action: Action) -> bool | None:
    """Does the device now report what was asked? None when it has no way to tell us."""
    command = COMMANDS[device.kind][action.command]
    if device.state in ("unavailable", "unknown"):
        return False if command.result else None
    checks: list[bool] = []
    if command.result == ("!off",):
        checks.append(device.state != "off")
    elif command.result:
        checks.append(device.state in command.result)
    if action.command == "set_mode":
        checks.append(device.state == action.mode)
    for name in ("brightness_percent", "volume_percent", "humidity_percent", "temperature"):
        wanted, reported = getattr(action, name), device.details.get(name)
        if wanted is not None and isinstance(reported, (int, float)):
            checks.append(abs(reported - wanted) <= (0.6 if name == "temperature" else 2))
    if action.choice is not None and (now := device.details.get("source") if device.kind == "media_player" else device.state):
        checks.append(now == action.choice)
    if action.value is not None:
        try:
            checks.append(abs(float(device.state) - action.value) <= (device.details.get("step") or 0.01))
        except ValueError:
            checks.append(False)
    return all(checks) if checks else None


_BUTTONS = {  # the one obvious thing to do next, by kind: (states, command) pairs, then the command otherwise
    "cover": ((("closed", "closing"), "open"), "close"),
    "valve": ((("closed", "closing"), "open"), "close"),
    "lock": ((("locked", "locking"), "unlock"), "lock"),
    "vacuum": ((("cleaning",), "return_to_base"), "start"),
    "lawn_mower": ((("mowing",), "dock"), "start"),
    "scene": (((), ""), "activate"),
    "script": (((), ""), "run"),
    "button": (((), ""), "press"),
    "input_button": (((), ""), "press"),
}


def next_step(device: Device) -> dict[str, str] | None:
    """The single button the House tab shows for a device."""
    commands = COMMANDS.get(device.kind, {})
    if device.offline or not commands:
        return None
    if device.kind in _BUTTONS:
        (states, first), otherwise = _BUTTONS[device.kind]
        command = first if device.state in states else otherwise
    elif "turn_on" in commands:
        command = "turn_on" if device.state in ("off", "standby", "unknown") else "turn_off"
    else:
        return None
    return {"command": command, "words": commands[command].words}
