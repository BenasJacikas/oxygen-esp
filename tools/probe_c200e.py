"""Read-only Modbus RTU probe for Oxygen X-Air C200E (runs on ESP32-S3 MicroPython).

Wiring (Waveshare ESP32-S3-Touch-LCD-3.5 Rev2.0 + Waveshare 3485/485):
  - GPIO17 (J8 Pin 16) -> DI (TX)
  - GPIO18 (J8 Pin 18) -> RO (RX)
  - GPIO48 (J8 Pin 23) -> RSE (DE+RE, LOW=RX, HIGH=TX)
  - 19200 baud, 8N1, Slave ID 1
"""

from machine import Pin, UART
import time

SLAVE_ID = 1
TX_PIN = 17
RX_PIN = 18
RSE_PIN = 48

COIL_NAMES = {
    0: "Working", 1: "HeaterOn", 2: "PreHeaterOn", 3: "ByPassOpen",
    4: "InDampOpen", 5: "AntiFrost", 6: "DeFrostOn", 7: "SecurityOn",
    8: "BoostOn", 9: "CO2On", 10: "HumidityOn", 11: "AntiCondensActive",
    12: "AntiCondensWorking", 13: "StepperBypassConnected", 14: "SummerSeason",
    29: "Alarm.GlobalAlarm", 30: "Alarm.TJ", 31: "Alarm.TL", 32: "Alarm.TA",
    33: "Alarm.DR", 34: "Alarm.TE", 35: "Alarm.TV", 36: "Alarm.SAFrpm",
    37: "Alarm.EAFrpm", 38: "Alarm.PreHeater", 39: "Alarm.FireAlarm",
    40: "Alarm.ExternalSupplySensor",
    49: "Warn.SAFFilter", 50: "Warn.EAFFilter",
    69: "Fn.ResetSAFFilter", 70: "Fn.ResetEAFFilter", 71: "Fn.ResetSystem",
    72: "Fn.ResetFactory", 73: "Fn.StartBoost", 74: "Fn.StopBoost",
    88: "Set.SAF_Enabled", 89: "Set.EAF_Enabled",
    90: "Set.ExternalSupplySensorDetected", 91: "Set.ComfortWithPreheater",
    92: "Set.StepperBypassEnabled", 93: "Set.StepperBypassDirection",
    94: "Set.StepperSetPointReverse",
    96: "IO.ServiceStarted", 97: "IO.DI0", 98: "IO.DI1", 99: "IO.AI0",
    100: "IO.AI1", 101: "IO.K1", 102: "IO.K2", 103: "IO.SEM1", 104: "IO.SEM2",
}

INPUT_NAMES = {
    0: "TJ (supply temp?)", 1: "TL (outdoor temp?)", 2: "TA (extract temp?)",
    3: "DR (humidity?)", 4: "TE (exhaust temp?)", 5: "TV (water/heater temp?)",
    6: "ExternalSupplySensor", 7: "Psupply", 8: "Pextract",
    19: "MainPidOutput", 20: "HeaterPidOutput", 21: "BypasPidOutput",
    22: "ChillerPidOutput", 23: "SAF (intake output)", 24: "EAF (exhaust output)",
    25: "SAFrpm", 26: "EAFrpm", 27: "SAFfilterCurrent", 28: "EAFfilterCurrent",
    29: "InputDamper", 30: "Bypas", 31: "PreheaterPidOutput", 32: "SlowPidOutput",
    53: "SN_year", 54: "SN_month", 55: "build", 56: "ServiceTimeLeft",
}

HOLDING_NAMES = {
    0: "On/Off", 1: "FanSpeed", 2: "SetPoint",
    9: "SAFtrimmer", 10: "EAFtrimmer", 11: "BoostEnabled", 12: "BoostSpeed",
    13: "BoostTimer", 14: "SecuritySpeed", 15: "HumidityEnabled", 16: "HumidityLevel",
    17: "BetaKoef", 18: "MainPid.Kp", 19: "MainPid.Ki",
    20: "HeatPid.Kp", 21: "HeatPid.Ki", 22: "PheatPid.Kp", 23: "PheatPid.Ki",
    24: "ExchangerPid.Kp", 25: "ExchangerPid.Ki", 26: "SlowPid.Kp", 27: "SlowPid.Ki",
    28: "T0diff", 29: "EfficiencyLevel", 30: "DefrostTime",
    31: "CriticalTemperature", 32: "AlarmTemperature", 33: "PumpDelay",
    34: "PumpExercise", 35: "PreheaterType", 36: "HeaterType", 37: "ExchangerType",
    38: "ChillerType", 39: "UnitType", 40: "PreVentilationTime", 41: "MotorType",
    42: "FilterClass3Timer", 43: "FilterClass5Timer", 44: "FilterClass7Timer",
    45: "SAFfilterClass", 46: "EAFfilterClass", 47: "reserved",
    48: "CriticalRoomDR", 49: "CondensationSuctionLevel",
    50: "CondensationSuctionTime", 51: "CondensationSuctionExecution",
    52: "DefrostFanLevel", 53: "CondensationSuctionExecutionInDefrost",
    54: "StepperBypassMaxPosition", 55: "StepperBypassPosition",
    56: "mbhStepperBypassSetpoint",
}

rse = Pin(RSE_PIN, Pin.OUT, value=0)
uart = UART(1, baudrate=19200, bits=8, parity=None, stop=1, tx=TX_PIN, rx=RX_PIN, rxbuf=512)


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def build_frame(payload: bytes) -> bytes:
    crc = crc16_modbus(payload)
    return payload + bytes([crc & 0xFF, (crc >> 8) & 0xFF])


