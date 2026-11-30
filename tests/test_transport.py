import time

import pytest

import SerialClient
from lab5015utils.errors import CommunicationError, InstrumentError
from lab5015utils.transport import ZmqClient

from conftest import free_port


def test_query_roundtrip(zmq_server):
    address, server = zmq_server({"ping": "pong"})
    client = ZmqClient(address, timeout=2)
    assert client.query("ping") == "pong"
    assert server.received == ["ping"]


def test_server_error_becomes_instrument_error_and_server_keeps_working(zmq_server):
    address, _ = zmq_server({"ping": "pong"})
    client = ZmqClient(address, timeout=2)
    with pytest.raises(InstrumentError, match="unknown"):
        client.query("bogus")
    assert client.query("ping") == "pong"


def test_timeout_without_server_and_recovery(zmq_server):
    port = free_port()
    client = ZmqClient(f"tcp://127.0.0.1:{port}", timeout=0.2)
    t0 = time.monotonic()
    with pytest.raises(CommunicationError):
        client.query("ping")
    assert time.monotonic() - t0 < 2
    # the client can be used again (socket recreated)
    with pytest.raises(CommunicationError):
        client.query("ping")


def test_legacy_serial_client(zmq_server):
    address, _ = zmq_server({"read 0 1": "21.5"})
    c = SerialClient.serialClient(address)
    c.write("read 0 1")
    assert c.readline() == "21.5"
