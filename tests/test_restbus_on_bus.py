"""Tests on a virtual CAN bus: restbus + simulated instrument cluster (DUT)."""

import time

import pytest

from conftest import wait_until


def test_dut_sees_complete_bus_without_warnings(bench):
    sim, dut, _ = bench
    st = dut.status()
    assert not st["Warn_EMS_Timeout"]
    assert not st["Warn_ESP_Timeout"]
    assert not st["Warn_BCM_Timeout"]
    assert not st["Warn_E2E_Error"]
    assert dut.e2e_errors == 0


def test_cycle_times_match_dbc(bench, db):
    sim, dut, monitor = bench
    time.sleep(2.0)
    stats = {s.name: s for s in monitor.stats()}
    for name in ("EMS_Engine", "ESP_WheelSpeed", "BCM_Status"):
        s = stats[name]
        # Mean period within 5 % of the DBC cycle time. Loose on purpose: CI machines are shared.
        assert abs(s.deviation_pct) < 5, f"{name}: mean {s.mean_ms:.2f} ms vs {s.expected_ms} ms"
        assert s.gaps == 0


def test_signal_change_reaches_dut(bench):
    sim, dut, _ = bench
    sim.set_signal("ESP_WheelSpeed", "VehicleSpeed", 87.5)
    assert wait_until(lambda: dut.status()["DisplayedSpeed"] == pytest.approx(87.5))


@pytest.mark.parametrize("ecu,warning", [("EMS", "Warn_EMS_Timeout"), ("ESP", "Warn_ESP_Timeout"), ("BCM", "Warn_BCM_Timeout")])
def test_missing_ecu_sets_timeout_and_recovers(bench, ecu, warning):
    sim, dut, _ = bench
    sim.stop_ecu(ecu)
    assert wait_until(lambda: dut.status()[warning], timeout=1.0)
    sim.start_ecu(ecu)
    assert wait_until(lambda: not dut.status()[warning], timeout=1.0)


def test_timeout_needs_three_missed_cycles(bench):
    sim, dut, _ = bench
    sim.stop_ecu("BCM")  # 100 ms cycle -> timeout after 300 ms
    time.sleep(0.15)
    assert not dut.status()["Warn_BCM_Timeout"]
    assert wait_until(lambda: dut.status()["Warn_BCM_Timeout"], timeout=0.5)


def test_crc_error_is_detected(bench):
    sim, dut, _ = bench
    sim.inject_fault("EMS_Engine", "crc")
    assert wait_until(lambda: dut.status()["Warn_E2E_Error"])
    sim.clear_faults()
    assert wait_until(lambda: not dut.status()["Warn_E2E_Error"], timeout=1.5)


def test_frozen_alive_counter_is_detected(bench):
    sim, dut, _ = bench
    sim.inject_fault("ESP_WheelSpeed", "counter_freeze")
    assert wait_until(lambda: dut.status()["Warn_E2E_Error"])


def test_bad_frames_are_not_used(bench):
    sim, dut, _ = bench
    sim.set_signal("ESP_WheelSpeed", "VehicleSpeed", 50)
    assert wait_until(lambda: dut.status()["DisplayedSpeed"] == pytest.approx(50))
    sim.inject_fault("ESP_WheelSpeed", "crc")
    sim.set_signal("ESP_WheelSpeed", "VehicleSpeed", 120)
    time.sleep(0.2)
    assert dut.status()["DisplayedSpeed"] == pytest.approx(50)


def test_door_warning_only_with_ignition_on(bench):
    sim, dut, _ = bench
    sim.set_signals("BCM_Status", IgnitionState=0, DoorOpen_FL=1)
    time.sleep(0.25)
    assert not dut.status()["DoorWarning"]
    sim.set_signal("BCM_Status", "IgnitionState", 2)
    assert wait_until(lambda: dut.status()["DoorWarning"])


def test_dut_sends_its_status_message(bench, db):
    sim, dut, monitor = bench
    time.sleep(0.5)
    stats = {s.name: s for s in monitor.stats()}
    assert "IC_Status" in stats
    assert abs(stats["IC_Status"].deviation_pct) < 5
