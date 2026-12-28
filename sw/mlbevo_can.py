#!/usr/bin/env python3
"""
mlbevo_can.py - CAN transport, AUTOSAR E2E Profile 2 checksums, ISO-TP and UDS
for the VW/Audi MLBevo onboard charger bench tools.

Contents
--------
1. CanFrame / open_bus()  - Linux SocketCAN with no external packages, or the
                           optional python-can backend (PCAN, etc.).
2. crc8_h2f() / e2e_protect() / e2e_check() - the VAG CRC-8-H2F used on the
                           safety frames (02_BENCH_CAN_SPEC.md section 1).
3. IsoTp  - ISO 15765-2 segmentation/reassembly for classic CAN.
4. UdsClient - UDS requests with 0x7F xx 0x78 ResponsePending handling and
               plain-English negative response codes.
5. MockBus / MockObcUds - software stand-ins used by --dry-run and the tests.

Nothing in this file writes to a charger by itself.
"""

import socket
import struct
import time
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# CAN frames and buses
# ---------------------------------------------------------------------------

CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CAN_ERR_FLAG = 0x20000000
CAN_SFF_MASK = 0x000007FF
CAN_EFF_MASK = 0x1FFFFFFF


@dataclass
class CanFrame:
    can_id: int
    data: bytes
    extended: bool = False
    timestamp: float = field(default_factory=time.time)

    def hex(self) -> str:
        return " ".join(f"{b:02X}" for b in self.data)

    def id_text(self) -> str:
        return f"0x{self.can_id:08X}" if self.extended else f"0x{self.can_id:03X}"


class BusError(Exception):
    pass


class SocketCanBus:
    """Plain Linux SocketCAN raw socket. Classic CAN, 8-byte frames."""

    name = "socketcan"

    def __init__(self, channel: str):
        self.channel = channel
        try:
            self.sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
            self.sock.bind((channel,))
        except OSError as exc:
            raise BusError(f"Cannot open SocketCAN interface '{channel}': {exc}") from exc
        self.sock.settimeout(0.05)

    def send(self, frame: CanFrame) -> None:
        cid = frame.can_id | (CAN_EFF_FLAG if frame.extended else 0)
        data = bytes(frame.data)[:8]
        pkt = struct.pack("=IB3x8s", cid, len(data), data.ljust(8, b"\x00"))
        self.sock.send(pkt)

    def recv(self, timeout: float = 0.05):
        self.sock.settimeout(max(timeout, 0.0))
        try:
            pkt = self.sock.recv(16)
        except (socket.timeout, BlockingIOError):
            return None
        if len(pkt) < 16:
            return None
        cid, dlc, data = struct.unpack("=IB3x8s", pkt[:16])
        if cid & CAN_ERR_FLAG:
            return None
        ext = bool(cid & CAN_EFF_FLAG)
        return CanFrame(cid & (CAN_EFF_MASK if ext else CAN_SFF_MASK), data[:dlc], ext)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class PythonCanBus:
    """Optional python-can backend, e.g. PCAN on Windows or Linux."""

    name = "python-can"

    def __init__(self, interface: str, channel: str, bitrate: int = 500000):
        try:
            import can  # optional dependency
        except ImportError as exc:
            raise BusError("python-can is not installed. Use SocketCAN, or: pip install python-can") from exc
        self._can = can
        try:
            self.bus = can.Bus(interface=interface, channel=channel, bitrate=bitrate)
        except Exception as exc:  # python-can raises many backend-specific errors
            raise BusError(f"Cannot open python-can {interface}:{channel}: {exc}") from exc

    def send(self, frame: CanFrame) -> None:
        msg = self._can.Message(arbitration_id=frame.can_id, data=bytes(frame.data),
                                is_extended_id=frame.extended, is_fd=False)
        self.bus.send(msg)

    def recv(self, timeout: float = 0.05):
        msg = self.bus.recv(timeout)
        if msg is None or msg.is_error_frame:
            return None
        return CanFrame(msg.arbitration_id, bytes(msg.data), msg.is_extended_id)

    def close(self) -> None:
        self.bus.shutdown()


