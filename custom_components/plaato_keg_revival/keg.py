"""Turns raw scale readings into what is in the keg.

No Home Assistant code in here, so it can be tested on its own. All weights
are kilograms and all volumes are litres.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta
import math
from statistics import median
from typing import Any

LB_TO_KG = 0.45359237
GAL_TO_L = 3.785411784

# A drop in weight smaller than this is noise. Larger than this, somebody
# lifted the keg.
MIN_POUR_KG = 0.025
MAX_POUR_KG = 3.0
# The weight we show only moves when it changes by at least this much, so it
# doesn't flicker as the scale wobbles by 10 g.
SHOWN_STEP_KG = 0.025
# Weight that went missing while the scale was briefly offline counts as a pour
# from here up. Higher, because a scale that restarted drifts at first.
MIN_MISSED_POUR_KG = 0.15
# A bigger jump than this between readings means the load was changed.
STEADY_KG = 0.1
# Anything lighter than this is an empty scale.
MIN_KEG_KG = 1.0
# No real scale reading is outside this range.
MAX_WEIGHT_KG = 200.0

# The days left estimate needs a little history to mean anything.
ESTIMATE_MIN_AGE = timedelta(days=1)
ESTIMATE_MIN_POURED_L = 0.5

PIN_POURING = 49
PIN_AMOUNT_LEFT = 51
PIN_TEMPERATURE = 56
PIN_FINAL_GRAVITY = 66
PIN_UNIT = 71
PIN_AMOUNT_UNIT = 74
PIN_TEMPERATURE_UNIT = 80
PIN_WIFI = 81
PIN_LEAK = 83
PIN_FIRMWARE = 93


@dataclass(slots=True)
class Settings:
    """What the user told us, and the running totals. Saved to disk."""

    contents: str = ""
    empty_keg_kg: float = 0.0
    keg_size_l: float = 19.0
    density: float = 1.0
    low_percent: float = 10.0
    zero_kg: float = 0.0
    tapped_at: str | None = None
    poured_l: float = 0.0
    pours: int = 0
    last_pour_l: float | None = None
    last_pour_at: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> Settings:
        """Load saved settings, ignoring anything unknown."""
        known = {field.name for field in fields(cls)}
        return cls(**{k: v for k, v in (data or {}).items() if k in known})

    def as_dict(self) -> dict[str, Any]:
        """Return the settings ready to save."""
        return asdict(self)


def _number(value: str) -> float | None:
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


class Keg:
    """The state of one keg on one scale."""

    def __init__(self, settings: Settings | None = None) -> None:
        """Start with no readings."""
        self.settings = settings or Settings()
        self.pins: dict[int, str] = {}
        self.pouring = False
        self._active = False
        self._recent: deque[float] = deque(maxlen=5)
        self._before: float | None = None
        self._cancelled = False
        self._resuming = False
        self._shown: float | None = None

    # Readings from the scale

    def reset_readings(self) -> None:
        """Forget readings when the scale connects or disconnects."""
        self.pins.clear()
        self.pouring = False
        self._active = False
        self._recent.clear()
        self._before = None
        self._cancelled = False
        self._resuming = False
        self._shown = None

    def resume(self) -> None:
        """Carry on after the scale was offline for a moment.

        The first weight it sends is compared with the last one before it went
        away, so a pour isn't lost because the connection was.
        """
        if not self._active or self._before is None:
            self._before = median(self._recent) if self._recent else None
            self._cancelled = False
        self.pouring = False
        self._active = True
        self._resuming = True

    def update(self, pin: int, value: str, now: datetime) -> None:
        """Take one reading from the scale."""
        self.pins[pin] = value
        if pin == PIN_AMOUNT_LEFT and self._resuming:
            self._resuming = False
            self._set_active(False, now, MIN_MISSED_POUR_KG)
        elif pin == PIN_POURING:
            if not self._resuming:
                self._set_active((_number(value) or 0) != 0, now)
        elif pin == PIN_AMOUNT_LEFT or (pin == PIN_AMOUNT_UNIT and not self._recent):
            # On connecting, the scale sends the weight before its unit.
            self._weight_changed()
        self._refresh_shown()

    @property
    def _scale_gravity(self) -> float:
        """The final gravity set in the scale. It reports 1.010 as 1010."""
        gravity = _number(self.pins.get(PIN_FINAL_GRAVITY, "")) or 1.0
        if gravity > 100:
            gravity /= 1000
        return gravity if 0.9 <= gravity <= 1.2 else 1.0

    @property
    def raw_kg(self) -> float | None:
        """Weight the scale reports, before our own zero correction."""
        value = _number(self.pins.get(PIN_AMOUNT_LEFT, ""))
        unit = self.pins.get(PIN_AMOUNT_UNIT, "").strip().lower()
        if value is None or not unit:
            return None
        # In volume mode the scale has divided the weight by its own final
        # gravity setting, so undo that to get the weight back.
        if unit.startswith("lb"):
            value *= LB_TO_KG
        elif unit.startswith("gal"):
            value *= GAL_TO_L * self._scale_gravity
        elif unit.startswith("l"):
            value *= self._scale_gravity
        elif not unit.startswith("kg"):
            return None
        return value if abs(value) <= MAX_WEIGHT_KG else None

    @property
    def _weight(self) -> float | None:
        """Weight on the scale, exactly as it last reported it."""
        raw = self.raw_kg
        return None if raw is None else raw - self.settings.zero_kg

    @property
    def weight_kg(self) -> float | None:
        """Weight on the scale including the keg, without the wobble."""
        return self._shown

    def _refresh_shown(self, exact: bool = False) -> None:
        """Update the weight we show, unless it only wobbled."""
        weight = self._weight
        if (
            exact
            or weight is None
            or self._shown is None
            or abs(weight - self._shown) >= SHOWN_STEP_KG - 0.0001
        ):
            self._shown = weight

    def _set_active(
        self, active: bool, now: datetime, minimum: float = MIN_POUR_KG
    ) -> None:
        """Handle the scale saying that its weight is or isn't changing."""
        if active == self._active:
            return
        self._active = active
        if active:
            self._before = median(self._recent) if self._recent else None
            self._cancelled = False
            return
        self._finish_pour(now, minimum)
        self.pouring = False
        self._before = None
        self._recent.clear()
        if (weight := self._weight) is not None:
            self._recent.append(weight)

    def _weight_changed(self) -> None:
        weight = self._weight
        if weight is None:
            return
        if not self._active:
            if self._recent and abs(weight - self._recent[-1]) > STEADY_KG:
                self._recent.clear()
            self._recent.append(weight)
            return
        if self._before is None:
            return
        drop = self._before - weight
        # The keg was lifted or swapped, or something was put on the scale.
        if drop > MAX_POUR_KG or drop < -MIN_POUR_KG * 2:
            self._cancelled = True
        self.pouring = not self._cancelled and drop >= MIN_POUR_KG - 0.0001

    def _finish_pour(self, now: datetime, minimum: float) -> None:
        weight = self._weight
        if self._before is None or weight is None or self._cancelled:
            return
        if self._before < MIN_KEG_KG:
            return
        drop = self._before - weight
        if not minimum - 0.0001 <= drop <= MAX_POUR_KG:
            return
        self._refresh_shown(exact=True)
        litres = drop / self.settings.density
        self.settings.last_pour_l = round(litres, 3)
        self.settings.last_pour_at = now.isoformat()
        self.settings.poured_l = round(self.settings.poured_l + litres, 3)
        self.settings.pours += 1

    # What is in the keg

    @property
    def keg_present(self) -> bool | None:
        """Return True if there is a keg on the scale."""
        weight = self.weight_kg
        if weight is None:
            return None
        return weight >= max(MIN_KEG_KG, self.settings.empty_keg_kg * 0.5)

    @property
    def remaining_l(self) -> float | None:
        """Litres left in the keg."""
        weight = self.weight_kg
        if weight is None or not self.keg_present:
            return None
        return max(0.0, (weight - self.settings.empty_keg_kg) / self.settings.density)

    @property
    def remaining_percent(self) -> float | None:
        """How full the keg is."""
        remaining = self.remaining_l
        if remaining is None or self.settings.keg_size_l <= 0:
            return None
        return min(100.0, remaining / self.settings.keg_size_l * 100)

    @property
    def low(self) -> bool | None:
        """Return True if the keg is running low."""
        percent = self.remaining_percent
        return None if percent is None else percent <= self.settings.low_percent

    def days_left(self, now: datetime) -> float | None:
        """Estimate the days left from the average use of this keg."""
        remaining = self.remaining_l
        if remaining is None or self.settings.tapped_at is None:
            return None
        age = now - datetime.fromisoformat(self.settings.tapped_at)
        if age < ESTIMATE_MIN_AGE or self.settings.poured_l < ESTIMATE_MIN_POURED_L:
            return None
        return remaining / (self.settings.poured_l / (age / timedelta(days=1)))

    @property
    def temperature_c(self) -> float | None:
        """Temperature reported by the scale."""
        value = _number(self.pins.get(PIN_TEMPERATURE, ""))
        if value is None:
            return None
        unit = self.pins.get(PIN_TEMPERATURE_UNIT, "")
        if "F" in unit or (not unit and self.pins.get(PIN_UNIT) == "2"):
            return (value - 32) / 1.8
        return value

    @property
    def wifi_percent(self) -> float | None:
        """Wi-Fi signal strength."""
        return _number(self.pins.get(PIN_WIFI, ""))

    @property
    def leak(self) -> bool | None:
        """Return True if the scale reports a leak."""
        value = _number(self.pins.get(PIN_LEAK, ""))
        return None if value is None else value != 0

    # Things the user does

    def start_new_keg(self, now: datetime) -> None:
        """Reset the totals for a fresh keg."""
        self.settings.tapped_at = now.isoformat()
        self.settings.poured_l = 0.0
        self.settings.pours = 0
        self.settings.last_pour_l = None
        self.settings.last_pour_at = None

    def zero(self) -> bool:
        """Treat the present weight as nothing on the scale."""
        if (raw := self.raw_kg) is None:
            return False
        self.settings.zero_kg = raw
        self._recent.clear()
        self._refresh_shown(exact=True)
        return True

    def weigh_empty_keg(self) -> bool:
        """Use the present weight as the weight of the empty keg."""
        weight = self._weight
        if weight is None or weight < MIN_KEG_KG:
            return False
        self._refresh_shown(exact=True)
        self.settings.empty_keg_kg = round(weight, 2)
        return True
