"""Reads that were right and could not be built, or were built a little wrong (2026-12-23)."""
import copy
import json

from ecadlib import datasheet as D, ds_route as DR, footprint_adv as FA


def _dim(lo, nom, hi):
    return {"min": lo, "nom": nom, "max": hi, "unit": "mm"}


def _side(box):
    return round(box[2] - box[0], 3), round(box[3] - box[1], 3)


def test_each_body_side_grows_once():
    """691214110002: 7.05 +/-0.15 by 7.4 +/-0.3. The length grew x to 7.2, near enough to 7.4 to be grown again to 7.7."""
    spec = {"body_length": _dim(6.9, 7.05, 7.2), "body_width": _dim(7.1, 7.4, 7.7)}
    assert _side(FA._to_max(spec, (0, 0, 7.05, 7.4))) == (7.2, 7.7)
    assert _side(FA._to_max(spec, (0, 0, 7.4, 7.05))) == (7.7, 7.2)            # length down the page
    assert _side(FA._to_max(spec, (0, 0, 7.05, 9.0))) == (7.2, 9.0)            # one side is another dimension's
    assert _side(FA._to_max(dict(spec, body_length=None), (0, 0, 7.05, 7.4))) == (7.05, 7.7)
    near = {"body_length": _dim(9.8, 10.0, 10.2), "body_width": _dim(10.0, 10.1, 10.2)}
    assert _side(FA._to_max(near, (0, 0, 10.1, 10.0))) == (10.2, 10.2)
    exact = {"body_length": {"nom": 7.3}, "body_width": _dim(7.1, 7.4, 7.7)}   # no tolerance: its side is still its own
    assert _side(FA._to_max(exact, (0, 0, 7.4, 7.3))) == (7.7, 7.3)


def mta(label="dia .040 +.010/-.000", second=None, **kw):
    """640456-2's read (TE C-640456): two posts given one by one, the hole in the table's default pad, in inches."""
    pads = [{"number": "1", "x": 0, "y": 0, "label": label, "drill": None},
            {"number": "2", "x": -0.1, "y": 0, "label": second or label, "drill": None}]
    return dict({"name": "TE_MTA-100_1x02_P2.54mm_Vertical", "package_type": "connector", "pin_count": 2, "pitch": 2.54,
                 "body_length": 5.08, "body_width": _dim(5.334, 5.715, 6.096), "unresolved": [],
                 "pad_table": {"unit": "in", "y_axis": "up", "view": "top", "origin": "pin1", "footprint_origin": "pin1",
                               "default_pad": {"type": "tht", "drill": 0.04}, "pads": pads,
                               "body": {"x1": -0.15, "y1": -0.1, "x2": 0.05, "y2": 0.125}}}, **kw)


def test_the_hole_may_be_printed_at_each_pad():
    assert DR.table_drill(mta()) == {"nom": 1.016}
    assert DR.ring_sized_pads(mta()) and D.tht_copper_unread(mta()) is None
    for label in ("PIN #1, hole phi0.040", "\u00d8.040", "2x \u03c6.040 \u00b1.003", "hole .040", "Drill 0.040 in", ".040 dia hole"):
        assert (DR.table_drill(mta(label)) is not None) is (label != ".040 dia hole"), label


def test_a_label_that_is_not_the_hole_is_no_hole():
    for label in ("", ".040", ".040 SQUARE", "post dia .040", "pin dia .040", "lead \u00d8.040", "dia .025", "pin 1 .040",
                  "hole .040, land .070", "pin 1 dia .040", "POST 2, \u00d8.040", "circuit 1 dia .040 \u00b1.003", "hole \u00d8.040 pad \u00d8.070", "pilot hole .040", "dia .040 / .070", "pad dia .040"):
        assert DR.table_drill(mta(label)) is None, label
        assert D.tht_copper_unread(mta(label)), label
    assert DR.table_drill(mta(second="dia .050")) is None                      # one pad's label prints another hole
    bare = mta()
    bare["pad_table"]["pads"][1]["label"] = None
    assert DR.table_drill(bare) is None                                        # one pad says nothing of its hole
    assert not DR.ring_sized_pads(mta(terminal_width={"nom": 1.05}))           # the pin is as wide as the "hole"


