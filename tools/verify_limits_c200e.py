"""Verify C200E firmware validation timing & exact true limits with 200ms settle time."""

from machine import Pin, UART
import time

SLAVE_ID = 1
rse = Pin(48, Pin.OUT, value=0)
Pin(18, Pin.IN, Pin.PULL_UP)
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


def transact(payload: bytes) -> bytes:
    crc = crc16(payload)
    pkt = payload + bytes([crc & 0xFF, (crc >> 8) & 0xFF])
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

    raw = bytes(buf)
    if raw and not check_crc(raw) and len(raw) > 4 and check_crc(raw[1:]):
        raw = raw[1:]
    return raw


def read_h(addr: int, count: int = 1):
    for _ in range(3):
        resp = transact(bytes([SLAVE_ID, 3, addr >> 8, addr & 0xFF, count >> 8, count & 0xFF]))
        if resp and check_crc(resp) and resp[1] == 3:
            data = resp[3 : 3 + resp[2]]
            return [(data[i] << 8) | data[i + 1] for i in range(0, len(data), 2)]
        time.sleep_ms(25)
    return None


def write_h06(addr: int, val: int) -> bool:
    resp = transact(bytes([SLAVE_ID, 6, addr >> 8, addr & 0xFF, (val >> 8) & 0xFF, val & 0xFF]))
    return bool(resp) and check_crc(resp) and resp[1] == 6


print("=== 1. Timing Check: write H[1]=105 and poll at 10ms..500ms ===")
init = read_h(0, 17)
if not init or init[0] != 0:
    print("ABORT:", init)
    raise SystemExit

write_h06(1, 105)
t0 = time.ticks_ms()
for _ in range(10):
    dt = time.ticks_diff(time.ticks_ms(), t0)
    rb = read_h(1, 1)
    print("  t=%3dms -> H[1]=%s" % (dt, rb))
    time.sleep_ms(30)
write_h06(1, init[1])
time.sleep_ms(200)

print("\n=== 2. Probe key candidate values with 250ms settle ===")
tests = [
    ("FanSpeed", 1, [0, 10, 20, 29, 30, 100, 101]),
    ("SetPoint", 2, [0, 5, 10, 14, 15, 16, 25, 30, 35, 40, 41, 50]),
    ("SAFtrimmer", 9, [20, 29, 30, 100, 101]),
    ("EAFtrimmer", 10, [20, 29, 30, 100, 101]),
    ("BoostSpeed", 12, [20, 29, 30, 100, 101]),
    ("BoostTimer", 13, [0, 1, 5, 60, 120, 240, 255, 300]),
    ("SecuritySpeed", 14, [0, 20, 29, 30, 100, 101]),
    ("HumidityLevel", 16, [20, 30, 40, 80, 90, 99, 100, 101]),
]

try:
    for name, addr, cands in tests:
        orig = init[addr]
        results = []
        for c in cands:
            # Move to orig first if c == orig
            base = orig if c != orig else (orig + 1 if orig < 100 else orig - 1)
            write_h06(addr, base)
            time.sleep_ms(120)
            write_h06(addr, c)
            time.sleep_ms(250)
            rb = read_h(addr, 1)
            v = rb[0] if rb else None
            tag = "OK" if v == c else ("->%s" % v)
            results.append("%d:%s" % (c, tag))
        write_h06(addr, orig)
        time.sleep_ms(150)
        print("  H[%2d] %-14s: %s" % (addr, name, "  ".join(results)))
finally:
    for addr in (1, 2, 9, 10, 12, 13, 14, 16):
        write_h06(addr, init[addr])
        time.sleep_ms(100)

final = read_h(0, 17)
print("\nRestored matches initial?:", final == init, final)
