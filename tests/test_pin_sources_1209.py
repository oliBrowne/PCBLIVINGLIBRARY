"""Datasheet-read symbols confirmed from the PDF's own text, read in further ways (ecadlib.pin_sources; diagnosis
2026-12-07, reports S1-S5): the same evidence pin_text reads, where pypdf's plain text hides it. Every reader is
shown with the wrong symbols it must NOT confirm. The small PDFs are written here, text item by text item; the page
texts are the shapes of real datasheets' text layers (24AA02E48, EMC2101, MCP6001, PSoC 4200 ...)."""
import functools
from ecadlib import pin_sources as PS, pin_text as PT
from tests.fixtures_lite import lite


def _has_pdfium():
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


def _pdf(*pages, latin1=False):
    """A PDF, one list of items a page: (x, y, size, text) in Helvetica, or (x, y, size, text, 'up') for text turned
    a quarter turn (reading upwards), (x, y, size, text, 'slant') for text set 30 degrees up, or ('bar', x0, x1, y) /
    ('vbar', x, y0, y1) for a thin line (an active-low bar). latin1: the text is written in Latin-1 (WinAnsi), so
    that a macron can be printed."""
    import io
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
            + (b" /Encoding /WinAnsiEncoding >>" if latin1 else b" >>")]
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
            elif len(it) > 4 and it[4] == "slant":     # text set 30 degrees up (a watermark, a slanted label)
                parts.append(b"BT /F1 %g Tf 0.866 0.5 -0.5 0.866 %g %g Tm (%s) Tj ET" % (it[2], it[0], it[1], it[3].encode()))
            elif latin1:
                text = it[3].encode("latin-1").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                parts.append(b"BT /F1 %g Tf %g %g Td (%s) Tj ET" % (it[2], it[0], it[1], text))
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


def test_slanted_text_is_not_read_into_the_lines():
    """Text that is not set along the page or a quarter turn from it (a watermark across a table, a slanted label of
    a drawing) crosses the printed lines letter by letter: each letter would join the line it happens to lie on."""
    if not _has_pdfium():
        return
    mark = [(95, 560, 14, "QJQJQJQJQJQJQJQJQJQJQJ", "slant")]
    data = _pdf(_by_column(extra=mark))
    text = PS.visual_texts(data)[1]
    assert "Q" not in text and "J" not in text, text
    assert "1 VDD Supply" in text.splitlines() and "6 ALERT Interrupt" in text.splitlines()
    assert _status(data, PINS) == "agreed"
    # the same letters upright are text like any other
    assert "QJQJ" in PS.visual_texts(_pdf(_by_column(extra=[(95, 300, 14, "QJQJ")])))[1]


def NO_BARS(data, pages):
    """bar_words of a page that is read and draws no bar (for the tests that give the page's text, not a PDF)."""
    return {p: [] for p in pages}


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
    """The plain check's doubt or disagreement always stands (no further reader is asked). A further reader's own
    disagreement or doubt is never a 'disagreed'; by itself it changes nothing: the plain verdict stands word for
    word, as main gives it (second review 2026-12-09, MEDIUM 6: the printed lines read pinout drawings as tables and
    'doubted' right reads). It holds with a doubt when another reader agreed, or when the plain check's own
    objection had been set aside (test_the_further_readers_verdicts_taken_together and the tests after it)."""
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
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {})
    assert PS.check_pdf(b"%PDF", pins)["status"] == "agreed" and asked
    # the printed lines say otherwise (pins 2 and 3 the other way round), and no reader agrees: never an agreement,
    # never a 'disagreed', and no doubt that main does not have: the plain verdict, word for word
    six = pins + [("4", "FAN"), ("5", "GND"), ("6", "ALERT")]
    other = "PIN NAME\n1 VDD Supply\n3 DP Anode\n2 DN Cathode\n4 FAN Fan\n5 GND Ground\n6 ALERT Interrupt"
    monkeypatch.setattr(PS, "visual_texts", visual({1: other}))
    assert PT.check({1: other}, six)["status"] == "disagreed"
    assert PS._visual(b"%PDF", six, {})["status"] == "disagreed"
    assert PS.check_pdf(b"%PDF", six) == gap
    # a doubt on the printed lines (two columns): the same
    monkeypatch.setattr(PS, "visual_texts", visual({1: "1 3 VDD\n2 2 DP\n3 1 DN"}))
    assert PT.check({1: "1 3 VDD\n2 2 DP\n3 1 DN"}, pins).get("doubt")
    assert PS.check_pdf(b"%PDF", pins) == gap
    # printed lines that name only some of the pins say nothing either way: the plain verdict, word for word
    monkeypatch.setattr(PS, "visual_texts", visual({1: "PIN NAME\n1 VDD Supply\n7 OUT Output"}))
    assert PS.check_pdf(b"%PDF", pins) == gap
    # a reader that breaks confirms nothing
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: 1 / 0)
    assert PS.check_pdf(b"%PDF", pins) == gap
    assert PS.check_pdf(b"", pins)["status"] == "unchecked"


@lite
def test_a_further_reader_that_breaks_confirms_nothing_and_lets_no_other_confirm(monkeypatch):
    """Every further reader is asked, so that one that says otherwise is heard. One that breaks was not heard: what
    the others agreed on is then not confirmed (and the verdict stays the plain one: the checks after it still run)."""
    if not _has_pdfium():
        return
    data = _pdf(_by_column())
    assert _status(data, PINS) == "agreed"
    for name in ("_visual", "_device_column", "_pin_lists", "_crystal"):
        real = getattr(PS, name)
        monkeypatch.setattr(PS, name, lambda *a, **k: 1 / 0)
        v = PS.check_pdf(data, PINS, pin_count=8, blank=True)
        assert v["status"] == "unchecked" and not v.get("doubt"), (name, v)
        monkeypatch.setattr(PS, name, real)
    assert _status(data, PINS) == "agreed"
    # broken bytes: unchecked, no crash
    for junk in (b"", None, b"hello world" * 50, data[:len(data) // 2], b"%PDF-1.4\n%%EOF"):
        assert PS.check_pdf(junk, PINS, pin_count=8, part="X1", blank=True, description="CRYSTAL 16MHZ")["status"] == "unchecked"


# ---------------------------------------------------------------- one reader agrees, another says otherwise
BUCK = [("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "FB"), ("5", "SW"), ("6", "BST")]
BUCK_OTHER = [("1", "VIN"), ("2", "GND"), ("3", "FB"), ("4", "EN"), ("5", "SW"), ("6", "BST")]


def _table_and_paragraphs(table, listed):
    """Page 1: a pin table written column by column (so only the printed lines show it). Page 2: 'NAME (Pin N):'
    paragraphs."""
    p1 = [(72, 720, 10, "PIN FUNCTIONS"), (72, 700, 10, "PIN"), (180, 700, 10, "NAME")]
    for col, x in ((0, 72), (1, 180)):
        p1 += [(x, 680 - 20 * k, 10, r[col]) for k, r in enumerate(table)]
    p2 = [(72, 720, 10, "PIN DESCRIPTIONS")] + [(72, 700 - 18 * k, 10, f"{nm} (Pin {n}): Text.") for k, (n, nm) in enumerate(listed)]
    return _pdf(p1, p2)


def test_one_reader_agrees_and_another_says_otherwise_nothing_is_confirmed():
    """Review 2026-12-09, HIGH 4: the table on page 1 gives EN = 3, FB = 4, the paragraphs on page 2 the other way
    round (another package's, an older revision's). One PDF confirmed two different pin maps: whichever the read
    took, the next reader agreed. Now every reader is heard, in either order."""
    if not _has_pdfium():
        return
    kw = dict(pin_count=6, part="XYZ1234DDCR", package=("SOT-23-6",), blank=True)
    data = _table_and_paragraphs(BUCK, BUCK_OTHER)
    assert PS._visual(data, BUCK, dict(kw))["status"] == "agreed" and PS._pin_lists(data, BUCK, dict(kw))["status"] == "disagreed"
    assert PS._visual(data, BUCK_OTHER, dict(kw))["status"] == "disagreed" and PS._pin_lists(data, BUCK_OTHER, dict(kw))["status"] == "agreed"
    for pins in (BUCK, BUCK_OTHER):                    # reader 1 agrees and reader 3 disagrees; then the reverse
        v = PS.check_pdf(data, pins, **kw)
        assert v["status"] == "unchecked" and v["doubt"] is True, v
    # the two say the same: confirmed, as either alone would be
    assert PS.check_pdf(_table_and_paragraphs(BUCK, BUCK), BUCK, **kw)["status"] == "agreed"
    assert PS.check_pdf(_table_and_paragraphs(BUCK, BUCK), BUCK_OTHER, **kw)["status"] == "unchecked"


def test_the_further_readers_verdicts_taken_together():
    yes = lambda page, **k: dict({"status": "agreed", "page": page, "pins": 5}, **k)
    no = lambda page: {"status": "disagreed", "page": page, "why": f"page {page} prints VDD=5 with other numbers"}
    doubt = lambda page: {"status": "unchecked", "doubt": True, "page": page, "why": "another column"}
    gap = {"status": "unchecked", "why": "page 3 names 1 of 5 pins"}
    L, C, T, X = PS.LINES, PS.COLUMN, PS.LISTS, PS.PADS
    assert PS._together([(L, None), (C, None), (T, None), (X, None)]) is None
    assert PS._together([(L, gap), (C, None), (T, None), (X, None)]) is None
    assert PS._together([(L, yes(4)), (C, None), (T, gap), (X, None)]) == yes(4)
    assert PS._together([(L, gap), (C, None), (T, yes(12)), (X, None)]) == yes(12)
    assert PS._together([(L, yes(4)), (C, None), (T, yes(12)), (X, None)]) == yes(4)          # both agree: the first
    # (a) one reader agrees and another says otherwise: one PDF, two pin maps
    for said in ([(L, yes(4)), (T, no(12))], [(L, no(4)), (T, yes(12))], [(L, yes(4)), (T, doubt(12))],
                 [(L, doubt(4)), (T, yes(12))], [(L, yes(4)), (X, no(1))], [(T, yes(4)), (X, no(1))],
                 [(L, yes(4)), (C, no(11))]):
        v = PS._together(said)
        assert v["status"] == "unchecked" and v["doubt"] is True and "says otherwise" in v["why"], said
    # an objection by itself, or several with no agreement beside them: the plain verdict stands as main gives it
    for said in ([(L, no(4))], [(T, doubt(2))], [(X, no(1))], [(C, no(11))], [(L, no(4)), (T, doubt(2)), (X, no(1))],
                 [(L, doubt(4)), (C, None), (T, gap), (X, None)]):
        assert PS._together(said) is None, said
    # (b) ... unless the plain check's own objection had been set aside for a part-read drawing: then it is a doubt
    for said in ([(L, no(4))], [(T, doubt(2))], [(X, no(1))], [(C, no(11))]):
        v = PS._together(said, True)
        assert v["status"] == "unchecked" and v["doubt"] is True and "says otherwise" in v["why"], said
    assert PS._together([(L, gap), (T, None)], True) is None and PS._together([(L, yes(4)), (T, gap)], True) == yes(4)
    # the one that is explained: the printed lines' own reading of the page whose device column agrees
    assert PS._together([(L, no(11)), (C, yes(11))]) == yes(11)
    assert PS._together([(L, doubt(11)), (C, yes(11)), (T, yes(12))]) == yes(11)
    assert PS._together([(L, no(11)), (C, yes(11))], True) == yes(11)
    for said in ([(L, no(12)), (C, yes(11))],                       # the printed lines disagree on another page
                 [(L, no(11)), (C, yes(11)), (T, no(3))],             # ... and a pin list disagrees too
                 [(T, no(11)), (C, yes(11))],                         # only the printed-lines reader's is explained
                 [(L, no(11)), (T, yes(11))]):                        # the device column did not agree
        assert PS._together(said)["doubt"] is True, said
    assert PS._together([(L, no(11)), (C, gap)]) is None            # the device column did not agree, nor anyone
    # an agreement a guard refused without a doubt: its reason, and it does not stop another reader's agreement
    refused = {"status": "unchecked", "page": 4, "refused": True, "why": "page 4 prints a table heading twice"}
    assert PS._together([(L, refused), (T, None)]) == {"status": "unchecked", "page": 4, "why": "page 4 prints a table heading twice"}
    assert PS._together([(L, refused), (T, yes(12))]) == yes(12)
    assert PS._together([(L, refused), (T, no(12))]) == PS._together([(L, refused), (T, None)])   # no agreement stands:
    #                                                                 the objection is by itself, and adds no doubt
    # an agreement a guard refused WITH a doubt (the bars on one function, a second table, another page's numbers)
    # keeps its doubt, by itself and whatever another reader agrees with
    barred = dict(refused, doubt=True, why="a bar is drawn over part of 'ALERT/TACH'")
    for said in ([(L, barred)], [(L, barred), (T, yes(12))], [(L, gap), (C, barred)], [(T, barred), (L, no(4))]):
        v = PS._together(said)
        assert v["status"] == "unchecked" and v["doubt"] is True and "ALERT/TACH" in v["why"] and "refused" not in v, said
    assert PS._together([(L, barred), (C, yes(4))])["doubt"] is True     # ... not explained by the device column either


@lite
def test_a_pin_list_that_agrees_while_another_page_prints_other_numbers_is_a_doubt(monkeypatch):
    """The pin-list reader by itself (the plain check and the printed-lines reader would each have said so first, so
    only the function shows it): its list agrees, a table on another page gives two pins other numbers."""
    listed = "PIN DESCRIPTIONS\n" + "\n".join(f"{nm} (Pin {n}): Text." for n, nm in BUCK)
    table = "PIN NAME\n" + "\n".join(f"{n} {nm} Text" for n, nm in BUCK_OTHER)
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: {})
    kw = dict(pin_count=6, part="XYZ1234DDCR", package=(), blank=True)
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {1: listed})
    assert PS._pin_lists(b"%PDF", BUCK, dict(kw))["status"] == "agreed"
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {1: listed, 2: table})
    v = PS._pin_lists(b"%PDF", BUCK, dict(kw))
    assert v["status"] == "unchecked" and v["doubt"] is True and v["page"] == 1, v
    # the list itself gives two pins other numbers than the read
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {1: listed})
    assert PS._pin_lists(b"%PDF", BUCK_OTHER, dict(kw))["status"] == "disagreed"


