# Oxygen X-Air C200E — Modbus Variable List & Protocol Reference

> Empirically verified Modbus RTU variable list for **Oxygen X-Air C200E** (UAB Valtronika mainboard `PRV_MODBUS VERSIJA 1.30`, S/N `2023/11`, build `130`, unique SN `5137`; originally paired with `TP3_V1.1` wall panel). Formatted in the Systemair SAVECair functional-subsystem layout.

## 1. Information

MODBUS RTU is a serial master/slave communication protocol operating over half-duplex RS-485. On the Oxygen X-Air C200E, the mainboard (`X20` / TP3 bus) acts as the Modbus **Slave** (ID `1`), and the wall panel (`TP3_V1.1`) or an external controller acts as the single Modbus **Master**.

### Serial & Bus Parameters

| Parameter | Value | Notes |
|---|---|---|
| Physical layer | RS-485 half-duplex (`A`, `B`, `GND`) | Isolate `+24V` (Red); disconnect `TP3_V1.1` before TX |
| Baud rate / Framing | **`19200` baud, `8-N-1`** | Binary RTU + CRC-16/Modbus (LSB first) |
| Slave ID | **`1`** | Matches Valtronika factory spec (mainboard ID `1`, `TP3_V1.1` panel ID `1`) |
| Supported Function Codes | `0x01`, `0x02`, `0x03`, `0x04`, `0x05`, `0x06`, `0x10` | Both `FC 0x06` and `FC 0x10 (qty=1)` verified live |

### MODBUS Register Tables & Zero-Based Addressing

| Reference | Type | Access | Function Codes | Description |
|---|---|---|---|---|
| `0x` | Coil | R / W | `0x01` (Read), `0x05` (Write Single) | Single-bit status, alarms, warnings, triggers, config flags |
| `3x` | Input Register | R | `0x04` (Read) | 16-bit read-only sensors, PID outputs, fan outputs/RPM, firmware info |
| `4x` | Holding Register | R / W | `0x03` (Read), `0x06` / `0x10` (Write) | 16-bit setpoints, limits, timers, PID gains, unit configuration |

**NOTE — Zero-based register addressing:** Register numbers in this document (`0x0000`, `3x0000`, `4x0000`) are **zero-based raw wire addresses** (`0` = wire address `0x0000`, NOT 40001 notation). For example, `4x0001` (`REG_FAN_SPEED`) is sent on the wire as address `0x0001`.

**NOTE — Firmware write validation (silent rejection):** When an out-of-range value is written to a Holding Register via `FC 0x06`, the C200E returns a **normal Modbus ACK** (no exception `0x03`) and **silently discards** the write, keeping the previous register value. Controllers must enforce `[Min, Max]` client-side and read back after `~150–200 ms`.

### Table of Contents

1. Information
2. Unit Operation & User Modes
3. Airflow & Fan Control
4. Temperature & Thermal PID Control
5. Bypass Control
6. Humidity & Anti-Condensation Control
7. Frost Protection & Defrost
8. Filter Management
9. Optional Pressure Sensors & Unit Hardware Configuration
10. Alarms
11. System Identity, Service Mode & Restricted Registers
12. Verified Raw Hex Command Cheatsheet
13. Operational Behavior & Hardware Reference

## 2. Unit Operation & User Modes

