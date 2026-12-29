# VW MQB `5QE915681` (SW `0721`, 2016 Two-Phase 7.2 kW) — Code-Out Matrix & Standalone Bench Bring-Up

Prepared 29 Dec 2026 (Europe/Dublin) for Damien Maguire's open-source EV-conversion work (owned hardware, standalone bench integration only).

Evidence tags: **[C]** confirmed from raw firmware bytes/disassembly · **[I]** inferred from confirmed firmware structure · **[H]** hypothesis · **[U]** undetermined / not recovered · **[X]** external/community source · **[X→bench]** requires live bench verification.

---

## 1. Plain-Language Summary
- **Hardware & Power Class:** Two-phase ~7.2 kW MQB onboard charger (`EV_OBCTwoPhaseDT2AU736_002`), multi-processor architecture: `FD_01` MPC56xx PowerPC e200 VLE main application (base `0x40000`), `FD_02` ARM Cortex-M0 (load base `0x00200000`, SP `0x20002958`, Reset `0x00200031`), `FD_03` & `FD_04` two TI C2000 (TMS320F28xxx) power-stage DSPs, `FD_05` Microchip PIC16F1xxx **[C]**.
- **Immobiliser / CP / SecOC / SFD:** **Clear** — zero immobiliser, Component Protection, SecOC, or SFD checks exist in the charge-enable path (`FUN_0007ea24 -> FUN_001acb90 -> FUN_00076fbc`) **[C]**.
- **Does `5QE915681` have a UDS coding mechanism?** **YES.** Pass 5 located the 227-entry Vector MICROSAR Dcm DID table (`0x17A0E0`) and 87-entry writable DID table (`0x1B99F0`), confirming a **6-byte VW coding value at `DID 0x0600`** (`0x17A248`) that is **writable without `0x27` SecurityAccess** **[C]**.
- **Minimal Bench CAN Set Corroboration (`[C]` + `[X]`):** Pass 5 proved directly in `FUN_0007ea24` why **`0x040 Airbag_01` can be omitted completely** on the bench — corroborating community standalone bench runs (LRBen, openinverter thread t3529 on `5QE915681BQ` Cayenne PHEV charger) that charge with **only 4 CAN frames**: `0x191` (10 ms), `0x1A1` (100 ms), `0x3C0` (100 ms), and `0x503` (100 ms) **[C+X]**.

---

## 2. UDS Coding Mechanism (`DID 0x0600`) — What Can Be Coded Out

### 2.1 How `DID 0x0600` Works in Firmware `SW 0721` `[C]`
- **UDS Addressing:** Physical request `0x744` / response `0x7AE` on Bus 1 (FlexCAN_0, 500 kbit/s, `CTRL1 = 0x01BA0003`) **[C]**.
- **Read (`0x22 06 00`):** Handled via `FUN_0006ae68` (returns 6 bytes from RAM mirror **`0x400130E4..0x400130E9`**). Allowed in Extended (`0x03`), `0x4F`, Default (`0x01`), and `0x40` sessions (`rdSess = 0x1B`, `rdSec = 0x03`) **[C]**.
- **Write (`0x2E 06 00 <6 bytes>`):** Pre-check `0x04C724` -> `FUN_0004be4c(0x600)`; write handler `0x046FA4`.
  - **Session required:** Extended Diagnostic Session (`0x10 03`), `0x4F`, or `0x40` (`wrSess = 0x13` against session table `[0x03, 0x4F, 0x02, 0x01, 0x40]` @ `0x1BD9BC`) **[C]**.
  - **SecurityAccess (`0x27`) required?** **NO** — `wrSec = 0x03` (bit 0 = locked / no `0x27` allowed) **[C]**.
  - **VW WSC sequence precondition:** Must write `DID 0xF198` (6-byte Workshop Code, `wrSec = 0x03`) and optionally `DID 0xF199` (3-byte Date, `wrSec = 0x03`) first; if `0xF198` flag `*(r13 - 0x6CF8) == 0`, `0x046FA4` returns NRC `0x24` (*RequestSequenceError*) **[C]**.
  - **Firmware validation rule (`0x046FA4`):** Checks length `== 6` (else NRC `0x13`) and `(Byte2 >> 5) < 6` (else NRC `0x31`), writes 15 bytes (`6B WSC + 3B date + 6B coding`) to NvM via `FUN_000652ac(0x600, ..., 0x0F)`, and calls `FUN_000a45b4()` to reload **[C]**.

