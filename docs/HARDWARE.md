# Oxygen X-Air C200E — Hardware & RS-485 Interface Guide

This document describes the physical RS-485 bus on the **Oxygen X-Air C200E** mainboard, the original **Valtronika `TP3_V1.1`** 4-wire panel cable, and the verified ESP32-S3 + RS-485 hardware test rig used to communicate with the unit.

![Oxygen X-Air C200E RS-485 Wiring Diagram](wiring-diagram.svg)

*(High-resolution PNG also available at [`docs/wiring-diagram.png`](wiring-diagram.png).)*

---

## 1. Oxygen X-Air C200E Bus (`X20` / `TP3_V1.1` Cable)

- **Mainboard:** UAB Valtronika `PRV_MODBUS VERSIJA 1.30` (S/N `2023/11`, build `130`; vendor-confirmed Modbus RTU `19200` baud, `8-N-1`, Slave ID `1`)
- **Wall panel:** `VTsistema.com TP3_V1.1` (DWIN 3.5" display `DMT32240M035_03WT` + MCU + onboard RS-485 transceiver `IC2`; vendor-confirmed panel ID `1`)
- **Connector on TP3:** 4-pin blue header (`HE1402`)

### 4-Wire Cable Mapping (Verified on `TP3_V1.1` PCB)

| Wire Color | TP3 Position | Signal | Connection to External RS-485 Master |
|---|---|---|---|
| **Red** | Outer pin | **`+24V` DC power** (feeds TP3 `EL030` polyfuse & 35V buck input) | **DO NOT CONNECT — insulate / tape off** |
| **Yellow** | Middle pin | **RS-485 `A` / `B`** (routes directly to TP3 transceiver `IC2`) | Connect to RS-485 `A` or `B` *(swapping A/B is safe)* |
| **Green** | Middle pin | **RS-485 `B` / `A`** (routes directly to TP3 transceiver `IC2`) | Connect to RS-485 `B` or `A` *(swapping A/B is safe)* |
| **Black** | Outer pin | **Reference `GND` (`0V`)** | Connect to common `GND` of RS-485 transceiver |

> **Electrical Safety Rules:**
> 1. **Never connect `+24V` (Red) to an ESP32 or 3.3V/5V RS-485 module.** Always verify `+24V` vs `0V GND` polarity with a multimeter before connecting `GND`.
> 2. **Disconnect `TP3_V1.1` from the bus before transmitting.** Modbus RTU over half-duplex RS-485 supports only one master; TP3 polls continuously on Slave ID `1`.
> 3. **Ground-loop precaution (non-isolated transceiver):** During initial bench testing with a USB-connected laptop, run the laptop on battery (unplugged from mains) or use an isolated RS-485 transceiver.

---

## 2. RS-485 Transceiver: Waveshare `3485/485` Board

Waveshare manufactures two variants on the same `3485/485` PCB silkscreen — check the 8-pin IC behind the blue screw terminal:

- **`SP3485` / `MAX3485` (3.3V — verified on this setup):** Power `VCC` from `3V3`. All TTL pins (`RO`, `DI`, `RSE`) are directly 3.3V-safe for ESP32-S3.
- **`SP485` / `MAX485` (5V):** Power `VCC` from `5V`, and add a voltage divider (`1 kΩ` series + `2 kΩ` to `GND`) or level shifter on **`RO → MCU RX`** because ESP32-S3 GPIOs are **not** 5V-tolerant.

### Half-Duplex Direction Control (`RSE`) & RX Pull-Up Requirement

- `RSE` ties `DE` (Driver Enable, active HIGH) and `/RE` (Receiver Enable, active LOW) together:
  - `RSE = LOW` → Receive mode (idle default)
  - `RSE = HIGH` → Transmit mode
- **Critical hardware note:** Because `/RE` goes HIGH during TX, the `SP3485` puts `RO` into high-impedance (tri-state) while transmitting. Without a pull-up on the MCU's RX pin, a brief floating glitch on `RSE` release (`HIGH → LOW`) causes spurious `0xFF` / `0xC5` leading bytes before replies.
  - **Fix (verified):** Enable the MCU's internal pull-up on UART RX (`Pin(18, Pin.IN, Pin.PULL_UP)` *before* UART init, or a 10 kΩ external pull-up to 3.3V), and release `RSE` immediately after `uart.flush()`.
  - Optional: a `10 kΩ` pull-down resistor from `RSE` to `GND` holds the transceiver in receive mode while the MCU boots.

---

## 3. Reference Test Rig: Waveshare ESP32-S3-Touch-LCD-3.5 (Rev2.0)

Board hardware: ESP32-S3R8 (16 MB quad flash, 8 MB octal PSRAM, USB-Serial/JTAG), 3.5" 320×480 ST7796 IPS LCD, FT6336 touch, TCA9554 I/O expander, AXP2101 PMIC.

### Verified `J8` 2×16 Header Connections

Do **not** use `GPIO1–GPIO8` on this board (used onboard by ST7796 SPI LCD, backlight `GPIO6`, and I²C `GPIO7/8`). The following three GPIOs route only to the unpopulated DVP camera connector `J2` and `J8`, leaving all onboard peripherals free:

| Waveshare `J8` Pin | Physical Location (Back of Board, USB-C on Left) | ESP32-S3 Signal | Connects to Waveshare `3485/485` |
|---|---|---|---|
| **Pin 16** | Inner row (near silkscreen), **8th from left** | `GPIO17` | `DI` (UART1 TX) |
| **Pin 18** | Inner row (near silkscreen), **9th from left** | `GPIO18` *(with internal pull-up)* | `RO` (UART1 RX) |
| **Pin 23** | Outer row (near bottom edge), **5th from right** | `GPIO48` | `RSE` (`DE+RE`) |
| **Pin 29** | Outer row (near bottom edge), **2nd from right** | `GND` | `GND` (shared with C200E bus `GND`) |
| **Pin 31** | Outer row (near bottom edge), **1st from right** | `3V3` | `VCC` (`SP3485` 3.3V) |
