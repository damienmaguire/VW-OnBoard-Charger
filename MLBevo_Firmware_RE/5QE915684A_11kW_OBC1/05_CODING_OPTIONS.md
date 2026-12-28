# 05 — UDS Long Coding (`DID 0x0600`) & Adaptation Channels

**Target:** VW / Audi MLBevo 11 kW OBC (`5QE915684A`, SW `1031`, `OBC1`)
**UDS Long Coding DID:** `0x0600` (**10 bytes**, Read @ `0x17A57A`, Write @ `0x17A65C`, default all-zeros @ `0x092368`) `[C]`
**Descriptor Table:** `0x0001E860` — **74 entries** (`Option[0x00..0x49]`, stride 3: `{byteIdx, mask, bitShift}`), evaluated by `0x0B7752` into RAM `0xFEBC6CD3` (normal) & `0xFEBC6CF1` (bitwise-inverted ASIL copy) and read via `Coding_GetOption(optId, inv)` @ `0x0B776E` and `Coding_GetOption0(optId)` @ `0x0B77C0` `[C]`.

---

## 1. Critical EV-Conversion Coding Summary (What Simplifies Standalone Use)

| Byte | Bits | Opt ID | Confirmed Function in SW `1031` | Recommended Standalone EV-Conversion Value | Evidence |
| :---: | :---: | :---: | --- | --- | :---: |
| **Byte 6** | **Bit 0** | `0x31` | Read by `0x132A50` and `0x180F98` `[C]`, but **it is not the OBC1/OBC2 table selector**. In `0x132A50`, the OBC2 `CanIf`/`Com` tables are selected when the runtime variant byte read by `0x119814` equals **`3`**. VCDS label for this bit: **DC China Port** `[X]`. | Leave the donor value. Do not rewrite it just to "force OBC1". | `[C]` assembly of `0x132A50`; `[X]` `5QE-915-684-AD.xpl.txt` |
| **Byte 0** | **Bit 7** | `0x00` | Read by `0x180F98` together with option `0x31` `[C]`. VCDS label: **DC Charging - CHAdeMO** `[X]`. The donor coding `7A59AC6742080E000000` has this bit = `0`. | Do **not** set to `1` on the assumption that it enables standalone OBC1. | `[C]` `0x180F98`; `[X]` VCDS |
| **Byte 2** | **Bits 7:5** | `0x0E` | **AC Max Input Current Limit** (3-bit enum via LUT `0x09237F`): `0=6 A`, `1=10 A`, `2=13 A`, `3=16 A`, `4=32 A`, `5=63 A`. | **`3` (16 A for 3-phase 11 kW)** or **`4` (32 A for 1-phase 7.2 kW)** | `[C]` `0x17CC9C`, `0x09237F` |
| **Byte 6** | **Bit 2** | `0x2F` | **Charge-Port Flap Actuator Type**: `0` = Direct H-bridge GPIO motor; `1` = LIN bus flap actuator (`0x0F52E4`) `[C]`. VCDS: **Intelligent Charging Port installed (LIN Port)** `[X]`. Donor byte 6 = `0x0E`, so this bit is `1`. | **`0`** only if no LIN flap is fitted | `[C]`/`[X]` |
| **Byte 3** | **Bit 1** | `0x19` | Gates fault reporting in `0x0F4B9C` for internal index 3 `[C]`. VCDS: **Charging cover lock detection (Charging Port A)** `[X]`. | **`0`** if that cover-lock detection is not wired | `[C]`/`[X]` |
| **Byte 3** | **Bit 0** | `0x1A` | Gates fault reporting in `0x0F4B9C` for internal index 7 `[C]`. VCDS: **Charging cover lock detection (Charging Port B)** `[X]`. | **`0`** if port B cover-lock detection is not wired | `[C]`/`[X]` |
| **Byte 1** | **Bits 1:0** | `0x0D` | Selects one of three schedules in `0x0F7C66`; values `>2` are rejected `[C]`. VCDS: **Country Encoding** (`0`=EU, `1`=North America, `2`=China, `3`=RoW) `[X]`. | Match the donor / market | `[C]`/`[X]` |
| **Byte 7** | **Bit 0** | `0x39` | Changes an internal routing table in `0x0F5242` `[C]`. VCDS: **Install Location for DC Charge Port (0 = Left / 1 = Right)** `[X]`. | Match donor vehicle | `[C]`/`[X]` |

