"""Chiller alarms (SMC or LAUDA), sent to Telegram.

Every ``period`` seconds the chiller is read through its ZMQ server:

* communication: if the chiller was running at the last good reading, alarm
  after ``comm_failures_alarm`` failed readings in a row (and a message when
  it answers again). A chiller that was off, or never answered since the
  monitor started, is taken as switched off: no alarm, only a log line, and
  the checks resume by themselves when it answers again. So the alarms can
  stay enabled for a chiller that is often switched off;
* pressure (SMC only): if the chiller is running and the pressure is outside
  [low, high], alarm and switch the chiller off;
* temperature: if the chiller is running and the water stays more than
  ``temp_tolerance`` from the set temperature, warning after ``temp_warn_after``
  seconds and chiller switched off after ``temp_off_after`` seconds. The time
  is counted only while the water is not getting closer to the set
  temperature: every improvement of ``temp_progress`` restarts it, so a
  slow but steady cool-down is not an alarm.

Pressure and temperature are not stable while the chiller starts or stops, so
the checks are skipped for ``transition_delay`` seconds after the monitor sees
the state change (whoever switched the chiller, from any machine), and for
``state_change_delay`` seconds after a state change commanded from this machine.

Command line::

    lab5015-chiller-alarms --chiller smc [--log chiller_alarms.log]
    lab5015-chiller-alarms --chiller lauda --temp-tolerance 3 --temp-warn-min 10 --temp-off-min 15
"""
import logging
import logging.handlers
import time
from datetime import datetime
from pathlib import Path

from .. import _cli, config
from ..errors import Lab5015Error
from ..instruments._chiller import last_state_change
from .telegram import TelegramBot, TelegramHandler, get_chat_ids

log = logging.getLogger(__name__)

CHILLERS = ("smc", "lauda")


class ChillerAlarmMonitor:
    """
    Args:
        chiller: an SMChiller or LAUDAChiller (client of the ZMQ server).
        alarm_logger: logger whose WARNING/ERROR records are the alarms.
        name: chiller name used in the messages.
        data_logger: optional logger receiving one line per reading.
        press_range: (low, high) allowed pressure when running [MPa], or None
            for no pressure check (LAUDA).
        temp_tolerance: allowed |water - set| temperature [C], or None for no
            temperature check.
        temp_warn_after, temp_off_after: time out of tolerance before the
            warning and before switching off [s].
        temp_progress: approach to the set temperature [C] that restarts the time.
        state_change_delay: skip the checks for this long after a state change
            commanded from this machine [s].
        transition_delay: skip the checks for this long after the state read
            from the chiller changes [s].
        comm_failures_alarm: consecutive failed readings before the
            "not responding" alarm.
        clock: monotonic time source [s] (for the tests).
    """

    def __init__(self, chiller, alarm_logger, name="chiller", data_logger=None, press_range=None,
                 temp_tolerance=3.0, temp_warn_after=600.0, temp_off_after=900.0, temp_progress=0.5,
                 state_change_delay=2.0, transition_delay=30.0, comm_failures_alarm=20, clock=time.monotonic):
        self.chiller = chiller
        self.alarm = alarm_logger
        self.name = name
        self.data = data_logger
        self.press_range = press_range
        self.temp_tolerance = temp_tolerance
        self.temp_warn_after = temp_warn_after
        self.temp_off_after = temp_off_after
        self.temp_progress = temp_progress
        self.state_change_delay = state_change_delay
        self.transition_delay = transition_delay
        self.last_state = None
        self.transition_at = None
        self.comm_failures_alarm = comm_failures_alarm
        self.clock = clock
        self.comm_failures = 0
        self.comm_alarm_sent = False
        self._reset_temp()

    def _reset_temp(self):
        self.temp_since = None  # when the time out of tolerance started
        self.temp_best = None  # distance from the set temperature when counting (re)started
        self.temp_warned = False

    def _read(self):
        state = int(self.chiller.check_state())
        temp = self.chiller.read_meas_temp()
        set_temp = self.chiller.read_set_temp() if self.temp_tolerance is not None else None
        press = self.chiller.read_meas_press() if self.press_range is not None else None
        return state, temp, set_temp, press

    def step(self):
        """One check. Returns the suggested pause before the next one, or None."""
        try:
            state, temp, set_temp, press = self._read()
        except Lab5015Error as e:
            self.comm_failures += 1
            if self.last_state != 1:  # off or never seen: taken as switched off
                if self.comm_failures == 1:
                    log.info("%s chiller not answering, taken as switched off: %s", self.name, e)
                return None
            log.warning("reading failed (%d in a row): %s", self.comm_failures, e)
            if self.comm_failures == self.comm_failures_alarm:
                self.alarm.error(f"{self.name} chiller was running and is not responding "
                                 f"({self.comm_failures} failed readings):\n{e}")
                self.comm_alarm_sent = True
            return None
        if self.comm_alarm_sent:
            self.alarm.warning(f"{self.name} chiller is responding again")
            self.comm_alarm_sent = False
        elif self.comm_failures:
            log.info("%s chiller answering again", self.name)
        self.comm_failures = 0

        now = datetime.now()
        if self.data is not None:
            self.data.info("Time: %s State: %s Temp: %s SetTemp: %s Press: %s",
                           now.strftime("%Y-%m-%d %H:%M:%S"), state, temp, set_temp, press)

        t = self.clock()
        if self.last_state is not None and state != self.last_state:
            log.info("%s chiller switched %s", self.name, "on" if state else "off")
            self.transition_at = t
        self.last_state = state
        if self.transition_at is not None and t - self.transition_at < self.transition_delay:
            self._reset_temp()
            return None

        last_change = last_state_change()
        if last_change is not None and (now - last_change).total_seconds() < self.state_change_delay:
            self._reset_temp()
            return self.state_change_delay

        if not state:
            self._reset_temp()
            return None

        if self.press_range is not None:
            low, high = self.press_range
            if not low < press < high:
                self._switch_off(f"Houston we have a problem!\nPressure reading from {self.name} is: {press} MPa "
                                 f"(allowed {low}-{high}).")
                return None

        if self.temp_tolerance is not None:
            self._check_temp(temp, set_temp)
        return None

    def _check_temp(self, temp, set_temp):
        distance = abs(temp - set_temp)
        t = self.clock()
        if distance <= self.temp_tolerance:
            if self.temp_warned:
                self.alarm.warning(f"{self.name} chiller: water temperature back within {self.temp_tolerance} C "
                                   f"of the set value ({temp} C, set {set_temp} C)")
            self._reset_temp()
            return
        if self.temp_since is None or distance < self.temp_best - self.temp_progress:
            # first time out of tolerance, or getting closer: (re)start counting
            self.temp_since, self.temp_best = t, distance
            return
        elapsed = t - self.temp_since
        if elapsed >= self.temp_off_after:
            self._switch_off(f"Water temperature from {self.name} is {temp} C, set {set_temp} C: "
                             f"more than {self.temp_tolerance} C away for {elapsed / 60:.0f} minutes.")
            self._reset_temp()
        elif elapsed >= self.temp_warn_after and not self.temp_warned:
            self.alarm.warning(f"{self.name} chiller: water temperature {temp} C, set {set_temp} C, "
                               f"more than {self.temp_tolerance} C away for {elapsed / 60:.0f} minutes. "
                               f"The chiller will be switched off after {self.temp_off_after / 60:.0f} minutes.")
            self.temp_warned = True

    def _switch_off(self, reason):
        self.alarm.error(f"{reason} Turning OFF the {self.name} chiller..")
        try:
            self.chiller.set_state(0)
        except Lab5015Error as e:
            self.alarm.error(f"COULD NOT TURN OFF THE {self.name.upper()} CHILLER: {e}")


