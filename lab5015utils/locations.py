"""Where the chillers are connected: read from ``chillers.ini``.

The file is looked for in this order:

1. ``$LAB5015_CHILLERS``;
2. ``~/.config/lab5015utils/chillers.ini`` (``$LAB5015_CONFIG_DIR``);
3. ``deploy/chillers.ini`` in the repository (the shared, version-controlled one).

Addresses are ``tcp://127.0.0.1:<port>`` on the machine with the chiller and
``tcp://<host>:<port>`` elsewhere.
"""
import configparser
import os
import socket
from pathlib import Path

CHILLER_KINDS = ("smc", "lauda")
REPO_FILE = Path(__file__).resolve().parent.parent / "deploy" / "chillers.ini"

DEFAULTS = {
    "smc": {"host": "localhost", "device": "/dev/ttyS0", "port": "5050", "enabled": "yes", "alarms": "yes"},
    "lauda": {"host": "localhost", "device": "/dev/ttyS0", "port": "5050", "enabled": "yes", "alarms": "no"},
    "telegram_bot": {"host": "localhost"},
    "network": {"clients": ""},
}
LOCAL_NAMES = ("localhost", "127.0.0.1", "")


def locations_file():
    env = os.environ.get("LAB5015_CHILLERS")
    if env:
        return Path(env)
    local = Path(os.environ.get("LAB5015_CONFIG_DIR", "~/.config/lab5015utils")).expanduser() / "chillers.ini"
    return local if local.exists() else REPO_FILE


def short(host):
    """Short host name ("pc-mtd-mib01.mib.infn.it" -> "pc-mtd-mib01"); IP addresses unchanged."""
    host = host.strip()
    return host if not host or host[0].isdigit() else host.split(".")[0].lower()


def this_host():
    return short(socket.gethostname())


def is_here(host, here=None):
    return host in LOCAL_NAMES or short(host) == (here or this_host())


class Locations:
    """Parsed ``chillers.ini``."""

    def __init__(self, path=None, here=None):
        self.path = Path(path) if path else locations_file()
        self.here = here or this_host()
        self.parser = configparser.ConfigParser(inline_comment_prefixes=("#",))
        self.parser.read_dict(DEFAULTS)
        if self.path.exists():
            self.parser.read(self.path)

    def chiller(self, kind):
        s = self.parser[kind]
        return {"kind": kind, "host": s.get("host").strip(), "device": s.get("device").strip(),
                "port": s.getint("port"), "enabled": s.getboolean("enabled"), "alarms": s.getboolean("alarms")}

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

    def bot_host(self):
        return self.parser["telegram_bot"].get("host").strip()

    def clients(self):
        return [short(c) for c in self.parser["network"].get("clients").split(",") if c.strip()]

    def check(self):
        """Raise ValueError if two enabled chillers on the same machine share port or device."""
        seen = {}
        for c in self.chillers():
            host = self.here if is_here(c["host"], self.here) else short(c["host"])
            for key in ("port", "device"):
                other = seen.setdefault((host, key, c[key]), c["kind"])
                if other != c["kind"]:
                    raise ValueError(f"{other} and {c['kind']} on {host} have the same {key} {c[key]}")


def load(path=None):
    return Locations(path)