> **Important Note on Writing `DID 0x0600`:** Because `0x0600` is a UDS `0x2E` WriteDataByIdentifier protected by standard VAG extended session (`0x10 03`) + `0x27` Security Access, **most EV conversions do NOT need to re-code a donor `5QE915684A` OBC1** if it came from a single-OBC EU MLBevo car (e-tron / Q7 / A6 / Cayenne) — simply read `DID 0x0600` with `22 06 00` first and compare it with the VCDS labels below. Byte 2 bits 7:5 is the AC current limit `[C]`/`[X]`.

---

## 2. Complete 10-Byte `DID 0x0600` Descriptor Table (`0x0001E860`) `[C]`

All 74 option entries exist in `0x0001E860`; **34 options** are actively read by SW `1031` (`0x17CC9C`, `0x0B5D1A`, `0x0F4B9C`, `0x0F5242`, `0x0F71CC`, `0x0F7C66`, `0x132A50`, `0x17DB40`, `0x17EF78`, `0x180F98`). **Bytes 8 & 9 (`Opt 0x3A..0x49`) are completely unreferenced (reserved) in SW `1031` `[C]`.**

| Byte | Bits | Opt ID | Active in SW 1031? | Readers / Verified Role |
| :---: | :---: | :---: | :---: | --- |
| **0** | 7 | `0x00` | **Yes** (ASIL) | `0x17CC9C`, `0x0B5D1A`, `0x180F98`, `0x0F8D2C`, `0x0F902C` — Primary OBC1 / HV port enable `[C]` |
| **0** | 6 | `0x01` | **Yes** | `0x0B5D1A` (`0xFEBCF010`) — Charging manager feature flag `[C]` (exact label `[U]`) |
| **0** | 5 | `0x02` | **Yes** | `0x0B5D1A` (`0xFEBCF011`) — Charging manager feature flag `[C]` (exact label `[U]`) |
| **0** | 4 | `0x03` | **Yes** (ASIL) | `0x17CC9C` (`param_3+0x24`, ASIL `param_2+0x18`) — Safety-relevant charging config (e.g., plug-lock/HVIL) `[I]` |
| **0** | 3 | `0x04` | **Yes** (ASIL) | `0x17CC9C` (`param_3+0x02`, ASIL `param_2+0x00`), `0x0B5D1A` — Safety-relevant OBC mode config `[I]` |
| **0** | 2..0 | `0x05..0x07` | No | Unreferenced in SW 1031 `[C]` |
| **1** | 7:6 | `0x08` | No | 2-bit reserved field, unreferenced `[C]` |
| **1** | 5 | `0x09` | **Yes** | `0x17CC9C` (`param_3+0x16`), `0x0B5D1A` (`0xFEBCF005`) — Port / CCS / AC feature flag `[I]` |
| **1** | 4 | `0x0A` | **Yes** | `0x0F7C66` — Port 1 LIN LED / inlet sub-variant bit `[C]` |
| **1** | 3 | `0x0B` | **Yes** | `0x0F7C66`, `0x0B5D1A` — Port 0 LIN LED / inlet sub-variant bit `[C]` |
| **1** | 2 | `0x0C` | **Yes** | `0x0B5D1A` (`0xFEBCF012`) — Feature flag `[C]` |
| **1** | 1:0 | `0x0D` | **Yes** (ASIL) | `0x0F7C66`, `0x17CC9C` (`param_3+499`, ASIL `param_2+0xEF`) — **2-bit Inlet / LIN LED Schedule (`0, 1, 2`)** `[C]` |
| **2** | 7:5 | `0x0E` | **Yes** | `0x17CC9C` (LUT `0x09237F`) — **3-bit AC Max Current Limit (`0=6A, 1=10A, 2=13A, 3=16A, 4=32A, 5=63A`)** `[C]` |
| **2** | 4 | `0x0F` | No | Unreferenced `[C]` |
| **2** | 3 | `0x10` | **Yes** | `0x17CC9C` (`param_3+0x82`), `0x0B5D1A` — Port 1 feature/sensor enable `[I]` |
| **2** | 2 | `0x11` | **Yes** | `0x17CC9C` (`param_3+0x84`), `0x0B5D1A` — Port 2 feature/sensor enable `[I]` |
| **2** | 1 | `0x12` | **Yes** | `0x0B5D1A` (`0xFEBCF00F`) — Feature flag `[C]` |
| **2** | 0 | `0x13` | No | Unreferenced `[C]` |
| **3** | 7:6 | `0x14` | No | 2-bit reserved field, unreferenced `[C]` |
| **3** | 5 | `0x15` | **Yes** (ASIL) | `0x17CC9C` (`param_3+0x6E`, ASIL `param_2+0x46`) — Safety-relevant CCS / DC / lock config `[I]` |
| **3** | 4 | `0x16` | No | Unreferenced `[C]` |
| **3** | 3 | `0x17` | **Yes** | `0x17CC9C` (`param_3+0x38`) — Charging manager option `[C]` |
| **3** | 2 | `0x18` | **Yes** (ASIL) | `0x17CC9C` (`param_3+0x70`, ASIL `param_2+0x4C`) — Safety-relevant CCS / DC / lock config `[I]` |
| **3** | 1 | `0x19` | **Yes** | `0x0F4B9C`, `0x17CC9C`, `0x0B5D1A` — **Port 1 auxiliary sensor/actuator fault enable** `[C]` |
| **3** | 0 | `0x1A` | **Yes** | `0x0F4B9C`, `0x17CC9C`, `0x0B5D1A` — **Port 2 auxiliary sensor/actuator fault enable** `[C]` |
| **4** | 7..0 | `0x1B..0x22` | **7 Yes** (`0x1B..0x1F, 0x21, 0x22`; `0x20` No) | `0x17CC9C` & `0x0B5D1A` (`0x1F` is ASIL-duplicated @ `param_2+0x30`: grid/PLC/lock option `[I]`; `0x21, 0x22` passed to `param_1/param_5`) |
| **5** | 7..0 | `0x23..0x29` | **3 Yes** (`0x26, 0x27, 0x28`) | `0x0B5D1A` (`0x26`), `0x17CC9C` (`0x27` @ `+0x3A`, `0x28` @ `+0x72`); `0x29` (2-bit) unreferenced `[C]` |
| **6** | 7..3 | `0x2A..0x2E` | **1 Yes** (`0x2B`) | `0x17CC9C` (`0x2B` @ `+0x7A`); `0x2A, 0x2C..0x2E` unreferenced `[C]` |
| **6** | 2 | `0x2F` | **Yes** | `0x0F71CC`, `0x180F98`, `0x180D72`, `0x180DE2`, `0x0EAC00` — **Flap Actuator Type (`0`=Direct GPIO H-bridge, `1`=LIN bus)** `[C]` |
| **6** | 1 | `0x30` | **Yes** (ASIL) | `0x17CC9C` (`param_3+0x2A`, ASIL `param_2+0x2A`) — Dual-OBC / phase-sync option `[I]` |
| **6** | 0 | `0x31` | **Yes** (ASIL) | `0x132A50`, `0x180F98`, `0x17CC9C` — **OBC1 (`0`) vs OBC2 (`1`) Post-Build Variant Selector** `[C]` |
| **7** | 7..1 | `0x32..0x38` | No | Unreferenced in SW 1031 `[C]` |
| **7** | 0 | `0x39` | **Yes** | `0x0F5242`, `0x17DB40`, `0x17EF78` — **CAN/LIN signal routing & architecture variant** `[C]` |
| **8–9** | 7..0 | `0x3A..0x49` | **No** | All 16 bits completely unreferenced (reserved) in SW 1031 `[C]` |

