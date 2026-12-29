#!/usr/bin/env python3
"""
VW MEB ID.3 onboard charger (OBC / OCC, e.g. 1EA915684xx) bench UDS tool.

Talks UDS (ISO 14229) over ISO-TP (ISO 15765-2) on a Linux SocketCAN interface,
using plain Python sockets only (no python-can, no other packages).

Verified diagnostic addressing for the MEB onboard charger (diag address 0xC6):
    request  (tester -> charger) : 0x744  (11-bit)
    response (charger -> tester) : 0x7AE  (11-bit)
Sources: OBDb Volkswagen ID.4 and Skoda Enyaq signal sets (hdr 744 / rax 7AE,
"On-board charger" signals), the jolt MEB profile ("on-board AC charger, on the
11-bit side"), and Caruspex VAG ECU table (744/7AE = Ladegeraet, address C6).
The 29-bit pair 0x17FC00B9 / 0x17FE00B9 belongs to the MEB DC-DC converter
(diag address 0xB9), not the charger.  No source was found for a 29-bit
0x17FC00C6 charger address, so it is only probed as a candidate during "scan".

The charger can answer with classic CAN frames or CAN-FD frames, so this tool
can transmit either (see --classic and the "mode" command) and, on a
CAN-FD-capable socket, receives both kinds of frames.

Examples:
    ./meb_obc_uds.py -i can0              interactive prompt
    ./meb_obc_uds.py -i can0 id           one-shot: read identification
    ./meb_obc_uds.py -i can0 --classic id force classic 8-byte CAN frames
"""

import argparse
import csv
import json
import os
import select
import socket
import struct
import sys
import threading
import time

# ---------------------------------------------------------------------------
# SocketCAN constants (from <linux/can.h> and <linux/can/raw.h>)
# ---------------------------------------------------------------------------
CAN_RAW = getattr(socket, "CAN_RAW", 1)
SOL_CAN_RAW = 101
CAN_RAW_FD_FRAMES = 5

CAN_EFF_FLAG = 0x80000000   # set in can_id when the frame uses a 29-bit ID
CAN_RTR_FLAG = 0x40000000   # remote frame (ignored here)
CAN_ERR_FLAG = 0x20000000   # error frame (ignored here)
CAN_SFF_MASK = 0x000007FF   # 11-bit ID mask
CAN_EFF_MASK = 0x1FFFFFFF   # 29-bit ID mask

CANFD_BRS = 0x01            # CAN-FD bit rate switch (data phase at 2 Mbit/s)
CANFD_ESI = 0x02            # CAN-FD error state indicator

CAN_MTU = 16                # size of a classic struct can_frame
CANFD_MTU = 72              # size of a struct canfd_frame

# ---------------------------------------------------------------------------
# Verified / known diagnostic addresses
# ---------------------------------------------------------------------------
OBC_TX_ID = 0x744           # tester -> MEB onboard charger (diag address 0xC6)
OBC_RX_ID = 0x7AE           # charger -> tester

# Known VAG MEB 29-bit diagnostic pairs: (request, response, name)
KNOWN_29BIT = [
    (0x17FC007B, 0x17FE007B, "HV battery management (BMS, diag 0x8C)"),
    (0x17FC0076, 0x17FE0076, "Vehicle control / dash (0x17FC0076)"),
    (0x17FC00B9, 0x17FE00B9, "DC-DC converter (diag 0xB9)"),
    (0x17FC007C, 0x17FE007C, "BMS-2 / drive power electronics"),
    (0x17FC00C6, 0x17FE00C6, "Candidate only: 0x17FC00C6 (not confirmed for the charger)"),
]

# Known VAG 11-bit diagnostic pairs: (request, response, name)
KNOWN_11BIT = [
    (0x744, 0x7AE, "HV battery charger / OBC (diag 0xC6)"),
    (0x710, 0x77A, "Gateway / 12V battery data (11-bit)"),
    (0x746, 0x7B0, "Climate control (11-bit)"),
    (0x713, 0x77D, "ABS / brakes (11-bit)"),
    (0x712, 0x77C, "Steering (11-bit)"),
    (0x70E, 0x778, "0x70E (11-bit)"),
    (0x767, 0x7D1, "Telematics / OCU (11-bit)"),
    (0x7E0, 0x7E8, "OBD-II legislated request"),
]

# Standard VAG identification DIDs read by the "id" command
ID_DIDS = [
    (0xF187, "VW spare part number"),
    (0xF189, "VW application software version"),
    (0xF191, "VW ECU hardware number"),
    (0xF1A3, "VW ECU hardware version"),
    (0xF197, "System name / engine type"),
    (0xF19E, "ASAM ODX file identifier"),
    (0xF1A2, "ASAM ODX file version"),
    (0xF186, "Active diagnostic session"),
    (0xF18C, "ECU serial number"),
    (0xF190, "VIN"),
    (0xF17C, "VW FAZIT identification string"),
    (0xF15B, "Fingerprint (programming date / tester)"),
]

# Extra charger measurement DIDs from the OBDb MEB signal sets (shown by "meas")
MEAS_DIDS = [
    (0x103D, "OBC HV DC current (raw/10 A)"),
    (0x103E, "OBC cycle energy (raw/100 kWh)"),
    (0x15D6, "OBC efficiency (raw/10 + 75)"),
    (0x15E2, "OBC coolant temperature (raw - 40 C)"),
    (0x15EE, "OBC total charging duration (min)"),
    (0x1DA7, "OBC HV output voltage (raw/10 V)"),
    (0x1DDA, "Charge socket temperature (raw/10 - 55 C)"),
    (0x4237, "Charger output current (raw/4 A)"),
    (0x4238, "Charger output current setpoint (raw/4 A)"),
]

# Plain-English UDS negative response codes (ISO 14229-1)
NRC_NAMES = {
    0x10: "generalReject",
    0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported",
    0x13: "incorrectMessageLengthOrInvalidFormat",
    0x14: "responseTooLong",
    0x21: "busyRepeatRequest",
    0x22: "conditionsNotCorrect",
    0x24: "requestSequenceError",
    0x25: "noResponseFromSubnetComponent",
    0x26: "failurePreventsExecutionOfRequestedAction",
    0x31: "requestOutOfRange (e.g. DID not supported)",
    0x33: "securityAccessDenied",
    0x35: "invalidKey",
    0x36: "exceedNumberOfAttempts",
    0x37: "requiredTimeDelayNotExpired",
    0x70: "uploadDownloadNotAccepted",
    0x71: "transferDataSuspended",
    0x72: "generalProgrammingFailure",
    0x73: "wrongBlockSequenceCounter",
    0x78: "requestCorrectlyReceived-ResponsePending",
    0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
    0x81: "rpmTooHigh",
    0x82: "rpmTooLow",
    0x83: "engineIsRunning",
    0x84: "engineIsNotRunning",
    0x85: "engineRunTimeTooLow",
    0x86: "temperatureTooHigh",
    0x87: "temperatureTooLow",
    0x88: "vehicleSpeedTooHigh",
    0x89: "vehicleSpeedTooLow",
    0x8A: "throttle/pedalTooHigh",
    0x8B: "throttle/pedalTooLow",
    0x8C: "transmissionRangeNotInNeutral",
    0x8D: "transmissionRangeNotInGear",
    0x8F: "brakeSwitchNotClosed",
    0x90: "shifterLeverNotInPark",
    0x91: "torqueConverterClutchLocked",
    0x92: "voltageTooHigh",
    0x93: "voltageTooLow",
}

SESSION_NAMES = {"default": 0x01, "programming": 0x02, "extended": 0x03, "safety": 0x04}

# Valid CAN-FD data lengths
FD_LENGTHS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64]


def nrc_text(code):
    """Return a readable name for a UDS negative response code."""
    return NRC_NAMES.get(code, "unknown NRC")


def fd_padded_length(n):
    """Smallest valid CAN-FD length that can hold n bytes."""
    for length in FD_LENGTHS:
        if length >= n:
            return length
    raise ValueError("CAN-FD frame cannot hold more than 64 bytes")


def hex_bytes(data):
    return " ".join("%02X" % b for b in data)


def parse_hex_tokens(tokens):
    """Turn ['22', 'F1', '87'] or ['22F187'] or ['0x22','0xF187'] into bytes."""
    text = "".join(t[2:] if t.lower().startswith("0x") else t for t in tokens)
    text = text.replace(" ", "").replace(",", "")
    if len(text) % 2:
        raise ValueError("hex data must have an even number of digits")
    return bytes.fromhex(text)


def parse_int(text):
    """Parse 0x1F or 1F (hex by default, because DIDs are always written in hex)."""
    text = text.strip()
    if text.lower().startswith("0x"):
        return int(text, 16)
    return int(text, 16)


# ---------------------------------------------------------------------------
# Firmware / memory dump helpers (UDS 0x23 and 0x35/0x36/0x37)
# ---------------------------------------------------------------------------

# Negative responses that mean "this read will not work", so stop cleanly.
DUMP_STOP_NRCS = {
    0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported",
    0x13: "incorrectMessageLengthOrInvalidFormat",
    0x22: "conditionsNotCorrect",
    0x24: "requestSequenceError",
    0x31: "requestOutOfRange",
    0x33: "securityAccessDenied",
    0x70: "uploadDownloadNotAccepted",
    0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
}

