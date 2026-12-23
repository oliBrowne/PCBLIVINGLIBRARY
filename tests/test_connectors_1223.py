"""A plug, socket or pin header with no part number, on the KiCad footprint its line names (12-23: 808 parts on 254 of 589 real lists
were held for the missing number alone). Plain functions, no pytest needed: python3 -m tests.run_all test_connectors_1223"""
import json
from pathlib import Path
from unittest import mock

from ecadlib import bom_triage as T, change_diff as CD, connectors as CN, fingerprint as FP, release_check as RC, rules as RU, sexpr
from tests import test_librarian as TL
from tests.fixtures_lite import lite

GOLD = Path(__file__).parent / "fixtures" / "kicad_golden"
HEADER = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
JST = "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"
LANDS = {f: (GOLD / (f.split(":")[1] + ".kicad_mod")).read_text(encoding="utf-8") for f in (HEADER, JST)}
XH = "Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical"
SOCKET = "Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical"
BLOCK = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"
USB_C, UFL = "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", "Connector_Coaxial:U.FL_Molex_MCRF_73412-0110_Vertical"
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
                    (k("Connector:USB_B_Micro"), "Connector_USB:USB_Micro-B_Molex_47346-0001"), ("standard:USB_Micro-B_Receptacle", "Connector_USB:USB_Micro-B_Molex_47346-0001")):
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
    for land, texts in ((HEADER, (("GPS", "GPS"), ("BMP280", "BMP280"), ("female header", "female"), ("socket", "socket"), ("Header 1x06", "1x06"), ("6 pin", "6 pin"), ("Header 6", "6"),
                                  ("4 pin 2.0mm", "2.0mm"), ("Header right angle", "right angle"), ("SMD header", "SMD"), ("Screw_Terminal_01x04", "Screw"), ("RJ45", "RJ45"), ("JST XH", "JST"),
                                  ("Molex 4 pin", "Molex"), ("USB-C", "USB-C"), ("Stiftleiste", "Stiftleiste"), ("\u6392\u9488", "\u6392\u9488"), ("shrouded header", "shrouded"),
                                  ("dual row header", "dual row"), ("header, ICSP 6", "6"), ("ICSP6", "ICSP6"), ("CON6", "CON6"), ("Samtec TSW-104-07-F-S", "Samtec"), ("4x2", "4x2"), ("1.27", "1.27"))),
                        (SOCKET, (("male header", "male"), ("Header, 4-Pin", "Header"), ("PinHeader_1x04", "PinHeader"))),
                        (XH, (("JST PH", "PH"), ("S4B-XH-A", "S4B-XH-A"), ("XH-2AW", "2AW"), ("Header, 4-Pin", "Header"), ("Grove", "Grove"), ("plug", "plug"))),
                        (JST, (("BM04B-SRSS-TB", "BM04B-SRSS-TB"), ("vertical", "vertical"))), (BLOCK, (("terminal block 3 way", "3 way"), ("spring terminal", "spring"))),
                        (USB_C, (("Micro USB", "Micro"), ("USB_B_Micro", "B_Micro"), ("USB4125-GF-A", "USB4125-GF-A"), ("USB-C plug", "plug"), ("USB3.1 Type C", "USB3.1"))), (UFL, (("SMA", "SMA"),))):
        for text, word in texts:
            assert CN.unknown(text, facts(land)) == word, (land, text, CN.unknown(text, facts(land)))


def test_every_cell_of_the_line_is_asked_whatever_its_column():
    line = {"designator": "J1", "qty": "1", "footprint": HEADER, "value": "UART"}
    clear = lambda **more: CN.doubt({**line, **more}, facts(HEADER))
    assert clear() is None and clear(footprint=HEADER.split(":")[1]) is None and clear(mpn="-") is None and clear(datasheet="~", manufacturer="", description="4 pins") is None
    for more, said in (({"footprint": "PinHeader_1x04"}, ("Footprint", "PinHeader_1x04")), ({"footprint": "Mine:PinHeader_1x04_P2.54mm_Vertical"}, ("Footprint", "Mine:PinHeader_1x04_P2.54mm_Vertical")),
                       ({"lcsc": "C2337"}, ("LCSC number", "C2337")), ({"mpn_cell": "TBD"}, ("part number cell", "TBD")), ({"manufacturer": "Molex"}, ("Manufacturer", "Molex")),
                       ({"datasheet": "http://a.b/c.pdf"}, ("Datasheet", "http://a.b/c.pdf")), ({"altium_design_item_id": "Header 6"}, ("Design Item ID", "6")),
                       ({"other_cells": "Gender: female | Price: 1.20"}, ("Gender", "female")), ({"other_cells": "Pins: 6"}, ("Pins", "6 Pins")), ({"other_cells": "Row spacing: 2"}, ("Row spacing", "2")),
                       ({"loose_cells": "column 7: use the socket"}, ("column 7", "use")), ({"loose_cells": "column 7: 6"}, ("column 7", "6")),
                       ({"bom_hold": "row 7 has 9 cells"}, ("", "")), ({"bom_note": "the footprint was not used"}, ("", ""))):
        assert clear(**more) == said, (more, clear(**more))
    for more in ({"other_cells": "Pins: 4 | Price: 0.12 | Stock: 6 | Unit Price: $1.5 | Cost: \u20b928.00"}, {"loose_cells": "Mid X: 12.5 | Rotation: 90 | Layer: top | Item: 6"}, {"other_cells": "Gender: male"}):
        assert clear(**more) is None, (more, clear(**more))


