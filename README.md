# VW-OnBoard-Charger
Hacking and reverse engineering of the VW Onboard AC chargers to permit use in EV Conversion projects.

Charger #1 from a 2021 Seat Mii part number : 5QE915681BP

Data connector has +12v, GND, PT CAN, HYB CAN and two HVIL loop wires.

Two CAN busses running at 500kbps.

Sending 0x570 DLC8 0xFF 0x00 0x00 0x00 0x00 0x00 0x00 on PT CAN at 1 sec intervals wakes charger

Charger then sends data on Hybrid CAN interface.

ID 0x1BFE2204 on HYB CAN seems to contain HVDC voltage

ID 0x1BFE2206 on HYB CAN seems to contain AC Mains L1 - N voltage

ID 0x1BFE2207 on HYB CAN seems to contain AC Mains L2 - N voltage


Charger #2 From a Golf PHEV part number : 5QE915682AK

Two CAN busses running at 500kbps.

No wake up required.

20/11/22 : Added a very crude arduino due sketch to run the phev charger. Fails after a few seconds.

-Added CAN log from one such test.

-Video with details released soon.

29/11/22 : Arduino Due sketch updated. Now runs charger without errors.

https://vimeo.com/767048993

https://vimeo.com/773013251

## MLBevo firmware reverse engineering

Firmware reverse-engineering notes for the VW / Audi MLBevo onboard chargers are in [`MLBevo_Firmware_RE/`](MLBevo_Firmware_RE/).

- **[Bench Bring-Up Procedure, Blocker Audit & Code-Out Matrix (`OBC1` & `OBC2`)](MLBevo_Firmware_RE/BENCH_BRINGUP_PROCEDURE.md)** — HVIL, HVDC-before-AC sequencing, CAN/E2E watchdogs, `DID 0x0600` code-out matrix for `sw/mlbevo_coding_tool.py`, and step-by-step bring-up & shutdown checklist.
- **[Audi e-tron MLBevo `OBC1` `T60a` (`5Q0 906 379`) 60-Pin LV Connector Pinout Diagram (PNG)](MLBevo_Firmware_RE/Audi_etron_MLBevo_OBC1_T60a_Pinout.png)** / **[PDF](MLBevo_Firmware_RE/Audi_etron_MLBevo_OBC1_T60a_Pinout.pdf)** — mating-face view looking into the charger header, highlighting minimum bench pins and the 4-pin `OBC2` (`T60b`) subset.

### `5QE915684A` 11 kW `OBC1` (SW `1031`)

Folder: [`MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/`](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/)

The charger is clear of immobiliser, Component Protection, SFD and SecOC gates for standalone EV-conversion use.

- [Immobiliser check](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/01_IMMOBILISER_CHECK.md)
- [Bench CAN and CCS spec](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/02_BENCH_CAN_SPEC.md)
- [Limits and sensors](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/03_LIMITS_AND_SENSORS.md)
- [Audit notes and Dropbox/VW cross-check](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/04_AUDIT_NOTES.md)
- [Coding options (`DID 0x0600`)](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/05_CODING_OPTIONS.md)
- [DBC](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/vw_mlbevo_5qe915684a_11kw_obc1.dbc)

### `5QE915684` 22 kW `OBC2` (SW `0089`, Kostal `AX5` / `J1239`) & `9J1915681` Comparison

Folder: [`MLBevo_Firmware_RE/5QE915684_22kW_OBC2/`](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/)

Both the Kostal `5QE915684` `OBC2` (secondary 11 kW unit of the 22 kW dual-box MLBevo system — pure CAN-controlled over 4 LV pins with no CP/PP pilot, flap, or PLC wiring) and the Meta System `9J1915681` (Porsche Taycan / Audi e-tron GT single-box 22 kW charger) are clear of immobiliser, Component Protection, SFD, and SecOC gates for standalone EV-conversion use.

- [Immobiliser check](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/01_IMMOBILISER_CHECK.md)
- [Bench CAN spec (standalone & paired, E2E CRC-8-H2F)](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/02_BENCH_CAN_SPEC.md)
- [Coding options (`DID 0x0600`) and adaptations](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/03_CODING_AND_ADAPTATIONS.md)
- [Limits, sensors, and 3-pass audit log](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/04_LIMITS_SENSORS_AND_AUDIT.md)
- [`9J1915681` single-box 22 kW comparison](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/05_9J1915681_22KW_COMPARISON.md)
- [DBC](MLBevo_Firmware_RE/5QE915684_22kW_OBC2/MLBevo_OBC2_5QE915684.dbc)

## MQB firmware reverse engineering

Firmware reverse-engineering notes, DBCs, and standalone bench code-out / bring-up procedures for the VW MQB onboard chargers are in [`MQB_Firmware_RE/`](MQB_Firmware_RE/). Both units are clear of immobiliser, Component Protection, SecOC, and SFD gates for standalone EV-conversion use.

### `5QE915685` 3.3 kW DC / 3.6 kW AC Single-Phase PHEV Charger (SW `4635`, Kostal RH850)

Folder: [`MQB_Firmware_RE/5QE915685/`](MQB_Firmware_RE/5QE915685/)

- [Overview & quick-start](MQB_Firmware_RE/5QE915685/README.md)
- [Code-out matrix (`DID 0x0600`) & standalone bench bring-up](MQB_Firmware_RE/5QE915685/MQB_5QE915685_CODE_OUT_AND_BENCH_BRINGUP.md)
- [Bench CAN spec (38 RX / 15 TX IDs, all 17 E2E DataID tables)](MQB_Firmware_RE/5QE915685/MQB_5QE915685_BENCH_CAN_SPEC.md)
- [Limits, sensors & CP/PP/thermal thresholds](MQB_Firmware_RE/5QE915685/MQB_5QE915685_LIMITS_AND_SENSORS.md)
- [Audit passes (Passes 1–5)](MQB_Firmware_RE/5QE915685/MQB_5QE915685_AUDIT_PASSES.md)
- [DBC](MQB_Firmware_RE/5QE915685/vw_mqb_5qe915685.dbc)

### `5QE915681` 7.2 kW Two-Phase Charger (SW `0721`, MPC56xx VLE + Cortex-M0 + 2× C2000 DSP + PIC16)

Folder: [`MQB_Firmware_RE/5QE915681/`](MQB_Firmware_RE/5QE915681/)

- [Overview & quick-start](MQB_Firmware_RE/5QE915681/README.md)
- [Code-out matrix (`DID 0x0600`), 4-frame minimal CAN set & standalone bench bring-up](MQB_Firmware_RE/5QE915681/MQB_5QE915681_CODE_OUT_AND_BENCH_BRINGUP.md)
- [Bench CAN spec (FlexCAN 500 kbit/s, E2E DataIDs, Com/PduR timings)](MQB_Firmware_RE/5QE915681/MQB_5QE915681_BENCH_CAN_SPEC.md)
- [Limits and sensors](MQB_Firmware_RE/5QE915681/MQB_5QE915681_LIMITS_AND_SENSORS.md)
- [Audit passes (Passes 1–5)](MQB_Firmware_RE/5QE915681/MQB_5QE915681_AUDIT_PASSES.md)
- [Vehicle CAN DBC (Bus 1)](MQB_Firmware_RE/5QE915681/vw_mqb_5qe915681.dbc) / [Internal Bus 0 DBC](MQB_Firmware_RE/5QE915681/vw_mqb_5qe915681_bus0_internal.dbc)
