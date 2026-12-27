"""The whole thing: a pretend scale talking to a real Home Assistant."""

import asyncio
from datetime import timedelta
import struct

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.plaato_keg_revival.const import DOMAIN
from custom_components.plaato_keg_revival.diagnostics import (
    async_get_config_entry_diagnostics,
)

TOKEN = "0123456789abcdef0123456789abcdef"
OTHER = "f" * 32


def frame(command: int, body: bytes = b"", msg_id: int = 1) -> bytes:
    return struct.pack(">BHH", command, msg_id, len(body)) + body


def pin(number: int, value: str) -> bytes:
    return frame(20, f"vw\0{number}\0{value}".encode())


class FakeScale:
    def __init__(self, hass, port):
        self.hass, self.port = hass, port

    async def connect(self, token=TOKEN, extra=b""):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", self.port)
        self.writer.write(frame(29, token.encode()) + extra)
        answer = await asyncio.wait_for(self.reader.readexactly(5), 5)
        await self.settle()
        return struct.unpack(">BHH", answer)[2]

    async def send(self, *frames):
        self.writer.write(b"".join(frames))
        await self.settle()

    async def settle(self):
        await asyncio.sleep(0.05)
        await self.hass.async_block_till_done()

    async def close(self):
        self.writer.close()
        await self.settle()


async def add(hass, port, token=TOKEN, title="Keg"):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=title,
        unique_id=token,
        data={"port": port, "token": token},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def a_minute_later(hass):
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()


def state(hass, entity_id):
    return hass.states.get(entity_id).state


async def call(hass, domain, service, entity_id, **data):
    await hass.services.async_call(
        domain, service, {"entity_id": entity_id, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def test_adding_a_scale(hass, port):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Fizzy", "port": port}
    )
    assert result["step_id"] == "scale"
    shown = result["description_placeholders"]
    assert shown["port"] == str(port)
    assert len(shown["token"]) == 32
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED

    scale = FakeScale(hass, port)
    assert await scale.connect(shown["token"]) == 200
    assert state(hass, "binary_sensor.fizzy_connection") == "on"
    await scale.close()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result["description_placeholders"]["token"] == shown["token"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"port": port}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED


async def test_port_in_use_is_caught(hass, port):
    server = await asyncio.start_server(lambda r, w: w.close(), "0.0.0.0", port)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Keg", "port": port}
    )
    assert result["errors"] == {"port": "port_in_use"}
    hass.config_entries.flow.async_abort(result["flow_id"])
    entry = await add(hass, port)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    server.close()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_a_keg_from_empty_scale_to_pour(hass, port):
    entry = await add(hass, port)
    scale = FakeScale(hass, port)
    assert state(hass, "sensor.keg_remaining") == "unavailable"
    assert state(hass, "binary_sensor.keg_connection") == "off"

    assert await scale.connect(extra=pin(51, "0.12") + pin(74, "kg")) == 200
    await call(hass, "button", "press", "button.keg_zero_scale")
    assert float(state(hass, "sensor.keg_weight_on_scale")) == 0
    assert state(hass, "binary_sensor.keg_on_scale") == "off"
    with pytest.raises(HomeAssistantError):
        await call(hass, "button", "press", "button.keg_weigh_empty_keg")

    await scale.send(pin(51, "4.32"))
    await call(hass, "button", "press", "button.keg_weigh_empty_keg")
    assert float(state(hass, "number.keg_empty_keg_weight")) == 4.2

    await scale.send(pin(51, "23.32"))
    assert float(state(hass, "sensor.keg_remaining")) == pytest.approx(19.0)
    assert float(state(hass, "sensor.keg_level")) == pytest.approx(100)
    await call(hass, "text", "set_value", "text.keg_contents", value="Fizzy water")
    await call(hass, "button", "press", "button.keg_start_new_keg")

    await scale.send(pin(49, "255"), pin(51, "23.1"))
    assert state(hass, "binary_sensor.keg_pouring") == "on"
    await scale.send(pin(51, "22.97"), pin(49, "0"))
    assert state(hass, "binary_sensor.keg_pouring") == "off"
    assert float(state(hass, "sensor.keg_last_pour")) == pytest.approx(0.35)
    assert state(hass, "sensor.keg_pours_from_this_keg") == "1"

    await call(hass, "number", "set_value", "number.keg_low_level", value=99)
    assert state(hass, "binary_sensor.keg_running_low") == "on"

    dump = await async_get_config_entry_diagnostics(hass, entry)
    assert TOKEN not in str(dump)
    assert dump["pins"]["74"] == "kg"

    # Nothing the user set is lost by a restart.
    await scale.close()
    await a_minute_later(hass)
    assert state(hass, "sensor.keg_remaining") == "unavailable"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert state(hass, "text.keg_contents") == "Fizzy water"
    assert float(state(hass, "sensor.keg_poured_from_this_keg")) == 0.35
    await scale.connect(extra=pin(51, "22.97") + pin(74, "kg"))
    assert float(state(hass, "sensor.keg_remaining")) == pytest.approx(18.65)
    await scale.close()


