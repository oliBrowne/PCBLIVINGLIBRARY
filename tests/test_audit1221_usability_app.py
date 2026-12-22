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


# names that went missing or became wrong with the first rule (review 2026-12-22)
MORE_SYMBOLS = {**SYMBOLS, "Diode": ["1N4148"], "Interface_USB": ["FT231XS", "FT2232D"], "Diode_2": ["BAV19", "BAV199DW"],
                "Connector_Generic": ["Conn_01x02"], "Switch_2": ["SW_DIP_x04"], "Connector_2": ["USB_B_Micro"]}
MORE_FOOTPRINTS = {**FOOTPRINTS,
                   "Package_DFN_QFN": ["QFN-20-1EP_3x3mm_P0.4mm_EP1.65x1.65mm", "QFN-20-1EP_3x3mm_P0.45mm_EP1.6x1.6mm"],
                   "Connector_PinHeader_2.54mm": ["PinHeader_1x04_P2.54mm_Vertical", "PinHeader_1x40_P2.54mm_Vertical"],
                   "TerminalBlock": ["TerminalBlock_MetzConnect_Type067_RT01904HDWC_1x04_P10.00mm_Horizontal"]}


@lite
def test_u3_what_the_bom_names_is_offered_and_a_letter_or_a_size_is_no_evidence(tmp_path):
    with mock.patch.dict(SYMBOLS, MORE_SYMBOLS), mock.patch.dict(FOOTPRINTS, MORE_FOOTPRINTS):
        src = _sources(tmp_path)

        def first(kind, name="X1", folder="ICs", **k):
            return next(iter(_offered(src, _held(name, folder, **k), kind)), None)
        s, f = (lambda **k: first("symbol", **k)), (lambda **k: first("footprint", **k))
        assert s(mpn="895-FT231XS-R", value="FT231XS") == "Interface_USB:FT231XS"         # the Value, beside an order code
        assert s(mpn="FTDI: FT2232D") == "Interface_USB:FT2232D"                          # the maker in front
        assert s(value="1n4148", folder="Diodes") == "Diode:1N4148"                       # no 1.4 nF
        assert s(value="BAV199", folder="Diodes") != "Diode_2:BAV19"                      # a number is never cut
        assert s(mpn="219-4MST", value="SW_DIP_x04", folder="Misc") == "Switch_2:SW_DIP_x04"
        assert s(value="CONN_01X02", folder="Connectors", fp="Pin_Header_1x02") == "Connector_Generic:Conn_01x02"
        for mpn in ("USB4110-GF-A", "UBF31-0171"):                                        # its last letter is no USB A
            assert s(mpn=mpn, desc="USB-C 5V 3A", folder="Connectors") in ("Connector:USB_C_Receptacle_USB2.0_16P", None), mpn
        assert s(mpn="10118194-0001LF", desc="Micro-B USB jack", folder="Connectors") == "Connector_2:USB_B_Micro"
        for text in ("Crystal_SMD_3225-4Pin_3.2x2.5mm_custom", "Crystal SMD 3225-4Pin 3.2x2.5mm", "Crystal_SMD_3225-4Pin_3.2x2.5mm`"):
            assert f(value="25MHz", folder="Crystals", fp=text) == "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", text
        assert f(fp="QFN-20-1EP_3x3mm_P0.4mm_EP1.65x1.65mm_custom").endswith("P0.4mm_EP1.65x1.65mm")
        assert f(value="U", fp="HTSSOP-56-1EP_6.1x14mm_P0.4mm") is None                   # another pitch
        assert f(value="Header 1x4", desc="2.54 mm", folder="Connectors").endswith("PinHeader_1x04_P2.54mm_Vertical")
        assert "MetzConnect" not in str(f(mpn="USB-31C-F-16P", desc="USB TYPE C 12+4P", folder="Connectors"))


@lite
def test_u3_a_symbol_named_in_another_script_stops_no_suggestion(tmp_path):
    """Review 6 (A, F2): a symbol of the person's own library whose name has no Latin letter or digit was an IndexError
    for the part's footprint suggestions."""
    src = _sources(tmp_path)
    for name in ("Резистор", "贴片蜂鸣器"):
        it = _held("BZ1", "Misc", "Buzzer", "MLT-5020", source={"symbol": f"local:Lib:{name}"})
        assert _offered(src, it, "footprint") == [], name


