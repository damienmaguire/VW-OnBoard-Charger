# VW/Audi MLBevo 22 kW Secondary Charger (`OBC2`, `5QE915684_0089`) — Bench CAN Specification

**Target Firmware:** `FL_5QE915684_0089_OBC2__S.odx` (`FD_00FLASHDATA.dec.bin`, Renesas RH850/F1K, base `0x00018000`, Kostal `J1239` / `AX5`)  
**Cross-Referenced Against:** `MLBevo_Gen2_MLBevo_HCAN_KMatrix_V8.18.01F_20190718_SE.dbc`, `ECAN`/`ICAN` KMatrix DBCs, `Charger_wiring.pdf`, `Etron_chg_onown1.csv`, `Charger_Workedits.ino`  
**Evidence Tags:** `[C]` Confirmed from firmware disassembly/tables | `[I]` Inferred | `[U]` Undetermined | `[X]` External/KMatrix/VCDS | `[O]` Owner-provided

---

## 1. Dual-Variant Architecture & Physical Bench Wiring

`FD_00FLASHDATA` is a **dual-variant Vector MICROSAR Post-Build Selectable** image `[C]`:
- **Post-Build Config 0 (`OBC1` / Stand-Alone, `AX4` / `J1050`):** `EcuM` root `0x028F40`, `Rte_ConfigPtr = 0x0002AEF6`, `CanIf_RxPduConfig[0]` at `0x032D08` (91 PDUs), UDS `0x744`/`0x7AE` & `0x17FC0144`/`0x17FE0144`, NM `0x1B000044`, `KN_Ladegeraet` `0x17F00044`, TX `LAD_01` (`0x564`)–`LAD_05` (`0x12DD5493`) `[C]`.
- **Post-Build Config 1 (`OBC2`, `AX5` / `J1239`):** `EcuM` root `0x028F98`, `Rte_ConfigPtr = 0x0002AEF7`, `CanIf_RxPduConfig[1]` at `0x0333A8` (33 PDUs), `Com_Config[1]` at `0x044FF4`, `PduR_Config[1]` at `0x02A95C`, UDS **`0x17FC00C6` / `0x17FE00C6`**, NM **`0x1B0000C6`**, `KN_Ladegeraet_2` **`0x17F000C6`**, TX **`LAD2_01` (`0x12DD5490`)**, **`LAD2_02` (`0x12DD5494`)**, **`LAD2_03` (`0x12DD5495`)** `[C]`.

### Physical Low-Voltage Wiring for `OBC2` (`AX5`, Connector `T60b`) `[X]`
From `Charger_wiring.pdf` (Audi e-tron MY2020), `AX5` (`OBC2`) uses **only 4 low-voltage pins** on `T60b`:
| Pin | Signal | Notes |
|---|---|---|
| `T60b / 1` | **KL30 (+12 V)** | Permanent 12 V supply |
| `T60b / 60` | **GND** | Chassis / 12 V ground |
| `T60b / 9` | **HCAN-H** | 500 kbps Hybrid CAN (120 Ω termination) |
| `T60b / 10` | **HCAN-L** | 500 kbps Hybrid CAN |

`OBC2` does **not** connect to Type 2 CP/PP pilot pins, charge-port flaps, LEDs, or the QCA7000 CCS PLC line in vehicle wiring `[X]`. It is a **pure CAN-controlled 11 kW 3-phase AC-to-HV-DC power module** slaved to `OBC1` (`AX4`) over HCAN (plus 3-phase AC input, HV DC output, HVIL loop, and liquid cooling).

---

## 2. E2E Profile 2 CRC-8 Algorithm & DataID Tables `[C]`

Decompiled from `Crc_CalculateCRC8H2F` (`0x001484C8`), `E2E_P02CalculateCRC8` (`0x0015E5FC`), `E2E_P02Protect` (`0x0015E6FC`), and `E2E_P02Check` (`0x0015E76E`) `[C]`:
- **Algorithm:** AUTOSAR E2E Profile 2 / **CRC-8-SAE-J1850-H2F**
  - Polynomial: **`0x2F`**, Initial value: **`0xFF`**, Final XOR: **`0xFF`**, MSB-first (non-reflected).
- **Computation (8-byte PDU):**
  1. `BZ = payload[1] & 0x0F` (4-bit rolling counter `0..15`, incremented by 1 per frame).
  2. Feed `payload[1..7]` (7 bytes) followed by `DataIDList[BZ]` (1 byte) into CRC-8-H2F.
  3. Store result in `payload[0]`.
