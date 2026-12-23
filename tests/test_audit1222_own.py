"""Audit 2026-12-21, holes a wrong part could still be released through, the person's own files first: an own footprint
is compared with the package the line names by its pads and not by its name (SEC-21).
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_own"""
import contextlib, io, json, re

from ecadlib import altium_forms as AF, altium_lib as AL, altium_menu as AM, change_cli as CC, change_diff as CD, \
    change_gate as CG, cliutil as CU, fingerprint as FP, footprint_check as FC, footprint_rules as FR, fp_edit as FE, \
    librarian as L, parity as PY, parts_export as PE, release_check as RC, resolve as RS, rules as RU, stdparts as SP, term as TM
from tests import test_datasheet_batch as TB, test_hold_matrix as HM, test_librarian as TL
from tests.fixtures_lite import lite


# ------------------------------------------------------------------ SEC-21: an own footprint of the wrong size

def _land(std, density=None, edit=()):
    """The pads of a standard land, as a footprint of the person's own would hold them; edit: (pattern, new) pairs."""
    text = SP.build(std, density)[0]
    for old, new in edit:
        text, n = re.subn(old, new, text)
        assert n, old
    return text


def _own(name, text, folder="ICs", kind=None, mpn="", maker="", row=None, symbol="kicad:Lib:X", **ln):
    """(hold, note) of one BOM line built on the own footprint `name`."""
    st = {"footprint": {"source": f"local:Mine:{name}"}, "symbol": {"source": symbol}, "kind": kind, "verify": [], "tried": []}
    item = {"name": "P", "folder": f"Components/{folder}", "description": ln.get("description", ""),
            "parameters": [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Manufacturer", "value": maker}]}
    return L.own_land_clash(st, item, dict(ln, manufacturer=maker, mpn=mpn), dict({"status": "found"}, **(row or {})), kind, text)


RES = dict(folder="Resistors", kind="R", mpn="RC0603FR-0710KL", maker="Yageo", value="10k", description="RES 10K OHM 1% 1/10W 0603")
IC = dict(value="LM358", mpn="LM358DR", maker="Texas Instruments")

# (what is wrong, own name, the standard land whose pads it has, the line, what the hold names)
WRONG = [
    ("0402 pads on an 0603", "MYRES", "R_0402_1005Metric", RES, "0603"),
    ("0805 pads on an 0603", "MYRES", "R_0805_2012Metric", RES, "0603"),
    ("the footprint's name lies", "R_0603_1608Metric", "R_0402_1005Metric", RES, "0603"),
    ("only the part number says 0603", "MYRES", "R_0402_1005Metric", dict(RES, description="RES 10K OHM 1% 1/10W"), "part number"),
    ("SOT-323 pads for a SOT-23", "MYSOT", "SOT-323_SC-70", dict(folder="Transistors", value="BC847", description="TRANS NPN 45V 0.1A SOT-23"), "SOT-23"),
    ("SMA pads for an SMB", "MYDIO", "D_SMA", dict(folder="Diodes", kind="D", value="SMBJ5.0A", description="TVS DIODE 5V 9.2V DO214AA SMB"), "SMB"),
    ("5.3 mm pads for a 3.9 mm body", "MYSO8", "SOIC-8_5.3x5.3mm_P1.27mm", dict(IC, description='IC OPAMP 8-SOIC (0.154", 3.90mm Width)'), "SOIC-8"),
    ("TSSOP pads for a SOIC", "MYSO8", "TSSOP-8_4.4x3mm_P0.65mm", dict(IC, description="IC OPAMP GP 2 CIRCUIT 8SOIC"), "SOIC-8"),
    ("case D pads for a case A", "MYTANT", "CP_EIA-7343-31_Kemet-D", dict(folder="Capacitors", kind="CP", mpn="T491A106K016AT", maker="KEMET",
     value="10uF", description="CAP TANT 10UF 16V 10%"), "CP_EIA-3216"),
    ("4x4 pads for a 3x3 body", "MYQFN", "QFN-16-1EP_4x4mm_P0.65mm_EP2.1x2.1mm", dict(IC, description="IC REG BUCK 16-QFN (3x3)"), "3x3"),
]


def test_an_own_footprint_with_another_packages_pads_is_held():
    for what, name, std, ln, said in WRONG:
        hold, note = _own(name, _land(std), **ln)
        assert hold and hold.startswith(f"footprint: the land built is {name} (your own: ") and said in hold and not note, (what, hold, note)


def test_an_own_footprint_of_that_package_stays_ready():
    right = [("MYRES", "R_0603_1608Metric", RES), ("C0603", "C_0603_1608Metric", dict(RES, folder="Capacitors", kind="C", mpn="", description="CAP CER 0.1UF 50V X7R 0603")),
             ("MYSOT", "SOT-23", dict(folder="Transistors", value="BC847", description="TRANS NPN 45V 0.1A SOT-23")),
             ("MYDIO", "D_SMB", dict(folder="Diodes", kind="D", value="SMBJ5.0A", description="TVS DIODE 5V 9.2V DO214AA SMB")),
             ("MYSO8", "SOIC-8_3.9x4.9mm_P1.27mm", dict(IC, description='IC OPAMP 8-SOIC (0.154", 3.90mm Width)')),
             ("MYSO8W", "SOIC-8_5.3x5.3mm_P1.27mm", dict(value="W25Q32", mpn="W25Q32JVSSIQ", maker="Winbond", description="IC FLASH 32MBIT SOIC-8")),
             ("MYQFN", "QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm", dict(IC, description="IC REG BUCK 16-QFN (3x3)"))]
    for name, std, ln in right:
        for density in (None, "A", "B", "C"):                       # a house's longer and shorter pads: IPC most, nominal, least
            assert _own(name, _land(std, density), **ln) == (None, None), (name, std, density)


def test_the_numbers_count_for_kicads_symbol_and_not_for_ones_own():
    turned = _land("SOT-23", edit=[(r'\(pad "1"', '(pad "x"'), (r'\(pad "3"', '(pad "1"'), (r'\(pad "x"', '(pad "3"')])
    ln = dict(folder="Transistors", value="BC847", description="TRANS NPN 45V 0.1A SOT-23")
    assert _own("MYSOT", turned, **ln)[0]
    assert _own("MYSOT", turned, symbol="local:Mine:BC847", **ln) == (None, None)
    exposed = _land("QFN-16-1EP_3x3mm_P0.5mm_EP1.75x1.75mm", edit=[(r'\(pad "17"', '(pad "EP"')])
    assert _own("MYQFN", exposed, **dict(IC, description="IC REG BUCK 16-QFN (3x3)")) == (None, None)


def test_an_own_footprint_nothing_names_a_package_for_is_said_and_not_held():
    hold, note = _own("MYCONN", _land("SOIC-8_3.9x4.9mm_P1.27mm"), value="XYZ1", description="Module, 8 pins")
    assert hold is None and note.startswith("footprint: your own footprint MYCONN was not compared with a standard package")
    assert _own("R_0603", _land("R_0603_1608Metric"), folder="Resistors", kind="R", value="10k") == (None, None)      # its own name says it


OWN_RES = HM.merge(HM.RES, {"bom": {"Footprint": "MYRES"},
                            "files": {"mylib/Mine.pretty/MYRES.kicad_mod": _land("R_0603_1608Metric").replace("R_0603_1608Metric", "MYRES")}})


@lite
def test_the_librarian_holds_it_and_releases_the_right_one(tmp_path, monkeypatch):
    good = HM.run(OWN_RES)[0]
    assert good["status"] == "ready" and good["source"]["footprint"] == "local:Mine:MYRES", (good["status"], good.get("hold_reasons"))
    small = {"mylib/Mine.pretty/MYRES.kicad_mod": _land("R_0402_1005Metric").replace("R_0402_1005Metric", "MYRES")}
    bad = HM.run(HM.merge(OWN_RES, {"files": small}))[0]
    assert bad["status"] == "held" and any("the land built is MYRES (your own" in h and "0603" in h for h in bad["hold_reasons"]), bad.get("hold_reasons")


# ------------------------------------------------------------------ U1: an own diode symbol and an own footprint the other way round

LINE = '(fp_line (start {} {}) (end {} {}) (stroke (width 0.2) (type solid)) (layer "{}"))'
BOX = "".join(LINE.format(*c, "F.Fab") for c in ((-2.3, -1.5, 2.3, -1.5), (2.3, -1.5, 2.3, 1.5), (2.3, 1.5, -2.3, 1.5), (-2.3, 1.5, -2.3, -1.5)))


def _poly(*pts, fill="solid"):
    return f'(fp_poly (pts {" ".join(f"(xy {x} {y})" for x, y in pts)}) (stroke (width 0.1) (type solid)) (fill {fill}) (layer "F.SilkS"))'


def _two(marks, turned=False, name="MY_SMA", x=2, box=BOX):
    """An own land of two pads, pad 1 on the left (turned: at the top), with these drawings and a body outline."""
    pad = '(pad "{}" smd rect (at {} 0) (size 2.5 1.8) (layers "F.Cu" "F.Paste" "F.Mask"))'
    text = f'(footprint "{name}" (layer "F.Cu") (attr smd) {box} {marks} {pad.format(1, -x)} {pad.format(2, x)})'
    if turned:
        text = re.sub(r"\((start|end|xy|at) (\S+) ([^\s)]+)\)", r"(\1 \3 \2)", text).replace("(size 2.5 1.8)", "(size 1.8 2.5)")
    return text


# what the footprint draws, and the pad it says is the cathode
MARKED = [("a line beside pad 1", LINE.format(-3.65, -1.7, -3.65, 1.7, "F.SilkS"), "1"),
          ("a line beside pad 2", LINE.format(3.65, -1.7, 3.65, 1.7, "F.SilkS"), "2"),
          ("a band on the body, fab only", LINE.format(-1.6, -1.5, -1.6, 1.5, "F.Fab") + LINE.format(-1.4, -1.5, -1.4, 1.5, "F.Fab"), "1"),
          ("a filled band", _poly((-1.8, -1.5), (-1.3, -1.5), (-1.3, 1.5), (-1.8, 1.5)), "1"),
          ("the diode's sign, its tip to pad 1", "".join(LINE.format(*c, "F.SilkS") for c in (
              (-0.6, 0, 0.6, -0.8), (-0.6, 0, 0.6, 0.8), (0.6, -0.8, 0.6, 0.8), (-0.6, -0.8, -0.6, 0.8))), "1"),
          ("the diode's sign as a filled triangle, its tip to pad 2", _poly((0.6, 0), (-0.6, -0.8), (-0.6, 0.8)), "2"),
          ("a small triangle beside pad 1", _poly((-3.4, 0), (-3.8, -0.3), (-3.8, 0.3)), "1")]
UNREAD = [("nothing", ""), ("lines above and below", LINE.format(-2, -1.7, 2, -1.7, "F.SilkS") + LINE.format(-2, 1.7, 2, 1.7, "F.SilkS")),
          ("a line at both ends", LINE.format(-3.65, -1.7, -3.65, 1.7, "F.SilkS") + LINE.format(3.65, -1.7, 3.65, 1.7, "F.SilkS"))]
OWN = {"symbol": "local:My:SS310", "footprint": "local:Mine:MY_SMA"}


def _direction(text, one, two, device="diode", source=OWN):
    return [m for lvl, rule, m in FR.check(text, symbol_pins={"1": one, "2": two}, geometry=False, device=device, source=source)
            if rule == "pinmap" and lvl == "error"]


def test_an_own_symbol_against_the_cathode_mark_of_an_own_footprint_is_held():
    for what, marks, cathode in MARKED:
        for turned in (False, True):
            text = _two(marks, turned)
            assert FR.cathode_pad(FR.survey(text)) == cathode, (what, turned)
            right, wrong = (("K", "A"), ("A", "K")) if cathode == "1" else (("A", "K"), ("K", "A"))
            assert _direction(text, *right) == [], (what, turned)
            assert "placed backwards" in " ".join(_direction(text, *wrong)), (what, turned)
            assert not FR.direction_unread(text, {"1": "A", "2": "K"}, "MY_SMA", "diode"), what


def test_an_own_footprint_with_no_mark_is_said_and_not_held():
    for what, marks in UNREAD:
        text = _two(marks)
        assert FR.cathode_pad(FR.survey(text)) is None and _direction(text, "A", "K") == [], what
        assert FR.direction_unread(text, {"1": "A", "2": "K"}, "MY_SMA", "diode"), what
    text = _two("")
    for land, pins, device in (("D_SMA", {"1": "K", "2": "A"}, "diode"), ("MY_R", {"1": "1", "2": "2"}, None),
                               ("MY_SMA", {"1": "1", "2": "2"}, "diode"), ("MY_CONN", {"1": "+", "2": "-"}, None)):
        assert not FR.direction_unread(text, pins, land, device), land


def test_a_bar_is_no_cathode_mark_on_a_part_that_is_no_diode():
    text = _two(MARKED[0][1])                                    # a tantalum's bar is its +
    assert _direction(text, "+", "-", "capacitor") == [] and _direction(text, "+", "-", None) == []


@lite
def test_the_librarian_says_that_the_direction_was_not_checked(tmp_path, monkeypatch):
    pin = '(pin passive line (at {} 0 {}) (length 2.54) (name "{}" (effects (font (size 1.27 1.27)))) (number "{}" (effects (font (size 1.27 1.27)))))'
    sym = ('(kicad_symbol_lib (version 20231120) (generator "x") (symbol "1N4148W-7-F" (in_bom yes) (on_board yes) (property "Reference" "D" '
           '(at 0 0 0)) (property "Value" "1N4148W-7-F" (at 0 0 0)) (property "Footprint" "Mine:MY_D" (at 0 0 0)) (symbol "1N4148W-7-F_1_1" '
           + pin.format(-3.81, 0, "A", 1) + pin.format(3.81, 180, "K", 2) + ")))")
    box = "".join(LINE.format(*(v * k for v in c), layer) for k, layer in ((1, "F.Fab"), (1.6, "F.CrtYd")) for c in (
        (-1.4, -0.9, 1.4, -0.9), (1.4, -0.9, 1.4, 0.9), (1.4, 0.9, -1.4, 0.9), (-1.4, 0.9, -1.4, -0.9)))
    pads = lambda marks: _two(marks, name="MY_D", x=1.65, box=box).replace("(size 2.5 1.8)", "(size 0.9 1.2)")
    for marks, status in (("", "ready"), (LINE.format(-2.3, -1, -2.3, 1, "F.SilkS"), "held")):
        part = HM.merge(HM.DIODE, {"bom": {"Footprint": "MY_D"}, "files": {
            "mylib/My.kicad_sym": sym, "mylib/Mine.pretty/MY_D.kicad_mod": pads(marks)}})
        item = HM.run(part)[0]
        assert item["source"]["symbol"].startswith("local:"), item["source"]
        assert item["status"] == status, (item["status"], item.get("hold_reasons"), item["source"])
        said = any("the direction was not checked" in r for r in item["librarian"]["review"])
        assert said == (status == "ready"), item["librarian"]["review"]


# ------------------------------------------------------------------ SEC-24: a default never contradicts what is said of the part

CAP16 = {"mpn": "GRM155R71C104KA88D", "value": "100nF", "description": "CAP CER 0.1UF 16V X7R 0402"}      # 1C is 16 V, K is 10%
PLAIN = {"mpn": "", "value": "100nF", "description": "CAP CER 0402"}


def _denied(name, value, ln, listing=None):
    return RU.denied_default(name, value, RU.stated(ln, listing, ln.get("mpn", "")))


def test_a_default_is_not_written_against_the_line_the_listing_or_the_part_number():
    for name, value, ln, listing in [
            ("Voltage Rating", "50V", CAP16, None), ("Voltage Rating", "50 V", dict(PLAIN, description="CAP CER 0.1UF 16 VDC"), None),
            ("Voltage", "50", dict(PLAIN, description="CAP 0402 16V"), None),
            ("Voltage Rating", "50V", dict(CAP16, description=""), None),                        # only the part number says 16 V
            ("Voltage Rating", "50V", PLAIN, {"src_description": "CAP CER 0.1UF 6.3V X5R 0402"}),
            ("Voltage Rating", "50V", PLAIN, {"src_lcsc": "16V 100nF X7R 0402"}), ("Voltage Rating", "50V", dict(PLAIN, value="100nF/16V"), None),
            ("Voltage Rating", "50V", dict(PLAIN, other_cells="Rating: 16V"), None), ("Tolerance", "0.1%", CAP16, None),
            ("Tolerance", "1%", dict(PLAIN, other_cells="Tolerance: 5%"), None), ("Dielectric", "C0G", CAP16, None),
            ("Power Rating", "0.25W", {"mpn": "", "value": "10k", "description": "RES 10K OHM 1% 1/10W 0603"}, None),
            ("RoHS", "Yes", dict(PLAIN, other_cells="RoHS: No"), None),
            ("Operating Temperature", "-55°C ~ 125°C", dict(PLAIN, description="CAP CER -30°C ~ 85°C"), None)]:
        assert _denied(name, value, ln, listing), (name, value, ln, listing)


def test_a_default_that_nothing_contradicts_is_written():
    for name, value, ln, listing in [
            ("Voltage Rating", "50V", PLAIN, None), ("Voltage Rating", "16V", CAP16, None), ("Voltage Rating", "16 V", CAP16, {"src_description": "CAP 16V"}),
            ("Tolerance", "10%", CAP16, None), ("RoHS", "Yes", CAP16, None), ("Company", "Acme", CAP16, None), ("Lifecycle", "Active", CAP16, None),
            ("RoHS", "Yes", dict(PLAIN, other_cells="RoHS: yes"), None), ("Dielectric", "X7R", CAP16, None),
            ("Power Rating", "0.1W", {"mpn": "", "value": "10k", "description": "RES 10K OHM 1% 1/10W 0603"}, None)]:
        assert _denied(name, value, ln, listing) is None, (name, value, _denied(name, value, ln, listing))


@lite
def test_the_librarian_leaves_the_field_empty_and_says_so(tmp_path, monkeypatch):
    rules = {"parameters": {"defaults": {"Voltage Rating": "16V", "Tolerance": "10%", "Company": "Acme"}}}
    item = HM.run(HM.merge(HM.CAP, {"rules": rules}))[0]                  # CL10B104KB8NNNC, CAP CER 0.1UF 50V X7R 0603: K is 10%
    got = {p["name"]: p["value"] for p in item["parameters"]}
    assert item["status"] == "ready" and "Voltage Rating" not in got and got["Company"] == "Acme" and got["Tolerance"] == "10%", (item["status"], got)
    assert any(r.startswith("default not written: Voltage Rating '16V'") for r in item["librarian"]["review"]), item["librarian"]["review"]


# ------------------------------------------------------------------ U8: rules that require no part number release no unidentified part

NO_NUMBER = {"parameters": {"required": ["Manufacturer", "Datasheet"]}}


def _bare(part, rules=NO_NUMBER, **cells):
    """A part of the matrix with its part number, maker and description taken out of the BOM line, so no part search finds it."""
    empty = {"bom": dict({"MPN": "", "Manufacturer": "", "Description": ""}, **cells), "search": dict.fromkeys(part.get("search") or {}, "")}
    return HM.run(HM.merge(part, dict(empty, rules=rules)))[0]


@lite
def test_a_part_known_by_its_value_alone_is_asked_for_its_package(tmp_path, monkeypatch):
    loose = {"Value": "1N4148W or similar"}                       # (no part number; '1N4148W' alone is one: bom_triage.value_number)
    for land in ("D_SOD-123", "SOD-123"):
        item = _bare(HM.DIODE, Footprint=land, **loose)
        said = " ".join(item["hold_reasons"])
        assert item["status"] == "held" and "only this BOM says which package 1N4148W or similar has" in said and \
            "no part number to look it up" in said, said
        item = _bare(HM.DIODE, Footprint=land)
        said = " ".join(item["hold_reasons"])
        assert item["status"] == "held" and "only this BOM says which package 1N4148W has" in said and \
            "no part search has confirmed it" in said, said
    for names, required in (({}, []), ({"Manufacturer Part Number": "MPN"}, ["Datasheet"])):         # nothing required; house names
        for value in (loose, {}):
            assert _bare(HM.DIODE, rules={"parameters": {"required": required, "names": names}}, **value)["status"] == "held"
    named = _bare(HM.DIODE, rules={"parameters": {"required": ["MPN"], "names": {"Manufacturer Part Number": "MPN"}}}, **loose)
    assert [h for h in named["hold_reasons"] if "package" in h] == [] and named["status"] == "held"      # (its empty field holds it, once)


@lite
def test_resistors_and_capacitors_with_no_part_number_still_go(tmp_path, monkeypatch):
    for part in (HM.RES, HM.CAP):
        item = _bare(part)
        assert item["status"] == "ready", (item["name"], item.get("hold_reasons"))
    numbered = HM.run(HM.merge(HM.DIODE, {"rules": NO_NUMBER}))[0]                      # with its number and a listing: as before
    assert numbered["status"] == "ready", numbered.get("hold_reasons")


# ------------------------------------------------------------------ X6: another symbol on a released part is no cosmetic change

def _changes(folder, a, b, sources=None):
    fps = []
    for n, sym in enumerate((a, b)):
        AL.write_schlib(folder / f"{n}.SchLib", [sym])
        fps.append({"symbol": FP.altium_symbol(AL.read_schlib(folder / f"{n}.SchLib")[1][0])[0]})
    return CD.diff(*fps, sources)


@lite
def test_another_symbol_on_a_released_part_is_asked(tmp_path, monkeypatch):
    two = lambda name, prefix, names=("1", "2"): AL.ic_symbol(name, [
        {"num": n, "name": x, "type": "passive", "side": s} for n, x, s in zip("12", names, ("left", "right"))], designator=prefix)
    asked = lambda ch: CG.decide(ch, CG.POLICY)["action"] == "hold"
    for a, b in (("C?", "R?"), ("D?", "R?"), ("R?", "TH?"), ("U?", "Q?")):                      # another kind of part
        ch = _changes(tmp_path, two("ONE", a), two("OTHER", b))
        assert asked(ch) and any("another kind of part" in c["text"] for c in ch), (a, b, ch)
    kicad, own = {"symbol": "kicad:Amplifier_Operational:LM358"}, {"symbol": "local:Mine:TL072"}
    ch = _changes(tmp_path, two("LM358", "U?"), two("TL072", "U?"), (kicad, own))               # another name from another library
    assert asked(ch) and "replaced by" in ch[0]["text"], ch
    assert asked(_changes(tmp_path, two("ONE", "R?"), AL.ic_symbol("ONE", [{"num": n, "name": n, "type": "passive", "side": "left"} for n in "123"],
                                                                 designator="R?")))              # another number of pins, as before


@lite
def test_a_renamed_or_restyled_symbol_with_the_same_pins_stays_cosmetic(tmp_path, monkeypatch):
    us, iec = (AL.resistor_symbol("Resistor", style=s) for s in ("us", "iec"))
    renamed = AL.resistor_symbol("RES")
    kicad, std = {"symbol": "kicad:Device:R"}, {"symbol": "standard:Resistor"}
    for a, b, sources in ((us, iec, None), (us, iec, (kicad, std)), (us, renamed, None), (us, renamed, (kicad, kicad)), (us, renamed, (None, std))):
        ch = _changes(tmp_path, a, b, sources)
        assert ch and CD.worst(ch) == "cosmetic", ch
    box = lambda prefix: AL.ic_symbol("ONE", [{"num": n, "name": n, "type": "passive", "side": "left"} for n in "12"], designator=prefix)
    assert CD.worst(_changes(tmp_path, box("U?"), box("D?"))) == "cosmetic"                      # the same symbol, the part filed anew
    assert CD.worst(_changes(tmp_path, box("J?"), box("CN?"))) == "cosmetic"


# ------------------------------------------------------------------ T15: two balls with each other's name on a small grid

def _grid(rows, cols, gone=(), swap=(), pad='smd circle', size="0.25 0.25", turn=0, shift=0.0):
    """The findings on the ball names of a grid: rows lettered from the top, balls left out, two names exchanged."""
    names = dict(zip(swap, swap[::-1]))
    text = '(footprint "BGA-X" (layer "F.Cu") (attr smd)'
    for i in range(rows):
        for j in range(cols):
            n = f"{'ABCDEFGH'[i]}{j + 1}"
            if n not in gone:
                x, y = (j - (cols - 1) / 2 + shift * (i % 2)) * 0.5, (i - (rows - 1) / 2) * 0.5
                for _ in range(turn):
                    x, y = -y, x
                text += f' (pad "{names.get(n, n)}" {pad} (at {x:g} {y:g}) (size {size}) (layers "F.Cu" "F.Paste" "F.Mask"))'
    return [m for lvl, rule, m in FC.check(text + ")") if rule == "bga" and lvl == "error"]


SMALL = [(2, 3, ()), (3, 2, ()), (3, 3, ("B2",)), (3, 3, ()), (3, 4, ()), (4, 4, ("B2", "B3", "C2", "C3")), (2, 6, ()), (4, 4, ())]


def test_two_exchanged_balls_of_a_small_grid_are_held():
    for rows, cols, gone in SMALL:
        last = f"{'ABCDEFGH'[rows - 1]}{cols}"
        for swap in (("A2", "B1"), ("A1", last), ("A1", f"A{cols}"), ("A2", last)):
            for turn in range(4):
                assert _grid(rows, cols, gone, swap, turn=turn), (rows, cols, gone, swap, turn)


def test_right_small_grids_and_sockets_with_an_a_and_a_b_side_stay():
    for rows, cols, gone in SMALL + [(2, 2, ()), (4, 5, ("A3", "C4")), (6, 5, ()), (3, 4, ("B1", "B2", "B3", "B4"))]:
        for turn in range(4):
            assert _grid(rows, cols, gone, turn=turn) == [], (rows, cols, gone, turn)
    assert not [m for m in _grid(4, 4, shift=0.5) if "disagree" in m]                       # staggered columns
    for name in ("USB_C_Receptacle_GCT_USB4085", "USB_C_Receptacle_GCT_USB4115-03-C"):       # A1 A4 .. A12 over B12 .. B1
        side = [1, 4, 5, 6, 7, 8, 9, 12]
        pad = 'thru_hole circle (at {} {}) (size 0.65 0.65) (drill 0.4)' if "4085" in name else 'smd rect (at {} {}) (size 0.3 1)'
        pads = [(f"A{n}", 0.5 * k, 0) for k, n in enumerate(side)] + [(f"B{n}", 0.5 * k, 1.5) for k, n in enumerate(side[::-1])]
        text = f'(footprint "{name}" (layer "F.Cu") ' + " ".join(f'(pad "{n}" {pad.format(x, y)} (layers "*.Cu" "*.Mask"))' for n, x, y in pads) + ")"
        assert not [m for _, rule, m in FC.check(text) if "disagree" in m], name


# ------------------------------------------------------------------ small faults: SEC-10, X15, X16
def test_the_altium_scripts_start_windows_programs_with_their_folder():
    """A bare name is looked for in the current folder first: the project's, where a wscript.exe can lie."""
    assert AM.system32({"SystemRoot": "D:\\WINNT\\"}, windows=True) == "D:\\WINNT\\System32"
    for odd in ({}, {"SystemRoot": ""}, {"SystemRoot": "\\\\server\\x"}, {"SystemRoot": 'C:\\a" b'}, {"SystemRoot": "Windows"}):
        assert AM.system32(odd, windows=True) == AM.SYSTEM32, odd
    assert AM.system32({"SystemRoot": "D:\\WINNT"}, windows=False) == AM.SYSTEM32
    assert f"\r\nsystem32={AM.system32()}\r\n" in AM.ini_text()
    text = AM.pas_text() + AF.dialog_pas_text()
    assert text.count("System32('") == 3 and not re.findall(r"(?<!System32\()'\w+\.exe", text)
    assert "Setting('system32', '" + AM.SYSTEM32 + "')" in text
    assert AM.script_command_line("X\\", "J", folder="D:\\W").startswith('D:\\W\\wscript.exe //B')


def _said(main, *argv):
    """(exit code, what is printed) of a command, its errors in the words of the command line (cliutil.friendly)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code
        except Exception as e:
            known = CU.friendly(e)
            assert known, f"an internal error: {type(e).__name__}: {e}"
            code = print(known[0]) or known[2]
    return code, out.getvalue()


@lite
def test_a_damaged_file_is_named_and_is_no_internal_error(tmp_path, monkeypatch):
    text = _land("R_0603_1608Metric")
    AL.write_pcblib(tmp_path / "a.PcbLib", [AL.footprint_from_kicad(text)])
    for name, content, why in (("empty", "", "it is empty"), ("cut", text[:len(text) // 2], "unclosed"), ("word", "hello world", "no footprint"),
                               ("plan", "[{}]", "a.kicad_mod")):
        (tmp_path / "a.kicad_mod").write_text(content, encoding="utf-8")
        code, said = _said(PY.main, "pair", tmp_path / "a.kicad_mod", tmp_path / "a.PcbLib")
        assert code == 2 and why in said and "a.kicad_mod" in said, (name, code, said)
    (tmp_path / "a.kicad_mod").write_text(text, encoding="utf-8")
    assert _said(PY.main, "pair", tmp_path / "a.kicad_mod", tmp_path / "a.PcbLib") == (0, "match\n")
    plan = tmp_path / "plan.json"
    for half in ("symbol", "footprint"):
        plan.write_text(json.dumps([{"name": "A", "parameters": [], "status": "ready", "symbol": {}, "footprint": {}, half: "R"}]), encoding="utf-8")
        for main, argv in ((CC.main, ("show", plan, "A")), (CC.main, ("status", plan)), (PE.main, (plan, "-o", tmp_path / "x.csv"))):
            code, said = _said(main, *argv)
            assert code == 2 and f'A: "{half}" must be an object' in said, (argv, code, said)
    plan.write_text('[{"name": "A", "sym', encoding="utf-8")
    for argv in (("status", plan), ("status", tmp_path), ("show", plan, "A")):
        code, said = _said(CC.main, *argv)
        assert code == 2 and "not valid JSON: cut short or damaged" in said and "no held changes" not in said, (argv, code, said)
    plan.unlink()
    assert _said(CC.main, "status", plan)[0] == 2
    plan.write_text("[]", encoding="utf-8")                      # a library with no part yet is no fault
    assert _said(CC.main, "status", plan)[0] == 0


@lite
def test_same_net_takes_only_pads_that_are_there(tmp_path, monkeypatch):
    (tmp_path / "plan.json").write_text('[{"name": "J1"}]', encoding="utf-8")
    pads = [{"number": n, "x": i, "y": 0, "w": 0.5, "h": 0.5} for i, n in enumerate(("1", "2", "T", ""))]
    got = {"spec": {"name": "J", "package_type": "custom", "pad_table": {"unit": "mm", "pads": pads}}, "symbol": {"pins": []}}
    do = lambda cmd, **kw: FE.edit(tmp_path / "plan.json", "J1", cmd, got=got, **kw)["J1"]
    for group in ("1,ZZ9", "1,2,3", "t,1"):
        try:
            do("same-net", groups=[group])
        except ValueError as e:
            assert "J1 has no pad" in str(e) and "its pads: 1, 2, T)" in str(e), e
        else:
            raise AssertionError(f"{group}: saved")
    assert do("same-net", groups=["1,2"])["same_net"] == [["1", "2"]]
    assert do("rename", pairs=["T=3"])["rename"] == {"T": "3"}
    assert do("same-net", groups=["1,3"])["same_net"] == [["1", "2"], ["1", "3"]]      # its new name
    # a rename makes no second pad 1, so pad 2 keeps its number, and a group written before it does too
    FE.edit(tmp_path / "plan.json", "J1", "undo", got=got)
    do("rename", pairs=["2=1"])
    assert do("same-net", groups=["2,T"], renamed={})["same_net"] == [["2", "T"]]


# ------------------------------------------------------------------ a pick, and the look at the maker's drawing (#488)

@lite
def test_a_pick_keeps_what_the_look_said_of_the_other_half(tmp_path, monkeypatch):
    """A pick ends in the last step of a run, which now compares the pads with the maker's drawing, and it has no reader to
    look with: a symbol picked for a released part was refused ("the datasheet source is off"). What was said of pads that
    are replaced goes with them."""
    monkeypatch.setenv("ECADLIB_NO_ARCHIVE", "1")
    symbol, land = "Regulator_Switching:XBK4316", "Package_DFN_QFN:VQFN-16-1EP_3x3mm_P0.5mm_EP1.45x1.45mm"
    wider = HM.drawn_sizes("outlines", 17, lead_span=4.0, lead_width=0.24, lead_length=0.4, lead_pitch=0.5, exposed_size=1.68)
    monkeypatch.setattr(TL, "FOOTS", dict(TL.FOOTS, **{land: SP.build(land.split(":")[1])[0]}))
    http = TB.PdfHTTP({}, syms={symbol: TL.ksym("XBK4316", [p["num"] for p in HM.READ["pins"]], "U")})
    off = "footprint: the pads built from the read do not fit the maker's drawing"
    for i, (look, kind, ref, status) in enumerate([(None, "symbol", symbol, "ready"), (wider, "symbol", symbol, "held"),
                                                   (wider, "footprint", land, "ready")]):
        d = tmp_path / str(i)
        d.mkdir()
        was = HM.run(HM.merge(HM.QFN, {"look": look} if look else {}), into=d)[0]
        assert was["status"] == ("held" if look else "ready") and was["librarian"]["land_check"]["status"] == ("differs" if look else "leads")
        got = RS.choose(d / "out" / "plan.json", was["name"], kind, f"kicad:{ref}", src=RS.Sources(http=http), user="pat")
        assert got["status"] == status and got["source"] == f"kicad:{ref}", (look, kind, got)
        assert [h.startswith(f"verify: {off}") for h in got["hold_reasons"]] == [True] * (status == "held"), got["hold_reasons"]
        now = json.loads((d / "out" / "plan.json").read_text(encoding="utf-8"))[0]
        assert ("land_check" in now["librarian"]) == (kind == "symbol"), now["librarian"]


@lite
def test_the_ready_parts_with_less_paste_in_altium_are_counted_at_the_end(tmp_path, monkeypatch):
    """A library written before 2026-12-21 has no paste on plated holes: only the release check's report said so."""
    old = f"footprint paste openings of pads: KiCad 4 / Altium 0 ({PY.OLD_PASTE}: build the part again to get it)"
    assert PY.paste_note([("A", []), ("B", ["parity: a 3D model on one side only"])]) is None
    assert PY.paste_note([("A", [f"parity: {old}"]), ("B", [])])[0].startswith("1 ready part has less solder paste")
    said = PY.paste_note((f"P{i}", [old]) for i in range(7))[0]
    assert said.startswith("7 ready parts have less") and said.endswith("P0, P1, P2, P3, P4 ...")
    rows = [{"name": n, "status": st, "result": st, "failures": "", "warnings": w} for n, st, w in (
        ("J1", "ready", f"parity: {old}"), ("J2", "held", f"parity: {old}"), ("R1", "ready", ""))]
    out = io.StringIO()
    RC.print_result(rows, tmp_path / "plan.json", tmp_path / "release_check", TM.Term(stream=out))
    assert "1 ready part has less solder paste" in " ".join(out.getvalue().split()), out.getvalue()


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_audit1222_own"]))
