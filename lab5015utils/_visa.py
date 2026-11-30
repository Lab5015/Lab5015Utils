"""Common base for the instruments driven through pyvisa."""
import logging

from . import config
from .errors import CommunicationError, InstrumentError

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

    def write(self, command):
        log.debug("%s <- %s", self.portname, command)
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
                return func()
            except (pyvisa.errors.VisaIOError, InstrumentError, OSError) as e:
                log.warning("%s: %s failed (attempt %d/%d): %s",
                            self.portname, what, attempt + 1, self.retries + 1, e)
                if attempt == self.retries:
                    raise CommunicationError(f"{self.portname}: {what} failed: {e}") from e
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

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