@lite
def test_u3_a_fuse_gets_no_diodes_land_for_the_size_in_its_name(tmp_path):
    """Review 6 (A, F3): "0603 1608Metric" in a fuse's or a ferrite's own footprint name offered the diode's, the coil's and
    the resistor's land of that size, the diode's first."""
    more = {"Fuse_2": ["Fuse_0603_1608Metric"], "Diode_SMD": ["D_0603_1608Metric"], "Heatsink": ["Heatsink_38x38mm"],
            "Resistor_THT": ["R_Array_SIP5"]}
    with mock.patch.dict(FOOTPRINTS, {**FOOTPRINTS, **more}):
        src = _sources(tmp_path)
        of = lambda fp, **k: _offered(src, _held("X1", "Misc", fp=fp, **k), "footprint")
        assert of("Fuse_0603_1608Metric_Pad", value="500mA") == ["Fuse_2:Fuse_0603_1608Metric"]
        assert of("Ferrite_0603_1608Metric", value="600R") == []
        assert of("R_Array_SIP5") == ["Resistor_THT:R_Array_SIP5"] and of("", desc="Heatsink 38x38mm") == ["Heatsink:Heatsink_38x38mm"]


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
        assert "No good symbol candidate" in card and "Add a link to its datasheet to the BOM line" in card, card
        assert "Add its part number to the BOM line" in R.no_candidate({"parameters": []}, "symbol")      # (no number: that first)
        with mock.patch.object(R, "CachedHTTP", lambda *a, **k: src.http):
            rc, out, err = _run(R.main, [str(plan), "--part", "DRV8301DCAR", "list"])
        assert rc == 0 and "No good symbol candidate" in out and "No good footprint candidate" in out, out


def test_u9_the_web_page_shows_no_raw_reason():
    page = (ROOT / "ecadlib" / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    assert "hold_reasons" not in page and page.count("whyHeld(") >= 4       # the pick dialog, its toast, step 3's table


def test_u3_the_web_page_does_not_call_an_equal_pin_count_a_match():
    page = (ROOT / "ecadlib" / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    pick = page[page.index("function showCandidates"):page.index('$("#pickkind").addEventListener')]
    assert "<th>Match</th>" not in pick and "same pin count" in pick, pick


# ------------------------------------------------------------------ U4: "no AI" switches off paid reads, not the free ones
KEYS = {"ANTHROPIC_API_KEY": "sk-ant-test", "OPENAI_API_KEY": "sk-test", "OPENROUTER_API_KEY": "sk-or-test",
        "GEMINI_API_KEY": "g-test", "AWS_ACCESS_KEY_ID": "AKIATEST", "AWS_SECRET_ACCESS_KEY": "s", "AWS_REGION": "us-east-1"}
PAID = {"claude": {}, "openai": {"provider": "openai", "model": "gpt-5"}, "bedrock": {"provider": "bedrock"},
        "gemini": {"provider": "gemini", "model": "gemini-2.5-pro"},
        "gateway": {"provider": "openai-compatible", "base_url": "https://gw.example.com/v1", "model": "m"}}


def _pdf(lines):
    s = "BT /F1 11 Tf 50 750 Td 16 TL " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(s)} >>\nstream\n{s}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    b, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(b))
        b += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = b"".join(f"{v:010d} 00000 n \n".encode() for v in at)
    return b + f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + xref + \
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{len(b)}\n%%EOF\n".encode()


def _workspace(tmp_path, text=""):
    """A workspace with one part nothing free can build, its PDF in the [datasheet] folder, and this ecadlib.toml."""
    ws = Path(tmp_path)
    (ws / "ds").mkdir(parents=True, exist_ok=True)
    (ws / "uploads").mkdir(exist_ok=True)
    (ws / "ds" / "ZX9981AD.pdf").write_bytes(_pdf(["ZX9981AD dual amplifier, SOIC-8 package", "Pin configuration and functions",
                                                   "Pin 1 OUTA Pin 2 INA- Pin 3 INA+ Pin 4 GND Pin 5 INB+ Pin 6 INB- Pin 7 OUTB Pin 8 VCC",
                                                   "Package outline SOIC-8: body 3.9 x 4.9 mm, pitch 1.27 mm, lead span 6.0 mm"]))
    (ws / "ecadlib.toml").write_text(text + f'\n[datasheet]\nfolder = "{(ws / "ds").as_posix()}"\n', encoding="utf-8")
    (ws / "uploads" / "one.csv").write_text("Designator,Value,Footprint,Quantity,Manufacturer,MPN\nU1,ZX9981AD,SOIC-8,1,Acme,ZX9981AD\n")
    return ws