- **Live Verification:** Confirmed 16/16 frames against Damien's `Etron_chg_onown1.csv` capture on `0x564` (`LAD_01`), `0x488`, `0x53C`, `0x67E`, and `0x12DD5491` (`LAD_03`) `[C]`/`[O]`.

### Firmware E2E DataID Tables Used by `OBC2` (`0x048E28..0x049038`) `[C]`
| Dir | CAN ID | Frame Name | FW Struct | Handler | 16-Byte `DataIDList[0..15]` (Hex) |
|---|---|---|---|---|---|
| **TX** | `0x12DD5490` | `LAD2_01` | `0x048E28` | `0x14D4E6` | `48 52 A7 E6 83 2B 8C FB 7B 64 58 50 BC B3 0F 9C` |
| **RX** | `0x12DD5493` | `LAD_05` | `0x049038` | `0x14EE64` | `74 7E 45 E8 3C D0 13 1F 4E 3A 88 0B 7D D2 6D AB` |
| **RX** | `0x503` | `HVK_01` | `0x049020` | `0x14ED94` | `ED D6 96 63 A5 12 D5 9A 1E 0D 24 CD 8C A6 2F 41` |
| **RX** | `0x040` | `Airbag_01` | `0x048FD8` | `0x14EB24` | `40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40` |
| **RX** | `0x3C0`/`0x0FD`* | E2E RX [19] | `0x048FF0` | `0x14EBF4` | `48 48 48 48 48 48 48 48 48 48 48 48 48 48 48 48` |
| **RX** | `0x191`/`0x0FD`* | E2E RX [20] | `0x049008` | `0x14ECC4` | `C2 E1 D3 20 42 CE 68 05 A9 1B A3 CC E2 DD 14 08` |
| **RX** | `0x564` | `LAD_01` | `0x048E40` | (PB0/shared) | `24 24 24 24 24 24 24 24 24 24 24 24 24 24 24 24` |

**Note:* Both `E2E[19]` and `E2E[20]` have `DataLength = 64 bits (8 bytes)` `[C]`. `0x3C0` (`Klemmen_Status_01`) is 4 bytes in KMatrix, so on bench send valid E2E CRC on `0x12DD5493` (`LAD_05`), `0x503` (`HVK_01`), and `0x040` (`Airbag_01`); `0x12DD5492` (`LAD_04`) has **no** E2E CRC `[C]`.

---

## 3. Master-to-Slave Control Frames (Bench → `OBC2`) `[C]`

### 3.1 `0x12DD5493` — `LAD_05` (Extended 29-bit, DLC 8, 100 ms, **E2E Required**) `[C]`
Primary master enable, AC phase current limits, and HV max voltage command from `OBC1` (or bench controller):

| Signal | Bit Pos | Len | Endian / Sign | Scale / Offset | Unit | Notes / Evidence |
|---|---|---|---|---|---|---|
| `LAD_05_CRC` | 0 | 8 | Intel Unsigned | 1, 0 | — | CRC-8-H2F with `DataID[BZ]` `[C]` |
| `LAD_05_BZ` | 8 | 4 | Intel Unsigned | 1, 0 | — | Rolling counter `0..15` `[C]` |
| `LAD_AC_MaxStrom_L1` | 12 | 10 | Intel Unsigned | 0.1, 0 | A | Phase 1 AC current limit (0..102.1 A; 1022=Init, 1023=Error) `[C]`/`[X]` |
| `LAD_AC_MaxStrom_L2` | 22 | 10 | Intel Unsigned | 0.1, 0 | A | Phase 2 AC current limit `[C]`/`[X]` |
| `LAD_AC_MaxStrom_L3` | 32 | 10 | Intel Unsigned | 0.1, 0 | A | Phase 3 AC current limit `[C]`/`[X]` |
| **`LAD_Freigabe_LAD2`** | **42** | **1** | Intel Unsigned | 1, 0 | — | **`0 = keine_Freigabe`, `1 = Freigabe` (Master Enable!)** Stored with complement at `0xFEBC6FDA`/`0xFEBC6FDB` `[C]` |
| **`LAD_Max_LadeSpannung_LAD2`** | **43** | **10** | Intel Unsigned | 1, 0 | V | Max HV charge voltage setpoint (0..1021 V; 1022=Init, 1023=Error) `[C]`/`[X]` |
| `FW_Rsv_12DD5493_b53_11` | 53 | 11 | Intel Unsigned | 1, 0 | — | **FW vs KMatrix diff:** Unused E2E tail padding signal in FW `Com`; set `0` `[C]` |

