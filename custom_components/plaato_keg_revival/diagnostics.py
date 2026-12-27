"""The file people can attach to a bug report. Leaves out the token."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_TOKEN
from .coordinator import KegConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: KegConfigEntry
) -> dict[str, Any]:
    """Return everything known about one scale."""
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_TOKEN}),
        "connected": coordinator.connected,
        "device": coordinator.device_info,
        "pins": {str(k): v for k, v in sorted(coordinator.keg.pins.items())},
        "settings": coordinator.keg.settings.as_dict(),
    }
