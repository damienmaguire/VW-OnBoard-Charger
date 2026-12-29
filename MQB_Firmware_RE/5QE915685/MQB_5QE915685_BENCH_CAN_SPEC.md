# VW MQB `5QE915685` (SW `4635`, Kostal RH850) – Bench CAN Specification

Tags: **[C]** confirmed in raw firmware bytes/disassembly, **[I]** inferred from confirmed structures, **[H]** hypothesis, **[U]** undetermined.

## 1. Platform & Memory Map [C]
* **MCU:** Renesas RH850 (V850E3v5, little-endian); erase routine contains `SH850T01xxxxxxV211`. Ghidra language: `V850:LE:32:v850e3v5`.
* **Application image:** File offset `0x0` = address `0x00020000` (code + ROM data `0x20000–0x160000`, ID block `0x1E7F00` containing `EV_OBCSinglPhaseKLOMQB16P`). Reset vector `jr` at `0x20000` -> `0xDADCA`.
* **RAM:** `0xFEBD0000–0xFEBFFFFF`. **Peripherals:** `0xFF000000+`, **RS-CAN:** `0xFFD00000`.

## 2. CAN Controller & Bus Topology [C]
* **RS-CAN, 2 channels, classic CAN only (DLC <= 8).** Channel 0 carries all functional, NM, BAP, and UDS traffic; Channel 1 carries only two debug frames (`0x1BFE2601`, `0x1BFE2201`).
* **Bit timing (`0x3BA44` / `0x3BA48`):** `0x022B0004` on both channels -> BRP=4, TSEG1=11, TSEG2=2, SJW=2, 16 Tq, sample point 81.25% [C] -> **500 kbit/s** assuming 40 MHz CAN clock [I].
* **Key driver/COM tables:** Init `0xB26EE`, `Can_Write` `0xB3C8C`, RX filter rules `0x3AF38` (52 x 12 B), TX PDU table `0x3B24C` (141 x 12 B), `Com_MainFunctionRx` `0xB97EC`, `Com_MainFunctionTx` `0xBAB40`, `Com_ReceiveSignal` `0xBB062`, `Com_ReceiveSignalGroup` `0xBB14A`, `Com_SendSignal` `0xBB4EC`, `Com_SendSignalGroup` `0xBB8EA`.

## 3. Complete E2E Protection Specification (17 / 17 DataID Tables Mapped) [C]
* **Algorithm:** AUTOSAR E2E Profile 2 using **CRC-8H2F** (polynomial `0x2F`, init `0xFF`, xor-out `0xFF`, check value `0xDF` for `"123456789"`). Firmware lookup table at `0x39A40`, function `0xBC72E`, core `0xD94B6`, `E2E_P02Protect` `0xD95E6` (3 TX callers), `E2E_P02Check` `0xD965C` (14 RX callers).
* **Frame layout:** Byte 0 = CRC-8H2F, Byte 1 low nibble (bits 8–11) = 4-bit alive counter (`BZ`, 0..15). CRC is computed over `data[1..DLC-1]` followed by `DataID[counter]`.
* **Config structs (`0x3FA68 + 0x18*k`, k = 0..16, 24 bytes each):** `u16 length_bits` (64 for all except 32 for `0x3C0`) + `u8 DataID[16]` + `0e 08 00 00 00 00`.

