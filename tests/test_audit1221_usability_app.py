"""Code audit 2026-12-21, group usability-app: the suggestions for a held part (U3), "no paid reads" as its own setting
(U4), `review --part` (U13), a mistyped key name (U12), two boards without a workspace (U10), the web page's BOM table
(U14, U16).  Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_usability_app"""
import contextlib, io, json, re
from pathlib import Path
from unittest import mock

from tests.fixtures_lite import lite

ROOT = Path(__file__).resolve().parent.parent


def _run(fn, *a, **k):
    """(exit code, stdout, stderr) of a command's main()."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = fn(*a, **k)
        except SystemExit as e:
            rc = e.code
            if isinstance(rc, str):                          # sys.exit("text"): Python prints it and exits 1
                err.write(rc + "\n")
                rc = 1
    return rc, out.getvalue(), err.getvalue()


# ------------------------------------------------------------------ U3: suggestions for a held part
# real KiCad names (kicad-symbols / kicad-footprints, index of 2026-12): the wrong ones the audit saw first, and the
# right ones next to them
SYMBOLS = {"Sensor_Audio": ["ICS-43434"], "Simulation_SPICE": ["IBIS_DRIVER"], "power": ["+3.3V"],
           "Device": ["R_Shunt", "LED", "LED_Series", "LED_Series_Pad", "D_TVS", "D_Schottky", "D_Dual_Series_ACK", "Crystal",
                      "Crystal_GND24", "Battery_Cell"],
           "Driver_Motor": ["DRV8308"], "Reference_Voltage": ["TL431DBZ", "TL432DBV", "TL432DBZ"],
           "Regulator_Linear": ["LM317L_SOT-89", "LM317_SOT-223", "ME6211C33M5", "L7812"], "Auxiliary_Items": ["Power_Supply"],
           "Battery_Management": ["MCP73831-2-OT", "MCP73831-2-MC", "TP4056-42-ESOP8"], "Power_Management": ["LM74700"],
           "Transistor_BJT": ["BC556"], "Transistor_FET": ["IRFS4115", "Q_NMOS_GSD"], "Sensor_Optical": ["BP104-SMD"],
           "Connector": ["TestPoint", "Conn_ARM_SWD_TagConnect_TC2030", "USB_A", "USB_B", "USB_C_Receptacle_USB2.0_16P",
                         "USB_C_Receptacle_PowerOnly_6P"],
           "MCU_ST_STM32F1": ["STM32F103C8Tx", "STM32F107VCTx"], "Switch": ["SW_Push"]}
FOOTPRINTS = {"Diode_SMD": ["D_SMC", "D_SMC_Handsoldering", "D_SMA", "D_PowerDI-5", "D_SOD-123"], "Diode_THT": ["D_DO-41_SOD81_P10.16mm_Horizontal"],
              "Fuse": ["Fuseholder_Littelfuse_100_series_5x20mm"], "Resistor_SMD": ["R_Shunt_Ohmite_LVK12", "R_0603_1608Metric"],
              "Capacitor_SMD": ["C_0603_1608Metric"], "LED_SMD": ["LED_0603_1608Metric"],
              "Symbol": ["Symbol_HighVoltage_Triangle_6x6mm_Copper"],
              "Package_TO_SOT_SMD": ["SOT-23", "SOT-23-5", "SOT-89-3", "SOT-723"], "Package_SO": ["TI_SO-PowerPAD-8", "SOIC-8_3.9x4.9mm_P1.27mm",
              "SOIC-16_3.9x9.9mm_P1.27mm", "HTSSOP-56-1EP_6.1x14mm_P0.5mm_EP3.61x6.35mm"],
              "Inductor_SMD": ["L_Bourns_SRN6045TA", "L_Bourns_SRP5030T", "L_0603_1608Metric"],
              "Connector_USB": ["USB_C_Receptacle_GCT_USB4110", "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal"],
              "Connector_JST": ["JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical"],
              "Crystal": ["Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm", "Crystal_SMD_3225-4Pin_3.2x2.5mm"]}


def _sources(tmp_path):
    from ecadlib import librarian as L, resolve as R
    names = lambda libs: {n: [lib] for lib, ns in libs.items() for n in ns}
    f = Path(tmp_path) / "cache" / "kicad_library_index.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"built": "2026-12-01", "symbols": names(SYMBOLS), "footprints": names(FOOTPRINTS)}))
    src = R.Sources(f.parent, (), offline=True)
    src._kicad = L.KiCadLibrary(src.http, f)
    return src


def _held(name, folder, desc="", mpn="", value="", fp="", source=None):
    pars = [{"name": n, "value": v} for n, v in (("Manufacturer Part Number", mpn), ("Value", value)) if v]
    return {"name": name, "folder": f"Components/{folder}", "description": desc, "comment": "", "parameters": pars, "cleared": [],
            "symbol": {"ref": name, "file": None}, "footprint": {"ref": fp or name, "file": None}, "status": "held",
            "source": dict({"symbol": None, "footprint": None}, **(source or {})),
            "librarian": {"tried": [], "review": [], "notes": []}, "hold_reasons": ["files: no symbol model (.SchLib)"]}


def _offered(src, it, kind):
    from ecadlib import resolve as R
    s = R._name_scores(it, kind, src)
    return [cid.replace("kicad:", "") for cid, _ in sorted(s.items(), key=lambda kv: (-kv[1][0], len(kv[0]), kv[0]))
            if not cid.startswith("spec:")]                      # (ecadlib's own copy of a land)


@lite
def test_u3_no_microphone_for_the_word_ics_and_no_suggestion_on_loose_words(tmp_path):
    """The folder "ICs" matched ICS-43434, a microphone: the first symbol for 146 of 219 held ICs of real BOMs."""
    src = _sources(tmp_path)
    for it in (_held("DRV8301DCAR", "ICs", "3-Phase Gate Driver with Buck & Shunt Amps, HTSSOP-56", "DRV8301DCAR", fp="HTSSOP-56"),
               _held("IRFS7530TRL7PP", "ICs", "60V N-Channel Power MOSFET, 1.15mΩ, D2PAK-7", "IRFS7530TRL7PP", fp="D2PAK-7"),
               _held("LMX2582", "ICs", "", "LMX2582"),
               _held("TS-1002S-05026C", "Misc", "Tactile Switch, SPST, SMD, 6x6x5mm", "TS-1002S-05026C", fp="SW_4P_SMD")):
        assert _offered(src, it, "symbol") == [], (it["name"], _offered(src, it, "symbol"))


@lite
def test_u3_a_reference_gets_its_own_series_not_a_regulator(tmp_path):
    src = _sources(tmp_path)
    got = _offered(src, _held("TL432BQ", "ICs", "Adjustable shunt voltage regulator 2.495V SOT-23", "TL432BQDBZR", fp="SOT-23"), "symbol")
    assert got[0] == "Reference_Voltage:TL432DBZ", got
    assert not [c for c in got if not c.startswith("Reference_Voltage:TL432")], got      # TL431 is another part


@lite
def test_u3_a_tvs_diode_is_no_led_and_no_fuse_holder(tmp_path):
    """The audit's SMCJ43A: symbol 1 was LED_Series, footprint 1 a 5x20 mm fuse holder (both 2 pins: "fits"), and the
    part was ready after two key presses."""
    src = _sources(tmp_path)
    it = _held("SMCJ43A", "Misc", "TVS Diode, 43V, SMC", "SMCJ43A", "SMCJ43A", fp="TVS_Diode_SMCJSeries_LTF")
    assert not [c for c in _offered(src, it, "symbol") if "LED" in c or "Dual" in c], _offered(src, it, "symbol")
    fps = _offered(src, it, "footprint")
    assert not [c for c in fps if "Fuse" in c or "PowerDI" in c], fps
    assert set(fps) == {"Diode_SMD:D_SMC", "Diode_SMD:D_SMC_Handsoldering"}, fps       # the package it names


@lite
def test_u3_the_right_symbol_is_still_offered_first(tmp_path):
    src = _sources(tmp_path)
    for it, want in (
            (_held("BC556", "Transistors", "", value="BC556", fp="TO-92_Inline"), "Transistor_BJT:BC556"),    # a BOM without
            (_held("L7812CV", "ICs", "", value="L7812CV", fp="TO220"), "Regulator_Linear:L7812"),     # a part number column
            (_held("LM74700QDBVRQ1", "ICs", "", value="LM74700QDBVRQ1", fp="SOT-23-6"), "Power_Management:LM74700"),
            (_held("MCP73831T-2ACI/OT", "ICs", "", "MCP73831T-2ACI/OT", fp="SOT-23-5"), "Battery_Management:MCP73831-2-OT"),
            (_held("TP4056", "ICs", "", value="TP4056", fp="ESOP-8"), "Battery_Management:TP4056-42-ESOP8"),
            (_held("STM32F103C8T6", "ICs", "", "STM32F103C8T6", fp="LQFP-48"), "MCU_ST_STM32F1:STM32F103C8Tx"),
            (_held("TESTPOINT", "Misc", "", value="TESTPOINT", fp="TP"), "Connector:TestPoint"),              # parts with no
            (_held("USB_B", "Connectors", "", value="USB_B", fp="BMM-USB"), "Connector:USB_B"),               # part number:
            (_held("Y1", "Crystals", "25MHz Crystal", fp="Y1"), "Device:Crystal"),                            # named by their
            (_held("D3", "Diodes", "Schottky diode 40V 2A", fp="D3"), "Device:D_Schottky")):                  # own words
        got = _offered(src, it, "symbol")
        assert got[:1] == [want], (it["name"], got)
    assert "Connector:USB_A" not in _offered(src, _held("USB_B", "Connectors", "", value="USB_B"), "symbol")
    assert _offered(src, _held("STM32F103C8T6", "ICs", "", "STM32F103C8T6"), "symbol") == ["MCU_ST_STM32F1:STM32F103C8Tx"]


@lite
def test_u3_footprints_by_series_and_package_in_the_parts_own_class(tmp_path):
    src = _sources(tmp_path)
    for it, want in (
            (_held("USB4110-GF-A", "Connectors", "", "USB4110-GF-A"), {"Connector_USB:USB_C_Receptacle_GCT_USB4110"}),
            (_held("IND-33uH", "Inductors", "Inductor (SMD)", value="33uH 2.5A", fp="SRN6045TA_SMD_Inductor"), {"Inductor_SMD:L_Bourns_SRN6045TA"}),
            (_held("B2B-PH-K-S", "Connectors", "", value="B2B-PH-K-S", fp="CONN-TH_B2B-PH-K-S"), {"Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical"}),
            (_held("ABM8-25.000MHZ-B2-T", "Crystals", "", "ABM8-25.000MHZ-B2-T"), {"Crystal:Crystal_SMD_Abracon_ABM8G-4Pin_3.2x2.5mm"}),
            (_held("RZM002P02T2L", "Transistors", "Pch -20V Small Signal MOSFET", value="RZM002P02T2L", fp="ROHM_SOT-723"), {"Package_TO_SOT_SMD:SOT-723"}),
            (_held("LM358DR", "ICs", "Dual op amp, SOIC-8", "LM358DR"), {"Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"}),
            (_held("CAP-1uF", "Capacitors", "CAP CER 1uF 0603 X5R", value="1uF"), {"Capacitor_SMD:C_0603_1608Metric"})):
        assert set(_offered(src, it, "footprint")) == want, (it["name"], _offered(src, it, "footprint"))
    # "voltage" put a warning sign on a regulator, "power" a diode land on a MOSFET
    it = _held("ME6211A33PG-N", "ICs", "3.3V LDO Voltage Regulator, SOT-89-3", "ME6211A33PG-N")
    assert set(_offered(src, it, "footprint")) == {"Package_TO_SOT_SMD:SOT-89-3"}, _offered(src, it, "footprint")
    it = _held("IRFS7530TRL7PP", "ICs", "60V N-Channel Power MOSFET, 1.15mΩ, D2PAK-7", "IRFS7530TRL7PP")
    assert _offered(src, it, "footprint") == [], _offered(src, it, "footprint")


@lite
def test_u3_every_suggestion_says_its_evidence(tmp_path):
    from ecadlib import resolve as R
    src = _sources(tmp_path)
    s = R._name_scores(_held("MCP73831T-2ACI/OT", "ICs", "", "MCP73831T-2ACI/OT"), "symbol", src)
    assert any("series MCP73831" in w for w in s["kicad:Battery_Management:MCP73831-2-OT"][1]), s
    s = R._name_scores(_held("LM358DR", "ICs", "Dual op amp, SOIC-8", "LM358DR"), "footprint", src)
    assert any("package SOIC8" in w for w in s["kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"][1]), s


@lite
def test_u3_review_says_no_good_candidate_and_same_pin_count(tmp_path):
    from ecadlib import resolve as R, review_cli as RV
    from tests import test_resolve as TR
    plan, src = TR.make_plan(tmp_path / "lib")
    items = json.loads(plan.read_text())
    items.append(_held("DRV8301DCAR", "ICs", "3-Phase Gate Driver with Buck & Shunt Amps, HTSSOP-56", "DRV8301DCAR", fp="HTSSOP-56"))
    plan.write_text(json.dumps(items))
    with mock.patch.object(R, "Sources", lambda *a, **k: src):
        rc, out, err = _run(RV.main, [str(plan), "--yes"])
        assert "same pin count" in out and "fits" not in out, out
        assert "the same pin" in out or "part number" in out.split("DRV8301DCAR")[0], out          # each with its evidence
        card = out.split("DRV8301DCAR", 1)[1]
        assert "No good symbol candidate" in card and "datasheet" in card and "part number" in card, card
        with mock.patch.object(R, "CachedHTTP", lambda *a, **k: src.http):
            rc, out, err = _run(R.main, [str(plan), "--part", "DRV8301DCAR", "list"])
        assert rc == 0 and "No good symbol candidate" in out and "No good footprint candidate" in out, out


def test_u3_the_web_page_does_not_call_an_equal_pin_count_a_match():
    page = (ROOT / "ecadlib" / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    pick = page[page.index("function showCandidates"):page.index('$("#pickkind").addEventListener')]
    assert "<th>Match</th>" not in pick and "same pin count" in pick, pick
