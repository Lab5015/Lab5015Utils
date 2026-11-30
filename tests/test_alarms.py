import logging

import pytest

from lab5015utils.alarms import telegram, telegram_bot
from lab5015utils.alarms.smc_alarms import SMCAlarmMonitor
from lab5015utils.errors import CommunicationError
from lab5015utils.instruments._chiller import record_chiller_state


class FakeChiller:
    def __init__(self, press=0.2, state=1):
        self.press = press
        self.state = state
        self.fail = False

    def read_meas_press(self):
        if self.fail:
            raise CommunicationError("no reply")
        return self.press

    def read_meas_temp(self):
        return 18.0

    def check_state(self):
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


def test_pressure_alarm_turns_chiller_off(alarm):
    logger, handler = alarm
    chiller = FakeChiller(press=0.5)
    SMCAlarmMonitor(chiller, logger).step()
    assert chiller.state == 0
    assert "0.5 MPa" in handler.messages[0]


def test_no_alarm_in_range_or_when_off(alarm):
    logger, handler = alarm
    SMCAlarmMonitor(FakeChiller(press=0.2), logger).step()
    SMCAlarmMonitor(FakeChiller(press=0.0, state=0), logger).step()
    assert handler.messages == []


def test_recent_state_change_skips_check(alarm):
    logger, handler = alarm
    record_chiller_state(1)
    chiller = FakeChiller(press=0.5)
    assert SMCAlarmMonitor(chiller, logger, state_change_delay=60).step() == 60
    assert chiller.state == 1 and handler.messages == []


def test_communication_alarm_and_recovery(alarm):
    logger, handler = alarm
    chiller = FakeChiller()
    monitor = SMCAlarmMonitor(chiller, logger, comm_failures_alarm=3)
    chiller.fail = True
    for _ in range(5):
        monitor.step()
    assert len(handler.messages) == 1 and "not responding" in handler.messages[0]
    chiller.fail = False
    monitor.step()
    assert "responding again" in handler.messages[1]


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


def test_bot_answers_only_known_chats():
    class Bot:
        def __init__(self):
            self.sent = []

        def send_message(self, chat_id, text):
            self.sent.append((chat_id, text))

    bot = Bot()
    chiller = FakeChiller(press=0.21)
    telegram_bot.handle_update({"message": {"text": "/press@LabBot", "chat": {"id": -1}}}, bot, chiller, {"-1"})
    telegram_bot.handle_update({"message": {"text": "/press", "chat": {"id": 99}}}, bot, chiller, {"-1"})
    assert bot.sent == [(-1, "pressure is: 0.21 MPa"), (99, "I don't know you")]
