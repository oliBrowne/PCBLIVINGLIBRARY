"""Datasheet-read symbols confirmed from the PDF's own text, read in further ways (ecadlib.pin_sources; diagnosis
2026-12-07, reports S1-S5): the same evidence pin_text reads, where pypdf's plain text hides it. Every reader is
shown with the wrong symbols it must NOT confirm. The small PDFs are written here, text item by text item; the page
texts are the shapes of real datasheets' text layers (24AA02E48, EMC2101, MCP6001, PSoC 4200 ...)."""
from ecadlib import pin_sources as PS, pin_text as PT
from tests.fixtures_lite import lite


def _has_pdfium():
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


def _pdf(*pages):
    """A PDF, one list of items a page: (x, y, size, text) in Helvetica, or (x, y, size, text, 'up') for text turned
    a quarter turn (reading upwards), or ('bar', x0, x1, y) / ('vbar', x, y0, y1) for a thin line (an active-low
    bar)."""
    import io
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for items in pages:
        parts = []
        for it in items:
            if it[0] == "bar":
                parts.append(b"0.5 w %g %g m %g %g l S" % (it[1], it[3], it[2], it[3]))
            elif it[0] == "vbar":                      # ('vbar', x, y0, y1): a thin line upwards
                parts.append(b"0.5 w %g %g m %g %g l S" % (it[1], it[2], it[1], it[3]))
            elif len(it) > 4 and it[4] == "up":
                parts.append(b"BT /F1 %g Tf 0 1 -1 0 %g %g Tm (%s) Tj ET" % (it[2], it[0], it[1], it[3].encode()))
            else:
                parts.append(b"BT /F1 %g Tf %g %g Td (%s) Tj ET" % (it[2], it[0], it[1], it[3].encode()))
        content = b" ".join(parts)
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
                    % (len(objs) + 2))
        kids.append(len(objs))
        objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


# ---------------------------------------------------------------- rule 1: the page's printed lines
ROWS = [("1", "VDD", "Supply"), ("2", "DP", "Diode anode"), ("3", "DN", "Diode cathode"), ("4", "FAN", "Fan drive"),
        ("5", "GND", "Ground"), ("6", "ALERT", "Interrupt"), ("7", "SMDATA", "Bus data"), ("8", "SMCLK", "Bus clock")]
PINS = [(n, nm) for n, nm, _ in ROWS]


def _by_column(rows=ROWS, x=(100, 330, 420), top=700, extra=()):
    """A pin table whose content stream writes one COLUMN after the other (all the numbers, then all the names, then
    the descriptions): pypdf's text follows the stream, so no line of it has a number and its name. (The columns
    stand wide apart, as a table's do: the pinout-drawing reader takes a name within 60 pt of its number only.)"""
    items = [(x[0], top + 20, 10, "PIN"), (x[1], top + 20, 10, "NAME"), (x[2], top + 20, 10, "FUNCTION")]
    for col in range(3):
        items += [(x[col], top - 20 * k, 10, row[col]) for k, row in enumerate(rows)]
    return items + list(extra)


def test_a_table_the_stream_writes_column_by_column_is_read_line_by_line():
    if not _has_pdfium():
        return
    data = _pdf(_by_column())
    plain = PT.check_pdf(data, PINS, pin_count=8, blank=True)
    assert plain["status"] == "unchecked" and not plain.get("doubt"), plain   # what the release check sees today
    lines = PS.visual_texts(data)[1].splitlines()
    assert "1 VDD Supply" in lines and "6 ALERT Interrupt" in lines, lines
    v = PS.check_pdf(data, PINS, pin_count=8, blank=True)
    assert v["status"] == "agreed" and v["pins"] == 8 and v["page"] == 1 and v["via"] == "the page's printed lines", v


def test_printed_lines_two_names_swapped_are_not_confirmed():
    if not _has_pdfium():
        return
    data = _pdf(_by_column())
    swapped = [("1", "VDD"), ("2", "DN"), ("3", "DP")] + PINS[3:]
    v = PS.check_pdf(data, swapped, pin_count=8, blank=True)
    assert v["status"] != "agreed", v
    assert v["status"] == "unchecked"                  # and never a 'disagreed' the plain check did not see


