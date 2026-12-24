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


HEAD = [("XYZ3415U", 60, 750), ("Case: SOT23", 60, 700), ("Document number: DS31735 Rev. 14 - 2", 60, 40)]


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
    assert drawn([("XYZ3416U", 60, 740)] + drawing()) is None                # a sister part on the title
    said = [("In the XYZ3415U pin 1 is SOURCE.", 60, 200)]
    assert drawn(drawing() + said) is None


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
