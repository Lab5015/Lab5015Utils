import termios

import pytest

from lab5015utils.errors import CommunicationError, InstrumentError
from lab5015utils.instruments import lauda_chiller, smc_chiller
from lab5015utils.instruments._chiller import last_state_change
from lab5015utils.instruments.lauda_chiller import LAUDAChiller, LAUDAServer
from lab5015utils.instruments.smc_chiller import SMChiller, SMCServer

from conftest import FakeSerial


class FakeModbus:
    def __init__(self):
        self.registers = {0: 18.3, 2: 0.25, 11: 19.0, 12: 1}
        self.writes = []

    def read_register(self, register, decimals):
        return self.registers[register]

    def write_register(self, register, value, decimals):
        self.writes.append((register, value, decimals))
        self.registers[register] = value


@pytest.fixture
def smc(zmq_server):
    modbus = FakeModbus()
    address, _ = zmq_server(server_class=SMCServer, device="fake", chiller=modbus, bind="127.0.0.1")
    return SMChiller(address, timeout=2), modbus


def test_smc_reads(smc):
    chiller, _ = smc
    assert chiller.read_meas_temp() == 18.3
    assert chiller.read_meas_press() == 0.25
    assert chiller.read_set_temp() == 19.0
    assert chiller.check_state() == 1


def test_smc_writes_and_state_file(smc):
    chiller, modbus = smc
    assert last_state_change() is None
    chiller.write_set_temp(17.5)
    chiller.set_state(0)
    assert modbus.writes == [(11, 17.5, 1), (12, 0.0, 0)]
    assert chiller.check_state() == 0
    assert last_state_change() is not None


def test_smc_server_rejects_unknown_command(smc, zmq_server):
    chiller, _ = smc
    with pytest.raises(InstrumentError, match="unknown command"):
        chiller.client.query("hello")
    assert chiller.read_meas_temp() == 18.3  # server still alive


@pytest.mark.parametrize("error", [OSError(5, "Input/output error"), termios.error(5, "Input/output error")])
def test_smc_server_reopens_the_port(monkeypatch, error):
    """USB adapter disconnected and reconnected: a new SMChillerDirect is made and the request retried."""

    class Dead(FakeModbus):
        def read_register(self, register, decimals):
            raise error

        def close(self):
            pass

    fresh = FakeModbus()
    monkeypatch.setattr(smc_chiller, "SMChillerDirect", lambda device, slave: fresh)
    server = SMCServer.__new__(SMCServer)
    server.device, server.slaveaddress, server.chiller = "fake", 1, Dead()
    assert server.handle("read 0 1") == "18.3"
    assert server.chiller is fresh


def test_smc_server_modbus_error_does_not_reopen(monkeypatch):
    import minimalmodbus

    class Silent(FakeModbus):
        def read_register(self, register, decimals):
            raise minimalmodbus.NoResponseError("no answer")

    monkeypatch.setattr(smc_chiller, "SMChillerDirect", lambda *a: pytest.fail("reopened"))
    server = SMCServer.__new__(SMCServer)
    server.device, server.slaveaddress, server.chiller = "fake", 1, Silent()
    with pytest.raises(minimalmodbus.ModbusException):
        server.handle("read 0 1")


def test_smc_requires_tcp_address():
    with pytest.raises(ValueError):
        SMChiller("/dev/ttyS0")


def lauda_responder(state):
    """Fake LAUDA serial port."""

    def respond(data):
        cmd = data.decode().strip()
        if cmd == "START":
            state["running"] = True
            return [b"OK\r\n"]
        if cmd == "STOP":
            state["running"] = False
            return [b"OK\r\n"]
        if cmd.startswith("OUT_SP_"):
            state.setdefault("set", []).append(cmd)
            return [b"OK\r\n"]
        if cmd == "IN_MODE_02":
            return [b"0\r\n" if state.get("running") else b"1\r\n"]
        if cmd == "IN_SP_00":
            return [b"019.00\r\n"]
        if cmd == "IN_PV_00":
            return [b"018.75\r\n"]
        if cmd == "SILENT":
            return []
        return [b"ERR_3\r\n"]

    return respond


@pytest.fixture
def lauda(zmq_server):
    state = {}
    address, _ = zmq_server(server_class=LAUDAServer, device="fake",
                            serial_port=FakeSerial(lauda_responder(state)), bind="127.0.0.1")
    return LAUDAChiller(address, timeout=2), state


def test_lauda_start_stop_accepts_int_and_str(lauda):
    chiller, state = lauda
    assert chiller.check_state() == 0
    chiller.set_state(1)  # int: did nothing in the old code
    assert chiller.check_state() == 1
    assert "OUT_SP_01_6" in state["set"]
    chiller.set_state("0")
    assert chiller.check_state() == 0


def test_lauda_temperatures(lauda):
    chiller, state = lauda
    assert chiller.read_set_temp() == 19.0
    assert chiller.read_meas_temp() == 18.75
    chiller.write_set_temp(19.2)
    assert state["set"][-1] == "OUT_SP_00_019.20"


def test_lauda_error_answer(lauda):
    chiller, _ = lauda
    with pytest.raises(InstrumentError, match="ERR_3"):
        chiller._command("NONSENSE")


def test_lauda_server_no_answer():
    server = LAUDAServer.__new__(LAUDAServer)
    server.instr = FakeSerial(lambda d: [])
    with pytest.raises(CommunicationError):
        server.handle("SILENT")


class DeadSerial(FakeSerial):
    def write(self, data):
        raise OSError(5, "Input/output error")


class FlushDeadSerial(FakeSerial):
    """What pyserial does on a vanished USB device: tcflush raises termios.error (not an OSError)."""

    def reset_input_buffer(self):
        raise termios.error(5, "Input/output error")


@pytest.mark.parametrize("dead", [DeadSerial, FlushDeadSerial])
def test_lauda_server_reopens_the_port(dead):
    """USB disconnected and reconnected: the dead port raises, the server opens the device again."""

    server = LAUDAServer.__new__(LAUDAServer)
    server.device, server.timeout = "fake", 1
    server.instr = dead()
    fresh = FakeSerial(lambda d: [b"18.75\r\n"])
    server._open = lambda: fresh
    assert server.handle("IN_PV_00") == "18.75"
    assert server.instr is fresh

    def gone():
        raise OSError(2, "No such file or directory")

    server.instr, server._open = dead(), gone
    with pytest.raises(CommunicationError, match="not available"):
        server.handle("IN_PV_00")


def test_chiller_cli(smc, capsys):
    chiller, modbus = smc
    address = chiller.client.address
    assert smc_chiller.main(["--address", address, "--check-state", "--water-temp", "--pressure"]) == 0
    assert capsys.readouterr().out.split() == ["1", "18.3", "0.25"]
    assert smc_chiller.main(["--address", address, "--set-temp", "16"]) == 0
    assert modbus.registers[11] == 16.0
    assert smc_chiller.main(["--address", address, "--power-off"]) == 0
    assert modbus.registers[12] == 0


def test_chiller_cli_unreachable(capsys):
    from conftest import free_port

    rc = lauda_chiller.main(["--address", f"tcp://127.0.0.1:{free_port()}", "--timeout", "0.2", "--check-state"])
    assert rc == 1
    assert "no reply" in capsys.readouterr().err
