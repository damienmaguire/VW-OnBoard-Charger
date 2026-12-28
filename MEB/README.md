# VW MEB ID.3 Charger — Bench UDS Tool

`meb_obc_uds.py` talks to a VW MEB ID.3 onboard charger (`1EA915684xx`, diag address `0xC6`) on the bench over SocketCAN using UDS. It uses standard Python 3 only — nothing to install.

- **Default charger UDS IDs:** `0x744` (request) -> `0x7AE` (response), 11-bit.
- **Bus mode:** supports both CAN-FD (500 kbit/s nominal / 2 Mbit/s data) and classic CAN (500 kbit/s).

---

## 1. Bring up the CANable

**CANable 2.0 (CAN-FD, `gs_usb` / candleLight FD firmware):**

```bash
sudo ip link set can0 down
```

```bash
sudo ip link set can0 up type can bitrate 500000 dbitrate 2000000 fd on
```

**Classic CANable (500 kbit/s, `gs_usb` firmware):**

```bash
sudo ip link set can0 up type can bitrate 500000
```

**CANable with slcan firmware (`/dev/ttyACM0`):**

```bash
sudo slcand -o -c -s6 /dev/ttyACM0 can0
```

```bash
sudo ip link set up can0
```

---

## 2. Run the tool

Open the interactive prompt:

```bash
python3 meb_obc_uds.py -i can0
```

Or run a single command and exit:

```bash
python3 meb_obc_uds.py -i can0 id
```

To force classic 8-byte CAN frames (e.g. classic CANable or classic bus):

```bash
python3 meb_obc_uds.py -i can0 --classic
```

---

## 3. Useful commands

Inside the `obc>` prompt (or passed on the command line):

| Command | What it does |
|---|---|
| `scan` | Listens for bus traffic and probes for the charger's UDS address |
| `id` | Reads part number, software/hardware version, serial, ASAM/ODX ID |
| `meas` | Reads common charger measurement DIDs |
| `dtcs` | Reads fault codes and decodes status bits |
| `clear-dtcs` | Clears fault codes (asks for confirmation; `--yes` in one-shot mode) |
| `read <DID>` | Reads one or more hex DIDs (e.g. `read F187 103D`) |
| `scan-dids <start> <end>` | Scans a hex DID range; add `--out dids.json` or `--out dids.csv` to save |
| `session <default\|extended\|programming>` | Switches UDS diagnostic session |
| `keepalive on\|off` | Sends TesterPresent (`3E 80`) every 2 s to keep a session open |
| `wake on\|off` | Sends KL15 wake (`0x3C0`) every 100 ms if the charger sleeps on the bench |
| `raw <hex>` | Sends any raw UDS request (e.g. `raw 22 F1 87`) |
| `sniff [seconds]` | Shows all CAN IDs and latest payloads on the bus |
| `mode fd\|classic` | Switches between CAN-FD and classic 8-byte frames while running |
| `target <tx> <rx>` | Changes the UDS TX/RX CAN IDs if needed |
| `quit` | Exits cleanly |

---

## 4. Quick bench checklist

1. Connect 12 V, GND, CAN-H, CAN-L, and a 120 ohm termination resistor.
2. Bring up `can0` and run `python3 meb_obc_uds.py -i can0`.
3. Try `scan` and `id`.
4. If the charger doesn't reply, try `wake on` and then `scan`, or `mode classic` and then `scan`.