def test_printed_lines_a_missing_bar_is_not_confirmed():
    """The read marks pin 6 active low; the page draws no bar over it: unchecked, as the plain check holds it. With
    the bar drawn over that row's name, it agrees. And a bar the page draws over a name the read left plain is not
    confirmed: the bars are looked for on the printed lines too (pdfium's own words follow the stream: the column of
    pin numbers is one word there, '12345678', and no row has its number)."""
    if not _has_pdfium():
        return
    low = [(n, "~{ALERT}" if nm == "ALERT" else nm) for n, nm in PINS]
    assert PS.check_pdf(_pdf(_by_column()), low, pin_count=8, blank=True)["status"] == "unchecked"
    barred = _pdf(_by_column(extra=[("bar", 330, 366, 608.5)]))
    assert any(w == "12345678" for ln in PT.bar_rows(barred, [1])[1] for _, w, _ in ln)
    assert [(w, b) for _, w, b in PS.visual_bars(barred, [1])[1][6]] == [("6", False), ("ALERT", True), ("Interrupt", False)]
    assert PS.check_pdf(barred, low, pin_count=8, blank=True)["status"] == "agreed"
    assert PT.check(PS.visual_texts(barred), PINS, bars=lambda pg: PS.visual_bars(barred, pg))["status"] == "disagreed"
    assert PS.check_pdf(barred, PINS, pin_count=8, blank=True)["status"] == "unchecked"


def _landscape(extra=()):
    """ROWS as a table turned a quarter turn (a row is a column of the page: x grows row by row), written column by
    column like _by_column."""
    items = [(72, 760, 8, "Family Datasheet")]
    for col, y in enumerate((100, 330, 420)):
        items += [(200 + 20 * k, y, 10, row[col], "up") for k, row in enumerate(ROWS)]
    return items + list(extra)


def test_printed_lines_a_bar_on_a_landscape_table_is_seen():
    """The bar over a name of a table set landscape is a stroke along the turned text: read in the text's frame."""
    if not _has_pdfium():
        return
    low = [(n, "~{ALERT}" if nm == "ALERT" else nm) for n, nm in PINS]
    plain = _pdf(_landscape())
    assert PT.check_pdf(plain, PINS, pin_count=8, blank=True)["status"] == "unchecked"
    assert PS.check_pdf(plain, PINS, pin_count=8, blank=True)["status"] == "agreed"
    assert PS.check_pdf(plain, low, pin_count=8, blank=True)["status"] == "unchecked"
    barred = _pdf(_landscape([("vbar", 291.5, 330, 366)]))        # over ALERT: just left of its (turned) letters
    assert [(w, b) for _, w, b in PS.visual_bars(barred, [1])[1][5]] == [("6", False), ("ALERT", True), ("Interrupt", False)]
    assert PS.check_pdf(barred, low, pin_count=8, blank=True)["status"] == "agreed"
    assert PS.check_pdf(barred, PINS, pin_count=8, blank=True)["status"] == "unchecked"


def test_printed_lines_a_sibling_column_is_not_confirmed():
    """Two number columns with no package named over them (a variant with pins 2 and 5 swapped): which column is this
    part's is not in the text, on the printed lines as in the plain text."""
    if not _has_pdfium():
        return
    rows = [("1", "1", "OUT"), ("2", "5", "VSS"), ("3", "3", "IN+"), ("4", "4", "IN-"), ("5", "2", "VDD")]
    items = []
    for col in range(3):
        items += [((100, 140, 190)[col], 700 - 20 * k, 10, row[col]) for k, row in enumerate(rows)]
    data = _pdf(items)
    assert "2 5 VSS" in PS.visual_texts(data)[1].splitlines()
    for pins in ([("1", "OUT"), ("2", "VSS"), ("3", "IN+"), ("4", "IN-"), ("5", "VDD")],
                 [("1", "OUT"), ("5", "VSS"), ("3", "IN+"), ("4", "IN-"), ("2", "VDD")]):
        v = PS.check_pdf(data, pins, pin_count=5, blank=True)
        assert v["status"] == "unchecked", v


def test_printed_lines_a_no_connect_the_table_names_otherwise_is_not_confirmed():
    if not _has_pdfium():
        return
    pins = [(n, "NC" if nm == "FAN" else nm) for n, nm in PINS]
    assert PS.check_pdf(_pdf(_by_column()), pins, pin_count=8, blank=True)["status"] != "agreed"


def test_a_table_set_landscape_is_read_in_its_own_direction():
    """A pin table turned a quarter turn on its page (PSoC 4200's pin list): the page's text is read the way it runs.
    The upright running header is left out; so is a few turned words on an upright page (a QFN drawing's top row)."""
    if not _has_pdfium():
        return
    data = _pdf(_landscape())
    lines = PS.visual_texts(data)[1].splitlines()
    assert lines[0] == "1 VDD Supply" and lines[-1] == "8 SMCLK Bus clock" and "Family Datasheet" not in lines, lines
    v = PS.check_pdf(data, PINS, pin_count=8, blank=True)
    assert v["status"] == "agreed" and v["pins"] == 8 and v["via"] == "the page's printed lines", v
    upright = _pdf(_by_column(extra=[(300, 300, 10, "PA0", "up"), (320, 300, 10, "PA1", "up")]))
    text = PS.visual_texts(upright)[1]
    assert "1 VDD Supply" in text and "PA0" not in text


