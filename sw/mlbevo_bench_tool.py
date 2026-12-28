#!/usr/bin/env python3
"""
mlbevo_bench_tool.py - bench test and telemetry tool for the VW/Audi MLBevo
onboard chargers (OBC1 5QE915684A 11 kW now; OBC2 profile later).

Modes
-----
monitor   Listen only. Decodes the charger's frames and shows a live dashboard.
          Transmits NOTHING.
ac-bench  Standalone AC charging bring-up. Sends the frames from
          02_BENCH_CAN_SPEC.md section 2 (0x3C0 KL15, 0x503 HVK_01 with E2E,
          0x191 BMS_01, 0x1A1 BMS_02, optional 0x040 Airbag_01).
ccs-bench CCS DC charging test. Adds 0x578 BMS_DC_01 (E2E) and 0x5CA BMS_07
          and shows 0x565 HVLM_03, 0x53C, 0x67E and the other charger frames.

Safety
------
* --dry-run builds and prints the frames without opening the CAN interface.
* Voltage and current are clamped to the limits in 03_LIMITS_AND_SENSORS.md.
* Ctrl+C (or the "stop" command, or --duration) sends zero-current / disable
  frames for a short time before the tool exits.

All signal layouts come from the profile DBC (dbc/ folder), which Ian
validated with cantools.
"""

import argparse
import csv
import os
import select
import signal
import sys
import time

import mlbevo_profiles as profiles
from mlbevo_can import (BusError, CanFrame, MockBus, e2e_check, e2e_protect, open_bus)

STOP_TAIL_SECONDS = 1.0     # how long to keep sending the disable frames on exit
CURRENT_RAMP_A_PER_S = 5.0  # soft ramp of the current limit at start-up


# ---------------------------------------------------------------------------
# Frame builders (controller / BMS -> charger)
# ---------------------------------------------------------------------------

