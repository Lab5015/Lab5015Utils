"""Lab setup (lab.ini) and the deploy plan."""
import pytest

from lab5015utils import deploy, locations

INI = """
[smc]
host = pc-mtd-mib01.mib.infn.it
device = /dev/ttyS0
port = 5050
alarms = yes

[lauda]
host = pc-mtd-qaqc
device = /dev/LAUDA
port = 5051
alarms = no

[telegram_bot]
host = pc-mtd-mib01

[network]
clients = pc-mtd-mib01, pc-mtd-qaqc
"""


@pytest.fixture
def ini(tmp_path):
    path = tmp_path / "lab.ini"
    path.write_text(INI)
    return path


def test_addresses_depend_on_the_machine(ini):
    mib = locations.Locations(ini, here="pc-mtd-mib01")
    assert mib.address("smc") == "tcp://127.0.0.1:5050"
    assert mib.address("lauda") == "tcp://pc-mtd-qaqc:5051"
    assert mib.machine("smc") == "pc-mtd-mib01"
    qaqc = locations.Locations(ini, here="pc-mtd-qaqc")
    assert qaqc.address("smc") == "tcp://pc-mtd-mib01.mib.infn.it:5050"
    assert qaqc.address("lauda") == "tcp://127.0.0.1:5051"


def test_file_lookup(ini, tmp_path, monkeypatch):
    monkeypatch.setenv("LAB5015_SETUP", str(ini))
    assert locations.locations_file() == ini
    monkeypatch.delenv("LAB5015_SETUP")
    assert locations.locations_file() == locations.REPO_FILE  # no local copy in the test config dir
    local = tmp_path / "config" / "lab.ini"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text(INI)
    assert locations.locations_file() == local


def test_plan_per_machine(ini, monkeypatch):
    monkeypatch.setattr(deploy.socket, "gethostbyname", lambda h: {"pc-mtd-qaqc": "1.2.3.4"}.get(h, "5.6.7.8"))
    mib = locations.Locations(ini, here="pc-mtd-mib01")
    wanted, served = deploy.plan(mib)
    assert wanted == ["lab5015-chiller-server@smc.service", "lab5015-chiller-alarms@smc.service",
                      "lab5015-telegram-bot.service"]
    cmds = deploy.firewall_commands(mib, served)
    assert "source address=1.2.3.4 port port=5050" in cmds[0] and cmds[-1] == "sudo firewall-cmd --reload"
    qaqc_wanted, _ = deploy.plan(locations.Locations(ini, here="pc-mtd-qaqc"))
    assert qaqc_wanted == ["lab5015-chiller-server@lauda.service"]  # alarms = no
    assert deploy.plan(locations.Locations(ini, here="other"))[0] == []


def test_disabled_chiller_and_conflicts(tmp_path):
    path = tmp_path / "c.ini"
    path.write_text(INI.replace("port = 5051", "port = 5051\nenabled = no"))
    loc = locations.Locations(path, here="pc-mtd-qaqc")
    assert [c["kind"] for c in loc.chillers()] == ["smc"]
    assert deploy.plan(loc)[0] == []
    path.write_text(INI.replace("host = pc-mtd-qaqc", "host = pc-mtd-mib01").replace("port = 5051", "port = 5050"))
    with pytest.raises(ValueError, match="same port"):
        deploy.plan(locations.Locations(path, here="pc-mtd-mib01"))


def test_repo_file_is_valid():
    loc = locations.Locations(locations.REPO_FILE, here="pc-mtd-mib01")
    loc.check()
    assert loc.box()["sensor"] == "sht"
    assert locations.Locations(locations.REPO_FILE, here="pc-mtd-qaqc").box()["sensor"] == "dht22x5"
    assert {c["kind"] for c in loc.chillers(enabled_only=False)} == {"smc", "lauda"}


BOX = """
[box pc-mtd-qaqc]
device = /dev/ttyACM0
sensor = dht22x5
db_sensors = A, B
chiller = lauda

[network]
clients = pc-mtd-mib01
lab_networks = 193.206.156.0/23
monitor_port = 8050
"""


def test_box_section_and_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy.socket, "gethostbyname", lambda h: "5.6.7.8")
    path = tmp_path / "lab.ini"
    path.write_text(INI.replace("[network]\nclients = pc-mtd-mib01, pc-mtd-qaqc\n", "") + BOX)
    qaqc = locations.Locations(path, here="pc-mtd-qaqc")
    assert qaqc.box() == {"host": "pc-mtd-qaqc", "device": "/dev/ttyACM0", "sensor": "dht22x5",
                          "db_sensors": ["A", "B"], "chiller": "lauda"}
    assert locations.Locations(path, here="pc-mtd-mib01").box() is None
    wanted, served = deploy.plan(qaqc)
    assert "lab5015-box-logger.service" in wanted and "lab5015-box-monitor.service" in wanted
    cmds = deploy.firewall_commands(qaqc, served)
    assert any("source address=193.206.156.0/23 port port=8050" in c for c in cmds)
    path.write_text(BOX.replace("sensor = dht22x5", "sensor = dht11"))
    with pytest.raises(ValueError, match="sensor"):
        locations.Locations(path, here="pc-mtd-qaqc").box()
