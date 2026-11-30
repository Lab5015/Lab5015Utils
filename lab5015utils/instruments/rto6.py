"""Rohde & Schwarz RTO6 oscilloscope (LAN, VXI-11).

Command line: ``lab5015-rto6 --help``, e.g.::

    lab5015-rto6 --n-acq 4000        # acquire 4000 waveforms and export the history
"""
import logging

from .. import _cli, config
from .._visa import VisaInstrument

log = logging.getLogger(__name__)

DEFAULT_EXPORT_PATH = r"C:\Users\Public\Documents\Rohde-Schwarz\RTx\RefWaveforms\DataExpWfm.bin"


class RTO6(VisaInstrument):
    """RTO6 oscilloscope.

    The default timeout is long because ``*OPC?`` waits for a whole
    acquisition / history replay to complete.
    """

    def __init__(self, portname=config.RTO6, timeout_ms=300_000, **kwargs):
        super().__init__(portname, timeout_ms=timeout_ms, **kwargs)
        log.info("connected to %s", self.idn())

    def acquire_history(self, n_acq=4000, export_path=DEFAULT_EXPORT_PATH, channel=1, waveform=1):
        """Acquire ``n_acq`` waveforms, then replay the history exporting every
        waveform (with timestamps) to ``export_path`` on the scope disk."""
        wav = f"CHANnel{channel}:WAV{waveform}:HISTory"
        self.write("SYSTem:DISPlay:UPDate OFF")
        self.write("REFCurve1:CLEar")
        self.write(f"ACQuire:COUNt {int(n_acq)}")
        self.query("SINGle; *OPC?")  # returns when the acquisition is complete
        self.write(f'EXPort:WAVeform:NAME "{export_path}"')
        self.write(f"{wav}:STATe ON")
        self.write("EXPort:WAVeform:DLOGging ON")
        self.write("EXPort:WAVeform:TIMestamps ON")
        self.write(f"{wav}:STARt {-(int(n_acq) - 1)}")
        self.write(f"{wav}:STOP 0")
        self.write(f"{wav}:REPLay OFF")
        return self.query(f"{wav}:PLAY; *OPC?")  # returns when the export is complete


@_cli.main_wrapper
def main(argv=None):
    p = _cli.parser("Acquire and export a waveform history with the RTO6")
    p.add_argument("--port", default=config.RTO6, help="VISA resource (default %(default)s)")
    p.add_argument("--n-acq", type=int, default=4000, help="number of acquisitions (default %(default)s)")
    p.add_argument("--export-path", default=DEFAULT_EXPORT_PATH, help="export file on the scope")
    p.add_argument("--channel", type=int, default=1)
    p.add_argument("--idn", action="store_true", help="only print the identification string")
    args = p.parse_args(argv)
    _cli.setup_logging(args.verbose)

    with RTO6(args.port) as scope:
        if args.idn:
            print(scope.idn())
            return 0
        print("acquiring...")
        scope.acquire_history(args.n_acq, args.export_path, args.channel)
        print("done:", args.export_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
