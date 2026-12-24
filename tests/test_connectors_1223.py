"""A plug, socket or pin header with no part number, on the KiCad footprint its line names (12-23: 808 parts on 254 of 589 real lists
were held for the missing number alone). Plain functions, no pytest needed: python3 -m tests.run_all test_connectors_1223"""
import json
from pathlib import Path
from unittest import mock

from ecadlib import bom_triage as T, change_diff as CD, connectors as CN, fingerprint as FP, release_check as RC, rules as RU, sexpr
from tests import test_audit1221_schematic_inputs as SI, test_librarian as TL
from tests.fixtures_lite import lite

GOLD = Path(__file__).parent / "fixtures" / "kicad_golden"
HEADER = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
JST = "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"
LANDS = {f: (GOLD / (f.split(":")[1] + ".kicad_mod")).read_text(encoding="utf-8") for f in (HEADER, JST)}
XH = "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical"
SOCKET = "Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical"
BLOCK = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"
USB_C, UFL = "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", "Connector_Coaxial:U.FL_Molex_MCRF_73412-0110_Vertical"
PAIR, XT60 = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", "Connector_AMASS:AMASS_XT60-M_1x02_P7.20mm_Vertical"
MOLEX = "Connector_Molex:Molex_Micro-Fit_3.0_43045-0200_2x01-1MP_P3.00mm_Horizontal"
k = lambda name: "kicad:" + name
GENERIC = k("Connector_Generic:Conn_01x04")
SYMBOLS = {HEADER: GENERIC, JST: k("Connector_Generic_MountingPin:Conn_01x04_MountingPin"), XH: GENERIC, SOCKET: k("Connector:Conn_01x04_Socket"),
           BLOCK: k("Connector:Screw_Terminal_01x02"), USB_C: k("Connector:USB_C_Receptacle_USB2.0_16P"), UFL: k("Connector:Conn_Coaxial")}
facts = lambda land: CN.pair(SYMBOLS[land], k(land))


def build(tmp_path, rows, head="Designator,Value,Footprint,Description", **kw):
    """The plan of these lines, over the tests' small KiCad library with a pin header and a JST socket in it."""
    with mock.patch.dict(TL.FOOTS, LANDS):
        http = kw.pop("http", None) or TL.FakeHTTP()
        items, _ = TL.run(tmp_path, http=http, bom="\n".join([head, *rows]) + "\n", sources=["kicad", "standard"], **kw)
    return {n: dict(i, par={p["name"]: p["value"] for p in i["parameters"]}) for n, i in items.items()}


def why(it):
    return " | ".join(it.get("hold_reasons") or [])


# ------------------------------------------------------------------ the rule alone
def test_only_these_pairs_of_symbol_and_footprint_go_without_a_part_number():
    header10 = "Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical"
    for sym, fp in ((GENERIC, HEADER), (k("Connector_Generic:Conn_02x05_Odd_Even"), header10), (SYMBOLS[JST], JST), (k("Connector:Conn_01x04_Pin"), HEADER),
                    (SYMBOLS[SOCKET], SOCKET), (SYMBOLS[BLOCK], BLOCK), ("standard:Conn_01x04_MountingPin", JST), (SYMBOLS[USB_C], USB_C), (SYMBOLS[UFL], UFL),
                    (k("Connector:USB_B_Micro"), "Connector_USB:USB_Micro-B_Molex_47346-0001"), ("standard:USB_Micro-B_Receptacle", "Connector_USB:USB_Micro-B_Molex_47346-0001"),
                    ("standard:USB_Micro-B_Receptacle_Shell6_SH", "Connector_USB:USB_Micro-B_Amphenol_10103594-0001LF_Horizontal")):
        assert CN.pair(sym, k(fp)), (sym, fp)
    for sym, fp in ((GENERIC, header10), (k("Connector_Generic:Conn_01x10"), header10), (k("Connector:Conn_01x04_Socket"), HEADER), (k("Connector:Conn_01x04_Pin"), SOCKET),
                    (k("Connector:Conn_01x04_Male"), SOCKET), (k("Connector:Conn_01x04_Female"), HEADER), (k("Connector:USB_B_Micro"), HEADER),
                    (k("Connector:Screw_Terminal_01x04"), HEADER), (k("Connector:Screw_Terminal_01x04"), XH),
                    (k("Connector:USB_A"), "Connector_USB:USB_B_TE_5787834_Vertical"), (k("Connector:USB_A"), "Connector_USB:USB_A_CUI_UJ2-ADH-TH_Horizontal_Stacked"),
                    (SYMBOLS[USB_C], "Connector_USB:USB_C_Receptacle_GCT_USB4125-xx-x_6P_TopMnt_Horizontal"), (SYMBOLS[UFL], HEADER),
                    # each maker numbers these his own way, or the name does not say which part it is
                    (k("Connector:Barrel_Jack_Switch"), "Connector_BarrelJack:BarrelJack_Horizontal"), (k("Connector:Micro_SD_Card"), "Connector_Card:microSD_HC_Hirose_DM3AT-SF-PEJM5"),
                    (k("Connector:RJ45_LED"), "Connector_RJ:RJ45_Amphenol_RJHSE538X"), (k("Connector_Generic:Conn_01x02"), "Connector_Wire:SolderWire-2sqmm_1x02_P7.8mm_D2mm_OD3.9mm"),
                    (k("Device:LED"), HEADER), (GENERIC, "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"), ("", HEADER)):
        assert CN.pair(sym, k(fp)) is None, (sym, fp)
    for fp in ("", "local:Mine:PinHeader_1x04_P2.54mm_Vertical", "standard:" + HEADER, "easyeda:C124378", HEADER):              # KiCad's own library only
        assert CN.pair(GENERIC, fp) is None, fp