# Address-and-length format bytes tried in "auto" mode for 0x23 / 0x35.
# High nibble = number of length bytes, low nibble = number of address bytes.
AUTO_ALFIDS = [0x44, 0x24, 0x14]

# Short list of candidate base addresses for mem-probe. These are generic
# microcontroller memory map starts, NOT confirmed for this KOSTAL charger.
PROBE_CANDIDATES = [
    (0x00000000, "start of address space"),
    (0x00080000, "possible flash start (some MCUs)"),
    (0x08000000, "flash start (STM32 style)"),
    (0x00010000, "possible boot/application split"),
    (0x80000000, "cached flash start (TriCore style)"),
    (0xA0000000, "non-cached flash start (TriCore style)"),
    (0x1FFF0000, "possible boot ROM / info area"),
    (0x20000000, "RAM start (many MCUs)"),
]


def nrc_of(resp):
    """Return the NRC byte if resp is a negative response, else None."""
    if resp is not None and len(resp) >= 3 and resp[0] == 0x7F:
        return resp[2]
    return None


def describe_nrc(resp):
    nrc = nrc_of(resp)
    if nrc is None:
        return ""
    return "NRC 0x%02X %s" % (nrc, nrc_text(nrc))


def alfid_sizes(alfid):
    """Split an address-and-length format byte into (address bytes, length bytes)."""
    addr_len = alfid & 0x0F
    size_len = (alfid >> 4) & 0x0F
    if not 1 <= addr_len <= 8 or not 1 <= size_len <= 8:
        raise ValueError("bad address-and-length format 0x%02X" % alfid)
    return addr_len, size_len


def encode_addr_size(alfid, addr, size):
    """Encode address and size according to the format byte."""
    addr_len, size_len = alfid_sizes(alfid)
    if addr >= (1 << (8 * addr_len)):
        raise ValueError("address 0x%X does not fit in %d byte(s)" % (addr, addr_len))
    if size >= (1 << (8 * size_len)):
        raise ValueError("length 0x%X does not fit in %d byte(s)" % (size, size_len))
    return addr.to_bytes(addr_len, "big") + size.to_bytes(size_len, "big")


def build_rmba(alfid, addr, size):
    """UDS 0x23 ReadMemoryByAddress request."""
    return bytes([0x23, alfid]) + encode_addr_size(alfid, addr, size)


def build_request_upload(alfid, addr, size, data_format=0x00):
    """UDS 0x35 RequestUpload request (ask the ECU to send memory to us)."""
    return bytes([0x35, data_format, alfid]) + encode_addr_size(alfid, addr, size)


def parse_max_block_length(resp):
    """Read maxNumberOfBlockLength from a 0x75 RequestUpload positive response."""
    if len(resp) < 3 or resp[0] != 0x75:
        raise ValueError("not a RequestUpload positive response")
    n = (resp[1] >> 4) & 0x0F
    if n < 1 or len(resp) < 2 + n:
        raise ValueError("bad length format in RequestUpload response")
    return int.from_bytes(resp[2:2 + n], "big")


def parse_dump_options(argv, defaults=None):
    """Read dump options from command words.

    Accepts '--name value' or '--name=value'. Plain words are taken as
    address then length, and a plain word ending in .bin is the output file.
    """
    opts = {
        "addr": None, "length": None, "out": None, "method": "rmba",
        "alfid": "auto", "block": 0x100, "security_level": 0x01,
        "security_key": None, "session": "extended", "resume": True,
        "probe_size": 16, "addrs": [],
    }
    if defaults:
        for k, v in defaults.items():
            if v is not None:
                opts[k] = v
    names = {
        "addr": "addr", "address": "addr", "length": "length", "len": "length",
        "out": "out", "method": "method", "alfid": "alfid", "block": "block",
        "block-size": "block", "security-level": "security_level",
        "security-key": "security_key", "session": "session", "size": "probe_size",
    }
    positional = []
    i = 0
    argv = list(argv)
    while i < len(argv):
        tok = argv[i]
        if tok == "--no-resume":
            opts["resume"] = False
            i += 1
            continue
        if tok == "--resume":
            opts["resume"] = True
            i += 1
            continue
        if tok.startswith("--"):
            name = tok[2:]
            value = None
            if "=" in name:
                name, value = name.split("=", 1)
            elif i + 1 < len(argv):
                value = argv[i + 1]
                i += 1
            key = names.get(name)
            if key is None or value is None:
                raise ValueError("unknown or incomplete option '%s'" % tok)
            if key in ("addr", "length", "block", "security_level", "probe_size"):
                opts[key] = parse_int(value)
            elif key == "alfid":
                opts[key] = "auto" if value.lower() == "auto" else parse_int(value)
            else:
                opts[key] = value
            i += 1
            continue
        positional.append(tok)
        i += 1
    for tok in positional:
        if tok.lower().endswith(".bin") or "/" in tok:
            opts["out"] = tok
        else:
            opts["addrs"].append(parse_int(tok))
    if opts["addrs"] and opts["addr"] is None:
        opts["addr"] = opts["addrs"][0]
    if len(opts["addrs"]) > 1 and opts["length"] is None:
        opts["length"] = opts["addrs"][1]
    opts["method"] = str(opts["method"]).lower()
    if opts["method"] in ("0x23", "read", "readmemory", "rmba"):
        opts["method"] = "rmba"
    elif opts["method"] in ("0x35", "upload", "requestupload"):
        opts["method"] = "upload"
    elif opts["method"] != "auto":
        raise ValueError("method must be rmba, upload or auto")
    return opts


# ---------------------------------------------------------------------------
# VAG CRC-8H2F (AUTOSAR E2E profile) used by 0x3C0 Klemmen_Status_01
# ---------------------------------------------------------------------------
def crc8h2f_continue(data, crc, final_xor=0x00):
    """CRC-8/AUTOSAR: polynomial 0x2F, fed byte by byte, optional final XOR."""
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x2F) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc ^ final_xor


def vw_crc(data, pdu_const):
    """VAG CRC: CRC over data[1:] (init 0xFF), then the PDU constant, final XOR 0xFF.

    Same method as damienmaguire/VW-MEB-DCDC-Hacking (meb_dcdc_run.py).
    """
    crc = crc8h2f_continue(bytes(data[1:]), 0xFF, 0x00)
    return crc8h2f_continue(bytes([pdu_const]), crc, 0xFF)


# 0x3C0 Klemmen_Status_01: checked against every 0x3C0 frame in the
# VW-MEB-DCDC-Hacking replay (meb_dcdc_replay.py). The PDU constant is 0xC3
# for all 16 counter values.
KLEMMEN_PDU_CONST = 0xC3

# 0x503 HVK_01 PDU constants (Battery-Emulator, as used by VW-MEB-DCDC-Hacking)
HVK_01_PDU = [0xED, 0xD6, 0x96, 0x63, 0xA5, 0x12, 0xD5, 0x9A,
              0x1E, 0x0D, 0x24, 0xCD, 0x8C, 0xA6, 0x2F, 0x41]


def build_klemmen_status(counter, kl15=True):
    """Build a 0x3C0 Klemmen_Status_01 frame: [CRC, counter, KL15 bit, 0]."""
    data = bytearray([0x00, counter & 0x0F, 0x02 if kl15 else 0x00, 0x00])
    data[0] = vw_crc(data, KLEMMEN_PDU_CONST)
    return bytes(data)


def build_hvk_01(counter):
    """Build a 0x503 HVK_01 frame using the payload seen in the DCDC replay log."""
    data = bytearray([0x00, 0x10 | (counter & 0x0F), 0x00, 0x00, 0x7F, 0x80, 0xE3, 0x03])
    data[0] = vw_crc(data, HVK_01_PDU[counter & 0x0F])
    return bytes(data)


# ---------------------------------------------------------------------------
# CAN frames and transports
# ---------------------------------------------------------------------------
class Frame:
    """One CAN or CAN-FD frame."""

    def __init__(self, can_id, data, extended=False, fd=False, brs=False, stamp=None):
        self.can_id = can_id
        self.data = bytes(data)
        self.extended = extended
        self.fd = fd
        self.brs = brs
        self.stamp = time.monotonic() if stamp is None else stamp

    def id_text(self):
        return ("%08X" if self.extended else "%03X") % self.can_id

    def __repr__(self):
        kind = "FD" + ("+BRS" if self.brs else "") if self.fd else "CAN"
        return "%s %s [%d] %s" % (self.id_text(), kind, len(self.data), hex_bytes(self.data))


