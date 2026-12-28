# VW/Audi MLBevo Onboard Charger Bench Tools

Supports **OBC1** (`5QE915684A` / `5QE915684B`, 11 kW, SW 1031, default profile) and **OBC2** (`5QE915684`, SW 0089, the secondary AC slave in the 22 kW dual-box system, `--profile obc2`).

Two standalone Python 3 tools for the MLBevo onboard chargers, so an EV conversion can be worked on without ODIS, VCDS or PIWIS.

| File | What it is |
| --- | --- |
| `mlbevo_coding_tool.py` | UDS coding and adaptation tool (Long Coding `DID 0x0600`, adaptations, fault codes) |
| `mlbevo_bench_tool.py` | Bench test and telemetry tool (monitor, AC bring-up, CCS DC test) |
| `mlbevo_can.py` | Shared CAN transport (SocketCAN, optional PCAN / python-can), E2E CRC, ISO-TP and UDS |
| `mlbevo_profiles.py` | Charger-specific constants for OBC1 and OBC2 |
| `dbc/vw_mlbevo_5qe915684a_11kw_obc1.dbc` | Copy of Ian's validated OBC1 DBC (the original was not changed) |
| `dbc/MLBevo_OBC2_5QE915684.dbc` | Copy of Ian's validated OBC2 DBC (the original was not changed) |
| `test_mlbevo_tools.py` | Automated tests, no hardware needed |

Profiles: **OBC1** (default) and **OBC2** (`--profile obc2`). Both live in `mlbevo_profiles.py`.

All CAN IDs, bit positions, scales, checksums, coding bits and limits come from Ian's deliverables in `/workspace/ian_vw_mlbevo_obc/deliverables/` (OBC1) and `/workspace/ian_vw_mlbevo_obc2/deliverables/` (OBC2). Evidence tags are kept in the output: `[C]` confirmed in firmware, `[I]` inferred, `[U]` unverified, `[X]` KMatrix / VCDS / sketch label.

No extra Python packages are needed for SocketCAN. `python-can` is only needed for the PCAN backend.

## Bench safety notes

- The charger output is high voltage (about 220-470 V DC on a 400 V MLBevo pack `[I]`). Use insulated tools and a proper HV setup.
- 12 V supply (KL30) must be between 9.0 V and 17.0 V `[C]`.
- The power stage is liquid cooled. Never run above 1 kW without coolant circulation `[U]`.
- `monitor` mode only listens and transmits nothing.
- `ac-bench` and `ccs-bench` clamp `--voltage` to 220-470 V and `--current` to 0-32 A. These limits are inferred `[I]`; the exact DSP trip points are unverified `[U]`.
- Ctrl+C, SIGTERM, the `stop` command or `--duration` all end with zero current limit, charging disable on `0x503`, and KL15 off on `0x3C0`.
- CCS: the DC contactors are driven by your BMS/VCU. The live contactor-close sequence is still unverified `[U]`.
- The tools have only been tested against simulated chargers, not a real MLBevo OBC.

## CAN setup

SocketCAN, 500 kbit/s classic CAN (CANable with `gs_usb`, or PCAN-USB in SocketCAN mode):

```bash
sudo ip link set can0 up type can bitrate 500000
```

PCAN through python-can:

```bash
pip install python-can
```

Then add `--backend pcan --channel PCAN_USBBUS1` to any command.

## Tool 1: coding and adaptation

Simulated charger, no hardware (for trying the commands):

```bash
python3 mlbevo_coding_tool.py --mock read-coding
```

Read identification and check the part number:

```bash
python3 mlbevo_coding_tool.py -i can0 info
```

Read and decode the 10-byte Long Coding:

```bash
python3 mlbevo_coding_tool.py -i can0 read-coding
```

Back up coding and adaptations to a JSON file:

```bash
python3 mlbevo_coding_tool.py -i can0 backup obc1_backup.json
```

Preview the EV-conversion preset without writing:

```bash
python3 mlbevo_coding_tool.py -i can0 ev-preset --ac-current 16 --dry-run
```

Apply it (asks for confirmation unless `--yes`; a backup is saved first):

```bash
python3 mlbevo_coding_tool.py -i can0 ev-preset --ac-current 16
```

Optional preset flags: `--no-lin-flap` (Byte 6 bit 2 = 0), `--no-cover-lock-a` (Byte 3 bit 1 = 0), `--no-cover-lock-b` (Byte 3 bit 0 = 0). Without these flags those bits keep the donor value.

Change one bit, or write a full coding:

```bash
python3 mlbevo_coding_tool.py -i can0 set-bit 6 2 0
```

```bash
python3 mlbevo_coding_tool.py -i can0 set-coding 7A596C6742080E000000 --dry-run
```

Adaptations:

