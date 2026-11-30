"""Keithley 2450 SourceMeter (LAN, VXI-11).

Command line: ``lab5015-keithley2450 --help``, e.g.::

    lab5015-keithley2450 --set-V 1.5 --4wire 0 --state 1
    lab5015-keithley2450 --measure
"""
import time

from .. import _cli, config
from .._visa import VisaInstrument, on_off, to_float
from ..errors import InstrumentError

BUFFER = '"defbuffer1"'


class Keithley2450(VisaInstrument):
    """Keithley 2450 used as a voltage source."""

    def __init__(self, portname=config.KEITHLEY_2450, clear_buffer=True, **kwargs):
        super().__init__(portname, **kwargs)
        if clear_buffer:
            self.write(f":TRAC:CLE {BUFFER}")

    def _split(self, answer, n, what):
        fields = answer.split(",")
        if len(fields) < n:
            raise InstrumentError(f"unexpected answer for {what}: {answer!r}")
        return tuple(to_float(f, what) for f in fields[:n])

    def meas_V(self):
        """Measure the voltage: return (time [s], voltage [V])."""
        return self._split(self.query(f":MEASure:VOLT? {BUFFER}, SEC, READ"), 2, "voltage")

    def meas_I(self):
        """Measure the current: return (time [s], current [A])."""
        return self._split(self.query(f":MEASure:CURR? {BUFFER}, SEC, READ"), 2, "current")

    def meas_IV(self):
        """Measure the current: return (time [s], current [A], source voltage [V])."""
        self.query(f":MEASure:CURR? {BUFFER}, READ")
        return self._split(self.query(f"FETCh? {BUFFER}, SEC, READ, SOURCE"), 3, "current/voltage")

    def set_V(self, value):
        """Set the source voltage [V]."""
        self.write(f"SOUR:VOLT {float(value)}")

    def set_I_limit(self, value):
        """Set the current limit [A]."""
        self.write(f"SOUR:VOLT:ILIMIT {float(value)}")

    set_I = set_I_limit  # old name

    def set_I_range(self, value):
        """Set the current measurement range [A]."""
        self.write(f"SENS:CURR:RANG {value}")

    def set_state(self, value):
        """Set the output (0: OFF, 1: ON)."""
        self.write(f"OUTP {int(value)}")

    def check_state(self):
        """Output state (0: OFF, 1: ON)."""
        return int(self.query_float("OUTP?"))

    def set_4wire(self, value):
        """Enable (1) or disable (0) 4-wire remote sensing."""
        self.write(f"SENS:CURR:RSEN {on_off(value)}")


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Drive the Keithley 2450: only the given settings are changed")
    p.add_argument("--port", default=config.KEITHLEY_2450, help="VISA resource (default %(default)s)")
    p.add_argument("--set-V", type=float, metavar="V", help="source voltage [V]")
    p.add_argument("--I-limit", type=float, metavar="A", help="current limit [A]")
    p.add_argument("--4wire", dest="four_wire", type=_cli.bool01, help="4-wire sensing 0/1")
    p.add_argument("--state", type=_cli.bool01, help="output 0: OFF, 1: ON")
    p.add_argument("--measure", action="store_true", help="print current and voltage")
    p.add_argument("--read-V", action="store_true", help="print the measured voltage")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with Keithley2450(args.port) as k:
        changed = False
        if args.set_V is not None:
            k.set_V(args.set_V)
            changed = True
        if args.I_limit is not None:
            k.set_I_limit(args.I_limit)
            changed = True
        if args.four_wire is not None:
            k.set_4wire(args.four_wire)
            changed = True
        if args.state is not None:
            k.set_state(args.state)
            changed = True
            time.sleep(0.5)
        if args.read_V:
            print(k.meas_V()[1])
        if args.measure or changed:
            _, current, voltage = k.meas_IV()
            print(current, voltage)
        if not (changed or args.measure or args.read_V):
            print("output state:", k.check_state())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
