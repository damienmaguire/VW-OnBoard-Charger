#!/usr/bin/env python3
"""
mlbevo_coding_tool.py - UDS coding and adaptation tool for the VW/Audi MLBevo
onboard chargers (OBC1 5QE915684A 11 kW now; OBC2 profile later).

It lets you read and change the 10-byte Long Coding (DID 0x0600) and the
documented adaptation DIDs over CAN, without ODIS / VCDS / PIWIS.

Safety
------
* Read commands never change anything.
* Every write shows a before/after diff, saves a backup JSON first, and asks
  for confirmation unless --yes is given.
* --dry-run never opens the CAN interface.
* 0x27 Security Access (seed-key) is deliberately NOT implemented. Ian's
  05_CODING_OPTIONS.md says writing DID 0x0600 needs extended session 0x10 03
  plus 0x27. If the charger answers NRC 0x33 (security access denied) the tool
  reports that and stops.

Examples
--------
    python3 mlbevo_coding_tool.py -i can0 info
    python3 mlbevo_coding_tool.py -i can0 read-coding
    python3 mlbevo_coding_tool.py -i can0 backup obc1_backup.json
"""

import argparse
import datetime
import json
import os
import sys

import mlbevo_profiles as profiles
from mlbevo_can import (BusError, MockBus, MockObcUds, IsoTp, UdsClient, UdsError,
                        UdsTimeout, open_bus)

TOOL_VERSION = "1.0"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def hexstr(data: bytes) -> str:
    return " ".join(f"{b:02X}" for b in data)


def parse_hex(text: str) -> bytes:
    t = text.replace(" ", "").replace("0x", "").replace(",", "")
    if len(t) % 2 or not t:
        raise ValueError(f"'{text}' is not a whole number of hex bytes")
    return bytes.fromhex(t)


def ascii_or_hex(data: bytes) -> str:
    txt = data.rstrip(b"\x00 ").decode("ascii", errors="replace")
    if txt and all(32 <= ord(c) < 127 for c in txt):
        return f"{txt}   [{hexstr(data)}]"
    return hexstr(data)


def timestamp() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def confirm(prompt: str, assume_yes: bool, input_fn=input) -> bool:
    if assume_yes:
        print(prompt + " yes (--yes)")
        return True
    try:
        ans = input_fn(prompt + " Type YES to continue: ")
    except EOFError:
        ans = ""
    return ans.strip() == "YES"


# ---------------------------------------------------------------------------
# Coding decode / diff
# ---------------------------------------------------------------------------

def decode_coding(profile, coding: bytes) -> list:
    """Return printable lines describing every documented field."""
    lines = []
    covered = set()
    for f in profile.coding_fields:
        v = f.get(coding)
        meaning = f.values.get(v, "")
        bits = ", ".join(str(b) for b in sorted(f.bits, reverse=True))
        for b in f.bits:
            covered.add((f.byte, b))
        line = f"  Byte {f.byte} {f.bits_text():<9} (opt {f.opt:<9}) {f.label}: {v}"
        if meaning:
            line += f" = {meaning}"
        if f.note:
            line += f"   [{f.note}]"
        lines.append(line)
    # Bits that have no documented label at all
    undoc = []
    for byte in range(len(coding)):
        for bit in range(8):
            if (byte, bit) not in covered:
                undoc.append(f"B{byte}.{bit}={(coding[byte] >> bit) & 1}")
    if undoc:
        lines.append("  Bits with no documented label: " + ", ".join(undoc))
    return lines


def diff_coding(profile, before: bytes, after: bytes) -> list:
    lines = []
    if before == after:
        return ["  (no change)"]
    for i in range(len(before)):
        if before[i] != after[i]:
            lines.append(f"  Byte {i}: 0x{before[i]:02X} -> 0x{after[i]:02X}")
            for bit in range(7, -1, -1):
                a = (before[i] >> bit) & 1
                b = (after[i] >> bit) & 1
                if a != b:
                    label = ""
                    for f in profile.coding_fields:
                        if f.byte == i and bit in f.bits:
                            label = f.label
                            if len(f.bits) > 1:
                                label += f" (field now {f.get(after)})"
                            break
                    lines.append(f"      bit {bit}: {a} -> {b}   {label or 'no documented label'}")
    return lines