### 2.2 Confirmed Readers of `DID 0x0600` (`0x400130E4..0x400130E9`) in `SW 0721` `[C]`
32 functions in `FD_01` read the 6 coding bytes at `0x400130E4..0x400130E9` (either directly or through 1-bit getters `0x850d4..0x8763c` feeding the Simulink charge manager `FUN_00182ef8`):

| Coding Byte (RAM) | Key Readers Confirmed `[C]` | Observed Firmware Role |
|---|---|---|
| **Byte 0 (`0x400130E4`)** | `FUN_000a4fb8` (bits `0`, `3`, `4` -> `FUN_000561a0`, `FUN_00056174`), `FUN_00099844` (bit `0`), `FUN_000c7e38` (bit `2`), getters `0x850d4`..`0x85e80` | Hardware/variant feature flags & Simulink inputs **[C]**; exact ODX text labels **[U]** |
| **Byte 1 (`0x400130E5`)** | `FUN_0008763c` (bits `7:6`), `FUN_000880d8`, `FUN_00086470`, `FUN_00086494` | Variant / charge-manager flags into `FUN_00182ef8` **[C]**; ODX labels **[U]** |
| **Byte 2 (`0x400130E6`)** | **`FUN_00097170` (Wake-Up Chain!)** at `0x9755C`, `0x975B2`, `0x975E0`; **`FUN_000a45b4`** (bit `1` -> `FUN_00060234(1/0)`); `FUN_000a5698` | **Directly gates wake-up / NM behaviour** (`FUN_00097170`) and feature toggle `0x60234` **[C]**; bits `7:5` validated `< 6` **[C]** |
| **Byte 3 (`0x400130E7`)** | `FUN_0008618c`, `0x85b40` | Charge-manager input flags **[C]**; ODX labels **[U]** |
| **Byte 4 (`0x400130E8`)** | `FUN_0009cdb0`, `FUN_00090ea4`, `FUN_00085d4c`, `0x862a4`, `0x86618` | Charge-manager / comms config flags **[C]**; ODX labels **[U]** |
| **Byte 5 (`0x400130E9`)** | `FUN_0007aa94`, `FUN_0009cdb0`, `0x85c04..0x85fa8` | Charge-manager / comms config flags **[C]**; ODX labels **[U]** |

> **Practical Verdict:** Because `5QE915681` already charges standalone on a bench with **only 4 CAN frames** and **no coding changes required** **[C+X]**, you do **not** need to recode `DID 0x0600` for basic standalone EV-conversion charging. Read and archive your unit's stock 6-byte `0x22 06 00` value before experimenting with any coding bit **[I]**.

---

## 3. Standalone Bench Matrix — Mandatory vs Optional / Can Be Left Out

### 3.1 CAN RX Frames (Bus 1 = FlexCAN_0, 500 kbit/s Classic CAN)
Cross-checking **`5QE915681` SW `0721` firmware gating `[C]`** against **LRBen's standalone bench run on `5QE915681BQ` (7.2 kW Cayenne PHEV charger, openinverter thread t3529) `[X]`**:

