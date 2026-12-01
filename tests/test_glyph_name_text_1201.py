"""Microchip drawing pages whose text pypdf gives as glyph names (MCP test 2026-12-01, MCP1725T-ADJE/SN)."""
from ecadlib import ds_route as R
from tests.fixtures_lite import lite


def _g(s):
    """s written the way pypdf gives a TrueType subset font with no character map: /g<code - 29> per character."""
    return "".join(f"/g{ord(c) - 29}" for c in s)


BODY = ("Notes:\n1. Pin 1 visual index feature may vary, but must be located within the hatched area.\n"
        "3. Dimensions D and E1 do not include mold flash or protrusions.\nBSC: Basic Dimension.\nUnits MILLIMETERS\n"
        "Dimension Limits MIN NOM MAX\nNumber of Pins N 8\nPitch e {pitch} BSC\nOverall Height A {h}\n"
        "Overall Width E 6.00 BSC\nMolded Package Width E1 3.90 BSC\nOverall Length D 4.90 BSC\nFoot Length L 0.40 1.27\n"
        "Lead Width b 0.31 0.51\nD\nN\ne\nE\nE1\nNOTE 1\n12 3\nb\nA\nA1\nA2\nL\nL1\nMicrochip Technology Drawing C04-057B")
SOIC = "MCP1725\n" + "\n".join(" ".join(_g(w) for w in ln.split(" ")) for ln in (
    "8-Lead Plastic Small Outline (SN) - Narrow, 3.90 mm Body [SOIC]\n" + BODY.format(pitch="1.27", h="1.75")).splitlines())
SOIC = SOIC.replace(_g("1.75"), "/g177 /g177 " + _g("1.75"))     # "A - - 1.75": Microchip's dash is no glyph here
DFN = "MCP1725\n8-Lead Plastic Dual Flat, No Lead Package (MC) - 2x3x0.9 mm Body [DFN]\n" + BODY.format(pitch="0.50", h="1.00")


@lite
def test_glyph_name_runs_read_as_text_only_when_they_spell_words():
    t = R._glyph_names(SOIC)
    assert "8-Lead Plastic Small Outline (SN) - Narrow, 3.90 mm Body [SOIC]" in t, t
    assert "Overall Height A   1.75" in t and "Pitch e 1.27 BSC" in t, t   # the numbers too; "±" (/g177) dropped
    plain = "See /g12/g13 in the path C:/g1/g2"                                 # no word: a page left as it was
    assert R._glyph_names(plain) == plain and R._glyph_names(DFN) == DFN


@lite
def test_the_soic_drawing_page_is_picked_once_its_glyph_names_are_read():
    texts = ["MCP1725 500 mA CMOS LDO\n2x3 DFN-8 and SOIC-8 Package Options"] + ["Electrical characteristics"] * 22
    texts += [DFN, SOIC, "NOTES:", "PRODUCT IDENTIFICATION SYSTEM\nMCP1725T-ADJE/SN: Tape and Reel, Adjustable, SOIC-8"]
    before, _ = R.pick_pages(texts, 5, "MCP1725T-ADJE/SN", None)
    after, why = R.pick_pages([R._glyph_names(t) for t in texts], 5, "MCP1725T-ADJE/SN", None)
    assert 25 not in (before or []), before
    assert 25 in after, (after, why)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
