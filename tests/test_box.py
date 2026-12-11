"""Box logger, chiller lock and box monitor page (no hardware, no database)."""
import ipaddress
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer

import pytest

from lab5015utils.control import box_monitor, box_temp_pid, chiller_lock
from lab5015utils.errors import Lab5015Error
from lab5015utils.sensors import box_logger, box_temp

from conftest import free_port


# ------------------------------------------------------------------ logger
def test_parsers():
    assert box_logger.parse_sht("Temperature: 26.30 C\r\nHumidity: 41.68\r\n") == [(26.3, 41.68)]
    assert box_logger.parse_sht("Temperature: 26.30 C\r\n") is None
    line = "24.40 35.60 24.30 34.90 24.40 35.70 24.40 35.40 24.30 35.40"
    assert box_logger.parse_dht22(line)[1] == (24.3, 34.9)
    assert box_logger.parse_dht22("24.40 35.60") is None
    assert box_logger.parse_dht22("a b c d e f g h i j") is None


class ArduinoPort:
    """Fake serial port answering the command after a few empty reads."""

    def __init__(self, answer):
        self.answer = answer
        self.pending = b""
        self.written = []

    def reset_input_buffer(self):
        self.pending = b""

    def write(self, data):
        self.written.append(data)
        self.pending = self.answer

    def read(self, n):
        chunk, self.pending = self.pending[:n], self.pending[n:]
        return chunk

    def close(self):
        pass


def test_logger_writes_dht22_format(state_dir):
    port = ArduinoPort(b"Temperature: 22.10 C\r\nHumidity: 61.50\r\n")
    arduino = box_logger.Arduino("fake", "sht", serial_port=port, reply_time=0.5)
    written = []

    class DB:
        def write(self, pairs):
            written.append(pairs)

    log = box_temp.box_log_path()
    box_logger.run(arduino, log, DB(), period=0, iterations=2)
    lines = log.read_text().splitlines()
    assert len(lines) == 2 and lines[0].endswith(" 22.10 61.50")
    assert box_temp.read_box_temp() == pytest.approx(22.1)
    assert written == [[(22.1, 61.5)]] * 2 and port.written[0] == b"1\r\n"


def test_logger_skips_bad_answers(tmp_path):
    arduino = box_logger.Arduino("fake", "dht22x5", serial_port=ArduinoPort(b"garbage\r\n"), reply_time=0.1)
    box_logger.run(arduino, tmp_path / "box.log", period=0, iterations=1)
    assert not (tmp_path / "box.log").exists()


def test_logger_reopens_the_device(tmp_path, monkeypatch):
    """USB disconnected: the old port raises; the device is opened again and the readings go on."""

    class DeadPort(ArduinoPort):
        def write(self, data):
            raise OSError(5, "Input/output error")

    good = ArduinoPort(b"Temperature: 22.10 C\r\nHumidity: 61.50\r\n")
    arduino = box_logger.Arduino("fake", "sht", serial_port=DeadPort(b""), reply_time=0.1)
    opened = []
    monkeypatch.setattr(arduino, "_open", lambda: opened.append(1) or good)
    box_logger.run(arduino, tmp_path / "box.log", period=0, iterations=3)
    assert opened == [1]
    assert len((tmp_path / "box.log").read_text().splitlines()) == 2


def test_logger_reopens_after_silent_readings(tmp_path, monkeypatch):
    arduino = box_logger.Arduino("fake", "sht", serial_port=ArduinoPort(b""), reply_time=0.01)
    opened = []
    monkeypatch.setattr(arduino, "_open", lambda: opened.append(1) or ArduinoPort(b""))
    box_logger.run(arduino, tmp_path / "box.log", period=0, iterations=box_logger.REOPEN_AFTER * 2)
    assert opened == [1, 1]


