# VW / Audi MLBevo Onboard Chargers (`OBC1` & `OBC2`) — Bench Blocker Audit, Code-Out Matrix & Bring-Up Procedure

**Covered Units:**
- **`OBC1` (11 kW Primary, Kostal `AX4` / `J1050`):** `5QE915684A` / `5QE915684B`, SW `1031` (UDS `0x744`/`0x7AE`, NM `0x1B000044`) `[C]`
- **`OBC2` (22 kW Secondary / Standalone 11 kW Slave, Kostal `AX5` / `J1239`):** `5QE915684`, SW `0089` (UDS `0x17FC00C6`/`0x17FE00C6`, NM `0x1B0000C6`) `[C]`

**Evidence Tags:**
- `[C]` Confirmed directly from RH850 firmware disassembly / binary tables
- `[X]` External reference (Audi e-tron MY2020 ELSA wiring/connector diagrams, HCAN KMatrix DBC, VCDS `5QE-915-684-AD.xpl.txt`, BMS LAH)
- `[O]` Observed in Damien's bench/vehicle captures (`Etron_chg_onown1.csv`, `codeinfo1.txt`, `codeinfo2.txt`)
- `[I]` Engineering inference from confirmed firmware/hardware behaviour
- `[U]` Undetermined / requires live bench verification

> **Safety Notice:** High-voltage DC (250–450 V) and AC mains (230/400 V) are lethal. Never power HV terminals without rated PPE, current-limited sources, and an emergency disconnect. The HVIL (High-Voltage Interlock Loop) is a life-safety circuit; disabling local HVIL via coding is strictly for controlled bench testing and should be re-enabled in a vehicle. This document contains **no** UDS `0x27` seed-key, unlock, or immobiliser-bypass material (neither unit has an immobiliser, Component Protection, SFD, or SecOC gate `[C]`).

---

## 1. Executive Blocker Summary (`OBC1` vs `OBC2`)

| Potential Blocker | `OBC1` (`5QE915684A` SW `1031`) | `OBC2` (`5QE915684` SW `0089`) | Can Be Coded Out? |
|---|---|---|---|
| **Immobiliser / CP / SFD / SecOC** | **NONE** — completely open `[C]` | **NONE** — completely open `[C]` | Not needed |
| **HVDC before AC sequencing** | **YES — HVDC + `0x191` `BMS_IstSpannung` required** before power transfer; `0 V` forces `0 A` `[C]` | **YES — HVDC pack/sink required** before enabling `LAD_Freigabe_LAD2 = 1` `[C]`/`[I]` | **NO** (physics + firmware gate) |
| **Local HVIL (HV connector pilot pins)** | Pilot loop on orange HV connectors `T5bh` (pins 3–4) & `T8x` `[X]`. Coding Byte 4 Bit 6 (`Opt 0x1C`) read in `0x000B5D1A` `[C]` | Pilot loop on `T5bj` (pins 3–4) & `T8y` `[X]`; **no** HVIL pins on `T60b` `[X]`. Coding Byte 4 Bit 6 `[X]` | **YES (bench):** `DID 0x0600` Byte 4 Bit 6 = `0` `[C]`/`[X]` (bench-verify hardware loop if DTC persists `[U]`) |
| **CAN Keep-Alive & E2E Checksums** | `0x3C0` (DLC 4), `0x503` (**E2E**), `0x191` (no E2E on OBC1), `0x1A1`, optional `0x040` (**E2E**) `[C]` | `0x12DD5493` `LAD_05` (**E2E**), `0x12DD5492` `LAD_04` (no E2E), NM `0x1B000044`, `0x3C0`, `0x503` (**E2E**), `0x040` (**E2E**) `[C]` | **NO** (mandatory CAN control) |
| **12 V Supply (KL30) Window** | **9.0 – 17.0 V** (`9000..17000 mV`, `0x000B5C56`) `[C]` | **~9.0 – 17.0 V** (13.0 V in `codeinfo2.txt`) `[O]`/`[I]` | **NO** |
| **Type 2 CP / PP / Plug-Lock / Flap / Port NTCs** | Wired on `T60a`. Unused Port B, LIN flap, cover-lock detect, plug-lock, and CCS PLC can be coded out `[C]`/`[X]` | **NOT WIRED AT ALL** (`T60b` uses only 4 pins: KL30, GND, HCAN-H, HCAN-L) `[X]` | **Partial on `OBC1`** (see Section 7); **N/A on `OBC2`** |
| **Internal Cooling / Temperature Sensors** | 12 internal NTC channels (`0x000F8746`), Ch 1 `< -40 °C` faults (`0x000D7BAC`). No external pump CAN/LIN gate `[C]`/`[I]` | Internal NTCs reported on `LAD2_Temperatur` + `LAD2_Abregelung_Temperatur` derate flag `[C]` | **NO** (internal safety sensors) |

---

## 2. Gate 1 — HVIL (High-Voltage Interlock Loop)

