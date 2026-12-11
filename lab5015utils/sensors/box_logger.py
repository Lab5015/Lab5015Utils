"""Box temperature logger: reads the Arduino of the climatic box and writes
``Lab5015Utils/var/box.log`` (DHT22Logger format, see
:mod:`lab5015utils.sensors.box_temp`), and optionally the database shown by
Grafana.

Sensors (``sensor`` in the ``[box <machine>]`` section of ``lab.ini``), both
answering the command ``1``:

* ``sht``: one sensor, answer ``Temperature: 26.30 C`` / ``Humidity: 41.68``
  (pc-mtd-mib01);
* ``dht22x5``: five DHT22, answer ``T1 RH1 T2 RH2 ... T5 RH5`` (pc-mtd-qaqc).

Database: written only if ``~/.config/lab5015utils/db.ini`` exists (readable
only by the user, it holds the password)::

    [postgres]
    host = localhost        # e.g. an ssh tunnel to the DB On Demand instance
    port = 12345
    dbname = ...
    user = ...
    password = ...
    sslmode = require
    table = env_data        # columns: time (default now()), sensor, field, value

one row per sensor and field (``T``, ``RH``, ``DP`` = dew point), with the
sensor names of ``db_sensors``. If the database is not reachable the readings
still go to the log, and the writes resume by themselves.

Command line: ``lab5015-box-logger`` (settings from ``lab.ini``; options to
override them).
"""
import configparser
import logging
import math
import re
import time
from datetime import datetime

from .. import _cli, config, locations
from .box_temp import box_log_path, dew_point, format_line

log = logging.getLogger(__name__)

N_DHT22 = 5
_SHT_T = re.compile(r"Temperature:\s*(-?\d+(?:\.\d*)?)")
_SHT_RH = re.compile(r"Humidity:\s*(-?\d+(?:\.\d*)?)")


def parse_sht(text):
    """[(T, RH)] from the SHT Arduino answer, or None if incomplete."""
    t, rh = _SHT_T.search(text), _SHT_RH.search(text)
    if not (t and rh):
        return None
    return [(float(t.group(1)), float(rh.group(1)))]


def parse_dht22(text, n=N_DHT22):
    """[(T1, RH1), ...] from the five-DHT22 Arduino answer, or None if incomplete."""
    fields = text.split()
    if len(fields) < 2 * n:
        return None
    try:
        values = [float(v) for v in fields[:2 * n]]
    except ValueError:
        return None
    return list(zip(values[0::2], values[1::2]))


PARSERS = {"sht": parse_sht, "dht22x5": parse_dht22}


class Arduino:
    """The box Arduino: ``read()`` sends the command and returns [(T, RH), ...]."""

    def __init__(self, device, sensor, command=b"1\r\n", reply_time=3.0, serial_port=None):
        self.device = device
        self.parse = PARSERS[sensor]
        self.command = command
        self.reply_time = reply_time
        self.ser = serial_port if serial_port is not None else self._open()

    def _open(self):
        import serial

        ser = serial.Serial(self.device, 115200, timeout=0.2, write_timeout=2)
        time.sleep(3)  # the Arduino resets when the port is opened
        return ser

    def reopen(self):
        """Open the device again (after a USB disconnection the old port is dead)."""
        try:
            self.ser.close()
        except Exception:
            pass
        self.ser = self._open()

    def read(self):
        """One reading, or None if the answer is missing or malformed."""
        self.ser.reset_input_buffer()
        self.ser.write(self.command)
        raw = b""
        t0 = time.monotonic()
        while time.monotonic() - t0 < self.reply_time:
            chunk = self.ser.read(256)
            raw += chunk
            if not chunk and raw and self.parse(raw.decode(errors="ignore")):
                break  # complete answer and nothing more coming
        text = raw.decode(errors="ignore")
        pairs = self.parse(text)
        if pairs is None:
            log.warning("no valid answer from the Arduino: %r", text)
        return pairs

    def close(self):
        self.ser.close()


def db_config_path():
    return config.config_dir() / "db.ini"


