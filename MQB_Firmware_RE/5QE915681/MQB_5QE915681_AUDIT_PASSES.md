# MQB OBC `5QE915681` (SW `0721`) — Audit Passes (Passes 1–4)

Evidence labels: **[C]** confirmed from firmware bytes/code · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community

---

## Pass 1 — Initial Binary, CAN Table & E2E Extraction
- Verified ODX `FL_5QE915681_0721.odx` contains 5 unencrypted/uncompressed blocks (`ENCRYPT-COMPRESS-METHOD = 00`) `[C]`.
- Loaded `FD_01FLASHDATA.bin` (PowerPC e200 VLE, base `0x40000`) into Ghidra 12.2.
- Extracted CanIf TX table (`0x1B56C8`, 52 entries), CanIf RX table (`0x1B5F20`, 79 entries), CanIf RX filter/mask tables (`0x1B5420`/`0x1B5574`, 85 entries), E2E CRC-8H2F table (`0x1BD8B8`), and all 6 E2E DataID descriptors (`0x1BA410..0x1BA488`) `[C]`.

## Pass 2 — E2E Frame Layout Decompilation & Cross-Check
- Decompiled E2E pack/unpack routines and RTE signal group handlers for all 6 E2E frames: `HVLM_04` (`0x53C`), `LAD_01` (`0x564`), `LAD_02` (`0x67E`), `Airbag_01` (`0x040`), `BMS_DC_01` (`0x578`), and `HVK_01` (`0x503`).
- Correlated `0x564` and `0x67E` with Damien's `VAG_phev_1.ino` captures (exact bit-for-bit match) `[C+X]`.

## Pass 3 — Independent Re-Verification (Passes 1–3)
| Check | Result |
|---|---|
| Layout equivalence (packer vs frame writer/reader, 3,000 random vectors × 6 E2E frames) | **18,000 / 18,000 exact, 0 mismatches** |
| CRC-8H2F flash table vs generated poly-`0x2F` table & check value `0xDF` | **Identical; 20,000 random frames exact** |
| DBC load (`cantools` `strict=True`) & round-trip | 97 messages, 102 signals, 29,100 random frames exact |

---

## Pass 4 — Deep-Dive Charge-Enable, Com/PduR Timing, Bit Timing & 5-Block Audit (23 Dec 2026)

### What Pass 4 Proved `[C]`
1. **FlexCAN Hardware & Bit Timing (`FUN_00059610`, `0x1B61CC`, `0x1B6214`):**
   - Bus 1 (vehicle) = MPC56xx **FlexCAN_0 (`0xFFFC0000`)**; Bus 0 (internal) = **FlexCAN_3 (`0xFFFCC000`)**.
   - Both buses write identical **`CTRL1 = 0x01BA0003`** (`CLKSRC=0` XOSC, `PRESDIV=1`, `RJW=3`, `PSEG1=8`, `PSEG2=3`, `PROPSEG=4` → **16 TQ**, **81.25% sample point**, **500.0 kbit/s** at 16 MHz XOSC).
2. **Complete CanIf ↔ PduR ↔ Com Routing, TX Cycle Times & RX Timeouts:**
   - Located exact 85-entry `CanIf_RxPduConfig` (`0x1B52CC`), 70-entry `PduR_CanIfRxIndication` (`0x1BC734`), 43-entry `PduR_ComTransmit` (`0x1BC968`), Com RX IPDU table (`0x1B821C`), 71-entry Com RX timeout table (`0x1B83C6`), and Com TX timing table (`0x1B7C8C`).
   - Confirmed Com `MainFunctionRx` (`FUN_000739d8`) and `MainFunctionTx` (`FUN_00073b10`) run every **5 ticks (5 ms)** at `0x105848..0x105852`, giving exact millisecond RX timeouts (500 / 800 / 1000 / 2000 / 5000 ms) and TX periods (`0x565 LAD_03` = 100 ms mixed, `0x488` = 1000 ms mixed).
   - Decoded application TX scheduler (`FUN_0007fd84`, 10 ms task): `HVLM_04` = **100 ms**; `LAD_01` = **1000 ms standby / 100 ms active** (+ 5×100 ms burst on HV-safe change); `LAD_02` = **1000 ms** (+ 50 ms min-delay event).
