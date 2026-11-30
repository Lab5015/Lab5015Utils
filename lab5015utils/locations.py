"""The lab setup, read from ``lab.ini``: where the chillers are connected, the
box temperature sensors of each machine, the bot machine, the lab network.

The file is looked for in this order:

1. ``$LAB5015_SETUP``;
2. ``~/.config/lab5015utils/lab.ini`` (``$LAB5015_CONFIG_DIR``);
3. ``deploy/lab.ini`` in the repository (the shared, version-controlled one).

Chiller addresses are ``tcp://127.0.0.1:<port>`` on the machine with the
chiller and ``tcp://<host>:<port>`` elsewhere.
"""
import configparser
import ipaddress
import os
import socket
from pathlib import Path

CHILLER_KINDS = ("smc", "lauda")
BOX_SENSORS = ("sht", "dht22x5")
REPO_FILE = Path(__file__).resolve().parent.parent / "deploy" / "lab.ini"

DEFAULTS = {
    "smc": {"host": "localhost", "device": "/dev/ttyS0", "port": "5050", "enabled": "yes", "alarms": "yes",
            "set_min": "10", "set_max": "35"},
    "lauda": {"host": "localhost", "device": "/dev/ttyS0", "port": "5050", "enabled": "yes", "alarms": "no",
              "set_min": "10", "set_max": "35"},
    "telegram_bot": {"host": "localhost"},
    "network": {"clients": "", "lab_networks": "", "monitor_port": "8050"},
}
LOCAL_NAMES = ("localhost", "127.0.0.1", "")


def locations_file():
    env = os.environ.get("LAB5015_SETUP")
    if env:
        return Path(env)
    local = Path(os.environ.get("LAB5015_CONFIG_DIR", "~/.config/lab5015utils")).expanduser() / "lab.ini"
    return local if local.exists() else REPO_FILE


def short(host):
    """Short host name ("pc-mtd-mib01.mib.infn.it" -> "pc-mtd-mib01"); IP addresses unchanged."""
    host = host.strip()
    return host if not host or host[0].isdigit() else host.split(".")[0].lower()


def this_host():
    return short(socket.gethostname())


def is_here(host, here=None):
    return host in LOCAL_NAMES or short(host) == (here or this_host())


def _list(value):
    return [v.strip() for v in value.split(",") if v.strip()]


class Locations:
    """Parsed ``lab.ini``."""

    def __init__(self, path=None, here=None):
        self.path = Path(path) if path else locations_file()
        self.here = here or this_host()
        self.parser = configparser.ConfigParser(inline_comment_prefixes=("#",))
        self.parser.read_dict(DEFAULTS)
        if self.path.exists():
            self.parser.read(self.path)

    # ---------------------------------------------------------------- chillers
    def chiller(self, kind):
        s = self.parser[kind]
        return {"kind": kind, "host": s.get("host").strip(), "device": s.get("device").strip(),
                "port": s.getint("port"), "enabled": s.getboolean("enabled"), "alarms": s.getboolean("alarms"),
                "set_min": s.getfloat("set_min"), "set_max": s.getfloat("set_max")}

    def chillers(self, enabled_only=True):
        all_ = [self.chiller(kind) for kind in CHILLER_KINDS]
        return [c for c in all_ if c["enabled"] or not enabled_only]

    def address(self, kind):
        c = self.chiller(kind)
        host = "127.0.0.1" if is_here(c["host"], self.here) else c["host"]
        return f"tcp://{host}:{c['port']}"

    def machine(self, kind):
        """Short name of the machine the chiller is connected to."""
        host = self.chiller(kind)["host"]
        return self.here if is_here(host, self.here) else short(host)

    # ------------------------------------------------------------------- boxes
    def box(self, host=None):
        """Box of ``host`` (default: this machine) as a dict, or None if it has none."""
        host = short(host) if host else self.here
        for name in self.parser.sections():
            kind, _, box_host = name.partition(" ")
            if kind == "box" and short(box_host) == host:
                s = self.parser[name]
                sensor = s.get("sensor", "sht").strip()
                if sensor not in BOX_SENSORS:
                    raise ValueError(f"[{name}] sensor must be one of {', '.join(BOX_SENSORS)}, not {sensor!r}")
                chiller = s.get("chiller", "").strip() or None
                if chiller is not None and chiller not in CHILLER_KINDS:
                    raise ValueError(f"[{name}] chiller must be one of {', '.join(CHILLER_KINDS)}, not {chiller!r}")
                return {"host": host, "device": s.get("device", "/dev/arduino").strip(), "sensor": sensor,
                        "db_sensors": _list(s.get("db_sensors", "")), "chiller": chiller}
        return None

    # ------------------------------------------------------------ bot, network
    def bot_host(self):
        return self.parser["telegram_bot"].get("host").strip()

    def clients(self):
        return [short(c) for c in _list(self.parser["network"].get("clients"))]

    def lab_networks(self):
        return [ipaddress.ip_network(n, strict=False) for n in _list(self.parser["network"].get("lab_networks"))]

    def monitor_port(self):
        return self.parser["network"].getint("monitor_port")

    def check(self):
        """Raise ValueError if two enabled chillers on the same machine share port or device."""
        seen = {}
        for c in self.chillers():
            host = self.here if is_here(c["host"], self.here) else short(c["host"])
            for key in ("port", "device"):
                other = seen.setdefault((host, key, c[key]), c["kind"])
                if other != c["kind"]:
                    raise ValueError(f"{other} and {c['kind']} on {host} have the same {key} {c[key]}")
        self.box()  # validates this machine's box section


def load(path=None):
    return Locations(path)
