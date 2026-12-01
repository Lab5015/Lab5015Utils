import pytest

from lab5015utils.errors import CommunicationError, InstrumentError
from lab5015utils.instruments.agilent_e3633a import AgilentE3633A
from lab5015utils.instruments.keithley2231a import Keithley2231A
from lab5015utils.instruments.keithley2450 import Keithley2450
from lab5015utils.instruments.keithley_dmm6500 import KeithleyDMM6500
from lab5015utils.instruments.pilas import PiLas
from lab5015utils.instruments.rto6 import RTO6

from conftest import FakeSerial, FakeVisa


def test_keithley2450():
    r = FakeVisa({":MEASure:VOLT?": "12.5,1.234", ":MEASure:CURR?": "3e-3", "FETCh?": "13.1,2e-3,1.5",
                  "OUTP?": "1"})
    k = Keithley2450("fake", resource=r)
    assert r.written == [':TRAC:CLE "defbuffer1"']
    assert k.meas_V() == (12.5, 1.234)
    assert k.meas_IV() == (13.1, 2e-3, 1.5)
    assert k.check_state() == 1
    k.set_V(1.5)
    k.set_I(0.1)
    k.set_4wire(0)
    k.set_4wire("1")
    k.set_state(1)
    assert r.written[1:] == ["SOUR:VOLT 1.5", "SOUR:VOLT:ILIMIT 0.1", "SENS:CURR:RSEN OFF",
                             "SENS:CURR:RSEN ON", "OUTP 1"]
    with pytest.raises(CommunicationError):
        k.meas_I()  # answer has a single field, also after the retries
    assert r.written.count("<clear>") == 2  # cleared before each retry


class Fake2231A(FakeVisa):
    """Common output + per-channel enable, as on the real instrument."""

    def __init__(self, master=0, enabled=None, broken=()):
        super().__init__({})
        self.master = master
        self.enabled = dict(enabled or {"CH1": 1, "CH2": 1, "CH3": 1})
        self.broken = broken  # channels that ignore OUTP:ENAB 1
        self.ch = "CH1"

    def write(self, command):
        super().write(command)
        if command.startswith("INST:SEL "):
            self.ch = command.split()[1]
        elif command.startswith("OUTP:ENAB "):
            if not (self.ch in self.broken and command.endswith("1")):
                self.enabled[self.ch] = int(command.split()[1])
        elif command.startswith("OUTP "):
            self.master = int(command.split()[1])

    def query(self, command):
        self.queried.append(command)
        return {"*IDN?": "Keithley instruments, 2231A-30-3", "MEAS:VOLT?": "3.30", "MEAS:CURR?": "0.120",
                "OUTP?": str(self.master), "OUTP:ENAB?": str(self.enabled[self.ch]),
                "SYST:ERR?": '-200, "Execution error"'}[command] + "\n"


def test_keithley2231a_channels():
    r = Fake2231A()
    k = Keithley2231A("fake", chName="CH2", resource=r)
    assert r.written == ["SYSTem:REMote", "INST:SEL CH2"]
    k.set_V(3.3)
    assert r.written[-1] == "APPL CH2,3.3"
    assert (k.meas_V(), k.meas_I(), k.check_state()) == (3.3, 0.12, 0)
    k.selectChannel("CH1")
    assert k.getChannel() == "CH1"
    with pytest.raises(ValueError):
        k.select_channel("CH9")


def test_keithley2231a_output_per_channel():
    r = Fake2231A(master=0, enabled={"CH1": 0, "CH2": 1, "CH3": 1})
    k = Keithley2231A("fake", chName="CH1", resource=r)
    k.set_state(1)  # enables CH1 and switches the common output on
    assert (r.master, r.enabled["CH1"], k.check_state()) == (1, 1, 1)
    k.set_state(0)  # only CH1 off: the common output and CH2 stay on
    assert (r.master, r.enabled) == (1, {"CH1": 0, "CH2": 1, "CH3": 1})
    assert k.check_state() == 0
    k.select_channel("CH2")
    assert k.check_state() == 1
    k.set_master_state(0)
    assert k.check_state() == 0


def test_keithley2231a_reports_a_channel_that_does_not_switch_on():
    r = Fake2231A(master=1, enabled={"CH1": 0, "CH2": 1, "CH3": 1}, broken=("CH1",))
    k = Keithley2231A("fake", chName="CH1", resource=r)
    with pytest.raises(InstrumentError, match="Execution error"):
        k.set_state(1)


