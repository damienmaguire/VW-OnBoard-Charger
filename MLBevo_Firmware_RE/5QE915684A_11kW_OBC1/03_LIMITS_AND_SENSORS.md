# 03 — Electrical Limits, Sensors & Fault Architecture

**Target:** VW / Audi MLBevo 11 kW OBC (`5QE915684A`, SW `1031`, `OBC1`)
**Evidence Tags:** `[C]` Confirmed from binary/disassembly, or confirmed in both firmware and reference files | `[I]` Inferred | `[U]` Unverified | `[X]` KMatrix/VCDS/sketch | `[O]` Observed in the e-tron charger log

---

## 1. Power-Stage & Hardware Architecture `[C]`

The MLBevo 11 kW OBC combines three processors in one housing (all verified from the 5 decompressed ODX segments):
1. **Main Supervisor & Comms MCU — Renesas RH850/F1K** (`FD_00FLASHDATA.dec.bin`, 1.998 MB @ `0x00018000..0x001FFDFF`, `DH850T01xxxxxxV200`): runs AUTOSAR OS, CAN (`RSCAN0` Ch 0 MLBevo PT/Hybrid + Ch 4 GB/T 27930 / CHAdeMO), LIN (5 TX PDUs for port LEDs/flaps), UDS/OBD, AC/CCS charging manager, and the IPv6/V2GTP/EXI stack for DIN 70121 & ISO 15118.
2. **Power-Stage DSPs — TI C2000** (`FD_02` + `FD_03` + `FD_01`):
   - **3-Phase DC-DC DSP:** `DcDc3p_20191031_0826` (98,304 B, `FD_02`, also 2-phase variant `DcDc2p_20191031_0826` in `FD_01`).
   - **Interleaved PFC DSP:** `PfcIl2_20191031_0825` (32,768 B, `FD_03`).
   - Communicates with the RH850 over internal SPI/IPC buffers (`0xFEBC8DFC` DC current, `0xFEBC8E80` AC voltages, getters `0x16C8F4`, `0x16D16E`, `0x16E086`, `0x16E18E`).
3. **CCS PLC Modem — Qualcomm QCA7000 / QCA7005** (embedded MAC firmware `QCA7000 MAC SW v1.1.0 Rev:02 FINAL` + `qPorsche Kostal PIB` inside `FD_00` @ `0x073045` & `0x075395`): handles HomePlug GreenPHY SLAC on the Control Pilot (CP) line for CCS DC fast charging.

---

## 2. Electrical & Thermal Limits `[C]` / `[I]`

