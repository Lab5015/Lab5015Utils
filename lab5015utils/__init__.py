"""Lab5015Utils: remote control of the Lab5015 equipment.

One module per instrument, each with its class and its command-line helper:

    lab5015utils.instruments.smc_chiller      SMC chiller (ZMQ client, direct Modbus, server)
    lab5015utils.instruments.lauda_chiller    LAUDA chiller (ZMQ client, server)
    lab5015utils.instruments.pilas            PiLas laser
    lab5015utils.instruments.keithley2450     Keithley 2450 SourceMeter
    lab5015utils.instruments.keithley2231a    Keithley 2231A power supply
    lab5015utils.instruments.keithley_dmm6500 Keithley DMM6500 multimeter
    lab5015utils.instruments.agilent_e3633a   Agilent E3633A power supply
    lab5015utils.instruments.rto6             R&S RTO6 oscilloscope
    lab5015utils.instruments.moving_table     grbl XY moving table (ZMQ client, direct, server)
    lab5015utils.instruments.thorlabs_lts300  Thorlabs LTS300 linear stage
    lab5015utils.instruments.thorlabs_hdr50   Thorlabs HDR50 rotation stage (UMC1 controller)
    lab5015utils.instruments.arduino_stage    Arduino-driven rotating stage

Submodules are not imported here, so that using one instrument does not
require the libraries of all the others.
"""

__version__ = "2.0.0"
