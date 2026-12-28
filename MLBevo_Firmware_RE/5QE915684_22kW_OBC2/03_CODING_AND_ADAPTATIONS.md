# VW/Audi MLBevo `OBC2` (`5QE915684_0089`) — UDS Long Coding & Adaptations

**Evidence Tags:** `[C]` Confirmed from firmware disassembly/tables | `[I]` Inferred | `[X]` External (`5QE-915-684-AD.xpl.txt` VCDS label file) | `[O]` Owner-provided (`codeinfo1.txt`)

---

## 1. UDS Diagnostic Addressing & Session Summary `[C]`

- **`OBC2` (`PB1`) Physical ISO-TP:** Request **`0x17FC00C6`** (also `0x17FC01C6`, `0x17FC02C6`), Response **`0x17FE00C6`** (`0x17FE01C6`, `0x17FE02C6`) `[C]`.
- **Functional Broadcast:** `0x7DF`, `0x700`, `0x703`, `0x17FD0200` `[C]`.
- **`Dcm` Service Table (`0x04535A`):** `10 11 14 19 22 27 28 2E 2F 31 34 36 37 3E 85 86` (**no `0x29` SFD**) `[C]`.

---

## 2. 10-Byte Long Coding (`DID 0x0600`) `[C]`/`[X]`

### Firmware Verification `[C]`
Extracted from `Dcm_CfgDidMgrDidInfo` (`0x04576C`) and decompiled directly in Ghidra:
- **Length:** 10 bytes (`Byte 0 .. Byte 9`) `[C]`.
- **Read Handler (`0x156B02`):** Calls `DID_ReadNvm_12ABF6(0x0600, buf, 10)` `[C]`.
- **Write Handler (`0x156BF2`):** Validates via `DID_0600_Validate_156B2A`, writes NVM via `0x156B54`, applies via `0x0571BC` (`0x05716C` + `0x057194` -> RAM buffers `0xFEBD4D25` / `0xFEBD28DD`) `[C]`.
- **Exact Firmware Validation Rule (`0x156B2A`) `[C]`:**
  ```c
  bool DID_0600_Validate_156B2A(const uint8_t *buf) {
      return (buf[2] >> 5) < 7;  // Byte 2 bits 5..7 (Max Charging Current) must NOT be 0b111 (7)
  }
  ```
  **Key Takeaway:** Every other bit combination across Bytes 0–9 is accepted by `0x2E 06 00` `[C]`.

### Reference Production Coding (`codeinfo1.txt`, Audi e-tron `5QE 915 684 AD`) `[O]`
`7A 59 AC 67 42 08 0E 00 00 00`
- `Byte 0 = 0x7A`, `Byte 1 = 0x59`, `Byte 2 = 0xAC` (`>>5 = 5 = 63 A`), `Byte 3 = 0x67`, `Byte 4 = 0x42`, `Byte 5 = 0x08` (`bits 0..1 = 00 = Auto Coding`), `Byte 6 = 0x0E`, `Bytes 7..9 = 00 00 00`.

### Complete Bitfield Map (from `5QE-915-684-AD.xpl.txt`) `[X]`
| Byte | Bits | Meaning / Values | Bench Relevance |
|---|---|---|---|
| **0** | 0 | CP standard (`0 = SAE`, `1 = IEC`) | `OBC1` / Stand-Alone only |
| **0** | 1 | Vehicle Type (`0 = Hybrid`, `1 = EV`) | Set `1` for EV |
| **0** | 2 | 20 kW charger installed | Dual-OBC flag |
| **0** | 3 / 4 | AC Charging Port B / Port A | `OBC1` port config |
| **0** | 5 / 6 | PLC Charging Port B / Port A | `OBC1` CCS PLC |
| **0** | 7 | DC Charging — CHAdeMO | — |
| **1** | 0–1 | Country: `00=EU`, `01=NA`, `02=China`, `03=RoW` | `00` for EU 3-phase |
| **1** | 2 | HV Activation Auxiliary Contactor | — |
| **1** | 3 / 4 | Charging Port B / A Resistor Installed | — |
| **1** | 5 | AWC (Wireless Charging) installed | `0` |
| **1** | 6–7 | Number of AC chargers: `00=None, 40=1, 80=2, C0=3` | `40` (1) or `80` (2) |
| **2** | 0–4 | MOD (0), Sub-Grid (1), Cover Lock B/A (2/3), HV DC readback (4) | — |
| **2** | **5–7** | **Max Charging Current:** `00=6A, 20=10A, 40=13A, 60=16A, 80=32A, A0=63A` (**`E0` rejected by FW `[C]`**) | **Validated in FW `0x156B2A`** |
| **3** | 0–5 | Cover lock detect B/A, DC plug lock, iWWT, lock switch type, plug lock A | — |
| **3** | 6–7 | Brand: `00=VW`, `40=Audi`, `80=Porsche`, `C0=Other` | — |
| **4** | 0–5 | PnC (0), PLC (1), Clear err mem (2), 400→800 V booster (3), Buttons (4–5) | — |
| **4** | **6** | **Local HV Interlock (HVIL)** (`0 = disabled`, `1 = enabled`) | **High bench value** — disabling removes local HVIL fault if loop is open `[I]` |
| **4** | 7 | Stimulus line installed | — |
| **5** | **0–1** | **Variant Coding 11 kW:** `00=Auto Coding`, **`01=Stand-Alone`**, `02=OBC1`, **`03=OBC2`** | **CRITICAL:** Controls `OBC1`/`Stand-Alone` vs `OBC2` role! |
| **5** | 2–7 | Parking Heater (2), Kessy (3), Diag resistor (4), LEDs (5–7) | — |
| **6** | 0–7 | DC China/Combo ports, LIN port, DC Port B/A install, Port B buttons | — |
| **7** | 0 | DC Charge Port Install Location (`0 = Left`, `1 = Right`) | — |
| **8–9** | 0–7 | Reserved (`0x00`) | — |

---

## 3. Writable Adaptation & Configuration DIDs (`0x2E`) `[C]`

Extracted from `Dcm_CfgDidMgrDidInfo` (`0x04576C`) + `DidOpInfo` (`0x04661C`):
- **Core Coding / Workshop:** `0x0600` (10 B Long Coding), `0xF198` (Repair Shop Code / Tester Serial), `0xF199` (Programming Date), `0xF19E` (ASAM/ODX File ID, read-only), `0xF187`/`0xF189`/`0xF190` (Part No / SW Ver / VIN).
- **Writable Parameter / Adaptation DIDs Present in `OBC2`:** `0x02CA`, `0x02CB`, `0x02D1`, `0x0410`, `0x04FC`, `0x04FE`, `0x0506`, `0x0507`, `0x0508`, `0x0902`, `0x09F3`, `0x1DE8`, `0x1DE9`, `0x41D2`, `0x484D`, `0x496D`, `0xFDB0` `[C]`.
- **Note:** Zero Component Protection DIDs (`0x0500`–`0x0505`) and zero SFD DIDs (`0x0174`) exist in this table `[C]`.