| Dir | CAN ID | DLC | Group / PDU | Config Addr | Wrapper Fn | DataID[0..15] (hex) |
|---|---|---|---|---|---|---|
| **TX** | `0x566` | 8 | txGrp#0 / m=0x77 | `0x3FB28` | `0xC061C` | `13 e5 07 dd 94 9b 93 33 70 1a 9a b5 ea 04 7e d4` |
| **TX** | `0x564` | 8 | txGrp#1 / m=0x7d | `0x3FBD0` | `0xC21E8` | `24 24 24 24 24 24 24 24 24 24 24 24 24 24 24 24` |
| **TX** | `0x67E` | 8 | txGrp#2 / m=0x7e | `0x3FBE8` | `0xC2260` | `25 25 25 25 25 25 25 25 25 25 25 25 25 25 25 25` |
| **RX** | `0x040` | 8 | rxGrp#0 / pdu#0 | `0x3FB40` | `0xC0CC4` | `40 40 40 40 40 40 40 40 40 40 40 40 40 40 40 40` |
| **RX** | `0x5A2` | 8 | rxGrp#1 / pdu#3 | `0x3FB58` | `0xC0D8E` | `eb 4c 44 af 21 8d 01 58 fa 93 db 89 15 10 4a 61` |
| **RX** | `0x16A954A6` ext | 8 | rxGrp#2 / pdu#4 | `0x3FB70` | `0xC0E58` | `79 b9 67 ad d5 f7 70 aa 44 61 5a dc 26 b4 d2 c3` |
| **RX** | `0x0CF` | 8 | rxGrp#3 / pdu#5 | `0x3FB88` | `0xC0F22` | `ee 80 6e 4e 29 c6 92 c0 65 aa 3a a1 8f cd e6 90` |
| **RX** | `0x578` | 8 | rxGrp#4 / pdu#11 | `0x3FA68` | `0xBFFE6` | `48 48 48 48 48 48 48 48 48 48 48 48 48 48 48 48` |
| **RX** | `0x2AE` | 8 | rxGrp#5 / pdu#12 | `0x3FA80` | `0xC00B0` | `83 50 bf 5d 67 68 2f 4b 32 4e 1a ba c4 39 f5 db` |
| **RX** | `0x0FD` | 8 | rxGrp#6 / pdu#15 | `0x3FA98` | `0xC017A` | `b4 ef f8 49 1e e5 c2 c0 97 19 3c c9 f1 98 d6 61` |
| **RX** | `0x503` | 8 | rxGrp#7 / pdu#20 | `0x3FBA0` | `0xC0FEC` | `ed d6 96 63 a5 12 d5 9a 1e 0d 24 cd 8c a6 2f 41` |
| **RX** | `0x3C0` | **4** | rxGrp#8 / pdu#21 | `0x3FBB8` | `0xC10B6` | `c3 c3 c3 c3 c3 c3 c3 c3 c3 c3 c3 c3 c3 c3 c3 c3` (32-bit) |
| **RX** | `0x0A8` | 8 | rxGrp#9 / pdu#28 | `0x3FAB0` | `0xC0244` | `52 8c 50 ee 4f a6 cc cf 7d 2f 98 6b 27 41 9f 93` |
| **RX** | `0x3BE` | 8 | rxGrp#10 / pdu#29 | `0x3FAC8` | `0xC030E` | `1f 28 c6 85 e6 f8 b0 19 5b 64 35 21 e4 f7 9c 24` |
| **RX** | `0x641` | 8 | rxGrp#11 / pdu#31 | `0x3FAE0` | `0xC03D8` | `47 47 47 47 47 47 47 47 47 47 47 47 47 47 47 47` |
| **RX** | `0x187` | 8 | rxGrp#12 / pdu#32 | `0x3FAF8` | `0xC04A2` | `7f ed 17 c2 7c eb 44 21 01 fa db 15 4a 6b 23 05` |
| **RX** | `0x105` | 8 | rxGrp#13 / pdu#37 | `0x3FB10` | `0xC056C` | `de 0e a7 1d c3 83 bd 82 8c a2 0c 7b 4d 3c 58 79` |

## 4. Receive Frames (All 38 Functional IL RX PDUs + `CanMon` Timeouts) [C]
All 317 RX signals live in the AUTOSAR COM RX signal table at `0x3BC34` (16 B/record, Intel/LSB-first, `sb = byte*8 + bit`, 0 overlaps, 0 OOB) and are exported in `vw_mqb_5qe915685.dbc`.
`CanMon` timeout supervision table is at `0x339BC` (40 x 6 B), indexed 1-to-1 by `rxPdu#0..37` (verified via `0x55886` -> `mon#21` for `0x3C0`, `0x55c90` -> `mon#11` for `0x578`, `0x55da0` -> `mon#12` for `0x2AE`, `0x56380` -> `mon#28` for `0x0A8`) [C]. Tick base is **10 ms** [I from BAP 100-tick = 1 s stagger and standard 500/1000/2000/5000 ms timeouts].

