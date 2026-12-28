#!/usr/bin/env python3
"""
mlbevo_profiles.py - charger-specific constants for the VW/Audi MLBevo onboard chargers.

Why this file exists
--------------------
The two bench tools (mlbevo_coding_tool.py and mlbevo_bench_tool.py) contain no
charger-specific numbers of their own. Everything that differs between charger
variants - part numbers, CAN IDs, E2E DataID lists, frame periods, signal
layouts, coding bit tables, adaptation DIDs and safety limits - lives here in a
"profile".

Right now there is one verified profile:

    obc1  ->  5QE915684A / 5QE915684B, 11 kW, SW 1031

When Ian's 22 kW OBC2 (5QE915684_0089) analysis is finished, adding it means
writing one more ChargerProfile below and putting it in PROFILES. The tools
then accept "--profile obc2" without any other change.

Evidence tags used in comments (same as Ian's deliverables):
    [C] confirmed from firmware        [I] inferred
    [U] unverified, needs bench test   [X] KMatrix / VCDS / sketch label or scale
    [O] observed in Etron_chg_onown1.csv

Source of truth: /workspace/ian_vw_mlbevo_obc/deliverables/ (read-only).
A copy of the OBC1 DBC is kept in ./dbc/ next to this file.
"""

from dataclasses import dataclass, field
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Small data holders
# ---------------------------------------------------------------------------

@dataclass
class CodingField:
    """One documented field of the 10-byte Long Coding (DID 0x0600).

    byte      : byte index 0..9 inside the coding
    bits      : tuple of bit numbers, LSB = bit 0 (matches firmware + VCDS)
    opt       : firmware option id(s) from descriptor table 0x0001E860
    label     : plain-English name
    values    : optional dict raw_value -> meaning
    note      : extra caution text (evidence tags kept)
    """
    byte: int
    bits: tuple
    opt: str
    label: str
    values: dict = field(default_factory=dict)
    note: str = ""

    def get(self, coding: bytes) -> int:
        v = 0
        for i, b in enumerate(sorted(self.bits)):
            v |= ((coding[self.byte] >> b) & 1) << i
        return v

    def put(self, coding: bytearray, value: int) -> None:
        for i, b in enumerate(sorted(self.bits)):
            if (value >> i) & 1:
                coding[self.byte] |= (1 << b)
            else:
                coding[self.byte] &= ~(1 << b) & 0xFF

    def bits_text(self) -> str:
        bs = sorted(self.bits)
        if len(bs) == 1:
            return f"bit {bs[0]}"
        return f"bits {bs[-1]}:{bs[0]}"


@dataclass
class AdaptationDid:
    """One documented adaptation / writable DID (05_CODING_OPTIONS.md section 3)."""
    did: int
    length: int          # bytes, from the firmware DID table (see note in profile)
    description: str
    readable: bool = True
    writable: bool = True


@dataclass
class Limit:
    """A safety limit with its evidence tag, so the tools can print the caution."""
    name: str
    low: float
    high: float
    unit: str
    tag: str
    note: str = ""


@dataclass
class ChargerProfile:
    key: str
    name: str
    part_numbers: tuple
    power_kw: float
    ready: bool                      # False = placeholder, tools refuse to use it
    dbc_path: str = ""
    uds_request_id: int = 0x744
    uds_response_id: int = 0x7AE
    bitrate: int = 500000
    # CAN IDs (controller -> OBC are "tx", OBC -> controller are "rx")
    ids: dict = field(default_factory=dict)
    periods_ms: dict = field(default_factory=dict)
    e2e_data_ids: dict = field(default_factory=dict)   # CAN id -> 16-byte list or None
    e2e_checked_by_obc: dict = field(default_factory=dict)
    coding_fields: list = field(default_factory=list)
    coding_length: int = 10
    coding_did: int = 0x0600
    adaptations: list = field(default_factory=list)
    ident_dids: list = field(default_factory=list)
    limits: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    supports_ccs: bool = True
    bench_kind: str = "obc1"
    coding_write_note: str = ("writing DID 0x0600 needs extended session 0x10 03 + 0x27 Security Access "
                              "(05_CODING_OPTIONS.md). The tool enters 0x10 03 and does 0x27 only with --login, --login-code or --security-key.")


# ---------------------------------------------------------------------------
# OBC1 - 5QE915684A, 11 kW, SW 1031
# ---------------------------------------------------------------------------

