# 02 — Standalone Bench CAN Specification (AC + CCS DC Fast Charging)

**Target:** VW / Audi MLBevo 11 kW Onboard Charger (Kostal) — `5QE915684A` / `5QE915684B`, SW `1031` (`OBC1`)
**Main Vehicle Bus (RSCAN0 Ch 0):** **500 kbps Classic CAN 2.0A/B** (11-bit standard + 29-bit extended frames; `0x07A590` = `500`) `[C]`
**Secondary Bus (RSCAN0 Ch 4):** GB/T 27930 (`0x181056F4..0x182756F4`) & CHAdeMO (`0x100..0x102`, RX `0x108..0x109`) — unused on EU/NA CCS2/CCS1 units `[C]`
**UDS Diagnostics (OBC1):** 11-bit `0x744` (RX) / `0x7AE` (TX); 29-bit `0x17FC0144` (RX) / `0x17FE0144` (TX); NM `0x1B000044` `[C]`
**Evidence Tags:** `[C]` Confirmed from disassembly/binary tables, or confirmed in both firmware and Damien's reference files | `[I]` Inferred | `[U]` Unverified (bench-test) | `[X]` KMatrix / VCDS / sketch label or scale, not independently proven as a firmware semantic | `[O]` Observed in `Etron_chg_onown1.csv`

---

## 1. AUTOSAR E2E Profile 2 (VAG CRC-8-H2F) — Verified Algorithm & DataID Table `[C]`

Directly verified from `E2E_P02Protect` (`0x183070`), `E2E_P02Check` (`0x1830E2`), `E2E_CRC8` (`0x182F70`), and `Crc_CalculateCRC8H2F` (`0x143B0C`):
- **Byte 0:** 8-bit CRC-8-H2F (`bits 0..7`).
- **Byte 1 low nibble:** 4-bit Alive Counter `BZ` (`bits 8..11`, increments `0..15` mod 16).
- **CRC Parameters:** Polynomial `0x2F`, Init `0xFF`, XORout `0xFF`, MSB-first, no reflection.
- **Input Sequence:** Compute CRC-8-H2F over **`data[1..DLC-1]`** (7 bytes for DLC=8), then append **`DataIDList[BZ]`** (1 byte), then XOR with `0xFF`.

```python
def crc8_h2f(data_bytes_1_to_7, data_id_list, bz):
    crc = 0xFF
    for byte in list(data_bytes_1_to_7) + [data_id_list[bz & 0x0F]]:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x2F) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
    return crc ^ 0xFF
```

### Complete Verified `E2E_P02ConfigType` Table (`0x08BDE4..0x08C084`) `[C]`

| CAN ID | Dir (OBC1) | E2E Struct | `maxDelta` | 16-Byte `DataIDList[0..15]` (hex) | Bench E2E Required on OBC1? |
| --- | :---: | :---: | :---: | --- | --- |
| **`0x503`** (`HVK_01`) | **RX** | `0x08C054` | 3 | `ed d6 96 63 a5 12 d5 9a 1e 0d 24 cd 8c a6 2f 41` | **YES** (`0x154478` @ `0x0F39BC`) |
| **`0x578`** (`BMS_DC_01`) | **RX** | **YES (`0x48`)** | `bit 12..13` **`BMS_Status_DCLS`**; **`bit 14..23` `BMS_DCLS_Spannung`** (`1 V/LSB`) used for PreCharge matching `[C]`/`[X]`; `bit 24..32` **`BMS_DCLS_MaxLadeStrom`** (`1 A/LSB`) `[X]`. |
| **`0x040`** (`Airbag_01`) | **RX** | `0x08BFC4` | 14 | `40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40` | **YES (if sent)** (`0x153F90` @ `0x0F394C`) |
| **`0x1A555545`** (**`DCDC_HV_02_01`**) | **RX** | **YES (`0x08C024`)** | HV booster: `HVLB_IstSpannung_DCLS` bit 15 (`0.25 V/LSB`), `HVLB_IstModus` bit 29, `HVLB_IstStrom_HVHS` bit 32 (`0.25 A`, offset `-512`) `[X]`. |
| **`0x191`** (`BMS_01`) | **RX** | `0x08C084` *(OBC2)* | 14 | `74 7e 45 e8 3c d0 13 1f 4e 3a 88 0b 7d d2 6d ab` | **NO on OBC1** (`0xD1768`), **YES on OBC2** (`0x15461C`). *Still send valid CRC so code works on both!* |
| **`0x12DD5490`** (OBC2) | **RX** | `0x08BE44` | 0 | `48 52 a7 e6 83 2b 8c fb 7b 64 58 50 bc b3 0f 9c` | Only in dual-OBC 22 kW setups |
| **`0x53C`** (`HVLM_04`) | **TX** | `0x08BF04` | 1 | `8e f9 e1 2e 83 34 d0 f1 aa 2c bb 81 17 60 11 37` | OBC1 TX (`0x152F68`) *(OBC2 uses `0x08BDE4`)* |
| **`0x564`** (`LAD_01`) | **TX** | `0x08BDFC` | 1 | `24 24 24 24 24 24 24 24 24 24 24 24 24 24 24 24` | OBC1 TX (`0x152778`) |
| **`0x67E`** (`LAD_02`) | **TX** | `0x08BE14` | 1 | `25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25` | OBC1 TX (`0x1527F0`) |
| **`0x12DD5491`** (**`HVLM_11`**) | **TX** | **YES (`0x08BF1C`)** | `HVLM_HVLB_SollSpannung_HVLS` bit 12 (`0.25 V/LSB`), `HVLM_HVLB_Status` bit 24, `HVLM_HVLB_SollModus` bit 36 `[X]`. Earlier EVSE present-voltage/current labels were inferences. Logged CRCs match firmware `[O]`. |
| **`0x12DD5493`** | **TX** | `0x08BE2C` | 14 | `74 7e 45 e8 3c d0 13 1f 4e 3a 88 0b 7d d2 6d ab` | OBC1 TX (`0x152868`) |