def test_two_holes_at_single_pads_are_no_one_hole():
    s = mta()
    s["pad_table"]["pads"][1].update(drill=0.05, label="dia .050")
    assert DR.table_drill(s) is None
    lug = mta()
    lug["pad_table"]["pads"].append({"number": "SH", "x": 0.3, "y": 0, "type": "tht", "role": "shield", "drill": 0.09,
                                     "label": "hole \u00d8.090"})
    assert not DR.ring_sized_pads(lug) and D.tht_copper_unread(lug)
    metric = copy.deepcopy(mta())
    metric["pad_table"]["unit"] = "mm"                                         # .04 mm: no hole
    assert not DR.ring_sized_pads(metric)


# ---- a terminal block's "End"
def test_end_marks_a_place_and_names_no_pin():
    first = [("1", "1"), ("2", "2")]
    from ecadlib import crosscheck as CC
    assert CC.names_none(first, CC._end_unnamed([("1", "1"), ("2", "End")]))
    for pins in ([("1", "End"), ("2", "2")], [("1", "V+"), ("2", "End")], [("1", "1"), ("2", "End stop")], [("1", "1"), ("3", "End")]):
        assert CC._end_unnamed(pins) == pins, pins


# ---- a round two-lead LED lamp
LTL_NOTES = ["No pin numbers printed; the drawing marks the CATHODE lead (flat/dot side). Numbered here 1 = cathode, 2 = anode "
             "(KiCad LED convention)."]
SAYS = ["pin numbers and anode/cathode order not printed (only a CATHODE label beside one lead, dot denotes cathode)"]


def lamp(first=None, two=None, pins=(("1", "K"), ("2", "A")), notes=LTL_NOTES, said="LED RED CLEAR T-1 3/4 T/H", text="", dims=None,
         differ=("package_type",), agreed=("pin_count", "pitch"), more=()):
    from ecadlib import round_led as RL
    spec = dict({"package_type": "pin_header", "pin_count": 2, "pitch": {"nom": 2.54}, "body_length": {"nom": 5.0}, "mount": "tht",
                 "body_width": {"nom": 5.85}, "terminal_width": {"nom": 0.5}, "unresolved": ["drill (no hole size printed)"]}, **(first or {}))
    check = {"source": "second read", "status": "disagreed", "agreed": list(agreed), "disagreed": [{"field": f} for f in differ],
             "second_two": dict({"package_type": "custom", "says": SAYS}, **(two or {}))}
    return RL.land(spec, list(pins), notes, [check, *more], said, text, dims)[0]


def test_a_round_two_lead_led_takes_kicads_own_land():
    assert lamp() == "LED_D5.0mm"                                              # LTL-307EE
    kb = {"body_length": {"nom": 5.9}, "body_width": {"nom": 5.9}, "unresolved": []}      # L-7113GD: the flange, twice
    note = ["On page 1 the lead marked CATHODE is the shorter one (1.5[0.059]\u00b11 shorter than the other)."]
    says = ["the drawing labels one lead CATHODE (the shorter lead) and Fig. 1 names the leads Cathode and Anode"]
    two = {"body_length": 5.9, "body_width": 5.9, "terminal_width": 0.5, "says": says}
    kw = dict(first=dict(kb, terminal_width=None), two=two, notes=note, said="Single Color LEDs", pins=(("1", "Cathode"), ("2", "Anode")))
    assert lamp(text="T-1 3/4 (5mm) SOLID STATE LAMP", **kw) == "LED_D5.0mm"
    assert lamp(text="", **kw) is None                                         # the lens itself was never read
    assert lamp(text="T-1 3/4 (5mm) lamp, also as T-1 (3mm)", **kw) is None
    assert lamp(dict(body_length={"nom": 3.0}, body_width={"nom": 3.8}), said="LED GREEN DIFFUSED T-1 T/H") == "LED_D3.0mm"
    assert lamp(dict(drill={"nom": 0.9}), two={"body_width": 5.0}, differ=("package_type", "body_width")) == "LED_D5.0mm"   # WP7113SRC/DU