class PostgresWriter:
    """Insert the readings in the Grafana database (``db.ini``, see the module doc)."""

    def __init__(self, path=None, names=()):
        cfg = configparser.ConfigParser(inline_comment_prefixes=("#",))
        path = path or db_config_path()
        if not cfg.read(path) or "postgres" not in cfg:
            raise ValueError(f"no [postgres] section in {path}")
        self.params = dict(cfg["postgres"])
        self.table = self.params.pop("table", "env_data")
        if "port" in self.params:
            self.params["port"] = int(self.params["port"])
        self.params.setdefault("connect_timeout", "5")
        self.names = list(names)
        self.conn = None
        self.failing = False
        try:
            import psycopg as driver
        except ImportError:
            import psycopg2 as driver
        self.driver = driver

    def name(self, i):
        return self.names[i] if i < len(self.names) else f"box_{i}"

    def rows(self, pairs):
        rows = []
        for i, (T, RH) in enumerate(pairs):
            for field, value in (("T", T), ("RH", RH), ("DP", dew_point(T, RH))):
                if math.isfinite(value):
                    rows.append((self.name(i), field, float(value)))
        return rows

    def write(self, pairs):
        rows = self.rows(pairs)
        if not rows:
            return
        try:
            if self.conn is None or self.conn.closed:
                self.conn = self.driver.connect(**self.params)
            with self.conn.cursor() as cur:
                cur.executemany(f"INSERT INTO {self.table} (sensor, field, value) VALUES (%s, %s, %s)", rows)
            self.conn.commit()
            if self.failing:
                log.warning("database writes work again")
                self.failing = False
        except Exception as e:
            if not self.failing:
                log.warning("cannot write in the database (further errors not shown until it works again): %s", e)
                self.failing = True
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None


def append_line(path, line):
    with open(path, "a") as f:
        f.write(line + "\n")


REOPEN_AFTER = 6   # readings without a valid answer before opening the device again


def run(arduino, log_path, db=None, period=5.0, iterations=None):
    """Read every ``period`` s, append to ``log_path`` and write the database.

    Serial errors (e.g. the USB hub disconnected and reconnected) or
    ``REOPEN_AFTER`` readings in a row without a valid answer: the device is
    opened again, until it works (use a stable device name, e.g.
    /dev/serial/by-id/..., since the ttyACM number may change)."""
    n = bad = 0
    while iterations is None or n < iterations:
        n += 1
        t0 = time.monotonic()
        try:
            pairs = arduino.read()
        except Exception as e:  # serial errors: keep trying
            log.warning("reading failed: %s", e)
            pairs = None
            bad = REOPEN_AFTER
        bad = 0 if pairs else bad + 1
        if bad >= REOPEN_AFTER and hasattr(arduino, "reopen"):
            try:
                log.warning("opening %s again", getattr(arduino, "device", "the Arduino"))
                arduino.reopen()
                bad = 0
            except Exception as e:
                log.warning("cannot open the Arduino: %s", e)
        if pairs:
            append_line(log_path, format_line(datetime.now(), pairs))
            if db is not None:
                db.write(pairs)
        time.sleep(max(0.0, period - (time.monotonic() - t0)))


def main(argv=None):
    loc = locations.load()
    box = loc.box() or {}
    p = _cli.parser("Log the box temperature/humidity (settings from the [box] section of lab.ini)")
    p.add_argument("--device", default=box.get("device"), help="Arduino serial device (default %(default)s)")
    p.add_argument("--sensor", choices=sorted(PARSERS), default=box.get("sensor"),
                   help="sensor type (default %(default)s)")
    p.add_argument("--log", default=None, help="log file (default Lab5015Utils/var/box.log)")
    p.add_argument("--period", type=float, default=5.0, help="seconds between readings (default %(default)s)")
    p.add_argument("--no-db", action="store_true", help="do not write the database even if db.ini exists")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))
    if not (args.device and args.sensor):
        print(f"ERROR: no [box {loc.here}] section in {loc.path}: give --device and --sensor")
        return 1

    db = None
    if not args.no_db and db_config_path().exists():
        db = PostgresWriter(names=box.get("db_sensors", ()))
        log.info("database writes enabled (%s)", db_config_path())
    else:
        log.info("database writes disabled (no %s)", db_config_path())
    log_path = args.log or box_log_path()
    log.info("reading %s (%s), logging to %s", args.device, args.sensor, log_path)
    arduino = Arduino(args.device, args.sensor)
    try:
        run(arduino, log_path, db, args.period)
    except KeyboardInterrupt:
        pass
    finally:
        arduino.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
