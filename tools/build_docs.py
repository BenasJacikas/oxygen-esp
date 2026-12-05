#!/usr/bin/env python3
"""Generate SAVECair-grade Oxygen X-Air C200E Modbus documentation (Markdown + Landscape A4 PDF).

Outputs:
  - docs/MODBUS_PROTOCOL.md
  - docs/Oxygen_C200E_Modbus_Variable_List.pdf
"""

from __future__ import annotations

import base64
import html
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SNAPSHOT = json.loads((DOCS / "c200e_baseline_snapshot.json").read_text())


@dataclass(frozen=True)
class Reg:
    symbol: str          # Symbolic register name (SAVECair style, e.g. REG_FAN_SPEED)
    reg_type: str        # "Coil" | "Input" | "Holding"
    addr: int            # Zero-based Modbus wire address
    min_val: str         # Verified or documented Min
    max_val: str         # Verified or documented Max
    step_choices: str    # Step or enum choices
    description: str     # Clear engineering description
    comments: str        # Valtronika name, baseline, verification & caveats
    factor: str = "1"    # Multiplier: real_value = raw * factor
    danger: bool = False # Highlight restricted / do-not-write registers

    @property
    def reg_number(self) -> str:
        prefix = {"Coil": "0x", "Input": "3x", "Holding": "4x"}[self.reg_type]
        return f"{prefix}{self.addr:04d}"

    @property
    def baseline(self) -> str:
        sec = {"Coil": "coils", "Input": "inputs", "Holding": "holdings"}[self.reg_type]
        val = SNAPSHOT.get(sec, {}).get(str(self.addr))
        return "—" if val is None else str(val)