@contextlib.contextmanager
def _no_request(env=None):
    """Every key is there, and a request that leaves this computer fails the test."""
    import os, requests
    asked = []

    def refuse(self, method, url, *a, **k):
        asked.append(f"{method} {url}")
        raise requests.ConnectionError("no network in this test")
    with mock.patch.dict(os.environ, KEYS if env is None else env), mock.patch.object(requests.Session, "request", refuse):
        yield asked


@lite
def test_u4_no_ai_on_the_setup_page_keeps_the_free_reads(tmp_path):
    from ecadlib import easy_setup as S, rules as RU
    S.save(str(tmp_path), {"provider": "none", "tool": "kicad", "libs": [], "workspace": str(tmp_path)})
    r = RU.load(tmp_path / "ecadlib.toml")
    assert "datasheet" in r["sources"]["order"] and r["ai"]["paid_reads"] is False, r["sources"]
    assert S.current_ai(S._ws_rules_raw(tmp_path)) == ("none", "")
    S.save(str(tmp_path), {"provider": "openai", "model": "gpt-5", "tool": "kicad", "libs": [], "workspace": str(tmp_path)})
    r = RU.load(tmp_path / "ecadlib.toml")                                 # a model picked later is used
    assert r["ai"]["paid_reads"] is True and S.current_ai(S._ws_rules_raw(tmp_path)) == ("openai", "gpt-5"), r["ai"]
    S.save(str(tmp_path), {"provider": "ollama", "model": "qwen2.5vl:7b", "tool": "kicad", "libs": [], "workspace": str(tmp_path)})
    S.save(str(tmp_path), {"provider": "none", "tool": "kicad", "libs": [], "workspace": str(tmp_path)})
    from ecadlib import llm as LL                                          # "no AI" is no local model either
    assert LL.key_for(LL.endpoint(RU.load(tmp_path / "ecadlib.toml"))) is None


@lite
def test_u4_enter_at_every_question_of_init_keeps_the_free_reads(tmp_path):
    import os
    from ecadlib import firstrun as FR
    said = []
    with mock.patch.dict(os.environ, {"ECADLIB_HOME": str(tmp_path / "home"), "ANTHROPIC_API_KEY": ""}):
        ans = FR.ask_setup({}, inp=lambda q: "", out=said.append)
        raw = FR.setup_raw(ans)
        assert raw["ai"] == {"paid_reads": False} and "sources" not in raw, raw
        assert "--read-with-assistant" in " ".join(said) and "paid" in " ".join(said), said
        ans = FR.ask_setup({"ai": {"paid_reads": False}}, inp=lambda q: "y" if "model read" in q else "", out=said.append)
        assert FR.setup_raw(ans)["ai"] == {"paid_reads": True}
        # an order an older "no" left without datasheet is not changed by an Enter, but said; a yes brings it back
        said.clear()
        old = {"sources": {"order": ["kicad", "standard", "easyeda"]}}
        ans = FR.ask_setup(old, inp=lambda q: "", out=said.append)
        assert ans["sources"] is None and "switched off, the free ones too" in " ".join(said), (ans, said)
        ans = FR.ask_setup(old, inp=lambda q: "y" if "model read" in q else "", out=said.append)
        assert ans["sources"] == ["kicad", "standard", "datasheet", "easyeda"] and "ai" not in FR.setup_raw(ans), ans


