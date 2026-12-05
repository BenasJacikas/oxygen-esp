# Oxygen X-Air C200E — Operational Behavior & Empirical Test Log

This document records the live runtime state machine, control response timing, boundary-validation tests, and hardware bus findings observed directly on the **Oxygen X-Air C200E** (`PRV_MODBUS v1.30`, S/N `2023/11`, unique SN `5137`).

Full raw baseline snapshot (recorded read-only prior to any write experiments): [`c200e_baseline_snapshot.json`](c200e_baseline_snapshot.json).

---

## 1. Runtime State Machine (Start → Speed Step → Boost → Stop)

Captured using [`tools/test_live_run_c200e.py`](../tools/test_live_run_c200e.py) at 5-second polling intervals with initial settings `FanSpeed = 30`, `SetPoint = 20 °C`, `SAFtrimmer = 30`, `EAFtrimmer = 100`, `BoostSpeed = 100`, `PreVentilationTime = 15 s`.

### Phase-by-Phase Timeline

1. **Idle (`H[0] = 0`, `t = 0 s`)**
   - `C[0..14]` all `0`; `SAF = 0`, `EAF = 0`, `SAFrpm = 0`, `EAFrpm = 0`; all PID outputs `0`; `Bypas = 100`.
   - Static duct temperatures before air movement: `TJ = 20.9 °C`, `TL = 16.3 °C`, `TA = 19.5 °C`, `TE = 17.6 °C`, `DR = 55.0%`.

2. **Startup & Pre-Ventilation Routine (`H[0] = 1` at `t ≈ 0.5 s`)**
   - **`t = 0–5 s`:** `C[4] InDampOpen` asserts immediately (`1`) to open the intake damper. `MainPidOutput` jumps to `75` and `SAF`/`EAF` register `29`, while fans remain at `0` RPM during the damper/pre-ventilation hold.
   - **`t ≈ 10 s`:** `C[0] Working` asserts (`1`).
   - **`t ≈ 15 s` (`H[40] PreVentilationTime = 15 s`):** Fans begin spinning (`rpm = 400/400` at `t = 16.1 s` → `1700/1700` at `t = 21.3 s` → stabilized at `~4350/4285` by `t = 26.5 s`).
   - **`t ≈ 35 s`:** `BypasPidOutput` activates (`98`) and `Bypas` modulates between `95` and `100`.
   - **Thermal confirmation of duct sensors:** As fresh air moved through the unit over 75 s, outdoor air `TL` dropped steadily (`16.3 → 13.1 °C`), exhaust `TE` dropped slightly (`17.6 → 17.1 °C`), while extract `TA` (`19.5–19.6 °C`) and supply `TJ` (`20.9–21.0 °C`) stayed warm across the heat exchanger.

3. **Speed Change (`H[1] = 60` at `t ≈ 79 s`)**
   - `EAF` immediately jumped from `29 → 60`, and `EAFrpm` ramped from `~4285 → 7018–7868` within ~10–15 s.
   - `SAF` remained capped at `29` (`SAFrpm ≈ 4350`) because `SAFtrimmer` (`H[9]`) was `30`.

4. **Boost Start & Stop (`FC 0x05` Coils `C[73]` and `C[74]`)**
   - Writing `C[73] = 0xFF00` (`StartBoost`) at `t ≈ 105 s`:
     - `C[8] BoostOn` asserted `1`.
     - `EAF` jumped `60 → 100` (matching `H[12] BoostSpeed = 100`), `EAFrpm` climbed to `9361`.
     - `SAF` remained capped at `29` (`SAFtrimmer = 30`).
   - Writing `C[74] = 0xFF00` (`StopBoost`) at `t ≈ 121 s`:
     - Took ~5–10 s to clear: `C[8] BoostOn` dropped to `0` and `EAF` returned from `100 → 60` by `t = 131.3 s`.

