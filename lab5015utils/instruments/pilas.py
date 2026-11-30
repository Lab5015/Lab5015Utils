"""PiLas picosecond laser (serial, 19200 baud).

Command line: ``lab5015-pilas --help``, e.g.::

    lab5015-pilas --tune 50 --freq 50000 --trigger 0 --power 1
    lab5015-pilas --status
    lab5015-pilas --console          # interactive raw commands
"""
from .. import _cli, config
from .._visa import VisaInstrument


class PiLas(VisaInstrument):
    """PiLas laser. Every method returns the laser answer string."""

    def __init__(self, portname=config.PILAS, **kwargs):
        kwargs.setdefault("baud_rate", 19200)
        kwargs.setdefault("read_termination", "\n")
        kwargs.setdefault("write_termination", "\n")
        super().__init__(portname, **kwargs)

    def read_tune(self):
        """Laser tune (in units of 0.1 %)."""
        return self.query("tune?")

    def read_freq(self):
        """Laser repetition frequency [Hz]."""
        return self.query("f?")

    def check_state(self):
        """Laser diode state (0: OFF, 1: ON)."""
        return self.query("ld?")

    def set_state(self, value):
        """Set the laser diode state (0: OFF, 1: ON)."""
        return self.query(f"ld={int(value)}")

    def set_trigger(self, value):
        """Set the trigger source (0: internal, 1: external adjustable, 2: TTL)."""
        return self.query(f"ts={int(value)}")

    def set_tune(self, percent):
        """Set the tune in percent (the laser wants units of 0.1 %, so 50 -> 'tune=500')."""
        return self.query(f"tune={int(round(float(percent) * 10))}")

    def set_freq(self, value):
        """Set the repetition frequency [Hz]."""
        return self.query(f"f={int(float(value))}")


def console(laser):
    print("Raw PiLas commands (e.g. 'ld?', 'tune?', 'f=1000'); 'exit' to quit")
    while True:
        try:
            command = input(">> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if command in ("exit", "quit", "q"):
            break
        if command:
            print(laser.query(command))


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Drive the PiLas laser: only the given settings are changed")
    p.add_argument("--port", default=config.PILAS, help="VISA resource (default %(default)s)")
    p.add_argument("--tune", type=float, help="tune [%%]")
    p.add_argument("--freq", type=float, help="repetition frequency [Hz]")
    p.add_argument("--trigger", type=int, choices=(0, 1, 2), help="0: internal, 1: external adj., 2: TTL")
    p.add_argument("--power", type=_cli.bool01, help="laser diode 0: OFF, 1: ON")
    p.add_argument("--status", action="store_true", help="print state, tune and frequency")
    p.add_argument("--console", action="store_true", help="interactive raw command console")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with PiLas(args.port) as laser:
        if args.console:
            console(laser)
            return 0
        if args.tune is not None:
            print(f"set tune to {args.tune}%:", laser.set_tune(args.tune))
        if args.freq is not None:
            print(f"set freq to {args.freq:g} Hz:", laser.set_freq(args.freq))
        if args.trigger is not None:
            print(f"set trigger to {args.trigger}:", laser.set_trigger(args.trigger))
        if args.power is not None:
            print(f"set power to {args.power}:", laser.set_state(args.power))
        if args.status or all(v is None for v in (args.tune, args.freq, args.trigger, args.power)):
            print("state:", laser.check_state())
            print("tune: ", laser.read_tune())
            print("freq: ", laser.read_freq())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