class SocketCanTransport:
    """Native Linux SocketCAN transport with CAN-FD and classic CAN support.

    If the socket accepts CAN_RAW_FD_FRAMES and the interface MTU is 72, the
    socket receives both classic and CAN-FD frames. Otherwise it falls back to
    classic CAN only.
    """

    def __init__(self, iface, force_classic=False, log=print):
        self.iface = iface
        self.fd_capable = False
        self.warning = None
        self.sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, CAN_RAW)

        mtu = None
        try:
            with open("/sys/class/net/%s/mtu" % iface) as f:
                mtu = int(f.read().strip())
        except (OSError, ValueError):
            mtu = None
        self.mtu = mtu

        # Always try to enable CAN-FD reception when the interface supports it,
        # even if the user asked to TRANSMIT classic frames (--classic). That way
        # classic and CAN-FD replies from the charger are both received.
        try:
            self.sock.setsockopt(SOL_CAN_RAW, CAN_RAW_FD_FRAMES, 1)
            if mtu is not None and mtu < CANFD_MTU:
                self.warning = ("%s is a classic-CAN interface (MTU %d). Using classic "
                                "8-byte frames. CAN-FD frames from the charger cannot be "
                                "received with this adapter/firmware." % (iface, mtu))
            else:
                self.fd_capable = True
        except OSError as exc:
            self.warning = ("Could not enable CAN-FD on %s (%s). Falling back to classic "
                            "8-byte CAN frames." % (iface, exc))
        if force_classic and self.fd_capable:
            self.warning = None
        try:
            self.sock.bind((iface,))
        except OSError:
            self.sock.close()
            raise
        self.sock.setblocking(False)
        if self.warning:
            log("WARNING: " + self.warning)

    def send(self, frame):
        can_id = frame.can_id | (CAN_EFF_FLAG if frame.extended else 0)
        if frame.fd:
            if not self.fd_capable:
                raise RuntimeError("CAN-FD transmit requested but the socket is classic-only")
            length = fd_padded_length(len(frame.data))
            data = frame.data + bytes(length - len(frame.data))
            flags = CANFD_BRS if frame.brs else 0
            raw = struct.pack("=IBBBB64s", can_id, length, flags, 0, 0, data)
        else:
            data = frame.data
            if len(data) > 8:
                raise RuntimeError("classic CAN frame cannot hold more than 8 bytes")
            raw = struct.pack("=IB3x8s", can_id, len(data), data + bytes(8 - len(data)))
        self.sock.send(raw)

    def recv(self, timeout):
        """Wait up to timeout seconds for one frame. Returns Frame or None."""
        end = time.monotonic() + max(0.0, timeout)
        while True:
            remaining = end - time.monotonic()
            if remaining < 0:
                return None
            ready, _, _ = select.select([self.sock], [], [], remaining)
            if not ready:
                return None
            try:
                raw = self.sock.recv(CANFD_MTU)
            except BlockingIOError:
                continue
            frame = self._decode(raw)
            if frame is not None:
                return frame

    @staticmethod
    def _decode(raw):
        if len(raw) == CANFD_MTU:
            can_id, length, flags, _, _ = struct.unpack("=IBBBB", raw[:8])
            data = raw[8:8 + length]
            fd = True
            brs = bool(flags & CANFD_BRS)
        elif len(raw) == CAN_MTU:
            can_id, length = struct.unpack("=IB", raw[:5])
            data = raw[8:8 + min(length, 8)]
            fd = False
            brs = False
        else:
            return None
        if can_id & (CAN_ERR_FLAG | CAN_RTR_FLAG):
            return None
        extended = bool(can_id & CAN_EFF_FLAG)
        can_id &= CAN_EFF_MASK if extended else CAN_SFF_MASK
        return Frame(can_id, data, extended, fd, brs)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# ISO-TP (ISO 15765-2:2016), classic CAN and CAN-FD
# ---------------------------------------------------------------------------
class IsoTpError(Exception):
    pass


class IsoTpTimeout(IsoTpError):
    pass


class IsoTp:
    """ISO-TP sender/receiver for one request/response ID pair."""

    def __init__(self, transport, tx_id, rx_id, extended=False, fd=False, brs=True,
                 pad=0x55, timeout=1.0, pending_timeout=5.0, fc_bs=0, fc_stmin=0):
        self.t = transport
        self.tx_id = tx_id
        self.rx_id = rx_id
        self.extended = extended
        self.fd = fd                  # transmit CAN-FD frames when True
        self.brs = brs
        self.pad = pad
        self.timeout = timeout
        self.pending_timeout = pending_timeout
        self.fc_bs = fc_bs
        self.fc_stmin = fc_stmin
        self.lock = threading.RLock()  # shared with background senders
        self.sniffers = []             # callbacks that see every received frame
        self.last_rx_fd = None         # was the last charger reply CAN-FD?

    # ----- low level helpers -------------------------------------------------
    def _send_frame(self, payload):
        """Send one ISO-TP frame, padded for classic CAN or CAN-FD."""
        payload = bytes(payload)
        use_fd = self.fd and getattr(self.t, "fd_capable", True)
        if use_fd:
            length = fd_padded_length(len(payload))
            # Keep FD frames at least 8 bytes, as VAG does with 0x55 padding
            length = max(length, 8)
        else:
            if len(payload) > 8:
                raise IsoTpError("classic CAN frame too long")
            length = 8
        data = payload + bytes([self.pad]) * (length - len(payload))
        self.t.send(Frame(self.tx_id, data, self.extended, use_fd, use_fd and self.brs))

    def _recv_any(self, timeout):
        frame = self.t.recv(timeout)
        if frame is not None:
            for cb in self.sniffers:
                cb(frame)
        return frame

    def _recv_from_ecu(self, deadline):
        """Wait for the next frame from the ECU (our rx_id)."""
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            frame = self._recv_any(remaining)
            if frame is None:
                return None
            if frame.can_id == self.rx_id and frame.extended == self.extended:
                self.last_rx_fd = frame.fd
                return frame

    @staticmethod
    def _stmin_seconds(stmin):
        if stmin <= 0x7F:
            return stmin / 1000.0
        if 0xF1 <= stmin <= 0xF9:
            return (stmin - 0xF0) / 10000.0
        return 0.000127  # reserved values: treat as the shortest time

    # ----- sending -----------------------------------------------------------
    def send(self, payload):
        payload = bytes(payload)
        use_fd = self.fd and getattr(self.t, "fd_capable", True)
        n = len(payload)
        if n == 0:
            raise IsoTpError("empty request")

        # Single frame
        if n <= 7:
            self._send_frame(bytes([n]) + payload)
            return
        if use_fd and n <= 62:
            # CAN-FD escape single frame: 0x00, length, data
            self._send_frame(bytes([0x00, n]) + payload)
            return

        # First frame
        if n <= 4095:
            ff = bytes([0x10 | (n >> 8), n & 0xFF]) + payload
        else:
            ff = bytes([0x10, 0x00]) + struct.pack(">I", n) + payload
        first_len = 64 if use_fd else 8
        self._send_frame(ff[:first_len])
        offset = first_len - (2 if n <= 4095 else 6)

        seq = 1
        while offset < n:
            bs, stmin = self._wait_flow_control()
            sent_in_block = 0
            while offset < n:
                chunk_len = (64 if use_fd else 8) - 1
                chunk = payload[offset:offset + chunk_len]
                if stmin:
                    time.sleep(stmin)
                self._send_frame(bytes([0x20 | (seq & 0x0F)]) + chunk)
                seq = (seq + 1) & 0x0F
                offset += len(chunk)
                sent_in_block += 1
                if bs and sent_in_block >= bs and offset < n:
                    break

    def _wait_flow_control(self):
        """Wait for a flow control frame from the ECU. Returns (BS, STmin seconds)."""
        deadline = time.monotonic() + self.timeout
        waits = 0
        while True:
            frame = self._recv_from_ecu(deadline)
            if frame is None:
                raise IsoTpTimeout("no flow control from ECU")
            d = frame.data
            if not d or (d[0] >> 4) != 3:
                continue
            fs = d[0] & 0x0F
            if fs == 0:      # Clear To Send
                bs = d[1] if len(d) > 1 else 0
                stmin = self._stmin_seconds(d[2] if len(d) > 2 else 0)
                return bs, stmin
            if fs == 1:      # Wait
                waits += 1
                if waits > 20:
                    raise IsoTpError("ECU kept sending flow control WAIT")
                deadline = time.monotonic() + self.timeout
                continue
            if fs == 2:      # Overflow
                raise IsoTpError("ECU reported flow control overflow")
            raise IsoTpError("unknown flow status %d" % fs)

    # ----- receiving ---------------------------------------------------------
    def receive(self, timeout=None):
        """Receive one complete ISO-TP message from the ECU."""
        timeout = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + timeout
        while True:
            frame = self._recv_from_ecu(deadline)
            if frame is None:
                raise IsoTpTimeout("no response from ECU 0x%X" % self.rx_id)
            d = frame.data
            if not d:
                continue
            pci = d[0] >> 4

            if pci == 0:  # Single frame
                if (d[0] & 0x0F) != 0:
                    length = d[0] & 0x0F
                    if length > len(d) - 1:
                        continue
                    return bytes(d[1:1 + length])
                # CAN-FD escape single frame: 00 LL ...
                if len(d) < 2:
                    continue
                length = d[1]
                if length == 0 or length > len(d) - 2:
                    continue
                return bytes(d[2:2 + length])

            if pci == 1:  # First frame
                if (d[0] & 0x0F) == 0 and d[1] == 0:
                    length = struct.unpack(">I", d[2:6])[0]
                    start = 6
                else:
                    length = ((d[0] & 0x0F) << 8) | d[1]
                    start = 2
                buf = bytearray(d[start:])
                # Tell the ECU to send everything (CTS)
                self._send_frame(bytes([0x30, self.fc_bs & 0xFF, self.fc_stmin & 0xFF]))
                expected_seq = 1
                cf_deadline = time.monotonic() + timeout
                while len(buf) < length:
                    cf = self._recv_from_ecu(cf_deadline)
                    if cf is None:
                        raise IsoTpTimeout("timeout waiting for consecutive frame")
                    cd = cf.data
                    if not cd or (cd[0] >> 4) != 2:
                        continue
                    if (cd[0] & 0x0F) != expected_seq:
                        raise IsoTpError("wrong consecutive frame sequence number")
                    expected_seq = (expected_seq + 1) & 0x0F
                    buf += cd[1:]
                    cf_deadline = time.monotonic() + timeout
                return bytes(buf[:length])

            # Flow control or consecutive frames without a first frame: ignore
            continue

    # ----- UDS request -------------------------------------------------------
    def request(self, payload, timeout=None):
        """Send a UDS request and return the final response (handles 0x78 pending)."""
        payload = bytes(payload)
        with self.lock:
            self.send(payload)
            deadline_extra = self.pending_timeout
            while True:
                resp = self.receive(timeout)
                if (len(resp) >= 3 and resp[0] == 0x7F and resp[2] == 0x78
                        and resp[1] == payload[0]):
                    # Response pending: the ECU is busy, keep waiting
                    timeout = deadline_extra
                    continue
                return resp


