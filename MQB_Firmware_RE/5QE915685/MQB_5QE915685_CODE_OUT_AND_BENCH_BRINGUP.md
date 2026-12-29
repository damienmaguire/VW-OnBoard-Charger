# VW MQB `5QE915685` (SW `4635`, Kostal RH850) — Code-Out Matrix & Standalone Bench Bring-Up

Prepared 29 Dec 2026 (Europe/Dublin) for Damien Maguire's open-source EV-conversion work (owned hardware, standalone bench integration only).

Evidence tags: **[C]** confirmed from raw firmware bytes/disassembly · **[I]** inferred from confirmed firmware structure · **[H]** hypothesis · **[U]** undetermined / not recovered · **[X]** external/community source · **[X→bench]** requires live bench verification.

---

## 1. Plain-Language Summary & Power Class
- **This IS the 3.3 kW DC / 3.6 kW AC MQB PHEV single-phase charger:** Pass 5 recovered the ROM `.data` copy table (`0x137E4C`, copying `0x137E98 -> 0xFEBD0000`, length `0x36F8`) and confirmed **`uRamfebd0466 = 3300`** (`ROM 0x1382FE`), which caps HV DC output power in `0x6AE4A` at **3,300 W** after the **93% efficiency factor** (`0x5D / 100`, corresponding to ~3.55 kW / ~15.4 A AC at 230 V, matching firmware ID `EV_OBCSinglPhaseKLOMQB16P`) **[C]**.
- **Immobiliser / CP / SecOC / SFD:** **Clear** — no immobiliser, Component Protection, SecOC, or SFD gate exists anywhere in the application **[C]**. Message integrity is deterministic AUTOSAR E2E Profile 2 (CRC-8H2F + 4-bit counter + DataID) **[C]**.
- **Does `5QE915685` have a UDS coding mechanism?** **YES.** Even though the ODX flash container carries no human-readable coding database, the firmware implements a full 140-entry UDS Dcm DID table (`0x44088..0x44938`) and a 20-entry writable DID table (`0x43CBC`), including **6-byte VW coding at `DID 0x0600`** (`0x441D8`) **[C]**.

---

## 2. UDS Coding Mechanism (`DID 0x0600`) — What Can Be Coded Out

### 2.1 How `DID 0x0600` Works in Firmware `SW 4635` `[C]`
- **UDS Addressing:** Physical request `0x744` / response `0x7AE` (ISO-TP, 500 kbit/s Channel 0) **[C]**.
- **Read (`0x22 06 00`):** Handler `0x73AD8` -> `0x91074`. Returns **6 bytes** from NvM block 4 RAM mirror (`0xFEBE1BFC + 0x17 = 0xFEBE1C13..0xFEBE1C18`). Allowed in Default (`0x01`), Extended (`0x03`), `0x4F`, and `0x40` sessions (`rdSess = 0x1B`) with no security access (`rdSec = 0x03`) **[C]**.
- **Write (`0x2E 06 00 <6 bytes>`):** Pre-check `0x73AB2` -> `0xD66C4`; write handler `0x73B64` -> `0xD5C90`.
  - **Session required:** Extended Diagnostic Session (`0x10 03`), `0x4F`, or `0x40` (`wrSess = 0x0B` against session table `[0x03, 0x4F, 0x02, 0x40, 0x01]` @ `0x44948`) **[C]**.
  - **SecurityAccess (`0x27`) required?** **NO** — `wrSec = 0x03` (bit 0 = locked / no `0x27` allowed) **[C]**.
  - **VW WSC sequence precondition:** Before `0x2E 06 00`, write the 6-byte Workshop Code (`DID 0xF198`, `wrSec = 0x03`, no `0x27`) and 3-byte Programming Date (`DID 0xF199`, `wrSec = 0x03`, no `0x27`) in the same session, otherwise `0xD5C90` returns NRC `0x24` (*RequestSequenceError*) **[C]**.
  - **Firmware validation rule (`0xD5FB2`):** Only checks `(Byte2 >> 5) < 6` (i.e. `Byte 2 bits [7:5]` in `0..5`; values `6..7` return NRC `0x31`) **[C]**.

### 2.2 What `DID 0x0600` Actually Controls in `SW 4635` `[C]`
`FUN_ram_000761c6` unpacks the 6 coding bytes into 36 individual byte flags (`param_1[0x00..0x23]`). Cross-referencing **every caller** of `0x761C6` and `0x91074` in the entire RH850 binary proves that **only 5 coding fields are actively consumed by the RH850 application** (the remaining bits are unpacked into the struct but not directly read by RH850 code **[C]**):