def test_words_the_footprints_name_says_too_and_words_for_its_use_are_known():
    for land, texts in ((HEADER, ("GPS UART", "Conn_01x04", "Connector_Generic:Conn_01x04", "PinHeader 1x04", "4 pins", "servo 1", "UART 3.3V", "I2C 4x1", "CLK 1x04 100mil", "~", "-",
                                  "Header 4 pin 2.54mm male straight", "Generic connector, single row, 01x04, script generated (kicad-library-utils/schlib/autogen/connector/)",
                                  "PinHeader_1x04_P2.54mm_Vertical", "THT vertical pin header, 2,54 mm", "SWD 4", "5V/GND/SDA/SCL", "Header 4")[1:]),
                        (SOCKET, ("Conn_01x04_Socket", "female header 1x4", "Socket 4P", "Pin socket")), (XH, ("JST XH", "JST_XH_B4B-XH-A", "B4B-XH-A(LF)(SN)", "Motor 2", "4 pos")),
                        (JST, ("JST SH 1.0mm 4P", "SM04B-SRSS-TB", "right angle", "I2C")), (BLOCK, ("Screw_Terminal_01x02", "Phoenix terminal block 2 way", "MKDS-1,5-2-5.08", "12V IN")),
                        (USB_C, ("USB_C_Receptacle_USB2.0_16P", "USB-C", "USB Type-C 16P", "GCT USB4105-GF-A", "Type C")), (UFL, ("Conn_Coaxial", "U.FL", "UFL", "RF antenna"))):
        for text in texts:
            assert CN.unknown(text, facts(land)) == "", (land, text, CN.unknown(text, facts(land)))


def test_any_other_word_is_unknown_whatever_it_says():
    for land, texts in ((HEADER, (("GPS", "GPS"), ("BMP280", "BMP280"), ("female header", "female header"), ("socket", "socket"), ("Header 1x06", "1x06"), ("6 pin", "6 pin"), ("Header 6", "6"),
                                  ("4 pin 2.0mm", "2.0mm"), ("Header right angle", "right angle"), ("SMD header", "SMD"), ("Screw_Terminal_01x04", "Screw_Terminal_01x04"), ("RJ45", "RJ45"), ("JST XH", "JST"),
                                  ("Molex 4 pin", "Molex"), ("USB-C", "USB-C"), ("Stiftleiste", "Stiftleiste"), ("\u6392\u9488", "\u6392\u9488"), ("shrouded header", "shrouded"),
                                  ("dual row header", "dual row"), ("header, ICSP 6", "6"), ("ICSP6", "ICSP6"), ("CON6", "CON6"), ("Samtec TSW-104-07-F-S", "Samtec"), ("4x2", "4x2"), ("1.27", "1.27"))),
                        (SOCKET, (("male header", "male"), ("Header, 4-Pin", "Header"), ("PinHeader_1x04", "PinHeader"))),
                        (XH, (("JST PH", "PH"), ("S4B-XH-A", "S4B-XH-A"), ("XH-2AW", "2AW"), ("Header, 4-Pin", "Header"), ("Grove", "Grove"), ("plug", "plug"))),
                        (JST, (("BM04B-SRSS-TB", "BM04B-SRSS-TB"), ("vertical", "vertical"))), (BLOCK, (("terminal block 3 way", "3 way"), ("spring terminal", "spring"))),
                        (USB_C, (("Micro USB", "Micro"), ("USB_B_Micro", "B_Micro"), ("USB4125-GF-A", "USB4125-GF-A"), ("USB-C plug", "plug"), ("USB3.1 Type C", "USB3.1"))), (UFL, (("SMA", "SMA"),))):
        for text, word in texts:
            assert CN.unknown(text, facts(land)) == word, (land, text, CN.unknown(text, facts(land)))


def test_what_a_known_word_says_of_the_connector_is_compared():
    """An attacker's lines (12-23): 1,313 wrong ones went through a rule that knew the words and not what they say beside each other."""
    idc, fpc, side1 = "Connector_IDC:IDC-Header_2x05_P2.54mm_Vertical", "Connector_FFC-FPC:Hirose_FH12-10S-0.5SH_1x10-1MP_P0.50mm_Horizontal", \
        "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical_SMD_Pin1Left"
    lands = {**SYMBOLS, idc: k("Connector_Generic:Conn_02x05_Odd_Even"), fpc: k("Connector_Generic:Conn_01x10"), side1: GENERIC, PAIR: k("Connector_Generic:Conn_01x02"),
             XT60: k("Connector_Generic:Conn_01x02"), MOLEX: k("Connector_Generic:Conn_02x01")}
    said = lambda land, text, **kw: CN.unknown(text, CN.pair(lands[land], k(land)), **kw)
    for land, text, word in (
            (HEADER, "Relay 5V 4 pin", "Relay"), (HEADER, "4-position switch", "switch"), (HEADER, "1x04 + 1x04", "+"), (HEADER, "4P/4P", "4P"), (HEADER, "Header 1x4 with key", "with"),
            (HEADER, "Header 1x4 key 1", "key"), (HEADER, "Header for 1x4 socket", "for"), (HEADER, "header to board", "to"), (HEADER, "Audio out 3.5mm", "3.5mm"), (HEADER, "LED 5mm", "5mm"),
            (HEADER, "UART12", "UART12"), (HEADER, "mounting pin", "mounting pin"), (HEADER, "row 2", "row"), (HEADER, "Generic connector, double row, 02x04, odd/even pin numbering scheme", None),
            (HEADER, "Generic screw terminal, single row, 01x04, script generated (kicad-library-utils/schlib/autogen/connector/)", None),
            (HEADER, "Generic connectable mounting pin connector, single row, 01x04", None), (HEADER, "Generic shielded connector, single row, 01x04", None),
            (PAIR, "2x1", "2x1"), (idc, "Header 2x5 top", "top"), (fpc, "FPC 10P bottom", "bottom"), (side1, "UART left", "left"), (HEADER, "Header left", "left"),
            (XT60, "XT60 female", "female"), (XT60, "XT60PW", "XT60PW"), (MOLEX, "43045-0400", "43045-0400"), (USB_C, "USB 3.0 Type C", "3.0"), (USB_C, "USB-C 6P", "6P")):
        assert said(land, text) == (text[:60] if word is None else word), (land, text, said(land, text))
    for land, text in ((HEADER, "Relay"), (HEADER, "Motor left"), (HEADER, "GPIO12"), (HEADER, "UART 1"), (HEADER, '0.1" header 4 pin'), (HEADER, "Pin header 1x4P vert THT"), (XH, "XH2.54-4P"),
                       (XT60, "XT60"), (MOLEX, "0430450200"), (MOLEX, "Molex 43045/0200"), (idc, "IDC box header 2x5"), (BLOCK, "Phoenix MKDS 1,5/2-5,08"), (USB_C, "USB4105"), (JST, "SHSM04B-SRSS-TB"),
                       (JST, "Generic connectable mounting pin connector, single row, 01x04, script generated (kicad-library-utils/schlib/autogen/connector/)"), (USB_C, "USB 2.0 Type C 16 pin")):
        assert said(land, text) == "", (land, text, said(land, text))
    assert said(HEADER, "Relay", letters=False) == "Relay" and said(HEADER, "Motor", letters=False) == ""           # (K1 'Relay' is the relay)


