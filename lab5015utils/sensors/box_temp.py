"""Temperature of the climatic box, read from the DHT22 logger over ssh.

The logger writes lines ``YYYY-MM-DD HH:MM:SS t1 h1 t2 h2 ... t5 h5``; the box
temperature is the average of the five sensors.

Requires password-less (key based) ssh access to the logger machine.

Command line: ``lab5015-box-temp``.
"""
import subprocess
from datetime import datetime

from .. import _cli, config
from ..errors import SensorError

N_SENSORS = 5


def parse_logger_line(line):
    """Return (timestamp, average temperature) from a DHT22 logger line."""
    fields = line.split()
    try:
        timestamp = datetime.strptime(fields[0] + " " + fields[1], "%Y-%m-%d %H:%M:%S")
        temps = [float(fields[2 + 2 * i]) for i in range(N_SENSORS)]
    except (IndexError, ValueError):
        raise SensorError(f"Could not read box temperature: invalid logger line {line!r}") from None
    return timestamp, sum(temps) / N_SENSORS


def read_box_temp(boxId="big", max_age=60.0, host=config.BIG_BOX_HOST, logfile=config.BIG_BOX_LOG, timeout=15.0):
    """Average temperature of the box [C].

    Raises :class:`SensorError` (a ValueError) if the logger cannot be read or
    its last line is older than ``max_age`` seconds.
    """
    if boxId != "big":
        raise SensorError(f"unknown box {boxId!r}: only 'big' is available (the 'small' box logger is dismissed)")
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, f"tail -n 1 {logfile}"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SensorError(f"Could not read box temperature: ssh to {host} timed out") from None
    if out.returncode != 0:
        raise SensorError(f"Could not read box temperature: ssh to {host} failed: {out.stderr.strip()}")
    timestamp, temp = parse_logger_line(out.stdout.strip())
    age = (datetime.now() - timestamp).total_seconds()
    if age > max_age:
        raise SensorError(f"Could not read box temperature: last logger reading is {age:.0f} s old")
    return temp


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Print the temperature of the climatic box")
    p.add_argument("--max-age", type=float, default=60.0, help="maximum age of the reading [s]")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    print(read_box_temp("big", max_age=args.max_age))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
