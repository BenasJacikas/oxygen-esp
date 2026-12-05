"""Capture a clean, complete read-only snapshot of Oxygen X-Air C200E registers.

Outputs JSON to stdout so it can be saved as docs/c200e_baseline_snapshot.json.
"""

from machine import Pin, UART
import time
import json

SLAVE_ID = 1
rse = Pin(48, Pin.OUT, value=0)
uart = UART(1, baudrate=19200, bits=8, parity=None, stop=1, tx=17, rx=18, rxbuf=512)


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xA001) if (crc & 1) else (crc >> 1)
    return crc


def check_crc(frame: bytes) -> bool:
    return len(frame) >= 4 and crc16(frame[:-2]) == (frame[-2] | (frame[-1] << 8))


def transact(payload: bytes, retries: int = 3) -> bytes:
    crc = crc16(payload)
    pkt = payload + bytes([crc & 0xFF, (crc >> 8) & 0xFF])
    for _ in range(retries):
        while uart.any():
            uart.read()
        rse.value(1)
        time.sleep_us(100)
        uart.write(pkt)
        uart.flush()
        rse.value(0)

        buf = bytearray()
        t0 = time.ticks_ms()
        last_rx = None
        while True:
            now = time.ticks_ms()
            if uart.any():
                c = uart.read()
                if c:
                    buf.extend(c)
                    last_rx = now
            elif last_rx is not None and time.ticks_diff(now, last_rx) >= 15:
                break
            elif time.ticks_diff(now, t0) >= 350:
                break
            time.sleep_ms(1)

        # Strip occasional leading 0xFF turnaround glitch if remainder passes CRC
        raw = bytes(buf)
        if raw and not check_crc(raw) and raw[0] == 0xFF and check_crc(raw[1:]):
            raw = raw[1:]
        if raw and check_crc(raw):
            return raw
        time.sleep_ms(40)
    return bytes(buf)


def read_block(fc: int, start: int, count: int):
    req = bytes([SLAVE_ID, fc, start >> 8, start & 0xFF, count >> 8, count & 0xFF])
    resp = transact(req)
    if not resp or not check_crc(resp):
        return None
    if resp[1] != fc:
        return {"exception": resp[2]}
    bc = resp[2]
    data = resp[3 : 3 + bc]
    if fc in (3, 4):
        return [(data[i] << 8) | data[i + 1] for i in range(0, len(data), 2)]
    else:
        return [(data[i // 8] >> (i % 8)) & 1 for i in range(count)]


snapshot = {"inputs": {}, "holdings": {}, "coils": {}}

# Input registers 0..59
for start in range(0, 60, 10):
    vals = read_block(4, start, 10)
    if isinstance(vals, list):
        for i, v in enumerate(vals):
            snapshot["inputs"][str(start + i)] = v
    time.sleep_ms(25)

# Holding registers 0..99 (intentionally skip 100 = GoToBoot)
for start in range(0, 100, 10):
    vals = read_block(3, start, 10)
    if isinstance(vals, list):
        for i, v in enumerate(vals):
            snapshot["holdings"][str(start + i)] = v
    time.sleep_ms(25)

# Coils 0..104
for start, cnt in [(0, 16), (29, 16), (48, 8), (69, 8), (88, 17)]:
    bits = read_block(1, start, cnt)
    if isinstance(bits, list):
        for i, b in enumerate(bits):
            snapshot["coils"][str(start + i)] = b
    time.sleep_ms(25)

print("JSON_START")
print(json.dumps(snapshot))
print("JSON_END")