def test_words_are_asked_beside_each_other_and_in_the_designator():
    """The next testers' lines (12-23): each says another connector than its footprint, in words that are known one by one."""
    six = CN.pair(k("Connector:USB_C_Receptacle_PowerOnly_6P"), k("Connector_USB:USB_C_Receptacle_GCT_USB4125-xx-x_6P_TopMnt_Horizontal"))
    strip = CN.pair(k("Connector_Generic_MountingPin:Conn_01x02_MountingPin"), k("Connector_Samtec_MicroMate:Samtec_T1M-02-X-S-RA_1x02-1MP_P1.0mm_Terminal_Horizontal"))
    for f, text, words in ((six, "USB 2.0 Type-C receptacle", ["2.0"]), (six, "USB-C data", ["data"]), (six, "USB-C UART", ["UART"]), (six, "USB-C 5V power, 6P", []),       # (six contacts carry no data)
                           (six, "USB Power-Only 6P Type-C Receptacle connector", []), (six, "USB 2.0-only 16P Type-C Receptacle connector", ["USB 2.0-only 16P Type-C Receptacle connector"]),
                           (facts(HEADER), "TX RX GND 3V3 EN", ["TX RX GND 3V3 EN"]), (facts(HEADER), "5V/GND/SDA/SCL", []), (facts(BLOCK), "GND CANL CANH", ["GND CANL CANH"]),      # (more signals than contacts)
                           (facts(SOCKET), "Relay Socket", ["Socket"]), (facts(SOCKET), "Key switch socket 1x4", ["socket", "Key"]), (strip, "12V Input Terminal", ["Terminal"]),
                           (facts(HEADER), "-//-", ["-//-"]), (facts(HEADER), "#", ["#"]), (facts(HEADER), "\u2014", [])):                                # (a sign points at another cell, or marks this one)
        assert CN.strangers(text, f) == words, (text, CN.strangers(text, f))
    for ref, said in (("5V_ScrewTerm1", "Screw"), ("1X3SERVO1", "1X3"), ("JST_XH1", "JST"), ("AUDIO_HEADER1", None), ("SERVO1X4", None), ("5V_OUT1", None)):
        found = CN.doubt(row_of({"designator": ref, "footprint": HEADER, "value": "Conn_01x04"}), facts(HEADER))
        assert found == (said and ("Designator", said)), (ref, found)


def test_a_makers_number_typed_whole_is_one_word():
    """'DF3EA-04P-2V' came apart at its hyphens into the series, four contacts and 2 volts, and the upright plug went out on the lying one's
    footprint (review and stress test, 12-23)."""
    hirose, counts = "Connector_Hirose:Hirose_", {n: k(f"Connector_Generic:Conn_01x{n:02d}") for n in (2, 4, 10)}
    for land, symbol, known, others in (
            (hirose + "DF3EA-04P-2H_1x04-1MP_P2.00mm_Horizontal", counts[4], ("DF3EA-04P-2H", "DF3EA-4P-2H", "Hirose DF3EA 4P", "DF3EA 4P 5V", "DF3EA-4P"), ("DF3EA-04P-2V", "DF3EA-4P-2V", "Hirose DF3EA-04P-2V")),
            (hirose + "DF3EA-04P-2V_1x04-1MP_P2.00mm_Vertical", counts[4], ("DF3EA-04P-2V", "DF3EA 04P 2V", "DF3EA"), ("DF3EA-04P-2H", "DF3EA-05P-2V")),
            (hirose + "DF13-04P-1.25DSA_1x04_P1.25mm_Vertical", counts[4], ("DF13-4P-1.25DSA", "DF13 4P 1.25mm", "DF13-4P"), ("DF13-4P-1.25V", "DF13-4P-1.25DS", "DF13-5P")),
            (hirose + "DF57H-2P-1.2V_1x02_P1.2mm_Socket", counts[2], ("DF57H-2P-1.2V",), ("DF57H-2P-2.4V",)),
            ("Connector_FFC-FPC:Hirose_FH12-10S-0.5SH_1x10-1MP_P0.50mm_Horizontal", counts[10], ("FH12-10S-0.5SH", "FH12 10P 0.5mm"), ("FH12-10P-0.5",)),
            ("Connector_JST:JST_VH_B10P-VH-B_1x10_P3.96mm_Vertical", counts[10], ("B10P-VH-B", "JST VH 10P"), ("B10P-VH", "B10P-VH-FB-B")),     # (two more of KiCad's footprints)
            ("Connector_JST:JST_VH_B10P-VH_1x10_P3.96mm_Vertical", counts[10], ("B10P-VH", "B10P-VH(LF)(SN)"), ("B10P-VH-B", "B10P-VH-5V")),
            (USB_C, SYMBOLS[USB_C], ("USB4105", "USB4105-GF-A", "USB4105-16P"), ("USB4105-3V", "USB4105-6P")), (UFL, SYMBOLS[UFL], ("73412", "73412-0110"), ("73412-5V",)),
            ("Connector_Coaxial:SMA_Amphenol_132134-10_Vertical", SYMBOLS[UFL], ("132134-10",), ("132134", "132134-11")),
            ("Connector_Coaxial:SMA_Amphenol_132134_Vertical", SYMBOLS[UFL], ("132134",), ("132134-10",)),
            ("Connector_USB:USB_Micro-B_Amphenol_10118194-0001LF_Horizontal", k("Connector:USB_B_Micro"), ("10118194-0001LF",), ("10118194",)),
            ("Connector_USB:USB_Micro-B_Amphenol_10103594-0001LF_Horizontal", "standard:USB_Micro-B_Receptacle_Shell6_SH", ("USB_B_Micro", "USB Micro-B", "10103594-0001LF"), ("10103594-5V",)),
            (XT60, counts[2], ("XT60-M", "XT60"), ("XT60-F",)), ("Connector_Harwin:Harwin_LTek-Male_2x02_P2.00mm_Vertical", k("Connector_Generic:Conn_02x02_Odd_Even"), ("LTek-Male 4P",), ("Harwin LTek-Male 04",))):
        f = CN.pair(symbol, k(land))
        for text in known:
            assert CN.strangers(text, f) == [], (land, text, CN.strangers(text, f))
        for text in others:
            assert CN.strangers(text, f) == text.split()[-1:], (land, text, CN.strangers(text, f))
    f = CN.pair(counts[4], k(hirose + "DF3EA-04P-2H_1x04-1MP_P2.00mm_Horizontal"))                      # Hirose writes the pitch and V for one that stands
    assert CN.strangers("DF3EA 04P 2V", f) == ["2V"] and CN.strangers("Hirose DF3EA, 4 pin, 1.25V", f) == ["1.25V"] and CN.strangers("DF3EA 3.3V", f) == []