def test_db_rows(tmp_path):
    ini = tmp_path / "db.ini"
    ini.write_text("[postgres]\nhost = localhost\nport = 12345\ndbname = x\nuser = u\npassword = p\n")
    try:
        w = box_logger.PostgresWriter(ini, names=["Lab5015Box_0"])
    except ImportError:
        pytest.skip("no PostgreSQL driver")
    rows = w.rows([(24.4, 35.6), (24.3, float("nan"))])
    assert rows[:2] == [("Lab5015Box_0", "T", 24.4), ("Lab5015Box_0", "RH", 35.6)]
    assert rows[2][1] == "DP" and rows[3] == ("box_1", "T", 24.3) and len(rows) == 4  # nan RH and DP skipped
    assert w.params["port"] == 12345 and w.table == "env_data"


# -------------------------------------------------------------------- lock
def test_chiller_lock(state_dir):
    assert chiller_lock.holder() is None
    with chiller_lock.ChillerLock("pid test"):
        assert chiller_lock.holder()["owner"] == "pid test"
    assert chiller_lock.holder() is None


def test_lock_of_another_live_process_and_stale_lock(state_dir):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        chiller_lock.lock_path().write_text(json.dumps({"owner": "scan", "pid": proc.pid, "since": 0}))
        with pytest.raises(Lab5015Error, match="scan"):
            chiller_lock.ChillerLock("pid").acquire()
    finally:
        proc.kill()
        proc.wait()
    assert chiller_lock.holder() is None  # the process is gone: stale
    chiller_lock.ChillerLock("pid").acquire()


# ----------------------------------------------------------------- monitor
def write_box_log(path, temps=(24.0, 25.0), rh=50.0, n=100, age=0):
    now = datetime.now() - timedelta(seconds=age)
    lines = []
    for i in range(n, 0, -1):
        t = now - timedelta(seconds=5 * i)
        lines.append(f"{t:%Y-%m-%d %H:%M:%S} " + " ".join(f"{T:.2f} {rh:.2f}" for T in temps))
    path.write_text("\n".join(lines) + "\n")


def test_box_data_and_downsampling(tmp_path):
    log = tmp_path / "box.log"
    write_box_log(log, n=3000)
    d = box_monitor.box_data(24, log)
    assert len(d["T"]) == 2 and len(d["t"]) <= box_monitor.MAX_POINTS
    assert d["last"]["Tmean"] == 24.5 and d["Tmean"][-1] == pytest.approx(24.5)
    assert d["DP"][-1] == pytest.approx(box_temp.dew_point(25.0, 50.0), abs=0.01)


def test_access_rules():
    m = box_monitor.Monitor("pc", [ipaddress.ip_network("193.206.156.0/23")], password=lambda: None, names=["pc"])
    assert m.allowed("127.0.0.1") and m.allowed("193.206.157.232") and m.allowed("193.206.156.227")
    assert not m.allowed("8.8.8.8") and not m.allowed("193.206.158.1")
    assert m.is_local("127.0.0.1", "localhost:8050") and m.is_local("::1", "[::1]:8050")
    assert not m.is_local("193.206.157.232", "localhost:8050")
    assert not m.is_local("127.0.0.1", "evil.example:8050")  # DNS rebinding


class FakeChiller:
    def __init__(self):
        self.state, self.set, self.calls = 0, 20.0, []

    def check_state(self):
        return self.state

    def read_meas_temp(self):
        return 19.5

    def read_set_temp(self):
        return self.set

    def read_meas_press(self):
        return 0.2

    def write_set_temp(self, v):
        self.calls.append(("set", v))
        self.set = v

    def set_state(self, v):
        self.calls.append(("state", v))
        self.state = v


class FakePid:
    """The PID systemd unit: running or not."""

    def __init__(self):
        self.running, self.calls = False, []

    def active(self):
        return self.running

    def start(self):
        self.calls.append("start")
        self.running = True

    def stop(self):
        self.calls.append("stop")
        self.running = False


@pytest.fixture
def panel(tmp_path, state_dir):
    log = tmp_path / "box.log"
    write_box_log(log, temps=(24.0,), rh=50.0)  # dew point ~12.9 C
    client = FakeChiller()
    pid = FakePid()
    p = box_monitor.ChillerPanel("smc", "tcp://x", "pc", (10.0, 35.0), box_log=log, client=client, pid=pid)
    p.fake_pid = pid
    return p, client, log