@lite
def test_u4_no_paid_request_from_any_entry_point(tmp_path):
    """Every way a paid read can start, with every key set and [ai] paid_reads = false: no key is taken, no request."""
    from ecadlib import app as A, datasheet as D, house_style as HS, librarian as L, llm as LL, rules as RU, visual_check as VC
    toml = lambda ai: "[ai]\npaid_reads = false\n" + "".join(f'{k} = "{v}"\n' for k, v in ai.items())
    for name, ai in PAID.items():
        ws = _workspace(tmp_path / name, toml(ai))
        with _no_request() as asked:
            on = RU.load({"ai": dict(ai)})
            rules = RU.load(ws / "ecadlib.toml")
            if name != "gateway":                            # (a key of ours is refused to an unknown server anyway)
                assert LL.key_for(LL.endpoint(on)), name     # the key is there: only the setting stops it
            for section in ("datasheet", "proof", "style"):
                assert LL.key_for(LL.endpoint(rules, section)) is None, (name, section)
            assert LL.key_for(LL.endpoint(rules), explicit="sk-by-hand") is None
            for kw in ({}, {"batch": True}, {"key": "sk-by-hand"}):
                rd = D.Reader(ws / "o", ws / "c", rules=rules, **kw)
                assert not rd.key, (name, kw)
                try:
                    rd.client()
                    raise AssertionError(f"{name}: a client for paid requests was made")
                except D.DatasheetError as e:
                    assert "paid_reads" in str(e), e
            try:
                HS._sender({"ep": LL.endpoint(rules, "style"), "prof": {}})
                raise AssertionError(name)
            except HS.StyleError as e:
                assert "paid_reads" in str(e), e
            w = A.Workspace(ws, offline=False)
            bom = "uploads/one.csv"
            out = w._librarian_dir(ws / bom)
            with mock.patch.object(A.Workspace, "_librarian_providers", lambda self: ""):
                rc, so, se = _run(L.main, [str(ws / bom), "-o", str(out), "--sources", "standard,datasheet", "--providers", "", "--rules",
                                           str(ws / "ecadlib.toml"), "--cache", str(ws / "http_cache")])
                assert rc == 2 and "paid AI reads are switched off" in so + se and "--read-with-assistant" in so + se, (rc, so, se)
                q = w.ai_quote(bom)
                assert not q["key_set"] and "aid AI reads are switched off" in q["text"], q
                for sync in (True, False):
                    try:
                        w.datasheet_batch(bom, sync=sync, yes=True, approved_usd=100)
                        raise AssertionError("a paid batch started")
                    except ValueError as e:
                        assert "paid_reads" in str(e), e
            for args in (["batch", str(ws / bom), "-o", str(out), "--yes"], [str(ws / "ds" / "ZX9981AD.pdf"), "--part", "ZX9981AD", "-o", str(ws / "one")]):
                rc, so, se = _run(D.main, args + ["--rules", str(ws / "ecadlib.toml")])
                assert rc and "paid AI reads are switched off" in so + se, (name, args, rc, so, se)
        assert not [a for a in asked if any(h in a for h in ("anthropic", "openai", "amazonaws", "googleapis", "gw.example", "openrouter"))], asked
        for paid in (True, False):                           # the visual check asks nobody, and with the setting on it would
            (ws / "ecadlib.toml").write_text(toml(ai) if not paid else toml(ai).replace("false", "true"), encoding="utf-8")
            with _no_request() as asked, _fake_page(ws):
                rc, so, se = _run(VC.main, [str(_two_pads(ws)), "--datasheet", str(ws / "ds" / "ZX9981AD.pdf"), "--pages", "1", "--yes",
                                            "--workspace", str(ws), "--rules", str(ws / "ecadlib.toml"), "-o", str(ws / "vc")])
            assert bool(asked) == paid and "skipped" in so, (name, asked, so, se)
            assert paid or name == "gateway" or "paid AI reads are switched off" in so, (name, so)    # (its model takes no images)


def _two_pads(ws):
    f = ws / "footprints" / "X.kicad_mod"
    f.parent.mkdir(exist_ok=True)
    f.write_text('(footprint "X"' + "".join(f' (pad "{n}" smd rect (at {x} 0) (size 1 1) (layers "F.Cu" "F.Paste" "F.Mask"))'
                                            for n, x in (("1", -1), ("2", 1))) + ")", encoding="utf-8")
    return f


@contextlib.contextmanager
def _fake_page(ws):
    """A datasheet page as a picture, on a computer without a PDF renderer too; no waiting between tries."""
    from PIL import Image
    from ecadlib import datasheet as D, visual_check as VC
    Image.new("RGB", (8, 8)).save(ws / "page.png")
    with mock.patch.object(VC, "datasheet_pages", lambda *a, **k: [str(ws / "page.png")]), mock.patch.object(D.time, "sleep", lambda s: None):
        yield


@lite
def test_u4_with_no_ai_an_assistant_asks_nobody_to_approve_money(tmp_path):
    from ecadlib import app as A, confirm as CF, mcp_server as M
    ws = _workspace(tmp_path / "ws", "[ai]\npaid_reads = false\n")
    _two_pads(ws)
    with _no_request(dict(KEYS, ECADLIB_HOME=str(tmp_path / "home"))) as asked, _fake_page(ws):
        w = A.Workspace(ws, [str(ROOT / "examples" / "kicad_lib")], offline=False)
        w.learn_house_style()
        check = {"target": "footprints/X.kicad_mod", "datasheet": "ds/ZX9981AD.pdf", "pages": "1"}
        for tool, args in (("house_style_guide", {"approved_usd": 5}), ("apply_house_style", {"bom": "uploads/one.csv", "ai": True}),
                           ("visual_check", dict(check, approved_usd=5)), ("visual_check", check), ("visual_check", dict(check, render_only=True))):
            with mock.patch.object(A.Workspace, "_plan", lambda self, bom: (None, ws / "plan.json", [])):
                try:
                    r = M.call_tool(w, tool, args)
                except ValueError as e:
                    r = {"verdict": "skipped", "reason": str(e)}
            assert r["verdict"] == "skipped" and "paid AI reads are switched off" in r["reason"] and "ai" not in r, (tool, args, r)
        assert not asked and not CF.pending(w.root), CF.pending(w.root)
        assert list((ws / "agent" / "proofs" / "X").glob("*.png")), "the pictures are still written"


