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

### `5QE915684A` 11 kW `OBC1` (SW `1031`)

Folder: [`MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/`](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/)

The charger is clear of immobiliser, Component Protection, SFD and SecOC gates for standalone EV-conversion use.

- [Immobiliser check](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/01_IMMOBILISER_CHECK.md)
- [Bench CAN and CCS spec](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/02_BENCH_CAN_SPEC.md)
- [Limits and sensors](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/03_LIMITS_AND_SENSORS.md)
- [Audit notes and Dropbox/VW cross-check](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/04_AUDIT_NOTES.md)
- [Coding options (`DID 0x0600`)](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/05_CODING_OPTIONS.md)
- [DBC](MLBevo_Firmware_RE/5QE915684A_11kW_OBC1/vw_mlbevo_5qe915684a_11kw_obc1.dbc)

The 22 kW `5QE915684` `OBC2` analysis will go in `MLBevo_Firmware_RE/5QE915684_22kW_OBC2/`.
