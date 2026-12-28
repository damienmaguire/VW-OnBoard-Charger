# 01 — Immobiliser, Component Protection & Security Gate Check

**Target Module:** VW / Audi MLBevo 11 kW Onboard Charger (Kostal) — `5QE915684A` / `5QE915684B`, SW `1031` (`OBC1`, ODX: `FL_5QE915684A_1031_OBC1__S.odx`)
**MCU:** Renesas RH850/F1K (`V850:LE:32:v850e3v5`, 4 MB Flash, app loaded at `0x00018000..0x001FFDFF`) + TI C2000 DSPs (`DcDc3p`, `PfcIl2`) + Qualcomm QCA7000 GreenPHY PLC modem `[C]`
**Evidence Tags:** `[C]` = Confirmed from disassembly/binary tables | `[I]` = Inferred from confirmed code/patterns | `[U]` = Unverified / requires live bench test

---

## Executive Verdict: **CLEAR — NO BLOCKING IMMOBILISER OR SECURITY GATE** `[C]`

| Security Mechanism | Present? | Blocks Standalone Bench / EV Conversion? | Firmware Evidence |
| --- | :---: | :---: | --- |
| **WFS5 Immobiliser** (CAN `0x018`/`0x019`, challenge-response) | **No** `[C]` | **No** | Zero WFS5 CAN IDs in `CanIf_RxPduConfig` (`0x077D40..0x078380`); zero AES/SHA-256 primitives in 2 MB RH850 app `FD_00`. |
| **Component Protection (CP)** (CAN `0x65D`/`0x65F`, DID `0x024D`/`0x0250`/`0x0251`) | **No** `[C]` | **No** | Absent from all 355 UDS DIDs (`0x088538..0x0887FC`), all 25 UDS routines (`0x088356`), and all `CanIf` RX/TX tables. |
| **SFD / SFD2** (UDS `0x29` Authentication, DID `0x0174`/`0x0175`, RID `0xC004..0xC009`) | **No** `[C]` | **No** | UDS service table (`0x088442`, 16 services) does **not** include `0x29`; no SFD DIDs or routines exist. |
| **SecOC** (Freshness / CMAC on CAN) | **No** `[C]` | **No** | All 74 `Com` RX callouts (`0x0ECC3C..0x0ED056`) are 14-byte flag notifications; only standard **AUTOSAR E2E Profile 2 (CRC-8-H2F)** is used on safety-critical frames. |
| **UDS Security Access (`0x27`)** | Present for diag/coding writes `[C]` | **No** (not required for normal AC/CCS charging) | Standard VAG diagnostic `0x27` for protected UDS `0x2E`/`0x31`/flashing only; normal charging operates strictly over cyclic CAN frames. |

---

## Detailed Firmware Proof `[C]`

1. **UDS Service Table (`0x088442`, 16 services):**
   `0x10, 0x11, 0x14, 0x19, 0x22, 0x27, 0x28, 0x2E, 0x2F, 0x31, 0x34, 0x36, 0x37, 0x3E, 0x85, 0x86`
   - **No `0x29` (Authentication / SFD2)**.
2. **UDS DID Table (`0x088538..0x0887FC`, 355 sorted DIDs):**
   - No SFD (`0x0174`, `0x0175`) and no Component Protection (`0x024D`, `0x0250`, `0x0251`) DIDs.
   - `DID 0x0100` (`0x0DC8D4` → `0x0DC896`) is a 1-byte readiness/status flag returning `0x00` or `0xC0` (not a CP lock).
   - `DID 0x0410` (`0x0DB44C` → `0x119110`) is a 1-byte NvM Production Mode flag.
3. **UDS Routine Control Table (`0x088356`, 25 RIDs):**
   - No SFD (`0xC004..0xC009`) or CP unlock routines.
4. **CAN RX/TX Tables (`CanIf_RxPduConfig` @ `0x077D40..0x078380`, `CanIf_TxPduConfig` @ `0x078690`):**
   - Zero WFS5 (`0x018`/`0x019`), zero Component Protection (`0x65D`/`0x65F`), zero SecOC freshness frames.
5. **Cryptographic Primitive Scan (`FD_00FLASHDATA.dec.bin`, 1,998,336 bytes):**
   - Zero AES S-boxes (`63 7C 77 7B ...`) and zero SHA-256 round constants (`0x428A2F98`) in the RH850 application binary.

**Conclusion:** A used/salvage MLBevo `5QE915684A` / `5QE915684B` 11 kW charger can be used standalone in an EV conversion without immobiliser pairing, Component Protection removal, or SFD tokens.

## Reference cross-check

Damien's VCDS scan `codeinfo2.txt` for `5QE 915 684 AD` lists measurement labels named "Component protection properties" (`KS_Data_Generation`, `KS_data_version`, `KSB_Configuration_Status_*`) `[X]`. Those are VCDS measurement names. They do not show a Component Protection lock, and they do not change the firmware result: SW `1031` has no Component Protection DIDs, no CP CAN IDs, and no immobiliser challenge frames `[C]`. Verdict remains **CLEAR**.