---

## 3. Bench-Relevant Writable Adaptation DIDs (UDS `0x2E`, 56 total in `0x088538`) `[C]`

The following writable DIDs were extracted directly from the UDS DID table (`0x088538..0x0887FC`):
- **`0x0600`**: 10-byte Long Coding (described above).
- **`0x0410`**: Production Mode flag (1 byte, `0x0DB44C`).
- **`0x02CA`, `0x02CB`, `0x02D1`**: Charging/grid adaptation parameters.
- **`0x04FC`, `0x04FE`, `0x0501`, `0x0506`, `0x0507`, `0x0508`**: Port / LED / plug-lock / timer adaptation channels.
- **`0x0902`, `0x09F3`, `0x1DE8`, `0x1DE9`, `0x41D2`, `0x484C`, `0x484D`, `0x496D`**: Calibration / country / PLC / ISO 15118 vs DIN 70121 priority adaptations (note: `DAT_ram_feef8057` in `0x15CC0A` selects `0`=ISO 15118 + DIN 70121 fallback, `1`=ISO 15118 only, `2`=DIN 70121 only `[C]`).

---

## 4. Cross-check against Damien's VCDS coding labels (`5QE-915-684-AD.xpl.txt`) and donor coding

Source unit in `codeinfo1.txt` / `codeinfo2.txt`: **5QE 915 684 AD**, component `OBC KOSTAL H34 0070`, coding **`7A59AC6742080E000000`** `[X]`. This is the same 10-byte `DID 0x0600` layout. Bit numbers below are LSB = bit 0, matching both the firmware descriptor table at `0x0001E860` `[C]` and the xpl file `[X]`.

