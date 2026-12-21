"""Common base for the instruments driven through pyvisa."""
import logging
import os
import re
import threading

from . import config
from .errors import SERIAL_ERRORS, CommunicationError, InstrumentError

log = logging.getLogger(__name__)


def open_resource(portname, backend=None, timeout_ms=5000, **attributes):
    """Open a VISA resource (``ASRL/dev/...::INSTR``, ``TCPIP0::ip::INSTR``, ...)."""
    import pyvisa

    rm = pyvisa.ResourceManager(backend or config.VISA_BACKEND)
    instr = rm.open_resource(portname, **attributes)
    instr.timeout = timeout_ms
    return instr


def to_float(answer, what="value"):
    try:
        return float(answer)
    except (TypeError, ValueError):
        raise InstrumentError(f"unexpected answer for {what}: {answer!r}") from None


def on_off(value):
    """Map 1/0, True/False, 'ON'/'OFF', '1'/'0' to the SCPI 'ON'/'OFF'."""
    if isinstance(value, str):
        v = value.strip().upper()
        if v in ("ON", "1", "TRUE"):
            return "ON"
        if v in ("OFF", "0", "FALSE"):
            return "OFF"
        raise ValueError(f"invalid on/off value: {value!r}")
    return "ON" if value else "OFF"


def serial_device(portname):
    """Device file of a serial VISA resource (``ASRL/dev/x::INSTR`` -> ``/dev/ttyUSB0``), else None."""
    m = re.match(r"ASRL(/dev/[^:]+)::", portname or "")
    return os.path.realpath(m.group(1)) if m else None


class PortLock:
    """Exclusive access to a serial port, shared by all the processes and threads.

    Several programs may drive the same instrument at the same time (e.g. a
    logger reading the currents while a run script sets the voltages): each
    exchange (a write, or a query with its answer) holds the lock, so that an
    answer cannot be read by another program. The lock is a ``flock`` on
    ``var/locks/<device>.lock``; it is reentrant within the same object. If the
    lock file cannot be used the port works without the inter-process lock.
    """

    def __init__(self, device):
        self.path = None
        if device:
            try:
                from . import config

                self.path = config.var_dir("locks") / (os.path.basename(device) + ".lock")
            except OSError as e:
                log.warning("no lock for %s: %s", device, e)
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._fd = None

    def _open(self):
        for flags in (os.O_RDWR | os.O_CREAT, os.O_RDONLY):  # the file may belong to another user
            try:
                return os.open(self.path, flags, 0o666)
            except OSError as e:
                err = e
        log.warning("no lock for %s: %s", self.path, err)
        self.path = None
        return None

    def __enter__(self):
        self._thread_lock.acquire()
        try:
            if self._depth == 0 and self.path is not None:
                import fcntl

                if self._fd is None:
                    self._fd = self._open()
                if self._fd is not None:
                    fcntl.flock(self._fd, fcntl.LOCK_EX)
            self._depth += 1
        except BaseException:
            self._thread_lock.release()
            raise
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        try:
            if self._depth == 0 and self._fd is not None:
                import fcntl

                fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            self._thread_lock.release()

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


class VisaInstrument:
    """Thin wrapper around a pyvisa resource.

    Args:
        portname: VISA resource name.
        resource: an already opened resource (used by the tests).
        timeout_ms: VISA I/O timeout.
        retries: how many times a query is repeated after a communication
            error (timeout); before each retry the device is cleared, so that a
            late answer is not read as the answer to the next query.
        attributes: resource attributes (baud_rate, read_termination, ...).

    On serial ports every exchange holds a :class:`PortLock`; use
    ``with instrument.locked():`` to keep several exchanges together (e.g.
    select a channel and read it).
    """

    retries = 0

    def __init__(self, portname, resource=None, backend=None, timeout_ms=5000, retries=None, **attributes):
        self.portname = portname
        if retries is not None:
            self.retries = retries
        self._open_args = dict(backend=backend, timeout_ms=timeout_ms, **attributes)
        if resource is None:
            resource = open_resource(portname, **self._open_args)
        self.instr = resource
        self._lock = PortLock(serial_device(portname))

    def locked(self):
        """Context manager holding the port for several exchanges."""
        return self._lock

    def write(self, command):
        log.debug("%s <- %s", self.portname, command)
        with self._lock:
            self.instr.write(command)

    def clear(self):
        """Device clear: abort pending operations and empty the output queue."""
        try:
            self.instr.clear()
        except Exception as e:  # not all interfaces support it
            log.debug("%s: clear failed: %s", self.portname, e)

    def retrying(self, func, what):
        """Call ``func()``; on communication errors clear the device and retry."""
        import pyvisa

        for attempt in range(self.retries + 1):
            try:
                with self._lock:
                    return func()
            except (pyvisa.errors.VisaIOError, InstrumentError) + SERIAL_ERRORS as e:
                log.warning("%s: %s failed (attempt %d/%d): %s",
                            self.portname, what, attempt + 1, self.retries + 1, e)
                if attempt == self.retries:
                    raise CommunicationError(f"{self.portname}: {what} failed: {e}") from e
                with self._lock:
                    self.clear()

    def query(self, command):
        """Send a query and return the stripped answer."""

        def once():
            answer = self.instr.query(command).strip()
            log.debug("%s <- %s -> %s", self.portname, command, answer)
            return answer

        return self.retrying(once, command)

    def query_float(self, command):
        return self.retrying(lambda: to_float(self.instr.query(command).strip(), command), command)

    def idn(self):
        return self.query("*IDN?")

    def reconnect(self):
        """Close and reopen the same resource (e.g. after a network glitch).

        Only the connection is renewed: the instrument settings and its output
        are not touched.
        """
        try:
            self.instr.close()
        except Exception:
            pass
        self.instr = open_resource(self.portname, **self._open_args)

    def close(self):
        self.instr.close()
        self._lock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
