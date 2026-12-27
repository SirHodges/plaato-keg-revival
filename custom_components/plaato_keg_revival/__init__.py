"""Plaato Keg Revival: use a Plaato Keg scale without Plaato's servers."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.util.hass_dict import HassKey

from .const import CONF_PORT, CONF_TOKEN, DOMAIN
from .coordinator import KegConfigEntry, KegCoordinator, storage
from .server import ScaleServer

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.TEXT,
]

# One listener per port, shared by every scale that uses that port.
SERVERS: HassKey[dict[int, ScaleServer]] = HassKey(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: KegConfigEntry) -> bool:
    """Set up one scale."""
    coordinator = KegCoordinator(hass, entry)
    await coordinator.async_load()
    entry.runtime_data = coordinator

    port: int = entry.data[CONF_PORT]
    servers = hass.data.setdefault(SERVERS, {})
    new_server = port not in servers
    server = servers.setdefault(port, ScaleServer(port))
    remove = server.add(entry.data[CONF_TOKEN], coordinator)
    if new_server:
        try:
            await server.start()
        except OSError as err:
            remove()
            servers.pop(port, None)
            raise ConfigEntryNotReady(
                f"Port {port} is already used by something else"
            ) from err

    async def disconnect() -> None:
        remove()
        coordinator.stop_waiting()
        if not server.in_use and servers.get(port) is server:
            del servers[port]
            await server.stop()
        await coordinator.async_save()

    entry.async_on_unload(disconnect)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KegConfigEntry) -> bool:
    """Unload one scale."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: KegConfigEntry) -> None:
    """Delete saved settings when a scale is removed."""
    await storage(hass, entry.entry_id).async_remove()
