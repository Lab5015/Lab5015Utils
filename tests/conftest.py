"""Fake instruments used by the tests (no hardware needed)."""
import socket
import threading

import pytest

from lab5015utils.transport import ZmqServer


@pytest.fixture(autouse=True)
def state_dir(tmp_path, monkeypatch):
    """Every test gets its own state directory."""
    d = tmp_path / "state"
    monkeypatch.setenv("LAB5015_STATE_DIR", str(d))
    monkeypatch.setenv("LAB5015_VAR_DIR", str(tmp_path / "var"))
    monkeypatch.setenv("LAB5015_SETUP", str(tmp_path / "no-lab.ini"))
    monkeypatch.setenv("LAB5015_CONFIG_DIR", str(tmp_path / "config"))
    return d


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """Make time.sleep instantaneous everywhere in the package."""
    import time

    monkeypatch.setattr(time, "sleep", lambda s: None)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeVisa:
    """pyvisa resource: answers from a dict (or callable), records the traffic."""

    def __init__(self, answers=None):
        self.answers = answers or {}
        self.written = []
        self.queried = []
        self.closed = False

    def write(self, command):
        self.written.append(command)

    def query(self, command):
        self.queried.append(command)
        if callable(self.answers):
            return self.answers(command)
        for key, value in self.answers.items():
            if command.startswith(key):
                return value + "\n"
        raise AssertionError(f"unexpected query {command!r}")

    def clear(self):
        self.written.append("<clear>")

    def close(self):
        self.closed = True


class FakeSerial:
    """pyserial port: ``responder(line_bytes) -> list of reply lines (bytes)``."""

    def __init__(self, responder=None):
        self.responder = responder or (lambda data: [])
        self.written = []
        self.buffer = []
        self.closed = False

    def write(self, data):
        self.written.append(data)
        self.buffer.extend(self.responder(data))
        return len(data)

    def readline(self):
        return self.buffer.pop(0) if self.buffer else b""

    def read(self, n):
        data = b"".join(self.buffer)
        self.buffer = []
        return data[:n] if n else b""

    @property
    def in_waiting(self):
        return sum(len(b) for b in self.buffer)

    def reset_input_buffer(self):
        self.buffer = []

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ServerThread:
    """Run a ZmqServer subclass in a background thread."""

    def __init__(self, server):
        self.server = server
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.stop = False

    def _run(self):
        import zmq

        while not self.stop:
            if self.server.socket.poll(50, zmq.POLLIN):
                self.server.serve_once()

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop = True
        self.thread.join()
        self.server.close()


class DictServer(ZmqServer):
    """Server answering from a dict; unknown commands raise (-> ERROR reply)."""

    def __init__(self, port, answers):
        super().__init__(port, bind="127.0.0.1")
        self.answers = answers
        self.received = []

    def handle(self, message):
        self.received.append(message)
        if message not in self.answers:
            raise ValueError(f"unknown {message}")
        return self.answers[message]


@pytest.fixture
def zmq_server():
    """Factory: zmq_server(answers) -> (address, server); runs until the test ends."""
    running = []

    def start(answers=None, server_class=None, **kwargs):
        port = free_port()
        server = server_class(port=port, **kwargs) if server_class else DictServer(port, answers or {})
        server.reply_delay = 0
        running.append(ServerThread(server).__enter__())
        return f"tcp://127.0.0.1:{port}", server

    yield start
    for t in running:
        t.__exit__()
