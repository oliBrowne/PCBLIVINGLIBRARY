"""A picture of a circuit board is no drawing of the package (benchmark 2026-12-21, MC33063MNTXG: the datasheet dropped
its DFN-8 case outline; page 10 holds only "Figure 16. Printed Circuit Board for DFN Device", which was taken for an
image-only drawing page, so the package drawing was never searched for). The texts are SYNTHETIC, short copies of the
pages' shape."""
from ecadlib import ds_route as DR, outline_docs as OD

HEAD = "MC34063A, MC33063A\nwww.maker.example\n"
BODY = HEAD + "Figure 1. Printed circuit board for this device, switching regulator, reference and driver. " * 12
OTHERS = [HEAD + "PACKAGE DIMENSIONS PDIP-8 CASE 626\nDIM MIN MAX mm A1 0.38 D1 9.40 E1 6.10\n" + "NOTES: none. " * 40,
          HEAD + "PACKAGE DIMENSIONS SOIC-8 CASE 751\nDIM MIN MAX mm A1 0.10 D1 4.80 E1 3.80\n" + "NOTES: none. " * 40]


def _texts(page):
    return [BODY] * 6 + [HEAD + page] + OTHERS


def _missing(page):
    return OD.drawing_missing(_texts(page), "MC33063MNTXG", "DFN-8-1EP")


def test_a_board_picture_is_not_the_packages_drawing():
    page = "Figure 16. Printed Circuit Board for DFN Device"
    row = DR.page_scores(_texts(page), "MC33063MNTXG", "DFN-8-1EP")[0][6]
    assert row["blank"]                                # its words are the document's own: it counts as an image page
    assert _missing(page)


def test_a_page_that_may_hold_the_drawing_still_counts():
    # an image page with no caption, and one whose few words name an outline, a size or a land beside the board
    for page in ("", "Package Details", "Printed circuit board and outline", "Printed circuit board, mm",
                 "Printed circuit board land", "Printed circuit board pads"):
        assert not _missing(page), page
