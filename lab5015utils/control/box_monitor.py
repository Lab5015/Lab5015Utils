"""Web page of the climatic box of this machine: temperature, humidity and
dew point of the box sensors, and the chiller cooling it (water temperature,
water set point, state, pressure for the SMC).

The set point on the page is the temperature of the **box**: "Set" stores it
and starts the box temperature PID (systemd user unit
``lab5015-box-temp-pid.service``, :mod:`lab5015utils.control.box_temp_pid`),
which switches the chiller on and steers the water temperature; with the PID
already running "Set" only changes its set point. "Stop" stops the PID, which
switches the chiller off (or switches the chiller off directly if no PID runs).

* The page is visible from this machine and from the lab network
  (``[network] lab_networks`` in ``lab.ini``); other clients get 403.
* The chiller buttons work from this machine (http://localhost:PORT) without
  password, and from the lab network with the password ``BOX_MONITOR_PASSWORD``
  (environment or ``~/.config/lab5015utils/.env``; remote commands are
  refused if it is not set). Never while another program holds the chiller
  lock (a PID started by hand, the qaqc_jig GUI, scans:
  :mod:`lab5015utils.control.chiller_lock`).
* A box set point must be within the chiller ``set_min``/``set_max`` of
  ``lab.ini`` (and 10-40 C) and not below the box dew point + ``DEW_MARGIN``,
  with a box reading younger than ``BOX_STALE`` seconds; the PID itself keeps
  the water above the dew point + ``DEW_MARGIN`` at every step.
* Box data come from ``var/box.log`` (written by lab5015-box-logger), the
  chiller is read every ``CHILLER_POLL`` s and logged in
  ``var/chillers/<kind>_monitor.log``; every command (or refusal) is logged in
  ``var/chillers/commands.log``.

Command line: ``lab5015-box-monitor`` (port ``[network] monitor_port``, 8050).
"""
import hmac
import ipaddress
import json
import logging
import math
import os
import socket
import subprocess
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import _cli, config, locations
from ..errors import Lab5015Error
from ..sensors.box_temp import box_log_path, dew_point, mean
from . import box_temp_pid, chiller_lock

log = logging.getLogger(__name__)

HTML = Path(__file__).with_name("box_monitor.html")
MAX_POINTS = 2000  # points sent to the browser (averaged in bins)
MAX_HOURS = 24 * 90
BOX_INTERVAL = 5.0  # s between box log lines
CHILLER_POLL = 20.0  # s between chiller readings
DEW_MARGIN = 2.0  # set point >= box dew point + DEW_MARGIN
BOX_STALE = 120.0  # s: no set point / start without a younger box reading
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "::1")
PID_UNIT = "lab5015-box-temp-pid.service"
PID_PERIOD = 30.0  # s between PID log lines


