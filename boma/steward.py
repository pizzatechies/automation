"""The gatekeeper. Everything that changes the house, from the AI or from a person, goes through here."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Any, Literal

from .catalog import Action, check, confirmed, describe, label
from .house import Device, House, HouseError, NeedsMore
from .rules import Rule, describe_rule, problems, state_words
from .store import Approval, Store

AI = "Boma AI"
DEVICE_TTL = 5 * 60
OTHER_TTL = 24 * 3600


@dataclass
class Report:
    what: str
    status: Literal["done", "unconfirmed", "waiting", "refused", "failed"]
    detail: str = ""
    approval_id: str | None = None


class Steward:
    def __init__(self, house: House, store: Store, settle: float = 4.0) -> None:
        self.house, self.store, self._settle = house, store, settle
        self._news: list[str] = []

    # --- the off switch -----------------------------------------------

    @property
    def ai_enabled(self) -> bool:
        return self.store.get("ai_enabled", True)

    def set_ai(self, enabled: bool) -> None:
        self.store.set("ai_enabled", enabled)
        self.store.log("You", f"Turned the AI {'on' if enabled else 'off'}", "Done")
        if not enabled:
            for approval in self.store.waiting():
                if approval.who == AI and self.store.claim(approval.id):
                    self.store.finish(approval.id, "declined", "The AI was turned off")
                    self.store.log("You", approval.title, "Declined: the AI was turned off")

    # --- looking ------------------------------------------------------

    async def _devices(self) -> dict[str, Device]:
        return {d.id: d for d in await self.house.devices()}

    async def device(self, device_id: str) -> Device:
        device = (await self._devices()).get(device_id)
        if device is None:
            raise HouseError("That device is no longer in the house.")
        return device

    def approvals(self) -> list[Approval]:
        for late in self.store.expire():
            self.store.log(late.who, late.title, "Not done: nobody answered in time")
            self._news.append(f"Nobody answered in time, so this was not done: {late.title}.")
        return self.store.waiting()

    def take_news(self) -> list[str]:
        """What happened to earlier requests since the AI last heard."""
        self.approvals()
        news, self._news = self._news, []
        return news

    # --- doing --------------------------------------------------------

    async def act(self, actions: list[Action], who: str) -> list[Report]:
        """Run what is safe, ask about what isn't, and report what the devices really did."""
        devices = await self._devices()
        reports: list[Report | None] = [None] * len(actions)
        ready: dict[str, list[int]] = {}
        for i, action in enumerate(actions):
            device = devices.get(action.device_id)
            if device is None:
                reports[i] = Report(action.device_id, "refused", f"There is no device with the id {action.device_id}.")
                continue
            verdict = check(device, action)
            if verdict.level == "refuse":
                reports[i] = Report(label(device), "refused", verdict.reason)
                self.store.log(who, f"{action.command.replace('_', ' ').capitalize()} {label(device)}",
                               f"Refused: {verdict.reason}")
            elif verdict.level == "ask":
                what = describe(device, action)
                reports[i] = self._ask("device", what, [f"Asking because {verdict.reason}."],
                                       {"action": action.model_dump(exclude_none=True)}, DEVICE_TTL, who)
            else:
                ready.setdefault(action.device_id, []).append(i)

        async def one_device(device_id: str, indexes: list[int]) -> None:
            for i in indexes:  # commands for the same device keep their order
                reports[i] = await self._perform(devices[device_id], actions[i])

        await asyncio.gather(*(one_device(d, indexes) for d, indexes in ready.items()))
        await self._settle_all([(i, actions[i]) for ids in ready.values() for i in ids[-1:]], reports)
        for indexes in ready.values():
            for i in indexes:
                self._log(who, reports[i])  # type: ignore[arg-type]
        return reports  # type: ignore[return-value]

    async def _perform(self, device: Device, action: Action) -> Report:
        what = describe(device, action)
        try:
            await self.house.perform(device, action)
        except HouseError as error:
            return Report(what, "failed", str(error))
        return Report(what, "done")

    async def _settle_all(self, sent: list[tuple[int, Action]], reports: list[Report | None]) -> None:
        """Watch the devices for a moment; a command only counts as done once the device says so."""
        waiting = [(i, a) for i, a in sent if reports[i].status == "done"]  # type: ignore[union-attr]
        loop = asyncio.get_running_loop()
        end = loop.time() + self._settle
        while waiting:
            devices = await self._devices()
            waiting = [(i, a) for i, a in waiting
                       if a.device_id not in devices or confirmed(devices[a.device_id], a) is False]
            if not waiting:
                return
            if loop.time() >= end:
                for i, action in waiting:
                    device, report = devices.get(action.device_id), reports[i]
                    now = state_words(device, device.state) if device else "nothing"
                    report.status = "unconfirmed"  # type: ignore[union-attr]
                    report.detail = (  # type: ignore[union-attr]
                        f"the command was sent, but {device.name if device else 'the device'} still reports {now}")
                return
            await asyncio.sleep(min(0.4, self._settle / 3))

    def _log(self, who: str, report: Report) -> None:
        result = {
            "done": "Done",
            "unconfirmed": f"Sent, but not confirmed: {report.detail}",
            "failed": f"Failed: {report.detail}",
        }[report.status]
        self.store.log(who, report.what, result)

    # --- asking -------------------------------------------------------

    def _ask(self, kind: str, title: str, lines: list[str], payload: dict[str, object], ttl: float, who: str) -> Report:
        for earlier in self.approvals():
            if (earlier.kind, earlier.payload, earlier.who) == (kind, payload, who):
                return Report(title, "waiting", approval_id=earlier.id)
        approval = self.store.add_approval(kind, title, lines, payload, ttl, who)
        self.store.log(who, title, "Asked for your OK")
        return Report(title, "waiting", approval_id=approval.id)

    async def suggest_rule(self, rule: Rule, who: str, replaces: str | None = None) -> Report:
        devices = await self._devices()
        if wrong := problems(rule, devices):
            return Report(rule.name, "refused", " ".join(wrong))
        title = f"Save the rule “{rule.name}”"
        lines = describe_rule(rule, devices)
        if replaces:
            old = next((r for r in await self.house.rules() if r.id == replaces), None)
            if old is None:
                return Report(rule.name, "refused", f"There is no rule with the id {replaces}.")
            title = f"Change the rule “{old.name}”" + (f" to “{rule.name}”" if old.name != rule.name else "")
            if not old.enabled:
                lines.append("It is paused now, and this turns it back on")
        payload = {"rule": rule.model_dump(by_alias=True, exclude_none=True), "replaces": replaces}
        return self._ask("save_rule", title, lines, payload, OTHER_TTL, who)

    async def switch_rule(self, rule_id: str, on: bool, who: str) -> Report:
        rule = next((r for r in await self.house.rules() if r.id == rule_id), None)
        if rule is None:
            return Report(rule_id, "refused", f"There is no rule with the id {rule_id}.")
        report = Report(f"{'Turn on' if on else 'Pause'} the rule “{rule.name}”", "done")
        try:
            await self.house.set_rule_enabled(rule_id, on)
        except HouseError as error:
            report.status, report.detail = "failed", str(error)
        self._log(who, report)
        return report

    async def by_hand(self, what: str, doing: Awaitable[Any]) -> Report:
        """Something a person did themselves on the page, so it needs no further OK."""
        report = Report(what, "done")
        try:
            await doing
        except NeedsMore:
            raise
        except HouseError as error:
            report.status, report.detail = "failed", str(error)
        self._log("You", report)
        return report

    def connected(self, name: str) -> None:
        """Only the name is kept. What was typed to connect it is never written down."""
        self.store.log("You", f"Connect {name}", "Done")

    async def suggest_delete_rule(self, rule_id: str, who: str) -> Report:
        rule = next((r for r in await self.house.rules() if r.id == rule_id), None)
        if rule is None:
            return Report(rule_id, "refused", f"There is no rule with the id {rule_id}.")
        return self._ask("delete_rule", f"Delete the rule “{rule.name}”", rule.lines, {"id": rule_id}, OTHER_TTL, who)

    async def suggest_add_device(self, new_id: str, who: str) -> Report:
        new = next((n for n in await self.house.new_devices() if n.id == new_id), None)
        if new is None:
            return Report(new_id, "refused", "That device is no longer nearby.")
        return self._ask("add_device", f"Add {new.name}", [f"{new.maker}, found by {new.found_by}"], {"id": new_id},
                         OTHER_TTL, who)

    async def answer(self, approval_id: str, approve: bool) -> Approval:
        """A person's answer. This is the only way a waiting request can ever run."""
        self.approvals()
        approval = self.store.claim(approval_id)
        if approval is None:
            raise HouseError("That request was already answered, or it ran out of time.")
        if not approve:
            status, result = "declined", "Declined"
        else:
            try:
                status, result = await self._carry_out(approval)
            except HouseError as error:
                status, result = "failed", f"Failed: {error}"
            except BaseException:
                self.store.finish(approval.id, "failed", "Something went wrong. Check the device.")
                raise
        self.store.log("You", approval.title, result)
        verb = "approved" if approve else "declined"
        self.store.say("note", f"You {verb}: {approval.title}." + (f" {result.rstrip('.')}." if approve else ""))
        self._news.append(f"The person {verb}: {approval.title}." + (f" Result: {result.rstrip('.')}." if approve else ""))
        return self.store.finish(approval.id, status, result)

    async def _carry_out(self, approval: Approval) -> tuple[str, str]:
        payload = approval.payload
        if approval.kind == "device":
            action = Action.model_validate(payload["action"])
            device = await self.device(action.device_id)
            verdict = check(device, action)
            if verdict.level == "refuse":
                raise HouseError(verdict.reason)
            reports: list[Report | None] = [await self._perform(device, action)]
            await self._settle_all([(0, action)], reports)
            report = reports[0]
            assert report
            if report.status == "done":
                return "done", "Done"
            prefix = "Failed" if report.status == "failed" else "Not confirmed"
            return report.status, f"{prefix}: {report.detail}"
        if approval.kind == "save_rule":
            rule = Rule.model_validate(payload["rule"])
            if wrong := problems(rule, await self._devices()):
                raise HouseError(" ".join(wrong))
            await self.house.save_rule(payload["replaces"] or f"boma_{secrets.token_hex(6)}", rule)
            return "done", "Saved"
        if approval.kind == "delete_rule":
            await self.house.delete_rule(payload["id"])
            return "done", "Deleted"
        if approval.kind == "add_device":
            return "done", f"Added {await self.house.add_device(payload['id'])}"
        raise HouseError("Boma doesn't know how to do that.")