def test_copper_for_another_boards_connector_is_no_part():
    for lib, name, sym in (("Connector_Samtec_FSI", "Samtec_FSI-105-03-G-S-AD_1x05_P1.0mm_Vertical_Mate", "Conn_01x05"),
                           ("Connector_Samtec_HSEC8", "Samtec_HSEC8-110-01-X-DV_2x10_P0.8mm_Edge", "Conn_02x10_Odd_Even")):
        assert CN.pair(k("Connector_Generic:" + sym), k(f"{lib}:{name}")) is None, name
        assert CN.pair(k("Connector_Generic:" + sym), k(f"{lib}:{name.rpartition('_')[0]}")), name            # the connector itself is one
    assert CN.pair(GENERIC, k(HEADER), "through_hole") and CN.pair(GENERIC, k(HEADER), "exclude_from_pos_files exclude_from_bom") is None
    f = lambda land, attr: CN.pair(SYMBOLS[land], k(land), attr)                           # the footprint file says how it is mounted, its name does not
    assert CN.unknown("JST SH SMD", f(JST, "smd")) == "" and CN.unknown("JST SH THT", f(JST, "smd")) == "THT" and CN.unknown("JST SH SMD", f(JST, "")) == "SMD"
    assert CN.unknown("JST XH THT", f(XH, "through_hole")) == "" and CN.unknown("JST XH SMD", f(XH, "through_hole")) == "SMD"


def row_of(line, *more):
    return {**line, "row": [["Reference", line["designator"]], *([h.capitalize(), t] for h, t in line.items() if h in ("value", "footprint", "description")), *map(list, more)]}


def test_every_cell_of_the_line_is_asked_whatever_its_column():
    line = {"designator": "J1", "qty": "1", "footprint": HEADER, "value": "UART"}
    clear = lambda *more, **own: CN.doubt(row_of({**line, **own}, *more), facts(HEADER))
    assert clear() is None and clear(footprint=HEADER.split(":")[1]) is None and clear(mpn="-") is None and clear(datasheet="~", manufacturer="", description="4 pins") is None
    for own, said in (({"footprint": "PinHeader_1x04"}, ("Footprint", "PinHeader_1x04")), ({"footprint": "Mine:PinHeader_1x04_P2.54mm_Vertical"}, ("Footprint", "Mine:PinHeader_1x04_P2.54mm_Vertical")),
                      ({"lcsc": "C2337"}, ("LCSC number", "C2337")), ({"mpn_cell": "TBD"}, ("part number", "TBD")), ({"manufacturer": "Molex"}, ("Manufacturer", "Molex")),
                      ({"datasheet": "http://a.b/c.pdf"}, ("Datasheet", "http://a.b/c.pdf")), ({"altium_design_item_id": "Header 6"}, ("Design Item ID", "6")),
                      ({"bom_hold": "row 7 has 9 cells"}, ("", "")), ({"bom_note": "the footprint was not used"}, ("", ""))):
        assert clear(**own) == said, (own, clear(**own))
    for cell, said in ((("Gender", "female"), ("Gender", "female")), (("Pins", "6"), ("Pins", "6 pins")), (("Row spacing", "2"), ("Row spacing", "2 Row")), (("column 7", "use the socket"), ("column 7", "use")),
                       (("column 7", "6"), ("column 7", "6")), (("DNP", "no, female"), ("DNP", "no")), (("Fitted", "socket"), ("Fitted", "socket")), (("Qty", "1 female"), ("Qty", "1")),
                       (("Price", "0.12 female"), ("Price", "0.12")), (("Designator", "J1 (female)"), ("Designator", "female")), (("Angle", "90"), ("Angle", "90")),
                       (("Notes", "2"), ("Notes", "2")), (("Description", "Price: 1 | Gender: female"), ("Description", "Price:")), (("row 9", "Female headers"), ("row 9", "Female headers"))):
        assert clear(cell) == said, (cell, clear(cell))
    # its own designators in the designator cell, and nothing else that has a figure in it
    for refs, own in (("J1 J2 J12", {"J1", "J2", "J12"}), ("J1, J2;J3", {"J1", "J2", "J3"}), ("J2 6-pin", {"J2"}), ("J1 (1x06), J2", {"J1", "J2"}), ("CN_1 B4B-XH-A", {"CN_1"}), ("J1 J2 and 6P", {"J1", "J2"})):
        assert CN.refs({"designator": refs}) == own, (refs, CN.refs({"designator": refs}))
    assert clear(designator="J1 J2") is None and clear(designator="J2 6-pin") == ("Reference", "6-pin")
    assert clear(("Count", "6")) == ("Count", "6") and clear(("Count", "1")) is None and clear(("Amount", "6"), qty="6") is None      # (a second quantity)
    for cell in (("Pins", "4"), ("Price", "0.12"), ("Stock", "6"), ("Unit Price", "$1.5"), ("Cost", "\u20b928.00"), ("Mid X", "12.5"), ("Rotation", "90"), ("Layer", "top"), ("Item", "6"), ("DNP", "0"),
                 ("Fitted", "yes"), ("Gender", "male"), ("Date", "2026-12-23")):
        assert clear(cell) is None, (cell, clear(cell))
    # a maker's number may be figures alone, and stand under a title for the sheet's own: a row has no such number, a price no such figures
    for head, text in (("Item", "61300411821"), ("Item", "43045-0200"), ("No.", "0430450200"), ("Line", "282834-2"), ("Stock no", "1725656"), ("Lot no", "12345"), ("Index", "10118194"),
                       ("Price", "61300411821"), ("Stock", "0430450200"), ("Qty", "43045-0200"), ("Mid X", "282834-2")):
        assert clear((head, text), qty="") == (head, text), (head, text, clear((head, text), qty=""))
    for cell in (("Item", "1234"), ("Item", "001"), ("Item", "1.2"), ("Line", "3-4"), ("Index", "12."), ("Stock", "1234567"), ("Price", "1,234.56"), ("Price", "0.000012345678"),
                 ("Mid X", "-12.70000001"), ("Total cost", "12345.67"), ("Stock", "1,234,567")):
        assert clear(cell) is None, (cell, clear(cell))
    molex = CN.pair(k("Connector_Generic:Conn_02x01"), k(MOLEX))
    assert CN.doubt(row_of({**line, "footprint": MOLEX}, ("Item", "43045-0200")), molex) is None                # (this one's own number)
    # Excel makes the 6th of January of '1-6': a date is one under a title that says so
    for head, said in (("Rows - pins", "2026-01-06"), ("Note", "2026-01-06"), ("Date", None), ("Last modified", None), ("Date added", None)):
        found = clear((head, "2026-01-06 00:00:00"))
        assert found == (said and (head, said)), (head, found)
    # a title over a filled cell says something too, where it names another connector
    for head, said in (("Value (all sockets)", "sockets"), ("Footprint (connectors: female)", "female"), ("Comment, 2.0mm pitch", "2.0mm pitch"), ("Part 1x06", "1x06"), ("ALL_SOCKETS", "SOCKETS"), ("Value", None),
                       ("Pin header", None), ("Male", None), ("Connector type", None), ("Side", None), ("Position top", None), ("Number of pins", None)):
        found = clear((head, "4" if "pins" in head else "UART"))
        assert found == (said and (f"the title {head!r}", said)), (head, found)
    assert CN.doubt({**line, "row": [["Ref", "J1"], ["Value", "UART"], ["Footprint (connectors: female)", HEADER]]}, facts(HEADER)) == ("the title 'Footprint (connectors: female)'", "female")
    assert CN.doubt(line, facts(HEADER)) == ("", "")                                       # a line of another reader: nobody knows what its row held
    assert CN.doubt(row_of({**line, "designator": "K1", "value": "Relay"}), facts(HEADER)) == ("Value", "Relay") and clear(value="Relay") is None


