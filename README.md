# Oxygen X-Air C200E — ESPHome Controller, Modbus RTU Documentation & Tools

ESPHome touchscreen & web controller, empirically verified Modbus RTU technical documentation, register reference, runtime behavior analysis, and MicroPython diagnostic tools for the **Oxygen X-Air C200E** ventilation unit (**UAB Valtronika** `PRV_MODBUS VERSIJA 1.30`, originally controlled by wall panel `TP3_V1.1`).

---

## ESPHome Touchscreen & Web Controller (`esphome/`)

[`esphome/oxygen-c200e.yaml`](esphome/oxygen-c200e.yaml) replaces the stock `TP3_V1.1` wall panel with an **ESP32-S3** Modbus RTU controller running on the **Waveshare ESP32-S3-Touch-LCD-3.5 (Rev2.0)** + **Waveshare `3485/485` (`SP3485`)** transceiver (wired per [`docs/HARDWARE.md`](docs/HARDWARE.md)):

- **480×320 landscape LVGL touchscreen UI** (3 tabs: `Control`, `Airflow`, `System`) for power, operating modes (`Away` / `Home` / `Boost`), temperature setpoint, fan speed, SAF/EAF trimmers, boost & humidity settings, live temperatures/RH/bypass, filter runtime, active flags, and alarms.
- **Built-in local Web UI** (ESPHome Web Server v3, grouped controls & telemetry) + **OTA updates** + automatic **Captive Portal** setup AP (`Oxygen-C200E-Setup` at `http://192.168.4.1`) when Wi-Fi is not configured.

### Quick Start

```bash
cp esphome/secrets.yaml.example esphome/secrets.yaml
# Edit esphome/secrets.yaml with your Wi-Fi credentials

uvx esphome run esphome/oxygen-c200e.yaml
```

---

## Key Verified Facts at a Glance

- **Bus:** RS-485 half-duplex, Modbus RTU, **`19200` baud, `8N1`, Slave ID `1`** (zero-based register addressing).
- **Single-register writes work natively:** Both **`FC 0x06`** (Write Single Register) and **`FC 0x10` (qty=1)** work — no 100-register block replay needed. **`FC 0x05`** (Write Single Coil) works for `StartBoost` (`C[73]`) and `StopBoost` (`C[74]`).
- **Firmware validation quirk:** Out-of-range writes return a **normal Modbus ACK** (no exception code) and are **silently ignored** (previous value retained). Always read back after ~150–200 ms to confirm acceptance.
- **Sensors (`FC 0x04` Input Registers):** Temperatures (`TJ` supply, `TL` outdoor, `TA` extract, `TE` exhaust) and humidity (`DR`) are **×0.1 scaled** (`int16` / `uint16`). `SAF`/`EAF` (`I[23]`/`I[24]`) are `0–100%` drive commands; `SAFrpm`/`EAFrpm` (`I[25]`/`I[26]`) are raw tachometer counts (~`4300` at 29%, `~7300` at 60%, `~9360` at 100% — unscaled by pulses/rev).
- **Trimmers (`H[9]` `SAFtrimmer`, `H[10]` `EAFtrimmer`):** Cap the respective fan's drive output (`30–100%`).
- **Safety:** Never write Holding Registers **`89–101`** (`100 = GoToBoot`) or Coils **`71–72`** (`ResetSystem` / `ResetFactory`). Keep `+24V` disconnected and `TP3_V1.1` unplugged while transmitting.

---

## Documentation

| File | Contents |
|---|---|
| **[`docs/Oxygen_C200E_Modbus_Variable_List.pdf`](docs/Oxygen_C200E_Modbus_Variable_List.pdf)** | **14-page print-ready landscape A4 OEM-style manual** (modeled after Systemair SAVECair: all 142 registers grouped by subsystem, verified bounds, hex cheatsheet, live state machine, wiring diagram) |
| **[`docs/MODBUS_PROTOCOL.md`](docs/MODBUS_PROTOCOL.md)** | Full Markdown edition of the SAVECair-format Modbus variable list (generated from the same single source of truth `tools/build_docs.py`) |
| **[`docs/OPERATIONAL_BEHAVIOR.md`](docs/OPERATIONAL_BEHAVIOR.md)** | Live runtime state machine (startup 15 s pre-ventilation, speed ramp, boost coils, 15 s post-ventilation shutdown), full 163 s telemetry log, write/boundary findings, and RS-485 RX pull-up glitch root cause |
| **[`docs/HARDWARE.md`](docs/HARDWARE.md)** | Oxygen C200E `X20` / `TP3_V1.1` 4-wire cable mapping, electrical safety, Waveshare `3485/485` (`SP3485`) transceiver, and Waveshare ESP32-S3-Touch-LCD-3.5 Rev2.0 `J8` test-rig wiring |
| **[`docs/wiring-diagram.svg`](docs/wiring-diagram.svg)** / **[`.png`](docs/wiring-diagram.png)** | Full-resolution physical wiring diagram & `J8` header map |
| **[`docs/c200e_baseline_snapshot.json`](docs/c200e_baseline_snapshot.json)** | Clean read-only baseline dump of Inputs `0–59`, Holdings `0–99`, and Coils `0–104` |

---

## MicroPython Diagnostic & Verification Tools (`tools/`)

Run directly on the ESP32-S3 (flashed with MicroPython, wired per [`docs/HARDWARE.md`](docs/HARDWARE.md)) using `mpremote`:

| Script | Mode | Purpose |
|---|---|---|
| [`tools/probe_c200e.py`](tools/probe_c200e.py) | **Read-only** | Dumps all live sensors, holding registers, and coils with Valtronika names |
| [`tools/snapshot_c200e.py`](tools/snapshot_c200e.py) | **Read-only** | Captures full JSON snapshot of `I[0..59]`, `H[0..99]`, `C[0..104]` |
| [`tools/test_writes_c200e.py`](tools/test_writes_c200e.py) | Safe write (Unit OFF) | Tests `FC 0x10` (qty=1) & `FC 0x06` on `H[1]`/`H[2]`, diffs `H[0..56]`, restores |
| [`tools/verify_limits_c200e.py`](tools/verify_limits_c200e.py) | Safe write (Unit OFF) | Verifies firmware-enforced `[min..max]` ranges on `H[1]`, `H[2]`, `H[9..16]` and restores |
| [`tools/test_live_run_c200e.py`](tools/test_live_run_c200e.py) | Live run (~163 s) | Captures full start (`H[0]=1`) → speed `30→60` → `StartBoost`/`StopBoost` → shutdown (`H[0]=0`) |
| [`tools/build_docs.py`](tools/build_docs.py) | Host Python | Regenerates [`docs/MODBUS_PROTOCOL.md`](docs/MODBUS_PROTOCOL.md) and [`docs/Oxygen_C200E_Modbus_Variable_List.pdf`](docs/Oxygen_C200E_Modbus_Variable_List.pdf) |

Example (read-only live dump):

```bash
uvx mpremote connect /dev/cu.usbmodem2101 run tools/probe_c200e.py
```
