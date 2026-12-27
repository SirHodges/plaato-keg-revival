"""Sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfMass,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import KegConfigEntry
from .entity import KegEntity
from .keg import PIN_FIRMWARE, Keg


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


@dataclass(frozen=True, kw_only=True)
class KegSensorDescription(SensorEntityDescription):
    """Describes a sensor."""

    value: Callable[[Keg], float | int | str | datetime | None]
    # False for values we remember, which stay valid without the scale.
    live: bool = True


SENSORS = (
    KegSensorDescription(
        key="remaining",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=1,
        value=lambda keg: keg.remaining_l,
    ),
    KegSensorDescription(
        key="remaining_percent",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value=lambda keg: keg.remaining_percent,
    ),
    KegSensorDescription(
        key="days_left",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        suggested_display_precision=0,
        value=lambda keg: keg.days_left(dt_util.utcnow()),
    ),
    KegSensorDescription(
        key="last_pour",
        device_class=SensorDeviceClass.VOLUME,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=2,
        value=lambda keg: keg.settings.last_pour_l,
        live=False,
    ),
    KegSensorDescription(
        key="last_pour_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda keg: _time(keg.settings.last_pour_at),
        live=False,
    ),
    KegSensorDescription(
        key="poured",
        device_class=SensorDeviceClass.VOLUME,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=1,
        value=lambda keg: keg.settings.poured_l,
        live=False,
    ),
    KegSensorDescription(
        key="pours",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda keg: keg.settings.pours,
        live=False,
    ),
    KegSensorDescription(
        key="tapped",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda keg: _time(keg.settings.tapped_at),
        live=False,
    ),
    KegSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value=lambda keg: keg.temperature_c,
    ),
    KegSensorDescription(
        key="weight",
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        suggested_display_precision=2,
        value=lambda keg: keg.weight_kg,
    ),
    KegSensorDescription(
        key="wifi",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda keg: keg.wifi_percent,
    ),
    KegSensorDescription(
        key="firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda keg: keg.pins.get(PIN_FIRMWARE),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KegConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(KegSensor(entry.runtime_data, item) for item in SENSORS)


class KegSensor(KegEntity, SensorEntity):
    """A sensor."""

    entity_description: KegSensorDescription

    @property
    def available(self) -> bool:
        """Return True if the value can be trusted."""
        return self.coordinator.connected or not self.entity_description.live

    @property
    def native_value(self) -> float | int | str | datetime | None:
        """Return the value."""
        value = self.entity_description.value(self.coordinator.keg)
        return round(value, 3) if isinstance(value, float) else value
