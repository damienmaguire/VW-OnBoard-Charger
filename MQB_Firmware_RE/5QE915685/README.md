# VW MQB Onboard Charger `5QE915685` (SW `4635`, Kostal RH850) – Bench CAN Reverse Engineering

Source: plaintext ODX `FL_5QE915685_4635_OBC.odx` (flash data block `FD_00FLASHDATA.bin`, 1,933,312 B, CRC32 `A14C53D6` matches ODX; load base `0x00020000`).
Evidence tags: **[C]** confirmed from raw firmware bytes/disassembly, **[I]** inferred from confirmed firmware structure, **[H]** hypothesis, **[U]** undetermined / not recovered.

## Plain-Language Summary
* **Hardware & Power Class:** Kostal single-phase onboard charger on a **Renesas RH850 (V850E3v5 LE)** MCU with a separate power-stage DSP (`SSM_dspFlashCpuReq_m`) [C]. Firmware ID string `EV_OBCSinglPhaseKLOMQB16P` confirms **single-phase, 16 A class (~3.6 kW at 230 V)** [C string, I kW]. **No LV DC-DC converter** and **no V2L/bidirectional mode** (only AC-to-HV-DC charging) [C].
* **CAN Bus:** Two classic-CAN channels (no CAN FD, DLC <= 8) [C]. Channel 0 carries all functional, NM, BAP, and UDS traffic; Channel 1 carries only two debug frames (`0x1BFE2601`, `0x1BFE2201`) [C]. Bit-timing register `0x022B0004` on both channels -> **500 kbit/s** assuming 40 MHz CAN clock [C register, I clock].
* **Immobiliser / Component Protection / SecOC / SFD Verdict:** **No blocker found** [C presence scan]. No AES S-boxes, SHA/MD5/CMAC tables, or SecOC/SFD/immo/CP strings exist in the application or erase routine [C]. Message integrity is **AUTOSAR E2E Profile 2 (CRC-8H2F + 4-bit alive counter)** — a deterministic checksum, not a secret, reproducible on a bench using the 17 extracted DataID tables [C].
  * Scope note: ODX flash-programming security metadata (FW signature, SA2) and UDS `0x27` are out of scope and were not examined.

## Exact Bench Bring-Up Requirements (Quick Reference)
Full frame-by-frame tables, DataIDs, and code addresses are in `MQB_5QE915685_BENCH_CAN_SPEC.md` Section 6.

### 1. Required Hardware Inputs
* **KL30 (+12 V battery):** **9.00–17.00 V** (`9,001..16,999 mV` in `0x5841A`) required to assert `CanMon` enable condition bit 0 [C].
* **KL15 (Ignition):** Delivered over CAN via **`0x3C0` bit 17 (`ZAS_Kl_15`, `sb=17:1`)** [C]; no separate hardwired KL15 pin is required to wake CAN comms, though EVSE plug-in (`SSM_wakeupPlugMonState_m`) can also wake the unit independently [C].
* **AC Mains (L1/N/PE):** Single-phase 230 V AC (DSP measures `0..509 V`, 1 V/LSB in `0x564`; AC current `0..200` in `0x38B`, ~0..20.0 A [I]) [C].
* **HVDC Bus (HV+/HV-):** Traction battery / programmable HV DC sink/supply (DSP measures `0..1021 V`, 1 V/LSB in `0x564`; HV voltage setpoint to DSP `0x6AC9C` is `0..1021 V`, 1 V/LSB) [C].
* **IEC 61851 Control Pilot (CP):** Must present valid +12 V (State A: `11.00–13.59 V`) -> +9 V (State B: `7.97–10.55 V`) -> +6 V (State C: `4.94–7.50 V`, wake/state-change callback threshold `> 4,936 mV` in `0x801FC`) with 1 kHz PWM duty (`0.1%/LSB`, `0x8991A`) and frequency (`1 Hz/LSB`, `0x898BC`) [C].
* **Proximity Pilot (PP):** Must present valid cable-coding voltage on PP (`0x8954E`, mV) [C]; exact PP-ohm-to-amp lookup table in `HVLM` remains [U].
* **HVIL:** Hardware interlock loop must be closed (monitored by `HVLM`/DSP; exact sense pin/threshold [U]).
* **Plug Lock Actuator (`OSEM`):** Inlet lock motor/sense monitored by `OSEM` against ROM thresholds `olThresV = 200`, `csThresV = 20` (`@0x353B0`) [C] (exact unit mV/mA/ADC counts [U]); actuator/S2 commands driven via `0x8C8C0` / `0x8CE38` [C].
* **Coolant Loop:** Coolant temperature sensor (`ISEM` `0x80BA8`) must read valid (not `0x7FFE`/`0x7FFF` fault, which forces current setpoint to 0 in `0x5FE20` and thermal state to 0 in `0x693CE`) [C].

