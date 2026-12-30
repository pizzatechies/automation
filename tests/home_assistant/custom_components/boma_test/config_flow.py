import voluptuous as vol
from homeassistant.config_entries import ConfigFlow


class BomaTestFlow(ConfigFlow, domain="boma_test"):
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