class MockBus:
    """In-memory bus. Records everything sent; received frames are queued by a peer."""

    name = "mock"

    def __init__(self, peer=None):
        self.sent = []          # list of CanFrame
        self.rx = []            # list of CanFrame waiting to be read
        self.peer = peer        # optional object with on_frame(bus, frame)

    def send(self, frame: CanFrame) -> None:
        f = CanFrame(frame.can_id, bytes(frame.data), frame.extended)
        self.sent.append(f)
        if self.peer is not None:
            self.peer.on_frame(self, f)

    def recv(self, timeout: float = 0.05):
        if self.rx:
            return self.rx.pop(0)
        if timeout > 0:
            time.sleep(min(timeout, 0.002))
        return None

    def inject(self, can_id: int, data: bytes, extended: bool = None) -> None:
        if extended is None:
            extended = can_id > 0x7FF
        self.rx.append(CanFrame(can_id, bytes(data), extended))

    def close(self) -> None:
        pass


def open_bus(backend: str, channel: str, bitrate: int = 500000):
    """backend: 'socketcan' (default), 'pcan' or 'python-can'."""
    backend = (backend or "socketcan").lower()
    if backend == "socketcan":
        return SocketCanBus(channel)
    if backend == "pcan":
        return PythonCanBus("pcan", channel or "PCAN_USBBUS1", bitrate)
    if backend in ("python-can", "pythoncan"):
        # channel format "interface:channel", e.g. "pcan:PCAN_USBBUS1" or "socketcan:can0"
        if ":" in channel:
            iface, ch = channel.split(":", 1)
        else:
            iface, ch = "socketcan", channel
        return PythonCanBus(iface, ch, bitrate)
    raise BusError(f"Unknown backend '{backend}'. Use socketcan, pcan or python-can.")


# ---------------------------------------------------------------------------
# AUTOSAR E2E Profile 2 (VAG CRC-8-H2F)
# ---------------------------------------------------------------------------

def crc8_h2f(data_bytes_1_to_end, data_id_list, bz) -> int:
    """Exactly the algorithm in 02_BENCH_CAN_SPEC.md:
    CRC over data[1..DLC-1], then DataIDList[BZ], poly 0x2F, init 0xFF, xorout 0xFF."""
    crc = 0xFF
    for byte in list(data_bytes_1_to_end) + [data_id_list[bz & 0x0F]]:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x2F) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
    return crc ^ 0xFF


def e2e_protect(data: bytes, data_id_list, bz: int) -> bytes:
    """Put the alive counter BZ in byte 1 low nibble and the CRC in byte 0."""
    d = bytearray(data)
    d[1] = (d[1] & 0xF0) | (bz & 0x0F)
    d[0] = crc8_h2f(d[1:], data_id_list, bz)
    return bytes(d)


def e2e_check(data: bytes, data_id_list):
    """Return True/False if the CRC matches, or None if no list is known."""
    if data_id_list is None or len(data) < 2:
        return None
    bz = data[1] & 0x0F
    return crc8_h2f(data[1:], data_id_list, bz) == data[0]


# ---------------------------------------------------------------------------
# ISO-TP (ISO 15765-2), classic CAN
# ---------------------------------------------------------------------------

class IsoTpError(Exception):
    pass