@lite
def test_the_reader_keeps_the_whole_row_of_a_connector_without_a_part_number(tmp_path):
    bom = tmp_path / "b.csv"
    read = lambda *rows: T.read_bom((bom.write_text("\n".join(rows) + "\n", encoding="utf-8"), bom)[1])[0]
    got = read("Item,Designator,Value,Footprint,MPN,Mid X,Layer,", f"1,J1,UART,{HEADER},,12.5,top,use a female one", f"2,J2,CAN,{HEADER},-,13.5,top,", f"3,J3,SPI,{HEADER},TSW-104-07-F-S,1,top,x",
               "4,U1,LM358,SOIC-8,,1,top,x")
    assert got[0]["row"] == [["Item", "1"], ["Designator", "J1"], ["Value", "UART"], ["Footprint", HEADER], ["Mid X", "12.5"], ["Layer", "top"], ["column 8", "use a female one"]], got[0]
    assert [("row" in x) for x in got] == [True, True, False, False], got
    assert [CN.doubt(x, facts(HEADER)) for x in got[:3]] == [("column 8", "use"), None, ("part number", "TSW-104-07-F-S")]
    # what stands beside the table: a heading over the lines, a remark under them on a connector or on this line
    got = read("Reference,Value,Footprint", "Female headers,,", f"J1,UART,{HEADER}", f"J2,CAN,{HEADER}", "Mounting holes,,", ",,", "J2: use the long one,,", "J3,1k,")
    said = [[c for c in x["row"] if c[0] not in ("Reference", "Value", "Footprint")] for x in got if "row" in x]
    J2 = ["another line", "J2: use the long one"]                                              # (it may speak of more than it names: 'J1/2: the long one')
    assert said == [[["row 2", "Female headers"], J2], [["Designator", "use the long one"], ["row 2", "Female headers"], J2]], said
    for remark in ("J5: the long one", "J1/2 low profile", "J1,2 low profile", "J4 to J6 black", "J-1: low profile", "J5.: black", "all of them low profile", "SSW-104-01-G-S", "or"):
        got = read("Reference,Value,Footprint", f"J1-J3,UART,{HEADER}", f"j5,CAN,{HEADER}", f"J7,SPI,{HEADER}", ",,", f'"{remark}",,')
        assert all(CN.doubt(x, facts(HEADER)) for x in got if "row" in x), (remark, got)
    for quiet in ("R1 to R4: 1%", "Resistors", "Mechanical", "IC's", "Component Count: 12", "Bill of Materials", "Date: 2026-12-23"):                  # says nothing of a connector
        got = read("Reference,Value,Footprint", f"J1-J3,UART,{HEADER}", f'"{quiet}",,', "R1,1k,R_0603_1608Metric", '"R2,R3,R4",10k,R_0603_1608Metric')
        assert not any(CN.doubt(x, facts(HEADER)) for x in got if "row" in x), (quiet, got)
    got = read("Reference,Value,Footprint", f"J1,UART,{HEADER}", *(f"Header {n},," for n in range(120)))
    assert CN.doubt(got[0], facts(HEADER)) == ("", "")                                       # a hundred headings: no parts list
    # a heading with a figure in it is read as a line of its own: it is one all the same
    for heading, word in (("6 pin female headers,,", "6 pin"), (",Sockets 1x4,", "Sockets"), (",,2.0mm pitch", "2.0mm pitch"), ("Section 3: JST,,", "Section"), ("2 rows,,", "2 rows")):
        got = read("Reference,Value,Footprint", heading, f"J1,UART,{HEADER}", "J8,Socket,", "R1,1k,R_0603_1608Metric")
        assert [CN.doubt(x, facts(HEADER)) for x in got if "row" in x] == [("another line", word)], (heading, got)
    got = read("Reference,Value,Footprint", "Project: 7,,", "Sheet: 1 of 2,,", f"J1,UART,{HEADER}", "J8,Socket,", "R1,1k,R_0603_1608Metric")
    assert [CN.doubt(x, facts(HEADER)) for x in got if "row" in x] == [None], got                       # a title says nothing of a connector
    # a second table under the first, with a header the reader knows or (its cells under the first one's titles) does not
    for second, why, other in ((("Designator,Pins,Gender,Remark", "J1,6,female,x"), ("Value", "6"), ("another line", "Designator")), (("Reference,Description", "J1,female 6 pin"), ("Description", "female"), None),
                               (("Reference,Value,Footprint", f"J1,UART,{SOCKET}"), ("Footprint", "Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical"), None)):
        got = read("Designator,Value,Footprint,MPN", f"J1,UART,{HEADER},", f"J2,CAN,{HEADER},", "", *second)
        found = {x["designator"]: CN.doubt(x, facts(HEADER)) for x in got if "row" in x}
        assert found["J1"] == why and found["J2"] == other, (second, found)
    # KiCad's own list says every part twice, one by one and by value; the second time says nothing new
    got = read("Item,Qty,Reference(s),Value,LibPart,Footprint", f",,J1,UART,Connector_Generic:Conn_01x04,{HEADER}", f",,J2,UART,Connector_Generic:Conn_01x04,{HEADER}", "Collated Components:,,,,,",
               "Item,Qty,Reference(s),Value,LibPart,Footprint", f"1,2,\"J1, J2\",UART,Connector_Generic:Conn_01x04,{HEADER}")
    assert [CN.doubt(x, facts(HEADER)) for x in got if "row" in x] == [None] * 3, got