# ---------------------------------------------------------------------------
# Decoding helpers
# ---------------------------------------------------------------------------
def ascii_preview(data):
    text = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
    return text


def is_mostly_printable(data):
    stripped = bytes(b for b in data if b not in (0x00, 0x20))
    if not stripped:
        return False
    good = sum(1 for b in stripped if 32 <= b < 127)
    return good >= max(1, int(0.8 * len(stripped)))


def numeric_preview(data):
    parts = []
    if len(data) >= 1:
        parts.append("u8=%d" % data[0])
    if len(data) >= 2:
        u16 = int.from_bytes(data[:2], "big")
        s16 = int.from_bytes(data[:2], "big", signed=True)
        parts.append("u16=%d" % u16)
        parts.append("s16=%d" % s16)
    if len(data) >= 4:
        parts.append("u32=%d" % int.from_bytes(data[:4], "big"))
    return " ".join(parts)


def describe_response(resp, request=None):
    """Turn a UDS response into readable text lines."""
    lines = []
    if not resp:
        return ["(empty response)"]
    if resp[0] == 0x7F and len(resp) >= 3:
        lines.append("NEGATIVE response to service 0x%02X: NRC 0x%02X %s"
                     % (resp[1], resp[2], nrc_text(resp[2])))
        return lines
    lines.append("Response: %s" % hex_bytes(resp))
    return lines


def decode_dtc_name(b0, b1):
    """Convert the first two DTC bytes to the familiar P/C/B/U code."""
    letter = "PCBU"[(b0 >> 6) & 0x03]
    return "%s%d%X%02X" % (letter, (b0 >> 4) & 0x03, b0 & 0x0F, b1)


def dtc_status_text(status):
    names = []
    if status & 0x01:
        names.append("testFailed")
    if status & 0x02:
        names.append("testFailedThisOperationCycle")
    if status & 0x04:
        names.append("pendingDTC")
    if status & 0x08:
        names.append("confirmedDTC")
    if status & 0x10:
        names.append("testNotCompletedSinceLastClear")
    if status & 0x20:
        names.append("testFailedSinceLastClear")
    if status & 0x40:
        names.append("testNotCompletedThisOperationCycle")
    if status & 0x80:
        names.append("warningIndicatorRequested")
    return ", ".join(names) if names else "none"


# ---------------------------------------------------------------------------
# Background senders: TesterPresent keep-alive and KL15 wake
# ---------------------------------------------------------------------------
class BackgroundSender(threading.Thread):
    """Base class for periodic background frame senders."""

    def __init__(self, isotp, period):
        super().__init__(daemon=True)
        self.isotp = isotp
        self.period = period
        self.stop_event = threading.Event()
        self.error = None

    def stop(self):
        self.stop_event.set()


class TesterPresentSender(BackgroundSender):
    """Sends UDS TesterPresent 3E 80 (no reply requested) every 2 seconds."""

    def __init__(self, isotp, period=2.0):
        super().__init__(isotp, period)

    def run(self):
        while not self.stop_event.is_set():
            try:
                with self.isotp.lock:
                    self.isotp._send_frame(bytes([0x02, 0x3E, 0x80]))
            except Exception as exc:  # keep the tool alive, remember the error
                self.error = str(exc)
            self.stop_event.wait(self.period)


class WakeSender(BackgroundSender):
    """Sends 0x3C0 Klemmen_Status_01 with KL15 on every 100 ms (optional 0x503).

    Wake frames are sent as classic CAN frames: classic frames are valid on a
    CAN-FD bus and are also understood by classic-only adapters.
    """

    def __init__(self, isotp, with_hvk=False, period=0.1):
        super().__init__(isotp, period)
        self.with_hvk = with_hvk
        self.counter = 0

    def run(self):
        while not self.stop_event.is_set():
            try:
                with self.isotp.lock:
                    self.isotp.t.send(Frame(0x3C0, build_klemmen_status(self.counter, True)))
                    if self.with_hvk:
                        self.isotp.t.send(Frame(0x503, build_hvk_01(self.counter)))
                self.counter = (self.counter + 1) & 0x0F
            except Exception as exc:
                self.error = str(exc)
            self.stop_event.wait(self.period)