| rxPdu | CAN ID | DLC | #sig | E2E | `CanMon` Timeout (ticks) | DEM / Rep / EnCond | Signal Geometry Summary (`sb:len`) |
|---|---|---|---|---|---|---|---|
| 0 | `0x040` | 8 | 31 | Yes | 201 (~2.0 s) | 313 / 1 / 1 | `0:8 8:4 12:4 16:1..56:8` (Airbag_01 [H]) |
| 1 | `0x12DD5471` ext | 8 | 1 | No | 501 (~5.0 s) | 0 / 255 / 3 | `9:2` |
| 2 | `0x365` | 8 | 1 | No | 201 (~2.0 s) | 242 / 1 / 0 | `0:8` |
| 3 | `0x5A2` | 8 | 13 | Yes | 201 (~2.0 s) | 313 / 1 / 0 | `0:8 8:4 12:1 13:1 14:2 16:1 17:3 20:3 23:11 34:1 ...` |
| 4 | `0x16A954A6` ext | 8 | 9 | Yes | 101 (~1.0 s) | 313 / 1 / 0 | `0:8 8:4 12:5 17:4 21:3 24:8 32:8 40:12 52:12` |
| 5 | `0x0CF` | 8 | 14 | Yes | 51 (~0.5 s) | 313 / 1 / 0 | `0:8 8:4 12:1 13:2 15:1 16:3 19:2 ...` |
| 6 | `0x12DD54D0` ext | 8 | 4 | No | 51 (~0.5 s) | 292 / 1 / 0 | `12:13 25:13 38:13 51:13` (4 x 13-bit numeric) |
| 7 | `0x12DD54D1` ext | 8 | 2 | No | 51 (~0.5 s) | 293 / 1 / 0 | `17:11 48:16` |
| 8 | `0x1A555550` ext | 8 | 2 | No | 201 (~2.0 s) | 294 / 1 / 0 | `40:13 53:11` |
| 9 | `0x1A555551` ext | 8 | 2 | No | 251 (~2.5 s) | 0 / 255 / 0 | `15:3 40:8` |
| 10 | `0x1A5555B0` ext | 8 | 2 | No | 501 (~5.0 s) | 295 / 1 / 0 | `20:10 30:10` |
| 11 | `0x578` | 8 | 7 | Yes | 51 (~0.5 s) | 0 / 255 / 0 | `0:8 8:4 12:2 14:10 24:9 33:19 52:12` |
| 12 | `0x2AE` | 8 | 8 | Yes | 51 (~0.5 s) | 303 / 1 / 10 | `0:8 8:4 12:12 24:10 34:10 44:2 46:10 56:8` |
| 13 | `0x6B2` | 8 | 8 | No | 501 (~5.0 s) | 13 / 1 / 0 | `0:8 8:20 28:7 35:4 39:5 44:5 49:6 55:6` (Diagnose_01 [H]) |
| 14 | `0x5F0` | 8 | 3 | No | 201 (~2.0 s) | 0 / 255 / 3 | `0:8 8:7 16:7` |
| 15 | `0x0FD` | 8 | 27 | Yes | 501 (~5.0 s) | 9 / 1 / 3 | `0:8 8:4 12:10 ...` (ESP_21 [H]) |
| 16 | `0x643` | 8 | 1 | No | 201 (~2.0 s) | 8 / 1 / 2 | `6:1` |
| 17 | `0x3DB` | 8 | 1 | No | 101 (~1.0 s) | 0 / 255 / 3 | `42:2` |
| 18 | `0x3DD` | 8 | 1 | No | 101 (~1.0 s) | 0 / 255 / 3 | `15:1` |
| 19 | `0x569` | 8 | 1 | No | 501 (~5.0 s) | 0 / 255 / 0 | `42:1` |
| 20 | `0x503` | 8 | 22 | Yes | 51 (~0.5 s) | 313 / 1 / 1 | `0:8 8:4 12:1 13:2 15:1 16:8 ...` |
| 21 | `0x3C0` | **4** | 19 | Yes | 201 (~2.0 s) | 313 / 1 / 3 | `0:8 8:4 12:4 16:1..31:1` (**KL15/KL50/Klemmen_Status_01** [C role, H name]) |
| 22 | `0x16A95493` ext | 8 | 3 | No | 501 (~5.0 s) | 0 / 255 / 3 | `26:1 28:2 36:1` |
| 23 | `0x5E7` | 8 | 2 | No | 501 (~5.0 s) | 245 / 1 / 3 | `0:8 8:8` |
| 24 | `0x5EA` | 8 | 5 | No | 501 (~5.0 s) | 296 / 1 / 3 | `24:3 27:3 30:3 34:6 60:4` |
| 25 | `0x1A55552B` ext | 8 | 1 | No | 501 (~5.0 s) | 0 / 255 / 3 | `58:6` |
| 26 | `0x5E1` | 8 | 2 | No | 501 (~5.0 s) | 0 / 255 / 3 | `0:8 44:4` |
| 27 | `0x6B7` | 8 | 1 | No | 501 (~5.0 s) | 0 / 255 / 3 | `56:8` |
| 28 | `0x0A8` | 8 | 8 | Yes | 51 (~0.5 s) | 172 / 1 / 1 | `0:8 8:4 12:9 21:9 30:10 40:7 47:1 48:16` |
| 29 | `0x3BE` | 8 | 41 | Yes | 201 (~2.0 s) | 7 / 1 / 1 | `0:8 8:4 12:2 14:1 ...` |
| 30 | `0x556` | 8 | 4 | No | 501 (~5.0 s) | 247 / 1 / 1 | `12:2 14:2 16:8 24:9` |
| 31 | `0x641` | 8 | 17 | Yes | 501 (~5.0 s) | 283 / 1 / 1 | `0:8 8:4 12:2 14:2 16:8 24:6 ...` |
| 32 | `0x187` | 8 | 16 | Yes | 201 (~2.0 s) | 248 / 1 / 1 | `0:8 8:4 12:3 15:1 16:3 ...` |
| 33 | `0x131` | 8 | 1 | No | 51 (~0.5 s) | 285 / 1 / 1 | `24:8` |
| 34 | `0x391` | 8 | 5 | No | 201 (~2.0 s) | 249 / 1 / 1 | `57:1 58:1 60:1 61:1 63:1` |
| 35 | `0x521` | 8 | 1 | No | 501 (~5.0 s) | 0 / 255 / 0 | `37:3` |
| 36 | `0x585` | 8 | 13 | No | 501 (~5.0 s) | 0 / 255 / 0 | `8:1..24:x` |
| 37 | `0x105` | 8 | 18 | Yes | 501 (~5.0 s) | 286 / 1 / 4 | `0:8 8:4 12:2 14:1 15:1 16:4 20:1 21:11 ...` |