def _chars(text, x, y, size=10.0, wide=0.5):
    """Characters of a run of text as _page_chars gives them: advance boxes that touch, `wide` of the size each."""
    return [(x + k * wide * size, x + (k + 1) * wide * size, y, size, c) for k, c in enumerate(text)]


def _text(chars):
    return [PS._line_text(ln) for ln in PS._lines(chars)]


def test_cells_come_apart_at_gaps_and_letters_stay_together():
    # three number cells a column apart (pypdf: '422'), then the name
    chars = _chars("VSS", 60, 500) + _chars("4", 120, 500) + _chars("2", 160, 500) + _chars("2", 200, 500) + _chars("Ground", 240, 500)
    assert _text(chars) == ["VSS 4 2 2 Ground"]
    # a number in one cell and a name with a subscript in the next (pypdf: '1V DD'): the subscript, set smaller and
    # lower, stays in its name
    chars = _chars("1", 60, 500) + _chars("V", 100, 500) + _chars("DD", 105, 497.5, size=7.0) + _chars("Power", 160, 500)
    assert _text(chars) == ["1 VDD Power"]
    # a name whose letters the stream writes one by one (pypdf: 'A L E R T'): they touch, so they are one word
    chars = _chars("6", 60, 500) + [c for k, ch in enumerate("ALERT") for c in _chars(ch, 100 + 5 * k, 500)] + _chars("/TACH", 125, 500)
    assert _text(chars) == ["6 ALERT/TACH"]
    # a real space of the text ends a word however narrow it is set
    chars = _chars("Pin", 60, 500) + [(75.0, 75.6, 500, 10.0, " ")] + _chars("Name", 75.6, 500)
    assert _text(chars) == ["Pin Name"]
    # two lines a type size apart stay two lines, top one first; a note mark set high stays on its line
    chars = _chars("2 DP", 60, 489) + _chars("1 VDD", 60, 500) + _chars("(1)", 85, 503, size=6.0)
    assert _text(chars) == ["1 VDD(1)", "2 DP"]


@lite
def test_only_an_agreement_of_a_further_reader_counts(monkeypatch):
    """The plain check's doubt or disagreement always stands (no further reader is asked); a further reader's own
    doubt or disagreement leaves the plain 'unchecked' as it was."""
    table = "PIN NAME\n1 VDD Supply\n2 DP Anode\n3 DN Cathode"
    pins = [("1", "VDD"), ("2", "DP"), ("3", "DN")]
    asked = []

    def visual(texts):
        def run(data, limit=PS.PAGES):
            asked.append(1)
            return texts
        return run
    for plain in ({"status": "disagreed", "why": "page 2 prints DP=2 with other numbers"},
                  {"status": "unchecked", "doubt": True, "why": "another column"},
                  {"status": "agreed", "page": 4, "column": 0, "pins": 3}):
        monkeypatch.setattr(PT, "check_pdf", lambda *a, _v=plain, **k: dict(_v))
        monkeypatch.setattr(PS, "visual_texts", visual({1: table}))
        assert PS.check_pdf(b"%PDF", pins) == plain and not asked
    gap = {"status": "unchecked", "why": "page 3 names 1 of 3 pins"}
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: dict(gap))
    monkeypatch.setattr(PS, "visual_bars", lambda data, pages: {})
    assert PS.check_pdf(b"%PDF", pins)["status"] == "agreed" and asked
    # the printed lines say otherwise (pins 2 and 3 the other way round): the plain verdict, word for word
    six = pins + [("4", "FAN"), ("5", "GND"), ("6", "ALERT")]
    other = "PIN NAME\n1 VDD Supply\n3 DP Anode\n2 DN Cathode\n4 FAN Fan\n5 GND Ground\n6 ALERT Interrupt"
    monkeypatch.setattr(PS, "visual_texts", visual({1: other}))
    assert PT.check({1: other}, six)["status"] == "disagreed"
    assert PS.check_pdf(b"%PDF", six) == gap
    # a doubt on the printed lines (two columns): the plain verdict
    monkeypatch.setattr(PS, "visual_texts", visual({1: "1 3 VDD\n2 2 DP\n3 1 DN"}))
    assert PT.check({1: "1 3 VDD\n2 2 DP\n3 1 DN"}, pins).get("doubt")
    assert PS.check_pdf(b"%PDF", pins) == gap
    # a reader that breaks confirms nothing
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: 1 / 0)
    assert PS.check_pdf(b"%PDF", pins) == gap
    assert PS.check_pdf(b"", pins)["status"] == "unchecked"
