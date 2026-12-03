"""A simulated instrument cluster (IC), used as the device under test.

In a real test bench the DUT is a physical ECU. This software stand-in lets the
restbus be tested without hardware. It behaves like a typical cluster:

* watches every message it receives and raises a timeout warning when a
  message is missing for more than 3 cycle times,
* checks alive counter and CRC of each frame and raises an E2E warning on error,
* shows the vehicle speed and a door-open warning,
* sends its own IC_Status message every 100 ms.
"""

from __future__ import annotations

import threading
import time

import can
import cantools

from . import e2e

TIMEOUT_FACTOR = 3
E2E_HOLD = 0.5  # seconds an E2E warning stays on after the last bad frame

WARN_FOR_NODE = {"EMS": "Warn_EMS_Timeout", "ESP": "Warn_ESP_Timeout", "BCM": "Warn_BCM_Timeout"}


class ClusterDut:
    def __init__(self, bus: can.BusABC, db: cantools.database.Database, node: str = "IC"):
        self.bus = bus
        self.db = db
        self.node = node
        self.out_msg = next(m for m in db.messages if node in m.senders)
        self.inputs = {m.frame_id: m for m in db.messages if node not in m.senders and m.cycle_time}
        self.last_rx: dict[int, float] = {}
        self.last_counter: dict[int, int] = {}
        self.signals: dict[str, float] = {}
        self.e2e_errors = 0
        self._last_e2e_error = -1e9
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._counter = 0
        self._start_time = time.perf_counter()
        self.notifier: can.Notifier | None = None

    # ----- receiving -------------------------------------------------------------
    def on_message_received(self, frame: can.Message) -> None:
        msg = self.inputs.get(frame.arbitration_id)
        if msg is None:
            return
        now = time.perf_counter()
        data = bytes(frame.data)
        counter_sig = next((s.name for s in msg.signals if s.name.endswith("AliveCounter")), None)
        with self._lock:
            ok = e2e.check_crc(msg.frame_id, data)
            decoded = msg.decode(data, decode_choices=False) if ok else None
            if decoded and counter_sig:
                ok = e2e.counter_ok(self.last_counter.get(msg.frame_id), int(decoded[counter_sig]))
                self.last_counter[msg.frame_id] = int(decoded[counter_sig])
            if not ok:
                self.e2e_errors += 1
                self._last_e2e_error = now
                return  # a bad frame is not used, exactly like a real ECU would do
            self.last_rx[msg.frame_id] = now
            self.signals.update(decoded)

    # ----- state -----------------------------------------------------------------
    def timed_out(self, node: str) -> bool:
        now = time.perf_counter()
        with self._lock:
            for msg in self.inputs.values():
                if node not in msg.senders:
                    continue
                limit = TIMEOUT_FACTOR * msg.cycle_time / 1000.0
                last = self.last_rx.get(msg.frame_id, self._start_time)
                if now - last > limit:
                    return True
        return False

    def status(self) -> dict:
        now = time.perf_counter()
        with self._lock:
            speed = self.signals.get("VehicleSpeed", 0.0)
            doors = any(self.signals.get(f"DoorOpen_{d}", 0) for d in ("FL", "FR", "RL", "RR"))
            ign_on = self.signals.get("IgnitionState", 0) >= 2
            e2e_warn = now - self._last_e2e_error < E2E_HOLD
        st = {name: self.timed_out(node) for node, name in WARN_FOR_NODE.items()}
        st.update(DisplayedSpeed=speed, Warn_E2E_Error=e2e_warn, DoorWarning=bool(doors and ign_on))
        return st

    # ----- sending own status ----------------------------------------------------
    def _send_status(self) -> None:
        st = self.status()
        values = {k: (int(v) if isinstance(v, bool) else v) for k, v in st.items()}
        values["IC_AliveCounter"] = self._counter
        self._counter = e2e.next_counter(self._counter)
        data = self.out_msg.encode(values, strict=True)
        self.bus.send(can.Message(arbitration_id=self.out_msg.frame_id, data=data, is_extended_id=False))

    def _run(self) -> None:
        period = self.out_msg.cycle_time / 1000.0
        due = time.perf_counter()
        while not self._stop.is_set():
            self._send_status()
            due += period
            self._stop.wait(max(0.0, due - time.perf_counter()))

    def start(self) -> None:
        self._start_time = time.perf_counter()
        self.notifier = can.Notifier(self.bus, [self.on_message_received])
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="dut", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self.notifier:
            self.notifier.stop()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