3. **Exact E2E Fault Gating & Charge-Enable State Machine (`FUN_0007ea24` → `FUN_001acb90` → `FUN_00076fbc`):**
   - **`HVK_01` (`0x503`)**: `HVK_Status` (**bit `36|3`**) must be `1` with valid E2E CRC; **2 consecutive CRC errors (latched)** or **>510 ms timeout** drops safety enable `-0x5ff8` to `0` → **blocks charging**.
   - **`Airbag_01` (`0x040`)**: `AB_Crash_Int` (**bit `42|3`**) `== 2` triggers hard abort `0x77`; **2 consecutive CRC errors (latched)** drops `-0x5ff8` to `0` → **blocks charging**.
   - **`BMS_DC_01` (`0x578`)**: E2E errors log DEM `0xA7`/`0xA8` after 1000 ms debounce, **not gated** in `FUN_001acb90`.
   - **Zero Component Protection, immobiliser, or gateway-auth** anywhere in the charge-enable path.
4. **Wake-Up Chain (`FUN_00097170`):**
   - Vehicle wake via **CanNm `0x1B0000xx`** (node ID `0x44`) + **`Klemmen_Status_01` (`0x3C0` bit `17|1` KL15)** + hardware **CP/PP plug-in** wake. **`0x570` is confirmed absent** from `FD_01`.
5. **Newly Decoded Signals & Scalings (+86 `[C]` signals in DBC):**
   - Upgraded `LAD_01` (`LAD_Spannungsfreiheit 44|2`, `LAD_PowerLoss 56|8` @ 20 W/LSB, all core scalings upgraded `[X]→[C]`), `LAD_02` (`LAD_Kuehlleistungsanforderung 38|2` @ 10/30/60 °C, `LAD_02_Power_S16_9 16|9`), `Airbag_01` (`AB_Crash_Int 42|3`), `HVK_01` (`HVK_Status 36|3`).
   - Added bit-exact `[C]` signal layouts for 13 additional vehicle frames: `LAD_03` (`0x565`), `Klemmen_Status_01` (`0x3C0`), `BMS_01` (`0x191`), `BMS_02` (`0x1A1`), `BMS_03` (`0x39D`), `BMS_04` (`0x5A2`), `BMS_07` (`0x5CA`), `BMS_10` (`0x509` SoC 0.5 %/LSB), `DCDC_01` (`0x2AE`), `DCDC_03` (`0x5CD`), `ESP_21` (`0x0FD`), `Motor_12` (`0x0A8`), `Kessy_11` (`0x1F1` bit `13|1`).
6. **All 5 Flash Blocks Identified:**
   - `FD_01` = MPC56xx VLE; `FD_02` = ARM Cortex-M; `FD_03` & `FD_04` = two TI C2000 (TMS320F28xxx) DSPs (BE-16); `FD_05` = Microchip Enhanced Mid-Range PIC16F1xxx.

### Pass 4 Independent Verification (`work/p4_verify.py`)
| Check | Result |
|---|---|
| Raw `FD_01` FlexCAN MMIO (`0xFFFCC000`/`0xFFFC0000`) & `CTRL1 = 0x01BA0003` (500 kbit/s, 81.25% SP) | **PASS** |
| Raw `FD_01` CanIf RX → PduR RX → Com RX & RX timeouts (9 critical vehicle frames) | **PASS** |
| Raw `FD_02`–`FD_05` architecture signatures (Cortex-M, 2× C2000 BE-16, PIC16F1xxx) | **PASS** |
| `vw_mqb_5qe915681.dbc` (`cantools` `strict=True`) | **PASS: 98 messages, 188 signals, 0 errors, 0 overlaps, 6,300/6,300 random round-trips exact** |
| `vw_mqb_5qe915681_bus0_internal.dbc` (`cantools` `strict=True`) | **PASS: 33 messages, 0 errors** |