def _family_pdf(second_page=()):
    rows = [("1", "1", "4", "VOUT"), ("4", "4", "3", "VIN-"), ("3", "3", "1", "VIN+"), ("5", "2", "5", "VDD"), ("2", "5", "2", "VSS")]
    xs = (100, 190, 280, 430)
    items = [(88, 720, 10, "MCP6001"), (176, 720, 10, "MCP6001R"), (266, 720, 10, "MCP6001U")]
    for col in range(4):                               # written column by column, as _by_column
        items += [(xs[col], 700 - 20 * k, 10, row[col]) for k, row in enumerate(rows)]
    return _pdf(items, list(second_page)) if second_page else _pdf(items)


def test_the_printed_lines_doubt_about_a_device_table_is_settled_by_its_own_column_only():
    """The one disagreement that is explained: the printed-lines reader takes a table with one number column per
    device for one table with other numbers in another column; the device-column reader, which reads this part's
    column of that same page, agrees. A disagreement on any OTHER page is not explained by it."""
    if not _has_pdfium():
        return
    kw = dict(pin_count=5, part="MCP6001T-I/OT", blank=True)
    data = _family_pdf()
    lines = PS._visual(data, BASE, dict(kw))
    assert lines["status"] == "disagreed" or lines.get("doubt"), lines
    assert PS.check_pdf(data, BASE, **kw)["status"] == "agreed"
    # page 2: a plain table (column by column) that gives VDD and VSS the other way round
    swapped = [(100, 700 - 20 * k, 10, n) for k, (n, _) in enumerate(R_PINS)] + [(300, 700 - 20 * k, 10, nm) for k, (_, nm) in enumerate(R_PINS)]
    two = _family_pdf(swapped)
    assert PS._device_column(two, BASE, dict(kw)).get("doubt")       # 'page 1 agrees, but page 2 prints ... other numbers'
    v = PS.check_pdf(two, BASE, **kw)
    assert v["status"] == "unchecked" and v["doubt"] is True, v
    # this part's own column says otherwise than the read (the sibling's pins): the reader objects, and with no
    # agreement beside it the verdict is the plain check's (never an agreement)
    own = PS._device_column(data, R_PINS, dict(kw))
    assert own["status"] == "unchecked" and own["doubt"] is True and "VDD=2, VSS=5" in own["why"], own
    assert PS.check_pdf(data, R_PINS, **kw) == PT.check_pdf(data, R_PINS, **kw)
    assert PS.check_pdf(data, R_PINS, **kw)["status"] == "unchecked"


# ---------------------------------------------------------------- a bar over ONE function of a name (ALERT/TACH)
# Review 2026-12-09, CRITICAL 1: EMC2101's page 11 prints pin 6 as ALERT/TACH with a bar over ALERT only. A bar is
# looked for over the whole word, so the page showed 'no bar' and a read that lost the bar was released.
MULTI = [(n, "ALERT/TACH" if nm == "ALERT" else nm, d) for n, nm, d in ROWS]
OVER_ALERT, OVER_TACH, OVER_BOTH = ("bar", 330, 362.2, 608.5), ("bar", 365.2, 392.2, 608.5), ("bar", 330, 392.2, 608.5)


def _pin6(name, rows=MULTI):
    return [(n, name if n == "6" else nm) for n, nm, _ in rows]


def _status(data, pins, **kw):
    return PS.check_pdf(data, pins, pin_count=len(pins), blank=True, **kw)["status"]


def test_a_bar_over_one_function_of_a_name_is_compared_function_by_function():
    if not _has_pdfium():
        return
    page = _pdf(_by_column(MULTI, extra=[OVER_ALERT]))
    row = [w for ln in PS.bar_words(page, [1])[1] for w in ln if w[1] == "ALERT/TACH"]
    assert [(w[2], "".join("^" if o else "_" for o in w[3])) for w in row] == [(False, "^^^^^_____")], row
    assert [(w, b) for _, w, b in PS.visual_bars(page, [1])[1][6]][:2] == [("6", False), ("ALERT/TACH", False)]
    assert _status(page, _pin6("ALERT/TACH")) == "unchecked"          # the read that lost the bar: not confirmed
    assert _status(page, _pin6("~{ALERT}/TACH")) == "agreed"          # the bar where the page draws it
    assert _status(page, _pin6("ALERT/~{TACH}")) == "unchecked"       # over the other function
    assert _status(page, _pin6("~{ALERT/TACH}")) == "unchecked"       # over both
    # no bar on the page: a read that marks one function is not confirmed either
    plain = _pdf(_by_column(MULTI))
    assert _status(plain, _pin6("ALERT/TACH")) == "agreed"
    assert _status(plain, _pin6("~{ALERT}/TACH")) == "unchecked"
    assert _status(plain, _pin6("ALERT/~{TACH}")) == "unchecked"
    # the bar over the second function, and over the whole name
    second = _pdf(_by_column(MULTI, extra=[OVER_TACH]))
    assert _status(second, _pin6("ALERT/~{TACH}")) == "agreed"
    assert _status(second, _pin6("ALERT/TACH")) == "unchecked" and _status(second, _pin6("~{ALERT}/TACH")) == "unchecked"
    whole = _pdf(_by_column(MULTI, extra=[OVER_BOTH]))
    assert _status(whole, _pin6("~{ALERT/TACH}")) == "agreed"
    assert _status(whole, _pin6("ALERT/TACH")) == "unchecked" and _status(whole, _pin6("~{ALERT}/TACH")) == "unchecked"


def test_a_bar_over_some_letters_of_a_name_confirms_nothing():
    """A stroke over part of a one-function name (ALE of ALERT), or over one function of a name the read gives only
    in part: what it marks is not known. A stroke over part of a word that is no pin's name changes nothing."""
    if not _has_pdfium():
        return
    some = _pdf(_by_column(extra=[("bar", 330, 349, 608.5)]))
    assert _status(some, PINS) == "unchecked" and _status(some, _pin6("~{ALERT}", ROWS)) == "unchecked"
    # the read names pin 4 FAN; the page prints FAN/PWM on the row of pin 4 ... and TACH/FAN with a bar over TACH on
    # another line: a bar over part of a word that holds this pin's name
    other = _pdf(_by_column(extra=[(72, 300, 10, "TACH/FAN"), ("bar", 72, 99, 308.5)]))
    assert _status(_pdf(_by_column(extra=[(72, 300, 10, "TACH/FAN")])), PINS) == "agreed"
    assert _status(other, PINS) == "unchecked"
    # a word that is none of the read's names: nothing to do with its pins
    assert _status(_pdf(_by_column(extra=[(72, 300, 10, "RD/WR"), ("bar", 72, 87, 308.5)])), PINS) == "agreed"
    # the read gives pin 6 two functions, ALERT/TACH, and its row draws no bar; another line prints ALERT/PWM with the
    # bar over ALERT: a bar over one of this pin's functions, in a word that is not its whole name
    part = [(72, 300, 10, "ALERT/PWM"), ("bar", 72, 104.2, 308.5)]
    assert _status(_pdf(_by_column(MULTI, extra=part[:1])), _pin6("ALERT/TACH")) == "agreed"
    assert _status(_pdf(_by_column(MULTI, extra=part)), _pin6("ALERT/TACH")) == "unchecked"


def test_part_bars_function_by_function():
    """_part_bars on bar_words' lines: (is it a doubt about the read, why), or None."""
    def word(x, text, over=""):
        return (x, text, False, tuple(c == "^" for c in over.ljust(len(text), "_")))
    row = lambda name, over, gap=0: [word(0, "6")] + [word(10 + k, "x") for k in range(gap)] + [word(40, name, over), word(90, "Interrupt")]
    pin = lambda name: [("5", "GND"), ("6", name)]
    assert PS._part_bars(pin("ALERT/TACH"), [row("ALERT/TACH", "")]) is None
    assert PS._part_bars(pin("~{ALERT}/TACH"), [row("ALERT/TACH", "^^^^^")]) is None
    assert PS._part_bars(pin("ALERT/~{TACH}"), [row("ALERT/TACH", "______^^^^")]) is None
    assert PS._part_bars(pin("ALERT#/TACH"), [row("ALERT#/TACH", "")]) is None            # a mark the text itself prints
    # the page bars a function the symbol does not mark: a doubt about the read
    for name, over in (("ALERT/TACH", "^^^^^"), ("ALERT/TACH", "______^^^^"), ("~{ALERT}/TACH", "______^^^^"),
                       ("ALERT/TACH", "^^^"), ("~{ALERT}/TACH", "^^^"), ("~{ALERT/TACH}", "^^^^^")):
        got = PS._part_bars(pin(name), [row("ALERT/TACH", over)])
        assert got and got[0] is True and "ALERT/TACH" in got[1], (name, over)
    # the symbol marks a function and its row shows no such bar, or the name is not printed by its number at all
    for lines in ([row("ALERT/TACH", "")], [row("ALERT/TACH", "^^^^^", gap=4)], [[word(0, "6"), word(40, "Interrupt")]], []):
        got = PS._part_bars(pin("~{ALERT}/TACH"), lines)
        assert got and got[0] is False and "pin 6" in got[1], lines
    # two copies by the number that differ
    assert PS._part_bars(pin("~{ALERT}/TACH"), [row("ALERT/TACH", "^^^^^"), row("ALERT/TACH", "")])
    assert PS._name_parts("~{ALERT}/TACH") == [("ALERT", True), ("TACH", False)]
    assert PS._name_parts("~{CS/SS}") == [("CS", True), ("SS", True)] and PS._name_parts("RD/~{WR}") == [("RD", False), ("WR", True)]
    assert PS._name_parts("/EN") == [("EN", True)] and PS._name_parts("VDD") == [("VDD", False)]
    assert PS._name_parts("nCS/PA4") == [("NCS", True), ("PA4", False)]


@lite
def test_bars_that_cannot_be_read_confirm_nothing(monkeypatch):
    """The page's drawn bars are part of what a further reader compares: when they cannot be read (the reader breaks,
    or gives nothing for the page), its agreement is not taken."""
    if not _has_pdfium():
        return
    page = _pdf(_by_column())
    assert _status(page, PINS) == "agreed"
    real = PS.bar_words
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: {})
    assert _status(page, PINS) == "unchecked"
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: 1 / 0)
    assert _status(page, PINS) == "unchecked"
    monkeypatch.setattr(PS, "bar_words", real)
    assert _status(page, PINS) == "agreed"


def test_pin_paragraphs_a_bar_over_one_function_is_compared_too():
    if not _has_pdfium():
        return
    paras = [("ALERT/TACH (Pin 1): Interrupt or tachometer", 700), ("VIN (Pin 2): Supply", 680),
             ("GND (Pin 3): Ground", 660), ("OUT (Pin 4): Output", 640)]
    items = [(72, 720, 10, "PIN FUNCTIONS")] + [(72, y, 10, t) for t, y in paras]
    pins = [("1", "ALERT/TACH"), ("2", "VIN"), ("3", "GND"), ("4", "OUT")]
    low = [("1", "~{ALERT}/TACH")] + pins[1:]
    plain, barred = _pdf(items), _pdf(items + [("bar", 72, 104.2, 708.5)])
    assert _status(plain, pins) == "agreed" and _status(plain, low) == "unchecked"
    assert _status(barred, low) == "agreed" and _status(barred, pins) == "unchecked"


