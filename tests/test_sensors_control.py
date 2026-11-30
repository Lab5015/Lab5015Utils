from datetime import datetime, timedelta

import pytest

from lab5015utils.control import bias
from lab5015utils.control.sipm_power_pid import SipmPowerController
from lab5015utils.control.sipm_temp_pid import SipmTempController
from lab5015utils.errors import SensorError
from lab5015utils.sensors import box_temp
from lab5015utils.sensors.arduino_temp import parse_arduino_line, read_arduino_temp

from conftest import FakeSerial


def logger_line(age_s):
    t = (datetime.now() - timedelta(seconds=age_s)).strftime("%Y-%m-%d %H:%M:%S")
    return f"{t} 21.0 40 22.0 41 23.0 42 24.0 43 25.0 44\n"


def test_box_temp_dht22_format_average(state_dir):
    log = box_temp.box_log_path()
    old = (datetime.now() - timedelta(seconds=600)).strftime("%Y-%m-%d %H:%M:%S")
    log.write_text("".join(f"{old} 20.00 50.0\n" for _ in range(2000)) + logger_line(5) + "\n")
    assert box_temp.read_box_temp() == pytest.approx(23.0)
    assert box_temp.read_box_values()[4] == (25.0, 44.0)


def test_box_temp_single_sensor_and_stale(tmp_path):
    log = tmp_path / "box.log"
    new = (datetime.now() - timedelta(seconds=5)).strftime("%Y-%m-%d %H:%M:%S")
    log.write_text(f"{new} 22.16 61.54\n")
    assert box_temp.read_box_temp(path=log) == pytest.approx(22.16)
    log.write_text(logger_line(600))
    # the old code compared (file_time - now), so stale data was never detected
    with pytest.raises(SensorError, match="old"):
        box_temp.read_box_temp(path=log)


def test_box_temp_errors(tmp_path):
    with pytest.raises(SensorError):
        box_temp.read_box_temp(path=tmp_path / "missing.log")
    bad = tmp_path / "bad.log"
    bad.write_text("garbage\n")
    with pytest.raises(SensorError):
        box_temp.read_box_temp(path=bad)
    odd = tmp_path / "odd.log"
    odd.write_text(logger_line(1).strip() + " 26.0\n")  # T without RH
    with pytest.raises(SensorError):
        box_temp.read_box_temp(path=odd)


def test_dew_point():
    assert box_temp.dew_point(25.0, 50.0) == pytest.approx(13.85, abs=0.05)
    assert box_temp.dew_point(25.0, 0.0) != box_temp.dew_point(25.0, 0.0)  # nan


def test_arduino_temp():
    port = FakeSerial(lambda d: [b"T 1 2 3 24.5 5 21.0\r\n"])
    port.buffer = [b"boot\r\n"]
    assert read_arduino_temp(serial_port=port) == ["T", "1", "2", "3", "24.5", "5", "21.0"]
    assert port.written == [b"1\r\n"]
    assert parse_arduino_line("a b c d e f -3270.0")[6] == pytest.approx(str(3270.0 - 3276.80))
    with pytest.raises(SensorError):
        parse_arduino_line("1 2 3")


class FakePS:
    def __init__(self, state=0):
        self.state = state
        self.V = 0.0
        self.I = 0.2
        self.log = []

    def check_state(self):
        return self.state

    def set_state(self, v):
        self.state = int(v)
        self.log.append(("state", int(v)))

    def set_V(self, v):
        self.V = v
        self.log.append(("V", v))

    def meas_V(self):
        return self.V

    def meas_I(self):
        return self.I

    def meas_IV(self):
        return 0.0, self.I, self.V

    def close(self):
        pass


def test_sipm_power_controller_clamps_and_powers_on():
    ps = FakePS(state=0)
    ctrl = SipmPowerController(0.4, ps=ps, debug=False)
    for _ in range(50):
        v = ctrl.step()
        assert 0.0 <= v <= 2.0
    assert ps.state == 1
    assert ps.log[:2] == [("V", 0.0), ("state", 1)]
    ctrl.power_off()
    assert ps.state == 0
    with pytest.raises(ValueError):
        SipmPowerController(5.0, ps=FakePS())