**Verified CRC-8-H2F Self-Test Vectors (`BZ=0`, `bytes[1..7] = 00 00 00 00 00 00 00`):**
- `0x503` -> `CRC = 0x93` | `0x578` -> `CRC = 0x90` | `0x191` -> `CRC = 0xA6` `[C]`

**Sketch discrepancy `[X]`:** `Charger_Workedits.ino` sends `0x3C0` with `msg.len = 8`. Firmware and HCAN KMatrix both use **DLC 4** `[C]`/`[X]`. A DLC-8 frame may still be accepted if the receiver only checks the used bytes, but the bench spec follows DLC 4.

**No E2E Check on OBC1:** `0x3C0` (`Klemmen_Status_01`), `0x1A1` (`BMS_02`), `0x552` (`HVEM_05`), `0x5CA`, `0x1A2`, `0x5A2`, `0x5CD` `[C]`.

---

## 2. Minimal Standalone AC Bench Bring-Up Sequence

### Comparison with OpenInverter / MQB 4-Frame Set (`0x191`, `0x1A1`, `0x3C0`, `0x503`)
- **All 4 core frames exist in MLBevo `5QE915684A`** with matching roles.
- **Key MLBevo differences confirmed in firmware `[C]`:**
  1. **`0x503` (`HVK_01`) MUST carry valid E2E CRC-8-H2F** with `DataID = ed d6 96 63 a5 12 d5 9a 1e 0d 24 cd 8c a6 2f 41` (`maxDelta=3`).
  2. **`0x3C0` (`Klemmen_Status_01`) is DLC = 4** (not 8) and has **no E2E check** on OBC1 (`0xCE212`).
  3. **`0x191` (`BMS_01`)** `bit 24..35` (`sig 0xCF`, KMatrix `BMS_IstSpannung`, actual battery voltage `[X]`) uses **`0.25 V/LSB`** (`0x0EECB6`: `(raw * 25) / 100`) and **`0xFFF` = Error**.
  4. **`0x040` (`Airbag_01`)** has an active E2E check (`DataID = 0x40`); if crash-signal timeout blocks HV on your bench, send `0x040` at 100 ms with all crash bits = 0 and valid CRC-8 (`DataID = 0x40`).
  5. **Hardware prerequisites:** 12 V KL30 (`9.0..17.0 V`), KL15 wake or CAN wake, HVIL loop closed, AC mains + EVSE Control Pilot (CP) PWM + Proximity Pilot (PP) resistor connected, coolant loop primed.

### Exact Minimal AC Bench TX Frames (Controller -> OBC1, 500 kbps)

