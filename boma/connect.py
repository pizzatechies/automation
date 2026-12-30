"""Connecting smart home systems, one step at a time, on Boma's own page.

Home Assistant knows how to set up each system and describes every step of it. This turns those steps into plain
questions the page can draw, and turns the answers back into what Home Assistant expects.

Answers can hold passwords and codes. They go straight to Home Assistant: never into the log, the database or a message
to Claude.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import segno

from .house import Device, HouseError, NoLongerThere

if TYPE_CHECKING:
    from .home_assistant import HomeAssistantHouse
    from .practice import PracticeHouse

LIST = Path(__file__).parent / "systems.json"
SHOWN = 30
PATIENCE = 20  # seconds the page waits for one answer before it starts asking "ready yet?"
CLOSED = "That set-up was closed. Please start it again."


# --- which systems there are -------------------------------------------


@dataclass(frozen=True)
class System:
    id: str
    name: str
    maker: str  # empty when the name already says it
    via: str  # the Home Assistant integration that does the work
    here: bool  # False when it can only be set up by editing a file on the Home Assistant computer


STANDARDS = {"matter": ("matter", "Matter"), "zigbee": ("zha", "Zigbee"), "zwave": ("zwave_js", "Z-Wave"),
             "homekit": ("homekit_controller", "Apple Home")}
PLAIN_NAMES = {
    "homekit_controller": "Apple Home devices", "homekit": "Show my home in Apple Home", "zha": "Zigbee",
    "zwave_js": "Z-Wave", "tuya": "Tuya and Smart Life", "alexa_devices": "Amazon Echo", "tplink": "TP-Link Tapo and Kasa",
    "xiaomi_miio": "Xiaomi Home (Mi Home)",
}
ALSO_CALLED = {
    "tuya": "smart life smartlife", "tplink": "tapo kasa", "cast": "google home chromecast nest mini speaker",
    "nest": "google home thermostat doorbell", "alexa_devices": "alexa echo", "homekit_controller": "homekit siri apple",
    "homekit": "homekit bridge siri", "xiaomi_miio": "mi home mijia", "matter": "thread", "esphome": "esp32 esp8266",
    "mqtt": "zigbee2mqtt", "smartthings": "samsung", "webostv": "lg tv", "samsungtv": "samsung tv",
    "androidtv_remote": "google tv sony tcl hisense",
}
POPULAR = ["hue", "tuya", "tplink", "matter", "zha", "zwave_js", "homekit_controller", "alexa_devices", "cast", "smartthings",
           "shelly", "sonos", "samsungtv", "webostv", "androidtv_remote", "tradfri", "xiaomi_miio", "switchbot", "ring",
           "reolink", "nest", "roborock", "broadlink", "esphome", "mqtt"]
BY_STANDARD = ["matter", "zha", "zwave_js", "homekit_controller"]
UNKNOWN = ("No system goes by that name. Look on the device or its box. If it has the Matter, Zigbee, Z-Wave or Apple Home "
           "mark, choose that and it will connect whoever made it.")
NOTES = [  # (what someone may look for, what they should know, what to show with it)
    ("google home", "Boma can’t open the list of devices in Google Home, so connect each brand here instead. Speakers and "
     "Chromecasts connect with Google Cast, and Nest thermostats, cameras and doorbells with Google Nest.", ["cast", "nest"]),
    ("alexa", "Boma can use Echo speakers, but not the other devices you linked to Alexa. Connect each of those brands here.",
     ["alexa_devices"]),
    ("apple home|homekit|siri", "A device can be paired with only one home this way. Remove it from Apple’s Home app first. If "
     "it is a Matter device, you can share it from Apple’s Home app and use the new code under Matter instead.",
     ["homekit_controller", "matter"]),
    ("sonoff|ewelink", "Sonoff’s Zigbee and Matter devices connect with Zigbee or Matter. Its older Wi-Fi switches need "
     "SonoffLAN, a free community add-on for Home Assistant.", ["zha", "matter"]),
    ("meross", "Meross devices with the Matter or Apple Home mark connect that way. Older ones need Meross LAN, a free "
     "community add-on for Home Assistant.", ["matter", "homekit_controller"]),
    ("wyze", "Wyze has no official way for other apps to connect. Its Matter devices connect with Matter. Others need a "
     "community add-on for Home Assistant.", ["matter"]),
    ("ikea|dirigera", "IKEA’s Dirigera hub connects with Matter. Get a code for it from the IKEA Home smart app.", ["matter", "tradfri"]),
]
SKIP_KINDS = {"helper", "system", "entity"}
BUILT_IN = {"sun", "backup", "go2rtc", "met", "radio_browser", "shopping_list", "google_translate", "hassio", "analytics",
            "bluetooth", "thread", "mobile_app", "usage_prediction"}


def list_systems(described: dict[str, Any], titles: dict[str, str]) -> list[System]:
    """Home Assistant's own list, flattened: every brand and system by the name people know it by."""
    flows: dict[str, bool] = {}
    rows: list[tuple[str, dict[str, Any], str]] = []
    marks: list[tuple[str, str, str]] = []
    for origin in (described.get("core") or {}, described.get("custom") or {}):
        for domain, about in (origin.get("integration") or {}).items():
            members = about.get("integrations")
            rows += [(d, a, about.get("name") or "") for d, a in members.items()] if members else [(domain, about, "")]
            marks += [(domain, about.get("name") or domain, mark) for mark in about.get("iot_standards") or []]
    for domain, about, _ in rows:
        flows[domain] = bool(about.get("config_flow"))
    found: dict[str, System] = {}
    for domain, about, maker in rows:
        if about.get("integration_type") in SKIP_KINDS or (about.get("iot_standards") and "config_flow" not in about):
            continue
        name = PLAIN_NAMES.get(domain) or about.get("name") or titles.get(domain) or domain.replace("_", " ").capitalize()
        via = about.get("supported_by") or domain
        if about.get("integration_type") == "virtual" and not about.get("supported_by"):
            continue  # listed below, once for each standard it follows
        found[domain] = System(domain, name, "" if maker.lower() in name.lower() else maker, via, flows.get(via, False))
    for domain, name, mark in marks:
        if mark in STANDARDS:
            via, label = STANDARDS[mark]
            found[f"{domain}+{mark}"] = System(f"{domain}+{mark}", f"{name} with {label}", "", via, True)
    return sorted(found.values(), key=lambda s: (s.name.lower(), s.id))


