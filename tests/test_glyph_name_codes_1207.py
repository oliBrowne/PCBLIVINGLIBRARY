"""IRFS4115 (12-07 benchmark run): International Rectifier's PDF gives most of its text through pypdf as uppercase glyph
names that are plain character codes ("/G73/G82/G70/G83" = "IRFS"), and some as "/c<n>" in the Mac order like
"/g<n>" ("/c39/c36/c55/c40" = "DATE"). p7, "D2Pak (TO-263AB) Package Outline" with its lead assignments, scored
nothing and was never sent on the first try."""
from ecadlib import ds_route as R


def _G(s):
    return "".join(f"/G{ord(c)}" for c in s)


def _c(s):
    return "".join(f"/c{ord(c) - 29}" for c in s)


P7 = "\n".join([_G("IRFS/SL4115PbF"), "www.irf.com 7", _G("D2Pak (TO-263AB) Package Outline"),
                _G("Dimensions are shown in millimeters (inches)"), _c("DATE CODE"), "/G174/G32"])


def test_uppercase_glyph_codes_and_c_runs_read_as_text():
    t = R._glyph_names(P7)
    assert "IRFS/SL4115PbF" in t and "D2Pak (TO-263AB) Package Outline" in t and "DATE CODE" in t, t
    plain = "HEXFET/G174/G32Power MOSFET /G108 Improved Gate"                 # a few stray glyphs, no word: as it was
    assert R._glyph_names(plain) == plain
    assert R._glyph_names("Fig 4/G1/G2 and /c1") == "Fig 4/G1/G2 and /c1"


def test_the_package_outline_page_is_picked_once_read():
    texts = ["IRFS4115PbF HEXFET Power MOSFET D2Pak TO-262 Gate Drain Source", "Absolute maximum ratings",
             "Fig 1 Typical output characteristics", "Fig 5", "Fig 9", "Fig 13", P7, "Tape and reel", "Notes"]
    before, _ = R.pick_pages(texts, 3, "IRFS4115PBF", "TO-263-2")
    after, why = R.pick_pages([R._glyph_names(t) for t in texts], 3, "IRFS4115PBF", "TO-263-2")
    assert 7 not in (before or []), before
    assert 7 in after, (after, why)