@lite
def test_u4_an_old_workspace_says_that_the_reads_are_off_when_one_is_asked_for(tmp_path):
    from ecadlib import app as A, doctor as DO, librarian as L, rules as RU, userconfig as UC
    import os
    old = '[sources]\norder = ["kicad", "standard", "easyeda"]\n'
    ws = _workspace(tmp_path / "ws", old)
    args = lambda w: [str(w / "uploads/one.csv"), "-o", str(w / "librarian" / "one"), "--offline", "--providers", "", "--rules", str(w / "ecadlib.toml"),
                      "--cache", str(w / "http_cache")]
    env = {"ECADLIB_HOME": str(tmp_path / "home"), "ANTHROPIC_API_KEY": ""}
    with _no_request(env):
        rc, so, se = _run(L.main, args(ws) + ["--read-with-assistant"])
        assert "switched off, the free ones too" in so + se and str(ws / "ecadlib.toml") in so + se, so + se
        rc, so, se = _run(L.main, args(ws))                                 # nobody asked for a read: nothing said
        assert "switched off" not in so + se, so + se
        assert (ws / "ecadlib.toml").read_text(encoding="utf-8").startswith(old)               # the file stays the person's
        with mock.patch.object(A.Workspace, "_librarian_providers", lambda self: ""):
            r = A.Workspace(ws, offline=True).assistant_reads("uploads/one.csv")
        assert "switched off, the free ones too" in r["next"] and not r["waiting"], r["next"]
        row = [x for x in DO.check_keys(RU.load(ws / "ecadlib.toml")) if x["check"] == "datasheet reads"]
        assert row and row[0]["level"] == "WARN", row
        with mock.patch("ecadlib.firstrun.out_workspace", lambda *a: ws):
            said = []
            assert UC.main(["set", "ANTHROPIC_API_KEY"], inp=lambda q: "sk-ant-x", out=said.append) == 0
        assert "it is not used yet" in " ".join(said) and "switched off" in " ".join(said) and "sk-ant-x" not in " ".join(said), said
        rc, so, se = _run(L.main, args(ws))                                 # the key was added later: said at the end of a run
        assert "switched off, the free ones too" in so + se, so + se
        # the workspace "No AI" writes now: the free reads are handed over
        new = _workspace(tmp_path / "new", "[ai]\npaid_reads = false\n")
        rc, so, se = _run(L.main, args(new) + ["--read-with-assistant"])
        assert "1 datasheet read(s) wait for your assistant" in so + se, so + se


@lite
def test_u4_no_ai_on_the_setup_page_holds_in_every_folder(tmp_path):
    """The page says "Nothing paid is ever started": a run from another folder sent paid requests."""
    import os
    from ecadlib import datasheet as D, easy_setup as S, firstrun as FR, rules as RU
    ws, here = tmp_path / "ws", os.getcwd()
    bare, own, ai = (_workspace(tmp_path / n) for n in ("bare", "own", "ai"))
    (bare / "ecadlib.toml").unlink()                                       # no settings file; its own without a word on AI;
    (ai / "ecadlib.toml").write_text('[ai]\nmodel = "claude-opus-5-5"\n', encoding="utf-8")            # its own choice
    with _no_request({**KEYS, "ECADLIB_HOME": str(tmp_path / "home")}) as asked:
        S.save(str(ws), {"provider": "none", "tool": "kicad", "libs": [], "workspace": str(ws)})
        try:
            for folder, paid in ((bare, False), (own, False), (ai, True)):
                os.chdir(folder)
                assert RU.load()["ai"]["paid_reads"] is paid, folder
                if not paid:
                    rc, so, se = _run(D.main, ["ds/ZX9981AD.pdf", "--part", "ZX9981AD", "--yes"])
                    assert rc and "paid AI reads are switched off" in so + se and not asked, (rc, so, se, asked)
                    ans = FR.ask_setup({}, inp=lambda q: "y" if "model read" in q else "", out=lambda *a: None, rules=RU.load())
                    assert FR.setup_raw(ans)["ai"] == {"paid_reads": True}       # a yes to `ecadlib init` there is kept
        finally:
            os.chdir(here)