| `DID 0x0600` Byte / Bits | Unpacked Index | Consumer Function | Firmware Effect | Bench Code-Out Value |
|---|---|---|---|---|
| **Byte 5 bit 2** | `[0x1C]` | `0x584C8` -> `CanMon_SetEnCond(0x100)` | Enables `CanMon` enable-condition **bit 8 (`0x0100`)** in `DAT_ram_febde130` **[C]** | Set `0` to suppress bit-8-gated CAN RX timeout monitors **[I / X→bench]** |
| **Byte 1 bit 5** | `[0x1D]` | `0x585F6` -> `CanMon_SetEnCond(0x8000)` | Enables `CanMon` enable-condition **bit 15 (`0x8000`)** in `DAT_ram_febde130` **[C]** | Set `0` to suppress bit-15-gated CAN RX timeout monitors **[I / X→bench]** |
| **Byte 2 bit 3** | `[0x0E]` | `0x76396` (in table `0x35624`) | Read by `0x76396` -> returns single flag byte **[C]**; exact downstream semantic **[U]** | Leave stock unless bench testing shows need **[X→bench]** |
| **Byte 1 bits 1:0** | `[0x0C]` | `0xD64C2` -> `0xD66C4` | Checked for `== 1` during diagnostic write precondition `0xD66C4` **[C]** | Leave stock **[I]** |
| **Byte 4 bit 2** | `[0x12]` | `0xD63CA` -> `0xD6432` | Gates diagnostic KL15/status precondition `0xD6432` **[C]** | Leave stock **[I]** |
| **Byte 2 bits 7:5** | `[0x0D]` | `0xD5FB2` (write validator) | Must be `< 6` (`0..5`) or `0x2E 06 00` rejects with NRC `0x31` **[C]** | Keep in `0..5` **[C]** |

> **Honest Verdict on Coding-Out `5QE915685`:** Unlike the MLBevo `5QE915684A` (where `DID 0x0600` explicitly codes out Port B, LIN flap, cover lock, and plug lock), `5QE915685`'s `DID 0x0600` only exposes two `CanMon` enable-condition bits (`Byte 5 bit 2` and `Byte 1 bit 5`) plus three minor flags on the RH850 **[C]**. There is **no coding bit to disable HVIL, CP/PP, or the core ASIL E2E RX frames** — those must be satisfied on the bench **[C]**.

### 2.3 Other Writable DIDs (No `0x27` Required) `[C]`
From `0x43CBC` + `0x4365C`, the other DIDs writable without `0x27` SecurityAccess (`wrSec = 0x03`) are:
- `0x0410` (1 B, stub `return 0` @ `0x738C2`), `0x04FC` (3 B), `0x04FE` (3 B), `0x0902` (1 B), `0xF198` (6 B WSC), `0xF199` (3 B Date), `0xF1A0` (11 B), `0xF1A1` (4 B), `0xF1A4` (12 B).
- DIDs requiring `0x27` (`wrSec = 0x02`, out of scope): `0x02CB`, `0x0501`, `0x0508`, `0x09E2`, `0x1DE8`, `0x1DE9`, `0x1DEA`, `0x41D2`, `0x7200`, `0x7201`.

---

## 3. Standalone Bench Matrix — Mandatory vs Optional / Stubbable