| Step / Frame | Period | DLC | Exact Bit Packing & Bench Payload |
| --- | :---: | :---: | --- |
| **1. `0x3C0`** (`Klemmen_Status_01`) | 100 ms | **4** | `B1[3:0]` = BZ (0..15); `B2.0` = KL_S=1, `B2.1` = **KL_15=1** (`sig 0x93`), `B2.2` = KL_X=1. Example: `[0x00, BZ, 0x07, 0x00]` `[C]` |
| **2. `0x503`** (`HVK_01`) | 100 ms | **8** | `B0` = CRC-8-H2F (`ed d6 ...`); `B1[3:0]` = BZ; bit 12 is **`HVK_Istmodus_Anf`** `[X]`; charging enable is **`HVK_HVLM_Sollmodus`** at bit 36 (`1` = charge-manager enable) and **`HVK_BMS_Sollmodus`** at bit 24 (`4` = AC charging) `[X]`. Sketch sets those when the charger requests HV `[C]`/`[I]` |
| **3. `0x191`** (`BMS_01`) | 10 ms on HCAN `[X]`; sketch sends every 10 ms | **8** | `B0` = CRC-8-H2F. Firmware DataID `74 7e 45 e8 3c d0 13 1f 4e 3a 88 0b 7d d2 6d ab` `[C]`. OBC1 does not check this CRC `[C]`. **Discrepancy:** sketch `MB0191` = `7d 0e af 0b 24 58 88 9e 89 3a 81 61 4e e3 04 1f` does not match. `bit 12..23` = **`BMS_IstStrom_02`** (`1 A/LSB`, offset `-2047`) `[X]`; `bit 24..35` = **`BMS_IstSpannung`** (`0.25 V/LSB`, `1600` = 400.0 V) `[C]` scale, `[X]` name; `bit 36..46` = **`BMS_Spannung_ZwKr`** (`0.5 V/LSB`) `[X]`; `bit 47..57` = **`BMS_SOC_HiRes`** (`0.05 %/LSB`) `[X]`; `bit 60..63` = **`BMS_IstStrom_02_Offset`** (`0.0625 A/LSB`), not an operating mode `[X]`. |
| **4. `0x1A1`** (`BMS_02`) | 100 ms `[X]` | **8** | No E2E on OBC1 `[C]`. `bit 8..11` = **`BMS_MaxDyn_LadeStrom_02_Offset`**, not an alive counter `[X]`. `bit 23..33` = **`BMS_MaxDyn_LadeStrom_02`** (`1 A/LSB`) `[X]`; `bit 34..43` = **`BMS_Min_EntladeSpannung`** (`1 V/LSB`) `[X]`. |
| **5. `0x040`** (`Airbag_01`, *if needed*) | 100 ms | **8** | `B0` = CRC-8-H2F (`0x40`); `B1[3:0]` = BZ; `B2..B7 = 0x00` (no crash). |
| **6. `0x552`** (`HVEM_05`, *optional*) | 100 ms | **8** | `bit 12..19` (8b), `bit 32` (1b), `bit 33..43` (11b), `bit 54..56` (3b) — HV Energy Manager AC power/current limit. |

### Key OBC1 Telemetry Frames to Monitor (OBC1 -> Controller)
- **`0x564` (`LAD_01`, E2E `0x24`):**
  - KMatrix name **`LAD_01`**, cycle **1000 ms** `[X]`; log period about 1000 ms `[O]`.
  - `bit 12..14` (3b): **`LAD_IstModus`** `0`=Standby, `1`=AC mains charging, `3`=DC mains charging, `4`=PreCharge active, `5`=Fault, `7`=Init `[X]`. Firmware LUT `0x01FEE4 = [7, 0, 1]` `[C]`.
  - `bit 15..23` (9b): **`LAD_AC_Istspannung`** (`1 V/LSB`, `0..509 V`, `0x1FF`=Error) `[C]`/`[X]`
  - `bit 24..33` (10b): **`LAD_IstSpannung_HV`** (`1 V/LSB`, `0..1021 V`, `0x3FE`=Init, `0x3FF`=Error) `[C]`/`[X]`
  - `bit 34..43` (10b): **`LAD_IstStrom_HV`**. Firmware packs `(sum_3phase >> 1) + 510`, init `0x3FE`, error `0x3FF` `[C]`. Physical scale **`0.2 A/LSB`, offset `-102`** `[X]` (KMatrix and sketch). Log: raw `510` = 0.0 A, raw `1022` = Init `[O]`.
  - `bit 44..45` (2b): KMatrix **`LAD_Status_Spgfreiheit`** (`0`=Init, `1`=voltage-free, `2`=not voltage-free, `3`=Error) `[X]`. Earlier HVIL wording is not confirmed by the firmware LUT `[C]` only shows values `0..2`.
  - `bit 48..55` (8b): **`LAD_Temperatur`** (`1 degC/LSB`, offset `-40 degC`, `0xFF`=Error) `[C]`/`[X]`
  - `bit 56..63` (8b): **`LAD_Verlustleistung`** (power loss, `20 W/LSB`) `[X]`; firmware divides by 20 `[C]`.