def test_a_read_that_lost_the_bar_over_one_function_is_not_released():
    """The release gate itself (librarian.read_confirmed) on the EMC2101 shape: held without the bar, released with."""
    if not _has_pdfium():
        return
    from ecadlib import librarian as L
    page = _pdf(_by_column(MULTI, extra=[OVER_ALERT]))
    res = lambda pins: {"needs_review": [], "spec": {"pin_count": 8}, "symbol": {"pins": [{"num": n, "name": nm} for n, nm in pins]}}
    job = {"data": page, "part": "EMC2101-R-ACZL-TR", "search_description": "IC FAN CTRLR I2C/SMBUS 8MSOP"}
    assert L.read_confirmed(res(_pin6("ALERT/TACH")), job, ["symbol"]) is None
    assert L.read_confirmed(res(_pin6("ALERT/TACH")), job, ["symbol"], drawn=lambda: {"status": "agreed", "why": "x", "pages": [1]}) is None
    why = L.read_confirmed(res(_pin6("~{ALERT}/TACH")), job, ["symbol"])
    assert why and "8 pins agree with the pin table on PDF page 1" in why, why


# ---------------------------------------------------------------- two tables that one printed line holds
# Review 2026-12-09, HIGH 2 and 3: the row reader takes ONE run of number cells per line and the words after it, so
# two packages' tables side by side ('2 IN- 2 OUT') confirm either package's pins, and a table with a Pin / Name pair
# of columns per package confirms the first package's numbers for every package.
SOIC = [("1", "OUT"), ("2", "IN-"), ("3", "IN+"), ("4", "VSS"), ("5", "EN"), ("6", "PG"), ("7", "FB"), ("8", "VDD")]
DFN = [("1", "VDD"), ("2", "OUT"), ("3", "IN-"), ("4", "IN+"), ("5", "VSS"), ("6", "EN"), ("7", "PG"), ("8", "FB")]


def _side_by_side(heads=True, titles=False, lower=0):
    """SOIC's pin table on the left, DFN's on the right (set `lower` pt lower), each written column by column."""
    items = [(72, 740, 12, "XYZ1234 Low-noise amplifier")]
    if titles:
        items += [(72, 700, 10, "SOIC-8 (D) Pin Functions"), (330, 700 - lower, 10, "DFN-8 (DRB) Pin Functions")]
    if heads:
        items += [(72, 680, 10, "PIN"), (150, 680, 10, "NAME"), (330, 680 - lower, 10, "PIN"), (408, 680 - lower, 10, "NAME")]
    for col, x in ((0, 72), (1, 150)):
        items += [(x, 660 - 20 * k, 10, row[col]) for k, row in enumerate(SOIC)]
    for col, x in ((0, 330), (1, 408)):
        items += [(x, 660 - lower - 20 * k, 10, row[col]) for k, row in enumerate(DFN)]
    return _pdf(items)


def test_two_tables_side_by_side_on_one_printed_line_confirm_neither():
    if not _has_pdfium():
        return
    kw = dict(part="XYZ1234DR", package=("SOIC-8_3.9x4.9mm_P1.27mm", '8-SOIC (0.154", 3.90mm Width)'))
    for data in (_side_by_side(), _side_by_side(heads=False, titles=True), _side_by_side(titles=True)):
        lines = PS.visual_texts(data)[1].splitlines()
        assert "2 IN- 2 OUT" in lines, lines
        assert PT.check({1: "\n".join(lines)}, DFN, pin_count=8, blank=True)["status"] == "agreed"   # what the lines say
        for pins in (SOIC, DFN):                       # the wrong package's pins, and so the right one's too
            assert _status(data, pins, **kw) == "unchecked", pins
    # the left table alone is read as before
    alone = _pdf([(72, 680, 10, "PIN"), (150, 680, 10, "NAME")] + [(x, 660 - 20 * k, 10, row[col])
                                                                 for col, x in ((0, 72), (1, 150)) for k, row in enumerate(SOIC)])
    assert _status(alone, SOIC, **kw) == "agreed" and _status(alone, DFN, **kw) == "unchecked"


def _pair_per_package():
    """'Pin Name | Pin Name | Description', a pair of columns per package (SOIC-8, DFN-8) -> the PDF, the first
    pair's pins, the second pair's."""
    rows = [("1", "OUT", "3", "OUT", "Output"), ("2", "IN-", "4", "IN-", "Inverting input"), ("3", "IN+", "5", "IN+", "Noninverting input"),
            ("4", "VSS", "6", "VSS", "Ground"), ("5", "EN", "7", "EN", "Enable"), ("6", "PG", "8", "PG", "Power good"),
            ("7", "FB", "1", "FB", "Feedback"), ("8", "VDD", "2", "VDD", "Supply")]
    xs = (72, 110, 190, 228, 330)
    items = [(72, 700, 10, "SOIC-8"), (190, 700, 10, "DFN-8"), (72, 685, 10, "Pin"), (110, 685, 10, "Name"),
             (190, 685, 10, "Pin"), (228, 685, 10, "Name"), (330, 685, 10, "Description")]
    for col, x in enumerate(xs):
        items += [(x, 665 - 20 * k, 10, r[col]) for k, r in enumerate(rows)]
    return _pdf(items), [(r[0], r[1]) for r in rows], [(r[2], r[3]) for r in rows]


def test_a_pin_name_pair_of_columns_per_package_confirms_no_package():
    """Cypress PSoC's layout: 'Pin Name | Pin Name | Description', one pair per package. Only the first pair's numbers
    are read as the row's: the other package's part must not be confirmed with them."""
    if not _has_pdfium():
        return
    data, first, second = _pair_per_package()
    assert "Pin Name Pin Name Description" in PS.visual_texts(data)[1].splitlines()
    assert PT.check(PS.visual_texts(data), first, pin_count=8, blank=True)["status"] == "agreed"
    kw = dict(part="XYZ1234DRBR", package=("DFN-8-1EP_3x3mm_P0.65mm", "8-VDFN Exposed Pad"))
    assert _status(data, first, **kw) == "unchecked" and _status(data, second, **kw) == "unchecked"


def test_the_release_gate_holds_two_tables_on_one_line_and_readers_that_differ():
    """The release gate itself (librarian.read_confirmed) on the review's HIGH 2, 3 and 4: neither package's pins of
    two tables side by side, nor of a Pin / Name pair of columns per package, nor a read that one reader of the text
    agrees with while another says otherwise is released; and where the verdict is a doubt (HIGH 4, a second table
    on other lines), not from a pinout drawing that agrees either. The same gate releases the table that stands
    alone."""
    if not _has_pdfium():
        return
    from ecadlib import librarian as L
    res = lambda pins: {"needs_review": [], "spec": {"pin_count": len(pins)},
                        "symbol": {"pins": [{"num": n, "name": nm} for n, nm in pins]}}
    drawn = lambda: {"status": "agreed", "why": "x", "pages": [1]}
    job = lambda data, part, land: {"data": data, "part": part, "search_package": land, "search_description": "IC OPAMP"}
    pair, first, second = _pair_per_package()
    for data, part, land, reads in (
            (_side_by_side(), "XYZ1234DR", "8-SOIC", (SOIC, DFN)),                           # HIGH 2
            (_side_by_side(titles=True), "XYZ1234DRBR", "8-VDFN Exposed Pad", (SOIC, DFN)),
            (pair, "XYZ1234DRBR", "8-VDFN Exposed Pad", (first, second)),                    # HIGH 3
            (pair, "XYZ1234DR", "8-SOIC", (first, second))):
        for pins in reads:
            assert L.read_confirmed(res(pins), job(data, part, land), ["symbol"]) is None, (part, pins)
    for data, reads in ((_table_and_paragraphs(BUCK, BUCK_OTHER), (BUCK, BUCK_OTHER)),      # HIGH 4, both orders
                        (_side_by_side(heads=False, lower=7), (SOIC, DFN))):                  # a second table on other lines
        for pins in reads:
            j = job(data, "XYZ1234DDCR", "SOT-23-6")
            assert L.read_confirmed(res(pins), j, ["symbol"]) is None, pins
            assert L.read_confirmed(res(pins), j, ["symbol"], drawn=drawn) is None, pins     # a doubt: no drawing asked
    why = L.read_confirmed(res(BUCK), job(_table_and_paragraphs(BUCK, BUCK), "XYZ1234DDCR", "SOT-23-6"), ["symbol"])
    assert why and "6 pins agree with the pin table on PDF page 1" in why, why
    assert L.read_confirmed(res(BUCK_OTHER), job(_table_and_paragraphs(BUCK, BUCK), "XYZ1234DDCR", "SOT-23-6"), ["symbol"]) is None


def test_a_heading_said_twice_on_one_line():
    for line in ("PIN NAME PIN NAME", "Pin Name Pin Name Pin Name Pin Name Analog Alt 1 Alt 2", "Pin No. Symbol Pin No. Symbol",
                 "No. Name Function No. Name Function", "Pin# Name Pin# Name", "Terminal Function Terminal Function",
                 "NO. NAME I/O DESCRIPTION NO. NAME I/O DESCRIPTION", "Pin Symbol Description Pin Symbol Description",
                 "SOIC-8 (D) Pin Functions DFN-8 (DRB) Pin Functions", "Pin Description: SOT-23 Pin Descriptions: SC-70",
                 "Signal Name Signal Name", "Ball Name Ball Name", "Lead Designation Lead Designation",
                 "Pin Configuration (top view) Pin Configuration (bottom view)", "Pad Assignment Pad Assignments",
                 "Pin Type Pin Type", "Pin Mnemonic Pin Mnemonic", "Pin n° Symbol Pin n° Symbol", "Pin Num Pin Num", "Pin Number Pin Number"):
        assert PS._repeated_heading("Title\n" + line + "\n1 VDD") == line, line
    for line in ("Pin Name Pin Type Description",                    # EMC2101: the pin's name, the pin's type
                 "Pin No. Symbol Function", "Name SOIC 5-Pin SOT-23 6-Pin SOT-23 Description", "Pin n° Symbol Name and function",
                 "5-Lead 8-Lead 8-Lead 8-Lead Symbol Description", "TABLE 3-1: PIN FUNCTION TABLE",
                 "Connect this pin to the supply; tie that pin to ground", "1 VDD Supply 3 V", ""):
        assert PS._repeated_heading(line) is None, line


def test_a_second_table_that_gives_the_numbers_other_names_of_the_symbol():
    """Two packages' tables side by side whose rows do not share a baseline come out as lines in turn ('1 OUT',
    '1 VDD', '2 IN-', '2 OUT' ...), and one below the other they read the same: each name is printed with the read's
    number somewhere, whichever table the read took. A page whose rows give a pin number the name of another of the
    symbol's pins has a second table: which is this part's is not in the text."""
    if not _has_pdfium():
        return
    kw = dict(part="XYZ1234DR", package=("SOIC-8_3.9x4.9mm_P1.27mm", '8-SOIC (0.154", 3.90mm Width)'))
    for lower in (7, 10):
        data = _side_by_side(heads=False, lower=lower)
        lines = PS.visual_texts(data)[1].splitlines()
        assert lines[1:5] == ["1 OUT", "1 VDD", "2 IN-", "2 OUT"], lines
        assert PT.check({1: "\n".join(lines)}, DFN, pin_count=8, blank=True)["status"] == "agreed"
        for pins in (SOIC, DFN):
            v = PS.check_pdf(data, pins, pin_count=8, blank=True, **kw)
            assert v["status"] == "unchecked" and v.get("doubt"), v
    text = "PIN NAME\n" + "\n".join(f"{n} {nm} Text" for n, nm in SOIC)
    assert PS._second_names(text, 0, SOIC, None) == []
    assert PS._second_names(text + "\n5 EN pin of the other package", 0, SOIC, None) == []      # its own name again
    assert PS._second_names(text + "\n3 V VDD supply", 0, SOIC, None) == []                      # not the row's name
    assert PS._second_names(text + "\n2 OUT Output", 0, SOIC, None) == ["2 OUT"]                 # one row is enough
    assert PS._second_names(text + "\nOUT 2 Output", 0, SOIC, None) == ["2 OUT"]
    assert PS._second_names(text + "\n9 OUT Output", 0, SOIC, None) == []                        # no pin of this part
    # the second table titled for another device of the family is not this part's (and is told apart by its title)
    assert PS._second_names(TWO_TABLES, 0, UCC11, "UCC27511DBVR") == []
    assert PS._second_names(TWO_TABLES, 0, UCC11, None) == ["1 IN+", "2 GND", "3 VDD", "5 GND", "6 IN-"]   # no part number:
    #                                                                                         no title tells them apart


# ---------------------------------------------------------------- rule 2: one number column per device of a family
def test_the_longest_printed_device_name_that_begins_the_part_number():
    family = ["MCP6001", "MCP6001R", "MCP6001U", "MCP6002", "MCP6004"]
    assert PS.device_of(family, "MCP6001T-I/OT") == "MCP6001"
    assert PS.device_of(family, "MCP6001RT-I/OT") == "MCP6001R"
    assert PS.device_of(family, "MCP6001UT-E/OT") == "MCP6001U"
    assert PS.device_of(family, "MCP6004-I/SL") == "MCP6004"
    assert PS.device_of(family, "MCP6021T-E/OT") is None             # no name of the header begins it
    assert PS.device_of(["OPA350", "OPA2350", "OPA4350", "OPA4350"], "OPA350UA") == "OPA350"
    assert PS.device_of(["OPA350", "OPA2350", "OPA4350", "OPA4350"], "OPA4350UA") is None    # printed over two columns
    assert PS.device_of(["MCP41X1", "MCP41X2"], "MCP4131-103E/SN") == "MCP41X1"             # X: any one character
    assert PS.device_of(["TL071x", "TL072x"], "TL072CDR") == "TL072x"
    assert PS.device_of(["LM3", "LM358"], "LM358DR") == "LM358" and PS.device_of(["LM3", "LM2"], "LM358DR") is None
    assert PS.device_of(family, "") is None and PS.device_of(family, None) is None