### 3.1 Hardware Preconditions
| Subsystem | Verdict | Firmware Evidence | Bench Requirement / Workaround |
|---|---|---|---|
| **KL30 (+12 V)** | **MANDATORY** | `0x5841A` requires `9,001..16,999 mV` (9.00–17.00 V) for `CanMon` enable bit 0 **[C]** | Solid 12.0–14.4 V bench supply |
| **Hardwired KL15** | **NOT REQUIRED** | KL15 is received over CAN `0x3C0` bit `17|1` (`ZAS_Kl_15`), or woken by EVSE plug-in `SSM_wakeupPlugMonState_m` **[C]** | Send `0x3C0` with bit 17 = `1` |
| **HVDC Bus (HV+/HV-)** | **MANDATORY (before AC)** | DSP reports HV DC voltage (`0x564` `24|10`, 1 V/LSB); HV setpoint `0x6AC9C` (0..1021 V) **[C]**. Connect HVDC battery/sink before enabling AC charging **[I / X→bench]** | Connect HV battery / bidirectional DC sink within pack voltage window (275–450 V nominal **[I]**) |
| **AC Mains (L1/N/PE)** | **MANDATORY** | `0x6B3F2` / `0x6D2D6` / `0x6B45A` enforce **90.0 V AC UV** (`uRamfebd0474 = 900`, DEM `0xF4`) and **264.0 V AC OV** (`uRamfebd0478 = 2640`, DEM `0x1E`) **[C]** | Single-phase 230 V AC (or 110–240 V AC within 90–264 V) |
| **Control Pilot (CP)** | **MANDATORY** | `0x8034C` classifies State A (`11.00–13.59 V`), State B (`7.97–10.55 V`), State C (`4.94–7.50 V`), State E (`< 1.41 V`); wake callback `> 4,936 mV` (`0x801FC`); PWM duty `0.1%/LSB` (`0x8991A`) & freq `1 Hz/LSB` (`0x898BC`) **[C]** | Standard IEC 61851 EVSE or 1 kHz ±12 V bench CP emulator |
| **Proximity Pilot (PP)** | **MANDATORY** | Sampled in mV by `0x8954E` -> `0xCF434` into `HVLM` **[C]**; exact ohm-to-A table **[U]** | Fit standard PP resistor to PE (e.g. 680 Ω for 20 A or 220 Ω for 32 A) **[I / X→bench]** |
| **HVIL Loop** | **MANDATORY** | Monitored by `HVLM`/DSP; no coding bit disables it **[C/I]**; exact sense pin/threshold **[U]** | Close/bridge the two HVIL loop pins on the LV connector **[I / X→bench]** |
| **Plug-Lock Actuator (`OSEM`)** | **LIKELY REQUIRED / BENCH-VERIFY** | `OSEM` monitors open-load (`olThresV = 200`) and short-circuit (`csThresV = 20`) at `0x353B0` with 40-tick debounce (`0x6F1A2`), qualified with PP **[C]** | Either wire inlet lock motor/switch or bench-test whether a dummy load resistor satisfies `OSEM` **[X→bench]** |
| **Coolant Loop & NTC** | **MANDATORY** | `0x80BA8` defect (`0x7FFE`/`0x7FFF`) forces current setpoint to 0 (`0x5FE20`) and thermal state to 0 (`0x693CE`). Thermal state thresholds: **35 °C** (Level 1→2) and **45 °C** (Level 2→3) with **2 °C** hysteresis (`ROM 0x138302..06`) **[C]** | Keep internal coolant NTC healthy; run coolant circulation to stay below 45 °C for sustained 3.3 kW charging **[C/I]** |

### 3.2 CAN RX Frames (Channel 0, 500 kbit/s Classic CAN)
All E2E frames use **AUTOSAR E2E Profile 2 (CRC-8H2F, poly `0x2F`, init `0xFF`, xor `0xFF`)** with the exact DataID tables in `MQB_5QE915685_BENCH_CAN_SPEC.md`.

| Frame / Group | Verdict | Timeout (`CanMon`) | Firmware Evidence & Behaviour if Missing |
|---|---|---|---|
| **NM `0x1B0000xx`** (e.g. `0x1B000010`) | **MANDATORY (wake/keep-alive)** | NM timeout | Keeps `CanNm` / `ComM` in `FULL_COMM` alongside `0x3C0` **[C]** |
| **`0x3C0` (`Klemmen_Status_01`, DLC 4, E2E)** | **MANDATORY** | 201 ticks (~2.0 s) | `sb=17:1` (`ZAS_Kl_15`) drives `CanCust` `0x54480` -> `ComM FULL_COMM` and ASIL trampoline `0x64FE2` (`0x89CC` valid token). Missing/bad CRC -> ASIL error `0xB486`/`0xFC67` **[C]** |
| **`0x040` (`Airbag_01`, DLC 8, E2E)** | **MANDATORY (ASIL)** | 201 ticks (~2.0 s) | `sb=42:3` (`AB_Crash_Status_ASIL`) via ASIL trampoline. Keep `0` (no crash) with valid E2E CRC **[C]**. Bench-test if omission is tolerated **[X→bench]** |
| **`0x503` (`HVK_01`, DLC 8, E2E)** | **MANDATORY (ASIL)** | 51 ticks (~500 ms) | ASIL trampoline reads 4 signals incl. `36:3` (`HVK_Status = 1` = HV ready/closed). Missing/bad CRC drops ASIL token **[C]** |
| **`0x0CF`, `0x5A2`, `0x16A954A6` (ASIL E2E)** | **RECOMMENDED / BENCH-VERIFY** | 51–501 ticks | All 3 have dedicated ASIL E2E trampolines (`0x64FE2..0x65014`) feeding `0xFEBDE8B4` (`HVLM` ASIL input struct) **[C]**. Send valid E2E frames; test individually on bench which can be omitted **[X→bench]** |
| **`0x578` (`BMS_DC_01`), `0x2AE` (`DCDC_01`) (QM E2E)** | **RECOMMENDED / BENCH-VERIFY** | 51 ticks (~500 ms) | Fed into QM `HVLM` struct `0xFEBDE480` **[C]**. Include in initial bring-up; verify minimal setpoint bits on bench **[X→bench]** |
| **`0x12DD54D0`, `0x12DD54D1`, `0x1A555550`, `0x1A5555B0`** | **BENCH-VERIFY** | 501 ticks | Non-E2E charge-manager / BMS command frames fed into `0xFEBDE480` **[C]**; exact setpoint scaling **[U / X→bench]** |
| **All other body/gateway frames** (`0x5E1`, `0x5E7`, `0x5EA`, `0x5F0`, `0x643`, `0x6B7`, `0x3DB`, `0x3DD`, etc.) | **OPTIONAL / CAN BE OMITTED** | 101–501 ticks | Monitored by `CanMon` for DTC logging only; not in the ASIL safety gate **[I / X→bench]**. Coding `DID 0x0600` Byte 5 bit 2 = `0` and Byte 1 bit 5 = `0` further suppresses `CanMon` bits 8 & 15 **[C]** |

