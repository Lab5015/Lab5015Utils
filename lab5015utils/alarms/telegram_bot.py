"""Telegram bot answering questions about the chiller (SMC or LAUDA).

Commands: /press (SMC only), /temp, /settemp, /state, /how_is_life, /commands.
Only the chats in ``TELEGRAM_CHAT_IDS`` (see :mod:`lab5015utils.alarms.telegram`)
get answers.

Command line: ``lab5015-telegram-bot --chiller smc`` (or ``lauda``).
"""
import logging
import time

import requests

from .. import _cli
from .chiller_alarms import CHILLERS, open_chiller
from ..errors import Lab5015Error
from .telegram import TelegramBot, get_chat_ids

log = logging.getLogger(__name__)

COMMANDS = "Available commands are: /press, /temp, /settemp, /state, /how_is_life"


def _has_press(chiller):
    return hasattr(chiller, "read_meas_press")


def answer(command, chiller):
    """Text answers to a command (list of messages)."""
    command = command.strip().split("@")[0]  # "/press@BotName" in groups
    if command in ("/press", "Press"):
        if not _has_press(chiller):
            return ["this chiller has no pressure reading"]
        return [f"pressure is: {chiller.read_meas_press()} MPa"]
    if command in ("/temp", "Temp"):
        return [f"temperature is: {chiller.read_meas_temp()}°C"]
    if command in ("/settemp", "SetTemp"):
        return [f"set temperature is: {chiller.read_set_temp()}°C"]
    if command in ("/state", "State"):
        return [f"state is: {chiller.check_state()}"]
    if command in ("/how_is_life", "How is life?"):
        status = f"water temp is {chiller.read_meas_temp()}°C (set {chiller.read_set_temp()}°C), " \
                 f"state is {chiller.check_state()}"
        if _has_press(chiller):
            status = f"Pressure is {chiller.read_meas_press()} MPa, " + status
        else:
            status = status[0].upper() + status[1:]
        return ["I am fine thanks", status]
    if command in ("/commands", "commands"):
        return [COMMANDS]
    return ["I wish you a great day!"]


def handle_update(update, bot, chiller, allowed_chats):
    message = update.get("message") or {}
    text = message.get("text")
    chat_id = message.get("chat", {}).get("id")
    if text is None or chat_id is None:
        return
    log.info("got %r from chat %s", text, chat_id)
    if str(chat_id) not in allowed_chats:
        bot.send_message(chat_id, "I don't know you")
        return
    try:
        replies = answer(text, chiller)
    except Lab5015Error as e:
        replies = [f"the chiller is not answering: {e}"]
    for reply in replies:
        bot.send_message(chat_id, reply)


def main(argv=None):
    p = _cli.parser("Telegram bot for the chiller (SMC or LAUDA)")
    p.add_argument("--chiller", choices=CHILLERS, default="smc", help="chiller type (default %(default)s)")
    p.add_argument("--address", help="chiller server address (default: the one in config.py)")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))

    bot = TelegramBot()
    chiller = open_chiller(args.chiller, args.address)
    allowed = set(get_chat_ids())
    log.info("listening (allowed chats: %s)", ", ".join(sorted(allowed)))
    offset = None
    try:
        while True:
            try:
                updates = bot.get_updates(offset)
            except (requests.RequestException, RuntimeError) as e:
                log.warning("getUpdates failed: %s", e)
                time.sleep(10)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    handle_update(update, bot, chiller, allowed)
                except (requests.RequestException, RuntimeError) as e:
                    log.warning("cannot answer: %s", e)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
