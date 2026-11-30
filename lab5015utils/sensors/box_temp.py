"""Temperature and humidity of the climatic box of this machine.

The box logger (:mod:`lab5015utils.sensors.box_logger`) writes
``Lab5015Utils/var/box.log``, one line per reading in the DHT22Logger format::

    YYYY-MM-DD HH:MM:SS T1 RH1 [T2 RH2 ...]

one temperature [C] / relative humidity [%] pair per sensor (five on
pc-mtd-qaqc, one on pc-mtd-mib01).

Command line: ``lab5015-box-temp`` (average temperature, then all the sensors
with ``-v``).
"""
import math
import os
from datetime import datetime

from .. import _cli, config
from ..errors import SensorError

LOG_NAME = "box.log"


def box_log_path():
    """The box log of this machine: ``var/box.log``."""
    return config.var_dir() / LOG_NAME


def dew_point(T, RH):
    """Dew point [C] (Magnus formula); nan if the humidity is not valid."""
    if not (RH > 0 and math.isfinite(T)):
        return float("nan")
    a, b = 17.62, 243.12
    gamma = math.log(RH / 100.0) + a * T / (b + T)
    return b * gamma / (a - gamma)


def mean(values):
    """Average of the finite values (nan if none)."""
    good = [v for v in values if math.isfinite(v)]
    return sum(good) / len(good) if good else float("nan")


def format_line(timestamp, pairs):
    """Log line for a reading: ``pairs`` = [(T, RH), ...]."""
    values = " ".join(f"{T:.2f} {RH:.2f}" for T, RH in pairs)
    return f"{timestamp:%Y-%m-%d %H:%M:%S} {values}"


def parse_line(line):
    """(timestamp, [(T1, RH1), ...]) from a log line; SensorError if malformed."""
    fields = line.split()
    try:
        timestamp = datetime.strptime(fields[0] + " " + fields[1].split(".")[0], "%Y-%m-%d %H:%M:%S")
        values = [float(v) for v in fields[2:]]
    except (IndexError, ValueError):
        raise SensorError(f"Could not read box temperature: invalid logger line {line!r}") from None
    if not values or len(values) % 2:
        raise SensorError(f"Could not read box temperature: invalid logger line {line!r}")
    return timestamp, list(zip(values[0::2], values[1::2]))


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


def read_box(max_age=60.0, path=None):
    """Last reading: (timestamp, [(T1, RH1), ...]).

    Raises :class:`SensorError` (a ValueError) if the log cannot be read or its
    last line is older than ``max_age`` seconds.
    """
    timestamp, pairs = parse_line(last_line(path or box_log_path()))
    age = (datetime.now() - timestamp).total_seconds()
    if age > max_age:
        raise SensorError(f"Could not read box temperature: last logger reading is {age:.0f} s old")
    return timestamp, pairs


def read_box_temp(box=None, max_age=60.0, path=None):
    """Average temperature of the box sensors [C] (``box`` is ignored: always
    the box of this machine)."""
    temp = mean([T for T, _ in read_box(max_age, path)[1]])
    if not math.isfinite(temp):
        raise SensorError("Could not read box temperature: no valid sensor reading")
    return temp


def read_box_values(max_age=60.0, path=None):
    """All the sensors: [(T1, RH1), (T2, RH2), ...]."""
    return read_box(max_age, path)[1]


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Print the temperature of the climatic box of this machine (average of the sensors)")
    p.add_argument("--max-age", type=float, default=60.0, help="maximum age of the reading [s]")
    p.add_argument("--log", help="box log (default: Lab5015Utils/var/box.log)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    timestamp, pairs = read_box(args.max_age, args.log)
    print(f"{mean([T for T, _ in pairs]):.2f}")
    if args.verbose:
        print(f"reading of {timestamp}")
        for i, (T, RH) in enumerate(pairs):
            print(f"  sensor {i}: T {T:.2f} C  RH {RH:.2f} %  dew point {dew_point(T, RH):.2f} C")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
