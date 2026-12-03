"""End-to-end protection helpers: alive counter and CRC-8.

Each protected message carries a 4-bit alive counter (byte 6, low nibble) and a
CRC-8 in byte 7. The CRC is CRC-8 SAE J1850 (poly 0x1D, init 0xFF, final XOR
0xFF), calculated over the low byte of the CAN ID followed by data bytes 0..6.
Including the ID means a frame copied onto the wrong ID fails the check.
"""

CRC_BYTE = 7
COUNTER_MAX = 15


def crc8_j1850(data: bytes) -> int:
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x1D) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc ^ 0xFF


def message_crc(frame_id: int, data: bytes) -> int:
    """CRC over the ID low byte and data bytes 0..6."""
    return crc8_j1850(bytes([frame_id & 0xFF]) + bytes(data[:CRC_BYTE]))


def apply_crc(frame_id: int, data: bytearray) -> bytearray:
    data[CRC_BYTE] = message_crc(frame_id, data)
    return data


def check_crc(frame_id: int, data: bytes) -> bool:
    return len(data) > CRC_BYTE and data[CRC_BYTE] == message_crc(frame_id, data)


def next_counter(counter: int) -> int:
    return (counter + 1) % (COUNTER_MAX + 1)


def counter_ok(previous: int | None, current: int) -> bool:
    """The counter must step by exactly one (with wrap-around 15 -> 0)."""
    return previous is None or current == next_counter(previous)