### 2.1 Physical Connector Locations `[X]`
From the Audi e-tron MY2020 ELSA connector & wiring diagrams (`Charger_conns.pdf`, `Charger_wiring.pdf`):
- **Both `OBC1` (`AX4`) and `OBC2` (`AX5`) share the same 3 physical connectors:**
  1. **HV DC Output (`T5bh` on `AX4`, `T5bj` on `AX5`, VW part `12E_973_737_G`):** 5-pin orange HV connector — pins **1 & 2** are HV+ / HV−, pins **3 & 4** are the **HVIL pilot loop** (internal bridge/sense), pin **5S** is shield `[X]`.
  2. **AC Mains Input (`T8x` on `AX4`, `T8y` on `AX5`, VW part `5GE_971_988_C`):** 8-pin orange connector carrying L1, L2, L3, N, PE and connector interlock pins `[X]`.
  3. **LV Control Connector (`T60a` on `AX4`, `T60b` on `AX5`, VW part `5Q0_906_379`):** 60-pin black connector. On `AX5` (`OBC2`), **only 4 pins are populated**: `/1` KL30, `/60` GND, `/9` HCAN-H, `/10` HCAN-L — there are **no** HVIL wires on `T60b` `[X]`.

### 2.2 Firmware HVIL & Voltage-Free Status Handling `[C]`/`[X]`
- **Long Coding Byte 4 Bit 6 (`Local HV interlock`):**
  - In `OBC1` SW `1031`, `Opt 0x1C` = Byte 4, mask `0x01`, shift `6` (`0x0001E860`) is actively read at startup/cyclic init in `0x000B5D1A` and stored into `DAT_ram_febcf007` (inside the diagnostic/DTC enable struct `0xFEBCF005..0xFEBCF016`) `[C]`.
  - In `OBC2` SW `0089`, Byte 4 Bit 6 is likewise mapped to `Local HV interlock` (`5QE-915-684-AD.xpl.txt`) `[X]`.
  - Setting **Byte 4 Bit 6 = `0`** disables local HVIL fault monitoring for bench work `[I]`/`[X]` (bench-verify whether an open `T5bh`/`T5bj` pin 3–4 loop still triggers a hardware-level DSP inhibit; if so, bridge pins 3–4 with a mating HV plug or jumper `[U]`).
- **CAN HV Status (`0x503` `HVK_01` & `Spgfreiheit`):**
  - **RX `0x503` (`HVK_01`, E2E required on both `OBC1` & `OBC2`):** Send `HV_Bordnetz_aktiv = 1` (bit 41), `HV_Bordnetz_Fehler = 0` (bit 42), `HVK_Gesamtst_Spgfreiheit = 2` (bits 43–44: HV system energized / not voltage-free), `HVK_AktiveEntladung_Anf = 0` (bit 45), and `HVK_HVLM_Sollmodus = 1` (bits 36–38) `[C]`/`[X]`.
  - **TX `0x564` bits 44–45 (`LAD_Status_Spgfreiheit`) & `0x12DD5490` bits 37–38 (`LAD2_Status_Spgfreiheit`):** Report HV voltage-free status (`0` = not active, `1` = voltage-free, `2` = HV present / not voltage-free, `3` = error; packed via `0x000D77F6` in `OBC1`) `[C]`/`[X]`.

---

## 3. Gate 2 — HVDC vs AC Power Sequencing ("Does It Need DC Before AC?")

### Short Answer: **YES — Apply HVDC (Battery / Bidirectional PSU) BEFORE Enabling AC Charging** `[C]`/`[I]`

Direct RH850 disassembly of `OBC1` (`5QE915684A` SW `1031`) proves how the charger evaluates HVDC and AC voltages:

1. **Startup HVDC Source Selection (`0x000D6BF6`, `0x000D6B20`, `0x000D6B80`, `0x000D8560`, `0x000D85C0`) `[C]`:**
   - `0x000D6B80(500)` checks whether any of the 3 DC/DC phases has output current `> 500` internal units.
   - **While in Standby / startup (`current <= 500`):** the charger uses **`BMS_IstSpannung` from CAN `0x191`** (`0x000EDAB4` scaled ×10 to `0.1 V/LSB`) as its reference HV voltage `[C]`.
   - **Once charging current ramps (`current > 500`):** the charger switches to its **own measured HVDC output voltage** (`HVDC_GetVoltage_0EA4DC`) `[C]`.
   - **Zero-Volt Gate (`0x000D6BF6`):** If the selected HV voltage is `0 V`, the firmware forces allowed charging current (`_DAT_ram_febc71b8`) to **`0 A`** `[C]`.
