import pathlib
import socket

import pytest

RECORDING = pathlib.Path(__file__).parent / "fixtures" / "scale_2.0.10a.bin"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    return


@pytest.fixture
def recording() -> bytes:
    """Everything a real scale sent, from connecting to going idle."""
    return RECORDING.read_bytes()


@pytest.fixture
def port(socket_enabled) -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