def _words(*cells, size=10.0):
    """One printed line as visual_lines gives it: (x, text) cells -> (x0, x1, text, size), a character 5 pt wide."""
    return [(x, x + 5.0 * len(t), t, size) for x, t in cells]


FAMILY_HEAD = _words((85, "MCP6001"), (131, "MCP6001R"), (182, "MCP6001U"), (254, "MCP6002"), (322, "MCP6004"))
FAMILY_SUB = _words((91, "5-Lead"), (139, "5-Lead"), (191, "5-Lead"), (244, "8-Lead"), (286, "8-Lead"), (380, "Symbol"),
                    (463, "Description"))
COLS = (102, 151, 202, 255, 297, 339)                  # the six number columns: MCP6002 heads two (MSOP and DFN)


def _family_row(cells, *rest):
    return _words(*[(x - 2 if c == "—" else x, c) for x, c in zip(COLS, cells)], *rest)


FAMILY = [_words((85, "TABLE"), (115, "3-1:"), (140, "PIN"), (160, "FUNCTION"), (205, "TABLE")), FAMILY_HEAD, FAMILY_SUB,
          _family_row("114111", (371, "VOUT,"), (396, "VOUTA"), (426, "Analog"), (460, "Output")),
          _family_row("443222", (375, "VIN-,"), (396, "VINA-"), (426, "Inverting"), (475, "Input")),
          _family_row("331333", (373, "VIN+,"), (396, "VINA+"), (426, "Noninverting"), (490, "Input")),
          _family_row(("5", "2", "5", "8", "8", "4"), (388, "VDD"), (426, "Positive"), (470, "Supply")),
          _family_row("———555", (384, "VINB+"), (426, "Noninverting"), (490, "Input")),
          _family_row(("2", "5", "2", "4", "4", "11"), (388, "VSS"), (426, "Negative"), (470, "Supply"))]
BASE = [("1", "VOUT"), ("2", "VSS"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VDD")]
R_PINS = [("1", "VOUT"), ("2", "VDD"), ("3", "VIN+"), ("4", "VIN-"), ("5", "VSS")]
U_PINS = [("1", "VIN+"), ("2", "VSS"), ("3", "VIN-"), ("4", "VOUT"), ("5", "VDD")]


def _own(lines, part, pins):
    got = PS._own_column(lines, part)
    return got and (got[1], PT.check({11: got[0]}, pins, part=part, pin_count=len(pins), blank=True)["status"])


def test_this_parts_column_under_its_device_name():
    """MCP6001 / MCP6001R / MCP6001U print one number column each (pins 2 and 5 swapped; the inputs and output
    moved): the column under the longest device name that begins the part number is this part's, and the other
    devices' cells are not read at all."""
    assert PT.check({11: "\n".join(" ".join(w[2] for w in ln) for ln in FAMILY)}, BASE, pin_count=5)["status"] != "agreed"
    text, name = PS._own_column(FAMILY, "MCP6001T-I/OT")
    assert name == "MCP6001" and "1 VOUT VOUTA Analog Output" in text and "5 VDD Positive Supply" in text, text
    assert "— VINB+ Noninverting Input" in text and "2 VSS Negative Supply" in text
    assert _own(FAMILY, "MCP6001T-I/OT", BASE) == ("MCP6001", "agreed")
    assert _own(FAMILY, "MCP6001RT-I/OT", R_PINS) == ("MCP6001R", "agreed")
    assert _own(FAMILY, "MCP6001UT-I/OT", U_PINS) == ("MCP6001U", "agreed")


def test_a_sibling_devices_column_is_not_confirmed():
    for part, pins in (("MCP6001T-I/OT", R_PINS), ("MCP6001T-I/OT", U_PINS), ("MCP6001RT-I/OT", BASE),
                       ("MCP6001UT-I/OT", BASE), ("MCP6001UT-I/OT", R_PINS)):
        got = _own(FAMILY, part, pins)
        assert got and got[1] != "agreed", (part, got)


def test_a_device_column_is_refused_on_anything_unusual():
    # one device name over two columns (MCP6002: MSOP and DFN): which is this part's is not in the name
    assert PS._own_column(FAMILY, "MCP6002-I/SN") is None
    # no name of the header begins the part number; no part number
    assert PS._own_column(FAMILY, "MCP6021T-E/OT") is None and PS._own_column(FAMILY, "") is None
    # a title that lists the family over a table with one number column: its names head no columns
    one = [FAMILY_HEAD] + [_words((102, n), (388, nm), (426, "Pin")) for n, nm in BASE]
    assert PS._own_column(one, "MCP6001T-I/OT") is None
    # ... and a list with commas, or a line with other words, is no header at all
    assert PS._device_header(_words((85, "MCP6001,"), (131, "MCP6001R,"), (182, "MCP6001U"))) is None
    assert PS._device_header(_words((40, "The"), (85, "MCP6001"), (131, "MCP6001R"), (182, "family"))) is None
    assert PS._device_header(_words((85, "SOT23"), (131, "SC70"))) is None             # packages, not devices
    assert PS._device_header(_words((40, "NAME"), (85, "OPA350"), (131, "OPA2350"), (182, "OPA4350"), (222, "SO-14"),
                                    (254, "OPA4350"), (294, "SSOP"), (330, "I/O"), (360, "DESCRIPTION")))
    # the first row far under the header: not this table's header
    far = FAMILY[:3] + [_words((85, "Note"), (115, "text"))] * 8 + FAMILY[3:]
    assert PS._own_column(far, "MCP6001T-I/OT") is None
    # a cell that is no plain number under this part's name (a ball) is not taken for its pin
    balls = FAMILY[:3] + [_family_row(("A1", "1", "4", "1", "1", "1"), (371, "VOUT")), *FAMILY[4:]]
    assert _own(balls, "MCP6001T-I/OT", BASE) != ("MCP6001", "agreed")


def test_two_cells_of_one_row_under_this_parts_name_are_not_one_column():
    """This part's device name over two number cells of one row (two packages of the device under one name): which
    is this part's the name does not say. A list of pins in one cell ('3, 5') is one cell."""
    extra = {"1": "4", "4": "3", "3": "1", "5": "5", "—": "—", "2": "2"}
    two = FAMILY[:3] + [ln[:1] + _words((112, extra[ln[0][2]])) + ln[1:] for ln in FAMILY[3:]]
    assert [w[2] for w in two[3][:3]] == ["1", "4", "1"] and two[3][0][0] < two[3][1][0] < 120     # both under MCP6001
    assert PS._own_column(two, "MCP6001T-I/OT") is None
    assert PS._own_column(two, "MCP6001RT-I/OT")[1] == "MCP6001R"         # the other devices' columns are as before
    listed = FAMILY[:3] + [_family_row("114111", (371, "VOUT")), _family_row("443222", (375, "VIN-")),
                           [(98.0, 106.0, "3,", 10.0), (108.0, 113.0, "5", 10.0)] + _family_row("331333", (373, "VIN+"))[1:],
                           _family_row(("2", "5", "2", "4", "4", "11"), (388, "VSS"))]
    text, name = PS._own_column(listed, "MCP6001T-I/OT")
    assert name == "MCP6001" and "3, 5 VIN+" in text, text


def test_device_column_from_a_pdf_and_only_with_the_part_number():
    if not _has_pdfium():
        return
    rows = [("1", "1", "4", "VOUT"), ("4", "4", "3", "VIN-"), ("3", "3", "1", "VIN+"), ("5", "2", "5", "VDD"), ("2", "5", "2", "VSS")]
    xs = (100, 190, 280, 430)
    items = [(88, 720, 10, "MCP6001"), (176, 720, 10, "MCP6001R"), (266, 720, 10, "MCP6001U")]
    for col in range(4):                               # written column by column, as _by_column
        items += [(xs[col], 700 - 20 * k, 10, row[col]) for k, row in enumerate(rows)]
    data = _pdf(items)
    assert PT.check_pdf(data, BASE, pin_count=5, part="MCP6001T-I/OT", blank=True)["status"] == "unchecked"
    v = PS.check_pdf(data, BASE, pin_count=5, part="MCP6001T-I/OT", blank=True)
    assert v["status"] == "agreed" and "MCP6001 column" in v["via"], v
    assert PS.check_pdf(data, R_PINS, pin_count=5, part="MCP6001RT-I/OT", blank=True)["status"] == "agreed"
    for part, pins in (("MCP6001T-I/OT", R_PINS), ("MCP6001RT-I/OT", BASE), ("MCP6001T-I/OT", U_PINS), (None, BASE), ("", BASE)):
        assert PS.check_pdf(data, pins, pin_count=5, part=part, blank=True)["status"] == "unchecked", (part, pins)


# ---------------------------------------------------------------- rule 3: pin lists in the text
LTC = """LTC6655/LTC6655LN
PIN FUNCTIONS
SHDN (Pin 1):  Shutdown Input. This active low input
powers down the device to <20µA. If left open, an internal
pull-up resistor puts the part in normal operation.
VIN (Pin 2): Power Supply. Bypass V IN with a 0.1µF, or
larger, capacitor to GND.
GND (Pin 4): Device Ground. This pin is the main ground
and must be connected to a noise-free ground plane.
VOUT_S (Pin 6 – LTC6655): VOUT Sense Pin. Connect
this pin at the load and route with a wide metal trace.
NR (Pin 6 – LTC6655LN): Noise Reduction Pin. To band
limit the noise of the reference, connect a capacitor.
VOUT_F (Pin 7 – LTC6655): V OUT Force Pin. This pin
sources and sinks current to the load.
VOUT_F (Pin 7 – LTC6655LN): VOUT Pin. This pin sources
and sinks current to the load.
GND (Pins 3, 5, 8): Internal Function. Ground these pins."""
LTC_PINS = [("1", "SHDN"), ("2", "VIN"), ("3", "GND"), ("4", "GND"), ("5", "GND"), ("6", "VOUT_S"), ("7", "VOUT_F"),
            ("8", "GND")]
LN_PINS = [(n, "NR" if n == "6" else nm) for n, nm in LTC_PINS]
NUMS = [n for n, _ in LTC_PINS]


def _listed(text, pins, part):
    got = PS._listed_pins(text, [n for n, _ in pins], part)
    return got and PT.check({12: got[0]}, pins, part=part, pin_count=len(pins), blank=True)["status"]


def test_name_pin_n_paragraphs_are_a_pin_table():
    assert PT.check({12: LTC}, LTC_PINS, pin_count=8)["status"] != "agreed"          # not read today
    text, what = PS._listed_pins(LTC, NUMS, "LTC6655BHMS8-2.5#PBF")
    assert text.splitlines()[1:] == ["1 SHDN", "2 VIN", "4 GND", "6 VOUT_S", "7 VOUT_F", "3 GND", "5 GND", "8 GND"], text
    assert "NAME (Pin N)" in what
    assert _listed(LTC, LTC_PINS, "LTC6655BHMS8-2.5#PBF") == "agreed"
    # the entries of this part's device: LTC6655LN has NR on pin 6
    assert _listed(LTC, LN_PINS, "LTC6655LNBHMS8-2.5#PBF") == "agreed"


def test_pin_paragraphs_wrong_symbols_are_not_confirmed():
    # the sibling device's entry (NR on 6) for the LTC6655, and the LTC6655's (VOUT_S) for the LTC6655LN
    assert _listed(LTC, LN_PINS, "LTC6655BHMS8-2.5#PBF") not in (None, "agreed")
    assert _listed(LTC, LTC_PINS, "LTC6655LNBHMS8-2.5#PBF") not in (None, "agreed")
    # two names swapped
    swapped = [("1", "VIN"), ("2", "SHDN")] + LTC_PINS[2:]
    assert _listed(LTC, swapped, "LTC6655BHMS8-2.5#PBF") not in (None, "agreed")
    # a list that covers only some of the pins (its last paragraph on the next page), or more than this part has
    assert PS._listed_pins(LTC.rsplit("\n", 1)[0], NUMS, "LTC6655BHMS8-2.5#PBF") is None
    assert PS._listed_pins(LTC, NUMS[:6], "LTC6655BHMS8-2.5#PBF") is None
    assert PS._listed_pins(LTC + "\nGND (Pin 8): again", NUMS, "LTC6655BHMS8-2.5#PBF") is None      # a number twice
    # entries for devices of which none is this part's, or no part number: which entry is this part's is not known
    assert PS._listed_pins(LTC, NUMS, "LT1234CS8") is None and PS._listed_pins(LTC, NUMS, None) is None
    # an entry the reader cannot read ('(Pin 3/Pin 5)': one number per package) refuses the page
    two = LTC.replace("GND (Pin 4):", "GND (Pin 4/Pin 5):")
    assert PS._listed_pins(two, NUMS, "LTC6655BHMS8-2.5#PBF") is None


def test_pin_paragraphs_one_unread_entry_or_an_unknown_device_refuses_the_page():
    """Each guard on its own, with a list that is complete without the line in question (review 2026-12-09: the
    tests above would pass without these guards, because the list was then short of a pin anyway)."""
    part = "LTC6655BHMS8-2.5#PBF"
    assert PS._listed_pins(LTC, NUMS, part)
    # one '(Pin N' line that is not read as an entry: what it says of the pins is not known
    for line in ("EP (Pin 9, DFN Only): Exposed pad.", "VIN (Pin 2/Pin 4): Supply of the other package.",
                 "the reference input (Pin 3 of the MSOP) is grounded"):
        assert PS._listed_pins(LTC + "\n" + line, NUMS, part) is None, line
    # two entries on one printed line (two lists side by side): the second is not read, so the line is not either
    assert PS._listed_pins(LTC.replace("GND (Pin 4): Device Ground.", "GND (Pin 4): Device Ground. VIN (Pin 4): the other package's."),
                           NUMS, part) is None
    # device qualifiers of which none is this part's, on a list whose unqualified entries are complete by themselves
    plain = LTC.replace(" – LTC6655):", "):")
    assert "VOUT_S (Pin 6):" in plain and "NR (Pin 6 – LTC6655LN):" in plain
    assert PS._listed_pins(plain, NUMS, "LT1234CS8") is None and PS._listed_pins(plain, NUMS, None) is None
    assert PS._listed_pins(plain.replace("NR (Pin 6 – LTC6655LN)", "NR (Pin 6 – LT1234)"), NUMS, "LT9999CS8") is None


@lite
def test_a_pin_list_titled_for_another_device_is_not_confirmed(monkeypatch):
    """The pin-table title over a list ('Pin Descriptions: XYZ1234B') is carried into the table the list is read as,
    so that a list titled for other devices is refused as a table is (_another_devices)."""
    listed = "XYZ1234A, XYZ1234B\nPin Descriptions: XYZ1234B\n" + "\n".join(f"{nm} (Pin {n}): Text." for n, nm in BUCK)
    text, _ = PS._listed_pins(listed, [n for n, _ in BUCK], "XYZ1234ADDCR")
    assert text.splitlines()[:3] == ["Pin Descriptions: XYZ1234B", "PIN NAME", "1 VIN"], text
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "no pin table found in the text layer"})
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {3: listed})
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: {})
    check = lambda part: PS.check_pdf(b"%PDF", BUCK, pin_count=6, part=part, blank=True)["status"]
    assert check("XYZ1234BDDCR") == "agreed" and check("XYZ1234ADDCR") == "unchecked"
    assert check(None) == "agreed"                                   # no part number: as pin_text, no title is compared
    # the numbered list under its heading keeps the title too
    numbered = "Pin Assignment: TLP185\n1: Anode\n2: Cathode\n3: Emitter\n4: Collector"
    assert PS._listed_pins(numbered, "1234")[0].splitlines()[0] == "Pin Assignment: TLP185"
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {1: numbered})
    check = lambda part: PS.check_pdf(b"%PDF", COUPLER, pin_count=4, part=part, blank=True)["status"]
    assert check("TLP185(GB-TPL,SE") == "agreed" and check("TLP291(GB-TP,SE") == "unchecked"