def test_set_starts_the_pid_with_a_box_set_point(panel):
    p, client, log = panel
    pid = p.fake_pid
    assert p.command({"action": "set", "value": 18.04}) == "box set point 18.0 C: PID started"
    assert pid.calls == ["start"] and box_temp_pid.read_target() == 18.0
    assert "running" in p.command({"action": "set", "value": 20})  # running: only the set point changes
    assert pid.calls == ["start"] and box_temp_pid.read_target() == 20.0
    assert client.calls == []  # the page never sets the water itself
    assert p.command({"action": "stop"}) == "STOP: PID stopped, chiller off"
    assert pid.calls == ["start", "stop"] and client.calls == []
    assert p.command({"action": "stop"}) == "STOP: chiller off"  # no PID: the chiller directly
    assert client.calls == [("state", 0)]
    assert "PID started" in p.command({"action": "start"})  # with the stored set point
    assert len(p.last_commands()) == 5


def test_box_set_point_safety(panel):
    p, client, log = panel
    with pytest.raises(ValueError, match="dew point"):
        p.command({"action": "set", "value": 14.0})  # below 12.9 + 2
    with pytest.raises(ValueError, match="limits"):
        p.command({"action": "set", "value": 40})
    write_box_log(log, temps=(24.0,), age=600)  # stale box reading: no set point
    with pytest.raises(ValueError, match="recent"):
        p.command({"action": "set", "value": 20})
    with pytest.raises(ValueError, match="no box set point"):
        p.command({"action": "start"})
    assert p.fake_pid.calls == [] and box_temp_pid.read_target() is None


def test_commands_refused_while_another_program_drives_the_chiller(panel):
    p, client, _ = panel
    with chiller_lock.ChillerLock("qaqc-gui"):
        with pytest.raises(PermissionError, match="qaqc-gui"):
            p.command({"action": "stop"})
    # a PID started by hand (the unit is not running): refused too
    with chiller_lock.ChillerLock("lab5015-box-temp-pid (box set point from the command line)"):
        with pytest.raises(PermissionError, match="command line"):
            p.command({"action": "set", "value": 20})
        assert p.info(1)["owner"]["owner"].startswith("lab5015-box-temp-pid")
        # the page's own PID (unit running) holds the lock: commands allowed
        p.fake_pid.running = True
        assert "running" in p.command({"action": "set", "value": 20})
        assert p.info(1)["owner"] is None and p.info(1)["pid"]["running"]
    assert client.calls == []


# ------------------------------------------------------------------ the PID
class PidChiller(FakeChiller):
    def read_meas_temp(self):
        return self.set


def make_loop(tmp_path, box, **kw):
    """PID loop reading the box from the list ``box`` = [(T, RH), ...]."""
    chiller = PidChiller()
    lines = []
    loop = box_temp_pid.BoxTempPID(chiller, kw.pop("target", 20.0), kw.pop("limits", (10.0, 35.0)),
                                   box_reader=lambda: box, log_path=tmp_path / "pid.log", out=lines.append, **kw)
    return loop, chiller, lines


def test_pid_keeps_the_water_above_the_dew_point(tmp_path, state_dir):
    box = [(24.0, 60.0)]  # dew point ~15.8 C
    loop, chiller, lines = make_loop(tmp_path, box, target=16.0)
    assert loop.bounds(box_temp_pid.dew_point(24.0, 60.0))[0] == pytest.approx(15.8 + 2, abs=0.05)
    loop.start()
    assert chiller.set == pytest.approx(17.8, abs=0.05)  # target 16 is below dew point + 2
    for _ in range(5):
        assert loop.step() >= 17.7  # the box is too warm: the PID pushes down, the dew point stops it
    assert any("dew point" in x for x in lines)
    rows = (tmp_path / "pid.log").read_text().splitlines()
    assert len(rows) == 6 and rows[-1].split()[2] == "16.00"


