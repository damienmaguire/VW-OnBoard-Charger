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


if __name__ == "__main__":
    unittest.main(verbosity=2)
