"""Temperatures read by an Arduino on USB-serial.

The Arduino answers to the command ``1`` with a line of 7 values; the SiPM
temperature used by the TEC control loop is field 4 and the air temperature
is field 6.

Command line: ``lab5015-arduino-temp``.
"""
import time

from .. import _cli, config
from ..errors import SensorError

N_FIELDS = 7


def parse_arduino_line(text):
    """Split the Arduino answer into its 7 fields (strings).

    A negative air temperature (field 6) is a sign-handling bug of the sensor
    readout and is corrected as in the original code.
    """
    result = text.split()
    if len(result) != N_FIELDS:
        raise SensorError(f"Could not read arduino temperature: got {text!r}")
    try:
        air = float(result[6])
    except ValueError:
        raise SensorError(f"Could not read arduino temperature: got {text!r}") from None
    if air < 0:
        result[6] = str(-air - 3276.80)
    return result


def read_arduino_temp(portname=config.ARDUINO_TEMP, command="1", serial_port=None):
    """Return the 7 fields (strings) of the Arduino answer.

    Raises :class:`SensorError` (a ValueError) if the reading fails.
    """
    if serial_port is None:
        import serial

        try:
            serial_port = serial.Serial(portname, 115200, timeout=1)
        except serial.SerialException as e:
            raise SensorError(f"Could not open {portname}: {e}") from None
    with serial_port as ser:
        ser.readline()  # discard the start-up line (the Arduino resets on open)
        ser.write((command + "\r\n").encode())
        time.sleep(1)  # give the device time to answer
        out = ser.read(ser.in_waiting).decode(errors="replace")
    return parse_arduino_line(out)


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Print the temperatures read by the Arduino")
    p.add_argument("--port", default=config.ARDUINO_TEMP, help="serial device (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    print(" ".join(read_arduino_temp(args.port)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
