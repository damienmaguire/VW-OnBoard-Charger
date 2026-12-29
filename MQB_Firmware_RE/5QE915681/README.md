# VW MQB Onboard Charger `5QE915681` (SW `0721`, build 2016-11-15) — Bench CAN Reverse-Engineering

Prepared 23 Dec 2026 (Europe/Dublin) by Ian · ISN Analysis Node · for Damien Maguire's open-source EV-conversion work (owned hardware, bench integration only).

Evidence labels: **[C]** confirmed from firmware bytes/code · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community source (not derived from this firmware)

---

## 1. Immobiliser / Protection Check (Presence Only)

| Question | Answer | Evidence |
|---|---|---|
| Immobiliser / ISN / EWS challenge-response? | **NO** | `[C]` Full charge-enable chain traced end-to-end (`FUN_0007ea24` → `FUN_001acb90` → `FUN_00076fbc` → `FUN_0007fd84`). No immobiliser routine exists. `Kessy_11` (`0x1F1`) reads only 1 bit (`13|1`, likely plug-unlock permission `[I]`). |
| SecOC (authenticated CAN messages)? | **NO** | `[C]` Only classic VW AUTOSAR E2E Profile 2 (CRC-8H2F poly `0x2F` + 4-bit counter + public DataID). Integrity check only, no secret key. |
| SFD (Schutz Fahrzeug-Diagnose)? | **Not applicable** | `[I]` 2016 firmware pre-dates SFD. |
| Component Protection (CP) / Gateway Auth in charge-enable path? | **NO in charge-enable path** | `[C]` Zero CP or gateway-auth checks anywhere in the charge-enable path (`FUN_0007ea24` → `FUN_001acb90` → `FUN_00076fbc`). No CP/KS strings or tables in `FD_01`. |
| Can it run standalone on the bench? | **YES (no crypto/CP blocker)** | `[C]` Requires proper wake + periodic RX frames (including valid E2E CRC/counter on `0x503` `HVK_01` and `0x040` `Airbag_01`) + hardware inputs below. |

---

## 2. Exact Bench Bring-Up Requirements

### A. Hardware Inputs Required
| Input | Requirement | Evidence |
|---|---|---|
| **KL30 (+12 V)** | Clean 12 V supply to main power pins. | `[I]` Standard automotive OBC power |
| **KL15 (Ignition)** | Supplied via CAN `Klemmen_Status_01` (`0x3C0` byte 2 bit 1 = `1`, which calls `ComM_RequestComMode(4, 2)` FULL_COMMUNICATION) `[C]`; physical KL15 pin if wired `[I]`. | `[C]` `FUN_00097170`, `FUN_000e18bc` |
| **CAN Bus (Bus 1 — Vehicle)** | **500 kbit/s**, 16 TQ, **81.25% sample point**, SJW = 3 TQ (FlexCAN_0 `0xFFFC0000`, `CTRL1 = 0x01BA0003` @ 16 MHz XOSC), 120 Ω termination. | `[C]` `FUN_00059610`, `0x1B61F0`, `0x1B6218` |
| **HVDC Battery Bus** | Connected HV battery / DC load within pack window (firmware checks HVDC readiness `-0x6048 == 1` and uses 400 V safety fallback if voltage invalid >90 ms). | `[C]` `FUN_00076fbc`, `FUN_001acb90`, `FUN_0008f380` |
| **AC Mains Input** | Two-phase AC input (`EV_OBCTwoPhaseDT2AU736_002`), live AC voltage monitored in `LAD_01` (`15|9`, 1 V/LSB). | `[C]` ODX + `FUN_0007fd84` |
| **CP (Control Pilot) & PP (Proximity Pilot)** | Standard IEC 61851 EVSE CP PWM (State B → C) and PP resistor (13/20/32/63 A reported in `LAD_02` `32|3`). CP/PP plug-in also acts as a hardware wake source (`FUN_00097170`). Exact mV/Ω thresholds are in sub-controller/cal `[U]`. | `[C]` wake & `LAD_02`, `[I]` IEC 61851 |
| **HVIL (High-Voltage Interlock Loop)** | Closed HVIL loop required (hardware/interlock readiness `-0x5f59 == 1` and no fault `-0x5f64 == 0` are mandatory preconditions in `FUN_00076fbc`). | `[C]` `FUN_00076fbc`, `[I]` pinout |
| **Plug Lock Actuator / Feedback** | Plug-lock state (`-0x5fe7` in `FUN_00076fbc`): states `6, 9, 10` force charge-enable `cVar14 = 0` (inhibit charging). Actuator feedback must not indicate lock fault. | `[C]` `FUN_00076fbc` |

