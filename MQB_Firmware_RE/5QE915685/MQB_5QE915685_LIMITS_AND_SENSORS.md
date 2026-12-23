# VW MQB `5QE915685` (SW `4635`) – Limits, Sensors, CP/PP/HVIL & UDS

Tags: **[C]** confirmed in raw firmware bytes/disassembly, **[I]** inferred, **[H]** hypothesis, **[U]** undetermined.

## 1. Power Class, DC-DC & Bidirectional / V2L Verdict
* **Power Class:** Firmware ID `EV_OBCSinglPhaseKLOMQB16P` [C] + `0x38B` AC input current range `0..200` (0..20.0 A at 0.1 A/LSB [I]) -> **single-phase 16 A AC onboard charger (~3.6 kW at 230 V)** [I].
* **LV DC-DC Converter:** **None present** [C]. `Cl30Meas` only measures incoming 12 V KL30 supply (`0x5DFD0`), and no DC-DC output control, telemetry, or CAN IDs exist.
* **V2L / V2G / Bidirectional Mode:** **None present** [C]. No discharge/V2L/V2G/bidirectional strings or routines exist, and `0x564` power-loss calculation (`0x6A0EE`) clamps `(P_AC_in - P_DC_out) >= 0`.
* **Architecture:** Separate power-stage DSP communicates with the RH850 (`SSM_dspFlashCpuReq_m`, AC telemetry struct `0xFEBD04E8..F4`, HV DC telemetry struct `0xFEBD04D0..DC`) [C].

## 2. Confirmed Numeric Thresholds & Measurement Ranges [C]

### A. Control Pilot (IEC 61851 CP) Voltage State Classifier (`FUN_ram_0008034c`) [C]
Sampled directly by the OBC via `CpVS` (`0xD18EC`, mV) with glitch counter (`CpVS_cntCpVltgGlitches_m`):
| Firmware State | IEC 61851 Meaning | Confirmed Voltage Window (mV) | Confirmed Window (V) |
|---|---|---|---|
| `1` | State A (unplugged, +12 V) | `11,000 .. 13,591 mV` (`u - 11000 < 0xA20`) | **11.00 .. 13.59 V** |
| `2` | State B (connected, +9 V) | `7,972 .. 10,547 mV` (`u - 0x1F24 < 0xA10`) | **7.97 .. 10.55 V** |
| `3` | State C (ready/charging, +6 V) | `4,937 .. 7,500 mV` (`u - 0x1349 <= 0xA03`) | **4.94 .. 7.50 V** |
| `5` | State E / 0 V (EVSE off/disconnected) | `< 1,414 mV` (`u < 0x586`) | **< 1.41 V** |
| `6` | Fault / State D / Undefined gap | All other voltages (gaps & >= 13.592 V) | Fault / Unsupported |

* **CP PWM Duty Cycle (`0x8991A`):** Reported internally in **0.1% units (`0..1000`)**, scaled `/ 10` to `0..100%` in debug frame `0x7830E` [C]. Exact duty-to-current lookup table constants: **[U]**.
* **CP PWM Frequency (`0x898BC`):** Reported internally in **Hz** (11-bit `0..2047 Hz`) [C].

### B. KL30 (12 V Battery Supply) Operating Window (`FUN_ram_0005841a`) [C]
* Initialized to `0x30D4` (**12,500 mV**) with 5-sample smoothing (`0x5E082`) [C].
* Valid operating window checked in `0x5841A`: `(V_cl30_mV - 9001) < 7999` -> **`9,001 .. 16,999 mV` (9.00 V .. 17.00 V)** [C]. Outside this window clears `CanMon` enable condition bit 0.

### C. Electrical Telemetry Ranges (from TX Builders) [C]
* **AC Input Voltage (`0x564` `15|9`):** `0..509 V` (1 V/LSB, DSP `/ 10`; 510 = init, 511 = error) [C].
* **AC Input Current (`0x38B` `16|8`):** `0..200` raw (254 = init, 255 = error; **0..20.0 A** at 0.1 A/LSB [I]) [C range].
* **HV DC Output Voltage (`0x564` `24|10`):** `0..1021 V` (1 V/LSB, DSP `/ 10`; 1022 = init, 1023 = error) [C].
* **HV DC Output Current (`0x564` `34|10`):** Signed/offset `(s16 / 2) + 510`, raw range `0..1019` (`510` = 0; 1022 = init, 1023 = error) [C].
* **Power (`0x67E` `16|10`):** `0..25,525 W` (25 W/LSB; 1022 = init, 1023 = error) [C].
* **Power Loss (`0x564` `56|8`):** `0..5,060 W` (20 W/LSB, `(P_AC_in - P_DC_out)/20`; 254 = init, 255 = error) [C].
* Note: Exact internal DSP hard-trip OV/UV/OC limits reside in the separate DSP firmware (not in the RH850 image) [I].

### D. Temperature Sensors & Thermal Supervision (`ISEM`, `0xCB5EE`, `0x693CE`) [C]
* **3 temperature channels** fed to thermal manager `0xDA5D4` (`0xCB5EE`):
  1. **System Board Temperature** (`0x80B4C`, `ISEM_sysBoardTempSensDefect_m`), degC, `0x7FFE` = init, `0x7FFF` = sensor defect [C].
  2. **Coolant Water Temperature** (`0x80BA8`, `ISEM_coolWaterTempSensDefect_m`) -> confirms **liquid-cooled** unit [C]. Transmitted on `0x564` byte 6 at **1 degC/LSB, offset -40 degC** (`-40..+213 degC`) [C].
  3. **3rd Temperature Sensor** (`0x80B3E`), clamped `-127..+127 degC` [C].
* **Thermal Derating / Shutdown State Machine (`0x69344` / `0x693CE`):** Compares coolant water temperature against two RAM thresholds `DAT_ram_febd046a` (level 1 / derating) and `DAT_ram_febd046c` (level 2 / over-temp state 3) with hysteresis `DAT_ram_febd046e` [C]. Exact degC values loaded into those RAM addresses: **[U]**.

### E. PP (Proximity Pilot), Plug Lock & HVIL (`OSEM`, `0x8954E`, `0x6F1A2`)
* **PP Voltage (`0x8954E`):** Sampled directly by the OBC in **mV** (scaled `/ 100` = 0.1 V/LSB in debug frame `0x7830E`) [C]. Resistance-to-cable-current thresholds: **[U]**.
* **Interlock / Plug Lock (`OSEM`):** Monitors open-load (`olThresValue`) and short-circuit (`csThresValue`) thresholds with 40-tick debounce (`0x6F1A2`), qualified with PP (`cntIlockOlQualPP`) and actuation counter (`cntIlockActuation`) [C]. Exact mV/mA threshold values and HVIL pinout: **[U]**.

## 3. UDS (ISO-TP) [C IDs, U DIDs/DTCs]
* Physical request `0x744` -> response `0x7AE` (and extended `0x17FC0244` -> `0x17FE0244` / `0x17F00044`).
* Functional request `0x7DF` (and extended `0x17FD0200`); also listens on `0x700`, `0x703`.
* UDS DIDs and DTCs were not decoded in this pass **[U]**.