2. **HVDC Voltage Limits & Current Clamping `[C]`:**
   - **Overvoltage Gate (`0x000D6CAE` & `0x000D6D54`):** If measured HVDC `> max_target_voltage` (`_DAT_ram_febc71be`), target current is forced to `0 A`. If HVDC `> max_target_voltage + 5.0 V` (`+0x32` at `0.1 V/LSB`), the firmware latches an **HVDC Overvoltage DTC** (`0x171658(0x100, 3, 3)`, `DAT_ram_febc71a6 = 1`) `[C]`.
   - **Low-Voltage Current Clamp (`0x000D8E2E`):** If HVDC `< 291.1 V` (`0xB5F` at `0.1 V/LSB`), all 6 phase current limits are clamped to **`12.0 A`** (`0x78`) `[C]`.
   - **Per-Phase Power Ceiling (`0x000D8F76`):** Scales output power against **`3500 W`** (`0xDAC`) per phase (~10.5–11 kW across 3 phases) `[C]`.
   - **`0x191` `BMS_IstSpannung` Plausibility `[C]`/`[I]`:** No hard-coded software delta check `|BMS_IstSpannung - HVDC_measured|` was found in `0x000EECB6` / `0x000EDAB4`, **but**:
     - Sending `0xFFF` (Error) on `BMS_IstSpannung` immediately sets fault `DAT_ram_febd04d4 = 0x0E` (`0x000EECB6`) `[C]`.
     - Because the controller hands off from `BMS_IstSpannung` to measured HVDC once current ramps, **always report the real HVDC bus voltage (within ±5 V) on `0x191`** so the handoff is seamless and does not trip the `+5.0 V` overvoltage gate `[C]`/`[I]`.
3. **AC Mains Voltage Windows & Auto Phase-Bridging `[C]`:**
   - **AC Present Hysteresis (`0x000D76E8`):** `< 20.0 V AC` = AC absent (state `1`); `>= 25.0 V AC` = AC present (state `2`) `[C]`.
   - **Valid Operating Window (`0x000D825E`):** L1 must be within **`60.1 V – 274.9 V AC`** (`0x259..0xABD` at `0.1 V/LSB`); outside this window all 3 phases are disabled (`DAT_ram_febc72b1[0..2] = 0`) `[C]`.
   - **1-Phase / 2-Phase / 3-Phase Auto-Detection (`0x000D812E`):** With L1 in **`80.0 V – 270.0 V AC`**, if L2 `< 50.0 V AC` (and no L2 sensor fault), `DAT_ram_febc72b5` enables single-phase internal relay bridging; likewise if L3 `< 50.0 V AC`, `DAT_ram_febc72b6` flags 2-phase/1-phase bridging `[C]`.
4. **What Happens If You Apply AC With 0 V on HVDC?** `[C]`/`[I]`
   - With AC applied and HVDC = `0 V` (contactors open / PSU off), the charger measures AC voltage cleanly on `0x564` / `0x12DD5494` and stays in **Standby (`Mode = 0`)** if charge enable is not asserted.
   - If you assert charge enable with **no HVDC battery/sink connected**, `OBC1` either holds `0 A` (if `BMS_IstSpannung = 0`) or the DC/DC stage rapidly charges its output capacitance into an open circuit and trips **HVDC Overvoltage / DC-NotOK** (`+5 V` over target). **Always have a real HV battery (e.g. 300–400 V) or bidirectional HVDC sink/electronic load connected and energized BEFORE asserting charge enable.**

---

## 4. Gate 3 — CAN Watchdogs, Crash Signal, Wakeup & Supply Voltage

- **12 V Supply (`KL30`):** Must remain within **`9.0 V – 17.0 V`** (`9000..17000 mV`, `0x000B5C56`). Leaving this window triggers a 50-tick DTC holdoff `[C]`. Recommend **12.5–13.8 V** bench supply (capable of ≥ 5 A surge).
- **No Hardware KL15 Wire:** Wakeup is **CAN-only** via Network Management (`0x1B000044` / `0x1B0000C6`) and `Klemmen_Status_01` (`0x3C0`, **DLC 4**, `ZAS_Kl_15 = 1`, bit 17) `[C]`/`[X]`.
- **Crash Signal (`0x040` `Airbag_01`):** Both `OBC1` (`0x153F90`) and `OBC2` (`0x14EB24`) E2E-check `0x040` with constant DataID `0x40` × 16 `[C]`. Keep `AB_Deaktivierung_HV = 0` (bits 42–44) and all crash bits `0`, cycling at 40–100 ms so a crash timeout cannot inhibit HV `[C]`/`[X]`.
- **Minimum Required Periodic TX Frames From Bench Controller (500 kbps Classic CAN):**