# ---------------------------------------------------------------------------
# The bench tool: commands
# ---------------------------------------------------------------------------
class ObcTool:
    def __init__(self, transport, args, out=print):
        self.t = transport
        self.args = args
        self.out = out
        fd_tx = (not args.classic) and getattr(transport, "fd_capable", False)
        self.iso = IsoTp(transport, args.tx, args.rx, extended=args.ext, fd=fd_tx,
                         brs=not args.no_brs, pad=args.pad, timeout=args.timeout,
                         pending_timeout=args.pending_timeout)
        self.keepalive = None
        self.wake = None
        self.assume_yes = args.yes

    # ----- helpers -----------------------------------------------------------
    def mode_text(self):
        tx = "CAN-FD" + ("+BRS" if self.iso.brs else "") if self.iso.fd else "classic CAN"
        rx = "classic + CAN-FD" if getattr(self.t, "fd_capable", False) else "classic only"
        return "TX mode: %s | RX: %s" % (tx, rx)

    def target_text(self):
        fmt = "%08X" if self.iso.extended else "%03X"
        return "target TX %s -> RX %s (%s)" % (fmt % self.iso.tx_id, fmt % self.iso.rx_id,
                                               "29-bit" if self.iso.extended else "11-bit")

    def uds(self, payload, timeout=None):
        """Send a UDS request. Returns response bytes, or None on timeout."""
        try:
            return self.iso.request(payload, timeout)
        except IsoTpTimeout:
            return None

    def print_negative_or_raw(self, resp):
        for line in describe_response(resp):
            self.out(line)

    # ----- commands ----------------------------------------------------------
    def cmd_id(self, argv):
        self.out("Reading identification DIDs from " + self.target_text())
        any_answer = False
        for did, name in ID_DIDS:
            resp = self.uds([0x22, did >> 8, did & 0xFF])
            label = "0x%04X %-38s" % (did, name)
            if resp is None:
                self.out("%s : no response" % label)
                continue
            any_answer = True
            if resp[0] == 0x7F and len(resp) >= 3:
                self.out("%s : NRC 0x%02X %s" % (label, resp[2], nrc_text(resp[2])))
                continue
            if resp[0] != 0x62 or len(resp) < 3:
                self.out("%s : unexpected %s" % (label, hex_bytes(resp)))
                continue
            data = resp[3:]
            text = ascii_preview(data).strip(". ") if is_mostly_printable(data) else ""
            self.out("%s : %-30s %s" % (label, text, hex_bytes(data)))
        if not any_answer:
            self.out("The charger did not answer. Try 'wake on', 'scan', or switch mode (fd/classic).")

    def cmd_meas(self, argv):
        self.out("Reading charger measurement DIDs (OBDb MEB list)")
        for did, name in MEAS_DIDS:
            self._read_one_did(did, name)

    def _read_one_did(self, did, name=""):
        resp = self.uds([0x22, did >> 8, did & 0xFF])
        label = "0x%04X" % did + (" " + name if name else "")
        if resp is None:
            self.out("%s : no response" % label)
            return None
        if resp[0] == 0x7F and len(resp) >= 3:
            self.out("%s : NRC 0x%02X %s" % (label, resp[2], nrc_text(resp[2])))
            return resp
        if resp[0] != 0x62 or len(resp) < 3:
            self.out("%s : unexpected %s" % (label, hex_bytes(resp)))
            return resp
        data = resp[3:]
        text = "  '%s'" % ascii_preview(data) if is_mostly_printable(data) else ""
        self.out("%s : %s%s  | %s" % (label, hex_bytes(data), text, numeric_preview(data)))
        return resp

    def cmd_read(self, argv):
        if not argv:
            self.out("usage: read <DID> [DID2 ...]   e.g. read F187 103D")
            return
        for tok in argv:
            self._read_one_did(parse_int(tok))

    def cmd_dtcs(self, argv):
        mask = parse_int(argv[0]) if argv else 0xFF
        resp = self.uds([0x19, 0x02, mask], timeout=max(self.iso.timeout, 2.0))
        if resp is None:
            self.out("No response to ReadDTCInformation (19 02 %02X)" % mask)
            return
        if resp[0] == 0x7F:
            self.print_negative_or_raw(resp)
            return
        if resp[0] != 0x59 or len(resp) < 3:
            self.out("Unexpected reply: " + hex_bytes(resp))
            return
        self.out("DTC status availability mask: 0x%02X" % resp[2])
        body = resp[3:]
        count = len(body) // 4
        if count == 0:
            self.out("No DTCs reported.")
            return
        self.out("%d DTC(s):" % count)
        for i in range(count):
            b0, b1, b2, st = body[i * 4:i * 4 + 4]
            self.out("  %02X %02X %02X  %-6s status 0x%02X  [%s]"
                     % (b0, b1, b2, decode_dtc_name(b0, b1), st, dtc_status_text(st)))

    def cmd_clear_dtcs(self, argv, interactive=False):
        if not self.assume_yes:
            if not interactive:
                self.out("Refusing to clear DTCs without confirmation. Add --yes to confirm.")
                return
            answer = input("Clear ALL DTCs in the charger (14 FF FF FF)? Type 'yes': ").strip()
            if answer.lower() != "yes":
                self.out("Cancelled.")
                return
        resp = self.uds([0x14, 0xFF, 0xFF, 0xFF], timeout=max(self.iso.timeout, 2.0))
        if resp is None:
            self.out("No response to ClearDiagnosticInformation")
        elif resp[0] == 0x54:
            self.out("DTCs cleared.")
        else:
            self.print_negative_or_raw(resp)

    def cmd_session(self, argv):
        if not argv:
            self.out("usage: session <default|extended|programming|0xNN>")
            return
        name = argv[0].lower()
        sub = SESSION_NAMES.get(name)
        if sub is None:
            sub = parse_int(name)
        resp = self.uds([0x10, sub], timeout=max(self.iso.timeout, 2.0))
        if resp is None:
            self.out("No response to DiagnosticSessionControl 10 %02X" % sub)
        elif resp[0] == 0x50:
            extra = ""
            if len(resp) >= 6:
                p2 = int.from_bytes(resp[2:4], "big")
                p2s = int.from_bytes(resp[4:6], "big") * 10
                extra = "  (P2=%d ms, P2*=%d ms)" % (p2, p2s)
            self.out("Session 0x%02X active.%s" % (resp[1], extra))
        else:
            self.print_negative_or_raw(resp)

    def cmd_keepalive(self, argv):
        if not argv:
            self.out("TesterPresent keep-alive is %s" % ("on" if self.keepalive else "off"))
            return
        if argv[0].lower() == "on":
            if self.keepalive is None:
                self.keepalive = TesterPresentSender(self.iso)
                self.keepalive.start()
            self.out("TesterPresent keep-alive (3E 80 every 2 s) ON")
        else:
            if self.keepalive:
                self.keepalive.stop()
                self.keepalive = None
            self.out("TesterPresent keep-alive OFF")

    def cmd_wake(self, argv):
        if not argv:
            self.out("KL15 wake is %s" % ("on" if self.wake else "off"))
            return
        if argv[0].lower() == "on":
            with_hvk = len(argv) > 1 and argv[1].lower() in ("hvk", "503", "0x503")
            if self.wake:
                self.wake.stop()
            self.wake = WakeSender(self.iso, with_hvk=with_hvk)
            self.wake.start()
            self.out("KL15 wake ON: 0x3C0 Klemmen_Status_01 (KL15=1, CRC-8H2F) every 100 ms"
                     + (" + 0x503 HVK_01" if with_hvk else ""))
        else:
            if self.wake:
                self.wake.stop()
                self.wake = None
            self.out("KL15 wake OFF")

    def cmd_mode(self, argv):
        if not argv:
            self.out(self.mode_text())
            return
        want = argv[0].lower()
        if want in ("fd", "canfd", "can-fd"):
            if not getattr(self.t, "fd_capable", False):
                self.out("This interface cannot send CAN-FD frames (classic-only socket). Staying in classic mode.")
                return
            self.iso.fd = True
        elif want in ("classic", "can", "2.0"):
            self.iso.fd = False
        else:
            self.out("usage: mode fd|classic")
            return
        self.out(self.mode_text())

    def cmd_target(self, argv):
        """target <tx> <rx> [ext|std]  - change the diagnostic ID pair."""
        if len(argv) < 2:
            self.out(self.target_text())
            self.out("usage: target <tx> <rx> [ext|std]")
            return
        tx = parse_int(argv[0])
        rx = parse_int(argv[1])
        if len(argv) > 2:
            ext = argv[2].lower().startswith("ext") or argv[2].lower() == "29"
        else:
            ext = tx > 0x7FF or rx > 0x7FF
        self.iso.tx_id, self.iso.rx_id, self.iso.extended = tx, rx, ext
        self.out(self.target_text())

    def cmd_raw(self, argv):
        if not argv:
            self.out("usage: raw <hex bytes>   e.g. raw 22 F1 87")
            return
        payload = parse_hex_tokens(argv)
        self.out("TX UDS: " + hex_bytes(payload))
        resp = self.uds(payload, timeout=max(self.iso.timeout, 2.0))
        if resp is None:
            self.out("No response.")
            return
        if resp[0] == 0x7F and len(resp) >= 3:
            self.print_negative_or_raw(resp)
            return
        self.out("RX UDS (%d bytes%s): %s" % (len(resp), ", CAN-FD" if self.iso.last_rx_fd else "",
                                             hex_bytes(resp)))
        body = resp[1:]
        if is_mostly_printable(body):
            self.out("ASCII: " + ascii_preview(resp))
        if body:
            self.out("Data preview: " + numeric_preview(body))

    def cmd_scan_dids(self, argv):
        if len(argv) < 2:
            self.out("usage: scan-dids <start> <end> [--out file.json|file.csv]")
            return
        start = parse_int(argv[0])
        end = parse_int(argv[1])
        out_file = None
        if "--out" in argv:
            idx = argv.index("--out")
            if idx + 1 < len(argv):
                out_file = argv[idx + 1]
        results = []
        misses = 0
        self.out("Scanning DIDs 0x%04X..0x%04X on %s" % (start, end, self.target_text()))
        for did in range(start, end + 1):
            resp = self.uds([0x22, did >> 8, did & 0xFF])
            if resp is None:
                misses += 1
                if misses >= 20 and not results:
                    self.out("20 DIDs in a row got no reply - is the charger awake? (try 'wake on')")
                    misses = 0
                continue
            misses = 0
            if resp[0] == 0x62 and len(resp) >= 3:
                data = resp[3:]
                entry = {
                    "did": "0x%04X" % did,
                    "hex": hex_bytes(data),
                    "ascii": ascii_preview(data),
                    "length": len(data),
                }
                results.append(entry)
                self.out("0x%04X [%3d] %-47s %s" % (did, len(data), hex_bytes(data)[:47],
                                                   ascii_preview(data)))
            elif resp[0] == 0x7F and len(resp) >= 3 and resp[2] == 0x33:
                # Security denied still means the DID exists
                results.append({"did": "0x%04X" % did, "hex": "", "ascii": "",
                                "length": 0, "note": "securityAccessDenied"})
                self.out("0x%04X  (exists, but securityAccessDenied)" % did)
        self.out("Scan finished: %d readable DID(s)." % len(results))
        if out_file:
            self._save_results(results, out_file)
        return results

    def _save_results(self, results, path):
        if path.lower().endswith(".csv"):
            with open(path, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["did", "length", "hex", "ascii", "note"])
                w.writeheader()
                for r in results:
                    w.writerow({k: r.get(k, "") for k in ["did", "length", "hex", "ascii", "note"]})
        else:
            with open(path, "w") as f:
                json.dump(results, f, indent=2)
        self.out("Saved %d result(s) to %s" % (len(results), path))

    def _collect_passive(self, seconds):
        """Listen passively and return a dict of observed frames."""
        seen = {}
        end = time.monotonic() + seconds
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            frame = self.t.recv(remaining)
            if frame is None:
                break
            key = (frame.can_id, frame.extended)
            info = seen.setdefault(key, {"count": 0, "fd": False, "brs": False,
                                         "last": b"", "first": frame.stamp, "last_t": frame.stamp})
            info["count"] += 1
            info["fd"] = info["fd"] or frame.fd
            info["brs"] = info["brs"] or frame.brs
            info["last"] = frame.data
            info["last_t"] = frame.stamp
        return seen

    def _print_seen(self, seen, seconds, title):
        self.out(title)
        if not seen:
            self.out("  (no frames seen)")
            return
        self.out("  %-10s %-6s %-7s %7s %8s  latest payload" % ("ID", "type", "frame", "count", "rate/s"))
        for (cid, ext), info in sorted(seen.items()):
            span = max(seconds, 0.001)
            kind = ("FD" + ("+BRS" if info["brs"] else "")) if info["fd"] else "classic"
            self.out("  %-10s %-6s %-7s %7d %8.1f  %s" % (
                ("%08X" if ext else "%03X") % cid, "29-bit" if ext else "11-bit", kind,
                info["count"], info["count"] / span, hex_bytes(info["last"])))

    def cmd_sniff(self, argv):
        seconds = float(argv[0]) if argv else 3.0
        seen = self._collect_passive(seconds)
        self._print_seen(seen, seconds, "Passive listen for %.1f s:" % seconds)

    def _probe(self, tx, rx, extended, timeout):
        """Send 22 F1 87 (read VW part number) to one address pair.

        Returns (response_id, response_bytes, was_fd) or None.
        """
        old = (self.iso.tx_id, self.iso.rx_id, self.iso.extended)
        self.iso.tx_id, self.iso.rx_id, self.iso.extended = tx, rx, extended
        found = None
        try:
            with self.iso.lock:
                self.iso.send(bytes([0x22, 0xF1, 0x87]))
                deadline = time.monotonic() + timeout
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    frame = self.t.recv(remaining)
                    if frame is None:
                        break
                    if frame.extended != extended:
                        continue
                    # Accept the expected reply ID, or any reply that is a UDS
                    # answer to 22 F1 87 (positive 62 F1 87 or negative 7F 22 xx)
                    d = frame.data
                    body = b""
                    if d and (d[0] >> 4) == 0:
                        if d[0] & 0x0F:
                            body = d[1:1 + (d[0] & 0x0F)]
                        elif len(d) > 1:
                            body = d[2:2 + d[1]]
                    elif d and (d[0] >> 4) == 1:
                        body = d[2:]
                    looks_like_answer = (
                        (len(body) >= 3 and body[0] == 0x62 and body[1] == 0xF1 and body[2] == 0x87)
                        or (len(body) >= 2 and body[0] == 0x7F and body[1] == 0x22)
                        or (d and (d[0] >> 4) == 1 and frame.can_id == rx)
                    )
                    if frame.can_id == rx or looks_like_answer:
                        if frame.can_id == tx and not extended:
                            continue
                        found = (frame.can_id, bytes(body), frame.fd)
                        # If it was a first frame, send flow control and collect the rest
                        if d and (d[0] >> 4) == 1:
                            self.iso.rx_id = frame.can_id
                            try:
                                self.iso._send_frame(bytes([0x30, 0x00, 0x00]))
                                total = ((d[0] & 0x0F) << 8) | d[1]
                                buf = bytearray(body)
                                while len(buf) < total:
                                    cf = self.iso._recv_from_ecu(time.monotonic() + timeout)
                                    if cf is None:
                                        break
                                    if cf.data and (cf.data[0] >> 4) == 2:
                                        buf += cf.data[1:]
                                found = (frame.can_id, bytes(buf[:total]), frame.fd)
                            except IsoTpError:
                                pass
                        break
        finally:
            self.iso.tx_id, self.iso.rx_id, self.iso.extended = old
        return found

    def cmd_scan(self, argv):
        timeout = float(argv[0]) if argv else 0.15
        self.out(self.mode_text())
        # 1) Passive listen first, so we can see if anything is alive on the bus
        passive = self._collect_passive(1.0)
        self._print_seen(passive, 1.0, "Passive traffic before probing (1.0 s):")

        answers = []

        def report(tx, rx, ext, name, res):
            fmt = "%08X" if ext else "%03X"
            if res is None:
                self.out("  TX %s -> RX %s  %-52s no answer" % (fmt % tx, fmt % rx, name))
                return
            rid, body, was_fd = res
            answers.append((tx, rid, ext))
            desc = hex_bytes(body)
            if len(body) >= 3 and body[0] == 0x62:
                data = body[3:]
                if is_mostly_printable(data):
                    desc += "  '%s'" % ascii_preview(data).strip()
            elif len(body) >= 3 and body[0] == 0x7F:
                desc += "  (NRC 0x%02X %s)" % (body[2], nrc_text(body[2]))
            self.out("  TX %s -> RX %s  %-52s ANSWER on %s [%s]: %s" % (
                fmt % tx, fmt % rx, name, ("%08X" if ext else "%03X") % rid,
                "CAN-FD" if was_fd else "classic", desc))

        self.out("Probing the MEB onboard charger (diag 0xC6) first:")
        report(OBC_TX_ID, OBC_RX_ID, False, "HV battery charger / OBC (diag 0xC6)",
               self._probe(OBC_TX_ID, OBC_RX_ID, False, max(timeout, 0.3)))

        self.out("Probing known VAG MEB 29-bit diagnostic pairs:")
        for tx, rx, name in KNOWN_29BIT:
            report(tx, rx, True, name, self._probe(tx, rx, True, timeout))

        self.out("Probing known VAG 11-bit diagnostic pairs:")
        for tx, rx, name in KNOWN_11BIT:
            if tx == OBC_TX_ID:
                continue
            report(tx, rx, False, name, self._probe(tx, rx, False, timeout))

        self.out("Probing the rest of 11-bit 0x700..0x7EF (reply ID learned from the answer):")
        known_tx = {p[0] for p in KNOWN_11BIT}
        for tx in range(0x700, 0x7F0):
            if tx in known_tx:
                continue
            res = self._probe(tx, tx + 8, False, min(timeout, 0.08))
            if res is not None:
                report(tx, tx + 8, False, "11-bit scan", res)

        if answers:
            self.out("Scan done: %d address(es) answered." % len(answers))
            if any(a[0] == OBC_TX_ID and not a[2] for a in answers):
                self.out("The onboard charger answered on 0x744 -> 0x7AE.")
        else:
            self.out("Scan done: nothing answered. Check wiring/termination, power, "
                     "'wake on', and whether the adapter can receive the charger's frame type.")
        return answers

    # ----- firmware / memory dump -------------------------------------------
    def _resp_text(self, resp):
        if resp is None:
            return "no response"
        if nrc_of(resp) is not None:
            return describe_nrc(resp)
        return hex_bytes(resp)

    def _enter_session(self, name):
        """Switch diagnostic session before a dump attempt. Returns True on success."""
        sub = SESSION_NAMES.get(str(name).lower())
        if sub is None:
            sub = parse_int(str(name))
        resp = self.uds([0x10, sub], timeout=max(self.iso.timeout, 2.0))
        if resp is not None and resp[0] == 0x50:
            self.out("Session 0x%02X active." % sub)
            return True
        self.out("Could not enter session 0x%02X: %s (continuing anyway)" % (sub, self._resp_text(resp)))
        return False

    def _security_access(self, level, key_hex):
        """Try UDS 0x27 Security Access.

        Requests the seed for 'level' (odd number). If the user supplied a key,
        it is sent back as-is. No seed/key algorithm is built in: if no key is
        given, the seed is printed so it can be used elsewhere, and the dump
        is still attempted.
        Returns a short text describing what happened (stored in the metadata).
        """
        level &= 0xFF
        if level % 2 == 0:
            level -= 1  # seed requests use the odd sub-function
        resp = self.uds([0x27, level], timeout=max(self.iso.timeout, 2.0))
        if resp is None:
            self.out("Security access 27 %02X: no response" % level)
            return "seed request: no response"
        if nrc_of(resp) is not None:
            self.out("Security access 27 %02X: %s" % (level, describe_nrc(resp)))
            return "seed request: " + describe_nrc(resp)
        if resp[0] != 0x67:
            self.out("Security access 27 %02X: unexpected %s" % (level, hex_bytes(resp)))
            return "seed request: unexpected " + hex_bytes(resp)
        seed = bytes(resp[2:])
        self.out("Security access 27 %02X: seed = %s" % (level, hex_bytes(seed) or "(empty)"))
        if seed and all(b == 0 for b in seed):
            self.out("Seed is all zeros: security access is already unlocked.")
            return "already unlocked (zero seed)"
        if not key_hex:
            self.out("No --security-key given, so no key is sent. Trying the read anyway.")
            return "seed received (%s), no key supplied" % hex_bytes(seed)
        key = parse_hex_tokens([key_hex])
        resp = self.uds([0x27, level + 1] + list(key), timeout=max(self.iso.timeout, 2.0))
        if resp is not None and resp[0] == 0x67:
            self.out("Security access unlocked with the supplied key.")
            return "unlocked with supplied key"
        self.out("Security key rejected: %s" % self._resp_text(resp))
        return "key rejected: " + self._resp_text(resp)

    def _read_part_number(self):
        resp = self.uds([0x22, 0xF1, 0x87])
        if resp is not None and len(resp) >= 3 and resp[0] == 0x62:
            raw = bytes(resp[3:])
            text = raw.decode("ascii", errors="replace").strip("\x00 ")
            return text
        return None

    def _prepare_dump(self, opts):
        """Enter the chosen session, then try security access. Returns status text."""
        self._enter_session(opts["session"])
        return self._security_access(opts["security_level"], opts["security_key"])

    def _sidecar_path(self, out_path):
        if out_path.lower().endswith(".bin"):
            return out_path[:-4] + ".json"
        return out_path + ".json"

    def _write_metadata(self, out_path, meta):
        with open(self._sidecar_path(out_path), "w") as f:
            json.dump(meta, f, indent=2)

    def _load_resume(self, out_path, addr, length, method):
        """If a previous partial dump matches, return how many bytes are already saved."""
        side = self._sidecar_path(out_path)
        if not (os.path.exists(out_path) and os.path.exists(side)):
            return 0
        try:
            with open(side) as f:
                meta = json.load(f)
        except (OSError, ValueError):
            return 0
        if (meta.get("address") == "0x%08X" % addr and meta.get("length") == length
                and meta.get("method_requested") == method and not meta.get("complete")):
            have = os.path.getsize(out_path)
            return min(have, length)
        return 0

    def _save_progress(self, out_path, data, meta, complete, stop_reason):
        with open(out_path, "wb") as f:
            f.write(data)
        meta = dict(meta)
        meta["bytes_read"] = len(data)
        meta["complete"] = complete
        meta["stop_reason"] = stop_reason
        meta["updated"] = time.strftime("%Y-%m-%d %H:%M:%S %Z")
        self._write_metadata(out_path, meta)

    def _progress(self, done, total, addr):
        pct = 100.0 * done / total if total else 100.0
        self.out("  %6d / %d bytes (%5.1f%%)  at 0x%08X" % (done, total, pct, addr))

    # ----- 0x23 ReadMemoryByAddress ------------------------------------------
    def _rmba_read(self, alfid, addr, size):
        """One 0x23 read. Returns (data or None, response)."""
        resp = self.uds(build_rmba(alfid, addr, size), timeout=max(self.iso.timeout, 2.0))
        if resp is not None and len(resp) >= 1 and resp[0] == 0x63:
            return bytes(resp[1:]), resp
        return None, resp

    def _choose_alfid(self, opts, addr, block):
        """Pick an address/length format. In auto mode, try 0x44, 0x24, 0x14."""
        if opts["alfid"] != "auto":
            return opts["alfid"], None
        last = None
        for alfid in AUTO_ALFIDS:
            try:
                encode_addr_size(alfid, addr, min(block, 0xFFFF))
            except ValueError:
                continue
            size = min(block, 16)
            # Shrink the test read so it fits the length field of this format
            _, size_len = alfid_sizes(alfid)
            size = min(size, (1 << (8 * size_len)) - 1)
            data, resp = self._rmba_read(alfid, addr, size)
            if data is not None:
                self.out("ReadMemoryByAddress works with format 0x%02X." % alfid)
                return alfid, data
            last = resp
            self.out("Format 0x%02X: %s" % (alfid, self._resp_text(resp)))
            nrc = nrc_of(resp)
            # Security or session problems will not change with another format
            if nrc in (0x33, 0x22, 0x7F, 0x7E) or resp is None:
                return None, resp
        return None, last

    def _dump_rmba(self, opts, out_path, meta):
        addr = opts["addr"]
        length = opts["length"]
        block = max(1, opts["block"])
        data = bytearray()
        done = 0
        if opts["resume"]:
            done = self._load_resume(out_path, addr, length, opts["method"])
            if done:
                with open(out_path, "rb") as f:
                    data += f.read(done)
                self.out("Resuming: %d byte(s) already saved in %s" % (done, out_path))

        alfid, first = self._choose_alfid(opts, addr + done, block)
        if alfid is None:
            reason = "ReadMemoryByAddress not usable: " + self._resp_text(first)
            self.out(reason)
            meta["alfid"] = None
            return bytes(data), False, reason
        meta["alfid"] = "0x%02X" % alfid
        _, size_len = alfid_sizes(alfid)
        max_block = min(block, (1 << (8 * size_len)) - 1)

        stop_reason = None
        complete = False
        try:
            while done < length:
                size = min(max_block, length - done)
                chunk, resp = self._rmba_read(alfid, addr + done, size)
                if chunk is None:
                    stop_reason = "stopped at 0x%08X: %s" % (addr + done, self._resp_text(resp))
                    self.out(stop_reason)
                    break
                if len(chunk) == 0:
                    stop_reason = "stopped at 0x%08X: ECU returned no data" % (addr + done)
                    self.out(stop_reason)
                    break
                if len(chunk) > size:
                    chunk = chunk[:size]
                data += chunk
                done += len(chunk)
                self._progress(done, length, addr + done)
                self._save_progress(out_path, data, meta, False, None)
            else:
                complete = True
                stop_reason = "complete"
        except KeyboardInterrupt:
            stop_reason = "interrupted by user at 0x%08X" % (addr + done)
            self.out(stop_reason + " (partial data saved, run again to resume)")
        return bytes(data), complete, stop_reason

    # ----- 0x35 / 0x36 / 0x37 upload -----------------------------------------
    def _dump_upload(self, opts, out_path, meta):
        addr = opts["addr"]
        length = opts["length"]
        data = bytearray()
        done = 0
        if opts["resume"]:
            done = self._load_resume(out_path, addr, length, opts["method"])
            if done:
                with open(out_path, "rb") as f:
                    data += f.read(done)
                self.out("Resuming upload from byte %d (new RequestUpload for the rest)" % done)

        alfids = AUTO_ALFIDS if opts["alfid"] == "auto" else [opts["alfid"]]
        resp = None
        used = None
        for alfid in alfids:
            try:
                req = build_request_upload(alfid, addr + done, length - done)
            except ValueError as exc:
                self.out("Format 0x%02X skipped: %s" % (alfid, exc))
                continue
            resp = self.uds(req, timeout=max(self.iso.timeout, 2.0))
            if resp is not None and resp[0] == 0x75:
                used = alfid
                break
            self.out("RequestUpload format 0x%02X: %s" % (alfid, self._resp_text(resp)))
            nrc = nrc_of(resp)
            if nrc in (0x33, 0x22, 0x7F, 0x7E) or resp is None:
                break
        if used is None:
            reason = "RequestUpload not accepted: " + self._resp_text(resp)
            self.out(reason)
            return bytes(data), False, reason
        meta["alfid"] = "0x%02X" % used
        try:
            max_block = parse_max_block_length(resp)
        except ValueError as exc:
            reason = "Bad RequestUpload response: %s" % exc
            self.out(reason)
            return bytes(data), False, reason
        meta["max_block_length"] = max_block
        self.out("RequestUpload accepted (format 0x%02X), max block length %d bytes." % (used, max_block))

        counter = 1
        complete = False
        stop_reason = None
        remaining = length - done
        try:
            while len(data) - done < remaining:
                resp = self.uds([0x36, counter], timeout=max(self.iso.timeout, 3.0))
                if resp is None or nrc_of(resp) is not None or resp[0] != 0x76:
                    stop_reason = "TransferData block %d failed: %s" % (counter, self._resp_text(resp))
                    self.out(stop_reason)
                    break
                if len(resp) >= 2 and resp[1] != counter:
                    stop_reason = "TransferData block counter mismatch (sent %d, got %d)" % (counter, resp[1])
                    self.out(stop_reason)
                    break
                chunk = bytes(resp[2:])
                if not chunk:
                    stop_reason = "TransferData block %d returned no data" % counter
                    self.out(stop_reason)
                    break
                need = remaining - (len(data) - done)
                data += chunk[:need]
                counter = (counter + 1) & 0xFF
                self._progress(len(data), length, addr + len(data))
                self._save_progress(out_path, data, meta, False, None)
            if len(data) - done >= remaining:
                complete = True
                stop_reason = "complete"
        except KeyboardInterrupt:
            stop_reason = "interrupted by user (partial data saved, run again to resume)"
            self.out(stop_reason)
        # Always try to close the transfer politely
        resp = self.uds([0x37], timeout=max(self.iso.timeout, 2.0))
        if resp is not None and resp[0] == 0x77:
            self.out("RequestTransferExit OK.")
        else:
            self.out("RequestTransferExit: %s" % self._resp_text(resp))
        return bytes(data), complete, stop_reason

    def cmd_dump(self, argv):
        defaults = {k: getattr(self.args, k, None) for k in
                    ("addr", "length", "out", "method", "alfid", "block",
                     "security_level", "security_key", "session")}
        # argparse defaults that should not override command defaults unless set
        if defaults.get("method") is None:
            defaults["method"] = None
        opts = parse_dump_options(argv, defaults)
        if getattr(self.args, "no_resume", False):
            opts["resume"] = False
        if opts["addr"] is None or opts["length"] is None:
            self.out("usage: dump <addr> <length> [--out file.bin] [--method rmba|upload|auto] "
                     "[--alfid auto|0x44] [--block 0x100] [--security-level 0x01] "
                     "[--security-key <hex>] [--session extended|programming] [--no-resume]")
            return None
        if opts["length"] <= 0:
            self.out("Length must be greater than zero.")
            return None
        out_path = opts["out"] or ("dump_%08X_%X.bin" % (opts["addr"], opts["length"]))

        self.out("Dump 0x%08X, %d (0x%X) bytes, method %s -> %s"
                 % (opts["addr"], opts["length"], opts["length"], opts["method"], out_path))
        self.out("Note: firmware readout usually needs security access. If the charger "
                 "refuses, the NRC is shown and whatever was read is saved.")
        part = self._read_part_number()
        if part:
            self.out("Part number (F187): %s" % part)
        security = self._prepare_dump(opts)

        meta = {
            "tool": "meb_obc_uds.py",
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
            "address": "0x%08X" % opts["addr"],
            "length": opts["length"],
            "part_number_f187": part,
            "method_requested": opts["method"],
            "method_succeeded": None,
            "security": security,
            "session_requested": opts["session"],
            "tx_id": "0x%X" % self.iso.tx_id,
            "rx_id": "0x%X" % self.iso.rx_id,
        }

        methods = ["rmba", "upload"] if opts["method"] == "auto" else [opts["method"]]
        data, complete, reason, used = b"", False, None, None
        for idx, method in enumerate(methods):
            self.out("--- Trying %s ---" % ("0x23 ReadMemoryByAddress" if method == "rmba"
                                            else "0x35/0x36/0x37 RequestUpload"))
            if method == "rmba":
                data, complete, reason = self._dump_rmba(opts, out_path, meta)
            else:
                data, complete, reason = self._dump_upload(opts, out_path, meta)
            if data:
                used = method
            if complete or data:
                break
            if idx + 1 < len(methods):
                self.out("Trying the next method.")
        meta["method_succeeded"] = used if (complete or data) else None
        self._save_progress(out_path, data, meta, complete, reason)
        self.out("Saved %d of %d byte(s) to %s (%s)" % (len(data), opts["length"], out_path,
                                                      "complete" if complete else "partial"))
        self.out("Metadata: %s" % self._sidecar_path(out_path))
        if not complete:
            self.out("Result: %s" % reason)
        return {"complete": complete, "bytes": len(data), "reason": reason, "out": out_path}

    # ----- mem-probe ---------------------------------------------------------
    def cmd_mem_probe(self, argv):
        opts = parse_dump_options(argv)
        size = max(1, opts["probe_size"])
        if opts["addrs"]:
            targets = [(a, "user supplied") for a in opts["addrs"]]
        else:
            targets = list(PROBE_CANDIDATES)
            self.out("No address given: trying a short list of generic candidate addresses.")
        self.out("mem-probe: reading %d byte(s) at each address with 0x23 ReadMemoryByAddress" % size)
        part = self._read_part_number()
        if part:
            self.out("Part number (F187): %s" % part)
        self._prepare_dump(opts)
        alfids = AUTO_ALFIDS if opts["alfid"] == "auto" else [opts["alfid"]]
        results = []
        for addr, label in targets:
            line = None
            for alfid in alfids:
                try:
                    encode_addr_size(alfid, addr, size)
                except ValueError:
                    continue
                data, resp = self._rmba_read(alfid, addr, size)
                if data is not None:
                    line = "0x%08X  %-38s format 0x%02X  DATA %s  '%s'" % (
                        addr, label, alfid, hex_bytes(data), ascii_preview(data))
                    results.append({"address": "0x%08X" % addr, "alfid": "0x%02X" % alfid,
                                    "data": hex_bytes(data)})
                    break
                line = "0x%08X  %-38s format 0x%02X  %s" % (addr, label, alfid, self._resp_text(resp))
                nrc = nrc_of(resp)
                if nrc in (0x33, 0x22, 0x7F, 0x7E) or resp is None:
                    break
            self.out(line)
            # Record failures too (successful reads were already recorded above)
            if not any(r.get("address") == "0x%08X" % addr for r in results):
                results.append({"address": "0x%08X" % addr, "result": line})
        if opts["out"]:
            with open(opts["out"], "w") as f:
                json.dump(results, f, indent=2)
            self.out("Saved probe results to %s" % opts["out"])
        return results

    # ----- dispatch ----------------------------------------------------------
    COMMANDS = {
        "scan": "cmd_scan",
        "id": "cmd_id",
        "meas": "cmd_meas",
        "dtcs": "cmd_dtcs",
        "clear-dtcs": "cmd_clear_dtcs",
        "session": "cmd_session",
        "keepalive": "cmd_keepalive",
        "wake": "cmd_wake",
        "read": "cmd_read",
        "scan-dids": "cmd_scan_dids",
        "raw": "cmd_raw",
        "sniff": "cmd_sniff",
        "mode": "cmd_mode",
        "target": "cmd_target",
        "dump": "cmd_dump",
        "mem-probe": "cmd_mem_probe",
        "memprobe": "cmd_mem_probe",
    }

    HELP = """Commands:
  scan [timeout]                 probe charger 0x744/0x7AE, known MEB addresses, show bus traffic
  id                             read standard VAG identification DIDs
  meas                           read charger measurement DIDs (OBDb MEB list)
  read <DID> [DID2 ...]          read data by identifier (hex), e.g. read F187 103D
  scan-dids <start> <end> [--out file.json|file.csv]
  dtcs [mask]                    read DTCs (19 02 FF)
  clear-dtcs                     clear DTCs (14 FF FF FF), asks for confirmation
  session <default|extended|programming|0xNN>
  keepalive on|off               TesterPresent 3E 80 every 2 s
  wake on [hvk] | wake off       0x3C0 KL15 wake every 100 ms (optional + 0x503)
  raw <hex bytes>                send any UDS request, e.g. raw 22 F1 87
  sniff [seconds]                passive bus monitor
  mode [fd|classic]              show or change transmit frame type
  target [tx rx [ext|std]]       show or change the diagnostic ID pair
  dump <addr> <length> [options] try to read memory to a .bin file (+ .json metadata)
                                 options: --out file.bin  --method rmba|upload|auto
                                 --alfid auto|0x44|0x24|0x14  --block 0x100
                                 --security-level 0x01  --security-key <hex>
                                 --session extended|programming  --no-resume
  mem-probe [addr ...] [options] read 16 bytes at candidate addresses to find readable areas
  help                           this text
  quit                           exit
"""

    def run_command(self, argv, interactive=False):
        if not argv:
            return True
        cmd = argv[0].lower()
        rest = argv[1:]
        if cmd in ("quit", "exit", "q"):
            return False
        if cmd in ("help", "?"):
            self.out(self.HELP)
            return True
        handler = self.COMMANDS.get(cmd)
        if handler is None:
            self.out("Unknown command '%s'. Type 'help'." % cmd)
            return True
        try:
            if cmd == "clear-dtcs":
                self.cmd_clear_dtcs(rest, interactive=interactive)
            else:
                getattr(self, handler)(rest)
        except (ValueError, IsoTpError) as exc:
            self.out("Error: %s" % exc)
        return True

    def repl(self):
        self.out("VW MEB onboard charger UDS tool. " + self.target_text())
        self.out(self.mode_text())
        self.out("Type 'help' for commands, 'quit' to exit.")
        while True:
            try:
                line = input("obc> ")
            except (EOFError, KeyboardInterrupt):
                self.out("")
                break
            try:
                argv = split_args(line)
            except ValueError as exc:
                self.out("Error: %s" % exc)
                continue
            if not self.run_command(argv, interactive=True):
                break

    def close(self):
        for bg in (self.keepalive, self.wake):
            if bg:
                bg.stop()