### Residual Unknowns (`[U]`)
- Exact physical scaling/names of individual BMS voltage/current setpoint fields inside `BMS_01`/`02`/`03`/`07` (bit positions are `[C]`, inner Simulink scaling in `FUN_00182ef8` not fully traced).
- Internal power-stage limits and CP/PP/plug-lock thresholds inside `FD_02`–`FD_05` (Cortex-M, 2× C2000 DSPs, PIC16).
- Live bench confirmation of minimal optional vs mandatory non-E2E RX frames (`[X needed]`).

---

## Pass 5 (29 Dec 2026) — UDS `DID 0x0600` Coding, `Airbag_01` Omission Proof & Secondary Core Audit

### What Pass 5 Proved `[C]`
1. **UDS Dcm DID Table & 6-Byte Coding (`DID 0x0600`):**
   - Located the 227-entry Vector MICROSAR Dcm DID table (`0x17A0E0..0x17B288`), `Dcm_ReadDataByIdentifier` (`0x179A84`), `Dcm_WriteDataByIdentifier` (`0x09F0B8`), 87-entry writable DID table (`0x1B99F0`), session table (`0x1BD9BC`: `[0x03, 0x4F, 0x02, 0x01, 0x40]`), and session/security bitmask table (`0x1BA0C4`) `[C]`.
   - Confirmed **`DID 0x0600`** (`0x17A248`, 6 bytes, RAM mirror **`0x400130E4..0x400130E9`**): writable via `0x2E 06 00` (`0x046FA4`, pre-check `0x04C724`) in Extended Session (`0x03`, `wrSess = 0x13`) **without `0x27` SecurityAccess** (`wrSec = 0x03`) after writing `DID 0xF198` (6-byte WSC) + `DID 0xF199` (3-byte date). Validator checks `len == 6` and `(Byte2 >> 5) < 6`, stores 15 bytes to NvM via `FUN_000652ac(0x600, ..., 0x0F)`, and calls `FUN_000a45b4()` `[C]`.
   - Mapped 32 functions reading `0x400130E4..0x400130E9`, including `FUN_00097170` (wake-up chain reading `Byte 2` at `0x9755C/B2/E0`), `FUN_000a45b4` (`Byte 2 bit 1 -> FUN_00060234`), `FUN_000a4fb8` (`Byte 0 bits 0, 3, 4`), and 1-bit getters feeding `FUN_00182ef8` `[C]`.
2. **Proved Why `0x040 Airbag_01` Can Be Omitted Completely on Bench (`FUN_0007ea24`):**
   - In `FUN_0007ea24`, the `Airbag_01` safety token `-0x6299` defaults to `0x55` (OK) and `AB_Crash_Int` (`DAT_40007b5c`) defaults to `0`. The fault latch `-0x7D6F` increments **only on `E2E_P02STATUS_WRONGCRC` (`0x02`)**, NOT on `NONEWDATA` (`0x01`) `[C]`.
   - This directly explains and corroborates community standalone bench results (`[X]` LRBen, openinverter thread t3529 on `5QE915681BQ` Cayenne PHEV charger) charging with only 4 CAN frames: `0x191` (10 ms), `0x1A1` (100 ms), `0x3C0` (100 ms), and `0x503` (100 ms) — without `0x040`, `0x578`, or `0x1F1` `[C+X]`.
3. **Secondary Core `FD_02` (ARM Cortex-M0, 491 KB) Inspection:**
   - Vector table at file offset `+0x10`: Initial SP = `0x20002958`, Reset_Handler = `0x00200031`, NMI/HardFault handlers in `0x0020EE5B..0x0020F117` -> confirmed load base `0x00200000` (with 16-byte header at `+0x00..+0x0F`) `[C]`. No ASCII strings or plain IEC 61851 ohm/mV lookup arrays found in `FD_02` `[C]`.
4. **Added `MQB_5QE915681_CODE_OUT_AND_BENCH_BRINGUP.md`** with full UDS `0x0600` coding details, `[C]` vs `[X]` minimal CAN set cross-check, and step-by-step standalone bring-up procedure.

### Residual Unknowns (`[U]`)
- Human-readable ODX text labels for individual `DID 0x0600` coding bits (not present in the flash ODX).
- Exact physical scaling of every unnamed BMS field inside Simulink `FUN_00182ef8` and power-stage limits inside `FD_03`/`FD_04` (TI C2000 DSPs) and `FD_05` (PIC16).
