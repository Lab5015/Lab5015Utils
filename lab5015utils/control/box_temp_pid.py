"""Keep the climatic box at a target temperature by steering the chiller
water temperature with a PD loop.

Two ways to run it:

* from the box monitor page (``lab5015-box-monitor``): the page writes the box
  set point in ``var/state/box_temp_target.json`` and starts the systemd user
  unit ``lab5015-box-temp-pid.service`` (``lab5015-box-temp-pid --from-page``);
  "Stop" on the page stops the unit;
* by hand: ``lab5015-box-temp-pid --target 24``, stop with Ctrl-C.

The box is the one of this machine and the chiller the one cooling it
(``lab.ini``). While running it holds the chiller lock
(:mod:`lab5015utils.control.chiller_lock`), so no other program sends
commands. The target file is read again at every step: a new set point from
the page is followed without restarting. At every step the water set point is
kept within the chiller limits of ``lab.ini``, within target +- ``--max-delta``
and never below the box dew point + ``DEW_MARGIN`` (no condensation).
Each step is logged in ``var/chillers/box_pid.log``
(``date time target box_temp water_set``). On stop (Ctrl-C or SIGTERM) the
chiller is switched off.
"""
import json
import math
import signal
import sys
import time
from datetime import datetime

from simple_pid import PID

from .. import _cli, config, locations
from ..errors import Lab5015Error
from ..sensors.box_temp import dew_point, mean, read_box
from .chiller_lock import ChillerLock

MIN_TEMP_SAFE = 10.0
MAX_TEMP_SAFE = 40.0
DEW_MARGIN = 2.0        # water set point >= box dew point + DEW_MARGIN
BOX_MAX_AGE = 120.0     # s: older box readings are not used
OWNER = "lab5015-box-temp-pid"
TARGET_FILE = "box_temp_target.json"


# ------------------------------------------------------------ target and log
def target_path():
    return config.state_file(TARGET_FILE)


def write_target(value, source=""):
    """Store the box set point (read by the running PID at every step)."""
    path = target_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"target": round(float(value), 2), "source": source, "time": time.time()}))
    tmp.replace(path)


