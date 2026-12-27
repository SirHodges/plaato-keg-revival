"""The scale's language and the arithmetic, without Home Assistant."""

from datetime import UTC, datetime, timedelta
import struct

import pytest

from custom_components.plaato_keg_revival.keg import Keg, Settings
from custom_components.plaato_keg_revival.protocol import (
    Decoder,
    Message,
    ProtocolError,
    reply,
)
from custom_components.plaato_keg_revival.server import is_local

NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)


def make_keg(weight: float = 23.0, unit: str = "kg", **settings) -> Keg:
    settings = {"empty_keg_kg": 4.0} | settings
    keg = Keg(Settings(**settings))
    keg.update(74, unit, NOW)
    keg.update(51, str(weight), NOW)
    return keg


def pour(keg: Keg, *weights: float) -> None:
    keg.update(49, "255", NOW)
    for weight in weights:
        keg.update(51, str(weight), NOW)
    keg.update(49, "0", NOW)


# Protocol


def test_recording_is_the_same_however_it_is_split(recording):
    whole = Decoder().feed(recording)
    decoder = Decoder()
    one_at_a_time = [m for byte in recording for m in decoder.feed(bytes([byte]))]
    assert whole == one_at_a_time
    assert len(whole) == 193
    assert whole[0].is_login
    assert whole[0].text == "00000000000000000000000000000001"
    assert whole[1].device_info()["fw"] == "2.0.10a"


def test_values_may_be_text_and_bad_writes_are_ignored():
    assert Message(20, 1, b"vw\x0074\x00kg").pin_write() == (74, "kg")
    for body in (b"", b"vw", b"vw\x0051", b"vw\x00x\x001", b"dw\x001\x001"):
        assert Message(20, 1, body).pin_write() is None


def test_oversized_message_is_refused():
    with pytest.raises(ProtocolError):
        Decoder().feed(struct.pack(">BHH", 20, 1, 60000))


def test_replies_are_skipped_and_ours_is_five_bytes():
    ping = struct.pack(">BHH", 6, 7, 0)
    assert Decoder().feed(reply(3) + ping) == [Message(6, 7)]
    assert reply(7) == b"\x00\x00\x07\x00\xc8"


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("192.168.1.20", True),
        ("10.0.0.4", True),
        ("127.0.0.1", True),
        ("::ffff:192.168.1.20", True),
        ("8.8.8.8", False),
        ("::ffff:8.8.8.8", False),
        ("nonsense", False),
        ("", False),
    ],
)
def test_only_private_addresses_are_local(address, expected):
    assert is_local(address) is expected


# Weight


@pytest.mark.parametrize(
    ("weight", "unit"),
    [(23.0, "kg"), (50.7063, "lbs"), (23.0, "litre"), (6.07596, "gal")],
)
def test_every_unit_gives_the_same_amount(weight, unit):
    assert make_keg(weight, unit).remaining_l == pytest.approx(19.0, abs=0.001)


def test_volume_mode_undoes_the_scales_own_gravity():
    keg = make_keg(20.0, "litre")
    keg.update(66, "1050", NOW)
    assert keg.weight_kg == pytest.approx(21.0)


def test_no_unit_or_nonsense_means_no_reading():
    keg = Keg()
    keg.update(51, "10", NOW)
    assert keg.weight_kg is None
    for value in ("", "nan", "inf", "abc", "99999"):
        assert make_keg(value).weight_kg is None


def test_level_density_and_low_warning():
    keg = make_keg(6.0, density=1.0)
    assert keg.remaining_l == pytest.approx(2.0)
    assert keg.remaining_percent == pytest.approx(10.526, abs=0.001)
    assert keg.low is False
    keg.settings.density = 1.25
    assert keg.remaining_l == pytest.approx(1.6)
    assert keg.low is True


def test_no_keg_is_unknown_not_empty():
    keg = make_keg(0.04)
    assert keg.keg_present is False
    assert keg.remaining_l is None
    assert keg.low is None


def test_zero_and_weighing_the_empty_keg():
    # A scale that still has an old empty keg weight stored reads negative.
    keg = make_keg(-4.5, empty_keg_kg=0)
    assert keg.zero()
    assert keg.weight_kg == 0
    assert not keg.weigh_empty_keg()
    keg.update(51, "-0.4", NOW)
    assert keg.weigh_empty_keg()
    assert keg.settings.empty_keg_kg == 4.1
    keg.update(51, "18.6", NOW)
    assert keg.remaining_l == pytest.approx(19.0)


def test_temperature_units():
    keg = make_keg()
    keg.update(56, "39.2", NOW)
    keg.update(80, "°F", NOW)
    assert keg.temperature_c == pytest.approx(4.0)
    keg.update(80, "°C", NOW)
    assert keg.temperature_c == pytest.approx(39.2)


