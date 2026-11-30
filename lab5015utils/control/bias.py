"""Power-up / power-down procedures of the front-end boards.

The supplies are set by the constants below: ALDO on a Keithley 2450 or on a
Keithley 2231A channel (``ALDO_PS``), FEB-D and LED on Keithley 2231A channels.
The command line options --port / --ch override the resource and the channel.

Command line::

    lab5015-aldo-bias --power 1 --target 46          # ramp, then monitor
    lab5015-febd-bias --power 1 [--port RESOURCE --ch CH1]
    lab5015-led-bias  --power 1 --target 3.5 [--port RESOURCE --ch CH2]
"""
import time

from .. import _cli, config
from ..errors import CommunicationError

# --- Supplies
# ALDO: ("2450", resource) or ("2231A", resource, channel)
ALDO_PS = ("2450", config.KEITHLEY_2450)
# ALDO_PS = ("2231A", "ASRL/dev/keithley2231A-0::INSTR", "CH1")

# FEB-D and LED: Keithley 2231A resource and channel
FEBD_PS = "ASRL/dev/keithley2231A-1::INSTR"
FEBD_CH = "CH1"
LED_PS = "ASRL/dev/keithley2231A-1::INSTR"
LED_CH = "CH2"

# pause per 1 V step of the ALDO ramp [s]
ALDO_STEP_DELAY = {"2450": 0.1, "2231A": 0.5}


def _open(portname, channel):
    from ..instruments.keithley2231a import Keithley2231A

    return Keithley2231A(portname, channel)


def print_readings(ps, delay=2.0):
    time.sleep(delay)
    print(f"voltage: {ps.meas_V():.2f} V   current: {ps.meas_I():.3f} A")


def _read_iv(ps):
    """(current [A], voltage [V]) from a Keithley 2450 or 2231A."""
    if hasattr(ps, "meas_IV"):
        _, current, voltage = ps.meas_IV()
        return current, voltage
    return ps.meas_I(), ps.meas_V()


def _print_iv(voltage, current, end="\n"):
    print(f"   - Voltage: {voltage:6.2f} V   Current: {1000 * current:7.3f} mA", end=end, flush=True)


def _aldo_model(ps):
    model = str(ps[0]).upper()
    if model not in ALDO_STEP_DELAY:
        raise ValueError(f"unknown ALDO supply {ps[0]!r}: use '2450' or '2231A'")
    return model


def open_aldo(ps=ALDO_PS):
    """Open the ALDO supply: ``("2450", resource)`` or ``("2231A", resource, channel)``."""
    model = _aldo_model(ps)
    if model == "2450":
        from ..instruments.keithley2450 import Keithley2450

        return Keithley2450(ps[1])
    from ..instruments.keithley2231a import Keithley2231A

    if len(ps) < 3:
        raise ValueError("the Keithley 2231A needs a channel: ('2231A', resource, 'CH1')")
    return Keithley2231A(ps[1], ps[2])


def aldo_bias(power, target=46, k=None, ps=ALDO_PS, i_limit=0.010, nplc=0.1, step=1, step_delay=None,
              threshold=0.1):
    """Ramp the ALDO bias in ``step`` V steps on the supply ``ps`` (see ALDO_PS).

    * power=1: if the output is already on above ``threshold`` V nothing is
      done; otherwise the source is set to 0 V, the output is switched on and
      the voltage is ramped up to ``target`` (on the 2450 the instrument is
      first configured: source voltage, current limit ``i_limit``, ``nplc``).
    * power=0: if the output is on above ``threshold`` V the voltage is ramped
      down to 0 V (the output stays on, at 0 V); otherwise nothing is done.

    ``k`` is an already open supply (``ps`` is then used only for the defaults).
    Returns the supply object (to monitor it afterwards).
    """
    model = _aldo_model(ps)
    if step_delay is None:
        step_delay = ALDO_STEP_DELAY[model]
    if k is None:
        k = open_aldo(ps)
    state = k.check_state()
    if state:
        current, voltage = _read_iv(k)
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
        if hasattr(k, "configure_source_V"):  # Keithley 2450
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
            current, measured = _read_iv(k)
            _print_iv(measured, current, end="\r")
            time.sleep(step_delay)
    except KeyboardInterrupt:
        print(f"\n>> Ramp interrupted: the output is left ON at {v} V")
        raise
    print("\n>> Ramping done")
    return k


def monitor(k, period=0.2):
    """Print current and voltage until Ctrl-C (the instrument is not touched)."""
    print(">> Monitoring (Ctrl-C to quit, the output is left as it is)")
    try:
        while True:
            try:
                current, voltage = _read_iv(k)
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
    model = _aldo_model(ALDO_PS)
    p = _cli.parser("Ramp the ALDO bias up or down (does nothing if already in the requested state), "
                    f"then monitor it. Supply: Keithley {model} (ALDO_PS in control/bias.py)")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: ramp up, 0: ramp down")
    p.add_argument("--target", type=int, default=46, help="target voltage [V] (default %(default)s)")
    p.add_argument("--port", default=ALDO_PS[1], help="VISA resource (default %(default)s)")
    if model == "2231A":
        p.add_argument("--ch", default=ALDO_PS[2] if len(ALDO_PS) > 2 else None,
                       help="channel (default %(default)s)")
    else:
        p.add_argument("--I-limit", type=float, default=0.010, help="current limit [A] (default %(default)s)")
        p.add_argument("--nplc", type=float, default=0.1, help="NPLC (default %(default)s)")
    p.add_argument("--step-delay", type=float, default=ALDO_STEP_DELAY[model],
                   help="pause per 1 V step [s] (default %(default)s)")
    p.add_argument("--no-monitor", action="store_true", help="exit after the ramp instead of monitoring")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    ps = (model, args.port, args.ch) if model == "2231A" else (model, args.port)
    extra = {} if model == "2231A" else dict(i_limit=args.I_limit, nplc=args.nplc)
    k = open_aldo(ps)
    try:
        try:
            aldo_bias(args.power, args.target, k=k, ps=ps, step_delay=args.step_delay, **extra)
        except KeyboardInterrupt:
            return 130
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
