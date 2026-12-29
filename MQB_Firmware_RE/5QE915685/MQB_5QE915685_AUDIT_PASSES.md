# VW MQB `5QE915685` (SW `4635`) – Audit Passes & Verification Log

All addresses are real RH850 addresses (`file offset + 0x20000`).

## Pass 1 – Extraction & Platform Identification
* Unpacked plaintext ODX -> `bins/FD_00FLASHDATA.bin` (1,933,312 B, CRC32 `A14C53D6` OK) and `FD_30ERASEPROGRROUTI.bin` (9,163 B, `A0B2488A` OK).
* Identified Renesas RH850 (V850E3v5 LE), Kostal, `EV_OBCSinglPhaseKLOMQB16P` @ `0x1E7F34`.
* Presence-only security scan confirmed absence of AES S-box, SHA/MD5/CMAC tables, and SecOC/SFD/immo/CP strings. Confirmed CRC tables: CRC-8H2F (`0x39A40`), CRC-8 J1850 (`0x39940`), CRC-16 CCITT (`0x39B40`), CRC-32 (`0x39D40`).
* Located RS-CAN init `0xB26EE`, bit timing `0x022B0004`, RX filter rules `0x3AF38` (52), TX PDUs `0x3B24C` (141).
* **Correction 1:** Re-imported Ghidra image at base `0x20000` (verified by 166 pointer/string hits).

## Pass 2 – TX Signal Table & Initial E2E Discovery
* Decoded TX signal table `0x3E724` (308 x 16 B) and IL TX message table `0x3DD92` (10 B/record, `handle = m + 1`), default payloads `0x3E2E4`.
* **Correction 2 & 3:** Fixed `handle = m + 1` offset and confirmed `+7` (bit length) / `+8` (start bit) are the exact Intel/LSB-first layout fields.

## Pass 3 (Continuation) – Complete RX Table, 17/17 E2E Mapping, Timings, Scaling & Limits
* **Located full AUTOSAR COM RX signal table** at `0x3BC34` (317 x 16 B) via `Com_ReceiveSignal` (`0xBB062`), `Com_ReceiveSignalGroup` (`0xBB14A`), `Com_MainFunctionRx` (`0xB97EC`), RX PDU table `0x3D50C` (38 x 16 B), and RX Signal Group table `0x3D76C` (14 x 6 B).
* **Mapped ALL 17 E2E DataID tables 1-to-1 to exact CAN IDs:**
  * **Correction 4:** Pass 2 had miscounted 8 TX / 7 RX configs because Ghidra had not split functions at `0xBFFE6..0xC056C` and the scan stopped at `0x3FBD0`. Full RH850 `jarl` scan of `E2E_P02Protect` (`0xD95E6`, 3 calls) and `E2E_P02Check` (`0xD965C`, 14 calls) proved **14 RX E2E configs** (`0x3FA68..0x3FB10`, `0x3FB40..0x3FBB8`) + **3 TX E2E configs** (`0x3FB28` for `0x566`, and newly recovered `0x3FBD0` for `0x564` and `0x3FBE8` for `0x67E`).
* **Decoded all TX cycle times & RX `CanMon` timeouts:**
  * `Com_MainFunctionTx` (`0xBAB40`) uses `0x3D954` -> `0x3BBE0` (TxModeFalse) / `0x3BBEC` (TxModeTrue). Application schedulers `0x77282` (`0x564` every 10 ticks, `0x67E` every 100 ticks) and `0xCE700` (`0x566` every 10 ticks) drive the 3 E2E TX frames.
  * `CanMon` timeout table `0x339BC` (40 x 6 B) proved 1-to-1 indexed by `rxPdu#0..37` via `0x55886` (`0x3C0` = `mon#21`, 201 ticks), `0x55C90` (`0x578` = `mon#11`, 51 ticks), `0x55DA0` (`0x2AE` = `mon#12`, 51 ticks), `0x56380` (`0x0A8` = `mon#28`, 51 ticks).
* **Traced key TX telemetry scaling & sensor thresholds:**
  * `0x564` (`0x771EA` -> `0x4A5F2`), `0x67E` (`0x76E42` -> `0x4A6A8`), `0x38B` (`0x77406`), `CanCust` KL15 wake (`0x54480`), IEC 61851 CP voltage state bands (`0x8034C`), KL30 9.00–17.00 V window (`0x5841A`), and ISEM 3-sensor thermal architecture (`0xCB5EE`, `0x693CE`).