Primary power control, operational state flags, boost mode, security/away mode, and season indicator.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_UNIT_ON_OFF` | `4x0000` | Holding | 0 | 1 | 0: Off / 1: On | Main unit start/stop command | Valtronika: On/Off. [Verified live] Triggers 15 s pre-ventilation on start and ~15 s post-ventilation on stop. Baseline: 0. | 1 |
| `REG_UNIT_WORKING` | `0x0000` | Coil | 0 | 1 | 0: Stopped / 1: Running | Unit actively running status | Valtronika: Working. [Verified live] Asserts ~10 s after REG_UNIT_ON_OFF=1; remains 1 during shutdown cool-down spin. | 1 |
| `REG_MODE_SUMMER_SEASON` | `0x0014` | Coil | 0 | 1 | 0: Winter / 1: Summer | Active seasonal operating mode | Valtronika: SummerSeason. Baseline: 0. | 1 |
| `REG_BOOST_ENABLED` | `4x0011` | Holding | 0 | 1 | 0: Disabled / 1: Enabled | Enable or disable Boost function | Valtronika: BoostEnabled. [Verified bounds: 0..1; 2 rejected]. Baseline: 1. | 1 |
| `REG_BOOST_SPEED` | `4x0012` | Holding | 30 | 100 | 1 (%) | Target ventilation speed during Boost mode | Valtronika: BoostSpeed. [Verified bounds: 30..100; 29/101 rejected]. Subject to SAF/EAF trimmers. Baseline: 100. | 1 |
| `REG_BOOST_TIMER` | `4x0013` | Holding | 1 | 60 | 1 (min) | Boost mode duration in minutes | Valtronika: BoostTimer. [Verified bounds: 1..60; 0/61 rejected]. Baseline: 15. | 1 |
| `REG_BOOST_ACTIVE` | `0x0008` | Coil | 0 | 1 | 0: Inactive / 1: Active | Indicates Boost mode is currently running | Valtronika: BoostOn. [Verified live] Asserts on REG_CMD_START_BOOST; clears ~5-10 s after REG_CMD_STOP_BOOST. | 1 |
| `REG_CMD_START_BOOST` | `0x0073` | Coil | 0 | 1 | Write 0xFF00 (FC 0x05) | Command trigger to start Boost mode | Valtronika: StartBoost. [Verified live via FC 0x05] Ramps fans to REG_BOOST_SPEED. | 1 |
| `REG_CMD_STOP_BOOST` | `0x0074` | Coil | 0 | 1 | Write 0xFF00 (FC 0x05) | Command trigger to cancel Boost mode | Valtronika: StopBoost. [Verified live via FC 0x05] Returns fans to REG_FAN_SPEED. | 1 |
| `REG_SECURITY_SPEED` | `4x0014` | Holding | 30 | 100 | 1 (%) | Target ventilation speed when Security mode is active | Valtronika: SecuritySpeed. [Verified bounds: 30..100; 29/101 rejected]. Baseline: 30. | 1 |
| `REG_SECURITY_ACTIVE` | `0x0007` | Coil | 0 | 1 | 0: Inactive / 1: Active | Indicates Security / away mode is active | Valtronika: SecurityOn. Baseline: 0. | 1 |
| `REG_CO2_ACTIVE` | `0x0009` | Coil | 0 | 1 | 0: Inactive / 1: Active | Indicates CO2 demand boost is active | Valtronika: CO2On. Baseline: 0. | 1 |
| `REG_PREVENTILATION_TIME` | `4x0040` | Holding |  |  | 1 (s) | Pre-ventilation delay before fans spin up after start | Valtronika: PreVentilationTime (marked Reserved in xls, active in firmware!). [Verified live: 15 s hold before RPM > 0]. Baseline: 15. | 1 |

## 3. Airflow & Fan Control

Ventilation speed setpoint, supply/exhaust fan trimmers, live fan drive commands, tachometer readings, dampers, and fan enable flags.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_FAN_SPEED` | `4x0001` | Holding | 0 | 100 | 1 (%) | Main user ventilation speed setpoint | Valtronika: FanSpeed. [Verified bounds: 0..100; 101 rejected]. TP3 UI restricts to 30..100%; firmware allows 0..29. Baseline: 30. | 1 |
| `REG_FAN_SAF_TRIMMER` | `4x0009` | Holding | 30 | 100 | 1 (%) | Supply Air Fan (SAF) balance / upper drive ceiling | Valtronika: SAFtrimmer. [Verified bounds: 30..100; 29/101 rejected]. [Verified live] Caps REG_OUTPUT_SAF even at FanSpeed=60 or Boost=100. Baseline: 30. | 1 |
| `REG_FAN_EAF_TRIMMER` | `4x0010` | Holding | 30 | 100 | 1 (%) | Exhaust Air Fan (EAF) balance / upper drive ceiling | Valtronika: EAFtrimmer. [Verified bounds: 30..100; 29/101 rejected]. Baseline: 100. | 1 |
| `REG_OUTPUT_SAF` | `3x0023` | Input | 0 | 100 | 1 (%) | Live Supply Air Fan (intake) drive output command | Valtronika: SAF. [Verified live] 0 when off; 29 at 30% target (capped by SAFtrimmer=30). | 1 |
| `REG_OUTPUT_EAF` | `3x0024` | Input | 0 | 100 | 1 (%) | Live Exhaust Air Fan drive output command | Valtronika: EAF. [Verified live] 0 when off; 29 at 30%, 60 at 60%, 100 during Boost (EAFtrimmer=100). | 1 |
| `REG_SENSOR_RPM_SAF` | `3x0025` | Input | 0 |  | raw tach | Supply Air Fan tachometer reading (unscaled) | Valtronika: SAFrpm. [Verified live] ~4285-4577 at SAF=29%. Likely raw tach pulses/min (e.g. 3 pulses/rev -> ~1450 RPM); do not label as direct RPM without motor spec. | 1 |
| `REG_SENSOR_RPM_EAF` | `3x0026` | Input | 0 |  | raw tach | Exhaust Air Fan tachometer reading (unscaled) | Valtronika: EAFrpm. [Verified live] ~4285 at 29%, ~7300 at 60%, ~9360 at 100%. Likely raw tach pulses/min. | 1 |
| `REG_FAN_SAF_ENABLED` | `0x0088` | Coil | 0 | 1 | 0: Disabled / 1: Enabled | Supply fan enabled in unit configuration | Valtronika: SAF Enabled. Baseline: 1. | 1 |
| `REG_FAN_EAF_ENABLED` | `0x0089` | Coil | 0 | 1 | 0: Disabled / 1: Enabled | Exhaust fan enabled in unit configuration | Valtronika: EAF Enabled. Baseline: 1. | 1 |
| `REG_DAMPER_IN_OPEN` | `0x0004` | Coil | 0 | 1 | 0: Closed / 1: Open | Intake air damper open command status | Valtronika: InDampOpen (Modbus-only in xls). [Verified live] Asserts immediately on REG_UNIT_ON_OFF=1; clears at full stop. | 1 |
| `REG_OUTPUT_INPUT_DAMPER` | `3x0029` | Input | 0 | 100 | 1 (%) | Input damper analog position / status | Valtronika: InputDamper (Modbus-only in xls). Stayed 0 during live run; use REG_DAMPER_IN_OPEN. | 1 |
| `REG_CFG_MOTOR_TYPE` | `4x0041` | Holding |  |  | enum | Configured EC fan motor type | Valtronika: MotorType (Reserved in xls). Baseline: 2. | 1 |

