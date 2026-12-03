"""Command line: run the restbus (and optionally the simulated DUT) with a scenario.

Examples
  python -m restbus.cli --interface virtual --with-dut --scenario scenarios/drive_cycle.json
  python -m restbus.cli --interface socketcan --channel vcan0 --duration 30
  python -m restbus.cli --interface pcan --channel PCAN_USBBUS1 --bitrate 500000   # real bus

A scenario is a JSON list of timed steps, for example
  {"t": 2.0, "set": {"ESP_WheelSpeed.VehicleSpeed": 50}}
  {"t": 5.0, "stop_ecu": "ESP"}
  {"t": 6.0, "start_ecu": "ESP"}
  {"t": 7.0, "fault": {"EMS_Engine": "crc"}}
  {"t": 8.0, "clear_faults": "EMS_Engine"}
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import can

from . import DEFAULT_DBC, BusMonitor, ClusterDut, RestbusSimulator, load_db


def open_bus(args) -> can.BusABC:
    kwargs = {"interface": args.interface, "channel": args.channel}
    if args.bitrate and args.interface not in {"virtual", "socketcan"}:
        kwargs["bitrate"] = args.bitrate
    return can.Bus(**kwargs)


def apply_step(step: dict, sim: RestbusSimulator) -> str:
    done = []
    for key, value in step.get("set", {}).items():
        message, signal = key.split(".")
        sim.set_signal(message, signal, value)
        done.append(f"{key} = {value}")
    if "stop_ecu" in step:
        sim.stop_ecu(step["stop_ecu"]); done.append(f"stop ECU {step['stop_ecu']}")
    if "start_ecu" in step:
        sim.start_ecu(step["start_ecu"]); done.append(f"start ECU {step['start_ecu']}")
    for message, fault in step.get("fault", {}).items():
        sim.inject_fault(message, fault); done.append(f"fault {fault} on {message}")
    if "clear_faults" in step:
        sim.clear_faults(step["clear_faults"]); done.append(f"clear faults on {step['clear_faults']}")
    return ", ".join(done)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="CAN restbus simulation from a DBC file")
    p.add_argument("--dbc", default=str(DEFAULT_DBC))
    p.add_argument("--dut", default="IC", help="DBC node that is the device under test (not simulated)")
    p.add_argument("--interface", default="virtual", help="python-can interface: virtual, socketcan, pcan, vector, ...")
    p.add_argument("--channel", default="vcan0")
    p.add_argument("--bitrate", type=int, default=500000)
    p.add_argument("--scenario", help="JSON file with timed steps")
    p.add_argument("--duration", type=float, default=None, help="seconds to run (default: scenario length + 1 s)")
    p.add_argument("--with-dut", action="store_true", help="also run the simulated instrument cluster")
    p.add_argument("--report", default="results/report.md")
    args = p.parse_args(argv)

    db = load_db(args.dbc)
    steps = json.loads(Path(args.scenario).read_text()) if args.scenario else []
    duration = args.duration or (max((s["t"] for s in steps), default=0) + 1.0) or 10.0

    sim_bus, mon_bus = open_bus(args), open_bus(args)
    dut_bus = open_bus(args) if args.with_dut else None
    monitor = BusMonitor(db)
    notifier = can.Notifier(mon_bus, [monitor])
    sim = RestbusSimulator(sim_bus, db, dut_node=args.dut)
    dut = ClusterDut(dut_bus, db, node=args.dut) if dut_bus else None

    print(f"Restbus: simulating {', '.join(sim.messages)} (DUT = {args.dut}) on {args.interface}:{args.channel}")
    timeline = []
    try:
        if dut:
            dut.start()
        sim.start()
        t0 = time.perf_counter()
        pending = sorted(steps, key=lambda s: s["t"])
        while (now := time.perf_counter() - t0) < duration:
            while pending and pending[0]["t"] <= now:
                step = pending.pop(0)
                text = apply_step(step, sim)
                time.sleep(0.4 if dut else 0)  # let the DUT react before reading its state
                line = f"t={step['t']:5.1f} s  {text}"
                if dut:
                    st = dut.status()
                    warns = [k for k, v in st.items() if k.startswith(("Warn", "Door")) and v]
                    line += f"  ->  DUT speed {st['DisplayedSpeed']:.1f} km/h, warnings: {', '.join(warns) or 'none'}"
                print(line)
                timeline.append(line)
            time.sleep(0.01)
    finally:
        sim.stop()
        if dut:
            dut.stop()
        notifier.stop()
        for b in (sim_bus, mon_bus, dut_bus):
            if b:
                b.shutdown()

    report = monitor.report_markdown(f"Cycle times on {args.interface}:{args.channel}, {duration:.0f} s run")
    if timeline:
        report += "\n## Scenario timeline\n\n```text\n" + "\n".join(timeline) + "\n```\n"
    print("\n" + report)
    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report).write_text(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