def simple(text: str) -> str:
    text = re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", text)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


# Left out when the whole phrase matches nothing, so that "tapo plugs" finds Tapo.
EVERYDAY = frozenset("""
    a an the my our some smart wifi wi fi bluetooth home house device devices system systems app brand hub bridge gateway
    light lights bulb bulbs lamp lamps strip strips plug plugs socket sockets outlet outlets switch switches dimmer sensor sensors
    camera cameras cam doorbell doorbells bell alarm lock locks door doors garage gate curtain curtains blind blinds shade shades
    thermostat thermostats heater heating boiler ac aircon air conditioner conditioning fan fans purifier humidifier
    vacuum vacuums robot cleaner mower tv tvs television televisions speaker speakers soundbar washing machine washer dryer
    dishwasher fridge freezer oven kettle appliance appliances kit starter indoor outdoor
""".split())


def search(systems: list[System], words: str, connected: set[str]) -> dict[str, Any]:
    """What to show for what someone typed: the best matches first, and anything they should know."""
    typed, by_id = simple(words), {s.id: s for s in systems}
    note, found = None, [by_id[i] for i in POPULAR if i in by_id]
    if typed:
        for wanted in (typed, " ".join(w for w in typed.split() if w not in EVERYDAY)):
            note, found = _matches(systems, by_id, wanted) if wanted else (None, [])
            if found:
                break
        else:
            note, found = UNKNOWN, [by_id[i] for i in BY_STANDARD if i in by_id]
    return {"note": note, "total": len(systems), "more": max(0, len(found) - SHOWN),
            "systems": [asdict(s) | {"connected": s.via in connected, "pairs": s.via in PAIRS and s.via in connected}
                        for s in found[:SHOWN]]}


def _matches(systems: list[System], by_id: dict[str, System], wanted: str) -> tuple[str | None, list[System]]:
    rank, scored = {domain: i for i, domain in enumerate(POPULAR)}, []
    for s in systems:
        name, rest = simple(s.name), f" {simple(f'{s.maker} {s.id}')} {ALSO_CALLED.get(s.id, '')}"
        score = (0 if name == wanted else 1 if name.startswith(wanted) else 2 if f" {wanted}" in f" {name}"
                 else 3 if f" {wanted}" in rest
                 else 4 if len(wanted) > 2 and wanted.replace(" ", "") in name.replace(" ", "") else None)
        if score is not None:
            scored.append((score, rank.get(s.id, 999), s.name.lower(), s.id))
    if any(score < 4 for score, *_ in scored):
        scored = [found for found in scored if found[0] < 4]  # "ring" is not "monitoring"
    found = [by_id[i] for *_, i in sorted(scored)]
    for pattern, words, show in NOTES:
        if re.search(rf"\b(?:{pattern})\b", wanted):
            first = [by_id[i] for i in show if i in by_id]
            return words, first + [s for s in found if s not in first]
    return None, found


def known_systems() -> list[System]:
    """The list that comes with Boma, for the practice house. A real house asks its own Home Assistant."""
    return [System(*row) for row in json.loads(LIST.read_text())]


# --- turning steps into questions ---------------------------------------


SAID_BETTER = {
    "no_devices_found": "Nothing was found. Check that the device is switched on, and near or on the same network as the "
                        "computer that runs Home Assistant. Then try again.",
    "not_implemented": "This one can’t be started by hand. Switch the device on, and when Home Assistant finds it, it shows up "
                       "under Found nearby on the House tab.",
}


class CantAsk(Exception):
    """Home Assistant wants something Boma's page has no way to ask for."""


class BadAnswer(Exception):
    """The message is shown beside the question."""


@dataclass
class Question:
    id: str  # "section.name" inside a section
    page: dict[str, Any] | None  # None for a value that is sent without asking
    convert: Callable[[Any], Any]
    required: bool


COUNTRIES = """
    AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD
    CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF
    GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN
    KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA
    NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI
    SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI
    VN VU WF WS YE YT ZA ZM ZW
""".split()
LANGUAGES = """
    af am ar az be bg bn bs ca cs cy da de el en en-GB eo es et eu fa fi fr ga gl gu he hi hr hu hy id is it ja ka kk km kn
    ko ky lb lo lt lv mk ml mn mr ms my nb ne nl nn pa pl ps pt pt-BR ro ru si sk sl so sq sr sv sw ta te th tr uk ur uz vi
    zh-Hans zh-Hant zu
""".split()
SECRET = re.compile(r"pass(word|wd|phrase)?$|secret|token|api_?key|private_key|access_key|psk$")
ADDRESSES = {"host", "ip", "ip_address", "hostname"}
ADDRESS_HELP = ("The device’s address on your home network, such as 192.168.1.20. Its own app or your Wi-Fi router’s page "
                "usually shows it.")
Shape = tuple[str, dict[str, Any], Callable[[Any], Any], Callable[[Any], Any]]  # kind, extras, to page, from page


def _same(value: Any) -> Any:
    return value


