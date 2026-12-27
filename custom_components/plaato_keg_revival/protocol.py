"""Reading and answering the messages a Plaato Keg sends.

The scale speaks the old Blynk protocol. Every message is a 5 byte header
(command, message id, length) followed by the body. Message bodies are text
fields separated by zero bytes, for example "vw", "51", "12.340".

This file has no Home Assistant code in it, and can only build one kind of
message: a short status reply. It has no way to send the scale a setting,
a calibration or a firmware update.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct

HEADER = struct.Struct(">BHH")
MAX_BODY = 1024

CMD_RESPONSE = 0
CMD_LOGIN = 2
CMD_PING = 6
CMD_INTERNAL = 17
CMD_HARDWARE = 20
CMD_HW_LOGIN = 29

STATUS_OK = 200
STATUS_INVALID_TOKEN = 9


class ProtocolError(Exception):
    """The peer sent something that is not a valid message."""


@dataclass(frozen=True, slots=True)
class Message:
    """One message from the scale."""

    command: int
    msg_id: int
    body: bytes = b""

    @property
    def is_login(self) -> bool:
        """Return True if this message carries the scale's token."""
        return self.command in (CMD_LOGIN, CMD_HW_LOGIN)

    @property
    def text(self) -> str:
        """Return the body as text."""
        return self.body.decode("utf-8", errors="replace").strip("\0")

    @property
    def fields(self) -> list[str]:
        """Return the zero separated fields of the body."""
        return self.text.split("\0")

    def pin_write(self) -> tuple[int, str] | None:
        """Return (pin, value) if the scale is reporting a reading."""
        if self.command != CMD_HARDWARE:
            return None
        fields = self.fields
        if len(fields) != 3 or fields[0] != "vw" or not fields[1].isdecimal():
            return None
        return int(fields[1]), fields[2]

    def device_info(self) -> dict[str, str]:
        """Return the scale's description of itself, if this is one."""
        if self.command != CMD_INTERNAL:
            return {}
        fields = self.fields
        return dict(zip(fields[::2], fields[1::2], strict=False))


class Decoder:
    """Split a stream of bytes into messages."""

    def __init__(self) -> None:
        """Start with nothing received."""
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[Message]:
        """Add received bytes and return every complete message."""
        self._buffer += data
        messages: list[Message] = []
        while len(self._buffer) >= HEADER.size:
            command, msg_id, length = HEADER.unpack_from(self._buffer)
            if command == CMD_RESPONSE:
                # A reply holds a status code where other messages hold a length.
                del self._buffer[: HEADER.size]
                continue
            if length > MAX_BODY:
                raise ProtocolError(f"message of {length} bytes is too long")
            end = HEADER.size + length
            if len(self._buffer) < end:
                break
            messages.append(
                Message(command, msg_id, bytes(self._buffer[HEADER.size : end]))
            )
            del self._buffer[:end]
        return messages


def reply(msg_id: int, status: int = STATUS_OK) -> bytes:
    """Build a status reply to one message."""
    return HEADER.pack(CMD_RESPONSE, msg_id, status)
