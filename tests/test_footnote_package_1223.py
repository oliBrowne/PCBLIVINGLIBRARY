"""A drawing's page that names another package only in a footnote ('1. Signal not connected in the DFN5 package.', ST's
M24C02): five leads cannot be the drawing whose pin 8 agreed, so the drawing is not headed for that package (2026-12-23)."""
from ecadlib import pin_sources as PS

PINS = [(str(k), nm) for k, nm in enumerate(["E0", "E1", "E2", "VSS", "SDA", "SCL", "WC", "VCC"], 1)]
SOIC = ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC")
DRAWN = {"status": "agreed", "page": 2, "where": "pin drawing"}


def _why(text, pins=PINS, package=SOIC):
    return PS._another_package(DRAWN, pins, package, text)


def test_a_package_with_fewer_leads_than_the_drawing_is_not_its_heading():
    for name in ("DFN5", "SOT-23-5", "(DFN-5)"):
        assert _why(f"1. Signal not connected in the {name} package.\nFigure 2. 8-pin package connections") is None, name


def test_a_package_that_may_be_the_drawings_still_objects():
    for name in ("DFN8", "TSSOP8", "TSSOP", "DFN", "DFN10", "SOT-23-8", "SOT-23", "MSOP-10", "DFN7", "SOT883"):
        assert _why(f"Figure 2. {name} package connections"), name
    assert _why("Figure 2. TSSOP package connections\n1. Signal not connected in the DFN5 package.")
    assert _why("Figure 2. DFN5 package connections", PINS[:5])


def test_this_parts_own_package_beside_it_is_still_enough():
    assert _why("Figure 2. SO8 and TSSOP8 package connections\n1. Not connected in the DFN5 package.") is None


def test_a_heading_is_never_taken_for_a_footnote():
    """A number in a heading may be the body's size (stress test of #502, 2026-12-23)."""
    for name in ("QFN-3 x 3", "QFN-4 x 4", "TDFN-3 x 2", "DFN5 x 6", "TSSOP-4.4", "QFN-5 mm", "DFN5", "3 x 3 QFN-4"):
        for line in ("Figure 2. {} package connections", "2. Pin connections for {} package", "{} package.", "Pins of the {} package.",
                     "2. Pins of the {} package (top view)"):
            assert _why(line.format(name)), (name, line)
    for name in ("QFN-3 x 3", "TSSOP-4.4", "QFN-5 mm", "DFN7", "DFN8", "TSSOP"):
        assert _why(f"1. Signal not connected in the {name} package."), name
    assert _why("2. Pins of the TSSOP-8 package, not connected in the DFN5 package.")
    assert _why("1. Pin 8 is VCC in the TSSOP8 and NC in the DFN5 package.")
    assert _why("1. Shown for TSSOP-8; pin 6 is not connected in the DFN5 package.")