Non-IL RX IDs [C]: NM `0x1B000000` mask `0xFB0003FF`; UDS `0x744` (phys), `0x7DF` (func), `0x700`, `0x703`, ext `0x17FC0244`, `0x17FD0200`; BAP ext `0x1733FF20`, `0x17332502`, `0x17332501`, `0x17332500`, `0x17331110`; debug ext `0x1BFE2600`, `0x1BFE2200`.

## 5. Transmit Frames, Cycle Times & Confirmed Signal Scaling [C]
All 182 functional TX signals (`0x3E724`) are Intel/LSB-first. Cycle times are decoded from `0x3D954` -> `0x3BBE0` (TxModeFalse) / `0x3BBEC` (TxModeTrue), plus application schedulers `0x77282` (`0x564`, `0x67E`) and `0xCE700` (`0x566`) [C].

| CAN ID | m | DLC | #sig | Cycle (ticks @ ~10 ms [I]) | E2E | Default Payload (hex) |
|---|---|---|---|---|---|---|
| `0x566` | 0x77 | 8 | 14 | 10 ticks (~100 ms, via `0xCE700`) | Yes | `0000fccbf8ef3f00` |
| `0x565` | 0x78 | 8 | 13 | 50 ticks (~500 ms) + event | No | `fee0007e0a0880ff` |
| `0x594` | 0x79 | 8 | 21 | 50 ticks (~500 ms) + event | No | `00e01f837f00001e` |
| `0x12DD5472` ext | 0x7a | 8 | 9 | 50 ticks (~500 ms) + event | No | `000000000000f8fd` |
| `0x12DD54C1` ext | 0x7b | 8 | 2 | 10 ticks (~100 ms) | No | `0000000000f8f7ff` |
| `0x17F00044` ext | 0x7c | 8 | 8 | 50 ticks (~500 ms) | No | `2000000000000000` |
| `0x564` | 0x7d | 8 | 10 | 10 ticks (~100 ms, via `0x77282`) | Yes | `0070fffefb0ffefe` |
| `0x67E` | 0x7e | 8 | 17 | 100 ticks (~1000 ms, via `0x77282`) | Yes | `0000fe0306000038` |
| `0x38B` | 0x7f | 8 | 6 | 10 ticks (~100 ms) | No | `fe01febcf2caab7f` |
| `0x1733FF30` ext | 0x80 | 8 | 6 | 400 ticks (~4 s, offset 1) BAP | No | `0030303030000000` |
| `0x17332510` ext | 0x81 | 8 | 6 | 400 ticks (~4 s, offset 101) BAP | No | `0130303030000000` |
| `0x17331102` ext | 0x82 | 8 | 6 | 400 ticks (~4 s, offset 201) BAP | No | `0230303030000000` |
| `0x1A555457` ext | 0x85 | 8 | 19 | 50 ticks (~500 ms) | No | `aaaaaaaa0a000000` |
| `0x1A555491` ext | 0x86 | 8 | 32 | 50 ticks (~500 ms) | No | `aaaaaaaaaaaaaaaa` |
| `0x1A555490` ext | 0x87 | 8 (IL 6) | 13 | Event-only (period 0) | No | `0000000000000000` |
| `0x1B000044` ext | NM | 8 | – | NM node 0x44 | No | [U] |

