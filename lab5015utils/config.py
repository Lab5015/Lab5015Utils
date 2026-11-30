"""Default addresses and paths of the lab setup.

Every class and command-line helper accepts the address as an argument; the
values here are only the defaults. Device names such as ``/dev/pilas`` are
expected to be provided by udev rules on the DAQ machine.
"""
import os
from pathlib import Path

# ---------------------------------------------------------------- ZMQ servers
SMC_SERVER = "tcp://127.0.0.1:5050"
LAUDA_SERVER = "tcp://127.0.0.1:5050"
TABLE_SERVER = "tcp://127.0.0.1:5060"

# ------------------------------------------------------- direct connections
SMC_SERIAL = "/dev/ttyS0"
LAUDA_SERIAL = "/dev/ttyS0"
PILAS = "ASRL/dev/pilas::INSTR"
KEITHLEY_2450 = "TCPIP0::100.100.100.7::INSTR"
KEITHLEY_DMM6500 = "TCPIP0::100.100.100.9::INSTR"
KEITHLEY_2231A = "ASRL/dev/keithley2231A::INSTR"
AGILENT_E3633A = "/dev/UsbToSerial"
RTO6 = "TCPIP0::100.100.100.17::INSTR"
ARDUINO_TEMP = "/dev/ttyACM0"
ARDUINO_STAGE = "/dev/ttyACM0"
THORLABS_LTS300 = "/dev/ttyUSB1"
THORLABS_HDR50 = "/dev/serial/by-id/usb-Thorlabs_Universal_Motor_Controller_121000613-if00-port0"

# pyvisa backend: '@py' = pyvisa-py (pure Python, no NI-VISA needed)
VISA_BACKEND = "@py"

# ------------------------------------------------------------- box sensors
BIG_BOX_HOST = "cern_user@10.0.0.1"
BIG_BOX_LOG = "/home/cern_user/DHT22Logger/DHTLoggerData.log"
# local log written by ~/BoxTemperatureLogger/read_arduinoTemp.py: "date time T RH"
TOFHIR_BOX_LOG = os.path.expanduser("~/BoxTemperatureLogger/BoxTemperatureLoggerData.log")

# ---------------------------------------------------------------- telegram
TELEGRAM_CHAT_IDS = ["-569856912"]  # lab5015 alarm group


# ------------------------------------------------------------------- paths
def state_dir():
    """Directory for runtime state (chiller state, stage offsets, alarm logs).

    Default ``~/.local/state/lab5015utils``, override with $LAB5015_STATE_DIR.
    """
    d = Path(os.environ.get("LAB5015_STATE_DIR", Path.home() / ".local" / "state" / "lab5015utils"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_file(name):
    return state_dir() / name


def config_dir():
    """Directory for user configuration (e.g. the ``.env`` with TELEGRAM_TOKEN).

    Default ``~/.config/lab5015utils``, override with $LAB5015_CONFIG_DIR.
    """
    return Path(os.environ.get("LAB5015_CONFIG_DIR", Path.home() / ".config" / "lab5015utils"))