def test_what_is_not_that_lamp_is_not_taken():
    for said in ("LED RED/GREEN DIFFUSED T-1 3/4 T/H", "EMITTER IR 940NM 100MA RADIAL", "LED RED GREEN CLEAR T-1 3/4 T/H", "", None,
                 "PHOTOTRANSISTOR CLEAR T-1 3/4", "LED RED W/RESISTOR T-1 3/4 T/H", "LED RED BLINKING T-1 3/4 T/H", "LED CBI RED T-1 3/4 R/A",
                 "LED UV CLEAR T-1 3/4 T/H", "SENSOR PHOTODIODE T-1 3/4", "DIODE GEN PURP"):
        assert lamp(said=said) is None, said
    for first in ({"pin_count": 3}, {"pitch": {"nom": 5.08}}, {"pitch": {"nom": 1.27}}, {"terminal_width": {"nom": 0.8}}, {"terminal_width": None},
                  {"drill": {"nom": 1.2}}, {"body_length": {"nom": 8.0}}, {"body_width": {"nom": 3.8}}, {"body_length": {"nom": 5.85}},
                  {"package_type": "axial"}, {"pad_table": {"pads": []}, "land": {"a": 1}}, {"unresolved": ["pitch: blurred"]}, {"mount": "smd"}):
        assert lamp(first) is None, first
    assert lamp(two={"body_length": 8.0}) is None and lamp(two={"package_type": "molded"}) is None and lamp(two={"terminal_width": 0.9}) is None
    assert lamp(differ=("package_type", "pitch")) is None and lamp(agreed=("pin_count",)) is None
    assert lamp(more=[{"source": "BOM package", "status": "disagreed"}]) is None


def test_the_cathode_has_to_be_shown():
    assert lamp(pins=(("1", "1"), ("2", "2"))) is None and lamp(pins=(("1", "K"), ("2", "K"))) is None
    assert lamp(pins=(("1", "C"), ("2", "E"))) is None                         # a phototransistor
    assert lamp(pins=(("1", "A"), ("2", "K"))) == "LED_D5.0mm"                 # (numbers are KiCad's, whatever the read counted)
    for notes, says in (([], SAYS[:0]), (["The shorter lead is the anode."], SAYS), (LTL_NOTES, ["the anode (short lead) is marked"]),
                        (LTL_NOTES, []), (["The drawing labels the cathode lead."], ["one lead is labelled cathode"]),
                        (["Cathode is the shorter lead (assumed from the usual convention)."], ["cathode lead not marked"]),
                        (["Cathode at the flat side?"], ["cathode not marked"])):
        assert lamp(notes=notes, two={"says": says}) is None, (notes, says)


def test_the_thickest_lead_printed_has_to_go_into_the_hole():
    """WP7113SRC/DU and L-7113GD print 0.5 +0.25/-0.1 mm square: 0.75 is 1.06 over its corners and does not go into 0.9 mm."""
    from ecadlib import crosscheck as CC, round_led as RL
    from tests.test_cross_1222 import message
    said = {"terminal_width": {"label": "\u25a10.5(0.02) +0.25/-0.1", "unit": "mm"}}
    hole = dict(said, drill={"label": "Recommended PCB Layout \u03c60.9x2", "unit": "mm"})
    thick = {"terminal_width": {"min": 0.4, "nom": 0.5, "max": 0.75}}
    assert lamp(thick) is None and lamp({"terminal_width": {"min": 0.5, "max": 0.8}}) is None
    assert lamp(dims=said) is None                                             # read as 0.5 alone, the tolerance only in its label
    assert lamp(two={"terminal_width": 0.5, "lead_max": 0.75}) is None         # ... or only in the second read
    assert lamp(notes=[*LTL_NOTES, "Lead section is square 0.5 +0.25/-0.1 mm [0.02 in]."]) is None
    assert lamp(notes=[*LTL_NOTES, "0.7 max at the lead kink."]) is None
    assert lamp(dict(thick, drill={"nom": 0.9}), dims=hole) == "LED_D5.0mm"    # the maker prints that very hole for it
    assert lamp(dict(thick, drill={"nom": 0.9}), dims=dict(said, drill={"label": "default", "unit": "mm"})) is None
    assert lamp(dict(drill={"nom": 0.9}), dims=hole, two={"drill": 1.1}) is None
    assert lamp({"terminal_width": {"nom": 0.508}}, dims={"terminal_width": {"label": ".020 (0.5)", "unit": "in"}}) == "LED_D5.0mm"
    assert RL.largest({"nom": 0.5}, "0.5\u00b10.2") == 0.7 and RL.largest({"nom": 0.5}, "0.5 (0.7 max)") == 0.7
    msg = message("custom", 2, {"pitch": 2.54, "drill": 1.1, "terminal_width": 0.5})
    ans = json.loads(msg["content"][0]["text"])
    ans["package"]["unresolved"] = ["x" * 900]
    ans["package"]["dims"][2]["label"] = "0.5 +0.25/-0.1"
    msg["content"][0]["text"] = json.dumps(ans)
    two = CC._two_lead(msg)
    assert (two["terminal_width"], two["lead_max"], two["drill"], len(two["says"][0])) == (0.5, 0.75, 1.1, 900)