def test_sipm_temp_controller():
    tec = FakePS(state=1)
    ctrl = SipmTempController(20.0, tec=tec, debug=True)
    v = ctrl.compute_voltage(25.0)  # too hot -> negative gain -> voltage changes, clamped
    assert -5.0 <= v <= 5.0
    with pytest.raises(ValueError):
        SipmTempController(60.0, tec=FakePS())


PS_2231A = ("2231A", "ASRL/dev/fake::INSTR", "CH3")


def test_aldo_on_2231a_channel(monkeypatch):
    from lab5015utils.instruments import keithley2231a

    opened = []

    def fake_2231a(port, ch):
        opened.append((port, ch))
        return ps

    ps = FakePS(state=0)
    ps.V = 46.0  # stale reading with the output off: ignored
    monkeypatch.setattr(keithley2231a, "Keithley2231A", fake_2231a)
    bias.aldo_bias(1, 3, ps=PS_2231A)
    assert opened == [("ASRL/dev/fake::INSTR", "CH3")]
    assert ps.log == [("V", 0.0), ("state", 1), ("V", 0), ("V", 1), ("V", 2), ("V", 3)]
    ps.log.clear()
    bias.aldo_bias(1, 3, k=ps, ps=PS_2231A)  # already on: nothing
    assert ps.log == []
    bias.aldo_bias(0, k=ps, ps=PS_2231A)
    assert ps.log == [("V", 3), ("V", 2), ("V", 1), ("V", 0)] and ps.state == 1


def test_aldo_main_follows_aldo_ps(monkeypatch):
    ps = FakePS(state=1)
    ps.V = 46.0
    monkeypatch.setattr(bias, "ALDO_PS", PS_2231A)
    monkeypatch.setattr(bias, "open_ps", lambda p: (opened.append(p), ps)[1])
    opened = []
    assert bias.aldo_main(["--power", "1", "--no-monitor", "--ch", "CH1"]) == 0
    assert opened == [("2231A", "ASRL/dev/fake::INSTR", "CH1")] and ps.log == []


def test_aldo_ps_validation():
    with pytest.raises(ValueError):
        bias.open_ps(("2400", "x"))
    with pytest.raises(ValueError):
        bias.open_ps(("2231A", "x"))  # channel missing


def test_febd_led_use_configured_supplies(monkeypatch):
    opened = []

    def fake_open(ps):
        opened.append(ps)
        return FakePS(state=1)

    monkeypatch.setattr(bias, "open_ps", fake_open)
    bias.febd_main(["--power", "0"])
    bias.led_main(["--power", "0", "--port", "ASRL/dev/other::INSTR", "--ch", "CH3"])
    assert opened == [bias.FEBD_PS, ("2231A", "ASRL/dev/other::INSTR", "CH3")]


def test_switch_on_off():
    ps = FakePS(state=0)
    bias.switch(1, 12.0, bias.FEBD_PS, 1.0, k=ps)
    assert ps.log == [("V", 12.0), ("state", 1)]
    ps.log.clear()
    bias.switch(1, 12.0, bias.FEBD_PS, 1.0, k=ps)  # already on: only the voltage is set
    assert ps.log == [("V", 12.0)]
    ps.log.clear()
    bias.switch(0, 12.0, bias.FEBD_PS, 1.0, k=ps)
    assert ps.log == [("V", 0.0), ("state", 0)]
    ps.log.clear()
    bias.switch(0, 12.0, bias.FEBD_PS, 1.0, k=ps)  # already off: nothing
    assert ps.log == []


def test_switch_on_2450_configures_first():
    from test_keithley2450_aldo import Fake2450

    k = Fake2450(output=0)
    bias.switch(1, 12.0, ("2450", "x"), 0.5, k=k)
    assert k.actions == ["configure", ("ilimit", 0.5), ("V", 12.0), ("output", 1)]
