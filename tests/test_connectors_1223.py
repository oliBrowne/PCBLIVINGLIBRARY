"""A plug, socket or pin header with no part number, on the KiCad footprint its line names (12-23: 808 parts on 254 of 589 real lists
were held for the missing number alone). Plain functions, no pytest needed: python3 -m tests.run_all test_connectors_1223"""
import json
from pathlib import Path
from unittest import mock

from ecadlib import connectors as CN, librarian as L, release_check as RC, rules as RU
from tests import test_librarian as TL
from tests.fixtures_lite import lite

GOLD = Path(__file__).parent / "fixtures" / "kicad_golden"
HEADER = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
JST = "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"
LANDS = {f: (GOLD / (f.split(":")[1] + ".kicad_mod")).read_text(encoding="utf-8") for f in (HEADER, JST)}
k = lambda name: "kicad:" + name
GENERIC = k("Connector_Generic:Conn_01x04")


def build(tmp_path, rows, head="Designator,Value,Footprint,Description", **kw):
    """The plan of these lines, over the tests' small KiCad library with a pin header and a JST socket in it."""
    with mock.patch.dict(TL.FOOTS, LANDS):
        http = kw.pop("http", None) or TL.FakeHTTP()
        items, _ = TL.run(tmp_path, http=http, bom="\n".join([head, *rows]) + "\n", sources=["kicad", "standard"], **kw)
    return {n: dict(i, par={p["name"]: p["value"] for p in i["parameters"]}) for n, i in items.items()}


# ------------------------------------------------------------------ the rule alone
def test_only_symbols_that_number_the_contacts_go_without_a_part_number():
    land = k(HEADER)
    for sym in (GENERIC, k("Connector_Generic:Conn_02x05_Odd_Even"), k("Connector_Generic_MountingPin:Conn_01x04_MountingPin"),
                k("Connector:Conn_01x04_Pin"), k("Connector:Screw_Terminal_01x02"), "standard:Conn_01x04_MountingPin"):
        assert CN.plain(sym, land), sym
    usb, coax = k("Connector_USB:USB_Micro-B_Molex_47346-0001"), k("Connector_Coaxial:SMA_Amphenol_132289_EdgeMount")
    assert CN.plain(k("Connector:USB_B_Micro"), usb) and CN.plain(k("Connector:Conn_Coaxial"), coax) and CN.plain("standard:USB_Micro-B_Receptacle", usb)
    for sym, fp in ((k("Connector:USB_B_Micro"), land), (k("Connector:Conn_Coaxial"), land),              # a kind on another kind's land
                    (k("Connector:Barrel_Jack_Switch"), k("Connector_BarrelJack:BarrelJack_Horizontal")),   # each maker numbers his own way
                    (k("Connector:Micro_SD_Card"), k("Connector_Card:microSD_HC_Hirose_DM3AT-SF-PEJM5")),
                    (k("Connector:RJ45_LED"), k("Connector_RJ:RJ45_Amphenol_RJHSE538X")), (k("Device:LED"), land), (GENERIC, ""), ("", land),
                    (GENERIC, k("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")), (GENERIC, "local:Mine:PinHeader_1x04_P2.54mm_Vertical"),
                    (GENERIC, "standard:Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"), (GENERIC, "easyeda:C124378")):
        assert not CN.plain(sym, fp), (sym, fp)


def test_a_line_that_says_another_connector_contradicts_the_footprint():
    xh, usb_c = k("Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical"), k("Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12")
    for text, land in (("Micro USB", usb_c), ("USB_B_Micro", usb_c), ("USB-C", k(HEADER)), ("Conn_01x04_Female", k(HEADER)), ("JST XH", k(JST)),
                       ("XH-2AW", k(JST)), ("Header 1x06", k(HEADER)), ("6 pin", k(HEADER)), ("XH2.54-6P", xh), ("4 pin 2.0mm", k(HEADER)),
                       ("Header right angle", k(HEADER)), ("SMA", k("Connector_Coaxial:U.FL_Molex_MCRF_73412-0110_Vertical")),
                       ("Screw_Terminal_01x04", k(HEADER)), ("USB_C_Plug_USB2.0", usb_c), ("Molex 4 pin", xh), ("RJ45", k(HEADER)),
                       ("Conn_01x04_Male", k("Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical")), ("IDC", xh), ("Grove", xh),
                       ("FPC 4P", k(HEADER)), ("W\u00fcrth 4 pos", xh), ("XT60", k("Connector_AMASS:AMASS_XT30U-F_1x02_P5.0mm_Vertical"))):
        said = CN.clash([("Value", text)], "", land)
        assert said and land.split(":")[-1] in said, (text, land, said)
    for text, land in (("GPS", k(HEADER)), ("Conn_01x04", k(HEADER)), ("Conn_01x04_Pin", k(HEADER)), ("4 pins", k(HEADER)), ("servo 0", k(HEADER)),
                       ("UART 3.3V", k(HEADER)), ("Header 4 2.54mm male straight", k(HEADER)), ("JST XH2.54 4P", xh), ("E-stop XH-4", xh),
                       ("JST GH1.25", k("Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical")), ("USB_C_Receptacle_USB2.0_16P", usb_c),
                       ("USB Type-C 16 pin", usb_c), ("I2C 4x1", k(HEADER)), ("BM04B-SRSS-TB", k("Connector_JST:JST_SH_BM04B-SRSS-TB_1x04-1MP_P1.00mm_Vertical")),
                       ("CLK 1x04 100mil", k(HEADER)), ("Wuerth", k("Connector_Wuerth:Wuerth_WR-WTB_64800411622_1x04_P1.50mm_Vertical"))):
        assert CN.clash([("Value", text)], "", land) is None, (text, CN.clash([("Value", text)], "", land))
    assert "1x4" in CN.clash([], GENERIC, k("Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical"))         # the symbol's own count
    assert CN.clash([("Value", "J1")], k("Connector:USB_A"), k("Connector_USB:USB_B_TE_5787834_Vertical"))     # and its own kind


