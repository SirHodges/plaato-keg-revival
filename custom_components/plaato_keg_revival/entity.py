"""What every Plaato Keg Revival entity has in common."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription

from .const import DOMAIN
from .coordinator import KegCoordinator


class KegEntity(Entity):
    """An entity that updates whenever its scale does."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, coordinator: KegCoordinator, description: EntityDescription
    ) -> None:
        """Attach the entity to its scale."""
        self.coordinator = coordinator
        self.entity_description = description
        self._attr_translation_key = description.key
        entry = coordinator.entry
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Plaato",
            model="Keg",
        )

    async def async_added_to_hass(self) -> None:
        """Start listening for changes."""
        self.async_on_remove(self.coordinator.listen(self.async_write_ha_state))


class ReadingEntity(KegEntity):
    """An entity that only means something while the scale is connected."""

    @property
    def available(self) -> bool:
        """Return True while the scale is connected."""
        return self.coordinator.connected