def test_an_open_entry_that_says_more_than_a_blank_holds_the_lamp():
    for u in ("drill (printed 1.1 mm for leads with solder dip)", "pad_table: the recommended layout has its holes 5.08 mm apart, leads formed",
              "holes: 1.0 or 1.2, not clear which", "land_diameter (this drawing is of the 3 mm lamp)"):
        assert lamp({"unresolved": [u]}) is None, u
        assert lamp({"unresolved": []}, two={"says": [*SAYS, u]}) is None or "3 mm" in u, u
    assert lamp(notes=[*LTL_NOTES, "PCB layout: 2 holes \u03c61.1x2."]) is None and lamp(notes=[*LTL_NOTES, "2 holes \u03c60.9, spacing 2.54."])


def test_the_side_of_the_cathode_is_said_in_words_that_are_known():
    from ecadlib.round_led import says_cathode_side as side
    for t in ("The cathode is the shorter lead.", "The cathode lead is at the flat side of the lens", "The dot marks the cathode", "Cathode: short lead",
              "The shorter lead is the cathode; the anode is the longer lead", "Cathode is marked at the flat side of the \u00f85.9 flange, page 1.",
              "the only marking is 'Cathode' on the flat side of the flange, so the cathode lead number is not assigned and pin names are left blank"):
        assert side([t]) is True, t
    for t in ("Flat side is at the anode; the cathode is the shorter lead", "The anode is next to the flat. Cathode is short lead.",
              "Anode: flat side. Cathode at the dot.", "The flat side is on the anode lead", "The flat marks the A lead", "The flat side is at '+'",
              "The flat is at the positive lead", "the marking is at the anode", "The cathode is on the side opposite the flat; cathode at the notch",
              "The flat side does not mark the cathode; the cathode is the shorter lead", "The cathode is at the flat side for the P suffix only",
              "Cathode is at the flat side. This is reversed on the P version.", "The lead next to the cathode is the shorter one",
              "The lead by the cathode is the shorter one", "The lead at the cathode is the shorter one", "The flat side is at pin 2, the cathode is the short lead",
              "The cathode is the longer lead", "The cathode is at the chamfer", "Neither lead is marked cathode", "The drawing does not mark the cathode",
              "Cathode is the short lead (KiCad convention)", "Cathode is the short lead of the 3 mm lamp", "cathode at the dot, flat at anode name not printed"):
        assert side([t]) is False, t
        assert lamp(notes=[t]) is None and lamp(two={"says": [t]}) is None, t


# ---- one plain diode whose case only its datasheet names
SHEET = """SDM10U45
SURFACE MOUNT SCHOTTKY BARRIER DIODE
Features
\u2022 Guard Ring Construction for Transient Protection
Mechanical Data
\u2022 Case: SOD-523
\u2022 Terminal Connections: Cathode Band
"""


