# 04 — Reverse-Engineering Audit Notes & 3-Pass Audit Trail

**Target:** `FL_5QE915684A_1031_OBC1__S.odx` (VW / Audi MLBevo 11 kW Kostal OBC1, SW `1031`)
**Date:** 28 December 2026 (Europe/Dublin, UTC+0)

---

## 1. ODX `A0` Decompression Verification `[C]`

- **Algorithm:** Vector/VAG `A0` unencrypted LZSS (10-bit distance, 6-bit length, MSB-first flag byte, `w == 0` EOF, `dist_add = 0`).
- **Script:** `/workspace/ian_vw_mlbevo_obc/decompress_a0.py`
- **All 5 segments decompressed bit-exact to `<UNCOMPRESSED-SIZE>`:**

| Segment | Uncompressed Size | Target Processor / Role |
| --- | :---: | --- |
| `FD_00FLASHDATA.dec.bin` | **1,998,336 B** (`0x1E7E00`) | **Renesas RH850/F1K** main app (`0x00018000..0x001FFDFF`) + embedded **QCA7000** GreenPHY PLC MAC FW |
| `FD_01FLASHDATA.dec.bin` | **1,431,552 B** (`0x15D800`) | Secondary RH850 bank / DSP container (`DcDc3p`, `DcDc2p`, `PfcIl2`) |
| `FD_02FLASHDATA.dec.bin` | **98,304 B** (`0x18000`) | **TI C2000** 3-Phase DC-DC DSP (`DcDc3p_20191031_0826`) |
| `FD_03FLASHDATA.dec.bin` | **32,768 B** (`0x8000`) | **TI C2000** Interleaved PFC DSP (`PfcIl2_20191031_0825`) |
| `FD_30ERASEPROGRROUTI.dec.bin` | **8,932 B** (`0x22E4`) | RH850 RAM flash driver (`SH850T01xxxxxxV200`) |

---

## 2. MCU Memory Map & Key Firmware Addresses `[C]`

- **CPU:** Renesas RH850/F1K (`V850:LE:32:v850e3v5` G3K core). Reset handler `0x018000` -> `0x00178DC4`.
- **Registers:** `gp (r4) = 0xFEF03368`, `tp (r5) = 0x00020A6C`, `sp = 0xFEBC07FC`.
- **RAM Banks:** Local RAM `0xFEBC0000..0xFEC00000` (256 KB), Retention RAM `0xFEEF8000..0xFEF00000` (32 KB), Global RAM `0xFEFF8000..0xFF000000` (32 KB).
- **Ghidra 12.2 Project:** `/workspace/ian_vw_mlbevo_obc/ghidra_proj` (`mlbevo_obc1`, 8,245 functions analyzed).
- **Key Verified Tables & Functions:**
  - `CanIf_Config` (OBC1/OBC2): `0x07A500` / `0x07A524`; `CanIf_RxPduConfig`: `0x077D40..0x078380`; `CanIf_TxPduConfig`: `0x078690`
  - `Com_Config` (OBC1/OBC2): `0x08809C` / `0x088140`; `Com_RxAccessInfo`: `0x07AD5C`; `Com_RxSigGrp`: `0x0800E4`; `Com_TxSigInfo`: `0x0840E8`
  - `E2E_P02Protect`: `0x183070`; `E2E_P02Check`: `0x1830E2`; `E2E_CRC8`: `0x182F70`; `Crc_CalculateCRC8H2F`: `0x143B0C`
  - `E2E_P02ConfigType` table: `0x08BDE4..0x08C084` (12 active configs)
  - `Dcm` UDS services: `0x088442` (16); DIDs: `0x088538..0x0887FC` (355); RIDs: `0x088356` (25)
  - `DID 0x0600` Long Coding: Read `0x17A57A`, Write `0x17A65C`, Descriptor Table `0x0001E860` (74 entries), `Coding_GetOption` `0x0B776E`, `Coding_GetOption0` `0x0B77C0`
  - Master RX/TX RTE wrappers: `0x17DB40` (RX), `0x17EF78` (TX); TX CCS/HV packers: `0x0ED31E` (`0x564`), `0x0ED46C` (`0x67E`), `0x0ED5E4` (`0x12DD5493`)
  - CCS V2G / ISO 15118 / DIN 70121 state machine: `0x157BA0`, `supportedAppProtocolReq`: `0x1584D2`, protocol selector: `0x15CC0A` (`0xFEEF8057`)

