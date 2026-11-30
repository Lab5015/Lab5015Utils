"""Power-up / power-down procedures of the front-end boards.

The ALDO bias is on a Keithley 2450 (default; with ``--ps 2231a`` the old
procedure on Keithley 2231A supplies); FEB-D and LED are on a Keithley 2231A.
The supplies and channels used are set by the constants below (the command
line options --port / --ch override them).

Command line::

    lab5015-aldo-bias --power 1 --target 46          # Keithley 2450, then monitor
    lab5015-aldo-bias --ps 2231a --power 1 --target 46 [--combine-ps 1]
    lab5015-febd-bias --power 1 [--port RESOURCE --ch CH1]
    lab5015-led-bias  --power 1 --target 3.5 [--port RESOURCE --ch CH2]
"""
import time

from .. import _cli, config
from ..errors import CommunicationError

# --- Supplies: VISA resource and channel (CH1/CH2/CH3 on a multichannel 2231A)
# ALDO: Keithley 2450 (single channel), the one in use.
ALDO_PS = config.KEITHLEY_2450
# ALDO, old setup (--ps 2231a): Keithley 2231A; with --combine-ps 1 the voltage
# is split with a second supply/channel in series.
ALDO_2231A_PS = "ASRL/dev/keithley2231A-0::INSTR"
ALDO_2231A_CH = "CH1"
ALDO_2231A_COMBINE_PS = "ASRL/dev/keithley2231A-1::INSTR"
ALDO_2231A_COMBINE_CH = "CH1"
# FEB-D
FEBD_PS = "ASRL/dev/keithley2231A-1::INSTR"
FEBD_CH = "CH1"
# LED
LED_PS = "ASRL/dev/keithley2231A-1::INSTR"
LED_CH = "CH2"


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


def _print_iv(voltage, current, end="\n"):
    print(f"   - Voltage: {voltage:6.2f} V   Current: {1000 * current:7.3f} mA", end=end, flush=True)


def aldo_bias_2450(power, target=46, k=None, portname=ALDO_PS, i_limit=0.010, nplc=0.1,
                   step=1, step_delay=0.1, threshold=0.1):
    """Ramp the ALDO bias on the Keithley 2450 in ``step`` V steps.

    * power=1: if the output is already on above ``threshold`` V nothing is
      done; otherwise the instrument is configured, the source is set to 0 V,
      the output is switched on and the voltage is ramped up to ``target``.
    * power=0: if the output is on above ``threshold`` V the voltage is ramped
      down to 0 V (the output stays on, at 0 V); otherwise nothing is done.

    Returns the Keithley2450 object (to monitor it afterwards).
    """
    if k is None:
        from ..instruments.keithley2450 import Keithley2450

        k = Keithley2450(portname)
    state = k.check_state()
    if state:
        _, current, voltage = k.meas_IV()
        print(">> Output ON")
        _print_iv(voltage, current)
    else:
        voltage = 0.0
        print(">> Output OFF")

    if power:
        if state and voltage > threshold:
            print(">> Already on: doing nothing")
            return k
        print(">> Ramping up...")
        k.configure_source_V(nplc=nplc)
        k.set_I_limit(i_limit)
        k.set_V(0.0)
        k.set_state(1)
        voltages = range(0, int(target) + 1, step)
    else:
        if not (state and voltage > threshold):
            print(">> Doing nothing")
            return k
        print(">> Ramping down...")
        voltages = range(int(voltage), -1, -step)

    try:
        for v in voltages:
            k.set_V(v)
            _, current, measured = k.meas_IV()
            _print_iv(measured, current, end="\r")
            time.sleep(step_delay)
    except KeyboardInterrupt:
        print(f"\n>> Ramp interrupted: the output is left ON at {v} V")
        raise
    print("\n>> Ramping done")
    return k


aldo_bias = aldo_bias_2450  # default ALDO procedure


