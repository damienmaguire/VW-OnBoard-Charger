# VW/Audi MLBevo `OBC2` (`5QE915684_0089`) — Electrical/Thermal Limits, Sensors & 3-Pass Audit Log

**Evidence Tags:** `[C]` Confirmed from firmware disassembly/tables | `[I]` Inferred | `[X]` External (KMatrix / VCDS) | `[O]` Owner-provided (`codeinfo2.txt`, `Etron_chg_onown1.csv`)

---

## 1. Power Architecture, Electrical Limits & Sensors

### Hardware & Power-Stage Partitioning `[C]`
From the 9 decompressed ODX segments of `FL_5QE915684_0089_OBC2__S.odx`:
- **Main Supervisor MCU (`FD_00`, 1.99 MB):** Renesas RH850/F1K (`DH850T01xxxxxxV212A`, Kostal), runs Vector MICROSAR CAN/Com/E2E/UDS and supervises the power DSPs `[C]`.
- **Safety / Secondary Core (`FD_01`, 128 KB):** RH850 safety monitor image `[C]`.
- **DC/DC Power Stage DSP (`FD_02`, 96 KB):** TI C2000 DSP running 3-phase isolated DC/DC firmware (`DcDc3p_20191202_0744`) — 3 independent channels (`Pfad 1 / 2 / 3`) `[C]`.
- **PFC Power Stage DSP (`FD_03`, 32 KB):** TI C2000 DSP running 2-channel interleaved PFC firmware (`PfcIl2_20191031_0825`) `[C]`.
- **V2G / PLC Processor (`FD_04`, 1.44 MB):** Qualcomm QCA7000 HomePlug GreenPHY (`MAC SW v1.1.0 Rev:02 FINAL`, `Porsche Kostal PIB`) — physically present on the shared Kostal PCB, inactive in `OBC2` (`AX5`) vehicle wiring `[C]`/`[X]`.

### Electrical & Signal-Range Limits `[C]`/`[X]`
| Parameter | CAN Signal / Source | Range / Resolution | Nominal 11 kW Operating Envelope |
|---|---|---|---|
| **HV DC Output Voltage** | `LAD2_IstSpannung_HV` / `LAD_Max_LadeSpannung_LAD2` | `0..1021 V` (1 V/bit; 1022=Init, 1023=Err) `[C]`/`[X]` | 400 V class pack (~250–450 V DC) `[I]` |
| **HV DC Current per Path** | `LAD_SollStrom_HV_Pfad1..3` / `LAD2_IstStrom_HV_Pfad1..3` | `0..25.3 A` per path (0.1 A/bit; 254=Init, 255=Err) `[C]`/`[X]` | 3 × ~9.5 A ≈ 28.5 A @ 385 V (~11 kW) `[I]` |
| **AC Phase Voltage (L1–L3)** | `LAD2_AC_Istspannung_L1..3` | `0..509 V` (1 V/bit; 9-bit) `[C]`/`[X]` | 230 V RMS L-N (3-phase 400 V L-L) `[I]` |
| **AC Phase Current (L1–L3)** | `LAD_AC_MaxStrom_L1..3` / `LAD2_AC_IstStrom_L1..3` | `0..102.1 A` (0.1 A/bit; 10-bit) `[C]`/`[X]` | 16 A RMS per phase (EU 11 kW) `[I]` |
| **Internal Temperature** | `LAD2_Temperatur` + `LAD2_Abregelung_Temperatur` | `-40..+213 °C` (1 °C/bit, offset -40) `[C]`/`[X]` | Liquid-cooled; thermal derating flag at bit 15 of `LAD2_01` `[C]` |
| **12 V Supply (KL30)** | `IDE00019` (`codeinfo2.txt`) | 12 V automotive nominal (~9–16 V) `[O]` | Measured 13.0 V in VCDS dump `[O]` |
| **HVIL (Interlock)** | Local HVIL + `HVK_01` (`0x503`) + Coding Byte 4 bit 6 | Closed-loop required unless Byte 4 bit 6 = 0 `[I]`/`[X]` | Faults block HV output & set `LAD2_Fehlerstatus` `[I]` |
| **Fault Telemetry** | `LAD2_KomponentenFehler_01` (`0x1A555440`, 500 ms) | 20× 2-bit component fault flags (bits 24..63) `[C]` | Monitor on bench for exact fault isolation `[C]` |

