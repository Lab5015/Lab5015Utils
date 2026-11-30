import logging

import pytest

from lab5015utils.alarms import telegram, telegram_bot
from lab5015utils.alarms.chiller_alarms import ChillerAlarmMonitor
from lab5015utils.errors import CommunicationError
from lab5015utils.instruments._chiller import record_chiller_state


class FakeChiller:
    def __init__(self, press=0.2, state=1, temp=18.0, set_temp=18.0):
        self.press = press
        self.state = state
        self.temp = temp
        self.set_temp = set_temp
        self.fail = False

    def read_meas_press(self):
        if self.fail:
            raise CommunicationError("no reply")
        return self.press

    def read_meas_temp(self):
        if self.fail:
            raise CommunicationError("no reply")
        return self.temp

    def read_set_temp(self):
        return self.set_temp

    def check_state(self):
        if self.fail:
            raise CommunicationError("no reply")
        return self.state

    def set_state(self, v):
        self.state = v


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


@pytest.fixture
def alarm():
    logger = logging.getLogger("test_alarm")
    logger.handlers = []
    handler = ListHandler()
    logger.addHandler(handler)
    return logger, handler


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def smc_monitor(chiller, logger, **kwargs):
    return ChillerAlarmMonitor(chiller, logger, name="SMC", press_range=(0.10, 0.35), **kwargs)


def test_pressure_alarm_turns_chiller_off(alarm):
    logger, handler = alarm
    chiller = FakeChiller(press=0.5)
    smc_monitor(chiller, logger).step()
    assert chiller.state == 0
    assert "0.5 MPa" in handler.messages[0]


def test_no_alarm_in_range_or_when_off(alarm):
    logger, handler = alarm
    smc_monitor(FakeChiller(press=0.2), logger).step()
    smc_monitor(FakeChiller(press=0.0, state=0, temp=30.0), logger).step()
    assert handler.messages == []


def test_lauda_has_no_pressure_check(alarm):
    logger, handler = alarm

    class Lauda(FakeChiller):
        def read_meas_press(self):
            raise AssertionError("LAUDA has no pressure")

    chiller = Lauda()
    ChillerAlarmMonitor(chiller, logger, name="LAUDA").step()
    assert chiller.state == 1 and handler.messages == []


def test_recent_state_change_skips_check(alarm):
    logger, handler = alarm
    record_chiller_state(1)
    chiller = FakeChiller(press=0.5)
    assert smc_monitor(chiller, logger, state_change_delay=60).step() == 60
    assert chiller.state == 1 and handler.messages == []


def test_communication_alarm_and_recovery(alarm):
    logger, handler = alarm
    chiller = FakeChiller(state=1)
    monitor = smc_monitor(chiller, logger, comm_failures_alarm=3)
    monitor.step()  # seen running
    chiller.fail = True
    for _ in range(5):
        monitor.step()
    assert len(handler.messages) == 1 and "was running and is not responding" in handler.messages[0]
    chiller.fail = False
    monitor.step()
    assert "responding again" in handler.messages[1]


def test_no_communication_alarm_for_a_chiller_switched_off(alarm):
    logger, handler = alarm
    never_seen = FakeChiller()
    never_seen.fail = True
    monitor = smc_monitor(never_seen, logger, comm_failures_alarm=3)
    for _ in range(10):
        monitor.step()
    off = FakeChiller(state=0)
    monitor2 = smc_monitor(off, logger, comm_failures_alarm=3)
    monitor2.step()  # seen off, then mains switched off
    off.fail = True
    for _ in range(10):
        monitor2.step()
    assert handler.messages == []
    off.fail = False  # switched on again at the mains: checks resume, no message
    off.state = 1
    off.press = 0.5
    monitor2.step()  # transition seen: checks skipped for the start-up delay
    assert handler.messages == [] and off.state == 1


def test_temperature_warning_then_switch_off(alarm):
    logger, handler = alarm
    clock = Clock()
    chiller = FakeChiller(temp=25.0, set_temp=18.0)  # 7 C away, not improving
    monitor = ChillerAlarmMonitor(chiller, logger, name="LAUDA", clock=clock)
    for minute in range(0, 16):
        clock.t = 60 * minute
        monitor.step()
        if minute == 9:
            assert handler.messages == []
        if minute == 10:
            assert len(handler.messages) == 1 and "switched off after 15 minutes" in handler.messages[0]
    assert chiller.state == 0
    assert "Turning OFF" in handler.messages[-1] and len(handler.messages) == 2


def test_temperature_back_in_tolerance(alarm):
    logger, handler = alarm
    clock = Clock()
    chiller = FakeChiller(temp=25.0, set_temp=18.0)
    monitor = ChillerAlarmMonitor(chiller, logger, clock=clock)
    for minute in (0, 11):
        clock.t = 60 * minute
        monitor.step()
    chiller.temp = 19.0
    monitor.step()
    assert "back within" in handler.messages[-1]
    clock.t = 60 * 30
    chiller.temp = 25.0
    monitor.step()  # out again: counting restarts from here
    assert chiller.state == 1 and len(handler.messages) == 2