def test_pid_follows_a_new_set_point_and_adds_small_steps(tmp_path, state_dir):
    box = [(20.0, 30.0)]
    box_temp_pid.write_target(20.0)
    loop, chiller, _ = make_loop(tmp_path, box, target=20.0, kp=0.01, kd=0.0, follow_file=True)
    loop.start()
    assert chiller.set == 20.0
    box[0] = (20.3, 30.0)  # 0.3 C too warm: steps of 0.003 C, invisible one by one
    for _ in range(40):
        loop.step()
    assert chiller.set == pytest.approx(20.0 - 40 * 0.003, abs=0.051)  # but they add up
    box_temp_pid.write_target(25.0)  # new set point from the page
    loop.step()
    assert loop.target == 25.0 and loop.pid.setpoint == 25.0
    with pytest.raises(ValueError):
        loop.set_target(50)


def test_pid_target_file(state_dir):
    assert box_temp_pid.read_target() is None
    box_temp_pid.write_target(23.456, "test")
    assert box_temp_pid.read_target() == 23.46
    box_temp_pid.target_path().write_text("garbage")
    assert box_temp_pid.read_target() is None


def test_poll_log_and_info(panel):
    p, client, _ = panel
    p.poll_once()
    box_temp_pid.write_target(21.0)
    with open(box_temp_pid.pid_log_path(), "a") as f:
        f.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S") + " 21.00 23.900 18.5\n")
    info = p.info(1)
    assert info["last"]["ok"] and info["last"]["press"] == 0.2 and info["W"] == [19.5]
    assert info["P"] == [21.0] and info["pid"] == {"running": False, "target": 21.0, "since": None}
    assert info["min_set"] == pytest.approx(round(box_temp.dew_point(24.0, 50.0) + 2, 1))


def test_http_server(panel):
    p, client, log = panel
    monitor = box_monitor.Monitor("pc-test", [], p, box_log=log, password=lambda: None, names=["pc-test"])
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), box_monitor.make_handler(monitor))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        assert b"Box monitor" in urllib.request.urlopen(base + "/").read()
        d = json.loads(urllib.request.urlopen(base + "/data?hours=1").read())
        assert d["here"] == "pc-test" and d["local"] and d["chiller"]["kind"] == "SMC"

        def post(body, headers):
            req = urllib.request.Request(base + "/chiller", data=json.dumps(body).encode(), headers=headers)
            try:
                return json.loads(urllib.request.urlopen(req).read())
            except urllib.error.HTTPError as e:
                return json.loads(e.read())

        good = {"Content-Type": "application/json", "X-Monitor": "1", "Host": "localhost"}
        assert post({"action": "set", "value": 20}, good)["ok"] and p.fake_pid.running
        assert not post({"action": "stop"}, {"Content-Type": "application/json"})["ok"]  # no custom header
        assert not post({"action": "stop"}, dict(good, Host="evil.example"))["ok"]
        assert p.fake_pid.running
    finally:
        server.shutdown()
        server.server_close()


def test_remote_commands_need_the_password():
    pw = {"value": None}
    m = box_monitor.Monitor("pc-mtd-mib01", [ipaddress.ip_network("193.206.156.0/23")],
                            password=lambda: pw["value"], names=["pc-mtd-mib01", "pc-mtd-mib01.mib.infn.it"])
    m.authorize("127.0.0.1", "localhost:8050", "127.0.0.1", "")  # local: no password
    with pytest.raises(PermissionError, match="disabled"):
        m.authorize("193.206.157.5", "pc-mtd-mib01:8050", "193.206.157.99", "")
    pw["value"] = "s3cret"
    m.authorize("193.206.157.5", "pc-mtd-mib01:8050", "193.206.157.99", "s3cret")
    m.authorize("193.206.157.5", "193.206.157.99:8050", "193.206.157.99", "s3cret")  # by IP
    with pytest.raises(PermissionError, match="wrong password"):
        m.authorize("193.206.157.5", "pc-mtd-mib01.mib.infn.it:8050", "193.206.157.99", "guess")
    with pytest.raises(PermissionError, match="host"):
        m.authorize("193.206.157.5", "evil.example:8050", "193.206.157.99", "s3cret")  # DNS rebinding
    with pytest.raises(PermissionError, match="address"):
        m.authorize("8.8.8.8", "pc-mtd-mib01:8050", "193.206.157.99", "s3cret")
