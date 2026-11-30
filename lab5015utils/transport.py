"""ZMQ request/reply transport used by the instrument servers.

A server owns the serial connection to an instrument and relays the requests
of any number of clients (scripts, alarms, bots), one at a time.

Protocol: one text message per request, one text reply per request. If the
server fails to execute a request it replies ``ERROR: <reason>``, which the
client turns into an :class:`InstrumentError`. The server therefore always
answers, so a bad request never leaves the REQ/REP pair stuck.
"""
import logging
import time

import zmq

from .errors import CommunicationError, InstrumentError

log = logging.getLogger(__name__)

ERROR_PREFIX = "ERROR:"


class ZmqClient:
    """REQ client with a reply timeout.

    If no reply arrives within ``timeout`` seconds a :class:`CommunicationError`
    is raised and the socket is recreated, so the client keeps working once the
    server is back (a REQ socket cannot send again until it gets a reply).
    """

    def __init__(self, address, timeout=5.0):
        self.address = address
        self.timeout = timeout
        self._context = zmq.Context.instance()
        self._socket = None
        self._connect()

    def _connect(self):
        if self._socket is not None:
            self._socket.close(linger=0)
        self._socket = self._context.socket(zmq.REQ)
        self._socket.setsockopt(zmq.LINGER, 0)
        self._socket.connect(self.address)

    def query(self, message, timeout=None):
        """Send ``message`` and return the reply (stripped string)."""
        timeout = self.timeout if timeout is None else timeout
        self._socket.send(message.encode("utf-8"))
        if not self._socket.poll(int(timeout * 1000), zmq.POLLIN):
            self._connect()
            raise CommunicationError(
                f"no reply from {self.address} to {message!r} within {timeout} s (is the server running?)")
        reply = self._socket.recv().decode("utf-8", errors="replace").strip()
        if reply.startswith(ERROR_PREFIX):
            raise InstrumentError(f"{self.address} -> {message!r}: {reply[len(ERROR_PREFIX):].strip()}")
        return reply

    def close(self):
        if self._socket is not None:
            self._socket.close(linger=0)
            self._socket = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ZmqServer:
    """REP server: subclasses implement :meth:`handle`.

    Args:
        port: TCP port to listen on.
        bind: interface to bind ("*" = all interfaces, "127.0.0.1" = local only).
        reply_delay: pause after each reply [s], to throttle the instrument.
    """

    reply_delay = 0.0

    def __init__(self, port, bind="*", reply_delay=None):
        self.port = int(port)
        if reply_delay is not None:
            self.reply_delay = reply_delay
        self._context = zmq.Context.instance()
        self.socket = self._context.socket(zmq.REP)
        self.socket.bind(f"tcp://{bind}:{self.port}")

    def handle(self, message):
        """Execute one request and return the reply string."""
        raise NotImplementedError

    def serve_once(self):
        message = self.socket.recv().decode("utf-8", errors="replace").strip()
        log.info("<- %s", message)
        try:
            reply = str(self.handle(message))
        except Exception as e:  # always answer, whatever happened
            log.exception("error processing %r", message)
            reply = f"{ERROR_PREFIX} {type(e).__name__}: {e}"
        self.socket.send(reply.encode("utf-8"))
        log.info("-> %s", reply)
        if self.reply_delay:
            time.sleep(self.reply_delay)

    def serve_forever(self):
        log.info("%s listening on port %d", type(self).__name__, self.port)
        try:
            while True:
                self.serve_once()
        except KeyboardInterrupt:
            log.info("stopped by user")
        finally:
            self.close()

    def close(self):
        self.socket.close(linger=0)