def diode(sheet=SHEET, spec=None, said="Schottky Diodes & Rectifiers 45V 150mW", agreed=("pin_count", "body_length", "body_width", "lead_span"),
          status="agreed", more=(), pages=()):
    from ecadlib import plain_diode as PD
    s = dict({"package_type": "gullwing", "pin_count": 2, "body_length": {"min": 0.7, "max": 0.9}, "body_width": {"min": 1.1, "max": 1.3},
              "lead_span": {"min": 1.5, "max": 1.7}}, **(spec or {}))
    texts = {i + 1: t for i, t in enumerate([sheet, *pages])}
    return PD.land(s, [{"source": "second read", "status": status, "agreed": list(agreed)}, *more], texts, "SDM10U45-7-F", said)[:2]


def test_a_plain_diode_takes_the_checked_land_of_the_case_its_datasheet_names():
    assert diode() == ("D_SOD-523", "D_Schottky")
    assert diode(SHEET.replace("SCHOTTKY BARRIER", "SWITCHING"), said="DIODE GEN PURP 75V 150MA") == ("D_SOD-523", "D")


def test_what_is_not_one_plain_diode_is_not_taken():
    none = (None, None)
    for title in ("DUAL SURFACE MOUNT SCHOTTKY BARRIER DIODE", "SURFACE MOUNT SCHOTTKY BARRIER DIODE ARRAY", "SURFACE MOUNT TVS DIODE",
                  "BIDIRECTIONAL TRIGGER DIODE", "SCHOTTKY BARRIER DIODES IN SERIES", "SURFACE MOUNT PIN DIODE", "LIGHT EMITTING DIODE",
                  "SDM10U45 / SDM10U45A SCHOTTKY BARRIER DIODE", "HIGH VOLTAGE TRANSISTOR", "SCHOTTKY BRIDGE RECTIFIER"):
        assert diode(SHEET.replace("SURFACE MOUNT SCHOTTKY BARRIER DIODE", title)) == none, title
    for sheet in (SHEET.replace("Cathode Band", "See Diagram"), SHEET.replace("Cathode Band", "Anode Band"),
                  SHEET + "Anode indicated by colour band\n", SHEET + "The band is at the anode on the -R\n", SHEET.replace("Case: SOD-523", ""),
                  SHEET + "Bidirectional\n", SHEET.replace("SOD-523", "SOT-23"), SHEET.replace("SOD-523", "SOD-323"), ""):
        assert diode(sheet) == none, sheet
    assert diode(pages=["Ordering: SDM10U45WS-7 SOD-323"]) == none             # the sheet of a sister part in another case
    for said in ("Schottky Diodes & Rectifiers DUAL 45V", "DIODE ZENER 5.1V", "", "TVS DIODE 5V", "DIODE ARRAY SCHOTTKY 45V"):
        assert diode(said=said) == none, said


TURNED = ("Polarity: Cathode Band (suffix R: reverse polarity)", "Reversed polarity available", "For the opposite version add suffix R",
          "add suffix R", 'Suffix "R" on request', "Part numbers ending in R have the opposite polarity", "Polarity reversed on the -R type",
          "Reverse version: SDM10U45R", "Inverse polarity types on request", "Available in both polarities", "Reverse type SDM10U45R", "R = reverse", "SK34R for swapped polarity")
NOT_TURNED = ("Reverse Voltage 45 V, Reverse Current 1 uA", "reverse polarity protection", "Protection against reverse polarity", "Reverse Recovery Time trr",
              "Reverse Leakage at VR = 10 V", "Peak Repetitive Reverse Voltage", "reverse battery protection", "Typical Reverse Characteristics", "DC reverse, VR")


def test_a_sheet_that_sells_the_part_the_other_way_round_too():
    from ecadlib import plain_diode as PD
    for t in TURNED:
        assert PD.turned_version(t) and diode(SHEET + t + "\n") == (None, None), t
        assert lamp(text=t) is None, t
    for t in NOT_TURNED:
        assert not PD.turned_version(t) and diode(SHEET + t + "\n") == ("D_SOD-523", "D_Schottky"), t
        assert lamp(text=t) == lamp() is not None, t


def test_the_outline_has_to_be_that_cases():
    none = (None, None)
    for spec in ({"body_width": {"min": 1.6, "max": 1.8}}, {"lead_span": {"min": 2.3, "max": 2.7}}, {"lead_span": None}, {"pin_count": 3},
                 {"body_length": None}, {"unresolved": ["lead_span"]}, {"exposed_pad": {"length": 1}}, {"lead_span": {"min": 0.7, "max": 0.8}}):
        assert diode(spec=spec) == none, spec
    assert diode(status="unchecked") == none and diode(agreed=("pin_count",)) == none
    assert diode(more=[{"source": "BOM package", "status": "disagreed"}]) == none


