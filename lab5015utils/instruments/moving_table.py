"""XY moving table driven by a grbl controller (USB-serial, 115200 baud).

* :class:`GrblTableDirect`: talks g-code to grbl.
* :class:`TableServer`: owns the serial port, homes the table at start-up and
  serves ``go``/``delta``/``get``/``unlock``/``home`` requests over ZMQ
  (``lab5015-table-server``).
* :class:`GrblTable`: client of the server (``lab5015-table``).

Moves are blocking: they return when the table has reached the target
(a ``G4 P0`` dwell is queued after the move, and grbl acknowledges it only
when the motion is complete).
"""
import logging
import time

from .. import _cli, config
from ..errors import CommunicationError, InstrumentError
from ..transport import ZmqClient, ZmqServer

log = logging.getLogger(__name__)


class GrblTableDirect:
    """grbl XY table on a serial port.

    Args:
        portname: serial device.
        home: run the homing cycle and set the origin at start-up.
        abs_max: allowed range of |X| and |Y| [mm].
        move_timeout: maximum duration of a move [s].
    """

    def __init__(self, portname, home=True, abs_max=(150.0, 150.0), move_timeout=120.0,
                 homing_timeout=180.0, serial_port=None):
        if serial_port is None:
            import serial

            serial_port = serial.Serial(portname, 115200, timeout=0.5)
        self.instr = serial_port
        self.abs_max = abs_max
        self.move_timeout = move_timeout
        self.homing_timeout = homing_timeout
        self.globalX = 0.0
        self.globalY = 0.0
        # wake up grbl and discard its start-up banner
        self.instr.write(b"\r\n\r\n")
        time.sleep(2)
        self.instr.reset_input_buffer()
        if home:
            self.home()

    def send(self, line, timeout=10.0):
        """Send one g-code line and wait for grbl's ``ok``.

        Returns the lines received before ``ok`` (joined); raises
        :class:`InstrumentError` on ``error:``/``ALARM:``.
        """
        log.debug("grbl <- %s", line)
        self.instr.write((line + "\n").encode())
        received = []
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            reply = self.instr.readline().decode(errors="replace").strip()
            if not reply:
                continue
            log.debug("grbl -> %s", reply)
            if reply == "ok":
                return "\n".join(received) or "ok"
            if reply.startswith(("error", "ALARM")):
                raise InstrumentError(f"grbl answered {reply!r} to {line!r}")
            received.append(reply)
        raise CommunicationError(f"no 'ok' from grbl to {line!r} within {timeout} s")

    def home(self):
        """Homing cycle, then set the current position as the origin."""
        self.send("$H", timeout=self.homing_timeout)
        self.send("G10 P0 L20 X0 Y0 Z0")
        self.globalX = 0.0
        self.globalY = 0.0

    def unlock(self):
        """Clear the grbl alarm lock."""
        return self.send("$X")

    def _check(self, x, y):
        if abs(x) >= self.abs_max[0] or abs(y) >= self.abs_max[1]:
            raise ValueError(f"target ({x}, {y}) outside the allowed range |X|<{self.abs_max[0]}, |Y|<{self.abs_max[1]}")

    def goToXY(self, x, y, wait=True):
        """Move to the absolute coordinates (x, y) [mm]."""
        x, y = float(x), float(y)
        self._check(x, y)
        self.send(f"G90 G0 X{x} Y{y}")
        self.globalX, self.globalY = x, y
        if wait:
            self.send("G4 P0", timeout=self.move_timeout)
        return "ok"

    def deltaXY(self, dx, dy, wait=True):
        """Move by (dx, dy) [mm]."""
        return self.goToXY(self.globalX + float(dx), self.globalY + float(dy), wait)

    def deltaX(self, delta, wait=True):
        return self.deltaXY(delta, 0.0, wait)

    def deltaY(self, delta, wait=True):
        return self.deltaXY(0.0, delta, wait)

    def getGlobalCoordinates(self):
        return self.globalX, self.globalY

    def goHome(self):
        """Move back to the origin (does not re-run the homing cycle)."""
        return self.goToXY(0.0, 0.0)

    def close(self, go_home=False):
        if go_home:
            self.goHome()
        self.instr.close()


