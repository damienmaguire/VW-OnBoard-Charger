# VW MQB Onboard Charger `5QE915681` (SW `0721`) — Bench CAN Specification

Evidence labels: **[C]** confirmed from firmware bytes/code · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community

---

## 1. CAN Hardware & Bit Timing (`[C]`)

Verified directly from `FUN_00059610` (`Can_InitController`), controller table `0x1B61CC`, and bit-timing table `0x1B6214` in `FD_01FLASHDATA.bin` (NXP/Freescale MPC56xx PowerPC e200 VLE):

| Bus | Role | MPC56xx Controller | MMIO Base | `CTRL1` Register | Baud Rate (16 MHz XOSC) | Sample Point |
|---|---|---|---|---|---|---|
| **Bus 1** | **Vehicle CAN** (charging, NM, BAP, UDS `0x744`/`0x7AE`) | FlexCAN_0 | `0xFFFC0000` | `0x01BA0003` | **500.0 kbit/s** (PRESDIV=1, 16 TQ, RJW=3, PROP=4, PSEG1=8, PSEG2=3, CLKSRC=0) | **81.25%** |
| **Bus 0** | **Internal / Sub-Controller CAN** (`0x100`–`0x133`, `0x500`–`0x761`) | FlexCAN_3 | `0xFFFCC000` | `0x01BA0003` | **500.0 kbit/s** (identical timing) | **81.25%** |

---

## 2. Exact Bench Bring-Up Requirements

### A. Hardware Inputs
1. **KL30 (+12 V)** + GND to OBC low-voltage connector `[I]`.
2. **Vehicle CAN (Bus 1)** at **500 kbit/s**, 81.25% sample point, 120 Ω termination `[C]`.
3. **HVDC Battery / DC Load** connected across HV output (checked by `-0x6048 == 1` in `FUN_00076fbc`; safety module `FUN_001acb90` uses a 400 V fallback if HVDC reading is invalid >90 ms) `[C]`.
4. **AC Mains Input** (two-phase capable, `EV_OBCTwoPhaseDT2AU736_002`; AC voltage measured in `LAD_01` `15|9`) `[C]`.
5. **CP (Control Pilot) & PP (Proximity Pilot)** per IEC 61851 (CP PWM State B → C; PP resistor for 13/20/32/63 A; plug-in also acts as a hardware wake input in `FUN_00097170`) `[C/I]`.
6. **HVIL (High-Voltage Interlock Loop)** closed (interlock/readiness `-0x5f59 == 1` and fault `-0x5f64 == 0` are mandatory in `FUN_00076fbc`) `[C]`.
7. **Plug Lock Feedback** not in fault/inhibit states (`-0x5fe7` values `6, 9, 10` force charge-enable `cVar14 = 0` in `FUN_00076fbc`) `[C]`.

### B. Wake-Up & Periodic RX Frames to Transmit on Bus 1 (`[C]`)
> **Important:** `0x570` is **NOT** used by `5QE915681` SW `0721` (`[C]`). Wake is via **CanNm `0x1B0000xx`** + **`0x3C0` KL15** + hardware **CP/PP** wake.

