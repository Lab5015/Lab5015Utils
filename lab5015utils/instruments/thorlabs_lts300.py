"""Thorlabs LTS300 motorized linear stage (Kinesis protocol, via pylablib).

Command line: ``lab5015-linear-stage --help``, e.g.::

    lab5015-linear-stage --pos
    lab5015-linear-stage --move 120.5
    lab5015-linear-stage                 # interactive
"""
import warnings

from .. import _cli, config

SCALE = 409600      # encoder counts per mm (LTS300)
MAX_TRAVEL = 250.0  # mm, allowed range [0, MAX_TRAVEL]

warnings.filterwarnings("ignore", module="pylablib")


def kinesis_conn(device):
    """pylablib connection for a serial device path.

    With a bare path that is not ``/dev/ttyUSBn`` (e.g. ``/dev/serial/by-id/...``) pylablib
    picks its ``ft232`` backend, which needs libftdi (not installed): ask for the plain
    serial backend explicitly (Kinesis: 115200 baud).
    """
    return ("serial", (device, 115200))


class LinearStage:
    """LTS300 stage with positions in mm from the home position.

    Args:
        device: serial device of the stage.
        home: "auto" homes only if the controller is not homed yet (e.g. after
            power-up), True always homes, False never homes.
    """

    def __init__(self, device=config.THORLABS_LTS300, scale=SCALE, max_travel=MAX_TRAVEL, home="auto", stage=None):
        if stage is None:
            from pylablib.devices import Thorlabs

            stage = Thorlabs.KinesisMotor(kinesis_conn(device))
        self.stage = stage
        self.scale = scale
        self.max_travel = max_travel
        if home is True or (home == "auto" and not self.is_homed()):
            self.home(force=home is True)

    def is_homed(self):
        return "homed" in self.stage.get_status()

    def home(self, force=True):
        """Homing cycle (the position counter is meaningless before homing)."""
        self.stage.home(sync=True, force=force)
        self.stage.wait_move()

    def get_position(self):
        """Position [mm]."""
        return self.stage.get_position() / self.scale

    def move_to(self, mm):
        """Absolute move to ``mm`` [mm]; returns the final position."""
        mm = float(mm)
        if not 0 <= mm <= self.max_travel:
            raise ValueError(f"{mm} mm is out of range (0-{self.max_travel} mm)")
        self.stage.move_to(int(round(mm * self.scale)))
        self.stage.wait_move()
        return self.get_position()

    def move_by(self, delta_mm):
        """Relative move by ``delta_mm`` [mm]; returns the final position."""
        return self.move_to(self.get_position() + float(delta_mm))

    def go_home(self):
        """Move to 0 mm."""
        return self.move_to(0.0)

    def stop(self):
        self.stage.stop()

    def close(self):
        self.stage.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def interactive(stage):
    print("Commands: <mm> = absolute move | r <mm> = relative move | h = home | p = position | q = quit")
    while True:
        try:
            cmd = input(f"[{stage.get_position():.3f} mm] > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not cmd:
            continue
        try:
            if cmd in ("q", "quit", "exit"):
                break
            elif cmd in ("p", "pos"):
                print(f"Position: {stage.get_position():.3f} mm")
            elif cmd in ("h", "home"):
                stage.home()
                print(f"Homed: {stage.get_position():.3f} mm")
            elif cmd.startswith("r"):
                print(f"Moved to {stage.move_by(float(cmd[1:])):.3f} mm")
            else:
                print(f"Moved to {stage.move_to(float(cmd)):.3f} mm")
        except ValueError as e:
            print(f"ERROR: {e}")
        except KeyboardInterrupt:
            stage.stop()
            print("\nStopped")


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Thorlabs LTS300 linear stage")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--move", type=float, metavar="MM", help="absolute move to MM [mm]")
    g.add_argument("--rel", type=float, metavar="MM", help="relative move by MM [mm]")
    g.add_argument("--home", action="store_true", help="force the homing cycle")
    g.add_argument("--pos", action="store_true", help="print the position and exit")
    p.add_argument("--device", default=config.THORLABS_LTS300, help="serial device (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with LinearStage(args.device, home=True if args.home else "auto") as stage:
        print(f"Position: {stage.get_position():.3f} mm")
        if args.move is not None:
            print(f"Moved to {stage.move_to(args.move):.3f} mm")
        elif args.rel is not None:
            print(f"Moved to {stage.move_by(args.rel):.3f} mm")
        elif not (args.pos or args.home):
            interactive(stage)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