async def test_a_short_dropout_is_not_noticed(hass, port):
    await add(hass, port)
    scale = FakeScale(hass, port)
    await scale.connect(extra=pin(74, "kg") + pin(51, "20"))
    await scale.close()
    assert state(hass, "binary_sensor.keg_connection") == "on"
    assert state(hass, "sensor.keg_weight_on_scale") == "20.0"
    await scale.connect(extra=pin(51, "19.6"))
    await a_minute_later(hass)
    assert state(hass, "binary_sensor.keg_connection") == "on"
    assert float(state(hass, "sensor.keg_last_pour")) == pytest.approx(0.4)
    await scale.close()
    await a_minute_later(hass)
    assert state(hass, "binary_sensor.keg_connection") == "off"


async def test_real_recording(hass, port, recording):
    await add(hass, port, "0" * 31 + "1")
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(recording)
    # Only five byte status replies ever go to the scale, one per message.
    answers = await asyncio.wait_for(reader.readexactly(193 * 5), 5)
    await hass.async_block_till_done()
    assert {struct.unpack(">BHH", answers[i : i + 5])[::2]
            for i in range(0, len(answers), 5)} == {(0, 200)}  # fmt: skip
    assert state(hass, "sensor.keg_firmware") == "2.0.10a"
    assert state(hass, "sensor.keg_temperature") == "22.25"
    assert state(hass, "binary_sensor.keg_leak") == "off"
    writer.close()
    await asyncio.sleep(0.05)
    await hass.async_block_till_done()


async def test_strangers_are_turned_away(hass, port):
    await add(hass, port)
    scale = FakeScale(hass, port)
    assert await scale.connect(OTHER) == 9
    assert await scale.reader.read() == b""
    for junk in (b"GET / HTTP/1.1\r\n\r\n", pin(51, "50"), b"\x14\x00\x01\xff\xff"):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(junk)
        await asyncio.wait_for(reader.read(), 5)
        writer.close()
    assert state(hass, "binary_sensor.keg_connection") == "off"
    assert await scale.connect() == 200
    await scale.close()


async def test_two_scales_share_a_port_and_reconnects_replace(hass, port):
    first = await add(hass, port)
    second = await add(hass, port, OTHER, "Tea")
    a, b, a2 = (FakeScale(hass, port) for _ in range(3))
    await a.connect()
    await b.connect(OTHER, pin(74, "kg") + pin(51, "10"))
    assert state(hass, "sensor.tea_weight_on_scale") == "10.0"
    assert state(hass, "sensor.keg_weight_on_scale") == "unknown"
    await a2.connect(extra=pin(74, "kg") + pin(51, "12"))
    await a.close()
    assert state(hass, "binary_sensor.keg_connection") == "on"
    assert state(hass, "sensor.keg_weight_on_scale") == "12.0"

    await hass.config_entries.async_unload(first.entry_id)
    await b.send(pin(51, "11"))
    assert state(hass, "sensor.tea_weight_on_scale") == "11.0"
    await hass.config_entries.async_remove(second.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(OSError):
        await asyncio.open_connection("127.0.0.1", port)