| Byte | Bits | Opt | VCDS label `[X]` | Firmware use in SW 1031 | Donor value |
| :---: | :---: | :---: | --- | --- | :---: |
| 0 | 0 | `0x07` | CP standard (0=SAE / 1=IEC) | Not read by `Coding_GetOption` `[C]` | 0 |
| 0 | 1 | `0x06` | Vehicle Type (0=Hybrid / 1=EV) | Not read `[C]` | 1 |
| 0 | 2 | `0x05` | 20 kW charger installed? | Not read `[C]` | 0 |
| 0 | 3 | `0x04` | AC Charging Port B | Read `[C]`; label is VCDS only | 1 |
| 0 | 4 | `0x03` | AC Charging Port A | Read `[C]` | 1 |
| 0 | 5 | `0x02` | PLC Charging Port B | Read `[C]` | 1 |
| 0 | 6 | `0x01` | PLC Charging Port A | Read `[C]` | 1 |
| 0 | 7 | `0x00` | DC Charging - CHAdeMO | Read `[C]`; earlier "OBC1 enable" wording is not the VCDS label | 0 |
| 1 | 0..1 | `0x0D` | Country Encoding | Schedule select 0..2 in `0x0F7C66` `[C]` | 1 = North America |
| 1 | 3 | `0x0B` | Charging Port B resistor installed? | Read by `0x0F7C66` `[C]` | 1 |
| 1 | 4 | `0x0A` | Charging Port A resistor installed? | Read by `0x0F7C66` `[C]` | 1 |
| 1 | 6..7 | `0x08` | Number of AC chargers | Not read `[C]` | 1 charger |
| 2 | 5..7 | `0x0E` | Maximum Charging Current 6/10/13/16/32/63 A | LUT `0x09237F = [6, 10, 13, 16, 32, 63]` `[C]` matches VCDS exactly `[X]` | 5 = 63 A |
| 3 | 0 | `0x1A` | Charging cover lock detection (Port B) | Fault gate in `0x0F4B9C` `[C]` | 1 |
| 3 | 1 | `0x19` | Charging cover lock detection (Port A) | Fault gate in `0x0F4B9C` `[C]` | 1 |
| 4 | 1 | `0x21` | Power Line Communication | Read `[C]` | 1 |
| 5 | 0..1 | `0x29` | Variant coding 11 kW: 0=Auto Coding, 1=Stand-Alone, 2=OBC1, 3=OBC2 | **Not read** by `Coding_GetOption` in SW 1031 `[C]`. Runtime variant byte is stored separately and can be written to 0, 1, 2 or 3 by auto-coding helpers `0x0B8096`..`0x0B8102` `[C]`. | 0 = Auto Coding |
| 6 | 0 | `0x31` | DC China Port | Read `[C]`, but OBC2 tables are chosen when runtime variant == 3, not by this bit alone | 0 |
| 6 | 1 | `0x30` | DC Combo Port | Read `[C]` | 1 |
| 6 | 2 | `0x2F` | Intelligent Charging Port installed (LIN Port) | LIN vs GPIO flap in `0x0F71CC` `[C]` | 1 = LIN |
| 7 | 0 | `0x39` | DC charge port location Left/Right | Routing table in `0x0F5242` `[C]` | 0 = Left |
| 8..9 | all | `0x3A..0x49` | No VCDS labels | Unreferenced `[C]` | 0 |

**Correction:** the earlier statement that Byte 6 Bit 0 must be 0 for standalone OBC1 is withdrawn. The decisive OBC2 branch in `0x132A50` is `variant == 3` `[C]`.