### B. Required Vehicle CAN Frames (Bus 1, 500 kbit/s)
Send these periodic frames on Bus 1 to wake the charger and satisfy the safety/charge-enable gate (`FUN_0007ea24` → `FUN_001acb90` → `FUN_00076fbc`):

| CAN ID | Name | DLC | Send Rate (Firmware Timeout) | E2E Protection | Required Bench Payload / Fields | Evidence |
|---|---|---|---|---|---|---|
| `0x1B0000xx` (ext) | **CanNm Wake** (e.g. `0x1B000000` or `0x1B000044`) | 8 | 200–500 ms (on wake) | None | Standard VW AUTOSAR NM frame (filter `0x1B000000` mask `0x1FFF0000`; OBC own NM node = `0x44`). Note: **`0x570` is NOT used** in this firmware. | `[C]` `0x1B5420`, `FUN_00097170` |
| `0x3C0` | **Klemmen_Status_01** | 4 | 100 ms (timeout **1000 ms**) | None (in FD_01) | **`ZAS_Kl_15` (bit `17|1`, byte 2 bit 1) = `1`** (requests `ComM FULL_COMMUNICATION`). Keep `ZAS_Kl_50` (bit `19|1`) = `0`. | `[C]` `FUN_000e18bc`, `FUN_00097170` |
| `0x503` | **HVK_01** | 8 | **100 ms** (Com timeout **1000 ms**, E2E timeout **510 ms**) | **YES — MANDATORY** (CRC-8H2F byte 0, 4-bit counter byte 1 low nibble, 16-byte DataID table @ `0x1BA474`) | **`HVK_Status` (bit `36|3`, byte 4 bits 4..6) = `1`** (Charge Enable). **2 consecutive CRC errors or >510 ms timeout IMMEDIATELY BLOCKS charging.** | `[C]` `FUN_0007ea24`, `FUN_001acb90` |
| `0x040` | **Airbag_01** | 8 | **100 ms** (timeout **500 ms**) | **YES — MANDATORY** (CRC-8H2F byte 0, 4-bit counter byte 1 low nibble, const DataID `0x40`) | **`AB_Crash_Int` (bit `42|3`, byte 5 bits 2..4) = `0`** (must be `!= 2` and `<= 7`; `== 2` triggers hard abort `0x77`). **2 consecutive CRC errors BLOCKS charging.** | `[C]` `FUN_0007ea24`, `FUN_001acb90` |
| `0x191` | **BMS_01** | 8 | 100 ms (timeout **500 ms**) | None (in FD_01) | Non-error values: `12|12` != `0xFFF`, `24|12` != `0xFFF` (carry battery limits/setpoints; exact V/I scaling `[U]` — do not leave all-0xFF). | `[C]` `FUN_000e0dbc`, `FUN_0007ea24` |
| `0x1A1` / `0x39D` / `0x509` | **BMS_02 / BMS_03 / BMS_10** | 6 / 7 / 5 | 100–200 ms | None | Keep `0x1A1` `23|11` != `0x7FF` & `34|10` != `0x3FF`; `0x39D` `12|10` != `0x3FF`; `0x509` `BMS_10_SoC` (`30|8`) in `0..200` (0.5 %/LSB, e.g. `100` = 50 %). | `[C]` `FUN_0007ea24`, `FUN_000867cc` |
| `0x5A2` | **BMS_04** | 8 | 500 ms (timeout **5000 ms**) | None (in FD_01) | Valid BMS status (byte 2 bits 4..6 safety-monitored with 5000 ms timeout). | `[C]` `FUN_000e0ea8`, `FUN_0007ea24` |
| `0x2AE` | **DCDC_01** | 8 | 100 ms (timeout **500 ms**) | None (in FD_01) | Keep byte 7 (`56|8`) != `0xFF` (safety-monitored with 500 ms timeout). | `[C]` `FUN_000e1178`, `FUN_0007ea24` |
| `0x0FD` / `0x0A8` | **ESP_21 / Motor_12** | 8 / 8 | 100 ms (timeout **500 ms**) | None (in FD_01) | Keep `0x0FD` bytes 4..5 (`32|16`) = `0` (standstill flag) and `0x0A8` bytes 6..7 (`48|16`) = `0` (engine stopped flag). | `[C]` `FUN_000e157c`, `FUN_000e1a04`, `FUN_0007ea24` |
| `0x578` | **BMS_DC_01** | 8 | 100 ms (optional for AC) | YES (const DataID `0x48`) | Logs DEM `0xA7`/`0xA8` after 1000 ms if CRC/counter bad, but **NOT in the AC charge-enable gate** (`FUN_001acb90`). | `[C]` `FUN_0007ea24`, `FUN_001acb90` |

