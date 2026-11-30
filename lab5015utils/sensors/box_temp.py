"""Temperature of the climatic boxes.

Available boxes:

* ``tofhir``: local log ``~/BoxTemperatureLogger/BoxTemperatureLoggerData.log``
  written by the BoxTemperatureLogger (lines ``YYYY-MM-DD HH:MM:SS T RH``).
* ``big``: DHT22 logger read over ssh (lines ``YYYY-MM-DD HH:MM:SS t1 h1 ... t5 h5``,
  the temperature is the average of the five sensors). Requires password-less
  (key based) ssh access to the logger machine.

Command line: ``lab5015-box-temp [--box tofhir]``.
"""
import os
import subprocess
from datetime import datetime

from .. import _cli, config
from ..errors import SensorError

BOXES = ("tofhir", "big")
N_SENSORS_BIG = 5


def _parse_timestamp(fields, line):
    try:
        return datetime.strptime(fields[0] + " " + fields[1], "%Y-%m-%d %H:%M:%S")
    except (IndexError, ValueError):
        raise SensorError(f"Could not read box temperature: invalid logger line {line!r}") from None


def parse_logger_line(line):
    """Return (timestamp, average temperature) from a DHT22 ('big' box) logger line."""
    fields = line.split()
    timestamp = _parse_timestamp(fields, line)
    try:
        temps = [float(fields[2 + 2 * i]) for i in range(N_SENSORS_BIG)]
    except (IndexError, ValueError):
        raise SensorError(f"Could not read box temperature: invalid logger line {line!r}") from None
    return timestamp, sum(temps) / N_SENSORS_BIG


def parse_tofhir_line(line):
    """Return (timestamp, temperature) from a BoxTemperatureLogger ('tofhir' box) line."""
    fields = line.split()
    timestamp = _parse_timestamp(fields, line)
    try:
        return timestamp, float(fields[2])
    except (IndexError, ValueError):
        raise SensorError(f"Could not read box temperature: invalid logger line {line!r}") from None


def last_line(path, block=4096):
    """Last non-empty line of a (possibly huge) text file."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - block))
            lines = f.read().decode(errors="replace").splitlines()
    except OSError as e:
        raise SensorError(f"Could not read box temperature: {e}") from None
    lines = [line for line in lines if line.strip()]
    if not lines:
        raise SensorError(f"Could not read box temperature: {path} is empty")
    return lines[-1]


def _ssh_last_line(host, logfile, timeout):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, f"tail -n 1 {logfile}"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SensorError(f"Could not read box temperature: ssh to {host} timed out") from None
    if out.returncode != 0:
        raise SensorError(f"Could not read box temperature: ssh to {host} failed: {out.stderr.strip()}")
    return out.stdout.strip()


def read_box_temp(boxId="tofhir", max_age=60.0, timeout=15.0):
    """Temperature of the box [C].

    Raises :class:`SensorError` (a ValueError) if the logger cannot be read or
    its last line is older than ``max_age`` seconds.
    """
    if boxId == "tofhir":
        timestamp, temp = parse_tofhir_line(last_line(config.TOFHIR_BOX_LOG))
    elif boxId == "big":
        timestamp, temp = parse_logger_line(_ssh_last_line(config.BIG_BOX_HOST, config.BIG_BOX_LOG, timeout))
    else:
        raise SensorError(f"unknown box {boxId!r}: available boxes are {', '.join(BOXES)}")
    age = (datetime.now() - timestamp).total_seconds()
    if age > max_age:
        raise SensorError(f"Could not read box temperature: last logger reading is {age:.0f} s old")
    return temp


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Print the temperature of a climatic box")
    p.add_argument("--box", choices=BOXES, default="tofhir", help="box (default %(default)s)")
    p.add_argument("--max-age", type=float, default=60.0, help="maximum age of the reading [s]")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    print(read_box_temp(args.box, max_age=args.max_age))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
