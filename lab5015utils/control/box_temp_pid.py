"""Keep the climatic box at a target temperature by steering the chiller
water temperature with a PD loop.

Command line: ``lab5015-box-temp-pid --target 24``. The box is the one of
this machine and the chiller the one cooling it (``lab.ini``). While running
it holds the chiller lock (:mod:`lab5015utils.control.chiller_lock`), so the
box monitor page does not send commands. Stop with Ctrl-C: the chiller is
then switched off.
"""
import sys
import time
from datetime import datetime

from simple_pid import PID

from .. import _cli, config, locations
from ..errors import Lab5015Error
from ..sensors.box_temp import read_box_temp
from .chiller_lock import ChillerLock

MIN_TEMP_SAFE = 10.0
MAX_TEMP_SAFE = 40.0


def make_chiller(model, address):
    if model == "smc":
        from ..instruments.smc_chiller import SMChiller

        return SMChiller(address or config.SMC_SERVER)
    from ..instruments.lauda_chiller import LAUDAChiller

    return LAUDAChiller(address or config.LAUDA_SERVER)


def read_box_temp_retry(retry_delay=5.0):
    while True:
        try:
            return float(read_box_temp())
        except Lab5015Error as e:
            print(e)
            time.sleep(retry_delay)


def main(argv=None):
    box = locations.load().box() or {}
    p = _cli.parser("Box temperature PD loop acting on the chiller")
    p.add_argument("--target", type=float, default=24.0, help="box temperature [C] (default %(default)s)")
    p.add_argument("--chiller", choices=("smc", "lauda"), default=box.get("chiller") or "smc",
                   help="chiller (default: the one cooling this box in lab.ini, %(default)s)")
    p.add_argument("--address", help="chiller server address (default: from lab.ini)")
    p.add_argument("--initialDelay", type=float, default=30.0, help="wait after the first setting [s] (default %(default)s)")
    p.add_argument("--initialTemp", type=float, default=24.0, help="first water temperature [C] (default %(default)s)")
    p.add_argument("--period", type=float, default=30.0, help="loop period [s] (default %(default)s)")
    p.add_argument("--max-delta", type=float, default=8.0,
                   help="water temperature allowed within target +- MAX_DELTA [C] (default %(default)s)")
    p.add_argument("--kp", type=float, default=0.3)
    p.add_argument("--ki", type=float, default=0.0)
    p.add_argument("--kd", type=float, default=70.0)
    p.add_argument("--quiet", action="store_true", help="do not print the PID components")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    if not MIN_TEMP_SAFE <= args.target <= MAX_TEMP_SAFE:
        print(f"### ERROR: set temperature outside allowed range [{MIN_TEMP_SAFE}-{MAX_TEMP_SAFE}]. Exiting...")
        return 1
    # the interval needs to be symmetric not to diverge when a temperature spike occurs
    min_temp = args.target - args.max_delta
    max_temp = args.target + args.max_delta

    lock = ChillerLock(f"lab5015-box-temp-pid (target {args.target} C)")
    try:
        lock.acquire()
    except Lab5015Error as e:
        print(f"### ERROR: {e}")
        return 2
    try:
        return _run(args, min_temp, max_temp)
    finally:
        lock.release()


def _run(args, min_temp, max_temp):
    try:
        chiller = make_chiller(args.chiller, args.address)
        state = chiller.check_state()
    except Lab5015Error as e:
        print(f"### ERROR: cannot talk to the chiller: {e}")
        return 2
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

    try:
        box_temp = read_box_temp_retry()
        new_temp = args.initialTemp
        water_temp = chiller.read_meas_temp()
        print(f"--- setting chiller water temperature at {new_temp} C   "
              f"[box temperature: {box_temp} C   water temperature: {water_temp} C]")
        chiller.write_set_temp(new_temp)
        print(f"--- sleeping for {args.initialDelay} s\n")
        sys.stdout.flush()
        time.sleep(args.initialDelay)

        pid = PID(args.kp, args.ki, args.kd, setpoint=args.target)
        pid.output_limits = (min_temp - args.target, max_temp - args.target)

        while True:
            print(datetime.now())
            box_temp = read_box_temp_retry()
            new_temp += pid(box_temp)
            new_temp = min(max(new_temp, min_temp), max_temp)  # safety
            if not args.quiet:
                p_, i_, d_ = pid.components
                print("== DEBUG == P=", p_, "I=", i_, "D=", d_)
            try:
                water_temp = chiller.read_meas_temp()
                print(f"--- setting chiller water temperature at {round(new_temp, 1)} C   "
                      f"[box temperature: {box_temp} C   water temperature: {water_temp} C]")
                chiller.write_set_temp(round(new_temp, 1))
            except Lab5015Error as e:
                print(f"### WARNING: chiller communication failed, retrying at the next step: {e}")
            print(f"--- sleeping for {args.period} s   [kill at any time with ctrl-C]\n")
            sys.stdout.flush()
            time.sleep(args.period)
    except KeyboardInterrupt:
        pass

    print("--- powering off the chiller")
    chiller.set_state(0)
    time.sleep(5)
    state = chiller.check_state()
    print(">>> chiller state:", state)
    if state == 1:
        print("### ERROR: chiller did not power off. Exiting...")
        return 3
    print("bye")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