TOSHIBA = """3. Features
(1) Collector-emitter voltage: 80 V (min)
(2) Current transfer ratio: 50% (min)
(3) Isolation voltage: 3750 Vrms (min)
(4) Operating temperature: -55 to 110
4. Packaging and Pin Assignment
1: Anode
2: Cathode
3: Emitter
4: Collector
11-3C1"""
COUPLER = [("1", "Anode"), ("2", "Cathode"), ("3", "Emitter"), ("4", "Collector")]


def test_numbered_names_under_a_pin_heading_are_a_pin_table():
    assert PT.check({1: TOSHIBA}, COUPLER, pin_count=4)["status"] != "agreed"        # not read today
    text, what = PS._listed_pins(TOSHIBA, "1234")
    assert text.splitlines()[1:] == ["1 Anode", "2 Cathode", "3 Emitter", "4 Collector"] and "N: Name" in what
    assert _listed(TOSHIBA, COUPLER, "TLP291(GB-TP,SE") == "agreed"
    for sep in (". ", ") "):
        assert _listed(TOSHIBA.replace(": A", sep + "A").replace(": C", sep + "C").replace(": E", sep + "E"), COUPLER, "TLP291") == "agreed"


def test_numbered_lists_that_are_no_pin_list_are_not_confirmed():
    # anode and cathode swapped, emitter and collector swapped
    for a, b in ((0, 1), (2, 3)):
        pins = list(COUPLER)
        pins[a], pins[b] = (pins[a][0], pins[b][1]), (pins[b][0], pins[a][1])
        assert _listed(TOSHIBA, pins, "TLP291") not in (None, "agreed")
    # a features list, numbered sections: no heading with 'Pin' over it, text after the names
    features = "3. Features\n1: Anode voltage: 5 V\n2: Cathode current: 1 A\n3: Emitter\n4: Collector"
    assert PS._listed_pins(features, "1234") is None
    assert PS._listed_pins(TOSHIBA.replace("4. Packaging and Pin Assignment", "4. Packaging"), "1234") is None
    sections = "Pin compatible with TLP181\n1. Applications\n2. General\n3. Features\n4. Packaging"
    assert _listed(sections, COUPLER, "TLP291") not in ("agreed",)                    # names that are no pin names
    # a list of some of the pins only, a list for another pin count, the same list twice (two parts on the page)
    assert PS._listed_pins(TOSHIBA.replace("\n4: Collector", ""), "1234") is None
    assert PS._listed_pins(TOSHIBA, "123456") is None and PS._listed_pins(TOSHIBA, "123") is None
    assert PS._listed_pins(TOSHIBA + "\n4. Packaging and Pin Assignment\n1: Anode\n2: Cathode\n3: Collector\n4: Emitter", "1234") is None
    # numbers that do not run 1, 2, 3 ... in order
    assert PS._listed_pins(TOSHIBA.replace("3: Emitter\n4: Collector", "4: Collector\n3: Emitter"), "1234") is None


PART_READ = "SHDN 1\nVIN 2\nGND 3\nVOUT_F 7\nVOUT_S 6\nGND 5"     # six of the eight labels paired (LTC6655, page 2)


def test_a_drawing_read_in_part_that_agrees_so_far_says_nothing():
    assert PT.check({}, LTC_PINS, figures=[(2, PART_READ)], pin_count=8)["status"] == "disagreed"     # today: false
    assert PS._part_read(PART_READ, LTC_PINS)
    assert not PS._part_read(PART_READ.replace("VIN 2", "VIN 1").replace("SHDN 1", "SHDN 2"), LTC_PINS)   # says otherwise
    assert not PS._part_read(PART_READ + "\nGND 4\nGND 8", LTC_PINS)                 # read whole: it counts
    assert not PS._part_read("", LTC_PINS)


def test_a_drawing_of_every_lead_is_not_read_in_part_because_of_the_exposed_pad():
    """MP1584EN (review 2026-12-09): the read numbers the exposed pad 9; the drawing pairs all eight leads. That is a
    whole drawing: what the plain check says of it stands (main's verdict), it is not set aside as 'read in part'."""
    leads = [("1", "SW"), ("2", "EN"), ("3", "COMP"), ("4", "FB"), ("5", "GND"), ("6", "FREQ"), ("7", "VIN"), ("8", "BST")]
    whole = "SW 1\nEN 2\nCOMP 3\nFB 4\nBST 8\nVIN 7\nFREQ 6\nGND 5"
    assert not PS._part_read(whole, leads + [("9", "GND")]) and not PS._part_read(whole, leads + [("9", "GND")], 8)
    assert not PS._part_read(whole, leads)
    assert PS._part_read(whole.rsplit("\n", 2)[0], leads + [("9", "GND")])            # six of the eight leads: in part
    assert PS._part_read(whole, leads + [("9", "GND")], 9)       # a nine-lead package: pin 9 is a lead the drawing lacks
    assert PS._part_read(whole, leads + [("9", "NC")])           # a no-connect is no exposed pad
    assert PS._part_read(whole, leads + [("9", "GND"), ("10", "PGND")])


@lite
def test_a_whole_drawings_disagreement_stands_with_an_exposed_pad(monkeypatch):
    leads = [("1", "SW"), ("2", "EN"), ("3", "COMP"), ("4", "FB"), ("5", "GND"), ("6", "FREQ"), ("7", "VIN"), ("8", "BST")]
    whole = "SW 1\nEN 2\nCOMP 3\nFB 4\nBST 8\nVIN 7\nFREQ 6\nGND 5"
    false = {"status": "disagreed", "page": 2, "why": "page 2 prints GND=9 with other numbers"}
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: dict(false))
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {2: "TOP VIEW"})
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [(2, whole)])
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: {})
    assert PS.check_pdf(b"%PDF", leads + [("9", "GND")], blank=True) == false
    assert PS.check_pdf(b"%PDF", leads + [("9", "GND")], pin_count=8, blank=True) == false


@lite
def test_a_part_read_drawing_does_not_hide_the_pin_list(monkeypatch):
    false = {"status": "disagreed", "page": 2, "why": "page 2 prints GND=4, GND=8 with other numbers"}
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: dict(false))
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {12: LTC})
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: {})
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [(2, PART_READ)])
    v = PS.check_pdf(b"%PDF", LTC_PINS, pin_count=8, part="LTC6655BHMS8-2.5#PBF", blank=True)
    assert v["status"] == "agreed" and v["page"] == 12 and "NAME (Pin N)" in v["where"], v
    # the drawing pairs a number with another name than the symbol's: the disagreement stands
    other = PART_READ.replace("VIN 2", "VIN 1").replace("SHDN 1", "SHDN 2")
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [(2, other)])
    assert PS.check_pdf(b"%PDF", LTC_PINS, pin_count=8, part="LTC6655BHMS8-2.5#PBF", blank=True) == false
    # no part-read drawing at all: the plain verdict as it is
    monkeypatch.setattr(PT, "page_figures", lambda data, limit=80: [])
    assert PS.check_pdf(b"%PDF", LTC_PINS, pin_count=8, part="LTC6655BHMS8-2.5#PBF", blank=True) == false


def test_pin_paragraphs_a_bar_the_read_left_out_is_not_confirmed():
    if not _has_pdfium():
        return
    paras = [("SHDN (Pin 1): Shutdown input", 700), ("VIN (Pin 2): Supply", 680), ("GND (Pin 3): Ground", 660),
             ("OUT (Pin 4): Output", 640)]
    items = [(72, 720, 10, "PIN FUNCTIONS")] + [(72, y, 10, t) for t, y in paras]
    pins = [("1", "SHDN"), ("2", "VIN"), ("3", "GND"), ("4", "OUT")]
    low = [("1", "~{SHDN}")] + pins[1:]
    plain, barred = _pdf(items), _pdf(items + [("bar", 72, 104, 708.5)])
    assert PS.check_pdf(plain, pins, pin_count=4, blank=True)["status"] == "agreed"
    assert PS.check_pdf(plain, low, pin_count=4, blank=True)["status"] == "unchecked"
    assert PS.check_pdf(barred, low, pin_count=4, blank=True)["status"] == "agreed"
    assert PS.check_pdf(barred, pins, pin_count=4, blank=True)["status"] == "unchecked"


# ---------------------------------------------------------------- a table titled for another device
TWO_TABLES = """UCC27511, UCC27512
Pin Functions - UCC27511
PIN
NO. NAME I/O DESCRIPTION
1 VDD I Bias supply input.
2 OUTH O Sourcing current output of driver.
3 OUTL O Sinking current output of driver.
4 GND - Ground: All signals referenced to this pin.
5 IN- I Inverting input
6 IN+ I Noninverting input
Pin Functions - UCC27512
PIN
NO. NAME I/O DESCRIPTION
1 IN+ I Noninverting input
2 GND - Ground
3 VDD I Bias supply input.
4 OUT O Sourcing/sinking current output of driver.
5 GND - Ground
6 IN- I Inverting input"""
UCC11 = [("1", "VDD"), ("2", "OUTH"), ("3", "OUTL"), ("4", "GND"), ("5", "IN-"), ("6", "IN+")]
UCC12 = [("1", "IN+"), ("2", "GND"), ("3", "VDD"), ("4", "OUT"), ("5", "GND"), ("6", "IN-")]


