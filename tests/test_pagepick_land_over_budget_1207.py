"""TLC5951DAP (12-07 benchmark run, Opus): the two image-only pages after the drawing's continuation already went with
the drawing, but only inside the page budget. Two pin pages and the ordering page had filled 5 of 6, so p50 (the
exposed pad) went and p51, TI's "LAND PATTERN DATA - DAP" with the 5.2 x 12.5 board pad, did not: the read said so
and passed, so no wider try ran and the part was held with no thermal land. They now go past the budget, two at most,
as a "(continued)" pin table does."""
from ecadlib import ds_route as R

TEXTS = ["TLC5951 24-channel LED driver HTSSOP-38 DAP", "TLC5951 pin functions top view pin name I/O HTSSOP-38",
         "TLC5951 pin functions (continued) pin name I/O HTSSOP-38 DAP", "Electrical", "Timing",
         "ORDERING INFORMATION TLC5951DAP TLC5951DAPR HTSSOP-38 DAP", "Application",
         "PACKAGE OUTLINE HTSSOP-38 DAP mm MIN NOM MAX A1 E1 D1", "", "", "", "IMPORTANT NOTICE"]


def test_the_land_page_after_a_full_budget_still_goes_with_the_drawing():
    pages, why = R.pick_pages(TEXTS, 6, "TLC5951DAP", "HTSSOP-38")
    assert {8, 9, 10, 11} <= set(pages) and 12 not in pages, (pages, why)
    assert len(pages) <= 6 + 2, pages
    assert any("over the page budget" in w for w in why[11]), why


def test_at_most_two_pages_past_the_budget_and_only_image_only_ones():
    texts = TEXTS[:9] + ["", "", "", "", "IMPORTANT NOTICE"]           # four blank pages after the drawing
    pages, why = R.pick_pages(texts, 6, "TLC5951DAP", "HTSSOP-38")
    assert 12 not in pages and 13 not in pages, (pages, why)
    tape = ("TAPE AND REEL INFORMATION REEL DIMENSIONS TAPE DIMENSIONS Device Package Type Package Drawing Pins SPQ "
            "Reel Diameter (mm) Reel Width W1 (mm) A0 (mm) B0 (mm) K0 (mm) P1 (mm) W (mm) Pin1 Quadrant")
    texts = TEXTS[:9] + [tape, "", "", "IMPORTANT NOTICE"]           # a page with text breaks the run
    pages, why = R.pick_pages(texts, 6, "TLC5951DAP", "HTSSOP-38")
    assert 11 not in pages and 12 not in pages, (pages, why)
