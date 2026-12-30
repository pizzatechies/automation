"""The real house, reached through Home Assistant on the home network."""

from __future__ import annotations

import asyncio
import itertools
import re
import time
from typing import Any

import aiohttp

from .catalog import COMMANDS, Action, to_service
from .connect import Connector
from .house import Device, HouseError, NeedsMore, NewDevice, NoLongerThere, SavedRule
from .rules import Rule, to_home_assistant

PREFIX = "boma_"  # Boma never touches automations it didn't make
SENSOR_CLASSES = {
    "temperature", "humidity", "illuminance", "battery", "power", "energy", "carbon_dioxide", "carbon_monoxide", "pm25",
    "pm10", "volatile_organic_compounds", "aqi", "moisture", "water", "gas", "pressure", "distance", "weight",
    "precipitation", "wind_speed", "volume_storage",
}
FOUND_BY = {
    "bluetooth": "Bluetooth", "usb": "USB", "zeroconf": "your network", "ssdp": "your network", "dhcp": "your network",
    "homekit": "your network", "mqtt": "MQTT", "discovery": "Home Assistant", "integration_discovery": "Home Assistant",
    "hassio": "Home Assistant", "hardware": "USB",
}
NEEDS_MORE = ("{name} needs something only you can fill in, such as a code or an account. Press Add beside it on the "
              "House tab.")


def _percent(value: Any, full: float) -> int | None:
    return round(value / full * 100) if isinstance(value, (int, float)) else None


def _name_of(entry: dict[str, Any], hardware: dict[str, Any]) -> str:
    """What to call a device that is offline and so doesn't say its own name."""
    whole, part = hardware.get("name_by_user") or hardware.get("name") or "", entry.get("original_name") or ""
    return entry.get("name") or (part if part.startswith(whole) else f"{whole} {part}").strip()


def _details(kind: str, a: dict[str, Any]) -> dict[str, Any]:
    """The few attributes Boma uses. Everything else, such as map coordinates, stays in Home Assistant."""
    features = a.get("supported_features") or 0
    out: dict[str, Any] = {}
    if kind == "light":
        modes = set(a.get("supported_color_modes") or [])
        out["can"] = [name for name, needs in (
            ("brightness", modes - {"onoff", "unknown"}),
            ("colour", modes & {"hs", "xy", "rgb", "rgbw", "rgbww"}),
            ("warmth", modes & {"color_temp"})) if needs]
        out["brightness_percent"] = _percent(a.get("brightness"), 255)
    elif kind == "fan":
        out = {"can": ["speed"] if features & 1 else [], "speed_percent": a.get("percentage")}
    elif kind == "climate":
        out = {"modes": a.get("hvac_modes"), "temperature": a.get("temperature"),
               "current_temperature": a.get("current_temperature"), "min_temperature": a.get("min_temp"),
               "max_temperature": a.get("max_temp")}
    elif kind == "water_heater":
        out = {"temperature": a.get("temperature"), "current_temperature": a.get("current_temperature"),
               "min_temperature": a.get("min_temp"), "max_temperature": a.get("max_temp")}
    elif kind == "media_player":
        out = {"volume_percent": _percent(a.get("volume_level"), 1), "source": a.get("source"),
               "sources": a.get("source_list") if features & 2048 else None}
    elif kind == "cover":
        out = {"position_percent": a.get("current_position")}
    elif kind == "humidifier":
        out = {"humidity_percent": a.get("humidity")}
    elif kind == "sensor":
        out = {"unit": a.get("unit_of_measurement")}
    elif kind in ("select", "input_select"):
        out = {"options": a.get("options")}
    elif kind in ("number", "input_number"):
        out = {"min": a.get("min"), "max": a.get("max"), "step": a.get("step"), "unit": a.get("unit_of_measurement")}
    elif kind == "weather":
        out = {"temperature": a.get("temperature"), "unit": a.get("temperature_unit"), "humidity_percent": a.get("humidity")}
    return {k: v for k, v in out.items() if v is not None}