def test_no_footprint_contradicts_its_own_name():
    # (all 8,016 of KiCad's were tried on 12-23; these are the shapes of name that once did)
    for name in ("Connector_Harwin:Harwin_Gecko-G125-FVX0605L0X_2x03_P1.25mm_Vertical", "Connector:NS-Tech_Grove_1x04_P2mm_Vertical",
                 "Connector_Samtec_HSEC8:Samtec_ERM8-005-XX.X-DV_2x05_P0.8mm_Terminal", "Connector_Wire:SolderWire-2sqmm_1x02_P7.8mm_D2mm_OD3.9mm",
                 "Connector_USB:USB_Mini-B_AdamTech_MUSB-B5-S-VT-TSMT-1_SMD_Vertical", "Connector_Hirose:Hirose_DF12_DF12C3.0-10DS-0.5V_2x05_P0.50mm_Vertical",
                 "Connector_FFC-FPC:Jushuo_AFC07-S06FCA-00_1x6-1MP_P0.50_Horizontal", HEADER, JST):
        for text in (name.split(":")[1], name.split(":")[1].replace("_", " "), CN.words(k(name))):
            assert CN.clash([("Value", text)], "", k(name)) is None, (text, CN.clash([("Value", text)], "", k(name)))
            assert CN.other_number(text, k(name)) is None, (text, CN.other_number(text, k(name)))


def test_a_number_that_is_not_the_footprints_own_is_named():
    xh = k("Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical")
    gct = k("Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal")
    for text, land in (("B4B-XH-A", xh), ("B4B-XH-A(LF)(SN)", xh), ("USB4105-GF-A", gct), ("GCT USB4105", gct), ("TEMP2", xh), ("5V/12V", xh),
                       ("FH12-24S-0.5SH(55)", k("Connector_FFC-FPC:Hirose_FH12-24S-0.5SH_1x24-1MP_P0.50mm_Horizontal")), ("ToF 1", xh),
                       ("Molex 502386-0970", k("Connector_Molex:Molex_CLIK-Mate_502386-0970_1x09-1MP_P1.25mm_Horizontal"))):
        assert CN.other_number(text, land) is None, (text, CN.other_number(text, land))
    for text, land in (("S4B-XH-A", xh), ("BMP280", k(HEADER)), ("USB4125-GF-A", gct), ("Phoenix 1987096", xh), ("W\u00fcrth 614 004 190 021", xh),
                       ("Molex 43650-0500", k("Connector_Molex:Molex_Micro-Fit_3.0_43650-0515_1x05_P3.00mm_Vertical")), ("HC-05", k(HEADER)),
                       ("USB40851", k("Connector_USB:USB_C_Receptacle_GCT_USB4085"))):
        assert CN.other_number(text, land), (text, land)


def test_the_footprints_name_makes_a_description():
    for name, said in ((HEADER, "Pin header, 1x04, 2.54 mm pitch, vertical"), (JST, "Connector JST SH SM04B-SRSS-TB, 1x04, 1 mm pitch, horizontal"),
                       ("Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", "USB-C receptacle GCT USB4105-xx-A, 16P, top mounted, horizontal"),
                       ("TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
                        "Terminal block Phoenix MKDS-1,5-2-5.08, 1x02, 5.08 mm pitch, horizontal"),
                       ("Connector_PinSocket_2.54mm:PinSocket_1x08_P2.54mm_Vertical_SMD_Pin1Right", "Pin socket, 1x08, 2.54 mm pitch, vertical, SMD")):
        assert CN.words(k(name)) == said, (CN.words(k(name)), said)


