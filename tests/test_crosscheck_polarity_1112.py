"""Full review 2026-11-10, 3.4: two reads that name a pin the same but mark it active low in only one of them
disagree (the pin's sense is inverted), so the part is held instead of built with a guessed sense."""
from ecadlib import crosscheck as CC


def test_an_active_low_mark_in_one_read_only_is_a_disagreement():
    a = [("1", "Q"), ("2", "~{Q}"), ("3", "GND"), ("4", "VCC")]
    b = [("1", "Q"), ("2", "Q"), ("3", "GND"), ("4", "VCC")]
    out = CC.compare_pins(a, b)
    assert [d["field"] for d in out] == ["pin_names"] and "2" in out[0]["first"]


def test_two_spellings_of_active_low_agree():
    a = [("1", "~{RESET}"), ("2", "EN#"), ("3", "GND")]
    b = [("1", "RESET_N"), ("2", "/EN"), ("3", "GND")]
    assert CC.compare_pins(a, b) == []


def test_the_first_reads_pin_table_gets_the_pdfs_bar_too():
    """A merged pad's cross-check compares the read's own pin table (the sidecar's), not the symbol: it gets the bar
    the PDF prints as the symbol did, or that bar alone would read as a disagreement."""
    from ecadlib import pdf_overline as PO
    was = PO.overlined
    PO.overlined = lambda data, pages=None: {"SHDN": [3, 0]}
    try:
        assert CC.pdf_bars({"data": b"%PDF"}, [("1", "SHDN"), ("2", "VIN")]) == [("1", "~{SHDN}"), ("2", "VIN")]
        assert CC.pdf_bars({}, [("1", "SHDN")]) == [("1", "SHDN")]          # no PDF here: as read
    finally:
        PO.overlined = was


def test_the_bar_is_looked_for_on_a_page_skipped_inside_the_pin_table():
    """AD7124-4 (998 replay 2026-12-23): pages 15 and 17 were sent, the CS and SYNC rows with their bars are on 16, and
    the part was held because one read left the bars out."""
    from ecadlib import pdf_overline as PO, pin_text as PT
    was, seen = (PO.overlined, PT.page_texts), []
    PO.overlined = lambda data, pages=None: seen.append(pages) or ({"CS": [4, 0]} if 16 in (pages or ()) else {})
    table = {15: "Table 7. Pin Function Descriptions\n1 DIN", 16: "Table 7. Pin Function Descriptions (Continued)\n4 CS"}
    job, pins = {"data": b"%PDF", "offset": [1, 4, 15, 17]}, [("4", "CS"), ("2", "SCLK")]
    try:
        PT.page_texts = lambda data: table
        assert CC.pdf_bars(job, pins) == [("4", "~{CS}"), ("2", "SCLK")]
        assert seen == [[1, 4, 15, 16, 17]]           # one skipped page only: 2, 3 and 5 to 14 are other matter
        # a sister part's page between, another table's, or one whose text cannot be read: not looked at
        for mid in ("ABC824 Pin Functions\n4 CS", "Table 8. Pin Function Descriptions (Continued)\n4 CS", "Table 7. ABC824 pins", ""):
            PT.page_texts = lambda data: {**table, 16: mid}
            assert CC.pdf_bars(job, pins) == pins, mid
    finally:
        PO.overlined, PT.page_texts = was
    assert PO.with_gaps(None, b"") is None and PO.with_gaps(0, b"") is None and PO.with_gaps([7], b"") == [7]
