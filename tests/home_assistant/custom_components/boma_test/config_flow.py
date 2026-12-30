"""A made-up system whose set-up asks every kind of question a real one can."""

import asyncio
import json

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector as ask

KINDS = vol.Schema({
    vol.Required("host", default="10.0.0.2"): str,
    vol.Required("password"): str,
    vol.Required("port", default=80): int,
    vol.Optional("note"): ask.TextSelector(ask.TextSelectorConfig(multiline=True)),
    vol.Required("region"): ask.SelectSelector(ask.SelectSelectorConfig(options=["eu", "us"], translation_key="region")),
    vol.Optional("name_it", description={"suggested_value": "Mine"}): ask.SelectSelector(
        ask.SelectSelectorConfig(options=["Hub", "Bridge"], custom_value=True)),
    vol.Optional("rooms", default=["hall"]): ask.SelectSelector(
        ask.SelectSelectorConfig(options=["hall", "lounge", "study"], multiple=True)),
    vol.Required("old_list"): vol.In({1: "One", 2: "Two"}),
    vol.Optional("level", default=5): ask.NumberSelector(ask.NumberSelectorConfig(min=0, max=10, step=0.5)),
    vol.Optional("secure", default=True): bool,
    vol.Required("country"): ask.CountrySelector(),
    vol.Optional("every", default={"minutes": 5}): ask.DurationSelector(),
    vol.Optional("place"): ask.LocationSelector(),
    vol.Optional("lamp"): ask.EntitySelector(ask.EntitySelectorConfig(domain="light")),
    vol.Optional("odd"): ask.ObjectSelector(),  # Boma can't ask this, and it doesn't have to
    vol.Required("more"): section(vol.Schema({vol.Required("channel", default=11): int, vol.Optional("tag"): str}),
                                  {"collapsed": True}),
})


class BomaTestFlow(ConfigFlow, domain="boma_test"):
    task = None

    async def async_step_bluetooth(self, info):
        self.info = info
        await self.async_set_unique_id(info["name"])
        self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": info["name"]}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title=self.info["name"], data={})
        schema = vol.Schema({vol.Required("pin"): str}) if self.info["pin"] else vol.Schema({})
        return self.async_show_form(step_id="confirm", data_schema=schema)

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id="user", menu_options=["kinds", "account", "slow", "picture", "odd", "full"])

    async def async_step_kinds(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input["password"] == "wrong":
                errors["base"] = "invalid_auth"
            elif user_input["more"]["channel"] == 1:
                errors["channel"] = "taken"
            else:
                user_input["password"] = "*" * len(user_input["password"])
                return self.async_create_entry(title=json.dumps(user_input, sort_keys=True), data={})
        return self.async_show_form(step_id="kinds", data_schema=self.add_suggested_values_to_schema(KINDS, user_input),
                                    errors=errors, description_placeholders={"model": "Test 3000"})

    async def async_step_account(self, user_input=None):
        if user_input is not None:
            return self.async_external_step_done(next_step_id="finish")
        return self.async_external_step(step_id="account", url=f"http://127.0.0.1:8199/api/boma_test/back?flow={self.flow_id}")

    async def async_step_slow(self, user_input=None):
        if self.task is None:
            self.task = self.hass.async_create_task(asyncio.sleep(2))
        if self.task.done():
            return self.async_show_progress_done(next_step_id="finish")
        return self.async_show_progress(step_id="slow", progress_action="looking", progress_task=self.task,
                                        description_placeholders={"code": "ABCD-1234"})

    async def async_step_picture(self, user_input=None):
        if user_input is not None:
            return await self.async_step_finish()
        return self.async_show_form(step_id="picture", data_schema=vol.Schema({
            vol.Optional("qr"): ask.QrCodeSelector(ask.QrCodeSelectorConfig(data="boma--qrLogin?token=1"))}))

    async def async_step_odd(self, user_input=None):
        return self.async_show_form(step_id="odd", data_schema=vol.Schema({vol.Required("thing"): ask.ObjectSelector()}))

    async def async_step_full(self, user_input=None):
        return self.async_abort(reason="full", description_placeholders={"count": "3"})

    async def async_step_finish(self, user_input=None):
        return self.async_create_entry(title="Finished", data={})