### 3.2 `0x12DD5492` — `LAD_04` (Extended 29-bit, DLC 8, 100 ms, **NO E2E CRC**) `[C]`
Per-phase HV DC output current targets (3 independent 3.6 kW channels = 11 kW total):

| Signal | Bit Pos | Len | Scale / Offset | Unit | Notes |
|---|---|---|---|---|---|
| `LAD_SollStrom_HV_Pfad1` | 40 | 8 | 0.1, 0 | A | Path 1 HV DC current target (0..25.3 A; 254=Init, 255=Error) `[C]`/`[X]` |
| `LAD_SollStrom_HV_Pfad2` | 48 | 8 | 0.1, 0 | A | Path 2 HV DC current target `[C]`/`[X]` |
| `LAD_SollStrom_HV_Pfad3` | 56 | 8 | 0.1, 0 | A | Path 3 HV DC current target `[C]`/`[X]` |

### 3.3 Supporting Vehicle / Wakeup Frames Accepted by `OBC2` `[C]`
- **Network Management (NM):** Send `0x1B000044` (or any `0x1B0000xx` matching mask `0xFB0000FF`) every 200–500 ms to keep `OBC2` awake on HCAN `[C]`.
- **`0x3C0` (`Klemmen_Status_01`, DLC 4, 100 ms):** `ZAS_Kl_S` / `ZAS_Kl_15` / `ZAS_Kl_X` ignition state `[C]`/`[X]`.
- **`0x040` (`Airbag_01`, DLC 8, 40 ms, E2E `0x40`):** Crash-free status (`AB_Crash_Int = 0`) `[C]`/`[X]`.
- **`0x503` (`HVK_01`, DLC 8, 100 ms, E2E `ED D6...`):** HV coordinator status / HVIL & contactor state `[C]`/`[X]`.
- **`0x191` (`BMS_01`, DLC 8, 20 ms):** Battery voltage / contactor state `[C]`/`[X]`.
- **`0x564` (`LAD_01`, DLC 8, 100 ms, E2E `0x24`):** `OBC1` status mirror (`LAD_IstModus`, `LAD_IstSpannung_HV`) `[C]`/`[X]`.
- **Other subscribed RX PDUs (optional/telemetry):** `0x0A8` (`Motor_12`), `0x0FD` (`ESP_21`), `0x2AE` (`DCDC_01`), `0x2B1` (`BMS_04`), `0x391`, `0x39D`, `0x585` (`Systeminfo_01`), `0x641` (`Motor_Code_01`), `0x663`, `0x6B2` (`Diagnose_01`), `0x16A955EB`, `0x1A555548` `[C]`.

---

## 4. Telemetry Frames Transmitted by `OBC2` (`OBC2` → Bench) `[C]`

### 4.1 `0x12DD5490` — `LAD2_01` (Extended 29-bit, DLC 8, 100 ms, E2E Protected) `[C]`
| Signal | Bit Pos | Len | Scale / Offset | Unit | Values / Notes |
|---|---|---|---|---|---|
| `LAD2_01_CRC` | 0 | 8 | 1, 0 | — | E2E CRC-8-H2F (`DataID = 48 52 A7 E6...`) `[C]` |
| `LAD2_01_BZ` | 8 | 4 | 1, 0 | — | Rolling counter `0..15` `[C]` |
| **`LAD2_IstModus`** | 12 | 3 | 1, 0 | — | `0=Standby`, `1=AC_Netzladung`, `4=PreCharge_aktiv`, `5=Fehler`, `7=Init` `[C]`/`[X]` |
| `LAD2_Abregelung_Temperatur` | 15 | 1 | 1, 0 | — | Thermal derating active flag `[C]`/`[X]` |
| `LAD2_Temperatur` | 16 | 8 | 1, -40 | °C | Internal charger temperature (-40..+213 °C; 254=Init, 255=Error) `[C]`/`[X]` |
| **`LAD2_IstSpannung_HV`** | 24 | 10 | 1, 0 | V | Measured HV DC output voltage (0..1021 V) `[C]`/`[X]` |
| `LAD2_Fehlerstatus` | 34 | 3 | 1, 0 | — | Fault severity (`0=kein_Fehler`, `1=DC_nicht_iO`, `2=AC_nicht_iO`, `3=Interlock`, `6=Keine_Komponentenfunktion`, `7=Init`) `[C]`/`[X]` |
| `LAD2_Status_Spgfreiheit` | 37 | 2 | 1, 0 | — | HV voltage-free status `[C]`/`[X]` |
| `LAD2_Status_Phasenumschaltung1/2` | 39 / 40 | 1 / 1 | 1, 0 | — | Phase-switch relay states 1 & 2 `[C]`/`[X]` |
| `LAD2_Status_Pfad1/2/3` | 41 / 42 / 43 | 1 / 1 / 1 | 1, 0 | — | Power path 1/2/3 active flags `[C]`/`[X]` |
| `FW_Rsv_12DD5490_b44_20` | 44 | 20 | 1, 0 | — | **FW vs KMatrix diff:** Unused E2E tail padding signal in FW `Com` `[C]` |