| Priority | CAN ID | Name | DLC | Recommended Period | Firmware Timeout | E2E Required? | Required Bench Signal Values |
|---|---|---|---|---|---|---|---|
| **1 (Wake)** | `0x1B000044` (or any `0x1B0000xx` ext) | CanNm | 8 | 200–500 ms | — | No | Standard VW NM wake frame (filter `0x1B000000` mask `0x1FFF0000`, OBC node `0x44`) `[C]` |
| **2 (Wake/KL15)** | `0x3C0` | `Klemmen_Status_01` | 4 | 100 ms | **1000 ms** (`200t`) | No (in FD_01) | **`ZAS_Kl_15` (bit `17|1`, byte 2 bit 1) = `1`** (requests `ComM FULL_COMMUNICATION`), `ZAS_Kl_50` (`19|1`) = `0` `[C]` |
| **3 (Charge Gate)** | `0x503` | `HVK_01` | 8 | **100 ms** | **1000 ms** Com / **510 ms** E2E | **YES** (16-B DataID @ `0x1BA474`) | **`HVK_Status` (bit `36|3`, byte 4 bits 4..6) = `1`** (Charge Enable). 2 consecutive CRC errors or >510 ms timeout blocks charging `[C]` |
| **4 (Crash Gate)** | `0x040` | `Airbag_01` | 8 | **100 ms** | **500 ms** (`100t`) | **YES** (const DataID `0x40`) | **`AB_Crash_Int` (bit `42|3`, byte 5 bits 2..4) = `0`** (must be `!= 2` & `<= 7`; `== 2` triggers hard abort `0x77`). 2 consecutive CRC errors blocks charging `[C]` |
| **5 (BMS Data)** | `0x191` | `BMS_01` | 8 | 100 ms | **500 ms** (`100t`) | No (in FD_01) | Non-error values: `12|12` != `0xFFF`, `24|12` != `0xFFF` (battery limits/setpoints; exact V/I scaling `[U]`) `[C]` |
| **6 (BMS Aux)** | `0x1A1` / `0x39D` / `0x509` | `BMS_02` / `BMS_03` / `BMS_10` | 6 / 7 / 5 | 100–200 ms | none | No | `0x1A1` `23|11`!=`0x7FF`, `34|10`!=`0x3FF`; `0x39D` `12|10`!=`0x3FF`; `0x509` `BMS_10_SoC` (`30|8`) in `0..200` (0.5%/LSB) `[C]` |
| **7 (Status/DEM)** | `0x5A2` / `0x2AE` / `0x0FD` / `0x0A8` | `BMS_04` / `DCDC_01` / `ESP_21` / `Motor_12` | 8 each | 100–500 ms | **5000 / 500 / 500 / 500 ms** | No (in FD_01) | `0x2AE` byte 7 != `0xFF`; `0x0FD` bytes 4..5 = `0` (standstill); `0x0A8` bytes 6..7 = `0` (engine stopped) `[C]` |
| **8 (Optional AC)** | `0x578` | `BMS_DC_01` | 8 | 100 ms | E2E 1000 ms DEM | YES (const `0x48`) | Only logs DEM `0xA7`/`0xA8` on error; **not** in AC charge-enable gate (`FUN_001acb90`) `[C]` |

---

## 3. Charge-Enable State Machine & E2E Fault Gating (`[C]`)

Full chain traced in `FD_01`:
1. **`FUN_0007ea24` (10 ms RX task):**
   - Calls E2E checks on `Airbag_01` (`0x040`), `BMS_DC_01` (`0x578`), and `HVK_01` (`0x503`).
   - Stores triple-redundant safety tuples `(val, ~val, validity)` where `0x55` = valid, `0x00` = **2 consecutive CRC errors (latched)**, `0xAA` = timeout/no new data.
   - For `HVK_01` (`0x503`): sets `0x00` on 2 consecutive CRC errors; sets `0xAA` after **51 ticks (510 ms)** without new data; logs DEM `0xA6` (CRC) / `0xA5` (counter) after 1000 ms debounce.
   - For `Airbag_01` (`0x040`): while charger is active, sets `0x00` and DEM `0x10D` on **2 consecutive CRC errors (latched)**.
   - For `BMS_DC_01` (`0x578`): logs DEM `0xA8` (CRC) / `0xA7` (counter) after 1000 ms debounce only.
2. **`FUN_001acb90` (10 ms ASIL safety gate → writes `-0x5ff8` via `FUN_00093054`):**
   - If `Airbag_01` `AB_Crash_Int == 2` (crash) → outputs **`0x77` (hard abort)**.
   - Else outputs **`0x55` (charge enable)** ONLY when ALL hold:
     - `HVK_Status == 1` (or `7` init for <= 1510 ms) AND `HVK_01` E2E validity == `0x55` (or `0xAA` for <= 510 ms; `0x00` CRC error blocks immediately);
     - `Airbag_01` `AB_Crash_Int <= 7` (and `!= 2`) AND E2E validity != `0x00`;
     - Application charge request `local_8b` (`-0x6150`) != `0`.
   - Otherwise outputs **`0x00` (standby / charge blocked)**.
