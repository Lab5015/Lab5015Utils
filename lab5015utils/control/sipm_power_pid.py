"""Keep the power delivered to the SiPMs constant by adjusting the voltage of
a Keithley 2231A channel with a PD loop.

Command line: ``lab5015-sipm-power-pid --target 0.435``. The power supply is
switched off when the loop ends (Ctrl-C or error).
"""
import sys
import time
from datetime import datetime

from simple_pid import PID

from .. import _cli, config

# SiPM supply: VISA resource and channel
SIPM_PS = config.KEITHLEY_2231A
SIPM_CH = "CH1"


class SipmPowerController:
    """PD controller of the SiPM power.

    Args:
        target: power [W].
        ps: a Keithley2231A (or compatible) already on the right channel;
            by default SIPM_PS / SIPM_CH is opened.
        cable_resistance: resistance of the cable [Ohm], subtracted from the power.
    """

    def __init__(self, target=0.432, ps=None, kp=0.5, ki=0.0, kd=1.0, output_limit=0.5,
                 min_voltage=0.0, max_voltage=2.0, max_power=2.0, cable_resistance=1.2, debug=True):
        self.target = float(target)
        if not 0.0 <= self.target <= max_power:
            raise ValueError(f"### ERROR: set power outside allowed range [0-{max_power}] W")
        if ps is None:
            from ..instruments.keithley2231a import Keithley2231A

            ps = Keithley2231A(SIPM_PS, chName=SIPM_CH)
        self.sipm = ps
        self.min_voltage = min_voltage
        self.max_voltage = max_voltage
        self.cable_resistance = cable_resistance
        self.debug = debug
        self.state = self.sipm.check_state()
        self.I = self.V = self.P = 0.0
        self.new_voltage = 0.0
        self.pid = PID(kp, ki, kd, setpoint=self.target)
        self.pid.output_limits = (-output_limit, output_limit)

    def power(self, current, voltage):
        """Power on the SiPMs [W] (cable losses removed)."""
        return current * voltage - current * current * self.cable_resistance

    def power_on(self):
        if self.state == 0:
            print("--- powering on the PS")
            self.sipm.set_V(0.0)
            self.sipm.set_state(1)
            time.sleep(2)
            self.state = self.sipm.check_state()
            if self.state == 0:
                raise RuntimeError("### ERROR: PS did not power on")

    def power_off(self):
        if self.state == 1:
            print("--- powering off the PS")
            self.sipm.set_V(0.0)
            self.sipm.set_state(0)
            time.sleep(2)
            self.state = self.sipm.check_state()
            if self.state != 0:
                raise RuntimeError("### ERROR: PS did not power off")

    def compute_voltage(self, I, V):
        """One PID step from the measured current and voltage; sets and returns the new voltage."""
        self.power_on()
        self.I, self.V = I, V
        self.P = self.power(I, V)
        self.new_voltage += self.pid(self.P)
        self.new_voltage = min(max(self.new_voltage, self.min_voltage), self.max_voltage)  # safety
        if self.debug:
            print(datetime.now())
            p, i, d = self.pid.components
            print("== DEBUG == P=", p, "I=", i, "D=", d)
            print(f"--- setting SiPM voltage to {self.new_voltage} V    "
                  f"[sipm current: {self.I} sipm power: {self.P} W]")
            sys.stdout.flush()
        self.sipm.set_V(self.new_voltage)
        return self.new_voltage

    def step(self):
        """Measure, then do one PID step."""
        return self.compute_voltage(self.sipm.meas_I(), self.sipm.meas_V())


def main(argv=None):
    p = _cli.parser("SiPM power PD loop on a Keithley 2231A channel")
    p.add_argument("--target", type=float, default=0.435, help="power [W] (default %(default)s)")
    p.add_argument("--port", default=SIPM_PS, help="VISA resource (default %(default)s)")
    p.add_argument("--ch", "--channel", dest="channel", default=SIPM_CH, help="channel (default %(default)s)")
    p.add_argument("--period", type=float, default=1.0, help="loop period [s]")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    from ..instruments.keithley2231a import Keithley2231A

    try:
        ctrl = SipmPowerController(args.target, ps=Keithley2231A(args.port, args.channel))
    except ValueError as e:
        print(f"{e}. Exiting...")
        return 1
    print(datetime.now())
    print(">>> PS::state:", ctrl.state)
    try:
        ctrl.power_on()
        ctrl.new_voltage = ctrl.sipm.meas_V()
        I = ctrl.sipm.meas_I()
        print(f"--- [Current SiPM power: {ctrl.power(I, ctrl.new_voltage)} W]\n")
        while True:
            ctrl.step()
            print(f"--- sleeping for {args.period} s   [kill at any time with ctrl-C]\n")
            sys.stdout.flush()
            time.sleep(args.period)
    except KeyboardInterrupt:
        pass
    finally:
        ctrl.state = 1
        ctrl.power_off()
        print(">>> PS::state:", ctrl.state)
    print("bye")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