# ------------------------------------------------------------------ U13: a part name with a typo
@lite
def test_u13_review_of_a_part_that_is_not_in_the_plan_says_so(tmp_path):
    from ecadlib import resolve as R, review_cli as RV
    plan = Path(tmp_path) / "plan.json"
    items = [_held("W25Q128JVSIQ", "ICs", "", "W25Q128JVSIQ"), dict(_held("RES-0603-10k", "Resistors"), status="ready", hold_reasons=[])]
    plan.write_text(json.dumps(items))
    try:
        _run(RV.main, [str(plan), "--part", "W25Q128JVSQ", "--yes", "--limit", "0"])
        raise AssertionError("a part that is not in the plan was reported as fine")
    except R.NotInPlan as e:                                               # (ecadlib prints it as one line and the hint, exit 2)
        assert "'W25Q128JVSQ' is not in the plan" in str(e) and "did you mean W25Q128JVSIQ?" in e.hint, (e, e.hint)
    rc, out, err = _run(RV.main, [str(plan), "--part", "W25Q128JVSIQ", "--yes", "--limit", "0"])
    assert rc == 2 and "1 part held" in out, out
    with mock.patch("ecadlib.release_check.publish_problems", lambda *a, **k: []):        # in the plan, and not held
        rc, out, err = _run(RV.main, [str(plan), "--part", "RES-0603-10k", "--yes"])
    assert rc == 0 and "Nothing is held for RES-0603-10k" in out, out


# ------------------------------------------------------------------ U12: a key name with a typo, and the key itself
@lite
def test_u12_a_mistyped_key_name_is_not_stored_without_a_word(tmp_path):
    import os
    from ecadlib import userconfig as UC
    secret, typed = "sk-ant-SECRET", lambda q: "sk-ant-SECRET"
    with mock.patch.dict(os.environ, {"ECADLIB_HOME": str(tmp_path / "home")}):
        said = []
        rc, out, err = _run(UC.main, ["set", "ANTROPIC_API_KEY"], inp=typed, out=said.append)       # no terminal: refused
        assert rc == 2 and "did you mean ANTHROPIC_API_KEY?" in err and not UC.stored_names(), (rc, err, said)
        asked = []
        rc, out, err = _run(UC.main, ["set", "ANTROPIC_API_KEY"], inp=typed, out=said.append, confirm=lambda q: asked.append(q) or "")
        assert rc == 0 and "Did you mean ANTHROPIC_API_KEY?" in asked[0] and UC.stored_names() == ["ANTHROPIC_API_KEY"], (rc, err, asked)
        assert UC.remove_key("ANTHROPIC_API_KEY")
        rc, out, err = _run(UC.main, ["set", "anthropic"], inp=typed, out=said.append, confirm=lambda q: "n")
        assert rc == 2 and "did you mean ANTHROPIC_API_KEY?" in err and not UC.stored_names(), err
        rc, out, err = _run(UC.main, ["set", "CORP_LLM_KEY"], inp=typed, out=said.append, confirm=lambda q: "y")
        assert rc == 2 and "--own-name" in err and not UC.stored_names(), err
        rc, out, err = _run(UC.main, ["set", "CORP_LLM_KEY", "--own-name"], inp=typed, out=said.append)       # a name of your own
        assert rc == 0 and UC.stored_names() == ["CORP_LLM_KEY"], err
        assert _run(UC.main, ["set", "CORP_LLM_KEY"], inp=typed, out=said.append)[0] == 0                     # known from now on
        (Path(tmp_path) / "ecadlib.toml").write_text('[ai]\nprovider = "openai-compatible"\nbase_url = "https://gw.example.com/v1"\nmodel = "m"\n'
                                                     'api_key_env = "GW_KEY"\n')
        with mock.patch("ecadlib.firstrun.out_workspace", lambda *a: Path(tmp_path)):         # a name the settings file uses
            assert _run(UC.main, ["set", "GW_KEY"], inp=typed, out=said.append)[0] == 0
        for name in ("OPENAI_API_KEY", "MOUSER_API_KEY", "NEXAR_TOKEN", "DIGIKEY_CLIENT_SECRET", "GITLAB_TOKEN"):
            assert _run(UC.main, ["set", name], inp=typed, out=said.append)[0] == 0, name
        assert secret not in " ".join(said + asked), said