def _number(answer: Any) -> float:
    try:
        return float(str(answer).replace(",", "."))
    except ValueError:
        raise BadAnswer("This has to be a number.") from None


def _whole(answer: Any) -> int:
    number = _number(answer)
    if number != int(number):
        raise BadAnswer("This has to be a whole number.")
    return int(number)


def _duration(answer: Any) -> dict[str, int]:
    parts = str(answer).split(":")
    if not 2 <= len(parts) <= 3 or not all(p.strip().isdigit() for p in parts):
        raise BadAnswer("Write this as hours:minutes:seconds, such as 0:05:00.")
    hours, minutes, seconds = [int(p) for p in [*parts, "0"][:3]]
    return {"hours": hours, "minutes": minutes, "seconds": seconds}


def _clock(value: Any) -> str:
    if not isinstance(value, dict):
        return str(value)
    seconds = sum(int(value.get(k) or 0) * n for k, n in (("days", 86400), ("hours", 3600), ("minutes", 60), ("seconds", 1)))
    return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def _place(answer: Any) -> dict[str, float]:
    parts = re.split(r"[,;\s]+", str(answer).strip())
    try:
        latitude, longitude = (float(p) for p in parts)
    except ValueError:
        latitude = longitude = 999.0
    if abs(latitude) > 90 or abs(longitude) > 180:
        raise BadAnswer("Write this as latitude, longitude, such as -1.2864, 36.8172.")
    return {"latitude": latitude, "longitude": longitude}


def _choice(pairs: list[tuple[Any, str]], many: bool = False, own: bool = False) -> Shape:
    """A pick from a list. The page only sees numbered options, so any kind of value survives the trip."""
    values = [v for v, _ in pairs]

    def pick(answer: Any) -> Any:
        try:
            index = int(answer)
            assert index >= 0
            return values[index]
        except (ValueError, TypeError, IndexError, AssertionError):
            raise BadAnswer("Choose one from the list.") from None

    if own and not many:
        labels = {label: value for value, label in pairs}
        shown = {str(value): label for value, label in pairs}
        return ("text", {"suggestions": list(labels)}, lambda v: shown.get(str(v), v), lambda a: labels.get(a, a))
    options = {"options": [{"value": str(i), "label": label} for i, (_, label) in enumerate(pairs)]}
    if many:
        return ("choices", options, lambda v: [str(values.index(x)) for x in v or [] if x in values],
                lambda a: [pick(x) for x in (a if isinstance(a, list) else [])])
    return "choice", options, lambda v: str(values.index(v)) if v in values else "", pick


def _qr(data: str, level: str) -> str:
    error = {"low": "l", "medium": "m", "quartile": "q", "high": "h"}.get(level, "m")
    return segno.make(data, error=error, micro=False).svg_data_uri(scale=8, border=3, dark="#000", light="#fff")


def _shape(spec: dict[str, Any], say: Callable[[str, str], str], things: dict[str, list[tuple[str, str]]]) -> Shape:
    """How to ask for one value. `say` finds an option's words; `things` are the home's own devices and rooms."""
    name, kind = spec["name"], spec.get("type")
    if picker := spec.get("selector"):
        kind, conf = next(iter(picker.items()))
        conf = conf or {}
        if kind == "text":
            if conf.get("multiple"):
                return ("lines", {}, lambda v: "\n".join(v or []),
                        lambda a: [line.strip() for line in str(a).splitlines() if line.strip()])
            secret = conf.get("type") == "password"
            unit = {"unit": conf["suffix"]} if conf.get("suffix") else {}
            return "secret" if secret else "long" if conf.get("multiline") else "text", unit, _same, str
        if kind == "select":
            pairs = []
            for option in conf.get("options") or []:
                value, label = (option["value"], option["label"]) if isinstance(option, dict) else (option, str(option))
                pairs.append((value, say(f"selector.{conf.get('translation_key')}.options.{value}", label)))
            if conf.get("sort"):
                pairs.sort(key=lambda p: p[1].lower())
            return _choice(pairs, bool(conf.get("multiple")), bool(conf.get("custom_value")))
        if kind == "number":
            extras = {k: conf[k] for k in ("min", "max", "step") if conf.get(k) is not None}
            return "number", extras | ({"unit": u} if (u := conf.get("unit_of_measurement")) else {}), _same, _number
        if kind == "boolean":
            return "yesno", {}, bool, bool
        if kind == "constant":
            return "fixed", {"value": conf.get("value")}, _same, _same
        if kind == "qr_code":
            return "qr", {"picture": _qr(conf["data"], conf.get("error_correction_level", "medium"))}, _same, _same
        if kind in ("country", "language"):
            codes = (conf.get("countries") or COUNTRIES) if kind == "country" else (conf.get("languages") or LANGUAGES)
            shape = _choice([(c, c) for c in codes], bool(conf.get("multiple")))
            return shape[0], shape[1] | {"names": "region" if kind == "country" else "language"}, *shape[2:]
        if kind in ("entity", "area"):
            allowed = _wanted_kinds(conf)
            return _choice([(i, label) for i, label in things.get(kind, [])
                            if kind == "area" or not allowed or i.partition(".")[0] in allowed], bool(conf.get("multiple")))
        if kind == "location":
            return "text", {"example": "-1.2864, 36.8172"}, lambda v: f"{v['latitude']}, {v['longitude']}" if v else "", _place
        if kind == "duration":
            return "text", {"example": "0:05:00"}, _clock, _duration
        if kind in ("date", "time", "datetime"):
            return {"datetime": "datetime-local"}.get(kind, kind), {}, _same, lambda a: str(a).replace("T", " ")
        if kind == "file":
            return "file", {"accept": conf.get("accept")}, _same, _same
        if kind in ("template", "icon"):
            return "long" if kind == "template" else "text", {}, _same, str
        raise CantAsk(name)
    if kind == "select":
        return _choice([(o[0], str(o[1])) if isinstance(o, (list, tuple)) else (o, str(o)) for o in spec.get("options") or []])
    if kind == "multi_select":
        options = spec.get("options") or {}
        return _choice([(k, str(v)) for k, v in options.items()] if isinstance(options, dict)
                       else [(o, str(o)) for o in options], many=True)
    if kind == "boolean":
        return "yesno", {}, bool, bool
    if kind in ("integer", "float"):
        limits = {k: spec[v] for k, v in (("min", "valueMin"), ("max", "valueMax")) if v in spec}
        return "number", limits, _same, _whole if kind == "integer" else _number
    if kind == "constant":
        return "fixed", {"value": spec.get("value")}, _same, _same
    if kind == "positive_time_period_dict":
        return "text", {"example": "0:05:00"}, _clock, _duration
    if kind == "datetime":
        return "datetime-local", {}, _same, lambda a: str(a).replace("T", " ")
    if kind in (None, "string"):
        return "secret" if SECRET.search(name.lower()) else "text", {}, _same, str
    raise CantAsk(name)


