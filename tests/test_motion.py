import pytest

from lab5015utils.errors import CommunicationError, InstrumentError
from lab5015utils.instruments.arduino_stage import ArduinoRotStage
from lab5015utils.instruments.moving_table import GrblTable, GrblTableDirect, TableServer
from lab5015utils.instruments.thorlabs_hdr50 import HOME_ANGLE, RotatingStage
from lab5015utils.instruments.thorlabs_lts300 import SCALE, LinearStage

from conftest import FakeSerial


def grbl_responder(data):
    line = data.decode().strip()
    if not line:
        return []
    if line == "BAD":
        return [b"error:20\r\n"]
    return [b"ok\r\n"]


def sent(port):
    return [w.decode().strip() for w in port.written if w.strip()]


def test_grbl_direct_homing_and_moves():
    port = FakeSerial(grbl_responder)
    table = GrblTableDirect("fake", serial_port=port)
    assert sent(port) == ["$H", "G10 P0 L20 X0 Y0 Z0"]
    table.goToXY(10, -5)
    table.deltaXY(1, 1)
    assert sent(port)[2:] == ["G90 G0 X10.0 Y-5.0", "G4 P0", "G90 G0 X11.0 Y-4.0", "G4 P0"]
    assert table.getGlobalCoordinates() == (11.0, -4.0)


def test_grbl_limits_and_errors():
    port = FakeSerial(grbl_responder)
    table = GrblTableDirect("fake", serial_port=port, home=False)
    with pytest.raises(ValueError):
        table.goToXY(200, 0)
    assert table.getGlobalCoordinates() == (0.0, 0.0)
    with pytest.raises(InstrumentError):
        table.send("BAD")
    silent = GrblTableDirect("fake", serial_port=FakeSerial(), home=False)
    with pytest.raises(CommunicationError):
        silent.send("G0 X1", timeout=0.05)


def test_table_client_server(zmq_server):
    direct = GrblTableDirect("fake", serial_port=FakeSerial(grbl_responder), home=False)
    address, _ = zmq_server(server_class=TableServer, device="fake", table=direct, bind="127.0.0.1")
    table = GrblTable(address, timeout=2)
    table.goToXY(3, 4)
    table.deltaXY(1, -1)
    assert table.getGlobalCoordinates() == (4.0, 3.0)
    table.goHome()
    assert table.getGlobalCoordinates() == (0.0, 0.0)
    with pytest.raises(InstrumentError):
        table.goToXY(500, 0)  # refused by the server, which keeps working
    assert table.unlock() == "ok"


class FakeKinesis:
    def __init__(self, homed=False):
        self.position = 0
        self.status = ["enabled"] + (["homed"] if homed else [])
        self.homes = 0
        self.closed = False

    def get_status(self):
        return list(self.status)

    def home(self, sync=True, force=False):
        self.homes += 1
        self.status.append("homed")
        self.position = 0

    def wait_move(self):
        pass

    def move_to(self, position):
        self.position = position

    def move_by(self, distance):
        self.position += distance

    def get_position(self):
        return self.position

    def stop(self):
        pass

    def close(self):
        self.closed = True


def test_linear_stage_opens_the_serial_backend(monkeypatch):
    from pylablib.devices import Thorlabs

    opened = []
    monkeypatch.setattr(Thorlabs, "KinesisMotor", lambda conn: opened.append(conn) or FakeKinesis(homed=True))
    LinearStage("/dev/serial/by-id/usb-Thorlabs_x-if00-port0")
    assert opened == [("serial", ("/dev/serial/by-id/usb-Thorlabs_x-if00-port0", 115200))]


def test_linear_stage_homes_only_when_needed():
    s = FakeKinesis(homed=False)
    LinearStage(stage=s)
    assert s.homes == 1
    s2 = FakeKinesis(homed=True)
    stage = LinearStage(stage=s2)
    assert s2.homes == 0
    assert stage.move_to(12.5) == pytest.approx(12.5)
    assert s2.position == int(12.5 * SCALE)
    assert stage.move_by(-2.5) == pytest.approx(10.0)
    with pytest.raises(ValueError):
        stage.move_to(260)
    with pytest.raises(ValueError):
        stage.move_by(-20)


def test_rotating_stage_offset(tmp_path):
    s = FakeKinesis(homed=True)
    rs = RotatingStage(stage=s, offset_file=tmp_path / "off.json")
    s.position = 10 * rs.scale
    rs.set_zero()
    assert rs.get_angle() == pytest.approx(0)
    rs2 = RotatingStage(stage=s, offset_file=tmp_path / "off.json")
    assert rs2.offset == pytest.approx(10)
    assert HOME_ANGLE < 0


def stage_responder(data):
    delta = int(data.decode())
    if abs(delta) >= 90:
        return [b"Received target delta angle: %d\r\n" % delta, b"Delta angle out of allowed range\r\n"]
    return [b"Received target delta angle: %d\r\n" % delta, b"Rotation completed\r\n"]


def test_arduino_stage(state_dir):
    port = FakeSerial(stage_responder)
    stage = ArduinoRotStage(serial_port=port)
    with pytest.raises(InstrumentError, match="unknown"):
        stage.get_angle()
    stage.set_angle(10)
    assert stage.move_to(40) == 40
    assert port.written[-1] == b"30"
    assert stage.get_angle() == 40
    assert stage.move_to(40) == 40  # no movement
    with pytest.raises(ValueError):
        stage.move_to(90)


def test_arduino_stage_timeout_keeps_old_angle():
    stage = ArduinoRotStage(serial_port=FakeSerial())
    stage.set_angle(0)
    import lab5015utils.instruments.arduino_stage as mod

    mod_seconds, mod.SECONDS_PER_DEGREE = mod.SECONDS_PER_DEGREE, -10  # make the timeout ~0
    try:
        with pytest.raises(CommunicationError):
            stage.move_to(1)
    finally:
        mod.SECONDS_PER_DEGREE = mod_seconds
    assert stage.get_angle() == 0
