# MQB OBC `5QE915681` (SW `0721`) — Limits, Sensors & Multi-Core Architecture

Evidence labels: **[C]** confirmed from firmware bytes/code · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community

---

## 1. Proven Ratings, Thresholds & Scaling

| Item | Value | Evidence |
|---|---|---|
| Topology | Two-phase AC input (`EV_OBCTwoPhaseDT2AU736_002`) | `[C]` ODX |
| Power class | ~7.2 kW (5QE915681BP in Seat Mii; BQ Cayenne; 682AK Golf PHEV) | `[X]` community |
| CAN Baud Rate (Bus 1 & Bus 0) | **500.0 kbit/s**, 16 TQ, **81.25% sample point**, SJW = 3 TQ (`CTRL1 = 0x01BA0003`, PRESDIV=1, PROPSEG=4, PSEG1=8, PSEG2=3, CLKSRC=0 @ 16 MHz XOSC) | `[C]` `FUN_00059610`, `0x1B6214` |
| `LAD_01` AC Voltage (`15|9`) | **1 V/LSB** (internal 0.1 V / 10 rounded), `0x1FE`=init, `0x1FF`=error | `[C]` `FUN_0007fd84` |
| `LAD_01` HVDC Voltage (`24|10`) | **1 V/LSB** (internal 0.1 V / 10 rounded), `0x3FE`=init, `0x3FF`=error | `[C]` `FUN_0007fd84` |
| `LAD_01` HVDC Current (`34|10`) | **0.2 A/LSB, offset −102.0 A** (`raw = I / 20 + 510`), `0x3FE`=init, `0x3FF`=error | `[C]` `FUN_0007fd84` |
| `LAD_01` HV-Safe / Voltage-Free (`44|2`) | `1` (voltage-free) when **HVDC < 20 V AND AC < 25 V**; `2` (live) when **>= 26 V** (hysteresis 20–25 V); `0`=init, `3`=error | `[C]` `FUN_0007fd84` |
| `LAD_01` Charger Temp (`48|8`) | **1 °C/LSB, offset −40 °C**, `0xFE`=init/invalid | `[C]` `FUN_0007fd84` |
| `LAD_01` Power Loss (`56|8`) | **20 W/LSB** (`internal_W / 20`, range 0–5,100 W) | `[C]` `FUN_0007fd84` |
| `LAD_02` Cooling Demand (`38|2`) | `0`=off (<10 °C or standby), `1`=low (**10–29 °C**), `2`=med (**30–59 °C**), `3`=high (**>= 60 °C**) | `[C]` `FUN_0007fd84` |
| `LAD_02` Cable (PP) Limit (`32|3`) | 3-bit enum: `0`=13 A, `1`=20 A, `2`=32 A, `3`=63 A, `6`=init, `7`=fail | `[C]` layout, `[X]` enum |
| `LAD_03` (`0x565`) Max AC Current (`24|7`) | 7-bit event-triggered signal (`FUN_000d8620`), 0.5 A/LSB (0–63.5 A) | `[C]` layout, `[X]` scaling |
| `BMS_10` (`0x509`) SoC (`30|8`) | **0.5 %/LSB**, valid `0..200` (0–100%), `0xFE`=init, `0xFF`=error (DEM `0xFD`/`0xFE`) | `[C]` `FUN_0007ea24`, `FUN_000867cc` |
| Safety HVDC Fallback Voltage | **400 V** (`local_80 = 400` if HVDC voltage invalid > 90 ms) | `[C]` `FUN_001acb90`, `FUN_0009290c` |
| DSP/Stage Max Temp Sanity Check | Raw `< 0xB2` (**< 138 °C** at offset −40 °C) in `FUN_0008f380` | `[C]` `FUN_0008f380` |
| Safety Rail / Measurement Window | `local_7e` in `4460..4886` (`0x116C..0x1316`, likely 5 V reference rail in mV `[I]`); `local_82` <= `14900` (`0x3A34`) & `local_84` <= `1200` (`0x4B0`) | `[C]` constants in `FUN_001acb90` |
| Bidirectional / V2L | **None found** in TX/RX tables or charger state machine | `[C]` `FUN_00076fbc` |
| Integrated LV DC-DC | **Not integrated in `FD_01`** — receives `DCDC_01` (`0x2AE`, 500 ms timeout) and `DCDC_03` (`0x5CD`) as RX inputs from an external/separate DC-DC module | `[I]` RX-only in `FD_01` |

