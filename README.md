# CAN Restbus Simulation (python-can + DBC)

When you test a single ECU on a bench, it is usually alone. In the car it would be surrounded by other ECUs
that send their messages every few milliseconds. On the bench those messages are missing, so the ECU sees an
empty bus, sets timeout errors and often refuses to work normally.

A restbus simulation fixes this. It plays the part of all the missing ECUs ("the rest of the bus") and sends
their messages with the right timing, alive counters and checksums, so the ECU under test behaves as if it
were in the car. This is a typical job for Vector CANoe on a component test bench. I wanted to understand
how it works underneath, so I built one myself with **python-can**, **cantools** and a **DBC file**.

## The network

The DBC file (`dbc/vehicle.dbc`) describes a small vehicle network. The instrument cluster (IC) is the
device under test (DUT). The other three ECUs are simulated:

| Message | ID | Sent by | Cycle | What is inside |
|---|---|---|---|---|
| EMS_Engine | 0x100 | EMS (engine) | 10 ms | engine speed, coolant temperature, throttle, alive counter, CRC |
| ESP_WheelSpeed | 0x1A0 | ESP (brakes) | 20 ms | vehicle speed, brake pedal, alive counter, CRC |
| BCM_Status | 0x2F0 | BCM (body controller) | 100 ms | ignition, 4 door contacts, low beam, alive counter, CRC |
| IC_Status | 0x3C0 | **IC (DUT)** | 100 ms | displayed speed, timeout / checksum / door warnings |

The simulator takes the senders and the cycle times (`GenMsgCycleTime`) straight from the DBC. If you give it
a different DBC and name a different DUT, it simulates that network instead, without code changes.

```text
   +------------------------------ CAN bus (500 kbit/s) ------------------------------+
   |                     |                      |                     |               |
+--v--------------+  +---v-------------+  +-----v-----------+  +------v--------+      |
| EMS  every 10ms |  | ESP  every 20ms |  | BCM  every 100ms|  | IC (DUT)      |      |
| simulated       |  | simulated       |  | simulated       |  | real ECU or   |      |
+-----------------+  +-----------------+  +-----------------+  | ClusterDut    |      |
         \______________ RestbusSimulator ______________/      +---------------+      |
                                                                BusMonitor <----------+
                                                                (log + cycle times)
```

## What it can do

- **Send everything from the DBC**: messages, signal scaling and cycle times all come from the file.
- **Keep the timing steady**: one scheduler thread works with fixed deadlines (start + n × cycle), so one
  late frame does not push all the following frames back.
- **Protect every message like a real ECU**: a 4-bit alive counter and a CRC-8 (SAE J1850) over the CAN ID and
  data bytes 0–6, updated on every frame.
- **Change things while it runs**: set any signal, switch an ECU off and back on to test timeout handling, or
  inject faults such as a wrong CRC or a counter that stops counting.
- **Run scenarios**: a JSON file with timed steps, for example a short drive cycle
  (`scenarios/drive_cycle.json`).
- **Test without hardware**: `restbus/dut.py` is a simulated instrument cluster. It raises a timeout warning
  after 3 missed cycles, checks counter and CRC, ignores bad frames and sends its own status message.
- **Measure the bus**: the monitor logs every frame and reports mean, min and max cycle time and jitter for
  each message.
- **Work with any python-can interface**: the built-in `virtual` bus, Linux `socketcan` (vcan0 or a real
  adapter), PEAK `pcan`, Vector `vector` and others.

## How to run it

```bash
pip install -r requirements.txt

# On python-can's virtual bus: no hardware needed, works on Windows too
python -m restbus.cli --interface virtual --with-dut --scenario scenarios/drive_cycle.json

# On a Linux virtual CAN interface, and watch the traffic with candump in a second terminal
./scripts/setup_vcan.sh            # creates vcan0 (needs sudo)
python -m restbus.cli --interface socketcan --channel vcan0 --with-dut --scenario scenarios/drive_cycle.json
candump -td vcan0                  # from can-utils

# On a real bus with a real ECU as the DUT
python -m restbus.cli --interface socketcan --channel can0 --duration 60
```