def test_slow_cool_down_is_not_an_alarm(alarm):
    logger, handler = alarm
    clock = Clock()
    chiller = FakeChiller(temp=20.0, set_temp=-25.0)
    monitor = ChillerAlarmMonitor(chiller, logger, clock=clock)
    for minute in range(0, 60):  # 1 C every 2 minutes: far, but getting closer
        clock.t = 60 * minute
        chiller.temp = 20.0 - minute / 2
        monitor.step()
    assert chiller.state == 1 and handler.messages == []


def test_telegram_handler_sends_to_all_chats_and_swallows_errors():
    class Bot:
        def __init__(self):
            self.sent = []

        def send_message(self, chat_id, text, parse_mode=None):
            if chat_id == "bad":
                raise OSError("network down")
            self.sent.append(chat_id)

    bot = Bot()
    logger = logging.getLogger("test_tg")
    logger.handlers = [telegram.TelegramHandler(bot, ["a", "bad", "b"])]
    logger.error("alarm!")
    assert bot.sent == ["a", "b"]  # the old code sent to one chat only


def test_token_and_chats_from_config(tmp_path, monkeypatch):
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_IDS", raising=False)
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / ".env").write_text("TELEGRAM_TOKEN=abc:123\n")
    assert telegram.get_token() == "abc:123"
    assert telegram.get_chat_ids() == ["-569856912"]
    monkeypatch.setenv("TELEGRAM_CHAT_IDS", "1, 2")
    assert telegram.get_chat_ids() == ["1", "2"]


class Lauda:
    def __init__(self, fail=False):
        self.fail = fail

    def read_meas_temp(self):
        if self.fail:
            raise CommunicationError("no reply")
        return 18.5

    def read_set_temp(self):
        return 18.0

    def check_state(self):
        return 1


def bot_chillers(lauda_fail=False):
    return [telegram_bot.NamedChiller("smc", "tcp://127.0.0.1:5050", chiller=FakeChiller(press=0.21, state=0)),
            telegram_bot.NamedChiller("lauda", "tcp://pc-mtd-qaqc.mib.infn.it:5050", chiller=Lauda(lauda_fail))]


def test_bot_answers_only_known_chats(monkeypatch):
    class Bot:
        def __init__(self):
            self.sent = []

        def send_message(self, chat_id, text):
            self.sent.append((chat_id, text))

    monkeypatch.setattr(telegram_bot.socket, "gethostname", lambda: "pc-mtd-mib01.mib.infn.it")
    bot = Bot()
    chillers = bot_chillers()
    telegram_bot.handle_update({"message": {"text": "/press@LabBot", "chat": {"id": -1}}}, bot, chillers, {"-1"})
    telegram_bot.handle_update({"message": {"text": "/press", "chat": {"id": 99}}}, bot, chillers, {"-1"})
    assert bot.sent == [(-1, "SMC (pc-mtd-mib01): pressure is 0.21 MPa"), (99, "I don't know you")]


def test_bot_answers_for_both_chillers(monkeypatch):
    monkeypatch.setattr(telegram_bot.socket, "gethostname", lambda: "pc-mtd-mib01")
    assert telegram_bot.answer("/how_is_life@Lab5015bot", bot_chillers()) == [
        "I am fine thanks",
        "SMC (pc-mtd-mib01): water 18.0°C (set 18.0°C), OFF, pressure 0.21 MPa\n"
        "LAUDA (pc-mtd-qaqc): water 18.5°C (set 18.0°C), ON"]
    assert telegram_bot.answer("/temp", bot_chillers(lauda_fail=True)) == [
        "SMC (pc-mtd-mib01): water temperature is 18.0°C\n"
        "LAUDA (pc-mtd-qaqc): not answering (no reply)"]
    assert telegram_bot.answer("hello", bot_chillers()) == ["I wish you a great day!"]


def test_bot_chiller_option():
    assert telegram_bot.chiller_spec("LAUDA=tcp://pc-mtd-qaqc:5050") == ("lauda", "tcp://pc-mtd-qaqc:5050")
    with pytest.raises(Exception):
        telegram_bot.chiller_spec("smc")
    assert telegram_bot.machine("tcp://10.0.0.1:5050") == "10.0.0.1"


def test_get_updates_long_polling(monkeypatch):
    calls = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"ok": True, "result": []}

    def fake_post(url, data, timeout):
        calls.append((url.rsplit("/", 1)[1], data, timeout))
        return Reply()

    monkeypatch.setattr(telegram.requests, "post", fake_post)
    assert telegram.TelegramBot(token="x").get_updates(offset=5) == []
    assert calls == [("getUpdates", {"timeout": 30, "offset": 5}, 40)]


def test_switch_on_seen_from_any_machine_skips_the_checks(alarm):
    logger, handler = alarm
    clock = Clock()
    chiller = FakeChiller(press=0.0, state=0)  # switched on later by another machine: no state file here
    monitor = smc_monitor(chiller, logger, clock=clock, transition_delay=30)
    monitor.step()
    chiller.state = 1  # pressure still 0 while starting
    for t in (5, 15, 25):
        clock.t = t
        monitor.step()
    assert chiller.state == 1 and handler.messages == []
    clock.t = 40  # after the delay the low pressure is an alarm
    monitor.step()
    assert chiller.state == 0 and "0.0 MPa" in handler.messages[0]


def test_already_on_at_start_is_checked_immediately(alarm):
    logger, handler = alarm
    chiller = FakeChiller(press=0.5)
    smc_monitor(chiller, logger, clock=Clock()).step()
    assert chiller.state == 0
