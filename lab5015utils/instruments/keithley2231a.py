"""Keithley 2231A-30-3 triple-channel power supply (USB-serial).

Command line: ``lab5015-keithley2231a --help``, e.g.::

    lab5015-keithley2231a --port ASRL/dev/keithley2231A-1::INSTR --channel CH2 --set-V 3.3 --state 1
"""
import time

from .. import _cli, config
from .._visa import VisaInstrument

CHANNELS = ("CH1", "CH2", "CH3")


class Keithley2231A(VisaInstrument):
    """Keithley 2231A: the measurement and voltage methods act on the selected channel.

    Args:
        portname: VISA resource.
        chName: channel to select ("CH1", "CH2", "CH3").
    """

    def __init__(self, portname=config.KEITHLEY_2231A, chName="CH1", **kwargs):
        super().__init__(portname, **kwargs)
        self.write("SYSTem:REMote")
        self.chName = None
        self.select_channel(chName)

    def select_channel(self, chName):
        if chName not in CHANNELS:
            raise ValueError(f"invalid channel {chName!r}: use one of {CHANNELS}")
        self.chName = chName
        self.write(f"INST:SEL {chName}")

    def get_channel(self):
        return self.chName

    # old names
    selectChannel = select_channel
    getChannel = get_channel

    def meas_V(self):
        """Measured voltage of the selected channel [V]."""
        return self.query_float("MEAS:VOLT?")

    def meas_I(self):
        """Measured current of the selected channel [A]."""
        return self.query_float("MEAS:CURR?")

    def set_V(self, value):
        """Set the voltage of the selected channel [V]."""
        self.write(f"APPL {self.chName},{float(value)}")

    def set_state(self, value):
        """Set the output (0: OFF, 1: ON)."""
        self.write(f"OUTP {int(value)}")

    def check_state(self):
        """Output state (0: OFF, 1: ON)."""
        return int(self.query_float("OUTP?"))


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Drive a Keithley 2231A channel: only the given settings are changed")
    p.add_argument("--port", default=config.KEITHLEY_2231A, help="VISA resource (default %(default)s)")
    p.add_argument("--channel", default="CH1", choices=CHANNELS)
    p.add_argument("--set-V", type=float, metavar="V", help="voltage [V]")
    p.add_argument("--state", type=_cli.bool01, help="output 0: OFF, 1: ON")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with Keithley2231A(args.port, args.channel) as k:
        if args.set_V is not None:
            k.set_V(args.set_V)
        if args.state is not None:
            k.set_state(args.state)
        if args.set_V is not None or args.state is not None:
            time.sleep(2)
        print("state:", k.check_state(), " I [A]:", k.meas_I(), " V [V]:", k.meas_V())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