class FrameBuilder:
    """Builds the periodic frames the vehicle would send to the charger."""

    def __init__(self, profile):
        self.p = profile
        self.db = profiles.load_dbc(profile.dbc_path)
        self.bz = {}   # alive counter per CAN id

    def msg(self, can_id):
        m = self.db.message(can_id)
        if m is None:
            raise KeyError(f"CAN ID 0x{can_id:X} is not in the profile DBC")
        return m

    def _next_bz(self, can_id):
        bz = self.bz.get(can_id, 0)
        self.bz[can_id] = (bz + 1) & 0x0F
        return bz

    def _protect(self, can_id, data):
        ids = self.p.e2e_data_ids.get(can_id)
        bz = self._next_bz(can_id)
        if ids is None:
            d = bytearray(data)
            d[1] = (d[1] & 0xF0) | bz
            return bytes(d)
        return e2e_protect(data, ids, bz)

    def kl15(self, on=True):
        """0x3C0 Klemmen_Status_01, DLC 4, no E2E check on OBC1.
        Example from 02: [0x00, BZ, 0x07, 0x00] = KL_S + KL_15 + KL_X."""
        cid = self.p.ids["kl15"]
        m = self.msg(cid)
        vals = {"ZAS_Kl_S": 1, "ZAS_Kl_15": 1, "ZAS_Kl_X": 1} if on else {}
        data = bytearray(profiles.encode_message(m, vals))
        data[1] = (data[1] & 0xF0) | self._next_bz(cid)
        return CanFrame(cid, bytes(data), cid > 0x7FF)

    def hvk(self, enable: bool, dc: bool = False):
        """0x503 HVK_01 with E2E. Enable: HVK_HVLM_Sollmodus (bit 36) = 1 and
        HVK_BMS_Sollmodus (bit 24) = 4 (AC charging) or 6 (DC charging) [X].
        Disable: both 0 (keine_Freigabe / HV_Off)."""
        cid = self.p.ids["hvk"]
        m = self.msg(cid)
        if enable:
            vals = {"HVK_HVLM_Sollmodus": 1, "HVK_BMS_Sollmodus": 6 if dc else 4}
        else:
            vals = {"HVK_HVLM_Sollmodus": 0, "HVK_BMS_Sollmodus": 0}
        return CanFrame(cid, self._protect(cid, profiles.encode_message(m, vals)), cid > 0x7FF)

    def bms01(self, voltage_v: float, current_a: float = 0.0, soc_pct: float = None):
        """0x191 BMS_01: actual battery voltage BMS_IstSpannung (0.25 V/LSB) and
        actual battery current BMS_IstStrom_02 (1 A/LSB, offset -2047).
        Valid CRC is sent even though OBC1 does not check it (OBC2 does)."""
        cid = self.p.ids["bms01"]
        m = self.msg(cid)
        vals = {"BMS_IstSpannung": voltage_v, "BMS_IstStrom_02": current_a}
        if soc_pct is not None:
            vals["BMS_SOC_HiRes"] = soc_pct
        return CanFrame(cid, self._protect(cid, profiles.encode_message(m, vals)), cid > 0x7FF)

    def bms02(self, max_charge_current_a: float, min_discharge_voltage_v: float = None):
        """0x1A1 BMS_02: BMS_MaxDyn_LadeStrom_02 (bit 23, 1 A/LSB) [X]."""
        cid = self.p.ids["bms02"]
        m = self.msg(cid)
        vals = {"BMS_MaxDyn_LadeStrom_02": max_charge_current_a}
        if min_discharge_voltage_v is not None:
            vals["BMS_Min_EntladeSpannung"] = min_discharge_voltage_v
        return CanFrame(cid, profiles.encode_message(m, vals), cid > 0x7FF)

    def airbag(self):
        """0x040 Airbag_01, all crash bits 0, valid CRC (DataID 0x40)."""
        cid = self.p.ids["airbag"]
        m = self.msg(cid)
        return CanFrame(cid, self._protect(cid, bytes(m.dlc)), cid > 0x7FF)

    def bms_dc01(self, voltage_v: float, max_current_a: float, status: int = 0):
        """0x578 BMS_DC_01 with E2E (DataID 0x48): pack voltage bit 14 (1 V/LSB),
        max DC charge current bit 24 (1 A/LSB), BMS_Status_DCLS bit 12."""
        cid = self.p.ids["bms_dc01"]
        m = self.msg(cid)
        vals = {"BMS_DCLS_Spannung": voltage_v, "BMS_DCLS_MaxLadeStrom": max_current_a,
                "BMS_Status_DCLS": status}
        return CanFrame(cid, self._protect(cid, profiles.encode_message(m, vals)), cid > 0x7FF)

    def bms07(self, charging_active: bool = False, energy_wh: float = None,
              max_energy_wh: float = None, riso_kohm: float = None):
        """0x5CA BMS_07: energy content, charging-active flag, isolation [X]. Not SOC."""
        cid = self.p.ids["bms07"]
        m = self.msg(cid)
        vals = {"BMS_Ladevorgang_aktiv": 1 if charging_active else 0}
        if energy_wh is not None:
            vals["BMS_Energieinhalt"] = energy_wh
        if max_energy_wh is not None:
            vals["BMS_MaxEnergieinhalt"] = max_energy_wh
        if riso_kohm is not None:
            vals["BMS_RIso_Ext"] = riso_kohm
        return CanFrame(cid, profiles.encode_message(m, vals), cid > 0x7FF)

    # ---- OBC2 slave frames ----
    def nm(self):
        """Network Management 0x1B000044, 500 ms. Ian's spec does not give the NM
        payload, so 8 zero bytes are sent (payload unverified [U])."""
        cid = self.p.ids["nm"]
        return CanFrame(cid, bytes(8), True)

    def lad05(self, enable: bool, max_voltage_v: float, ac_limit_a: float):
        """0x12DD5493 LAD_05 with E2E: LAD_Freigabe_LAD2 bit 42, LAD_Max_LadeSpannung_LAD2
        bit 43 (1 V), LAD_AC_MaxStrom_L1..L3 (0.1 A)."""
        cid = self.p.ids["lad05"]
        m = self.msg(cid)
        vals = {"LAD_Freigabe_LAD2": 1 if enable else 0,
                "LAD_Max_LadeSpannung_LAD2": max_voltage_v,
                "LAD_AC_MaxStrom_L1": ac_limit_a, "LAD_AC_MaxStrom_L2": ac_limit_a,
                "LAD_AC_MaxStrom_L3": ac_limit_a}
        return CanFrame(cid, self._protect(cid, profiles.encode_message(m, vals)), True)

    def lad04(self, path_current_a: float):
        """0x12DD5492 LAD_04, no E2E: LAD_SollStrom_HV_Pfad1..3 (0.1 A)."""
        cid = self.p.ids["lad04"]
        m = self.msg(cid)
        vals = {f"LAD_SollStrom_HV_Pfad{i}": path_current_a for i in (1, 2, 3)}
        return CanFrame(cid, profiles.encode_message(m, vals), True)

    def hvk_neutral(self):
        """0x503 HVK_01 with valid E2E, all other bits 0. The OBC2 spec asks for
        HVK_01 but does not give payload values, so none are invented."""
        cid = self.p.ids["hvk"]
        m = self.msg(cid)
        return CanFrame(cid, self._protect(cid, bytes(m.dlc)))

    def bms04(self, dc: bool):
        """0x5A2 BMS_04 (optional): BMS_IstModus bit 17, 4 = AC charging, 6 = DC charging [X]."""
        cid = self.p.ids["bms04"]
        m = self.msg(cid)
        return CanFrame(cid, profiles.encode_message(m, {"BMS_IstModus": 6 if dc else 4}), cid > 0x7FF)


