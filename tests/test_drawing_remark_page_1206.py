"""An image-only drawing page whose only text is the dimension remark under it (2026-12-06, XINGLIGHT XL-2835WWC-02:
p7's drawing is an image captioned only "All dimensions are in mm, tolerance is ±0.1mm unless otherwise noted", and
the read was sent pages 1 and 6, not 7). The page texts are SYNTHETIC, laid out like the maker's pages, not copies."""
from ecadlib import ds_route as R

FILL = "Electro-optical characteristics forward voltage luminous flux typical conditions"
REMARK = "All dimensions are in mm, tolerance is ±0.1mm unless otherwise noted"


def _pages(n, **at):
    t = [FILL] * n
    for k, v in at.items():
        t[int(k[1:])] = v
    return t


def test_an_image_drawing_captioned_only_with_the_dimension_remark_is_a_drawing():
    texts = _pages(10, p0="XL-2835WWC-02 2835 warm white SMD LED", p5="Package dimensions (top view) 2.8 3.5 0.8",
                   p6=REMARK)
    rows = R.page_scores(texts, "XL-2835WWC-02")[0]
    assert rows[6]["drawing"] > 0, rows[6]
    pages, why = R.pick_pages(texts, 6, "XL-2835WWC-02")
    assert {1, 6, 7} <= set(pages) and any("drawing" in w for w in why[7]), (pages, why)
    # the other wording of the remark, and the remark alone counts once: a titled drawing page still ranks above it
    rows = R.page_scores(_pages(4, p1="All linear dimensions are in millimetres", p2=REMARK,
                                p3="Package dimensions. Outline dimensions"))[0]
    assert 0 < rows[1]["drawing"] == rows[2]["drawing"] < rows[3]["drawing"], (rows[1], rows[2], rows[3])


def test_a_tape_or_reliability_page_does_not_win_on_the_remark_alone():
    for page in ("Packing specification: emboss carrier tape and reel. " + REMARK,
                 "Reel and tape packaging, 4000 pcs per reel. " + REMARK,
                 "Reliability test items and conditions, 1000 h. " + REMARK):
        texts = _pages(10, p0="XL-2835WWC-02 2835 warm white SMD LED", p8=page)
        assert R.page_scores(texts, "XL-2835WWC-02")[0][8]["drawing"] == 0, page
        pages, why = R.pick_pages(texts, 6, "XL-2835WWC-02")
        assert "drawing" not in why.get(9, []), (page, pages, why)
