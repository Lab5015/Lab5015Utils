"""Helpers shared by the command-line tools."""
import argparse
import functools
import logging
import sys

from .errors import Lab5015Error


def parser(description):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("-v", "--verbose", action="count", default=0,
                   help="show communication details (-vv for debug)")
    return p


def setup_logging(verbose=0):
    level = logging.WARNING if verbose <= 0 else logging.INFO if verbose == 1 else logging.DEBUG
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def bool01(value):
    """argparse type for 0/1 switches."""
    if str(value).strip().lower() in ("1", "on", "true"):
        return 1
    if str(value).strip().lower() in ("0", "off", "false"):
        return 0
    raise argparse.ArgumentTypeError(f"expected 0 or 1, got {value!r}")


def main_wrapper(func):
    """Turn Lab5015 errors (and invalid values) into a clean message and exit code 1."""

    @functools.wraps(func)
    def wrapper(argv=None):
        try:
            return func(argv)
        except (Lab5015Error, ValueError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1

    return wrapper
