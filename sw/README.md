# VW/Audi MLBevo Charger Tools

Simple Python 3 tools for talking to VW/Audi MLBevo onboard chargers on the bench without ODIS, VCDS, or PIWIS.

- **OBC1 (default):** `5QE915684A` / `5QE915684B` (11 kW, 11-bit UDS `0x744` / `0x7AE`)
- **OBC2 (`--profile obc2`):** `5QE915684` (22 kW secondary AC slave, 29-bit UDS `0x17FC00C6` / `0x17FE00C6`)

Linux SocketCAN needs **no extra packages**. For PCAN via `python-can`, install `python-can` and add `--backend pcan --channel PCAN_USBBUS1` to any command.

---

## 1. Bring up CAN (500 kbit/s)

```bash
sudo ip link set can0 up type can bitrate 500000
```

---

## 2. Coding & diagnostics (`mlbevo_coding_tool.py`)

Read charger ID and part number:

```bash
python3 mlbevo_coding_tool.py -i can0 info
```

Read and decode the 10-byte Long Coding (`DID 0x0600`):

```bash
python3 mlbevo_coding_tool.py -i can0 read-coding
```

Back up coding and adaptations to a JSON file before changing anything:

```bash
python3 mlbevo_coding_tool.py -i can0 backup obc_backup.json
```

Preview EV-conversion coding changes without writing (`--dry-run`):

```bash
python3 mlbevo_coding_tool.py -i can0 ev-preset --ac-current 16 --dry-run
```

OBC1 `ev-preset` options: `--minimal-bench` clears unused flap, lock, PLC/PnC, resistor and button bits (OBC1 only); `--disable-local-hvil` / `--enable-local-hvil` set Byte 4 bit 6 (bench only, HVIL is a safety circuit).

Read or clear fault codes:

```bash
python3 mlbevo_coding_tool.py -i can0 dtcs
```

```bash
python3 mlbevo_coding_tool.py -i can0 clear-dtcs
```

For **OBC2**, add `--profile obc2` to any command, for example:

```bash
python3 mlbevo_coding_tool.py --profile obc2 -i can0 read-coding
```

> **Note:** Writing `DID 0x0600` requires `0x27` Security Access on top of extended session (`0x10 03`). Add `--login` to try the common VAG login codes, or `--login-code <decimal>` to try one code. If you already know the key bytes, use `--security-key <hex>` (and `--security-level`, default `0x01`). `request-seed` only reads the seed and sends no key. Login attempts stop at once if the charger reports a lockout (`0x36`) or a required delay (`0x37`). Reads, backups, and DTC commands work without security access.

---

## 3. Bench telemetry & AC / CCS testing (`mlbevo_bench_tool.py`)

Listen-only live telemetry (sends nothing):

```bash
python3 mlbevo_bench_tool.py -i can0 monitor
```

Standalone **OBC1** AC bench bring-up (example: 380 V target, 10 A limit):

```bash
python3 mlbevo_bench_tool.py -i can0 ac-bench --voltage 380 --current 10
```

Standalone **OBC2** AC slave bring-up (example: 380 V max, 10 A total DC, 16 A per AC phase):

```bash
python3 mlbevo_bench_tool.py --profile obc2 -i can0 ac-bench --voltage 380 --current 10 --ac-current 16
```

**OBC1** CCS DC bench test (add `--log ccs.csv` to save telemetry):

```bash
python3 mlbevo_bench_tool.py -i can0 ccs-bench --voltage 380 --current 10 --log ccs.csv
```

Press **Ctrl+C** at any time for a safe stop (ramps current to 0, disables charging, and turns KL15 off).

---

## 4. Safety notes

- High voltage output (220–470 V DC on OBC1, 250–450 V DC on OBC2) — use proper HV isolation and PPE.
- 12 V supply (KL30) must be 9–17 V.
- The charger is liquid cooled — do not run above 1 kW without coolant flow.
- These tools have been tested against simulated chargers and validated DBCs (`dbc/`), not yet on live hardware.
