"""Exceptions raised by Lab5015Utils."""
try:
    from termios import error as _termios_error
except ImportError:  # not on Linux
    _termios_error = OSError

# Errors of a serial port that is gone (e.g. USB disconnected and reconnected) and has to be
# opened again: OSError (serial.SerialException too) and termios.error, which is NOT an OSError
# and is what reset_input_buffer()/tcflush raise on a vanished device (seen on qaqc, 21/12/2026).
SERIAL_ERRORS = (OSError, _termios_error)


class Lab5015Error(Exception):
    """Base class of all the errors raised by this package."""


class CommunicationError(Lab5015Error):
    """No answer (timeout) or an unreadable answer from an instrument or server."""


class InstrumentError(Lab5015Error):
    """The instrument (or its server) answered with an error or an unexpected reply."""


class SensorError(Lab5015Error, ValueError):
    """A sensor reading could not be obtained or is not valid.

    It is also a ValueError, for compatibility with code written for the old
    ``read_box_temp`` / ``read_arduino_temp`` functions.
    """