SECTIONS: list[tuple[str, str, list[Reg]]] = [
    (
        "Unit Operation & User Modes",
        "Primary power control, operational state flags, boost mode, security/away mode, and season indicator.",
        [
            Reg("REG_UNIT_ON_OFF", "Holding", 0, "0", "1", "0: Off / 1: On",
                "Main unit start/stop command",
                "Valtronika: On/Off. [Verified live] Triggers 15 s pre-ventilation on start and ~15 s post-ventilation on stop. Baseline: 0.", "1"),
            Reg("REG_UNIT_WORKING", "Coil", 0, "0", "1", "0: Stopped / 1: Running",
                "Unit actively running status",
                "Valtronika: Working. [Verified live] Asserts ~10 s after REG_UNIT_ON_OFF=1; remains 1 during shutdown cool-down spin.", "1"),
            Reg("REG_MODE_SUMMER_SEASON", "Coil", 14, "0", "1", "0: Winter / 1: Summer",
                "Active seasonal operating mode",
                "Valtronika: SummerSeason. Baseline: 0.", "1"),
            Reg("REG_BOOST_ENABLED", "Holding", 11, "0", "1", "0: Disabled / 1: Enabled",
                "Enable or disable Boost function",
                "Valtronika: BoostEnabled. [Verified bounds: 0..1; 2 rejected]. Baseline: 1.", "1"),
            Reg("REG_BOOST_SPEED", "Holding", 12, "30", "100", "1 (%)",
                "Target ventilation speed during Boost mode",
                "Valtronika: BoostSpeed. [Verified bounds: 30..100; 29/101 rejected]. Subject to SAF/EAF trimmers. Baseline: 100.", "1"),
            Reg("REG_BOOST_TIMER", "Holding", 13, "1", "60", "1 (min)",
                "Boost mode duration in minutes",
                "Valtronika: BoostTimer. [Verified bounds: 1..60; 0/61 rejected]. Baseline: 15.", "1"),
            Reg("REG_BOOST_ACTIVE", "Coil", 8, "0", "1", "0: Inactive / 1: Active",
                "Indicates Boost mode is currently running",
                "Valtronika: BoostOn. [Verified live] Asserts on REG_CMD_START_BOOST; clears ~5-10 s after REG_CMD_STOP_BOOST.", "1"),
            Reg("REG_CMD_START_BOOST", "Coil", 73, "0", "1", "Write 0xFF00 (FC 0x05)",
                "Command trigger to start Boost mode",
                "Valtronika: StartBoost. [Verified live via FC 0x05] Ramps fans to REG_BOOST_SPEED.", "1"),
            Reg("REG_CMD_STOP_BOOST", "Coil", 74, "0", "1", "Write 0xFF00 (FC 0x05)",
                "Command trigger to cancel Boost mode",
                "Valtronika: StopBoost. [Verified live via FC 0x05] Returns fans to REG_FAN_SPEED.", "1"),
            Reg("REG_SECURITY_SPEED", "Holding", 14, "30", "100", "1 (%)",
                "Target ventilation speed when Security mode is active",
                "Valtronika: SecuritySpeed. [Verified bounds: 30..100; 29/101 rejected]. Baseline: 30.", "1"),
            Reg("REG_SECURITY_ACTIVE", "Coil", 7, "0", "1", "0: Inactive / 1: Active",
                "Indicates Security / away mode is active",
                "Valtronika: SecurityOn. Baseline: 0.", "1"),
            Reg("REG_CO2_ACTIVE", "Coil", 9, "0", "1", "0: Inactive / 1: Active",
                "Indicates CO2 demand boost is active",
                "Valtronika: CO2On. Baseline: 0.", "1"),
            Reg("REG_PREVENTILATION_TIME", "Holding", 40, "", "", "1 (s)",
                "Pre-ventilation delay before fans spin up after start",
                "Valtronika: PreVentilationTime (marked Reserved in xls, active in firmware!). [Verified live: 15 s hold before RPM > 0]. Baseline: 15.", "1"),
        ],
    ),
    (
        "Airflow & Fan Control",
        "Ventilation speed setpoint, supply/exhaust fan trimmers, live fan drive commands, tachometer readings, dampers, and fan enable flags.",
        [
            Reg("REG_FAN_SPEED", "Holding", 1, "0", "100", "1 (%)",
                "Main user ventilation speed setpoint",
                "Valtronika: FanSpeed. [Verified bounds: 0..100; 101 rejected]. TP3 UI restricts to 30..100%; firmware allows 0..29. Baseline: 30.", "1"),
            Reg("REG_FAN_SAF_TRIMMER", "Holding", 9, "30", "100", "1 (%)",
                "Supply Air Fan (SAF) balance / upper drive ceiling",
                "Valtronika: SAFtrimmer. [Verified bounds: 30..100; 29/101 rejected]. [Verified live] Caps REG_OUTPUT_SAF even at FanSpeed=60 or Boost=100. Baseline: 30.", "1"),
            Reg("REG_FAN_EAF_TRIMMER", "Holding", 10, "30", "100", "1 (%)",
                "Exhaust Air Fan (EAF) balance / upper drive ceiling",
                "Valtronika: EAFtrimmer. [Verified bounds: 30..100; 29/101 rejected]. Baseline: 100.", "1"),
            Reg("REG_OUTPUT_SAF", "Input", 23, "0", "100", "1 (%)",
                "Live Supply Air Fan (intake) drive output command",
                "Valtronika: SAF. [Verified live] 0 when off; 29 at 30% target (capped by SAFtrimmer=30).", "1"),
            Reg("REG_OUTPUT_EAF", "Input", 24, "0", "100", "1 (%)",
                "Live Exhaust Air Fan drive output command",
                "Valtronika: EAF. [Verified live] 0 when off; 29 at 30%, 60 at 60%, 100 during Boost (EAFtrimmer=100).", "1"),
            Reg("REG_SENSOR_RPM_SAF", "Input", 25, "0", "", "raw tach",
                "Supply Air Fan tachometer reading (unscaled)",
                "Valtronika: SAFrpm. [Verified live] ~4285-4577 at SAF=29%. Likely raw tach pulses/min (e.g. 3 pulses/rev -> ~1450 RPM); do not label as direct RPM without motor spec.", "1"),
            Reg("REG_SENSOR_RPM_EAF", "Input", 26, "0", "", "raw tach",
                "Exhaust Air Fan tachometer reading (unscaled)",
                "Valtronika: EAFrpm. [Verified live] ~4285 at 29%, ~7300 at 60%, ~9360 at 100%. Likely raw tach pulses/min.", "1"),
            Reg("REG_FAN_SAF_ENABLED", "Coil", 88, "0", "1", "0: Disabled / 1: Enabled",
                "Supply fan enabled in unit configuration",
                "Valtronika: SAF Enabled. Baseline: 1.", "1"),
            Reg("REG_FAN_EAF_ENABLED", "Coil", 89, "0", "1", "0: Disabled / 1: Enabled",
                "Exhaust fan enabled in unit configuration",
                "Valtronika: EAF Enabled. Baseline: 1.", "1"),
            Reg("REG_DAMPER_IN_OPEN", "Coil", 4, "0", "1", "0: Closed / 1: Open",
                "Intake air damper open command status",
                "Valtronika: InDampOpen (Modbus-only in xls). [Verified live] Asserts immediately on REG_UNIT_ON_OFF=1; clears at full stop.", "1"),
            Reg("REG_OUTPUT_INPUT_DAMPER", "Input", 29, "0", "100", "1 (%)",
                "Input damper analog position / status",
                "Valtronika: InputDamper (Modbus-only in xls). Stayed 0 during live run; use REG_DAMPER_IN_OPEN.", "1"),
            Reg("REG_CFG_MOTOR_TYPE", "Holding", 41, "", "", "enum",
                "Configured EC fan motor type",
                "Valtronika: MotorType (Reserved in xls). Baseline: 2.", "1"),
        ],
    ),
    (
        "Temperature & Thermal PID Control",
        "Supply air temperature setpoint, duct temperature sensors, heater states, and PID controller outputs & tuning gains.",
        [
            Reg("REG_TEMP_SETPOINT", "Holding", 2, "0", "50", "1 (°C)",
                "Target supply air temperature setpoint",
                "Valtronika: SetPoint. [Verified bounds: 0..50; 51+ rejected]. Whole degrees C (Factor=1, NOT x10). Baseline: 20.", "1"),
            Reg("REG_SENSOR_TJ_SUPPLY", "Input", 0, "-400", "800", "0.1 (°C)",
                "Supply air temperature sensor (after heat exchanger/heater, to rooms)",
                "Valtronika: TJ. [Verified live] Signed int16 x 0.1 C. Observed 20.5-21.0 C during run.", "0.1"),
            Reg("REG_SENSOR_TL_OUTDOOR", "Input", 1, "-400", "800", "0.1 (°C)",
                "Outdoor intake air temperature sensor (Lithuanian: Lauko)",
                "Valtronika: TL. [Verified live] Signed int16 x 0.1 C. Dropped 16.3 -> 9.7 C as outdoor air flowed in.", "0.1"),
            Reg("REG_SENSOR_TA_EXTRACT", "Input", 2, "-400", "800", "0.1 (°C)",
                "Extract / indoor return air temperature sensor (Lithuanian: Aplinkos)",
                "Valtronika: TA. [Verified live] Signed int16 x 0.1 C. Held steady at 19.5-19.6 C.", "0.1"),
            Reg("REG_SENSOR_TE_EXHAUST", "Input", 4, "-400", "800", "0.1 (°C)",
                "Exhaust air temperature sensor (after heat exchanger, to outdoors)",
                "Valtronika: TE. [Verified live] Signed int16 x 0.1 C. Dropped 17.6 -> 15.9 C during run.", "0.1"),
            Reg("REG_SENSOR_TV_WATER", "Input", 5, "-400", "800", "0.1 (°C)",
                "Water-coil / heater temperature sensor",
                "Valtronika: TV. Constant 500 (50.0 C) on electric-heater C200E (unused water sensor).", "0.1"),
            Reg("REG_SENSOR_EXT_SUPPLY", "Input", 6, "-400", "800", "0.1 (°C)",
                "External supply duct temperature sensor",
                "Valtronika: ExternalSupplySensor. Signed int16 x 0.1 C. Reads -671 (0xFD61 = -67.1 C) when open/disconnected.", "0.1"),
            Reg("REG_SENSOR_EXT_SUPPLY_DETECTED", "Coil", 90, "0", "1", "0: Absent / 1: Detected",
                "Indicates whether external supply temperature sensor is connected",
                "Valtronika: ExternalSupplySensorDetected (Changed in xls). Baseline: 0.", "1"),
            Reg("REG_HEATER_ON", "Coil", 1, "0", "1", "0: Off / 1: On",
                "Post-heater active status",
                "Valtronika: HeaterOn. Baseline: 0.", "1"),
            Reg("REG_PREHEATER_ON", "Coil", 2, "0", "1", "0: Off / 1: On",
                "Pre-heater active status",
                "Valtronika: PreHeaterOn. Baseline: 0.", "1"),
            Reg("REG_COMFORT_WITH_PREHEATER", "Coil", 91, "0", "1", "0: Disabled / 1: Enabled",
                "Allow pre-heater to assist comfort temperature regulation",
                "Valtronika: ComfortWithPreheater. Baseline: 0.", "1"),
            Reg("REG_PID_MAIN_OUT", "Input", 19, "0", "100", "1 (%)",
                "Main thermal controller PID output",
                "Valtronika: MainPidOutput. [Verified live] 0 idle; 75 while running.", "1"),
            Reg("REG_PID_HEATER_OUT", "Input", 20, "0", "100", "1 (%)",
                "Post-heater PID output",
                "Valtronika: HeaterPidOutput. Baseline: 0.", "1"),
            Reg("REG_PID_PREHEATER_OUT", "Input", 31, "0", "100", "1 (%)",
                "Pre-heater PID output",
                "Valtronika: PreheaterPidOutput. Baseline: 0.", "1"),
            Reg("REG_PID_CHILLER_OUT", "Input", 22, "0", "100", "1 (%)",
                "Chiller PID output",
                "Valtronika: ChillerPidOutput. Baseline: 0.", "1"),
            Reg("REG_PID_SLOW_OUT", "Input", 32, "0", "100", "1 (%)",
                "Slow thermal loop PID output",
                "Valtronika: SlowPidOutput. Baseline: 0.", "1"),
            Reg("REG_NTC_BETA_KOEF", "Holding", 17, "", "", "1 (K)",
                "NTC thermistor Beta coefficient for temperature sensors",
                "Valtronika: BetaKoef. Standard 10k NTC curve (3977 K). Baseline: 3977.", "1"),
            Reg("REG_PID_MAIN_KP", "Holding", 18, "", "", "1",
                "Main PID proportional gain (Kp)",
                "Valtronika: MainPid.Kp (Reserved in xls). Baseline: 10.", "1"),
            Reg("REG_PID_MAIN_KI", "Holding", 19, "", "", "1",
                "Main PID integral gain (Ki)",
                "Valtronika: MainPid.Ki (Reserved in xls). Baseline: 8.", "1"),
            Reg("REG_PID_HEAT_KP", "Holding", 20, "", "", "1",
                "Post-heater PID proportional gain (Kp)",
                "Valtronika: HeatPid.Kp. Baseline: 30.", "1"),
            Reg("REG_PID_HEAT_KI", "Holding", 21, "", "", "1",
                "Post-heater PID integral gain (Ki)",
                "Valtronika: HeatPid.Ki. Baseline: 10.", "1"),
            Reg("REG_PID_PHEAT_KP", "Holding", 22, "", "", "1",
                "Pre-heater PID proportional gain (Kp)",
                "Valtronika: PheatPid.Kp. Baseline: 100.", "1"),
            Reg("REG_PID_PHEAT_KI", "Holding", 23, "", "", "1",
                "Pre-heater PID integral gain (Ki)",
                "Valtronika: PheatPid.Ki. Baseline: 50.", "1"),
            Reg("REG_PID_EXCHANGER_KP", "Holding", 24, "", "", "1",
                "Heat exchanger PID proportional gain (Kp)",
                "Valtronika: ExchangerPid.Kp. Baseline: 10.", "1"),
            Reg("REG_PID_EXCHANGER_KI", "Holding", 25, "", "", "1",
                "Heat exchanger PID integral gain (Ki)",
                "Valtronika: ExchangerPid.Ki. Baseline: 10.", "1"),
            Reg("REG_PID_SLOW_KP", "Holding", 26, "", "", "1",
                "Slow PID proportional gain (Kp)",
                "Valtronika: SlowPid.Kp. Baseline: 160.", "1"),
            Reg("REG_PID_SLOW_KI", "Holding", 27, "", "", "1",
                "Slow PID integral gain (Ki)",
                "Valtronika: SlowPid.Ki. Baseline: 20.", "1"),
        ],
    ),
    (
        "Bypass Control",
        "Heat-exchanger bypass damper state, modulation position, PID output, and stepper-bypass configuration.",
        [
            Reg("REG_BYPASS_OPEN", "Coil", 3, "0", "1", "0: Closed / 1: Open",
                "Bypass open indicator",
                "Valtronika: ByPassOpen. Baseline: 0.", "1"),
            Reg("REG_OUTPUT_BYPASS", "Input", 30, "0", "100", "1 (%)",
                "Bypass damper position",
                "Valtronika: Bypas. [Verified live] 100 idle; modulates 95-100 during run.", "1"),
            Reg("REG_PID_BYPASS_OUT", "Input", 21, "0", "100", "1 (%)",
                "Bypass PID controller output",
                "Valtronika: BypasPidOutput. [Verified live] Engages to 98 at ~35 s after unit start.", "1"),
            Reg("REG_STEPPER_BYPASS_CONNECTED", "Coil", 13, "0", "1", "0: No / 1: Yes",
                "Indicates stepper bypass actuator is detected",
                "Valtronika: StepperBypassConnected. Baseline: 0.", "1"),
            Reg("REG_STEPPER_BYPASS_ENABLED", "Coil", 92, "0", "1", "0: Disabled / 1: Enabled",
                "Enable stepper-motor bypass control",
                "Valtronika: StepperBypassEnabled. Baseline: 1.", "1"),
            Reg("REG_STEPPER_BYPASS_DIR", "Coil", 93, "0", "1", "0: Normal / 1: Reversed",
                "Stepper bypass motor rotation direction",
                "Valtronika: StepperBypassDirrection. Baseline: 0.", "1"),
            Reg("REG_STEPPER_BYPASS_SP_REV", "Coil", 94, "0", "1", "0: Normal / 1: Reversed",
                "Reverse stepper bypass setpoint polarity",
                "Valtronika: StepperSetPointReverse. Baseline: 0.", "1"),
            Reg("REG_STEPPER_BYPASS_MAX_POS", "Holding", 54, "", "", "steps",
                "Stepper bypass calibrated maximum step position",
                "Valtronika: StepperBypassmaxPosition. Baseline: 0.", "1"),
            Reg("REG_STEPPER_BYPASS_POS", "Holding", 55, "", "", "steps",
                "Stepper bypass current step position",
                "Valtronika: StepperBypassPosition. Baseline: 0.", "1"),
            Reg("REG_STEPPER_BYPASS_SP", "Holding", 56, "", "", "1",
                "Stepper bypass Modbus setpoint",
                "Valtronika: mbhStepperBypassSetpoint. Baseline: 0.", "1"),
        ],
    ),
    (
        "Humidity & Anti-Condensation Control",
        "Relative humidity sensing, automatic humidity boost settings, and anti-condensation suction logic.",
        [
            Reg("REG_SENSOR_DR_HUMIDITY", "Input", 3, "0", "1000", "0.1 (% RH)",
                "Extract air relative humidity sensor (Lithuanian: Drėgmė)",
                "Valtronika: DR. [Verified live] uint16 x 0.1% RH. Observed 49.3-55.2%.", "0.1"),
            Reg("REG_HUMIDITY_ACTIVE", "Coil", 10, "0", "1", "0: Inactive / 1: Active",
                "Indicates humidity-triggered ventilation boost is active",
                "Valtronika: HumidytiOn. Baseline: 0.", "1"),
            Reg("REG_HUMIDITY_ENABLED", "Holding", 15, "0", "1", "0: Disabled / 1: Enabled",
                "Enable automatic humidity boost control",
                "Valtronika: HumidityEnabled. [Verified bounds: 0..1; 2 rejected]. Baseline: 0.", "1"),
            Reg("REG_HUMIDITY_LEVEL", "Holding", 16, "30", "90", "1 (% RH)",
                "Relative humidity threshold that triggers humidity boost",
                "Valtronika: HumidityLevel. [Verified bounds: 30..90; 29/91 rejected]. Baseline: 70.", "1"),
            Reg("REG_ANTICONDENS_ACTIVE", "Coil", 11, "0", "1", "0: Inactive / 1: Active",
                "Anti-condensation protection armed / active",
                "Valtronika: AntiCondensActive. [Verified live] Briefly pulsed 1 during shutdown transition.", "1"),
            Reg("REG_ANTICONDENS_WORKING", "Coil", 12, "0", "1", "0: Idle / 1: Executing",
                "Anti-condensation suction cycle currently executing",
                "Valtronika: AntiCondensWorking. Baseline: 0.", "1"),
            Reg("REG_CRITICAL_ROOM_DR", "Holding", 48, "", "", "1 (% RH)",
                "Critical room humidity threshold for anti-condensation",
                "Valtronika: CriticalRoomDR. Baseline: 50.", "1"),
            Reg("REG_CONDENS_SUCTION_LEVEL", "Holding", 49, "", "", "1 (%)",
                "Fan speed level used during condensation suction",
                "Valtronika: CondensationSuctionLevel. Baseline: 100.", "1"),
            Reg("REG_CONDENS_SUCTION_TIME", "Holding", 50, "", "", "1",
                "Duration of condensation suction pulse",
                "Valtronika: CondensationSuctionTime. Baseline: 2.", "1"),
            Reg("REG_CONDENS_SUCTION_EXEC", "Holding", 51, "", "", "1",
                "Condensation suction execution interval",
                "Valtronika: CondensationSuctionExecution. Baseline: 120.", "1"),
            Reg("REG_CONDENS_SUCTION_DEFROST", "Holding", 53, "", "", "1",
                "Condensation suction execution parameter during defrost",
                "Valtronika: CondensationSuctionExecutionInDefrost. Baseline: 15.", "1"),
        ],
    ),
    (
        "Frost Protection & Defrost",
        "Heat-exchanger freeze protection status flags, defrost cycle parameters, and low-temperature safety thresholds.",
        [
            Reg("REG_ANTIFROST_ACTIVE", "Coil", 5, "0", "1", "0: Inactive / 1: Active",
                "Antifrost protection active",
                "Valtronika: AntiFrost. Baseline: 0.", "1"),
            Reg("REG_DEFROST_ACTIVE", "Coil", 6, "0", "1", "0: Inactive / 1: Active",
                "Defrost cycle currently active",
                "Valtronika: DeFrostOn. Baseline: 0.", "1"),
            Reg("REG_ANTIFROST_T0_DIFF", "Holding", 28, "", "", "0.1 (°C)?",
                "Antifrost temperature differential threshold",
                "Valtronika: T0diff. Baseline: 50.", "1"),
            Reg("REG_ANTIFROST_EFFICIENCY_LVL", "Holding", 29, "", "", "1 (%)",
                "Heat-recovery efficiency threshold for antifrost detection",
                "Valtronika: EfficiencyLevel. Baseline: 65.", "1"),
            Reg("REG_DEFROST_TIME", "Holding", 30, "", "", "1",
                "Defrost cycle duration",
                "Valtronika: DefrosTime. Baseline: 60.", "1"),
            Reg("REG_DEFROST_FAN_LEVEL", "Holding", 52, "", "", "1 (%)",
                "Supply fan reduction level during defrost",
                "Valtronika: DefrostFanLevel. Baseline: 10.", "1"),
            Reg("REG_CRITICAL_TEMP", "Holding", 31, "", "", "1 (°C)",
                "Critical low-temperature protection threshold",
                "Valtronika: CriticalTemperature (Reserved in xls). Baseline: 10.", "1"),
            Reg("REG_ALARM_TEMP", "Holding", 32, "", "", "1 (°C)",
                "Low-temperature alarm threshold",
                "Valtronika: AlarmTemperature (Reserved in xls). Baseline: 5.", "1"),
        ],
    ),
    (
        "Filter Management",
        "Elapsed runtime counters, class-based filter replacement intervals, warning flags, and filter reset triggers.",
        [
            Reg("REG_FILTER_SAF_HOURS", "Input", 27, "0", "", "1 (h)",
                "Supply air filter elapsed operating hours",
                "Valtronika: SAFfilterCurrent. Units confirmed hours via class timers (4464/2976/1488 h = 186/124/62 days). Baseline: 2.", "1"),
            Reg("REG_FILTER_EAF_HOURS", "Input", 28, "0", "", "1 (h)",
                "Exhaust air filter elapsed operating hours",
                "Valtronika: EAFfilterCurrent. Baseline: 2.", "1"),
            Reg("REG_WARN_SAF_FILTER", "Coil", 49, "0", "1", "0: OK / 1: Replace",
                "Supply filter replacement warning",
                "Valtronika: SAFFilter. Baseline: 0.", "1"),
            Reg("REG_WARN_EAF_FILTER", "Coil", 50, "0", "1", "0: OK / 1: Replace",
                "Exhaust filter replacement warning",
                "Valtronika: EAFFilter. Baseline: 0.", "1"),
            Reg("REG_CMD_RESET_SAF_FILTER", "Coil", 69, "0", "1", "Write 0xFF00 (FC 0x05)",
                "Reset supply filter runtime counter",
                "Valtronika: ResetSAFFilter. Not triggered during tests to preserve baseline.", "1"),
            Reg("REG_CMD_RESET_EAF_FILTER", "Coil", 70, "0", "1", "Write 0xFF00 (FC 0x05)",
                "Reset exhaust filter runtime counter",
                "Valtronika: ResetEAFFilter. Not triggered during tests to preserve baseline.", "1"),
            Reg("REG_FILTER_CLASS3_TIMER", "Holding", 42, "", "", "1 (h)",
                "Replacement interval for filter class 3 (G3/G4)",
                "Valtronika: FilterClass3Timer. Baseline: 4464 h (186 days).", "1"),
            Reg("REG_FILTER_CLASS5_TIMER", "Holding", 43, "", "", "1 (h)",
                "Replacement interval for filter class 5 (M5)",
                "Valtronika: FilterClass5Timer. Baseline: 2976 h (124 days).", "1"),
            Reg("REG_FILTER_CLASS7_TIMER", "Holding", 44, "", "", "1 (h)",
                "Replacement interval for filter class 7 (F7)",
                "Valtronika: FilterClass7Timer. Baseline: 1488 h (62 days).", "1"),
            Reg("REG_FILTER_SAF_CLASS", "Holding", 45, "", "", "enum",
                "Installed supply filter class index",
                "Valtronika: SAFfilterClass. Baseline: 2.", "1"),
            Reg("REG_FILTER_EAF_CLASS", "Holding", 46, "", "", "enum",
                "Installed exhaust filter class index",
                "Valtronika: EAFfilterClass. Baseline: 0.", "1"),
        ],
    ),
    (
        "Optional Pressure Sensors & Unit Hardware Configuration",
        "Pressure sensor inputs (not fitted on C200E) and factory-configured hardware component types.",
        [
            Reg("REG_SENSOR_PSUPPLY", "Input", 7, "", "", "",
                "Supply duct pressure sensor",
                "Valtronika: Psupply (Modbus-only in xls). Reads 0 on C200E (not fitted).", "1"),
            Reg("REG_SENSOR_PEXTRACT", "Input", 8, "", "", "",
                "Extract duct pressure sensor",
                "Valtronika: Pextract (Modbus-only in xls). Reads 0 on C200E (not fitted).", "1"),
            Reg("REG_CFG_PUMP_DELAY", "Holding", 33, "", "", "",
                "Water-coil circulation pump stop delay",
                "Valtronika: PumpDelay (Reserved in xls). Baseline: 10.", "1"),
            Reg("REG_CFG_PUMP_EXERCISE", "Holding", 34, "", "", "",
                "Water-coil circulation pump exercise interval",
                "Valtronika: PumpExercise (Reserved in xls). Baseline: 10.", "1"),
            Reg("REG_CFG_PREHEATER_TYPE", "Holding", 35, "", "", "enum",
                "Configured pre-heater hardware type",
                "Valtronika: PreheaterType (Reserved in xls). Baseline: 1 (electric).", "1"),
            Reg("REG_CFG_HEATER_TYPE", "Holding", 36, "", "", "enum",
                "Configured post-heater hardware type",
                "Valtronika: HeaterType (Reserved in xls). Baseline: 1 (electric).", "1"),
            Reg("REG_CFG_EXCHANGER_TYPE", "Holding", 37, "", "", "enum",
                "Configured heat exchanger type",
                "Valtronika: ExchangerType (Reserved in xls). Baseline: 1.", "1"),
            Reg("REG_CFG_CHILLER_TYPE", "Holding", 38, "", "", "enum",
                "Configured chiller type",
                "Valtronika: ChillerType (Reserved in xls). Baseline: 1.", "1"),
            Reg("REG_CFG_UNIT_TYPE", "Holding", 39, "", "", "enum",
                "Configured ventilation unit model type",
                "Valtronika: UnitType (Reserved in xls). Baseline: 1.", "1"),
            Reg("REG_INTERNAL_COUNTER", "Holding", 47, "", "", "ticks (~1 Hz)",
                "Autonomous internal firmware counter / timer",
                "Valtronika: reserved. [Verified live] Observed incrementing ~1/sec autonomously (12 -> 51 -> 66 -> 75). Do not write.", "1"),
        ],
    ),
    (
        "Alarms",
        "Master summary alarm and individual sensor, fan, heater, and fire fault coils (all read-only via FC 0x01).",
        [
            Reg("REG_ALARM_GLOBAL", "Coil", 29, "0", "1", "0: OK / 1: Alarm",
                "Master summary alarm (set if any alarm below is active)",
                "Valtronika: GlobalAlarm. Baseline: 0.", "1"),
            Reg("REG_ALARM_SENSOR_TJ", "Coil", 30, "0", "1", "0: OK / 1: Fault",
                "Supply temperature sensor (TJ) fault",
                "Valtronika: TJ. Baseline: 0.", "1"),
            Reg("REG_ALARM_SENSOR_TL", "Coil", 31, "0", "1", "0: OK / 1: Fault",
                "Outdoor temperature sensor (TL) fault",
                "Valtronika: TL. Baseline: 0.", "1"),
            Reg("REG_ALARM_SENSOR_TA", "Coil", 32, "0", "1", "0: OK / 1: Fault",
                "Extract temperature sensor (TA) fault",
                "Valtronika: TA. Baseline: 0.", "1"),
            Reg("REG_ALARM_SENSOR_DR", "Coil", 33, "0", "1", "0: OK / 1: Fault",
                "Humidity sensor (DR) fault",
                "Valtronika: DR. Baseline: 0.", "1"),
            Reg("REG_ALARM_SENSOR_TE", "Coil", 34, "0", "1", "0: OK / 1: Fault",
                "Exhaust temperature sensor (TE) fault",
                "Valtronika: TE. Baseline: 0.", "1"),
            Reg("REG_ALARM_SENSOR_TV", "Coil", 35, "0", "1", "0: OK / 1: Fault",
                "Water/heater temperature sensor (TV) fault",
                "Valtronika: TV. Baseline: 0.", "1"),
            Reg("REG_ALARM_SAF_RPM", "Coil", 36, "0", "1", "0: OK / 1: Fault",
                "Supply fan tachometer / stall alarm",
                "Valtronika: SAFrpm. Baseline: 0.", "1"),
            Reg("REG_ALARM_EAF_RPM", "Coil", 37, "0", "1", "0: OK / 1: Fault",
                "Exhaust fan tachometer / stall alarm",
                "Valtronika: EAFrpm. Baseline: 0.", "1"),
            Reg("REG_ALARM_PREHEATER", "Coil", 38, "0", "1", "0: OK / 1: Fault",
                "Pre-heater overheat / safety fault",
                "Valtronika: PreHeater. Baseline: 0.", "1"),
            Reg("REG_ALARM_FIRE", "Coil", 39, "0", "1", "0: OK / 1: Alarm",
                "External fire alarm input triggered",
                "Valtronika: FireAlarm. Baseline: 0.", "1"),
            Reg("REG_ALARM_EXT_SUPPLY", "Coil", 40, "0", "1", "0: OK / 1: Fault",
                "External supply temperature sensor fault",
                "Valtronika: ExternalSupplySensor. Baseline: 0.", "1"),
        ],
    ),
    (
        "System Identity, Service Mode & Restricted Registers",
        "Device serial/firmware identification, undocumented diagnostic inputs, and RESTRICTED service/bootloader registers (DO NOT WRITE).",
        [
            Reg("REG_INFO_SN_YEAR", "Input", 53, "", "", "year",
                "Controller manufacturing year",
                "Valtronika: SN year. [Verified live] Baseline: 2023.", "1"),
            Reg("REG_INFO_SN_MONTH", "Input", 54, "1", "12", "month",
                "Controller manufacturing month",
                "Valtronika: Sn month. [Verified live] Baseline: 11.", "1"),
            Reg("REG_INFO_FW_BUILD", "Input", 55, "", "", "0.01 (ver)",
                "Firmware build number (130 = v1.30)",
                "Valtronika: build. [Verified live] Matches PCB silkscreen PRV_MODBUS VERSIJA 1.30. Baseline: 130.", "0.01"),
            Reg("REG_INFO_SERVICE_TIME_LEFT", "Input", 56, "0", "", "s",
                "Remaining time in Service test mode",
                "Valtronika: ServiceTimeLeft. Baseline: 0.", "1"),
            Reg("REG_INFO_UNDOC_57", "Input", 57, "", "", "int16",
                "Undocumented input register 57",
                "Observed constant 65535 (-1) during idle reads.", "1"),
            Reg("REG_INFO_UNDOC_58", "Input", 58, "", "", "uint16",
                "Undocumented input register 58",
                "Observed varying (112, 93) across reads.", "1"),
            Reg("REG_INFO_SN_UNIQUE", "Holding", 98, "", "", "uint16",
                "Unique controller serial number (read-only safe)",
                "Valtronika: SN UNICAL (Service group). [Verified live] Baseline: 5137. DO NOT WRITE.", "1", danger=True),
            Reg("REG_CMD_RESET_SYSTEM", "Coil", 71, "0", "1", "RESTRICTED",
                "Soft-reboot the C200E controller",
                "Valtronika: ResetSystem. DO NOT WRITE in normal operation.", "1", danger=True),
            Reg("REG_CMD_RESET_FACTORY", "Coil", 72, "0", "1", "RESTRICTED",
                "Factory reset — wipes all configuration to defaults",
                "Valtronika: ResetFactory. DANGER — DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_STARTED", "Coil", 96, "0", "1", "Service only",
                "Service test mode active flag",
                "Valtronika: ServiceStarted. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_DI0", "Coil", 97, "0", "1", "Service only",
                "Board digital input DI0 state",
                "Valtronika: DI0. Baseline: 0.", "1", danger=True),
            Reg("REG_SVC_DI1", "Coil", 98, "0", "1", "Service only",
                "Board digital input DI1 state",
                "Valtronika: DI1. Baseline: 0.", "1", danger=True),
            Reg("REG_SVC_AI0", "Coil", 99, "0", "1", "Service only",
                "Board analog input AI0 test flag",
                "Valtronika: AI0. Baseline: 0.", "1", danger=True),
            Reg("REG_SVC_AI1", "Coil", 100, "0", "1", "Service only",
                "Board analog input AI1 test flag",
                "Valtronika: AI1. Baseline: 0.", "1", danger=True),
            Reg("REG_SVC_K1", "Coil", 101, "0", "1", "Service only",
                "Relay output K1 state / test override",
                "Valtronika: K1. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_K2", "Coil", 102, "0", "1", "Service only",
                "Relay output K2 state / test override",
                "Valtronika: K2. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_SEM1", "Coil", 103, "0", "1", "Service only",
                "Triac/SSR output SEM1 state / test override",
                "Valtronika: SEM1. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_SEM2", "Coil", 104, "0", "1", "Service only",
                "Triac/SSR output SEM2 state / test override",
                "Valtronika: SEM2. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_FANS_MAX_PWR_4", "Holding", 89, "", "", "Service only",
                "Service fan max power calibration set 4",
                "Valtronika: FansMaxPowerSet4. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_VALUES_SET", "Holding", 90, "", "", "Service only",
                "Service calibration commit register",
                "Valtronika: ValuesSet. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_FANS_MAX_PWR_1", "Holding", 91, "", "", "Service only",
                "Service fan max power calibration set 1",
                "Valtronika: FansMaxPowerSet1. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_FANS_MAX_PWR_2", "Holding", 92, "", "", "Service only",
                "Service fan max power calibration set 2",
                "Valtronika: FansMaxPowerSet2. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_FANS_MAX_PWR_3", "Holding", 93, "", "", "Service only",
                "Service fan max power calibration set 3",
                "Valtronika: FansMaxPowerSet3. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_AO0", "Holding", 96, "", "", "Service only",
                "Service analog output AO0 override",
                "Valtronika: AO0. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_AO1", "Holding", 97, "", "", "Service only",
                "Service analog output AO1 override",
                "Valtronika: AO1. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_PASSWORD", "Holding", 99, "", "", "Service only",
                "Service mode unlock password",
                "Valtronika: Service Password. Baseline: 0. DO NOT WRITE.", "1", danger=True),
            Reg("REG_SVC_GOTO_BOOT", "Holding", 100, "", "", "DANGER",
                "Enter firmware bootloader mode",
                "Valtronika: GoToBoot. DANGER — NEVER WRITE (not even polled in baseline).", "1", danger=True),
            Reg("REG_SVC_FANS_MAX_PWR_5", "Holding", 101, "", "", "Service only",
                "Service fan max power calibration set 5",
                "Valtronika: FansMaxPowerSet5. DO NOT WRITE.", "1", danger=True),
        ],
    ),
]


