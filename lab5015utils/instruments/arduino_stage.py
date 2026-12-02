"""Rotating stage moved by a stepper motor on an Arduino (open loop).

The Arduino firmware (``firmware/rotating_stage/goToAngle/goToAngle.ino``)
receives a relative angle in degrees and answers ``Rotation completed`` when
done. Since there is no encoder, the current angle is kept in a file in the
state directory and updated only after a completed rotation.

Command line: ``lab5015-arduino-stage --help``, e.g.::

    lab5015-arduino-stage --angle 30
    lab5015-arduino-stage --set-angle 0     # declare the current angle (no movement)
"""
import logging
import time
from pathlib import Path

from .. import _cli, config
from ..errors import CommunicationError, InstrumentError

log = logging.getLogger(__name__)

MIN_ANGLE = 0
MAX_ANGLE = 80
ANGLE_FILE_NAME = "arduino_stage_angle.txt"
SECONDS_PER_DEGREE = 1.1  # firmware speed is ~0.94 deg/s


class ArduinoRotStage:
    def __init__(self, portname=config.ARDUINO_STAGE, angle_file=None, serial_port=None):
        self.angle_file = Path(angle_file) if angle_file else config.state_file(ANGLE_FILE_NAME)
        if serial_port is None:
            import serial

            serial_port = serial.Serial(portname, 115200, timeout=0.5)
            time.sleep(2)  # the Arduino resets when the port is opened
        self.instr = serial_port

    def get_angle(self):
        """Current angle [deg] as recorded in the angle file."""
        try:
            return int(self.angle_file.read_text().split()[0])
        except (OSError, IndexError, ValueError):
            raise InstrumentError(
                f"current angle unknown ({self.angle_file} missing or invalid): "
                "declare it with set_angle() / --set-angle") from None

    def set_angle(self, angle):
        """Declare the current angle [deg] without moving."""
        self.angle_file.write_text(str(int(angle)))

    def move_to(self, target):
        """Rotate to ``target`` degrees; returns the new angle."""
        target = int(target)
        if not MIN_ANGLE <= target <= MAX_ANGLE:
            raise ValueError(f"target angle {target} outside the allowed range [{MIN_ANGLE}, {MAX_ANGLE}]")
        current = self.get_angle()
        delta = target - current
        if delta == 0:
            return current
        self.instr.reset_input_buffer()
        self.instr.write(str(delta).encode())
        timeout = abs(delta) * SECONDS_PER_DEGREE + 10
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            line = self.instr.readline().decode(errors="replace").strip()
            if not line:
                continue
            log.info("arduino: %s", line)
            if "Rotation completed" in line:
                self.set_angle(target)
                return target
            if "out of allowed range" in line:
                raise InstrumentError(f"Arduino refused the rotation: {line}")
        raise CommunicationError(
            f"no 'Rotation completed' within {timeout:.0f} s: the angle is now unknown, "
            "check the stage and declare it with --set-angle")

    def close(self):
        self.instr.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Arduino rotating stage")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--angle", type=int, help=f"rotate to ANGLE degrees [{MIN_ANGLE}-{MAX_ANGLE}]")
    g.add_argument("--set-angle", type=int, help="declare the current angle (no movement)")
    g.add_argument("--pos", action="store_true", help="print the recorded angle")
    p.add_argument("--port", default=config.ARDUINO_STAGE, help="serial device (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    if args.set_angle is not None:
        ArduinoRotStage(serial_port=_NoPort()).set_angle(args.set_angle)
        print("current angle set to", args.set_angle)
        return 0
    if args.pos:
        print(ArduinoRotStage(serial_port=_NoPort()).get_angle())
        return 0
    with ArduinoRotStage(args.port) as stage:
        current = stage.get_angle()
        print("current angle:", current, " target angle:", args.angle)
        if current == args.angle:
            print("No rotation needed: already at the desired angle")
        else:
            print(f"moving (about {abs(args.angle - current) * SECONDS_PER_DEGREE:.0f} s)...")
            print("angle is now", stage.move_to(args.angle))
    return 0


class _NoPort:
    """Placeholder serial port when only the angle file is needed."""

    def close(self):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