class TableServer(ZmqServer):
    """Serve the table: ``go x y``, ``delta dx dy``, ``get``, ``unlock``, ``home``."""

    def __init__(self, device, port=5060, bind="*", table=None):
        super().__init__(port, bind=bind)
        self.table = table if table is not None else GrblTableDirect(device)
        log.info("relaying to %s", device)

    def handle(self, message):
        parts = message.split()
        if not parts:
            raise ValueError("empty command")
        cmd, args = parts[0], parts[1:]
        if cmd == "go" and len(args) == 2:
            return self.table.goToXY(float(args[0]), float(args[1]))
        if cmd == "delta" and len(args) == 2:
            return self.table.deltaXY(float(args[0]), float(args[1]))
        if cmd == "get" and not args:
            x, y = self.table.getGlobalCoordinates()
            return f"{x} {y}"
        if cmd == "unlock" and not args:
            return self.table.unlock()
        if cmd == "home" and not args:
            self.table.home()
            return "ok"
        raise ValueError(f"unknown command {message!r}")


class GrblTable:
    """Moving table through the ZMQ server."""

    def __init__(self, portname=config.TABLE_SERVER, timeout=200.0):
        if not portname.startswith("tcp://"):
            raise ValueError("GrblTable needs the TCP address of the server; use GrblTableDirect for a serial port")
        self.instr = ZmqClient(portname, timeout=timeout)

    def deltaXY(self, deltaX, deltaY):
        """Move the table by (deltaX, deltaY) [mm]."""
        return self.instr.query(f"delta {float(deltaX)} {float(deltaY)}")

    def goToXY(self, x, y):
        """Move the table to (x, y) [mm]."""
        return self.instr.query(f"go {float(x)} {float(y)}")

    def getGlobalCoordinates(self):
        """Table coordinates (x, y) [mm]."""
        reply = self.instr.query("get")
        try:
            x, y = reply.split()
            return float(x), float(y)
        except ValueError:
            raise InstrumentError(f"unexpected reply to 'get': {reply!r}") from None

    def goHome(self):
        """Move the table to the origin."""
        return self.goToXY(0.0, 0.0)

    def home(self):
        """Re-run the homing cycle."""
        return self.instr.query("home")

    def unlock(self):
        """Clear the grbl alarm lock."""
        return self.instr.query("unlock")

    def close(self):
        self.instr.close()


# old names
movingTable = GrblTable
movingTableDirect = GrblTableDirect


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Move the XY table (through lab5015-table-server)")
    p.add_argument("--address", default=config.TABLE_SERVER, help="server address (default %(default)s)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--go", nargs=2, type=float, metavar=("X", "Y"), help="move to X Y [mm]")
    g.add_argument("--delta", nargs=2, type=float, metavar=("DX", "DY"), help="move by DX DY [mm]")
    g.add_argument("--home", action="store_true", help="re-run the homing cycle")
    g.add_argument("--unlock", action="store_true", help="clear the grbl alarm lock")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    table = GrblTable(args.address)
    if args.go:
        print("moving to x=%g y=%g:" % tuple(args.go), table.goToXY(*args.go))
    elif args.delta:
        print("moving by dx=%g dy=%g:" % tuple(args.delta), table.deltaXY(*args.delta))
    elif args.home:
        print("homing:", table.home())
    elif args.unlock:
        print("unlock:", table.unlock())
    x, y = table.getGlobalCoordinates()
    print("coordinates are now:", x, y)
    return 0


def server_main(argv=None):
    p = _cli.parser("ZMQ server for the grbl XY table (homes the table at start-up)")
    p.add_argument("-d", "--device", required=True, help="grbl serial device")
    p.add_argument("-p", "--port", type=int, default=5060, help="TCP port (default %(default)s)")
    p.add_argument("--bind", default="*", help="interface to bind (default: all)")
    args = p.parse_args(argv)
    _cli.setup_logging(max(args.verbose, 1))
    TableServer(args.device, args.port, bind=args.bind).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
