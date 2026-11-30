"""Agilent E3633A power supply (RS-232, 9600 baud, DTR/DSR handshake).

Command line: ``lab5015-agilent --help``, e.g.::

    lab5015-agilent --set-V 5 --range HIGH --state 1
"""
from .. import _cli, config
from ..errors import CommunicationError, InstrumentError


class AgilentE3633A:
    """Agilent E3633A.

    The instrument does not answer to commands (only to queries): after each
    command the code waits for a line until the serial timeout, which gives the
    pause the RS-232 interface needs between commands (as in the original code).
    """

    def __init__(self, portname=config.AGILENT_E3633A, timeout=1.0, serial_port=None):
        if serial_port is None:
            import serial

            serial_port = serial.Serial(portname, 9600, dsrdtr=True, timeout=timeout)
        self.instr = serial_port
        self._command("SYSTem:REMote")
        self._command("*CLS")

    def _command(self, command):
        self.instr.write((command + "\r\n").encode())
        self.instr.readline()

    def _query(self, command):
        self.instr.reset_input_buffer()
        self.instr.write((command + "\r\n").encode())
        answer = self.instr.readline().decode(errors="replace").strip()
        if not answer:
            raise CommunicationError(f"no answer from the Agilent E3633A to {command!r}")
        return answer

    def _query_float(self, command):
        answer = self._query(command)
        try:
            return float(answer)
        except ValueError:
            raise InstrumentError(f"unexpected answer to {command!r}: {answer!r}") from None

    def set_V(self, value):
        """Set the voltage [V]."""
        self._command(f"APPL {float(value)}")

    def meas_I(self):
        """Measured current [A]."""
        return self._query_float("MEAS:CURR?")

    def meas_V(self):
        """Measured voltage [V]."""
        return self._query_float("MEAS:VOLT?")

    def set_state(self, value):
        """Set the output (0: OFF, 1: ON)."""
        self._command(f"OUTP {int(value)}")

    def set_range(self, value):
        """Set the voltage range ("LOW": 8 V/20 A, "HIGH": 20 V/10 A)."""
        value = str(value).upper()
        if value not in ("LOW", "HIGH"):
            raise ValueError("range must be LOW or HIGH")
        self._command(f"VOLT:RANG {value}")

    def check_state(self):
        """Output state (0: OFF, 1: ON)."""
        return int(self._query_float("OUTP?"))

    def close(self):
        self.instr.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Drive the Agilent E3633A: only the given settings are changed")
    p.add_argument("--port", default=config.AGILENT_E3633A, help="serial device (default %(default)s)")
    p.add_argument("--set-V", type=float, metavar="V", help="voltage [V]")
    p.add_argument("--range", choices=("LOW", "HIGH"), help="voltage range")
    p.add_argument("--state", type=_cli.bool01, help="output 0: OFF, 1: ON")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with AgilentE3633A(args.port) as ps:
        if args.set_V is not None:
            ps.set_V(args.set_V)
        if args.range is not None:
            ps.set_range(args.range)
        if args.state is not None:
            ps.set_state(args.state)
        print("Current:", ps.meas_I())
        print("Voltage:", ps.meas_V())
        print("State:  ", ps.check_state())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