def split_args(line):
    import shlex
    return shlex.split(line, comments=True)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------
def build_parser():
    p = argparse.ArgumentParser(
        description="VW MEB ID.3 onboard charger (OBC, diag 0xC6) bench UDS tool over SocketCAN.",
        epilog="With no command, an interactive prompt is started.")
    p.add_argument("-i", "--interface", default="can0", help="SocketCAN interface (default can0)")
    p.add_argument("--classic", action="store_true",
                   help="transmit classic 8-byte CAN frames (also used automatically if CAN-FD is unavailable)")
    p.add_argument("--no-brs", action="store_true", help="send CAN-FD frames without bit rate switch")
    p.add_argument("--pad", default="0x55", help="padding byte (default 0x55)")
    p.add_argument("--tx", default=None, help="request CAN ID (default 0x744)")
    p.add_argument("--rx", default=None, help="response CAN ID (default 0x7AE)")
    p.add_argument("--ext", action="store_true", help="use 29-bit extended IDs")
    p.add_argument("--timeout", type=float, default=1.0, help="response timeout in seconds (default 1.0)")
    p.add_argument("--pending-timeout", type=float, default=5.0,
                   help="extra wait after a 0x78 response-pending (default 5.0)")
    p.add_argument("--wake", action="store_true", help="start KL15 wake (0x3C0) immediately")
    p.add_argument("--yes", action="store_true", help="confirm clear-dtcs without prompting")
    # Firmware / memory dump options (used by --dump, 'dump' and 'mem-probe')
    p.add_argument("--dump", action="store_true", help="run a memory dump and exit (see --addr/--length)")
    p.add_argument("--addr", default=None, help="dump start address in hex, e.g. 0x80000000")
    p.add_argument("--length", default=None, help="dump length in hex bytes, e.g. 0x1000")
    p.add_argument("--out", default=None, help="output .bin file for dump")
    p.add_argument("--method", default=None, help="dump method: rmba (0x23, default), upload (0x35/0x36/0x37) or auto")
    p.add_argument("--alfid", default=None, help="address-and-length format byte, default auto (0x44, 0x24, 0x14)")
    p.add_argument("--block", default=None, help="bytes per 0x23 read, default 0x100")
    p.add_argument("--security-level", dest="security_level", default=None,
                   help="security access seed level, default 0x01 (0x11 is common for VAG programming)")
    p.add_argument("--security-key", dest="security_key", default=None, help="known security key as hex")
    p.add_argument("--session", default=None, help="session to enter before dump: extended (default) or programming")
    p.add_argument("--no-resume", dest="no_resume", action="store_true", help="start the dump again instead of resuming")
    p.add_argument("command", nargs=argparse.REMAINDER, help="command and arguments (see help)")
    return p


