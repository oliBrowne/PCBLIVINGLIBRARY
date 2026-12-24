"""A plain transistor whose sheet draws a SOT-23 outline with letters and no pin numbers (DMG3415U, DMP2035U, DMG2305UX,
2026-12-24): the letters' places, a view the sheet prints and the package's usual order must all agree. A mirrored drawing, a view in doubt, another kind of part or another package gives nothing.
Plain functions: python3 -m tests.run_all test_letters_on_the_outline_1224"""
from ecadlib import librarian as L, pin_drawing as PD, pin_text as PT
from tests.test_pin_drawing_1119 import MOSFET, SOT23_GSD


def pdf(*pages):
    """A PDF with text only: pages of [(text, x, y)] in points, y up."""
    esc = lambda s: s.replace("(", "\\(").replace(")", "\\)")
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Count %d /Kids [%s] >>" % (
        len(pages), " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, words in enumerate(pages):
        body = "".join(f"BT /F1 8 Tf 1 0 0 1 {x} {y} Tm ({esc(s)}) Tj ET\n" for s, x, y in words)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>")
        objs.append(f"<< /Length {len(body)} >>\nstream\n{body}\nendstream")
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    return out + (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at)
                  + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n").encode()


HEAD = [("XYZ3415U", 60, 750), ("Case: SOT23", 60, 700), ("Document number: DS31735 Rev. 14 - 2", 60, 40),
        ("Ordering: XYZ3415U-7", 60, 120)]


def drawing(top="D", left="G", right="S", view="Top View", at=300):
    return [(top, 200, at + 46), (left, 176, at), (right, 224, at)] + ([(view, 186, at - 22)] if view else [])


SCHEMATIC = [("D", 400, 382), ("S", 400, 300), ("G", 329, 341), ("Equivalent Circuit", 350, 280)]

def drawn(words, what="PMOS", land="SOT-23", more=(), part="XYZ3415U-7", doubts=None):
    return L.Run.letters_drawn(pdf(HEAD + words, *more), what, part, land, [] if doubts is None else doubts)


def test_letters_under_a_top_view_give_the_usual_order():
    assert drawn(drawing() + SCHEMATIC)[0] == "GSD"
    assert drawn(drawing("C", "B", "E"), "NPN")[0] == "BEC"
    upside = [("D", 200, 300), ("S", 176, 346), ("G", 224, 346), ("Top View", 186, 278)]        # the same, turned round
    assert drawn(upside)[0] == "GSD"


def test_a_mirrored_or_unusual_outline_gives_nothing():
    assert drawn(drawing(left="S", right="G")) is None                       # a bottom view called a top view
    assert drawn(drawing("C", "E", "B"), "NPN") is None                      # a reversed transistor (BFR92R)
    assert drawn(drawing(top="G", left="D", right="S")) is None              # a JFET's
    assert drawn(drawing() + drawing(left="S", right="G", at=500)) is None   # two outlines that differ
    assert drawn(drawing() + drawing(top="G", left="D", right="S", at=500)) is None
    assert drawn(SCHEMATIC) is None                                          # a circuit symbol alone


def test_the_view_must_be_printed_by_the_drawing():
    assert drawn(drawing(view=None)) is None
    assert drawn(drawing(view="Bottom View")) is None
    assert drawn(drawing(view=None) + [("Top View", 420, 278)]) is None      # by another picture
    assert drawn(drawing() + [("Bottom View", 420, 278)]) is None            # the page draws both


def test_the_sheet_must_be_this_package_and_part_alone():
    doubts = []
    assert drawn(drawing(), land="TO-92") is None and drawn(drawing(), land="SOT-23-5") is None
    assert drawn(drawing() + [("SOT323", 60, 690)], doubts=doubts) is None and doubts, doubts
    sister = pdf(HEAD[:1] + [("XYZ3416U", 60, 740)] + HEAD[1:] + drawing())   # a sister part on the title
    assert L.Run.letters_drawn(sister, "PMOS", "XYZ3415U-7", "SOT-23", doubts) is None and "XYZ3416U" in doubts[-1], doubts
    said = [("In the XYZ3415U pin 1 is SOURCE.", 60, 200)]
    assert drawn(drawing() + said) is None


SAYS = ("Terminal 1 = S, Terminal 2 = G, Terminal 3 = D", "G and S are swapped", "Suffix R: reversed gate and source",
        "non-standard pinout", "alternative pinout", "rotated pinout", "not pin compatible", "lead order SGD", "(S, G, D)",
        "Pins 1 and 2 are source and gate", "Gate connection at terminal 2", "left lead: source", "I: Source II: Gate",
        "S=1 G=2 D=3", "Source ... 1", "Gate ......... 2", "1 ....... Source",
        "Source (1), Gate (2), Drain (3)", "Pin 1 (Source)", "Terminal 1 = S, Terminal 2 = G",
        "Pin 1 S  Pin 2 G  Pin 3 D", "G: 2 S: 1 D: 3", "Lead 1 is connected to the source",
        "Leads: source, gate, drain", "Pins from left to right: S, G, D", "from left to right: S, G, D",
        "transposed pins", "mirror image of the standard part", "inverted pinout", "opposite pinout",
        "Pin 1: Source, Pin 2: Gate", "1. SOURCE 2. GATE 3. DRAIN", "1=S 2=G 3=D", "Pinning 1 S 2 G 3 D", "PIN 1 S",
        "S 1  G 2  D 3", "1 Source", "Source (pin 1)", "Gate = pin 2", "Terminals: S, G, D (1, 2, 3)",
        "Pin order S-G-D", "Reverse pinning", "gate and source are swapped", "Pin 1 SOURCE", "source on pin 1",
        "The source terminal is lead 1", "S(1) G(2) D(3)", "1/S 2/G 3/D", "1-S, 2-G, 3-D", "#1 source",
        "Pin No. 1 Source", "1. S 2. G 3. D", "1 D 2 S 3 G", "1 S 2 D 3 G", "SOURCE 1 GATE 2 DRAIN 3",
        "pin one is the source", "first pin: source", "Pin 1,2,3 = S,G,D", "S/G/D pinout", "SGD pinout",
        "1 : Source", "(1) Source (2) Gate (3) Drain", "Source: 1; Gate: 2; Drain: 3",
        "Pin configuration: 1 = Source", "Lead 1, the source, is marked", "Pins 1/2/3: Source/Gate/Drain")