HEX_COMMANDS: list[tuple[str, str, str]] = [
    ("Read status coils `0x0000..0x0014`", "FC 0x01", "01 01 00 00 00 0F 7C 0E"),
    ("Read alarm coils `0x0029..0x0040`", "FC 0x01", "01 01 00 1D 00 0C AC 09"),
    ("Read filter warning coils `0x0049..0x0050`", "FC 0x01", "01 01 00 31 00 02 EC 04"),
    ("Read all temperature & RH sensors `3x0000..3x0006`", "FC 0x04", "01 04 00 00 00 07 B1 C8"),
    ("Read PID, fan outputs, RPM & bypass `3x0019..3x0032`", "FC 0x04", "01 04 00 13 00 0E 80 0B"),
    ("Read fan outputs & tachometers `3x0023..3x0026`", "FC 0x04", "01 04 00 17 00 04 41 CD"),
    ("Read serial year/month, build & service time `3x0053..3x0056`", "FC 0x04", "01 04 00 35 00 04 E1 C7"),
    ("Read all user holding registers `4x0000..4x0016`", "FC 0x03", "01 03 00 00 00 11 85 C6"),
    ("Turn unit ON (`4x0000 = 1`)", "FC 0x06", "01 06 00 00 00 01 48 0A"),
    ("Turn unit OFF (`4x0000 = 0`)", "FC 0x06", "01 06 00 00 00 00 89 CA"),
    ("Set FanSpeed = 30% (`4x0001 = 30`)", "FC 0x06", "01 06 00 01 00 1E 58 02"),
    ("Set FanSpeed = 60% (`4x0001 = 60`)", "FC 0x06", "01 06 00 01 00 3C D8 1B"),
    ("Set FanSpeed = 30% via Write Multiple (`qty = 1`)", "FC 0x10", "01 10 00 01 00 01 02 00 1E 27 89"),
    ("Set SetPoint = 20 °C (`4x0002 = 20`)", "FC 0x06", "01 06 00 02 00 14 28 05"),
    ("Set SAFtrimmer = 100% (`4x0009 = 100`)", "FC 0x06", "01 06 00 09 00 64 58 23"),
    ("Set EAFtrimmer = 100% (`4x0010 = 100`)", "FC 0x06", "01 06 00 0A 00 64 A8 23"),
    ("Start Boost (`0x0073 = 0xFF00`)", "FC 0x05", "01 05 00 49 FF 00 5D EC"),
    ("Stop Boost (`0x0074 = 0xFF00`)", "FC 0x05", "01 05 00 4A FF 00 AD EC"),
]