## Pass 4 – Independent Audit (`work/audit_v2.py`, Re-Reads Raw Binary)
| Check | Result |
|---|---|
| A. All 15 functional TX frames' signals (`0x3E724`) fit IL DLC, 0 OOB, 0 bit overlaps | **182 / 182 PASS** |
| B. All 38 functional RX frames' signals (`0x3BC34`) fit PDU DLC, 0 OOB, 0 overlaps, `byte_off == sb // 8` | **317 / 317 PASS** |
| C. All 17 E2E DataID configs (`0x3FA68..0x3FBFF`) length & tail verified (16 x 64-bit + 1 x 32-bit for `0x3C0`) | **17 / 17 PASS** |
| D. Firmware CRC-8H2F table (`0x39A40`) vs independent bitwise poly `0x2F`, `check("123456789") == 0xDF` | **256 / 256 PASS** |
| E. `vw_mqb_5qe915685.dbc` strict load (`cantools 45.1.2`, `strict=True`) + 50 random encode/decode round-trips per message | **54 msgs, 500 sigs, 0 errors, 2,700 / 2,700 PASS** |

*Audit note:* Pass 2 counted 189 TX signals by including 7 signals from unmapped IL indices `0x83`/`0x84` (no CAN PDU); the 15 functional TX frames contain exactly 182 signals (+ 1 NM raw signal + 317 functional RX signals = 500 DBC signals).

## Pass 4 – `ChaMI`/`HVLM` RX Dataflow, Bench Bring-Up, Remaining TX Producers & `OSEM`/CP/PP Limits
* **Traced complete `ChaMI` -> `HVLM` -> DSP dataflow [C]:**
  * `FUN_ram_000598A0` (`ChaMI_PreHvlm`) fills `0xFEBDE480` (QM RX inputs), `0xFEBDE8B4` (ASIL RX inputs), `0xFEBDEACC` (HVLM state) via `0xCF434` (hardware sensors) and `0xCD5E4`/`0xCD900` (CAN RX).
  * `FUN_ram_0005ECB6` (`CCW`) calls `HVLM_MainFunction` (`FUN_ram_000DE372`).
  * `FUN_ram_00059750` (`ChaMI_PostHvlm`) dispatches `0xCFEE6` (DSP enable `0xA4B5`/`0xD3C2` -> `0x6ADD6`, ASIL current limit `uVar3 - 0x3FC` -> `0x6ACBA` -> `0x5FE20`, HV voltage setpoint 1 V/LSB -> `0x6AC9C`, HV current/power -> `0x6AC80`/`0x6AE4A` 93% efficiency) and `0xCE2B6` (TX frames).
* **Mapped all 6 ASIL E2E RX trampolines (`0x64FE2..0x65014` -> `0xC0CC4..0xC10B6`) & proved E2E failure inhibits charging [C]:**
  * Proved **`0x3C0` `sb=17:1` (`sig#0x136`) = `ZAS_Kl_15`** (`CanCust_presentKl15Status_l` `0x5447E` -> `0x76996` -> `0x64458` -> `0x4C524+4`).
  * Proved **`0x040` `sb=42:3` (`sig#0x05`) = `AB_Crash_Status_ASIL`** (`0x63DFC` -> `0x4BFF4+0x12`).
  * Mapped ASIL signal readers for `0x0CF` (8 signals incl. `21:1`, `24:15`, `52:12`), `0x503` (4 signals incl. `36:3`), `0x5A2` (2 signals incl. `23:11`), `0x16A954A6` (`21:3`), plus QM E2E (`0x2AE`, `0x578`, `0x0FD`, `0x3BE`, `0x641`, `0x187`) and non-E2E (`0x12DD54D0`, `0x12DD54D1`, `0x1A555550`, `0x1A5555B0`) into `0xFEBDE480`.
  * Confirmed ASIL validity tokens (`0x89CC` OK vs `0xB486`/`0xFC67` error/timeout) and `CanMon` 5-bit status (`0x557BC`/`0xCD568`).
* **Mapped remaining functional TX producers (`Com_SendSignal = 0xBB4EC`) [C]:**
  * `0x565` (7 `HVLM` sigs), `0x594` (20 `HVLM` sigs), `0x12DD5472` (4 x 3-bit `HVLM` flags), `0x12DD54C1` (`51:13` `HVLM` out), `0x17F00044` (6 wake/status sigs via `0x773B0`), `0x1A555457` + `0x1A555491` (50 x 2-bit flags via `0x6ECF0` table `@0x352A8`), `0x1A555490` (`8:1` `OBC_KL15_Active_Status`, `11:1` `OBC_KL15_WakeHold_30s`).
  * **Correction 5:** Caught and fixed an off-by-one `m -> CAN ID` mapping error in the Pass 4 TX helper script via `audit_v2.py` strict DBC verification (`by_handle[m+1]` confirmed `m=0x78=0x565`, `0x79=0x594`, `0x7A=0x12DD5472`, `0x7B=0x12DD54C1`, `0x7C=0x17F00044`, `0x86=0x1A555491`, `0x87=0x1A555490`).
* **Extracted `OSEM` plug-lock ROM thresholds & CP/PP hardware parameters [C]:**
  * `OSEM` `@0x353B0`: `olThresV = 200`, `csThresV = 20` (duplicated); `@0x353B8`: `4 x (1000, 5, 1000)`.
  * `CpVS` glitch filter (`> 1,000 mV`, 20 ticks), wake callback (`> 4,936 mV`), CP PWM duty (`0.1%/LSB`) & freq (`1 Hz/LSB`), PP voltage (`mV`), and 93% efficiency factor (`0x6AE4A`).