## 4. Temperature & Thermal PID Control

Supply air temperature setpoint, duct temperature sensors, heater states, and PID controller outputs & tuning gains.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_TEMP_SETPOINT` | `4x0002` | Holding | 0 | 50 | 1 (°C) | Target supply air temperature setpoint | Valtronika: SetPoint. [Verified bounds: 0..50; 51+ rejected]. Whole degrees C (Factor=1, NOT x10). Baseline: 20. | 1 |
| `REG_SENSOR_TJ_SUPPLY` | `3x0000` | Input | -400 | 800 | 0.1 (°C) | Supply air temperature sensor (after heat exchanger/heater, to rooms) | Valtronika: TJ. [Verified live] Signed int16 x 0.1 C. Observed 20.5-21.0 C during run. | 0.1 |
| `REG_SENSOR_TL_OUTDOOR` | `3x0001` | Input | -400 | 800 | 0.1 (°C) | Outdoor intake air temperature sensor (Lithuanian: Lauko) | Valtronika: TL. [Verified live] Signed int16 x 0.1 C. Dropped 16.3 -> 9.7 C as outdoor air flowed in. | 0.1 |
| `REG_SENSOR_TA_EXTRACT` | `3x0002` | Input | -400 | 800 | 0.1 (°C) | Extract / indoor return air temperature sensor (Lithuanian: Aplinkos) | Valtronika: TA. [Verified live] Signed int16 x 0.1 C. Held steady at 19.5-19.6 C. | 0.1 |
| `REG_SENSOR_TE_EXHAUST` | `3x0004` | Input | -400 | 800 | 0.1 (°C) | Exhaust air temperature sensor (after heat exchanger, to outdoors) | Valtronika: TE. [Verified live] Signed int16 x 0.1 C. Dropped 17.6 -> 15.9 C during run. | 0.1 |
| `REG_SENSOR_TV_WATER` | `3x0005` | Input | -400 | 800 | 0.1 (°C) | Water-coil / heater temperature sensor | Valtronika: TV. Constant 500 (50.0 C) on electric-heater C200E (unused water sensor). | 0.1 |
| `REG_SENSOR_EXT_SUPPLY` | `3x0006` | Input | -400 | 800 | 0.1 (°C) | External supply duct temperature sensor | Valtronika: ExternalSupplySensor. Signed int16 x 0.1 C. Reads -671 (0xFD61 = -67.1 C) when open/disconnected. | 0.1 |
| `REG_SENSOR_EXT_SUPPLY_DETECTED` | `0x0090` | Coil | 0 | 1 | 0: Absent / 1: Detected | Indicates whether external supply temperature sensor is connected | Valtronika: ExternalSupplySensorDetected (Changed in xls). Baseline: 0. | 1 |
| `REG_HEATER_ON` | `0x0001` | Coil | 0 | 1 | 0: Off / 1: On | Post-heater active status | Valtronika: HeaterOn. Baseline: 0. | 1 |
| `REG_PREHEATER_ON` | `0x0002` | Coil | 0 | 1 | 0: Off / 1: On | Pre-heater active status | Valtronika: PreHeaterOn. Baseline: 0. | 1 |
| `REG_COMFORT_WITH_PREHEATER` | `0x0091` | Coil | 0 | 1 | 0: Disabled / 1: Enabled | Allow pre-heater to assist comfort temperature regulation | Valtronika: ComfortWithPreheater. Baseline: 0. | 1 |
| `REG_PID_MAIN_OUT` | `3x0019` | Input | 0 | 100 | 1 (%) | Main thermal controller PID output | Valtronika: MainPidOutput. [Verified live] 0 idle; 75 while running. | 1 |
| `REG_PID_HEATER_OUT` | `3x0020` | Input | 0 | 100 | 1 (%) | Post-heater PID output | Valtronika: HeaterPidOutput. Baseline: 0. | 1 |
| `REG_PID_PREHEATER_OUT` | `3x0031` | Input | 0 | 100 | 1 (%) | Pre-heater PID output | Valtronika: PreheaterPidOutput. Baseline: 0. | 1 |
| `REG_PID_CHILLER_OUT` | `3x0022` | Input | 0 | 100 | 1 (%) | Chiller PID output | Valtronika: ChillerPidOutput. Baseline: 0. | 1 |
| `REG_PID_SLOW_OUT` | `3x0032` | Input | 0 | 100 | 1 (%) | Slow thermal loop PID output | Valtronika: SlowPidOutput. Baseline: 0. | 1 |
| `REG_NTC_BETA_KOEF` | `4x0017` | Holding |  |  | 1 (K) | NTC thermistor Beta coefficient for temperature sensors | Valtronika: BetaKoef. Standard 10k NTC curve (3977 K). Baseline: 3977. | 1 |
| `REG_PID_MAIN_KP` | `4x0018` | Holding |  |  | 1 | Main PID proportional gain (Kp) | Valtronika: MainPid.Kp (Reserved in xls). Baseline: 10. | 1 |
| `REG_PID_MAIN_KI` | `4x0019` | Holding |  |  | 1 | Main PID integral gain (Ki) | Valtronika: MainPid.Ki (Reserved in xls). Baseline: 8. | 1 |
| `REG_PID_HEAT_KP` | `4x0020` | Holding |  |  | 1 | Post-heater PID proportional gain (Kp) | Valtronika: HeatPid.Kp. Baseline: 30. | 1 |
| `REG_PID_HEAT_KI` | `4x0021` | Holding |  |  | 1 | Post-heater PID integral gain (Ki) | Valtronika: HeatPid.Ki. Baseline: 10. | 1 |
| `REG_PID_PHEAT_KP` | `4x0022` | Holding |  |  | 1 | Pre-heater PID proportional gain (Kp) | Valtronika: PheatPid.Kp. Baseline: 100. | 1 |
| `REG_PID_PHEAT_KI` | `4x0023` | Holding |  |  | 1 | Pre-heater PID integral gain (Ki) | Valtronika: PheatPid.Ki. Baseline: 50. | 1 |
| `REG_PID_EXCHANGER_KP` | `4x0024` | Holding |  |  | 1 | Heat exchanger PID proportional gain (Kp) | Valtronika: ExchangerPid.Kp. Baseline: 10. | 1 |
| `REG_PID_EXCHANGER_KI` | `4x0025` | Holding |  |  | 1 | Heat exchanger PID integral gain (Ki) | Valtronika: ExchangerPid.Ki. Baseline: 10. | 1 |
| `REG_PID_SLOW_KP` | `4x0026` | Holding |  |  | 1 | Slow PID proportional gain (Kp) | Valtronika: SlowPid.Kp. Baseline: 160. | 1 |
| `REG_PID_SLOW_KI` | `4x0027` | Holding |  |  | 1 | Slow PID integral gain (Ki) | Valtronika: SlowPid.Ki. Baseline: 20. | 1 |

## 5. Bypass Control

Heat-exchanger bypass damper state, modulation position, PID output, and stepper-bypass configuration.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_BYPASS_OPEN` | `0x0003` | Coil | 0 | 1 | 0: Closed / 1: Open | Bypass open indicator | Valtronika: ByPassOpen. Baseline: 0. | 1 |
| `REG_OUTPUT_BYPASS` | `3x0030` | Input | 0 | 100 | 1 (%) | Bypass damper position | Valtronika: Bypas. [Verified live] 100 idle; modulates 95-100 during run. | 1 |
| `REG_PID_BYPASS_OUT` | `3x0021` | Input | 0 | 100 | 1 (%) | Bypass PID controller output | Valtronika: BypasPidOutput. [Verified live] Engages to 98 at ~35 s after unit start. | 1 |
| `REG_STEPPER_BYPASS_CONNECTED` | `0x0013` | Coil | 0 | 1 | 0: No / 1: Yes | Indicates stepper bypass actuator is detected | Valtronika: StepperBypassConnected. Baseline: 0. | 1 |
| `REG_STEPPER_BYPASS_ENABLED` | `0x0092` | Coil | 0 | 1 | 0: Disabled / 1: Enabled | Enable stepper-motor bypass control | Valtronika: StepperBypassEnabled. Baseline: 1. | 1 |
| `REG_STEPPER_BYPASS_DIR` | `0x0093` | Coil | 0 | 1 | 0: Normal / 1: Reversed | Stepper bypass motor rotation direction | Valtronika: StepperBypassDirrection. Baseline: 0. | 1 |
| `REG_STEPPER_BYPASS_SP_REV` | `0x0094` | Coil | 0 | 1 | 0: Normal / 1: Reversed | Reverse stepper bypass setpoint polarity | Valtronika: StepperSetPointReverse. Baseline: 0. | 1 |
| `REG_STEPPER_BYPASS_MAX_POS` | `4x0054` | Holding |  |  | steps | Stepper bypass calibrated maximum step position | Valtronika: StepperBypassmaxPosition. Baseline: 0. | 1 |
| `REG_STEPPER_BYPASS_POS` | `4x0055` | Holding |  |  | steps | Stepper bypass current step position | Valtronika: StepperBypassPosition. Baseline: 0. | 1 |
| `REG_STEPPER_BYPASS_SP` | `4x0056` | Holding |  |  | 1 | Stepper bypass Modbus setpoint | Valtronika: mbhStepperBypassSetpoint. Baseline: 0. | 1 |

