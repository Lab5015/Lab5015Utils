"""Telegram bot answering questions about the chillers (SMC and/or LAUDA).

Each answer says which chiller it refers to and the machine its server runs
on, e.g. ``SMC (pc-mtd-mib01): water 18.1°C (set 18.0°C), ON``.

Commands: /press (SMC only), /temp, /settemp, /state, /how_is_life, /commands.
Only the chats in ``TELEGRAM_CHAT_IDS`` (see :mod:`lab5015utils.alarms.telegram`)
get answers.

Command line: ``lab5015-telegram-bot`` answers for the enabled chillers of
``chillers.ini`` (see :mod:`lab5015utils.locations`); ``--chiller KIND=ADDRESS``
(repeatable) overrides it, e.g. ``--chiller smc=tcp://127.0.0.1:5050``.
"""
import argparse
import logging
import socket
import time

import requests

from .. import _cli, locations
from ..errors import Lab5015Error
from .chiller_alarms import CHILLERS, open_chiller
from .telegram import TelegramBot, get_chat_ids

log = logging.getLogger(__name__)

COMMANDS = "Available commands are: /press, /temp, /settemp, /state, /how_is_life"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "*", "0.0.0.0")


def machine(address):
    """Short name of the machine in a tcp://host:port address."""
    host = address.split("://")[-1].rsplit(":", 1)[0]
    if host in LOCAL_HOSTS:
        host = socket.gethostname()
    return host if host[0].isdigit() else host.split(".")[0]


class NamedChiller:
    """A chiller client with its label, e.g. "SMC (pc-mtd-mib01)"."""

    def __init__(self, kind, address, timeout=3.0, chiller=None):
        self.kind = kind
        self.label = f"{kind.upper()} ({machine(address)})"
        self.chiller = chiller if chiller is not None else open_chiller(kind, address, timeout=timeout)

    @property
    def has_press(self):
        return hasattr(self.chiller, "read_meas_press")

    def state(self):
        return "ON" if int(self.chiller.check_state()) else "OFF"

    def status(self):
        c = self.chiller
        text = f"water {c.read_meas_temp()}°C (set {c.read_set_temp()}°C), {self.state()}"
        if self.has_press:
            text += f", pressure {c.read_meas_press()} MPa"
        return text


def _one(chiller, command):
    """Answer of one chiller to a command, or None if it does not apply."""
    c = chiller.chiller
    if command in ("/press", "Press"):
        return f"pressure is {c.read_meas_press()} MPa" if chiller.has_press else None
    if command in ("/temp", "Temp"):
        return f"water temperature is {c.read_meas_temp()}°C"
    if command in ("/settemp", "SetTemp"):
        return f"set temperature is {c.read_set_temp()}°C"
    if command in ("/state", "State"):
        return f"state is {chiller.state()}"
    if command in ("/how_is_life", "How is life?"):
        return chiller.status()
    raise KeyError(command)


def answer(command, chillers):
    """Text answers to a command (list of messages), one line per chiller."""
    command = command.strip().split("@")[0]  # "/press@BotName" in groups
    if command in ("/commands", "commands"):
        return [COMMANDS]
    lines = []
    try:
        for chiller in chillers:
            try:
                text = _one(chiller, command)
            except Lab5015Error as e:
                text = f"not answering ({e})"
            if text is not None:
                lines.append(f"{chiller.label}: {text}")
    except KeyError:
        return ["I wish you a great day!"]
    if not lines:
        lines = ["no chiller with this reading"]
    if command in ("/how_is_life", "How is life?"):
        return ["I am fine thanks", "\n".join(lines)]
    return ["\n".join(lines)]


def handle_update(update, bot, chillers, allowed_chats):
    message = update.get("message") or {}
    text = message.get("text")
    chat_id = message.get("chat", {}).get("id")
    if text is None or chat_id is None:
        return
    log.info("got %r from chat %s", text, chat_id)
    if str(chat_id) not in allowed_chats:
        bot.send_message(chat_id, "I don't know you")
        return
    for reply in answer(text, chillers):
        bot.send_message(chat_id, reply)


def chiller_spec(value):
    """``kind=address`` (e.g. ``smc=tcp://127.0.0.1:5050``) -> (kind, address)."""
    kind, sep, address = value.partition("=")
    kind = kind.strip().lower()
    if kind not in CHILLERS or not sep or not address.startswith("tcp://"):
        raise argparse.ArgumentTypeError(f"expected smc=tcp://host:port or lauda=tcp://host:port, got {value!r}")
    return kind, address.strip()


def main(argv=None):
    p = _cli.parser("Telegram bot for the chillers (SMC and/or LAUDA)")
    p.add_argument("--chiller", type=chiller_spec, action="append", metavar="KIND=ADDRESS",
                   help="chiller and its server, e.g. smc=tcp://127.0.0.1:5050 (can be repeated; "
                        "default: the enabled chillers in chillers.ini)")
    p.add_argument("--timeout", type=float, default=3.0, help="per-chiller answer timeout [s] (default %(default)s)")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))

    if args.chiller:
        specs = args.chiller
    else:
        loc = locations.load()
        specs = [(c["kind"], loc.address(c["kind"])) for c in loc.chillers()]
        log.info("chillers from %s", loc.path)
    chillers = [NamedChiller(kind, address, timeout=args.timeout) for kind, address in specs]
    bot = TelegramBot()
    allowed = set(get_chat_ids())
    log.info("chillers: %s; allowed chats: %s", ", ".join(c.label for c in chillers), ", ".join(sorted(allowed)))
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
                    handle_update(update, bot, chillers, allowed)
                except (requests.RequestException, RuntimeError) as e:
                    log.warning("cannot answer: %s", e)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