# E2E Profile 2 DataID lists. 02_BENCH_CAN_SPEC.md section 1.
# NOTE: in the current 02_BENCH_CAN_SPEC.md the table rows for 0x578, 0x1A555545
# and 0x12DD5491 lost their DataID column (the CCS layout text landed in those
# cells). The lists below for those three were read back from the firmware
# E2E_P02ConfigType structs that the same table names (0x08C00C, 0x08C024,
# 0x08BF1C) and agree with the earlier copy of the table and with the CRC
# self-test vector "0x578 -> CRC = 0x90" [C].
_OBC1_E2E = {
    0x503:      bytes.fromhex("edd69663a512d59a1e0d24cd8ca62f41"),
    0x578:      bytes([0x48] * 16),
    0x040:      bytes([0x40] * 16),
    0x1A555545: bytes.fromhex("c2e1d32042ce6805a91ba3cce2dd1408"),
    0x191:      bytes.fromhex("747e45e83cd0131f4e3a880b7dd26dab"),
    0x12DD5490: bytes.fromhex("4852a7e6832b8cfb7b645850bcb30f9c"),
    0x53C:      bytes.fromhex("8ef9e12e8334d0f1aa2cbb8117601137"),
    0x564:      bytes([0x24] * 16),
    0x67E:      bytes([0x25] * 16),
    0x12DD5491: bytes.fromhex("b14437cab5d60ea33b16a61a231d919c"),
    0x12DD5493: bytes.fromhex("747e45e83cd0131f4e3a880b7dd26dab"),
}

# Which frames the OBC1 actually checks (02 section 1).
_OBC1_E2E_CHECKED = {
    0x503: True,       # YES
    0x578: True,       # YES (CCS DC)
    0x040: True,       # YES if sent
    0x1A555545: True,  # YES if sent
    0x191: False,      # NO on OBC1, YES on OBC2 - still send a valid CRC
    0x3C0: False,
    0x1A1: False,
    0x552: False,
    0x5CA: False,
    0x1A2: False,
    0x5A2: False,
    0x5CD: False,
}

# CAN IDs by role. Names are the HCAN KMatrix names used in the DBC [X].
_OBC1_IDS = {
    # controller / BMS -> OBC
    "kl15":        0x3C0,       # Klemmen_Status_01, DLC 4
    "hvk":         0x503,       # HVK_01
    "bms01":       0x191,       # BMS_01
    "bms02":       0x1A1,       # BMS_02
    "airbag":      0x040,       # Airbag_01 (only if crash timeout blocks HV)
    "hvem05":      0x552,       # HVEM_05 (optional)
    "bms_dc01":    0x578,       # BMS_DC_01 (CCS)
    "bms07":       0x5CA,       # BMS_07 (CCS energy / isolation)
    "esp15":       0x1A2,       # ESP_15
    "bms04":       0x5A2,       # BMS_04
    "dcdc03":      0x5CD,       # DCDC_03
    "dcdc_hv":     0x1A555545,  # DCDC_HV_02_01
    # OBC -> controller
    "lad01":       0x564,       # LAD_01 (called LG_02 in the task text)
    "hvlm04":      0x53C,       # HVLM_04
    "hvlm03":      0x565,       # HVLM_03 (plug-lock command bit 34)
    "lad02":       0x67E,       # LAD_02
    "hvlm06":      0x488,       # HVLM_06
    "lad05":       0x12DD5493,  # LAD_05
    "hvlm11":      0x12DD5491,  # HVLM_11
    "lad04":       0x12DD5492,  # LAD_04
    "hvlm10":      0x12DD5472,  # HVLM_10
}

# Periods in ms. DBC GenMsgCycleTime [X]; 02 gives the same numbers for the
# bench TX frames (0x191 "sketch sends every 10 ms", 0x040 "100 ms").
_OBC1_PERIODS = {
    0x3C0: 100, 0x503: 100, 0x191: 10, 0x1A1: 100, 0x040: 100, 0x552: 100,
    0x578: 1000, 0x5CA: 500, 0x1A2: 200, 0x5A2: 500, 0x5CD: 500,
    0x1A555545: 500,
    0x564: 1000, 0x53C: 100, 0x565: 100, 0x67E: 1000, 0x488: 1000,
}