- **`0x53C` (`HVLM_04`, E2E `0x08BF04`):** `HVLM_HV_Anf` bit 36 (HV request), `HVLM_Fehlerstatus` bit 38, `HVLM_Stecker_Status` bit 51, `HVLM_LadeAnforderung` bit 53 (`1`=AC, `2`=DC) `[X]`. Log period about 100 ms; all 300 CRCs match the firmware DataID list `[O]`.
- **`0x67E` (`LAD_02`, E2E `0x25`):** bit 16..24 is **`LAD_MaxLadLeistung_HV`** (`100 W/LSB`), not isolation `[X]`. Also `LAD_CP_Erkennung` bit 35, `LAD_Stecker_Verriegelt` bit 36, `LAD_PRX_Stromlimit` bit 32 `[X]`.
- **`0x12DD5493` (`LAD_05`, E2E `74 7e ...`):** **`LAD_AC_MaxStrom_L1/L2/L3`** (`0.1 A/LSB`) and **`LAD_Freigabe_LAD2`** at bit 42 `[X]`. Earlier text called these phase voltages/currents.
- **`0x488` (100t), `0x565` (10t), `0x12DD5472` (50t), `0x12DD5491` (E2E), `0x12DD5492` (10t), `0x1A55554D` (100t):** Detailed charging manager, CP duty, EVSE limits, and port states.

---

## 3. CCS DC Fast Charging (QCA7000 GreenPHY PLC / DIN 70121 / ISO 15118) `[C]`

### Architecture & Confirmed V2G State Machine (`0x00157BA0` & `0x001584D2`)
The MLBevo `5QE915684A` OBC **IS the vehicle's CCS Charge Communication Controller (EVCC)**! Inside `FD_00`, it embeds:
1. **Qualcomm QCA7000 / QCA7005 HomePlug GreenPHY MAC firmware** (`0x073045`, `0x075395`, `QCA7000 MAC SW v1.1.0 Rev:02 FINAL`, `qPorsche Kostal PIB`) running **SLAC** over the CP line.
2. **Full IPv6 + UDP/TCP + V2GTP (`0x8001`) + EXI stack** (`0x00157BA0`):
   - **State 1:** Opens IPv6 UDP socket (`AF_INET6=0x1C`, `IPPROTO_UDP=0x11`) and executes **SDP (SECC Discovery Protocol)** (`0x001579E4`).
   - **State 2:** Opens TCP connection to the DC fast charger SECC (`0x00157AD2`).
   - **State 3 (`0x001584D2`):** Sends **`supportedAppProtocolReq`** offering:
     - `urn:iso:15118:2:2013:MsgDef` (`0x08CFA9`)
     - `urn:din:70121:2012:MsgDef` (`0x08CFC5`)
     - Priority controlled by `DAT_ram_feef8057` (`0x15CC0A`): `0`=ISO 15118 + DIN 70121 fallback, `1`=ISO 15118 only, `2`=DIN 70121 only.
   - **States 4–23 (`*_DAT_ram_fef000a8`):** Executes the full DIN 70121 / ISO 15118 DC fast-charging session: `SessionSetup` -> `ServiceDiscovery` -> `PaymentSelection` -> `ContractAuth` -> `ChargeParameterDiscovery` -> **`CableCheck`** -> **`PreCharge`** (DC bus voltage match to pack voltage from `0x578`) -> **`PowerDelivery(Start)`** -> **`CurrentDemand`** -> **`PowerDelivery(Stop)`** -> **`WeldingDetection`** -> **`SessionStop`**.
   - **State 24 (`0x18`):** Closes TCP socket (`0x15D5CE`) and resets to idle.

### CCS DC-Charging CAN Interface (OBC1 <-> Vehicle BMS / EV Controller) `[C]`