## 6. Humidity & Anti-Condensation Control

Relative humidity sensing, automatic humidity boost settings, and anti-condensation suction logic.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_SENSOR_DR_HUMIDITY` | `3x0003` | Input | 0 | 1000 | 0.1 (% RH) | Extract air relative humidity sensor (Lithuanian: Drėgmė) | Valtronika: DR. [Verified live] uint16 x 0.1% RH. Observed 49.3-55.2%. | 0.1 |
| `REG_HUMIDITY_ACTIVE` | `0x0010` | Coil | 0 | 1 | 0: Inactive / 1: Active | Indicates humidity-triggered ventilation boost is active | Valtronika: HumidytiOn. Baseline: 0. | 1 |
| `REG_HUMIDITY_ENABLED` | `4x0015` | Holding | 0 | 1 | 0: Disabled / 1: Enabled | Enable automatic humidity boost control | Valtronika: HumidityEnabled. [Verified bounds: 0..1; 2 rejected]. Baseline: 0. | 1 |
| `REG_HUMIDITY_LEVEL` | `4x0016` | Holding | 30 | 90 | 1 (% RH) | Relative humidity threshold that triggers humidity boost | Valtronika: HumidityLevel. [Verified bounds: 30..90; 29/91 rejected]. Baseline: 70. | 1 |
| `REG_ANTICONDENS_ACTIVE` | `0x0011` | Coil | 0 | 1 | 0: Inactive / 1: Active | Anti-condensation protection armed / active | Valtronika: AntiCondensActive. [Verified live] Briefly pulsed 1 during shutdown transition. | 1 |
| `REG_ANTICONDENS_WORKING` | `0x0012` | Coil | 0 | 1 | 0: Idle / 1: Executing | Anti-condensation suction cycle currently executing | Valtronika: AntiCondensWorking. Baseline: 0. | 1 |
| `REG_CRITICAL_ROOM_DR` | `4x0048` | Holding |  |  | 1 (% RH) | Critical room humidity threshold for anti-condensation | Valtronika: CriticalRoomDR. Baseline: 50. | 1 |
| `REG_CONDENS_SUCTION_LEVEL` | `4x0049` | Holding |  |  | 1 (%) | Fan speed level used during condensation suction | Valtronika: CondensationSuctionLevel. Baseline: 100. | 1 |
| `REG_CONDENS_SUCTION_TIME` | `4x0050` | Holding |  |  | 1 | Duration of condensation suction pulse | Valtronika: CondensationSuctionTime. Baseline: 2. | 1 |
| `REG_CONDENS_SUCTION_EXEC` | `4x0051` | Holding |  |  | 1 | Condensation suction execution interval | Valtronika: CondensationSuctionExecution. Baseline: 120. | 1 |
| `REG_CONDENS_SUCTION_DEFROST` | `4x0053` | Holding |  |  | 1 | Condensation suction execution parameter during defrost | Valtronika: CondensationSuctionExecutionInDefrost. Baseline: 15. | 1 |

## 7. Frost Protection & Defrost

Heat-exchanger freeze protection status flags, defrost cycle parameters, and low-temperature safety thresholds.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_ANTIFROST_ACTIVE` | `0x0005` | Coil | 0 | 1 | 0: Inactive / 1: Active | Antifrost protection active | Valtronika: AntiFrost. Baseline: 0. | 1 |
| `REG_DEFROST_ACTIVE` | `0x0006` | Coil | 0 | 1 | 0: Inactive / 1: Active | Defrost cycle currently active | Valtronika: DeFrostOn. Baseline: 0. | 1 |
| `REG_ANTIFROST_T0_DIFF` | `4x0028` | Holding |  |  | 0.1 (°C)? | Antifrost temperature differential threshold | Valtronika: T0diff. Baseline: 50. | 1 |
| `REG_ANTIFROST_EFFICIENCY_LVL` | `4x0029` | Holding |  |  | 1 (%) | Heat-recovery efficiency threshold for antifrost detection | Valtronika: EfficiencyLevel. Baseline: 65. | 1 |
| `REG_DEFROST_TIME` | `4x0030` | Holding |  |  | 1 | Defrost cycle duration | Valtronika: DefrosTime. Baseline: 60. | 1 |
| `REG_DEFROST_FAN_LEVEL` | `4x0052` | Holding |  |  | 1 (%) | Supply fan reduction level during defrost | Valtronika: DefrostFanLevel. Baseline: 10. | 1 |
| `REG_CRITICAL_TEMP` | `4x0031` | Holding |  |  | 1 (°C) | Critical low-temperature protection threshold | Valtronika: CriticalTemperature (Reserved in xls). Baseline: 10. | 1 |
| `REG_ALARM_TEMP` | `4x0032` | Holding |  |  | 1 (°C) | Low-temperature alarm threshold | Valtronika: AlarmTemperature (Reserved in xls). Baseline: 5. | 1 |