## Results from a 19-second drive cycle

I ran the drive-cycle scenario on the virtual bus (Python 3.13, python-can 4.6, x86-64 Linux):

```bash
python -m restbus.cli --interface virtual --with-dut --scenario scenarios/drive_cycle.json --duration 19
```

Full output: [`results/drive_cycle_virtual.md`](results/drive_cycle_virtual.md)

| Message | Expected | Frames | Mean | Min | Max | Jitter σ | Gaps |
|---|---|---|---|---|---|---|---|
| EMS_Engine | 10 ms | 1901 | 10.00 ms | 6.63 ms | 13.39 ms | 0.21 ms | 0 |
| ESP_WheelSpeed | 20 ms | 851 | 19.99 ms | 12.43 ms | 22.41 ms | 0.33 ms | 1 (ESP switched off on purpose from 6 to 8 s) |
| BCM_Status | 100 ms | 191 | 100.00 ms | 97.59 ms | 102.29 ms | 0.36 ms | 0 |
| IC_Status (DUT) | 100 ms | 191 | 100.00 ms | 98.02 ms | 102.03 ms | 0.27 ms | 0 |

And this is how the simulated cluster reacted:

| Time | What happened | How the DUT reacted |
|---|---|---|
| 0.5 s | ignition on, engine idling | no warnings |
| 4.0 s | speed set to 87.5 km/h | shows 87.5 km/h |
| 6.0 s | ESP switched off | `Warn_ESP_Timeout` |
| 8.0 s | ESP back on | warning cleared |
| 10.0 s | wrong CRC on EMS_Engine | `Warn_E2E_Error` and `Warn_EMS_Timeout`, because bad frames are thrown away |
| 14.0 s | front-left door opened with ignition on | `DoorWarning` |

Keep in mind these numbers come from the virtual bus on a normal PC. They show how steady the scheduler is,
not real bus timing. For 10 ms cycles Python on a desktop OS is fine. For 1 ms cycles or hard real-time you
need a dedicated tool such as CANoe, a HIL system or a microcontroller.

## Tests

```bash
pytest
```

There are 23 tests, and GitHub Actions runs them on every push. They check that:

- the DBC loads, every message has a cycle time, and the DUT is never simulated
- the CRC-8 gives the standard check value (0x4B for "123456789"), catches every single-bit error and
  depends on the CAN ID
- the alive counter steps by 1, wraps from 15 to 0, and a frozen counter is rejected
- a signal survives encode → decode through the DBC
- over 2 seconds, every message's mean cycle time stays within 5 % of the DBC value
- a signal change shows up at the DUT
- switching off any ECU raises its timeout warning after 3 missed cycles (not earlier) and clears it when the
  ECU comes back
- a wrong CRC or a frozen counter raises the checksum warning, and bad frames are not used
- the door warning only appears with the ignition on
- the DUT sends its own status message on time

## Project layout

```text
dbc/vehicle.dbc          network description (messages, signals, cycle times)
restbus/simulator.py     RestbusSimulator: cyclic sending, counters, CRC, faults, ECU on/off
restbus/dut.py           ClusterDut: simulated instrument cluster used as DUT
restbus/monitor.py       BusMonitor: frame log and cycle-time statistics
restbus/e2e.py           alive counter and CRC-8 SAE J1850
restbus/cli.py           command line and JSON scenarios
scenarios/               test scenarios
tests/                   pytest suite (virtual bus)
scripts/setup_vcan.sh    creates the vcan0 interface on Linux
```

## What I want to do next

Swap the simulated cluster for real hardware: an STM32 with its bxCAN peripheral and an SN65HVD230 transceiver
as the DUT, connected to the PC through a USB-CAN adapter, and run the same scenario and tests on a real
500 kbit/s bus.

Srinath Reddy Kothakapu, M.Sc. Sensor Systems Technology, Hochschule Karlsruhe