class HomeAssistantHouse:
    name = "Your home"
    practice = False

    def __init__(self, url: str, token: str) -> None:
        self._url, self._token = url.rstrip("/"), token
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._reader: asyncio.Task[None] | None = None
        self._answers: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._ids = itertools.count(1)
        self._connecting = asyncio.Lock()
        self._registry: tuple[float, tuple[dict, dict, dict, dict]] | None = None
        self.moved: set[str] = set()  # set-ups that went on by themselves, such as after signing in on a maker's page
        self.connector = Connector(self)

    # --- connection ---------------------------------------------------

    async def _connect(self) -> aiohttp.ClientWebSocketResponse:
        async with self._connecting:
            if self._ws and not self._ws.closed:
                return self._ws
            if self._session is None:
                self._session = aiohttp.ClientSession(headers={"Authorization": f"Bearer {self._token}"})
            try:
                async with asyncio.timeout(10):
                    ws = await self._session.ws_connect(f"{self._url}/api/websocket", heartbeat=30, max_msg_size=0)
                    await ws.receive_json()
                    await ws.send_json({"type": "auth", "access_token": self._token})
                    welcome = await ws.receive_json()
            except (aiohttp.ClientError, TimeoutError, TypeError, ValueError, OSError):
                raise HouseError("Boma can't reach Home Assistant. Check that it is running and that its address in "
                                 "Boma's settings is right.") from None
            if welcome.get("type") != "auth_ok":
                await ws.close()
                raise HouseError("Home Assistant didn't accept Boma's token. Make a new long-lived access token and "
                                 "put it in Boma's settings.")
            self._ws, self._registry = ws, None
            await ws.send_json({"id": next(self._ids), "type": "subscribe_events", "event_type": "data_entry_flow_progressed"})
            self._reader = asyncio.create_task(self._read(ws))
            return ws

    async def _read(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        try:
            async for message in ws:
                if message.type is aiohttp.WSMsgType.TEXT:
                    answer = message.json()
                    if answer.get("type") == "event":
                        self.moved.add((answer["event"].get("data") or {}).get("flow_id", ""))
                        continue
                    waiting = self._answers.pop(answer.get("id"), None)
                    if waiting and not waiting.done():
                        waiting.set_result(answer)
        finally:
            lost, self._answers = self._answers, {}
            for waiting in lost.values():
                if not waiting.done():
                    waiting.set_exception(HouseError("The connection to Home Assistant was lost before it answered."))

    async def ask(self, kind: str, *, wait: float = 15, **fields: Any) -> Any:
        ws = await self._connect()
        number = next(self._ids)
        answer = self._answers[number] = asyncio.get_running_loop().create_future()
        try:
            await ws.send_json({"id": number, "type": kind, **fields})
            reply = await asyncio.wait_for(answer, wait)
        except TimeoutError:
            raise HouseError("Home Assistant took too long to answer.") from None
        except (aiohttp.ClientError, ConnectionError):
            raise HouseError("The connection to Home Assistant was lost.") from None
        finally:
            self._answers.pop(number, None)
        if not reply.get("success"):
            error = reply.get("error") or {}
            if error.get("code") == "unauthorized":
                raise HouseError("Boma's token has to belong to a Home Assistant administrator.")
            raise HouseError(f"Home Assistant said: {error.get('message') or 'no'}")
        return reply.get("result")

    async def http(self, method: str, path: str, body: Any = None, *, wait: float = 60,
                   headers: dict[str, str] | None = None) -> Any:
        """Ask Home Assistant's settings pages. Answers it rejects field by field come back as {"errors": ...}."""
        await self._connect()
        assert self._session
        try:
            async with self._session.request(method, f"{self._url}/api/config/{path}", json=body, headers=headers,
                                             timeout=aiohttp.ClientTimeout(total=wait)) as reply:
                if reply.status == 401:
                    raise HouseError("Boma's token has to belong to a Home Assistant administrator.")
                try:
                    data = await reply.json(content_type=None)
                except ValueError:
                    data = {}
                if reply.status == 404:
                    raise NoLongerThere("That no longer exists in Home Assistant.")
                if reply.status == 400 and isinstance(data, dict) and data.get("errors"):
                    return data
                if reply.status == 504:  # Home Assistant waited for a device, and none answered
                    raise HouseError("Nothing answered in time. Check that the device is on and near, or on the same network, "
                                     "and try again.")
                if reply.status >= 400:
                    message = data.get("message") if isinstance(data, dict) else None
                    raise HouseError(f"Home Assistant said: {message or f'error {reply.status}'}")
                return data
        except TimeoutError:
            raise HouseError("Home Assistant took too long to answer.") from None
        except aiohttp.ClientError:
            raise HouseError("The connection to Home Assistant was lost.") from None

    async def upload(self, name: str, data: bytes) -> str:
        """Hand Home Assistant a file that a set-up asked for, and get back what to call it."""
        await self._connect()
        assert self._session
        form = aiohttp.FormData()
        form.add_field("file", data, filename=name, content_type="application/octet-stream")
        try:
            async with self._session.post(f"{self._url}/api/file_upload", data=form,
                                          timeout=aiohttp.ClientTimeout(total=60)) as reply:
                if reply.status >= 400:
                    raise HouseError("Home Assistant didn't accept that file.")
                return (await reply.json())["file_id"]
        except (aiohttp.ClientError, TimeoutError):
            raise HouseError("The connection to Home Assistant was lost.") from None

    def forget_names(self) -> None:
        """Something was added or removed, so read the names of devices and rooms again."""
        self._registry = None

    async def close(self) -> None:
        if self._ws:
            await self._ws.close()
        if self._reader:
            self._reader.cancel()
        if self._session:
            await self._session.close()

    # --- devices ------------------------------------------------------

    async def _registries(self) -> tuple[dict, dict, dict, dict]:
        """Names of rooms and floors, and which room each device is in. These change rarely."""
        if self._registry and time.monotonic() - self._registry[0] < 15:
            return self._registry[1]
        entities, devices, areas, floors = await asyncio.gather(
            *(self.ask(f"config/{name}_registry/list") for name in ("entity", "device", "area", "floor")))
        found = ({e["entity_id"]: e for e in entities}, {d["id"]: d for d in devices},
                 {a["area_id"]: a for a in areas}, {f["floor_id"]: f["name"] for f in floors})
        self._registry = (time.monotonic(), found)
        return found

    async def devices(self) -> list[Device]:
        states, (entities, hardware, areas, floors) = await asyncio.gather(self.ask("get_states"), self._registries())
        found = []
        for s in states:
            entity_id, attributes = s["entity_id"], s["attributes"]
            kind, entry = entity_id.partition(".")[0], entities.get(entity_id) or {}
            device_class = attributes.get("device_class")
            if entry.get("entity_category") or entry.get("hidden_by"):
                continue
            if not (kind in COMMANDS or kind in ("person", "binary_sensor", "weather", "camera") or entity_id in ("sun.sun", "zone.home")
                    or (kind == "sensor" and device_class in SENSOR_CLASSES)):
                continue
            if isinstance(attributes.get("entity_id"), (list, tuple)) and kind not in ("light", "scene"):
                continue  # a group can hide a risky device behind a harmless name
            area = areas.get(entry.get("area_id") or hardware.get(entry.get("device_id"), {}).get("area_id")) or {}
            name = "People at home" if entity_id == "zone.home" else attributes.get("friendly_name") or _name_of(
                entry, hardware.get(entry.get("device_id"), {})) or entity_id
            found.append(Device(entity_id, name, kind, s["state"], area.get("name"), floors.get(area.get("floor_id")),
                                device_class, _details(kind, attributes)))
        return found

    async def perform(self, device: Device, action: Action) -> None:
        domain, service, data = to_service(device, action)
        await self.ask("call_service", wait=30, domain=domain, service=service, service_data=data,
                        target={"entity_id": [device.id]})

    # --- rules --------------------------------------------------------

    @staticmethod
    def _own(rule_id: str) -> str:
        if not re.fullmatch(rf"{PREFIX}[a-z0-9]+", rule_id):
            raise HouseError("Boma only changes rules it made itself.")
        return rule_id

    async def _automations(self) -> dict[str, dict[str, Any]]:
        return {s["attributes"]["id"]: s for s in await self.ask("get_states")
                if s["entity_id"].startswith("automation.") and str(s["attributes"].get("id", "")).startswith(PREFIX)}

    async def _automation(self, rule_id: str) -> str:
        saved = (await self._automations()).get(self._own(rule_id))
        if saved is None:
            raise HouseError("That rule no longer exists.")
        return saved["entity_id"]

    async def rules(self) -> list[SavedRule]:
        saved = await self._automations()
        configs = await asyncio.gather(*(self.http("GET", f"automation/config/{i}") for i in saved),
                                       return_exceptions=True)
        return [
            SavedRule(rule_id, state["attributes"].get("friendly_name", rule_id),
                      [line.rstrip(".") for line in re.split(r"\. (?=[A-Z])", config.get("description") or "") if line],
                      state["state"] == "on", state["attributes"].get("last_triggered"))
            for (rule_id, state), config in zip(saved.items(), configs) if isinstance(config, dict)
        ]

    async def save_rule(self, rule_id: str, rule: Rule) -> None:
        body = to_home_assistant(rule, {d.id: d for d in await self.devices()})
        await self.http("POST", f"automation/config/{self._own(rule_id)}", body)
        for _ in range(20):
            state = (await self._automations()).get(rule_id)
            if state and state["attributes"].get("friendly_name") == rule.name:
                if state["state"] == "unavailable":
                    raise HouseError("Home Assistant saved the rule but can't run it.")
                # Home Assistant remembers "paused" by name, even from a rule deleted long ago.
                await self.set_rule_enabled(rule_id, True)
                return
            await asyncio.sleep(0.25)
        raise HouseError("Home Assistant saved the rule but didn't start it. Its configuration needs the line "
                         "'automation: !include automations.yaml'.")

    async def _automation_service(self, rule_id: str, service: str) -> None:
        await self.ask("call_service", domain="automation", service=service, service_data={},
                        target={"entity_id": [await self._automation(rule_id)]})

    async def set_rule_enabled(self, rule_id: str, enabled: bool) -> None:
        await self._automation_service(rule_id, "turn_on" if enabled else "turn_off")

    async def run_rule(self, rule_id: str) -> None:
        await self._automation_service(rule_id, "trigger")

    async def delete_rule(self, rule_id: str) -> None:
        await self.http("DELETE", f"automation/config/{self._own(rule_id)}")

    # --- new devices --------------------------------------------------

    async def new_devices(self) -> list[NewDevice]:
        found = []
        for flow in await self.ask("config_entries/flow/progress"):
            context = flow.get("context") or {}
            if context.get("source") not in FOUND_BY:
                continue
            maker = flow["handler"].replace("_", " ").capitalize()
            named = context.get("title_placeholders") or {}
            found.append(NewDevice(flow["flow_id"], str(named.get("name") or next(iter(named.values()), maker)), maker,
                                   FOUND_BY[context["source"]]))
        return found

    async def add_device(self, new_device_id: str) -> str:
        name = next((n.name for n in await self.new_devices() if n.id == new_device_id), None)
        if name is None:
            raise HouseError("That device is no longer nearby.")
        path = f"config_entries/flow/{new_device_id}"
        step = await self.http("GET", path)
        for _ in range(4):
            if step.get("type") == "create_entry":
                self.forget_names()
                return step.get("title") or name
            if step.get("type") == "abort":
                raise HouseError(f"{name} couldn't be added: {str(step.get('reason')).replace('_', ' ')}.")
            if step.get("type") != "form" or step.get("data_schema") or step.get("errors"):
                break
            step = await self.http("POST", path, {})
        raise NeedsMore(NEEDS_MORE.format(name=name))