| Frame | CAN ID | DLC | Period | E2E CRC-8-H2F? | Required On | Key Signals to Set |
|---|---:|---:|---:|---|---|---|
| `NM` | `0x1B000044` (ext) | 8 | 500 ms | No | `OBC2` (and wake `OBC1`) | Any `0x1B0000xx` matching `0xFB0000FF` keeps `OBC2` awake `[C]` |
| `Klemmen_Status_01` | `0x3C0` (std) | **4** | 100 ms | No | `OBC1` + `OBC2` | `ZAS_Kl_15 = 1` (bit 17), `ZAS_Kl_S = 1` (bit 16) `[C]`/`[X]` |
| `HVK_01` | `0x503` (std) | 8 | 100 ms | **YES** (`ED D6 96...`) | `OBC1` + `OBC2` | `HV_Bordnetz_aktiv = 1`, `HV_Bordnetz_Fehler = 0`, `HVK_HVLM_Sollmodus = 1` `[C]`/`[X]` |
| `Airbag_01` | `0x040` (std) | 8 | 40–100 ms | **YES** (`40` × 16) | `OBC1` + `OBC2` | `AB_Deaktivierung_HV = 0` (crash-free) `[C]`/`[X]` |
| `BMS_01` | `0x191` (std) | 8 | 10–20 ms | **NO on `OBC1`**, **YES on `OBC2`** (`74 7E 45...`) | `OBC1` (optional `OBC2`) | `BMS_IstSpannung` = real pack V (`0.25 V/LSB`), `BMS_IstStrom_02` (`1 A/LSB, -2047`) `[C]`/`[X]` |
| `BMS_02` | `0x1A1` (std) | 8 | 100 ms | No | `OBC1` | `BMS_MaxDyn_LadeStrom_02` = max charge A, `BMS_Min_EntladeSpannung` `[C]`/`[X]` |
| `LAD_05` | `0x12DD5493` (ext) | 8 | 100 ms | **YES** (`74 7E 45...`) | **`OBC2` ONLY** | `LAD_AC_MaxStrom_L1..L3` (`0.1 A`), `LAD_Max_LadeSpannung_LAD2` (`1 V`), `LAD_Freigabe_LAD2 = 1` `[C]` |
| `LAD_04` | `0x12DD5492` (ext) | 8 | 100 ms | No | **`OBC2` ONLY** | `LAD_SollStrom_HV_Pfad1..3` (`0.1 A/LSB`, 0–25.3 A per path) `[C]` |

---

## 5. Gate 4 — Charge-Port Hardware Gates (`OBC1` vs `OBC2`)

### 5.1 `OBC2` (`AX5` / `5QE915684` SW `0089`) — **Zero Charge-Port Wires Required** `[C]`/`[X]`
- In `OBC2` mode (`PB1`), `T60b` has **only 4 LV pins** (`/1` KL30, `/60` GND, `/9` HCAN-H, `/10` HCAN-L) `[X]`.
- No CP 1 kHz PWM, no PP resistor, no plug-lock motor/switch, no charge-flap LIN/GPIO, and no port NTCs are required `[C]`/`[X]`. All current/voltage/enable commands arrive purely over CAN (`0x12DD5493` + `0x12DD5492`) `[C]`.

### 5.2 `OBC1` (`AX4` / `5QE915684A` SW `1031`) — Charge-Port Hardware vs Code-Out
- **Required for standard EVSE AC charging on `OBC1`:**
  - **Control Pilot (CP):** IEC 61851 1 kHz ±12 V PWM signal from EVSE (or bench CP emulator: 1 kHz square wave, e.g. 25% duty = 15 A, with diode + resistor network) `[C]`/`[X]`.
  - **Proximity Pilot (PP):** Resistor to PE indicating cable rating (e.g. **680 Ω** for 20 A / **220 Ω** for 32 A) `[C]`/`[X]`.
- **Optional / Code-Out-able on `OBC1`:**
  - **Charge Port B (second inlet):** Code out completely if only using one inlet (see Section 7) `[C]`/`[X]`.
  - **LIN Intelligent Charge Flap & LEDs:** Code `Byte 6 Bit 2 = 0` (switches from LIN bus `0x0F52E4` to direct GPIO H-bridge `0x109604`, suppressing LIN timeout DTCs) `[C]`.
  - **Cover-Lock Detection (Port A / B):** Code `Byte 3 Bit 1 = 0` (Port A) and `Byte 3 Bit 0 = 0` (Port B) — firmware `0x000F4B9C` explicitly skips DTC reporting for indices 3 and 7 when these bits are `0` `[C]`.
  - **Plug-Lock Actuator & Feedback (Port A / DC):** Code `Byte 3 Bit 5 = 0` and `Byte 3 Bit 2 = 0` if no plug-lock motor/microswitch is fitted `[C]`/`[X]` (bench-verify if EVSE charging requires plug-lock feedback `[U]`).
  - **Port AC/DC Temperature Sensors (NTCs):** Note that in Damien's `codeinfo2.txt` (unplugged bench unit), Port A/B socket NTCs read `-54.8 °C` / `6037.8 °C` `[O]`. If a port NTC fault blocks AC charging on `OBC1`, fit a **10 kΩ** bench dummy resistor across the Port A AC NTC pins (`G853` on `T60a`) `[I]`/`[U]`.

---

## 6. Gate 5 — Thermal / Cooling & Internal Fault Gates