---

## 3. Complete 3-Pass Audit Trail

### Pass 1 — Full Initial Reverse-Engineering
- Decompressed all 5 ODX segments bit-exact and built the Ghidra 12.2 RH850 project (8,245 functions).
- Cleared Step 1 (Immobiliser / CP / SecOC / SFD): confirmed **zero blocking security gates** across UDS services, DIDs, RIDs, CAN tables, and crypto scans.
- Extracted complete AUTOSAR `CanIf`, `PduR`, `Com` RX (635 OBC1 signals) and TX (17 Channel-0 frames + 5 LIN + Ch 4 GB/T/CHAdeMO) bit layouts.
- Extracted `E2E_P02Protect`/`Check`, `Crc_CalculateCRC8H2F`, 12 active `E2E_P02ConfigType` structs, and all 74 entries of `DID 0x0600` (`0x0001E860`).
- Located and decompiled the QCA7000 / IPv6 / V2GTP / DIN 70121 / ISO 15118 CCS state machine (`0x157BA0`, `0x1584D2`).

### Pass 2 — Independent Audit Pass (Discrepancies Caught & Corrected)
1. **CRITICAL CORRECTION — OBC1 vs OBC2 Post-Build Variant Split (`_DAT_ram_febcf08c = 0x0001EE56` vs `0x0001EE57`):**
   - Pass 1 initially paired `0x08BDE4` with `0x53C` TX and `0x08C084` with `0x191` RX.
   - Pass 2 decompilation of `0x0BB00E`, `0x0BF03E`, `0x0D1E46`, and `0x0D1768` proved that `0x08BDE4` (`0x0BB00E`) and `0x08C084` (`0x0D1E46`) are **OBC2-only** (`== 0x0001EE57`).
   - **Corrected:** **OBC1's `0x53C` TX** uses `0x0BF03E` -> **`0x08BF04`** (`8e f9 e1 2e ...`), and **OBC1's `0x191` RX** uses `0x0D1768` **without E2E** (though sending valid CRC-8 with `0x08C084` works on both OBC1 and OBC2).
2. **Later correction — `DID 0x0600` Byte 6 Bit 0 (`Opt 0x31`) is not the OBC1/OBC2 table selector:**
   - Pass 2 recorded `Opt 0x31` as the master selector. Re-reading `0x132A50` during the reference cross-check showed that `Opt 0x31` is loaded, but the OBC2 `CanIf`/`Com` tables are selected when the runtime variant byte returned by `0x119814` equals `3` (`cmp 0x3, r22`). VCDS labels Byte 6 Bit 0 as **DC China Port** `[X]`. See section 5.
3. **CRITICAL DISCOVERY — `DID 0x0600` Byte 2 Bits 7:5 (`Opt 0x0E`) AC Current Limit LUT:**
   - Verified `0x09237F = [6, 10, 13, 16, 32, 63]` A directly from binary.
4. **VERIFIED — Exact `0x191` Voltage Scaling (`0.25 V/LSB`) & `0x564` Telemetry Getters:**
   - Confirmed `0x0EECB6` computes `(raw * 25) / 100` for `0x191` `sig 0xCF` (`bit 24..35`), and confirmed `0x564` LUTs `0x01FEE4 = [7, 0, 1]` (Mode) and `0x01FEE7 = [0, 1, 2]` (later identified from KMatrix as `LAD_Status_Spgfreiheit`, not confirmed as HVIL), plus KL30 window `9.0..17.0 V` in `0x0B5C56`.
5. **VERIFIED — RSCAN0 Baud Rate & CRC-8-H2F Test Vectors:**
   - Confirmed `500 kbps` (`0x07A590`), `poly=0x2F, init=0xFF, xor=0xFF` (`0x143B0C`), and computed exact CRC-8 test vectors for `0x503` (`0x93`), `0x578` (`0x90`), and `0x191` (`0xA6`).