```bash
python3 mlbevo_coding_tool.py -i can0 read-adapt
```

```bash
python3 mlbevo_coding_tool.py -i can0 write-adapt 0410 00 --dry-run
```

Restore a backup:

```bash
python3 mlbevo_coding_tool.py -i can0 restore obc1_backup.json
```

Fault codes:

```bash
python3 mlbevo_coding_tool.py -i can0 dtcs
```

```bash
python3 mlbevo_coding_tool.py -i can0 clear-dtcs
```

### Coding notes

- Writing `DID 0x0600` needs extended session `0x10 03` plus VAG `0x27` Security Access. `0x27` seed-key is out of scope: the tool enters `0x10 03`, and if the charger answers NRC `0x33` (security access denied) it reports this and stops.
- Most EV conversions do not need to re-code a donor single-OBC EU MLBevo OBC1. Read the coding first and compare.
- Byte 6 bit 0 is "DC China Port" and is **not** the OBC1/OBC2 selector. Byte 0 bit 7 is "DC Charging - CHAdeMO". The preset leaves both at the donor value.
- The adaptation DIDs are listed by Ian without value meanings. The tool shows raw bytes only and checks the length against the firmware DID table.

## Tool 2: bench test and telemetry

Listen only:

```bash
python3 mlbevo_bench_tool.py -i can0 monitor
```

Check the AC frames without CAN hardware:

```bash
python3 mlbevo_bench_tool.py ac-bench --dry-run --duration 3
```

AC bring-up, 400 V battery, 6 A limit:

```bash
python3 mlbevo_bench_tool.py -i can0 ac-bench --voltage 400 --current 6
```

CCS DC test with a CSV log:

```bash
python3 mlbevo_bench_tool.py -i can0 ccs-bench --voltage 400 --current 10 --log ccs_run.csv
```

While a bench mode runs you can type commands followed by Enter: `enable`, `disable`, `voltage <V>`, `current <A>`, `stop`, `help`.

### Frames sent by the bench tool

| Frame | Name | Period | Notes |
| --- | --- | --- | --- |
| `0x3C0` | Klemmen_Status_01 | 100 ms | DLC 4, `00 BZ 07 00` (KL_S, KL_15, KL_X), no E2E check on OBC1 |
| `0x503` | HVK_01 | 100 ms | E2E CRC. Enable: `HVK_HVLM_Sollmodus` = 1, `HVK_BMS_Sollmodus` = 4 (AC) or 6 (DC) `[X]` |
| `0x191` | BMS_01 | 10 ms | `BMS_IstSpannung` = `--voltage` (actual battery voltage, not a charger target `[X]`), valid CRC |
| `0x1A1` | BMS_02 | 100 ms | `BMS_MaxDyn_LadeStrom_02` = `--current` `[X]`, ramped up at 5 A/s |
| `0x040` | Airbag_01 | 100 ms | Only with `--airbag`, no crash, valid CRC |
| `0x578` | BMS_DC_01 | 1000 ms | CCS only, E2E. Pack voltage and `BMS_DCLS_MaxLadeStrom` = `--current` |
| `0x5CA` | BMS_07 | 500 ms | CCS only. Energy / charging-active / isolation, not SOC |
| `0x5A2` | BMS_04 | 500 ms | CCS only with `--bms04`, `BMS_IstModus` = 6 |

Telemetry shown: `0x564` LAD_01, `0x53C` HVLM_04, `0x565` HVLM_03, `0x67E` LAD_02, `0x488` HVLM_06, `0x12DD5493` LAD_05, `0x12DD5491` HVLM_11. `0x564` bits 44..45 are shown as HV voltage-free status (`LAD_Status_Spgfreiheit`); the earlier HVIL meaning is not confirmed.

## OBC2 (`5QE915684`, SW 0089)

OBC2 is the secondary charger in the 22 kW dual-box system. It is a pure CAN-controlled 3-phase AC slave with no CP/PP, flap or PLC connection `[X]`, so it has no CCS mode. Diagnostics use 29-bit UDS: request `0x17FC00C6`, response `0x17FE00C6` `[C]`.

### Coding tool (OBC2)

Identify the unit:

```bash
python3 mlbevo_coding_tool.py --profile obc2 -i can0 info
```

Read and decode the Long Coding:

```bash
python3 mlbevo_coding_tool.py --profile obc2 -i can0 read-coding
```

Back up:

```bash
python3 mlbevo_coding_tool.py --profile obc2 -i can0 backup obc2_backup.json
```

Preview the OBC2 preset (Byte 5 bits 1:0 variant, Byte 4 bit 6 local HVIL, Byte 2 bits 7:5 AC current):

```bash
python3 mlbevo_coding_tool.py --profile obc2 -i can0 ev-preset --variant obc2 --disable-local-hvil --dry-run
```

Restore:

