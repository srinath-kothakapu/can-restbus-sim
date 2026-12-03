"""CAN restbus simulation driven by a DBC file."""

from pathlib import Path

import cantools

from .dut import ClusterDut
from .monitor import BusMonitor
from .simulator import RestbusSimulator

DEFAULT_DBC = Path(__file__).resolve().parent.parent / "dbc" / "vehicle.dbc"


def load_db(path: str | Path = DEFAULT_DBC) -> cantools.database.Database:
    return cantools.database.load_file(str(path))


__all__ = ["RestbusSimulator", "ClusterDut", "BusMonitor", "load_db", "DEFAULT_DBC"]