---

## 2. Sensors & Lookup Tables in `FD_01`

| Abs Address | Length | Range | Proven / Candidate Role |
|---|---|---|---|
| `0x1B8E04` | 186 × u16 | `1336 → 1808` | **`[C]` Dual PT1000 / PTC temperature sensor ADC channels** (`FUN_00079124` & `FUN_000792ac`, valid ADC window `0x538..0x710`, 186 steps consistent with −40..+145 °C @ 1 °C/step `[I]`) |
| `0x1B904E` | 98 × u16 | `0 → 1023` | **`[C]` Referenced by `FUN_00091378`** (10-bit ADC linearisation / pilot or actuator curve `[I]`) |
| `0x1B8CB0` | 170 × u16 | `2953 → 240` | Candidate falling NTC temperature curve `[H]` |
| `0x1BDAA4` / `0x1BDBA4` / `0x1BE26A` | 128–129 | `0..25736` / `0..16384` | Sine/cosine tables (PFC/PLL phase tracking) `[H]` |
| `0x1BE676`, `0x1BE6B4`, `0x1C100C`, `0x1C104C` | 30–32 | `500..2100`, `0..1247` | Candidate derating curves `[H]` |

---

## 3. All 5 Flash Blocks Identified (`[C]` Architectures)

1. **`FD_01FLASHDATA.bin` (1.83 MB):** NXP/Freescale **MPC56xx PowerPC e200 VLE** (`0x40000` load base) — main AUTOSAR communication, Simulink charge controller, and ASIL safety supervisor (`[C]`).
2. **`FD_02FLASHDATA.bin` (491 KB):** **ARM Cortex-M (Thumb)** — vector table at `+0x10` (`SP = 0x20002958`, `Reset = 0x00200031`), peripheral MMIO around `0x400FE000` / `0x400FB000` (`[C]`), auxiliary sub-controller (`[I]`).
3. **`FD_03FLASHDATA.bin` (508 KB):** **TI C2000 (TMS320F28xxx) DSP**, stored in big-endian 16-bit word order (`44x EALLOW 0x7622`, `45x EDIS 0x761A`, `63x LRETR 0x0006`, `5x IRET 0x7602`) (`[C]`) — digital power-stage controller #1 (`[I]`).
4. **`FD_04FLASHDATA.bin` (115 KB):** **TI C2000 (TMS320F28xxx) DSP**, big-endian 16-bit word order (`38x EALLOW`, `38x EDIS`, `114x LRETR`, PIE ISR vector table at `0x14000` pointing into TMS320F2803x/F2806x flash `0x003EE7C1`) (`[C]`) — digital power-stage controller #2 (`[I]`).
5. **`FD_05FLASHDATA.bin` (12 KB):** **Microchip Enhanced Mid-Range PIC16F1xxx** (14-bit words: `0x3188 MOVLP 0x08`, `0x281A GOTO 0x01A`, `0x3Fxx RETLW` table encoding SW `0721`) (`[C]`) — low-power supervisory / standby MCU (`[I]`).

---

## 4. Still Unknown (`[U]`) — Best Confirmed on Live Bench
- Exact HV output V_min / V_max hard cutoffs inside the two C2000 DSP images (`FD_03`/`FD_04`).
- Exact CP/PP ADC voltage/resistance thresholds and plug-lock actuator mV/mA limits.
- Exact coolant derating start °C inside the C2000 DSPs (note: CAN cooling demand starts at 10 / 30 / 60 °C `[C]`).

## Pass 5 Additions (29 Dec 2026) — UDS `DID 0x0600` Coding & Secondary Core `FD_02` `[C]`
- **UDS DIDs & Coding (`0x17A0E0`, 227 DIDs; `0x1B99F0`, 87 writable DIDs):** **`DID 0x0600`** is a **6-byte coding value** (`0x400130E4..0x400130E9`), writable via `0x2E 06 00` in Extended Session (`0x03`) without `0x27` SecurityAccess (`wrSec = 0x03`) after writing `0xF198`/`0xF199`; `Byte 2` directly feeds wake-up chain `FUN_00097170`; see `MQB_5QE915681_CODE_OUT_AND_BENCH_BRINGUP.md` **[C]**.
- **`FD_02` (ARM Cortex-M0, 491 KB):** Vector table at `+0x10` gives SP `0x20002958`, Reset `0x00200031` -> load base `0x00200000` **[C]**.
