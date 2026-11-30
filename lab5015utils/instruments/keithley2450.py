"""Keithley 2450 SourceMeter (LAN, VXI-11).

Command line: ``lab5015-keithley2450 --help``, e.g.::

    lab5015-keithley2450 --set-V 1.5 --4wire 0 --state 1
    lab5015-keithley2450 --measure

Connecting never changes the output state: the output is switched on only
by an explicit ``set_state(1)``.
"""
import time

from .. import _cli, config
from .._visa import VisaInstrument, on_off, to_float
from ..errors import InstrumentError

BUFFER = '"defbuffer1"'


class Keithley2450(VisaInstrument):
    """Keithley 2450 used as a voltage source.

    Queries are retried (after a device clear) on communication errors, and a
    :class:`CommunicationError` is raised if all the attempts fail.
    """

    retries = 2

    def __init__(self, portname=config.KEITHLEY_2450, clear_buffer=True, timeout_ms=20000, **kwargs):
        super().__init__(portname, timeout_ms=timeout_ms, **kwargs)
        if clear_buffer:
            self.write(f":TRAC:CLE {BUFFER}")

    def configure_source_V(self, nplc=1.0, autorange=True):
        """Source voltage and measure current (autorange, ``nplc`` power line
        cycles per reading: 0.1 is fast, 1 or more is more precise).

        The output state is not changed. The source function is set only if it
        is not already voltage, since changing it switches the output off.
        """
        if self.query("SOUR:FUNC?").upper() not in ("VOLT", "VOLTAGE"):
            self.write("SOUR:FUNC VOLT")
        self.write("SENS:FUNC 'CURR'")
        if autorange:
            self.write("SENS:CURR:RANGE:AUTO ON")
        self.write(f"SENS:CURR:NPLC {nplc}")

    def _split(self, answer, n, what):
        fields = answer.split(",")
        if len(fields) < n:
            raise InstrumentError(f"incomplete answer for {what}: {answer!r}")
        return tuple(to_float(f, what) for f in fields[:n])

    def meas_V(self):
        """Measure the voltage: return (time [s], voltage [V])."""
        return self.retrying(
            lambda: self._split(self.instr.query(f":MEASure:VOLT? {BUFFER}, SEC, READ").strip(), 2, "voltage"),
            "voltage measurement")

    def meas_I(self):
        """Measure the current: return (time [s], current [A])."""
        return self.retrying(
            lambda: self._split(self.instr.query(f":MEASure:CURR? {BUFFER}, SEC, READ").strip(), 2, "current"),
            "current measurement")

    def meas_IV(self):
        """Measure the current: return (time [s], current [A], source voltage [V])."""

        def once():
            self.instr.query(f":MEASure:CURR? {BUFFER}, READ")
            answer = self.instr.query(f"FETCh? {BUFFER}, SEC, READ, SOURCE").strip()
            return self._split(answer, 3, "current/voltage")

        return self.retrying(once, "I-V measurement")

    def set_V(self, value):
        """Set the source voltage [V]."""
        self.write(f"SOUR:VOLT {float(value)}")

    def read_set_V(self):
        """Programmed source voltage [V] (applied only when the output is on)."""
        return self.query_float("SOUR:VOLT?")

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
    p.add_argument("--configure", action="store_true",
                   help="source voltage / measure current, autorange (output not changed)")
    p.add_argument("--nplc", type=float, default=1.0, help="NPLC used by --configure (default %(default)s)")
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
        if args.configure:
            k.configure_source_V(nplc=args.nplc)
            changed = True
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
            print("output state:", k.check_state(), " set voltage [V]:", k.read_set_V())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
