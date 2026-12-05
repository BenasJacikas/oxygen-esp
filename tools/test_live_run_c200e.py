"""Phase 2 live operational capture for Oxygen X-Air C200E.

Captures the complete real-world operational lifecycle:
  1. Confirms H[2]=9 acceptance with ACK retry (closes out bounds check)
  2. Turns unit ON (H[0]=1) at FanSpeed=30, SetPoint=20, SAFtrimmer=30, EAFtrimmer=100
  3. Polls every 5s for 75s through PreVentilation + fan spin-up + stabilization
  4. Steps FanSpeed 30 -> 60 and polls every 5s for 25s
  5. Tests FC 0x05 StartBoost (C[73]=1) for 15s, then StopBoost (C[74]=1) for 10s
  6. Restores FanSpeed=30, turns unit OFF (H[0]=0), polls 30s through shutdown routine
  7. Auto-aborts to H[0]=0 if GlobalAlarm (C[29]) ever triggers; always restores in finally.
"""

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


def read_regs(fc: int, start: int, count: int):
    for _ in range(3):
        resp = transact(bytes([SLAVE_ID, fc, start >> 8, start & 0xFF, count >> 8, count & 0xFF]))
        if resp and check_crc(resp) and resp[1] == fc:
            data = resp[3 : 3 + resp[2]]
            if fc in (3, 4):
                return [(data[i] << 8) | data[i + 1] for i in range(0, len(data), 2)]
            return [(data[i // 8] >> (i % 8)) & 1 for i in range(count)]
        time.sleep_ms(30)
    return None


def write_h06(addr: int, val: int) -> bool:
    for _ in range(3):
        resp = transact(bytes([SLAVE_ID, 6, addr >> 8, addr & 0xFF, (val >> 8) & 0xFF, val & 0xFF]))
        if resp and check_crc(resp) and resp[1] == 6:
            return True
        time.sleep_ms(30)
    return False


def write_coil05(addr: int, on: bool):
    val = 0xFF00 if on else 0x0000
    for _ in range(3):
        resp = transact(bytes([SLAVE_ID, 5, addr >> 8, addr & 0xFF, val >> 8, val & 0xFF]))
        if resp and check_crc(resp):
            return resp[1], resp
        time.sleep_ms(30)
    return None, b""


def s16(v: int) -> int:
    return v - 65536 if v >= 32768 else v


t_start = time.ticks_ms()


def poll_once(phase: str):
    dt = time.ticks_diff(time.ticks_ms(), t_start) / 1000.0
    c_stat = read_regs(1, 0, 15) or [0] * 15
    c_alrm = read_regs(1, 29, 12) or [0] * 12
    h = read_regs(3, 0, 11) or [0] * 11
    i_sens = read_regs(4, 0, 6) or [0] * 6
    i_run = read_regs(4, 19, 14) or [0] * 14

    stat_names = ["Work", "Heat", "PreH", "Byp", "Damp", "AF", "DF", "Sec", "Bst", "CO2", "Hum", "ACa", "ACw", "StpB", "Sum"]
    active_stat = [stat_names[k] for k in range(15) if c_stat[k]]
    active_alrm = [29 + k for k in range(12) if c_alrm[k]]

    print(
        "t=%5.1fs [%-10s] H(on=%d spd=%3d sp=%2d tr=%d/%d) "
        "T(TJ=%.1f TL=%.1f TA=%.1f TE=%.1f DR=%.1f%%) "
        "FAN(SAF=%3d EAF=%3d rpm=%4d/%4d) "
        "PID(m=%3d h=%3d b=%3d ph=%3d) byp=%3d damp=%d "
        "stat=%s alrm=%s"
        % (
            dt,
            phase,
            h[0], h[1], h[2], h[9], h[10],
            s16(i_sens[0]) / 10.0,
            s16(i_sens[1]) / 10.0,
            s16(i_sens[2]) / 10.0,
            s16(i_sens[4]) / 10.0,
            i_sens[3] / 10.0,
            i_run[4],   # I[23] SAF
            i_run[5],   # I[24] EAF
            i_run[6],   # I[25] SAFrpm
            i_run[7],   # I[26] EAFrpm
            i_run[0],   # I[19] MainPid
            i_run[1],   # I[20] HeaterPid
            i_run[2],   # I[21] BypasPid
            i_run[12],  # I[31] PreheaterPid
            i_run[11],  # I[30] Bypas
            i_run[10],  # I[29] InputDamper
            ",".join(active_stat) if active_stat else "-",
            active_alrm if active_alrm else "-",
        )
    )
    return bool(active_alrm)


print("=== Quick Check: H[2] SetPoint=9 with ACK retry ===")
h_init = read_regs(3, 0, 11)
if not h_init:
    print("ABORT: cannot read H[0..10]")
    raise SystemExit
orig_sp = h_init[2]
ok9 = write_h06(2, 9)
time.sleep_ms(180)
rb9 = read_regs(3, 2, 1)
write_h06(2, orig_sp)
time.sleep_ms(100)
print("  H[2]=9 write_ack=%s readback=%s (restored=%d)" % (ok9, rb9, orig_sp))

print("\n=== Phase 2: Live Operational Capture ===")
poll_once("IDLE")

try:
    print("\n--> Command: H[0] = 1 (TURN ON, FanSpeed=30)")
    print("    ACK:", write_h06(0, 1))
    for _ in range(15):  # 75s
        time.sleep(5)
        if poll_once("SPINUP_30"):
            print("ALARM DETECTED! Aborting to OFF.")
            raise RuntimeError("Alarm")

    print("\n--> Command: H[1] = 60 (FanSpeed -> 60%)")
    print("    ACK:", write_h06(1, 60))
    for _ in range(5):  # 25s
        time.sleep(5)
        if poll_once("RUN_60"):
            print("ALARM DETECTED! Aborting to OFF.")
            raise RuntimeError("Alarm")

    print("\n--> Command: FC 0x05 StartBoost C[73] = 1")
    fc_res, raw_res = write_coil05(73, True)
    print("    StartBoost resp fc=%s len=%d" % (fc_res, len(raw_res)))
    for _ in range(3):  # 15s
        time.sleep(5)
        if poll_once("BOOST_ON"):
            print("ALARM DETECTED! Aborting to OFF.")
            raise RuntimeError("Alarm")

    print("\n--> Command: FC 0x05 StopBoost C[74] = 1")
    fc_res, raw_res = write_coil05(74, True)
    print("    StopBoost resp fc=%s len=%d" % (fc_res, len(raw_res)))
    for _ in range(2):  # 10s
        time.sleep(5)
        if poll_once("BOOST_OFF"):
            print("ALARM DETECTED! Aborting to OFF.")
            raise RuntimeError("Alarm")

finally:
    print("\n--> Cleanup: Restore H[1] = 30 and H[0] = 0 (TURN OFF)")
    write_coil05(74, True)
    time.sleep_ms(50)
    write_h06(1, 30)
    time.sleep_ms(50)
    write_h06(0, 0)
    for _ in range(6):  # 30s shutdown capture
        time.sleep(5)
        poll_once("SHUTDOWN")

print("\n=== Phase 2 live capture complete ===")