### 2. Required CAN Wake & Periodic RX Frames (500 kbit/s, Channel 0)
* **Minimum to wake CAN & keep `FULL_COMM` active [C]:**
  * **`0x3C0`** (DLC 4, E2E Profile 2, DataID `@0x3FBB8`, `CanMon` timeout 201 ticks ~2 s): set **`ZAS_Kl_15` (`sb=17:1`) = `1`** with valid CRC-8H2F (`byte 0`) and incrementing 4-bit BZ (`byte 1 low nibble`). Dropping `ZAS_Kl_15` to `0` or letting `0x3C0` time out releases comm user 2 (`0x53554(2)`) [C].
* **6 ASIL E2E RX Frames required by `HVLM` (failed E2E CRC/Alive or timeout sets ASIL error `0xB486`/`0xFC67` and inhibits charging [C]):**
  * `0x3C0` (DLC 4, DataID `@0x3FBB8`, `ZAS_Kl_15` `17:1`), `0x040` (DLC 8, DataID `@0x3FB40`, crash status `42:3` = no-crash), `0x0CF` (DLC 8, DataID `@0x3FB88`, 8 ASIL signals incl. `21:1`, `24:15`, `52:12`), `0x503` (DLC 8, DataID `@0x3FBA0`, 4 ASIL signals incl. `36:3`), `0x5A2` (DLC 8, DataID `@0x3FB58`, 2 ASIL signals incl. `23:11`), `0x16A954A6` (DLC 8, DataID `@0x3FB70`, `21:3`) [C].
* **6 QM E2E RX Frames + Key Setpoint Non-E2E RX Frames fed into `HVLM` (`0xCD900` -> `0xFEBDE480`) [C]:**
  * QM E2E: `0x2AE` (`24:10`, `56:8`), `0x578` (`12:2`, `52:12`), `0x0FD` (`55:1`, `32:16`), `0x3BE` (`26:1`), `0x641` (`57:2`), `0x187` (`16:3`) — all gated by `CanMon` (`0x557BC`) timeout/CRC/alive flags [C].
  * Non-E2E: `0x12DD54D0` (4 x 13-bit: `12:13`, `25:13`, `38:13`, `51:13`), `0x12DD54D1` (`17:11`, `48:16`), `0x1A555550` (`40:13`, `53:11`), `0x1A5555B0` (`20:10`, `30:10`) [C].
* **What Still Remains [U] for Active Charging Bring-Up:**
  * Inside the Simulink-generated `HVLM` state machine (`0xDE372..`), the exact bit-level mapping of which individual field among `0x0CF`/`0x2AE`/`0x578`/`0x12DD54D0`/`0x1A5555B0` provides the single HV voltage setpoint vs HV current setpoint vs charge-enable enum value (and exact enum numeric codes) remains **[U]** — to be confirmed by live bench capture/replay against `0x564` / `0x67E` / `0x38B`.

## Deliverables in This Folder
1. `MQB_5QE915685_BENCH_CAN_SPEC.md` – Complete CAN bus parameters, **Exact Bench Bring-Up Requirements**, all 16 TX + 38 RX IDs, all 17 E2E DataID tables, TX cycle times, `CanMon` RX timeouts, confirmed TX/RX signal scalings, and Pass 4 `ChaMI`/`HVLM` dataflow.
2. `MQB_5QE915685_LIMITS_AND_SENSORS.md` – Power class, no DC-DC / no V2L verdict, confirmed CP/PP/KL30/coolant/power-loss/`OSEM` plug-lock thresholds, DSP interface, and UDS/BAP/NM IDs.
3. `MQB_5QE915685_AUDIT_PASSES.md` – Pass 1 through Pass 4 reverse-engineering log, corrections, and independent Python + `cantools` verification results.
4. `vw_mqb_5qe915685.dbc` – Complete classic-CAN DBC (**54 messages, 500 signals**: 16 TX + 38 RX), validated strict with `cantools 45.1.2` (0 errors, 0 overlaps, 2,700 random encode/decode round-trip checks passed).

## Pass 5 Update (29 Dec 2026)
- Confirmed from ROM `.data` copy table (`0x137E4C`): **3,300 W** max HV DC output (`0x1382FE`, confirming this is the 3.3 kW DC / 3.6 kW AC MQB PHEV charger), **35 °C / 45 °C / 2 °C** coolant thermal thresholds (`0x138302..06`), and **90.0–264.0 V AC** UV/OV window (`0x13830C..10`) **[C]**.
- Confirmed 6-byte UDS coding **`DID 0x0600`** (`0x441D8`, writable in Extended Session `0x03` without `0x27` SecurityAccess after `0xF198`/`0xF199`); full bit-unpacking and standalone bring-up matrix in [`MQB_5QE915685_CODE_OUT_AND_BENCH_BRINGUP.md`](MQB_5QE915685_CODE_OUT_AND_BENCH_BRINGUP.md) **[C]**.
