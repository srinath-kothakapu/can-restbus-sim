import pytest

from restbus import e2e


def test_dbc_has_cycle_times_and_dut(db):
    names = {m.name: m for m in db.messages}
    assert set(names) == {"EMS_Engine", "ESP_WheelSpeed", "BCM_Status", "IC_Status"}
    assert all(m.cycle_time for m in db.messages)
    assert names["IC_Status"].senders == ["IC"]


def test_restbus_simulates_everything_except_dut(db):
    from restbus import RestbusSimulator

    class NoBus:
        def send(self, msg):
            pass

    sim = RestbusSimulator(NoBus(), db, dut_node="IC")
    assert set(sim.messages) == {"EMS_Engine", "ESP_WheelSpeed", "BCM_Status"}


def test_crc8_j1850_check_value():
    # Standard check value of CRC-8/SAE-J1850 for the ASCII string "123456789"
    assert e2e.crc8_j1850(b"123456789") == 0x4B


def test_crc_detects_single_bit_flip():
    data = e2e.apply_crc(0x100, bytearray([1, 2, 3, 4, 5, 6, 7, 0]))
    assert e2e.check_crc(0x100, data)
    for bit in range(56):
        broken = bytearray(data)
        broken[bit // 8] ^= 1 << (bit % 8)
        assert not e2e.check_crc(0x100, broken)


def test_crc_includes_can_id():
    data = e2e.apply_crc(0x100, bytearray(8))
    assert not e2e.check_crc(0x1A0, data)


@pytest.mark.parametrize("prev,cur,ok", [(None, 7, True), (3, 4, True), (15, 0, True), (3, 3, False), (3, 5, False)])
def test_alive_counter_rules(prev, cur, ok):
    assert e2e.counter_ok(prev, cur) is ok


def test_frame_encoding_roundtrip(db):
    from restbus import RestbusSimulator

    class NoBus:
        def send(self, msg):
            pass

    sim = RestbusSimulator(NoBus(), db)
    sim.set_signals("EMS_Engine", EngineSpeed=2200, CoolantTemp=85, ThrottlePos=30)
    frame = sim.build_frame(sim.messages["EMS_Engine"])
    decoded = db.get_message_by_name("EMS_Engine").decode(frame.data)
    assert decoded["EngineSpeed"] == 2200
    assert decoded["CoolantTemp"] == 85
    assert decoded["ThrottlePos"] == pytest.approx(30, abs=0.4)
    assert e2e.check_crc(frame.arbitration_id, frame.data)