class IsoTp:
    """Very small ISO-TP client for one request/response ID pair."""

    def __init__(self, bus, tx_id: int, rx_id: int, padding: int = 0x00, timeout: float = 1.0):
        self.bus = bus
        self.tx_id = tx_id
        self.rx_id = rx_id
        self.padding = padding
        self.timeout = timeout

    def _send_raw(self, payload: bytes) -> None:
        data = bytes(payload) + bytes([self.padding]) * (8 - len(payload))
        self.bus.send(CanFrame(self.tx_id, data, self.tx_id > 0x7FF))

    def _recv_tp(self, deadline: float):
        """Wait for the next frame from rx_id until deadline."""
        while time.time() < deadline:
            f = self.bus.recv(min(0.05, max(0.0, deadline - time.time())))
            if f is not None and f.can_id == self.rx_id:
                return f
        return None

    def send(self, payload: bytes) -> None:
        payload = bytes(payload)
        if len(payload) <= 7:
            self._send_raw(bytes([len(payload)]) + payload)
            return
        if len(payload) > 4095:
            raise IsoTpError("Payload too long for classic ISO-TP")
        # First frame
        self._send_raw(bytes([0x10 | (len(payload) >> 8), len(payload) & 0xFF]) + payload[:6])
        rest = payload[6:]
        # Wait for flow control
        deadline = time.time() + self.timeout
        bs, stmin = 0, 0
        while True:
            f = self._recv_tp(deadline)
            if f is None:
                raise IsoTpError("No flow control from ECU")
            pci = f.data[0] >> 4
            if pci != 3:
                continue
            fs = f.data[0] & 0x0F
            if fs == 1:  # wait
                deadline = time.time() + self.timeout
                continue
            if fs == 2:
                raise IsoTpError("ECU reported flow control overflow")
            bs = f.data[1]
            stmin = f.data[2]
            break
        seq = 1
        sent_in_block = 0
        while rest:
            chunk, rest = rest[:7], rest[7:]
            if stmin <= 0x7F:
                time.sleep(stmin / 1000.0)
            elif 0xF1 <= stmin <= 0xF9:
                time.sleep((stmin - 0xF0) / 10000.0)
            self._send_raw(bytes([0x20 | (seq & 0x0F)]) + chunk)
            seq += 1
            sent_in_block += 1
            if bs and sent_in_block >= bs and rest:
                sent_in_block = 0
                deadline = time.time() + self.timeout
                while True:
                    f = self._recv_tp(deadline)
                    if f is None:
                        raise IsoTpError("No flow control from ECU (block)")
                    if f.data[0] >> 4 == 3:
                        break

    def receive(self, timeout: float = None) -> bytes:
        timeout = self.timeout if timeout is None else timeout
        deadline = time.time() + timeout
        f = self._recv_tp(deadline)
        if f is None:
            raise IsoTpError("Timeout waiting for ECU response")
        pci = f.data[0] >> 4
        if pci == 0:
            n = f.data[0] & 0x0F
            return bytes(f.data[1:1 + n])
        if pci == 1:
            total = ((f.data[0] & 0x0F) << 8) | f.data[1]
            buf = bytearray(f.data[2:8])
            # Send flow control: clear to send, block size 0, STmin 0
            self._send_raw(bytes([0x30, 0x00, 0x00]))
            seq = 1
            while len(buf) < total:
                f = self._recv_tp(time.time() + timeout)
                if f is None:
                    raise IsoTpError("Timeout waiting for consecutive frame")
                if f.data[0] >> 4 != 2:
                    continue
                if (f.data[0] & 0x0F) != (seq & 0x0F):
                    raise IsoTpError("ISO-TP sequence error")
                buf.extend(f.data[1:8])
                seq += 1
            return bytes(buf[:total])
        raise IsoTpError(f"Unexpected ISO-TP PCI 0x{f.data[0]:02X}")


# ---------------------------------------------------------------------------
# UDS (ISO 14229)
# ---------------------------------------------------------------------------

NRC_TEXT = {
    0x10: "general reject",
    0x11: "service not supported",
    0x12: "sub-function not supported",
    0x13: "incorrect message length or invalid format",
    0x14: "response too long",
    0x21: "busy, repeat request",
    0x22: "conditions not correct",
    0x24: "request sequence error",
    0x25: "no response from subnet component",
    0x26: "failure prevents execution of requested action",
    0x31: "request out of range (DID not supported or value not allowed)",
    0x33: "security access denied (the ECU wants 0x27 Security Access first)",
    0x35: "invalid key",
    0x36: "exceeded number of attempts",
    0x37: "required time delay not expired",
    0x70: "upload/download not accepted",
    0x71: "transfer data suspended",
    0x72: "general programming failure",
    0x73: "wrong block sequence counter",
    0x78: "response pending",
    0x7E: "sub-function not supported in active session",
    0x7F: "service not supported in active session (try extended session 10 03)",
    0x81: "RPM too high",
    0x82: "RPM too low",
    0x83: "engine is running",
    0x84: "engine is not running",
    0x88: "vehicle speed too high",
    0x92: "voltage too high",
    0x93: "voltage too low",
}


def nrc_text(nrc: int) -> str:
    return NRC_TEXT.get(nrc, "unknown negative response code")


class UdsError(Exception):
    def __init__(self, service: int, nrc: int):
        self.service = service
        self.nrc = nrc
        super().__init__(f"UDS service 0x{service:02X} rejected: NRC 0x{nrc:02X} - {nrc_text(nrc)}")


class UdsTimeout(Exception):
    pass


