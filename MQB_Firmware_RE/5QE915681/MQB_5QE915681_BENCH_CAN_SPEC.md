# MQB OBC 5QE915681 — Bench CAN specification (draft v1)

Evidence labels: **[C]** confirmed from firmware bytes/code · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community source (not derived from this firmware)

Source: FD_01 main application (PPC VLE), tables at absolute address = file offset + 0x40000. Table addresses: TX list 0x1B56C8, RX descriptor table 0x1B5F20, RX filter list 0x1B5420 (+masks 0x1B5574), E2E descriptors 0x1BA410, CRC table 0x1BD8B8.

## 1. Physical / bus assumptions
- Two CAN controllers (bus index 0 and 1) [C]. CAN HW bit-timing/driver code is **not in FD_01** [U] (probably boot/driver region not in this update). Community: both buses 500 kbit/s [X] (Damien's VW-OnBoard-Charger / VAG_phev_1.ino).
- 29-bit IDs appear with bit 31 set in the tables as a "extended" flag; DBC IDs below are the real 29-bit IDs [I].
- Wake: community says a frame 0x570 (8 bytes, FF 00…) every 1 s on the PT-CAN side wakes the 681BP/BQ; 682 does not need it [X]. 0x570 is **not** in the firmware tables → wake is probably hardware/bootloader level [I]. HVIL: two pins on the data connector (+12 V and ground) [X]; verify on the pinout before powering.
- Bus 1 vs PT-CAN/Hybrid-CAN mapping: [U]. Because 0x564/0x67E/0x565 are known from Damien's HYB-CAN capture and 0x17F00044/0x1B000044 from PT-CAN, and all of those appear on bus index 1, **one firmware bus carries both** or the firmware merges them [H]; bench-test.

## 2. Bench startup recipe (to be verified [X])
1. Supply 12 V (KL30) and HVIL loop per pin-out; HV DC output to a battery/load with precharge as appropriate.
2. Send wake 0x570 (if 681BP/BQ) every 1 s [X].
3. Send the three RX E2E frames with valid counter/CRC (see §4) and the other periodic RX messages (BMS_xx, Klemmen_Status_01 0x3C0 etc. — only the ones you need; which are mandatory is [U]).
4. Read charger state from 0x564 (mode field LAD_Mode: 0 standby, 1 AC charging, 3 DC, 4 precharge, 5 fail, 7 init [X]).
5. Cycle times are not in the firmware tables I decoded [U]; start at 10–100 ms and measure from a live unit.

## 3. Message tables (from firmware, [C] for ID/DLC/direction)

Names are [X] community/MLBevo naming matched by ID or DataID, not stored in the firmware.

### Bus index 1 — TX (OBC transmits)

| CAN ID | DLC | Known/likely name | Evidence |
|---|---|---|---|
| 0x7AE | 8 | diag response (to 0x744) | [C] table; name [X] |
| 0x1BFE2601 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE22FF (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2216 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2215 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2214 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2213 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2212 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2211 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2210 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE220A (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2209 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2208 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2207 (ext) | 8 | OBC_Input_L2 (Mii DBC) | [C] table; name [X] |
| 0x1BFE2206 (ext) | 8 | OBC_Input_L1 (Mii DBC) | [C] table; name [X] |
| 0x1BFE2205 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2204 (ext) | 8 | HVDC volts (forum) | [C] table; name [X] |
| 0x1BFE2203 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2202 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2201 (ext) | 8 | — | [C] table; name [U] |
| 0x1B000044 (ext) | 8 | (PT-CAN e-Golf DBC: OBC_Mes1) | [C] table; name [X] |
| 0x1A555515 (ext) | 8 | — | [C] table; name [U] |
| 0x1A55549D (ext) | 8 | — | [C] table; name [U] |
| 0x1A555491 (ext) | 8 | — | [C] table; name [U] |
| 0x1A555490 (ext) | 8 | — | [C] table; name [U] |
| 0x1A555457 (ext) | 8 | — | [C] table; name [U] |
| 0x67E | 8 | LAD_02 | [C] table; name [X] |
| 0x17FE0244 (ext) | 8 | — | [C] table; name [U] |
| 0x17FE0144 (ext) | 8 | — | [C] table; name [U] |
| 0x17F00044 (ext) | 8 | (PT-CAN e-Golf DBC: OBC_Mes2) | [C] table; name [X] |
| 0x1733FF30 (ext) | 8 | — | [C] table; name [U] |
| 0x17332510 (ext) | 8 | BAP_BatteryControl_FSG_01 | [C] table; name [X] |
| 0x17331102 (ext) | 8 | — | [C] table; name [U] |
| 0x565 | 8 | (OBC 0x565, community) | [C] table; name [X] |
| 0x564 | 8 | LAD_01 | [C] table; name [X] |
| 0x53C | 8 | HVLM_04 | [C] table; name [X] |
| 0x488 | 8 | — | [C] table; name [U] |

### Bus index 1 — RX (OBC listens, from RX descriptor table)

| CAN ID | DLC | Known/likely name | Evidence |
|---|---|---|---|
| 0x7DF | 8 | OBD functional req | [C] table; name [X] |
| 0x744 | 8 | diag request | [C] table; name [X] |
| 0x703 | 8 | — | [C] table; name [U] |
| 0x700 | 8 | — | [C] table; name [U] |
| 0x1BFE2600 (ext) | 8 | — | [C] table; name [U] |
| 0x1BFE2200 (ext) | 8 | — | [C] table; name [U] |
| 0x6B7 | 8 | Kombi_02 | [C] table; name [X] |
| 0x6B2 | 8 | — | [C] table; name [U] |
| 0x1A555522 (ext) | 8 | Klima_17 | [C] table; name [X] |
| 0x1A555517 (ext) | 8 | AWC_01 | [C] table; name [X] |
| 0x1A55548D (ext) | 2 | Klima_14 | [C] table; name [X] |
| 0x672 | 6 | — | [C] table; name [U] |
| 0x663 | 6 | NVEM_02 | [C] table; name [X] |
| 0x643 | 1 | Einheiten_01 | [C] table; name [X] |
| 0x641 | 8 | — | [C] table; name [U] |
| 0x17FC0244 (ext) | 8 | — | [C] table; name [U] |
| 0x17FC0144 (ext) | 8 | — | [C] table; name [U] |
| 0x5F7 | 7 | Reichweite_02 | [C] table; name [X] |
| 0x5F5 | 8 | Reichweite_01 | [C] table; name [X] |
| 0x5F0 | 3 | Dimmung_01 | [C] table; name [X] |
| 0x5E1 | 6 | Klima_Sensor_02 | [C] table; name [X] |
| 0x5CD | 8 | DCDC_03 | [C] table; name [X] |
| 0x1733FF20 (ext) | 8 | — | [C] table; name [U] |
| 0x17332502 (ext) | 8 | BAP_BatteryControl_ASG_03 | [C] table; name [X] |
| 0x17332501 (ext) | 8 | BAP_BatteryControl_ASG_02 | [C] table; name [X] |
| 0x17332500 (ext) | 8 | BAP_BatteryControl_ASG_01 | [C] table; name [X] |
| 0x17331110 (ext) | 8 | BAP_Uhrzeit_FSG_01 | [C] table; name [X] |
| 0x5CA | 8 | BMS_07 | [C] table; name [X] |
| 0x5AC | 6 | HVEM_02 | [C] table; name [X] |
| 0x5A2 | 8 | BMS_04 | [C] table; name [X] |
| 0x59E | 3 | BMS_06 | [C] table; name [X] |
| 0x59A | 8 | MSG_TME_01 | [C] table; name [X] |
| 0x585 | 4 | — | [C] table; name [U] |
| 0x583 | 3 | ZV_02 | [C] table; name [X] |
| 0x578 | 8 | BMS_DC_01 | [C] table; name [X] |
| 0x577 | 8 | TME_09 | [C] table; name [X] |
| 0x55F | 2 | TME_10 | [C] table; name [X] |
| 0x55D | 3 | TME_11 | [C] table; name [X] |
| 0x556 | 5 | Motor_31 | [C] table; name [X] |
| 0x552 | 8 | HVEM_05 | [C] table; name [X] |
| 0x521 | 1 | — | [C] table; name [U] |
| 0x509 | 5 | BMS_10 | [C] table; name [X] |
| 0x503 | 8 | HVK_01 | [C] table; name [X] |
| 0x3D1 | 1 | — | [C] table; name [U] |
| 0x3D0 | 1 | — | [C] table; name [U] |
| 0x3C0 | 4 | Klemmen_Status_01 | [C] table; name [X] |
| 0x3BE | 8 | Motor_14 | [C] table; name [X] |
| 0x39D | 7 | BMS_03 | [C] table; name [X] |
| 0x391 | 8 | OBD_01 | [C] table; name [X] |
| 0x37C | 8 | EM1_HYB_11 | [C] table; name [X] |
| 0x2B1 | 8 | MSG_TME_02 | [C] table; name [X] |
| 0x2AE | 8 | DCDC_01 | [C] table; name [X] |
| 0x1F1 | 2 | Kessy_11 | [C] table; name [X] |
| 0x1A2 | 8 | ESP_15 | [C] table; name [X] |
| 0x1A1 | 6 | BMS_02 | [C] table; name [X] |
| 0x191 | 8 | BMS_01 | [C] table; name [X] |
| 0x184 | 8 | ZV_01 | [C] table; name [X] |
| 0x131 | 4 | Motor_Hybrid_03 | [C] table; name [X] |
| 0x0FD | 8 | — | [C] table; name [U] |

### Bus index 0 — TX (OBC transmits)

| CAN ID | DLC | Known/likely name | Evidence |
|---|---|---|---|
| 0x577 | 8 | TME_09 | [C] table; name [X] |
| 0x576 | 8 | — | [C] table; name [U] |
| 0x575 | 8 | — | [C] table; name [U] |
| 0x527 | 8 | — | [C] table; name [U] |
| 0x526 | 8 | — | [C] table; name [U] |
| 0x525 | 8 | — | [C] table; name [U] |
| 0x760 | 8 | — | [C] table; name [U] |
| 0x750 | 8 | — | [C] table; name [U] |
| 0x700 | 8 | — | [C] table; name [U] |
| 0x600 | 8 | — | [C] table; name [U] |
| 0x101 | 6 | — | [C] table; name [U] |
| 0x100 | 6 | — | [C] table; name [U] |
| 0x003 | 0 | — | [C] table; name [U] |

### Bus index 0 — RX (OBC listens, from RX descriptor table)

| CAN ID | DLC | Known/likely name | Evidence |
|---|---|---|---|
| 0x761 | 8 | — | [C] table; name [U] |
| 0x751 | 8 | — | [C] table; name [U] |
| 0x701 | 8 | — | [C] table; name [U] |
| 0x6FF | 4 | — | [C] table; name [U] |
| 0x6FE | 8 | — | [C] table; name [U] |
| 0x601 | 8 | — | [C] table; name [U] |
| 0x552 | 5 | HVEM_05 | [C] table; name [X] |
| 0x551 | 5 | — | [C] table; name [U] |
| 0x550 | 4 | — | [C] table; name [U] |
| 0x502 | 3 | — | [C] table; name [U] |
| 0x501 | 8 | — | [C] table; name [U] |
| 0x500 | 8 | — | [C] table; name [U] |
| 0x133 | 8 | — | [C] table; name [U] |
| 0x132 | 8 | — | [C] table; name [U] |
| 0x131 | 2 | Motor_Hybrid_03 | [C] table; name [X] |
| 0x130 | 7 | — | [C] table; name [U] |
| 0x123 | 3 | — | [C] table; name [U] |
| 0x122 | 7 | — | [C] table; name [U] |
| 0x121 | 7 | — | [C] table; name [U] |
| 0x120 | 7 | — | [C] table; name [U] |


Notes: the RX descriptor table has no entry for 0x040 (Airbag_01), but 0x040 is in the RX filter list and has an E2E RX instance (DataID 0x40) [C] → treated as RX, DLC 8. The filter list also holds 0xA8 (Motor_12), 0x110/0x111 and 0x96A955EB (BMS_09) [C] with no descriptor entry [U]. 0x38B (e-Golf OBC_Mes1) is **not** produced by this firmware [C].

## 4. E2E (message integrity) specification [C]

Algorithm (FUN_000A3180/000A3204/000A3280 in FD_01):
- CRC-8, poly 0x2F, init 0xFF, no reflection, final XOR 0xFF (AUTOSAR CRC8H2F; check "123456789" → 0xDF).
- CRC input: bytes 1..7, then one extra byte = DataID[counter] (16-entry table); result in byte 0.
- Counter: low nibble of byte 1, increments mod 16 (0..15, 0xF wraps to 0).
- Receiver check reports distinct statuses for CRC error / repeated / counter jump (statuses 0x08/0x10/0x20/0x40/0x02/0x04) [C]; consequence of an error on charging behaviour is [U].

In plain terms: it is a checksum that stops garbled frames, like a parity check. The "DataID" table is not a password — it is a constant that is public in VW/MLBevo documentation, and the values found here match the forum list.

| Frame | Dir | DataID (16 entries) | Firmware descriptor |
|---|---|---|---|
| HVLM_04 0x53C | TX | 8E F9 E1 2E 83 34 D0 F1 AA 2C BB 81 17 60 11 37 | 0x1BA410 |
| LAD_01 0x564 | TX | 0x24 ×16 | 0x1BA424 |
| LAD_02 0x67E | TX | 0x25 ×16 | 0x1BA438 |
| Airbag_01 0x040 | RX | 0x40 ×16 | 0x1BA44C |
| BMS_DC_01 0x578 | RX | 0x48 ×16 | 0x1BA460 |
| HVK_01 0x503 | RX | ED D6 96 63 A5 12 D5 9A 1E 0D 24 CD 8C A6 2F 41 | 0x1BA474 |

Python (bench helper, integrity only):
```python
def crc8h2f_frame(frame8, dataid_table):
    cnt = frame8[1] & 0xF
    c = 0xFF
    for b in frame8[1:8]:
        c ^= b
        for _ in range(8): c = ((c<<1)^0x2F)&0xFF if c&0x80 else (c<<1)&0xFF
    c ^= dataid_table[cnt]
    for _ in range(8): c = ((c<<1)^0x2F)&0xFF if c&0x80 else (c<<1)&0xFF
    return c ^ 0xFF
```
(Equivalent to the table-driven firmware routine; tested on 20,000 random frames.)

## 5. Decoded signal layouts [C] (verified two ways, see audit doc)

Bit numbering: DBC Intel (little-endian), start = LSB. Names starting `_S<start>_<len>` are layout-exact but unnamed [U]; semantics marked [X] come from Damien's captures.

#### HVLM_04 (0x53C, TX, DLC 8)

| Signal | Start|Len (Intel) | Scale/offset | Meaning / evidence |
|---|---|---|---|
| HVLM_04_CRC | 0\|8 | 1 / 0  | [C] E2E CRC8H2F byte0 |
| HVLM_04_BZ | 8\|4 | 1 / 0  | [C] E2E 4-bit counter |
| HVLM_04_S12_3 | 12\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S15_1 | 15\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S16_9 | 16\|9 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S25_1 | 25\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S26_1 | 26\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S27_2 | 27\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S29_3 | 29\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S32_2 | 32\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S34_2 | 34\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S36_2 | 36\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S38_3 | 38\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S41_3 | 41\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S44_2 | 44\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S46_5 | 46\|5 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S51_2 | 51\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S53_3 | 53\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVLM_04_S56_8 | 56\|8 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |

#### LAD_01 (0x564, TX, DLC 8)

| Signal | Start|Len (Intel) | Scale/offset | Meaning / evidence |
|---|---|---|---|
| LAD_01_CRC | 0\|8 | 1 / 0  | [C] E2E CRC8H2F byte0 |
| LAD_01_BZ | 8\|4 | 1 / 0  | [C] E2E 4-bit counter |
| LAD_Mode | 12\|3 | 1 / 0  | [X] community: 0 standby,1 AC chg,3 DC chg,4 precharge,5 fail,7 init |
| LAD_ACVoltage | 15\|9 | 1 / 0 V | [X] community: 9-bit AC voltage, Damien VAG_phev_1.ino (bytes[2]*2) |
| LAD_HVDCVoltage | 24\|10 | 1 / 0 V | [X] community: 10-bit HVDC volts (ino + e-Golf DBC 24/10) |
| LAD_HVDCCurrent | 34\|10 | 0.2 / -102 A | [X] community: (raw*0.2)-102 |
| LAD_01_S44_2 | 44\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_01_S46_2 | 46\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_Temperature | 48\|8 | 1 / -40 degC | [X] community: byte6 - 40 |
| LAD_PowerLoss_raw | 56\|8 | 1 / 0  | [X] community says power-loss in byte 7; scaling unknown [U] |

#### LAD_02 (0x67E, TX, DLC 8)

| Signal | Start|Len (Intel) | Scale/offset | Meaning / evidence |
|---|---|---|---|
| LAD_02_CRC | 0\|8 | 1 / 0  | [C] E2E CRC8H2F byte0 |
| LAD_02_BZ | 8\|4 | 1 / 0  | [C] E2E 4-bit counter |
| LAD_02_S12_1 | 12\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S13_1 | 13\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S14_1 | 14\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S15_1 | 15\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S16_9 | 16\|9 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S25_7 | 25\|7 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_PPLimit | 32\|3 | 1 / 0  | [X] community: 0=13A 1=20A 2=32A 3=63A 6=init 7=fail (charge-cable limit) |
| LAD_02_S35_1 | 35\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S36_1 | 36\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S37_1 | 37\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S38_2 | 38\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S40_17 | 40\|17 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S57_2 | 57\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S59_3 | 59\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S62_1 | 62\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| LAD_02_S63_1 | 63\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |

#### Airbag_01 (0x040, RX, DLC 8)

| Signal | Start|Len (Intel) | Scale/offset | Meaning / evidence |
|---|---|---|---|
| Airbag_01_CRC | 0\|8 | 1 / 0  | [C] E2E CRC8H2F byte0 |
| Airbag_01_BZ | 8\|4 | 1 / 0  | [C] E2E 4-bit counter |
| Airbag_01_S12_4 | 12\|4 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S16_1 | 16\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S17_1 | 17\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S18_1 | 18\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S19_1 | 19\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S20_1 | 20\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S21_3 | 21\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S24_1 | 24\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S25_1 | 25\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S26_1 | 26\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S27_1 | 27\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S28_1 | 28\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S29_1 | 29\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S30_2 | 30\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S32_1 | 32\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S33_1 | 33\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S34_2 | 34\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S36_2 | 36\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S38_1 | 38\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S39_1 | 39\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S40_1 | 40\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S41_1 | 41\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S42_3 | 42\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S45_2 | 45\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S47_6 | 47\|6 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S53_2 | 53\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S55_2 | 55\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| Airbag_01_S57_7 | 57\|7 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |

#### BMS_DC_01 (0x578, RX, DLC 8)

| Signal | Start|Len (Intel) | Scale/offset | Meaning / evidence |
|---|---|---|---|
| BMS_DC_01_CRC | 0\|8 | 1 / 0  | [C] E2E CRC8H2F byte0 |
| BMS_DC_01_BZ | 8\|4 | 1 / 0  | [C] E2E 4-bit counter |
| BMS_DC_01_S12_2 | 12\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| BMS_DC_01_S14_10 | 14\|10 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| BMS_DC_01_S24_9 | 24\|9 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| BMS_DC_01_S33_31 | 33\|31 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |

#### HVK_01 (0x503, RX, DLC 8)

| Signal | Start|Len (Intel) | Scale/offset | Meaning / evidence |
|---|---|---|---|
| HVK_01_CRC | 0\|8 | 1 / 0  | [C] E2E CRC8H2F byte0 |
| HVK_01_BZ | 8\|4 | 1 / 0  | [C] E2E 4-bit counter |
| HVK_01_S12_1 | 12\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S13_3 | 13\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S16_8 | 16\|8 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S24_3 | 24\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S27_3 | 27\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S30_3 | 30\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S33_3 | 33\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S36_3 | 36\|3 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S39_2 | 39\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S41_1 | 41\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S42_1 | 42\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S43_2 | 43\|2 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S45_1 | 45\|1 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |
| HVK_01_S46_18 | 46\|18 | 1 / 0  | [C] layout verified from firmware pack/unpack; meaning unknown [U] |


Notes
- BMS_DC_01 0x578: the firmware reads bytes 4–7 as one 31-bit word (start 33, len 31). It may in truth be several signals the RTE glued together [I]; kept as one.
- HVK_01 0x503 (high-voltage battery contactor/status-type message) has 16 small fields; meanings [U].
- Airbag_01 0x040: 28 single-/multi-bit flags; the charger probably only uses crash-status bits to open contactors [H].

## 6. Other bus-index-1 messages
- 0x1BFE22xx (0x01–0x16, 0xFF) and 0x1BFE2601: 18 TX frames, DLC 8 — a block of charger status/measurement frames. [X] Mii DBC: 0x1BFE2206/2207 = AC voltage L1/L2 (byte 2); forum: 0x1BFE2204 = HVDC volts. Rest [U].
- 0x1B000044 (flag 0x88), 0x17F00044, 0x17FE0144, 0x17FE0244, 0x1A555457/90/91/9D/15, 0x17331102, 0x17332510, 0x17333F30 (0x9733ff30), 0x488, 0x565: TX, content [U] except those marked [X] in the DBC.
- BAP (0x1733xxxx) is VW's bus protocol for infotainment/charging menus [I].
- Diagnostics: request 0x744 → response 0x7AE (UDS, ISO-TP) [I]; OBD functional 0x7DF RX [C]; also 0x700/0x703 RX on bus 1 [C].

## 7. Bus index 0 (internal) [H]
TX: 0x100, 0x101 (DLC 6), 0x525–0x527, 0x575–0x577, 0x600, 0x700, 0x750, 0x760. RX: 0x120–0x123, 0x130–0x133, 0x500–0x502, 0x550–0x552, 0x601, 0x6FE/0x6FF, 0x701, 0x751, 0x761. The 0x6xx/0x7xx request/response pairs look like diagnostic/boot-loader style channels to sub-controllers (the package has 5 images) [H]. Not needed for bench charging if the unit is left intact.