| CAN ID & Name | E2E? | Firmware Gating Verdict `[C]` | LRBen `5QE915681BQ` Minimal Set `[X]` | What Happens if Omitted vs Invalid |
|---|---|---|---|---|
| **`0x503` (`HVK_01`)** | **YES** (DataID `0x1BA470`) | **MANDATORY** — `HVK_Status` (`36|3`) must be `1` with valid E2E CRC. **>510 ms timeout** or **2 consecutive CRC errors (latched)** drops safety enable `-0x5FF8 = 0` -> **blocks charging** (`FUN_0007ea24` / `FUN_001acb90`) **[C]** | **REQUIRED** (sent at **100 ms**) **[X]** | **Blocks charging** if missing or bad CRC **[C]** |
| **`0x3C0` (`Klemmen_Status_01`)** | No | **MANDATORY (wake / KL15)** — `bit 17|1` (`ZAS_Kl_15`) drives wake/sleep state machine `FUN_00097170`; Com RX timeout 2000 ms **[C]** | **REQUIRED** (sent at **100 ms**) **[X]** | Charger stays asleep or drops out of active state **[C]** |
| **`0x191` (`BMS_01`)** | No | **MANDATORY (HV pack state / setpoints)** — Com RX timeout 500 ms; feeds Simulink charge manager `FUN_00182ef8` **[C]** | **REQUIRED** (sent at **10 ms**) **[X]** | Com timeout after 500 ms; charger has no live BMS status/setpoint **[C+X]** |
| **`0x1A1` (`BMS_02`)** | No | **MANDATORY (HV pack limits / setpoints)** — Com RX timeout 500 ms; feeds Simulink charge manager `FUN_00182ef8` **[C]** | **REQUIRED** (sent at **100 ms**) **[X]** | Com timeout after 500 ms; charger has no live BMS limits **[C+X]** |
| **`0x040` (`Airbag_01`)** | **YES** (DataID `0x1BA410`) | **CAN BE LEFT OUT (OMITTED)!!** — In `FUN_0007ea24`, safety flag `-0x6299` defaults to `0x55` (OK) and `DAT_40007b5c` (`AB_Crash_Int`) defaults to `0`. Error counter `-0x7D6F` **only increments on `E2E_P02STATUS_WRONGCRC` (`0x02`)**, NOT on `NONEWDATA` (`0x01`) **[C]**. Sending `0x040` with bad CRCs (2×) or `AB_Crash_Int == 2` DOES abort charging (`0x77`) **[C]** | **OMITTED** (not needed!) **[X]** | **Charges normally if completely absent** **[C+X]**; **blocks charging** if sent with wrong CRC or crash flag = 2 **[C]** |
| **`0x578` (`BMS_DC_01`)** | **YES** (DataID `0x1BA440`) | **CAN BE LEFT OUT** — E2E errors only log DEM events `0xA7`/`0xA8` after 1000 ms debounce; **not gated** in `FUN_001acb90` **[C]** | **OMITTED** **[X]** | Logs DTCs only; does not block charging **[C+X]** |
| **`0x1B0000xx` (CanNm)** | No | **OPTIONAL if `0x3C0` + CP/PP wake is active** — `FUN_00097170` wakes on CanNm OR `0x3C0` KL15 OR hardware CP/PP plug-in **[C]**. Note: **`0x570` is confirmed absent** from `FD_01` **[C]** | **OMITTED** **[X]** | Recommended if unit does not wake from `0x3C0` alone **[X→bench]** |
| **`0x1F1` (`Kessy_11`, plug unlock)** | No | **CAN BE LEFT OUT** — bit `13|1` only used for plug-unlock permission **[C/I]** | **OMITTED** (LRBen noted socket-unlock commands never worked on his `681BQ` anyway) **[X]** | No effect on AC charging **[I+X]** |
| **All other RX frames** (`0x39D BMS_03`, `0x5A2 BMS_04`, `0x5CA BMS_07`, `0x509 BMS_10`, `0x2AE DCDC_01`, `0x5CD DCDC_03`, `0x0FD ESP_21`, `0x0A8 Motor_12`, etc.) | No | **CAN BE LEFT OUT** — Com RX timeouts (500–5000 ms) log DEM events only; not in the hard safety enable `FUN_001acb90` **[C]** | **OMITTED** **[X]** | Logs DTCs only; verify on bench for your exact HW/SW revision **[X→bench]** |