3. **`FUN_00076fbc` (charger state machine → writes `-0x62eb`):**
   - Enters AC charging (`-0x62eb = 3`, reported as `LAD_Mode = 1`) ONLY when: `-0x5ff8 == 0x55`, no fault (`-0x5f64 == 0`), interlock/HVIL ready (`-0x5f59 == 1`), AC stage ready (`-0x606a == 1`), HVDC bus ready (`-0x6048 == 1`), DSP state `!= 6`, and plug-lock state `-0x5fe7` not in `{6, 9, 10}`.
   - **No Component Protection, immobiliser, or gateway-auth exists anywhere in this path.**

---

## 4. E2E Integrity Specification (`[C]`)

Algorithm (`FUN_000A3180`/`000A3204`/`000A3280`, table @ `0x1BD8B8`):
- **AUTOSAR CRC-8H2F**: poly `0x2F`, init `0xFF`, no reflection, final XOR `0xFF` (check `"123456789"` → `0xDF`).
- Input: bytes `1..7`, then 1 byte `DataID[counter]` (`counter = byte1 & 0x0F`, increments mod 16); result stored in byte 0.

| Frame | Dir | DataID (16 entries) | Firmware Addr |
|---|---|---|---|
| `HVLM_04` (`0x53C`) | TX | `8E F9 E1 2E 83 34 D0 F1 AA 2C BB 81 17 60 11 37` | `0x1BA410` |
| `LAD_01` (`0x564`) | TX | `0x24` × 16 | `0x1BA424` |
| `LAD_02` (`0x67E`) | TX | `0x25` × 16 | `0x1BA438` |
| `Airbag_01` (`0x040`) | RX | `0x40` × 16 | `0x1BA44C` |
| `BMS_DC_01` (`0x578`) | RX | `0x48` × 16 | `0x1BA460` |
| `HVK_01` (`0x503`) | RX | `ED D6 96 63 A5 12 D5 9A 1E 0D 24 CD 8C A6 2F 41` | `0x1BA474` |

---

## 5. Charger TX Cycle Times & Key Decoded Signals (`[C]`)

| CAN ID | Name | DLC | Cycle Time (`[C]`) | Key Decoded Signals (Intel LSB-first) |
|---|---|---|---|---|
| `0x564` | `LAD_01` | 8 | **1000 ms** standby / **100 ms** active (+ 5×100 ms burst on HV-safe change) | `0|8` CRC, `8|4` BZ, `12|3` `LAD_Mode` (0=stdby, 1=AC, 5=fail, 7=init), `15|9` `LAD_ACVoltage` (1 V/LSB), `24|10` `LAD_HVDCVoltage` (1 V/LSB), `34|10` `LAD_HVDCCurrent` (0.2 A/LSB, −102 A), `44|2` `LAD_Spannungsfreiheit` (1=<20V DC & <25V AC, 2=live), `48|8` `LAD_Temperature` (1 °C/LSB, −40 °C), `56|8` `LAD_PowerLoss` (**20 W/LSB**) |
| `0x67E` | `LAD_02` | 8 | **1000 ms** (+ 50 ms min-delay event) | `0|8` CRC, `8|4` BZ, `16|9` `LAD_02_Power_S16_9` (`/100`), `32|3` `LAD_PPLimit` (0=13A, 1=20A, 2=32A, 3=63A `[X]`), `38|2` `LAD_Kuehlleistungsanforderung` (0=off, 1=10–29°C, 2=30–59°C, 3=>=60°C) |
| `0x53C` | `HVLM_04` | 8 | **100 ms** | `0|8` CRC, `8|4` BZ + 17 verified payload fields (in DBC) |
| `0x565` | `LAD_03` | 8 | **100 ms** (Com MIXED, `20t × 5ms`) | `24|7` `LAD_MaxACCurrent` (0.5 A/LSB `[X]`, layout `[C]`), `31|1` `LAD_ChargeEnableFeedback` (mirrors `-0x5ff8`) + 6 verified fields |
| `0x488` | `MSG_488` | 8 | **1000 ms** (Com MIXED, `200t × 5ms`) | Periodic status frame |

All 98 vehicle-bus messages and **188 `[C]`-verified signals** (including `0x3C0`, `0x503`, `0x040`, `0x578`, `0x191`, `0x1A1`, `0x39D`, `0x5A2`, `0x5CA`, `0x509`, `0x2AE`, `0x5CD`, `0x0FD`, `0x0A8`, `0x1F1`) are encoded in `vw_mqb_5qe915681.dbc` and validated under `cantools` `strict=True`.
