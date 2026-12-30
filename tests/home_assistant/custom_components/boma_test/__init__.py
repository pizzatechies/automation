"""Announces two made-up Bluetooth devices, the way a real integration does when it finds one."""

from homeassistant import config_entries
from homeassistant.helpers import config_validation as cv, discovery_flow

DOMAIN = "boma_test"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)


async def async_setup(hass, config):
    for name, pin in (("Test Lamp", False), ("Test Lock", True)):
        discovery_flow.async_create_flow(
            hass, DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data={"name": name, "pin": pin})
    return True


async def async_setup_entry(hass, entry):
    return True


async def async_unload_entry(hass, entry):
    return True
