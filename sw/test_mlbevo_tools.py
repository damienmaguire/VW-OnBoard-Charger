#!/usr/bin/env python3
"""
test_mlbevo_tools.py - automated checks for the MLBevo OBC bench tools.

Run:
    python3 test_mlbevo_tools.py

If cantools is installed the frame encoders and decoders are cross-checked
against dbc/vw_mlbevo_5qe915684a_11kw_obc1.dbc. Explicit bit-level checks run
either way. No CAN hardware is needed: everything uses the mock bus.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import mlbevo_profiles as profiles
import mlbevo_can as mc
import mlbevo_coding_tool as coding
import mlbevo_bench_tool as bench

try:
    import cantools
    CT = cantools.database.load_file(profiles.OBC1.dbc_path, strict=True)
except ImportError:
    CT = None

P = profiles.OBC1
DB = profiles.load_dbc(P.dbc_path)
DONOR = bytes.fromhex("7A59AC6742080E000000")


def ct_msg(can_id):
    for m in CT.messages:
        if (m.frame_id & 0x1FFFFFFF) == can_id:
            return m
    raise KeyError(hex(can_id))


def bits(data, start, length):
    whole = int.from_bytes(data.ljust(8, b"\x00"), "little")
    return (whole >> start) & ((1 << length) - 1)


# ---------------------------------------------------------------------------
# CRC / E2E
# ---------------------------------------------------------------------------

class TestE2E(unittest.TestCase):
    def test_self_test_vectors(self):
        z = bytes(7)
        self.assertEqual(mc.crc8_h2f(z, P.e2e_data_ids[0x503], 0), 0x93)
        self.assertEqual(mc.crc8_h2f(z, P.e2e_data_ids[0x578], 0), 0x90)
        self.assertEqual(mc.crc8_h2f(z, P.e2e_data_ids[0x191], 0), 0xA6)

    def test_protect_sets_counter_and_crc(self):
        for cid in (0x503, 0x578, 0x040, 0x191):
            for bz in range(16):
                d = mc.e2e_protect(bytes([0xAA] * 8), P.e2e_data_ids[cid], bz)
                self.assertEqual(d[1] & 0x0F, bz)
                self.assertEqual(d[1] & 0xF0, 0xA0)
                self.assertTrue(mc.e2e_check(d, P.e2e_data_ids[cid]))
                bad = bytearray(d)
                bad[5] ^= 0x01
                self.assertFalse(mc.e2e_check(bytes(bad), P.e2e_data_ids[cid]))


# ---------------------------------------------------------------------------
# TX encoders
# ---------------------------------------------------------------------------

class TestTxFrames(unittest.TestCase):
    def setUp(self):
        self.fb = bench.FrameBuilder(P)

    def check_ct(self, frame, expected):
        if CT is None:
            return
        dec = ct_msg(frame.can_id).decode(frame.data, decode_choices=False, scaling=True)
        for k, v in expected.items():
            self.assertAlmostEqual(float(dec[k]), float(v), places=3, msg=k)

    def test_kl15_dlc4_example(self):
        f = self.fb.kl15(True)
        self.assertEqual(f.can_id, 0x3C0)
        self.assertEqual(f.data, bytes.fromhex("00000700"))
        self.assertEqual(len(f.data), 4)
        f2 = self.fb.kl15(True)
        self.assertEqual(f2.data[1] & 0x0F, 1)
        off = self.fb.kl15(False)
        self.assertEqual(bits(off.data, 17, 1), 0)

    def test_hvk_enable_ac_dc_disable(self):
        ac = self.fb.hvk(True, dc=False)
        self.assertEqual(bits(ac.data, 36, 3), 1)
        self.assertEqual(bits(ac.data, 24, 3), 4)
        self.assertTrue(mc.e2e_check(ac.data, P.e2e_data_ids[0x503]))
        self.check_ct(ac, {"HVK_HVLM_Sollmodus": 1, "HVK_BMS_Sollmodus": 4})
        dc = self.fb.hvk(True, dc=True)
        self.assertEqual(bits(dc.data, 24, 3), 6)
        self.assertEqual(dc.data[1] & 0x0F, 1)
        off = self.fb.hvk(False)
        self.assertEqual(bits(off.data, 36, 3), 0)
        self.assertEqual(bits(off.data, 24, 3), 0)
        self.assertTrue(mc.e2e_check(off.data, P.e2e_data_ids[0x503]))

    def test_bms01_voltage(self):
        f = self.fb.bms01(400.0, 0.0, soc_pct=55.0)
        self.assertEqual(bits(f.data, 24, 12), 1600)       # 400 / 0.25
        self.assertEqual(bits(f.data, 12, 12), 2047)       # 0 A with offset -2047
        self.assertEqual(bits(f.data, 47, 11), 1100)       # 55 / 0.05
        self.assertTrue(mc.e2e_check(f.data, P.e2e_data_ids[0x191]))
        self.check_ct(f, {"BMS_IstSpannung": 400.0, "BMS_IstStrom_02": 0.0, "BMS_SOC_HiRes": 55.0})

    def test_bms02_current(self):
        f = self.fb.bms02(16, min_discharge_voltage_v=300)
        self.assertEqual(bits(f.data, 23, 11), 16)
        self.assertEqual(bits(f.data, 34, 10), 300)
        self.check_ct(f, {"BMS_MaxDyn_LadeStrom_02": 16, "BMS_Min_EntladeSpannung": 300})

    def test_airbag(self):
        f = self.fb.airbag()
        self.assertEqual(f.data[2:], bytes(6))
        self.assertTrue(mc.e2e_check(f.data, P.e2e_data_ids[0x040]))

    def test_bms_dc01(self):
        f = self.fb.bms_dc01(395, 20, status=1)
        self.assertEqual(bits(f.data, 14, 10), 395)
        self.assertEqual(bits(f.data, 24, 9), 20)
        self.assertEqual(bits(f.data, 12, 2), 1)
        self.assertTrue(mc.e2e_check(f.data, P.e2e_data_ids[0x578]))
        self.check_ct(f, {"BMS_DCLS_Spannung": 395, "BMS_DCLS_MaxLadeStrom": 20, "BMS_Status_DCLS": 1})

    def test_bms07(self):
        f = self.fb.bms07(True, energy_wh=5000, max_energy_wh=80000, riso_kohm=1000)
        self.assertEqual(bits(f.data, 23, 1), 1)
        self.assertEqual(bits(f.data, 12, 11), 100)
        self.assertEqual(bits(f.data, 32, 11), 1600)
        self.assertEqual(bits(f.data, 46, 12), 200)
        self.check_ct(f, {"BMS_Energieinhalt": 5000, "BMS_MaxEnergieinhalt": 80000, "BMS_RIso_Ext": 1000})

    def test_bms04(self):
        f = self.fb.bms04(True)
        self.assertEqual(bits(f.data, 17, 3), 6)
        self.check_ct(f, {"BMS_IstModus": 6})

    def test_all_tx_roundtrip_against_cantools(self):
        if CT is None:
            self.skipTest("cantools not installed")
        fb = self.fb
        frames = [fb.kl15(), fb.hvk(True), fb.bms01(380, -5), fb.bms02(10), fb.airbag(),
                  fb.bms_dc01(380, 10), fb.bms07(False), fb.bms04(False)]
        for f in frames:
            m = ct_msg(f.can_id)
            self.assertEqual(len(f.data), m.length)
            dec = m.decode(f.data, decode_choices=False)
            ours = profiles.decode_message(DB.message(f.can_id), f.data)
            for name, val in dec.items():
                self.assertAlmostEqual(float(val), float(ours[name]["value"]), places=4, msg=f"{f.id_text()} {name}")
            re_enc = m.encode(dec, scaling=True, strict=False)
            self.assertEqual(bytes(re_enc), f.data, f.id_text())


# ---------------------------------------------------------------------------
# RX decoders
# ---------------------------------------------------------------------------

class TestRxDecoders(unittest.TestCase):
    RX_IDS = [0x564, 0x53C, 0x565, 0x67E, 0x488, 0x12DD5493, 0x12DD5491, 0x12DD5492,
              0x12DD5472, 0x1A55549D, 0x1A555515, 0x1A55554D, 0x1A55554F]

    def payloads(self):
        import random
        rnd = random.Random(1234)
        for _ in range(25):
            yield bytes(rnd.randrange(256) for _ in range(8))

    def test_decode_matches_cantools(self):
        if CT is None:
            self.skipTest("cantools not installed")
        for cid in self.RX_IDS:
            for data in self.payloads():
                ref = ct_msg(cid).decode(data, decode_choices=False)
                ours = profiles.decode_message(DB.message(cid), data)
                for name, val in ref.items():
                    self.assertAlmostEqual(float(val), float(ours[name]["value"]), places=4,
                                           msg=f"0x{cid:X} {name} {data.hex()}")

    def test_564_bit_level(self):
        # Build 0x564 by hand: mode=1 (AC), AC=230 V, HV=400 V, current raw 510 (0 A),
        # Spgfreiheit=2, temp raw 65 (25 degC), loss raw 10 (200 W)
        whole = 0
        whole |= 1 << 12
        whole |= 230 << 15
        whole |= 400 << 24
        whole |= 510 << 34
        whole |= 2 << 44
        whole |= 65 << 48
        whole |= 10 << 56
        data = whole.to_bytes(8, "little")
        d = profiles.decode_message(DB.message(0x564), data)
        self.assertEqual(d["LAD_IstModus"]["raw"], 1)
        self.assertEqual(d["LAD_IstModus"]["text"], "AC_Netzladung")
        self.assertEqual(d["LAD_AC_Istspannung"]["value"], 230)
        self.assertEqual(d["LAD_IstSpannung_HV"]["value"], 400)
        self.assertAlmostEqual(d["LAD_IstStrom_HV"]["value"], 0.0)
        self.assertEqual(d["LAD_Status_Spgfreiheit"]["raw"], 2)
        self.assertEqual(d["LAD_Temperatur"]["value"], 25)
        self.assertEqual(d["LAD_Verlustleistung"]["value"], 200)

    def test_565_plug_lock_bit34(self):
        data = (1 << 34).to_bytes(8, "little")
        d = profiles.decode_message(DB.message(0x565), data)
        self.assertEqual(d["HVLM_Stecker_Verriegeln"]["raw"], 1)
        self.assertEqual(d["HVLM_Stecker_Verriegeln"]["text"], "Stecker_verriegeln")

    def test_5ca_is_bms07(self):
        m = DB.message(0x5CA)
        self.assertEqual(m.name, "BMS_07")
        self.assertIn("BMS_RIso_Ext", m.signals)

    def test_telemetry_crc_flag(self):
        t = bench.Telemetry(P)
        good = mc.e2e_protect(bytes(8), P.e2e_data_ids[0x564], 3)
        dec = t.feed(mc.CanFrame(0x564, good))
        self.assertTrue(dec["_crc_ok"])
        bad = bytearray(good)
        bad[4] ^= 0xFF
        dec = t.feed(mc.CanFrame(0x564, bytes(bad)))
        self.assertFalse(dec["_crc_ok"])


# ---------------------------------------------------------------------------
# ISO-TP / UDS
# ---------------------------------------------------------------------------

def make_uds(ecu):
    bus = mc.MockBus(peer=ecu)
    return bus, mc.UdsClient(mc.IsoTp(bus, 0x744, 0x7AE), timeout=0.5)


class TestTransport(unittest.TestCase):
    def test_multiframe_read(self):
        ecu = mc.MockObcUds(dids={0xF17C: bytes(range(23))})
        _, uds = make_uds(ecu)
        self.assertEqual(uds.read_did(0xF17C), bytes(range(23)))

    def test_multiframe_write(self):
        ecu = mc.MockObcUds(dids={0x0600: bytes(10)}, writable={0x0600}, write_needs_security=False)
        _, uds = make_uds(ecu)
        uds.session(3)
        uds.write_did(0x0600, DONOR)
        self.assertEqual(ecu.dids[0x0600], DONOR)

    def test_response_pending(self):
        ecu = mc.MockObcUds(dids={0xF187: b"5QE915684A "}, pending_reads=3)
        _, uds = make_uds(ecu)
        self.assertEqual(uds.read_did(0xF187), b"5QE915684A ")

    def test_nrc_text(self):
        ecu = mc.MockObcUds(dids={})
        _, uds = make_uds(ecu)
        with self.assertRaises(mc.UdsError) as cm:
            uds.read_did(0x1234)
        self.assertEqual(cm.exception.nrc, 0x31)
        self.assertIn("out of range", str(cm.exception))
        self.assertIn("security access denied", mc.nrc_text(0x33))


# ---------------------------------------------------------------------------
# Coding tool
# ---------------------------------------------------------------------------

class TestCodingTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        self.bus, self.ecu = coding.mock_charger(P)
        self.ecu.write_needs_security = False   # pretend unlocked, to test write paths
        self.out = []

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def run_tool(self, *argv, answers=None):
        self.out = []
        answers = list(answers or [])
        def inp(prompt):
            return answers.pop(0) if answers else ""
        rc = coding.main(list(argv), bus=self.bus, out=self.out.append, input_fn=inp)
        return rc, "\n".join(self.out)

    def writes(self):
        return [f for f in self.bus.sent if f.data[1] == 0x2E or (f.data[0] >> 4 == 1)]

    def test_info(self):
        rc, txt = self.run_tool("info")
        self.assertEqual(rc, 0)
        self.assertIn("5QE915684A", txt)
        self.assertIn("Part number matches", txt)

    def test_read_coding_decodes_donor(self):
        rc, txt = self.run_tool("read-coding")
        self.assertEqual(rc, 0)
        self.assertIn("7A59AC6742080E000000", txt)
        self.assertIn("Maximum Charging Current (AC): 5 = 63 A", txt)
        self.assertIn("Country Encoding: 1 = North America", txt)
        self.assertIn("LIN bus flap actuator", txt)
        self.assertIn("DC China Port: 0", txt)
        self.assertIn("NOT the OBC1/OBC2 selector", txt)

    def test_backup(self):
        rc, txt = self.run_tool("backup", "b.json")
        self.assertEqual(rc, 0)
        doc = json.load(open("b.json"))
        self.assertEqual(doc["coding_0600"], "7A59AC6742080E000000")
        self.assertEqual(len(doc["adaptations"]), len(P.adaptations))
        self.assertEqual(len(doc["adaptations"]["0x484C"]), 60)

    def test_ev_preset_dry_run_writes_nothing(self):
        rc, txt = self.run_tool("ev-preset", "--ac-current", "16", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("7A596C6742080E000000", txt)
        self.assertIn("Dry run", txt)
        self.assertEqual(self.ecu.writes, [])

    def test_ev_preset_needs_confirmation(self):
        rc, txt = self.run_tool("ev-preset", "--ac-current", "16", answers=["no"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.ecu.writes, [])
        self.assertEqual(self.ecu.dids[0x0600], DONOR)

    def test_ev_preset_write_with_yes_and_backup(self):
        rc, txt = self.run_tool("ev-preset", "--ac-current", "16", "--no-lin-flap",
                                "--no-cover-lock-a", "--no-cover-lock-b", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0600], bytes.fromhex("7A596C6442080A000000"))
        self.assertTrue(any(n.startswith("mlbevo_obc1_before_ev_preset") for n in os.listdir(".")))
        # extended session was entered before the write
        self.assertIn(bytes([0x10, 0x03]), self.ecu.requests)

    def test_write_blocked_by_security_access(self):
        self.ecu.write_needs_security = True
        rc, txt = self.run_tool("set-coding", "7A596C6742080E000000", "--yes")
        self.assertEqual(rc, 2)
        self.assertIn("0x27", txt)
        self.assertEqual(self.ecu.dids[0x0600], DONOR)
        self.assertFalse(any(r[0] == 0x27 for r in self.ecu.requests))

    def test_set_bit(self):
        rc, txt = self.run_tool("set-bit", "6", "2", "0", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0600][6], 0x0E & ~0x04)
        rc, txt = self.run_tool("set-bit", "2", "9", "0", "--yes")
        self.assertEqual(rc, 1)

    def test_set_coding_length_check(self):
        rc, txt = self.run_tool("set-coding", "7A59", "--yes")
        self.assertEqual(rc, 1)
        self.assertEqual(self.ecu.writes, [])

    def test_read_adapt(self):
        rc, txt = self.run_tool("read-adapt")
        self.assertEqual(rc, 0)
        self.assertIn("0x0410", txt)
        self.assertIn("0x496D", txt)

    def test_write_adapt(self):
        rc, txt = self.run_tool("write-adapt", "0410", "01", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0410], b"\x01")
        rc, txt = self.run_tool("write-adapt", "0410", "0102", "--yes")
        self.assertEqual(rc, 1)
        rc, txt = self.run_tool("write-adapt", "F190", "01", "--yes")
        self.assertEqual(rc, 1)

    def test_restore(self):
        self.ecu.dids[0x0410] = b"\x05"
        self.run_tool("backup", "orig.json")
        self.ecu.dids[0x0600] = bytes(10)
        self.ecu.dids[0x0410] = b"\x00"
        rc, txt = self.run_tool("restore", "orig.json", "--dry-run")
        self.assertEqual(self.ecu.dids[0x0600], bytes(10))
        rc, txt = self.run_tool("restore", "orig.json", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0600], DONOR)
        self.assertEqual(self.ecu.dids[0x0410], b"\x05")

    def test_dtcs_and_clear(self):
        rc, txt = self.run_tool("dtcs")
        self.assertIn("0A1B2C", txt)
        rc, txt = self.run_tool("clear-dtcs", answers=["no"])
        self.assertEqual(rc, 1)
        self.assertEqual(len(self.ecu.dtcs), 2)
        rc, txt = self.run_tool("clear-dtcs", "--yes")
        self.assertEqual(rc, 0)
        self.assertEqual(self.ecu.dtcs, [])

    def test_raw_27_asks_confirmation(self):
        rc, txt = self.run_tool("raw", "27", "01", answers=["no"])
        self.assertEqual(rc, 1)
        self.assertFalse(any(r[0] == 0x27 for r in self.ecu.requests))

    def test_reads_never_write(self):
        for cmd in (["info"], ["read-coding"], ["read-adapt"], ["dtcs"]):
            self.run_tool(*cmd)
        self.assertEqual(self.ecu.writes, [])
        self.assertFalse(any(r[0] in (0x2E, 0x14) for r in self.ecu.requests))


# ---------------------------------------------------------------------------
# Bench tool
# ---------------------------------------------------------------------------

class FakeCharger:
    """Puts OBC telemetry frames on the mock bus when the controller sends KL15."""
    def __init__(self):
        self.n = 0

    def on_frame(self, bus, frame):
        if frame.can_id == 0x3C0 and self.n % 5 == 0:
            whole = (1 << 12) | (230 << 15) | (400 << 24) | (560 << 34) | (2 << 44) | (65 << 48)
            data = mc.e2e_protect(whole.to_bytes(8, "little"), P.e2e_data_ids[0x564], self.n & 0x0F)
            bus.rx.append(mc.CanFrame(0x564, data))
            bus.rx.append(mc.CanFrame(0x565, (1 << 34).to_bytes(8, "little")))
            bus.rx.append(mc.CanFrame(0x123, bytes(8)))
        self.n += 1


def decode_tx(frames, cid):
    return [profiles.decode_message(DB.message(cid), f.data) for f in frames if f.can_id == cid]


class TestBenchTool(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def run_bench(self, *argv, peer=None):
        bus = mc.MockBus(peer=peer)
        out = []
        rc = bench.main(list(argv), bus=bus, out=out.append)
        return rc, bus, "\n".join(out)

    def test_monitor_transmits_nothing(self):
        bus = mc.MockBus()
        whole = (1 << 12) | (230 << 15) | (400 << 24) | (510 << 34)
        bus.inject(0x564, mc.e2e_protect(whole.to_bytes(8, "little"), P.e2e_data_ids[0x564], 0))
        bus.inject(0x565, (3 << 34).to_bytes(8, "little"))
        out = []
        rc = bench.main(["monitor", "--duration", "0.3"], bus=bus, out=out.append)
        txt = "\n".join(out)
        self.assertEqual(rc, 0)
        self.assertEqual(bus.sent, [])
        self.assertIn("AC_Netzladung", txt)
        self.assertIn("230", txt)

    def test_ac_bench_startup_ramp_and_stop(self):
        rc, bus, txt = self.run_bench("ac-bench", "--dry-run", "--duration", "4.0",
                                      "--voltage", "400", "--current", "16", peer=FakeCharger())
        self.assertEqual(rc, 0)
        ids = {f.can_id for f in bus.sent}
        self.assertTrue({0x3C0, 0x503, 0x191, 0x1A1} <= ids)
        self.assertNotIn(0x578, ids)
        kl = [f for f in bus.sent if f.can_id == 0x3C0]
        self.assertEqual(kl[0].data, bytes.fromhex("00000700"))
        # alive counters increment mod 16
        bzs = [f.data[1] & 0x0F for f in kl[:20]]
        self.assertEqual(bzs, [i % 16 for i in range(20)])
        # every 0x503 and 0x191 has a valid CRC
        for f in bus.sent:
            if f.can_id in (0x503, 0x191):
                self.assertTrue(mc.e2e_check(f.data, P.e2e_data_ids[f.can_id]))
        cur = [d["BMS_MaxDyn_LadeStrom_02"]["value"] for d in decode_tx(bus.sent, 0x1A1)]
        self.assertEqual(cur[0], 0)                  # starts at zero
        self.assertEqual(max(cur), 16)               # ramps to the limit
        self.assertTrue(all(b >= a for a, b in zip(cur[:cur.index(16)], cur[1:cur.index(16) + 1])))
        # graceful stop: last 0x1A1 is zero current, last 0x503 disabled, last 0x3C0 KL15 off
        self.assertEqual(cur[-1], 0)
        last_hvk = decode_tx(bus.sent, 0x503)[-1]
        self.assertEqual(last_hvk["HVK_HVLM_Sollmodus"]["raw"], 0)
        self.assertEqual(last_hvk["HVK_BMS_Sollmodus"]["raw"], 0)
        self.assertEqual(bits(kl[-1].data, 17, 1), 0)
        self.assertIn("AC_Netzladung", txt)          # telemetry decoded during the run

    def test_ccs_bench(self):
        rc, bus, txt = self.run_bench("ccs-bench", "--dry-run", "--duration", "5.0",
                                      "--voltage", "390", "--current", "20", "--bms04")
        self.assertEqual(rc, 0)
        ids = {f.can_id for f in bus.sent}
        self.assertTrue({0x3C0, 0x503, 0x191, 0x1A1, 0x578, 0x5CA, 0x5A2} <= ids)
        for f in bus.sent:
            if f.can_id == 0x578:
                self.assertTrue(mc.e2e_check(f.data, P.e2e_data_ids[0x578]))
        dc = decode_tx(bus.sent, 0x578)
        self.assertEqual(dc[0]["BMS_DCLS_Spannung"]["value"], 390)
        self.assertEqual(max(d["BMS_DCLS_MaxLadeStrom"]["value"] for d in dc), 20)
        self.assertEqual(dc[-1]["BMS_DCLS_MaxLadeStrom"]["value"], 0)
        hvk = decode_tx(bus.sent, 0x503)
        self.assertEqual(hvk[0]["HVK_BMS_Sollmodus"]["raw"], 6)
        self.assertIn("unverified [U]", txt)

    def test_safety_clamps(self):
        rc, bus, txt = self.run_bench("ac-bench", "--dry-run", "--duration", "0.3",
                                      "--voltage", "800", "--current", "100")
        self.assertIn("clamped to 470", txt)
        self.assertIn("clamped to 32", txt)
        v = decode_tx(bus.sent, 0x191)[0]["BMS_IstSpannung"]["value"]
        self.assertEqual(v, 470)
        rc, bus, txt = self.run_bench("ac-bench", "--dry-run", "--duration", "0.3",
                                      "--voltage", "100", "--current", "-5")
        self.assertEqual(decode_tx(bus.sent, 0x191)[0]["BMS_IstSpannung"]["value"], 220)

    def test_csv_log(self):
        path = os.path.join(self.tmp.name, "log.csv")
        rc, bus, txt = self.run_bench("ac-bench", "--dry-run", "--duration", "0.5", "--log", path,
                                      peer=FakeCharger())
        rows = list(csv_rows(path))
        self.assertGreater(len(rows), 5)
        names = {r["signal"] for r in rows}
        self.assertIn("LAD_IstSpannung_HV", names)
        self.assertIn("HVLM_Stecker_Verriegeln", names)

    def test_airbag_optional(self):
        rc, bus, txt = self.run_bench("ac-bench", "--dry-run", "--duration", "0.3", "--airbag")
        self.assertIn(0x040, {f.can_id for f in bus.sent})

    def test_dry_run_does_not_open_hardware(self):
        out = []
        rc = bench.main(["ac-bench", "--dry-run", "--duration", "0.2", "-i", "no_such_can"], out=out.append)
        self.assertEqual(rc, 0)

    def test_obc2_profile_accepted(self):
        bus = mc.MockBus()
        rc = bench.main(["--profile", "obc2", "monitor", "--duration", "0.1"], bus=bus, out=lambda t: None)
        self.assertEqual(rc, 0)
        self.assertEqual(bus.sent, [])


def csv_rows(path):
    import csv
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------------------
# OBC2
# ---------------------------------------------------------------------------

P2 = profiles.OBC2
DB2 = profiles.load_dbc(P2.dbc_path)
try:
    CT2 = cantools.database.load_file(P2.dbc_path, strict=True) if CT is not None else None
except NameError:
    CT2 = None


def ct2_msg(can_id):
    return CT2.get_message_by_frame_id(can_id)


class TestObc2Profile(unittest.TestCase):
    def test_profile_ready_and_addresses(self):
        self.assertTrue(P2.ready)
        self.assertEqual(P2.uds_request_id, 0x17FC00C6)
        self.assertEqual(P2.uds_response_id, 0x17FE00C6)
        self.assertFalse(P2.supports_ccs)
        self.assertEqual(P2.ids["nm_obc2"], 0x1B0000C6)

    def test_e2e_lists(self):
        self.assertEqual(P2.e2e_data_ids[0x12DD5490].hex(), "4852a7e6832b8cfb7b645850bcb30f9c")
        self.assertEqual(P2.e2e_data_ids[0x12DD5493].hex(), "747e45e83cd0131f4e3a880b7dd26dab")
        self.assertNotIn(0x12DD5492, P2.e2e_data_ids)

    def test_coding_validation_rule(self):
        self.assertTrue(profiles.obc2_coding_valid(bytes.fromhex("7A59AC6742080E000000")))
        c = bytearray.fromhex("7A59AC6742080E000000")
        c[2] = (c[2] & 0x1F) | (6 << 5)
        self.assertTrue(profiles.obc2_coding_valid(bytes(c)))
        c[2] |= 0xE0
        self.assertFalse(profiles.obc2_coding_valid(bytes(c)))


class TestObc2Frames(unittest.TestCase):
    def setUp(self):
        self.fb = bench.FrameBuilder(P2)

    def test_lad05(self):
        f = self.fb.lad05(True, 400, 16.0)
        self.assertEqual(f.can_id, 0x12DD5493)
        self.assertTrue(f.extended)
        self.assertEqual(bits(f.data, 42, 1), 1)
        self.assertEqual(bits(f.data, 43, 10), 400)
        for st in (12, 22, 32):
            self.assertEqual(bits(f.data, st, 10), 160)
        self.assertTrue(mc.e2e_check(f.data, P2.e2e_data_ids[0x12DD5493]))
        off = self.fb.lad05(False, 400, 16.0)
        self.assertEqual(bits(off.data, 42, 1), 0)
        self.assertEqual(off.data[1] & 0x0F, 1)
        self.assertTrue(mc.e2e_check(off.data, P2.e2e_data_ids[0x12DD5493]))
        if CT2 is not None:
            d = ct2_msg(0x12DD5493).decode(f.data, decode_choices=False)
            self.assertEqual(d["LAD_Max_LadeSpannung_LAD2"], 400)
            self.assertEqual(d["LAD_AC_MaxStrom_L3"], 16.0)
            self.assertEqual(d["LAD_Freigabe_LAD2"], 1)

    def test_lad04(self):
        f = self.fb.lad04(5.0)
        self.assertEqual(f.can_id, 0x12DD5492)
        self.assertTrue(f.extended)
        for st in (40, 48, 56):
            self.assertEqual(bits(f.data, st, 8), 50)
        if CT2 is not None:
            d = ct2_msg(0x12DD5492).decode(f.data, decode_choices=False)
            self.assertAlmostEqual(d["LAD_SollStrom_HV_Pfad2"], 5.0)

    def test_support_frames(self):
        nm = self.fb.nm()
        self.assertEqual(nm.can_id, 0x1B000044)
        self.assertTrue(nm.extended)
        self.assertEqual(self.fb.kl15(True).data, bytes.fromhex("00000700"))
        ab = self.fb.airbag()
        self.assertTrue(mc.e2e_check(ab.data, P2.e2e_data_ids[0x040]))
        hv = self.fb.hvk_neutral()
        self.assertEqual(hv.data[2:], bytes(6))
        self.assertTrue(mc.e2e_check(hv.data, P2.e2e_data_ids[0x503]))

    def test_rx_decode_matches_cantools(self):
        if CT2 is None:
            self.skipTest("cantools not installed")
        import random
        rnd = random.Random(99)
        for cid in (0x12DD5490, 0x12DD5494, 0x12DD5495, 0x1A555440, 0x17F000C6):
            for _ in range(25):
                data = bytes(rnd.randrange(256) for _ in range(8))
                ref = ct2_msg(cid).decode(data, decode_choices=False)
                ours = profiles.decode_message(DB2.message(cid), data)
                for name, val in ref.items():
                    self.assertAlmostEqual(float(val), float(ours[name]["value"]), places=4,
                                           msg=f"0x{cid:X} {name}")

    def test_lad2_01_bit_level_dbc_layout(self):
        # DBC layout (differs from the 02 spec table, see README)
        whole = (1 << 12) | (1 << 15) | (65 << 16) | (400 << 24) | (3 << 34) | (2 << 37) | (1 << 41)
        d = profiles.decode_message(DB2.message(0x12DD5490), whole.to_bytes(8, "little"))
        self.assertEqual(d["LAD2_IstModus"]["text"], "AC_Netzladung")
        self.assertEqual(d["LAD2_Abregelung_Temperatur"]["raw"], 1)
        self.assertEqual(d["LAD2_Temperatur"]["value"], 25)
        self.assertEqual(d["LAD2_IstSpannung_HV"]["value"], 400)
        self.assertEqual(d["LAD2_Fehlerstatus"]["raw"], 3)
        self.assertEqual(d["LAD2_Fehlerstatus"]["text"], "Eingeschr_KompFkt_Interlock")
        self.assertEqual(d["LAD2_Status_Spgfreiheit"]["raw"], 2)
        self.assertEqual(d["LAD2_Status_Pfad1"]["raw"], 1)

    def test_lad2_02_03_and_faults(self):
        whole = (230 << 13) | (231 << 22) | (229 << 31) | (50 << 40) | (51 << 48) | (52 << 56)
        d = profiles.decode_message(DB2.message(0x12DD5494), whole.to_bytes(8, "little"))
        self.assertEqual(d["LAD2_AC_Istspannung_L2"]["value"], 231)
        self.assertAlmostEqual(d["LAD2_IstStrom_HV_Pfad3"]["value"], 5.2)
        whole = (101 << 12) | (102 << 22) | (103 << 32)
        d = profiles.decode_message(DB2.message(0x12DD5495), whole.to_bytes(8, "little"))
        self.assertAlmostEqual(d["LAD2_AC_IstStrom_L1"]["value"], 10.1)
        d = profiles.decode_message(DB2.message(0x1A555440), (2 << 24).to_bytes(8, "little"))
        self.assertEqual(d["LAD2_KomponentenFehler_01"]["raw"], 2)


class FakeObc2:
    def __init__(self):
        self.n = 0

    def on_frame(self, bus, frame):
        if frame.can_id == 0x3C0 and self.n % 5 == 0:
            whole = (1 << 12) | (70 << 16) | (395 << 24)
            bus.rx.append(mc.CanFrame(0x12DD5490, mc.e2e_protect(whole.to_bytes(8, "little"),
                                                                  P2.e2e_data_ids[0x12DD5490], self.n & 0x0F), True))
            bus.rx.append(mc.CanFrame(0x12DD5494, ((230 << 13) | (40 << 40)).to_bytes(8, "little"), True))
        self.n += 1


def dec2(frames, cid):
    return [profiles.decode_message(DB2.message(cid), f.data) for f in frames if f.can_id == cid]


class TestObc2Tools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def coding(self, *argv, answers=None, unlock=True):
        bus, ecu = coding.mock_charger(P2)
        ecu.write_needs_security = not unlock
        out = []
        answers = list(answers or [])
        rc = coding.main(["--profile", "obc2"] + list(argv), bus=bus, out=out.append,
                         input_fn=lambda p: answers.pop(0) if answers else "")
        return rc, ecu, bus, "\n".join(out)

    def test_info_29bit(self):
        rc, ecu, bus, txt = self.coding("info")
        self.assertEqual(rc, 0)
        self.assertIn("0x17FC00C6", txt)
        self.assertIn("29-bit", txt)
        self.assertIn("Part number matches profile obc2", txt)
        self.assertTrue(all(f.extended for f in bus.sent))
        self.assertTrue(all(f.can_id == 0x17FC00C6 for f in bus.sent))

    def test_read_coding_obc2_fields(self):
        rc, ecu, bus, txt = self.coding("read-coding")
        self.assertIn("Local HV Interlock (HVIL): 1 = enabled", txt)
        self.assertIn("Variant Coding 11 kW: 0 = Auto Coding", txt)
        self.assertIn("(byte[2] >> 5) < 7", txt)

    def test_reject_invalid_coding(self):
        rc, ecu, bus, txt = self.coding("set-coding", "7A59EC6742080E000000", "--yes")
        self.assertEqual(rc, 1)
        self.assertIn("Refusing", txt)
        self.assertEqual(ecu.writes, [])
        rc, ecu, bus, txt = self.coding("set-bit", "2", "6", "1", "--yes")  # 5 -> 7
        self.assertEqual(rc, 1)
        self.assertEqual(ecu.writes, [])

    def test_ev_preset_obc2(self):
        rc, ecu, bus, txt = self.coding("ev-preset", "--variant", "obc2", "--disable-local-hvil",
                                        "--ac-current", "16", "--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("7A596C67020B0E000000", txt)
        self.assertEqual(ecu.writes, [])
        rc, ecu, bus, txt = self.coding("ev-preset", "--variant", "obc2", "--disable-local-hvil", answers=["no"])
        self.assertEqual(rc, 1)
        self.assertEqual(ecu.writes, [])
        rc, ecu, bus, txt = self.coding("ev-preset", "--variant", "obc2", "--disable-local-hvil", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(ecu.dids[0x0600], bytes.fromhex("7A59AC67020B0E000000"))

    def test_security_still_out_of_scope(self):
        rc, ecu, bus, txt = self.coding("set-bit", "4", "6", "0", "--yes", unlock=False)
        self.assertEqual(rc, 2)
        self.assertIn("0x27", txt)
        self.assertFalse(any(r[0] == 0x27 for r in ecu.requests))

    def test_backup_restore_adapt(self):
        rc, ecu, bus, txt = self.coding("backup", "o2.json")
        doc = json.load(open("o2.json"))
        self.assertEqual(doc["profile"], "obc2")
        self.assertEqual(len(doc["adaptations"]["0xFDB0"]), 192)
        self.assertNotIn("0x484C", doc["adaptations"])
        rc, ecu, bus, txt = self.coding("read-adapt")
        self.assertIn("0xFDB0", txt)
        rc, ecu, bus, txt = self.coding("write-adapt", "0501", "00", "--yes")
        self.assertEqual(rc, 1)

    def bench(self, *argv, peer=None):
        bus = mc.MockBus(peer=peer)
        out = []
        rc = bench.main(["--profile", "obc2"] + list(argv), bus=bus, out=out.append)
        return rc, bus, "\n".join(out)

    def test_monitor_obc2(self):
        bus = mc.MockBus()
        FakeObc2().on_frame(bus, mc.CanFrame(0x3C0, bytes(4)))
        bus.inject(0x12DD5495, (160 << 12).to_bytes(8, "little"))
        out = []
        rc = bench.main(["--profile", "obc2", "monitor", "--duration", "0.3"], bus=bus, out=out.append)
        txt = "\n".join(out)
        self.assertEqual(rc, 0)
        self.assertEqual(bus.sent, [])
        self.assertIn("LAD2_01", txt)
        self.assertIn("AC_Netzladung", txt)
        self.assertIn("395", txt)

    def test_ac_bench_obc2_ramp_and_stop(self):
        rc, bus, txt = self.bench("ac-bench", "--dry-run", "--duration", "4.5", "--voltage", "400",
                                  "--current", "15", peer=FakeObc2())
        self.assertEqual(rc, 0)
        ids = {f.can_id for f in bus.sent}
        self.assertTrue({0x1B000044, 0x3C0, 0x040, 0x503, 0x12DD5493, 0x12DD5492} <= ids)
        self.assertTrue(all(f.extended for f in bus.sent if f.can_id > 0x7FF))
        for f in bus.sent:
            if f.can_id in (0x12DD5493, 0x503, 0x040):
                self.assertTrue(mc.e2e_check(f.data, P2.e2e_data_ids[f.can_id]))
        l5 = dec2(bus.sent, 0x12DD5493)
        self.assertEqual(l5[0]["LAD_Freigabe_LAD2"]["raw"], 1)
        self.assertEqual(l5[0]["LAD_Max_LadeSpannung_LAD2"]["value"], 400)
        self.assertEqual(l5[-1]["LAD_Freigabe_LAD2"]["raw"], 0)
        l4 = dec2(bus.sent, 0x12DD5492)
        self.assertEqual(l4[0]["LAD_SollStrom_HV_Pfad1"]["value"], 0)
        self.assertAlmostEqual(max(d["LAD_SollStrom_HV_Pfad1"]["value"] for d in l4), 5.0)
        for d in l4:
            self.assertEqual(d["LAD_SollStrom_HV_Pfad1"]["raw"], d["LAD_SollStrom_HV_Pfad3"]["raw"])
        self.assertEqual(l4[-1]["LAD_SollStrom_HV_Pfad2"]["value"], 0)
        kl = [f for f in bus.sent if f.can_id == 0x3C0]
        self.assertEqual(bits(kl[-1].data, 17, 1), 0)
        self.assertIn("AC_Netzladung", txt)

    def test_clamps_obc2(self):
        rc, bus, txt = self.bench("ac-bench", "--dry-run", "--duration", "0.3", "--voltage", "600",
                                  "--current", "60", "--ac-current", "40")
        self.assertIn("clamped to 450", txt)
        self.assertIn("clamped to 28.5", txt)
        self.assertIn("clamped to 16", txt)
        l5 = dec2(bus.sent, 0x12DD5493)
        self.assertEqual(l5[0]["LAD_Max_LadeSpannung_LAD2"]["value"], 450)
        self.assertEqual(l5[0]["LAD_AC_MaxStrom_L1"]["value"], 16.0)

    def test_csv_obc2(self):
        path = os.path.join(self.tmp.name, "o2.csv")
        rc, bus, txt = self.bench("ac-bench", "--dry-run", "--duration", "0.5", "--log", path, peer=FakeObc2())
        rows = csv_rows(path)
        names = {r["signal"] for r in rows}
        self.assertIn("LAD2_IstSpannung_HV", names)
        self.assertIn("LAD2_AC_Istspannung_L1", names)
        self.assertTrue(any(r["can_id"] == "0x12DD5490" for r in rows))

    def test_ccs_refused_on_obc2(self):
        rc, bus, txt = self.bench("ccs-bench", "--dry-run", "--duration", "0.2")
        self.assertEqual(rc, 1)
        self.assertIn("not available", txt)
        self.assertEqual(bus.sent, [])


class TestObc1MinimalBench(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        self.bus, self.ecu = coding.mock_charger(P)
        self.ecu.write_needs_security = False

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def run_tool(self, *argv):
        out = []
        rc = coding.main(list(argv), bus=self.bus, out=out.append, input_fn=lambda p: "")
        return rc, "\n".join(out)

    def new_coding(self, txt):
        for line in txt.splitlines():
            if line.startswith("New coding:"):
                return bytes.fromhex(line.split()[-1])
        self.fail("no new coding in output: " + txt)

    def test_minimal_bench_clears_every_listed_bit(self):
        rc, txt = self.run_tool("ev-preset", "--minimal-bench", "--dry-run")
        self.assertEqual(rc, 0, txt)
        new = self.new_coding(txt)
        self.assertEqual(DONOR, bytes.fromhex("7A59AC6742080E000000"))
        for byte, bit, why in profiles.OBC1_MINIMAL_BENCH_BITS:
            self.assertEqual((new[byte] >> bit) & 1, 0, f"Byte {byte} bit {bit} ({why})")
        self.assertEqual(len(profiles.OBC1_MINIMAL_BENCH_BITS), 21)
        # no other bit changed
        allowed = {(b, i) for b, i, _ in profiles.OBC1_MINIMAL_BENCH_BITS}
        for byte in range(10):
            for bit in range(8):
                if (byte, bit) not in allowed:
                    self.assertEqual((new[byte] >> bit) & 1, (DONOR[byte] >> bit) & 1, f"Byte {byte} bit {bit}")
        self.assertEqual(new.hex().upper(), "1241A04040080A000000")
        self.assertEqual(self.ecu.writes, [])

    def test_protected_bits_unchanged(self):
        for extra in ([], ["--ac-current", "16"], ["--disable-local-hvil"],
                      ["--ac-current", "16", "--disable-local-hvil"]):
            rc, txt = self.run_tool("ev-preset", "--minimal-bench", "--dry-run", *extra)
            new = self.new_coding(txt)
            self.assertEqual((new[6] >> 0) & 1, (DONOR[6] >> 0) & 1, extra)
            self.assertEqual((new[0] >> 7) & 1, (DONOR[0] >> 7) & 1, extra)

    def test_minimal_bench_composes(self):
        rc, txt = self.run_tool("ev-preset", "--minimal-bench", "--ac-current", "16",
                                "--disable-local-hvil", "--dry-run")
        self.assertEqual(self.new_coding(txt).hex().upper(), "1241604000080A000000")

    def test_disable_and_enable_local_hvil_obc1(self):
        rc, txt = self.run_tool("ev-preset", "--disable-local-hvil", "--dry-run")
        new = self.new_coding(txt)
        self.assertEqual(new.hex().upper(), "7A59AC6702080E000000")
        self.assertIn("BENCH ONLY", txt)
        rc, txt = self.run_tool("ev-preset", "--enable-local-hvil", "--dry-run")
        self.assertIn("Nothing to write", txt)   # donor already has it enabled
        rc, txt = self.run_tool("ev-preset", "--disable-local-hvil", "--enable-local-hvil", "--dry-run")
        self.assertEqual(rc, 1)

    def test_minimal_bench_write_with_yes(self):
        rc, txt = self.run_tool("ev-preset", "--minimal-bench", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0600].hex().upper(), "1241A04040080A000000")

    def test_minimal_bench_refused_on_obc2(self):
        bus, ecu = coding.mock_charger(profiles.OBC2)
        out = []
        rc = coding.main(["--profile", "obc2", "ev-preset", "--minimal-bench", "--dry-run"],
                         bus=bus, out=out.append, input_fn=lambda p: "")
        self.assertEqual(rc, 1)
        self.assertIn("OBC1-only", "\n".join(out))
        self.assertEqual(ecu.writes, [])

    def test_obc1_hvil_label(self):
        f = coding.field_for_bit(P, 4, 6)
        self.assertIsNotNone(f)
        self.assertEqual(f.opt, "0x1C")
        self.assertIn("Local HV interlock", f.label)


class TestSecurityAccess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)

    def tearDown(self):
        os.chdir(self.old)
        self.tmp.cleanup()

    def setup_mock(self, expected_key=None, profile=None):
        self.bus, self.ecu = coding.mock_charger(profile or P)
        self.ecu.write_needs_security = True
        self.ecu.expected_key = expected_key

    def run_tool(self, *argv, answers=None):
        out = []
        answers = list(answers or [])
        rc = coding.main(list(argv), bus=self.bus, out=out.append,
                         input_fn=lambda p: answers.pop(0) if answers else "")
        return rc, "\n".join(out)

    def sent_27(self):
        return [r for r in self.ecu.requests if r[0] == 0x27]

    def test_client_security_access(self):
        ecu = mc.MockObcUds(dids={}, expected_key=b"\x01\x02\x03\x04")
        bus = mc.MockBus(peer=ecu)
        uds = mc.UdsClient(mc.IsoTp(bus, 0x744, 0x7AE), timeout=0.5)
        self.assertEqual(uds.security_access(0x01, None), bytes.fromhex("670111223344"))
        self.assertEqual(uds.security_access(0x03), bytes.fromhex("670311223344"))
        self.assertEqual(uds.security_access(0x01, b"\x01\x02\x03\x04"), bytes.fromhex("6702"))
        self.assertTrue(ecu.unlocked)

    def test_client_wrong_key_35(self):
        ecu = mc.MockObcUds(dids={}, expected_key=b"\x01\x02\x03\x04")
        uds = mc.UdsClient(mc.IsoTp(mc.MockBus(peer=ecu), 0x744, 0x7AE), timeout=0.5)
        with self.assertRaises(mc.UdsError) as cm:
            uds.security_access(0x01, b"\x00\x00\x00\x00")
        self.assertEqual(cm.exception.nrc, 0x35)
        self.assertFalse(ecu.unlocked)

    def test_mock_default_still_refuses_27(self):
        ecu = mc.MockObcUds(dids={})
        uds = mc.UdsClient(mc.IsoTp(mc.MockBus(peer=ecu), 0x744, 0x7AE), timeout=0.5)
        with self.assertRaises(mc.UdsError) as cm:
            uds.security_access()
        self.assertEqual(cm.exception.nrc, 0x12)
        self.assertTrue(ecu.write_needs_security)
        ecu2 = mc.MockObcUds(dids={}, require_security=False)
        self.assertFalse(ecu2.write_needs_security)

    def test_request_seed(self):
        self.setup_mock(b"\x00\x00\x4E\x87")
        rc, txt = self.run_tool("request-seed")
        self.assertEqual(rc, 0, txt)
        self.assertIn("11 22 33 44", txt)
        self.assertIn(bytes([0x10, 0x03]), self.ecu.requests)
        self.assertEqual(self.ecu.key_attempts, [])
        rc, txt = self.run_tool("--security-level", "0x03", "request-seed")
        self.assertIn("level 0x03", txt)

    def test_valid_security_key_unlocks_write(self):
        self.setup_mock(b"\x01\x02\x03\x04")
        rc, txt = self.run_tool("set-coding", "7A596C6742080E000000", "--security-key", "01020304", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0600].hex().upper(), "7A596C6742080E000000")
        self.assertTrue(self.ecu.unlocked)

    def test_invalid_security_key_35(self):
        self.setup_mock(b"\x01\x02\x03\x04")
        rc, txt = self.run_tool("set-coding", "7A596C6742080E000000", "--security-key", "DEADBEEF", "--yes")
        self.assertEqual(rc, 2)
        self.assertIn("0x35", txt)
        self.assertEqual(self.ecu.writes, [])

    def test_no_key_never_sends_27(self):
        self.setup_mock(b"\x01\x02\x03\x04")
        rc, txt = self.run_tool("set-coding", "7A596C6742080E000000", "--yes")
        self.assertEqual(rc, 2)
        self.assertEqual(self.sent_27(), [])
        self.assertIn("--login", txt)

    def test_login_tries_common_logins(self):
        self.setup_mock((20113).to_bytes(4, "big"))
        rc, txt = self.run_tool("ev-preset", "--minimal-bench", "--login", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.dids[0x0600].hex().upper(), "1241A04040080A000000")
        self.assertEqual(self.ecu.key_attempts, [(20103).to_bytes(4, "big"), (31347).to_bytes(4, "big"),
                                                 (20113).to_bytes(4, "big")])

    def test_login_code_only_tries_that_code(self):
        self.setup_mock((12345).to_bytes(4, "big"))
        rc, txt = self.run_tool("set-bit", "6", "2", "0", "--login-code", "12345", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.key_attempts, [(12345).to_bytes(4, "big")])
        self.setup_mock((20103).to_bytes(4, "big"))
        rc, txt = self.run_tool("set-bit", "6", "2", "0", "--login-code", "1234", "--yes")
        self.assertEqual(rc, 2)
        self.assertEqual(self.ecu.key_attempts, [(1234).to_bytes(4, "big")])

    def test_login_two_byte_seed(self):
        self.setup_mock((31347).to_bytes(2, "big"))
        self.ecu.seed = b"\x12\x34"
        rc, txt = self.run_tool("set-bit", "6", "2", "0", "--login", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertEqual(self.ecu.key_attempts[-1], (31347).to_bytes(2, "big"))

    def test_login_stops_on_lockout_36(self):
        self.setup_mock(b"\xAA\xBB\xCC\xDD")
        self.ecu.lockout_after = 2
        rc, txt = self.run_tool("set-coding", "7A596C6742080E000000", "--login", "--yes")
        self.assertEqual(rc, 2)
        self.assertIn("0x36", txt)
        self.assertEqual(len(self.ecu.key_attempts), 2)
        self.assertEqual(self.ecu.writes, [])

    def test_login_obc2_extended_ids(self):
        self.setup_mock((20103).to_bytes(4, "big"), profiles.OBC2)
        rc, txt = self.run_tool("--profile", "obc2", "set-bit", "4", "6", "0", "--login", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertTrue(all(f.can_id == 0x17FC00C6 for f in self.bus.sent))

    def test_raw_27_needs_confirmation(self):
        self.setup_mock(b"\x01\x02\x03\x04")
        rc, txt = self.run_tool("raw", "27", "01", answers=["no"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.sent_27(), [])
        rc, txt = self.run_tool("raw", "27", "01", "--yes")
        self.assertEqual(rc, 0, txt)
        self.assertIn("67 01 11 22 33 44", txt)

    def test_pack_login(self):
        self.assertEqual(coding.pack_login(20103, 4), bytes.fromhex("00004E87"))
        self.assertEqual(coding.pack_login(20103, 0), bytes.fromhex("4E87"))
        self.assertEqual(coding.COMMON_LOGINS, [20103, 31347, 20113, 12345, 1234])


if __name__ == "__main__":
    print("cantools cross-check:", "enabled" if CT is not None else "cantools not installed - bit-level checks only")
    unittest.main(verbosity=2)
