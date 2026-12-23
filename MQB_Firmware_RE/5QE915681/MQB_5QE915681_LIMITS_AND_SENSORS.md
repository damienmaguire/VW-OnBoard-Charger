# MQB OBC 5QE915681 — Limits and sensors

Evidence labels: **[C]** confirmed · **[I]** inferred · **[H]** hypothesis · **[U]** unknown · **[X]** external/community

Honest summary: this firmware package has **no diagnostic database** (no DID/DTC names, no strings), so most numeric limits are not stated in text. What is known comes from decoded CAN frames, community captures and the part naming.

## 1. Rating
| Item | Value | Evidence |
|---|---|---|
| Topology | Two-phase AC input (ODX layer EV_OBCTwoPhaseDT2AU736_002) | [C] ODX |
| Power class | ~7.2 kW (5QE915681BP in Seat Mii; BQ Cayenne; 682AK Golf PHEV) | [X] forum |
| AC limits | Charger max AC current is reported in 0x565 (byte 3 bits 0-6, 0.5 A steps, so up to 63.5 A raw range) | [X] Damien's capture; firmware layout [U] |
| AC cable (proximity pilot) limit | LAD_02 0x67E bits 32-34: 0 = 13 A, 1 = 20 A, 2 = 32 A, 3 = 63 A, 6 = init, 7 = failed | [C] layout, [X] values |
| HV DC voltage field | 10 bit, 1 V/bit → 0–1023 V representable | [C] width, [X] scale |
| HV DC current field | 10 bit, 0.2 A/bit, offset −102 A → −102…+102.6 A representable | [C] width, [X] scale |
| AC voltage field | 9 bit, 1 V/bit (0–511 V) | [C] width, [X] scale |
| Charger temperature | 8 bit, offset −40 °C (byte 6) | [C] position, [X] scale |
| Output voltage window (min/max HV) | Not found | [U] — likely calibration, set from BMS frames (BMS_xx, BMS_DC_01) |
| Bidirectional / V2L | No evidence in tables or messages | [U] |
| Integrated DC-DC | Receives DCDC_01 0x2AE and DCDC_03 0x5CD frames (RX names [X]) → it may be a combined unit | [I] |

## 2. Inputs the charger watches (RX, bench relevance)
- BMS data: 0x191 BMS_01, 0x1A1 BMS_02, 0x39D BMS_03, 0x5A2 BMS_04, 0x59E BMS_06, 0x5CA BMS_07, 0x509 BMS_10, **0x578 BMS_DC_01 (E2E)**, **0x503 HVK_01 (E2E)** [C IDs, X names]. These carry battery target current/voltage limits; exact fields [U].
- Safety: **0x040 Airbag_01 (E2E)** — crash status [H].
- Vehicle state: Klemmen_Status_01 0x3C0 (ignition state), Kessy_11 0x1F1, ZV_01/02 (central locking, probably plug-lock) [I].
- Time/range/climate frames (Uhrzeit BAP, Reichweite, Klima, Kombi, NavData) are likely for scheduled/pre-conditioned charging; probably optional on the bench [H].

## 3. Sensors
No sensor names are present. Candidate lookup tables in FD_01 (monotonic 16-bit curves), listed only as leads — **[U]/[H], not decoded**:

| Abs address | Length | Range | Possible use [H] |
|---|---|---|---|
| 0x1B8CB0 | 170 | 2953 → 240 | NTC temperature curve (falling) |
| 0x1B8E04 | 186 | 1336 → 1808 | another sensor/curve |
| 0x1B904E | 98 | 0 → 1023 | 10-bit ADC linearisation |
| 0x1BDAA4 / 0x1BDBA4 / 0x1BE26A | 128/128/129 | 0→25736 / 0→16384 / 16384→0 | sine/cosine tables (PFC/PLL phase tracking) |
| 0x1BE676, 0x1BE6B4, 0x1C100C, 0x1C104C | 30–32 | 500…2100, 0…1247 | derating curves |

Hardware sensing is split across the 5 processors, so many are not visible in FD_01 [I].

## 4. To measure on the bench [X needed]
Output V/I window, AC current vs PP value, derating start temperature, cycle times of 0x564/0x67E/0x53C, behaviour when E2E RX frames are missing, wake behaviour, whether 0x565/0x566 appear on this exact unit.