```bash
python3 mlbevo_coding_tool.py --profile obc2 -i can0 restore obc2_backup.json
```

OBC2 coding notes:

- The firmware rejects any Long Coding where `(byte[2] >> 5) == 7` `[C]`. The tool refuses such codings (from `set-coding`, `set-bit`, `ev-preset` or `restore`) before sending anything.
- Byte 5 bits 0-1 are labelled "Variant Coding 11 kW" (0 Auto Coding, 1 Stand-Alone, 2 OBC1, 3 OBC2) `[X]`. The OBC1 SW 1031 analysis found this field is not read by `Coding_GetOption`, so treating it as the role selector is unverified `[U]`.
- Byte 4 bit 6 is the local HV interlock (HVIL): 0 = disabled, 1 = enabled. Disabling it is said to remove the local HVIL fault if the loop is open `[I]`. The HVIL loop is a safety circuit; only disable it on a controlled bench.
- `0x27` Security Access is still out of scope.
- Adaptation DIDs for OBC2 are `0x02CA`, `0x02CB`, `0x02D1`, `0x0410`, `0x04FC`, `0x04FE`, `0x0506`, `0x0507`, `0x0508`, `0x0902`, `0x09F3`, `0x1DE8`, `0x1DE9`, `0x41D2`, `0x484D`, `0x496D` and `0xFDB0`. Their meanings are not documented; lengths come from the OBC2 firmware DID table.

### Bench tool (OBC2)

Listen only:

```bash
python3 mlbevo_bench_tool.py --profile obc2 -i can0 monitor
```

Dry run of the AC slave bring-up:

```bash
python3 mlbevo_bench_tool.py --profile obc2 ac-bench --dry-run --duration 3
```

AC slave bring-up, 400 V max HV voltage, 15 A total HV DC current, 16 A per AC phase:

```bash
python3 mlbevo_bench_tool.py --profile obc2 -i can0 ac-bench --voltage 400 --current 15 --ac-current 16
```

With a CSV log:

```bash
python3 mlbevo_bench_tool.py --profile obc2 -i can0 ac-bench --voltage 400 --current 15 --log obc2_run.csv
```

`ccs-bench` on OBC2 stops with an error, because OBC2 has no CCS/PLC.

| Frame | Name | Period | Notes |
| --- | --- | --- | --- |
| `0x1B000044` | NM | 500 ms | Keeps OBC2 awake; any `0x1B0000xx` matching mask `0xFB0000FF` `[C]`. Payload not documented, zeros sent `[U]` |
| `0x3C0` | Klemmen_Status_01 | 100 ms | DLC 4, KL_S + KL_15 + KL_X |
| `0x040` | Airbag_01 | 40 ms | Crash-free, E2E DataID `0x40` |
| `0x503` | HVK_01 | 100 ms | Valid E2E CRC; payload values are not documented for OBC2, so zeros are sent `[U]` |
| `0x12DD5493` | LAD_05 | 100 ms | E2E. `LAD_Freigabe_LAD2` bit 42, `LAD_Max_LadeSpannung_LAD2` = `--voltage`, `LAD_AC_MaxStrom_L1..L3` = `--ac-current` |
| `0x12DD5492` | LAD_04 | 100 ms | No E2E. `LAD_SollStrom_HV_Pfad1..3`, each `--current` / 3, ramped |
| `0x191` | BMS_01 | 20 ms | Only with `--bms01` |

Telemetry shown: `0x12DD5490` LAD2_01 (mode, HV voltage, temperature, derating, fault status, path status), `0x12DD5494` LAD2_02 (AC voltages, path currents), `0x12DD5495` LAD2_03 (AC currents), `0x1A555440` LAD2_KomponentenFehler_01 (20 component fault flags), `0x17F000C6` KN_Ladegeraet_2.

OBC2 limits: `--voltage` is clamped to 250-450 V `[I]`, `--current` (total HV DC) to 0-28.5 A `[I]`, and `--ac-current` to 0-16 A per phase `[I]`. On stop the tool sends zero path currents, `LAD_Freigabe_LAD2` = 0 and KL15 off.

Spec note: in `02_BENCH_CAN_SPEC.md` section 4.1, `LAD2_01` lists `LAD2_Fehlerstatus` at bit 34 length 2, `LAD2_Status_Spgfreiheit` at bit 36, phase switches at 38/39 and paths at 40-42. Ian's OBC2 DBC places them at bit 34 length 3, bit 37, bits 39/40 and bits 41-43. The tools decode with the DBC layout. Ian should confirm which is right.

## Tests

```bash
python3 -m py_compile mlbevo_profiles.py mlbevo_can.py mlbevo_coding_tool.py mlbevo_bench_tool.py test_mlbevo_tools.py
```

```bash
python3 test_mlbevo_tools.py
```
