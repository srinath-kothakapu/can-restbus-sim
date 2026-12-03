"""Restbus simulation: send the cyclic messages of every ECU except the DUT.

The simulator reads the DBC, picks every message whose sender is not the device
under test, and sends it at the cycle time given in the DBC (GenMsgCycleTime).
Alive counters and CRCs are updated on every frame, the same way a real ECU
would do it, so the DUT sees a complete and valid bus.

All messages are sent from one scheduler thread that sleeps until the next
deadline. Deadlines are fixed in advance (start + n * cycle), so a late frame
does not push every later frame back.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import can
import cantools

from . import e2e


@dataclass
class SimMessage:
    msg: cantools.database.Message
    period: float
    values: dict
    counter_signal: str | None = None
    crc_signal: str | None = None
    counter: int = 0
    next_due: float = 0.0
    enabled: bool = True
    faults: set = field(default_factory=set)
    sent: int = 0


class RestbusSimulator:
    def __init__(self, bus: can.BusABC, db: cantools.database.Database, dut_node: str = "IC"):
        self.bus = bus
        self.db = db
        self.dut_node = dut_node
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.messages: dict[str, SimMessage] = {}
        for msg in db.messages:
            if dut_node in msg.senders or not msg.cycle_time:
                continue
            values = {s.name: self._default(s) for s in msg.signals}
            counter = next((s.name for s in msg.signals if s.name.endswith("AliveCounter")), None)
            crc = next((s.name for s in msg.signals if s.name.endswith("_CRC")), None)
            self.messages[msg.name] = SimMessage(msg, msg.cycle_time / 1000.0, values, counter, crc)

    @staticmethod
    def _default(signal) -> float:
        # Start from the physical minimum, or 0 if 0 is inside the range.
        low = signal.minimum if signal.minimum is not None else 0
        high = signal.maximum if signal.maximum is not None else 0
        return 0 if low <= 0 <= high else low

    # ----- control while running -------------------------------------------------
    def set_signal(self, message: str, signal: str, value: float) -> None:
        with self._lock:
            self.messages[message].values[signal] = value

    def set_signals(self, message: str, **values: float) -> None:
        with self._lock:
            self.messages[message].values.update(values)

    def ecu_messages(self, node: str) -> list[SimMessage]:
        return [m for m in self.messages.values() if node in m.msg.senders]

    def stop_ecu(self, node: str) -> None:
        """Simulate an ECU dropping off the bus (e.g. unplugged or failed)."""
        with self._lock:
            for m in self.ecu_messages(node):
                m.enabled = False

    def start_ecu(self, node: str) -> None:
        with self._lock:
            now = time.perf_counter()
            for m in self.ecu_messages(node):
                m.enabled = True
                m.next_due = now

    def inject_fault(self, message: str, fault: str) -> None:
        """fault: 'crc' (wrong CRC) or 'counter_freeze' (counter stops counting)."""
        if fault not in {"crc", "counter_freeze"}:
            raise ValueError(f"unknown fault {fault!r}")
        with self._lock:
            self.messages[message].faults.add(fault)

    def clear_faults(self, message: str | None = None) -> None:
        with self._lock:
            targets = [self.messages[message]] if message else self.messages.values()
            for m in targets:
                m.faults.clear()

    # ----- frame building --------------------------------------------------------
    def build_frame(self, sm: SimMessage) -> can.Message:
        values = dict(sm.values)
        if sm.counter_signal:
            values[sm.counter_signal] = sm.counter
        if sm.crc_signal:
            values[sm.crc_signal] = 0
        data = bytearray(sm.msg.encode(values, strict=True))
        if sm.crc_signal:
            e2e.apply_crc(sm.msg.frame_id, data)
            if "crc" in sm.faults:
                data[e2e.CRC_BYTE] ^= 0xFF
        if sm.counter_signal and "counter_freeze" not in sm.faults:
            sm.counter = e2e.next_counter(sm.counter)
        return can.Message(arbitration_id=sm.msg.frame_id, data=bytes(data), is_extended_id=False)

    # ----- scheduler -------------------------------------------------------------
    def start(self) -> None:
        if self._thread:
            return
        now = time.perf_counter()
        for m in self.messages.values():
            m.next_due = now
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="restbus", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            now = time.perf_counter()
            with self._lock:
                due = [m for m in self.messages.values() if m.enabled and m.next_due <= now]
                frames = []
                for m in due:
                    frames.append(self.build_frame(m))
                    m.sent += 1
                    m.next_due += m.period
                    if m.next_due < now:  # fell far behind: re-anchor instead of bursting
                        m.next_due = now + m.period
                active = [m.next_due for m in self.messages.values() if m.enabled]
            for frame in frames:
                self.bus.send(frame)
            wait = (min(active) - time.perf_counter()) if active else 0.01
            if wait > 0:
                self._stop.wait(wait)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