| Parameter | Verified Range / Limit | Evidence & Firmware Location |
| --- | --- | --- |
| **12 V Supply (KL30) DTC Window** | **9.0 V – 17.0 V** (`9000..17000 mV`) | `[C]` `0x000B5C56`: checks `8999 < _DAT_ram_febcefec` and `_DAT_ram_febcefec < 17001` (`0x4269`); outside this window, 50-tick DTC holdoff activates. |
| **HVDC Output Voltage Measurement (`0x564`)** | **0 – 1021 V** (`1 V/LSB`, internal `0.1 V`), `0x3FE`=Init, `0x3FF`=Error | `[C]` `0x000ED226` (`0x0EA4DC` / 10, max `0x3FD` = 1021). |
| **`0x191` `BMS_IstSpannung` (actual battery voltage, not a charger target) `[X]`** | **0 – 1023.5 V** (`0.25 V/LSB`, 12-bit), `0xFFF`=Error | `[C]` `0x000EECB6`: `(raw * 25) / 100`, `0xFFF` triggers fault `DAT_ram_febd04d4 = 0x0E`. |
| **HVDC Operating Envelope (400 V MLBevo Pack)** | **~220 – 470 V DC** (nominal 400 V class, 11 kW max ≈ 28–32 A DC) | `[I]` Standard 400 V MLBevo (e-tron / Q7 / A6 / A7 / Q5 / Cayenne / Panamera) hardware envelope; exact C2000 DSP OV/UV trip thresholds reside in `FD_02`/`FD_03` `[U]`. |
| **HVDC Output Current Measurement (`0x564`)** | Packed as `(sum_3phase >> 1) + 510`, `0x3FE`=Init, `0x3FF`=Error `[C]`. Physical decode **`0.2 A/LSB`, offset `-102`** `[X]` | `[C]` `0x000ED260` & `0x000EFD86`. KMatrix `LAD_IstStrom_HV` and `Charger_Workedits.ino` both use `raw * 0.2 - 102` `[X]`. Log raw `510` decodes to 0.0 A `[O]`. This resolves the earlier `0.1` vs `0.2 A/LSB` question for the transmitted signal. |
| **AC Grid Voltage Measurement (`0x564` L1, `0x12DD5493` L1/L2/L3)** | **0 – 509 V AC** (`1 V/LSB`, internal `0.1 V`), `< 10 V` clamped to `0`, `0x1FF`=Error | `[C]` `0x000ED1BE` (`0x0EFAD0(0)` / 10, `< 100 -> 0`, `> 5090 -> 0x1FF`). |
| **AC Phase Configuration** | **1-phase, 2-phase, or 3-phase** (`PhaseCnt_LUT = [0, 1, 2, 3, 3]`) | `[C]` `0x000F35DE` reading `0x02006F[1..4]` via `0x0B7830`. Supports 1P 3.6/7.2 kW, 2P 7.2 kW, and 3P 11 kW (3 × 16 A @ 230 V). |
| **AC Max Input Current Coding (`DID 0x0600` Byte 2, bits 7:5)** | **6 A, 10 A, 13 A, 16 A, 32 A, 63 A** (`LUT = [6, 10, 13, 16, 32, 63]`) | `[C]` `0x0017CC9C` reading `Option[0x0E]` via LUT `0x0009237F`. |
| **Temperature Sensors (12 channels)** | **-40 °C to +213 °C** (`1 °C/LSB`, offset `-40 °C`), `0xFF`=Error (`0x7FFF` raw) | `[C]` `0x000F8746(0..11)` reads 12 signed 16-bit channels from `0xFEBC7B08`; `0x000ED2BA` transmits Ch 1 + `40` (`0x28`) on `0x564` Byte 6. |
| **Coolant / Thermal Derating** | Liquid-cooled power stage; exact derating curve in C2000 DSP / Simulink cal | `[I]` / `[U]` Bench-verify coolant pump flow; never run >1 kW without coolant circulation. |

---

## 3. Hardware Sensors & Actuators Managed by the OBC `[C]`

1. **Control Pilot (CP) & Proximity Pilot (PP):** Read directly by RH850 ADC/timer hardware for IEC 61851 PWM duty-cycle (AC EVSE max current) and PP cable-rating resistor; CP line also carries **QCA7000 HomePlug GreenPHY PLC** for CCS DC charging.
2. **`0x564` bits 44..45:** previously described as HVIL. KMatrix names this **`LAD_Status_Spgfreiheit`** (HV voltage-free status) `[X]`. Firmware reports a 2-bit value `[C]`; the HVIL interpretation is not confirmed. Packed via `0x000ED294` → `0x000D77F6` (LUT `0x01FEE7 = [0, 1, 2]`, `3`=Error).
3. **Charge-Port Flap / Door Actuator (2 ports supported):**
   - Controlled by `DID 0x0600` `Option[0x2F]` (**Byte 6, Bit 2**) in `0x000F71CC` `[C]`:
     - `1` = **LIN bus actuator** (`0x000F52E4(port, 0% / 100% / 0x7E)`)
     - `0` = **Direct H-bridge GPIO motor** (`0x109604`/`0x1096A2` Port 0, `0x109740`/`0x1097DE` Port 1).
4. **Charge-Port Plug-Lock Actuator & Port Temperature Sensors:**
   - Port 1 & Port 2 sensor/actuator fault reporting is gated by `Option[0x19]` (**Byte 3, Bit 1**) and `Option[0x1A]` (**Byte 3, Bit 0**) in `0x000F4B9C` `[C]`. Setting an unused port's bit to `0` suppresses its DTCs!
5. **LIN Charge-Port LEDs & Buttons:**
   - 5 LIN TX PDUs (`ComTx[36..40]`, `LinIf_Transmit` @ `0x0B1016`, period `400t`).
   - LED/port schedule selected by `Option[0x0D]` (**Byte 1, Bits 1:0**) + `Option[0x0A]` (**Byte 1, Bit 4**) + `Option[0x0B]` (**Byte 1, Bit 3**) in `0x000F7C66` `[C]`.