## 8. Filter Management

Elapsed runtime counters, class-based filter replacement intervals, warning flags, and filter reset triggers.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_FILTER_SAF_HOURS` | `3x0027` | Input | 0 |  | 1 (h) | Supply air filter elapsed operating hours | Valtronika: SAFfilterCurrent. Units confirmed hours via class timers (4464/2976/1488 h = 186/124/62 days). Baseline: 2. | 1 |
| `REG_FILTER_EAF_HOURS` | `3x0028` | Input | 0 |  | 1 (h) | Exhaust air filter elapsed operating hours | Valtronika: EAFfilterCurrent. Baseline: 2. | 1 |
| `REG_WARN_SAF_FILTER` | `0x0049` | Coil | 0 | 1 | 0: OK / 1: Replace | Supply filter replacement warning | Valtronika: SAFFilter. Baseline: 0. | 1 |
| `REG_WARN_EAF_FILTER` | `0x0050` | Coil | 0 | 1 | 0: OK / 1: Replace | Exhaust filter replacement warning | Valtronika: EAFFilter. Baseline: 0. | 1 |
| `REG_CMD_RESET_SAF_FILTER` | `0x0069` | Coil | 0 | 1 | Write 0xFF00 (FC 0x05) | Reset supply filter runtime counter | Valtronika: ResetSAFFilter. Not triggered during tests to preserve baseline. | 1 |
| `REG_CMD_RESET_EAF_FILTER` | `0x0070` | Coil | 0 | 1 | Write 0xFF00 (FC 0x05) | Reset exhaust filter runtime counter | Valtronika: ResetEAFFilter. Not triggered during tests to preserve baseline. | 1 |
| `REG_FILTER_CLASS3_TIMER` | `4x0042` | Holding |  |  | 1 (h) | Replacement interval for filter class 3 (G3/G4) | Valtronika: FilterClass3Timer. Baseline: 4464 h (186 days). | 1 |
| `REG_FILTER_CLASS5_TIMER` | `4x0043` | Holding |  |  | 1 (h) | Replacement interval for filter class 5 (M5) | Valtronika: FilterClass5Timer. Baseline: 2976 h (124 days). | 1 |
| `REG_FILTER_CLASS7_TIMER` | `4x0044` | Holding |  |  | 1 (h) | Replacement interval for filter class 7 (F7) | Valtronika: FilterClass7Timer. Baseline: 1488 h (62 days). | 1 |
| `REG_FILTER_SAF_CLASS` | `4x0045` | Holding |  |  | enum | Installed supply filter class index | Valtronika: SAFfilterClass. Baseline: 2. | 1 |
| `REG_FILTER_EAF_CLASS` | `4x0046` | Holding |  |  | enum | Installed exhaust filter class index | Valtronika: EAFfilterClass. Baseline: 0. | 1 |

## 9. Optional Pressure Sensors & Unit Hardware Configuration

Pressure sensor inputs (not fitted on C200E) and factory-configured hardware component types.

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_SENSOR_PSUPPLY` | `3x0007` | Input |  |  |  | Supply duct pressure sensor | Valtronika: Psupply (Modbus-only in xls). Reads 0 on C200E (not fitted). | 1 |
| `REG_SENSOR_PEXTRACT` | `3x0008` | Input |  |  |  | Extract duct pressure sensor | Valtronika: Pextract (Modbus-only in xls). Reads 0 on C200E (not fitted). | 1 |
| `REG_CFG_PUMP_DELAY` | `4x0033` | Holding |  |  |  | Water-coil circulation pump stop delay | Valtronika: PumpDelay (Reserved in xls). Baseline: 10. | 1 |
| `REG_CFG_PUMP_EXERCISE` | `4x0034` | Holding |  |  |  | Water-coil circulation pump exercise interval | Valtronika: PumpExercise (Reserved in xls). Baseline: 10. | 1 |
| `REG_CFG_PREHEATER_TYPE` | `4x0035` | Holding |  |  | enum | Configured pre-heater hardware type | Valtronika: PreheaterType (Reserved in xls). Baseline: 1 (electric). | 1 |
| `REG_CFG_HEATER_TYPE` | `4x0036` | Holding |  |  | enum | Configured post-heater hardware type | Valtronika: HeaterType (Reserved in xls). Baseline: 1 (electric). | 1 |
| `REG_CFG_EXCHANGER_TYPE` | `4x0037` | Holding |  |  | enum | Configured heat exchanger type | Valtronika: ExchangerType (Reserved in xls). Baseline: 1. | 1 |
| `REG_CFG_CHILLER_TYPE` | `4x0038` | Holding |  |  | enum | Configured chiller type | Valtronika: ChillerType (Reserved in xls). Baseline: 1. | 1 |
| `REG_CFG_UNIT_TYPE` | `4x0039` | Holding |  |  | enum | Configured ventilation unit model type | Valtronika: UnitType (Reserved in xls). Baseline: 1. | 1 |
| `REG_INTERNAL_COUNTER` | `4x0047` | Holding |  |  | ticks (~1 Hz) | Autonomous internal firmware counter / timer | Valtronika: reserved. [Verified live] Observed incrementing ~1/sec autonomously (12 -> 51 -> 66 -> 75). Do not write. | 1 |