# Long Coding bit table. Labels follow the VCDS cross-check in
# 05_CODING_OPTIONS.md section 4 [X]; firmware roles from sections 1 and 2.
_OBC1_CODING = [
    CodingField(0, (0,), "0x07", "CP standard", {0: "SAE", 1: "IEC"}, "Not read by Coding_GetOption in SW 1031 [C]"),
    CodingField(0, (1,), "0x06", "Vehicle Type", {0: "Hybrid", 1: "EV"}, "Not read [C]"),
    CodingField(0, (2,), "0x05", "20 kW charger installed?", {0: "no", 1: "yes"}, "Not read [C]"),
    CodingField(0, (3,), "0x04", "AC Charging Port B", {0: "not installed", 1: "installed"}, "Read [C]; label is VCDS only [X]"),
    CodingField(0, (4,), "0x03", "AC Charging Port A", {0: "not installed", 1: "installed"}, "Read [C]"),
    CodingField(0, (5,), "0x02", "PLC Charging Port B", {0: "not installed", 1: "installed"}, "Read [C]"),
    CodingField(0, (6,), "0x01", "PLC Charging Port A", {0: "not installed", 1: "installed"}, "Read [C]"),
    CodingField(0, (7,), "0x00", "DC Charging - CHAdeMO", {0: "no", 1: "yes"},
                "Read [C]. Do NOT set to 1 on the assumption that it enables standalone OBC1. Donor value is 0."),
    CodingField(1, (0, 1), "0x0D", "Country Encoding", {0: "EU", 1: "North America", 2: "China", 3: "RoW"},
                "Schedule select 0..2 in 0x0F7C66, values >2 rejected [C]. Match the donor / market."),
    CodingField(1, (2,), "0x0C", "Feature flag (no VCDS label)", {}, "Read by 0x0B5D1A [C]"),
    CodingField(1, (3,), "0x0B", "Charging Port B resistor installed?", {0: "no", 1: "yes"}, "Read by 0x0F7C66 [C]"),
    CodingField(1, (4,), "0x0A", "Charging Port A resistor installed?", {0: "no", 1: "yes"}, "Read by 0x0F7C66 [C]"),
    CodingField(1, (5,), "0x09", "Port / CCS / AC feature flag (no VCDS label)", {}, "Inferred role [I]"),
    CodingField(1, (6, 7), "0x08", "Number of AC chargers", {}, "Not read [C]"),
    CodingField(2, (5, 6, 7), "0x0E", "Maximum Charging Current (AC)",
                {0: "6 A", 1: "10 A", 2: "13 A", 3: "16 A", 4: "32 A", 5: "63 A", 6: "not in LUT", 7: "not in LUT"},
                "LUT 0x09237F = [6, 10, 13, 16, 32, 63] A [C] matches VCDS [X]"),
    CodingField(2, (3,), "0x10", "Cover-lock actuator A", {}, "Cleared by --minimal-bench (Ian). Earlier note: Port 1 feature/sensor enable [I]"),
    CodingField(2, (2,), "0x11", "Cover-lock actuator B", {}, "Cleared by --minimal-bench (Ian). Earlier note: Port 2 feature/sensor enable [I]"),
    CodingField(2, (1,), "0x12", "Feature flag (no VCDS label)", {}, "Read by 0x0B5D1A [C]"),
    CodingField(3, (0,), "0x1A", "Charging cover lock detection (Port B)", {0: "off", 1: "on"},
                "Fault gate in 0x0F4B9C [C]. Setting 0 suppresses that port's DTCs."),
    CodingField(3, (1,), "0x19", "Charging cover lock detection (Port A)", {0: "off", 1: "on"},
                "Fault gate in 0x0F4B9C [C]. Setting 0 suppresses that port's DTCs."),
    CodingField(3, (2,), "0x18", "Plug-lock DC", {}, "Cleared by --minimal-bench (Ian). Earlier note: safety-relevant CCS / DC / lock config [I], ASIL"),
    CodingField(3, (3,), "0x17", "Charging manager option (no VCDS label)", {}, "Read by 0x17CC9C [C]"),
    CodingField(3, (5,), "0x15", "Plug-lock Port A", {}, "Cleared by --minimal-bench (Ian). Earlier note: safety-relevant CCS / DC / lock config [I], ASIL"),
    CodingField(4, (0,), "0x22", "Plug and Charge (PnC)", {}, "Cleared by --minimal-bench together with the CCS PLC bits (Ian)"),
    CodingField(4, (1,), "0x21", "Power Line Communication", {0: "off", 1: "on"}, "Read [C]"),
    CodingField(4, (3,), "0x1F", "400->800 V booster", {}, "Cleared by --minimal-bench (Ian). Earlier note: grid/PLC/lock option [I]"),
    CodingField(4, (4,), "0x1E", "Charge-port button (bit 4)", {}, "Cleared by --minimal-bench (Ian)"),
    CodingField(4, (5,), "0x1D", "Charge-port button (bit 5)", {}, "Cleared by --minimal-bench (Ian)"),
    CodingField(4, (6,), "0x1C", "Local HV interlock", {0: "disabled", 1: "enabled"},
                "[C]. Bench only: disabling removes the local HVIL check; the HVIL loop is a safety circuit."),
    CodingField(4, (7,), "0x1B", "Stimulus line installed", {}, "Cleared by --minimal-bench (Ian)"),
    CodingField(6, (5,), "0x2C", "Charge-port button (Byte 6 bit 5)", {}, "Cleared by --minimal-bench (Ian)"),
    CodingField(6, (6,), "0x2B", "Charge-port button (Byte 6 bit 6)", {}, "Cleared by --minimal-bench (Ian)"),
    CodingField(6, (7,), "0x2A", "Charge-port button (Byte 6 bit 7)", {}, "Cleared by --minimal-bench (Ian)"),
    CodingField(5, (0, 1), "0x29", "Variant coding 11 kW",
                {0: "Auto Coding", 1: "Stand-Alone", 2: "OBC1", 3: "OBC2"},
                "NOT read by Coding_GetOption in SW 1031 [C]; runtime variant byte is stored separately."),
    CodingField(6, (0,), "0x31", "DC China Port", {0: "no", 1: "yes"},
                "Read [C], but NOT the OBC1/OBC2 selector: OBC2 tables are chosen when runtime variant == 3. Leave the donor value."),
    CodingField(6, (1,), "0x30", "DC Combo Port", {0: "no", 1: "yes"}, "Read [C]"),
    CodingField(6, (2,), "0x2F", "Intelligent Charging Port installed (LIN Port)",
                {0: "direct H-bridge GPIO flap motor", 1: "LIN bus flap actuator"},
                "LIN vs GPIO flap in 0x0F71CC [C]. Set 0 only if no LIN flap is fitted."),
    CodingField(7, (0,), "0x39", "DC charge port location", {0: "Left", 1: "Right"},
                "Routing table in 0x0F5242 [C]. Match donor vehicle."),
    CodingField(8, tuple(range(8)), "0x3A..0x41", "Reserved (byte 8)", {}, "Unreferenced in SW 1031 [C]"),
    CodingField(9, tuple(range(8)), "0x42..0x49", "Reserved (byte 9)", {}, "Unreferenced in SW 1031 [C]"),
]