@lite
def test_what_the_reader_joins_leaves_out_or_never_sees_is_asked_or_waits(tmp_path):
    """The next testers' lists (12-23): 74 of 146 let a connector out because its words stood where nobody looked."""
    def read(text, name="b.csv"):
        (tmp_path / name).write_text(text, encoding="utf-8")
        return {x["designator"]: CN.doubt(x, facts(HEADER)) for x in T.read_bom(tmp_path / name)[0] if CN.named_land(x.get("footprint"))}
    # a designator list wrapped onto the next row: what else that row says
    assert read(f"Reference,Value,Footprint,Qty,Type\n\"J1, J2\",UART,{HEADER},3,\nJ3,,,,female\n") == {"J1, J2, J3": ("Type", "female")}
    assert read(f"Reference,Value,Footprint,Qty,Type\n\"J1, J2\",UART,{HEADER},3,\nJ3,,,,\n") == {"J1, J2, J3": None}
    # its own designator under a title says that title of it; the number of contacts under another title
    head = f"Reference,Value,Footprint,Male,Female,No. of Pos\nJ1,UART,{HEADER},J1,,4\n"
    assert read(head) == {"J1": None} and read(head.replace("J1,,4", ",J1,4")) == {"J1": ("Female", "female")} and read(head.replace(",4", ",6")) == {"J1": ("No. of Pos", "6 pins")}
    # a row under the line that has no designator, or only a word for one
    for row in (",,,SSW-104-01-G-S", "or,,,SSW-104-01-G-S", ",black,,", "alternative,female,,"):
        assert read(f"Reference,Value,Footprint,MPN\nJ1,UART,{HEADER},\n{row}\nR1,1k,R_0603_1608Metric,\n")["J1"], row
    assert read(f"Reference,Value,Footprint,MPN\nJ1,UART,{HEADER},\n\"BOOT, RESET\",SW_Push,SW_Push_SPST_NO_Alps_SKRK,\n") == {"J1": None}           # (another part's own line)
    # of a web page only its table is read, of merged cells some: nobody knows what else such a list says
    page = f"<html><body>%s<table><tr><th>Reference</th><th>Value</th><th>Footprint</th></tr><tr><td>J1</td><td>UART</td><td>{HEADER}</td></tr></table></body></html>"
    assert read(page % "<p>All headers are female</p>", "b.html") == {"J1": ("", "")}
    import openpyxl
    for cells, text, said in (("E2:E4", "female", ("column 5", "female")), ("E2:F4", "female", ("", "")), ("E2:F4", "2", None), ("A1:D1", "Bill of Materials", None), ("A1:D1", "Everything through-hole", ("row 1", "Everything"))):
        wb = openpyxl.Workbook()
        rows = [["Reference", "Value", "Footprint", "Qty"], ["R1", "1k", "R_0603_1608Metric", 1], ["J1", "UART", HEADER, 1], ["J2", "CAN", HEADER, 1]]
        for r in ([[]] if cells[1] == "1" else []) + rows:
            wb.active.append(r)
        wb.active[cells.split(":")[0]] = text
        wb.active.merge_cells(cells)
        wb.save(tmp_path / "b.xlsx")
        got = {x["designator"]: CN.doubt(x, facts(HEADER)) for x in T.read_bom(tmp_path / "b.xlsx")[0] if CN.named_land(x.get("footprint")) and x["designator"] != "R1"}
        assert got == {"J1": said, "J2": said}, (cells, text, got)
    # a formula that broke ('#REF!'): Excel's reader leaves the cell empty, and what stood there is gone
    for broken, said in ((None, None), ("#REF!", ("", "")), ("#N/A", ("", ""))):
        wb = openpyxl.Workbook()
        for r in (["Reference", "Value", "Footprint", "Type"], ["R1", "1k", "R_0603_1608Metric", broken], ["J1", "UART", HEADER, None]):
            wb.active.append(r)
        wb.save(tmp_path / "b.xlsx")
        got = {x["designator"]: CN.doubt(x, facts(HEADER)) for x in T.read_bom(tmp_path / "b.xlsx")[0] if x["designator"] == "J1"}
        assert got == {"J1": said}, (broken, got)
    (tmp_path / "b.xls").write_bytes(b"\xd0\xcf\x11\xe0")                                 # an old workbook's error cell comes as no number at all
    import xlrd
    from ecadlib import bom_inputs as BI
    for cell, said in ((BI._xls_value(xlrd.XL_CELL_EMPTY, "", 0), None), (BI._xls_value(xlrd.XL_CELL_ERROR, 42, 0), ("", ""))):
        rows = [["Reference", "Value", "Footprint", "Type"], ["R1", "1k", "R_0603_1608Metric", cell], ["J1", "UART", HEADER, None]]
        with mock.patch.object(BI, "xls_read", return_value=({"BOM": rows}, {}, {})):
            assert CN.doubt(T.read_bom(tmp_path / "b.xls")[0][1], facts(HEADER)) == said, cell


