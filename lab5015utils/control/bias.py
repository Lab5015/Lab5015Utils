"""Power-up / power-down procedures of the front-end boards, on Keithley
2231A power supplies.

Command line::

    lab5015-aldo-bias --power 1 --target 46 [--combine-ps 1]
    lab5015-febd-bias --power 1
    lab5015-led-bias  --power 1 --target 3.5
"""
import time

from .. import _cli

ALDO_PS = "ASRL/dev/keithley2231A-0::INSTR"
SECOND_PS = "ASRL/dev/keithley2231A-1::INSTR"


def _open(portname, channel):
    from ..instruments.keithley2231a import Keithley2231A

    return Keithley2231A(portname, channel)


def ramp(ps, voltages, delay=0.5):
    """Set the voltages one after the other (output on), waiting ``delay`` s each."""
    for v in voltages:
        ps.set_V(v)
        ps.set_state(1)
        time.sleep(delay)


def print_readings(ps, delay=2.0):
    time.sleep(delay)
    print(f"voltage: {ps.meas_V():.2f} V   current: {ps.meas_I():.3f} A")


def aldo_bias(power, target=46, combine_ps=False, threshold=0.1):
    """Ramp the ALDO bias up to ``target`` V (power=1) or down to 0 V (power=0)
    in 1 V steps. With ``combine_ps`` the voltage is split between two supplies
    in series (target/2 each, the second one taking the extra volt if odd)."""
    supplies = [(ALDO_PS, "CH1"), (SECOND_PS, "CH1")] if combine_ps else [(ALDO_PS, "CH1")]
    for index, (portname, channel) in enumerate(supplies):
        ps = _open(portname, channel)
        try:
            v_now = ps.meas_V()
            print(f"current voltage is {v_now:.2f} V")
            ps_target = int((int(target) + index) / 2) if combine_ps else int(target)
            if power and v_now < threshold:
                print("ramping up...")
                ramp(ps, range(0, ps_target + 1))
            elif not power and v_now > threshold:
                print("ramping down...")
                ramp(ps, range(int(v_now), -1, -1))
            else:
                print("doing nothing")
            print_readings(ps)
        finally:
            ps.close()


def febd_bias(power, voltage=12.0):
    """Set the FEB-D supply to ``voltage`` (power=1) or to 0 V (power=0); the output stays on."""
    ps = _open(SECOND_PS, "CH1")
    try:
        print(f"current voltage is {ps.meas_V():.2f} V")
        print("ramping up..." if power else "ramping down...")
        ps.set_V(voltage if power else 0.0)
        ps.set_state(1)
        time.sleep(1.0)
        print_readings(ps, delay=0.1)
    finally:
        ps.close()


def led_bias(power, target=0.0):
    """Set the LED supply to ``target`` V (power=1) or to 0 V (power=0)."""
    ps = _open(SECOND_PS, "CH2")
    try:
        state = ps.check_state()
        if power:
            ps.set_V(float(target))
            time.sleep(0.2)
            if state == 0:
                ps.set_state(1)
        elif state == 1:
            ps.set_V(0.0)
            time.sleep(0.2)
        else:
            print("do nothing")
            return
        print(ps.check_state(), ps.meas_V(), ps.meas_I())
    finally:
        ps.close()


@_cli.main_wrapper
def aldo_main(argv=None):
    p = _cli.parser("Ramp the ALDO bias up or down")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: ramp up, 0: ramp down")
    p.add_argument("--target", type=int, default=46, help="target voltage [V] (default %(default)s)")
    p.add_argument("--combine-ps", type=_cli.bool01, default=0, help="split the voltage on two supplies")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    aldo_bias(args.power, args.target, args.combine_ps)
    return 0


@_cli.main_wrapper
def febd_main(argv=None):
    p = _cli.parser("Switch the FEB-D supply (12 V) on or off")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: 12 V, 0: 0 V")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    febd_bias(args.power)
    return 0


@_cli.main_wrapper
def led_main(argv=None):
    p = _cli.parser("Set the LED bias")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: set target, 0: set 0 V")
    p.add_argument("--target", type=float, default=0.0, help="LED voltage [V]")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    led_bias(args.power, args.target)
    return 0