| CAN ID | Dir | E2E? | Verified Bit Layout & Role in CCS DC Charging |
| --- | :---: | :---: | --- |
| **`0x578`** (`BMS_DC_01`) | **RX** | **YES (`0x48`)** | `bit 12..13` **`BMS_Status_DCLS`**; **`bit 14..23` `BMS_DCLS_Spannung`** (`1 V/LSB`) used for PreCharge matching `[C]`/`[X]`; `bit 24..32` **`BMS_DCLS_MaxLadeStrom`** (`1 A/LSB`) `[X]`. |
| **`0x5CA`** (**`BMS_07`**) | **RX** | No | `BMS_Energieinhalt` bit 12 (`50 Wh/LSB`), `BMS_Ladevorgang_aktiv` bit 23, `BMS_MaxEnergieinhalt` bit 32, `BMS_RIso_Ext` bit 46 (`5 kOhm/LSB`) `[X]`. Not SOC. |
| **`0x1A2`** (**`ESP_15`**) | **RX** | No | Hold-management / park status, not BMS HV status `[X]`. Sketch writes `HMS_Systemstatus` at bit 36 `[X]`. |
| **`0x5A2`** (**`BMS_04`**) | **RX** | No | `BMS_IstModus` bit 17 (`4`=AC charging, `6`=DC charging), `BMS_Kapazitaet_02` bit 23 (`0.2 Ah/LSB`), `BMS_Soll_SOC_HiRes` bit 53 (`0.05 %/LSB`) `[X]`. |
| **`0x5CD`** (**`DCDC_03`**) | **RX** | No | DC-DC status, including `DC_IstModus_02` and `DC_Temperatur` `[X]`. Not BMS SOC. |
| **`0x1A555545`** (**`DCDC_HV_02_01`**) | **RX** | **YES (`0x08C024`)** | HV booster: `HVLB_IstSpannung_DCLS` bit 15 (`0.25 V/LSB`), `HVLB_IstModus` bit 29, `HVLB_IstStrom_HVHS` bit 32 (`0.25 A`, offset `-512`) `[X]`. |
| **`0x12DD5491`** (**`HVLM_11`**) | **TX** | **YES (`0x08BF1C`)** | `HVLM_HVLB_SollSpannung_HVLS` bit 12 (`0.25 V/LSB`), `HVLM_HVLB_Status` bit 24, `HVLM_HVLB_SollModus` bit 36 `[X]`. Earlier EVSE present-voltage/current labels were inferences. Logged CRCs match firmware `[O]`. |
| **`0x53C` / `0x565` / `0x67E`** | **TX** | `53C/67E` YES | Plug-lock status, DC contactor close/open request, isolation check status, EVSE max limits, V2G fault codes. |

### Minimal Requirements to Use the MLBevo OBC as a Standalone CCS Controller in an EV Conversion
1. **Hardware:** Connect CCS2/CCS1 inlet **CP** and **PP** (plus **PE** reference) directly to the OBC's charge-port connector; wire the **plug-lock actuator** (required by DIN 70121 / ISO 15118 before `CableCheck` will pass) and **DC+ / DC- fast-charge contactors** (driven by your BMS/VCU in response to the OBC's contactor-close request on CAN).
2. **CAN:** Transmit `0x3C0` (KL15), `0x503` (HVK_01 with E2E `0x08C054`), `0x191` (BMS_01 actual battery voltage `BMS_IstSpannung` at `0.25 V/LSB` and current `BMS_IstStrom_02`), and **`0x578` (`BMS_DC_01` with E2E `0x48` and live pack HVDC voltage in `bit 14..23`)** + `0x5CA` (`BMS_07` energy/isolation, not SOC).
3. **Coding:** Do not treat `DID 0x0600` Byte 6 Bit 0 as the OBC1/OBC2 selector (see `05_CODING_OPTIONS.md`). `Byte 6 Bit 2 = 0` selects the direct GPIO flap rather than LIN `[C]`/`[X]`, and `DAT_ram_feef8057 = 0` (default: ISO 15118 + DIN 70121 fallback so it works on every public DC fast charger).
4. **Partly resolved `[X]`:** `0x565` bit 34 is `HVLM_Stecker_Verriegeln` (plug-lock command) and `0x5CA` is `BMS_07` energy/isolation, not SOC. A live CCS capture is still needed for contactor-close sequencing `[U]`.