---

## 2. Three-Pass Verification & Audit Log

### Pass 1 — Full Firmware Extraction & Disassembly `[C]`
- Decompressed all 9 segments of `FL_5QE915684_0089_OBC2__S.odx` and all 9 segments of `FL_9J1915681_1272__V001_S.odx`.
- Imported `FD_00FLASHDATA.dec.bin` into Ghidra 12.2 (`V850:LE:32:v850e3v5`, base `0x18000`).
- Completed Step 1 Immobiliser / CP / SecOC / SFD check (**CLEAR — none present**).
- Discovered dual-variant Vector MICROSAR Post-Build architecture (`PB0 = OBC1`, `PB1 = OBC2`) and extracted complete `CanIf`, `PduR`, `Com`, `Dcm`, and `E2E_P02` tables.

### Pass 2 — Independent Binary & Reference Cross-Audit `[C]`/`[X]`/`[O]`
**Bugs caught and corrected during Pass 2:**
1. **`PduR_TxCom2Lo` Indirection Catch (Pass 1 → Pass 2):** Initial Pass 1 script mapped `ComTxPduId` directly to `CanIfTxPduId`; Pass 2 traced `PduR_Config[1]` (`0x02A95C`) and revealed the indirection table (`ComTx[0..13]` → `CanIfTx`), fixing the exact CAN ID mapping for `KN_Ladegeraet_2` (`0x17F000C6`), `LAD2_01` (`0x12DD5490`), `LAD2_02` (`0x12DD5494`), `LAD2_03` (`0x12DD5495`), `LAD2_KomponentenFehler_01` (`0x1A555440`), `LAD2_CALID_CVN` (`0x1A5554A5`), and `LAD2_Version` (`0x1A555568`).
2. **Firmware-vs-KMatrix Signal Diffs Caught:** Identified two E2E tail-padding signals present in `OBC2` firmware `Com` tables that are absent from `MLBevo_HCAN_KMatrix_V8.18.01F`: `LAD_05` (`0x12DD5493`) bit `53|11` and `LAD2_01` (`0x12DD5490`) bit `44|20`. Preserved both in `MLBevo_OBC2_5QE915684.dbc` as `FW_Rsv_*` signals so CRC-8 covers all 8 bytes accurately.
3. **Dummy RX PDU `0x0` Excluded:** Filtered out a zero-ID placeholder entry in `Com_Config[1]` so the final DBC contains only real HCAN frames.
4. **Cross-KMatrix Merge:** Merged `ECAN` and `ICAN` KMatrix definitions for `0x0FD` (`ESP_21`), `0x585` (`Systeminfo_01`), and `0x6B2` (`Diagnose_01`) while keeping `HCAN` KMatrix and firmware bit offsets authoritative.
5. **VCDS Diagnostic Address Clarification:** Flagged that `codeinfo1.txt` shows Gateway logical address `C6` for `OBC1`, whereas direct HCAN ISO-TP uses `0x744`/`0x7AE` for `OBC1` (`PB0`) and `0x17FC00C6`/`0x17FE00C6` for `OBC2` (`PB1`).

### Pass 3 — Live Capture & `cantools` Strict DBC Verification `[C]`
- Verified CRC-8-H2F (`poly 0x2F, init 0xFF, xorout 0xFF`) **16/16 frames** against live `Etron_chg_onown1.csv` capture on 5 CAN IDs (`0x488`, `0x53C`, `0x564`, `0x67E`, `0x12DD5491`).
- Validated `MLBevo_OBC2_5QE915684.dbc` with `cantools 45.1.2` (`strict=True`) — **0 warnings, 0 overlapping signals, 100% round-trip encode/decode + E2E CRC-8 pass** on `LAD_05` (`0x12DD5493`), `LAD_04` (`0x12DD5492`), and `LAD2_01` (`0x12DD5490`).