5. **Shutdown & Post-Ventilation Routine (`H[0] = 0` at `t ≈ 132 s`)**
   - **`t = 136.7 s`:** `C[11] AntiCondensActive` briefly appeared while transitioning out of boost/run.
   - **`t = 141.9 s`:** `SAF`/`EAF` dropped to `0`, `Working` cleared, `InDampOpen` stayed `1` while fans coasted down (`rpm = 3235/8283`).
   - **`t = 147–158 s`:** Unit performed a **~15-second low-speed post-ventilation / cool-down spin** (`SAF = 29`, `EAF = 29`, `Working = 1`, `InDampOpen = 1`).
   - **`t = 162.8 s`:** Full stop — `SAF = 0`, `EAF = 0`, all status coils `0` (`InDampOpen = 0`, `Working = 0`), fans coasting to `0`.
   - **Zero alarms** (`C[29..40] = 0`) across the entire 163-second capture.

---

## 2. Live Capture Telemetry Table

| Time (s) | Phase | `H[0]` On | `H[1]` Spd | `TJ` (°C) | `TL` (°C) | `TA` (°C) | `TE` (°C) | `DR` (%) | `SAF` | `EAF` | `SAFrpm` | `EAFrpm` | `Bypas` | Active Coils |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0.4 | `IDLE` | 0 | 30 | 20.9 | 16.3 | 19.5 | 17.6 | 55.0 | 0 | 0 | 0 | 0 | 100 | *(none)* |
| 5.7 | `SPINUP_30` | 1 | 30 | 20.9 | 16.3 | 19.5 | 17.6 | 55.1 | 29 | 29 | 0 | 0 | 100 | `InDampOpen` |
| 10.9 | `SPINUP_30` | 1 | 30 | 21.0 | 16.3 | 19.5 | 17.6 | 55.1 | 29 | 29 | 0 | 0 | 100 | `Working`, `InDampOpen` |
| 16.1 | `SPINUP_30` | 1 | 30 | 21.0 | 16.3 | 19.5 | 17.6 | 55.2 | 29 | 29 | 400 | 400 | 100 | `Working`, `InDampOpen` |
| 21.3 | `SPINUP_30` | 1 | 30 | 21.0 | 16.3 | 19.5 | 17.6 | 55.2 | 29 | 29 | 1700 | 1700 | 100 | `Working`, `InDampOpen` |
| 26.5 | `SPINUP_30` | 1 | 30 | 21.0 | 16.3 | 19.5 | 17.6 | 55.2 | 29 | 29 | 4500 | 4075 | 100 | `Working`, `InDampOpen` |
| 37.0 | `SPINUP_30` | 1 | 30 | 21.0 | 15.9 | 19.5 | 17.6 | 55.1 | 29 | 29 | 4285 | 4285 | 95 | `Working`, `InDampOpen` |
| 63.0 | `SPINUP_30` | 1 | 30 | 20.9 | 14.1 | 19.6 | 17.4 | 55.1 | 29 | 29 | 4417 | 4285 | 100 | `Working`, `InDampOpen` |
| 78.7 | `SPINUP_30` | 1 | 30 | 20.9 | 13.1 | 19.6 | 17.1 | 55.0 | 29 | 29 | 4367 | 4275 | 100 | `Working`, `InDampOpen` |
| 83.9 | `RUN_60` | 1 | 60 | 20.9 | 12.8 | 19.6 | 17.0 | 55.0 | 29 | 60 | 4347 | 5410 | 95 | `Working`, `InDampOpen` |
| 94.4 | `RUN_60` | 1 | 60 | 20.9 | 12.3 | 19.6 | 16.8 | 54.9 | 29 | 60 | 4387 | 7868 | 95 | `Working`, `InDampOpen` |
| 104.8 | `RUN_60` | 1 | 60 | 20.8 | 11.7 | 19.6 | 16.6 | 55.0 | 29 | 60 | 4360 | 7018 | 100 | `Working`, `InDampOpen` |
| 110.4 | `BOOST_ON` | 1 | 60 | 20.8 | 11.4 | 19.6 | 16.5 | 54.9 | 29 | 100 | 4405 | 7426 | 95 | `Working`, `InDampOpen`, `BoostOn` |
| 120.8 | `BOOST_ON` | 1 | 60 | 20.8 | 10.9 | 19.6 | 16.3 | 54.9 | 29 | 100 | 4295 | 8626 | 95 | `Working`, `InDampOpen`, `BoostOn` |
| 126.1 | `BOOST_OFF` | 1 | 60 | 20.8 | 10.6 | 19.6 | 16.3 | 54.9 | 29 | 100 | 4285 | 9361 | 95 | `Working`, `InDampOpen`, `BoostOn` |
| 131.3 | `BOOST_OFF` | 1 | 60 | 20.7 | 10.4 | 19.6 | 16.2 | 54.9 | 29 | 60 | 4350 | 8561 | 100 | `Working`, `InDampOpen` |
| 136.7 | `SHUTDOWN` | 0 | 30 | 20.7 | 10.2 | 19.6 | 16.1 | 54.9 | 29 | 100 | 4285 | 7936 | 95 | `Working`, `InDampOpen`, `BoostOn`, `AntiCondensActive` |
| 141.9 | `SHUTDOWN` | 0 | 30 | 20.7 | 9.9 | 19.6 | 16.0 | 55.0 | 0 | 0 | 3235 | 8283 | 100 | `InDampOpen` |
| 147.1 | `SHUTDOWN` | 0 | 30 | 20.7 | 9.8 | 19.6 | 16.0 | 54.9 | 29 | 29 | 1235 | 3283 | 100 | `Working`, `InDampOpen` |
| 157.6 | `SHUTDOWN` | 0 | 30 | 20.7 | 9.7 | 19.6 | 15.9 | 54.7 | 29 | 29 | 1917 | 2318 | 100 | `Working`, `InDampOpen` |
| 162.8 | `SHUTDOWN` | 0 | 30 | 20.7 | 9.7 | 19.6 | 15.9 | 54.5 | 0 | 0 | 1167 | 1318 | 100 | *(none)* |

