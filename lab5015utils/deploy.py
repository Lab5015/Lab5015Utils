"""Install and (re)start the lab services of this machine from ``lab.ini``.

Run ``lab5015-deploy`` on every lab machine after changing ``deploy/lab.ini``
(and pulling it). On each machine it:

* copies the systemd user units of ``deploy/systemd`` to ``~/.config/systemd/user``;
* enables and restarts the chiller servers and alarms of the chillers connected
  to this machine, the box logger and monitor page if this machine has a box,
  and the Telegram bot if it runs here;
* stops and disables those that now belong to another machine;
* prints what must be done with sudo (linger, firewall), if anything.

``lab5015-deploy --dry-run`` only shows what would be done.
"""
import filecmp
import shutil
import socket
import subprocess
from pathlib import Path

from . import _cli, locations

UNITS_SOURCE = Path(__file__).resolve().parent.parent / "deploy" / "systemd"
UNITS_DIR = Path("~/.config/systemd/user").expanduser()
BOT = "lab5015-telegram-bot.service"
BOX_LOGGER = "lab5015-box-logger.service"
BOX_MONITOR = "lab5015-box-monitor.service"
BOX_PID = "lab5015-box-temp-pid.service"  # copied only: the box monitor page starts and stops it
TEMPLATES = ("lab5015-chiller-server@.service", "lab5015-chiller-alarms@.service", BOT, BOX_LOGGER, BOX_MONITOR,
             BOX_PID)


def server_unit(kind):
    return f"lab5015-chiller-server@{kind}.service"


def alarms_unit(kind):
    return f"lab5015-chiller-alarms@{kind}.service"


MANAGED = [u(kind) for kind in locations.CHILLER_KINDS for u in (server_unit, alarms_unit)] + \
    [BOX_LOGGER, BOX_MONITOR, BOT]


def plan(loc):
    """Units that must run on this machine, and the chillers served here."""
    loc.check()
    wanted, served = [], []
    for c in loc.chillers():
        if locations.is_here(c["host"], loc.here):
            served.append(c)
            wanted.append(server_unit(c["kind"]))
            if c["alarms"]:
                wanted.append(alarms_unit(c["kind"]))
    if loc.box() is not None:
        wanted += [BOX_LOGGER, BOX_MONITOR]
    if locations.is_here(loc.bot_host(), loc.here):
        wanted.append(BOT)
    return wanted, served


def firewall_commands(loc, served):
    """sudo firewall-cmd commands opening the served ports to the other clients."""
    cmds = []
    for c in served:
        for client in loc.clients():
            if locations.is_here(client, loc.here):
                continue
            try:
                ip = socket.gethostbyname(client)
            except OSError:
                ip = f"<IP of {client}>"
            cmds.append(f"sudo firewall-cmd --permanent --add-rich-rule='rule family=ipv4 source address={ip} "
                        f"port port={c['port']} protocol=tcp accept'   # {c['kind']} <- {client}")
    if loc.box() is not None:
        for net in loc.lab_networks():
            cmds.append(f"sudo firewall-cmd --permanent --add-rich-rule='rule family=ipv{net.version} "
                        f"source address={net} port port={loc.monitor_port()} protocol=tcp accept'"
                        f"   # box monitor page <- lab network")
    if cmds:
        cmds.append("sudo firewall-cmd --reload")
    return cmds


class Systemctl:
    def __init__(self, dry_run=False):
        self.dry_run = dry_run

    def __call__(self, *args, check=True):
        cmd = ["systemctl", "--user", *args]
        print("   $", " ".join(cmd))
        if self.dry_run:
            return ""
        r = subprocess.run(cmd, capture_output=True, text=True)
        if check and r.returncode != 0:
            print("     ", (r.stderr or r.stdout).strip())
        return r.stdout.strip()

    def is_enabled(self, unit):
        r = subprocess.run(["systemctl", "--user", "is-enabled", unit], capture_output=True, text=True)
        return r.stdout.strip() == "enabled"

    def is_active(self, unit):
        r = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True)
        return r.stdout.strip() in ("active", "activating")


def install_units(dry_run=False):
    """Copy the unit templates; return True if anything changed."""
    changed = False
    if not dry_run:
        UNITS_DIR.mkdir(parents=True, exist_ok=True)
    for name in TEMPLATES:
        src, dst = UNITS_SOURCE / name, UNITS_DIR / name
        if dst.exists() and filecmp.cmp(src, dst, shallow=False):
            continue
        print(f"   install {dst}")
        if not dry_run:
            shutil.copyfile(src, dst)
        changed = True
    return changed


def linger_enabled():
    import getpass

    r = subprocess.run(["loginctl", "show-user", getpass.getuser(), "-p", "Linger", "--value"],
                       capture_output=True, text=True)
    return r.stdout.strip() == "yes"


def main(argv=None):
    p = _cli.parser("Install, (re)start and stop the chiller services of this machine according to lab.ini")
    p.add_argument("--file", help="chiller locations file (default: see lab5015utils.locations)")
    p.add_argument("-n", "--dry-run", action="store_true", help="only show what would be done")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    loc = locations.Locations(args.file)
    try:
        wanted, served = plan(loc)
    except ValueError as e:
        print(f"ERROR in {loc.path}: {e}")
        return 1
    print(f"Machine: {loc.here}   locations: {loc.path}")
    for c in loc.chillers(enabled_only=False):
        where = "here" if locations.is_here(c["host"], loc.here) else c["host"]
        state = "" if c["enabled"] else "   (disabled)"
        print(f"   {c['kind'].upper():5s} on {where} ({c['device']}, port {c['port']}, "
              f"alarms {'yes' if c['alarms'] else 'no'}){state}")
    print(f"   Telegram bot on {'here' if locations.is_here(loc.bot_host(), loc.here) else loc.bot_host()}")
    box = loc.box()
    if box:
        print(f"   box here: {box['sensor']} on {box['device']}, chiller {box['chiller'] or 'none'}, "
              f"page on port {loc.monitor_port()}")
    else:
        print("   no box here")

    if not UNITS_SOURCE.is_dir():
        print(f"ERROR: unit files not found in {UNITS_SOURCE}")
        return 1
    systemctl = Systemctl(args.dry_run)
    print("Units:")
    if install_units(args.dry_run):
        systemctl("daemon-reload")
    for unit in MANAGED:
        if unit in wanted:
            systemctl("enable", unit)
            systemctl("restart", unit)
        elif systemctl.is_enabled(unit) or systemctl.is_active(unit):
            systemctl("disable", "--now", unit)
    print("Running here:", ", ".join(wanted) if wanted else "nothing")

    todo = []
    if wanted and not linger_enabled():
        todo.append("sudo loginctl enable-linger $USER   # keep the services running without a login")
    todo += firewall_commands(loc, served)
    if todo:
        print("\nTo be done once with sudo (if not done yet):")
        for cmd in todo:
            print("  ", cmd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
