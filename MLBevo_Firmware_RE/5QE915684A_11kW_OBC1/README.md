# VW / Audi MLBevo 11 kW Onboard Charger `5QE915684A` (SW `1031`, `OBC1`)

Source: `FL_5QE915684A_1031_OBC1__S.odx` (Kostal, Renesas RH850/F1K).

Evidence tags: **[C]** confirmed from firmware, or confirmed in both firmware and Damien's reference files; **[I]** inferred; **[U]** unverified; **[X]** KMatrix / VCDS / sketch label; **[O]** observed in `Etron_chg_onown1.csv`.

## Verdict

**Immobiliser / Component Protection / SFD / SecOC: CLEAR.** No blocking security gate was found for standalone EV-conversion use. See [01_IMMOBILISER_CHECK.md](01_IMMOBILISER_CHECK.md).

The 22 kW `5QE915684` `OBC2` results are intended to sit beside this folder as `MLBevo_Firmware_RE/5QE915684_22kW_OBC2/`.

## Files

| File | Content |
|---|---|
| [01_IMMOBILISER_CHECK.md](01_IMMOBILISER_CHECK.md) | Immobiliser, Component Protection, SFD and SecOC check |
| [02_BENCH_CAN_SPEC.md](02_BENCH_CAN_SPEC.md) | Bench CAN spec, E2E checksums, AC bring-up and CCS DC charging |
| [03_LIMITS_AND_SENSORS.md](03_LIMITS_AND_SENSORS.md) | Limits, sensors and telemetry scaling |
| [04_AUDIT_NOTES.md](04_AUDIT_NOTES.md) | Three firmware audit passes plus the Dropbox/VW reference cross-check |
| [05_CODING_OPTIONS.md](05_CODING_OPTIONS.md) | UDS Long Coding `DID 0x0600`, cross-checked against VCDS labels |
| [vw_mlbevo_5qe915684a_11kw_obc1.dbc](vw_mlbevo_5qe915684a_11kw_obc1.dbc) | Strict-validated DBC: 27 messages, 293 signals |

## Cross-check notes

Signal names in the DBC follow the MLBevo HCAN KMatrix where the bit positions match. Bit layouts and E2E DataID lists come from this firmware image.

- `0x564` HVDC current decodes as `0.2 A/LSB` with offset `-102`. Firmware packs `(sum >> 1) + 510`.
- `0x191` bit 24..35 is actual battery voltage `BMS_IstSpannung` at `0.25 V/LSB`, not a separate charger target.
- Long Coding Byte 6 Bit 0 is not the OBC1/OBC2 table selector. In SW 1031 the OBC2 tables are selected when the runtime variant byte equals 3.
- `Charger_Workedits.ino` uses a different `0x191` E2E DataID list from this firmware, and sends `0x3C0` as DLC 8. Firmware and HCAN use DLC 4 for `0x3C0`. OBC1 does not E2E-check `0x191`.