- **12 Internal NTC Channels (`0x000F8746(0..11)`):** Signed 16-bit internal power-stage / coolant sensors (`-40 °C..+213 °C`, offset `-40 °C`; `0x7FFF` / `0xFF` = Error). Channel 1 is broadcast on `0x564` Byte 6 (`LAD_Temperatur`) and `0x12DD5490` Byte 2 (`LAD2_Temperatur`) `[C]`.
- **Hard Temperature Fault Gate (`0x000D7BAC`):** If internal Channel 1 `< -40 °C` or returns a read error, `DAT_ram_febc728a` is cleared and a fault is raised `[C]`.
- **Thermal Derating Flag:** `OBC2` reports active thermal derating on `0x12DD5490` bit 15 (`LAD2_Abregelung_Temperatur`) `[C]`. Exact DSP derating curve resides in the TI C2000 DSP images (`FD_02`/`FD_03`) `[U]`.
- **External Coolant Pump:** Neither `OBC1` nor `OBC2` requires CAN/LIN feedback from an external coolant pump to enable charging `[C]`/`[I]`.
- **Dry Bench Test Rule:** Brief smoke testing at **`1–2 A` DC (< 1 kW)** is safe on a dry bench while watching `LAD_Temperatur` / `LAD2_Temperatur` (stop if `> 55 °C`). **Never exceed 1 kW without active coolant flow** through the cooling plate `[I]`.

---

## 7. Code-Out Matrix (`DID 0x0600` + Adaptations) for Sam's `sw/mlbevo_coding_tool.py`

Both `OBC1` and `OBC2` use the same 10-byte `DID 0x0600` Long Coding layout (`5QE-915-684-AD.xpl.txt` `[X]`, `OBC1` table `0x0001E860` `[C]`, `OBC2` validator `0x156B2A` `[C]`). Always back up the donor coding first (`mlbevo_coding_tool.py backup`).

### 7.1 Features That **CAN** Be Coded Out via `DID 0x0600`

| Feature to Code Out / Configure | Byte | Bit(s) | `OBC1` Opt ID | Recommended Value | Firmware / VCDS Effect | Status in `sw/mlbevo_coding_tool.py` |
|---|---:|---:|---:|---:|---|---|
| **Local HV Interlock (HVIL)** | **4** | **6** | `0x1C` | **`0`** *(bench only)* | Read in `OBC1` `0x000B5D1A` (`DAT_ram_febcf007`) `[C]`; VCDS `Local HV interlock` `[X]`. Disables local HVIL fault on bench `[I]`. | Present in `obc2` (`--disable-local-hvil`); **MISSING in `obc1` `ev-preset`!** |
| **AC Max Input Current Limit** | **2** | **7:5** | `0x0E` | **`3`** (16 A) or **`4`** (32 A) | `OBC1` LUT `0x09237F` = `[6,10,13,16,32,63] A` `[C]`; `OBC2` validator `0x156B2A` rejects `7` `[C]`. | Present in both (`--ac-current`) |
| **Variant Coding 11 kW (`OBC2`)** | **5** | **1:0** | `0x29` | **`1`** (Stand-Alone) or **`3`** (OBC2) | `00=Auto, 01=Stand-Alone, 02=OBC1, 03=OBC2` `[X]`. Unreferenced in `OBC1` SW `1031` `[C]`. | Present in `obc2` (`--variant`) |
| **Intelligent LIN Charge Port / Flap** | **6** | **2** | `0x2F` | **`0`** | Switches `OBC1` `0x000F71CC` from LIN bus (`0x0F52E4`) to direct GPIO H-bridge; eliminates LIN flap timeout DTCs `[C]`. | Present in `obc1` (`--no-lin-flap`) |
| **Port A Cover-Lock Detection** | **3** | **1** | `0x19` | **`0`** | Explicitly suppresses Port A cover-lock DTCs in `OBC1` `0x000F4B9C` (index 3) `[C]`. | Present in `obc1` (`--no-cover-lock-a`) |
| **Port B Cover-Lock Detection** | **3** | **0** | `0x1A` | **`0`** | Explicitly suppresses Port B cover-lock DTCs in `OBC1` `0x000F4B9C` (index 7) `[C]`. | Present in `obc1` (`--no-cover-lock-b`) |
| **Port A / B Cover-Lock Actuators** | **2** | **3 / 2** | `0x10` / `0x11` | **`0`** | Read in `0x0017CC9C` & `0x000B5D1A` `[C]`; VCDS `Charging cover lock Port A/B` `[X]`. | **Add flag** (`--no-cover-lock-act-a/b`) |
| **AC Charging Port B (2nd Inlet)** | **0** | **3** | `0x04` | **`0`** | ASIL-read in `0x0017CC9C` & `0x000B5D1A` `[C]`; disables unused 2nd AC inlet `[X]`. | **Add flag** (`--no-port-b`) |
| **PLC / CCS Charging Port A & B** | **0** | **6 / 5** | `0x01` / `0x02` | **`0`** *(AC-only)* | Read in `0x000B5D1A` `[C]`; disables QCA7000 CCS PLC on unused port(s) `[X]`. | **Add flag** (`--no-plc-a`, `--no-plc-b`) |
| **DC Combo / China Port & DC Port A/B** | **6** | **1, 0, 4, 3** | `0x30..0x2D` | **`0`** *(AC-only)* | `0x30`/`0x31` ASIL-read in `0x0017CC9C` `[C]`; leave `Byte 6 Bit 0` at donor value unless specifically disabling China DC `[C]`/`[X]`. | Keep donor / expose via `set-bit` |
| **DC Charging — CHAdeMO** | **0** | **7** | `0x00` | **`0`** | ASIL-read in `0x0017CC9C` & `0x00180F98` `[C]`. Keep `0` (donor value) `[C]`/`[X]`. | Guarded in `obc1` |
| **Plug-Lock Port A & DC Plug-Lock** | **3** | **5 / 2** | `0x15` / `0x18` | **`0`** *(no motor)* | ASIL-read in `0x0017CC9C` (`+0x6E`, `+0x70`) `[C]`; VCDS `Plug lock Port A / DC` `[X]`. | **Add flag** (`--no-plug-lock-a`, `--no-dc-plug-lock`) |
| **Port A / B Diagnostic Resistors** | **1** | **4 / 3** | `0x0A` / `0x0B` | **`0`** *(not fitted)* | Read in `0x000F7C66` & `0x000B5D1A` `[C]`; VCDS `Port A/B Resistor Installed` `[X]`. | **Add flag** (`--no-port-resistors`) |
| **Charge-Port Buttons (Port A & B)** | **4** / **6** | **5:4** / **7:5** | `0x1D..0x1E` / `0x2A..0x2C` | **`0`** *(no buttons)* | `0x1D`/`0x1E` read in `0x000B5D1A`/`0x0017CC9C`; `0x2B` read in `0x0017CC9C` `[C]`. | **Add flag** (`--no-buttons`) |
| **400 V → 800 V HV Booster** | **4** | **3** | `0x1F` | **`0`** *(400 V pack)* | ASIL-read in `0x0017CC9C` (`param_5+0x1E`) `[C]`; disables `0x1A555545` booster dependency `[X]`. | **Add flag** (`--no-booster`) |
| **Stimulus Line Installed** | **4** | **7** | `0x1B` | **`0`** *(not wired)* | Read in `0x0017CC9C` (`+0x56`) `[C]`; VCDS `Stimulus line installed` `[X]`. | **Add flag** (`--no-stimulus-line`) |
| **PLC / Plug & Charge (PnC)** | **4** | **1 / 0** | `0x21` / `0x22` | **`0`** *(AC-only)* | Read in `0x0017CC9C` & `0x000B5D1A` `[C]`; disables ISO 15118 PnC / PLC `[X]`. | **Add flag** (`--no-pnc-plc`) |