* **Pass 4 Independent Python Audit (`work/audit_v2.py`, `cantools 45.1.2` strict mode):**
  * `[PASS] A. TX signals: 182/182 fit, 0 OOB, 0 overlaps`
  * `[PASS] B. RX signals: 317/317 fit across 38 PDUs, 0 OOB, 0 overlaps, 0 byte_off mismatches`
  * `[PASS] C. E2E DataID tables: all 17 configs verified (16x64-bit + 1x32-bit for 0x3C0)`
  * `[PASS] D. CRC-8H2F table @ 0x39A40 matches bitwise poly 0x2F, check('123456789')=0xDF`
  * `[PASS] E. Pass 4 raw ROM checks: OSEM (200/20, 4x1000/5/1000), 6 ASIL E2E trampolines, 0x3C0 ZAS_Kl_15 (17:1), 0x040 AB_Crash (42:3)`
  * `[PASS] F. cantools 45.1.2 strict load: 54 msgs, 500 sigs, 0 errors, 2700 round-trip cases OK`

## Pass 5 (29 Dec 2026) — ROM `.data` Limits, UDS `DID 0x0600` Coding & Standalone Code-Out Audit
* **Closed `[U]→[C]` — Coolant Thermal Derating / Shutdown Thresholds & Power/AC Limits via `.data` Copy Table (`0x137E4C`):**
  * Located the startup `.data` ROM-to-RAM copy entry at `0x137E4C`: `dst = 0xFEBD0000`, `src = 0x00137E98`, `len = 0x36F8` `[C]`.
  * **`DAT_ram_febd046a` (`ROM 0x138302`) = `35` (°C)** (thermal state Level 1→2), **`DAT_ram_febd046c` (`ROM 0x138304`) = `45` (°C)** (thermal state Level 2→3 / high cooling demand), **`DAT_ram_febd046e` (`ROM 0x138306`) = `2` (°C)** hysteresis in `0x69344` / `0x693CE` `[C]`.
  * **`uRamfebd0466` (`ROM 0x1382FE`) = `3300` (3,300 W max HV DC output power)** enforced in `0x6AE4A` after the 93% (`0x5D / 100`) efficiency factor — confirming `5QE915685` is the **3.3 kW DC / 3.6 kW AC MQB PHEV charger** `[C]`.
  * **AC RMS Voltage Window (`0x6B3F2` / `0x6D2D6` / `0x6B45A`):** `uRamfebd0474` (`ROM 0x13830C`) = **`900` (90.0 V AC undervoltage)**, `uRamfebd0476` (`ROM 0x13830E`) = **`100` (10.0 V AC presence threshold)**, `uRamfebd0478` (`ROM 0x138310`) = **`2640` (264.0 V AC overvoltage)** `[C]`.
* **Closed `[U]→[C]` — UDS Dcm DID Table & 6-Byte Coding (`DID 0x0600`):**
  * Located UDS service dispatch table (`0x449B0`: `0x22 -> 0x86E1E`, `0x2E -> 0x81AB0`), 140-entry DID table (`0x44088..0x44938`), 20-entry writable DID table (`0x43CBC`), session table (`0x44948`: `[0x03, 0x4F, 0x02, 0x40, 0x01]`), and session/security bitmask table (`0x4365C`) `[C]`.
  * Confirmed **`DID 0x0600`** (`0x441D8`, 6 bytes, NvM block 4 RAM mirror `0xFEBE1C13..0xFEBE1C18`): writable via `0x2E 06 00` in Extended Session (`0x03`, `wrSess = 0x0B`) **without `0x27` SecurityAccess** (`wrSec = 0x03`) after writing `DID 0xF198` (WSC) + `DID 0xF199` (Date); validator `0xD5FB2` requires `Byte 2 bits [7:5] < 6` `[C]`.
  * Traced all callers of coding unpacker `0x761C6` (`0x584C8`, `0x585F6`, `0x76396`, `0xD64C2`) and `0xD63CA`: **`Byte 5 bit 2`** drives `CanMon` enable-condition bit 8 (`0x0100`) and **`Byte 1 bit 5`** drives `CanMon` enable-condition bit 15 (`0x8000`) in `DAT_ram_febde130`; no coding bit disables HVIL, CP/PP, or ASIL E2E gating `[C]`.
* **Added `MQB_5QE915685_CODE_OUT_AND_BENCH_BRINGUP.md`** with full UDS coding details, mandatory-vs-optional matrix, and step-by-step standalone bring-up sequence.
* **Residual `[U]`:** Exact CP PWM duty-to-amp and PP mV-to-amp lookup tables inside `HVLM` (`0xDE372`), exact HVIL sense pin/threshold, and live bench verification of minimal non-E2E BMS command bits (`[X→bench]`).
