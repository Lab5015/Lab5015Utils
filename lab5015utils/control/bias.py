"""Power-up / power-down procedures of the front-end boards.

Each supply is set by a constant below (``ALDO_PS``, ``FEBD_PS``, ``LED_PS``):
``("2450", resource)`` for a Keithley 2450 or ``("2231A", resource, channel)``
for a channel of a Keithley 2231A. On the command line --port (and --ch for
the 2231A, --I-limit for the 2450) override it.

Command line::

    lab5015-aldo-bias --power 1 --target 46          # ramp, then monitor
    lab5015-febd-bias --power 1
    lab5015-led-bias  --power 1 --target 3.5
"""
import time

from .. import _cli, config
from ..errors import CommunicationError

# --- Supplies: ("2450", resource) or ("2231A", resource, channel)
ALDO_PS = ("2450", config.KEITHLEY_2450)
# ALDO_PS = ("2231A", "ASRL/dev/keithley2231A-0::INSTR", "CH1")
FEBD_PS = ("2231A", "ASRL/dev/keithley2231A-0::INSTR", "CH1")
LED_PS = ("2231A", "ASRL/dev/keithley2231A-0::INSTR", "CH2")

# current limit [A], used only on a Keithley 2450 (a 2231A keeps its own setting)
ALDO_I_LIMIT = 0.010
FEBD_I_LIMIT = 1.0  # to be checked before using a 2450 for the FEB-D
LED_I_LIMIT = 0.1  # to be checked before using a 2450 for the LED

# pause per 1 V step of the ALDO ramp [s]
ALDO_STEP_DELAY = {"2450": 0.1, "2231A": 0.5}

MODELS = ("2450", "2231A")


def ps_model(ps):
    """Model of a supply constant: "2450" or "2231A"."""
    model = str(ps[0]).upper()
    if model not in MODELS:
        raise ValueError(f"unknown supply {ps[0]!r}: use '2450' or '2231A'")
    return model


def open_ps(ps):
    """Open a supply: ``("2450", resource)`` or ``("2231A", resource, channel)``."""
    model = ps_model(ps)
    if model == "2450":
        from ..instruments.keithley2450 import Keithley2450

        return Keithley2450(ps[1])
    from ..instruments.keithley2231a import Keithley2231A

    if len(ps) < 3:
        raise ValueError("the Keithley 2231A needs a channel: ('2231A', resource, 'CH1')")
    return Keithley2231A(ps[1], ps[2])


def _read_iv(ps):
    """(current [A], voltage [V]) from a Keithley 2450 or 2231A."""
    if hasattr(ps, "meas_IV"):
        _, current, voltage = ps.meas_IV()
        return current, voltage
    return ps.meas_I(), ps.meas_V()


def _print_iv(voltage, current, end="\n"):
    print(f"   - Voltage: {voltage:6.2f} V   Current: {1000 * current:7.3f} mA", end=end, flush=True)


