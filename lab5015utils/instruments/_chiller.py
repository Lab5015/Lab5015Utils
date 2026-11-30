"""Code shared by the chiller modules: state bookkeeping and command-line tool."""
import time
from datetime import datetime

from .. import _cli, config

STATE_FILE_NAME = "chillerState.txt"


def record_chiller_state(value):
    """Write the last commanded chiller state.

    The file modification time tells the SMC alarm monitor that the state has
    just been changed on purpose, so it skips the pressure checks for a while.
    """
    config.state_file(STATE_FILE_NAME).write_text(str(int(value)))


def last_state_change():
    """Time of the last commanded state change, or None if never recorded."""
    f = config.state_file(STATE_FILE_NAME)
    if not f.exists():
        return None
    return datetime.fromtimestamp(f.stat().st_mtime)


def run_cli(name, make_chiller, default_address, argv=None, has_pressure=False):
    p = _cli.parser(f"Drive the {name} chiller")
    p.add_argument("--address", default=default_address, help="server address (default %(default)s)")
    p.add_argument("--timeout", type=float, default=10.0, help="reply timeout [s] (default %(default)s)")
    p.add_argument("--check-state", action="store_true", help="print the state (0: OFF, 1: RUNNING)")
    p.add_argument("--water-temp", action="store_true", help="print the measured water temperature [C]")
    p.add_argument("--read-set-temp", action="store_true", help="print the set temperature [C]")
    if has_pressure:
        p.add_argument("--pressure", action="store_true", help="print the measured pressure [MPa]")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--power-on", action="store_true", help="switch the chiller on")
    g.add_argument("--power-off", action="store_true", help="switch the chiller off")
    p.add_argument("--set-temp", type=float, metavar="T",
                   help="set the water temperature to T [C] (switches the chiller on if needed)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    chiller = make_chiller(args.address, args.timeout)
    state = chiller.check_state()

    if args.check_state:
        print(state)
    if args.water_temp:
        print(chiller.read_meas_temp())
    if args.read_set_temp:
        print(chiller.read_set_temp())
    if has_pressure and args.pressure:
        print(chiller.read_meas_press())

    if args.power_on:
        if state == 1:
            print("Chiller is already on. Doing nothing...")
        else:
            print("Power on chiller")
            chiller.set_state(1)
            state = 1
            time.sleep(1)
    if args.power_off:
        if state == 0:
            print("Chiller is already off. Doing nothing...")
        else:
            print("Power off chiller")
            chiller.set_state(0)
            state = 0
            time.sleep(1)

    if args.set_temp is not None:
        if state == 0:
            print("Power on chiller")
            chiller.set_state(1)
        print("set temp to", args.set_temp)
        chiller.write_set_temp(args.set_temp)
    return 0
