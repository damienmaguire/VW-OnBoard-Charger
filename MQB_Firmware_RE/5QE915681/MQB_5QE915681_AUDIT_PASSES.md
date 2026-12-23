# MQB OBC 5QE915681 — Audit passes (3 runs)

Evidence labels: **[C]** confirmed · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community

## Pass 1 — Discovery
- Unpacked ODX; 5 plain flash blocks; CRC32 of every block matches the ODX [C].
- Identified FD_01 as PowerPC e200 VLE, base 0x40000 (pointer self-consistency), SDA r2 = 0x1BAF00 (state-table fit) [C]. Set up Ghidra 12.2 with VLE language; seeded ~9,550 functions.
- Located TX list (0x1B56C8), RX descriptor table (0x1B5F20), RX filter list/masks (0x1B5420/0x1B5574), E2E descriptors (0x1BA410), CRC-8 table (0x1BD8B8) [C].
- Presence check (immobiliser/SecOC/SFD/CP): see README §1.

## Pass 2 — Deep decode
- E2E library: Protect/Check functions decompiled; CRC8H2F with DataID[counter]; descriptors for 6 frames [C].
- DataID tables matched to MLBevo "GenMsgPDUConstants" magic bytes from the openinverter forum: 0x53C, 0x564, 0x67E, 0x040, 0x578, 0x503 [C+X].
- Signal-level pack/unpack: for each of the six frames two independent decompiled routines were found (the RTE-field packer and the frame-level writer/reader). Both were converted to executable Python by an automatic translator (c2py.py) and compared.
- Correlation with community captures (Damien's VAG_phev_1.ino, e-Golf/Mii DBCs): 0x564 and 0x67E match bit-for-bit [X].

## Pass 3 — Independent re-verification (scripts in /work)
| Check | Result |
|---|---|
| Layout equivalence, packer vs frame writer/reader, 3000 random vectors per frame (verify1.py) | HVLM_04, LAD_01, LAD_02, Airbag_01, BMS_DC_01, HVK_01: **3000/3000 each, 0 mismatches** |
| Bit overlaps / coverage | 0 overlaps; all 64 bits accounted for in each frame (52 payload bits + 4-bit counter + 8-bit CRC) |
| CRC table in flash vs generated poly-0x2F table | identical; CRC8H2F check value 0xDF confirmed |
| Firmware table-driven CRC vs independent bitwise implementation | 20,000 random frames identical |
| TX/RX tables re-parsed from raw bytes in a separate script (build.py) | 37 bus-1 TX, 12 bus-0 TX, 59 bus-1 RX, 20 bus-0 RX; same as pass 1 |
| DBC load (cantools, strict mode: rejects overlaps/bad ranges) | OK: 97 messages, 102 signals (+33-message bus-0 skeleton) |
| DBC encode→decode round trip | 29,100 random frames, all signals exact |
| E2E demo: build frame, write CRC with DataID[counter], decode, recompute | all 16 counters for all 6 frames self-consistent |

## Residual risks / things not done
- 42+ signals unnamed; BMS_DC_01 31-bit field could be several signals [I].
- PDU→CAN-ID mapping beyond PDU 0x12 not resolved; layouts were matched to IDs via E2E DataIDs, which are exact, but I did not trace the scheduler [U].
- FD_02–FD_05 not analysed (FD_02 Thumb, FD_05 PIC16, FD_03/04 unidentified).
- No live bench validation: wake, cycle times, E2E-failure behaviour [X needed].
- Community info about 0x565 (and 0x566, absent from this firmware's TX table) came from other variants (682AK/HYB-CAN) and may not apply to 681 [I].
- Excluded by scope: immobiliser/ISN/seed-key/0x27/CP unlock — not analysed.