## 10. Alarms

Master summary alarm and individual sensor, fan, heater, and fire fault coils (all read-only via FC 0x01).

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_ALARM_GLOBAL` | `0x0029` | Coil | 0 | 1 | 0: OK / 1: Alarm | Master summary alarm (set if any alarm below is active) | Valtronika: GlobalAlarm. Baseline: 0. | 1 |
| `REG_ALARM_SENSOR_TJ` | `0x0030` | Coil | 0 | 1 | 0: OK / 1: Fault | Supply temperature sensor (TJ) fault | Valtronika: TJ. Baseline: 0. | 1 |
| `REG_ALARM_SENSOR_TL` | `0x0031` | Coil | 0 | 1 | 0: OK / 1: Fault | Outdoor temperature sensor (TL) fault | Valtronika: TL. Baseline: 0. | 1 |
| `REG_ALARM_SENSOR_TA` | `0x0032` | Coil | 0 | 1 | 0: OK / 1: Fault | Extract temperature sensor (TA) fault | Valtronika: TA. Baseline: 0. | 1 |
| `REG_ALARM_SENSOR_DR` | `0x0033` | Coil | 0 | 1 | 0: OK / 1: Fault | Humidity sensor (DR) fault | Valtronika: DR. Baseline: 0. | 1 |
| `REG_ALARM_SENSOR_TE` | `0x0034` | Coil | 0 | 1 | 0: OK / 1: Fault | Exhaust temperature sensor (TE) fault | Valtronika: TE. Baseline: 0. | 1 |
| `REG_ALARM_SENSOR_TV` | `0x0035` | Coil | 0 | 1 | 0: OK / 1: Fault | Water/heater temperature sensor (TV) fault | Valtronika: TV. Baseline: 0. | 1 |
| `REG_ALARM_SAF_RPM` | `0x0036` | Coil | 0 | 1 | 0: OK / 1: Fault | Supply fan tachometer / stall alarm | Valtronika: SAFrpm. Baseline: 0. | 1 |
| `REG_ALARM_EAF_RPM` | `0x0037` | Coil | 0 | 1 | 0: OK / 1: Fault | Exhaust fan tachometer / stall alarm | Valtronika: EAFrpm. Baseline: 0. | 1 |
| `REG_ALARM_PREHEATER` | `0x0038` | Coil | 0 | 1 | 0: OK / 1: Fault | Pre-heater overheat / safety fault | Valtronika: PreHeater. Baseline: 0. | 1 |
| `REG_ALARM_FIRE` | `0x0039` | Coil | 0 | 1 | 0: OK / 1: Alarm | External fire alarm input triggered | Valtronika: FireAlarm. Baseline: 0. | 1 |
| `REG_ALARM_EXT_SUPPLY` | `0x0040` | Coil | 0 | 1 | 0: OK / 1: Fault | External supply temperature sensor fault | Valtronika: ExternalSupplySensor. Baseline: 0. | 1 |

## 11. System Identity, Service Mode & Restricted Registers

Device serial/firmware identification, undocumented diagnostic inputs, and RESTRICTED service/bootloader registers (DO NOT WRITE).

| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |
|---|---|---|---:|---:|---|---|---|---:|
| `REG_INFO_SN_YEAR` | `3x0053` | Input |  |  | year | Controller manufacturing year | Valtronika: SN year. [Verified live] Baseline: 2023. | 1 |
| `REG_INFO_SN_MONTH` | `3x0054` | Input | 1 | 12 | month | Controller manufacturing month | Valtronika: Sn month. [Verified live] Baseline: 11. | 1 |
| `REG_INFO_FW_BUILD` | `3x0055` | Input |  |  | 0.01 (ver) | Firmware build number (130 = v1.30) | Valtronika: build. [Verified live] Matches PCB silkscreen PRV_MODBUS VERSIJA 1.30. Baseline: 130. | 0.01 |
| `REG_INFO_SERVICE_TIME_LEFT` | `3x0056` | Input | 0 |  | s | Remaining time in Service test mode | Valtronika: ServiceTimeLeft. Baseline: 0. | 1 |
| `REG_INFO_UNDOC_57` | `3x0057` | Input |  |  | int16 | Undocumented input register 57 | Observed constant 65535 (-1) during idle reads. | 1 |
| `REG_INFO_UNDOC_58` | `3x0058` | Input |  |  | uint16 | Undocumented input register 58 | Observed varying (112, 93) across reads. | 1 |
| **`REG_INFO_SN_UNIQUE`** | `4x0098` | Holding |  |  | uint16 | Unique controller serial number (read-only safe) | Valtronika: SN UNICAL (Service group). [Verified live] Baseline: 5137. DO NOT WRITE. | 1 |
| **`REG_CMD_RESET_SYSTEM`** | `0x0071` | Coil | 0 | 1 | RESTRICTED | Soft-reboot the C200E controller | Valtronika: ResetSystem. DO NOT WRITE in normal operation. | 1 |
| **`REG_CMD_RESET_FACTORY`** | `0x0072` | Coil | 0 | 1 | RESTRICTED | Factory reset — wipes all configuration to defaults | Valtronika: ResetFactory. DANGER — DO NOT WRITE. | 1 |
| **`REG_SVC_STARTED`** | `0x0096` | Coil | 0 | 1 | Service only | Service test mode active flag | Valtronika: ServiceStarted. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_DI0`** | `0x0097` | Coil | 0 | 1 | Service only | Board digital input DI0 state | Valtronika: DI0. Baseline: 0. | 1 |
| **`REG_SVC_DI1`** | `0x0098` | Coil | 0 | 1 | Service only | Board digital input DI1 state | Valtronika: DI1. Baseline: 0. | 1 |
| **`REG_SVC_AI0`** | `0x0099` | Coil | 0 | 1 | Service only | Board analog input AI0 test flag | Valtronika: AI0. Baseline: 0. | 1 |
| **`REG_SVC_AI1`** | `0x0100` | Coil | 0 | 1 | Service only | Board analog input AI1 test flag | Valtronika: AI1. Baseline: 0. | 1 |
| **`REG_SVC_K1`** | `0x0101` | Coil | 0 | 1 | Service only | Relay output K1 state / test override | Valtronika: K1. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_K2`** | `0x0102` | Coil | 0 | 1 | Service only | Relay output K2 state / test override | Valtronika: K2. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_SEM1`** | `0x0103` | Coil | 0 | 1 | Service only | Triac/SSR output SEM1 state / test override | Valtronika: SEM1. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_SEM2`** | `0x0104` | Coil | 0 | 1 | Service only | Triac/SSR output SEM2 state / test override | Valtronika: SEM2. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_FANS_MAX_PWR_4`** | `4x0089` | Holding |  |  | Service only | Service fan max power calibration set 4 | Valtronika: FansMaxPowerSet4. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_VALUES_SET`** | `4x0090` | Holding |  |  | Service only | Service calibration commit register | Valtronika: ValuesSet. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_FANS_MAX_PWR_1`** | `4x0091` | Holding |  |  | Service only | Service fan max power calibration set 1 | Valtronika: FansMaxPowerSet1. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_FANS_MAX_PWR_2`** | `4x0092` | Holding |  |  | Service only | Service fan max power calibration set 2 | Valtronika: FansMaxPowerSet2. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_FANS_MAX_PWR_3`** | `4x0093` | Holding |  |  | Service only | Service fan max power calibration set 3 | Valtronika: FansMaxPowerSet3. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_AO0`** | `4x0096` | Holding |  |  | Service only | Service analog output AO0 override | Valtronika: AO0. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_AO1`** | `4x0097` | Holding |  |  | Service only | Service analog output AO1 override | Valtronika: AO1. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_PASSWORD`** | `4x0099` | Holding |  |  | Service only | Service mode unlock password | Valtronika: Service Password. Baseline: 0. DO NOT WRITE. | 1 |
| **`REG_SVC_GOTO_BOOT`** | `4x0100` | Holding |  |  | DANGER | Enter firmware bootloader mode | Valtronika: GoToBoot. DANGER — NEVER WRITE (not even polled in baseline). | 1 |
| **`REG_SVC_FANS_MAX_PWR_5`** | `4x0101` | Holding |  |  | Service only | Service fan max power calibration set 5 | Valtronika: FansMaxPowerSet5. DO NOT WRITE. | 1 |

## 12. Verified Raw Hex Command Cheatsheet

All frames below target **Slave ID `1`** and include precomputed **CRC-16/Modbus** (LSB first).

| Operation | FC | Complete Hex Frame |
|---|---|---|
| Read status coils `0x0000..0x0014` | `FC 0x01` | `01 01 00 00 00 0F 7C 0E` |
| Read alarm coils `0x0029..0x0040` | `FC 0x01` | `01 01 00 1D 00 0C AC 09` |
| Read filter warning coils `0x0049..0x0050` | `FC 0x01` | `01 01 00 31 00 02 EC 04` |
| Read all temperature & RH sensors `3x0000..3x0006` | `FC 0x04` | `01 04 00 00 00 07 B1 C8` |
| Read PID, fan outputs, RPM & bypass `3x0019..3x0032` | `FC 0x04` | `01 04 00 13 00 0E 80 0B` |
| Read fan outputs & tachometers `3x0023..3x0026` | `FC 0x04` | `01 04 00 17 00 04 41 CD` |
| Read serial year/month, build & service time `3x0053..3x0056` | `FC 0x04` | `01 04 00 35 00 04 E1 C7` |
| Read all user holding registers `4x0000..4x0016` | `FC 0x03` | `01 03 00 00 00 11 85 C6` |
| Turn unit ON (`4x0000 = 1`) | `FC 0x06` | `01 06 00 00 00 01 48 0A` |
| Turn unit OFF (`4x0000 = 0`) | `FC 0x06` | `01 06 00 00 00 00 89 CA` |
| Set FanSpeed = 30% (`4x0001 = 30`) | `FC 0x06` | `01 06 00 01 00 1E 58 02` |
| Set FanSpeed = 60% (`4x0001 = 60`) | `FC 0x06` | `01 06 00 01 00 3C D8 1B` |
| Set FanSpeed = 30% via Write Multiple (`qty = 1`) | `FC 0x10` | `01 10 00 01 00 01 02 00 1E 27 89` |
| Set SetPoint = 20 °C (`4x0002 = 20`) | `FC 0x06` | `01 06 00 02 00 14 28 05` |
| Set SAFtrimmer = 100% (`4x0009 = 100`) | `FC 0x06` | `01 06 00 09 00 64 58 23` |
| Set EAFtrimmer = 100% (`4x0010 = 100`) | `FC 0x06` | `01 06 00 0A 00 64 A8 23` |
| Start Boost (`0x0073 = 0xFF00`) | `FC 0x05` | `01 05 00 49 FF 00 5D EC` |
| Stop Boost (`0x0074 = 0xFF00`) | `FC 0x05` | `01 05 00 4A FF 00 AD EC` |

## 13. Operational Behavior & Hardware Reference

- **Startup / Speed / Boost / Shutdown state machine & 163 s live telemetry log:** [`docs/OPERATIONAL_BEHAVIOR.md`](OPERATIONAL_BEHAVIOR.md)
- **Physical RS-485 bus, TP3 cable mapping, RX pull-up fix & wiring diagram:** [`docs/HARDWARE.md`](HARDWARE.md) / [`docs/wiring-diagram.svg`](wiring-diagram.svg)
- **Complete read-only JSON baseline snapshot:** [`docs/c200e_baseline_snapshot.json`](c200e_baseline_snapshot.json)
- **Print-ready landscape PDF edition:** [`docs/Oxygen_C200E_Modbus_Variable_List.pdf`](Oxygen_C200E_Modbus_Variable_List.pdf)