# ---------------------------------------------------------------------------
# Telemetry decoding (charger -> controller)
# ---------------------------------------------------------------------------

# Signals shown on the dashboard, in order. Labels keep Ian's cautions.
DASHBOARD_OBC1 = [
    (0x564, "LAD_01", [
        ("LAD_IstModus", "Charger mode"),
        ("LAD_AC_Istspannung", "AC voltage L1 (V)"),
        ("LAD_IstSpannung_HV", "HV DC voltage (V)"),
        ("LAD_IstStrom_HV", "HV DC current (A)"),
        ("LAD_Status_Spgfreiheit", "HV voltage-free status (not confirmed as HVIL)"),
        ("LAD_Temperatur", "Temperature (degC)"),
        ("LAD_Verlustleistung", "Power loss (W)"),
    ]),
    (0x53C, "HVLM_04", [
        ("HVLM_HV_Anf", "HV request"),
        ("HVLM_Fehlerstatus", "Fault status"),
        ("HVLM_Stecker_Status", "Plug status"),
        ("HVLM_LadeAnforderung", "Charge request"),
        ("HVLM_Ladeart", "Charge type"),
        ("HVLM_Status_Netz", "On mains"),
    ]),
    (0x565, "HVLM_03", [
        ("HVLM_Stecker_Verriegeln", "Plug-lock command"),
        ("HVLM_IsoMessung_Anf", "Isolation measurement"),
        ("HVLM_Start_Spannungsmessung_DCLS", "DC link voltage measurement start"),
        ("HVLM_MaxStrom_Netz", "Max mains current (A)"),
        ("HVLM_IstSpannung_HV", "HV voltage (V)"),
        ("HVLM_Ladetexte", "Charging messages"),
        ("HVLM_LG_Sollmodus", "Charger target mode"),
    ]),
    (0x67E, "LAD_02", [
        ("LAD_CP_Erkennung", "CP detected"),
        ("LAD_Stecker_Verriegelt", "Plug locked"),
        ("LAD_PRX_Stromlimit", "PP (proximity) current limit"),
        ("LAD_MaxLadLeistung_HV", "Max charge power (W)"),
        ("LAD_Fehlerzustand", "Fault state"),
        ("LAD_Warnzustand", "Warning state"),
        ("LAD_Abregelung_Temperatur", "Temperature derating"),
        ("LAD_Kuehlbedarf", "Cooling demand"),
    ]),
    (0x488, "HVLM_06", [
        ("HVLM_MaxSpannung_DCLS", "Max DC voltage (V)"),
        ("HVLM_MaxStrom_DCLS", "Max DC current (A)"),
        ("HVLM_IstStrom_DCLS", "DC current (A)"),
        ("HVLM_MaxLadeLeistung", "Max charge power (W)"),
    ]),
    (0x12DD5493, "LAD_05", [
        ("LAD_AC_MaxStrom_L1", "AC max current L1 (A)"),
        ("LAD_AC_MaxStrom_L2", "AC max current L2 (A)"),
        ("LAD_AC_MaxStrom_L3", "AC max current L3 (A)"),
        ("LAD_Freigabe_LAD2", "Release LAD2"),
    ]),
    (0x12DD5491, "HVLM_11", [
        ("HVLM_HVLB_SollSpannung_HVLS", "HV booster target voltage (V)"),
        ("HVLM_HVLB_Status", "HV booster status"),
        ("HVLM_HVLB_SollModus", "HV booster target mode"),
    ]),
]


