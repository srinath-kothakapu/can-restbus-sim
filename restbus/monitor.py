"""Bus monitor: logs every frame and measures the real cycle time of each message."""

from __future__ import annotations

import statistics
import threading
from dataclasses import dataclass

import can
import cantools


@dataclass
class CycleStats:
    name: str
    frame_id: int
    expected_ms: float
    count: int
    mean_ms: float
    min_ms: float
    max_ms: float
    jitter_ms: float  # standard deviation of the period
    gaps: int = 0     # periods longer than 3 cycles (ECU stopped on purpose, or a real dropout)

    @property
    def deviation_pct(self) -> float:
        return 100.0 * (self.mean_ms - self.expected_ms) / self.expected_ms


class BusMonitor(can.Listener):
    def __init__(self, db: cantools.database.Database):
        self.db = db
        self._lock = threading.Lock()
        self.timestamps: dict[int, list[float]] = {}
        self.log: list[can.Message] = []

    def on_message_received(self, frame: can.Message) -> None:
        with self._lock:
            self.timestamps.setdefault(frame.arbitration_id, []).append(frame.timestamp)
            self.log.append(frame)

    def stats(self) -> list[CycleStats]:
        out = []
        with self._lock:
            items = {k: list(v) for k, v in self.timestamps.items()}
        for msg in self.db.messages:
            ts = items.get(msg.frame_id, [])
            if len(ts) < 3 or not msg.cycle_time:
                continue
            all_periods = [(b - a) * 1000.0 for a, b in zip(ts, ts[1:])]
            periods = [p for p in all_periods if p <= 3 * msg.cycle_time]
            if len(periods) < 2:
                continue
            out.append(CycleStats(
                name=msg.name, frame_id=msg.frame_id, expected_ms=msg.cycle_time, count=len(ts),
                mean_ms=statistics.fmean(periods), min_ms=min(periods), max_ms=max(periods),
                jitter_ms=statistics.pstdev(periods), gaps=len(all_periods) - len(periods),
            ))
        return out

    def report_markdown(self, title: str = "Cycle time report") -> str:
        rows = [f"## {title}", "",
                "| Message | ID | Sender | Expected (ms) | Frames | Mean (ms) | Min (ms) | Max (ms) | Jitter σ (ms) | Deviation | Gaps > 3 cycles |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        for s in self.stats():
            sender = ",".join(self.db.get_message_by_frame_id(s.frame_id).senders)
            rows.append(f"| {s.name} | 0x{s.frame_id:03X} | {sender} | {s.expected_ms:.0f} | {s.count} | "
                        f"{s.mean_ms:.2f} | {s.min_ms:.2f} | {s.max_ms:.2f} | {s.jitter_ms:.2f} | {s.deviation_pct:+.2f} % | {s.gaps} |")
        rows += ["", "Periods longer than 3 cycle times are counted as gaps and left out of mean/min/max/jitter."]
        return "\n".join(rows) + "\n"
