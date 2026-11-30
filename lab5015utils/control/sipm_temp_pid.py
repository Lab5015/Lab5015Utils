"""Keep the SiPM temperature at a target value by adjusting the voltage of
the TEC, powered by a Keithley 2450, with a PD loop. The temperature is read
by the Arduino (field 4).

Command line: ``lab5015-sipm-temp-pid --target 22``. The TEC power supply is
switched off when the loop ends (Ctrl-C or error).
"""
import sys
import time
from datetime import datetime

from simple_pid import PID

from .. import _cli, config
from ..errors import Lab5015Error
from ..sensors.arduino_temp import read_arduino_temp

SIPM_TEMP_FIELD = 4
# TEC supply (Keithley 2450, single channel): VISA resource
TEC_PS = config.KEITHLEY_2450


class SipmTempController:
    """PD controller of the SiPM temperature.

    Args:
        target: temperature [C].
        tec: a Keithley2450 (or compatible); TEC_PS is opened if None.
    """

    def __init__(self, target=25.0, tec=None, kp=-0.25, ki=0.0, kd=-1.0, output_limit=2.0,
                 min_voltage=-5.0, max_voltage=5.0, min_temp_safe=-35.0, max_temp_safe=40.0, debug=True):
        self.target = float(target)
        if not min_temp_safe <= self.target <= max_temp_safe:
            raise ValueError(f"### ERROR: set temperature outside allowed range [{min_temp_safe}-{max_temp_safe}] C")
        if tec is None:
            from ..instruments.keithley2450 import Keithley2450

            tec = Keithley2450(TEC_PS)
        self.TEC = tec
        self.min_voltage = min_voltage
        self.max_voltage = max_voltage
        self.debug = debug
        self.state = self.TEC.check_state()
        self.sipm_temp = 25.0
        self.new_voltage = 0.0
        self.pid = PID(kp, ki, kd, setpoint=self.target)
        self.pid.output_limits = (-output_limit, output_limit)

    def power_on(self):
        if self.state == 0:
            print("--- powering on the PS")
            self.TEC.set_V(0.0)
            self.TEC.set_state(1)
            time.sleep(2)
            self.state = self.TEC.check_state()
            if self.state == 0:
                raise RuntimeError("### ERROR: PS did not power on")

    def power_off(self):
        if self.state == 1:
            print("--- powering off the PS")
            self.TEC.set_V(0.0)
            self.TEC.set_state(0)
            time.sleep(2)
            self.state = self.TEC.check_state()
            if self.state != 0:
                raise RuntimeError("### ERROR: PS did not power off")

    def compute_voltage(self, sipm_temp):
        """One PID step from the measured SiPM temperature; sets and returns the new TEC voltage."""
        self.power_on()
        self.sipm_temp = float(sipm_temp)
        self.new_voltage += self.pid(self.sipm_temp)
        self.new_voltage = min(max(self.new_voltage, self.min_voltage), self.max_voltage)  # safety
        if self.debug:
            t, I, V = self.TEC.meas_IV()
            print(datetime.now())
            p, i, d = self.pid.components
            print("== DEBUG == P=", p, "I=", i, "D=", d)
            print(f"--- setting TEC voltage to {self.new_voltage} V    "
                  f"[TEC power: {I * V} W   sipm temp: {self.sipm_temp} C]")
            sys.stdout.flush()
        self.TEC.set_V(self.new_voltage)
        return self.new_voltage


def read_sipm_temp_retry(port, retry_delay=2.0):
    while True:
        try:
            return float(read_arduino_temp(port)[SIPM_TEMP_FIELD])
        except Lab5015Error as e:
            print(e)
            time.sleep(retry_delay)


def main(argv=None):
    p = _cli.parser("SiPM temperature PD loop on the TEC (Keithley 2450 + Arduino sensor)")
    p.add_argument("--target", type=float, default=22.0, help="temperature [C] (default %(default)s)")
    p.add_argument("--port", default=TEC_PS, help="Keithley 2450 VISA resource (default %(default)s)")
    p.add_argument("--arduino", default=config.ARDUINO_TEMP, help="Arduino serial device")
    p.add_argument("--period", type=float, default=2.0, help="loop period [s]")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    from ..instruments.keithley2450 import Keithley2450

    try:
        ctrl = SipmTempController(args.target, tec=Keithley2450(args.port), kp=-0.5, kd=-1.0,
                                  min_temp_safe=10.0, max_temp_safe=40.0)
    except ValueError as e:
        print(f"{e}. Exiting...")
        return 1
    print(datetime.now())
    print(">>> PS::state:", ctrl.state)
    try:
        ctrl.power_on()
        sipm_temp = read_sipm_temp_retry(args.arduino)
        ctrl.new_voltage = ctrl.TEC.meas_IV()[2]
        print(f"--- [Current SiPM temperature: {sipm_temp} C]\n")
        while True:
            ctrl.compute_voltage(read_sipm_temp_retry(args.arduino))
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
