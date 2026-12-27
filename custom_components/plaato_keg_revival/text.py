"""What is in the keg."""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KegConfigEntry
from .entity import KegEntity

CONTENTS = TextEntityDescription(key="contents", native_max=100)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KegConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the contents label."""
    async_add_entities([KegContents(entry.runtime_data, CONTENTS)])


class KegContents(KegEntity, TextEntity):
    """A free text label for what is in the keg."""

    @property
    def native_value(self) -> str:
        """Return the label."""
        return self.coordinator.keg.settings.contents

    async def async_set_value(self, value: str) -> None:
        """Change the label."""
        self.coordinator.keg.settings.contents = value.strip()
        self.coordinator.changed()
