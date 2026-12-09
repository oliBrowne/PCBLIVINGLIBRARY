"""Daily MCP test 12-07: makers that head their outline page "APPEARANCE DRAWING" (KLJ-5020 buzzer) or 外觀尺寸
(GSD9605YB) had that page left out of the assistant's read."""
from ecadlib import ds_route as R
from tests.fixtures_lite import lite

FILLER = "Features\nLow power consumption. Operating temperature -20 to 70 C. Rated voltage 5 V.\n"


@lite
def test_an_appearance_drawing_page_is_a_drawing_page():
    for head in ("APPEARANCE DRAWING", "Appearance dimensions", "外觀尺寸 (單位: mm)", "外观尺寸"):
        assert R.CATS["drawing"].search(head), head


@lite
def test_the_read_takes_the_appearance_drawing_page():
    texts = [FILLER, FILLER, "APPEARANCE DRAWING\n12.0 9.5 7.6 Unit: mm Tolerance ±0.5", FILLER, FILLER, FILLER]
    pages, _ = R.pick_pages(texts, 3, "KLJ-5020", None)
    assert pages and 3 in pages, pages


@lite
def test_plain_appearance_text_is_not_a_drawing():
    assert not R.CATS["drawing"].search("Appearance: black plastic housing, no visible damage")