# ---- a USB Micro-B land that numbers the shell's inner tabs 6 (KiCad's 10103594-0001LF)
def micro_b(six=((-0.985, 1.385, 1.43, 2.5), (0.935, 1.385, 1.43, 2.5)), step=0.65, name="USB_Micro-B_Amphenol_10103594-0001LF_Horizontal",
            sh=True, order="12345", ref="J38"):
    from ecadlib import stdparts as SP
    land = [[n, -1.325 + step * i, -1.765, 0.4, 1.65, 0, 0, 0] for i, n in enumerate(order)] + [["6", *p, 0, 0, 0] for p in six] + \
        ([["SH", -2.875, -1.865, 2, 1.5, 0, 0, 0]] if sh else [])
    return SP.mechanical_symbol(f"kicad:Connector_USB:{name}", ref, {p[0] for p in land}, "", land)[0]


def test_micro_b_pad_6_is_the_shell_only_out_of_the_contact_row():
    from ecadlib import stdparts as SP
    assert micro_b() == "USB_Micro-B_Receptacle_Shell6_SH" and micro_b(order="54321") == "USB_Micro-B_Receptacle_Shell6_SH"
    assert micro_b(sh=False) == "USB_Micro-B_Receptacle_Shell6"
    for kw in ({"six": ((1.925, -1.765, 0.4, 1.65),)},                         # a sixth contact in the row
               {"six": ((-0.985, 1.385, 0.4, 1.65),)}, {"six": ((3.0, -1.765, 1.43, 2.5),)}, {"step": 0.8}, {"order": "13245"}, {"ref": "U3"},
               {"six": ((-0.985, 1.385, 1.43, 2.5), (1.925, -1.765, 0.4, 1.65))}, {"name": "USB3_Micro-B_Connfly_DS1104-01"}):
        assert micro_b(**kw) is None, kw
    text, name = SP.symbol_text("USB_Micro-B_Receptacle_Shell6_SH")
    assert name == "USB_Micro-B_Receptacle_Shell6_SH" and '(number "6"' in text and '(number "SH"' in text and text.count('(name "Shield"') == 2


# ---- an audio jack: KiCad letters its pads by contact, the maker numbers them (SJ-3523-SMT)
JACK = [("1", 3.7, 2.4, 2.8, 2.2), ("2", 3.7, 11.8, 2.8, 2.8), ("3", -3.7, 4.4, 2.8, 2.2), ("4", -0.75, 15.8, 2.8, 2.6), ("", 0, 3.5, 1.7, 1.7),
        ("", 0, 10.5, 1.7, 1.7)]
KICAD = [("R", 3.7, -1.6, 2.8, 2.2), ("S", -3.7, -3.6, 2.8, 2.2), ("T", -3.7, 5.8, 2.8, 2.8), ("", 0, -2.5, 1.7, 1.7), ("", 0, 4.5, 1.7, 1.7)]
NP = "PIN\n1 sleeve sleeve\n2 tip tip\n3 ring ring\n4 NP tip switch\n"
NAMES = [("1", "sleeve"), ("2", "tip"), ("3", "ring")]


def _mod(pads, flip=1):
    """pads with y up when flip is -1"""
    return "(footprint \"X\"\n" + "\n".join(
        f'  (pad "{n}" {"smd rect" if n else "np_thru_hole circle"} (at {x} {flip * y}) (size {w} {h}) ' + ("" if n else f"(drill {w}) ") +
        ('(layers "F.Cu" "F.Mask" "F.Paste"))' if n else '(layers "*.Cu" "*.Mask"))') for n, x, y, w, h in pads) + "\n)\n"


def jack(mine=JACK, theirs=KICAD, names=NAMES, text=NP):
    from ecadlib import librarian as L
    return L.jack_numbers(_mod(mine, -1), _mod(theirs), names, text)[0]