### Verified TX Telemetry Signals [C]
* **`0x564` (Primary OBC Telemetry, 100 ms, builder `0x771EA` -> `0x4A5F2`):**
  * `0|8` (`OBC_564_CRC`): E2E CRC-8H2F, DataID `0x24x16` @ `0x3FBD0` [C].
  * `8|4` (`OBC_564_BZ`): 4-bit alive counter 0..15 [C].
  * `12|3` (`OBC_HV_Status_Enum`): `0x76A88` maps internal state -> `0, 1, 5, 7` (`7` = init/unavailable) [C].
  * `15|9` (`OBC_AC_Voltage_V`): `0x76EF2` / `0x69F48` reads AC DSP struct `DAT_ram_febd04ea / 10`, range `0..509 V` (**1 V/LSB**), `510` = init, `511` = error [C].
  * `24|10` (`OBC_HV_Voltage_V`): `0x76F7C` / `0x69FEC` reads HV DSP struct `DAT_ram_febd04d2 / 10`, range `0..1021 V` (**1 V/LSB**), `1022` = init, `1023` = error [C].
  * `34|10` (`OBC_HV_Current_Raw`): `0x77006` / `0x69FAE` computes `(s16 / 2) + 510` (raw `510` = 0, range `-510..+509`, `1022` = init, `1023` = error); physical A/LSB scaling is [I] (likely 0.1 A/LSB -> -51.0..+50.9 A) [C formula, I unit].
  * `48|8` (`OBC_Coolant_Temp_C`): `0x77100` / `0x80BA8` reads ISEM coolant water temperature `temp_C + 40`, **1 degC/LSB, offset -40 degC** (`-40..+213 degC`), `254` = init, `255` = error [C].
  * `56|8` (`OBC_Power_Loss_W`): `0x77180` / `0x6A0EE` computes `max(0, P_AC_in - P_DC_out) / 20`, **20 W/LSB** (`0..5060 W`), `254` = init, `255` = error [C].
* **`0x67E` (OBC Power & Status, 1000 ms, builder `0x76E42` -> `0x4A6A8`):**
  * `0|8` (`OBC_67E_CRC`): E2E CRC-8H2F, DataID `0x25x16` @ `0x3FBE8` [C].
  * `8|4` (`OBC_67E_BZ`): 4-bit alive counter [C].
  * `16|10` (`OBC_Power_25W`): `0x76D68` / `0x6A066` computes `u16 / 25`, **25 W/LSB** (`0..25,525 W`), `1022` = init, `1023` = error [C].
* **`0x38B` (AC Current & Limits, 100 ms):**
  * `16|8` (`OBC_AC_Current_Raw`): `0x77406` / `0x69F7E` reads AC DSP struct `DAT_ram_febd04e8`, valid `0..200` (`0xC8`), `254` = init, `255` = error [C] (consistent with **0.1 A/LSB -> 0..20.0 A** for a 16 A single-phase OBC [I]).

### Pass 4 Confirmed TX Producers (`Com_SendSignal = 0xBB4EC`) [C]
* **`0x565` (`m=0x78`, 500 ms + event):** All 7 payload signals (`0:8`, `12:4`, `24:7`, `32:2`, `34:2`, `36:2`, `53:1`) are written by `ChaMI_PostHvlm` (`0xCE3E4..0xCE6A4`) from `HVLM` output struct `param_3` [C].
* **`0x594` (`m=0x79`, 500 ms + event):** All 20 payload signals (`12:9`, `21:2`, `23:3`, `26:3`, `29:1`, `30:9`, `39:1`, `40:1`, `41:1`, `42:2`, `44:1`, `45:2`, `47:1`, `48:2`, `50:2`, `52:2`, `56:5`, `61:1`, `62:1`, `63:1`) are written by `ChaMI_PostHvlm` (`0xCE2DC..0xCE714`) [C].
* **`0x12DD5472` (`m=0x7A`, 500 ms + event):** 4 x 3-bit status/fault codes (`31:3`, `34:3`, `37:3`, `40:3`) written by `ChaMI_PostHvlm` (`0xCE730..0xCE784`) [C].
* **`0x12DD54C1` (`m=0x7B`, 100 ms):** `51|13` (`OBC_12DD54C1_HvlmOut_13b`, `sig#144`) written by `ChaMI_PostHvlm` (`0xCE3C8` -> `0x47F56`) from `HVLM` `param_3+0x8E` [C].
* **`0x17F00044` (`m=0x7C`, 500 ms):** All 6 active signals (`0:1`, `1:1`, `2:1`, `4:4`, `48:8`, `63:1`) written by `FUN_ram_000773B0` (`0x773DE..0x773FE`); `48|8` (`OBC_17F00044_WakeState_8b`) reads `DAT_ram_febd040a` from state machine `0x68BBC` [C].
* **`0x1A555457` (`m=0x85`, 500 ms) & `0x1A555491` (`m=0x86`, 500 ms):** 50 x 2-bit status/fault flags (`0=OK`, `1=active`, `2=error`) driven by `FUN_ram_0006ECF0` via the 50-entry function-pointer table at `0x352A8` (10 groups x 5 flags); 5 payload bytes written by `0x6EC52` [C].
* **`0x1A555490` (`m=0x87`, event-driven `per=0`):**
  * `8|1` (`OBC_KL15_Active_Status`): written by `0x68D3A` -> `0x481D2`; mirrors `0x3C0 ZAS_Kl_15` when not timed out (`0x55886 == 0`) [C].
  * `11|1` (`OBC_KL15_WakeHold_30s`): written by `0x68DB2` -> `0x4813C`; asserted `1` for `2999` ticks (~30 s) on `0x3C0 ZAS_Kl_15` rising edge [C].
  * `7|1` (`0x68D6C` <- `0x607F6`) and `9|1` (`0x68D1C` <- `0x52E72`) [C].