DASHBOARD_OBC2 = [
    (0x12DD5490, "LAD2_01", [
        ("LAD2_IstModus", "Charger mode"),
        ("LAD2_IstSpannung_HV", "HV DC voltage (V)"),
        ("LAD2_Temperatur", "Temperature (degC)"),
        ("LAD2_Abregelung_Temperatur", "Thermal derating"),
        ("LAD2_Fehlerstatus", "Fault status"),
        ("LAD2_Status_Spgfreiheit", "HV voltage-free status"),
        ("LAD2_Status_Phasenumschaltung1", "Phase switch 1"),
        ("LAD2_Status_Phasenumschaltung2", "Phase switch 2"),
        ("LAD2_Status_Pfad1", "Path 1 status"),
        ("LAD2_Status_Pfad2", "Path 2 status"),
        ("LAD2_Status_Pfad3", "Path 3 status"),
    ]),
    (0x12DD5494, "LAD2_02", [
        ("LAD2_AC_Istspannung_L1", "AC voltage L1 (V)"),
        ("LAD2_AC_Istspannung_L2", "AC voltage L2 (V)"),
        ("LAD2_AC_Istspannung_L3", "AC voltage L3 (V)"),
        ("LAD2_IstStrom_HV_Pfad1", "HV DC current path 1 (A)"),
        ("LAD2_IstStrom_HV_Pfad2", "HV DC current path 2 (A)"),
        ("LAD2_IstStrom_HV_Pfad3", "HV DC current path 3 (A)"),
    ]),
    (0x12DD5495, "LAD2_03", [
        ("LAD2_AC_IstStrom_L1", "AC current L1 (A)"),
        ("LAD2_AC_IstStrom_L2", "AC current L2 (A)"),
        ("LAD2_AC_IstStrom_L3", "AC current L3 (A)"),
    ]),
    (0x1A555440, "LAD2_KomponentenFehler_01", [
        (f"LAD2_KomponentenFehler_{i:02d}", f"Component fault flag {i:02d}") for i in range(1, 21)
    ]),
    (0x17F000C6, "KN_Ladegeraet_2", [
        ("Ladegeraet2_KD_Fehler", "KD fault"),
        ("NM_Ladegeraet_2_Lokalaktiv", "NM locally active"),
    ]),
]
DASHBOARD = DASHBOARD_OBC1


class Telemetry:
    def __init__(self, profile):
        self.p = profile
        self.db = profiles.load_dbc(profile.dbc_path)
        self.latest = {}    # can_id -> decoded dict
        self.counts = {}
        self.crc_bad = {}
        self.last_seen = {}
        self.unknown = {}

    def feed(self, frame: CanFrame):
        m = self.db.message(frame.can_id)
        if m is None:
            self.unknown[frame.can_id] = self.unknown.get(frame.can_id, 0) + 1
            return None
        dec = profiles.decode_message(m, frame.data)
        ids = self.p.e2e_data_ids.get(frame.can_id)
        ok = e2e_check(frame.data, ids) if ids is not None else None
        dec["_crc_ok"] = ok
        dec["_len"] = len(frame.data)
        if ok is False:
            self.crc_bad[frame.can_id] = self.crc_bad.get(frame.can_id, 0) + 1
        self.latest[frame.can_id] = dec
        self.counts[frame.can_id] = self.counts.get(frame.can_id, 0) + 1
        self.last_seen[frame.can_id] = time.time()
        return dec

    @staticmethod
    def fmt(sig):
        if sig is None:
            return "-"
        if sig["text"]:
            return f"{sig['text']} ({sig['raw']})"
        v = sig["value"]
        return f"{v:.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)

    def dashboard_lines(self, title):
        lines = [title, ""]
        now = time.time()
        for cid, name, sigs in (DASHBOARD_OBC2 if self.p.bench_kind == "obc2" else DASHBOARD_OBC1):
            dec = self.latest.get(cid)
            idtxt = f"0x{cid:08X}" if cid > 0x7FF else f"0x{cid:03X}"
            if dec is None:
                lines.append(f"{idtxt} {name}: (not seen yet)")
                continue
            age = now - self.last_seen.get(cid, now)
            crc = dec.get("_crc_ok")
            crc_txt = "" if crc is None else ("  CRC ok" if crc else f"  CRC BAD x{self.crc_bad.get(cid, 0)}")
            lines.append(f"{idtxt} {name}: {self.counts[cid]} frames, {age:.1f} s ago{crc_txt}")
            for sname, label in sigs:
                lines.append(f"    {label:<46} {self.fmt(dec.get(sname))}")
        if self.unknown:
            lines.append("Other IDs seen: " + ", ".join(
                f"0x{k:X}({v})" for k, v in sorted(self.unknown.items())[:12]))
        return lines


