"""Safe write-capability test for Oxygen X-Air C200E (unit stays OFF, H[0] == 0).

Tests:
  1. Confirm H[0] == 0 (aborts if unit is ON)
  2. Snapshot H[0..56] before
  3. No-op write H[1] = current via FC 0x10 (qty=1)
  4. No-op write H[1] = current via FC 0x06 (single register)
  5. Real write H[1] = 35 -> readback & diff H[0..56] -> restore H[1] = 30
  6. Real write H[2] = 21 -> readback -> restore H[2] = 20
"""

from machine import Pin, UART
import time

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


def hx(data: bytes) -> str:
    return " ".join("%02X" % b for b in data)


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
        elif time.ticks_diff(now, t0) >= 400:
            break
        time.sleep_ms(1)

    raw = bytes(buf)
    if raw and not check_crc(raw) and raw[0] == 0xFF and check_crc(raw[1:]):
        raw = raw[1:]
    return raw


def read_holdings(start: int, count: int):
    for _ in range(3):
        resp = transact(bytes([SLAVE_ID, 3, start >> 8, start & 0xFF, count >> 8, count & 0xFF]))
        if resp and check_crc(resp) and resp[1] == 3:
            bc = resp[2]
            data = resp[3 : 3 + bc]
            return [(data[i] << 8) | data[i + 1] for i in range(0, len(data), 2)]
        time.sleep_ms(40)
    return None


def read_all_57():
    out = {}
    for start in range(0, 60, 10):
        vals = read_holdings(start, 10)
        if vals is None:
            return None
        for i, v in enumerate(vals):
            if start + i < 57:
                out[start + i] = v
        time.sleep_ms(20)
    return out


def write_fc10_one(addr: int, val: int):
    req = bytes([SLAVE_ID, 0x10, addr >> 8, addr & 0xFF, 0x00, 0x01, 0x02, val >> 8, val & 0xFF])
    resp = transact(req)
    ok = bool(resp) and check_crc(resp) and resp[1] == 0x10
    return ok, resp


def write_fc06(addr: int, val: int):
    req = bytes([SLAVE_ID, 0x06, addr >> 8, addr & 0xFF, val >> 8, val & 0xFF])
    resp = transact(req)
    ok = bool(resp) and check_crc(resp) and resp[1] == 0x06
    return ok, resp


print("=== Safe Write Test (Unit OFF) ===")
before = read_all_57()
if before is None:
    print("ABORT: failed to read initial holdings")
    raise SystemExit

print("Initial: H[0]=%d H[1]=%d H[2]=%d H[9]=%d H[10]=%d" % (before[0], before[1], before[2], before[9], before[10]))
if before[0] != 0:
    print("ABORT: unit is ON (H[0] != 0)")
    raise SystemExit

orig_speed = before[1]
orig_sp = before[2]

# Test 1: No-op FC 0x10 (qty=1) on H[1]
print("\n[Test 1] FC 0x10 (qty=1) no-op H[1] = %d" % orig_speed)
ok10, resp10 = write_fc10_one(1, orig_speed)
print("  ok=%s  resp=%s" % (ok10, hx(resp10) if resp10 else "TIMEOUT"))
time.sleep_ms(50)

# Test 2: No-op FC 0x06 on H[1]
print("\n[Test 2] FC 0x06 (single) no-op H[1] = %d" % orig_speed)
ok06, resp06 = write_fc06(1, orig_speed)
print("  ok=%s  resp=%s" % (ok06, hx(resp06) if resp06 else "TIMEOUT"))
time.sleep_ms(50)

# Choose working write function for Test 3 & 4
writer = write_fc10_one if ok10 else (write_fc06 if ok06 else None)
wname = "FC 0x10" if ok10 else ("FC 0x06" if ok06 else "NONE")

if writer:
    test_speed = 35 if orig_speed != 35 else 40
    print("\n[Test 3] %s real change H[1]: %d -> %d" % (wname, orig_speed, test_speed))
    ok, resp = writer(1, test_speed)
    print("  write ok=%s resp=%s" % (ok, hx(resp) if resp else "TIMEOUT"))
    time.sleep_ms(100)
    mid = read_all_57()
    diffs = {k: (before[k], mid[k]) for k in sorted(before) if before[k] != mid[k]}
    print("  readback H[1]=%d | all diffs H[0..56]=%s" % (mid[1], diffs))

    # Restore H[1]
    print("\n[Test 3b] Restore H[1]: %d -> %d" % (test_speed, orig_speed))
    ok, resp = writer(1, orig_speed)
    time.sleep_ms(100)
    after1 = read_holdings(0, 3)
    print("  write ok=%s | readback H[0..2]=%s" % (ok, after1))

    # Test 4: If both FC 0x06 and FC 0x10 worked, also verify FC 0x06 actually changes value!
    if ok06 and ok10:
        test_sp = 21 if orig_sp != 21 else 20
        print("\n[Test 4] FC 0x06 real change H[2] (SetPoint): %d -> %d" % (orig_sp, test_sp))
        ok, resp = write_fc06(2, test_sp)
        time.sleep_ms(100)
        rb = read_holdings(0, 3)
        print("  write ok=%s resp=%s | readback H[0..2]=%s" % (ok, hx(resp) if resp else "TIMEOUT", rb))

        print("\n[Test 4b] Restore H[2] (SetPoint): %d -> %d" % (test_sp, orig_sp))
        ok, resp = write_fc06(2, orig_sp)
        time.sleep_ms(100)
        rb2 = read_holdings(0, 3)
        print("  write ok=%s | readback H[0..2]=%s" % (ok, rb2))
else:
    print("\nSTOP: Neither FC 0x10 (qty=1) nor FC 0x06 was accepted!")

print("\n=== Write test complete ===")
