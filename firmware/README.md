# Firmware Arduino del Lab5015

Sketch Arduino usati in laboratorio, raccolti il 2/12/2026 dalle macchine (pc-mtd-mib01,
anche dal backup del vecchio sistema, pc-mtd-qaqc, pcfatis). Ogni sketch sta in una cartella
con lo stesso nome del file `.ino`, come vuole l'IDE.

Compilazione: IDE Arduino (File → Apri) oppure

```bash
arduino-cli compile -b arduino:avr:uno firmware/<gruppo>/<sketch>
arduino-cli upload  -b arduino:avr:uno -p /dev/ttyACM0 firmware/<gruppo>/<sketch>
```

Schede e librerie sono quelle installate da `sw-install/9-arduino.sh` (Lab5015/sw-install,
`arduino-packages.txt`). Tutti compilano per Uno, Mega e Due, salvo dove indicato.

## Rotating stage (`rotating_stage/`)

| Sketch | Cosa | Origine |
|---|---|---|
| `goToAngle` | motore passo-passo del rotating stage, CNC shield asse Y (dir 3/6), passo massimo 90°; usato da `lab5015utils.instruments.arduino_stage` | Lab5015Utils (`movableStage/goToAngle.ino`) |
| `goToAngle_cncX` | stessa cosa sull'asse X della CNC shield (dir 2/5, pin 8 = enable), passo massimo 190° | pcfatis, `~/Desktop/MovableStage/goToAngle.ino` (30/5/2024) |
| `tests/testStepper`, `tests/sketch_stepper_motor`, `tests/sketch_angle_setting`, `tests/test`, `tests/test2` | prove di sviluppo del motore | pcfatis, `~/Desktop/MovableStage` (24/5/2024) |

## Temperatura e umidità dei box (`box_temperature/`)

| Sketch | Cosa | Origine |
|---|---|---|
| `box_dht22x5` | **box di pc-mtd-qaqc**: 5 DHT22 (pin 12, 5, 3, 4, 13); al comando `1` risponde `T1 RH1 … T5 RH5` (letto da `lab5015-box-logger`, sensore `dht22x5`) | pc-mtd-qaqc, sketchbook `DHTtester` (26/8/2024) |
| `box_dht22x5_v1` | versione precedente, pin diversi | pc-mtd-qaqc, `~/Downloads/DHTtester` (17/5/2024) |
| `box_dht22x6_mib01` | vecchio box di pc-mtd-mib01: 6 DHT22 (pin 2–7) | backup di mib01, `Desktop/Arduino/DHTtester` |
| `AM2302` | un solo DHT22/AM2302 (pin 4), di prova | backup di mib01, `Desktop/Arduino/AM2302` |
| `dht22test` | 5 DHT22 con la libreria `DHT22` di dvarrel (non installata: non compila così) | pc-mtd-qaqc, `~/Downloads/dht22test` (17/5/2024) |

Manca il firmware dell'Arduino con SHT del box attuale di pc-mtd-mib01 (sensore `sht`,
risponde `Temperature: T C` / `Humidity: RH`): non è stato trovato su nessuna macchina.

## PT1000 con MAX31865 (`pt1000_max31865/`)

| Sketch | Cosa | Origine |
|---|---|---|
| `max31865` | lettura di PT1000 con schede MAX31865 | backup di mib01, `Desktop/Arduino/max31865` |
| `max31865_4sensors` | variante con quattro MAX31865 attivi | backup di mib01, `Desktop/Arduino/max31865.ino` |
| `max31865_oneMeasurement_4wire`, `max31865_twoMeasurements`, `max31865_twoMeasurements_4wire`, `max31865_threeMeasurements`, `max31865_fiveMeasurements` | varianti per 1–5 sensori, a 2 o 4 fili | backup di mib01, `Desktop/Arduino` (`fiveMeasurements` anche su pc-mtd-qaqc) |

Il firmware dei test termici dei Detector Module (Arduino Due, pcfatis) sta nel suo
repository: `Lab5015/DMThermalTests`, `max31865/max31865.ino`.

## ADC (`adc_mcp3424/`)

| Sketch | Cosa | Origine |
|---|---|---|
| `MCP3424` | lettura dell'ADC MCP3424 (libreria `MCP342x`) | backup di mib01, `Desktop/Arduino/MCP3424` |

## Altrove

- Firmware della scheda QA/QC di Caltech (Teensy): repository `qaqc_jig`, `firmware/`.