---

## 3. Write & Boundary Experiment Findings

### Single-Register Writes (`tools/test_writes_c200e.py`)
- **Stock `TP3_V1.1` bus behavior:** On the RS-485 bus, the original wall panel writes all 100 holding registers in a single `FC 0x10` transaction. External controllers should **not** replay captured 100-register blocks (which risks overwriting unrelated configuration registers); single-register writes work natively:
- **`FC 0x10` (qty=1):** Writing `H[1] = 30` returned exact expected ACK `01 10 00 01 00 01 50 09`. Writing `H[1] = 35` updated **only** `H[1]` across `H[0..56]` (excluding `H[47]`, which autonomously ticks upward as an internal counter).
- **`FC 0x06` (single register):** Writing `H[1] = 30` returned `01 06 00 01 00 1E 58 02`. Writing `H[2] = 21` updated `SetPoint` cleanly and restored back to `20`.
- **All user holding registers (`H[9]–H[16]`):** Verified writable and immediately readable back via `FC 0x06`.

### Out-of-Range Validation (`tools/verify_limits_c200e.py`)
- Out-of-range writes **always receive a normal Modbus ACK** (`FC 0x06` echo), never a Modbus exception frame.
- The C200E firmware rejects invalid values **silently** (retaining the previous value) rather than clamping to min/max.
- When issuing rapid back-to-back writes (< 40 ms spacing without retry), occasional frames can be dropped or read back before the firmware's validation pass settles. **Best practice:** space writes by `≥ 100 ms`, retry on missed ACK, and read back after `~150–200 ms` to confirm acceptance.

### RS-485 Bus Turnaround Glitch (`0xFF` / `0xC5`)
- **Symptom:** Without an RX pull-up on the MCU, ~1 in 15 replies started with a spurious leading byte (`0xFF` or `0xC5`) immediately before `01 03 ...` / `01 06 ...`.
- **Root cause:** On the `SP3485` transceiver with `DE` and `RE` tied together (`RSE`), `RO` enters high-impedance (tri-state) while `RSE = HIGH` during TX. A floating `RX` pin briefly glitches as `RSE` transitions `HIGH → LOW`.
- **Verified fix:** Enabling the MCU's internal pull-up on the UART RX pin (`Pin(18, Pin.IN, Pin.PULL_UP)` **before** UART initialization) and releasing `RSE` immediately after `uart.flush()` reduced turnaround glitches from ~7% to **0 across 100+ consecutive transactions**.
