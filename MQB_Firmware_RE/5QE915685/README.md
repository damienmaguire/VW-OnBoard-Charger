# VW MQB Onboard Charger `5QE915685` (SW `4635`, Kostal RH850) – Bench CAN Reverse Engineering

Source: plaintext ODX `FL_5QE915685_4635_OBC.odx` (flash data block `FD_00FLASHDATA.bin`, 1,933,312 B, CRC32 `A14C53D6` matches ODX; load base `0x00020000`).
Evidence tags: **[C]** confirmed from raw firmware bytes/disassembly, **[I]** inferred from confirmed firmware structure, **[H]** hypothesis, **[U]** undetermined / not recovered.

## Plain-Language Summary
* **Hardware & Power Class:** Kostal single-phase onboard charger on a **Renesas RH850 (V850E3v5 LE)** MCU with a separate power-stage DSP (`SSM_dspFlashCpuReq_m`) [C]. Firmware ID string `EV_OBCSinglPhaseKLOMQB16P` confirms **single-phase, 16 A class (~3.6 kW at 230 V)** [C string, I kW]. **No LV DC-DC converter** and **no V2L/bidirectional mode** (only AC-to-HV-DC charging) [C].
* **CAN Bus:** Two classic-CAN channels (no CAN FD, DLC <= 8) [C]. Channel 0 carries all functional, NM, BAP, and UDS traffic; Channel 1 carries only two debug frames (`0x1BFE2601`, `0x1BFE2201`) [C]. Bit-timing register `0x022B0004` on both channels -> **500 kbit/s** assuming 40 MHz CAN clock [C register, I clock].
* **Immobiliser / Component Protection / SecOC / SFD Verdict:** **No blocker found** [C presence scan]. No AES S-boxes, SHA/MD5/CMAC tables, or SecOC/SFD/immo/CP strings exist in the application or erase routine [C]. Message integrity is **AUTOSAR E2E Profile 2 (CRC-8H2F + 4-bit alive counter)** — a deterministic checksum, not a secret, reproducible on a bench using the 17 extracted DataID tables [C].
  * Scope note: ODX flash-programming security metadata (FW signature, SA2) and UDS `0x27` are out of scope and were not examined.
* **What IS Recovered [C]:**
  * All **38 functional RX CAN IDs** with **all 317 RX signal bit layouts** (`0x3BC34`, 0 overlaps, 0 OOB) and **all 38 `CanMon` RX timeout thresholds** (`0x339BC`).
  * All **15 functional TX CAN IDs** with **all 182 TX signal bit layouts** (`0x3E724`, 0 overlaps, 0 OOB) + NM `0x1B000044`, plus **all TX cycle times** (`0x3D954`, `0x3BBE0`, `0x3BBEC`, `0x77282`, `0xCE700`).
  * **All 17 E2E CRC-8H2F DataID tables** (14 RX + 3 TX) mapped 1-to-1 to exact CAN IDs (including the two previously missed TX tables at `0x3FBD0` for `0x564` and `0x3FBE8` for `0x67E`).
  * **Verified TX signal names, scaling & units** for key telemetry frames (`0x564`: AC voltage 1 V/LSB, HV DC voltage 1 V/LSB, HV DC current offset-510, coolant water temp 1 degC/LSB offset -40 degC, power loss 20 W/LSB; `0x67E`: power 25 W/LSB; `0x38B`: AC current 0..200).
  * **Concrete hardware/sensor thresholds:** IEC 61851 CP voltage state bands (`0x8034c`: State A 11.00–13.59 V, State B 7.97–10.55 V, State C 4.94–7.50 V, State E/0V < 1.41 V), KL30 valid operating window (`0x5841a`: 9.00–17.00 V), and `CanCust` KL15 wake/FULL_COMM gating from `0x3C0` (`0x54480`).
* **What Remains [U]:**
  * Physical signal names/scaling for most non-E2E RX fields (e.g. exact HV voltage/current setpoint bits inside BMS/HV command frames `0x578`, `0x2AE`, `0x12DD54D0`, `0x1A555550`) and non-telemetry TX status flags (`0x565`, `0x594`, `0x566`, `0x1A5554xx`).
  * Exact degC values loaded into RAM coolant derating/shutdown thresholds (`DAT_ram_febd046a/c/e`), CP PWM duty-to-current lookup constants, PP resistance-to-current thresholds, and plug-lock actuator pinout/thresholds.
  * Exact end-to-end bench charge-enable frame sequence (requires live bench testing with `0x3C0` + BMS/HV frames + EVSE CP/PP).

## Files
| File | Content |
|---|---|
| `MQB_5QE915685_BENCH_CAN_SPEC.md` | Platform, CAN buses, all 38 RX & 15 TX IDs, complete 17-table E2E DataID map, TX cycle times, RX `CanMon` timeouts, verified signal scaling, wake/KL15 chain |
| `MQB_5QE915685_LIMITS_AND_SENSORS.md` | Confirmed CP voltage state thresholds, KL30 window, thermal sensors (coolant/board/3rd), interlock/plug-lock, DC-DC/V2L absence, UDS IDs |
| `MQB_5QE915685_AUDIT_PASSES.md` | Pass 1–4 reverse-engineering log, corrections, and independent `audit_v2.py` + strict `cantools` verification results |
| `vw_mqb_5qe915685.dbc` | Strict-validated DBC: 54 messages, 500 signals (15 functional TX + NM + all 38 functional RX with all 317 real firmware signals & E2E/timeout comments) |

## Bench Quick-Start
1. **Power:** Supply **KL30 = 12 V** (must stay within **9.00–17.00 V** per `0x5841a` [C] or `CanMon` enable condition bit 0 drops).
2. **CAN:** Classic CAN, **500 kbit/s** on Channel 0 [I from `0x022B0004`]. Listen for NM `0x1B000044` and cyclic TX frames (`0x564`, `0x566`, `0x38B`, `0x565`, `0x594`, `0x67E`).
3. **Wake / Keep-Alive:** Send `0x3C0` (DLC 4, E2E CRC-8H2F with DataID `0xC3x16` @ `0x3FBB8`, timeout 201 ticks ~ 2 s [C]) with KL15 active (`CanCust` `0x54480` requests `ComM` FULL_COMM [C]), plus NM frames `0x1B0000xx` [C].
4. **EVSE Hardware Inputs:** CP and PP are sampled directly by the OBC (`CpVS` / `0x8034c` / `0x8954e`) [C]. Provide a simulated IEC 61851 CP signal (State B 7.97–10.55 V -> State C 4.94–7.50 V with 1 kHz PWM) and PP voltage [C for voltage bands].
