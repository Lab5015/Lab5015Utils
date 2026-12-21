"""Default addresses and paths of the lab setup.

Every class and command-line helper accepts the address as an argument; the
values here are only the defaults. Device names such as ``/dev/pilas`` are
expected to be provided by udev rules on the DAQ machine.
"""
import os
from pathlib import Path

# ------------------------------------------------------------------ chillers
# where they are connected: deploy/lab.ini (see lab5015utils.locations)
def _chiller_defaults():
    from . import locations

    try:
        loc = locations.load()
        return {kind: (loc.address(kind), loc.chiller(kind)["device"], loc.chiller(kind)["port"])
                for kind in locations.CHILLER_KINDS}
    except Exception as e:  # a broken file must not break every import
        import logging

        logging.getLogger(__name__).warning("cannot read the chiller locations: %s", e)
        return {kind: ("tcp://127.0.0.1:5050", "/dev/ttyS0", 5050) for kind in locations.CHILLER_KINDS}


_chillers = _chiller_defaults()
SMC_SERVER, SMC_SERIAL, SMC_PORT = _chillers["smc"]
LAUDA_SERVER, LAUDA_SERIAL, LAUDA_PORT = _chillers["lauda"]

# ---------------------------------------------------------------- ZMQ servers
TABLE_SERVER = "tcp://127.0.0.1:5060"

# ------------------------------------------------------- direct connections
PILAS = "ASRL/dev/pilas::INSTR"
KEITHLEY_2450 = "TCPIP0::100.100.100.7::INSTR"
KEITHLEY_DMM6500 = "TCPIP0::100.100.100.9::INSTR"
KEITHLEY_2231A = "ASRL/dev/keithley2231A::INSTR"
AGILENT_E3633A = "/dev/UsbToSerial"
RTO6 = "TCPIP0::100.100.100.17::INSTR"
ARDUINO_TEMP = "/dev/ttyACM0"
ARDUINO_STAGE = "/dev/ttyACM0"
# LTS300C of the QA/QC jig (pc-mtd-qaqc), s/n 45540294: by-id name, ttyUSBn changes when USB re-enumerates
THORLABS_LTS300 = "/dev/serial/by-id/usb-Thorlabs_APT_Stepper_Motor_Controller_45540294-if00-port0"
THORLABS_HDR50 = "/dev/serial/by-id/usb-Thorlabs_Universal_Motor_Controller_121000613-if00-port0"

# pyvisa backend: '@py' = pyvisa-py (pure Python, no NI-VISA needed)
VISA_BACKEND = "@py"


# ---------------------------------------------------------------- telegram
TELEGRAM_CHAT_IDS = ["-569856912"]  # lab5015 alarm group


# ------------------------------------------------------------------- paths
REPO_DIR = Path(__file__).resolve().parent.parent


def var_dir(sub=None):
    """Directory for the data written at run time (logs and state), the same on
    every machine: ``var/`` in the Lab5015Utils repository (not in git),
    override with $LAB5015_VAR_DIR. ``sub``: a subdirectory, created if needed.
    """
    d = Path(os.environ.get("LAB5015_VAR_DIR", REPO_DIR / "var"))
    if sub:
        d = d / sub
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_dir():
    """Directory for runtime state (chiller state, stage offsets, chiller lock):
    ``var/state``, override with $LAB5015_STATE_DIR."""
    env = os.environ.get("LAB5015_STATE_DIR")
    if env:
        d = Path(env)
        d.mkdir(parents=True, exist_ok=True)
        return d
    return var_dir("state")


def state_file(name):
    return state_dir() / name


def config_dir():
    """Directory for user configuration and secrets (the ``.env`` with
    TELEGRAM_TOKEN, ``db.ini`` with the database password): kept out of the
    repository on purpose.

    Default ``~/.config/lab5015utils``, override with $LAB5015_CONFIG_DIR.
    """
    return Path(os.environ.get("LAB5015_CONFIG_DIR", Path.home() / ".config" / "lab5015utils"))