def make_data_logger(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("lab5015utils.chiller_data")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=10_000_000, backupCount=3)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    return logger


def open_chiller(kind, address=None, timeout=None):
    """Client of the ``kind`` ("smc" or "lauda") chiller server at ``address``."""
    extra = {} if timeout is None else {"timeout": timeout}
    if kind == "smc":
        from ..instruments.smc_chiller import SMChiller

        return SMChiller(address or config.SMC_SERVER, **extra)
    from ..instruments.lauda_chiller import LAUDAChiller

    return LAUDAChiller(address or config.LAUDA_SERVER, **extra)


def main(argv=None):
    p = _cli.parser("Chiller alarms on Telegram: communication, pressure (SMC), water temperature")
    p.add_argument("--chiller", choices=CHILLERS, default="smc", help="chiller type (default %(default)s)")
    p.add_argument("--address", help="chiller server address (default: the one in config.py)")
    p.add_argument("--log", default="", help="data log file name (in Lab5015Utils/var/chillers unless absolute)")
    p.add_argument("--period", type=float, default=5.0, help="check period [s] (default %(default)s)")
    p.add_argument("--press-low", type=float, default=0.10, help="SMC low pressure alarm [MPa] (default %(default)s)")
    p.add_argument("--press-high", type=float, default=0.35,
                   help="SMC high pressure alarm [MPa] (default %(default)s)")
    p.add_argument("--temp-tolerance", type=float, default=3.0,
                   help="allowed water - set temperature [C] (default %(default)s)")
    p.add_argument("--temp-warn-min", type=float, default=10.0,
                   help="minutes out of tolerance before the warning (default %(default)s)")
    p.add_argument("--temp-off-min", type=float, default=15.0,
                   help="minutes out of tolerance before switching off (default %(default)s)")
    p.add_argument("--no-temp-check", action="store_true", help="disable the temperature check")
    p.add_argument("--transition-delay", type=float, default=30.0,
                   help="seconds without checks after the chiller is seen switching on/off (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    name = args.chiller.upper()
    alarm_logger = logging.getLogger("lab5015utils.chiller_alarm")
    alarm_logger.setLevel(logging.WARNING)
    alarm_logger.addHandler(TelegramHandler(TelegramBot(), get_chat_ids()))

    data_logger = None
    if args.log:
        log_path = Path(args.log)
        if not log_path.is_absolute():
            log_path = config.var_dir("chillers") / log_path
        data_logger = make_data_logger(log_path)

    monitor = ChillerAlarmMonitor(
        open_chiller(args.chiller, args.address), alarm_logger, name=name, data_logger=data_logger,
        press_range=(args.press_low, args.press_high) if args.chiller == "smc" else None,
        temp_tolerance=None if args.no_temp_check else args.temp_tolerance,
        temp_warn_after=60 * args.temp_warn_min, temp_off_after=60 * args.temp_off_min,
        transition_delay=args.transition_delay)
    try:
        while True:
            pause = monitor.step()
            time.sleep(pause or args.period)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