### Pass 3 — Deep Verification & Strict `cantools` DBC Validation
- Generated `vw_mlbevo_5qe915684a_11kw_obc1.dbc` directly from the verified `Com_RxAccessInfo` and `Com_TxSigInfo` JSON tables (27 messages: 14 RX + 13 TX covering AC + CCS DC charging, 11-bit + 29-bit extended).
- Validated with `/workspace/.venv-cantools/bin/python3` using `cantools.database.load_file(..., strict=True)`, verifying **0 bit overlaps**, **0 DLC overflows**, and **100% encode/decode round-trip pass** across all 27 messages.

---

## 4. Open `[U]` Items Requiring Live Bench Capture
1. Exact C2000 DSP HVDC OV/UV hardware trip thresholds & thermal derating breakpoints (inside `FD_02`/`FD_03` TI C2000 binaries). Still open after the reference cross-check.
2. ~~Exact physical LSB of `0x564` HVDC current.~~ Resolved: `0.2 A/LSB`, offset `-102` `[X]`, with firmware offset `+510` `[C]`.
3. Live CCS contactor-close sequence. `0x565` bit 34 is the plug-lock command `HVLM_Stecker_Verriegeln` `[X]`; `0x5CA` is not SOC `[X]`.

---

## 5. Reference cross-check against Damien's `Dropbox/VW` archive

References used: MLBevo HCAN KMatrix `V8.18.01F`, ECAN `V8.15.00F`, ICAN `V8.21.01F`, `5QE-915-684-AD.xpl.txt`, `codeinfo1.txt`, `codeinfo2.txt`, `Charger_Workedits.ino`, `Etron_chg_onown1.csv`, and the charger wiring/terminal PDFs. Firmware remains ground truth for bit positions, DLC, and E2E DataID lists `[C]`. KMatrix, VCDS and sketch names/scales are `[X]`. Log observations are `[O]`.

All 27 firmware CAN IDs are present on the HCAN KMatrix. Bit positions agree where a KMatrix signal occupies the same bits. The earlier deliverable names were descriptive labels, not the OEM names.

### Confirmed
- `0x3C0` is `Klemmen_Status_01`, DLC 4. KL15 is bit 17 (`B2.1`) `[C]`, matching the sketch comments `[X]`.
- `0x191` `bit 24..35` scale `0.25 V/LSB` is confirmed by firmware `(raw * 25) / 100` `[C]` and by KMatrix `BMS_IstSpannung` `[X]`.
- AC current-limit coding LUT `[6, 10, 13, 16, 32, 63] A` matches VCDS Byte 2 bits 5..7 `[C]`/`[X]`.
- Byte 6 Bit 2 LIN flap matches VCDS "Intelligent Charging Port installed (LIN Port)" `[C]`/`[X]`.
- E2E Profile 2 algorithm is unchanged. Firmware DataID lists for `0x564`, `0x67E`, `0x53C` and `0x12DD5491` match every checked CRC in `Etron_chg_onown1.csv` `[C]`/`[O]`.
- Sketch DataID list for `0x1A555545` matches firmware `[C]`/`[X]`.
- Wiring PDFs show hybrid CAN on T60a/9 (CAN-H) and T60a/10 (CAN-L) for the 2020 e-tron charger `[X]`. They do not change the firmware CAN tables.

### Resolved open items
1. **`0x564` HVDC current LSB — resolved as `0.2 A/LSB`, offset `-102`.** Firmware packing `(sum_3phase >> 1) + 510` stays `[C]`. KMatrix `LAD_IstStrom_HV` and the sketch both decode `raw * 0.2 - 102` `[X]`. In the log, raw `510` is 0.0 A and raw `1022` is Init `[O]`.
2. **`0x5CA` SOC scaling — withdrawn.** `0x5CA` is HCAN `BMS_07`: energy content, charging-active flag and external isolation resistance `[X]`. It is not an SOC signal.
3. **DC contactor / plug lock — partly resolved.** `0x565` bit 34 is KMatrix `HVLM_Stecker_Verriegeln` (0 unlock, 1 lock, 3 no request) `[X]`. Live CCS contactor-close sequencing is still `[U]`.
4. **C2000 DSP HVDC OV/UV and thermal derating — still open `[U]`.** The reference files do not give those DSP trip points.