# Pours


def test_a_pour_is_measured():
    keg = make_keg()
    keg.update(49, "255", NOW)
    keg.update(51, "22.9", NOW)
    assert keg.pouring
    keg.update(51, "22.65", NOW)
    keg.update(49, "0", NOW)
    assert not keg.pouring
    assert keg.settings.last_pour_l == pytest.approx(0.35)
    assert keg.settings.last_pour_at == NOW.isoformat()
    pour(keg, 22.5, 22.4)
    assert keg.settings.poured_l == pytest.approx(0.6)
    assert keg.settings.pours == 2


@pytest.mark.parametrize(
    "weights",
    [
        (22.99, 22.98),  # noise
        (22.98,),  # 20 mL
        (25.0, 22.7),  # leaned on
        (15.0, 0.0),  # lifted off
        (15.0, 0.0, 12.0, 22.5),  # lifted and put back
        (23.5, 24.0),  # filled
    ],
)
def test_things_that_are_not_pours(weights):
    keg = make_keg()
    pour(keg, *weights)
    assert keg.settings.pours == 0
    assert not keg.pouring


def test_first_pour_after_connecting_counts():
    keg = Keg(Settings(empty_keg_kg=4.0))
    keg.update(51, "23.0", NOW)
    keg.update(74, "kg", NOW)
    pour(keg, 22.7)
    assert keg.settings.last_pour_l == pytest.approx(0.3)


def test_pour_right_after_swapping_kegs():
    keg = make_keg(4.2)
    keg.update(51, "23.0", NOW)
    pour(keg, 22.7)
    assert keg.settings.last_pour_l == pytest.approx(0.3)


def test_smallest_pour_counts():
    keg = make_keg()
    pour(keg, 22.97)
    assert keg.settings.last_pour_l == pytest.approx(0.03)


def test_wobble_is_hidden_but_adds_up():
    keg = make_keg(23.0)
    seen = []
    for weight in (23.01, 23.0, 22.99, 22.98, 23.01, 22.97, 22.98, 22.96):
        keg.update(51, str(weight), NOW)
        seen.append(round(keg.weight_kg, 2))
    assert seen == [23.0, 23.0, 23.0, 23.0, 23.0, 22.97, 22.97, 22.97]
    pour(keg, 22.6, 22.5, 22.49)
    assert keg.weight_kg == pytest.approx(22.49)


@pytest.mark.parametrize(
    ("before", "after", "litres"),
    [
        ((), 23.0, None),  # nothing happened
        ((), 22.9, None),  # drift after a restart
        ((), 22.5, 0.5),  # poured while offline
        ((22.8, 22.7), 22.6, 0.4),  # went offline halfway
        ((15.0, 0.0), 22.5, None),  # keg was being lifted
        ((), 10.0, None),  # keg was swapped
    ],
)
def test_coming_back_after_a_moment(before, after, litres):
    keg = make_keg()
    if before:
        keg.update(49, "255", NOW)
        for weight in before:
            keg.update(51, str(weight), NOW)
    keg.resume()
    assert not keg.pouring
    assert keg.weight_kg is not None
    keg.update(51, str(after), NOW)
    assert keg.settings.last_pour_l == (litres and pytest.approx(litres))
    assert not keg.pouring
    pour(keg, after - 0.3)
    assert keg.settings.last_pour_l == pytest.approx(0.3)


def test_recording_has_no_pours_because_it_was_pushed_by_hand(recording):
    keg = Keg()
    for message in Decoder().feed(recording):
        if write := message.pin_write():
            keg.update(*write, NOW)
    assert keg.settings.pours == 0
    assert keg.weight_kg == pytest.approx(0.04)
    assert keg.temperature_c == pytest.approx(22.25)
    assert keg.wifi_percent == 52
    assert keg.leak is False


def test_days_left_and_new_keg():
    keg = make_keg()
    keg.start_new_keg(NOW)
    pour(keg, 22.0)
    pour(keg, 21.0)
    assert keg.days_left(NOW + timedelta(hours=1)) is None
    assert keg.days_left(NOW + timedelta(days=2)) == pytest.approx(17.0)
    keg.start_new_keg(NOW)
    assert (keg.settings.poured_l, keg.settings.pours) == (0, 0)
    assert keg.settings.last_pour_l is None
    assert keg.settings.empty_keg_kg == 4.0


def test_unknown_saved_settings_are_ignored():
    assert Settings.from_dict({"contents": "Tea", "old": 1}).contents == "Tea"
    assert Settings.from_dict(None) == Settings()
