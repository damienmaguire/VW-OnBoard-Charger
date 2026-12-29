#!/usr/bin/env python3
"""
Automated tests for meb_obc_uds.py.

This computer has no SocketCAN, so the tests use an in-memory mock CAN bus and
a mock MEB onboard charger (UDS ECU at 0x744 / 0x7AE) that can answer with
classic CAN or CAN-FD frames.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meb_obc_uds as m


# ---------------------------------------------------------------------------
# In-memory CAN bus
# ---------------------------------------------------------------------------
class MockBus:
    """Frames sent by the tool go to the ECU; frames sent by the ECU go to the tool."""

    def __init__(self):
        self.to_ecu = []
        self.to_tool = []
        self.cond = threading.Condition()
        self.tool_sent = []   # log of everything the tool transmitted
        self.ecu = None

    # transport interface used by the tool
    fd_capable = True

    def send(self, frame):
        with self.cond:
            self.tool_sent.append(frame)
            self.to_ecu.append(frame)
            self.cond.notify_all()

    def recv(self, timeout):
        end = time.monotonic() + max(0.0, timeout)
        with self.cond:
            while not self.to_tool:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    return None
                self.cond.wait(remaining)
            return self.to_tool.pop(0)

    def close(self):
        pass

    # ECU side
    def ecu_send(self, frame):
        with self.cond:
            self.to_tool.append(frame)
            self.cond.notify_all()

    def ecu_recv(self, timeout):
        end = time.monotonic() + timeout
        with self.cond:
            while not self.to_ecu:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    return None
                self.cond.wait(remaining)
            return self.to_ecu.pop(0)


# ---------------------------------------------------------------------------
# Mock MEB onboard charger
# ---------------------------------------------------------------------------
class MockObc(threading.Thread):
    """Pretends to be the charger: reassembles ISO-TP requests and answers UDS."""

    def __init__(self, bus, reply_fd=False, long_id=False, pending=False, silent=False):
        super().__init__(daemon=True)
        self.bus = bus
        self.reply_fd = reply_fd        # answer with CAN-FD frames
        self.long_id = long_id          # make F187 reply 20 bytes (FD escape SF)
        self.pending = pending          # send 7F xx 78 before the real answer
        self.silent = silent
        self.running = True
        self.session = 0x01
        self.requests = []
        self.cleared = False
        self.fc_seen = []

    def stop(self):
        self.running = False

    def _tx(self, data):
        data = bytes(data)
        if self.reply_fd:
            length = max(8, m.fd_padded_length(len(data)))
            data = data + bytes([0x55]) * (length - len(data))
            self.bus.ecu_send(m.Frame(m.OBC_RX_ID, data, False, True, True))
        else:
            data = data + bytes([0x55]) * (8 - len(data))
            self.bus.ecu_send(m.Frame(m.OBC_RX_ID, data, False, False, False))

    def send_isotp(self, payload):
        payload = bytes(payload)
        n = len(payload)
        if n <= 7:
            self._tx(bytes([n]) + payload)
            return
        if self.reply_fd and n <= 62:
            self._tx(bytes([0x00, n]) + payload)
            return
        # First frame (classic layout, 8-byte frames)
        self._tx(bytes([0x10 | (n >> 8), n & 0xFF]) + payload[:6])
        offset = 6
        # wait for flow control
        while True:
            f = self.bus.ecu_recv(1.0)
            if f is None:
                return
            if f.can_id == m.OBC_TX_ID and f.data and (f.data[0] >> 4) == 3:
                self.fc_seen.append(bytes(f.data[:3]))
                break
        seq = 1
        while offset < n:
            chunk = payload[offset:offset + 7]
            self._tx(bytes([0x20 | seq]) + chunk)
            seq = (seq + 1) & 0x0F
            offset += len(chunk)

    def handle(self, req):
        self.requests.append(bytes(req))
        sid = req[0]
        if self.pending and sid == 0x22:
            self._tx(bytes([0x03, 0x7F, sid, 0x78]))
            time.sleep(0.05)
        if sid == 0x22 and len(req) >= 3:
            did = (req[1] << 8) | req[2]
            if did == 0xF187:
                if self.long_id:
                    return bytes([0x62, 0xF1, 0x87]) + b"1EA915684BG 0013X"
                return bytes([0x62, 0xF1, 0x87]) + b"1EA915684BG"
            if did == 0xF189:
                return bytes([0x62, 0xF1, 0x89]) + b"0013"
            if did == 0xF186:
                return bytes([0x62, 0xF1, 0x86, self.session])
            if did == 0xF190:
                return bytes([0x62, 0xF1, 0x90]) + b"WVWZZZE1ZMP000001"
            if did == 0x103D:
                return bytes([0x62, 0x10, 0x3D, 0x00, 0x64])
            if 0xF1A0 <= did <= 0xF1A2:
                return bytes([0x62, did >> 8, did & 0xFF, 0x01, 0x02])
            if did == 0x0200:
                # 120-byte reply -> multi-frame
                return bytes([0x62, 0x02, 0x00]) + bytes(range(117))
            return bytes([0x7F, 0x22, 0x31])
        if sid == 0x19 and req[1] == 0x02:
            return bytes([0x59, 0x02, 0xFF,
                          0x10, 0x0D, 0x00, 0x09,     # pending + confirmed
                          0xD0, 0x11, 0x00, 0x89])    # testFailed + confirmed + warning
        if sid == 0x14:
            self.cleared = True
            return bytes([0x54])
        if sid == 0x10:
            self.session = req[1]
            return bytes([0x50, req[1], 0x00, 0x32, 0x01, 0xF4])
        if sid == 0x3E:
            if req[1] & 0x80:
                return None
            return bytes([0x7E, req[1] & 0x7F])
        if sid == 0x31:
            return bytes([0x7F, 0x31, 0x33])
        return bytes([0x7F, sid, 0x11])

    def run(self):
        buf = bytearray()
        expected = 0
        while self.running:
            f = self.bus.ecu_recv(0.05)
            if f is None:
                continue
            if f.can_id != m.OBC_TX_ID or not f.data:
                continue
            d = f.data
            pci = d[0] >> 4
            req = None
            if pci == 0:
                if d[0] & 0x0F:
                    req = bytes(d[1:1 + (d[0] & 0x0F)])
                else:
                    req = bytes(d[2:2 + d[1]])
            elif pci == 1:
                expected = ((d[0] & 0x0F) << 8) | d[1]
                buf = bytearray(d[2:])
                self._tx(bytes([0x30, 0x00, 0x00]))
                continue
            elif pci == 2:
                buf += d[1:]
                if len(buf) >= expected:
                    req = bytes(buf[:expected])
                else:
                    continue
            else:
                continue  # flow control from tester, handled in send_isotp
            if req is None or self.silent:
                continue
            resp = self.handle(req)
            if resp is not None:
                self.send_isotp(resp)


def make_tool(bus, extra=None):
    argv = ["-i", "mock"] + (extra or [])
    args = m.build_parser().parse_args(argv)
    args.pad = 0x55
    args.tx = m.OBC_TX_ID
    args.rx = m.OBC_RX_ID
    args.timeout = 0.5
    out = io.StringIO()
    tool = m.ObcTool(bus, args, out=lambda s: print(s, file=out))
    return tool, out


class ObcTests(unittest.TestCase):
    def start(self, **kw):
        bus = MockBus()
        ecu = MockObc(bus, **kw)
        ecu.start()
        self.addCleanup(ecu.stop)
        return bus, ecu

    # ----- CRC ---------------------------------------------------------------
    def test_crc_matches_dcdc_replay_vectors(self):
        # 0x3C0 Klemmen_Status_01 frames recorded in VW-MEB-DCDC-Hacking meb_dcdc_replay.py
        vectors = {
            0x0: "7a 00 02 00", 0x1: "cf 01 02 00", 0x2: "3f 02 02 00", 0x3: "8a 03 02 00",
            0x4: "f0 04 02 00", 0x5: "45 05 02 00", 0x6: "b5 06 02 00", 0x7: "00 07 02 00",
            0x8: "41 08 02 00", 0x9: "f4 09 02 00", 0xA: "04 0a 02 00", 0xB: "b1 0b 02 00",
            0xC: "cb 0c 02 00", 0xD: "7e 0d 02 00", 0xE: "8e 0e 02 00", 0xF: "3b 0f 02 00",
        }
        for ctr, text in vectors.items():
            self.assertEqual(m.build_klemmen_status(ctr).hex(" "), text, "counter %X" % ctr)
        # 0x503 HVK_01 frames from the same replay
        hvk = {0xB: "33 1b 00 00 7f 80 e3 03", 0x0: "bd 10 00 00 7f 80 e3 03",
               0x7: "58 17 00 00 7f 80 e3 03"}
        for ctr, text in hvk.items():
            self.assertEqual(m.build_hvk_01(ctr).hex(" "), text)

    # ----- ISO-TP ------------------------------------------------------------
    def test_classic_single_frame(self):
        bus, ecu = self.start(reply_fd=False)
        tool, out = make_tool(bus, ["--classic"])
        self.assertFalse(tool.iso.fd)
        resp = tool.iso.request(bytes([0x22, 0xF1, 0x89]))
        self.assertEqual(resp, bytes([0x62, 0xF1, 0x89]) + b"0013")
        sent = bus.tool_sent[0]
        self.assertFalse(sent.fd)
        self.assertEqual(len(sent.data), 8)
        self.assertEqual(sent.data[:4], bytes([0x03, 0x22, 0xF1, 0x89]))
        self.assertEqual(sent.data[4:], bytes([0x55] * 4))

    def test_fd_extended_single_frame_20_byte_reply(self):
        bus, ecu = self.start(reply_fd=True, long_id=True)
        tool, out = make_tool(bus)
        self.assertTrue(tool.iso.fd)
        resp = tool.iso.request(bytes([0x22, 0xF1, 0x87]))
        self.assertEqual(len(resp), 20)
        self.assertEqual(resp[3:], b"1EA915684BG 0013X")
        self.assertTrue(tool.iso.last_rx_fd)
        self.assertTrue(bus.tool_sent[0].fd)
        self.assertTrue(bus.tool_sent[0].brs)

    def test_classic_tx_receives_fd_reply(self):
        # Charger answers in CAN-FD while we transmit classic frames
        bus, ecu = self.start(reply_fd=True, long_id=True)
        tool, out = make_tool(bus, ["--classic"])
        resp = tool.iso.request(bytes([0x22, 0xF1, 0x87]))
        self.assertEqual(len(resp), 20)
        self.assertFalse(bus.tool_sent[0].fd)

    def test_fd_tx_receives_classic_reply(self):
        bus, ecu = self.start(reply_fd=False)
        tool, out = make_tool(bus)
        resp = tool.iso.request(bytes([0x22, 0xF1, 0x89]))
        self.assertEqual(resp[3:], b"0013")
        self.assertFalse(tool.iso.last_rx_fd)

    def test_multiframe_120_byte_reply(self):
        bus, ecu = self.start(reply_fd=False)
        tool, out = make_tool(bus, ["--classic"])
        resp = tool.iso.request(bytes([0x22, 0x02, 0x00]))
        self.assertEqual(len(resp), 120)
        self.assertEqual(resp[3:], bytes(range(117)))
        self.assertTrue(ecu.fc_seen, "tool should send flow control")
        self.assertEqual(ecu.fc_seen[0][0], 0x30)

    def test_multiframe_request_from_tester(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus, ["--classic"])
        payload = bytes([0x2E, 0xF1, 0x5A]) + bytes(range(20))
        resp = tool.iso.request(payload)
        self.assertEqual(ecu.requests[-1], payload)
        self.assertEqual(resp, bytes([0x7F, 0x2E, 0x11]))

    def test_fd_escape_single_frame_request(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        payload = bytes([0x2E, 0xF1, 0x5A]) + bytes(range(12))
        tool.iso.request(payload)
        self.assertEqual(ecu.requests[-1], payload)
        self.assertEqual(bus.tool_sent[0].data[:2], bytes([0x00, len(payload)]))

    def test_response_pending(self):
        bus, ecu = self.start(pending=True)
        tool, out = make_tool(bus)
        resp = tool.iso.request(bytes([0x22, 0xF1, 0x89]))
        self.assertEqual(resp, bytes([0x62, 0xF1, 0x89]) + b"0013")

    def test_timeout_when_silent(self):
        bus, ecu = self.start(silent=True)
        tool, out = make_tool(bus)
        with self.assertRaises(m.IsoTpTimeout):
            tool.iso.request(bytes([0x22, 0xF1, 0x87]), timeout=0.2)

    def test_fd_padding_lengths(self):
        self.assertEqual([m.fd_padded_length(n) for n in (0, 8, 9, 13, 20, 21, 33, 49, 64)],
                         [0, 8, 12, 16, 20, 24, 48, 64, 64])

    # ----- decoding ----------------------------------------------------------
    def test_nrc_table(self):
        for code in (0x11, 0x12, 0x13, 0x22, 0x31, 0x33, 0x35, 0x7E, 0x7F):
            self.assertNotEqual(m.nrc_text(code), "unknown NRC")
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["read", "1234"])
        self.assertIn("requestOutOfRange", out.getvalue())

    def test_dtc_decode(self):
        self.assertEqual(m.decode_dtc_name(0x10, 0x0D), "P100D")
        self.assertIn("confirmedDTC", m.dtc_status_text(0x09))
        self.assertIn("warningIndicatorRequested", m.dtc_status_text(0x89))

    # ----- commands ----------------------------------------------------------
    def test_id_command(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["id"])
        text = out.getvalue()
        self.assertIn("1EA915684BG", text)
        self.assertIn("WVWZZZE1ZMP000001", text)
        self.assertIn("0xF189", text)

    def test_dtcs_command(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["dtcs"])
        text = out.getvalue()
        self.assertIn("2 DTC(s)", text)
        self.assertIn("10 0D 00", text)
        self.assertIn("warningIndicatorRequested", text)

    def test_clear_dtcs_safe_by_default(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["clear-dtcs"])
        self.assertFalse(ecu.cleared)
        self.assertIn("--yes", out.getvalue())
        tool.assume_yes = True
        tool.run_command(["clear-dtcs"])
        self.assertTrue(ecu.cleared)
        self.assertIn("DTCs cleared", out.getvalue())

    def test_session_and_keepalive(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["session", "extended"])
        self.assertEqual(ecu.session, 0x03)
        self.assertIn("Session 0x03 active", out.getvalue())
        self.assertIn("P2=50 ms", out.getvalue())
        tool.run_command(["session", "default"])
        self.assertEqual(ecu.session, 0x01)
        tool.run_command(["keepalive", "on"])
        self.assertIsNotNone(tool.keepalive)
        tool.run_command(["keepalive", "off"])
        self.assertIsNone(tool.keepalive)

    def test_scan_dids_json_and_csv(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        with tempfile.TemporaryDirectory() as d:
            jf = os.path.join(d, "dids.json")
            res = tool.cmd_scan_dids(["F180", "F1A5", "--out", jf])
            dids = [r["did"] for r in res]
            self.assertIn("0xF187", dids)
            self.assertIn("0xF189", dids)
            self.assertIn("0xF1A2", dids)
            self.assertIn("0xF190", dids)
            self.assertNotIn("0xF1A3", dids)
            with open(jf) as f:
                self.assertEqual(len(json.load(f)), len(res))
            cf = os.path.join(d, "dids.csv")
            tool.cmd_scan_dids(["0x1000", "0x1040", "--out", cf])
            with open(cf) as f:
                rows = f.read().splitlines()
            self.assertIn("0x103D", "\n".join(rows))

    def test_raw_command(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["raw", "22", "F1", "87"])
        self.assertIn("62 F1 87", out.getvalue())
        tool.run_command(["raw", "3101FF00"])
        self.assertIn("securityAccessDenied", out.getvalue())

    def test_mode_switch(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        self.assertTrue(tool.iso.fd)
        tool.run_command(["mode", "classic"])
        self.assertFalse(tool.iso.fd)
        tool.run_command(["mode", "fd"])
        self.assertTrue(tool.iso.fd)
        bus.fd_capable = False
        tool.iso.fd = False
        tool.run_command(["mode", "fd"])
        self.assertFalse(tool.iso.fd)
        self.assertIn("classic-only", out.getvalue())

    def test_target_switch(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus)
        tool.run_command(["target", "17FC00B9", "17FE00B9"])
        self.assertTrue(tool.iso.extended)
        self.assertEqual(tool.iso.tx_id, 0x17FC00B9)
        tool.run_command(["target", "744", "7AE", "std"])
        self.assertFalse(tool.iso.extended)

    def test_wake_sends_3c0(self):
        bus, ecu = self.start(silent=True)
        tool, out = make_tool(bus)
        tool.run_command(["wake", "on"])
        time.sleep(0.35)
        tool.run_command(["wake", "off"])
        frames = [f for f in bus.tool_sent if f.can_id == 0x3C0]
        self.assertGreaterEqual(len(frames), 2)
        for f in frames:
            self.assertEqual(len(f.data), 4)
            self.assertEqual(f.data[2], 0x02)
            self.assertEqual(f.data[0], m.vw_crc(f.data, 0xC3))
            self.assertFalse(f.fd)
        counters = [f.data[1] & 0x0F for f in frames]
        self.assertEqual(counters[1], (counters[0] + 1) & 0x0F)

    def test_scan_finds_charger(self):
        bus, ecu = self.start()
        # some passive broadcast traffic
        bus.ecu_send(m.Frame(0x3C0, bytes.fromhex("b10b0200")))
        bus.ecu_send(m.Frame(0x503, bytes.fromhex("331b00007f80e303"), fd=True, brs=True))
        tool, out = make_tool(bus)
        answers = tool.cmd_scan(["0.05"])
        text = out.getvalue()
        self.assertIn("Passive traffic", text)
        self.assertIn("3C0", text)
        self.assertIn("FD+BRS", text)
        self.assertTrue(any(a[0] == 0x744 for a in answers), text)
        self.assertIn("The onboard charger answered on 0x744 -> 0x7AE.", text)

    def test_sniff(self):
        bus, ecu = self.start(silent=True)
        bus.ecu_send(m.Frame(0x17FC00B9, b"\x03\x22\xf1\x87", extended=True, fd=True, brs=True))
        tool, out = make_tool(bus)
        tool.run_command(["sniff", "0.3"])
        text = out.getvalue()
        self.assertIn("17FC00B9", text)
        self.assertIn("29-bit", text)

    def test_cli_one_shot(self):
        bus, ecu = self.start()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.main(["-i", "mock", "id"], transport=bus)
        self.assertEqual(rc, 0)
        self.assertIn("1EA915684BG", buf.getvalue())

    def test_socketcan_decode(self):
        import struct
        classic = struct.pack("=IB3x8s", 0x7AE, 8, bytes.fromhex("0762f18731323334"))
        f = m.SocketCanTransport._decode(classic)
        self.assertFalse(f.fd)
        self.assertEqual(f.can_id, 0x7AE)
        fd = struct.pack("=IBBBB64s", 0x7AE, 20, m.CANFD_BRS, 0, 0,
                         bytes([0x00, 0x12]) + bytes(18))
        f = m.SocketCanTransport._decode(fd)
        self.assertTrue(f.fd)
        self.assertTrue(f.brs)
        self.assertEqual(len(f.data), 20)
        ext = struct.pack("=IBBBB64s", 0x17FE00B9 | m.CAN_EFF_FLAG, 8, 0, 0, 0, bytes(8))
        f = m.SocketCanTransport._decode(ext)
        self.assertTrue(f.extended)
        self.assertEqual(f.can_id, 0x17FE00B9)


# ---------------------------------------------------------------------------
# Mock charger with memory, for the firmware dump tests
# ---------------------------------------------------------------------------
class MockDumpObc(MockObc):
    """Adds 0x23, 0x27 and 0x35/0x36/0x37 behaviour on top of the basic mock."""

    def __init__(self, bus, mem_base=0x00010000, mem_size=0x300, rmba_nrc=None,
                 upload_nrc=None, need_security=False, key=b"\x12\x34\x56\x78",
                 alfids=(0x44, 0x24, 0x14), max_block=0x42, rmba_pending=False, **kw):
        super().__init__(bus, **kw)
        self.mem_base = mem_base
        # recognisable pattern: byte = (offset * 7 + 3) & 0xFF
        self.memory = bytes(((i * 7 + 3) & 0xFF) for i in range(mem_size))
        self.rmba_nrc = rmba_nrc
        self.upload_nrc = upload_nrc
        self.need_security = need_security
        self.key = key
        self.alfids = set(alfids)
        self.max_block = max_block
        self.rmba_pending = rmba_pending
        self.unlocked = False
        self.upload = None          # (next_addr, end_addr)
        self.sessions_seen = []

    def _mem(self, addr, size):
        start = addr - self.mem_base
        if start < 0 or start + size > len(self.memory):
            return None
        return self.memory[start:start + size]

    @staticmethod
    def _split(req, pos, alfid):
        addr_len = alfid & 0x0F
        size_len = (alfid >> 4) & 0x0F
        addr = int.from_bytes(req[pos:pos + addr_len], "big")
        size = int.from_bytes(req[pos + addr_len:pos + addr_len + size_len], "big")
        return addr, size

    def handle(self, req):
        sid = req[0]
        if sid == 0x10:
            self.sessions_seen.append(req[1])
            return super().handle(req)
        if sid == 0x27:
            self.requests.append(bytes(req))
            if req[1] % 2 == 1:
                return bytes([0x67, req[1], 0xDE, 0xAD, 0xBE, 0xEF])
            if bytes(req[2:]) == self.key:
                self.unlocked = True
                return bytes([0x67, req[1]])
            return bytes([0x7F, 0x27, 0x35])
        if sid == 0x23:
            self.requests.append(bytes(req))
            if self.rmba_pending:
                self._tx(bytes([0x03, 0x7F, 0x23, 0x78]))
                time.sleep(0.02)
            if self.rmba_nrc is not None:
                return bytes([0x7F, 0x23, self.rmba_nrc])
            if self.need_security and not self.unlocked:
                return bytes([0x7F, 0x23, 0x33])
            alfid = req[1]
            if alfid not in self.alfids:
                return bytes([0x7F, 0x23, 0x13])
            addr, size = self._split(req, 2, alfid)
            data = self._mem(addr, size)
            if data is None:
                return bytes([0x7F, 0x23, 0x31])
            return bytes([0x63]) + data
        if sid == 0x35:
            self.requests.append(bytes(req))
            if self.upload_nrc is not None:
                return bytes([0x7F, 0x35, self.upload_nrc])
            if self.need_security and not self.unlocked:
                return bytes([0x7F, 0x35, 0x33])
            alfid = req[2]
            addr, size = self._split(req, 3, alfid)
            if self._mem(addr, size) is None:
                return bytes([0x7F, 0x35, 0x31])
            self.upload = [addr, addr + size, 1]
            return bytes([0x75, 0x20]) + self.max_block.to_bytes(2, "big")
        if sid == 0x36:
            self.requests.append(bytes(req))
            if self.upload is None:
                return bytes([0x7F, 0x36, 0x24])
            pos, end, expected = self.upload
            if req[1] != expected:
                return bytes([0x7F, 0x36, 0x73])
            n = min(self.max_block - 2, end - pos)
            data = self._mem(pos, n)
            self.upload = [pos + n, end, (expected + 1) & 0xFF]
            return bytes([0x76, req[1]]) + data
        if sid == 0x37:
            self.requests.append(bytes(req))
            self.upload = None
            return bytes([0x77])
        return super().handle(req)


class DumpTests(unittest.TestCase):
    def start(self, **kw):
        bus = MockBus()
        ecu = MockDumpObc(bus, **kw)
        ecu.start()
        self.addCleanup(ecu.stop)
        return bus, ecu

    def run_tool(self, bus, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.main(["-i", "mock", "--classic"] + argv, transport=bus)
        return rc, buf.getvalue()

    def test_helpers(self):
        self.assertEqual(m.alfid_sizes(0x44), (4, 4))
        self.assertEqual(m.alfid_sizes(0x24), (4, 2))
        self.assertEqual(m.alfid_sizes(0x14), (4, 1))
        self.assertEqual(m.build_rmba(0x44, 0x10000, 0x100),
                         bytes.fromhex("23440001000000000100"))
        self.assertEqual(m.build_rmba(0x14, 0x10000, 0x10), bytes.fromhex("23140001000010"))
        self.assertEqual(m.build_request_upload(0x44, 0x10000, 0x300),
                         bytes.fromhex("3500440001000000000300"))
        self.assertEqual(m.parse_max_block_length(bytes.fromhex("75200042")), 0x42)

    def test_dump_rmba_loop_and_metadata(self):
        bus, ecu = self.start()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["--dump", "--addr", "0x10000", "--length", "0x300",
                                           "--block", "0x80", "--out", out])
            self.assertEqual(rc, 0)
            with open(out, "rb") as f:
                data = f.read()
            self.assertEqual(data, ecu.memory)
            with open(os.path.join(d, "fw.json")) as f:
                meta = json.load(f)
            self.assertEqual(meta["address"], "0x00010000")
            self.assertEqual(meta["length"], 0x300)
            self.assertEqual(meta["part_number_f187"], "1EA915684BG")
            self.assertEqual(meta["method_succeeded"], "rmba")
            self.assertTrue(meta["complete"])
            self.assertEqual(meta["alfid"], "0x44")
            self.assertIn("timestamp", meta)
            self.assertIn("100.0%", text)
        # extended session entered automatically before reading memory
        self.assertIn(0x03, ecu.sessions_seen)
        reads = [r for r in ecu.requests if r[0] == 0x23]
        self.assertEqual(len(reads), 7)   # 1 format check + 6 blocks

    def test_dump_command_positional(self):
        bus, ecu = self.start()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "pos.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "40", "--out", out])
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory[:0x40])

    def test_dump_auto_alfid_falls_back(self):
        bus, ecu = self.start(alfids=(0x14,))
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            self.run_tool(bus, ["dump", "10000", "30", "--block", "20", "--out", out])
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory[:0x30])
            with open(os.path.join(d, "fw.json")) as f:
                meta = json.load(f)
            self.assertEqual(meta["alfid"], "0x14")

    def test_dump_security_denied_reported(self):
        bus, ecu = self.start(need_security=True)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "100", "--out", out])
            self.assertEqual(rc, 0)
            self.assertIn("securityAccessDenied", text)
            self.assertIn("DE AD BE EF", text)   # seed is shown
            with open(os.path.join(d, "fw.json")) as f:
                meta = json.load(f)
            self.assertFalse(meta["complete"])
            self.assertEqual(meta["bytes_read"], 0)
            self.assertIsNone(meta["method_succeeded"])

    def test_dump_with_supplied_key(self):
        bus, ecu = self.start(need_security=True)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "100", "--out", out,
                                           "--security-level", "0x11",
                                           "--security-key", "12345678"])
            self.assertTrue(ecu.unlocked)
            self.assertIn(bytes.fromhex("2711"), ecu.requests)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory[:0x100])

    def test_dump_wrong_key_reports_nrc(self):
        bus, ecu = self.start(need_security=True)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "40", "--out", out,
                                           "--security-key", "00000000"])
            self.assertIn("invalidKey", text)
            self.assertIn("securityAccessDenied", text)

    def test_dump_stops_cleanly_at_range_end(self):
        # Ask for more than the mock memory holds: reads stop with NRC 0x31, partial saved
        bus, ecu = self.start()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "400", "--block", "100", "--out", out])
            self.assertIn("requestOutOfRange", text)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory)
            with open(os.path.join(d, "fw.json")) as f:
                meta = json.load(f)
            self.assertFalse(meta["complete"])
            self.assertEqual(meta["bytes_read"], 0x300)

    def test_dump_conditions_not_correct(self):
        bus, ecu = self.start(rmba_nrc=0x22)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "40", "--out", out])
            self.assertIn("conditionsNotCorrect", text)

    def test_dump_service_not_supported_in_session(self):
        bus, ecu = self.start(rmba_nrc=0x7F)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "40", "--out", out])
            self.assertIn("serviceNotSupportedInActiveSession", text)

    def test_dump_response_pending(self):
        bus, ecu = self.start(rmba_pending=True)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            self.run_tool(bus, ["dump", "10000", "200", "--block", "100", "--out", out])
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory[:0x200])

    def test_dump_resume(self):
        bus, ecu = self.start()
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "fw.bin")
            # first dump stops early because range ends at 0x300
            self.run_tool(bus, ["dump", "10000", "400", "--block", "100", "--out", out])
            # pretend the missing part is now readable by shrinking the request? instead
            # resume the same request: it should keep the 0x300 bytes and stop again
            rc, text = self.run_tool(bus, ["dump", "10000", "400", "--block", "100", "--out", out])
            self.assertIn("Resuming: 768 byte(s)", text)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory)

    def test_upload_loop(self):
        bus, ecu = self.start(max_block=0x42)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "up.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "300", "--method", "upload", "--out", out])
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory)
            self.assertIn("max block length 66", text)
            self.assertIn("RequestTransferExit OK", text)
            blocks = [r for r in ecu.requests if r[0] == 0x36]
            self.assertEqual(len(blocks), 12)          # 0x300 / 64
            self.assertEqual([b[1] for b in blocks][:3], [1, 2, 3])
            self.assertIn(bytes([0x37]), ecu.requests)
            with open(os.path.join(d, "up.json")) as f:
                meta = json.load(f)
            self.assertEqual(meta["method_succeeded"], "upload")
            self.assertTrue(meta["complete"])
            self.assertEqual(meta["max_block_length"], 0x42)

    def test_upload_counter_wraps(self):
        bus, ecu = self.start(max_block=0x06, mem_size=0x500)   # 4 data bytes per block
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "up.bin")
            self.run_tool(bus, ["dump", "10000", "420", "--method", "upload", "--out", out])
            # 0x420 = 1056 bytes -> 264 blocks, so the counter wraps past 0xFF to 0x00
            with open(out, "rb") as f:
                data = f.read()
            self.assertEqual(data, ecu.memory[:0x420])
            counters = [r[1] for r in ecu.requests if r[0] == 0x36]
            self.assertEqual(len(counters), 264)
            self.assertEqual(counters[254:257], [0xFF, 0x00, 0x01])

    def test_upload_refused_nrc(self):
        bus, ecu = self.start(upload_nrc=0x70)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "up.bin")
            rc, text = self.run_tool(bus, ["dump", "10000", "100", "--method", "upload", "--out", out])
            self.assertIn("uploadDownloadNotAccepted", text)
            with open(os.path.join(d, "up.json")) as f:
                self.assertFalse(json.load(f)["complete"])

    def test_auto_method_falls_back_to_upload(self):
        bus, ecu = self.start(rmba_nrc=0x11)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "auto.bin")
            self.run_tool(bus, ["dump", "10000", "100", "--method", "auto", "--out", out])
            with open(out, "rb") as f:
                self.assertEqual(f.read(), ecu.memory[:0x100])
            with open(os.path.join(d, "auto.json")) as f:
                self.assertEqual(json.load(f)["method_succeeded"], "upload")

    def test_mem_probe_user_addresses(self):
        bus, ecu = self.start()
        rc, text = self.run_tool(bus, ["mem-probe", "10000", "10010", "20000"])
        self.assertIn("0x00010000", text)
        self.assertIn("DATA", text)
        self.assertIn("0x00020000", text)
        self.assertIn("requestOutOfRange", text)
        self.assertIn(0x03, ecu.sessions_seen)

    def test_mem_probe_builtin_list_security(self):
        bus, ecu = self.start(need_security=True)
        rc, text = self.run_tool(bus, ["mem-probe"])
        self.assertIn("generic candidate", text)
        self.assertIn("securityAccessDenied", text)

    def test_repl_dump(self):
        bus, ecu = self.start()
        tool, out = make_tool(bus, ["--classic"])
        with tempfile.TemporaryDirectory() as d:
            outp = os.path.join(d, "r.bin")
            tool.run_command(["dump", "10000", "20", "--out", outp], interactive=True)
            with open(outp, "rb") as f:
                self.assertEqual(f.read(), ecu.memory[:0x20])
        tool.run_command(["mem-probe", "10000"], interactive=True)
        self.assertIn("DATA", out.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