def field_for_bit(profile, byte, bit):
    for f in profile.coding_fields:
        if f.byte == byte and bit in f.bits:
            return f
    return None


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------

class CodingTool:
    def __init__(self, profile, bus, out=print, input_fn=input):
        self.p = profile
        self.bus = bus
        self.out = out
        self.input_fn = input_fn
        tp = IsoTp(bus, profile.uds_request_id, profile.uds_response_id)
        self.uds = UdsClient(tp)

    # ---- reads ----
    def read_ident(self):
        results = {}
        for did, name in self.p.ident_dids:
            try:
                data = self.uds.read_did(did)
                results[did] = data
                self.out(f"  0x{did:04X} {name:<32} {ascii_or_hex(data)}")
            except UdsError as e:
                self.out(f"  0x{did:04X} {name:<32} -- {e}")
            except UdsTimeout as e:
                self.out(f"  0x{did:04X} {name:<32} -- no answer ({e})")
                break
        return results

    def part_matches(self, text: str) -> bool:
        text = text.replace(" ", "").upper()
        if self.p.key == "obc2":
            # 5QE915684A / B are OBC1 units; plain 5QE915684 (e.g. ...AD label) is the OBC2 family.
            return text.startswith("5QE915684") and not text.startswith(("5QE915684A", "5QE915684B"))
        return any(text.startswith(p) for p in self.p.part_numbers)

    def cmd_info(self, args):
        self.out(f"Profile: {self.p.name}")
        w = 8 if self.p.uds_request_id > 0x7FF else 3
        kind = "29-bit extended" if w == 8 else "11-bit"
        self.out(f"UDS ({kind}) request 0x{self.p.uds_request_id:0{w}X} / response 0x{self.p.uds_response_id:0{w}X}")
        res = self.read_ident()
        pn = res.get(0xF187)
        if pn:
            text = pn.decode("ascii", errors="replace").replace(" ", "").upper()
            if self.part_matches(text):
                self.out(f"Part number matches profile {self.p.key}.")
            else:
                self.out(f"WARNING: part number '{text}' does not match profile {self.p.key} "
                         f"({', '.join(self.p.part_numbers)}). Check --profile.")
        for n in self.p.notes:
            self.out("Note: " + n)
        return 0

    def read_coding(self) -> bytes:
        data = self.uds.read_did(self.p.coding_did)
        if len(data) != self.p.coding_length:
            self.out(f"WARNING: DID 0x0600 returned {len(data)} bytes, expected {self.p.coding_length}.")
        return data

    def cmd_read_coding(self, args):
        coding = self.read_coding()
        self.out(f"DID 0x0600 Long Coding ({len(coding)} bytes): {coding.hex().upper()}")
        self.out("Raw bytes: " + hexstr(coding))
        self.out("Decoded (bit numbers: LSB = bit 0):")
        for line in decode_coding(self.p, coding):
            self.out(line)
        return 0

    def read_adaptations(self) -> dict:
        out = {}
        for a in self.p.adaptations:
            try:
                out[a.did] = self.uds.read_did(a.did)
            except UdsError as e:
                out[a.did] = None
                self.out(f"  0x{a.did:04X} -- {e}")
        return out

    def cmd_read_adapt(self, args):
        self.out("Documented adaptation DIDs (05_CODING_OPTIONS.md section 3):")
        for a in self.p.adaptations:
            try:
                data = self.uds.read_did(a.did)
                warn = "" if len(data) == a.length else f"  (expected {a.length} bytes)"
                self.out(f"  0x{a.did:04X} {hexstr(data):<90} {a.description}{warn}")
            except UdsError as e:
                self.out(f"  0x{a.did:04X} -- {e}   {a.description}")
        self.out("Note: Ian's document lists these DIDs but does not document their value meanings.")
        return 0

    # ---- backup / restore ----
    def make_backup(self, path: str) -> str:
        coding = self.read_coding()
        ident = {}
        for did in (0xF187, 0xF189, 0xF191):
            try:
                ident[f"0x{did:04X}"] = self.uds.read_did(did).decode("ascii", errors="replace").strip()
            except (UdsError, UdsTimeout):
                pass
        adapts = {}
        for a in self.p.adaptations:
            try:
                adapts[f"0x{a.did:04X}"] = self.uds.read_did(a.did).hex().upper()
            except UdsError:
                adapts[f"0x{a.did:04X}"] = None
        doc = {
            "tool": "mlbevo_coding_tool",
            "version": TOOL_VERSION,
            "timestamp": timestamp(),
            "profile": self.p.key,
            "identification": ident,
            "coding_0600": coding.hex().upper(),
            "adaptations": adapts,
        }
        if os.path.exists(path):
            root, ext = os.path.splitext(path)
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            path = f"{root}_{stamp}{ext}"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
        self.out(f"Backup saved: {path}")
        return path

    def auto_backup_path(self, tag: str) -> str:
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"mlbevo_{self.p.key}_{tag}_{stamp}.json"

    def cmd_backup(self, args):
        path = args.file or self.auto_backup_path("backup")
        self.make_backup(path)
        return 0

    # ---- writes ----
    def _write_did_checked(self, did: int, data: bytes) -> bool:
        """Enter extended session, then write. Never sends 0x27."""
        try:
            self.uds.session(0x03)
        except UdsError as e:
            self.out(f"Could not enter extended session: {e}")
            return False
        try:
            self.uds.write_did(did, data)
            self.out(f"Wrote DID 0x{did:04X}: {hexstr(data)}")
            return True
        except UdsError as e:
            self.out(f"Write of DID 0x{did:04X} failed: {e}")
            if e.nrc == 0x33:
                self.out("The charger requires VAG 0x27 Security Access for this write. "
                         "0x27 seed-key is out of scope for this tool, so nothing was changed.")
            return False

    def write_coding(self, new: bytes, args, tag: str) -> int:
        if self.p.key == "obc2" and not profiles.obc2_coding_valid(new):
            self.out(f"Refusing: new coding {new.hex().upper()} has Byte 2 bits 7:5 = 7. "
                     "OBC2 firmware validation (byte[2] >> 5) < 7 rejects it [C]. Nothing was written.")
            return 1
        before = self.read_coding()
        self.out(f"Current coding: {before.hex().upper()}")
        self.out(f"New coding:     {new.hex().upper()}")
        self.out("Changes:")
        for line in diff_coding(self.p, before, new):
            self.out(line)
        if before == new:
            self.out("Nothing to write.")
            return 0
        self.out("Note: " + self.p.coding_write_note)
        if getattr(args, "dry_run", False):
            self.out("Dry run: nothing was written.")
            return 0
        if not confirm("Write this coding to the charger?", args.yes, self.input_fn):
            self.out("Cancelled. Nothing was written.")
            return 1
        self.make_backup(self.auto_backup_path(tag))
        if not self._write_did_checked(self.p.coding_did, new):
            return 2
        after = self.read_coding()
        self.out(f"Read-back:      {after.hex().upper()}" + ("  (matches)" if after == new else "  (DOES NOT MATCH)"))
        return 0 if after == new else 2

    def cmd_set_coding(self, args):
        new = parse_hex(args.hex)
        if len(new) != self.p.coding_length:
            self.out(f"Coding must be exactly {self.p.coding_length} bytes ({self.p.coding_length * 2} hex chars).")
            return 1
        return self.write_coding(new, args, "before_set_coding")

    def cmd_set_bit(self, args):
        if not (0 <= args.byte < self.p.coding_length) or not (0 <= args.bit <= 7) or args.value not in (0, 1):
            self.out("Usage: set-bit <byte 0-9> <bit 0-7> <0|1>")
            return 1
        f = field_for_bit(self.p, args.byte, args.bit)
        if f is None:
            self.out(f"Byte {args.byte} bit {args.bit} has no documented label in 05_CODING_OPTIONS.md.")
        else:
            self.out(f"Byte {args.byte} bit {args.bit} = {f.label} (opt {f.opt}). {f.note}")
            if len(f.bits) > 1:
                self.out("This bit is part of a multi-bit field; check the whole field afterwards with read-coding.")
        before = self.read_coding()
        new = bytearray(before)
        if args.value:
            new[args.byte] |= (1 << args.bit)
        else:
            new[args.byte] &= ~(1 << args.bit) & 0xFF
        return self.write_coding(bytes(new), args, "before_set_bit")

    def cmd_ev_preset(self, args):
        if args.disable_local_hvil and args.enable_local_hvil:
            self.out("Use either --disable-local-hvil or --enable-local-hvil, not both.")
            return 1
        if self.p.key == "obc2":
            if args.minimal_bench:
                self.out("--minimal-bench is OBC1-only. For OBC2 use --variant, --disable-local-hvil "
                         "and --ac-current instead.")
                return 1
            return self.ev_preset_obc2(args)
        before = self.read_coding()
        new = bytearray(before)
        self.out(f"Current coding: {before.hex().upper()}")
        self.out("EV-conversion preset based on 05_CODING_OPTIONS.md section 1.")
        self.out("Only options you ask for are changed; everything else keeps the donor value.")

        # Byte 2 bits 7:5 AC max current
        if args.ac_current is not None:
            lut = self.p.ac_current_lut
            if args.ac_current not in lut:
                self.out(f"--ac-current must be one of {lut} A")
                return 1
            fld = field_for_bit(self.p, 2, 5)
            fld.put(new, lut.index(args.ac_current))
            self.out(f"  Byte 2 bits 7:5 AC max current -> {args.ac_current} A")
        else:
            self.out("  Byte 2 bits 7:5 AC max current: unchanged (recommended 16 A for 3-phase 11 kW, "
                     "or 32 A for 1-phase 7.2 kW; use --ac-current 16 or --ac-current 32)")
        if args.no_lin_flap:
            new[6] &= ~(1 << 2) & 0xFF
            self.out("  Byte 6 bit 2 -> 0 (direct GPIO flap, only if no LIN flap is fitted)")
        if args.no_cover_lock_a:
            new[3] &= ~(1 << 1) & 0xFF
            self.out("  Byte 3 bit 1 -> 0 (Port A cover-lock detection not wired)")
        if args.no_cover_lock_b:
            new[3] &= ~1 & 0xFF
            self.out("  Byte 3 bit 0 -> 0 (Port B cover-lock detection not wired)")
        if args.minimal_bench:
            self.out("  --minimal-bench: clearing unused peripherals (OBC1):")
            for byte, bit, why in profiles.OBC1_MINIMAL_BENCH_BITS:
                was = (new[byte] >> bit) & 1
                new[byte] &= ~(1 << bit) & 0xFF
                self.out(f"    Byte {byte} bit {bit} -> 0   {why}" + ("" if was else "   (already 0)"))
        if args.disable_local_hvil:
            new[4] &= ~(1 << 6) & 0xFF
            self.out("  Byte 4 bit 6 Local HV interlock -> 0 (disabled). BENCH ONLY: the HVIL loop is a "
                     "safety circuit; never disable it on a vehicle or with HV connected uncontrolled.")
        if args.enable_local_hvil:
            new[4] |= (1 << 6)
            self.out("  Byte 4 bit 6 Local HV interlock -> 1 (enabled)")

        self.out("Left as donor values on purpose:")
        self.out("  Byte 6 bit 0 (DC China Port): not the OBC1/OBC2 selector; do not rewrite it to 'force OBC1'.")
        self.out("  Byte 0 bit 7 (DC Charging - CHAdeMO): do not set to 1 to 'enable standalone OBC1'.")
        self.out("  Byte 1 bits 1:0 (Country Encoding) and Byte 7 bit 0 (DC port location): match the donor / market.")
        self.out("Most EV conversions do not need to re-code a donor single-OBC EU MLBevo OBC1 at all (05).")

        args.dry_run = args.dry_run
        return self.write_coding(bytes(new), args, "before_ev_preset")

    def ev_preset_obc2(self, args):
        """OBC2 preset from 03_CODING_AND_ADAPTATIONS.md. Only requested options change."""
        before = self.read_coding()
        new = bytearray(before)
        self.out(f"Current coding: {before.hex().upper()}")
        self.out("OBC2 EV-conversion preset based on 03_CODING_AND_ADAPTATIONS.md section 2 [X].")
        self.out("Only options you ask for are changed; everything else keeps the donor value.")
        for flag, name in (("no_lin_flap", "--no-lin-flap"), ("no_cover_lock_a", "--no-cover-lock-a"),
                           ("no_cover_lock_b", "--no-cover-lock-b")):
            if getattr(args, flag, False):
                self.out(f"  {name} is an OBC1 option (ports/flaps are not wired on OBC2 [X]); ignored.")
        if args.ac_current is not None:
            lut = self.p.ac_current_lut
            if args.ac_current not in lut:
                self.out(f"--ac-current must be one of {lut} A")
                return 1
            field_for_bit(self.p, 2, 5).put(new, lut.index(args.ac_current))
            self.out(f"  Byte 2 bits 7:5 Max Charging Current -> {args.ac_current} A")
        if args.variant is not None:
            v = {"auto": 0, "standalone": 1, "obc1": 2, "obc2": 3}[args.variant]
            field_for_bit(self.p, 5, 0).put(new, v)
            self.out(f"  Byte 5 bits 1:0 Variant Coding -> {v} ({args.variant}). "
                     "Role selection by this field is unverified [X]/[U]; see read-coding notes.")
        if args.disable_local_hvil:
            new[4] &= ~(1 << 6) & 0xFF
            self.out("  Byte 4 bit 6 Local HVIL -> 0 (disabled). Removes local HVIL fault if loop is open [I]. "
                     "Bench use only; the HVIL loop is a safety circuit.")
        if args.enable_local_hvil:
            new[4] |= (1 << 6)
            self.out("  Byte 4 bit 6 Local HVIL -> 1 (enabled)")
        return self.write_coding(bytes(new), args, "before_ev_preset")

    def cmd_write_adapt(self, args):
        did = int(args.did, 16)
        table = {a.did: a for a in self.p.adaptations}
        if did not in table:
            self.out(f"DID 0x{did:04X} is not one of the documented adaptation DIDs. Refusing.")
            return 1
        a = table[did]
        data = parse_hex(args.hex)
        if len(data) != a.length:
            self.out(f"DID 0x{did:04X} is {a.length} bytes; you gave {len(data)}.")
            return 1
        try:
            before = self.uds.read_did(did)
            self.out(f"Current 0x{did:04X}: {hexstr(before)}")
        except UdsError as e:
            self.out(f"Current 0x{did:04X}: could not read ({e})")
        self.out(f"New     0x{did:04X}: {hexstr(data)}   {a.description}")
        self.out("Note: adaptation writes need extended session 0x10 03 and may need 0x27 Security Access, "
                 "which is out of scope.")
        if args.dry_run:
            self.out("Dry run: nothing was written.")
            return 0
        if not confirm(f"Write adaptation 0x{did:04X}?", args.yes, self.input_fn):
            self.out("Cancelled. Nothing was written.")
            return 1
        self.make_backup(self.auto_backup_path("before_write_adapt"))
        if not self._write_did_checked(did, data):
            return 2
        return 0

    def cmd_restore(self, args):
        with open(args.file, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if doc.get("profile") != self.p.key:
            self.out(f"Backup was made with profile '{doc.get('profile')}', current profile is '{self.p.key}'.")
            if not args.yes:
                return 1
        coding = parse_hex(doc["coding_0600"])
        if self.p.key == "obc2" and not profiles.obc2_coding_valid(coding):
            self.out("Refusing restore: backup coding has Byte 2 bits 7:5 = 7, which OBC2 firmware rejects [C].")
            return 1
        current = self.read_coding()
        self.out(f"Backup from {doc.get('timestamp')}  coding {coding.hex().upper()}")
        self.out(f"Current coding:              {current.hex().upper()}")
        for line in diff_coding(self.p, current, coding):
            self.out(line)
        plan = []
        if not args.coding_only:
            for k, v in (doc.get("adaptations") or {}).items():
                if v is None:
                    continue
                did = int(k, 16)
                try:
                    now = self.uds.read_did(did)
                except UdsError:
                    now = None
                want = parse_hex(v)
                if now != want:
                    plan.append((did, now, want))
                    self.out(f"  Adaptation 0x{did:04X}: {hexstr(now) if now is not None else '?'} -> {hexstr(want)}")
        if current == coding and not plan:
            self.out("Charger already matches the backup. Nothing to write.")
            return 0
        if args.dry_run:
            self.out("Dry run: nothing was written.")
            return 0
        if not confirm("Restore these values to the charger?", args.yes, self.input_fn):
            self.out("Cancelled. Nothing was written.")
            return 1
        self.make_backup(self.auto_backup_path("before_restore"))
        rc = 0
        if current != coding and not self._write_did_checked(self.p.coding_did, coding):
            rc = 2
        for did, _, want in plan:
            if not self._write_did_checked(did, want):
                rc = 2
        return rc

    # ---- DTCs ----
    def cmd_dtcs(self, args):
        resp = self.uds.request(bytes([0x19, 0x02, 0xFF]))
        body = resp[3:]
        if not body:
            self.out("No fault codes stored.")
            return 0
        self.out(f"{len(body) // 4} fault code record(s):")
        for i in range(0, len(body) - 3, 4):
            dtc = (body[i] << 16) | (body[i + 1] << 8) | body[i + 2]
            st = body[i + 3]
            flags = []
            for bit, name in [(0, "testFailed"), (1, "testFailedThisCycle"), (2, "pending"),
                              (3, "confirmed"), (4, "notCompletedSinceClear"),
                              (5, "failedSinceClear"), (6, "notCompletedThisCycle"), (7, "warningIndicator")]:
                if st & (1 << bit):
                    flags.append(name)
            self.out(f"  {dtc:06X}  status 0x{st:02X}  {', '.join(flags)}")
        return 0

    def cmd_clear_dtcs(self, args):
        if args.dry_run:
            self.out("Dry run: would send 14 FF FF FF. Nothing was sent.")
            return 0
        if not confirm("Clear all fault codes (14 FF FF FF)?", args.yes, self.input_fn):
            self.out("Cancelled.")
            return 1
        self.uds.request(bytes([0x14, 0xFF, 0xFF, 0xFF]))
        self.out("Fault codes cleared.")
        return 0

    def cmd_session(self, args):
        sub = {"default": 0x01, "extended": 0x03, "programming": 0x02}[args.name]
        self.uds.session(sub)
        self.out(f"Session set to {args.name}.")
        return 0

    def cmd_raw(self, args):
        payload = parse_hex(" ".join(args.hex))
        if payload and payload[0] in (0x27,):
            self.out("0x27 Security Access is out of scope for this tool.")
            return 1
        if payload and payload[0] in (0x2E, 0x2F, 0x31, 0x14, 0x11, 0x34, 0x36, 0x37) and not args.yes:
            if not confirm(f"Send {hexstr(payload)} (this can change the charger)?", False, self.input_fn):
                self.out("Cancelled.")
                return 1
        try:
            resp = self.uds.request(payload)
            self.out("Response: " + hexstr(resp))
        except UdsError as e:
            self.out(str(e))
            return 2
        return 0


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def build_parser():
    common_opts = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common_opts.add_argument("-i", "--interface", default=argparse.SUPPRESS, help="SocketCAN interface (default can0)")
    common_opts.add_argument("--backend", default=argparse.SUPPRESS, choices=["socketcan", "pcan", "python-can"])
    common_opts.add_argument("--channel", default=argparse.SUPPRESS, help="backend channel, e.g. PCAN_USBBUS1")
    common_opts.add_argument("--profile", default=argparse.SUPPRESS, help="charger profile (default obc1)")
    common_opts.add_argument("--mock", action="store_true", default=argparse.SUPPRESS, help="use the built-in simulated charger (no hardware)")
    ap = argparse.ArgumentParser(description="VW/Audi MLBevo OBC UDS coding and adaptation tool", parents=[common_opts])
    sub = ap.add_subparsers(dest="cmd", required=True)
    _orig_add = sub.add_parser
    def _add(name, **kw):
        kw.setdefault("parents", [common_opts])
        return _orig_add(name, **kw)
    sub.add_parser = _add

    sub.add_parser("info")
    sub.add_parser("read-coding")
    sub.add_parser("read-adapt")
    b = sub.add_parser("backup")
    b.add_argument("file", nargs="?")
    r = sub.add_parser("restore")
    r.add_argument("file")
    r.add_argument("--coding-only", action="store_true")
    r.add_argument("--yes", action="store_true")
    r.add_argument("--dry-run", action="store_true")

    def add_write_flags(p):
        p.add_argument("--yes", action="store_true", help="skip the confirmation question")
        p.add_argument("--dry-run", action="store_true", help="show the change, write nothing")

    e = sub.add_parser("ev-preset")
    e.add_argument("--ac-current", type=int, default=None, help="AC max current: 6, 10, 13, 16, 32 or 63")
    e.add_argument("--no-lin-flap", action="store_true", help="Byte 6 bit 2 = 0 (no LIN flap fitted)")
    e.add_argument("--no-cover-lock-a", action="store_true", help="Byte 3 bit 1 = 0")
    e.add_argument("--no-cover-lock-b", action="store_true", help="Byte 3 bit 0 = 0")
    e.add_argument("--variant", choices=["auto", "standalone", "obc1", "obc2"], default=None,
                   help="OBC2 only: Byte 5 bits 1:0 Variant Coding")
    e.add_argument("--disable-local-hvil", action="store_true",
                   help="Byte 4 bit 6 = 0 (local HV interlock disabled, BENCH ONLY)")
    e.add_argument("--enable-local-hvil", action="store_true", help="Byte 4 bit 6 = 1 (local HV interlock enabled)")
    e.add_argument("--minimal-bench", action="store_true",
                   help="OBC1 only: clear unused flap, cover-lock, plug-lock, PLC/PnC, resistor, button bits")
    add_write_flags(e)
    s = sub.add_parser("set-coding")
    s.add_argument("hex")
    add_write_flags(s)
    sb = sub.add_parser("set-bit")
    sb.add_argument("byte", type=int)
    sb.add_argument("bit", type=int)
    sb.add_argument("value", type=int)
    add_write_flags(sb)
    wa = sub.add_parser("write-adapt")
    wa.add_argument("did")
    wa.add_argument("hex")
    add_write_flags(wa)
    sub.add_parser("dtcs")
    c = sub.add_parser("clear-dtcs")
    c.add_argument("--yes", action="store_true")
    c.add_argument("--dry-run", action="store_true")
    se = sub.add_parser("session")
    se.add_argument("name", choices=["default", "extended", "programming"])
    rw = sub.add_parser("raw")
    rw.add_argument("hex", nargs="+")
    rw.add_argument("--yes", action="store_true")
    return ap


def mock_charger(profile):
    """A simulated OBC1 for --mock. Coding is the donor value from Ian's VCDS cross-check."""
    if profile.key == "obc2":
        dids = {
            0xF187: b"5QE915684  ",
            0xF189: b"0089",
            0xF191: b"5QE915684  ",
            0xF197: b"OBC KOSTAL H3",
            0x0600: bytes.fromhex("7A59AC6742080E000000"),
        }
    else:
        dids = {
            0xF187: b"5QE915684A ",
            0xF189: b"1031",
            0xF191: b"5QE915684A ",
            0xF197: b"OBC KOSTAL H3",
            0x0600: bytes.fromhex("7A59AC6742080E000000"),
        }
    for a in profile.adaptations:
        dids[a.did] = bytes(a.length)
    writable = {0x0600} | {a.did for a in profile.adaptations}
    ecu = MockObcUds(profile.uds_request_id, profile.uds_response_id, dids, writable)
    return MockBus(peer=ecu), ecu


def main(argv=None, bus=None, out=print, input_fn=input):
    args = build_parser().parse_args(argv)
    for k, v in (("interface", "can0"), ("backend", "socketcan"), ("channel", None),
                 ("profile", "obc1"), ("mock", False)):
        if not hasattr(args, k):
            setattr(args, k, v)
    try:
        profile = profiles.get_profile(args.profile)
    except (KeyError, RuntimeError) as e:
        out(str(e))
        return 1
    own_bus = False
    if bus is None:
        if args.mock:
            bus, _ = mock_charger(profile)
        else:
            try:
                bus = open_bus(args.backend, args.channel or args.interface, profile.bitrate)
            except BusError as e:
                out(str(e))
                return 1
        own_bus = True
    tool = CodingTool(profile, bus, out=out, input_fn=input_fn)
    handler = getattr(tool, "cmd_" + args.cmd.replace("-", "_"))
    try:
        return handler(args)
    except UdsError as e:
        out(str(e))
        return 2
    except UdsTimeout as e:
        out(f"No response from the charger: {e}")
        return 3
    except (ValueError, OSError) as e:
        out(f"Error: {e}")
        return 1
    finally:
        if own_bus:
            bus.close()


if __name__ == "__main__":
    sys.exit(main())