class UdsClient:
    def __init__(self, isotp: IsoTp, timeout: float = 1.0, pending_timeout: float = 5.0):
        self.tp = isotp
        self.timeout = timeout
        self.pending_timeout = pending_timeout

    def request(self, payload: bytes) -> bytes:
        """Send a UDS request and return the positive response payload.
        Keeps waiting while the ECU answers 7F xx 78 (response pending)."""
        payload = bytes(payload)
        self.tp.send(payload)
        deadline = time.time() + self.timeout
        while True:
            try:
                resp = self.tp.receive(max(0.05, deadline - time.time()))
            except IsoTpError as exc:
                raise UdsTimeout(str(exc)) from exc
            if not resp:
                continue
            if resp[0] == 0x7F and len(resp) >= 3:
                if resp[2] == 0x78:
                    deadline = time.time() + self.pending_timeout
                    continue
                raise UdsError(resp[1], resp[2])
            if resp[0] == ((payload[0] + 0x40) & 0xFF):
                return resp
            # Some other frame (e.g. stale). Keep waiting until deadline.
            if time.time() > deadline:
                raise UdsTimeout("Unexpected response: " + resp.hex(" "))

    # Convenience helpers -------------------------------------------------
    def session(self, sub: int) -> bytes:
        return self.request(bytes([0x10, sub]))

    def read_did(self, did: int) -> bytes:
        resp = self.request(bytes([0x22, did >> 8, did & 0xFF]))
        if len(resp) < 3 or (resp[1] << 8 | resp[2]) != did:
            raise UdsError(0x22, 0x10)
        return bytes(resp[3:])

    def write_did(self, did: int, data: bytes) -> bytes:
        return self.request(bytes([0x2E, did >> 8, did & 0xFF]) + bytes(data))

    def security_access(self, level: int = 0x01, key: Optional[bytes] = None) -> bytes:
        """UDS 0x27 Security Access with a user-supplied key (no seed-key algorithm here).

        Always requests the seed with 0x27 <level>.
        key=None  -> returns the positive seed response (0x67 <level> <seed...>).
        key given -> sends 0x27 <level+1> <key> and returns the positive response
                     (0x67 <level+1>). Raises UdsError on a negative response
                     (e.g. 0x35 invalid key, 0x36 too many attempts, 0x37 delay)."""
        seed_resp = self.request(bytes([0x27, level & 0xFF]))
        if key is None:
            return seed_resp
        return self.request(bytes([0x27, (level + 1) & 0xFF]) + bytes(key))

    def tester_present(self, suppress: bool = True) -> None:
        if suppress:
            self.tp.send(bytes([0x3E, 0x80]))
        else:
            self.request(bytes([0x3E, 0x00]))


# ---------------------------------------------------------------------------
# Mock OBC for UDS tests
# ---------------------------------------------------------------------------