FITS = ("1. Gate 2. Source 3. Drain", "Pin 1 = G", "Pin order G-S-D", "gate-source voltage 3 V",
        "Note 1: Drain-source voltage", "Note 1 Source current", "2 Drain current pulsed", "G 1 S 2 D 3",
        "Pin 1 G Pin 2 S Pin 3 D", "Gate (1), Source (2), Drain (3)", "Drain-Source Voltage VDS 20 V",
        "VGS = 1 Source open", "Reverse Drain Current", "Reverse Transfer Capacitance",
        "Notes: 1. Drain current limited by package", "Leads: Gate, Source and Drain")


def test_the_sheets_words_win_over_its_picture():
    """Review of #525: words on any page that tie a pin number to another terminal, about this part by name or not."""
    for text in SAYS:
        assert PD.tied_otherwise([text], "GSD"), text
        assert drawn(drawing() + [(text, 60, 200)]) is None, text
        assert drawn(drawing(), more=([("x", 60, 60)], [(text, 60, 200)])) is None, text
    for text in FITS:
        assert drawn(drawing() + [(text, 60, 200)]), text


def test_any_word_for_the_other_side_on_the_page_gives_nothing():
    for view in ("Bottom-View", "BOTTOMVIEW", "View from below", "Seen from behind", "Back View", "Bottom Side", "Pin side view", "Mirror view",
                 "Unteransicht", "Underneath", "Von unten", "Face down", "PCB side", "Lead side", "Back"):
        for at in (264, 360):                                                # beside a photo's or its own 'Top View'
            assert drawn(drawing() + [(view, 186, at)]) is None, view
    assert drawn(drawing() + [("Side View", 420, 278), ("End View", 480, 278)])


def test_a_sheets_own_number_is_no_other_part():
    nums = lambda s: [n for _, _, n in PT._part_numbers(s)]
    assert nums("Document number: DS31735 Rev. 14") == [] and nums("DS31735 Rev. 14") == ["DS31735"]
    assert nums("FDV301N, FDV302P") == ["FDV301N", "FDV302P"]


def test_letters_a_person_does_not_see_give_nothing():
    seen, hidden = pdf(HEAD + drawing()), pdf(HEAD + drawing()).replace(b"BT /F1 8 Tf 1 0 0", b"BT 3 Tr 1 0 0")
    assert PD.letters_order(seen, "GSD")[0] == "GSD" and PD.letters_order(hidden, "GSD") is None


def test_letters_only_the_readers_saw_give_nothing():
    """DMG6968U: the outline's letters are a picture. Two reads that agree on the usual order are no proof of it."""
    assert drawn(SCHEMATIC + [("Top View", 186, 278)]) is None
    got = PD.judge(SOT23_GSD, MOSFET, "mosfet", ["SOT-23"], data=b"pdf", page_list=[1], texts={1: "SOT23 Top View"})
    assert got["status"] == "unchecked"


def test_no_module_name_is_given_twice():
    """A second _TURNED in pin_drawing silently replaced the one turned_suffix reads (review of #525)."""
    import ast
    names = [t.id for n in ast.parse(open(PD.__file__, encoding="utf-8").read()).body if isinstance(n, ast.Assign)
             for t in n.targets if isinstance(t, ast.Name)]
    assert len(names) == len(set(names)), sorted(n for n in set(names) if names.count(n) > 1)


def test_the_sheet_must_print_the_very_number_or_only_a_packing_code_less():
    for part in ("XYZ3415U", "XYZ3415U-7", "XYZ3415U-TR"):
        assert drawn(drawing(), part=part), part
    doubts = []
    assert drawn(drawing(), part="XYZ3415UR", doubts=doubts) is None and "does not print" in doubts[0], doubts



def test_a_pin_list_and_a_picture_that_differ_settle_nothing():
    """The sheet's own list gives S G D and its outline G S D: neither is taken. A list that agrees is."""
    from tests.test_review1123_pin_checks import Run, state
    row = {"src_mpn": "XYZ3415U-7"}
    for said, want in (("Pin 1 S  Pin 2 G  Pin 3 D", None), ("Pin 1 G  Pin 2 S  Pin 3 D", "GSD")):
        st = state("Package_TO_SOT_SMD:SOT-23")
        assert Run(pdf(HEAD + drawing(), [(said, 60, 700)])).pin_order(st, {}, {}, row, "XYZ3415U-7", "PMOS") == want, st["tried"]