### 7.2 Writable Adaptation DIDs (`UDS 0x2E`) `[C]`
- **`0x0410`** (1 byte): Production Mode flag (`OBC1` `0x0DB44C`) — keep `0` in normal operation `[C]`.
- **`0x04FC, 0x04FE, 0x0501, 0x0506, 0x0507, 0x0508`**: Port / LED / plug-lock / timer adaptations — exact bit semantics not yet decoded `[U]`; read and back up before changing.
- **`0x02CA, 0x02CB, 0x02D1`**: Grid / charging adaptation parameters `[C]`/`[U]`.

### 7.3 Gates That **CANNOT** Be Coded Out `[C]`
1. **12 V KL30 power (9.0–17.0 V)** and **500 kbps CAN bus** with valid E2E CRC-8-H2F on `0x503`, `0x040`, and (`OBC2`) `0x12DD5493` `[C]`.
2. **HVDC voltage present on HV output** (and matching `BMS_IstSpannung` on `0x191` for `OBC1`) before asserting charge enable `[C]`.
3. **AC mains voltage within `60.1–274.9 V AC`** (L1) for power transfer `[C]`.
4. **Internal power-stage NTCs** (`0x000F8746`, Ch 1 `>= -40 °C`) and **liquid cooling** for > 1 kW continuous operation `[C]`/`[I]`.
5. **CP 1 kHz PWM + PP resistor** on `OBC1` for standard IEC 61851 AC charging (not required on `OBC2`) `[C]`/`[X]`.

### 7.4 Summary of Recommended Additions to Sam's `sw/mlbevo_coding_tool.py`
1. Expose `--disable-local-hvil` (`Byte 4 Bit 6 -> 0`) in `OBC1` `ev-preset` (currently only wired in `ev_preset_obc2`) and label Byte 4 Bit 6 as `Local HV interlock` in `_OBC1_CODING` in `sw/mlbevo_profiles.py`.
2. Add an `OBC1` `--minimal-bench` (or individual `--no-port-b`, `--no-plc`, `--no-plug-lock`, `--no-cover-lock-act`, `--no-buttons`, `--no-booster`, `--no-stimulus-line`) code-out option so Damien can clear every unused port/flap/button/booster bit in one command after backing up donor coding.

---

## 8. Step-by-Step Bench Bring-Up & Shutdown Procedure