> **What remains `[U]` for live bench confirmation:** exact numeric V/I setpoint field mapping inside `BMS_01` (`0x191`) / `BMS_02` (`0x1A1`) / `BMS_03` (`0x39D`) / `BMS_07` (`0x5CA`) (all bit positions are `[C]`, physical units/scaling inside the 17.6 KB Simulink model `FUN_00182ef8` are `[U]`) and whether `0x5A2`/`0x2AE`/`0x0FD`/`0x0A8` are strictly required or only log DEM faults on a live bench.

---

## 3. Multi-Processor Flash Package (`FL_5QE915681_0721.odx`)

All 5 flash blocks are unencrypted/uncompressed (`ENCRYPT-COMPRESS-METHOD = 00`) `[C]`:

| Block | Size | Architecture | Confirmed Role |
|---|---|---|---|
| `FD_01FLASHDATA.bin` | 1,834,976 B | **NXP/Freescale MPC56xx PowerPC e200 VLE** (loaded at `0x40000`, FlexCAN_0 `0xFFFC0000` + FlexCAN_3 `0xFFFCC000`) `[C]` | Main AUTOSAR Com/PduR/CanIf/CanNm/E2E + Simulink charge-control & ASIL safety MCU `[C]` |
| `FD_02FLASHDATA.bin` | 491,488 B | **ARM Cortex-M (Thumb)** (vector table @ `+0x10`: SP=`0x20002958`, Reset=`0x00200031`, MMIO `0x400FE000`/`0x400FB000`) `[C]` | Auxiliary/communications or pilot/safety sub-controller `[I]` |
| `FD_03FLASHDATA.bin` | 507,872 B | **TI C2000 (TMS320F28xxx) DSP**, big-endian 16-bit word order (`44x EALLOW`, `45x EDIS`, `63x LRETR`, `5x IRET`) `[C]` | Power-stage digital control DSP #1 (PFC / Phase 1 or primary stage) `[I]` |
| `FD_04FLASHDATA.bin` | 114,656 B | **TI C2000 (TMS320F28xxx) DSP**, big-endian 16-bit word order (`38x EALLOW`, `38x EDIS`, `114x LRETR`, PIE table @ `0x14000` → `0x003EE7C1`) `[C]` | Power-stage digital control DSP #2 (DC-DC / Phase 2 or secondary stage) `[I]` |
| `FD_05FLASHDATA.bin` | 12,256 B | **Microchip Enhanced Mid-Range PIC16F1xxx** (14-bit words: `MOVLP 0x08`, `GOTO 0x01A`, `RETLW` table) `[C]` | Small supervisory / pilot / standby housekeeping MCU `[I]` |

---

## 4. Files in This Directory

| File | Contents |
|---|---|
| `MQB_5QE915681_BENCH_CAN_SPEC.md` | Full CAN bus map, FlexCAN bit timing, exact bench bring-up guide, E2E spec & fault gating, TX cycle times, RX timeouts, and decoded signal tables |
| `MQB_5QE915681_LIMITS_AND_SENSORS.md` | Proven numeric limits, cooling-demand & HV-safe thresholds, ADC temperature tables, and 5-block architecture breakdown |
| `MQB_5QE915681_AUDIT_PASSES.md` | Passes 1–4 methodology, verification results, and residual unknowns |
| `MQB_5QE915681_CODE_OUT_AND_BENCH_BRINGUP.md` | Pass 5 UDS `DID 0x0600` coding analysis, `[C]` vs `[X]` minimal 4-frame bench matrix, and step-by-step standalone bring-up sequence |
| `vw_mqb_5qe915681.dbc` | Vehicle bus (Bus 1, 500 kbit/s): **98 messages, 188 signals**, `cantools` `strict=True` verified (6,300/6,300 random round-trips exact) |
| `vw_mqb_5qe915681_bus0_internal.dbc` | Internal bus (Bus 0, 500 kbit/s): 33-message ID/DLC skeleton, `cantools` `strict=True` verified |

## Pass 5 Update (29 Dec 2026)
- Confirmed 6-byte UDS coding **`DID 0x0600`** (`0x17A248`, RAM `0x400130E4..0x400130E9`, writable in Extended Session `0x03` without `0x27` SecurityAccess after `0xF198`/`0xF199`) **[C]**.
- Proved in `FUN_0007ea24` why **`0x040 Airbag_01` can be omitted completely** on the bench (only 2 consecutive wrong CRCs or `AB_Crash_Int == 2` block charging), corroborating community 4-frame standalone runs (`0x191`, `0x1A1`, `0x3C0`, `0x503`) **[C+X]** — see [`MQB_5QE915681_CODE_OUT_AND_BENCH_BRINGUP.md`](MQB_5QE915681_CODE_OUT_AND_BENCH_BRINGUP.md).