@lite
def test_a_schematics_fields_are_asked_too(tmp_path):
    # a field KiCad's reader takes for the fitted mark ('Mount', 'DNP') kept only yes and no, and what else it said was gone
    of = lambda ref, value, **fields: SI.part(ref, value, HEADER, fields, "Connector_Generic:Conn_01x04")
    parts = [of("J1", "UART"), of("J2", "CAN", Mount="SMD"), of("J3", "SPI", Fitted="use the female one"), of("J4", "I2C", Mount="THT"), of("J5", "SWD", DNP="no"), of("J6", "PWR", Pins="6")]
    for write in (SI.as_kicad_sch, SI.as_xml, SI.as_net):
        found = {x["designator"]: CN.doubt(x, facts(HEADER)) for x in T.read_bom(write(tmp_path, parts))[0]}
        assert found == {"J1": None, "J2": ("Mount", "SMD"), "J3": ("Fitted", "use"), "J4": None, "J5": None, "J6": ("Pins", "6 pins")}, (write.__name__, found)
    # the Altium reader still drops such words, so nobody can say what its line held: these wait for a part number, as they did
    assert not any("row" in x for x in T.read_bom(SI.as_schdoc(tmp_path, parts))[0])


def test_the_footprints_name_makes_a_description():
    for name, said in ((HEADER, "Pin header, 1x04, 2.54 mm pitch, vertical"), (JST, "Connector JST SH SM04B-SRSS-TB, 1x04, mounting pins, 1 mm pitch, horizontal"),
                       (USB_C, "USB-C receptacle GCT USB4105-xx-A, 16P, top mounted, horizontal"), (BLOCK, "Terminal block Phoenix MKDS-1,5-2-5.08, 1x02, 5.08 mm pitch, horizontal"),
                       ("Connector_PinSocket_2.54mm:PinSocket_1x08_P2.54mm_Vertical_SMD_Pin1Right", "Pin socket, 1x08, 2.54 mm pitch, vertical, SMD, pin 1 right")):
        assert CN.words(k(name)) == said, (CN.words(k(name)), said)


# ------------------------------------------------------------------ in a run
@lite
def test_a_connector_goes_out_without_a_part_number_and_says_so(tmp_path):
    got = build(tmp_path, [f"J1,UART,{JST},", f"J2,Conn_01x04,{HEADER},", f"J3,SM04B-SRSS-TB,{JST},"])
    for name, said in (("UART", "Connector JST SH SM04B-SRSS-TB, 1x04, mounting pins, 1 mm pitch, horizontal"), ("Conn_01x04", "Pin header, 1x04, 2.54 mm pitch, vertical")):
        it = got[name]
        assert it["status"] == "ready" and it["description"] == said and not it["par"].get("Manufacturer Part Number"), (name, why(it))
        assert any("Manufacturer Part Number is empty: a connector built from the footprint its line names" in w for w in it["release_check"]["warnings"]), it["release_check"]
        assert it["field_sources"]["Description"] == "the footprint's name"
    assert got["SM04B-SRSS-TB"]["status"] == "ready", why(got["SM04B-SRSS-TB"])                   # the Value is that footprint's own number


@lite
def test_a_word_nobody_vouches_for_holds_and_is_quoted(tmp_path):
    rows = [f"J1,Micro USB,{JST},", f"J2,BMP280,{HEADER},", f"J3,UART,{HEADER},Female header 1x4", f"J4,CAN,{HEADER},Samtec TSW-104-07-F-S", "J5,Debug,PinHeader_1x04,"]
    got = {i["par"].get("Value"): i for i in build(tmp_path, rows).values()}
    assert {v: i["status"] for v, i in got.items()} == dict.fromkeys(("Micro USB", "BMP280", "UART", "CAN", "Debug"), "held"), {v: why(i) for v, i in got.items()}
    for value, said in (("Micro USB", "the Value cell says 'Micro', 'USB', which the footprint's name does not"), ("BMP280", "the Value cell says 'BMP280', which"), ("UART", "the Description cell says 'Female header', which"),
                        ("CAN", "the Description cell says 'Samtec', 'TSW-104-07-F-S', which"), ("Debug", "the Footprint cell says 'PinHeader_1x04', which is not the whole name of KiCad's footprint")):
        assert f"Manufacturer Part Number is empty: {said}" in why(got[value]), why(got[value])


@lite
def test_an_order_number_or_a_word_in_the_number_cell_still_holds(tmp_path):
    got = build(tmp_path, [f"J1,CAN,{JST},,C160404,", f"J2,UART,{HEADER},,,Header"], head="Designator,Value,Footprint,Description,LCSC Part Number,Mfr. Part #")
    for name, said in (("CAN", "the LCSC number cell says 'C160404', which nobody has looked up"), ("UART", "the part number cell says 'Header'")):           # nobody has looked up what C160404 is
        assert got[name]["status"] == "held" and said in why(got[name]), why(got[name])


@lite
def test_a_dash_is_no_number_and_a_note_is_read(tmp_path):
    head = "Designator,Value,Footprint,Description,Mfr. Part #,Notes"
    got = build(tmp_path, [f"J1,UART,{HEADER},,-,", f"J2,CAN,{HEADER},,,female header", f"J3,SPI,{HEADER},,,Samtec TSW-104-07-F-S", f"J4,I2C,{HEADER},,,vertical"], head=head)
    assert {n: i["status"] for n, i in got.items()} == {"UART": "ready", "CAN": "held", "SPI": "held", "I2C": "ready"}, {n: why(i) for n, i in got.items()}
    assert "the Notes cell says 'female header'" in why(got["CAN"]), why(got["CAN"])
    (it,) = build(tmp_path, [f"J1,UART,{HEADER}"], head="Designator,Value,Footprint (all female)").values()
    assert "Manufacturer Part Number is empty: the title 'Footprint (all female)' says 'female', which the footprint's name does not" in why(it), why(it)


