"""Adding a scale in Settings."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import secrets
from typing import Any

from homeassistant.components import network
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from . import SERVERS
from .const import CONF_PORT, CONF_TOKEN, DEFAULT_NAME, DEFAULT_PORT, DOMAIN

# The page the scale itself serves while it is in setup mode.
SCALE_SETUP_URL = "http://192.168.4.1"

PORT = vol.All(vol.Coerce(int), vol.Range(min=1024, max=65535))


class KegConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks for a name and port, then shows what to type into the scale."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with nothing filled in."""
        self._name = DEFAULT_NAME
        self._data: dict[str, Any] = {}

    async def _port_is_free(self, port: int) -> bool:
        if port in self.hass.data.get(SERVERS, {}):
            return True
        try:
            server = await asyncio.start_server(
                lambda reader, writer: writer.close(), "0.0.0.0", port
            )
        except OSError:
            return False
        server.close()
        return True

    async def _details(self, data: Mapping[str, Any]) -> dict[str, str]:
        address = await network.async_get_source_ip(self.hass)
        return {
            "host": address,
            "port": str(data[CONF_PORT]),
            "token": data[CONF_TOKEN],
            "setup_url": SCALE_SETUP_URL,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a name and port."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if await self._port_is_free(user_input[CONF_PORT]):
                self._name = user_input[CONF_NAME]
                self._data = {
                    CONF_PORT: user_input[CONF_PORT],
                    CONF_TOKEN: secrets.token_hex(16),
                }
                return await self.async_step_scale()
            errors[CONF_PORT] = "port_in_use"
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): cv.string,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): PORT,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_scale(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show what to type into the scale."""
        if user_input is not None:
            await self.async_set_unique_id(self._data[CONF_TOKEN])
            return self.async_create_entry(title=self._name, data=self._data)
        return self.async_show_form(
            step_id="scale",
            description_placeholders=await self._details(self._data),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the details again, and let the port be changed."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            port = user_input[CONF_PORT]
            if port == entry.data[CONF_PORT] or await self._port_is_free(port):
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PORT: port}
                )
            errors[CONF_PORT] = "port_in_use"
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {vol.Required(CONF_PORT, default=entry.data[CONF_PORT]): PORT}
            ),
            description_placeholders=await self._details(entry.data),
            errors=errors,
        )
