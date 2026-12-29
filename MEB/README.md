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

---

## 5. Firmware / memory dump (experimental)

The `dump` command tries to read charger memory over UDS and save it to a `.bin` file, plus a `.json` file with the address, length, timestamp, part number (from `0xF187`), and which method worked.

> **Caveat:** reading firmware almost certainly needs UDS Security Access (`0x27`) and a valid key. The tool does **not** contain any seed/key algorithm. It can request the seed and send a key you already know (`--security-key`). If the charger refuses, the exact NRC is printed and anything that was read is still saved. A successful dump is not guaranteed.

Before each dump the tool reads the part number, switches to the extended session (`0x10 03`), and tries security access.

| Method | Services | Notes |
|---|---|---|
| `rmba` (default) | `0x23` ReadMemoryByAddress | Reads in blocks (default `0x100`). `--alfid auto` tries `0x44`, then `0x24`, then `0x14`. Stops cleanly on NRC `0x31`, `0x33`, `0x22`, `0x7E`/`0x7F`, and copes with `0x78` response pending. Partial dumps can be resumed by running the same command again. |
| `upload` | `0x35` RequestUpload, `0x36` TransferData, `0x37` RequestTransferExit | Uses the block size the charger gives in its `0x75` reply. |
| `auto` | `rmba`, then `upload` | Tries upload only if ReadMemoryByAddress returns nothing. |

`mem-probe` reads 16 bytes at a few addresses so you can see which areas answer before starting a long dump. With no address it tries a short list of generic candidate addresses, which are not confirmed for this charger.

Find readable areas first (turn `wake on` first if the charger is asleep):

```bash
python3 meb_obc_uds.py -i can0 --classic --wake mem-probe
```

```bash
python3 meb_obc_uds.py -i can0 --classic --wake mem-probe 00010000 08000000 80000000
```

Dump with ReadMemoryByAddress:

```bash
python3 meb_obc_uds.py -i can0 --classic --wake dump 00010000 1000 --out charger.bin
```

Dump with the upload method, security level `0x11`, and a known key:

```bash
python3 meb_obc_uds.py -i can0 --classic --wake dump 00010000 1000 --method upload --security-level 0x11 --security-key 12345678 --out charger_upload.bin
```

The same options work with `--dump`:

```bash
python3 meb_obc_uds.py -i can0 --classic --wake --dump --addr 0x00010000 --length 0x1000 --out charger.bin
```

Inside the interactive prompt: `dump 00010000 1000 --out charger.bin` and `mem-probe 00010000`.
