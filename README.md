# Lab5015Utils

Python 3 package to drive the Lab5015 equipment remotely (tested on AlmaLinux 9,
Python 3.12). One module per instrument, each with its class and its
command-line helper.

## Installation

```bash
cd ~/Programs
git clone https://github.com/Lab5015/Lab5015Utils.git
cd Lab5015Utils
pip3 install --user -e ".[thorlabs,test]"
```

The commands (`lab5015-*`) are installed in `~/.local/bin`, which must be in
the `PATH`. Serial instruments require the user to be in the `dialout` group:

```bash
sudo usermod -aG dialout $USER     # then log out and in again
```

Run the tests (no hardware needed):

```bash
python3 -m pytest
```

## Instruments

Every command prints its options with `--help`; `-v` shows the communication.

| Instrument | Module (`lab5015utils.`) | Class | Command |
|---|---|---|---|
| SMC chiller | `instruments.smc_chiller` | `SMChiller` (via server), `SMChillerDirect` | `lab5015-smc`, `lab5015-smc-server` |
| LAUDA chiller | `instruments.lauda_chiller` | `LAUDAChiller` (via server) | `lab5015-lauda`, `lab5015-lauda-server` |
| PiLas laser | `instruments.pilas` | `PiLas` | `lab5015-pilas` |
| Keithley 2450 | `instruments.keithley2450` | `Keithley2450` | `lab5015-keithley2450` |
| Keithley 2231A | `instruments.keithley2231a` | `Keithley2231A` | `lab5015-keithley2231a` |
| Keithley DMM6500 | `instruments.keithley_dmm6500` | `KeithleyDMM6500` | `lab5015-dmm6500` |
| Agilent E3633A | `instruments.agilent_e3633a` | `AgilentE3633A` | `lab5015-agilent` |
| R&S RTO6 | `instruments.rto6` | `RTO6` | `lab5015-rto6` |
| XY table (grbl) | `instruments.moving_table` | `GrblTable` (via server), `GrblTableDirect` | `lab5015-table`, `lab5015-table-server` |
| Thorlabs LTS300 | `instruments.thorlabs_lts300` | `LinearStage` | `lab5015-linear-stage` |
| Thorlabs HDR50 + UMC1 | `instruments.thorlabs_hdr50` | `RotatingStage` | `lab5015-rotating-stage` |
| Arduino rotating stage | `instruments.arduino_stage` | `ArduinoRotStage` | `lab5015-arduino-stage` |
| Box temperature (log of this machine's box) | `sensors.box_temp` | `read_box_temp()`, `read_box_values()` | `lab5015-box-temp` |
| Box logger (Arduino SHT or 5 x DHT22) | `sensors.box_logger` | `Arduino`, `PostgresWriter` | `lab5015-box-logger` |
| Arduino temperatures | `sensors.arduino_temp` | `read_arduino_temp()` | `lab5015-arduino-temp` |

The Arduino sketches (rotating stage, box sensors, PT1000 with MAX31865, ...) are in
`firmware/`, one folder per sketch: see `firmware/README.md`.

Control loops and procedures:

| What | Module | Command |
|---|---|---|
| Box temperature PD loop on the chiller (also started by the box page) | `control.box_temp_pid` | `lab5015-box-temp-pid --target 24` |
| Box monitor web page (plots, chiller buttons) | `control.box_monitor` | `lab5015-box-monitor` (port 8050) |
| SiPM power PD loop (Keithley 2231A) | `control.sipm_power_pid` | `lab5015-sipm-power-pid --target 0.435` |
| SiPM temperature PD loop (TEC on Keithley 2450) | `control.sipm_temp_pid` | `lab5015-sipm-temp-pid --target 22` |
| ALDO bias (Keithley 2450 or 2231A channel, then monitoring) | `control.bias` | `lab5015-aldo-bias --power 1 --target 46` |
| FEB-D / LED bias (Keithley 2231A channel or 2450) | `control.bias` | `lab5015-febd-bias`, `lab5015-led-bias` |
| Chiller alarms, SMC or LAUDA (Telegram) | `alarms.chiller_alarms` | `lab5015-chiller-alarms --chiller smc --log chiller_alarms.log` |
| Chillers Telegram bot (answers for all the configured chillers) | `alarms.telegram_bot` | `lab5015-telegram-bot` |

Examples:

```bash
lab5015-pilas --tune 50 --freq 50000 --power 1     # only the given settings are changed
lab5015-lauda --check-state --water-temp
lab5015-lauda --set-temp 19.2
lab5015-keithley2450 --set-V 1.5 --state 1
lab5015-table --go 10 20
lab5015-rotating-stage --angle 45
```

From Python:

```python
from lab5015utils.instruments.keithley2450 import Keithley2450

with Keithley2450() as k:
    k.set_V(1.5)
    k.set_state(1)
    t, current, voltage = k.meas_IV()
```

`lab5015-aldo-bias` does nothing if the supply is already in the requested
state (e.g. `--power 1` with the output already on): it can be re-run safely,
e.g. just to monitor the current. Powering on always starts from 0 V. Ctrl-C
stops the monitoring and leaves the output as it is. Connecting to the
Keithley 2450 never switches its output on. The old option to split the
voltage on two 2231A supplies (`--combine-ps`) has been removed.

The old `Lab5015_utils.py` still exists as a compatibility module re-exporting
the classes with their old names (`from Lab5015_utils import SMChiller`).

### Servers

The chillers and the XY table are reached through a ZMQ server that owns the
serial port, so several programs (scripts, PID loop, alarms, bot) can use the
instrument at the same time:

```bash
lab5015-smc-server   --device /dev/ttyS0   --port 5050
lab5015-lauda-server --device /dev/ttyS0   --port 5050
lab5015-table-server --device /dev/ttyUSB0 --port 5060   # homes the table at start-up
```

Clients raise an error after a timeout if the server does not answer, and the
server always answers (with `ERROR: ...` if the request failed).

`lab5015-chiller-alarms` (SMC or LAUDA) sends Telegram alarms when a running
chiller stops answering (a chiller that is off, or switched off at the mains, is
not an alarm, so the alarms can stay enabled), when the SMC pressure is out of range while running (chiller
switched off) and when the water stays more than 3 C from the set temperature
(warning after 10 minutes, chiller switched off after 15; the time restarts
while the water keeps getting closer to the set value). See `--help`.

### Lab services, boxes and moving a chiller

The lab setup is written in one file, [`deploy/lab.ini`](deploy/lab.ini):

* for each chiller: machine, serial device, TCP port, whether it is in use and
  whether its alarms run, set point limits for the box page;
* for each machine with a climatic box (`[box <machine>]`): the Arduino device,
  the sensor type (`sht` or `dht22x5`), the sensor names in the Grafana
  database and the chiller cooling the box;
* the machine of the Telegram bot and the lab network.

All the programs read it: chiller clients find the server by themselves
(`tcp://127.0.0.1:<port>` on the machine with the chiller, `tcp://<host>:<port>`
elsewhere), the bot says where each chiller is, the box PID and page know
which chiller cools the box.

`lab5015-deploy` sets up the services of the machine it runs on (systemd user
units): chiller server and alarms of the chillers connected there, box logger
and box monitor page if the machine has a box, Telegram bot if it runs there.
It stops the ones that now belong to another machine and prints the sudo
commands still needed (linger, firewall).

**Moving a chiller** (e.g. the LAUDA to pc-mtd-mib01, the SMC to pc-mtd-qaqc):

1. move the cables (and check the device name, e.g. with udev rules);
2. edit `deploy/lab.ini` (`host`, `device`, `port` of the chiller, `chiller`
   of the boxes), commit and push;
3. on **every** lab machine:
   ```bash
   cd ~/Programs/Lab5015Utils && git pull
   lab5015-deploy --dry-run     # check what will happen
   lab5015-deploy
   ```
4. run the sudo commands it prints, if any (only the first time on a machine).

A chiller not in use: `enabled = no`. Two chillers on the same machine need
different `device` and `port`. A machine-specific copy in
`~/.config/lab5015utils/lab.ini` (or `$LAB5015_SETUP`) takes precedence over
the repository file.

**Box logger** (`lab5015-box-logger`): reads the box Arduino every 5 s and
appends to `var/box.log` one line per reading in the DHT22Logger format,
`date time T1 RH1 [T2 RH2 ...]`. If `~/.config/lab5015utils/db.ini` exists
(PostgreSQL connection, readable only by the user, see the
`sensors.box_logger` docstring) it also writes the readings (T, RH, dew point)
in the Grafana database; the database is reached through an ssh tunnel opened
by hand (`ssh -L 12345:dbod-btlmilanomonitor.cern.ch:6610 mtd@lxplus.cern.ch`).
If the database is not reachable the readings still go to the log.
If the Arduino stops answering or its USB connection drops (e.g. a USB hub
reconnecting), the logger opens the device again by itself; the chiller servers
do the same. Use device names that do not change after a reconnection (udev
symlinks such as `/dev/LAUDA`, or `/dev/serial/by-id/...` as for the qaqc box):
`/dev/ttyACM0` may come back as `/dev/ttyACM1`.

**Box monitor** (`lab5015-box-monitor`, http://<machine>:8050): temperature,
humidity and dew point of the box sensors, water temperature and water set
point of the chiller, and the box temperature control. The set point on the
page is the temperature of the **box**: "Set" stores it
(`var/state/box_temp_target.json`) and starts the box PID (systemd user unit
`lab5015-box-temp-pid.service`, installed by `lab5015-deploy`), which switches
the chiller on and steers the water temperature; with the PID running, "Set"
only changes its set point (followed from the next step, every 30 s). "Stop"
stops the PID, which switches the chiller off. The PID keeps the water set
point within the chiller limits of `lab.ini` and never below the box dew point
+ 2 C; each step is logged in `var/chillers/box_pid.log` and the box set point
is drawn on the temperature plot. The page is visible from the lab network
(`lab_networks`); the buttons work on the machine itself
(http://localhost:8050) and from the lab network with `BOX_MONITOR_PASSWORD`,
and not while another program drives the chiller (a PID started by hand with
`lab5015-box-temp-pid --target 24`, the qaqc_jig GUI: chiller lock,
`control.chiller_lock`).

**Data written at run time** are in `var/` inside the repository (not in git),
the same on every machine:

```
var/box.log                      box readings
var/chillers/chiller_alarms.log  chiller readings of the alarms
var/chillers/<kind>_monitor.log  chiller readings of the box page
var/chillers/commands.log        chiller commands sent from the box page
var/chillers/box_pid.log         box PID steps (target, box temperature, water set point)
var/state/                       last chiller state, chiller lock, stage offsets
```

Useful commands:

```bash
systemctl --user status 'lab5015-*'
tail -f ~/Programs/Lab5015Utils/var/box.log
lab5015-box-temp -v
```

## Configuration

* Default addresses and device names: `lab5015utils/config.py` (every class and
  command also accepts the address as argument).
* Which supply/channel powers what: the constants at the top of
  `control/bias.py` (`ALDO_PS`, `FEBD_PS`, `LED_PS`, each `("2450", resource)` or
  `("2231A", resource, channel)`, plus the `*_I_LIMIT` used on a 2450),
  `control/sipm_power_pid.py` (`SIPM_PS`, `SIPM_CH`) and
  `control/sipm_temp_pid.py` (`TEC_PS`); `--port` / `--ch` override them.
* Run-time data (logs, last chiller state, chiller lock, HDR50 zero offset,
  Arduino stage angle): `var/` in the repository (`$LAB5015_VAR_DIR`).
  Secrets (Telegram token, database password) stay in `~/.config/lab5015utils/`.
* Telegram: token in `$TELEGRAM_TOKEN` or in `~/.config/lab5015utils/.env`
  (`TELEGRAM_TOKEN=...`); chats in `$TELEGRAM_CHAT_IDS` (comma separated),
  default the lab5015 alarm group. The bot answers only these chats.
* Box temperature: always the box of the machine, read from `var/box.log`
  (written by `lab5015-box-logger`); the temperature is the average of the
  sensors.
* The Arduino rotating stage has no encoder: before the first use declare the
  current angle with `lab5015-arduino-stage --set-angle <deg>`.

## From the old scripts

| Old | New |
|---|---|
| `driveChiller.py --check-state` | `lab5015-lauda --check-state` (or `lab5015-smc`) |
| `driveChiller.py --set-temp --target 19` | `lab5015-lauda --set-temp 19` |
| `drivePiLas.py --power=1 --tune=50 --freq=50000` | `lab5015-pilas --power 1 --tune 50 --freq 50000` |
| `pilasQuery.py` | `lab5015-pilas --console` |
| `driveKeithley2450.py --setV 1 --setState 1 --set4wire 0` | `lab5015-keithley2450 --set-V 1 --state 1 --4wire 0` |
| `driveKeithley2231A.py --setV 3 --setState 1` | `lab5015-keithley2231a --set-V 3 --state 1` |
| `driveKeithleyDMM6500.py` | `lab5015-dmm6500 --channels 0 9` (or `--channel 4`) |
| `driveAgilent.py --setV 5 --setState 1` | `lab5015-agilent --set-V 5 --range HIGH --state 1` |
| `driveRTO6.py` | `lab5015-rto6 --n-acq 4000` |
| `driveTable.py -x 10 -y 20` | `lab5015-table --go 10 20` |
| `setBoxTemp_PID.py --target 24` | `lab5015-box-temp-pid --target 24` |
| `setSipmPower_PID.py`, `setSipmTemp_PID.py` | `lab5015-sipm-power-pid`, `lab5015-sipm-temp-pid` |
| `setALDOBias.py` (both versions) | `lab5015-aldo-bias` (supply chosen by `ALDO_PS`) |
| `setFEBDBias.py`, `setLEDBias.py` | `lab5015-febd-bias`, `lab5015-led-bias` |
| `SMCServer.py`, `LAUDAServer.py`, `tableServer.py` | `lab5015-smc-server`, `lab5015-lauda-server`, `lab5015-table-server` |
| `SMCAlarms.py`, `SMCRunCommand.py` | `lab5015-chiller-alarms`, `lab5015-telegram-bot` |
| `read_arduinoTemp.py`, `testReadBoxTemp.py` | `lab5015-arduino-temp`, `lab5015-box-temp` |
| BoxTemperatureLogger / DHT22Logger `read_arduinoTemp.py` | `lab5015-box-logger` (service installed by `lab5015-deploy`) |
| `movableStage/moveToAngleArdino.py --angle 30` | `lab5015-arduino-stage --angle 30` |
| `ThorlabLinearStage/thorlab_translating.py` | `lab5015-linear-stage` |
| `ThorlabRotatingStage/thorlab_rotating.py` | `lab5015-rotating-stage` |

## Bind an instrument to a device name

Check instrument characteristics
```
dmesg | grep ttyUSB
udevadm info --name=/dev/ttyUSBx --attribute-walk
```
Create a file `/etc/udev/rules.d/99-usb-serial.rules` with something like this line in it:
```
SUBSYSTEM=="tty", ATTRS{idVendor}=="1234", ATTRS{idProduct}=="5678", SYMLINK+="your_device_name"
```
test the change:
```
sudo udevadm trigger
udevadm test -a -p  $(udevadm info -q path -n /dev/your_device_name)
```