### 3.2 Hardware Preconditions
| Subsystem | Verdict | Firmware / Community Evidence | Bench Requirement |
|---|---|---|---|
| **KL30 (+12 V) & GND** | **MANDATORY** | Main power supply for MPC56xx + Cortex-M + DSPs + PIC16 **[C]** | 12.0–14.4 V bench supply |
| **HVIL Loop** | **MANDATORY** | Two HVIL loop pins on data connector **[X]**; monitored by hardware/secondary core **[I]** | Close/bridge the two HVIL pins on the LV connector |
| **HVDC Bus (HV+/HV-)** | **MANDATORY (before AC)** | Connect traction pack / HV DC sink before commanding AC charge **[I / X→bench]** | Pre-charged HV battery / bidirectional DC sink |
| **AC Mains (L1 / L2 / N / PE)** | **MANDATORY** | Two-phase charger (2× 16 A = ~7.2 kW; single-phase L1+N also works at ~3.6 kW **[X]**) | Connect L1+N (3.6 kW) or L1+L2+N (7.2 kW) |
| **Control Pilot (CP) & Proximity Pilot (PP)** | **MANDATORY (for EVSE AC)** | Hardware CP/PP wake supported in `FUN_00097170` **[C]**; CP/PP sensing resides in secondary cores (`FD_02`–`FD_05`) **[I]** | Standard IEC 61851 EVSE or bench CP/PP emulator **[X→bench]** |
| **Plug-Lock Actuator** | **BENCH-VERIFY** | Not gated in `FD_01` `FUN_001acb90`; LRBen reported socket-unlock commands never worked on `681BQ` yet unit charged standalone **[X]** | Verify whether your unit requires plug-lock switch feedback or charges open-circuit **[X→bench]** |
| **Coolant Loop** | **MANDATORY (for load)** | `LAD_02` (`0x67E`) requests cooling demand (`38|2`) at **10 °C / 30 °C / 60 °C** coolant thresholds **[C]** | Circulate coolant for sustained power; watch `0x564` byte 6 (`degC = raw - 40`) **[C]** |

---

## 4. Step-by-Step Standalone Bench Bring-Up Sequence `[C + X / X→bench]`

1. **Hardware Connections:**
   - Wire **KL30 (+12 V)**, **GND**, **HVIL loop closed**, and **Bus 1 (vehicle CAN, 500 kbit/s, 120 Ω termination)**.
   - Connect **HV+/HV-** to traction pack / HV DC sink (before AC).
   - Connect **AC mains** (L1+N or L1+L2+N, off initially) and **CP/PP** (EVSE or bench emulator).
2. **Start Minimal 4-Frame Bench CAN Set (500 kbit/s) `[C+X]`:**
   - **Every 10 ms:** `0x191` (`BMS_01`) with target HV voltage/current/status **[C+X]**.
   - **Every 100 ms:**
     - `0x3C0` (`Klemmen_Status_01`) with `ZAS_Kl_15` (`bit 17|1`) = `1` **[C+X]**.
     - `0x503` (`HVK_01`, **E2E CRC-8H2F** with DataID `0x1BA470`) with `HVK_Status` (`36|3`) = `1` **[C+X]**.
     - `0x1A1` (`BMS_02`) with pack limits **[C+X]**.
   - **Do NOT send `0x040` (`Airbag_01`)** unless you compute a valid E2E CRC with `AB_Crash_Int = 0` — leaving `0x040` completely off the bus is safer than sending an invalid CRC **[C]**.
   - *(Optional wake fallback: if your revision does not wake on `0x3C0` alone, add CanNm `0x1B000010` every 200 ms **[C / X→bench]**.)*
3. **Verify Charger TX Telemetry:**
   - Confirm `0x53C` (`HVLM_04`, 100 ms), `0x564` (`LAD_01`, 1000 ms standby -> **100 ms active**), `0x67E` (`LAD_02`, 1000 ms), and `0x565` (`LAD_03`, 100 ms) **[C]**.
   - Check `0x564`: HVDC voltage (`24|10`, 1 V/LSB), HVDC current (`34|10`, `0.2 A/LSB - 102 A`), temperature (`byte 6 - 40 °C`), mode (`12|3`) **[C]**.
4. **Energise AC & Enable Charging:**
   - Energise AC mains and assert EVSE CP State B → C.
   - Verify `0x564` transitions to 100 ms rate, AC voltage (`15|9`, 1 V/LSB) reads ~230 V, and HVDC current ramps smoothly **[C / X→bench]**.
5. **Safe Shutdown:**
   - Ramp current request to 0 A / drop CP to State B -> verify `0x564` HVDC current = 0 A -> open AC mains -> set `0x503` `HVK_Status = 0` -> drop `0x3C0` KL15 = `0` -> remove KL30.