## 6. Exact Bench Bring-Up Requirements & `ChaMI`/`HVLM` RX Dataflow

### A. Hardware Inputs Required on the Bench
| Input | Confirmed Requirement / Operating Window | Code Evidence | Status |
|---|---|---|---|
| **KL30 (+12 V)** | **9.00–17.00 V** (`9,001..16,999 mV`) required to assert `CanMon` enable condition bit 0 | `0x5841A` (`Cl30Meas`) | [C] |
| **KL15 (Ignition)** | CAN-based via **`0x3C0` bit 17 (`ZAS_Kl_15`, `sb=17:1`) = 1**; requests `FULL_COMM` user 2 (`0x5399A(2)`) | `0x5447E` -> `0x76996` -> `0x64458` | [C] |
| **CAN Bus** | Classic CAN, **500 kbit/s** (bit-timing `0x022B0004` @ 40 MHz [I]), Channel 0 | `0xB26EE` | [C] / [I] |
| **AC Mains (L1/N/PE)** | Single-phase 230 V AC (DSP measures `0..509 V`, 1 V/LSB in `0x564`; AC current `0..200` in `0x38B`) | `0x69F48`, `0x69F7E` | [C] |
| **HVDC Bus (HV+/HV-)** | Traction battery / HV DC sink/supply (DSP measures `0..1021 V` in `0x564`; HV voltage setpoint `0..1021 V` in `0x6AC9C`) | `0x69FEC`, `0x6AC9C` | [C] |
| **Control Pilot (CP)** | State A `11.00–13.59 V`, State B `7.97–10.55 V`, State C `4.94–7.50 V` (wake callback `> 4,936 mV` @ `0x801FC`); 1 kHz PWM duty `0.1%/LSB` (`0x8991A`), freq `1 Hz/LSB` (`0x898BC`) | `0x8034C`, `0xD18EC`, `0x801FC` | [C] |
| **Proximity Pilot (PP)** | Valid cable-coding resistor / voltage on PP (`0x8954E`, mV); exact ohm-to-amp table inside `HVLM` | `0x8954E`, `0xCF4B2` | [C] / [U] |
| **HVIL** | Interlock loop closed; exact sense pin/threshold inside DSP/`HVLM` | — | [U] |
| **Plug Lock (`OSEM`)** | Actuator monitored by `OSEM` against ROM thresholds `olThresV = 200`, `csThresV = 20` (`@0x353B0`, units [U]); controlled via `0x8C8C0`/`0x8CE38` | `0x6FD0A`, `0xCFEE6` | [C] / [U] |
| **Coolant Temp (`ISEM`)** | Valid NTC reading (`0x80BA8`, not `0x7FFE`/`0x7FFF` fault, which forces current setpoint to `0` in `0x5FE20`) | `0x80BA8`, `0x5FE20`, `0x693CE` | [C] |