def build_markdown() -> str:
    lines: list[str] = []
    lines.append("# Oxygen X-Air C200E — Modbus Variable List & Protocol Reference")
    lines.append("")
    lines.append(
        "> Empirically verified Modbus RTU variable list for **Oxygen X-Air C200E** "
        "(UAB Valtronika mainboard `PRV_MODBUS VERSIJA 1.30`, S/N `2023/11`, build `130`, unique SN `5137`; "
        "originally paired with `TP3_V1.1` wall panel). Formatted in the Systemair SAVECair functional-subsystem layout."
    )
    lines.append("")
    lines.append("## 1. Information")
    lines.append("")
    lines.append(
        "MODBUS RTU is a serial master/slave communication protocol operating over half-duplex RS-485. "
        "On the Oxygen X-Air C200E, the mainboard (`X20` / TP3 bus) acts as the Modbus **Slave** (ID `1`), "
        "and the wall panel (`TP3_V1.1`) or an external controller acts as the single Modbus **Master**."
    )
    lines.append("")
    lines.append("### Serial & Bus Parameters")
    lines.append("")
    lines.append("| Parameter | Value | Notes |")
    lines.append("|---|---|---|")
    lines.append("| Physical layer | RS-485 half-duplex (`A`, `B`, `GND`) | Isolate `+24V` (Red); disconnect `TP3_V1.1` before TX |")
    lines.append("| Baud rate / Framing | **`19200` baud, `8-N-1`** | Binary RTU + CRC-16/Modbus (LSB first) |")
    lines.append("| Slave ID | **`1`** | Matches Valtronika factory spec (mainboard ID `1`, `TP3_V1.1` panel ID `1`) |")
    lines.append("| Supported Function Codes | `0x01`, `0x02`, `0x03`, `0x04`, `0x05`, `0x06`, `0x10` | Both `FC 0x06` and `FC 0x10 (qty=1)` verified live |")
    lines.append("")
    lines.append("### MODBUS Register Tables & Zero-Based Addressing")
    lines.append("")
    lines.append("| Reference | Type | Access | Function Codes | Description |")
    lines.append("|---|---|---|---|---|")
    lines.append("| `0x` | Coil | R / W | `0x01` (Read), `0x05` (Write Single) | Single-bit status, alarms, warnings, triggers, config flags |")
    lines.append("| `3x` | Input Register | R | `0x04` (Read) | 16-bit read-only sensors, PID outputs, fan outputs/RPM, firmware info |")
    lines.append("| `4x` | Holding Register | R / W | `0x03` (Read), `0x06` / `0x10` (Write) | 16-bit setpoints, limits, timers, PID gains, unit configuration |")
    lines.append("")
    lines.append(
        "**NOTE — Zero-based register addressing:** Register numbers in this document (`0x0000`, `3x0000`, `4x0000`) "
        "are **zero-based raw wire addresses** (`0` = wire address `0x0000`, NOT 40001 notation). "
        "For example, `4x0001` (`REG_FAN_SPEED`) is sent on the wire as address `0x0001`."
    )
    lines.append("")
    lines.append(
        "**NOTE — Firmware write validation (silent rejection):** When an out-of-range value is written to a Holding Register "
        "via `FC 0x06`, the C200E returns a **normal Modbus ACK** (no exception `0x03`) and **silently discards** the write, "
        "keeping the previous register value. Controllers must enforce `[Min, Max]` client-side and read back after `~150–200 ms`."
    )
    lines.append("")
    lines.append("### Table of Contents")
    lines.append("")
    lines.append("1. Information")
    for idx, (title, _, _) in enumerate(SECTIONS, start=2):
        lines.append(f"{idx}. {title}")
    lines.append(f"{len(SECTIONS) + 2}. Verified Raw Hex Command Cheatsheet")
    lines.append(f"{len(SECTIONS) + 3}. Operational Behavior & Hardware Reference")
    lines.append("")

    for idx, (title, summary, regs) in enumerate(SECTIONS, start=2):
        lines.append(f"## {idx}. {title}")
        lines.append("")
        lines.append(summary)
        lines.append("")
        lines.append("| Symbolic register name | Register number | Modbus Register type | Min | Max | Step/choices | Description | Comments | Factor |")
        lines.append("|---|---|---|---:|---:|---|---|---|---:|")
        for r in regs:
            sym = f"**`{r.symbol}`**" if r.danger else f"`{r.symbol}`"
            lines.append(
                f"| {sym} | `{r.reg_number}` | {r.reg_type} | {r.min_val} | {r.max_val} | "
                f"{r.step_choices} | {r.description} | {r.comments} | {r.factor} |"
            )
        lines.append("")

    sec_hex = len(SECTIONS) + 2
    lines.append(f"## {sec_hex}. Verified Raw Hex Command Cheatsheet")
    lines.append("")
    lines.append("All frames below target **Slave ID `1`** and include precomputed **CRC-16/Modbus** (LSB first).")
    lines.append("")
    lines.append("| Operation | FC | Complete Hex Frame |")
    lines.append("|---|---|---|")
    for op, fc, frame in HEX_COMMANDS:
        lines.append(f"| {op} | `{fc}` | `{frame}` |")
    lines.append("")

    sec_ref = sec_hex + 1
    lines.append(f"## {sec_ref}. Operational Behavior & Hardware Reference")
    lines.append("")
    lines.append("- **Startup / Speed / Boost / Shutdown state machine & 163 s live telemetry log:** [`docs/OPERATIONAL_BEHAVIOR.md`](OPERATIONAL_BEHAVIOR.md)")
    lines.append("- **Physical RS-485 bus, TP3 cable mapping, RX pull-up fix & wiring diagram:** [`docs/HARDWARE.md`](HARDWARE.md) / [`docs/wiring-diagram.svg`](wiring-diagram.svg)")
    lines.append("- **Complete read-only JSON baseline snapshot:** [`docs/c200e_baseline_snapshot.json`](c200e_baseline_snapshot.json)")
    lines.append("- **Print-ready landscape PDF edition:** [`docs/Oxygen_C200E_Modbus_Variable_List.pdf`](Oxygen_C200E_Modbus_Variable_List.pdf)")
    lines.append("")
    return "\n".join(lines)


