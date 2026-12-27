"""Connects one scale to its Home Assistant entities."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .keg import Keg, Settings
from .protocol import Message
from .server import ScaleHandler

type KegConfigEntry = ConfigEntry[KegCoordinator]

STORAGE_VERSION = 1
SAVE_DELAY = 5
# Wi-Fi hiccups shorter than this many seconds are ignored.
OFFLINE_DELAY = 60


def storage(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return where one scale's settings and totals are saved."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


class KegCoordinator(ScaleHandler):
    """Holds the state of one scale and tells entities when it changes."""

    def __init__(self, hass: HomeAssistant, entry: KegConfigEntry) -> None:
        """Set up without any readings."""
        self.entry = entry
        self.keg = Keg()
        self.connected = False
        self.device_info: dict[str, str] = {}
        self._store = storage(hass, entry.entry_id)
        self._listeners: set[CALLBACK_TYPE] = set()
        self._cancel_offline: CALLBACK_TYPE | None = None
        self._hass = hass

    async def async_load(self) -> None:
        """Load saved settings."""
        self.keg = Keg(Settings.from_dict(await self._store.async_load()))

    async def async_save(self) -> None:
        """Save settings now."""
        await self._store.async_save(self.keg.settings.as_dict())

    @callback
    def changed(self) -> None:
        """Save settings soon and update the entities."""
        self._store.async_delay_save(self.keg.settings.as_dict, SAVE_DELAY)
        self.notify()

    @callback
    def notify(self) -> None:
        """Update the entities."""
        for listener in list(self._listeners):
            listener()

    @callback
    def listen(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Call listener on every change. Returns a function to stop."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    # Called by the server

    @callback
    def on_connect(self) -> None:
        """Handle the scale connecting."""
        self.stop_waiting()
        if self.connected:
            self.keg.resume()
        else:
            self.keg.reset_readings()
        self.connected = True
        self.notify()

    @callback
    def on_disconnect(self) -> None:
        """Handle the scale going away, if it doesn't come straight back."""
        self.stop_waiting()
        self._cancel_offline = async_call_later(
            self._hass, OFFLINE_DELAY, self._offline
        )
        self.keg.pouring = False
        self.notify()

    @callback
    def _offline(self, now: datetime) -> None:
        self._cancel_offline = None
        self.keg.reset_readings()
        self.connected = False
        self.notify()

    @callback
    def stop_waiting(self) -> None:
        """Stop waiting for the scale to come back."""
        if self._cancel_offline:
            self._cancel_offline()
            self._cancel_offline = None

    @callback
    def on_messages(self, messages: list[Message]) -> None:
        """Handle messages from the scale."""
        now = dt_util.utcnow()
        pours = self.keg.settings.pours
        for message in messages:
            if reading := message.pin_write():
                self.keg.update(*reading, now)
            elif info := message.device_info():
                self.device_info.update(info)
        if self.keg.settings.pours != pours:
            self.changed()
        else:
            self.notify()