@lite
def test_u12_a_key_is_never_printed_back(tmp_path):
    import os
    from ecadlib import userconfig as UC
    with mock.patch.dict(os.environ, {"ECADLIB_HOME": str(tmp_path / "home")}):
        for args in (["set", "ANTHROPIC_API_KEY", "sk-ant-SECRET"], ["set", "sk-ant-SECRET"], ["sk-ant-SECRET"], ["remove", "sk-ant-SECRET"],
                     ["set", "SECRET4f5a9c21d7e84b0a"], ["set", "ANTHROPIC_API_KEY", "--key=sk-ant-SECRET"],
                     ["set", "ANTHROPIC_API_KEY", "--stdin=sk-ant-SECRET"]):
            said = []
            rc, out, err = _run(UC.main, args, inp=lambda q: "sk-ant-x", out=said.append)
            assert rc == 2 and "SECRET" not in out + err + " ".join(said) and not UC.stored_names(), (args, rc, out, err, said)
        for args in (["remove", "SECRET4f5a9c21d7e84b0a"], ["allow", "SECRET4f5a9c21d7e84b0a", "llm.corp.example"],
                     ["allow", "SECRET4f5a9c21d7e84b0a", "llm.corp.example", "--remove"], ["allow", "CORP_LLM_KEY", "http://sk SECRET"]):
            said = []
            rc, out, err = _run(UC.main, args, out=said.append, confirm=lambda q: said.append(q) or "y")
            assert rc and "SECRET" not in out + err + " ".join(said), (args, rc, out, err, said)
        rc, out, err = _run(UC.main, ["set", "ANTHROPIC_API_KEY"], inp=lambda q: "export ANTHROPIC_API_KEY=sk-ant-SECRET", out=said.append)
        assert rc == 2 and "space" in err and "SECRET" not in err and not UC.stored_names(), err
        assert _run(UC.main, ["set", "ANTHROPIC_API_KEY"], inp=lambda q: " sk-ant-x \n", out=said.append)[0] == 0   # blanks around it go


# ------------------------------------------------------------------ U10: two boards and no workspace
@lite
def test_u10_the_second_board_gets_its_own_folder_without_init(tmp_path):
    import os
    from ecadlib import firstrun as FR, librarian as L
    row = "Designator,Value,Footprint,Quantity\n{},{},{},1\n"
    here = os.getcwd()
    with mock.patch.dict(os.environ, {"ECADLIB_HOME": str(tmp_path / "home"), "ECADLIB_WORKSPACE": "", "ECADLIB_CONFIG": ""}):
        os.chdir(tmp_path)
        try:
            for name, r in (("boardA.csv", ("R1", "10k", "0603")), ("boardB.csv", ("C1", "100nF", "0402"))):
                Path(name).write_text(row.format(*r))
            run = lambda bom, *a: _run(L.main, [bom, "--sources", "standard", "--providers", "", "--offline", *a])
            names = lambda d: [i["name"] for i in json.loads((Path(d) / "plan.json").read_text(encoding="utf-8"))]
            rc, out, err = run("boardA.csv")
            a = names("out/librarian")
            assert "boardB" not in err and len(a) == 1, err
            rc, out, err = run("boardB.csv")
            assert names("out/librarian") == a, "board A's library was replaced"
            assert names("out/librarian-boardB") != a and "out/librarian-boardB" in err.replace("\\", "/") and "boardA.csv" in err, err
            assert "Sign-offs and releases anyway given there do not count here. Is this" in err, err
            Path("out/librarian/approvals.json").write_text('{"required": 1}')
            said = []
            FR.default_out("librarian", "boardB.csv", note=said.append)      # A's sign-off rules hold nothing of board B
            assert "its sign-off rules do not apply here (copy" in said[0] and "approvals.json to" in said[0], said
            Path("out/librarian/approvals.json").unlink()
            rc, out, err = run("boardB.csv")                                # board B again: the same folder
            assert not Path("out/librarian-boardB_2").exists() and len(list(Path("out").glob("librarian*"))) == 2, list(Path("out").iterdir())
            rc, out, err = run("boardA.csv")
            assert names("out/librarian") == a and "note:" not in err, err
            rc, out, err = run("boardB.csv", "-o", "out/librarian")         # -o is the person's choice
            assert names("out/librarian") != a, "an explicit -o was not followed"
            Path("other").mkdir()
            Path("other/boardB.csv").write_text(row.format("L1", "10uH", "0805"))
            was = {d.name: names(d) for d in Path("out").glob("librarian*")}      # another BOM of the same file name
            rc, out, err = run("other/boardB.csv")
            now = {d.name: names(d) for d in Path("out").glob("librarian*")}
            (mine,) = set(now) - set(was)
            assert re.fullmatch(r"librarian-boardB_[0-9a-f]{8}", mine) and "10u" in now[mine][0] and mine in err, (now, err)
            assert {d: now[d] for d in was} == was, "another board's library was replaced"
            assert FR.default_out("librarian", "new.csv") == str(Path("out/librarian-new"))
        finally:
            os.chdir(here)