@lite
def test_a_further_readers_table_titled_for_another_device_is_not_confirmed(monkeypatch):
    """Two devices' tables on one page, their pin names different: a read that took the other device's table fits it
    name for name. The table's own title says whose it is."""
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "page 6 names 4 of 6 pins"})
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: {6: TWO_TABLES})
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PS, "visual_lines", lambda data, pages: {})
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {})
    assert PT.check({6: TWO_TABLES}, UCC12, part="UCC27511DBVR")["status"] == "agreed"     # what the text check says
    assert PS.check_pdf(b"%PDF", UCC12, pin_count=6, part="UCC27511DBVR", blank=True)["status"] == "unchecked"
    assert PS.check_pdf(b"%PDF", UCC11, pin_count=6, part="UCC27512DRSR", blank=True)["status"] == "unchecked"
    assert PS.check_pdf(b"%PDF", UCC11, pin_count=6, part="UCC27511DBVR", blank=True)["status"] == "agreed"
    assert PS.check_pdf(b"%PDF", UCC12, pin_count=6, part="UCC27512DRSR", blank=True)["status"] == "agreed"
    # a title that names a package, or no device at all, refuses nothing
    assert not PS._another_devices({"above": "Pin Functions: SOT23-5\n1 VDD"}, [("1", "VDD")], "TLV70033DDCR")
    assert not PS._another_devices({"above": "Pin Functions - DBV Package\n1 VDD"}, [("1", "VDD")], "UCC27511DBVR")
    assert not PS._another_devices({"above": "Pin Functions: TL07xx\n1 OUT"}, [("1", "OUT")], "TL072CDR")
    assert PS._another_devices({"above": "Table 4-1. Pin Functions: TL071x\n1 OUT"}, [("1", "OUT")], "TL072CDR")
    # a pin whose row is not found under the heading: any other device's title refuses
    assert PS._another_devices({"above": "Pin Functions - UCC27512\n1 IN+\n2 GND"}, [("1", "IN+"), ("3", "VDD")], "UCC27511DBVR")
    # the nearest title over a row is its table's: the other device's table further down does not refuse this one
    assert not PS._another_devices({"above": "Pin Functions - UCC27511\n1 VDD\nPin Functions - UCC27512\n1 IN+"},
                                   [("1", "VDD")], "UCC27511DBVR")


# ---------------------------------------------------------------- crystals and resonators: the pads' roles in the text
XTAL13 = [("1", "XTAL1"), ("2", "GND"), ("3", "XTAL2"), ("4", "GND")]
XTAL12 = [("1", "XTAL1"), ("2", "XTAL2"), ("3", "GND"), ("4", "GND")]
COVER = "Internal connection\n(TOP VIEW)\n#4 #3\n#1 #2\n#2 and #4 \n are connected to the cover. \n(Please connect to ground)"


# the sheet's own drawings: a top view numbered #4 #3 over #1 #2 (as the land is) and the bottom view, its mirror image
TOP_VIEW = [(80, 218, "#4", 6.0), (169, 221, "#3", 6.0), (81, 175, "#1", 6.0), (168, 173, "#2", 6.0)]
BOTTOM_VIEW = [(81, 111, "#1", 6.0), (166, 113, "#2", 6.0), (81, 53, "#4", 6.0), (164, 56, "#3", 6.0)]


def _crystal_on(monkeypatch, texts, runs=None):
    runs = TOP_VIEW + BOTTOM_VIEW if runs is None else runs
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "page 1 names 0 of 4 pins"})
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: dict(texts))
    monkeypatch.setattr(PT, "glyph_runs", lambda data, *a: [(page, list(runs)) for page in texts] if runs else [])
    monkeypatch.setattr(PS, "visual_texts", lambda data, limit=PS.PAGES: {})
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PS, "visual_lines", lambda data, pages: {})
    return lambda pins, description="CRYSTAL 16.0000MHZ 9PF SMD": PS.check_pdf(
        b"%PDF", pins, pin_count=len(pins), blank=True, description=description)


@lite
def test_a_crystals_note_on_its_cover_pads_confirms_the_read(monkeypatch):
    """'#2 and #4 are connected to the cover' (the note broken over two stored lines): 2 and 4 are ground, and the
    two pads left are the crystal's. The read must say exactly that."""
    check = _crystal_on(monkeypatch, {1: COVER})
    v = check(XTAL13)
    assert (v["status"], v["pins"], v["page"], v["where"]) == ("agreed", 4, 1, "note on the crystal's pads")
    assert check([("1", "#1"), ("2", "GND"), ("3", "#3"), ("4", "GND")])["status"] == "agreed"      # numbered = crystal
    # a read that puts the crystal on 1 and 2, on a sheet that says 1 and 3
    assert check(XTAL12)["status"] == "unchecked"
    # the cover pads read as not connected: another statement than the sheet's
    assert check([("1", "XTAL1"), ("2", "NC"), ("3", "XTAL2"), ("4", "NC")])["status"] == "unchecked"
    # a read that says nothing about which pads are the crystal's (all four numbered)
    assert check([("1", "1"), ("2", "2"), ("3", "3"), ("4", "4")])["status"] == "unchecked"
    # not a crystal by the part search's description, or no description: this reader is not asked
    assert check(XTAL13, "XTAL OSC XO 25.0000MHZ CMOS SMD")["status"] == "unchecked"
    assert check(XTAL13, None)["status"] == "unchecked"
    assert check(XTAL13, "IC REG LINEAR 3.3V")["status"] == "unchecked"


@lite
def test_a_four_pad_crystals_note_counts_only_on_a_sheet_numbered_as_the_land(monkeypatch):
    """'#2 and #4 are connected to the cover' is said in the SHEET's pad numbers. The land's are #4 #3 over #1 #2 seen
    from the top (KiCad's four-pad crystal lands): a sheet that shows another numbering, or none as text, confirms
    nothing."""
    turn = lambda order: [(x, y, f"#{k}", 6.0) for (x, y, _, _), k in zip(TOP_VIEW, order)]   # (UL, UR, LL, LR)
    assert _crystal_on(monkeypatch, {1: COVER}, TOP_VIEW)(XTAL13)["status"] == "agreed"
    assert _crystal_on(monkeypatch, {1: COVER}, TOP_VIEW + BOTTOM_VIEW)(XTAL13)["status"] == "agreed"
    for name, runs in (("no pad numbers in the text", []),
                       ("only a mirror image (a bottom view)", BOTTOM_VIEW),
                       ("row by row: #3 #4 over #1 #2", turn((3, 4, 1, 2))),
                       ("from the top left, anticlockwise", turn((1, 4, 2, 3))),
                       ("clockwise from the bottom left", turn((2, 3, 1, 4))),
                       ("a top view and another numbering beside it", TOP_VIEW + [(x + 300, y, t, s) for x, y, t, s in turn((3, 4, 1, 2))]),
                       ("three numbers only", TOP_VIEW[:3])):
        assert _crystal_on(monkeypatch, {1: COVER}, runs)(XTAL13)["status"] == "unchecked", name
    assert PS._numbered_as_the_land(TOP_VIEW) and not PS._numbered_as_the_land(BOTTOM_VIEW)
    # three pads in a row (a resonator: 1 and 3 its ends) need no such drawing: see the terminal list's test


@lite
def test_a_crystals_floating_pads_and_named_crystal_pads(monkeypatch):
    check = _crystal_on(monkeypatch, {2: "Electrode Arrangement\nPin 2 and 3 are not connected \nto the GND (Floating)"})
    assert PS.crystal_pads(b"%PDF", 4)[0] == {1: "x", 2: "nc", 3: "nc", 4: "x"}                    # what the text says
    # ... but a crystal on pads 1 and 4 is not the standard pattern (1 and 3) the generic lands are numbered for:
    # which pads those are on the board depends on the land's numbering, which nothing here compares
    assert check([("1", "1"), ("2", "NC"), ("3", "NC"), ("4", "4")])["status"] == "unchecked"
    assert check(XTAL13)["status"] == "unchecked"
    assert check([("1", "1"), ("2", "GND"), ("3", "GND"), ("4", "4")])["status"] == "unchecked"      # floating is not ground
    check = _crystal_on(monkeypatch, {1: "*#1, #3 : X'tal\n #2 and #4 are connected with a cover.\n (Please connect with a GND.)"})
    assert check([("1", "X'tal"), ("2", "GND"), ("3", "X'tal"), ("4", "GND")])["status"] == "agreed"
    assert check(XTAL12)["status"] == "unchecked"


@lite
def test_what_a_crystals_text_does_not_settle_confirms_nothing(monkeypatch):
    for text in (
            "#1, #3 : X'tal",                                             # the other two pads: nobody said (a thermistor's?)
            "Note: the chamfer could be located on pin #1, 3, or 4.",     # no role at all
            "Pin 1 is always located at the bottom left corner. 2 and 4 are connected to the cover.",   # bare digits
            "#2 and #4 are connected to the cover. #3 and #4 are connected to the cover.",   # two models: one pad left
            "#2 and #4 are connected to the cover. #1 : X'tal #2 : X'tal",                   # one pad, two roles
            "#2 and #5 are connected to the cover.",                      # a pad this part does not have
            "#2 and #4 are connected to the cover. #1 : Vcc",             # an oscillator's sheet
            "#2 and #4 are connected to the cover. Pin 3 is the thermistor terminal.",
            "#2 and #4 are connected to the cover. #1 : X'tal",           # one pad named the crystal's, pad 3: nobody
            #                                                               said (the thermistor's, of a sister model?)
            "#1 is connected to the cover."):                             # three pads left
        check = _crystal_on(monkeypatch, {1: text})
        assert check(XTAL13)["status"] == "unchecked", text
        assert check(XTAL12)["status"] == "unchecked", text
    for text, n in (("#2 and #4 are connected to the cover. #1 : X'tal", 4), ("#2 is connected to the cover. #1 : X'tal", 3),
                    ("#2 and #4 are connected to the cover. #2 and #4 are not connected.", 4),      # two roles, whichever
                    ("#2, #4 and #5 are connected to the cover.", 4)):                               # a pad it has not
        monkeypatch.setattr(PT, "page_texts", lambda data, limit=80, _t=text: {1: _t})
        assert PS.crystal_pads(b"%PDF", n) is None, text
    monkeypatch.setattr(PT, "page_texts", lambda data, limit=80: {1: "#2 and #4 are connected to the cover."})
    assert PS.crystal_pads(b"%PDF", 4)[0] == {1: "x", 2: "gnd", 3: "x", 4: "gnd"}
    # an oscillator's read on a crystal's description: a pin that is neither crystal nor ground is not compared
    check = _crystal_on(monkeypatch, {1: COVER})
    assert check([("1", "OE"), ("2", "GND"), ("3", "OUT"), ("4", "VCC")])["status"] == "unchecked"
    assert check([("1", "XTAL1"), ("2", "GND"), ("3", "XTAL2"), ("4", "VCC")])["status"] == "unchecked"
    assert check([("1", "XTAL1"), ("2", "~{GND}"), ("3", "XTAL2"), ("4", "GND")])["status"] == "unchecked"   # a barred name


@lite
def test_a_crystals_text_and_another_reader_that_say_different_things_confirm_nothing(monkeypatch):
    """The note says pads 2 and 4 are the cover's; a numbered list under a pin heading says the crystal is on pads 1
    and 2 (another model's). Whichever the read took, one reader agrees and the other says otherwise."""
    listed = "Pin Assignment\n1: XTAL1\n2: XTAL2\n3: GND\n4: GND"
    check = _crystal_on(monkeypatch, {1: COVER, 2: listed})
    monkeypatch.setattr(PS, "bar_words", NO_BARS)
    monkeypatch.setattr(PT, "bar_rows", lambda data, pages: {})
    assert PS._crystal(b"%PDF", XTAL13, "CRYSTAL 16.0000MHZ 9PF SMD")["status"] == "agreed"
    assert PS._crystal(b"%PDF", XTAL12, "CRYSTAL 16.0000MHZ 9PF SMD")["status"] == "disagreed"
    assert PS._pin_lists(b"%PDF", XTAL12, dict(pin_count=4, part=None, package=(), blank=True))["status"] == "agreed"
    for pins in (XTAL12, XTAL13):
        v = check(pins)
        assert v["status"] == "unchecked" and v["doubt"] is True, (pins, v)
    # without the list the note alone confirms its own read; the other read it does not confirm: the reader says
    # otherwise, and with no agreement beside it that is the plain verdict (unchecked, no doubt main does not have)
    check = _crystal_on(monkeypatch, {1: COVER})
    assert check(XTAL13)["status"] == "agreed"
    assert PS._crystal(b"%PDF", XTAL12, "CRYSTAL 16.0000MHZ 9PF SMD")["status"] == "disagreed"
    v = check(XTAL12)
    assert v["status"] == "unchecked" and not v.get("doubt"), v