### Step 0 — Pre-Power Safety & Mechanical Checks
1. Verify unit part number on label (`5QE915684A`/`B` = `OBC1`; `5QE915684` = `OBC2`) and inspect orange HV connectors (`T5bh`/`T5bj` HVDC, `T8x`/`T8y` AC) for damage.
2. Confirm **HVDC source** (400 V battery pack or bidirectional HVDC PSU/sink, e.g. 350–400 V) is **OFF / contactors open** and **AC mains** is **OFF / isolated**.
3. **Cooling:** For a quick low-power test (`<= 1–2 A` DC, < 1 kW), dry bench is acceptable for a few minutes while monitoring temperature (< 55 °C). For anything > 1 kW, connect a coolant loop and verify flow.
4. **HVIL:** Either mate the orange HVDC/AC plugs with a closed HVIL loop on `T5bh`/`T5bj` pins 3–4, or plan to set `Byte 4 Bit 6 = 0` in Step 2 (bench only).

### Step 1 — Low-Voltage Wiring & CAN Bus
1. Connect **120 Ω termination** at both ends of the 500 kbps CAN bus (SocketCAN `can0`).
2. Wire the 60-pin LV connector:
   - **`OBC2` (`T60b` — 4 pins only `[X]`):** `T60b/1` = +12 V (KL30, fused 10 A), `T60b/60` = GND, `T60b/9` = CAN-H, `T60b/10` = CAN-L.
   - **`OBC1` (`T60a` `[X]`):** `T60a/1` = +12 V (KL30), chassis/GND pin = GND, `T60a/9` = CAN-H, `T60a/10` = CAN-L; plus EVSE/bench CP (1 kHz PWM) & PP resistor (220 Ω or 680 Ω) for AC charging.
3. Bring up SocketCAN at 500 kbps:
   ```bash
   sudo ip link set can0 up type can bitrate 500000
   ```

### Step 2 — 12 V Power-Up, UDS Identification & Coding Backup / Code-Out
1. Apply **12.5 – 13.8 V** to KL30 (within `9.0–17.0 V` `[C]`).
2. Wake the bus and read identification + back up `DID 0x0600` using Sam's tool:
   ```bash
   # For OBC1:
   python3 sw/mlbevo_coding_tool.py --profile obc1 --iface can0 info
   python3 sw/mlbevo_coding_tool.py --profile obc1 --iface can0 backup --out obc1_donor_backup.json
   python3 sw/mlbevo_coding_tool.py --profile obc1 --iface can0 read-coding

   # For OBC2:
   python3 sw/mlbevo_coding_tool.py --profile obc2 --iface can0 info
   python3 sw/mlbevo_coding_tool.py --profile obc2 --iface can0 backup --out obc2_donor_backup.json
   python3 sw/mlbevo_coding_tool.py --profile obc2 --iface can0 read-coding
   ```
3. **Code-Out Check (optional — only if DTCs/hardware mismatches appear):**
   - On `OBC2`, verify `Byte 5 bits 1:0` = `03` (OBC2) or `01` (Stand-Alone), `Byte 2 bits 7:5` = `3` (16 A) or `4` (32 A), and if testing with an open local HVIL loop, set `Byte 4 bit 6 = 0` (`--disable-local-hvil`).
   - On `OBC1`, most EU donor units work without re-coding; if needed, clear unused Port B, LIN flap (`Byte 6 bit 2 = 0`), cover-lock detection (`Byte 3 bits 1:0 = 0`), and local HVIL (`Byte 4 bit 6 = 0`).

### Step 3 — CAN Keep-Alive & Standby Telemetry Verification (HV Still OFF)
1. Start Sam's bench tool in **Standby / monitor mode** (charge enable OFF, `0 A` target):
   - **`OBC1`:** Sends `0x3C0` (KL15=1, DLC 4), `0x503` (E2E, `HV_Bordnetz_aktiv=0`), `0x040` (E2E, crash-free), `0x191`, `0x1A1`.
   - **`OBC2`:** Sends NM `0x1B000044`, `0x3C0`, `0x503` (E2E), `0x040` (E2E), `0x12DD5493` `LAD_05` (E2E, `LAD_Freigabe_LAD2 = 0`), `0x12DD5492` `LAD_04` (`0 A`).
2. **Verify TX telemetry before touching HV:**
   - **`OBC1`:** `0x564` (`LAD_01`) transmitting at 1 Hz: `LAD_IstModus = 0 (Standby)`, `LAD_IstSpannung_HV ≈ 0 V`, `LAD_AC_Istspannung = 0 V`, `LAD_Temperatur` = ambient (°C).
   - **`OBC2`:** `0x12DD5490` (`LAD2_01`) at 10 Hz: `LAD2_IstModus = 0 (Standby)`, `LAD2_Fehlerstatus = 0 (kein_Fehler)`, `LAD2_Temperatur` = ambient; `0x1A555440` (`LAD2_KomponentenFehler_01`) all zero.
   - If `Fehlerstatus != 0` or `0x1A555440` has non-zero bits, read DTCs (`UDS 0x19 02 FF`) before proceeding.