def _wanted_kinds(conf: dict[str, Any]) -> set[str]:
    filters = conf.get("filter") or []
    kinds: set[str] = set()
    for part in [conf, *(filters if isinstance(filters, list) else [filters])]:
        domain = part.get("domain") or []
        kinds |= {domain} if isinstance(domain, str) else set(domain)
    return kinds


def questions(raw: dict[str, Any], say: Callable[[str, str], str], things: dict[str, list[tuple[str, str]]]) -> list[Question]:
    """The questions of one form step, in order."""
    values, step = raw.get("description_placeholders") or {}, f"config.step.{raw.get('step_id')}"
    asked: list[Question] = []

    def add(spec: dict[str, Any], section: str = "", heading: str = "") -> None:
        name = str(spec["name"])
        if spec.get("type") == "expandable":
            title = say(f"{step}.sections.{name}.name", _plain(name))
            for inner in spec["schema"]:
                add(inner, name, title)
            return
        place = f"{step}.sections.{section}" if section else step
        required = bool(spec.get("required"))
        try:
            kind, extras, to_page, convert = _shape(spec, say, things)
        except CantAsk:
            if required and "default" not in spec:
                raise
            return
        id = f"{section}.{name}" if section else name
        if kind == "fixed":
            if required:
                asked.append(Question(id, None, lambda _, value=extras["value"]: value, True))
            return
        words, help_ = say(f"{place}.data.{name}", _plain(name)), say(f"{place}.data_description.{name}", "")
        if name in ADDRESSES and words.lower().replace(" ", "") in ("host", "ip", "ipaddress", "hostname", "hostoripaddress"):
            words, help_ = "Address", ADDRESS_HELP  # "host" means nothing to most people
        given = (spec.get("description") or {}).get("suggested_value")
        given = spec.get("default") if given is None else given
        page = {"id": id, "kind": kind, "label": fill(words, values), "help": fill(help_, values), "group": heading, "required": required, **extras}
        if given is not None and kind not in ("qr", "file"):
            page["value"] = to_page(given)
        asked.append(Question(id, page, convert, required))

    for spec in raw.get("data_schema") or []:
        add(spec)
    return asked


def payload(asked: list[Question], answers: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """What to send Home Assistant, and what is wrong with the answers. Only one of them is ever filled in."""
    out: dict[str, Any] = {}
    wrong: dict[str, str] = {}
    for q in asked:
        section, _, name = q.id.rpartition(".")
        target = out.setdefault(section, {}) if section else out
        if q.page is None:
            target[name] = q.convert(None)
            continue
        kind, answer = q.page["kind"], answers.get(q.id)
        if kind == "qr":
            continue
        if kind == "yesno":
            target[name] = bool(answer)
        elif kind == "choices":
            answer = answer or []
            if answer or q.required or "value" in q.page:
                target[name] = _try(q, answer, wrong)
        elif answer is None or (isinstance(answer, str) and not answer.strip()):
            if q.required:
                wrong[q.id] = "This is needed."
        else:
            target[name] = _try(q, answer if kind == "secret" or not isinstance(answer, str) else answer.strip(), wrong)
    return ({}, wrong) if wrong else (out, {})


def _try(q: Question, answer: Any, wrong: dict[str, str]) -> Any:
    try:
        return q.convert(answer)
    except BadAnswer as error:
        wrong[q.id] = str(error)
        return None


def _plain(name: str) -> str:
    return name.replace("_", " ").strip().capitalize()


def fill(text: str, values: dict[str, Any]) -> str:
    """Put the step's own values into its text, and drop any HTML. The page shows it as text, with links."""
    text = re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), text or "")
    return re.sub(r"</?[a-zA-Z][^<>]*>", "", re.sub(r"<br\s*/?>", "\n", text)).strip()


def web_link(address: Any) -> bool:
    return isinstance(address, str) and re.match(r"https?://[^\s]+$", address) is not None


# --- a real house --------------------------------------------------------

PAIRS = {"zha", "matter", "zwave_js"}  # hubs that new devices are paired with, once the hub itself is connected
PAIR_SECONDS = 120
WORKING = {"loaded": "Working", "setup_in_progress": "Starting", "not_loaded": "Not started"}


