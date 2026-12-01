"""Keithley 2231A-30-3 triple-channel power supply (USB-serial).

Command line: ``lab5015-keithley2231a --help``, e.g.::

    lab5015-keithley2231a --port ASRL/dev/keithley2231A-1::INSTR --channel CH2 --set-V 3.3 --state 1
"""
import contextlib
import time

from .. import _cli, config
from .._visa import VisaInstrument
from ..errors import InstrumentError

CHANNELS = ("CH1", "CH2", "CH3")


class Keithley2231A(VisaInstrument):
    """Keithley 2231A: the measurement, voltage and output methods act on the selected channel.

    The output of a channel is on when the front-panel output (``OUTP``, common
    to all channels) is on AND the channel is enabled (``OUTP:ENAB``):
    :meth:`set_state` / :meth:`check_state` handle only the selected channel,
    :meth:`set_master_state` the common output.

    Other programs may use the same instrument at the same time and select
    another channel: every operation on a channel selects it again, holding
    the port (see :class:`~lab5015utils._visa.PortLock`).

    Args:
        portname: VISA resource.
        chName: channel to select ("CH1", "CH2", "CH3").
    """

    retries = 2  # the USB-serial line sometimes loses the first exchange

    def __init__(self, portname=config.KEITHLEY_2231A, chName="CH1", **kwargs):
        super().__init__(portname, **kwargs)
        self.idn = self.query("*IDN?")  # wakes up the line before the first command
        self.write("SYSTem:REMote")
        self.chName = None
        self.select_channel(chName)

    def select_channel(self, chName):
        if chName not in CHANNELS:
            raise ValueError(f"invalid channel {chName!r}: use one of {CHANNELS}")
        self.chName = chName
        self.write(f"INST:SEL {chName}")

    @contextlib.contextmanager
    def _channel(self):
        """Hold the port with this object's channel selected."""
        with self.locked():
            self.write(f"INST:SEL {self.chName}")
            yield

    def get_channel(self):
        return self.chName

    # old names
    selectChannel = select_channel
    getChannel = get_channel

    def meas_V(self):
        """Measured voltage of the selected channel [V]."""
        with self._channel():
            return self.query_float("MEAS:VOLT?")

    def meas_I(self):
        """Measured current of the selected channel [A]."""
        with self._channel():
            return self.query_float("MEAS:CURR?")

    def set_V(self, value):
        """Set the voltage of the selected channel [V]."""
        self.write(f"APPL {self.chName},{float(value)}")

    def set_state(self, value, verify=True):
        """Output of the selected channel (0: OFF, 1: ON); the other channels are not touched.

        ON enables the channel and, if needed, switches the common output on;
        OFF only disables the channel. With ``verify`` the state is read back
        and :class:`InstrumentError` (with the instrument error) is raised if wrong.
        """
        value = int(value)
        with self._channel():
            self.write(f"OUTP:ENAB {value}")
            if value and not self.check_master_state():
                self.write("OUTP 1")
        if verify:
            time.sleep(0.2)
            with self._channel():
                state = self.check_state()
                if state != value:
                    raise InstrumentError(f"{self.chName} output is {state} after switching it to {value} "
                                          f"(instrument error: {self.query('SYST:ERR?')})")

    def check_state(self):
        """Output of the selected channel (1: common output on and channel enabled)."""
        with self._channel():
            return int(self.check_master_state() and bool(int(self.query_float("OUTP:ENAB?"))))

    def set_master_state(self, value):
        """Common output of all the channels (front-panel On/Off key)."""
        self.write(f"OUTP {int(value)}")

    def check_master_state(self):
        """Common output of all the channels (0: OFF, 1: ON)."""
        return int(self.query_float("OUTP?"))


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Drive a Keithley 2231A channel: only the given settings are changed")
    p.add_argument("--port", default=config.KEITHLEY_2231A, help="VISA resource (default %(default)s)")
    p.add_argument("--channel", default="CH1", choices=CHANNELS)
    p.add_argument("--set-V", type=float, metavar="V", help="voltage [V]")
    p.add_argument("--state", type=_cli.bool01, help="output of the channel 0: OFF, 1: ON")
    p.add_argument("--master", type=_cli.bool01, help="common output of all channels 0: OFF, 1: ON")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with Keithley2231A(args.port, args.channel) as k:
        if args.set_V is not None:
            k.set_V(args.set_V)
        if args.state is not None:
            k.set_state(args.state)
        if args.master is not None:
            k.set_master_state(args.master)
        if args.set_V is not None or args.state is not None or args.master is not None:
            time.sleep(2)
        print(f"{k.chName} state:", k.check_state(), " common output:", k.check_master_state(),
              " I [A]:", k.meas_I(), " V [V]:", k.meas_V())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
