# Architectural & Step-1 Security Comparison: `9J1915681_1272` (Single-Box 22 kW) vs `5QE915684_0089` (`OBC2`)

**Compared Firmwares:**
- **Dual-Box MLBevo `OBC2`:** `FL_5QE915684_0089_OBC2__S.odx` (Audi e-tron / Q8 e-tron 11+11 kW secondary charger, Kostal)
- **Single-Box 22 kW:** `FL_9J1915681_1272__V001_S.odx` (Porsche Taycan / Audi e-tron GT 22 kW onboard charger, Meta System)

**Evidence Tags:** `[C]` Confirmed from firmware binary/tables | `[I]` Inferred

---

## 1. Side-by-Side Architecture Comparison `[C]`

| Dimension | `5QE915684_0089` (`OBC2`) | `9J1915681_1272` (Taycan / e-tron GT 22 kW) |
|---|---|---|
| **OEM / Supplier** | **Kostal (`KLO`)** (`EV_OBC3Phase2KLOMLBev15B`) `[C]` | **Meta System (`MSY`)** (`EV_OBC3Phase1MSYMLBev16B`, `PORSCHE`, `Taycan`) `[C]` |
| **System Topology** | Dual-box 22 kW (`OBC1` 11 kW master + `OBC2` 11 kW slave) `[C]` | **Single-box 22 kW** (standalone master, no `OBC2` slave required) `[C]` |
| **Main MCU** | **Renesas RH850/F1K** (`FD_00` 1.99 MB + `FD_01` 128 KB) `[C]` | **Infineon TriCore AURIX** (`FD_02` 1.6 MB PFlash0 + `FD_05` 1.99 MB PFlash1 + `FD_01` DSPR flash driver `0x70100054`) `[C]` |
| **Power-Stage DSPs** | 1× 3-phase DC/DC DSP (`FD_02` 96 KB) + 1× PFC DSP (`FD_03` 32 KB) `[C]` | **2× 135 KB DSPs** (`FD_06`, `FD_07` — dual 11 kW stages in one box) + 3.7 KB aux MCU (`FD_09`) `[C]` |
| **PLC / V2G** | QCA7000 (`FD_04`, 1.44 MB, unused in `OBC2`) `[C]` | QCA7000 (`MAC SW v1.1.0 Rev:02 FINAL`) embedded in `FD_02` `[C]` |
| **Security Coprocessor** | RH850 ICU-S / SHE (flash/PKI only) `[C]` | **Bosch HSM / SHE** (`FD_08`, 147 KB, `RBA1`, `AESMAC`, `ProtectionHook`) `[C]` |
| **UDS Diag CAN IDs** | `0x17FC00C6` / `0x17FE00C6` (`OBC2`) `[C]` | `0x744` / `0x7AE` & `0x17FC0144` / `0x17FE0144` (same as `OBC1`) `[C]` |
| **NM CAN ID** | `0x1B0000C6` `[C]` | `0x1B000044` (same as `OBC1`, no `0xC6` present) `[C]` |
| **Core HCAN Frames** | TX `LAD2_01`–`03` (`0x12DD5490/94/95`); RX `LAD_04/05` (`0x12DD5492/93`) `[C]` | **Shares MLBevo HCAN frames:** `LAD_01` (`0x564`), `LAD_02` (`0x565`), `Klemmen_Status_01` (`0x3C0`), `BMS_01` (`0x191`) `[C]` |

---

## 2. Step-1 Security Check on `9J1915681_1272` — CLEAR `[C]`

Inspected `FD_02FLASHDATA.dec.bin` (TriCore application) and `FD_08FLASHDATA.dec.bin` (Bosch HSM):
1. **No SFD (`0x29`):** UDS service table at `0x05BC05` contains `22 27 28 2E 2F 31 34 36 37 3E 85 86` — **`0x29` Authentication is absent**, and the 332-entry sorted DID table at `0x05A0B6` has **zero** SFD DIDs (`0x0174` absent) `[C]`.
2. **No Component Protection (CP):** The 332-entry DID table has **zero** CP DIDs (`0x0500`–`0x0505` absent; only `0x0508` present as in `5QE915684`). Although `0x6B4` and `0x3D0` appear as 32-bit constants in `FD_02`, there are no CP or WFS DIDs, indicating no active CP/immobiliser charging gate `[C]`/`[I]`.
3. **Long Coding Present:** `DID 0x0600` and `DID 0xF190` (VIN) are present in the 332-entry DID table `[C]`.
4. **Bosch HSM (`FD_08`):** Standard AURIX secure-boot / SHE / V2G-PKI module (`RBA1`, `AESMAC`), analogous to the RH850 ICU-S in Kostal's `5QE915684` — **not** an immobiliser or SFD runtime lock `[C]`/`[I]`.

## 3. Practical Recommendation for EV Conversions `[I]`

- **Best for simplest 11 kW bench / EV-conversion integration:** A single **`5QE915684`** in **`OBC2` mode** (only 4 LV pins: KL30, GND, HCAN-H/L; pure CAN current/voltage control via `LAD_04` + `LAD_05` with zero CP/PP/flap/PLC overhead!) or **`Stand-Alone` mode** (Long Coding Byte 5 = `0x01`).
- **Best for single-box 22 kW:** **`9J1915681`** (Taycan / e-tron GT) is **also free of SFD and CP** and speaks the **same MLBevo HCAN protocol** (`0x564`, `0x565`, `0x3C0`, `0x191`, UDS `0x744`/`0x7AE`), making it a strong candidate for a follow-up TriCore bench-RE if Damien wants 22 kW in one enclosure!