---

## 4. Step-by-Step Standalone Bench Bring-Up Sequence `[C / X→bench]`

1. **Pre-Power Hardware Check:**
   - Wire **KL30 (+12 V)** and **GND** on the LV connector; connect **CAN Channel 0** (500 kbit/s, 120 Ω termination).
   - Close the **HVIL loop**; connect **HV+/HV-** to a pre-charged traction pack or programmable HV DC sink (stay within 275–450 V DC **[I]**).
   - Connect **PP resistor** (680 Ω or 220 Ω to PE) and **CP** to an EVSE or 1 kHz bench CP emulator (start in State A/B, AC mains OFF).
   - Ensure coolant passages are filled (or keep runs brief while watching `0x564` byte 6 temperature `< 45 °C`).
2. **Power KL30 & Verify Wake:**
   - Apply **12.5 V** on KL30 (within `9.00–17.00 V` **[C]**).
   - Start sending **NM `0x1B000010`** (every 200–500 ms) and **`0x3C0`** (DLC 4, `ZAS_Kl_15` bit 17 = `1`, valid E2E CRC with DataID `0xC3x16` @ `0x3FBB8`, every 100 ms) **[C]**.
   - **Expected TX:** Charger transmits NM `0x1B000044` and cyclic telemetry `0x564` (100 ms), `0x566` (100 ms), `0x67E` (1000 ms), `0x38B` **[C]**. Verify `0x564` HV DC voltage matches your pack and coolant temp (`byte 6 - 40`) reads ambient **[C]**.
3. **Optional UDS Inspection / Coding (`0x744` / `0x7AE`):**
   - Read current coding: `22 06 00` -> records the 6-byte factory coding value **[C]**.
   - If testing `CanMon` code-out: `10 03` (Extended Session) -> `2E F1 98 <6B WSC>` -> `2E F1 99 <3B date>` -> `2E 06 00 <6B coding with Byte2[7:5] < 6>` (no `0x27` needed) **[C]**.
4. **Enable Periodic Safety & BMS RX Frames:**
   - Start cyclic E2E frames: `0x503` (`HVK_01`, `36|3 = 1`, every 100 ms), `0x040` (`Airbag_01`, `42|3 = 0`, every 100 ms), `0x578` (`BMS_DC_01`, every 100 ms), plus `0x0CF` / `0x5A2` / `0x2AE` / `0x16A954A6` with valid E2E CRCs **[C / X→bench]**.
5. **Apply AC Mains & EVSE CP State B → C:**
   - Energise AC mains (230 V AC, must be within `90.0–264.0 V AC` **[C]**) and assert EVSE **CP State B -> State C** (1 kHz PWM, e.g. 25% duty = 15 A).
   - Monitor `0x564` (AC voltage, HV DC voltage, HV DC current `(raw - 510) * 0.2 A`, coolant temp), `0x67E` (power @ 25 W/LSB, capped at **3,300 W** **[C]**), and `0x38B` (AC current).
6. **Safe Shutdown:**
   - Command current setpoint to 0 / drop EVSE CP to State B -> wait for HV DC current in `0x564` to reach 0 A -> open AC mains -> stop `0x3C0` KL15 -> remove KL30.
