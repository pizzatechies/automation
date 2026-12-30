"""What a house is, whichever one Boma is connected to."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .catalog import Action
    from .rules import Rule

OFFLINE = ("unavailable", "unknown")


class HouseError(Exception):
    """Something went wrong in the house. The message is shown to people as it is."""


class NoLongerThere(HouseError):
    """It was there before, but not any more."""


class NeedsMore(HouseError):
    """Only a person can finish this, on Boma's page."""


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    kind: str
    state: str
    room: str | None = None
    floor: str | None = None
    device_class: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def offline(self) -> bool:
        return self.state == "unavailable"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SavedRule:
    id: str
    name: str
    lines: list[str]
    enabled: bool
    last_ran: str | None = None


@dataclass(frozen=True)
class NewDevice:
    id: str
    name: str
    maker: str
    found_by: str


class Connecting(Protocol):
    """Connects smart home systems. A set-up is a page (a dict the browser draws) at a time, found again by its key."""

    address: str

    async def search(self, words: str) -> dict[str, Any]: ...
    async def connections(self) -> list[dict[str, Any]]: ...
    async def retry(self, id: str) -> None: ...
    async def disconnect(self, id: str) -> None: ...
    async def connect(self, id: str) -> dict[str, Any]: ...
    async def step(self, key: str, again: bool = False) -> dict[str, Any]: ...
    async def answer(self, key: str, answers: dict[str, Any]) -> dict[str, Any]: ...
    async def cancel(self, key: str) -> None: ...


class House(Protocol):
    name: str
    practice: bool
    connector: Connecting

    async def devices(self) -> list[Device]: ...
    async def perform(self, device: Device, action: Action) -> None: ...
    async def rules(self) -> list[SavedRule]: ...
    async def save_rule(self, rule_id: str, rule: Rule) -> None: ...
    async def set_rule_enabled(self, rule_id: str, enabled: bool) -> None: ...
    async def run_rule(self, rule_id: str) -> None: ...
    async def delete_rule(self, rule_id: str) -> None: ...
    async def new_devices(self) -> list[NewDevice]: ...
    async def add_device(self, new_device_id: str) -> str: ...
    async def close(self) -> None: ...