@lite
def test_a_description_from_a_search_with_several_makers_does_not_make_a_crystal(monkeypatch):
    """The crystal reader is asked only for a part the part search's description calls a crystal. When the search
    listed the part number under several makers that description may be another maker's part (as its case text may:
    librarian.search_case), so the reader is not asked."""
    from ecadlib import librarian as L
    import inspect
    _crystal_on(monkeypatch, {1: COVER})
    res = {"needs_review": [], "spec": {"pin_count": 4}, "symbol": {"pins": [{"num": n, "name": nm} for n, nm in XTAL13]}}
    job = {"data": b"%PDF", "part": "X1", "search_description": "CRYSTAL 16.0000MHZ 9PF SMD"}
    assert "4 pins agree with the note on the crystal's pads" in L.read_confirmed(res, job, ["symbol"])
    assert L.read_confirmed(res, dict(job, search_several=True), ["symbol"]) is None
    assert L.read_confirmed(res, dict(job, search_description=""), ["symbol"]) is None
    # every place that gives a read's job the part search's description says whether several makers were listed
    src = inspect.getsource(L)
    assert src.count('job["search_description"] = ') == src.count('job["search_several"] = ') >= 3


RESONATOR = "端子番号\nTerminal \nNumber\n: （１）入力   Input  \n（２）アース  GND \n（３）出力   Output \n(1) (3)\n(2)"
RES = [("1", "Input"), ("2", "GND"), ("3", "Output")]


@lite
def test_a_resonators_terminal_list_confirms_the_read(monkeypatch):
    """Murata: '（１）入力 Input （２）アース GND （３）出力 Output' in full-width forms with the Japanese word between."""
    check = _crystal_on(monkeypatch, {3: RESONATOR})
    v = check(RES, "CERAMIC RES 8.0000MHZ 33PF SMD")
    assert (v["status"], v["pins"], v["page"], v["where"]) == ("agreed", 3, 3, "terminal list")
    assert check([("1", "Input"), ("2", "Output"), ("3", "GND")], "CERAMIC RES 8.0000MHZ 33PF SMD")["status"] == "unchecked"
    assert check([("1", "GND"), ("2", "Input"), ("3", "Output")], "CERAMIC RES 8.0000MHZ 33PF SMD")["status"] == "unchecked"
    for text in ("Terminal (1) Model (2) Frequency (3) Tolerance",       # an ordering code's legend
                 "(1) Input (2) GND (3) Output",                           # no page that speaks of terminals
                 "Terminal (1) Input (2) GND",                             # not all three
                 "Terminal (1) Input (2) GND (3) Vcc",                     # a supply: no resonator's terminal
                 "Terminal (1) Re-flow (2) Soldering (3) Output"):
        assert _crystal_on(monkeypatch, {3: text})(RES, "CERAMIC RES 8.0000MHZ 33PF SMD")["status"] == "unchecked", text


def _labels(*runs):
    return [(x, y, t, 6.0) for x, y, t in runs]


CONNECTION = _labels((203, 106, "#4"), (252, 106, "#3"), (194, 101, "GND"), (252, 101, "HOT"), (194, 78, "HOT"),
                     (252, 78, "GND"), (203, 72, "#1"), (252, 72, "#2"),
                     (60, 300, "#1"), (120, 300, "#2"), (60, 340, "#4"), (120, 340, "#3"))    # (the outline drawing's)
HOT13 = [("1", "HOT"), ("2", "GND"), ("3", "HOT"), ("4", "GND")]


@lite
def test_a_connection_drawings_labels_confirm_the_read(monkeypatch):
    """Kyocera 'CONNECTION (TOP VIEW)': GND and HOT printed beside #4 #3 #1 #2 of the drawing."""
    check = _crystal_on(monkeypatch, {1: "CONNECTION\n(TOP VIEW)"}, CONNECTION)
    v = check(HOT13)
    assert (v["status"], v["pins"], v["where"]) == ("agreed", 4, "labels of the connection drawing")
    assert check([("1", "GND"), ("2", "HOT"), ("3", "GND"), ("4", "HOT")])["status"] == "unchecked"   # read a quarter turn off
    assert check([("1", "HOT"), ("2", "HOT"), ("3", "GND"), ("4", "GND")])["status"] == "unchecked"
    # a label midway between two numbers is nobody's; a drawing with a label missing is no whole set
    midway = [r for r in CONNECTION if r[:3] != (194, 101, "GND")] + _labels((228, 104, "GND"))
    assert _crystal_on(monkeypatch, {1: ""}, midway)(HOT13)["status"] == "unchecked"
    assert _crystal_on(monkeypatch, {1: ""}, CONNECTION[:5] + CONNECTION[6:])(HOT13)["status"] == "unchecked"
    # labels far apart are not one drawing's
    apart = [(x + (400 if y < 90 else 0), y, t, s) for x, y, t, s in CONNECTION[:8]]
    assert _crystal_on(monkeypatch, {1: ""}, apart)(HOT13)["status"] == "unchecked"
    # a drawing numbered another way round than the land (a bottom view: #1 #2 over #4 #3) says nothing usable
    flipped = [(x, 178 - y, t, s) for x, y, t, s in CONNECTION[:8]]
    assert _crystal_on(monkeypatch, {1: ""}, flipped)(HOT13)["status"] == "unchecked"
    mirrored = [(455 - x, y, t, s) for x, y, t, s in CONNECTION[:8]]
    assert _crystal_on(monkeypatch, {1: ""}, mirrored)(HOT13)["status"] == "unchecked"
    # the drawing's labels and a note that say different things: nothing is confirmed
    assert _crystal_on(monkeypatch, {1: "#3 and #4 are connected to the cover."}, CONNECTION)(HOT13)["status"] == "unchecked"


def test_a_ceramic_resonator_is_a_crystal_by_its_description_and_an_oscillator_is_not():
    from ecadlib import pin_drawing as PD
    assert PD.kind_of("CERAMIC RES 8.0000MHZ 33PF SMD") == "crystal"
    assert PD.kind_of("CRYSTAL 16.0000MHZ 9PF SMD") == "crystal"
    assert PD.kind_of("XTAL OSC XO 25.0000MHZ CMOS SMD") == "other"
    assert PD.kind_of("MEMS OSC XO 32.7680KHZ LVCMOS") == "other"
    for said in ("CRYSTAL OSCILLATORS 25MHZ", "Crystal Oscillator 25 MHz", "XTAL OSC 25.0000MHZ CMOS SMD",
                 "XTAL OSC VCTCXO 26.0000MHZ", "Oscillators, crystal controlled"):
        assert PD.kind_of(said) == "other", said
    assert PD.kind_of("CRYSTAL 32.7680KHZ 12.5PF SMD") == "crystal" and PD.kind_of("CER RESONATOR 16MHZ") == "crystal"
    assert PD.kind_of("RES 10K OHM 1% 1/10W 0603") == "other"
    assert PD.kind_of("CERAMIC RESISTOR ARRAY") != "crystal"



# ---------------------------------------------------------------- a single diode's order: the outline's caption
# onsemi BAS16LT1G page 1: the symbol's words beside their numbers, the package outline with its pins 1 2 3, and the
# caption under the outline, 13.6 pt from the outline's pin 2
SOT_DIODE = [(413, 589, "3", 8.0), (396, 579, "CATHODE", 8.0), (495, 589, "1", 8.0), (480, 579, "ANODE", 8.0),
             (434, 673, "1", 7.0), (453.1, 662.5, "2", 7.0), (474, 696, "3", 7.0)]
CAPTION = [(442.3, 648.9, "SOT-23", 7.0), (438, 641, "CASE 318", 7.0), (440, 633, "STYLE 8", 7.0)]


def test_the_caption_under_a_package_outline_is_not_its_third_leads_label():
    assert PT.diode_orders({1: "BAS16L"}, [(1, SOT_DIODE)]) == ["ANK"]
    assert PT.diode_orders({1: "BAS16L"}, [(1, SOT_DIODE + CAPTION)]) == ["ANK"]
    for caption in ("SOT-23 (TO-236)", "SOT−23", "CASE 318−08", "CASE 318 STYLE 8", "SC-70", "SOT-23 CASE 318, STYLE 8"):
        assert PT._outline_caption(caption), caption
        assert PT.diode_orders({1: "BAS16L"}, [(1, SOT_DIODE + [(442.3, 648.9, caption, 7.0)])]) == ["ANK"], caption
    # a real label on the third lead still says this is not one plain diode
    for label in ("COMMON", "K1, A2", "COMMON CATHODE", "SOT-23 COMMON", "GATE", "CASE", "STYLE", "TAB", "K", "A2"):
        assert not PT._outline_caption(label), label
        assert PT.diode_orders({1: "BAS16L"}, [(1, SOT_DIODE + [(442.3, 648.9, label, 7.0)])]) == [], label
    # and a no-connect label is still one
    assert PT.diode_orders({1: "BAS16L"}, [(1, SOT_DIODE + [(442.3, 648.9, "NC", 7.0)])]) == ["ANK"]
    # the caption changes nothing else: a second anode drawn, or the words swapped against the style table
    assert PT.diode_orders({1: "x"}, [(1, SOT_DIODE + CAPTION + [(574, 579, "ANODE", 8.0), (586, 589, "2", 8.0)])]) == []


# =====================================================================================================================
# Second review, 2026-12-09: guards only. Every test below shows a wrong read that was confirmed and is now held; the
# right read beside it shows what still is confirmed.
def _wide(text, size=10.0):
    """How wide Helvetica sets `text` (pt), to place a bar over some of its letters."""
    afm = {"A": 667, "L": 556, "E": 667, "R": 722, "T": 611, "C": 722, "H": 722, "/": 278, " ": 278, "#": 556, "6": 556,
           "¯": 333}
    return sum(afm[c] for c in text) * size / 1000.0


def _bar_over(printed, start, length, x=330, y=608.5):
    """A bar over printed[start:start + length] of a name printed at x (on the row of pin 6 of _by_column)."""
    return ("bar", round(x + _wide(printed[:start]), 2), round(x + _wide(printed[:start + length]), 2), y)


def _named6(printed, extra=(), latin1=False):
    """_by_column's page with pin 6's name printed as `printed` (the name column stands at x = 330, the descriptions
    far enough right for a name printed with a mark on every letter)."""
    rows = [(n, printed if n == "6" else nm, d) for n, nm, d in ROWS]
    return _pdf(_by_column(rows, x=(100, 330, 490), extra=extra), latin1=latin1)


def _gate(data, pins, drawn=None, **job):
    """The release gate itself: librarian.read_confirmed on a symbol-only read (None: held)."""
    from ecadlib import librarian as L
    res = {"needs_review": [], "spec": {"pin_count": len(pins)}, "symbol": {"pins": [{"num": n, "name": nm} for n, nm in pins]}}
    return L.read_confirmed(res, dict({"data": data, "part": "XYZ2101-ACZL"}, **job), ["symbol"], drawn=drawn)


DRAWN = lambda: {"status": "agreed", "why": "8 pins agree with the pinout drawing", "pages": [1]}      # noqa: E731


# ---------------------------------------------------------------- the plain check's own agreement passes the guards too
def _by_row(rows=ROWS, extra=(), head=("PIN NAME FUNCTION",)):
    """A pin table the stream writes row by row, one text item a row: pypdf's text has the table, so pin_text's own
    check (the one main runs) reads it and agrees."""
    items = [(72, 740 - 14 * k, 10, line) for k, line in enumerate(head)]
    return items + [(72, 700 - 20 * k, 10, " ".join(r)) for k, r in enumerate(rows)] + list(extra)


def test_the_plain_checks_agreement_is_compared_function_by_function_too():
    """The old hole on main: pin_text compares a bar with the whole name, so 'ALERT/TACH' with the bar over ALERT
    shows it 'no bar', and its agreement with a read that lost the bar was returned unchanged. Now its agreement
    passes the same guard a further reader's does."""
    if not _has_pdfium():
        return
    bar = ("bar", round(72 + _wide("6 "), 2), round(72 + _wide("6 ALERT"), 2), 608.5)
    page = _pdf(_by_row(MULTI, extra=[bar]))
    lost, right = _pin6("ALERT/TACH"), _pin6("~{ALERT}/TACH")
    main = PT.check_pdf(page, lost, pin_count=8, blank=True)
    assert main["status"] == "agreed" and main["where"] == "pin table", main            # what main's check says
    v = PS.check_pdf(page, lost, pin_count=8, blank=True)
    assert v["status"] == "unchecked" and v["doubt"] is True and "ALERT/TACH" in v["why"] and "refused" not in v, v
    assert PS.check_pdf(page, right, pin_count=8, blank=True) == PT.check_pdf(page, right, pin_count=8, blank=True)
    assert _status(page, right) == "agreed"
    assert _status(page, _pin6("ALERT/~{TACH}")) == "unchecked" and _status(page, _pin6("~{ALERT/TACH}")) == "unchecked"
    # no bar on the page: the plain read is confirmed as before, a read that marks one function is not
    plain = _pdf(_by_row(MULTI))
    assert _status(plain, lost) == "agreed" and _status(plain, right) == "unchecked"
    # a table of one-function names is what it was
    assert PS.check_pdf(_pdf(_by_row()), PINS, pin_count=8, blank=True)["status"] == "agreed"
    # the release gate: held without the bar (a doubt: no drawing is asked either), released with it
    assert _gate(page, lost) is None and _gate(page, lost, drawn=DRAWN) is None
    why = _gate(page, right)
    assert why and "8 pins agree with the pin table on PDF page 1 (text layer)" in why, why


