"""On and off sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import KegConfigEntry, KegCoordinator
from .entity import KegEntity


@dataclass(frozen=True, kw_only=True)
class KegBinarySensorDescription(BinarySensorEntityDescription):
    """Describes an on and off sensor."""

    value: Callable[[KegCoordinator], bool | None]
    live: bool = True


BINARY_SENSORS = (
    KegBinarySensorDescription(key="pouring", value=lambda c: c.keg.pouring),
    KegBinarySensorDescription(
        key="low",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value=lambda c: c.keg.low,
    ),
    KegBinarySensorDescription(key="keg_present", value=lambda c: c.keg.keg_present),
    KegBinarySensorDescription(
        key="leak",
        device_class=BinarySensorDeviceClass.MOISTURE,
        value=lambda c: c.keg.leak,
    ),
    KegBinarySensorDescription(
        key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda c: c.connected,
        live=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KegConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the on and off sensors."""
    async_add_entities(
        KegBinarySensor(entry.runtime_data, item) for item in BINARY_SENSORS
    )


class KegBinarySensor(KegEntity, BinarySensorEntity):
    """An on and off sensor."""

    entity_description: KegBinarySensorDescription

    @property
    def available(self) -> bool:
        """Return True if the value can be trusted."""
        return self.coordinator.connected or not self.entity_description.live

    @property
    def is_on(self) -> bool | None:
        """Return the value."""
        return self.entity_description.value(self.coordinator)