# ------------------------------------------------------------------ in a run
@lite
def test_a_connector_goes_out_without_a_part_number_and_says_so(tmp_path):
    got = build(tmp_path, [f"J1,GPS,{JST},", f"J2,Conn_01x04,{HEADER},", f"J3,SM04B-SRSS-TB,{JST},"])
    for name, said in (("GPS", "Connector JST SH SM04B-SRSS-TB, 1x04, 1 mm pitch, horizontal"), ("Conn_01x04", "Pin header, 1x04, 2.54 mm pitch, vertical")):
        it = got[name]
        assert it["status"] == "ready" and it["description"] == said and not it["par"].get("Manufacturer Part Number"), (name, it.get("hold_reasons"))
        assert any("Manufacturer Part Number is empty: a connector built from the footprint its line names" in w for w in it["release_check"]["warnings"]), it["release_check"]
        assert it["field_sources"]["Description"] == "the footprint's name"
    assert got["SM04B-SRSS-TB"]["status"] == "ready", got["SM04B-SRSS-TB"].get("hold_reasons")          # the Value is that footprint's own number


@lite
def test_a_connector_whose_line_says_something_else_is_held(tmp_path):
    rows = [f"J1,Micro USB,{JST},", f"J2,BMP280,{HEADER},", f"J3,UART,{HEADER},Female header 1x4", f"J4,CAN,{HEADER},Samtec TSW-104-07-F-S",
            "J5,Debug,PinHeader_1x04,"]
    got = {i["par"].get("Value"): i for i in build(tmp_path, rows).values()}
    why = {v: " | ".join(i.get("hold_reasons") or []) for v, i in got.items()}
    assert {v: i["status"] for v, i in got.items()} == dict.fromkeys(got, "held") and len(got) == 5, why
    assert "connector: the Value says Micro USB" in why["Micro USB"] and "connector: the Description says Female" in why["UART"], why
    assert "the Value says 'BMP280': if that is the part's number" in why["BMP280"], why
    assert "Manufacturer Part Number is empty" in why["CAN"] and "Manufacturer Part Number is empty" in why["Debug"], why


@lite
def test_an_order_number_or_a_word_in_the_number_cell_still_holds(tmp_path):
    got = build(tmp_path, [f"J1,GPS,{JST},,C160404,", f"J2,UART,{HEADER},,,Header"], head="Designator,Value,Footprint,Description,LCSC Part Number,Mfr. Part #")
    for name in ("GPS", "UART"):                                                    # nobody has looked up what C160404 is
        assert got[name]["status"] == "held" and any("Manufacturer Part Number" in r for r in got[name]["hold_reasons"]), got[name].get("hold_reasons")


@lite
def test_a_dash_is_no_number_and_a_note_is_read(tmp_path):
    head = "Designator,Value,Footprint,Description,Mfr. Part #,Notes"
    got = build(tmp_path, [f"J1,UART,{HEADER},,-,", f"J2,CAN,{HEADER},,,female header", f"J3,SPI,{HEADER},,,Samtec TSW-104-07-F-S",
                           f"J4,I2C,{HEADER},,,solder by hand"], head=head)
    assert {n: i["status"] for n, i in got.items()} == {"UART": "ready", "CAN": "held", "SPI": "held", "I2C": "ready"}, {
        n: i.get("hold_reasons") for n, i in got.items()}
    assert any("connector: the Notes says female" in r for r in got["CAN"]["hold_reasons"]), got["CAN"]["hold_reasons"]


@lite
def test_every_line_of_the_part_is_asked(tmp_path):
    got = build(tmp_path, [f"J1,UART,{HEADER},", f"J2,UART,{HEADER},female header"])
    (it,) = got.values()
    assert it["status"] == "held" and any("BOM line J2: connector: the Description says female" in r for r in it["hold_reasons"]), it["hold_reasons"]


@lite
def test_a_line_edited_later_is_asked_again(tmp_path):
    ok, bad = [f"J1,UART,{HEADER},"], [f"J1,UART,{HEADER},female header"]
    assert build(tmp_path, ok)["UART"]["status"] == "ready"
    held = build(tmp_path, bad)["UART"]
    assert held["status"] == "held" and any("connector: the Description says female" in r for r in held["hold_reasons"]), held.get("hold_reasons")
    assert build(tmp_path, ok)["UART"]["status"] == "ready"


@lite
def test_your_rules_can_hold_every_part_without_a_number(tmp_path):
    rules = {**RU.DEFAULTS, "release": {**RU.DEFAULTS["release"], "mpn": "hold"}}
    it = build(tmp_path, [f"J1,UART,{HEADER},"], rules=rules)["UART"]
    assert it["status"] == "held" and "fields: Manufacturer Part Number is empty" in it["hold_reasons"], it.get("hold_reasons")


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