### B. `ChaMI` -> `HVLM` -> DSP Architecture & E2E Failure Impact [C]
* **Pre-HVLM (`FUN_ram_000598A0`):** Populates three global RAM structs — `0xFEBDE480` (QM CAN RX inputs, `0x434` B), `0xFEBDE8B4` (ASIL CAN RX inputs, `0x218` B), and `0xFEBDEACC` (HVLM state) — via `0xCCCCE`, `0xCE7AC`, `0xCF434` (hardware sensors: CP/PP/PWM), and `0xCD5E4`/`0xCD900` (CAN RX) [C].
* **HVLM Step (`FUN_ram_0005ECB6` -> `FUN_ram_000DE372`):** Runs the Simulink-generated charging state machine [C].
* **Post-HVLM (`FUN_ram_00059750` -> `0xCFEE6` + `0xCE2B6`):**
  * **DSP Charge Enable (`param_2+0x16` -> `0x6ADD6`):** Requires complementary ASIL token **`0xA4B5` (`-0x5B4B`) = ENABLE** (`0xD3C2` = DISABLE); corrupted token forces `0` and logs fault (`0x7D3EE(0xA3,2)`) [C].
  * **DSP Current Limit (`param_2+0x12`, checked against `~*(param_2+0x14)` -> `0x6ACBA`):** Applies offset `uVar3 - 0x3FC` (`-1020`), clamps between `bRamfebd04a3` and `DAT_ram_febd0452`, and passes through thermal derating `0x5FE20` [C].
  * **DSP HV Voltage Setpoint (`param_3+0x9E` -> `0x6AC9C`):** **1 V/LSB** (`0..1021 V`, `0x3FE`/`0x3FF` = init/err -> `0`), multiplied by `10` into `sRamfebd04ba` (0.1 V internal) [C].
  * **DSP HV Current/Power Setpoint (`param_3+0x92` -> `0x6AC80`):** `0xFFFE`/`0xFFFF` -> `0`; feeds ramp/limiter and `0x6AE4A` (**93% efficiency `* 0x5D / 100`** + max power clamp `uRamfebd0466 * 100`) [C].
* **Effect of Failed RX E2E Checks [C]:**
  * **6 ASIL E2E RX Frames** (`0x040`, `0x503`, `0x3C0`, `0x16A954A6`, `0x0CF`, `0x5A2`) are dispatched via `0x64FE2..0x65014` -> `0xC0CC4..0xC10B6` and read by `0x63DFC..0x64458`. Each reader outputs an ASIL validity token: **`0x89CC` = OK**, `0xFC67` = init/unreceived, `0x173E` = repeated, **`0xB486` = error/timeout**, `0x5AC6` = fault. **A failed CRC/Alive or timeout on any of these 6 frames sets `0xB486`/`0xFC67` and inhibits `HVLM` charging [C].**
  * **6 QM E2E RX Frames** (`0x2AE`, `0x578`, `0x0FD`, `0x3BE`, `0x641`, `0x187`) and non-E2E RX frames are gated by `CanMon` (`0x557BC` / `0xCD568`), passing a 5-bit status byte alongside every signal into `0xFEBDE480`: `0x01` = timeout, `0x02` = CRC error, `0x04` = alive error, `0x08` = new frame, `0x10` = bus off [C].