@lite
def test_every_line_of_the_part_is_asked(tmp_path):
    (it,) = build(tmp_path, [f"J1,UART,{HEADER},", f"J2,UART,{HEADER},female header"]).values()
    assert it["status"] == "held" and "Manufacturer Part Number is empty: the Description cell of J2 says 'female header'" in why(it), why(it)


@lite
def test_a_line_edited_later_is_asked_again(tmp_path):
    ok, bad = [f"J1,UART,{HEADER},"], [f"J1,UART,{HEADER},female header"]
    assert build(tmp_path, ok)["UART"]["status"] == "ready"
    held = build(tmp_path, bad)["UART"]
    assert held["status"] == "held" and "the Description cell says 'female header'" in why(held), why(held)
    assert build(tmp_path, ok)["UART"]["status"] == "ready"


@lite
def test_two_connectors_of_one_value_keep_their_names_in_any_order(tmp_path):
    """The name 'UART' went to whichever line stood first, so a list sorted anew held the released one as a changed part (stress test, 12-23)."""
    rows = [f"J1,UART,{HEADER},", f"J2,UART,{JST},"]
    lands = lambda got: {n: (i["status"], i["source"]["footprint"]) for n, i in got.items()}
    first = lands(build(tmp_path, rows))
    assert first == {"UART": ("ready", k(HEADER)), "UART-" + JST.split(":")[1]: ("ready", k(JST))}, first
    again = build(tmp_path, rows[::-1])
    assert lands(again) == first, {n: why(i) for n, i in again.items()}
    alone = build(tmp_path, rows[1:])                                                       # the header is gone: the socket keeps its own name
    assert lands(alone) == {n: x for n, x in first.items() if n != "UART"}, {n: why(i) for n, i in alone.items()}
    build(tmp_path, rows)
    third = build(tmp_path, [f"J3,UART,{XH},", *rows], http=None)                          # a new one above both takes a name of its own
    assert {n: x for n, x in lands(third).items() if n in first} == first and len(third) == 3, {n: why(i) for n, i in third.items()}


@lite
def test_a_release_anyway_covers_what_it_said_and_no_word_more(tmp_path):
    """The hold named the first word only, so a person's yes to 'GPS' let every later word through (testers 12-23: 13 of 15 edited lists)."""
    first = [f"J1,GPS,{HEADER},"]
    assert build(tmp_path, first)["GPS"]["status"] == "held"
    assert build(tmp_path, first, allow=["GPS"], user="pat", reason="checked")["GPS"]["status"] == "ready"
    for rows, said in (([f"J1,GPS,{HEADER},female header"], "the Description cell says 'female header'"), ([*first, f"J2,GPS,{HEADER},2x2 box"], "the Description cell of J2 says '2x2', 'box'")):
        it = build(tmp_path, rows)["GPS"]
        assert it["status"] == "held" and f"the Value cell says 'GPS' and {said}, which the footprint's name does not" in why(it), why(it)
        assert build(tmp_path, first)["GPS"]["status"] == "ready"                              # what was let go stays so
    it = build(tmp_path, [f"J1,GPS,{HEADER},{' '.join(f'word{n}' for n in range(20))}"])["GPS"]
    assert "; 9 more words like these (" in why(it) and "word10" in why(it) and "word11" not in why(it), why(it)          # (a long remark is counted, and told apart)


@lite
def test_your_rules_can_hold_every_part_without_a_number(tmp_path):
    rules = {**RU.DEFAULTS, "release": {**RU.DEFAULTS["release"], "mpn": "hold"}}
    it = build(tmp_path, [f"J1,UART,{HEADER},"], rules=rules)["UART"]
    assert it["status"] == "held" and "fields: Manufacturer Part Number is empty" in it["hold_reasons"], why(it)


@lite
def test_a_plan_no_run_compared_is_not_let_go(tmp_path):
    # the librarian says which footprint every line was compared with (item["librarian"]["connector"]); a plan of an older version, or of
    # another command, says nothing, and a pick by hand may have put another connector's footprint under the part since
    build(tmp_path, [f"J1,UART,{HEADER},"])
    out = tmp_path / "out"
    it = next(i for i in json.loads((out / "plan.json").read_text(encoding="utf-8")) if i["name"] == "UART")
    mine = lambda item: [m for r, m in RC.check_item(item, out)[0] if "Part Number" in m]
    assert it["librarian"]["connector"] == it["source"]["footprint"] == k(HEADER) and mine(it) == []
    old = json.loads(json.dumps(it)); del old["librarian"]["connector"]
    assert mine(old) == ["Manufacturer Part Number is empty"]
    for land in (JST, "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"):
        other = json.loads(json.dumps(it)); other["source"]["footprint"] = k(land)
        assert mine(other) == ["Manufacturer Part Number is empty"], land


def test_a_socket_for_a_header_on_the_same_land_is_another_part():
    # nothing but the footprint's name says which part it is, so a changed name waits for a person as a changed part number does
    land = LANDS[HEADER]
    def of(name, mpn="", ref="J"):
        sym = sexpr.first(sexpr.parse(TL.ksym("Conn_01x04", ["1", "2", "3", "4"], ref)), "symbol")
        fp = FP.of_kicad(sym, land.replace(HEADER.split(":")[1], name), part="UART")
        return {**fp, "identity": {**fp["identity"], "mpn": mpn}, "symbol": {**fp["symbol"], "file": {"designator": ref + "?"}}}      # (as a .SchLib gives it)
    kinds = lambda a, b: {c["class"] for c in CD.diff(a, b) if c["what"] == "footprint"}
    a, b = HEADER.split(":")[1], SOCKET.split(":")[1]
    assert kinds(of(a), of(b)) == {"identity"}
    assert kinds(of(a, "TSW-104"), of(b, "TSW-104")) == kinds(of(a, "", "R"), of(b, "", "R")) == {"geometry-minor"}
