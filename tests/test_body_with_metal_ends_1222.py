"""Two right parts groups held for a number nothing in copper stands on (998 real-BOM replay, 2026-12-22): a power
inductor whose two reads took the length over the body and over its metal ends (Vishay IHLP2525, IHLP4040), and Diodes'
SOT-23, whose sheet prints 1.83 mm between its two leads where the usual land has 1.9 (DMG3415U, DMP2035U)."""
from ecadlib import crosscheck as CC
from ecadlib import librarian as L
from tests.test_built_wrong_1206 import _read


def spec(length, width=6.47, pad=(2.0, 3.6, 2.65), kind="molded"):
    n = lambda v: {"min": v - 0.2, "nom": v, "max": v + 0.2}
    return {"package_type": kind, "name": "IHLP2525", "pin_count": 2, "body_length": n(length), "body_width": n(width),
            "terminal_length": n(1.2), "terminal_width": n(3.0),
            "land": {"pad_length": pad[0], "pad_width": pad[1], "pad_center": pad[2]}}


def copied(s):
    """The second read's copy of the land drawing: its two pads placed one by one."""
    land = s.get("land")
    if not land:
        return s
    pads = [{"number": str(i + 1), "x": x * land["pad_center"], "y": 0, "w": land["pad_length"], "h": land["pad_width"]} for i, x in enumerate((-1, 1))]
    return dict({k: v for k, v in s.items() if k != "land"}, pad_table={"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": pads})


def read(a, b):
    first = dict(CC.critical(a), land_pads=CC.land_pads(a) if a.get("land") else None)      # (crosscheck.run asks for the copy)
    return CC.against_read(first, CC.critical(copied(b)), None, None)


def test_a_length_with_and_without_the_metal_ends_is_no_other_part():
    c = read(spec(6.86), spec(6.47))
    assert c["status"] == "agreed" and any("metal ends" in t for t in c["tie_breaks"]), c
    line = f"cross-check agreed once a difference was set aside: {c['tie_breaks'][0]}; check it on the drawing"
    assert L.WORD_ONLY.fullmatch(line), line


def test_it_still_holds_when_anything_else_may_differ():
    for why, a, b in (("the shorter length would be drawn", spec(6.47), spec(6.86)),
                      ("too far apart", spec(6.86), spec(6.0)),
                      ("other pads", spec(6.86), spec(6.47, pad=(1.6, 3.6, 2.45))),
                      ("another width", spec(6.86), spec(6.47, width=5.9)),
                      ("a second read with no pads", spec(6.86), {k: v for k, v in spec(6.47).items() if k != "land"}),
                      ("no land read", {k: v for k, v in spec(6.86).items() if k != "land"}, spec(6.47)),
                      ("a leaded package", spec(6.86, kind="gullwing"), spec(6.47, kind="gullwing"))):
        assert read(a, b)["status"] == "disagreed", (why, read(a, b))


def land(gap):
    pads = ((1, -1, -gap / 2), (2, -1, gap / 2), (3, 1, 0))
    return '(footprint "T" ' + " ".join(f'(pad "{n}" smd rect (at {x} {y}) (size 1.4 0.6) (layers "F.Cu"))' for n, x, y in pads) + ")"


def test_diodes_sot23_is_a_sot23():
    for pitch in (1.83, 0.915, 0.95, 1.9):
        assert L.read_land_clash(_read(3, pitch, 2.4, 0.45, (2.9, 1.3)), land(1.9), "SOT-23") is None, pitch
    for pitch, gap in ((1.3, 1.9), (0.65, 1.9), (1.9, 1.3), (1.75, 1.9), (1.0, 1.3), (0.8, 1.0)):
        assert "pitch" in (L.read_land_clash(_read(3, pitch, 2.4, 0.45, (2.9, 1.3)), land(gap), "x") or ""), (pitch, gap)


def test_a_crystals_sheet_names_its_series_not_its_frequency():
    """Abracon's sheets print ABM8 and a range of frequencies, never ABM8-16.000MHZ-B2-T."""
    from ecadlib.datasheet import mentions_part as names
    page = "CERAMIC SMD CRYSTAL\nABM8\nPb RoHS\nCompliant\nFEATURES:\nultra low profile, frequency range 10 to 54 MHz"
    for mpn in ("ABM8-16.000MHZ-B2-T", "ABM8-24.576MHZ-10-1-U-T"):
        assert names([page], mpn) is True, mpn
        assert not names([page.replace("ABM8", "ABM8G")], mpn) and not names([page.replace("CRYSTAL", "INDUCTOR")], mpn)
    assert not names([page], "ABM10-24.000MHZ-E20-T") and not names([page], "ABM8G-12.000MHZ-4Y-T3")
    assert names(["ABM3B series\nCERAMIC SMD CRYSTAL\nDescription\nThe ABM3B series is a quartz crystal"], "ABM3B-25.000MHZ-B2-T")


def test_another_crystals_sheet_that_mentions_the_series_is_not_its_sheet():
    """ABM8G's real sheet says 'Low cost version of ABM8 crystal': its pads were built for an ABM8 and released."""
    from ecadlib.datasheet import mentions_part as names
    mpn = "ABM8-16.000MHZ-B2-T"
    for page in ("SMD CRYSTAL\nABM8G\n3.2 x 2.5 x 1.0mm\nFEATURES:\nLow cost version of ABM8 crystal for all uses",
                 "ABM3B series\nCERAMIC SMD CRYSTAL\nDescription\n5.0 x 3.2 mm\nOther sizes:\nABM8\nABM10\nSMD crystals",
                 "SMD CRYSTAL\nABM8\nABM8G\nTwo sizes of low profile crystals for all uses, 10 to 54 MHz",
                 "SMD CRYSTAL\nABM8 / ABM10\nTwo sizes of low profile crystals for all uses, 10 to 54 MHz",
                 "SMD CRYSTAL\nReplaces ABM8\nA low profile crystal for all uses, 10 to 54 MHz"):
        assert not names([page], mpn), page
    assert not names(["Contents of this document and nothing else at all here", "SMD CRYSTAL\nABM8\n"], mpn)
    # a sister's sheet whose own title is only a picture (stress test 2026-12-22): the text opens with what it says of ABM8
    rest = "\nUltra low profile SMD crystal, frequency range 10 to 54 MHz, options and ordering codes"
    assert names(["ABM8" + rest], mpn)
    for top in ("Larger version of\nABM8\ncrystal", "Replaces\nABM8", "ABM8\nG", "Compared to:\nABM8", "See also\nABM8",
                "ABM8\nis smaller"):
        assert not names([top + rest], mpn), top
    page = "ABM8\nFEATURES:\n- low profile\n- wide range\n- reflow\n- lead free SMD crystal, 10 to 54 MHz\nThe ABM8G is wider"
    assert not names([page + ". ABM8G is made in Texas"], mpn)                      # it names the sister as often as ABM8
    assert names([page + " than the ABM8"], mpn)
