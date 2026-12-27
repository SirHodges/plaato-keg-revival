"""Settings that are numbers."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfMass,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KegConfigEntry
from .entity import KegEntity


@dataclass(frozen=True, kw_only=True)
class KegNumberDescription(NumberEntityDescription):
    """Describes a number."""

    setting: str


NUMBERS = (
    KegNumberDescription(
        key="empty_keg",
        setting="empty_keg_kg",
        device_class=NumberDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        native_min_value=0,
        native_max_value=30,
        native_step=0.01,
    ),
    KegNumberDescription(
        key="keg_size",
        setting="keg_size_l",
        device_class=NumberDeviceClass.VOLUME_STORAGE,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        native_min_value=1,
        native_max_value=60,
        native_step=0.1,
    ),
    KegNumberDescription(
        key="density",
        setting="density",
        native_unit_of_measurement="kg/L",
        native_min_value=0.9,
        native_max_value=1.2,
        native_step=0.001,
    ),
    KegNumberDescription(
        key="low_level",
        setting="low_percent",
        native_unit_of_measurement=PERCENTAGE,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KegConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the number settings."""
    async_add_entities(KegNumber(entry.runtime_data, item) for item in NUMBERS)


class KegNumber(KegEntity, NumberEntity):
    """A setting that is a number."""

    entity_description: KegNumberDescription
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        """Return the setting."""
        settings = self.coordinator.keg.settings
        return getattr(settings, self.entity_description.setting)

    async def async_set_native_value(self, value: float) -> None:
        """Change the setting."""
        settings = self.coordinator.keg.settings
        setattr(settings, self.entity_description.setting, value)
        self.coordinator.changed()
