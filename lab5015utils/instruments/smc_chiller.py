"""SMC chiller (Modbus ASCII over RS-232).

Three pieces:

* :class:`SMChillerDirect`: talks Modbus to the chiller serial port.
* :class:`SMCServer`: owns the serial port and serves ``read``/``write``
  register requests over ZMQ (``lab5015-smc-server``).
* :class:`SMChiller`: client of the server; this is what scripts normally use,
  so that several programs (alarms, PID, bot) can share the chiller.

Command line: ``lab5015-smc --help``, ``lab5015-smc-server --help``.
"""
import logging

from .. import _cli, config
from ..errors import SERIAL_ERRORS, InstrumentError
from ..transport import ZmqClient, ZmqServer
from ._chiller import record_chiller_state, run_cli

log = logging.getLogger(__name__)

# (register, number of decimals)
REG_MEAS_TEMP = (0, 1)    # circulating fluid discharge temperature [C]
REG_MEAS_PRESS = (2, 2)   # circulating fluid discharge pressure [MPa]
REG_SET_TEMP = (11, 1)    # circulating fluid set temperature [C]
REG_STATE = (12, 0)       # 0: OFF, 1: RUNNING


def _to_float(reply, what):
    try:
        return float(reply)
    except ValueError:
        raise InstrumentError(f"unexpected SMC reply for {what}: {reply!r}") from None


class SMChiller:
    """SMC chiller through the ZMQ server.

    Args:
        portname: server address, e.g. ``tcp://127.0.0.1:5050``.
        timeout: reply timeout [s].
    """

    def __init__(self, portname=config.SMC_SERVER, slaveaddress=1, timeout=5.0):
        if not portname.startswith("tcp://"):
            raise ValueError("SMChiller needs the TCP address of the server; use SMChillerDirect for a serial port")
        self.client = ZmqClient(portname, timeout=timeout)

    def _read(self, register, decimals, what):
        return _to_float(self.client.query(f"read {register} {decimals}"), what)

    def _write(self, register, decimals, value):
        reply = self.client.query(f"write {register} {decimals} {value}")
        if reply != "OK":
            raise InstrumentError(f"unexpected SMC reply to write: {reply!r}")
        return reply

    def read_meas_temp(self):
        """Measured circulating fluid discharge temperature [C]."""
        return self._read(*REG_MEAS_TEMP, "temperature")

    def read_set_temp(self):
        """Circulating fluid set temperature [C]."""
        return self._read(*REG_SET_TEMP, "set temperature")

    def read_meas_press(self):
        """Measured circulating fluid discharge pressure [MPa]."""
        return self._read(*REG_MEAS_PRESS, "pressure")

    def write_set_temp(self, value):
        """Set the working temperature [C]."""
        return self._write(*REG_SET_TEMP, float(value))

    def check_state(self):
        """Chiller state (0: OFF, 1: RUNNING)."""
        return int(self._read(*REG_STATE, "state"))

    def set_state(self, value):
        """Set the chiller state (0: OFF, 1: RUNNING)."""
        value = int(value)
        reply = self._write(*REG_STATE, value)
        record_chiller_state(value)
        return reply

    def close(self):
        self.client.close()


class SMChillerDirect:
    """SMC chiller on a serial port (Modbus ASCII, 19200 7E1)."""

    def __init__(self, portname=config.SMC_SERIAL, slaveaddress=1, timeout=0.3):
        import minimalmodbus
        import serial

        self.instrument = minimalmodbus.Instrument(portname, slaveaddress, mode=minimalmodbus.MODE_ASCII)
        self.instrument.serial.baudrate = 19200
        self.instrument.serial.bytesize = 7
        self.instrument.serial.parity = serial.PARITY_EVEN
        self.instrument.serial.timeout = timeout

    def read_register(self, register, decimals):
        return self.instrument.read_register(int(register), int(decimals))

    def write_register(self, register, value, decimals):
        self.instrument.write_register(int(register), float(value), int(decimals))

    def read_meas_temp(self):
        return self.read_register(*REG_MEAS_TEMP)

    def read_set_temp(self):
        return self.read_register(*REG_SET_TEMP)

    def read_meas_press(self):
        return self.read_register(*REG_MEAS_PRESS)

    def write_set_temp(self, value):
        self.write_register(REG_SET_TEMP[0], float(value), REG_SET_TEMP[1])

    def check_state(self):
        return int(self.read_register(*REG_STATE))

    def set_state(self, value):
        self.write_register(REG_STATE[0], int(value), REG_STATE[1])
        record_chiller_state(value)

    def close(self):
        self.instrument.serial.close()


class SMCServer(ZmqServer):
    """Relay ``read <reg> <decimals>`` and ``write <reg> <decimals> <value>``
    requests to the chiller."""

    reply_delay = 0.5

    def __init__(self, device=config.SMC_SERIAL, port=5050, slaveaddress=1, bind="*", chiller=None):
        super().__init__(port, bind=bind)
        self.device, self.slaveaddress = device, slaveaddress
        self.chiller = chiller if chiller is not None else SMChillerDirect(device, slaveaddress)
        log.info("relaying to %s", device)

    def handle(self, message):
        import minimalmodbus

        try:
            return self._handle(message)
        except minimalmodbus.ModbusException:  # no or bad answer (an OSError too): the port is fine
            raise
        except SERIAL_ERRORS as e:  # e.g. USB adapter disconnected and reconnected (see errors.SERIAL_ERRORS)
            log.warning("serial error (%s): opening %s again", e, self.device)
            try:
                self.chiller.close()
            except Exception:
                pass
            self.chiller = SMChillerDirect(self.device, self.slaveaddress)
            return self._handle(message)

    def _handle(self, message):
        parts = message.split()
        if len(parts) == 3 and parts[0] == "read":
            return str(self.chiller.read_register(int(parts[1]), int(parts[2])))
        if len(parts) == 4 and parts[0] == "write":
            self.chiller.write_register(int(parts[1]), float(parts[3]), int(parts[2]))
            return "OK"
        raise ValueError(f"unknown command {message!r} (expected 'read <reg> <dec>' or 'write <reg> <dec> <value>')")


@_cli.main_wrapper
def main(argv=None):
    return run_cli("SMC", lambda address, timeout: SMChiller(address, timeout=timeout), config.SMC_SERVER, argv, has_pressure=True)


def server_main(argv=None):
    p = _cli.parser("ZMQ server relaying requests to the SMC chiller serial port")
    p.add_argument("-d", "--device", default=config.SMC_SERIAL, help="serial device (default %(default)s)")
    p.add_argument("-p", "--port", type=int, default=config.SMC_PORT, help="TCP port (default %(default)s)")
    p.add_argument("--bind", default="*", help="interface to bind (default: all)")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))
    SMCServer(args.device, args.port, bind=args.bind).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