def aldo_bias(power, target=46, k=None, ps=ALDO_PS, i_limit=ALDO_I_LIMIT, nplc=0.1, step=1, step_delay=None,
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
    model = ps_model(ps)
    if step_delay is None:
        step_delay = ALDO_STEP_DELAY[model]
    if k is None:
        k = open_ps(ps)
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


def switch(power, voltage, ps, i_limit, k=None, nplc=1.0):
    """Set ``voltage`` and switch the output on (power=1), or set 0 V and
    switch the output off (power=0, nothing done if already off).

    On a 2231A only its channel is switched; on a 2450 the instrument is
    configured (source voltage, current limit ``i_limit``) before switching it on.
    """
    own = k is None
    if own:
        k = open_ps(ps)
    try:
        state = k.check_state()
        print(">> Output", "ON" if state else "OFF")
        if power:
            if not state and hasattr(k, "configure_source_V"):  # Keithley 2450
                k.configure_source_V(nplc=nplc)
                k.set_I_limit(i_limit)
            print(f">> Setting {voltage} V")
            k.set_V(voltage)
            time.sleep(0.2)
            if not state:
                k.set_state(1)
        elif state:
            print(">> Setting 0 V and switching off")
            k.set_V(0.0)
            time.sleep(0.5)
            k.set_state(0)
        else:
            print(">> Already off: doing nothing")
            return
        time.sleep(1.0)
        if k.check_state():
            current, measured = _read_iv(k)
            print(">> Output ON")
            _print_iv(measured, current)
        else:
            print(">> Output OFF")
    finally:
        if own:
            k.close()


def febd_bias(power, voltage=12.0, ps=FEBD_PS, i_limit=FEBD_I_LIMIT):
    """FEB-D: ``voltage`` and output on (power=1), or 0 V and output off (power=0)."""
    switch(power, voltage, ps, i_limit)


def led_bias(power, target=0.0, ps=LED_PS, i_limit=LED_I_LIMIT):
    """LED: ``target`` V and output on (power=1), or 0 V and output off (power=0)."""
    switch(power, float(target), ps, i_limit)


def _supply_options(p, ps, i_limit):
    """Add --port, and --ch (2231A) or --I-limit (2450); return the model."""
    model = ps_model(ps)
    p.add_argument("--port", default=ps[1], help="VISA resource (default %(default)s)")
    if model == "2231A":
        p.add_argument("--ch", default=ps[2] if len(ps) > 2 else None, help="channel (default %(default)s)")
    else:
        p.add_argument("--I-limit", type=float, default=i_limit, help="current limit [A] (default %(default)s)")
    return model


def _supply_from_args(model, args):
    return (model, args.port, args.ch) if model == "2231A" else (model, args.port)


@_cli.main_wrapper
def aldo_main(argv=None):
    model = ps_model(ALDO_PS)
    p = _cli.parser("Ramp the ALDO bias up or down (does nothing if already in the requested state), "
                    f"then monitor it. Supply: Keithley {model} (ALDO_PS in control/bias.py)")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: ramp up, 0: ramp down")
    p.add_argument("--target", type=int, default=46, help="target voltage [V] (default %(default)s)")
    _supply_options(p, ALDO_PS, ALDO_I_LIMIT)
    if model == "2450":
        p.add_argument("--nplc", type=float, default=0.1, help="NPLC (default %(default)s)")
    p.add_argument("--step-delay", type=float, default=ALDO_STEP_DELAY[model],
                   help="pause per 1 V step [s] (default %(default)s)")
    p.add_argument("--no-monitor", action="store_true", help="exit after the ramp instead of monitoring")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    ps = _supply_from_args(model, args)
    extra = {} if model == "2231A" else dict(i_limit=args.I_limit, nplc=args.nplc)
    k = open_ps(ps)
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
    model = ps_model(FEBD_PS)
    p = _cli.parser(f"Switch the FEB-D supply (12 V) on or off. Supply: Keithley {model} "
                    "(FEBD_PS in control/bias.py)")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: 12 V and output on, 0: 0 V and output off")
    _supply_options(p, FEBD_PS, FEBD_I_LIMIT)
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    febd_bias(args.power, ps=_supply_from_args(model, args), i_limit=getattr(args, "I_limit", FEBD_I_LIMIT))
    return 0


@_cli.main_wrapper
def led_main(argv=None):
    model = ps_model(LED_PS)
    p = _cli.parser(f"Set the LED bias. Supply: Keithley {model} (LED_PS in control/bias.py)")
    p.add_argument("--power", type=_cli.bool01, default=0, help="1: target and output on, 0: 0 V and output off")
    p.add_argument("--target", type=float, default=0.0, help="LED voltage [V]")
    _supply_options(p, LED_PS, LED_I_LIMIT)
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)
    led_bias(args.power, args.target, ps=_supply_from_args(model, args), i_limit=getattr(args, "I_limit", LED_I_LIMIT))
    return 0