def main(argv=None, transport=None):
    args = build_parser().parse_args(argv)
    args.pad = parse_int(args.pad) & 0xFF
    for name in ("addr", "length", "block", "security_level"):
        value = getattr(args, name)
        setattr(args, name, parse_int(value) if value is not None else None)
    if args.alfid is not None and str(args.alfid).lower() != "auto":
        args.alfid = parse_int(args.alfid)
    args.tx = parse_int(args.tx) if args.tx else OBC_TX_ID
    args.rx = parse_int(args.rx) if args.rx else OBC_RX_ID
    if args.tx > 0x7FF or args.rx > 0x7FF:
        args.ext = True

    if transport is None:
        try:
            transport = SocketCanTransport(args.interface, force_classic=args.classic)
        except OSError as exc:
            print("Cannot open %s: %s" % (args.interface, exc))
            print("Is the interface up? See README.md for CANable setup commands.")
            return 2

    tool = ObcTool(transport, args)
    if args.classic and getattr(transport, "fd_capable", False):
        tool.iso.fd = False
    try:
        if args.wake:
            tool.cmd_wake(["on"])
        if args.dump:
            tool.run_command(["dump"] + list(args.command), interactive=False)
        elif args.command:
            tool.run_command(args.command, interactive=False)
        else:
            tool.repl()
    finally:
        tool.close()
        transport.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