# Bits cleared by "ev-preset --minimal-bench" on OBC1 (Ian's bit list).
# Byte 6 Bit 0 and Byte 0 Bit 7 are deliberately NOT in this list.
OBC1_MINIMAL_BENCH_BITS = [
    (6, 2, "direct GPIO flap, clears LIN flap DTCs [C]"),
    (3, 1, "Port A cover-lock detection, suppresses DTCs in 0x000F4B9C [C]"),
    (3, 0, "Port B cover-lock detection, suppresses DTCs in 0x000F4B9C [C]"),
    (2, 3, "cover-lock actuator A"),
    (2, 2, "cover-lock actuator B"),
    (0, 3, "AC Port B"),
    (0, 6, "CCS PLC Port A"),
    (0, 5, "CCS PLC Port B"),
    (4, 1, "Power Line Communication"),
    (4, 0, "PnC"),
    (3, 5, "plug-lock Port A"),
    (3, 2, "plug-lock DC"),
    (1, 4, "Charging Port A resistor"),
    (1, 3, "Charging Port B resistor"),
    (4, 5, "charge-port button"),
    (4, 4, "charge-port button"),
    (6, 7, "charge-port button"),
    (6, 6, "charge-port button"),
    (6, 5, "charge-port button"),
    (4, 3, "400->800 V booster"),
    (4, 7, "stimulus line"),
]