# ------------------------------------------------------------------ log files
def tail_lines(path, hours, interval):
    """Lines of ``path`` covering roughly the last ``hours``, reading only the end of the file."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return []
    with open(path, "rb") as f:
        f.seek(max(0, size - 4096))
        sample = f.read().splitlines()
        line_len = max((len(x) for x in sample[-5:]), default=80) + 2
        nbytes = int(hours * 3600 / interval * line_len * 1.3) + 8192
        f.seek(max(0, size - nbytes))
        if f.tell() > 0:
            f.readline()  # partial line
        return f.read().decode(errors="ignore").splitlines()


def parse_rows(lines, hours):
    """[(timestamp, v1, v2, ...)] from 'date time v1 v2 ...' lines newer than ``hours``."""
    tmin = (datetime.now() - timedelta(hours=hours)).timestamp()
    rows = []
    for line in lines:
        p = line.split()
        if len(p) < 3:
            continue
        try:
            ts = datetime.strptime(p[0] + " " + p[1].split(".")[0], "%Y-%m-%d %H:%M:%S").timestamp()
            values = tuple(float(v) for v in p[2:])
        except ValueError:
            continue
        if ts >= tmin:
            rows.append((ts,) + values)
    return rows


def downsample(rows, max_points=MAX_POINTS):
    """Average consecutive rows in bins of equal length (nan-aware), at most ``max_points``."""
    width = max((len(r) for r in rows), default=0)
    rows = [r for r in rows if len(r) == width]
    if len(rows) <= max_points:
        return rows
    step = math.ceil(len(rows) / max_points)
    return [tuple(mean([r[k] for r in rows[i:i + step]]) for k in range(width))
            for i in range(0, len(rows), step)]


def num(v, digits=2):
    return None if v is None or not math.isfinite(v) else round(v, digits)


# ------------------------------------------------------------------- the box
def box_data(hours, path=None):
    rows = parse_rows(tail_lines(path or box_log_path(), hours, BOX_INTERVAL), hours)
    last = None
    if rows:
        r = rows[-1]
        temps, hums = list(r[1::2]), list(r[2::2])
        dps = [dew_point(T, RH) for T, RH in zip(temps, hums)]
        last = {"time": r[0], "T": [num(x) for x in temps], "RH": [num(x) for x in hums],
                "Tmean": num(mean(temps)), "DP": num(max((d for d in dps if math.isfinite(d)), default=float("nan")))}
    rows = downsample(rows)
    n = (len(rows[0]) - 1) // 2 if rows else 0
    return {
        "last": last,
        "t": [round(r[0]) for r in rows],
        "T": [[num(r[1 + 2 * i]) for r in rows] for i in range(n)],
        "RH": [[num(r[2 + 2 * i]) for r in rows] for i in range(n)],
        "Tmean": [num(mean(r[1::2])) for r in rows],
        "DP": [num(max((d for d in (dew_point(T, RH) for T, RH in zip(r[1::2], r[2::2])) if math.isfinite(d)),
                       default=float("nan"))) for r in rows],
    }


def box_dew(path=None):
    """(highest dew point of the box sensors [C], age of the reading [s]), or (None, None)."""
    rows = parse_rows(tail_lines(path or box_log_path(), 0.1, BOX_INTERVAL), 0.1)
    if not rows:
        return None, None
    r = rows[-1]
    dps = [d for d in (dew_point(T, RH) for T, RH in zip(r[1::2], r[2::2])) if math.isfinite(d)]
    return (max(dps) if dps else None), time.time() - r[0]


# ------------------------------------------------------------ the box PID
class PidService:
    """The box temperature PID as a systemd user unit, started and stopped by the page."""

    def __init__(self, unit=PID_UNIT, run=None):
        self.unit = unit
        self.run = run or self._systemctl

    @staticmethod
    def _systemctl(*args):
        r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=90)
        return r.returncode, (r.stdout + r.stderr).strip()

    def active(self):
        return self.run("is-active", self.unit)[0] == 0

    def start(self):
        code, out = self.run("start", self.unit)
        if code:
            raise Lab5015Error(f"cannot start {self.unit}: {out}")

    def stop(self):
        code, out = self.run("stop", self.unit)
        if code:
            raise Lab5015Error(f"cannot stop {self.unit}: {out}")


# --------------------------------------------------------------- the chiller
class ChillerPanel:
    """Serialised access to the chiller cooling this box, with its log."""

    def __init__(self, kind, address, machine, limits, box_log=None, client=None, pid=None):
        self.kind = kind
        self.machine = machine
        # box set points: within the chiller limits and the PID safe range
        self.set_min = max(limits[0], box_temp_pid.MIN_TEMP_SAFE)
        self.set_max = min(limits[1], box_temp_pid.MAX_TEMP_SAFE)
        self.box_log = box_log
        self.pid = pid or PidService()
        if client is None:
            from ..alarms.chiller_alarms import open_chiller

            client = open_chiller(kind, address, timeout=5.0)
        self.client = client
        self.lock = threading.Lock()
        self.last = {}
        self.data_log = config.var_dir("chillers") / f"{kind}_monitor.log"
        self.command_log = config.var_dir("chillers") / "commands.log"

    @property
    def has_press(self):
        return hasattr(self.client, "read_meas_press")

    def read(self):
        r = {"time": time.time(), "ok": False, "err": "", "water": None, "set": None, "state": None, "press": None}
        with self.lock:
            try:
                r["state"] = int(self.client.check_state())
                r["water"] = float(self.client.read_meas_temp())
                r["set"] = float(self.client.read_set_temp())
                if self.has_press:
                    r["press"] = float(self.client.read_meas_press())
                r["ok"] = True
            except (Lab5015Error, ValueError) as e:
                r["err"] = str(e)
        self.last = r
        return r

    def poll_once(self):
        r = self.read()
        values = [r["water"], r["set"], r["state"]] + ([r["press"]] if self.has_press else [])
        line = datetime.fromtimestamp(r["time"]).strftime("%Y-%m-%d %H:%M:%S") + " " + \
            " ".join("nan" if v is None else f"{v:.3f}" for v in values)
        with open(self.data_log, "a") as f:
            f.write(line + "\n")

    def poll_forever(self):
        while True:
            try:
                self.poll_once()
            except Exception as e:  # never let the poller die
                log.warning("chiller poll failed: %s", e)
            time.sleep(CHILLER_POLL)

    def log_command(self, text):
        with open(self.command_log, "a") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {self.kind}: {text}\n")

    def last_commands(self, n=8):
        lines = tail_lines(self.command_log, 24 * 365, 3600)
        return list(reversed([x for x in lines if f" {self.kind}: " in x][-n:]))

    def min_set(self):
        dp, age = box_dew(self.box_log)
        if dp is None or age > BOX_STALE:
            return None
        return round(max(dp + DEW_MARGIN, self.set_min), 1)

    def check_setpoint(self, value):
        """A box set point the PID may aim at."""
        if not self.set_min <= value <= self.set_max:
            raise ValueError(f"box set point outside the limits {self.set_min:g}-{self.set_max:g} C")
        dp, age = box_dew(self.box_log)
        if dp is None or age > BOX_STALE:
            raise ValueError("no recent box reading: dew point unknown")
        if value < dp + DEW_MARGIN:
            raise ValueError(f"{value:.1f} C is below the box dew point + {DEW_MARGIN:g} C = {dp + DEW_MARGIN:.1f} C")

    def control(self):
        """(PID unit running, current lock holder or None, holder is someone else than the page PID)."""
        running = self.pid.active()
        owner = chiller_lock.holder()
        foreign = owner is not None and not (running and str(owner.get("owner", "")).startswith(box_temp_pid.OWNER))
        return running, owner, foreign

    def command(self, req, source="page"):
        """Execute a page command; return a message (PermissionError / ValueError / Lab5015Error on refusal).

        set: store the box set point, start the PID if it is not running; start: start the PID with
        the stored box set point; stop: stop the PID (it switches the chiller off), or the chiller.
        """
        running, owner, foreign = self.control()
        if foreign:
            raise PermissionError(f"the chiller is driven by {owner.get('owner')} (pid {owner.get('pid')}): "
                                  "commands from the page are disabled")
        action = req.get("action")
        if action == "set":
            value = round(float(req.get("value")), 1)
            self.check_setpoint(value)
            box_temp_pid.write_target(value, source)
            if running:
                msg = f"box set point {value:.1f} C (PID running: followed from its next step)"
            else:
                self.pid.start()
                msg = f"box set point {value:.1f} C: PID started"
        elif action == "start":
            value = box_temp_pid.read_target()
            if value is None:
                raise ValueError("no box set point yet: use Set")
            self.check_setpoint(value)
            if not running:
                self.pid.start()
            msg = f"PID started (box set point {value:.1f} C)"
        elif action == "stop":
            if running:
                self.pid.stop()
                msg = "STOP: PID stopped, chiller off"
            else:
                with self.lock:
                    self.client.set_state(0)
                msg = "STOP: chiller off"
        else:
            raise ValueError(f"unknown command {action!r}")
        self.log_command(f"{source}: {msg}")
        return msg

    def info(self, hours):
        rows = downsample(parse_rows(tail_lines(self.data_log, hours, CHILLER_POLL), hours))
        prow = downsample(parse_rows(tail_lines(box_temp_pid.pid_log_path(), hours, PID_PERIOD), hours))
        running, owner, foreign = self.control()
        return {
            "kind": self.kind.upper(), "machine": self.machine, "last": self.last,
            "owner": owner if foreign else None, "min_set": self.min_set(),
            "limits": [self.set_min, self.set_max], "margin": DEW_MARGIN, "has_press": self.has_press,
            "pid": {"running": running, "target": box_temp_pid.read_target(),
                    "since": (owner or {}).get("since") if running else None},
            "commands": self.last_commands(),
            "t": [round(r[0]) for r in rows],
            "W": [num(r[1]) for r in rows], "S": [num(r[2]) for r in rows],
            "pt": [round(r[0]) for r in prow], "P": [num(r[1]) for r in prow],
        }


# ------------------------------------------------------------------ the page
def monitor_password():
    """Password for the chiller commands from outside this machine, or None."""
    pw = os.environ.get("BOX_MONITOR_PASSWORD")
    if pw:
        return pw
    env_file = config.config_dir() / ".env"
    if env_file.is_file():
        from decouple import Config, RepositoryEnv

        pw = Config(RepositoryEnv(str(env_file)))("BOX_MONITOR_PASSWORD", default="")
    return pw or None


def machine_names(here):
    """Names this machine answers to (for the Host header check against DNS rebinding)."""
    names = {here}
    try:
        fqdn = socket.getfqdn()
        names.add(fqdn.lower())
        names.update(socket.gethostbyname_ex(fqdn)[2])
    except OSError:
        pass
    return names


class Monitor:
    def __init__(self, here, lab_networks, chiller=None, box_log=None, password=monitor_password, names=None):
        self.here = here
        self.lab_networks = list(lab_networks)
        self.chiller = chiller
        self.box_log = box_log
        self.password = password  # callable: read at each command, so a change needs no restart
        self.names = set(names) if names is not None else machine_names(here)

    def allowed(self, ip):
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        if getattr(addr, "ipv4_mapped", None):
            addr = addr.ipv4_mapped
        return addr.is_loopback or any(addr in net for net in self.lab_networks)

    @staticmethod
    def is_local(ip, host_header):
        try:
            loopback = ipaddress.ip_address(ip).is_loopback
        except ValueError:
            return False
        host = host_header.rsplit(":", 1)[0] if not host_header.startswith("[") else host_header.split("]")[0] + "]"
        return loopback and host in LOCAL_HOSTS

    @staticmethod
    def host_name(host_header):
        h = host_header.strip().lower()
        return h.split("]")[0] + "]" if h.startswith("[") else h.rsplit(":", 1)[0]

    def authorize(self, ip, host_header, server_ip, given_password):
        """Raise PermissionError unless a chiller command from this client is allowed."""
        if self.is_local(ip, host_header):
            return
        if not self.allowed(ip):
            raise PermissionError("commands not allowed from this address")
        if self.host_name(host_header) not in self.names | {server_ip}:
            raise PermissionError("unknown host name")  # DNS rebinding
        password = self.password()
        if not password:
            raise PermissionError("remote commands disabled: set BOX_MONITOR_PASSWORD in "
                                  "~/.config/lab5015utils/.env on this machine")
        if not hmac.compare_digest(given_password.encode(), password.encode()):
            time.sleep(1)  # slow down guessing
            raise PermissionError("wrong password")

    def data(self, hours, local):
        return {"now": time.time(), "here": self.here, "local": local, "remote": bool(self.password()),
                "box": box_data(hours, self.box_log),
                "chiller": self.chiller.info(hours) if self.chiller else None}


def make_handler(monitor):
    class Handler(BaseHTTPRequestHandler):
        def _client(self):
            return self.client_address[0]

        def _local(self):
            return monitor.is_local(self._client(), self.headers.get("Host", ""))

        def do_GET(self):
            if not monitor.allowed(self._client()):
                return self.reply(403, "text/plain", b"forbidden")
            url = urlparse(self.path)
            if url.path == "/":
                self.reply(200, "text/html; charset=utf-8", HTML.read_bytes())
            elif url.path == "/data":
                try:
                    hours = float(parse_qs(url.query).get("hours", ["24"])[0])
                    hours = min(max(hours, 0.1), MAX_HOURS)
                    body = json.dumps(monitor.data(hours, self._local())).encode()
                    self.reply(200, "application/json", body)
                except Exception as e:
                    self.reply(500, "text/plain", str(e).encode())
            else:
                self.reply(404, "text/plain", b"not found")

        def do_POST(self):
            # only from the page itself: JSON body + custom header (a cross-site form cannot send them
            # without a CORS preflight, never answered); from this machine with a localhost Host header,
            # from the lab network with the password and a Host header naming this machine
            if (urlparse(self.path).path != "/chiller" or monitor.chiller is None
                    or self.headers.get("X-Monitor") != "1"
                    or "application/json" not in self.headers.get("Content-Type", "")):
                return self.reply(403, "application/json", json.dumps({"ok": False, "msg": "forbidden"}).encode())
            try:
                monitor.authorize(self._client(), self.headers.get("Host", ""), self.connection.getsockname()[0],
                                  self.headers.get("X-Monitor-Password", ""))
            except PermissionError as e:
                code = 401 if str(e) == "wrong password" else 403
                return self.reply(code, "application/json", json.dumps({"ok": False, "msg": str(e)}).encode())
            req = {}
            source = "page" if self._local() else f"page from {self._client()}"
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                msg = monitor.chiller.command(req, source)
                monitor.chiller.read()
                self.reply(200, "application/json", json.dumps({"ok": True, "msg": msg}).encode())
            except PermissionError as e:
                self.reply(409, "application/json", json.dumps({"ok": False, "msg": str(e)}).encode())
            except Exception as e:
                try:
                    monitor.chiller.log_command(f"{source}: {req.get('action')} refused/failed: {e}")
                except Exception:
                    pass
                self.reply(400, "application/json", json.dumps({"ok": False, "msg": str(e)}).encode())

        def reply(self, code, ctype, body):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


def main(argv=None):
    loc = locations.load()
    p = _cli.parser("Web page of the climatic box of this machine and of its chiller")
    p.add_argument("--port", type=int, default=loc.monitor_port(), help="TCP port (default %(default)s)")
    p.add_argument("--bind", default="0.0.0.0", help="address to listen on (default: all)")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))

    box = loc.box() or {}
    chiller = None
    if box.get("chiller"):
        c = loc.chiller(box["chiller"])
        chiller = ChillerPanel(c["kind"], loc.address(c["kind"]), loc.machine(c["kind"]),
                               (c["set_min"], c["set_max"]))
        threading.Thread(target=chiller.poll_forever, daemon=True).start()
    monitor = Monitor(loc.here, loc.lab_networks(), chiller)
    log.info("box monitor of %s on port %d (lab networks: %s; chiller: %s)", loc.here, args.port,
             ", ".join(map(str, monitor.lab_networks)) or "none", box.get("chiller") or "none")
    try:
        ThreadingHTTPServer((args.bind, args.port), make_handler(monitor)).serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