class Connector:
    """Connects systems to a real house through Home Assistant."""

    def __init__(self, house: HomeAssistantHouse) -> None:
        self._house = house
        self.address = ""  # Home Assistant's address as the person's phone can reach it
        self._systems: tuple[float, list[System]] | None = None
        self._texts: dict[str, dict[str, str]] = {}
        self._steps: dict[str, dict[str, Any]] = {}  # the step each open set-up is on, as Home Assistant described it
        self._started: set[str] = set()  # set-ups begun here, so closing one never forgets a device found nearby
        self._work: dict[str, asyncio.Task[dict[str, Any]]] = {}
        self._pairing: dict[str, tuple[float, set[str]]] = {}
        self._look_again = 0.0
        self._tidying: set[asyncio.Task[None]] = set()
        self._custom: set[str] = set()  # community add-ons, which have no guide on Home Assistant's site

    # --- lists ---

    async def _all(self) -> list[System]:
        if self._systems is None or time.monotonic() - self._systems[0] > 600:
            described = await self._house.ask("integration/descriptions", wait=30)
            unnamed = [d for d, a in _each(described) if not a.get("name")]
            titles = await self._translations("title", unnamed) if unnamed else {}
            self._custom = {domain for domain, _ in _each({"custom": described.get("custom")})}
            names = {key.split(".")[1]: words for key, words in titles.items()}
            self._systems = (time.monotonic(), list_systems(described, names))
        return self._systems[1]

    async def _entries(self) -> list[dict[str, Any]]:
        return [e for e in await self._house.ask("config_entries/get", type_filter=["device", "hub", "service", "hardware"])
                if e["domain"] not in BUILT_IN and e.get("source") not in ("system", "ignore")]

    async def search(self, words: str) -> dict[str, Any]:
        systems, entries = await asyncio.gather(self._all(), self._entries())
        return search(systems, words, {e["domain"] for e in entries})

    async def connections(self) -> list[dict[str, Any]]:
        """Every connected system and whether it works, with those that need someone first."""
        entries, open_, systems = await asyncio.gather(
            self._entries(), self._house.ask("config_entries/flow/progress"), self._all())
        names = {s.id: s.name for s in systems}
        again = {(f.get("context") or {}).get("entry_id"): f["flow_id"] for f in open_
                 if (f.get("context") or {}).get("source") == "reauth"}
        rows = []
        for e in entries:
            name = names.get(e["domain"], _plain(e["domain"]))
            sign_in = again.get(e["entry_id"])
            state = ("Needs you to sign in again" if sign_in else "Turned off in Home Assistant" if e.get("disabled_by")
                     else WORKING.get(e["state"]) or "Not working" + (f": {e['reason']}" if e.get("reason") else ""))
            rows.append({"id": e["entry_id"], "name": name, "title": "" if e["title"] == name else e["title"],
                         "words": state, "ok": e["state"] == "loaded" and not sign_in, "sign_in": sign_in,
                         "pairs": e["domain"] in PAIRS and e["state"] == "loaded", "system": e["domain"]})
        return sorted(rows, key=lambda r: (r["ok"], r["name"].lower(), r["title"].lower()))

    async def retry(self, id: str) -> None:
        await self._house.http("POST", f"config_entries/entry/{quote(id, safe='')}/reload")

    async def disconnect(self, id: str) -> None:
        await self._house.http("DELETE", f"config_entries/entry/{quote(id, safe='')}")
        self._house.forget_names()

    # --- one set-up ---

    async def connect(self, id: str) -> dict[str, Any]:
        system = next((s for s in await self._all() if s.id == id), None)
        if system is None:
            raise HouseError("Boma doesn't know that system.")
        if not system.here:
            return by_file(system.name, system.via)
        hubs = [e for e in await self._entries() if e["domain"] == system.via] if system.via in PAIRS else []
        if hubs and not any(e["state"] == "loaded" for e in hubs):
            name, why = await self._name(system.via), next((e["reason"] for e in hubs if e.get("reason")), "")
            return self._stop(system.via, name, f"{name} was set up before, but it isn’t working now{f': {why}' if why else ''}. Check "
                              "that its stick or helper program is plugged in and running. Then find it under Connected systems on "
                              "the House tab and press Try again.", system.via, "hub")
        if hubs:
            return await self._pair(system.via)
        return await self._start(system.via)

    async def _start(self, domain: str) -> dict[str, Any]:
        async def begin() -> dict[str, Any]:
            try:
                raw = await self._house.http("POST", "config_entries/flow", {"handler": domain}, wait=900,
                                             headers=self._from_page())
            except NoLongerThere:
                return self._stop(domain, await self._name(domain), "Home Assistant couldn’t load this system. Restart Home "
                                  "Assistant and try again. If it still won’t start, its log says why.", domain)
            except HouseError as error:
                return self._stop(domain, await self._name(domain), f"This couldn’t be started. {error}", domain)
            self._started.add(raw.get("flow_id", ""))
            return await self._draw(raw)

        return await self._patiently(f"start:{domain}", begin, "Getting this ready. The first time can take a few minutes.")

    def _from_page(self) -> dict[str, str]:
        return {"HA-Frontend-Base": self.address} if self.address else {}

    async def _patiently(self, key: str, begin: Callable[[], Awaitable[dict[str, Any]]], waiting: str) -> dict[str, Any]:
        """Some steps take minutes. The work carries on by itself, and the page asks again with the same key."""
        task = self._work.get(key)
        if task is None:
            task = self._work[key] = asyncio.ensure_future(begin())
        done, _ = await asyncio.wait({task}, timeout=PATIENCE)
        if not done:
            return {"key": key, "type": "wait", "system": "", "title": "", "text": waiting}
        self._work.pop(key, None)
        return task.result()

    async def step(self, key: str, again: bool = False) -> dict[str, Any]:
        """Where a set-up is now. `again` is someone saying they have finished on the maker's page."""
        if key in self._work:
            return await self._patiently(key, _never, "Still working on it.")
        kind, _, domain = key.partition(":")
        if kind == "pair" and domain:
            return await self._pair_step(domain)
        if kind == "keys" and domain:
            return await self._keys_step(domain)
        if kind == "start" and domain:
            raise HouseError(CLOSED)
        raw = self._steps.get(key)
        if raw and not again and key not in self._house.moved and (
                raw["type"] == "external" or (raw["type"] == "progress" and time.monotonic() < self._look_again)):
            return await self._draw(raw)  # asking Home Assistant again can make the maker's page start over
        self._house.moved.discard(key)
        self._look_again = time.monotonic() + 30  # in case the news that it went on got lost
        return await self._draw(await self._flow("GET", key))

    async def answer(self, key: str, answers: dict[str, Any]) -> dict[str, Any]:
        kind, _, domain = key.partition(":")
        if kind == "keys" and domain:
            return await self._save_keys(domain, answers)
        if kind == "pair" and domain:
            return await self._pair_answer(domain, answers)
        raw = self._steps.get(key) or await self._flow("GET", key)
        self._steps[key] = raw
        if raw["type"] == "menu":
            options = list(raw.get("menu_options") or [])
            if answers.get("choice") not in options:
                raise HouseError("Choose one from the list.")
            body: dict[str, Any] = {"next_step_id": answers["choice"]}
        elif raw["type"] == "form":
            asked = questions(raw, await self._say(raw["handler"]), await self._things(raw))
            body, wrong = payload(asked, answers)
            if wrong:
                return await self._draw(raw, wrong)
            for q in asked:
                if q.page and q.page["kind"] == "file" and answers.get(q.id):
                    section, _, name = q.id.rpartition(".")
                    (body[section] if section else body)[name] = await self._upload(answers[q.id])
        else:
            return await self.step(key, again=True)

        async def send() -> dict[str, Any]:
            result = await self._flow("POST", key, body)
            if "type" not in result:  # Home Assistant didn't accept a value
                return await self._draw(raw, _wrong(result.get("errors")) or {"": "Home Assistant didn’t accept that."})
            return await self._draw(result)

        return await self._patiently(key, send, "Checking. This can take a minute.")

    async def cancel(self, key: str) -> None:
        if key.startswith("start:") and (task := self._work.pop(key, None)):
            tidying = asyncio.ensure_future(self._never_mind(task))  # it can't be stopped half-way, so close it after
            self._tidying.add(tidying)
            tidying.add_done_callback(self._tidying.discard)
            return
        if key == "pair:zha" and self._pairing.pop(key, None):
            await self._house.ask("call_service", domain="zha", service="permit", service_data={"duration": 0})
        self._steps.pop(key, None)
        if key in self._started:
            self._started.discard(key)
            try:
                await self._house.http("DELETE", f"config_entries/flow/{quote(key, safe='')}")
            except HouseError:
                pass  # it had already ended

    async def _never_mind(self, task: asyncio.Task[dict[str, Any]]) -> None:
        try:
            await self.cancel((await task)["key"])
        except HouseError:
            pass

    async def _flow(self, method: str, key: str, body: Any = None) -> dict[str, Any]:
        path = f"config_entries/flow/{quote(key, safe='')}"
        try:
            raw = await self._house.http(method, path, body, wait=600, headers=self._from_page())
            for _ in range(5):
                if raw.get("type") not in ("external_done", "progress_done"):
                    break
                raw = await self._house.http("GET", path, wait=600, headers=self._from_page())
        except NoLongerThere:
            self._steps.pop(key, None)
            raise HouseError(CLOSED) from None
        return raw

    # --- drawing a step ---

    async def _draw(self, raw: dict[str, Any], wrong: dict[str, str] | None = None) -> dict[str, Any]:
        domain, kind, key = str(raw.get("handler", "")), raw.get("type"), raw.get("flow_id", "")
        say, name, values = await self._say(domain), await self._name(domain), raw.get("description_placeholders") or {}
        place = f"config.step.{raw.get('step_id')}"
        press = "Connect" if raw.get("last_step") or not raw.get("data_schema") else "Continue"
        page = {"key": key, "type": kind, "system": name, "title": fill(say(f"{place}.title", ""), values),
                "text": re.sub(r"\b(?:Submit|SUBMIT)\b", press, fill(say(f"{place}.description", ""), values))}
        if kind == "create_entry":
            self._steps.pop(key, None)
            self._started.discard(key)
            self._house.forget_names()
            return page | {"type": "done", "title": raw.get("title") or name, "text": ""}
        if kind == "abort":
            self._steps.pop(key, None)
            self._started.discard(key)
            reason = str(raw.get("reason"))
            if reason.endswith("_successful"):
                return page | {"type": "done", "title": name, "text": ""}
            if reason == "missing_credentials":
                return await self._keys_step(domain)
            theirs = await self._say(raw["translation_domain"]) if raw.get("translation_domain") else say
            words = SAID_BETTER.get(reason) or fill(theirs(f"config.abort.{reason}", _plain(reason)), values)
            return self._stop(domain, name, words, domain)
        self._steps[key] = raw
        if kind == "form":
            try:
                asked = questions(raw, say, await self._things(raw))
            except CantAsk:
                return self._stop(domain, name, "The next step asks for something Boma’s page can’t show. Finish it in Home "
                                                "Assistant.", domain, key)
            errors = wrong or {field: fill(say(f"config.error.{code}", _plain(str(code))), values)
                               for field, code in (raw.get("errors") or {}).items()}
            return page | {"fields": [q.page for q in asked if q.page], "last": raw.get("last_step"),
                           "errors": {_place_of(field, asked): words for field, words in errors.items()}}
        if kind == "menu":
            options = raw.get("menu_options") or []
            given = options if isinstance(options, dict) else {}
            return page | {"options": [{"value": o, "label": fill(say(f"{place}.menu_options.{o}", given.get(o) or _plain(o)), values)}
                                       for o in options]}
        if kind == "external":
            if not web_link(raw.get("url")):
                return self._stop(domain, name, "This has to be finished in Home Assistant.", domain, key)
            comes_back = "my.home-assistant.io" in raw["url"]
            return page | {"type": "open", "url": raw["url"], "text": page["text"] or (
                f"Sign in on the {name} page, then come back here." + (
                    f" If it asks for your Home Assistant address, give it {self.address}" if comes_back and self.address else ""))}
        if kind == "progress":
            words = fill(say(f"config.progress.{raw.get('progress_action')}", ""), values)
            return page | {"type": "wait", "text": words or page["text"] or "Working on it. This can take a few minutes."}
        return self._stop(domain, name, "This has to be finished in Home Assistant.", domain, key)

    def _stop(self, domain: str, name: str, text: str, guide: str, key: str = "") -> dict[str, Any]:
        links = [] if guide in self._custom else [_guide(guide)]
        if self.address:
            links.append({"label": "Open Home Assistant", "url": f"{self.address}/config/integrations/dashboard/add?domain={quote(domain)}"
                          if not key else f"{self.address}/config/integrations/dashboard"})
        return {"key": key, "type": "stop", "system": name, "title": name, "text": text, "links": links}

    async def _name(self, domain: str) -> str:
        return next((s.name for s in await self._all() if s.id == domain), _plain(domain))

    async def _translations(self, category: str, domains: list[str]) -> dict[str, str]:
        reply = await self._house.ask("frontend/get_translations", wait=30, language="en", category=category, integration=domains)
        return (reply or {}).get("resources") or {}

    async def _say(self, domain: str) -> Callable[[str, str], str]:
        """Looks up Home Assistant's own words for a system's questions."""
        if domain not in self._texts:
            found = {}
            for category in ("config", "selector"):
                found |= await self._translations(category, [domain])
            self._texts[domain] = found
        words = self._texts[domain]
        return lambda key, otherwise: words.get(f"component.{domain}.{key}") or otherwise

    async def _things(self, raw: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
        """The home's own devices and rooms, only when a question is about them."""
        specs = [inner for spec in raw.get("data_schema") or [] for inner in (spec.get("schema") or [spec])]
        kinds = {next(iter(s["selector"])) for s in specs if s.get("selector")}
        things: dict[str, list[tuple[str, str]]] = {}
        if "entity" in kinds:
            things["entity"] = sorted(((s["entity_id"], s["attributes"].get("friendly_name") or s["entity_id"])
                                       for s in await self._house.ask("get_states")), key=lambda t: t[1].lower())
        if "area" in kinds:
            things["area"] = [(a["area_id"], a["name"]) for a in await self._house.ask("config/area_registry/list")]
        return things

    async def _upload(self, file: Any) -> str:
        try:
            data = base64.b64decode(file["data"], validate=True)
            name = re.sub(r"[^\w.\- ]", "_", str(file["name"]))[-100:] or "file"
        except (TypeError, KeyError, binascii.Error):
            raise HouseError("Boma couldn't read that file.") from None
        return await self._house.upload(name, data)

    # --- keys from a maker's developer page ---

    async def _keys_step(self, domain: str, problem: str = "") -> dict[str, Any]:
        config, texts = await asyncio.gather(self._house.ask("application_credentials/config"),
                                             self._translations("application_credentials", [domain]))
        values = ((config or {}).get("integrations", {}).get(domain) or {}).get("description_placeholders") or {}
        name = await self._name(domain)
        help_ = fill(texts.get(f"component.{domain}.application_credentials.description", ""), values)
        text = (f"{name} only lets other apps in with two keys from its developer page. You make them once, for free or with "
                f"your account there, and paste them here.")
        return {"key": f"keys:{domain}", "type": "form", "system": name, "title": f"Get keys for {name}",
                "text": f"{text}\n\n{help_}".strip(), "errors": {"": problem} if problem else {}, "last": False,
                "links": [_guide(domain)],
                "fields": [{"id": "client_id", "kind": "text", "label": "Client ID", "help": "", "group": "", "required": True},
                           {"id": "client_secret", "kind": "secret", "label": "Client secret", "help": "", "group": "",
                            "required": True}]}

    async def _save_keys(self, domain: str, answers: dict[str, Any]) -> dict[str, Any]:
        id, secret = (str(answers.get(k) or "").strip() for k in ("client_id", "client_secret"))
        if not id or not secret:
            return await self._keys_step(domain, "Both keys are needed.")
        try:
            await self._house.ask("application_credentials/create", domain=domain, client_id=id, client_secret=secret)
        except HouseError as error:
            return await self._keys_step(domain, str(error))
        return await self._start(domain)

    # --- pairing a device with a hub ---

    async def _pair(self, domain: str) -> dict[str, Any]:
        if domain == "zha":
            devices = await self._house.ask("config/device_registry/list")
            await self._house.ask("call_service", domain="zha", service="permit", service_data={"duration": PAIR_SECONDS})
            self._pairing["pair:zha"] = (time.monotonic() + PAIR_SECONDS, {d["id"] for d in devices})
        return await self._pair_step(domain)

    async def _pair_step(self, domain: str, problem: str = "") -> dict[str, Any]:
        page = {"key": f"pair:{domain}", "system": await self._name(domain)}
        if domain == "zha":
            until, known = self._pairing.get("pair:zha", (0.0, set()))
            if not known and not until:
                raise HouseError(CLOSED)
            new = [d.get("name_by_user") or d.get("name") or "A new device"
                   for d in await self._house.ask("config/device_registry/list") if d["id"] not in known]
            left = max(0, round(until - time.monotonic()))
            if new:
                self._house.forget_names()
            return page | {"type": "pair", "title": "Add a Zigbee device", "found": new, "seconds": left,
                           "text": "Put the device in pairing mode now. Usually you hold its button for about five seconds, or "
                                   "switch a bulb on and off six times. Keep it near the Zigbee stick."}
        if domain == "matter":
            return page | {"type": "form", "title": "Add a Matter device", "errors": {"code": problem} if problem else {}, "last": True,
                           "text": "First add the device to its maker’s app, Google Home or Apple Home, so that it is on your "
                                   "Wi-Fi. Then find “share” or “pairing code” for it in that app and type the code here.",
                           "fields": [{"id": "code", "kind": "text", "label": "Pairing code", "required": True, "group": "",
                                       "help": "11 digits, or text that starts with MT:"}]}
        return self._stop(domain, page["system"], "Z-Wave is connected. To pair a new Z-Wave device, open Home Assistant, because "
                          "secure devices show a code to check there.", domain, "pair")

    async def _pair_answer(self, domain: str, answers: dict[str, Any]) -> dict[str, Any]:
        if domain != "matter":
            return await self._pair_step(domain)
        code = str(answers.get("code") or "").strip()
        if not code.upper().startswith("MT:"):
            code = re.sub(r"\D", "", code)
        if len(code) < 11:
            return await self._pair_step(domain, "This is needed. It is 11 digits, or text that starts with MT:")

        async def commission() -> dict[str, Any]:
            try:
                await self._house.ask("matter/commission", wait=300, code=code, network_only=True)
            except HouseError as error:
                return await self._pair_step(domain, f"The device didn’t join. {error}")
            self._house.forget_names()
            return {"key": "", "type": "done", "system": "Matter", "title": "The Matter device", "text": ""}

        return await self._patiently("pair:matter", commission, "Asking the device to join. This can take a few minutes.")


async def _never() -> dict[str, Any]:
    raise HouseError(CLOSED)


def _wrong(errors: Any) -> dict[str, str]:
    """What Home Assistant found wrong, by question. Sections hold their own questions."""
    found: dict[str, str] = {}
    for name, words in (errors or {}).items():
        if isinstance(words, dict):
            found |= {f"{name}.{inner}": what for inner, what in _wrong(words).items()}
        else:
            what = str(words[0] if isinstance(words, list) and words else words)
            found[name] = what[:1].upper() + what[1:]
    return found


def _place_of(field: str, asked: list[Question]) -> str:
    """Which question a problem belongs beside. Problems with none go at the top, under an empty name."""
    return next((q.id for q in asked if q.page and field in (q.id, q.id.rpartition(".")[2])), "")


def _each(described: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for origin in (described.get("core") or {}, described.get("custom") or {}):
        for domain, about in (origin.get("integration") or {}).items():
            out += list(about["integrations"].items()) if about.get("integrations") else [(domain, about)]
    return out


GUIDES = "https://www.home-assistant.io/integrations/"


def _guide(domain: str) -> dict[str, str]:
    return {"label": "Read the guide", "url": f"{GUIDES}{quote(domain)}/"}


def by_file(name: str, domain: str) -> dict[str, Any]:
    return {"key": "", "type": "stop", "system": name, "title": name, "text": (
        "This one can only be set up by editing a file on the computer that runs Home Assistant. Its guide shows what to write. "
        "Once that is done, its devices show up in Boma by themselves."),
        "links": [_guide(domain)]}


# --- the practice house ---------------------------------------------------


class PracticeConnector:
    """The same screens with nothing behind them. demo/house.js does the same in a browser."""

    def __init__(self, house: PracticeHouse) -> None:
        self._house, self._systems, self.address = house, known_systems(), ""
        self._connected: dict[str, System] = {}

    async def search(self, words: str) -> dict[str, Any]:
        return search(self._systems, words, set()) | {"practice": True}

    async def connections(self) -> list[dict[str, Any]]:
        return [{"id": s.id, "name": s.name, "title": "", "words": "Pretend connection", "ok": True, "sign_in": None,
                 "pairs": False, "system": s.id} for s in self._connected.values()]

    def _system(self, id: str) -> System:
        system = next((s for s in self._systems if s.id == id), None)
        if system is None:
            raise HouseError("Boma doesn't know that system.")
        return system

    async def connect(self, id: str) -> dict[str, Any]:
        system = self._system(id)
        if not system.here:
            return by_file(system.name, system.via)
        return {"key": f"practice:{id}", "type": "form", "system": system.name, "title": f"Connect {system.name}",
                "text": PRETEND_CONNECT, "fields": [], "errors": {}, "last": True}

    async def step(self, key: str, again: bool = False) -> dict[str, Any]:
        return await self.connect(key.removeprefix("practice:"))

    async def answer(self, key: str, answers: dict[str, Any]) -> dict[str, Any]:
        system = self._system(key.removeprefix("practice:"))
        if not system.here:
            raise HouseError(CLOSED)
        self._connected[system.id] = system
        self._house.bring_in(Device(f"light.{system.id.replace('+', '_')}", f"{system.name} lamp", "light", "off",
                                    details={"can": ["brightness"], "brightness_percent": 100}))
        return {"key": "", "type": "done", "system": system.name, "title": system.name, "text": ""}

    async def cancel(self, key: str) -> None:
        pass

    async def retry(self, id: str) -> None:
        pass

    async def disconnect(self, id: str) -> None:
        if self._connected.pop(id, None):
            self._house.take_out(f"light.{id.replace('+', '_')}")


PRETEND_CONNECT = ("In your own home, Boma would now look for this system and ask for whatever it needs, such as an address, a "
                   "code or an account. This is the practice house, so just press Connect and a pretend lamp will join.")
