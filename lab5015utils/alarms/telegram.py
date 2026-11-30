"""Minimal Telegram Bot API client (sendMessage, getUpdates) based on requests.

The bot token is read from the environment variable ``TELEGRAM_TOKEN`` or,
if not set, from ``~/.config/lab5015utils/.env`` (a line ``TELEGRAM_TOKEN=...``).
The chat ids come from ``TELEGRAM_CHAT_IDS`` (comma separated) or from
:data:`lab5015utils.config.TELEGRAM_CHAT_IDS`.
"""
import logging
import os
from datetime import datetime, timezone

import requests

from .. import config

log = logging.getLogger(__name__)

API_URL = "https://api.telegram.org/bot{token}/{method}"


def get_token():
    token = os.environ.get("TELEGRAM_TOKEN")
    if token:
        return token
    env_file = config.config_dir() / ".env"
    if env_file.is_file():
        from decouple import Config, RepositoryEnv

        token = Config(RepositoryEnv(str(env_file)))("TELEGRAM_TOKEN", default="")
    if not token:
        raise RuntimeError(f"TELEGRAM_TOKEN not set (environment or {env_file})")
    return token


def get_chat_ids():
    env = os.environ.get("TELEGRAM_CHAT_IDS")
    if env:
        return [c.strip() for c in env.split(",") if c.strip()]
    return list(config.TELEGRAM_CHAT_IDS)


class TelegramBot:
    def __init__(self, token=None, timeout=15.0):
        self.token = token or get_token()
        self.timeout = timeout

    def call(self, method, http_timeout=None, **params):
        """Call a Bot API method; ``params`` are its parameters (``timeout``
        included, for getUpdates long polling)."""
        r = requests.post(API_URL.format(token=self.token, method=method), data=params,
                          timeout=http_timeout or self.timeout)
        r.raise_for_status()
        reply = r.json()
        if not reply.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {reply}")
        return reply["result"]

    def send_message(self, chat_id, text, parse_mode=None):
        params = {"chat_id": chat_id, "text": text}
        if parse_mode:
            params["parse_mode"] = parse_mode
        return self.call("sendMessage", **params)

    def get_updates(self, offset=None, poll_timeout=30):
        params = {"timeout": poll_timeout}
        if offset is not None:
            params["offset"] = offset
        return self.call("getUpdates", http_timeout=poll_timeout + 10, **params)


class TelegramHandler(logging.Handler):
    """Logging handler sending each record to the given chats (HTML formatted).

    Network errors are logged locally and never propagate to the caller.
    """

    def __init__(self, bot, chat_ids, level=logging.WARNING):
        super().__init__(level)
        self.bot = bot
        self.chat_ids = list(chat_ids)

    def format(self, record):
        t = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        return f"<i>{t} UTC</i><pre>\n{record.getMessage()}</pre>"

    def emit(self, record):
        text = self.format(record)
        for chat_id in self.chat_ids:
            try:
                self.bot.send_message(chat_id, text, parse_mode="HTML")
            except Exception as e:  # never let a notification failure stop the monitor
                log.error("cannot send Telegram message to %s: %s", chat_id, e)
