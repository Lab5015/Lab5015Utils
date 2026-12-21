# CLAUDE.md – Lab5015Utils

Cose da sapere per lavorare su questo pacchetto. L'uso (comandi, servizi, `lab.ini`,
`var/`) è spiegato nel `README.md`: qui solo il necessario per non sbagliare.
Aggiornarlo quando si aggiungono cose.

## Cos'è
- Pacchetto Python 3 `lab5015utils` per gli strumenti del Lab5015 (Milano-Bicocca, MTD/BTL):
  un modulo + un comando `lab5015-*` per strumento (elenco in `pyproject.toml`,
  `[project.scripts]`).
- `instruments/` strumenti (chiller SMC e LAUDA, Keithley 2450/2231A/DMM6500, Agilent,
  PiLas, RTO6, tavola XY grbl, stage Thorlabs e Arduino); `sensors/` box e Arduino;
  `control/` anelli PID, bias, pagina del box; `alarms/` allarmi chiller e bot Telegram;
  `deploy.py` + `deploy/` servizi systemd; `firmware/` sketch Arduino (vedi il suo README).
- `Lab5015_utils.py` e `SerialClient.py` alla radice: moduli di compatibilità per i vecchi
  script (nomi vecchi delle classi). Non toglierli.
- Installato in modalità editable su ogni macchina: `pip3 install --user -e ".[thorlabs,test]"`
  (lo fa `sw-install/7-python-packages.sh`); comandi in `~/.local/bin`. Python 3.12
  (`python3` per gli utenti; sotto sudo `python3` è 3.9: usare `python3.12`).

## Repository e lavoro
- GitHub `Lab5015/Lab5015Utils`, remote `git@github-lab5015utils:...` (alias ssh con deploy
  key in scrittura, `~/.ssh/config`). Niente `gh`.
- Branch `main` (il refactor Python 3, dal 1/12/2026). La versione vecchia è nel branch
  `legacy` e nel tag `pre-py3-refactor`. `py3-refactor` remoto da cancellare più avanti.
- Flusso: modifiche e commit su pc-mtd-mib01, `git push`, poi `git pull` sulle altre
  macchine. Su pc-mtd-tray, mib03, pc-maxicc-daq ci possono essere cloni del vecchio main:
  non fare `git pull` alla cieca.
- Commit **senza** righe di attribuzione a Claude (niente `Co-Authored-By`).
- Test senza hardware: `python3 -m pytest -q` (tutti devono passare; ~120 test).
- Non cambiare la configurazione globale di git, non toccare il PATH in `~/.bashrc` senza
  richiesta.

## Regole con gli strumenti
- Nelle prove mandare **solo query** (lettura), mai comandi che cambiano lo stato
  (uscite, tensioni, accensione chiller, movimenti) se l'utente non lo chiede.
- Accendere un alimentatore non manda mai `OUTP ON` implicitamente; rilanciare uno script di
  bias con l'alimentatore già nello stato richiesto non deve fare niente.
- Porte seriali: `PortLock` in `_visa.py` (flock su `var/locks/<device>.lock`) serializza
  gli scambi tra processi; il Keithley 2231A riseleziona il canale (`INST:SEL`) prima di
  ogni operazione.
- Chiller: un solo programma alla volta li comanda (`control/chiller_lock.py`, file in
  `var/state/`): PID del box, GUI di qaqc_jig. Chiller e tavola XY si raggiungono tramite
  server ZMQ (`lab5015-*-server`) che possiede la porta seriale.
- Non stampare mai il token Telegram né la password del database
  (`~/.config/lab5015utils/.env`, `db.ini`).

## Configurazione del laboratorio
- `deploy/lab.ini`: dove sta ogni chiller (host, device, porta, limiti di set point),
  box di ogni macchina (Arduino, sensore, chiller che la raffredda), host del bot, rete
  del laboratorio. Una copia in `~/.config/lab5015utils/lab.ini` o `$LAB5015_SETUP` ha
  la precedenza.
- `lab5015-deploy` (dopo un `git pull` che cambia `lab.ini` o i file in
  `deploy/systemd/`): copia le unit utente, abilita e **riavvia** i servizi di questa
  macchina, ferma quelli che ora stanno altrove. Provare prima con `--dry-run`.
  `lab5015-box-temp-pid.service` viene solo copiato (lo avvia la pagina del box).