def build_html() -> str:
    # Embed wiring-diagram.png as base64 data URI for self-contained PDF rendering
    png_b64 = base64.b64encode((DOCS / "wiring-diagram.png").read_bytes()).decode("ascii")

    toc_items = ['<li><span class="toc-num">1.</span> Information &amp; Protocol Specification</li>']
    for idx, (title, _, regs) in enumerate(SECTIONS, start=2):
        toc_items.append(
            f'<li><span class="toc-num">{idx}.</span> {html.escape(title)} '
            f'<span class="toc-count">({len(regs)} registers)</span></li>'
        )
    sec_hex = len(SECTIONS) + 2
    sec_op = sec_hex + 1
    sec_hw = sec_op + 1
    toc_items.append(f'<li><span class="toc-num">{sec_hex}.</span> Verified Raw Hex Command Cheatsheet</li>')
    toc_items.append(f'<li><span class="toc-num">{sec_op}.</span> Operational State Machine &amp; Live Capture Summary</li>')
    toc_items.append(f'<li><span class="toc-num">{sec_hw}.</span> Physical RS-485 Wiring &amp; Hardware Reference</li>')

    section_blocks: list[str] = []
    for idx, (title, summary, regs) in enumerate(SECTIONS, start=2):
        rows = []
        for r in regs:
            cls = ' class="danger-row"' if r.danger else ""
            badge_cls = {
                "Coil": "badge-coil",
                "Input": "badge-input",
                "Holding": "badge-holding",
            }[r.reg_type]
            rows.append(
                f"<tr{cls}>"
                f'<td class="col-sym"><code>{html.escape(r.symbol)}</code></td>'
                f'<td class="col-num"><code>{html.escape(r.reg_number)}</code></td>'
                f'<td class="col-type"><span class="badge {badge_cls}">{r.reg_type}</span></td>'
                f'<td class="col-mm">{html.escape(r.min_val)}</td>'
                f'<td class="col-mm">{html.escape(r.max_val)}</td>'
                f'<td class="col-step">{html.escape(r.step_choices)}</td>'
                f'<td class="col-desc">{html.escape(r.description)}</td>'
                f'<td class="col-comm">{html.escape(r.comments)}</td>'
                f'<td class="col-fac">{html.escape(r.factor)}</td>'
                f"</tr>"
            )
        section_blocks.append(
            f'<section class="reg-section">'
            f'<h2><span class="sec-num">{idx}</span> {html.escape(title)}</h2>'
            f'<p class="sec-summary">{html.escape(summary)}</p>'
            f'<table class="var-table">'
            f"<thead><tr>"
            f"<th>Symbolic register name</th>"
            f"<th>Register<br>number</th>"
            f"<th>Modbus<br>Register<br>type</th>"
            f"<th>Min</th>"
            f"<th>Max</th>"
            f"<th>Step/choices</th>"
            f"<th>Description</th>"
            f"<th>Comments</th>"
            f"<th>Factor</th>"
            f"</tr></thead>"
            f"<tbody>{''.join(rows)}</tbody>"
            f"</table>"
            f"</section>"
        )

    hex_rows = "".join(
        f"<tr><td>{html.escape(op.replace('`', ''))}</td>"
        f'<td><code>{html.escape(fc)}</code></td>'
        f'<td><code class="hex">{html.escape(frame)}</code></td></tr>'
        for op, fc, frame in HEX_COMMANDS
    )

    total_regs = sum(len(r) for _, _, r in SECTIONS)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Oxygen X-Air C200E — Modbus Variable List</title>
