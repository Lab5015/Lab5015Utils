"""LAUDA chiller (ASCII protocol over RS-232, 9600 8N1).

* :class:`LAUDAServer`: owns the serial port and relays each request line
  to the chiller, returning its answer (``lab5015-lauda-server``).
* :class:`LAUDAChiller`: client of the server.

Command line: ``lab5015-lauda --help``, ``lab5015-lauda-server --help``.
"""
import logging

from .. import _cli, config
from ..errors import SERIAL_ERRORS, CommunicationError, InstrumentError
from ..transport import ZmqClient, ZmqServer
from ._chiller import record_chiller_state, run_cli

log = logging.getLogger(__name__)


class LAUDAChiller:
    """LAUDA chiller through the ZMQ server.

    Args:
        portname: server address, e.g. ``tcp://127.0.0.1:5050``.
        pump_level: pump level set at every start (``OUT_SP_01_<level>``).
        timeout: reply timeout [s].
    """

    def __init__(self, portname=config.LAUDA_SERVER, pump_level=6, timeout=10.0):
        if not portname.startswith("tcp://"):
            raise ValueError("LAUDAChiller needs the TCP address of the server")
        self.client = ZmqClient(portname, timeout=timeout)
        self.pump_level = pump_level

    def query(self, command):
        """Send a raw LAUDA command and return its answer."""
        return self.client.query(command)

    def _command(self, command):
        reply = self.query(command)
        if reply != "OK":
            raise InstrumentError(f"LAUDA answered {reply!r} to {command!r}")
        return reply

    def _read_float(self, command):
        reply = self.query(command)
        try:
            return float(reply)
        except ValueError:
            raise InstrumentError(f"LAUDA answered {reply!r} to {command!r}") from None

    def set_state(self, value):
        """Set the chiller state (0: OFF, 1: RUNNING). Accepts 0/1 or '0'/'1'."""
        value = int(value)
        if value == 1:
            log.info("LAUDA: START")
            self._command("START")
            self._command(f"OUT_SP_01_{self.pump_level}")
        elif value == 0:
            log.info("LAUDA: STOP")
            self._command("STOP")
        else:
            raise ValueError(f"invalid state {value!r}: use 0 or 1")
        record_chiller_state(value)
        return "OK"

    def check_state(self):
        """Chiller state (0: OFF, 1: RUNNING)."""
        reply = self.query("IN_MODE_02")  # standby mode: 0 = not in standby
        if reply == "0":
            return 1
        if reply == "1":
            return 0
        raise InstrumentError(f"LAUDA answered {reply!r} to 'IN_MODE_02'")

    def write_set_temp(self, value):
        """Set the working temperature [C]."""
        log.info("LAUDA: set temperature to %06.2f", float(value))
        return self._command("OUT_SP_00_%06.2f" % float(value))

    def read_set_temp(self):
        """Set temperature [C]."""
        return self._read_float("IN_SP_00")

    def read_meas_temp(self):
        """Measured bath temperature [C]."""
        return self._read_float("IN_PV_00")

    def close(self):
        self.client.close()


class LAUDAServer(ZmqServer):
    """Relay each request line to the LAUDA serial port and return its answer."""

    reply_delay = 0.5

    def __init__(self, device=config.LAUDA_SERIAL, port=5050, bind="*", serial_port=None, timeout=2.0):
        super().__init__(port, bind=bind)
        self.device, self.timeout = device, timeout
        self.instr = serial_port if serial_port is not None else self._open()
        log.info("relaying to %s", device)

    def _open(self):
        import serial

        return serial.Serial(self.device, 9600, timeout=self.timeout)

    def _exchange(self, message):
        self.instr.reset_input_buffer()
        self.instr.write((message + "\r\n").encode())
        return self.instr.readline()

    def handle(self, message):
        try:
            reply = self._exchange(message)
        except SERIAL_ERRORS as e:  # e.g. USB disconnected and reconnected (see errors.SERIAL_ERRORS)
            log.warning("serial error (%s): opening %s again", e, self.device)
            try:
                self.instr.close()
            except Exception:
                pass
            try:
                self.instr = self._open()
            except OSError as e2:
                raise CommunicationError(f"serial device {self.device} not available: {e2}") from e2
            reply = self._exchange(message)
        if not reply:
            raise CommunicationError("no answer from the LAUDA chiller")
        return reply.decode(errors="replace").strip()


@_cli.main_wrapper
def main(argv=None):
    return run_cli("LAUDA", lambda address, timeout: LAUDAChiller(address, timeout=timeout), config.LAUDA_SERVER, argv)


def server_main(argv=None):
    p = _cli.parser("ZMQ server relaying requests to the LAUDA chiller serial port")
    p.add_argument("-d", "--device", default=config.LAUDA_SERIAL, help="serial device (default %(default)s)")
    p.add_argument("-p", "--port", type=int, default=config.LAUDA_PORT, help="TCP port (default %(default)s)")
    p.add_argument("--bind", default="*", help="interface to bind (default: all)")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))
    LAUDAServer(args.device, args.port, bind=args.bind).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
