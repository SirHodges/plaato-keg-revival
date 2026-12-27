"""Buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import KegConfigEntry
from .entity import KegEntity, ReadingEntity

NEW_KEG = ButtonEntityDescription(key="new_keg")
ZERO = ButtonEntityDescription(key="zero", entity_category=EntityCategory.CONFIG)
WEIGH_EMPTY = ButtonEntityDescription(
    key="weigh_empty_keg", entity_category=EntityCategory.CONFIG
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KegConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            NewKegButton(coordinator, NEW_KEG),
            ZeroButton(coordinator, ZERO),
            WeighEmptyButton(coordinator, WEIGH_EMPTY),
        ]
    )


class NewKegButton(KegEntity, ButtonEntity):
    """Resets the totals for a fresh keg."""

    async def async_press(self) -> None:
        """Start a new keg."""
        self.coordinator.keg.start_new_keg(dt_util.utcnow())
        self.coordinator.changed()


class ZeroButton(ReadingEntity, ButtonEntity):
    """Treats the present weight as an empty scale."""

    async def async_press(self) -> None:
        """Zero the scale."""
        if not self.coordinator.keg.zero():
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_weight"
            )
        self.coordinator.changed()


class WeighEmptyButton(ReadingEntity, ButtonEntity):
    """Uses the present weight as the weight of the empty keg."""

    async def async_press(self) -> None:
        """Weigh the empty keg."""
        if not self.coordinator.keg.weigh_empty_keg():
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_keg"
            )
        self.coordinator.changed()