@lite
def test_u10_a_bom_with_a_very_long_name_gets_its_folder_and_its_report(tmp_path):
    import os
    from ecadlib import bom_triage as T, firstrun as FR, librarian as L
    from ecadlib.app import Workspace
    here, size = os.getcwd(), lambda name: len(os.fsencode(name))
    long = ["部" * 82 + end for end in ("", "a")]                   # 246 bytes; with .csv 250 of the 255 a file name holds
    with mock.patch.dict(os.environ, {"ECADLIB_HOME": str(tmp_path / "home"), "ECADLIB_WORKSPACE": "", "ECADLIB_CONFIG": ""}):
        os.chdir(tmp_path)
        try:
            for name in ("first", *long):
                Path(f"{name}.csv").write_text("Designator,Value,Footprint,Quantity\nR1,10k,0603,1\n", encoding="utf-8")
                assert _run(L.main, [f"{name}.csv", "--sources", "standard", "--providers", "", "--offline"])[0] == 0
            made = [d.name for d in Path("out").iterdir() if (d / "plan.json").is_file()]
            assert len(made) == 3 and max(map(size, made)) < 230, made                  # two long names stay two
            Path("ws").mkdir()
            with mock.patch.dict(os.environ, {"ECADLIB_WORKSPACE": "ws"}):
                _run(T.main, [f"{long[0]}.csv", "--offline"])
            (report,) = Path("ws/reports").glob("triage_*.csv")
            assert size(report.name) < 230 and FR.bom_stem("board rev2.csv") == "board_rev2"
            assert size(Workspace("ws", [], providers=[], offline=True)._key(Path(f"{long[0]}.csv"))) < 230
        finally:
            os.chdir(here)


@lite
def test_u10_datasheet_batch_of_a_second_bom_leaves_the_first_library_alone(tmp_path):
    import os
    from ecadlib import datasheet as D, firstrun as FR, librarian as L
    here = os.getcwd()
    with _no_request({**KEYS, "ECADLIB_HOME": str(tmp_path / "home"), "ECADLIB_WORKSPACE": "", "ECADLIB_CONFIG": ""}):
        os.chdir(tmp_path)
        try:
            for n in ("first", "second"):
                Path(f"{n}.csv").write_text("Designator,Value,Footprint,Quantity\nR1,10k,0603,1\n", encoding="utf-8")
            _run(L.main, ["first.csv", "--offline", "--sources", "standard", "--providers", ""])
            was = Path("out/librarian/library.lock.json").read_bytes()
            _run(D.main, ["batch", "second.csv", "--yes"])
            assert Path("out/librarian/library.lock.json").read_bytes() == was and Path("out/librarian-second/plan.json").is_file()
            assert Path(FR.default_out("librarian", "second.csv")) == Path("out/librarian-second")
        finally:
            os.chdir(here)


# ------------------------------------------------------------------ U14, U16: step 1's table and the source order
def test_u14_u16_the_bom_table_and_the_order_of_the_sources():
    page = (ROOT / "ecadlib" / "ui" / "static" / "index.html").read_text(encoding="utf-8")
    assert re.search(r"td\.notes \{[^}]*min-width: 2\d\dpx", page), "the notes column has no minimum width"
    assert 'class="refs"' in page and "<wbr>" in page and re.search(r"td\.refs \{[^}]*max-width", page), "the list is not broken"
    from ecadlib.rules import DEFAULT_SOURCES
    words = {"kicad": "KiCad", "standard": "standard packages", "datasheet": "datasheet", "easyeda": "EasyEDA"}
    for text in (re.search(r"Finds every missing symbol and footprint \((.*?)\)", page)[1],
                 re.search(r"ask the sources in this order: (.*?)\. ", (ROOT / "docs" / "api-keys.md").read_text(encoding="utf-8"), re.S)[1]):
        at = [re.sub(r"\s+", " ", text).index(words[s]) for s in DEFAULT_SOURCES]
        assert at == sorted(at), text