def test_lettered_jack_pads_take_the_makers_numbers_by_place_and_name():
    assert jack() == {"S": "1", "T": "2", "R": "3"}
    assert jack(JACK[:3] + JACK[4:], text="") == {"S": "1", "T": "2", "R": "3"}


def test_a_jack_is_not_joined_unless_both_agree():
    swap = {"2": "3", "3": "2", "1": "1", "4": "4", "": ""}
    assert jack([(swap[n], *v) for n, *v in JACK]) is None                     # tip and ring numbers swapped on the drawing
    assert jack(names=[("1", "sleeve"), ("2", "ring"), ("3", "tip")]) is None  # ... or in the table
    assert jack([(n, -x, y, w, h) for n, x, y, w, h in JACK]) is None          # a mirrored view
    assert jack(text=NP.replace("4 NP", "4 tip switch")) is None               # the switched jack's pad is missing from KiCad's
    assert jack(names=NAMES + [("4", "tip switch")]) is None
    assert jack(names=[("1", "GND"), ("2", "L"), ("3", "R")]) is None and jack(names=NAMES[:2]) is None
    assert jack([(n, x + (0.2 if n == "2" else 0), y, w, h) for n, x, y, w, h in JACK]) is None
    even = [("1", -3, 0, 2, 2), ("2", 3, 0, 2, 2)]                             # fits either way round: names must not choose
    assert jack(even, [("S", -3, 0, 2, 2), ("T", 3, 0, 2, 2)], NAMES[:2]) is None


# ---------------------------------------------------------------- two pads with a round cut-out (Wuerth WE-TPC, 744043100)
def tpc(**land):
    return {"name": "TPC", "package_type": "molded", "pin_count": 2, "body_length": 4.8, "body_width": 4.8, "height_max": 2.8,
            "lead_span": 4.8, "lead_length": 1.6, "lead_width": 4.8,
            "land": dict({"pad_length": 2.0, "pad_width": 5.3, "pad_center": 1.75}, **land)}


def _drawn(r=1.8, about=(0.0, 0.0), k=14.17, at=(411.0, 465.0), hatch=True, one=False, plain=False):
    """The page's lines as Wuerth plots them: each outline in single lines, the arc in chords, a hatch that starts on it."""
    import math
    out = []
    P = lambda u, v: (at[0] + k * v, at[1] + k * u)              # the pads one above the other
    for side in (1, -1):
        end = math.acos(0.75 / r)
        arc = [(r * math.cos(t) + about[0], r * math.sin(t) + about[1]) for t in (-end + 2 * end * i / 16 for i in range(17))]
        if plain or one and side < 0:
            arc = []
        pts = [P(side * u, v) for u, v in [(2.75, 2.65), (2.75, -2.65), (0.75, -2.65), *arc, (0.75, 2.65)]]
        out += [([a, b], False, False, True) for a, b in zip(pts, pts[1:] + pts[:1])]
        if hatch and arc:
            out.append(([P(side * arc[3][0], arc[3][1]), P(side * 2.3, -2.4)], False, False, True))
    return out


RUN = (405.7, 465.1, "R 1,8", 9, False, [])


def test_the_cut_is_the_one_the_maker_draws():
    from ecadlib import cut_land as CU
    size = (2.0, 5.3)
    assert CU.drawn(_drawn(), [RUN], size, 1.75) == 1.8
    assert CU.drawn(_drawn()[::-1], [RUN, (456, 460, "1,5", 9, False, [])], size, 1.75) == 1.8
    wrong = {"no radius printed": (_drawn(), []), "another radius printed": (_drawn(), [(405, 465, "R 1,5", 9, False, [])]),
             "two radii printed": (_drawn(), [RUN, (430, 480, "R 0,2", 9, False, [])]),
             "a radius elsewhere": (_drawn(), [(100, 465, "R 1,8", 9, False, [])]),
             "circle off the centre": (_drawn(about=(0.1, 0.0)), [RUN]), "circle to one side": (_drawn(about=(0.0, 0.1)), [RUN]),
             "one pad only": (_drawn(one=True), [RUN]), "plain pads": (_drawn(plain=True), [RUN]),
             "a second drawing": (_drawn() + _drawn(at=(700.0, 465.0), plain=True), [RUN]),
             "another scale": (_drawn(k=20.0)[:20] + _drawn()[20:], [RUN])}
    import math                                       # the core's outline drawn over two plain pads is no cut-out
    ring = [(411 + 25.5 * math.cos(t / 10), 465 + 25.5 * math.sin(t / 10)) for t in range(63)]
    wrong["a circle over plain pads"] = (_drawn(plain=True) + [(ring, True, False, True)], [RUN])
    for why, (paths, runs) in wrong.items():
        assert CU.drawn(paths, runs, size, 1.75) is None, why
    for size, at in (((2.1, 5.3), 1.75), ((2.0, 5.2), 1.75), ((2.0, 5.3), 1.85), ((5.3, 2.0), 1.75)):      # not the land read
        assert CU.drawn(_drawn(), [RUN], size, at) is None, (size, at)
    for bad in (dict(tpc(), exposed_pad={"length": 1, "width": 1}), dict(tpc(), pin_count=3), tpc(pin1_length=1.0)):
        assert CU.printed(b"%PDF", bad, [1]) is None