<style>
  @page {{
    size: A4 landscape;
    margin: 16mm 12mm 14mm 12mm;
    @top-left {{
      content: "OXYGEN X-Air C200E (PRV_MODBUS v1.30)";
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 8.5pt;
      font-weight: 700;
      color: #0369a1;
      border-bottom: 0.75pt solid #0f172a;
      padding-bottom: 3pt;
      margin-bottom: 4pt;
    }}
    @top-center {{
      content: "Oxygen X-Air C200E Modbus variable list";
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 11pt;
      font-weight: 700;
      color: #0f172a;
      border-bottom: 0.75pt solid #0f172a;
      padding-bottom: 3pt;
      margin-bottom: 4pt;
    }}
    @top-right {{
      content: counter(page) " (" counter(pages) ")";
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 9pt;
      color: #334155;
      border-bottom: 0.75pt solid #0f172a;
      padding-bottom: 3pt;
      margin-bottom: 4pt;
    }}
    @bottom-left {{
      content: "Oxygen X-Air C200E · Valtronika PRV_MODBUS v1.30 · Empirically Verified Reference";
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 7.5pt;
      color: #475569;
      border-top: 0.5pt solid #94a3b8;
      padding-top: 3pt;
    }}
    @bottom-right {{
      content: "en_GB · Rev 1.0 (2026-12-05)";
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 7.5pt;
      color: #475569;
      border-top: 0.5pt solid #94a3b8;
      padding-top: 3pt;
    }}
  }}

  * {{ box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    font-size: 8.5pt;
    line-height: 1.35;
    color: #0f172a;
    margin: 0;
  }}

  h1, h2 {{
    margin: 10pt 0 4pt 0;
    font-size: 13pt;
    font-weight: 700;
    color: #0f172a;
    page-break-after: avoid;
    break-after: avoid;
  }}
  .sec-num {{
    display: inline-block;
    min-width: 18pt;
    color: #0369a1;
  }}
  h3 {{
    margin: 8pt 0 3pt 0;
    font-size: 9.5pt;
    font-weight: 700;
    color: #1e293b;
  }}
  p {{ margin: 0 0 5pt 0; }}
  .sec-summary {{
    color: #475569;
    font-size: 8.2pt;
    margin-bottom: 5pt;
    page-break-after: avoid;
    break-after: avoid;
  }}

  /* Cover / Page 1 Info Grid */
  .info-grid {{
    display: flex;
    gap: 14pt;
    margin-top: 4pt;
  }}
  .info-left {{ flex: 1.35; }}
  .info-right {{ flex: 1.0; }}

  .note-box {{
    border-left: 3pt solid #0369a1;
    background: #f0f9ff;
    padding: 5pt 8pt;
    margin: 6pt 0;
    font-size: 8.1pt;
  }}
  .warn-box {{
    border-left: 3pt solid #dc2626;
    background: #fef2f2;
    padding: 5pt 8pt;
    margin: 6pt 0;
    font-size: 8.1pt;
  }}

  .toc {{
    list-style: none;
    padding: 0;
    margin: 4pt 0 0 0;
    columns: 1;
    font-size: 8.5pt;
  }}
  .toc li {{
    padding: 2pt 0;
    border-bottom: 0.4pt dotted #cbd5e1;
  }}
  .toc-num {{
    display: inline-block;
    width: 18pt;
    font-weight: 700;
    color: #0369a1;
  }}
  .toc-count {{
    color: #64748b;
    font-size: 7.5pt;
  }}

  /* Tables matching SAVECair engineering aesthetic */
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 4pt 0 8pt 0;
  }}
  .meta-table th, .meta-table td {{
    border: 0.6pt solid #475569;
    padding: 3.5pt 5pt;
    text-align: left;
    font-size: 8pt;
  }}
  .meta-table th {{
    background: #f1f5f9;
    font-weight: 700;
  }}

  .var-table {{
    table-layout: fixed;
    font-size: 7.5pt;
  }}
  .var-table thead {{
    display: table-header-group;
  }}
  .var-table tr {{
    page-break-inside: avoid;
    break-inside: avoid;
  }}
  .var-table th {{
    border: 0.6pt solid #334155;
    background: #f1f5f9;
    padding: 3.5pt 4pt;
    text-align: left;
    font-weight: 700;
    vertical-align: top;
    color: #0f172a;
  }}
  .var-table td {{
    border: 0.5pt solid #64748b;
    padding: 3pt 4pt;
    vertical-align: top;
    word-wrap: break-word;
    overflow-wrap: break-word;
  }}

  /* Column widths tailored to landscape A4 (~273mm usable) */
  .var-table th:nth-child(1), .col-sym  {{ width: 19%; }}
  .var-table th:nth-child(2), .col-num  {{ width: 7%; white-space: nowrap; }}
  .var-table th:nth-child(3), .col-type {{ width: 6.5%; }}
  .var-table th:nth-child(4), .col-mm   {{ width: 4.5%; text-align: right; }}
  .var-table th:nth-child(5)            {{ width: 4.5%; text-align: right; }}
  .var-table th:nth-child(6), .col-step {{ width: 11.5%; }}
  .var-table th:nth-child(7), .col-desc {{ width: 20%; }}
  .var-table th:nth-child(8), .col-comm {{ width: 22.5%; color: #334155; }}
  .var-table th:nth-child(9), .col-fac  {{ width: 4.5%; text-align: right; }}

  .danger-row {{
    background: #fef2f2;
  }}
  .danger-row .col-sym code {{
    color: #b91c1c;
    font-weight: 700;
  }}

  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 7.2pt;
  }}
  code.hex {{
    font-size: 7.8pt;
    color: #0f172a;
  }}

  .badge {{
    display: inline-block;
    padding: 0.5pt 3.5pt;
    border-radius: 2pt;
    font-size: 6.8pt;
    font-weight: 700;
  }}
  .badge-coil    {{ background: #f3e8ff; color: #6b21a8; }}
  .badge-input   {{ background: #e0f2fe; color: #0369a1; }}
  .badge-holding {{ background: #fef3c7; color: #92400e; }}

  .page-break {{ page-break-before: always; break-before: page; }}
  .reg-section {{ margin-bottom: 10pt; }}

  .state-grid {{
    display: flex;
    gap: 10pt;
    margin-top: 6pt;
  }}
  .state-card {{
    flex: 1;
    border: 0.6pt solid #94a3b8;
    border-radius: 4pt;
    padding: 6pt 8pt;
    background: #ffffff;
    font-size: 7.8pt;
  }}
  .state-card h4 {{
    margin: 0 0 4pt 0;
    font-size: 8.5pt;
    color: #0369a1;
  }}
  .state-card ul {{
    margin: 0;
    padding-left: 12pt;
  }}
  .state-card li {{ margin-bottom: 2.5pt; }}

  .diagram-wrap {{
    text-align: center;
    margin-top: 4pt;
  }}
  .diagram-wrap img {{
    max-width: 100%;
    max-height: 158mm;
    border: 0.6pt solid #cbd5e1;
    border-radius: 4pt;
  }}
</style>
</head>
<body>

<!-- PAGE 1: INFORMATION & TABLE OF CONTENTS -->
<h1><span class="sec-num">1</span> Information</h1>
<p>
  MODBUS RTU is a serial master/slave protocol used to monitor and control the <strong>Oxygen X-Air C200E</strong>
  ventilation unit equipped with the <strong>UAB Valtronika</strong> controller board
  (<code>PRV_MODBUS VERSIJA 1.30</code>, S/N <code>2023/11</code>, build <code>130</code>, unique SN <code>5137</code>).
  This reference consolidates Valtronika's register specification (<code>modbus_adresai.xls</code>) with live
  read/write, range-validation, and operational testing performed directly on the unit ({total_regs} total registers).
</p>

<div class="info-grid">
  <div class="info-left">
    <h3>Serial &amp; Bus Configuration</h3>
    <table class="meta-table">
      <tr><th>Parameter</th><th>Value</th><th>Verification</th></tr>
      <tr><td>Physical interface</td><td>RS-485 half-duplex (<code>A</code>, <code>B</code>, <code>GND</code>)</td><td>Port <code>X20</code> / TP3 <code>HE1402</code> cable (isolate <code>+24V</code>)</td></tr>
      <tr><td>Baud rate &amp; framing</td><td><strong>19200 baud, 8-N-1</strong></td><td>Confirmed by Valtronika &amp; live bus</td></tr>
      <tr><td>Slave ID</td><td><strong>1</strong></td><td>Disconnect <code>TP3_V1.1</code> wall panel before TX</td></tr>
      <tr><td>Function codes</td><td><code>0x01</code>, <code>0x02</code>, <code>0x03</code>, <code>0x04</code>, <code>0x05</code>, <code>0x06</code>, <code>0x10</code></td><td><code>FC 0x06</code> &amp; <code>FC 0x10 (qty=1)</code> both verified live</td></tr>
    </table>

    <h3>MODBUS Register Tables</h3>
    <table class="meta-table">
      <tr><th>Reference</th><th>Type</th><th>Access</th><th>Function Codes</th><th>Description</th></tr>
      <tr><td><code>0x</code></td><td>Coil</td><td>R / W</td><td><code>0x01</code>, <code>0x05</code></td><td>Single-bit status, alarms, filter warnings, command triggers, config flags</td></tr>
      <tr><td><code>3x</code></td><td>Input Register</td><td>R</td><td><code>0x04</code></td><td>16-bit read-only sensors, PID outputs, fan outputs/tachometers, version</td></tr>
      <tr><td><code>4x</code></td><td>Holding Register</td><td>R / W</td><td><code>0x03</code>, <code>0x06</code>, <code>0x10</code></td><td>16-bit setpoints, trimmers, timers, PID gains, hardware config</td></tr>
    </table>

    <div class="note-box">
      <strong>NOTE — Zero-Based Addressing:</strong> All register numbers (<code>0x0000</code>, <code>3x0000</code>, <code>4x0000</code>)
      are <strong>zero-based raw wire addresses</strong> (NOT 40001 offset). For example, <code>4x0001</code> (<code>REG_FAN_SPEED</code>)
      is transmitted as wire address <code>0x0001</code>. Scaled values follow <code>real_value = raw × Factor</code>.
    </div>

    <div class="warn-box">
      <strong>CRITICAL — Silent Write Rejection &amp; Restricted Registers:</strong>
      Out-of-range writes via <code>FC 0x06</code> receive a <strong>normal Modbus ACK</strong> (no exception <code>0x03</code>)
      and are <strong>silently ignored</strong> (previous value kept). Always enforce limits client-side and read back after ~150–200 ms.
      <strong>NEVER write</strong> Holding <code>4x0089–4x0101</code> (<code>4x0100 = GoToBoot</code>) or Coils <code>0x0071–0x0072</code> (<code>ResetSystem</code>/<code>ResetFactory</code>).
    </div>
  </div>

  <div class="info-right">
    <h3>Table of Contents</h3>
    <ul class="toc">
      {''.join(toc_items)}
    </ul>
  </div>
</div>

<div class="page-break"></div>

<!-- SECTIONS 2..10: REGISTER TABLES -->
{''.join(section_blocks)}

<!-- SECTION 11: HEX CHEATSHEET -->
<div class="page-break"></div>
<h2><span class="sec-num">{sec_hex}</span> Verified Raw Hex Command Cheatsheet</h2>
<p class="sec-summary">Complete binary Modbus RTU frames (Slave ID 1, 19200 8N1) with machine-verified CRC-16/Modbus (LSB first).</p>
<table class="meta-table">
  <thead><tr><th style="width:48%;">Operation</th><th style="width:12%;">FC</th><th style="width:40%;">Complete Hex Frame (incl. CRC-16)</th></tr></thead>
  <tbody>{hex_rows}</tbody>
</table>

<!-- SECTION 12: OPERATIONAL BEHAVIOR -->
<div class="page-break"></div>
<h2><span class="sec-num">{sec_op}</span> Operational State Machine &amp; Live Capture Summary</h2>
<p class="sec-summary">Empirically verified during a 163-second live operational run (<code>REG_FAN_SPEED=30 → 60 → Boost 100 → Off</code> with <code>SAFtrimmer=30</code>, <code>EAFtrimmer=100</code>, zero alarms).</p>

<div class="state-grid">
  <div class="state-card">
    <h4>1. Startup Routine (<code>4x0000 = 1</code>)</h4>
    <ul>
      <li><strong>t = 0–5 s:</strong> <code>InDampOpen</code> asserts immediately; <code>MainPid=75</code>; <code>SAF/EAF=29</code>; RPM stays 0.</li>
      <li><strong>t ≈ 10 s:</strong> <code>Working</code> coil asserts.</li>
      <li><strong>t ≈ 15 s:</strong> Matches <code>PreVentilationTime=15 s</code> — fans begin spinning (<code>400 → 1700 → 4350</code> raw tach).</li>
      <li><strong>t ≈ 35 s:</strong> <code>BypasPid</code> engages (<code>98</code>); <code>Bypas</code> modulates <code>95–100%</code>.</li>
    </ul>
  </div>
  <div class="state-card">
    <h4>2. Speed, Trimmer Cap &amp; Boost</h4>
    <ul>
      <li><strong>Speed 30 → 60%:</strong> <code>EAF</code> jumps <code>29 → 60</code> (<code>EAFrpm ~4285 → 7300</code>).</li>
      <li><strong>Trimmer Ceiling:</strong> <code>SAF</code> stayed at <code>29</code> even at 60% &amp; 100% Boost because <code>SAFtrimmer=30</code>.</li>
      <li><strong>StartBoost (<code>0x0073</code>):</strong> <code>BoostOn=1</code>, <code>EAF → 100</code>, <code>EAFrpm → 9361</code>.</li>
      <li><strong>StopBoost (<code>0x0074</code>):</strong> Clears <code>BoostOn</code> in ~5–10 s; <code>EAF → 60</code>.</li>
    </ul>
  </div>
  <div class="state-card">
    <h4>3. Shutdown &amp; Tachometer Scaling</h4>
    <ul>
      <li><strong>Stop (<code>4x0000 = 0</code>):</strong> Fans drop to 0, then execute a <strong>~15 s low-speed cool-down spin</strong> (<code>SAF/EAF=29</code>) before full stop (<code>stat=-</code>).</li>
      <li><strong>Tachometer note:</strong> <code>SAFrpm/EAFrpm</code> (~9360 at 100%) are raw tach counts/min (~3 pulses/rev for ~3100 RPM EC fan), not direct RPM.</li>
      <li><strong>RX Pull-up fix:</strong> Enabling MCU pull-up on RX eliminated <code>0xFF/0xC5</code> turnaround glitches (0 errors across 100+ frames).</li>
    </ul>
  </div>
</div>

<h3>Selected Live Telemetry Snapshots (163 s Run)</h3>
<table class="meta-table">
  <thead>
    <tr>
      <th>Time</th><th>Phase</th><th>On</th><th>Spd</th><th>TJ (°C)</th><th>TL (°C)</th><th>TA (°C)</th>
      <th>TE (°C)</th><th>DR (%)</th><th>SAF</th><th>EAF</th><th>SAFrpm</th><th>EAFrpm</th><th>Bypas</th><th>Active Coils</th>
    </tr>
  </thead>
  <tbody>
    <tr><td>0.4 s</td><td>IDLE</td><td>0</td><td>30</td><td>20.9</td><td>16.3</td><td>19.5</td><td>17.6</td><td>55.0</td><td>0</td><td>0</td><td>0</td><td>0</td><td>100</td><td>—</td></tr>
    <tr><td>5.7 s</td><td>SPINUP_30</td><td>1</td><td>30</td><td>20.9</td><td>16.3</td><td>19.5</td><td>17.6</td><td>55.1</td><td>29</td><td>29</td><td>0</td><td>0</td><td>100</td><td>InDampOpen</td></tr>
    <tr><td>16.1 s</td><td>SPINUP_30</td><td>1</td><td>30</td><td>21.0</td><td>16.3</td><td>19.5</td><td>17.6</td><td>55.2</td><td>29</td><td>29</td><td>400</td><td>400</td><td>100</td><td>Working, InDampOpen</td></tr>
    <tr><td>26.5 s</td><td>SPINUP_30</td><td>1</td><td>30</td><td>21.0</td><td>16.3</td><td>19.5</td><td>17.6</td><td>55.2</td><td>29</td><td>29</td><td>4500</td><td>4075</td><td>100</td><td>Working, InDampOpen</td></tr>
    <tr><td>78.7 s</td><td>SPINUP_30</td><td>1</td><td>30</td><td>20.9</td><td>13.1</td><td>19.6</td><td>17.1</td><td>55.0</td><td>29</td><td>29</td><td>4367</td><td>4275</td><td>100</td><td>Working, InDampOpen</td></tr>
    <tr><td>94.4 s</td><td>RUN_60</td><td>1</td><td>60</td><td>20.9</td><td>12.3</td><td>19.6</td><td>16.8</td><td>54.9</td><td>29</td><td>60</td><td>4387</td><td>7868</td><td>95</td><td>Working, InDampOpen</td></tr>
    <tr><td>120.8 s</td><td>BOOST_ON</td><td>1</td><td>60</td><td>20.8</td><td>10.9</td><td>19.6</td><td>16.3</td><td>54.9</td><td>29</td><td>100</td><td>4295</td><td>8626</td><td>95</td><td>Working, InDampOpen, BoostOn</td></tr>
    <tr><td>131.3 s</td><td>BOOST_OFF</td><td>1</td><td>60</td><td>20.7</td><td>10.4</td><td>19.6</td><td>16.2</td><td>54.9</td><td>29</td><td>60</td><td>4350</td><td>8561</td><td>100</td><td>Working, InDampOpen</td></tr>
    <tr><td>147.1 s</td><td>SHUTDOWN</td><td>0</td><td>30</td><td>20.7</td><td>9.8</td><td>19.6</td><td>16.0</td><td>54.9</td><td>29</td><td>29</td><td>1235</td><td>3283</td><td>100</td><td>Working, InDampOpen (cool-down)</td></tr>
    <tr><td>162.8 s</td><td>SHUTDOWN</td><td>0</td><td>30</td><td>20.7</td><td>9.7</td><td>19.6</td><td>15.9</td><td>54.5</td><td>0</td><td>0</td><td>1167</td><td>1318</td><td>100</td><td>— (stopped)</td></tr>
  </tbody>
</table>

<!-- SECTION 13: PHYSICAL WIRING DIAGRAM -->
<div class="page-break"></div>
<h2><span class="sec-num">{sec_hw}</span> Physical RS-485 Wiring &amp; Hardware Reference</h2>
<p class="sec-summary">Oxygen X-Air C200E (Port X20 / TP3 <code>HE1402</code> 4-wire cable) connected via Waveshare <code>3485/485</code> (<code>SP3485</code>) transceiver to the Waveshare ESP32-S3-Touch-LCD-3.5 Rev2.0 test rig.</p>
<div class="diagram-wrap">
  <img src="data:image/png;base64,{png_b64}" alt="Oxygen C200E RS-485 Wiring Diagram">
</div>

</body>
</html>
"""


def main() -> None:
    md_path = DOCS / "MODBUS_PROTOCOL.md"
    md_path.write_text(build_markdown(), encoding="utf-8")
    print(f"Wrote {md_path} ({md_path.stat().st_size:,} bytes)")

    html_path = Path("/tmp/oxygen_c200e_manual.html")
    html_path.write_text(build_html(), encoding="utf-8")

    pdf_path = DOCS / "Oxygen_C200E_Modbus_Variable_List.pdf"
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            f"file://{html_path}",
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    print(f"Wrote {pdf_path} ({pdf_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
