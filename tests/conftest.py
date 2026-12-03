import itertools
import time

import can
import pytest

from restbus import BusMonitor, ClusterDut, RestbusSimulator, load_db

_channels = itertools.count()


@pytest.fixture(scope="session")
def db():
    return load_db()


@pytest.fixture
def bench(db):
    """A complete virtual test bench: restbus + simulated DUT + bus monitor on one virtual CAN channel."""
    channel = f"test{next(_channels)}"
    buses = [can.Bus(interface="virtual", channel=channel) for _ in range(3)]
    sim = RestbusSimulator(buses[0], db)
    dut = ClusterDut(buses[1], db)
    monitor = BusMonitor(db)
    notifier = can.Notifier(buses[2], [monitor])
    dut.start()
    sim.start()
    time.sleep(0.3)  # let every message be seen a few times
    yield sim, dut, monitor
    sim.stop()
    dut.stop()
    notifier.stop()
    for b in buses:
        b.shutdown()


def wait_until(condition, timeout=1.0, step=0.01):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        if condition():
            return True
        time.sleep(step)
    return condition()
