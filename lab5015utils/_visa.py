"""Common base for the instruments driven through pyvisa."""
import logging

from . import config
from .errors import InstrumentError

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
        attributes: resource attributes (baud_rate, read_termination, ...).
    """

    def __init__(self, portname, resource=None, backend=None, timeout_ms=5000, **attributes):
        self.portname = portname
        if resource is None:
            resource = open_resource(portname, backend=backend, timeout_ms=timeout_ms, **attributes)
        self.instr = resource

    def write(self, command):
        log.debug("%s <- %s", self.portname, command)
        self.instr.write(command)

    def query(self, command):
        """Send a query and return the stripped answer."""
        answer = self.instr.query(command).strip()
        log.debug("%s <- %s -> %s", self.portname, command, answer)
        return answer

    def query_float(self, command):
        return to_float(self.query(command), command)

    def idn(self):
        return self.query("*IDN?")

    def close(self):
        self.instr.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