def test_the_cut_pads_and_the_look():
    from ecadlib import cut_land as CU, drawing_check as DC, footprint_check as FC, footprint_gen as F
    plain, _ = F.build(tpc())
    text = CU.cut(plain, 1.8)
    assert CU.cut_of(text) == 1.8 and CU.cut_of(plain) is None and not FC.check(text)
    assert [(p["num"], p["c"], p["s"]) for p in DC.pads_of(text)] == [(p["num"], p["c"], p["s"]) for p in DC.pads_of(plain)]
    assert CU.cut(plain, 0.7) is None and CU.cut(plain, 2.8) is None and CU.cut(text, 1.8) is None
    dim = lambda v, kind, axis: {"kind": kind, "axis": axis, "value": v, "min": None, "max": None, "text": f"{v}"}
    R = lambda v: dict(dim(v, "other", "both"), radius=True)
    land = [dim(2.0, "pad_size", "vertical"), dim(5.3, "pad_size", "horizontal"), dim(1.5, "inner", "vertical")]
    look = lambda *more, shape="other", n=2: {"pads_drawn": n, "dims": land + list(more), "pad_shape": shape, "generic": False}
    says = lambda t, d: DC.check(DC.pads_of(t), d)["status"]
    assert says(text, look(R(1.8))) == "agrees"
    for t, d in ((plain, look(R(1.8))), (plain, look()), (text, look()), (text, look(shape="plain")), (text, look(R(1.7))),
                 (text, look(R(1.8), R(0.3))), (text, look(R(None))), (text, look(R(1.8), shape="unclear")),
                 (text, look(R(1.8), shape="plain")), (CU.cut(plain, 1.7), look(R(1.8)))):
        assert says(t, d) == "unproven", d
    assert says(text, dict(look(R(1.8)), dims=[dim(2.2, "pad_size", "vertical"), *land[1:], R(1.8)])) == "differs"
    full = text.replace("(size 0.76 0.76)", "(size 2.4 2.4)")              # an anchor that fills the cut again
    assert CU.cut_of(full) is None and says(full, look(R(1.8))) != "agrees"
    import re
    dented = re.sub(r"\(xy 0\.5150? 0\.3775\)", "(xy 0.9 0.3775)", text, count=1)     # one point of the arc elsewhere
    assert dented != text and CU.cut_of(dented) is None


def test_the_cut_is_the_same_copper_in_altium():
    import pathlib
    import tempfile
    from ecadlib import altium_lib as AL, cut_land as CU, footprint_gen as F, kicad_import as K, parity as PY
    text = CU.cut(F.build(tpc())[0], 1.8)
    f, _ = K.convert_footprint(text, "X", notes=[])
    with tempfile.TemporaryDirectory() as tmp:
        back = AL.read_pcblib(AL.write_pcblib(pathlib.Path(tmp) / "X.PcbLib", [f]))[0]
    wrong = lambda t: [d["msg"] for d in PY.footprint_pair(t, back) if d["level"] == "error" and "3D" not in d["msg"]]
    assert not wrong(text) and wrong(F.build(tpc())[0]) and wrong(CU.cut(F.build(tpc())[0], 1.5))