def test_dmm6500_read_channel():
    r = FakeVisa({"*IDN?": "KEITHLEY,DMM6500", ":READ?": "0.0123"})
    dmm = KeithleyDMM6500("fake", resource=r)
    assert r.written[:2] == ["*RST", ':TRAC:CLE "defbuffer1"']
    assert dmm.read_channel(4) == 0.0123
    assert r.written[-1] == "ROUTe:CLOSE (@4)"
    r2 = FakeVisa({"*IDN?": "x"})
    KeithleyDMM6500("fake", reset=False, resource=r2)
    assert "*RST" not in r2.written


def test_pilas_returns_answers_and_converts_tune():
    r = FakeVisa(lambda cmd: f"ack {cmd}\n")
    las = PiLas("fake", resource=r)
    assert las.set_tune(50) == "ack tune=500"
    assert las.set_freq("50000") == "ack f=50000"
    assert las.set_state(1) == "ack ld=1"
    assert las.check_state() == "ack ld?"


def test_rto6_waits_with_opc():
    r = FakeVisa({"*IDN?": "Rohde&Schwarz,RTO6", "SINGle; *OPC?": "1", "CHANnel1:WAV1:HISTory:PLAY; *OPC?": "1"})
    scope = RTO6("fake", resource=r)
    scope.acquire_history(100, export_path=r"C:\data\x.bin")
    assert "SINGle; *OPC?" in r.queried
    assert 'EXPort:WAVeform:NAME "C:\\data\\x.bin"' in r.written
    assert "CHANnel1:WAV1:HISTory:STARt -99" in r.written
    assert "REFCurve1:CLEar" in r.written


def test_agilent():
    def respond(data):
        cmd = data.decode().strip()
        return {"MEAS:CURR?": [b"0.5\r\n"], "MEAS:VOLT?": [b"5.0\r\n"], "OUTP?": [b"1\r\n"]}.get(cmd, [])

    port = FakeSerial(respond)
    ps = AgilentE3633A(serial_port=port)
    ps.set_V(5)
    ps.set_range("high")
    assert (ps.meas_I(), ps.meas_V(), ps.check_state()) == (0.5, 5.0, 1)
    assert port.written[:4] == [b"SYSTem:REMote\r\n", b"*CLS\r\n", b"APPL 5.0\r\n", b"VOLT:RANG HIGH\r\n"]
    with pytest.raises(ValueError):
        ps.set_range("MEDIUM")


def test_keithley2231a_reselects_its_channel():
    """Another program (here another object) may have selected another channel."""
    r = Fake2231A(master=1)
    k1 = Keithley2231A("fake", chName="CH1", resource=r)
    k2 = Keithley2231A("fake", chName="CH2", resource=r)
    k2.set_state(0)
    assert r.enabled["CH2"] == 0
    r.written.clear()
    k1.meas_V()
    assert r.written == ["INST:SEL CH1"] and r.ch == "CH1"
    assert k1.check_state() == 1 and k2.check_state() == 0


def test_serial_port_lock_is_shared_between_processes(tmp_path):
    import fcntl
    import os
    import subprocess
    import sys

    from lab5015utils import _visa

    assert _visa.serial_device("TCPIP0::1.2.3.4::INSTR") is None
    dev = tmp_path / "ttyFAKE0"
    dev.write_text("")
    link = tmp_path / "keithley"
    link.symlink_to(dev)
    assert _visa.serial_device(f"ASRL{link}::INSTR") is None  # not under /dev
    assert _visa.serial_device("ASRL/dev/null::INSTR") == "/dev/null"

    lock = _visa.PortLock("/dev/ttyFAKE0")
    assert lock.path.name == "ttyFAKE0.lock"
    probe = ("import fcntl, os, sys; fd = os.open(sys.argv[1], os.O_RDONLY)\n"
             "try:\n    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); print('free')\n"
             "except BlockingIOError:\n    print('busy')")

    def other_process():
        return subprocess.run([sys.executable, "-c", probe, str(lock.path)],
                              capture_output=True, text=True).stdout.strip()

    with lock:
        with lock:  # reentrant
            assert other_process() == "busy"
        assert other_process() == "busy"
    assert other_process() == "free"
    lock.close()
    fd = os.open(lock.path, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # nobody holds it
    os.close(fd)