def monitor(k, period=0.2):
    """Print current and voltage until Ctrl-C (the instrument is not touched)."""
    print(">> Monitoring (Ctrl-C to quit, the output is left as it is)")
    try:
        while True:
            try:
                _, current, voltage = k.meas_IV()
                _print_iv(voltage, current, end="\r")
            except CommunicationError as e:
                print(f"\n>> {e}: reconnecting...")
                time.sleep(1)
                try:
                    k.reconnect()
                except Exception as e2:
                    print(f">> reconnection failed: {e2}")
            time.sleep(period)
    except KeyboardInterrupt:
        print()


def aldo_bias_2231a(power, target=46, combine_ps=False, threshold=0.1):
    """Ramp the ALDO bias up to ``target`` V (power=1) or down to 0 V (power=0)
    in 1 V steps. With ``combine_ps`` the voltage is split between two supplies
    in series (target/2 each, the second one taking the extra volt if odd)."""
    supplies = [(ALDO_2231A_PS, ALDO_2231A_CH)]
    if combine_ps:
        supplies.append((ALDO_2231A_COMBINE_PS, ALDO_2231A_COMBINE_CH))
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


def febd_bias(power, voltage=12.0, portname=FEBD_PS, channel=FEBD_CH):
    """Set the FEB-D supply to ``voltage`` (power=1) or to 0 V (power=0); the output stays on."""
    ps = _open(portname, channel)
    try:
        print(f"current voltage is {ps.meas_V():.2f} V")
        print("ramping up..." if power else "ramping down...")
        ps.set_V(voltage if power else 0.0)
        ps.set_state(1)
        time.sleep(1.0)
        print_readings(ps, delay=0.1)
    finally:
        ps.close()


def led_bias(power, target=0.0, portname=LED_PS, channel=LED_CH):
    """Set the LED supply to ``target`` V (power=1) or to 0 V (power=0)."""
    ps = _open(portname, channel)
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
    p = _cli.parser("Ramp the ALDO bias up or down (does nothing if already in the requested state)")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: ramp up, 0: ramp down")
    p.add_argument("--target", type=int, default=46, help="target voltage [V] (default %(default)s)")
    p.add_argument("--ps", choices=("2450", "2231a"), default="2450", help="power supply (default %(default)s)")
    p.add_argument("--port", default=ALDO_PS, help="Keithley 2450 VISA resource (default %(default)s)")
    p.add_argument("--I-limit", type=float, default=0.010, help="2450 current limit [A] (default %(default)s)")
    p.add_argument("--nplc", type=float, default=0.1, help="2450 NPLC (default %(default)s)")
    p.add_argument("--step-delay", type=float, default=0.1, help="2450 pause per 1 V step [s] (default %(default)s)")
    p.add_argument("--no-monitor", action="store_true", help="2450: exit after the ramp instead of monitoring")
    p.add_argument("--combine-ps", type=_cli.bool01, default=0, help="2231a: split the voltage on two supplies")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    if args.ps == "2231a":
        aldo_bias_2231a(args.power, args.target, args.combine_ps)
        return 0
    try:
        k = aldo_bias_2450(args.power, args.target, portname=args.port, i_limit=args.I_limit,
                           nplc=args.nplc, step_delay=args.step_delay)
    except KeyboardInterrupt:
        return 130
    try:
        if not args.no_monitor:
            monitor(k)
    finally:
        k.close()
    return 0


@_cli.main_wrapper
def febd_main(argv=None):
    p = _cli.parser("Switch the FEB-D supply (12 V) on or off")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: 12 V, 0: 0 V")
    p.add_argument("--port", default=FEBD_PS, help="VISA resource (default %(default)s)")
    p.add_argument("--ch", default=FEBD_CH, help="channel (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    febd_bias(args.power, portname=args.port, channel=args.ch)
    return 0


@_cli.main_wrapper
def led_main(argv=None):
    p = _cli.parser("Set the LED bias")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: set target, 0: set 0 V")
    p.add_argument("--target", type=float, default=0.0, help="LED voltage [V]")
    p.add_argument("--port", default=LED_PS, help="VISA resource (default %(default)s)")
    p.add_argument("--ch", default=LED_CH, help="channel (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    led_bias(args.power, args.target, portname=args.port, channel=args.ch)
    return 0