# ---------------------------------------------------------------------------
# CSV logging
# ---------------------------------------------------------------------------

class CsvLogger:
    def __init__(self, path):
        self.fh = open(path, "w", newline="", encoding="utf-8")
        self.w = csv.writer(self.fh)
        self.w.writerow(["time", "can_id", "message", "signal", "raw", "value", "text"])
        self.t0 = time.time()

    def log(self, frame, msg_name, dec):
        t = f"{time.time() - self.t0:.3f}"
        idtxt = f"0x{frame.can_id:08X}" if frame.extended else f"0x{frame.can_id:03X}"
        for name, s in dec.items():
            if name.startswith("_"):
                continue
            self.w.writerow([t, idtxt, msg_name, name, s["raw"], f"{s['value']:.4f}", s["text"] or ""])

    def close(self):
        self.fh.close()


# ---------------------------------------------------------------------------
# Safety clamps
# ---------------------------------------------------------------------------

def clamp_setpoints(profile, voltage, current, out=print):
    env = profile.limits["hv_envelope"]
    cur = profile.limits["dc_current"]
    v, c = voltage, current
    if v < env.low or v > env.high:
        v = min(max(v, env.low), env.high)
        out(f"SAFETY: voltage {voltage} V is outside the {env.low:.0f}-{env.high:.0f} V envelope "
            f"{env.tag}; clamped to {v} V. {env.note}")
    if c < cur.low or c > cur.high:
        c = min(max(c, cur.low), cur.high)
        out(f"SAFETY: current {current} A is outside {cur.low:g}-{cur.high:g} A {cur.tag}; "
            f"clamped to {c:g} A. {cur.note}")
    return v, c


# ---------------------------------------------------------------------------
# Bench runner
# ---------------------------------------------------------------------------

