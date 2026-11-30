"""SMC chiller pressure monitor.

Every ``period`` seconds reads pressure and state from the SMC server; if the
chiller is running and the pressure is outside [low, high], sends a Telegram
alarm and switches the chiller off. Also alarms if the chiller (or its server)
stops answering, and when it answers again.

Command line: ``lab5015-smc-alarms [--log smc_alarms.log]``.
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


class SMCAlarmMonitor:
    """
    Args:
        chiller: an SMChiller.
        alarm_logger: logger whose WARNING/ERROR records are the alarms.
        data_logger: optional logger receiving one line per reading.
        press_low, press_high: allowed pressure range when running [MPa].
        state_change_delay: skip the checks for this long after a commanded
            state change [s] (pressure is not stable while starting/stopping).
        comm_failures_alarm: consecutive failed readings before the
            "not responding" alarm.
    """

    def __init__(self, chiller, alarm_logger, data_logger=None, press_low=0.10, press_high=0.35,
                 state_change_delay=2.0, comm_failures_alarm=20):
        self.chiller = chiller
        self.alarm = alarm_logger
        self.data = data_logger
        self.press_low = press_low
        self.press_high = press_high
        self.state_change_delay = state_change_delay
        self.comm_failures_alarm = comm_failures_alarm
        self.comm_failures = 0

    def step(self):
        """One check. Returns the suggested pause before the next one, or None."""
        try:
            press = self.chiller.read_meas_press()
            state = self.chiller.check_state()
        except Lab5015Error as e:
            self.comm_failures += 1
            log.warning("reading failed (%d in a row): %s", self.comm_failures, e)
            if self.comm_failures == self.comm_failures_alarm:
                self.alarm.error(f"SMC chiller not responding ({self.comm_failures} failed readings):\n{e}")
            return None
        if self.comm_failures >= self.comm_failures_alarm:
            self.alarm.warning("SMC chiller is responding again")
        self.comm_failures = 0

        now = datetime.now()
        last_change = last_state_change()
        if last_change is not None and (now - last_change).total_seconds() < self.state_change_delay:
            return self.state_change_delay

        if self.data is not None:
            self.data.info("Time: %s State: %s Press: %s", now.strftime("%Y-%m-%d %H:%M:%S"), state, press)

        if state and not self.press_low < press < self.press_high:
            self.alarm.error(f"Houston we have a problem!\nPressure reading from SMC is: {press} MPa. "
                             "Turning OFF the chiller..")
            try:
                self.chiller.set_state(0)
            except Lab5015Error as e:
                self.alarm.error(f"COULD NOT TURN OFF THE SMC CHILLER: {e}")
        return None


def make_data_logger(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("lab5015utils.smc_data")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=10_000_000, backupCount=3)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    return logger


def main(argv=None):
    p = _cli.parser("SMC chiller pressure alarms (Telegram)")
    p.add_argument("--address", default=config.SMC_SERVER, help="SMC server address (default %(default)s)")
    p.add_argument("--log", default="", help="data log file name (in <state dir>/alarms unless absolute)")
    p.add_argument("--period", type=float, default=0.5, help="check period [s]")
    p.add_argument("--press-low", type=float, default=0.10, help="low pressure alarm [MPa]")
    p.add_argument("--press-high", type=float, default=0.35, help="high pressure alarm [MPa]")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    from ..instruments.smc_chiller import SMChiller

    alarm_logger = logging.getLogger("lab5015utils.smc_alarm")
    alarm_logger.setLevel(logging.WARNING)
    alarm_logger.addHandler(TelegramHandler(TelegramBot(), get_chat_ids()))

    data_logger = None
    if args.log:
        log_path = Path(args.log)
        if not log_path.is_absolute():
            log_path = config.state_dir() / "alarms" / log_path
        data_logger = make_data_logger(log_path)

    monitor = SMCAlarmMonitor(SMChiller(args.address), alarm_logger, data_logger,
                              press_low=args.press_low, press_high=args.press_high)
    try:
        while True:
            pause = monitor.step()
            time.sleep(pause or args.period)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