# Adaptation DIDs listed in 05_CODING_OPTIONS.md section 3. Ian's document gives
# no lengths or value meanings for them. The lengths below were read from the
# OBC1 firmware DID table (Dcm DID info, 0x08884A, stride 10) so that writes can
# be length-checked; the meanings stay "not documented".
_OBC1_ADAPT = [
    AdaptationDid(0x0410, 1, "Production Mode flag (1 byte) [C]"),
    AdaptationDid(0x02CA, 2, "Charging/grid adaptation parameter (meaning not documented)"),
    AdaptationDid(0x02CB, 2, "Charging/grid adaptation parameter (meaning not documented)"),
    AdaptationDid(0x02D1, 1, "Charging/grid adaptation parameter (meaning not documented)"),
    AdaptationDid(0x04FC, 3, "Port / LED / plug-lock / timer adaptation (meaning not documented)"),
    AdaptationDid(0x04FE, 3, "Port / LED / plug-lock / timer adaptation (meaning not documented)"),
    AdaptationDid(0x0501, 14, "Port / LED / plug-lock / timer adaptation (meaning not documented)"),
    AdaptationDid(0x0506, 1, "Port / LED / plug-lock / timer adaptation (meaning not documented)"),
    AdaptationDid(0x0507, 1, "Port / LED / plug-lock / timer adaptation (meaning not documented)"),
    AdaptationDid(0x0508, 2, "Port / LED / plug-lock / timer adaptation (meaning not documented)"),
    AdaptationDid(0x0902, 2, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x09F3, 1, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x1DE8, 4, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x1DE9, 4, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x41D2, 2, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x484C, 30, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x484D, 1, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
    AdaptationDid(0x496D, 2, "Calibration / country / PLC / protocol priority adaptation (meaning not documented)"),
]

# Standard VAG identification DIDs. These are present and readable in the OBC1
# firmware DID table. 0xF190 (VIN) is not in that table, so it is not listed.
_OBC1_IDENT = [
    (0xF187, "VW spare part number"),
    (0xF189, "VW application software version"),
    (0xF191, "VW ECU hardware number"),
    (0xF1A3, "VW ECU hardware version"),
    (0xF197, "System name"),
    (0xF19E, "ASAM ODX file identifier"),
    (0xF1A2, "ASAM ODX file version"),
    (0xF186, "Active diagnostic session"),
    (0xF18C, "ECU serial number"),
    (0xF17C, "VW FAZIT identification string"),
    (0xF1A0, "VW data set number"),
    (0x0600, "Long Coding (10 bytes)"),
]

_OBC1_LIMITS = {
    # 03_LIMITS_AND_SENSORS.md section 2
    "hv_envelope": Limit("HVDC operating envelope (400 V MLBevo pack)", 220, 470, "V", "[I]",
                         "Exact C2000 DSP OV/UV trip thresholds are unverified [U]."),
    "dc_current": Limit("HVDC output current, 11 kW max", 0, 32, "A", "[I]",
                        "03 says 11 kW max is about 28-32 A DC."),
    "bms_voltage_signal": Limit("0x191 BMS_IstSpannung signal range", 0, 1023.5, "V", "[C]", ""),
    "kl30": Limit("12 V supply (KL30) DTC window", 9.0, 17.0, "V", "[C]", ""),
}
_OBC1_AC_CURRENT_LUT = [6, 10, 13, 16, 32, 63]   # [C]

OBC1 = ChargerProfile(
    key="obc1",
    name="VW/Audi MLBevo 11 kW OBC1 (5QE915684A / 5QE915684B, SW 1031)",
    part_numbers=("5QE915684A", "5QE915684B"),
    power_kw=11.0,
    ready=True,
    dbc_path=os.path.join(HERE, "dbc", "vw_mlbevo_5qe915684a_11kw_obc1.dbc"),
    ids=_OBC1_IDS,
    periods_ms=_OBC1_PERIODS,
    e2e_data_ids=_OBC1_E2E,
    e2e_checked_by_obc=_OBC1_E2E_CHECKED,
    coding_fields=_OBC1_CODING,
    adaptations=_OBC1_ADAPT,
    ident_dids=_OBC1_IDENT,
    limits=_OBC1_LIMITS,
    notes=[
        "No immobiliser, Component Protection, SFD or SecOC gate on SW 1031 [C] (01_IMMOBILISER_CHECK.md).",
        "Writing DID 0x0600 needs extended session 0x10 03 and VAG 0x27 Security Access [C] (05). "
        "Use --login, --login-code or --security-key for 0x27.",
        "0x564 bits 44..45 is LAD_Status_Spgfreiheit (HV voltage-free status) [X]; the earlier HVIL meaning is not confirmed.",
        "Live CCS contactor-close sequencing is still unverified [U].",
    ],
)
OBC1.ac_current_lut = _OBC1_AC_CURRENT_LUT

# ---------------------------------------------------------------------------
# OBC2 - 5QE915684, SW 0089 (dual-box 22 kW system, secondary 11 kW AC slave)
# Source: /workspace/ian_vw_mlbevo_obc2/deliverables/ (read-only)
# ---------------------------------------------------------------------------

_OBC2_E2E = {
    0x12DD5490: bytes.fromhex("4852a7e6832b8cfb7b645850bcb30f9c"),  # LAD2_01 TX [C]
    0x12DD5493: bytes.fromhex("747e45e83cd0131f4e3a880b7dd26dab"),  # LAD_05 RX, E2E required [C]
    0x503:      bytes.fromhex("edd69663a512d59a1e0d24cd8ca62f41"),  # HVK_01 RX [C]
    0x040:      bytes([0x40] * 16),                               # Airbag_01 RX [C]
    0x564:      bytes([0x24] * 16),                               # LAD_01 RX (OBC1 status mirror) [C]
}

_OBC2_IDS = {
    # bench / master -> OBC2
    "lad05":   0x12DD5493,   # LAD_05: enable, AC phase limits, max HV voltage, E2E
    "lad04":   0x12DD5492,   # LAD_04: per-path HV current targets, no E2E
    "nm":      0x1B000044,   # NM, any 0x1B0000xx matching mask 0xFB0000FF keeps OBC2 awake
    "kl15":    0x3C0,        # Klemmen_Status_01, DLC 4
    "airbag":  0x040,        # Airbag_01, E2E 0x40
    "hvk":     0x503,        # HVK_01, E2E
    "bms01":   0x191,        # BMS_01 (optional supporting frame)
    "lad01":   0x564,        # LAD_01 (OBC1 status mirror, optional)
    # OBC2 -> bench
    "lad2_01": 0x12DD5490,
    "lad2_02": 0x12DD5494,
    "lad2_03": 0x12DD5495,
    "lad2_faults": 0x1A555440,
    "kn2":     0x17F000C6,
    "nm_obc2": 0x1B0000C6,
}

# Periods ms from 02_BENCH_CAN_SPEC.md: LAD_05/LAD_04/LAD2_0x 100 ms, NM 200-500 ms,
# 0x3C0 100 ms, 0x040 40 ms, 0x503 100 ms, 0x191 20 ms.
_OBC2_PERIODS = {
    0x12DD5493: 100, 0x12DD5492: 100, 0x1B000044: 500, 0x3C0: 100, 0x040: 40,
    0x503: 100, 0x191: 20, 0x564: 100,
    0x12DD5490: 100, 0x12DD5494: 100, 0x12DD5495: 100, 0x1A555440: 500,
}

# Long Coding bit map from 03_CODING_AND_ADAPTATIONS.md section 2.
# Labels come from 5QE-915-684-AD.xpl.txt [X].
_OBC2_CODING = [
    CodingField(0, (0,), "-", "CP standard", {0: "SAE", 1: "IEC"}, "OBC1 / Stand-Alone only [X]"),
    CodingField(0, (1,), "-", "Vehicle Type", {0: "Hybrid", 1: "EV"}, "VCDS says set 1 for EV [X]"),
    CodingField(0, (2,), "-", "20 kW charger installed", {0: "no", 1: "yes"}, "Dual-OBC flag [X]"),
    CodingField(0, (3,), "-", "AC Charging Port B", {}, "OBC1 port config [X]"),
    CodingField(0, (4,), "-", "AC Charging Port A", {}, "OBC1 port config [X]"),
    CodingField(0, (5,), "-", "PLC Charging Port B", {}, "OBC1 CCS PLC [X]"),
    CodingField(0, (6,), "-", "PLC Charging Port A", {}, "OBC1 CCS PLC [X]"),
    CodingField(0, (7,), "-", "DC Charging - CHAdeMO", {}),
    CodingField(1, (0, 1), "-", "Country", {0: "EU", 1: "NA", 2: "China", 3: "RoW"}, "VCDS: 00 for EU 3-phase [X]"),
    CodingField(1, (2,), "-", "HV Activation Auxiliary Contactor", {}),
    CodingField(1, (3,), "-", "Charging Port B Resistor Installed", {}),
    CodingField(1, (4,), "-", "Charging Port A Resistor Installed", {}),
    CodingField(1, (5,), "-", "AWC (Wireless Charging) installed", {}, "VCDS: 0 [X]"),
    CodingField(1, (6, 7), "-", "Number of AC chargers", {0: "None", 1: "1", 2: "2", 3: "3"}),
    CodingField(2, (0,), "-", "MOD", {}),
    CodingField(2, (1,), "-", "Sub-Grid", {}),
    CodingField(2, (2,), "-", "Cover Lock B", {}),
    CodingField(2, (3,), "-", "Cover Lock A", {}),
    CodingField(2, (4,), "-", "HV DC readback", {}),
    CodingField(2, (5, 6, 7), "-", "Max Charging Current",
                {0: "6 A", 1: "10 A", 2: "13 A", 3: "16 A", 4: "32 A", 5: "63 A", 6: "not listed", 7: "REJECTED by FW"},
                "Firmware validation 0x156B2A: (byte[2] >> 5) < 7, so 0b111 is rejected [C]"),
    CodingField(3, (0,), "-", "Cover lock detect B", {}),
    CodingField(3, (1,), "-", "Cover lock detect A", {}),
    CodingField(3, (2,), "-", "DC plug lock", {}),
    CodingField(3, (3,), "-", "iWWT", {}),
    CodingField(3, (4,), "-", "Lock switch type", {}),
    CodingField(3, (5,), "-", "Plug lock A", {}),
    CodingField(3, (6, 7), "-", "Brand", {0: "VW", 1: "Audi", 2: "Porsche", 3: "Other"}),
    CodingField(4, (0,), "-", "PnC", {}),
    CodingField(4, (1,), "-", "PLC", {}),
    CodingField(4, (2,), "-", "Clear err mem", {}),
    CodingField(4, (3,), "-", "400->800 V booster", {}),
    CodingField(4, (4,), "-", "Buttons (bit 4)", {}),
    CodingField(4, (5,), "-", "Buttons (bit 5)", {}),
    CodingField(4, (6,), "-", "Local HV Interlock (HVIL)", {0: "disabled", 1: "enabled"},
                "Disabling removes local HVIL fault if loop is open [I]. Bench use only."),
    CodingField(4, (7,), "-", "Stimulus line installed", {}),
    CodingField(5, (0, 1), "-", "Variant Coding 11 kW",
                {0: "Auto Coding", 1: "Stand-Alone", 2: "OBC1", 3: "OBC2"},
                "Listed as controlling the OBC1/Stand-Alone vs OBC2 role [X]. NOTE: the OBC1 SW 1031 "
                "analysis found this field is not read by Coding_GetOption; treat role selection as unverified [U]."),
    CodingField(5, (2,), "-", "Parking Heater", {}),
    CodingField(5, (3,), "-", "Kessy", {}),
    CodingField(5, (4,), "-", "Diag resistor", {}),
    CodingField(5, (5,), "-", "LEDs (bit 5)", {}),
    CodingField(5, (6,), "-", "LEDs (bit 6)", {}),
    CodingField(5, (7,), "-", "LEDs (bit 7)", {}),
    CodingField(6, tuple(range(8)), "-", "Byte 6: DC China/Combo ports, LIN port, DC Port B/A install, Port B buttons", {}),
    CodingField(7, (0,), "-", "DC Charge Port Install Location", {0: "Left", 1: "Right"}),
    CodingField(8, tuple(range(8)), "-", "Reserved (byte 8)", {}),
    CodingField(9, tuple(range(8)), "-", "Reserved (byte 9)", {}),
]

# Writable adaptation DIDs from 03 section 3 [C]. Lengths read from the OBC2
# firmware DID info table (0x04576C, stride 10). Meanings are not documented.
_OBC2_ADAPT = [
    AdaptationDid(d, n, "Adaptation / parameter DID (meaning not documented)")
    for d, n in [(0x0410, 1), (0x02CA, 2), (0x02CB, 2), (0x02D1, 1), (0x04FC, 3), (0x04FE, 3),
                 (0x0506, 1), (0x0507, 1), (0x0508, 2), (0x0902, 2), (0x09F3, 1), (0x1DE8, 4),
                 (0x1DE9, 4), (0x41D2, 2), (0x484D, 1), (0x496D, 2), (0xFDB0, 96)]
]

_OBC2_IDENT = [
    (0xF187, "VW spare part number"),
    (0xF189, "VW application software version"),
    (0xF191, "VW ECU hardware number"),
    (0xF197, "System name"),
    (0xF19E, "ASAM ODX file identifier"),
    (0xF190, "VIN"),
    (0x0600, "Long Coding (10 bytes)"),
]

_OBC2_LIMITS = {
    # 04_LIMITS_SENSORS_AND_AUDIT.md section 1
    "hv_envelope": Limit("HV DC output, 400 V class pack", 250, 450, "V", "[I]",
                         "Signal range is 0..1021 V [C]/[X]."),
    "dc_current": Limit("Total HV DC current, 3 paths x ~9.5 A", 0, 28.5, "A", "[I]",
                        "Each path signal range is 0..25.3 A [C]/[X]."),
    "path_current": Limit("HV DC current per path", 0, 25.3, "A", "[C]/[X]", ""),
    "ac_phase_current": Limit("AC current per phase", 0, 16, "A", "[I]",
                              "16 A RMS per phase is the EU 11 kW nominal; signal range 0..102.1 A."),
}

OBC2 = ChargerProfile(
    key="obc2",
    name="VW/Audi MLBevo 22 kW dual-box secondary charger OBC2 (5QE915684, SW 0089)",
    part_numbers=("5QE915684",),
    power_kw=11.0,
    ready=True,
    dbc_path=os.path.join(HERE, "dbc", "MLBevo_OBC2_5QE915684.dbc"),
    uds_request_id=0x17FC00C6,
    uds_response_id=0x17FE00C6,
    ids=_OBC2_IDS,
    periods_ms=_OBC2_PERIODS,
    e2e_data_ids=_OBC2_E2E,
    e2e_checked_by_obc={0x12DD5493: True, 0x503: True, 0x040: True},
    coding_fields=_OBC2_CODING,
    adaptations=_OBC2_ADAPT,
    ident_dids=_OBC2_IDENT,
    limits=_OBC2_LIMITS,
    notes=[
        "OBC2 is a pure CAN-controlled 3-phase AC slave with no CP/PP/flap/PLC connection [X]. No CCS.",
        "UDS uses 29-bit ISO-TP: request 0x17FC00C6, response 0x17FE00C6 [C].",
        "No immobiliser, Component Protection, SecOC or SFD gate [C] (01_IMMOBILISER_CHECK.md).",
        "Firmware rejects Long Coding writes where (byte[2] >> 5) == 7 [C].",
        "Use --login, --login-code or --security-key for 0x27.",
    ],
)
OBC2.ac_current_lut = [6, 10, 13, 16, 32, 63]
OBC2.supports_ccs = False
OBC2.bench_kind = "obc2"
OBC2.coding_write_note = ("The tool enters extended session 0x10 03 and does 0x27 Security Access only with --login, --login-code or --security-key. "
                          "Firmware rejects codings with (byte[2] >> 5) == 7 [C].")


def obc2_coding_valid(coding: bytes) -> bool:
    """OBC2 firmware rule DID_0600_Validate_156B2A: (buf[2] >> 5) < 7 [C]."""
    return (coding[2] >> 5) < 7


PROFILES = {"obc1": OBC1, "obc2": OBC2}


def get_profile(key: str) -> ChargerProfile:
    key = key.lower()
    if key not in PROFILES:
        raise KeyError(f"Unknown profile '{key}'. Known: {', '.join(PROFILES)}")
    p = PROFILES[key]
    if not p.ready:
        raise RuntimeError(f"Profile '{key}' ({p.name}) is a placeholder until its RE deliverables are finished.")
    return p


# ---------------------------------------------------------------------------
# Minimal DBC reader (no external packages needed)
# ---------------------------------------------------------------------------

@dataclass
class Signal:
    name: str
    start: int
    length: int
    little_endian: bool
    signed: bool
    factor: float
    offset: float
    minimum: float
    maximum: float
    unit: str
    values: dict = field(default_factory=dict)   # raw -> text


@dataclass
class Message:
    dbc_id: int
    can_id: int
    extended: bool
    name: str
    dlc: int
    sender: str
    cycle_ms: int = 0
    signals: dict = field(default_factory=dict)


_BO = re.compile(r"^BO_\s+(\d+)\s+(\w+)\s*:\s*(\d+)\s+(\w+)")
_SG = re.compile(
    r"^\s+SG_\s+(\w+)\s*(?:[Mm]\w*)?\s*:\s*(\d+)\|(\d+)@([01])([+-])\s*"
    r"\(([\d.eE+-]+),\s*([\d.eE+-]+)\)\s*\[([\d.eE+-]+)\|([\d.eE+-]+)\]\s*\"([^\"]*)\"")
_VAL = re.compile(r'^VAL_\s+(\d+)\s+(\w+)\s+(.*);')
_CYCLE = re.compile(r'^BA_\s+"GenMsgCycleTime"\s+BO_\s+(\d+)\s+(\d+)')


class DbcDatabase:
    """Holds the messages of one DBC file, keyed by real CAN ID."""

    def __init__(self):
        self.messages = {}      # can_id -> Message
        self.by_name = {}

    def message(self, can_id):
        return self.messages.get(can_id)


def load_dbc(path: str) -> DbcDatabase:
    db = DbcDatabase()
    current = None
    by_dbc_id = {}
    with open(path, "r", encoding="latin-1") as fh:
        for line in fh:
            m = _BO.match(line)
            if m:
                dbc_id = int(m.group(1))
                ext = bool(dbc_id & 0x80000000)
                can_id = dbc_id & 0x1FFFFFFF
                current = Message(dbc_id, can_id, ext, m.group(2), int(m.group(3)), m.group(4))
                db.messages[can_id] = current
                db.by_name[current.name] = current
                by_dbc_id[dbc_id] = current
                continue
            m = _SG.match(line)
            if m and current is not None:
                s = Signal(
                    name=m.group(1), start=int(m.group(2)), length=int(m.group(3)),
                    little_endian=(m.group(4) == "1"), signed=(m.group(5) == "-"),
                    factor=float(m.group(6)), offset=float(m.group(7)),
                    minimum=float(m.group(8)), maximum=float(m.group(9)), unit=m.group(10))
                current.signals[s.name] = s
                continue
            m = _CYCLE.match(line)
            if m and int(m.group(1)) in by_dbc_id:
                by_dbc_id[int(m.group(1))].cycle_ms = int(m.group(2))
                continue
            m = _VAL.match(line)
            if m and int(m.group(1)) in by_dbc_id:
                msg = by_dbc_id[int(m.group(1))]
                sig = msg.signals.get(m.group(2))
                if sig is not None:
                    for raw, text in re.findall(r'(-?\d+)\s+"([^"]*)"', m.group(3)):
                        sig.values[int(raw)] = text
    return db


def _raw_get(data: bytes, sig: Signal) -> int:
    if not sig.little_endian:
        raise NotImplementedError("Only Intel (@1) signals are used in the MLBevo DBC")
    whole = int.from_bytes(data.ljust(8, b"\x00"), "little")
    v = (whole >> sig.start) & ((1 << sig.length) - 1)
    if sig.signed and v & (1 << (sig.length - 1)):
        v -= 1 << sig.length
    return v


def _raw_set(data: bytearray, sig: Signal, raw: int) -> None:
    if not sig.little_endian:
        raise NotImplementedError("Only Intel (@1) signals are used in the MLBevo DBC")
    mask = (1 << sig.length) - 1
    whole = int.from_bytes(data.ljust(8, b"\x00"), "little")
    whole &= ~(mask << sig.start) & ((1 << 64) - 1)
    whole |= (raw & mask) << sig.start
    data[:] = whole.to_bytes(8, "little")[:len(data)]


def decode_message(msg: Message, data: bytes) -> dict:
    """Return {signal: {"raw": int, "value": float, "text": str|None}}."""
    out = {}
    for s in msg.signals.values():
        raw = _raw_get(data, s)
        out[s.name] = {"raw": raw, "value": raw * s.factor + s.offset, "text": s.values.get(raw)}
    return out


def encode_message(msg: Message, physical: dict, base: bytes = None) -> bytes:
    """Build a payload from {signal: physical_value}. Signals not given stay as in base (or 0)."""
    data = bytearray(base if base is not None else bytes(msg.dlc))
    if len(data) < msg.dlc:
        data.extend(bytes(msg.dlc - len(data)))
    for name, value in physical.items():
        s = msg.signals[name]
        raw = int(round((value - s.offset) / s.factor))
        _raw_set(data, s, raw)
    return bytes(data)


def set_raw(msg: Message, data: bytes, name: str, raw: int) -> bytes:
    d = bytearray(data)
    _raw_set(d, msg.signals[name], raw)
    return bytes(d)