@lite
def test_the_reader_keeps_the_columns_it_has_no_use_for_when_there_is_no_part_number(tmp_path):
    bom = tmp_path / "b.csv"
    read = lambda *rows: T.read_bom((bom.write_text("\n".join(rows) + "\n", encoding="utf-8"), bom)[1])[0]
    got = read("Item,Designator,Value,Footprint,MPN,Mid X,Layer,", f"1,J1,UART,{HEADER},,12.5,top,use a female one", f"2,J2,CAN,{HEADER},,13.5,top,", f"3,J3,SPI,{HEADER},TSW-104-07-F-S,1,top,x")
    assert [x.get("loose_cells") for x in got] == ["Mid X: 12.5 | Layer: top | column 8: use a female one", "Mid X: 13.5 | Layer: top", None], got
    assert [CN.doubt(x, facts(HEADER)) for x in got] == [("column 8", "use"), None, ("part number cell", "TSW-104-07-F-S")]


def test_the_footprints_name_makes_a_description():
    for name, said in ((HEADER, "Pin header, 1x04, 2.54 mm pitch, vertical"), (JST, "Connector JST SH SM04B-SRSS-TB, 1x04, 1 mm pitch, horizontal"),
                       (USB_C, "USB-C receptacle GCT USB4105-xx-A, 16P, top mounted, horizontal"), (BLOCK, "Terminal block Phoenix MKDS-1,5-2-5.08, 1x02, 5.08 mm pitch, horizontal"),
                       ("Connector_PinSocket_2.54mm:PinSocket_1x08_P2.54mm_Vertical_SMD_Pin1Right", "Pin socket, 1x08, 2.54 mm pitch, vertical, SMD")):
        assert CN.words(k(name)) == said, (CN.words(k(name)), said)


# ------------------------------------------------------------------ in a run
@lite
def test_a_connector_goes_out_without_a_part_number_and_says_so(tmp_path):
    got = build(tmp_path, [f"J1,UART,{JST},", f"J2,Conn_01x04,{HEADER},", f"J3,SM04B-SRSS-TB,{JST},"])
    for name, said in (("UART", "Connector JST SH SM04B-SRSS-TB, 1x04, 1 mm pitch, horizontal"), ("Conn_01x04", "Pin header, 1x04, 2.54 mm pitch, vertical")):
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
    for value, said in (("Micro USB", "the Value says 'Micro', which the footprint's name does not"), ("BMP280", "the Value says 'BMP280', which"), ("UART", "the Description says 'Female', which"),
                        ("CAN", "the Description says 'Samtec', which"), ("Debug", "the Footprint says 'PinHeader_1x04', not the whole name of KiCad's footprint")):
        assert f"Manufacturer Part Number is empty: {said}" in why(got[value]), why(got[value])


@lite
def test_an_order_number_or_a_word_in_the_number_cell_still_holds(tmp_path):
    got = build(tmp_path, [f"J1,CAN,{JST},,C160404,", f"J2,UART,{HEADER},,,Header"], head="Designator,Value,Footprint,Description,LCSC Part Number,Mfr. Part #")
    for name, said in (("CAN", "the LCSC number says 'C160404'"), ("UART", "the part number cell says 'Header'")):           # nobody has looked up what C160404 is
        assert got[name]["status"] == "held" and said in why(got[name]), why(got[name])


@lite
def test_a_dash_is_no_number_and_a_note_is_read(tmp_path):
    head = "Designator,Value,Footprint,Description,Mfr. Part #,Notes"
    got = build(tmp_path, [f"J1,UART,{HEADER},,-,", f"J2,CAN,{HEADER},,,female header", f"J3,SPI,{HEADER},,,Samtec TSW-104-07-F-S", f"J4,I2C,{HEADER},,,vertical"], head=head)
    assert {n: i["status"] for n, i in got.items()} == {"UART": "ready", "CAN": "held", "SPI": "held", "I2C": "ready"}, {n: why(i) for n, i in got.items()}
    assert "the Notes says 'female'" in why(got["CAN"]), why(got["CAN"])


@lite
def test_every_line_of_the_part_is_asked(tmp_path):
    (it,) = build(tmp_path, [f"J1,UART,{HEADER},", f"J2,UART,{HEADER},female header"]).values()
    assert it["status"] == "held" and "Manufacturer Part Number is empty: the Description of J2 says 'female'" in why(it), why(it)


@lite
def test_a_line_edited_later_is_asked_again(tmp_path):
    ok, bad = [f"J1,UART,{HEADER},"], [f"J1,UART,{HEADER},female header"]
    assert build(tmp_path, ok)["UART"]["status"] == "ready"
    held = build(tmp_path, bad)["UART"]
    assert held["status"] == "held" and "the Description says 'female'" in why(held), why(held)
    assert build(tmp_path, ok)["UART"]["status"] == "ready"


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
