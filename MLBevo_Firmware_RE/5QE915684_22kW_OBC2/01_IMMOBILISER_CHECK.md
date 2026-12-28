# Step 1 — Immobiliser, Component Protection, SecOC & SFD Check
**Target Firmware:** `FL_5QE915684_0089_OBC2__S.odx` (VW/Audi MLBevo 22 kW Dual-Box System — Secondary Charger `OBC2`, Kostal `J1050`)
**Date:** 2026-12-28 (Europe/Dublin, UTC+0)
**Verdict:** **CLEAR — NO BLOCKING IMMOBILISER, COMPONENT PROTECTION, SecOC, OR SFD PRESENT** `[C]`

---

## 1. Executive Summary

| Protection Mechanism | Present? | Blocks Bench / EV Conversion? | Evidence |
|---|---|---|---|
| **Immobiliser (WFS / EWS / Immo)** | **No** `[C]` | **No** | `OBC2` `CanIf_RxPduConfig[1]` (`0x0333A8`) does not subscribe to WFS/Immo CAN IDs (`0x3D0` absent). Zero WFS DIDs in the 376-entry `Dcm` DID table (`0x045424..0x045714`). |
| **Component Protection (CP / Komponentenschutz)** | **No** `[C]` | **No** | `OBC2` `CanIf_RxPduConfig[1]` does not subscribe to `0x6B4`. Zero CP DIDs (`0x0500`–`0x0505`) or CP Routine IDs in `Dcm`. Single `FAZIT` string in `FD_04` (`0x0422E0`) is a QCA7000/V2G JSON telemetry field name only. |
| **SecOC (Secure Onboard Communication)** | **No** `[C]` | **No** | All 7 `CanIf_RxIndication` callbacks (`0x032B94..0x032BC8`) verified via Ghidra decompilation: `idx 6` (`0x000EFF66`) routes directly via `PduR` (`0x029AF8`) to `Com_RxIndication` (`0x001465CC`) with no `SecOC` layer. Application frames use standard non-cryptographic VW E2E CRC-8 + alive counter. |
| **SFD (Schutz Fahrzeug Diagnose)** | **No** `[C]` | **No** | Complete `Dcm` UDS Service table (`0x04535A`) contains `10 11 14 19 22 27 28 2E 2F 31 34 36 37 3E 85 86` — **no `0x29` Authentication service**. Zero SFD DIDs (`0x0174`) and zero SFD Routine IDs (`0xC004`–`0xC009`) in the 21-entry RID table (`0x04536A..0x045394`). |
| **RH850 ICU-S / SHE Crypto Driver Strings** | Present (non-blocking) `[C]` | **No** | `SERV_OK`..`SERV_RESTRICTED` (`0x0220A6..0x022A46`) are Renesas RH850 ICU-S/SHE hardware crypto status strings used for flash/secure-storage/V2G PKI management, not runtime CAN charging authorization. |

---

## 2. Firmware Segment Inventory (`FL_5QE915684_0089_OBC2__S.odx`)

All 9 ODX segments use `ENCRYPT-COMPRESS-METHOD = A0` (unencrypted VW LZSS compression) and decompressed cleanly to their exact declared `UNCOMPRESSED-SIZE` `[C]`:

| Datablock | Decompressed Size | Target Processor / Role | Evidence |
|---|---:|---|---|
| `FD_30ERASEPROGRROUTI` | 1,044 B (`0x414`) | RH850 RAM Flash Erase/Program driver | ODX flash driver `[C]` |
| `FD_00FLASHDATA` | 1,998,848 B (`0x1E8000`) | **Renesas RH850/F1K main application** (base `0x00018000`–`0x00200000`) | `DH850T01xxxxxxV212A`, `KOSTAL_`, `J1050`, `EV_OBC3Phase1KLOMLBev16B`, `EV_OBC3Phase2KLOMLBev15B`, `EV_OBC2PhaseKLOMLBev16P` `[C]` |
| `FD_01FLASHDATA` | 131,072 B (`0x20000`) | RH850 secondary / safety / comm core image | RH850 `jr` vector table (`80 07 f4 01`), `StartSig`/`EndSigna` `[C]` |
| `FD_02FLASHDATA` | 98,304 B (`0x18000`) | **TI C2000 DSP — 3-Phase DC/DC Stage** | UTF-16 string `DcDc3p_20191202_0744` `[C]` |
| `FD_03FLASHDATA` | 32,768 B (`0x8000`) | **TI C2000 DSP — 2-Ch Interleaved PFC Stage** | UTF-16 string `PfcIl2_20191031_0825` `[C]` |
| `FD_04FLASHDATA` | 1,474,560 B (`0x168000`) | **QCA7000 / V2G PLC Processor** (shared platform bundle) | `QCA7000 MAC SW v1.1.0 Rev:02 FINAL`, `Porsche Kostal PIB`, `/v2gExt/ilf/chargeParam` `[C]` |
| `FD_05FLASHDATA` | 4,048 B (`0xFD0`) | V2G Root CA certificate bundle | `Hubject GmbH V2G Root CA G20` `[C]` |
| `FD_06FLASHDATA` | 4,048 B (`0xFD0`) | VW Production Root CA bundle | `VWG_PRLGC_LIVE_PRD_ROOTCA_0010` `[C]` |
| `FD_07FLASHDATA` | 4,048 B (`0xFD0`) | VW Production PCIM CA bundle | `VWG_PRDCT_LIVE_PRD_ROOTCA_0010` `[C]` |

---

## 3. Dual-Variant Post-Build Architecture Discovery

`FD_00FLASHDATA` is a **Vector MICROSAR Post-Build Selectable** firmware image containing **two** complete `CanIf`/`Com` configurations `[C]`:
- **PB Config 0 (`OBC1` — `EV_OBC3Phase1KLOMLBev16B`, UDS addr `0x44` / `0x744`):** `CanIf` root at `0x035554`, `RxPduConfig[0]` at `0x032D08` (91 entries), `TxPduConfig[0]` at `0x0336AC` (221 entries).
- **PB Config 1 (`OBC2` — `EV_OBC3Phase2KLOMLBev15B`, UDS addr `0xC6` / `0x17FC00C6`):** `CanIf` root at `0x035580`, `RxPduConfig[1]` at `0x0333A8` (33 entries), `TxPduConfig[1]` at `0x03449C` (224 entries, including 18 GB/T `ctrl=2` frames + 11 vehicle CAN `ctrl=0` frames + 194 XCP/measurement frames).

---

## 4. Verification Evidence Summary

1. **UDS Services (`0x04535A`):** `10, 11, 14, 19, 22, 27, 28, 2E, 2F, 31, 34, 36, 37, 3E, 85, 86` — no `0x29` Authentication / SFD `[C]`.
2. **UDS RoutineControl RIDs (`0x04536A..0x045394`, 21 entries):** `0014, 0202, 0203, 0300, 0317, 0318, 0366, 0403, 04EE, 04EF, 04F0, 0544, 0658, 0659, 065A, 065B, 0667, 0668, 066A, FF00, FF01` — no SFD, CP, or Immo routines `[C]`.
3. **UDS DIDs (`0x045424..0x045714`, 376 entries):** Includes standard VW Long Coding (`0x0600`) and identification DIDs (`0xF15A`–`0xF1DF`); zero SFD (`0x0174`), CP (`0x0500`–`0x0505`), or Immo DIDs `[C]`.
4. **`CanIf_RxIndication` Callback Table (`0x032B94..0x032BC8`):**
   - `idx 1` (`0x000C06B8`): BAP
   - `idx 2` (`0x00141034`): CanNm
   - `idx 3` (`0x001432A4`): CanTp
   - `idx 4` (`0x000F0B34`): J1939Tp / GB/T
   - `idx 5` (`0x00052232`): XCP / Internal
   - `idx 6` (`0x000EFF66`): `PduR_CanIfRxIndication` → `Com_RxIndication` (`0x001465CC`) — **no SecOC** `[C]`
   - `idx 7` (`0x00143D02`): XCP

**Conclusion:** Step 1 is **CLEAR**. Proceeding to 3-pass full bench reverse engineering of `OBC2`.
