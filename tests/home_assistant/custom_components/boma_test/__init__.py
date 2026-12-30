"""Announces two made-up Bluetooth devices, the way a real integration does when it finds one."""

from aiohttp import web
from homeassistant import config_entries
from homeassistant.helpers import config_validation as cv, discovery_flow
from homeassistant.helpers.http import HomeAssistantView

DOMAIN = "boma_test"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


class SignedInView(HomeAssistantView):
    """The maker's page sends people back here once they have signed in."""

    url, name, requires_auth = "/api/boma_test/back", "boma_test", False

    async def get(self, request):
        await request.app["hass"].config_entries.flow.async_configure(request.query["flow"], {})
        return web.Response(text="Signed in")


async def async_setup(hass, config):
    hass.http.register_view(SignedInView())
    for name, pin in (("Test Lamp", False), ("Test Lock", True)):
        discovery_flow.async_create_flow(
            hass, DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data={"name": name, "pin": pin})
    return True


async def async_setup_entry(hass, entry):
    return True


async def async_unload_entry(hass, entry):
    return True
