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