class MockObcUds:
    """Pretends to be the OBC on a MockBus. Handles single-frame and multi-frame
    ISO-TP requests and answers UDS reads/writes from a DID dictionary."""

    def __init__(self, req_id=0x744, resp_id=0x7AE, dids=None, writable=None,
                 write_needs_extended=True, write_needs_security=True, pending_reads=0,
                 expected_key: Optional[bytes] = None, require_security: Optional[bool] = None):
        self.req_id = req_id
        self.resp_id = resp_id
        self.dids = dict(dids or {})
        self.writable = set(writable or [])
        self.session = 0x01
        self.write_needs_extended = write_needs_extended
        # require_security is an alias for write_needs_security
        self.write_needs_security = write_needs_security if require_security is None else require_security
        self.security_unlocked = False
        # When set, 0x27 is simulated: seed 11 22 33 44, unlock only with this key.
        self.expected_key = None if expected_key is None else bytes(expected_key)
        self.seed_level = None
        self.seed = bytes([0x11, 0x22, 0x33, 0x44])   # dummy seed returned by 0x27
        self.key_attempts = []                        # keys received, for tests
        self.lockout_after = None                     # return 0x36 once this many wrong keys were sent
        self.wrong_keys = 0
        self.pending_reads = pending_reads
        self.dtcs = [(0x0A1B2C, 0x2F), (0x123456, 0x08)]
        self.requests = []
        self.writes = []
        self._rx_buf = None
        self._rx_len = 0
        self._rx_seq = 1

    # bus peer interface
    def on_frame(self, bus, frame):
        if frame.can_id != self.req_id:
            return
        d = frame.data
        pci = d[0] >> 4
        if pci == 0:
            n = d[0] & 0x0F
            self._handle(bus, bytes(d[1:1 + n]))
        elif pci == 1:
            self._rx_len = ((d[0] & 0x0F) << 8) | d[1]
            self._rx_buf = bytearray(d[2:8])
            self._rx_seq = 1
            bus.rx.append(CanFrame(self.resp_id, bytes([0x30, 0, 0, 0, 0, 0, 0, 0])))
        elif pci == 2 and self._rx_buf is not None:
            self._rx_buf.extend(d[1:8])
            self._rx_seq += 1
            if len(self._rx_buf) >= self._rx_len:
                payload = bytes(self._rx_buf[:self._rx_len])
                self._rx_buf = None
                self._handle(bus, payload)
        # pci == 3: flow control from tester, ignored (mock sends all CFs at once)

    @property
    def unlocked(self) -> bool:
        return self.security_unlocked

    @unlocked.setter
    def unlocked(self, value: bool) -> None:
        self.security_unlocked = bool(value)

    def _respond(self, bus, payload: bytes):
        payload = bytes(payload)
        if len(payload) <= 7:
            bus.rx.append(CanFrame(self.resp_id, (bytes([len(payload)]) + payload).ljust(8, b"\x00")))
            return
        ff = bytes([0x10 | (len(payload) >> 8), len(payload) & 0xFF]) + payload[:6]
        bus.rx.append(CanFrame(self.resp_id, ff))
        rest = payload[6:]
        seq = 1
        while rest:
            chunk, rest = rest[:7], rest[7:]
            bus.rx.append(CanFrame(self.resp_id, (bytes([0x20 | (seq & 0x0F)]) + chunk).ljust(8, b"\x00")))
            seq += 1

    def _neg(self, bus, sid, nrc):
        self._respond(bus, bytes([0x7F, sid, nrc]))

    def _handle(self, bus, req: bytes):
        if not req:
            return
        self.requests.append(req)
        sid = req[0]
        if sid == 0x10 and len(req) >= 2:
            self.session = req[1] & 0x7F
            self._respond(bus, bytes([0x50, req[1], 0x00, 0x32, 0x01, 0xF4]))
        elif sid == 0x3E:
            if len(req) >= 2 and req[1] & 0x80:
                return
            self._respond(bus, bytes([0x7E, 0x00]))
        elif sid == 0x22 and len(req) == 3:
            did = (req[1] << 8) | req[2]
            for _ in range(self.pending_reads):
                self._respond(bus, bytes([0x7F, 0x22, 0x78]))
            self.pending_reads = 0
            if did not in self.dids:
                self._neg(bus, sid, 0x31)
                return
            self._respond(bus, bytes([0x62, req[1], req[2]]) + self.dids[did])
        elif sid == 0x2E and len(req) >= 3:
            did = (req[1] << 8) | req[2]
            if did not in self.writable:
                self._neg(bus, sid, 0x31)
                return
            if self.write_needs_extended and self.session != 0x03:
                self._neg(bus, sid, 0x7F)
                return
            if self.write_needs_security and not self.security_unlocked:
                self._neg(bus, sid, 0x33)
                return
            self.dids[did] = bytes(req[3:])
            self.writes.append((did, bytes(req[3:])))
            self._respond(bus, bytes([0x6E, req[1], req[2]]))
        elif sid == 0x19 and len(req) >= 3:
            out = bytearray([0x59, req[1], 0xFF])
            for dtc, st in self.dtcs:
                out += bytes([(dtc >> 16) & 0xFF, (dtc >> 8) & 0xFF, dtc & 0xFF, st])
            self._respond(bus, bytes(out))
        elif sid == 0x14:
            self.dtcs = []
            self._respond(bus, bytes([0x54]))
        elif sid == 0x27:
            if self.expected_key is None or len(req) < 2:
                # Default: refuse, like an ECU that does not accept this request.
                self._neg(bus, sid, 0x12)
                return
            sub = req[1] & 0x7F
            if sub % 2 == 1:
                # Seed request
                self.seed_level = sub
                if self.security_unlocked:
                    self._respond(bus, bytes([0x67, sub]) + bytes(len(self.seed)))
                else:
                    self._respond(bus, bytes([0x67, sub]) + self.seed)
            else:
                # Key send: must follow the matching seed request
                if self.seed_level is None or sub != self.seed_level + 1:
                    self._neg(bus, sid, 0x24)
                    return
                self.seed_level = None
                self.key_attempts.append(bytes(req[2:]))
                if self.lockout_after is not None and self.wrong_keys >= self.lockout_after:
                    self._neg(bus, sid, 0x36)
                    return
                if bytes(req[2:]) == self.expected_key:
                    self.security_unlocked = True
                    self._respond(bus, bytes([0x67, sub]))
                else:
                    self.security_unlocked = False
                    self.wrong_keys += 1
                    if self.lockout_after is not None and self.wrong_keys >= self.lockout_after:
                        self._neg(bus, sid, 0x36)
                    else:
                        self._neg(bus, sid, 0x35)
        else:
            self._neg(bus, sid, 0x11)