### Discrepancies
| Topic | Earlier firmware write-up | Reference | Resolution |
| --- | --- | --- | --- |
| Message names | `LG_01`, `LG_02`, `BMS_HV_Status`, `BMS_DC_02`, `BMS_06_CCS`, `BMS_07_CCS`, `OBC_CCS_EVSE_01`, ... | HCAN `HVLM_04`, `LAD_01`, `ESP_15`, `BMS_04`, `BMS_07`, `DCDC_03`, `HVLM_11`, ... | DBC and specs now use HCAN names `[X]`. Bit layouts stay firmware `[C]`. |
| `0x191` bit 12..23 | Target current, `0.1 A/LSB` | `BMS_IstStrom_02`, `1 A/LSB`, offset `-2047` | Scale/name from KMatrix and sketch `[X]`. |
| `0x191` bit 24..35 | Target HV voltage | `BMS_IstSpannung`, actual battery voltage, same `0.25 V/LSB` | Scale `[C]`; name `[X]`. |
| `0x191` bit 60..63 | Operating mode | `BMS_IstStrom_02_Offset`, `0.0625 A/LSB` | `[X]` |
| `0x1A1` bit 8..11 | Alive counter | `BMS_MaxDyn_LadeStrom_02_Offset` | `[X]` |
| `0x564` bit 44..45 | HVIL | `LAD_Status_Spgfreiheit` | `[X]`; firmware only proves a 2-bit field |
| `0x564` bit 56..63 | Output power/current | `LAD_Verlustleistung`, 20 W/LSB | `[X]` |
| `0x67E` bit 16..24 | Isolation / power status | `LAD_MaxLadLeistung_HV`, 100 W/LSB | `[X]` |
| `0x12DD5493` | 3-phase AC voltages/currents | `LAD_AC_MaxStrom_L1/L2/L3`, 0.1 A/LSB | `[X]` |
| `0x12DD5491` | EVSE present voltage/current | `HVLM_11` HV booster setpoints/status | `[X]` |
| `0x1A2` | BMS HV status | `ESP_15` | `[X]` |
| Sketch `MB0191` DataID list | Firmware `74 7e 45 e8 3c d0 13 1f 4e 3a 88 0b 7d d2 6d ab` | Sketch `7d 0e af 0b 24 58 88 9e 89 3a 81 61 4e e3 04 1f` | Firmware list is correct for this image `[C]`. Harmless on OBC1, which does not E2E-check `0x191`. It would matter on OBC2. |
| Sketch `0x3C0` length | Firmware DLC 4 | Sketch `msg.len = 8` | Follow DLC 4 `[C]`/`[X]`. |
| Coding Byte 6 Bit 0 | Called master OBC1/OBC2 selector; recommended `0` | VCDS: DC China Port | Assembly of `0x132A50`: OBC2 tables when runtime variant == 3 `[C]`. Earlier recommendation withdrawn. |
| Coding Byte 0 Bit 7 | Recommended `1` as standalone OBC1 enable | VCDS: DC Charging - CHAdeMO; donor value `0` | Do not set it to 1 for that reason `[X]`. |
| Coding Byte 5 bits 0..1 | Not previously the variant source | VCDS: variant coding 11 kW, 0=Auto Coding | Not read by `Coding_GetOption` in SW 1031 `[C]`. |
| Component protection | Firmware scan: no CP DIDs, no CP CAN IDs | `codeinfo2.txt` lists "Component protection properties" `KS_*` measurements | Those VCDS measurement labels do not overturn the firmware CLEAR verdict `[C]`. They are diagnostic labels on the scanned `5QE 915 684 AD` unit `[X]`. |

VCDS source part is `5QE 915 684 AD`, not `5QE915684A`. Labels are used as names, not as proof that every AD coding option is implemented the same way in SW 1031.