def test_the_plain_checks_agreement_with_a_table_titled_for_another_device_is_refused():
    """The UCC27511 / UCC27512 sheet: both devices' tables on one page, in pypdf's own text. A UCC27511 read that
    copied the UCC27512 table agreed with pin_text's check (main releases it); the table's title says whose it is."""
    if not _has_pdfium():
        return
    data = _pdf([(72, 740 - 14 * k, 10, line) for k, line in enumerate(TWO_TABLES.splitlines())])
    kw = dict(pin_count=6, blank=True)
    assert PT.check_pdf(data, UCC12, part="UCC27511DBVR", **kw)["status"] == "agreed"      # what main's check says
    v = PS.check_pdf(data, UCC12, part="UCC27511DBVR", **kw)
    assert v["status"] == "unchecked" and not v.get("doubt") and "other devices than UCC27511DBVR" in v["why"], v
    assert PS.check_pdf(data, UCC11, part="UCC27512DRSR", **kw)["status"] == "unchecked"
    assert PS.check_pdf(data, UCC11, part="UCC27511DBVR", **kw)["status"] == "agreed"
    assert PS.check_pdf(data, UCC12, part="UCC27512DRSR", **kw)["status"] == "agreed"
    v = PS.check_pdf(data, UCC12, **kw)                       # no part number: which table is the part's cannot be told
    assert v["status"] == "unchecked" and v.get("doubt"), v
    assert _gate(data, UCC12, part="UCC27511DBVR", search_package="SOT-23-6") is None
    assert _gate(data, UCC11, part="UCC27511DBVR", search_package="SOT-23-6")


@lite
def test_the_plain_agreement_when_its_guards_cannot_look(monkeypatch):
    """pin_text compared each whole name's bar with what it could read; where the page's bars cannot be read here
    (stand-in bytes, a reader that breaks) its agreement on one-function names stands as main gives it. A name of
    two functions is then not confirmed: its marks are not known function by function. A guard that breaks confirms
    nothing."""
    agreed = {"status": "agreed", "page": 4, "column": 0, "pins": 3, "where": "pin table", "above": "PIN NAME\n1 VDD\n2 DP\n3 DN"}
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: dict(agreed))
    pins, multi = [("1", "VDD"), ("2", "DP"), ("3", "DN")], [("1", "VDD"), ("2", "DP/SDA"), ("3", "DN")]
    for words in (PS.bar_words, lambda data, pages: {}, lambda data, pages: 1 / 0):
        monkeypatch.setattr(PS, "bar_words", words)
        assert PS.check_pdf(b"%PDF", pins) == agreed
        v = PS.check_pdf(b"%PDF", multi)
        assert v["status"] == "unchecked" and not v.get("doubt") and "DP/SDA" in v["why"], v
    row = lambda over: {4: [[(0, "2", False, (False,)), (20, "DP/SDA", False, tuple(c == "^" for c in over))]]}
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: row("______"))
    assert PS.check_pdf(b"%PDF", multi) == agreed                      # the row is found and prints no mark
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: row("^^____"))
    v = PS.check_pdf(b"%PDF", multi)
    assert v["status"] == "unchecked" and v["doubt"] is True, v        # a bar over DP the read does not have
    v = PS.check_pdf(b"%PDF", pins)                                    # ... nor does the read that names pin 2 DP alone
    assert v["status"] == "unchecked" and v["doubt"] is True and "DP/SDA" in v["why"], v
    assert PS.check_pdf(b"%PDF", [("1", "VDD"), ("2", "AN"), ("3", "DN")]) == agreed       # no name of this read is under it
    monkeypatch.setattr(PS, "bar_words", lambda data, pages: {})
    for name in ("_another_devices", "_bars_agree", "_held"):          # a guard that breaks: never an agreement
        real = getattr(PS, name)
        monkeypatch.setattr(PS, name, lambda *a, **k: 1 / 0)
        v = PS.check_pdf(b"%PDF", pins, part="X1")
        assert v["status"] == "unchecked" and not v.get("doubt"), (name, v)
        monkeypatch.setattr(PS, name, real)
    monkeypatch.setattr(PS, "_part_bars", lambda *a: 1 / 0)
    assert PS.check_pdf(b"%PDF", pins)["status"] == "unchecked"


# ---------------------------------------------------------------- HIGH 2: marks function by function, however printed
def _row6(*words):
    """bar_words' lines of a page whose row of pin 6 prints `words`, each (word, marks): '^' under a character a bar
    is over; a word marked all over is 'barred' as a whole, as bar_words reports a word a drawn line covers."""
    row = [(0, "6", False, (False,))]
    for k, (word, marks) in enumerate(words):
        over = tuple(c == "^" for c in marks)
        row.append((20 + 40 * k, word, all(over), over))
    return [[(0, "5", False, (False,)), (20, "GND", False, (False,) * 3)], row]


def test_part_bars_a_name_printed_as_several_words_or_with_a_text_mark():
    """Second review, HIGH 2: only one '/'-joined word with a drawn partial bar was compared. A name printed as
    separate words ('ALERT / TACH', the bar over ALERT), a mark the text prints on one function ('ALERT#/TACH',
    'ALERT/TACH#', '/ALERT/TACH') or overline characters on some letters showed 'no mark', and the read that lost the
    mark agreed. A mark the page prints and the symbol lacks is a doubt; one that cannot be told confirms nothing."""
    bars = lambda name6, *words: PS._part_bars(_pin6(name6), _row6(*words))
    apart = (("ALERT", "^^^^^"), ("/", "_"), ("TACH", "____"))
    got = bars("ALERT/TACH", *apart)
    assert got and got[0] is True and "active-low mark on ALERT" in got[1], got
    assert bars("ALERT/TACH", ("ALERT", "^^^^^"), ("/TACH", "_____"))[0] is True
    assert bars("ALERT/TACH", ("ALERT", "_____"), ("/", "_"), ("TACH", "^^^^"))[0] is True
    assert bars("ALERT/TACH", ("ALERT", "_____"), ("/", "_"), ("TACH", "____")) is None       # no mark printed: agreed
    for name6 in ("~{ALERT}/TACH", "ALERT/~{TACH}", "~{ALERT/TACH}"):       # a name in several words confirms no mark
        got = bars(name6, *apart)                                           # of one function, nor one over them all
        assert got, name6
    # a mark the text prints on one function
    for printed in ("ALERT#/TACH", "/ALERT/TACH", "ALERT/TACH#"):
        got = bars("ALERT/TACH", (printed, "_" * len(printed)))
        assert got and got[0] is True and printed in got[1], (printed, got)
    assert bars("~{ALERT}/TACH", ("ALERT#/TACH", "_" * 11)) is None and bars("ALERT/~{TACH}", ("ALERT/TACH#", "_" * 11)) is None
    assert bars("ALERT/~{TACH}", ("ALERT#/TACH", "_" * 11))[0] is True
    # a '/' behind the last function ('ALERT/TACH/'): what it marks cannot be told; never an agreement, no doubt
    got = bars("ALERT/TACH", ("ALERT/TACH/", "_" * 11))
    assert got and got[0] is False, got
    # the name is not printed by its number: its marks cannot be compared function by function
    got = PS._part_bars(_pin6("ALERT/TACH"), [[(0, "6", False, (False,)), (20, "ALERT", False, (False,) * 5)]])
    assert got and got[0] is False and "ALERT/TACH" in got[1], got
    assert PS._part_bars(_pin6("ALERT/TACH"), []) and PS._part_bars(PINS, []) is None      # one-function names: nothing
    # overline characters on the letters of one function: bar_words calls the word barred and says which letters
    marked = [(0, "6", False, (False,)), (20, "ALERT/TACH", True, tuple(c == "^" for c in "^^^^^_____"))]
    assert PS._part_bars(_pin6("ALERT/TACH"), [marked])[0] is True
    assert PS._part_bars(_pin6("~{ALERT/TACH}"), [marked])[0] is True
    assert PS._part_bars(_pin6("~{ALERT}/TACH"), [marked]) is None
    # _run_parts: the words' letters put together and split at '/' again
    assert PS._run_parts(_row6(*apart)[1][1:]) == ("ALERT/TACH", [("ALERT", True), ("TACH", False)])
    assert PS._run_parts([(0, "nALERT/TACH", False, (False,) * 11)])[1] == [("NALERT", True), ("TACH", False)]
    assert PS._run_parts([(0, "ALERT/TACH", False, tuple(c == "^" for c in "^^^_______"))])[1] == [("ALERT", None), ("TACH", False)]


def test_a_mark_on_one_function_is_seen_however_the_page_prints_the_name():
    """HIGH 2 on PDFs and at the release gate: the read that lost the mark is held (a doubt: no drawing is asked
    either); the same page without the mark still confirms it."""
    if not _has_pdfium():
        return
    lost = _pin6("ALERT/TACH")
    for printed, bar in (("ALERT / TACH", (0, 5)), ("ALERT /TACH", (0, 5)), ("ALERT#/TACH", None), ("/ALERT/TACH", None),
                         ("ALERT/TACH#", None)):
        page = _named6(printed, extra=[_bar_over(printed, *bar)] if bar else ())
        v = PS.check_pdf(page, lost, pin_count=8, blank=True)
        assert v["status"] == "unchecked" and v["doubt"] is True and "active-low mark" in v["why"], (printed, v)
        assert _gate(page, lost) is None and _gate(page, lost, drawn=DRAWN) is None, printed
    for printed in ("ALERT / TACH", "ALERT /TACH"):                    # no bar drawn: the plain read is confirmed
        assert _status(_named6(printed), lost) == "agreed", printed
        assert _status(_named6(printed), _pin6("~{ALERT}/TACH")) == "unchecked", printed
    # the read that has the mark the text prints is confirmed, one with the mark on the other function is not
    assert _status(_named6("ALERT#/TACH"), _pin6("~{ALERT}/TACH")) == "agreed"
    assert _status(_named6("ALERT/TACH#"), _pin6("ALERT/~{TACH}")) == "agreed"
    assert _status(_named6("ALERT/TACH#"), _pin6("~{ALERT}/TACH")) == "unchecked"
    why = _gate(_named6("ALERT/TACH#"), _pin6("ALERT/~{TACH}"))
    assert why and "8 pins agree with the pin table on PDF page 1" in why, why


def test_overline_characters_on_one_function_are_marks_of_that_function():
    """HIGH 2, the bar given as overline characters letter by letter (a macron round each letter of ALERT, then
    '/TACH'): the word was called barred as a whole, so the read that marks BOTH functions agreed; with the letters
    set apart the row reader lost the marks and the read with NO mark agreed."""
    if not _has_pdfium():
        return
    glued, apart = "¯A¯¯L¯¯E¯¯R¯¯T¯/TACH", "¯A¯ ¯L¯ ¯E¯ ¯R¯ ¯T¯/TACH"
    page = _named6(glued, latin1=True)
    word = [w for ln in PS.bar_words(page, [1])[1] for w in ln if "TACH" in w[1]]
    assert [(w[1], w[2], "".join("^" if o and c.isalnum() else "_" for o, c in zip(w[3], w[1]))) for w in word] \
        == [("ALERT/TACH", True, "^^^^^_____")], word
    for data in (page, _named6(apart, latin1=True)):
        for name6 in ("ALERT/TACH", "~{ALERT/TACH}", "ALERT/~{TACH}"):
            pins = _pin6(name6)
            assert _status(data, pins) == "unchecked", name6
            assert _gate(data, pins) is None, name6
    v = PS.check_pdf(page, _pin6("~{ALERT/TACH}"), pin_count=8, blank=True)
    assert v["doubt"] is True and "ALERT/TACH" in v["why"], v
    v = PS.check_pdf(_named6(apart, latin1=True), _pin6("ALERT/TACH"), pin_count=8, blank=True)
    assert v["doubt"] is True, v
    # _char_marks: which letters the text marks, in the order the text gives them
    chars = lambda text: [(float(k), float(k + 1), 0.0, 10.0, c, k) for k, c in enumerate(text)]
    assert PS._char_marks(chars("A¯L¯/B")) == (True, True, True, False)                 # ('/' right after a mark)
    assert PS._char_marks(chars("¯A¯¯L¯/B")) == (True, True, True, False)
    assert PS._char_marks(chars("AL/B")) == (False,) * 4 and PS._char_marks(chars("A̅L/B")) == (True, False, False, False)

# The printed-lines reader confirms nothing by itself since 2026-12-22 (pin_sources.LINES_CONFIRM). This file tests the
# reader and its guards, so every test here runs with it switched on.
def _lines_on(test):
    @functools.wraps(test)
    def run():
        was, PS.LINES_CONFIRM = PS.LINES_CONFIRM, True
        try:
            test()
        finally:
            PS.LINES_CONFIRM = was
    return run


for _name, _test in list(globals().items()):
    if _name.startswith("test_") and callable(_test) and _test.__module__ == __name__:
        globals()[_name] = _lines_on(_test)
