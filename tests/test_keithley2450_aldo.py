"""Keithley 2450 robustness and the ALDO bias procedure on it."""
import pyvisa
import pytest

from lab5015utils.control import bias
from lab5015utils.errors import CommunicationError
from lab5015utils.instruments import keithley2450 as k2450
from lab5015utils.instruments.keithley2450 import Keithley2450

from conftest import FakeVisa


class FlakyVisa(FakeVisa):
    """Fails the first ``failures`` queries with a VISA timeout."""

    def __init__(self, answers, failures):
        super().__init__(answers)
        self.failures = failures

    def query(self, command):
        if self.failures > 0:
            self.failures -= 1
            raise pyvisa.errors.VisaIOError(pyvisa.constants.StatusCode.error_timeout)
        return super().query(command)


def test_connecting_does_not_touch_the_output():
    r = FakeVisa({})
    Keithley2450("fake", resource=r)
    assert not any(w.upper().startswith("OUTP") for w in r.written)


def test_retry_after_timeout_clears_the_device():
    r = FlakyVisa({":MEASure:CURR?": "1e-3", "FETCh?": "1.0,2e-3,46.0"}, failures=2)
    k = Keithley2450("fake", resource=r)
    assert k.meas_IV() == (1.0, 2e-3, 46.0)
    assert r.written.count("<clear>") == 2


def test_gives_up_with_communication_error():
    r = FlakyVisa({}, failures=10)
    k = Keithley2450("fake", resource=r)
    with pytest.raises(CommunicationError):
        k.check_state()


def test_configure_source_does_not_change_function_if_already_voltage():
    r = FakeVisa({"SOUR:FUNC?": "VOLT"})
    k = Keithley2450("fake", resource=r)
    k.configure_source_V(nplc=0.1)
    assert "SOUR:FUNC VOLT" not in r.written
    assert "SENS:CURR:NPLC 0.1" in r.written
    r2 = FakeVisa({"SOUR:FUNC?": "CURR"})
    Keithley2450("fake", resource=r2).configure_source_V()
    assert "SOUR:FUNC VOLT" in r2.written


def test_reconnect_reopens_same_resource(monkeypatch):
    opened = []

    def fake_open(portname, **kwargs):
        opened.append(portname)
        return FakeVisa({})

    monkeypatch.setattr("lab5015utils._visa.open_resource", fake_open)
    k = Keithley2450("TCPIP0::1.2.3.4::INSTR")
    first = k.instr
    k.reconnect()
    assert opened == ["TCPIP0::1.2.3.4::INSTR"] * 2
    assert first.closed and k.instr is not first
    assert k.instr.written == []  # nothing sent to the instrument on reconnection


class Fake2450:
    """Behavioural model of the 2450 for the ALDO procedure."""

    def __init__(self, output=0, set_v=0.0):
        self.output = output
        self.set_v = set_v
        self.actions = []

    def check_state(self):
        return self.output

    def meas_IV(self):
        return 0.0, 1e-6 * self.set_v, self.set_v if self.output else 0.0

    def configure_source_V(self, nplc=1.0):
        self.actions.append("configure")

    def set_I_limit(self, value):
        self.actions.append(("ilimit", value))

    def set_V(self, v):
        self.set_v = float(v)
        self.actions.append(("V", float(v)))

    def set_state(self, v):
        self.output = int(v)
        self.actions.append(("output", int(v)))


def test_aldo_already_on_does_nothing():
    k = Fake2450(output=1, set_v=46.0)
    bias.aldo_bias_2450(1, 46, k=k)
    assert k.actions == []


def test_aldo_power_on_from_off_starts_at_zero_even_with_stale_setpoint():
    k = Fake2450(output=0, set_v=46.0)  # output off, old 46 V still programmed
    bias.aldo_bias_2450(1, 5, k=k)
    assert k.actions[:4] == ["configure", ("ilimit", 0.010), ("V", 0.0), ("output", 1)]
    assert [a[1] for a in k.actions[4:]] == [0, 1, 2, 3, 4, 5]


def test_aldo_power_off():
    k = Fake2450(output=1, set_v=3.0)
    bias.aldo_bias_2450(0, k=k)
    assert k.actions == [("V", 3.0), ("V", 2.0), ("V", 1.0), ("V", 0.0)]
    assert k.output == 1  # left on at 0 V, as in the original script
    k2 = Fake2450(output=0)
    bias.aldo_bias_2450(0, k=k2)
    assert k2.actions == []


def test_aldo_cli_uses_2450_by_default(monkeypatch):
    k = Fake2450(output=1, set_v=46.0)
    k.close = lambda: None
    monkeypatch.setattr(k2450, "Keithley2450", lambda port: k)
    assert bias.aldo_main(["--power", "1", "--no-monitor"]) == 0
    assert k.actions == []