def check_crc(frame: bytes) -> bool:
    if len(frame) < 4:
        return False
    calc = crc16_modbus(frame[:-2])
    got = frame[-2] | (frame[-1] << 8)
    return calc == got


def hx(data: bytes) -> str:
    return " ".join("%02X" % b for b in data)


def transact(payload: bytes, timeout_ms: int = 350, idle_ms: int = 20) -> bytes:
    pkt = build_frame(payload)
    while uart.any():
        uart.read()

    rse.value(1)
    time.sleep_us(200)
    uart.write(pkt)
    uart.flush()
    time.sleep_us(200)
    rse.value(0)

    buf = bytearray()
    t0 = time.ticks_ms()
    last_rx = None
    while True:
        now = time.ticks_ms()
        if uart.any():
            chunk = uart.read()
            if chunk:
                buf.extend(chunk)
                last_rx = now
        elif last_rx is not None:
            if time.ticks_diff(now, last_rx) >= idle_ms:
                break
        elif time.ticks_diff(now, t0) >= timeout_ms:
            break
        time.sleep_ms(1)
    return bytes(buf)


def read_regs(fc: int, start: int, count: int):
    req = bytes([SLAVE_ID, fc, (start >> 8) & 0xFF, start & 0xFF, (count >> 8) & 0xFF, count & 0xFF])
    resp = transact(req)
    if not resp:
        return None, "TIMEOUT"
    if not check_crc(resp):
        return None, "BAD_CRC raw=" + hx(resp)
    if resp[1] == (fc | 0x80):
        return None, "EXCEPTION code=0x%02X raw=%s" % (resp[2], hx(resp))
    if resp[1] != fc:
        return None, "UNEXPECTED_FC raw=" + hx(resp)
    bc = resp[2]
    data = resp[3 : 3 + bc]
    if fc in (3, 4):
        vals = []
        for i in range(0, len(data), 2):
            vals.append((data[i] << 8) | data[i + 1])
        return vals, None
    elif fc in (1, 2):
        bits = []
        for i in range(count):
            bits.append((data[i // 8] >> (i % 8)) & 1)
        return bits, None
    return data, None


def to_s16(v: int) -> int:
    return v - 65536 if v >= 32768 else v


print("=== Oxygen C200E Read-Only Modbus Probe ===")
print("Pins: TX=GPIO%d RX=GPIO%d RSE=GPIO%d | 19200 8N1 | Slave=%d" % (TX_PIN, RX_PIN, RSE_PIN, SLAVE_ID))

time.sleep_ms(300)
noise = uart.read()
print("Bus idle check (300ms):", "QUIET" if not noise else "TRAFFIC: " + hx(noise))

print("\n--- Sanity Check: Holding 0..10 (FC 0x03) ---")
vals, err = read_regs(3, 0, 11)
if err:
    print("ERROR:", err)
else:
    for i, v in enumerate(vals):
        name = HOLDING_NAMES.get(i, "")
        print("  H[%2d] = %5d (0x%04X)  %s" % (i, v, v, name))

print("\n--- Sanity Check: Input 23..26 (FC 0x04) ---")
vals2, err2 = read_regs(4, 23, 4)
if err2:
    print("ERROR:", err2)
else:
    for i, v in enumerate(vals2):
        addr = 23 + i
        print("  I[%2d] = %5d (0x%04X)  %s" % (addr, v, v, INPUT_NAMES.get(addr, "")))

if not err or not err2:
    print("\n--- Full Input Registers 0..59 (FC 0x04) ---")
    for start in range(0, 60, 10):
        vals, e = read_regs(4, start, 10)
        if e:
            print("  I[%2d..%2d]: %s" % (start, start + 9, e))
        else:
            for j, v in enumerate(vals):
                addr = start + j
                name = INPUT_NAMES.get(addr, "")
                if v != 0 or name:
                    print("  I[%2d] = %5d (s16=%6d, 0x%04X)  %s" % (addr, v, to_s16(v), v, name))
        time.sleep_ms(30)

    print("\n--- Full Holding Registers 0..59 (FC 0x03) ---")
    for start in range(0, 60, 10):
        vals, e = read_regs(3, start, 10)
        if e:
            print("  H[%2d..%2d]: %s" % (start, start + 9, e))
        else:
            for j, v in enumerate(vals):
                addr = start + j
                name = HOLDING_NAMES.get(addr, "")
                if v != 0 or name:
                    print("  H[%2d] = %5d (s16=%6d, 0x%04X)  %s" % (addr, v, to_s16(v), v, name))
        time.sleep_ms(30)

    print("\n--- Coils (FC 0x01) ---")
    for start, cnt in [(0, 16), (29, 16), (48, 8), (69, 8), (88, 18)]:
        bits, e = read_regs(1, start, cnt)
        if e:
            print("  C[%3d..%3d]: %s" % (start, start + cnt - 1, e))
        else:
            print("  C[%3d..%3d]: bits=%s" % (start, start + cnt - 1, "".join(str(b) for b in bits)))
            for j, b in enumerate(bits):
                addr = start + j
                if b:
                    print("    [ON ] C[%3d] %s" % (addr, COIL_NAMES.get(addr, "")))
        time.sleep_ms(30)

    print("\n--- Discrete Inputs check 0..15 (FC 0x02) ---")
    bits, e = read_regs(2, 0, 16)
    print("  DI[0..15]:", e if e else "".join(str(b) for b in bits))

print("\n=== Probe complete ===")