### Step 4 — HVDC + AC Power Sequencing (**Exact Order!**)
1. **Apply HVDC FIRST:** Close HVDC contactors / enable HVDC battery/sink (e.g. **350–400 V DC**).
   - Confirm **`LAD_IstSpannung_HV`** (`0x564`) or **`LAD2_IstSpannung_HV`** (`0x12DD5490`) reads the real HVDC bus voltage (±3 V).
   - Confirm `LAD_Status_Spgfreiheit` / `LAD2_Status_Spgfreiheit` transitions to `2` (HV present).
   - On `OBC1`, set `0x191` `BMS_IstSpannung` to match the live HVDC voltage and `0x503` `HV_Bordnetz_aktiv = 1`, `HVK_Gesamtst_Spgfreiheit = 2`.
2. **Apply AC Mains SECOND:** Energize AC input (single-phase 230 V on L1-N, or 3-phase 230/400 V on L1/L2/L3-N).
   - Confirm **`LAD_AC_Istspannung`** (`0x564`) or **`LAD2_AC_Istspannung_L1..3`** (`0x12DD5494`) reads **~230 V AC** (within `80–270 V AC` `[C]`).
   - On `OBC1`, enable CP 1 kHz PWM (e.g. 25% duty = 15 A) and confirm plug detected on `0x565` / `0x53C`.

### Step 5 — Charge Enable & Low-Current Smoke Test
1. Set conservative limits first:
   - **Max HVDC voltage:** `pack_voltage + 10 V` (e.g. `400 V`, strictly within pack safe limits).
   - **AC input limit:** `6.0 A` (or `10.0 A`).
   - **HVDC target current:** **`1.0 – 2.0 A`** total (`0.5 A` per path on `OBC2` `LAD_04` `0x12DD5492`, or `2 A` on `OBC1` `0x1A1` `BMS_MaxDyn_LadeStrom_02`).
2. Assert charge enable:
   - **`OBC1`:** `0x503` `HVK_HVLM_Sollmodus = 1` (with CP PWM active).
   - **`OBC2`:** `0x12DD5493` `LAD_Freigabe_LAD2 = 1`.
3. Watch mode transition:
   - **`0 (Standby) → 4 (PreCharge_aktiv) → 1 (AC_Netzladung)`** `[C]`/`[X]`.
4. Verify actual HVDC current (`0x564` `LAD_IstStrom_HV` or `0x12DD5494` `LAD2_IstStrom_HV_Pfad1..3`) matches your `1–2 A` command and power-stage temperature stays stable. Only ramp higher once coolant circulation is running!

### Step 6 — Live Telemetry & Quick Fault Diagnosis

| Symptom | Most Likely Cause | Fix |
|---|---|---|
| No CAN TX after 12 V applied | Missing CAN wakeup or wrong termination/bitrate | Send `0x1B000044` + `0x3C0` at 500 kbps; verify 60 Ω bus resistance & `KL30 >= 9.5 V`. |
| `OBC2` ignores `LAD_05` (`0x12DD5493`) | Bad E2E CRC-8-H2F or frozen `BZ` counter | Verify CRC poly `0x2F`, init `0xFF`, xor `0xFF`, DataID `74 7E 45 E8...`, incrementing `BZ`. |
| Stays in `Mode = 0 (Standby)` with AC present | `BMS_IstSpannung = 0` (`OBC1`), `HV_Bordnetz_aktiv = 0` (`0x503`), or `LAD_Freigabe_LAD2 = 0` (`OBC2`) | Verify HVDC bus is energized, `0x503` E2E valid with `HV_Bordnetz_aktiv=1`, and `0x191` matches HVDC. |
| Trips `Mode = 5 (Fehler)` immediately on enable | Open HVIL loop, crash bit/timeout on `0x040`, or open HVDC output (OV `+5 V`) | Check `UDS 0x19 02 FF` & `0x1A555440`; close HVIL (or code `Byte 4 Bit 6 = 0`); ensure HVDC sink is connected. |
| Current clamped to `12 A` per phase | HVDC bus `< 291.1 V` (`0x000D8E2E`) `[C]` | Normal firmware protection below 291.1 V DC. |

### Step 7 — Clean Shutdown Sequence
1. Ramp DC current target to **`0.0 A`** (`LAD_04` = `0, 0, 0` on `OBC2`; `BMS_MaxDyn_LadeStrom_02 = 0` on `OBC1`).
2. De-assert charge enable (`LAD_Freigabe_LAD2 = 0` on `OBC2`; `HVK_HVLM_Sollmodus = 0` / stop CP PWM on `OBC1`).
3. Confirm **`IstModus = 0 (Standby)`** and **`0.0 A`** HVDC current in telemetry for ≥ 2 seconds.
4. **Remove AC mains** first; confirm `AC_Istspannung = 0 V`.
5. **Open HVDC contactors / turn off HVDC PSU**; wait for HVDC bus to discharge (`< 60 V`, `Status_Spgfreiheit = 1`).
6. Stop CAN keep-alive frames (`0x3C0` `ZAS_Kl_15 = 0`, stop NM), wait ~5–10 s for ECU sleep, then switch off **12 V KL30**.
