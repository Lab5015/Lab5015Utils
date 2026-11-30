"""Keithley DMM6500 multimeter, optionally with a scanner card (LAN, VXI-11).

Command line: ``lab5015-dmm6500 --help``, e.g.::

    lab5015-dmm6500 --channel 4          # read DC voltage on scanner channel 4
    lab5015-dmm6500 --channels 0 9       # read channels 0..9 in sequence
"""
import logging
import time

from .. import _cli, config
from .._visa import VisaInstrument

log = logging.getLogger(__name__)

BUFFER = '"defbuffer1"'


class KeithleyDMM6500(VisaInstrument):
    """Keithley DMM6500.

    Args:
        reset: send ``*RST`` on connection (as the original code did).
    """

    def __init__(self, portname=config.KEITHLEY_DMM6500, reset=True, **kwargs):
        super().__init__(portname, **kwargs)
        log.info("connected to %s", self.idn())
        if reset:
            self.write("*RST")
        self.write(f":TRAC:CLE {BUFFER}")

    def set_read_V(self, range_V=0.1, nplc=1, average_count=10):
        """Configure precise DC voltage readings (auto input impedance, autozero, averaging)."""
        self.write(':SENS:FUNC "VOLT:DC"')
        self.write(f":SENS:VOLT:RANG {range_V}")
        self.write(":SENS:VOLT:INP AUTO")
        self.write(f":SENS:VOLT:NPLC {nplc}")
        self.write(":SENS:VOLT:AZER ON")
        self.write(":SENS:VOLT:AVER:TCON REP")
        self.write(f":SENS:VOLT:AVER:COUN {int(average_count)}")
        self.write(":SENS:VOLT:AVER ON")

    def read(self):
        """Take one reading with the current settings."""
        return self.query_float(":READ?")

    def close_channel(self, ch):
        """Open all the scanner channels, then close channel ``ch`` (DC voltage)."""
        self.write(":ROUTe:OPEN:ALL")
        self.write("FUNC 'VOLT:DC'")
        self.write(f"ROUTe:CLOSE (@{int(ch)})")

    closeChannel = close_channel  # old name

    def read_channel(self, ch):
        """Read DC voltage on scanner channel ``ch``."""
        self.close_channel(ch)
        return self.read()


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Read the Keithley DMM6500")
    p.add_argument("--port", default=config.KEITHLEY_DMM6500, help="VISA resource (default %(default)s)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--channel", type=int, help="scanner channel to read")
    g.add_argument("--channels", type=int, nargs=2, metavar=("FIRST", "LAST"),
                   help="read the scanner channels FIRST..LAST in sequence")
    p.add_argument("--pause", type=float, default=0.5, help="pause between channels [s] (default %(default)s)")
    p.add_argument("--configure-V", action="store_true",
                   help="configure precise DC voltage readings (100 mV range, averaging)")
    p.add_argument("--no-reset", action="store_true", help="do not reset the instrument on connection")
    p.add_argument("--query", help="send a raw query and print the answer")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with KeithleyDMM6500(args.port, reset=not args.no_reset) as dmm:
        if args.query:
            print(dmm.query(args.query))
            return 0
        if args.configure_V:
            dmm.set_read_V()
        if args.channels:
            first, last = args.channels
            for ch in range(first, last + 1):
                print(ch, dmm.read_channel(ch))
                time.sleep(args.pause)
        elif args.channel is not None:
            print(dmm.read_channel(args.channel))
        else:
            print(dmm.read())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
