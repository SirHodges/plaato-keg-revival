"""The listener that scales connect to.

Only addresses on a private network are accepted, a scale must present a
token that was set up in Home Assistant, and the only bytes ever sent back
are short status replies.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import ipaddress
import logging

from .protocol import STATUS_INVALID_TOKEN, Decoder, Message, ProtocolError, reply

_LOGGER = logging.getLogger(__name__)

LOGIN_TIMEOUT = 15
# The scale reports itself as sending a heartbeat every 20 seconds.
IDLE_TIMEOUT = 90
MAX_CONNECTIONS = 32


class ScaleHandler:
    """What the server calls for one scale."""

    def on_connect(self) -> None:
        """Handle the scale connecting."""

    def on_messages(self, messages: list[Message]) -> None:
        """Handle messages from the scale."""

    def on_disconnect(self) -> None:
        """Handle the scale going away."""


def is_local(address: str) -> bool:
    """Return True for an address on a private network."""
    try:
        ip = ipaddress.ip_address(address.partition("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


class ScaleServer:
    """Listens on one port for any number of scales."""

    def __init__(self, port: int) -> None:
        """Set up a server that is not listening yet."""
        self.port = port
        self._server: asyncio.Server | None = None
        self._handlers: dict[str, ScaleHandler] = {}
        self._writers: dict[str, asyncio.StreamWriter] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def in_use(self) -> bool:
        """Return True while at least one scale is set up on this port."""
        return bool(self._handlers)

    async def start(self) -> None:
        """Start listening. Raises OSError if the port is taken."""
        self._server = await asyncio.start_server(
            self._accept, "0.0.0.0", self.port, limit=4096
        )

    async def stop(self) -> None:
        """Stop listening and drop every connection."""
        if self._server:
            self._server.close()
            self._server = None
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def add(self, token: str, handler: ScaleHandler) -> Callable[[], None]:
        """Accept a scale with this token. Returns a function to undo it."""
        self._handlers[token] = handler

        def remove() -> None:
            self._handlers.pop(token, None)
            if writer := self._writers.pop(token, None):
                writer.close()

        return remove

    async def _accept(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        peer = writer.get_extra_info("peername")
        address = peer[0] if peer else ""
        if not is_local(address) or len(self._tasks) >= MAX_CONNECTIONS:
            _LOGGER.warning("Refused a connection from %s", address)
            writer.close()
            return
        task = asyncio.current_task()
        assert task is not None
        self._tasks.add(task)
        try:
            await self._serve(reader, writer, address)
        except TimeoutError:
            _LOGGER.debug("%s went quiet", address)
        except ProtocolError as err:
            _LOGGER.debug("Dropped %s: %s", address, err)
        except OSError as err:
            _LOGGER.debug("Lost %s: %s", address, err)
        finally:
            self._tasks.discard(task)
            writer.close()

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, address: str
    ) -> None:
        decoder = Decoder()

        async def receive() -> list[Message] | None:
            data = await reader.read(2048)
            return decoder.feed(data) if data else None

        # The first message has to be the token.
        async with asyncio.timeout(LOGIN_TIMEOUT):
            while not (messages := await receive()):
                if messages is None:
                    return
        login = messages[0]
        token = login.text if login.is_login else ""
        handler = self._handlers.get(token)
        if handler is None:
            _LOGGER.warning(
                "A device at %s connected without a token that is set up here. "
                "If this is your scale, check the token you typed into it",
                address,
            )
            writer.write(reply(login.msg_id, STATUS_INVALID_TOKEN))
            await writer.drain()
            return

        # A scale that lost power reconnects before its old connection times out.
        if old := self._writers.pop(token, None):
            old.close()
        self._writers[token] = writer
        handler.on_connect()
        try:
            while messages is not None:
                for message in messages:
                    writer.write(reply(message.msg_id))
                if self._writers.get(token) is not writer:
                    return
                handler.on_messages([m for m in messages if not m.is_login])
                await writer.drain()
                async with asyncio.timeout(IDLE_TIMEOUT):
                    messages = await receive()
        finally:
            if self._writers.get(token) is writer:
                del self._writers[token]
                handler.on_disconnect()