### C. Required CAN RX Frames & Signals Fed into `HVLM` (`0xFEBDE480` / `0xFEBDE8B4`)
| CAN ID | DLC | E2E DataID | `CanMon` Timeout (ticks) | Confirmed Signals Read by `ChaMI`/`HVLM` (`sb:len`) | Confirmed Role / `HVLM` Offset | Status |
|---|---:|---|---:|---|---|---|
| **`0x3C0`** | 4 | `@0x3FBB8` | 201 (~2 s) | `0:8` CRC, `8:4` BZ, **`17:1` (`ZAS_Kl_15`)** | **Wake/KL15** (`0x5447E` -> `0x5399A(2)`; `r29+0x1ED`, `r28+0x61`) | [C] |
| **`0x040`** | 8 | `@0x3FB40` | 50 (~500 ms) | `0:8` CRC, `8:4` BZ, **`42:3` (`AB_Crash_Status_ASIL`)** | **ASIL crash inhibit** (`0x63DFC` -> `r28+0x56/5A/5E`) | [C] |
| **`0x0CF`** | 8 | `@0x3FB88` | 100 (~1 s) | 8 ASIL signals via `0x640F0..0x64322`, incl. `21:1` (ASIL `0xA4B5`/`0xD3C2`), `24:15`, `52:12` | **ASIL HV/BMS status & enable** (`r29+0x21C, 0x272, 0x2AD..0x37F`) | [C] addr / [U] exact enum |
| **`0x503`** | 8 | `@0x3FBA0` | 200 (~2 s) | 4 ASIL signals via `0x6435C..0x64414`, incl. `36:3` | **ASIL charge/HV status** (`r29+0x2C5, 0x2C7, 0x3B9`) | [C] addr / [U] exact enum |
| **`0x5A2`** | 8 | `@0x3FB58` | 100 (~1 s) | 2 ASIL signals via `0x63E36`/`0x63EF8`, incl. `23:11` | **ASIL BMS/HV telemetry** (`r29+0x244`) | [C] addr / [U] scaling |
| **`0x16A954A6`** | 8 | `@0x3FB70` | 100 (~1 s) | `21:3` via `0x64072` | **ASIL extended RX** (`r29+0x2B1`) | [C] addr / [U] enum |
| **`0x2AE`** | 8 | `@0x3FA80` | 200 (~2 s) | `24:10` (`sig#0x68`), `56:8` (`sig#0x67`) | QM E2E into `r29+0x220`, `r29+0x1F1`, `r28+0x65` | [C] addr / [U] scaling |
| **`0x578`** | 8 | `@0x3FA68` | 100 (~1 s) | `12:2` (`sig#0x5A`), `52:12` (`sig#0x57`) | QM E2E into `r29+0x381`, `r29+0x25A` | [C] addr / [U] scaling |
| **`0x0FD`** | 8 | `@0x3FA98` | 100 (~1 s) | `55:1` (`sig#0x7C`), `32:16` (`sig#0x80`) | QM E2E into `r29+0x2A9`, `r29+0x366` | [C] addr / [U] scaling |
| **`0x3BE`** | 8 | `@0x3FAC8` | 200 (~2 s) | `26:1` (`sig#0xDA`) | QM E2E into `r29+0x2ED` | [C] addr / [U] enum |
| **`0x641`** | 8 | `@0x3FAE0` | 200 (~2 s) | `57:2` (`sig#0xEE`) | QM E2E into `r29+0x3BB` | [C] addr / [U] enum |
| **`0x187`** | 8 | `@0x3FAF8` | 50 (~500 ms) | `16:3` (`sig#0x103`) | QM E2E into `r29+0x417` | [C] addr / [U] enum |
| **`0x0A8`** | 8 | `@0x3FAB0` | 200 (~2 s) | `48:16` (`sig#0xC5`) via `0x768EC` | E2E RX into `0x768EC` | [C] addr / [U] scaling |
| **`0x12DD54D0`** | 8 | none | 100 (~1 s) | 4 x 13-bit: `12:13`, `25:13`, `38:13`, `51:13` | Non-E2E into `r29+0x22C/230/234/238` (candidate V/I/P limits) | [C] addr / [U] scaling |
| **`0x12DD54D1`** | 8 | none | 100 (~1 s) | `17:11`, `48:16` | Non-E2E into `r29+0x32E`, `r29+0x206` | [C] addr / [U] scaling |
| **`0x1A555550`** | 8 | none | 100 (~1 s) | `40:13`, `53:11` | Non-E2E into `r29+0x20A`, `r29+0x342` | [C] addr / [U] scaling |
| **`0x1A5555B0`** | 8 | none | 100 (~1 s) | 2 x 10-bit: `20:10`, `30:10` | Non-E2E into `r29+0x27A`, `r29+0x27E` | [C] addr / [U] scaling |

### D. Recommended Bench Bring-Up Sequence
1. **Power & Bus:** Apply **12.0–13.8 V** to KL30 (within `9.00–17.00 V` [C]), connect 500 kbit/s CAN on Channel 0, verify coolant NTC is connected (no `0x7FFE`/`0x7FFF` fault [C]), and close HVIL.
2. **Wake Comms:** Transmit **`0x3C0`** (DLC 4) every 100 ms with **`ZAS_Kl_15` (`sb=17:1`) = `1`**, valid CRC-8H2F (`@0x3FBB8`), and incrementing 4-bit BZ. Confirm OBC wakes and transmits `0x1B000044` (NM), `0x564`, `0x67E`, `0x38B`, `0x566`, and `0x1A555490` (`OBC_KL15_Active_Status = 1`) [C].
3. **Satisfy ASIL E2E Monitors:** Transmit valid E2E Profile 2 frames for **`0x040`** (crash = 0), **`0x0CF`**, **`0x503`**, **`0x5A2`**, **`0x16A954A6`** (and QM E2E `0x2AE`, `0x578`, `0x0FD`, `0x3BE`, `0x641`, `0x187`) faster than their `CanMon` timeouts so no `0xB486`/`0xFC67` E2E inhibit is raised [C].
4. **EVSE & Setpoints:** Apply valid PP resistance and CP +9 V -> +6 V with 1 kHz PWM (> 4.94 V wake threshold [C]), connect HVDC sink and AC mains, and sweep/replay the BMS/HV setpoint frames (`0x0CF`, `0x503`, `0x2AE`, `0x578`, `0x12DD54D0`, `0x1A5555B0`) while monitoring `0x564` (`OBC_HV_Status_Enum`, `OBC_AC_Voltage_V`, `OBC_HV_Voltage_V`, `OBC_HV_Current_Raw`), `0x67E` (`OBC_Power_25W`), and `0x38B` (`OBC_AC_Current_Raw`) [C] / [U] exact setpoint bit-to-HVLM mapping.