class BenchRunner:
    def __init__(self, profile, bus, args, out=print):
        self.p = profile
        self.bus = bus
        self.args = args
        self.out = out
        self.fb = FrameBuilder(profile)
        self.tel = Telemetry(profile)
        self.logger = CsvLogger(args.log) if getattr(args, "log", None) else None
        self.stop_requested = False
        self.tx_log = []   # dry-run record

    # -- helpers --
    def send(self, frame):
        self.bus.send(frame)
        if self.args.dry_run:
            self.tx_log.append(frame)

    def receive_all(self):
        while True:
            f = self.bus.recv(0.0)
            if f is None:
                return
            dec = self.tel.feed(f)
            if dec is not None and self.logger:
                self.logger.log(f, self.tel.db.message(f.can_id).name, dec)

    def schedule(self, dc_mode):
        """List of (period_s, builder) for the frames to send."""
        if self.p.bench_kind == "obc2":
            return self.schedule_obc2()
        a = self.args
        ids = self.p.ids
        per = self.p.periods_ms
        items = [
            (ids["kl15"], lambda: self.fb.kl15(True)),
            (ids["hvk"], lambda: self.fb.hvk(self.enabled, dc=dc_mode)),
            (ids["bms01"], lambda: self.fb.bms01(self.voltage, self.batt_current, a.soc)),
            (ids["bms02"], lambda: self.fb.bms02(self.current_now)),
        ]
        if a.airbag:
            items.append((ids["airbag"], lambda: self.fb.airbag()))
        if dc_mode:
            items.append((ids["bms_dc01"], lambda: self.fb.bms_dc01(self.voltage, self.current_now, a.dcls_status)))
            items.append((ids["bms07"], lambda: self.fb.bms07(self.enabled, a.energy, a.max_energy, a.riso)))
            if a.bms04:
                items.append((ids["bms04"], lambda: self.fb.bms04(True)))
        return [(per.get(cid, 100) / 1000.0, fn, cid) for cid, fn in items]

    def schedule_obc2(self):
        """OBC2 bring-up frames from 02_BENCH_CAN_SPEC.md section 5."""
        a = self.args
        ids = self.p.ids
        per = self.p.periods_ms
        items = [
            (ids["nm"], lambda: self.fb.nm()),
            (ids["kl15"], lambda: self.fb.kl15(self.kl15_on)),
            (ids["airbag"], lambda: self.fb.airbag()),
            (ids["hvk"], lambda: self.fb.hvk_neutral()),
            (ids["lad05"], lambda: self.fb.lad05(self.enabled, self.voltage, self.ac_limit)),
            (ids["lad04"], lambda: self.fb.lad04(self.current_now / 3.0)),
        ]
        if a.bms01:
            items.append((ids["bms01"], lambda: self.fb.bms01(self.voltage)))
        return [(per.get(cid, 100) / 1000.0, fn, cid) for cid, fn in items]

    # -- keyboard --
    def poll_keyboard(self):
        if not sys.stdin.isatty():
            return
        r, _, _ = select.select([sys.stdin], [], [], 0)
        if not r:
            return
        line = sys.stdin.readline().strip().lower()
        if not line:
            return
        parts = line.split()
        cmd = parts[0]
        if cmd in ("q", "quit", "stop", "exit"):
            self.stop_requested = True
        elif cmd in ("enable", "start"):
            self.enabled = True
            self.out("Charging enable ON")
        elif cmd in ("disable", "off"):
            self.enabled = False
            self.out("Charging enable OFF")
        elif cmd == "voltage" and len(parts) == 2:
            v, _ = clamp_setpoints(self.p, float(parts[1]), self.current_target, self.out)
            self.voltage = v
            self.out(f"Voltage set to {v} V")
        elif cmd == "current" and len(parts) == 2:
            _, c = clamp_setpoints(self.p, self.voltage, float(parts[1]), self.out)
            self.current_target = c
            self.out(f"Current limit set to {c} A")
        elif cmd == "help":
            self.out("Commands: enable | disable | voltage <V> | current <A> | stop")
        else:
            self.out("Unknown command. Type help.")

    # -- main loops --
    def run_monitor(self):
        self.out("Monitor mode: listen only, nothing is transmitted. Ctrl+C to stop.")
        end = time.time() + self.args.duration if self.args.duration else None
        last_draw = 0
        try:
            while not self.stop_requested and (end is None or time.time() < end):
                f = self.bus.recv(0.05)
                if f is not None:
                    dec = self.tel.feed(f)
                    if dec is not None and self.logger:
                        self.logger.log(f, self.tel.db.message(f.can_id).name, dec)
                self.poll_keyboard()
                if time.time() - last_draw >= self.args.refresh:
                    last_draw = time.time()
                    self.draw("MLBevo OBC monitor (read-only)")
        except KeyboardInterrupt:
            pass
        self.draw("MLBevo OBC monitor (read-only) - stopped")
        return 0

    def run_bench(self, dc_mode):
        a = self.args
        self.kl15_on = True
        self.voltage, self.current_target = clamp_setpoints(self.p, a.voltage, a.current, self.out)
        if self.p.bench_kind == "obc2":
            lim = self.p.limits["ac_phase_current"]
            self.ac_limit = a.ac_current
            if self.ac_limit > lim.high or self.ac_limit < lim.low:
                new = min(max(self.ac_limit, lim.low), lim.high)
                self.out(f"SAFETY: AC phase current {self.ac_limit} A is outside {lim.low:.0f}-{lim.high:.0f} A "
                         f"{lim.tag}; clamped to {new} A. {lim.note}")
                self.ac_limit = new
        self.current_now = 0.0
        self.batt_current = 0.0
        self.enabled = not a.no_enable
        mode = "CCS DC" if dc_mode else "AC"
        if self.p.bench_kind == "obc2":
            self.out(f"OBC2 AC slave bench: max HV voltage {self.voltage} V, total HV DC current "
                     f"{self.current_target} A (split equally over 3 paths), AC limit {self.ac_limit} A per phase"
                     + (" (DRY RUN - no CAN hardware)" if a.dry_run else ""))
            self.out("Frames: NM 0x1B000044 (payload not documented, zeros sent [U]), 0x3C0 KL15, "
                     "0x040 Airbag_01 crash-free, 0x503 HVK_01 with valid CRC and zero payload (values not documented [U]), "
                     "0x12DD5493 LAD_05 (E2E), 0x12DD5492 LAD_04.")
            self.out("Safety: HVIL loop closed unless Long Coding Byte 4 bit 6 disables local HVIL [I]. "
                     "Liquid cooling required.")
            self.out("Type help + Enter for commands, Ctrl+C to stop.")
            return self._loop(dc_mode, "OBC2 AC slave")
        self.out(f"{mode} bench: battery voltage {self.voltage} V, current limit {self.current_target} A"
                 + (" (DRY RUN - no CAN hardware)" if a.dry_run else ""))
        self.out("Note: 0x191 BMS_IstSpannung is the actual battery voltage reported to the charger, "
                 "not a separate charger voltage target [X].")
        self.out("Note: --current sets BMS_MaxDyn_LadeStrom_02 on 0x1A1"
                 + (" and BMS_DCLS_MaxLadeStrom on 0x578" if dc_mode else "") + " [X].")
        if dc_mode:
            self.out("Note: live CCS contactor-close sequencing is unverified [U]. Watch 0x565 bit 34 "
                     "(HVLM_Stecker_Verriegeln, plug-lock command) and operate the DC contactors yourself.")
            self.out(f"Note: BMS_Status_DCLS on 0x578 is sent as {a.dcls_status}; the value the charger "
                     "expects for CCS is not documented [U]. Change with --dcls-status.")
        self.out("Safety: coolant must be circulating; never run above 1 kW without coolant flow [U].")
        self.out("Type help + Enter for commands, Ctrl+C to stop.")

        return self._loop(dc_mode, mode)

    def _loop(self, dc_mode, mode):
        a = self.args
        sched = self.schedule(dc_mode)
        next_tx = [time.time()] * len(sched)
        start = time.time()
        end = start + a.duration if a.duration else None
        last_draw = 0
        last_ramp = start
        try:
            while not self.stop_requested and (end is None or time.time() < end):
                now = time.time()
                # ramp current limit up slowly
                if now - last_ramp >= 0.1:
                    step = CURRENT_RAMP_A_PER_S * (now - last_ramp)
                    last_ramp = now
                    target = self.current_target if self.enabled else 0.0
                    if self.current_now < target:
                        self.current_now = min(target, self.current_now + step)
                    elif self.current_now > target:
                        self.current_now = max(target, self.current_now - step * 4)
                for i, (period, fn, cid) in enumerate(sched):
                    if now >= next_tx[i]:
                        self.send(fn())
                        next_tx[i] += period
                        if next_tx[i] < now - period:
                            next_tx[i] = now + period
                self.receive_all()
                self.poll_keyboard()
                if time.time() - last_draw >= a.refresh:
                    last_draw = time.time()
                    self.draw(f"MLBevo OBC {mode} bench  V={self.voltage} V  I_limit={self.current_now:.1f}/{self.current_target} A  "
                              f"enable={'ON' if self.enabled else 'OFF'}")
                time.sleep(0.002)
        except KeyboardInterrupt:
            self.out("\nCtrl+C - stopping safely...")
        finally:
            self.safe_stop(dc_mode)
        return 0

    def safe_stop(self, dc_mode):
        """Send zero current limit and charging disable for a short time."""
        self.enabled = False
        self.current_now = 0.0
        self.current_target = 0.0
        sched = self.schedule(dc_mode)
        end = time.time() + STOP_TAIL_SECONDS
        next_tx = [time.time()] * len(sched)
        while time.time() < end:
            now = time.time()
            for i, (period, fn, cid) in enumerate(sched):
                if now >= next_tx[i]:
                    self.send(fn())
                    next_tx[i] += period
            self.receive_all()
            time.sleep(0.002)
        # final KL15 off frames
        self.kl15_on = False
        for _ in range(3):
            self.send(self.fb.kl15(False))
        if self.p.bench_kind == "obc2":
            self.out("Stopped: sent zero path currents (LAD_04), LAD_Freigabe_LAD2 = 0 (LAD_05) and KL15 off (0x3C0).")
        else:
            self.out("Stopped: sent zero current limit, charging disable (0x503) and KL15 off (0x3C0).")
        if self.args.dry_run:
            self.out(f"Dry run built {len(self.tx_log)} frames (simulated bus only, no CAN hardware).")
            seen = {}
            for f in self.tx_log:
                seen.setdefault(f.can_id, []).append(f)
            for cid, frames in seen.items():
                ex = ", ".join(f.hex() for f in frames[:3])
                self.out(f"  {frames[0].id_text()}  x{len(frames):<4} first frames: {ex}")

    def draw(self, title):
        lines = self.tel.dashboard_lines(title)
        if sys.stdout.isatty() and self.out is print:
            sys.stdout.write("\033[2J\033[H")
        self.out("\n".join(lines))

    def close(self):
        if self.logger:
            self.logger.close()


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def build_parser():
    common_opts = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    common_opts.add_argument("-i", "--interface", default=argparse.SUPPRESS)
    common_opts.add_argument("--backend", default=argparse.SUPPRESS, choices=["socketcan", "pcan", "python-can"])
    common_opts.add_argument("--channel", default=argparse.SUPPRESS)
    common_opts.add_argument("--profile", default=argparse.SUPPRESS)
    ap = argparse.ArgumentParser(description="VW/Audi MLBevo OBC bench test and telemetry tool", parents=[common_opts])
    sub = ap.add_subparsers(dest="mode", required=True)

    def common(p, bench):
        p.add_argument("--log", default=None, help="write decoded telemetry to this CSV file")
        p.add_argument("--duration", type=float, default=None, help="stop after this many seconds")
        p.add_argument("--refresh", type=float, default=1.0, help="dashboard refresh seconds")
        if bench:
            p.add_argument("--voltage", type=float, default=400.0,
                           help="battery voltage reported on 0x191 (and 0x578 in CCS), default 400")
            p.add_argument("--current", type=float, default=6.0, help="charge current limit in A, default 6")
            p.add_argument("--soc", type=float, default=None, help="optional BMS_SOC_HiRes on 0x191 (%%)")
            p.add_argument("--airbag", action="store_true", help="also send 0x040 Airbag_01 (no crash) ")
            p.add_argument("--no-enable", action="store_true", help="start with charging enable off")
            p.add_argument("--dry-run", action="store_true", help="print frames, do not open CAN hardware")
            p.add_argument("--ac-current", type=float, default=16.0,
                           help="OBC2 only: AC current limit per phase on LAD_05, default 16")
            p.add_argument("--bms01", action="store_true", help="OBC2 only: also send 0x191 BMS_01")

    common(sub.add_parser("monitor", parents=[common_opts]), False)
    common(sub.add_parser("ac-bench", parents=[common_opts]), True)
    c = sub.add_parser("ccs-bench", parents=[common_opts])
    common(c, True)
    c.add_argument("--dcls-status", type=int, default=0, choices=[0, 1, 2, 3],
                   help="BMS_Status_DCLS on 0x578 (0 inactive, 1 i_O, 2 n_i_O, 3 active)")
    c.add_argument("--energy", type=float, default=None, help="BMS_Energieinhalt on 0x5CA (Wh)")
    c.add_argument("--max-energy", type=float, default=None, help="BMS_MaxEnergieinhalt on 0x5CA (Wh)")
    c.add_argument("--riso", type=float, default=None, help="BMS_RIso_Ext on 0x5CA (kOhm)")
    c.add_argument("--bms04", action="store_true", help="also send 0x5A2 BMS_04 with DC charging mode")
    return ap


def main(argv=None, bus=None, out=print):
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
    if not hasattr(args, "dry_run"):
        args.dry_run = False
    if args.mode == "ccs-bench" and not profile.supports_ccs:
        out(f"ccs-bench is not available for profile {profile.key}: OBC2 is a pure AC slave with no CCS/PLC [X]. "
            "Use ac-bench instead.")
        return 1
    own = False
    if bus is None:
        if args.dry_run:
            bus = MockBus()
        else:
            try:
                bus = open_bus(args.backend, args.channel or args.interface, profile.bitrate)
            except BusError as e:
                out(str(e))
                return 1
        own = True
    runner = BenchRunner(profile, bus, args, out=out)

    # Make SIGTERM behave like Ctrl+C so the safe stop still runs.
    def _term(signum, frame):
        raise KeyboardInterrupt
    old = signal.signal(signal.SIGTERM, _term)
    try:
        if args.mode == "monitor":
            return runner.run_monitor()
        return runner.run_bench(dc_mode=(args.mode == "ccs-bench"))
    finally:
        signal.signal(signal.SIGTERM, old)
        runner.close()
        if own:
            bus.close()


if __name__ == "__main__":
    sys.exit(main())