### 4.2 `0x12DD5494` — `LAD2_02` (Extended 29-bit, DLC 8, 100 ms, No E2E) `[C]`
- `LAD2_AC_Istspannung_L1` (bit 13, len 9, 1 V), `L2` (bit 22, len 9, 1 V), `L3` (bit 31, len 9, 1 V) `[C]`/`[X]`.
- `LAD2_IstStrom_HV_Pfad1` (bit 40, len 8, 0.1 A), `Pfad2` (bit 48, len 8, 0.1 A), `Pfad3` (bit 56, len 8, 0.1 A) `[C]`/`[X]`.

### 4.3 `0x12DD5495` — `LAD2_03` (Extended 29-bit, DLC 8, 100 ms, No E2E) `[C]`
- `LAD2_AC_IstStrom_L1` (bit 12, len 10, 0.1 A), `L2` (bit 22, len 10, 0.1 A), `L3` (bit 32, len 10, 0.1 A) `[C]`/`[X]`.

### 4.4 Other `OBC2` TX Frames `[C]`
- `0x17F000C6` (`KN_Ladegeraet_2`, 500 ms, `init=20 C6 00...`), `0x1B0000C6` (NM), `0x1A555440` (`LAD2_KomponentenFehler_01`, 500 ms, 20× 2-bit fault flags bits 24..63), `0x1A5554A5` (`LAD2_CALID_CVN`, 1000 ms muxed), `0x1A555568` (`LAD2_Version`, 1000 ms muxed), `0x1733FF31` (BAP TX), `0x17FE00C6` (UDS ISO-TP TX).

---

## 5. Minimal Bench Bring-Up Sequence (Native `OBC2` Mode) `[C]`/`[I]`

1. **Power & Bus:** Apply 12 V to `T60b/1` (KL30) and GND to `T60b/60`; connect 500 kbps CAN to `T60b/9` (H) and `T60b/10` (L). Ensure HVIL loop is closed (or disabled via Long Coding Byte 4 bit 6 — see `03_CODING_AND_ADAPTATIONS.md`).
2. **Wake & Verify Telemetry:** Transmit NM (`0x1B000044`, 500 ms) + `Klemmen_Status_01` (`0x3C0`, 100 ms). Verify `OBC2` responds with `0x17F000C6`, `0x12DD5490` (`LAD2_01`, `LAD2_IstModus = 0 [Standby]`), `0x12DD5494` (`LAD2_02`), and `0x12DD5495` (`LAD2_03`).
3. **Verify Safety Prerequisites:** Transmit crash-free `Airbag_01` (`0x040`, E2E `0x40`) and `HVK_01` (`0x503`, E2E `ED D6...`) at 100 ms.
4. **Command Charging:**
   - Send `LAD_05` (`0x12DD5493`, 100 ms, E2E `74 7E...`) with `LAD_AC_MaxStrom_L1..L3` (e.g. `16.0 A`), `LAD_Max_LadeSpannung_LAD2` (e.g. `400 V`), and `LAD_Freigabe_LAD2 = 1`.
   - Send `LAD_04` (`0x12DD5492`, 100 ms, no E2E) with `LAD_SollStrom_HV_Pfad1..3` (e.g. `5.0 A` per path = `15 A` HV DC).
   - Monitor `LAD2_01` (`LAD2_IstModus`: `0 Standby → 4 PreCharge_aktiv → 1 AC_Netzladung`) and `LAD2_02` (`LAD2_IstStrom_HV_Pfad1..3`).
5. **UDS Diagnostics on Bench:** Use **29-bit ISO-TP RX `0x17FC00C6` / TX `0x17FE00C6`** (do **not** confuse with `OBC1`'s `0x744`/`0x7AE` or the Gateway's logical address `0xC6` in VCDS `codeinfo1.txt`) `[C]`.