def read_target():
    """The stored box set point [C], or None."""
    try:
        value = float(json.loads(target_path().read_text())["target"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return value if math.isfinite(value) else None


def pid_log_path():
    return config.var_dir("chillers") / "box_pid.log"


def make_chiller(model, address):
    if model == "smc":
        from ..instruments.smc_chiller import SMChiller

        return SMChiller(address or config.SMC_SERVER)
    from ..instruments.lauda_chiller import LAUDAChiller

    return LAUDAChiller(address or config.LAUDA_SERVER)


# ------------------------------------------------------------------ the loop
class BoxTempPID:
    """One PD step at a time: box temperature -> chiller water set point.

    The PID output is added to the water set point at each step (as in the
    original setBoxTemp_PID.py), limited to +- ``max_delta``.
    """

    def __init__(self, chiller, target, limits=(MIN_TEMP_SAFE, MAX_TEMP_SAFE), max_delta=8.0,
                 kp=0.3, ki=0.0, kd=70.0, box_reader=None, follow_file=False, log_path=None, out=print):
        self.chiller = chiller
        self.set_min, self.set_max = limits
        self.max_delta = max_delta
        self.box_reader = box_reader or (lambda: read_box(BOX_MAX_AGE)[1])
        self.follow_file = follow_file
        self.log_path = log_path or pid_log_path()
        self.out = out
        self.pid = PID(kp, ki, kd, setpoint=target)
        self.pid.output_limits = (-max_delta, max_delta)
        self.target = None
        self.water_set = None   # last value sent to the chiller (rounded to 0.1 C)
        self._water = None      # same, not rounded: small PID steps add up
        self.set_target(target)

    def set_target(self, target):
        target = float(target)
        if not MIN_TEMP_SAFE <= target <= MAX_TEMP_SAFE:
            raise ValueError(f"box set point {target} C outside {MIN_TEMP_SAFE:g}-{MAX_TEMP_SAFE:g} C")
        self.target = target
        self.pid.setpoint = target

    def bounds(self, dew):
        """(lowest, highest) water set point allowed now."""
        low = max(self.target - self.max_delta, self.set_min)
        if dew is not None and math.isfinite(dew):
            low = max(low, dew + DEW_MARGIN)
        high = min(self.target + self.max_delta, self.set_max)
        return low, max(high, low)  # condensation safety wins over the upper limit

    def read_box(self):
        """(mean box temperature, highest dew point) from the box logger."""
        pairs = self.box_reader()
        temp = mean([T for T, _ in pairs])
        if not math.isfinite(temp):
            raise Lab5015Error("no valid box temperature reading")
        dews = [d for d in (dew_point(T, RH) for T, RH in pairs) if math.isfinite(d)]
        return temp, (max(dews) if dews else None)

    def write_water(self, value, box_temp, note=""):
        value = round(value, 1)
        try:
            water = self.chiller.read_meas_temp()
        except Lab5015Error:
            water = float("nan")
        self.out(f"--- chiller water set point {value} C   [box set point {self.target} C   box {box_temp:.2f} C   "
                 f"water {water} C]{note}")
        self.chiller.write_set_temp(value)
        self.water_set = value
        with open(self.log_path, "a") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {self.target:.2f} {box_temp:.3f} {value:.1f}\n")

    def start(self, initial_water=None):
        """First water set point (the target if not given), within the bounds."""
        box_temp, dew = self.read_box()
        low, high = self.bounds(dew)
        value = self.target if initial_water is None else initial_water
        self._water = min(max(value, low), high)
        self.write_water(self._water, box_temp, "   (start)")

    def step(self):
        if self.follow_file:
            new = read_target()
            if new is not None and new != self.target:
                self.out(f"--- new box set point {new} C (was {self.target} C)")
                self.set_target(new)
        box_temp, dew = self.read_box()
        value = (self._water if self._water is not None else self.target) + self.pid(box_temp)
        low, high = self.bounds(dew)
        clamped = min(max(value, low), high)
        self._water = clamped
        note = ""
        if dew is not None and value < low and low == dew + DEW_MARGIN:
            note = f"   (limited by the dew point {dew:.1f} C + {DEW_MARGIN:g})"
        p_, i_, d_ = self.pid.components
        self.out(f"== P={p_:.3f} I={i_:.3f} D={d_:.3f}")
        self.write_water(clamped, box_temp, note)
        return round(clamped, 1)


# --------------------------------------------------------------- the program
class _Stop(Exception):
    pass


def _on_sigterm(signum, frame):
    raise _Stop()


def main(argv=None):
    loc = locations.load()
    box = loc.box() or {}
    p = _cli.parser("Box temperature PD loop acting on the chiller")
    p.add_argument("--target", type=float, help="box temperature [C] (stored as the current box set point)")
    p.add_argument("--from-page", action="store_true",
                   help="started by the box monitor page: set point from var/state/box_temp_target.json")
    p.add_argument("--chiller", choices=("smc", "lauda"), default=box.get("chiller") or "smc",
                   help="chiller (default: the one cooling this box in lab.ini, %(default)s)")
    p.add_argument("--address", help="chiller server address (default: from lab.ini)")
    p.add_argument("--initialDelay", type=float, default=30.0, help="wait after the first setting [s] (default %(default)s)")
    p.add_argument("--initialTemp", type=float, help="first water temperature [C] (default: the box set point)")
    p.add_argument("--period", type=float, default=30.0, help="loop period [s] (default %(default)s)")
    p.add_argument("--max-delta", type=float, default=8.0,
                   help="water temperature allowed within target +- MAX_DELTA [C] (default %(default)s)")
    p.add_argument("--kp", type=float, default=0.3)
    p.add_argument("--ki", type=float, default=0.0)
    p.add_argument("--kd", type=float, default=70.0)
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    if args.target is not None:
        if not MIN_TEMP_SAFE <= args.target <= MAX_TEMP_SAFE:
            print(f"### ERROR: set temperature outside allowed range [{MIN_TEMP_SAFE}-{MAX_TEMP_SAFE}]. Exiting...")
            return 1
        write_target(args.target, "command line")
    elif not args.from_page:
        p.error("give --target (or --from-page)")
    target = read_target()
    if target is None:
        print(f"### ERROR: no box set point in {target_path()}. Exiting...")
        return 1

    try:
        c = loc.chiller(args.chiller)
        limits = (max(c["set_min"], MIN_TEMP_SAFE), min(c["set_max"], MAX_TEMP_SAFE))
    except (KeyError, ValueError, TypeError):
        limits = (MIN_TEMP_SAFE, MAX_TEMP_SAFE)

    lock = ChillerLock(f"{OWNER} (box set point from {'the page' if args.from_page else 'the command line'})")
    try:
        lock.acquire()
    except Lab5015Error as e:
        print(f"### ERROR: {e}")
        return 2
    signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        return _run(args, target, limits)
    finally:
        lock.release()


def _run(args, target, limits):
    try:
        chiller = make_chiller(args.chiller, args.address)
        state = chiller.check_state()
    except Lab5015Error as e:
        print(f"### ERROR: cannot talk to the chiller: {e}")
        return 2
    loop = BoxTempPID(chiller, target, limits, args.max_delta, args.kp, args.ki, args.kd,
                      follow_file=True, out=lambda s: (print(s), sys.stdout.flush()))
    try:
        print(datetime.now())
        print(">>> chiller state:", state)
        if state == 0:
            print("--- powering on the chiller")
            chiller.set_state(1)
            time.sleep(5)
            state = chiller.check_state()
            print(">>> chiller state:", state)
            if state == 0:
                print("### ERROR: chiller did not power on. Exiting...")
                return 2
        _retry(loop.start, args.initialTemp)
        print(f"--- sleeping for {args.initialDelay} s\n")
        sys.stdout.flush()
        time.sleep(args.initialDelay)
        while True:
            print(datetime.now())
            _retry(loop.step)
            print(f"--- sleeping for {args.period} s\n")
            sys.stdout.flush()
            time.sleep(args.period)
    except (KeyboardInterrupt, _Stop):
        pass

    print("--- powering off the chiller")
    try:
        chiller.set_state(0)
        time.sleep(5)
        state = chiller.check_state()
    except Lab5015Error as e:
        print(f"### ERROR: cannot switch the chiller off: {e}")
        return 3
    print(">>> chiller state:", state)
    if state == 1:
        print("### ERROR: chiller did not power off. Exiting...")
        return 3
    print("bye")
    return 0


def _retry(func, *a, delay=10.0):
    """Call func until it works: the box reading or the chiller may be unavailable for a while."""
    while True:
        try:
            return func(*a)
        except (Lab5015Error, ValueError) as e:
            print(f"### WARNING: {e}: retrying in {delay:g} s")
            sys.stdout.flush()
            time.sleep(delay)


if __name__ == "__main__":
    raise SystemExit(main())
