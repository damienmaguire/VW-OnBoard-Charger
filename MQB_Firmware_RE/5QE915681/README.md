# VW MQB onboard charger 5QE915681 (SW 0721, build 2016-11-15) — bench CAN reverse-engineering

Task IIAN-118 · prepared 23 Dec 2026 (Europe/Dublin) by Ian · ISN Analysis Node · for Damien Maguire's open-source EV-conversion work (owned hardware, bench integration only).

Evidence labels: **[C]** confirmed from firmware bytes/code · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community source (not derived from this firmware)

## 1. First check: immobiliser / protection (presence only) — plain answer

| Question | Answer | Evidence |
|---|---|---|
| Immobiliser / ISN / EWS challenge-response in this charger? | **NO** | No such routine found. The only key-related input is `Kessy_11` (0x1F1, 2 bytes), a monitored RX message, probably used for plug-unlock permission [I]. |
| SecOC (authenticated CAN messages)? | **NO** | Only classic VW E2E: CRC-8 (poly 0x2F, "H2F") + 4-bit counter + DataID. Verified in code. [C] An integrity check, not a secret. |
| SFD (Schutz Fahrzeug-Diagnose)? | **Not applicable** | A 2016 firmware pre-dates SFD [I]. |
| Component Protection (CP)? | **Cannot tell from this firmware [U]** | No CP/KS strings or tables found; the diagnostic layer is not in the update package. The newer 684 family shows "KS_*" component-protection properties [X]. Community bench runs of 681BP/BQ/682AK show no CP gating [X]. |
| Would it stop standalone bench charging? | **No hard blocker identified [I]** — bench-verify [X→needed] | The unit expects a wake on the vehicle bus, HVIL loop, and valid periodic frames incl. three CRC/counter-protected RX messages (Airbag_01 0x040, BMS_DC_01 0x578, HVK_01 0x503). Whether it refuses to charge when those are missing/invalid is [U] until a bench test. |

Per your rules I stopped at presence: nothing on seed-key, 0x27, CP unlock or signature bypass was analysed or is provided.

## 2. What is in the package

- ODX `FL_5QE915681_0721.odx`: 5 flash data blocks, all **unencrypted/uncompressed** [C]; CRC32 per block matches the ODX. ECU layer: `EV_OBCTwoPhaseDT2AU736_002` (two-phase OBC) [C]. Programming precondition "Charge plug connected" [C].
- FD_01 (1.83 MB) = PowerPC e200 VLE main application, loaded at 0x40000 [I→C: pointer consistency]. FD_02 = Cortex-M0 Thumb (491 KB). FD_03/FD_04 = unidentified cores. FD_05 = PIC16 14-bit words (12 KB). So the charger is a **multi-processor** product (5 images) [I]. Only FD_01 was analysed in depth.
- No diagnostic database (DTCs, DIDs, coding) is in the ODX; no ASCII strings in the images [C].

## 3. Headline results

1. **Two CAN buses** in the firmware tables: bus index 1 is the vehicle-facing bus (carries the 0x564/0x67E/0x53C charger messages, NM 0x1B0000xx range, BAP, diag 0x744/0x7AE) and bus index 0 looks like an internal/inter-module bus (IDs 0x100-0x133, 0x500-0x552, 0x600-0x761) [I/H]. Which is PT-CAN vs Hybrid-CAN on the connector is [U]; bit rate is not in this block [U] (community: 500 kbit/s [X]).
2. **Six E2E-protected frames decoded bit-exactly** (layout [C], DataIDs [C]); 3 TX (0x53C, 0x564, 0x67E) and 3 RX (0x040, 0x578, 0x503).
3. **LAD_01 0x564 layout independently matches Damien's own bench observations** (AC voltage 9 bit @15, HVDC voltage 10 bit @24, current 10 bit @34 ×0.2−102, temperature byte 6 −40, mode 3 bit @12) [C+X].
4. **E2E algorithm = AUTOSAR CRC8H2F** over bytes 1..7, init 0xFF, then DataID[counter], final XOR 0xFF; the CRC table in flash equals the generated table [C]. Identical to the vw_crc_calc already in Damien's repo.
5. Full TX/RX tables (97 messages in the DBC).

## 4. Files

| File | What |
|---|---|
| MQB_5QE915681_BENCH_CAN_SPEC.md | Bus map, message tables, E2E spec, wake/HVIL/bench startup notes |
| MQB_5QE915681_LIMITS_AND_SENSORS.md | What is known/unknown about limits, sensors, cable (PP) limits, candidate lookup tables |
| MQB_5QE915681_AUDIT_PASSES.md | Pass 1 / 2 / 3 results and verification scripts' outcomes |
| vw_mqb_5qe915681.dbc | Bus-index-1 (vehicle-facing) DBC, 97 messages / 102 signals; loads with `cantools strict=True` |
| vw_mqb_5qe915681_bus0_internal.dbc | Bus-index-0 message skeleton (IDs + DLC only, no signals) |

Not decoded [U]: signal meanings of 40+ unnamed bit-fields, cycle times, bus bit timing, the wake mechanism, DC-DC / V2L / bidirectional features (no evidence of V2L).

Working files: /workspace/ian_mqb_occ/5QE915681/work (scripts build.py, verify1.py, validate.py, c2py.py, Ghidra project).