- Dati a run time in `var/` dentro il repository (non in git; `$LAB5015_VAR_DIR`).

## Stato delle macchine (11/12/2026)
- pc-mtd-mib01: chiller SMC (`/dev/ttyS0`), box con Arduino SHT (`/dev/arduino`), bot
  Telegram. Servizi: chiller-server@smc, chiller-alarms@smc, box-logger, box-monitor,
  telegram-bot.
- pc-mtd-qaqc: chiller LAUDA (`/dev/LAUDA`), box con 5 DHT22 (`/dev/ttyACM0`). Servizi:
  chiller-server@lauda, chiller-alarms@lauda, box-logger, box-monitor. Usato anche da
  `~/DAQ/qaqc_jig` (prende il chiller lock).
- pcfatis: nessun servizio e nessun chiller; `~/DAQ/DMThermalTests` usa
  `lab5015utils.instruments.keithley2231a` (Keithley 2231A su `/dev/keithley2231A`).
- Non ancora provati sull'hardware: la maggior parte degli strumenti tranne chiller e box;
  tempi dell'Agilent E3633A da verificare.

## Box monitor e PID del box
- `control/box_monitor.py` (server HTTP, porta 8050) + `control/box_monitor.html` (uPlot da
  jsdelivr). L'HTML è riletto a ogni richiesta: cambiare l'HTML non richiede riavvii;
  cambiare il Python richiede `systemctl --user restart lab5015-box-monitor`.
- Il set point sulla pagina è la temperatura **del box**: "Set" scrive
  `var/state/box_temp_target.json` e avvia `lab5015-box-temp-pid.service`
  (`lab5015-box-temp-pid --from-page`); "Stop" ferma la unit (SIGTERM → chiller spento).
  Il PID (`control/box_temp_pid.py`) rilegge il target a ogni passo (30 s) e tiene l'acqua
  entro i limiti di `lab.ini`, entro target ± 8 °C e mai sotto il punto di rugiada + 2 °C.
- Pulsanti: in locale sempre; da remoto solo con `BOX_MONITOR_PASSWORD`; disabilitati se il
  chiller lock è di un altro programma.
- Grafici: assi y fissi (T 5–40 °C, RH 10–90 %), zoom gestito dalla pagina (resta tra un
  ricaricamento e l'altro, ogni 30 s), legenda a larghezza fissa con un tratto di linea nello stile della serie, asse dei tempi con ora e
  data su due righe quando l'intervallo copre più giorni.
- Provare la pagina senza browser: copia statica con i dati di `/data?hours=24` incorporati
  e `firefox --headless --screenshot`; lo screenshot non aspetta `setTimeout` né `fetch`
  (uPlot si inizializza in un microtask), quindi i test nella pagina vanno fatti con
  `await Promise.resolve()`, oppure servendo la pagina con un piccolo proxy e facendo
  riportare i risultati con `fetch("/log?...")`.

## Trappole
- 11/12/2026 su qaqc l'hub USB (1-3) si è disconnesso e riconnesso: l'Arduino del box è
  tornato come `/dev/ttyACM1` e logger e server LAUDA erano rimasti con la porta morta.
  Ora riaprono il device da soli; in `lab.ini` usare nomi stabili (`/dev/serial/by-id/...`
  o symlink udev), mai `/dev/ttyACM*` / `/dev/ttyUSB*`.
- 21/12/2026 di nuovo su qaqc (hub 1-3 resettato inserendo uno stage Thorlabs): il server
  LAUDA non si era ripreso perché su un device sparito `reset_input_buffer()` solleva
  `termios.error`, che **non** è un `OSError`. Per gli errori di una porta seriale usare
  `errors.SERIAL_ERRORS` (`OSError` + `termios.error`), non solo `OSError`.
- pylablib (stage Thorlabs) con un percorso che non è `/dev/ttyUSBn` (es. by-id) sceglie il
  backend `ft232`, che richiede libftdi (non installata): passare `("serial", (device, 115200))`.
- `pkill -f` / `pgrep -f` trovano anche la shell che li lancia: usare i PID.
- `systemctl --user` funziona anche da dentro i servizi utente (lo usa `PidService`).
- Per l'installazione delle macchine (ROOT, Python, sito, Arduino) vedere
  `~/Programs/sw-install/CLAUDE.md`.
