"""Review 2026-12-09 of KiCad's own land for a through-hole part (tests/test_tht_land_1207.py): the tests its
findings ask for (F4).
F1  A 5.08 mm terminal block (Phoenix 1715721, MKDS 1,5/ 2-5,08) was released on KiCad's 5.00 mm land of the shorter
    type 'MKDS 1,5/ 2' when its datasheet set the type with another dash than '-' (U+2010, U+2011, U+2013, U+2212, a
    soft hyphen ...) or wrapped the type's cell after its '-'; a 2- to 4-way row of 5.00 mm holes lies within 0.15 mm
    of a 5.08 mm one. Now any dash is a '-', a name that goes on past its text (or into the next text of its line) is
    no name, and whatever the finder says, the holes' pitch (holes_agree) and the pitch in the land's name
    (kicad_land_adopted) must be the read's within 0.02 mm. A type whose cell wraps before its last part leaves only
    the shorter name beside the order number: when KiCad's land for a longer type fits the read as well, neither is
    used.
F2  A read whose own checks say some of its values have no source (ds_route.INCOMPLETE) confirms no land, and a part
    released on KiCad's land keeps the read's notes as review lines (they hold nothing).
F3  A word KiCad names a kind of part by (LED, Crystal, Relay, Fuse, Jack, Diode, Power ...) is never the maker in a
    land's name, and a maker's name is never matched by its first three letters.
Review 2 of the same day (the tests its findings ask for, at the end):
N1  The 5.00 mm land was still named for a 5.08 mm part: pdfium gives a hyphen that ends a printed line after a letter
    as U+FFFE ('MSTBA 2,5/ 2-G-' wrapped before '5,08'), a 2 to 6 pt gap before '-5,08' as one space, and an odd
    character may stand for a dash. Now U+FFFE / 0x02 are a '-', a name followed by spaces and a joined part ('-5,08')
    or by any character but a space, a closer or a stop goes on, and so does one whose line goes on into a longer
    type KiCad has a land for ('MKDS 1,5/ 2 - 5,08', or '5,08' in a cell of its own).
N3  A read that doubts its own holes, pitch or housing (a pitch note, a value its datasheet prints otherwise, pages
    cited in any wording, the hole, pitch or housing among what it could not find) confirms no land.
N2  A note of the read's symbol (symbol: pins missing, as for a relay numbered 1, 2, 5, 6, 9, 10) is not one of them.
N5  A text beside the type counts only when it touches it and is a piece of a name ('-40 °C', '-', 'Order No.' are
    none), and the longer-type rule holds only a type whose cell may wrap: one that ends its text, with nothing set
    under it that tells otherwise.
N4  The holes' pitch is compared hole by hole by place, a number on two holes too, within 0.015 mm (1.27 is not 1.25).
#6  A type whose cell goes on under it with a joined part ('-LR') is no type, whether KiCad has a land for it or not.
Offline: no network, no model.
    python3 -m tests.run_all test_tht_land_1209"""
from ecadlib import librarian as L
from tests import test_fix1026_rd as T
from tests.fixtures_lite import lite
from tests.test_tht_land_1207 import (K_PT35H, MC2, MKDS2, MKDS2_508, PHOENIX, PIN1, PT35H, QUIET, RING, ROW, SKIPPED,
                                      _Reader, _adopt, _lib, _mod, block)

ORDER_LINES = L.order_lines                           # the real one (_adopt and _bom put another in its place)

# how a PDF's text layer may set a type name's '-': hyphen, non-breaking hyphen, figure dash, en dash, em dash, minus,
# soft hyphen, small and full-width hyphen-minus
DASHES = [chr(c) for c in (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212, 0x00AD, 0xFE63, 0xFF0D)]
MSTBA2 = "PhoenixContact_MSTBA_2,5_2-G_1x02_P5.00mm_Horizontal"
MSTBA2_508 = "PhoenixContact_MSTBA_2,5_2-G-5,08_1x02_P5.08mm_Horizontal"
GMSTBA2 = "PhoenixContact_GMSTBA_2,5_2-G_1x02_P7.50mm_Horizontal"
GMSTBA2_762 = "PhoenixContact_GMSTBA_2,5_2-G-7,62_1x02_P7.62mm_Horizontal"
MC2_381 = "PhoenixContact_MC_1,5_2-G-3.81_1x02_P3.81mm_Horizontal"
SIBLINGS = dict(TerminalBlock_Phoenix=[MKDS2, MKDS2_508], Connector_Phoenix_MSTB=[MSTBA2, MSTBA2_508],
                Connector_Phoenix_GMSTB=[GMSTBA2, GMSTBA2_762], Connector_Phoenix_MC=[MC2, MC2_381])
ORDER = "1715721"                                     # MKDS 1,5/ 2-5,08: 2 ways, 5.08 mm
TB508 = f"TerminalBlock_Phoenix:{MKDS2_508}"


def _row(n, pitch, drill=1.3, copper=2.6):
    """A 1 x n land as KiCad draws a terminal block: holes `pitch` apart from (0, 0), the courtyard 3 mm past the end
    holes and across the row as KiCad's MKDS 1,5 lands (-5.71 to 5.1)."""
    return _mod([(str(i + 1), round(i * pitch, 4), 0, drill) for i in range(n)],
                (-3.0, -5.71, round((n - 1) * pitch + 3.0, 4), 5.1), copper=copper)


def _read(holes, **kw):
    """A 2-way terminal block's read whose holes are `holes` apart and whose housing is where _row(2, holes) puts KiCad's
    (its courtyard 0.5 mm past); its pitch is `holes` unless kw gives another. It names its package with its own pitch
    (a name with another pitch is a doubt of the read's own: review 2 N3)."""
    kw.setdefault("name", f"TerminalBlock_1x02_P{holes:.2f}mm_Horizontal")
    return block([RING], dx=holes, drill=1.3, body={"x1": -2.5, "y1": -4.6, "x2": round(holes + 2.5, 4), "y2": 5.21}, **kw)


LANDS = {f"TerminalBlock_Phoenix:{MKDS2}": _row(2, 5.0), TB508: _row(2, 5.08)}


# ---------------------------------------------------------------- F1: the finder
def test_a_type_set_with_any_dash_is_that_type_never_its_shorter_sibling():
    lib = _lib(**SIBLINGS)
    for d in ["-"] + DASHES:
        for line in ([f"MKDS 1,5/ 2{d}5,08", ORDER], [f"MKDS 1,5/ 2{d}5,08 - {ORDER}"],
                     ["PCB terminal block, pitch 5.08 mm", f"MKDS 1,5/ 2{d}5,08", "17 15 72 1", "250"]):
            assert lib.type_lands([line], "Phoenix Contact") == [TB508], (hex(ord(d)), line)
        assert lib.type_lands([[f"MSTBA 2,5/ 2{d}G{d}5,08", "1757242"]], "Phoenix Contact") == \
            [f"Connector_Phoenix_MSTB:{MSTBA2_508}"], hex(ord(d))
        assert lib.type_lands([[f"GMSTBA 2,5/ 2-G{d}7,62", "1766000"]], "Phoenix Contact") == \
            [f"Connector_Phoenix_GMSTB:{GMSTBA2_762}"], hex(ord(d))
    # en and em dashes between a title's parts: the type between them
    for d in (chr(0x2013), chr(0x2014)):
        assert lib.type_lands([[f"PCB terminal block {d} MKDS 1,5/ 2-5,08 {d} {ORDER}"]], "Phoenix Contact") == [TB508]
        assert lib.type_lands([[f"PCB terminal block {d} MKDS 1,5/ 2 {d} 1715022"]], "Phoenix Contact") == \
            [f"TerminalBlock_Phoenix:{MKDS2}"]
    # spaces of another width, and characters of no width inside the name
    nbsp, thin = chr(0xA0), chr(0x2009)
    assert lib.type_lands([[f"MKDS{nbsp}1,5/{thin}2-5,08", ORDER]], "Phoenix Contact") == [TB508]
    for text in (f"MKDS 1,5/ 2{chr(0x200B)}-5,08", f"MKDS 1,5/ 2-{chr(0x200B)}5,08", f"MKDS 1,5/ 2{chr(0x2060)}{chr(0x2011)}5,08"):
        assert lib.type_lands([[text, ORDER]], "Phoenix Contact") == [TB508], ascii(text)


def test_a_type_that_goes_on_past_its_text_or_into_the_next_is_no_type():
    lib = _lib(**SIBLINGS)
    for d in ["-"] + DASHES:
        for lines in ([[f"MKDS 1,5/ 2{d}", ORDER, "250"], ["5,08"]],      # the type's cell wrapped after its dash
                      [[f"MKDS 1,5/ 2{d} ", ORDER]],
                      [["MKDS 1,5/ 2", f"{d}5,08", ORDER]],                # one name set as two texts
                      [["MKDS 1,5/ 2", f" {d} 5,08", ORDER]],
                      [[f"MSTBA 2,5/ 2-G{d}", "1757242"]], [["MSTBA 2,5/ 2-G", f"{d}5,08", "1757242"]],
                      [[f"GMSTBA 2,5/ 2-G{d}", "1766000"]]):
            assert lib.type_lands(lines, "Phoenix Contact") == [], (hex(ord(d)), ascii(lines))
    # ... or one that comes from the text before (FK-MKDS is another type)
    for left in ("FK-", "FK" + chr(0x2011), "FK/"):
        assert lib.type_lands([[left, "MKDS 1,5/ 2", "1700000"]], "Phoenix Contact") == [], ascii(left)
    assert lib.type_lands([["FK", "- MKDS 1,5/ 2", "1700000"]], "Phoenix Contact") == []
    assert lib.type_lands([[f"FK{chr(0x2011)}MKDS 1,5/ 2 - 1700000"]], "Phoenix Contact") == []
    # a dash with nothing before it is a bullet or an empty cell, not a join (review 2 N5)
    assert lib.type_lands([["-", "MKDS 1,5/ 2", "1700000"]], "Phoenix Contact") == [f"TerminalBlock_Phoenix:{MKDS2}"]
    # a separator is no join: the text before ending on ' -'; a cell of its own after the type
    assert lib.type_lands([["PCB terminal block -", "MKDS 1,5/ 2-5,08", ORDER]], "Phoenix Contact") == [TB508]
    assert lib.type_lands([["MKDS 1,5/ 2", "1715022", "5,0"]], "Phoenix Contact") == [f"TerminalBlock_Phoenix:{MKDS2}"]
    assert _lib(**PHOENIX).type_lands([ROW], "Phoenix Contact") == [f"TerminalBlock_Phoenix:{PT35H}"]
    # a longer type of the same pitch (THR) set with another dash: never the shorter one's land
    thr = dict(TerminalBlock_Phoenix=["TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H_1x02_P2.50mm_Horizontal",
                                      "TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H-THR_1x02_P2.50mm_Horizontal"])
    for d in ["-"] + DASHES:
        assert _lib(**thr).type_lands([[f"PTSM 0,5/ 2-2,5-H{d}THR R44 - 1770966"]], "Phoenix Contact") == \
            ["TerminalBlock_Phoenix:TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H-THR_1x02_P2.50mm_Horizontal"], hex(ord(d))
    # type_in_text as such
    runs = ("MKDS", "1", "5", "2")
    assert L.type_in_text(runs, "MKDS 1,5/ 2") == [0] and L.type_in_text(runs, "MKDS 1,5/ 2", "Type", "1715022") == [0]
    for d in ["-"] + DASHES:
        assert not L.type_in_text(runs, f"MKDS 1,5/ 2{d}5,08") and not L.type_in_text(runs, f"MKDS 1,5/ 2{d}")
        assert not L.type_in_text(runs, "MKDS 1,5/ 2", after=f"{d}5,08")
        assert not L.type_in_text(runs, "MKDS 1,5/ 2", before=f"FK{d}")
    assert not L.type_in_text(runs, "") and not L.type_in_text(runs, None) and not L.type_in_text((), "MKDS 1,5/ 2")


# ---------------------------------------------------------------- F1: the pitch, whatever the finder says
def test_holes_at_another_pitch_are_never_the_land():
    # an inch type and its metric sibling: every hole within LAND_POS_TOL of the other's on a short row
    for short, long_, ways in ((5.0, 5.08, (2, 3, 4)), (7.5, 7.62, (2, 3)), (2.5, 2.54, (2, 4, 8)), (3.96, 4.0, (2, 3, 8))):
        for n in ways:
            a, b = _row(n, long_, copper=2.2), _row(n, short)
            ok, why = L.holes_agree(a, b)
            assert not ok and "another pitch" in why, (short, long_, n, why)
            assert not L.holes_agree(b, a)[0], (short, long_, n)
            assert L.holes_agree(a, _row(n, long_))[0] and L.holes_agree(_row(n, short, copper=2.2), b)[0], (short, long_, n)
    # a 3.5 mm part against a 3.81 mm land, either way round
    for a, b in ((3.5, 3.81), (3.81, 3.5)):
        assert not L.holes_agree(_row(2, a, 1.2, copper=2.0), _row(2, b, 1.2))[0], (a, b)
    # a pitch printed to the hundredth of KiCad's, holes a little off as two drawings of one part are: the same land
    assert L.holes_agree(_row(4, 3.8, 1.2), _row(4, 3.81, 1.2))[0]
    near = _mod([("1", 0.05, 0, 1.3), ("2", 5.06, 0.04, 1.3)], (-2.9, -5.6, 8.0, 5.0))
    assert L.holes_agree(near, _row(2, 5.0))[0]
    # the pitch is between numbered holes: a mounting hole of KiCad's own at its own place is the housing's to judge
    pegs = lambda p: _mod([("1", 0, 0, 1.3), ("2", p, 0, 1.3), ("", p / 2, 3.0, 1.6)], (-3.0, -5.71, p + 3.0, 5.1))
    assert L.holes_agree(pegs(5.08), pegs(5.08))[0] and not L.holes_agree(pegs(5.08), pegs(5.0))[0]


@lite
def test_a_508_part_is_never_put_on_the_500_land(tmp_path, monkeypatch):
    lib = _lib(**SIBLINGS)
    adopt = lambda spec, line: _adopt(tmp_path, monkeypatch, spec, lines=(line,), part=ORDER, lib=lib, lands=LANDS)
    # every dash: KiCad's 5.08 mm land, the read's own
    for d in ["-"] + DASHES:
        ok, st, run, _ = adopt(_read(5.08), [f"MKDS 1,5/ 2{d}5,08", ORDER])
        assert ok and run.fp == [(f"kicad:{TB508}", LANDS[TB508])], (hex(ord(d)), st["tried"])
    # the cell wrapped after its dash, or the name set as two texts: no type, so no land
    for line in (["MKDS 1,5/ 2-", ORDER], ["MKDS 1,5/ 2", chr(0x2011) + "5,08", ORDER]):
        ok, st, run, _ = adopt(_read(5.08), line)
        assert not ok and not run.fp and st["footprint"] is None, (ascii(line), st["tried"])
    # the type's cell gives only the shorter name (the pitch wrapped before its dash): no text can tell, the holes'
    # pitch does
    ok, st, run, _ = adopt(_read(5.08), ["MKDS 1,5/ 2", ORDER])
    assert not ok and not run.fp and st["footprint"] is None and "another pitch" in st["tried"][-1], st["tried"]
    # the pitch in a cell of its own after the name: the longer type stands on the line, so no type at all (review 2)
    ok, st, run, _ = adopt(_read(5.08), ["MKDS 1,5/ 2", "5,08", ORDER])
    assert not ok and not run.fp and st["footprint"] is None and not st["tried"], st["tried"]
    # ... and a 5.00 mm part on that line is the 5.00 mm land's
    ok, st, run, _ = adopt(_read(5.0), ["MKDS 1,5/ 2", "1715022"])
    assert ok and run.fp[0][0] == f"kicad:TerminalBlock_Phoenix:{MKDS2}", st["tried"]
    # a read that gives a pitch its own holes do not have: not the land of either
    ok, st, run, _ = adopt(_read(5.08, pitch=5.0, name="TB"), [f"MKDS 1,5/ 2-5,08", ORDER])
    assert not ok and not run.fp and "another pitch" in st["tried"][-1], st["tried"]
    # the land's name alone, should its holes ever agree: never a land whose name gives another pitch than the read
    monkeypatch.setattr(L, "holes_agree", lambda a, b: (True, "agreed"))
    ok, st, run, _ = adopt(_read(5.08), ["MKDS 1,5/ 2", ORDER])
    assert not ok and not run.fp and "5 mm pitch, the read 5.08 mm" in st["tried"][-1], st["tried"]
    ok, st, run, _ = adopt(_read(5.08), [f"MKDS 1,5/ 2-5,08", ORDER])
    assert ok and run.fp[0][0] == f"kicad:{TB508}", st["tried"]
    # ... in each way KiCad writes a pitch into a land's name
    for form in ("Pitch5.00mm", "P5.00x5.00mm"):
        name = f"TerminalBlock_Phoenix_MKDS-1,5-2_1x02_{form}_Horizontal"
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, _read(5.08), lines=(["MKDS 1,5/ 2", ORDER],), part=ORDER,
                                lib=_lib(TerminalBlock_Phoenix=[name, MKDS2_508]),
                                lands={f"TerminalBlock_Phoenix:{name}": _row(2, 5.0), TB508: _row(2, 5.08)})
        assert not ok and not run.fp and "a 5 mm pitch, the read 5.08 mm" in st["tried"][-1], (form, st["tried"])


@lite
def test_a_35_part_is_never_put_on_the_381_land(tmp_path, monkeypatch):
    # the order line names the 3.81 mm type (another variant's row), the read gives the 3.5 mm drawing
    lands = {f"Connector_Phoenix_MC:{MC2_381}": _mod([("1", 0, 0, 1.2), ("2", 3.81, 0, 1.2)], (-2.25, -3.6, 6.06, 5.0))}
    spec = block([RING], body={"x1": -1.75, "y1": -4.5, "x2": 5.25, "y2": 3.1})
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, spec, lines=(["MC 1,5/ 2-G-3,81", "1803578"],), part="1803578",
                            lib=_lib(**SIBLINGS), lands=lands)
    assert not ok and not run.fp and "is not that land" in st["tried"][-1], st["tried"]


@lite
def test_a_type_printed_cut_short_is_never_the_shorter_types_land_when_a_longer_ones_fits_too(tmp_path, monkeypatch):
    short = "TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H_1x02_P2.50mm_Horizontal"
    long_ = "TerminalBlock_Phoenix_PTSM-0,5-2-2.5-H-THR_1x02_P2.50mm_Horizontal"
    lib = _lib(TerminalBlock_Phoenix=[short, long_])
    same = {f"TerminalBlock_Phoenix:{short}": _row(2, 2.5), f"TerminalBlock_Phoenix:{long_}": _row(2, 2.5)}
    adopt = lambda line, lands: _adopt(tmp_path, monkeypatch, _read(2.5), lines=(line,), part="1770966", lib=lib,
                                       lands=lands)
    # '-THR' wrapped onto the cell's next line: the line with the order number names the shorter type
    ok, st, run, _ = adopt(["PTSM 0,5/ 2-2,5-H", "1770966"], same)
    assert not ok and not run.fp and st["footprint"] is None and "for a longer type" in st["tried"][-1], st["tried"]
    # the longer type's land not to be read: nothing tells them apart
    ok, st, run, _ = adopt(["PTSM 0,5/ 2-2,5-H", "1770966"], {f"TerminalBlock_Phoenix:{short}": _row(2, 2.5)})
    assert not ok and not run.fp and "could not be read" in st["tried"][-1], st["tried"]
    # the longer type's land is another (its holes of another size): the printed type's own
    other = dict(same, **{f"TerminalBlock_Phoenix:{long_}": _row(2, 2.5, drill=0.8)})
    ok, st, run, _ = adopt(["PTSM 0,5/ 2-2,5-H", "1770966"], other)
    assert ok and run.fp[0][0] == f"kicad:TerminalBlock_Phoenix:{short}", st["tried"]
    # the whole name printed: the longer type's land
    ok, st, run, _ = adopt(["PTSM 0,5/ 2-2,5-H-THR", "1770966"], same)
    assert ok and run.fp[0][0] == f"kicad:TerminalBlock_Phoenix:{long_}", st["tried"]
    # the lands a type may be cut from
    assert lib.longer_types(f"TerminalBlock_Phoenix:{short}", "Phoenix Contact") == [f"TerminalBlock_Phoenix:{long_}"]
    assert lib.longer_types(f"TerminalBlock_Phoenix:{long_}", "Phoenix Contact") == []
    assert _lib(**SIBLINGS).longer_types(f"TerminalBlock_Phoenix:{MKDS2}", "Phoenix Contact") == [TB508]
    assert _lib(**PHOENIX).longer_types(f"TerminalBlock_Phoenix:{PT35H}", "Phoenix Contact") == []


# ---------------------------------------------------------------- the whole way: PDF text -> BOM line
def _pdf(items, chars=()):
    """A one-page PDF whose text layer gives the characters of DASHES and chars as themselves (a ToUnicode map: byte
    0x80 + i is (DASHES + chars)[i], every other byte itself); items (x, y, size, text)."""
    import io
    code = {c: 0x80 + i for i, c in enumerate(list(DASHES) + list(chars))}
    enc = lambda t: bytes(code.get(c, ord(c)) for c in t).replace(b"(", b"\\(").replace(b")", b"\\)")
    content = b" ".join(b"BT /F1 %g Tf %g %g Td (%s) Tj ET" % (sz, x, y, enc(t)) for x, y, sz, t in items)
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) "
            b"/Ordering (UCS) /Supplement 0 >> def /CMapName /Adobe-Identity-UCS def /CMapType 2 def 1 begincodespacerange "
            b"<00> <FF> endcodespacerange 1 beginbfrange <20> <7E> <0020> endbfrange %d beginbfchar " % len(code)
            + b" ".join(b"<%02X> <%04X>" % (b, ord(c)) for c, b in code.items())
            + b" endbfchar endcmap CMapName currentdict /CMap defineresource pop end end")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding /ToUnicode 6 0 R >>",
            b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def _bom(tmp_path, monkeypatch, spec, lib, lands, line, data=b"%PDF-1.4", lines=None, review=()):
    """One BOM line through L.run: its datasheet read is spec (plus the notes `review`), its PDF `data` (read by the real
    order_lines unless `lines` stands in for them), KiCad's index lib and lands."""
    def src_datasheet(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
        self.reader = _Reader()
        res = T.read(spec)
        res["needs_review"] = list(res["needs_review"]) + list(review)
        res["cross_check"] = dict(SKIPPED)
        res["sidecar"] = dict(res.get("sidecar") or {}, pdf={"url": "https://maker.example/ds.pdf", "where": "BOM"})
        job = {"url": "https://maker.example/ds.pdf", "where": "BOM", "part": mpn, "name": item["name"], "data": data,
               "mpn": mpn, "designator": str(ln.get("designator") or "")}
        self.put_datasheet(st, res, job, fp_name, sym_name)
    monkeypatch.setattr(L.Run, "src_datasheet", src_datasheet)
    monkeypatch.setattr(L.Run, "kicad", lambda self: lib)
    monkeypatch.setattr(L.K, "load_footprint", lambda ref, http: (lands[ref], ref))
    if lines is not None:
        monkeypatch.setattr(L, "order_lines", lambda d, number: [list(x) for x in lines])
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n" + line + "\n",
                                      encoding="utf-8")
    items = L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=["datasheet"], offline=True, cache=tmp_path / "cache",
                  rules={}, log=QUIET)
    assert len(items) == 1
    return items[0]


@lite
def test_a_508_bom_line_is_released_on_its_own_land_or_held_whatever_its_pdf_sets(tmp_path, monkeypatch):
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        return
    head = [(40, 640, 8, "Description"), (300, 640, 8, "Type"), (420, 640, 8, "Order No."), (500, 640, 8, "Pcs./Pkt.")]
    row = lambda typ, *more: head + [(40, 600, 8, "PCB terminal block, pitch 5.08 mm"), (300, 600, 8, typ),
                                     (420, 600, 8, ORDER), (500, 600, 8, "250"), *more]
    line = f"J1,1,TERM BLK 2POS 5.08MM,,{ORDER},Phoenix Contact,TERM BLK 2POS SIDE ENT 5.08MM PCB"
    spec = _read(5.08)
    spec["unresolved"].append(PIN1)
    run = lambda name, data: _bom(tmp_path / name, monkeypatch, spec, _lib(**SIBLINGS), LANDS, line, data=data)
    for d in ["-"] + [chr(c) for c in (0x2011, 0x2212, 0x00AD, 0x2013)]:
        it = run(f"d{ord(d)}", _pdf(row(f"MKDS 1,5/ 2{d}5,08")))
        assert it["status"] == "ready" and it["source"]["footprint"] == f"kicad:{TB508}", (hex(ord(d)), it["source"])
    for name, data in (("wrapped", _pdf(row("MKDS 1,5/ 2-", (300, 590, 8, "5,08")))),              # after its dash
                       ("before", _pdf(row("MKDS 1,5/ 2", (300, 590, 8, "-5,08"))))):             # before it
        it = run(name, data)
        assert it["status"] == "held" and not str(it["source"]["footprint"] or "").startswith("kicad:"), (name, it["source"])


# ---------------------------------------------------------------- F2: a read whose values have no source
NO_SOURCE = ("the model cited page(s) [7] of the 3 pages sent: those values have no source page",
             "pin count: drawing says 3, pin table has 2", "body_width: no value printed",
             "pin_count missing: pin numbers not checked")
SOME_PAGES = "only some pages were sent (pages 1-3 of 12): check nothing was missed"
NOT_CONFIRMED = "so its holes do not confirm the land: not used"


@lite
def test_a_read_whose_values_have_no_source_confirms_no_land(tmp_path, monkeypatch):
    for note in NO_SOURCE:
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), review=[note])
        assert not ok and not run.fp and st["footprint"] is None and NOT_CONFIRMED in st["tried"][-1], (note, st["tried"])
        assert f"not sure of its own values ({note[:40]}" in st["tried"][-1], st["tried"]
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), review=[SOME_PAGES])   # says nothing of its sources
    assert ok and run.fp, st["tried"]


@lite
def test_a_part_on_kicads_land_keeps_the_reads_notes_and_one_with_unsourced_values_stays_held(tmp_path, monkeypatch):
    line = "J57,1,TERM BLK 2POS,,1984617,Phoenix Contact,TERM BLK 2POS SIDE ENT 3.5MM PCB"
    run = lambda name, review: _bom(tmp_path / name, monkeypatch, block([RING, PIN1]), _lib(**PHOENIX),
                                    {f"TerminalBlock_Phoenix:{PT35H}": K_PT35H}, line, lines=(ROW,), review=review)
    it = run("a", [SOME_PAGES])
    assert it["status"] == "ready" and it["source"]["footprint"] == f"kicad:TerminalBlock_Phoenix:{PT35H}", it["source"]
    assert f"datasheet read: {SOME_PAGES}" in it["librarian"]["review"] and not it.get("verify"), it["librarian"]["review"]
    it = run("b", [NO_SOURCE[0]])
    assert it["status"] == "held" and not str(it["source"]["footprint"] or "").startswith("kicad:"), it["source"]


# ---------------------------------------------------------------- F3: whose name a land carries
KINDS = dict(LED_SMD=["LED_SK6812MINI-E_3.2x2.8mm_P1.5mm_ReverseMount", "LED_Cree-XP-G"],
             Crystal=["Crystal_AT310_D3.0mm_L10.0mm_Horizontal", "Crystal_SMD_SeikoEpson_FA128-4Pin_2.0x1.6mm"],
             Diode_THT=["Diode_Bridge_15.1x15.1x6.3mm_P10.9mm"], Diode_SMD=["Diode_Bridge_Bourns_CD-DF4xxS"],
             Relay_THT=["Relay_1-Form-A_Schrack-RYII_RM5mm", "Relay_SPDT_Omron_G5V-1"], Fuse=["Fuse_0402_1005Metric"],
             Connector=["Banana_Jack_1Pin"], Connector_Audio=["Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal"],
             Converter_DCDC=["Converter_DCDC_XP_POWER-IA48xxD_THT", "Converter_DCDC_TRACO_TEC2-12xxWI_24xxWI_48xxWI_THT"],
             RF_GPS=["ublox_SAM-M8Q"], TestPoint=["TestPoint_Keystone_5015_Micro_Mini"],
             RF_Mini_Circuits=["Mini-Circuits_CK605_LandPatternPL-012"], TerminalBlock_Wuerth=["Wuerth_691311400102_P7.62mm"],
             Connector_Coaxial=["BNC_TEConnectivity_1478035_Horizontal"])


def test_a_kind_word_or_a_makers_first_letters_are_no_makers_name():
    lib = _lib(**KINDS)
    names = lambda maker: {r.split(":")[1] for r, _ in lib._lands_of(maker)}
    for maker in ("LED Engin", "Shenzhen LED Colour", "Crystal Clear Technology", "Relay Pros", "Fuse Co", "Jack Industries",
                  "Diodes Incorporated", "Power Integrations", "Samtec", "Microchip", "Micro Crystal", "C&K", "Winbond"):
        assert not names(maker), (maker, names(maker))
    assert names("TE Connectivity") == {"BNC_TEConnectivity_1478035_Horizontal"}        # not TRACO's TEC2
    assert names("Bourns Inc.") == {"Diode_Bridge_Bourns_CD-DF4xxS"}                     # the maker after kind words
    assert names("Würth Elektronik") == names("Wurth Electronics Inc.") == {"Wuerth_691311400102_P7.62mm"}
    assert names("Epson") == {"Crystal_SMD_SeikoEpson_FA128-4Pin_2.0x1.6mm"}
    assert names("Omron Electronics Inc-EMC Div") == {"Relay_SPDT_Omron_G5V-1"}
    assert names("Same Sky") == names("CUI Devices") == {"Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal"}
    # a part number those words would have given another maker's land, or a land named after no maker at all
    assert lib.maker_lands("SK6812MINI-E", "Shenzhen LED Colour") == []
    assert lib.maker_lands("IA4805D", "Power Integrations") == [] and lib.maker_lands("1205WI", "TE Connectivity") == []
    assert lib.maker_lands("SJ-3523-SMT-TR", "Same Sky") == ["Connector_Audio:Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal"]


# ======================================================================== review 2 (2026-12-09)
MSTB = "Connector_Phoenix_MSTB"
MSTB_LANDS = {f"{MSTB}:{MSTBA2}": _row(2, 5.0), f"{MSTB}:{MSTBA2_508}": _row(2, 5.08)}
HEAD = [(40, 640, 8, "Description"), (300, 640, 8, "Type"), (420, 640, 8, "Order No."), (500, 640, 8, "Pcs./Pkt.")]
T35 = "PT 1,5/2-3,5-H"
# Helvetica's widths (thousandths of the size) of the characters set below: to place a text just after another
_HELV = dict(zip(" ,-./0123456789ABDEGHKLMPRSTX", (278, 278, 333, 278, 278) + (556,) * 10 +
                 (667, 667, 722, 667, 778, 722, 667, 556, 833, 667, 722, 667, 611, 667)))


def _wide(text, size=8):
    return sum(_HELV[c] for c in text) * size / 1000


def _table(order, typ, *under, desc="PCB header, nominal current 12 A", more=()):
    """An ordering table's row as a PDF sets it, each cell in turn: the description, the type cell's text and what is
    set under it (10 pt lower each), the order number, the pack; more: other texts of the page."""
    return HEAD + [(40, 600, 8, desc), (300, 600, 8, typ)] + [(300, 590 - 10 * i, 8, t) for i, t in enumerate(under)] + \
        [(420, 600, 8, order), (500, 600, 8, "250")] + list(more)


def _pdf_lib():
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------- N1: what the text layer makes of a name
def test_a_line_end_hyphen_or_an_odd_character_after_a_name_goes_on():
    lib = _lib(**SIBLINGS)
    for mark in ("\ufffe", "\x02"):                   # pdfium's line-end hyphen after a letter (0x02: older pdfium)
        assert lib.type_lands([[f"MSTBA 2,5/ 2-G{mark}", "1757242", "250"]], "Phoenix Contact") == [], ascii(mark)
        assert lib.type_lands([[f"GMSTBA 2,5/ 2-G{mark}", "1766343"]], "Phoenix Contact") == [], ascii(mark)
        assert lib.type_lands([[f"MSTBA 2,5/ 2-G{mark}5,08", "1757242"]], "Phoenix Contact") == [f"{MSTB}:{MSTBA2_508}"]
    runs = ("MSTBA", "2", "5", "2", "G")
    # a 2 to 6 pt gap before '-5,08' (one space), a character that may be a dash the text layer does not give as one,
    # a join and spaces before the next word
    for tail in (" -5,08", "  -5,08", "\ufffd5,08", "_5,08", "~5,08", "\u00b75,08", "\u20225,08", "\x1e5,08", "\x965,08",
                 "\u20275,08", "\u25005,08", "\uf02d5,08", "\u00b05,08", "-  5,08", "/  2"):
        assert not L.type_in_text(runs, f"MSTBA 2,5/ 2-G{tail}"), ascii(tail)
        assert not L.type_in_text(runs, f"MSTBA 2,5/ 2-G{tail} 1757242"), ascii(tail)
    for tail in (" -", "-  ", "/", " /", " - "):                 # a join that ends the text, spaces before it or not
        assert not L.type_in_text(runs, f"MSTBA 2,5/ 2-G{tail}"), ascii(tail)
    # ... and what may follow a name that stops: a space, a closer, a stop, a footnote mark, a spaced dash
    for tail in ("", " 1757242", " - 1757242", ") 1757242", "; 1757242", ": 1757242", "* 1757242", "' 1757242",
                 " (BK)", "\u201d 1757242"):
        assert L.type_in_text(runs, f"MSTBA 2,5/ 2-G{tail}") == [0], ascii(tail)
    assert L.type_in_text(runs, "'MSTBA 2,5/ 2-G' 1757242") == [1]


def test_a_name_whose_line_goes_on_into_a_longer_type_kicad_has_is_no_type():
    lib = _lib(**SIBLINGS)
    short = [f"TerminalBlock_Phoenix:{MKDS2}"]
    # the longer type's part after a spaced dash, in a cell of its own, after a lone dash: neither type
    for line in (["MKDS 1,5/ 2 - 5,08", ORDER], ["MKDS 1,5/ 2", "5,08", ORDER], ["MKDS 1,5/ 2", "-", "5,08", ORDER],
                 ["MKDS 1,5/ 2", "- 5,08 mm", ORDER], ["MKDS 1,5/ 2 - 5,08 BK", ORDER], ["MKDS 1,5/ 2 5,08", ORDER],
                 ["PCB terminal block - MKDS 1,5/ 2 - 5,08 - 1715721"]):
        assert lib.type_lands([line], "Phoenix Contact") == [], line
    assert lib.type_lands([["GMSTBA 2,5/ 2-G - 7,62", "1766343"]], "Phoenix Contact") == []
    # the line goes on with something else: the type stands
    for line in (["MKDS 1,5/ 2 - 1715022"], ["MKDS 1,5/ 2", "1715022", "5,0"], ["MKDS 1,5/ 2", "5,0", "1715022"],
                 ["MKDS 1,5/ 2 - 5,0 mm - 1715022"], ["PCB terminal block, pitch 5.08 mm", "MKDS 1,5/ 2", "1715022"]):
        assert lib.type_lands([line], "Phoenix Contact") == short, line
    assert lib.type_lands([["GMSTBA 2,5/ 2-G", "7,5", "1766343"]], "Phoenix Contact") == [f"Connector_Phoenix_GMSTB:{GMSTBA2}"]


@lite
def test_a_wrapped_or_gapped_508_type_never_releases_the_500_land_whatever_the_read_says(tmp_path, monkeypatch):
    if not _pdf_lib():
        return
    lib, line = _lib(**SIBLINGS), "J1,1,TERM BLK 2POS 5.08MM,,1757242,Phoenix Contact,HEADER 2POS 5.08MM"
    wrong, right = _read(5.0), _read(5.08)             # a read that gives the 5.00 mm sibling's holes, and a right one
    for spec in (wrong, right):
        spec["unresolved"].append(PIN1)
    wrapped = _pdf(_table("1757242", "MSTBA 2,5/ 2-G-", "5,08"))                  # '-G-' wraps before '5,08'
    assert ORDER_LINES(wrapped, "1757242")[0][1] == "MSTBA 2,5/ 2-G\ufffe"          # as pdfium gives it
    first = "MSTBA 2,5/ 2-G"
    gapped = _pdf([(40, 600, 8, "PCB header"), (300, 600, 8, first), (300 + _wide(first) + 3, 600, 8, "-5,08"),
                   (420, 600, 8, "1757242")])                                       # a 3 pt gap: one space
    assert "MSTBA 2,5/ 2-G -5,08" in ORDER_LINES(gapped, "1757242")[0]
    for name, data in (("wrapped", wrapped), ("gapped", gapped)):
        for spec in (wrong, right):
            it = _bom(tmp_path / f"{name}{spec['pitch']}", monkeypatch, spec, lib, MSTB_LANDS, line, data=data)
            assert it["status"] == "held" and not str(it["source"]["footprint"] or "").startswith("kicad:"), \
                (name, spec["pitch"], it["source"], it["librarian"]["tried"])
    # the type printed whole: the right read is released on its own land, the wrong one on none
    whole = _pdf(_table("1757242", "MSTBA 2,5/ 2-G-5,08"))
    it = _bom(tmp_path / "whole", monkeypatch, right, lib, MSTB_LANDS, line, data=whole)
    assert it["status"] == "ready" and it["source"]["footprint"] == f"kicad:{MSTB}:{MSTBA2_508}", it["source"]
    it = _bom(tmp_path / "whole_wrong", monkeypatch, wrong, lib, MSTB_LANDS, line, data=whole)
    assert it["status"] == "held" and not str(it["source"]["footprint"] or "").startswith("kicad:"), it["source"]


# ---------------------------------------------------------------- N3, N2: what the read says of itself
DOUBTS = ("the model cited pages [9] of the 7 pages sent",
          "pitch (e) differs from the dimension table on p2 (read in code): nom 3.5, table 3.81 mm: check the read",
          "self-check: name says pitch 3.81 mm, the drawing value is 3.5 mm",
          "pitch: printed only as 3.5 mm MAX; used as the nominal, check the land against the drawing",
          "drill (b) differs from the dimension table on p2 (read in code): nom 1.2, table 1.3 mm: check the read",
          "pin_count 2 differs from the ordering table (p1: 1984617 PT 1,5/2-3,5-H, 3 pins): check the package variant")
UNFOUND = ("drill (not given on drawing; chosen from lead width)", "hole diameter not printed; 1.2 assumed",
           "pitch: not dimensioned on the drawing; 3.5 assumed from the type name PT 1,5/2-3,5-H",
           "pad_table.body: position of the housing about the pin row not dimensioned; assumed as KiCad draws it",
           "land pattern (not given in datasheet)", "row spacing not dimensioned", "body outline not drawn from the top")
KEPT = (SOME_PAGES, "symbol: pins missing ['3', '4'] (expected 1..6)", "symbol: pins not on the footprint ['9', '10']",
        "pad_table: copied as the model gave it; check every value against the drawing",
        "height_max: only a nominal height (9.2 mm) is printed; the 3D body uses it",
        "body_length: printed only as 12.5 mm MAX; used as the nominal, check the land against the drawing",
        "pad_table (warning): pin numbers skip 3, 4, 7, 8", "pitch: 5.08 mm is implausible (unit mislabelled?)",
        "self-check: pitch 7.62 mm is not a standard pitch (0.3, 0.35 ...): unit or reading error?")


@lite
def test_a_read_that_doubts_its_own_holes_pitch_or_housing_confirms_no_land(tmp_path, monkeypatch):
    for note in DOUBTS:
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), review=[note])
        assert not ok and not run.fp and st["footprint"] is None and NOT_CONFIRMED in st["tried"][-1], (note, st["tried"])
    for entry in UNFOUND:
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING, entry]))
        assert not ok and not run.fp and f"not found: {entry[:30]}" in st["tried"][-1], (entry, st["tried"])
    # what says nothing of the holes: the symbol's notes (N2), advice, the plausibility notes every 5.08 / 7.62 mm read
    # carries, a body size printed as a maximum, the ring and pin 1 not printed
    for note in KEPT:
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING, PIN1]), review=[note])
        assert ok and run.fp, (note, st["tried"])
    # (the reader itself wrote those plausibility notes for a 5.08 or 7.62 mm read until 2026-12-22: saved reads have them)
    assert not any("implausible" in r or "not a standard pitch" in r for e in (5.08, 7.62)
                   for r in T.read(_read(e))["needs_review"] if r.startswith(("pitch", "self-check: pitch")))
    lib = _lib(Connector_Phoenix_GMSTB=[GMSTBA2, GMSTBA2_762])
    lands = {f"Connector_Phoenix_GMSTB:{GMSTBA2}": _row(2, 7.5), f"Connector_Phoenix_GMSTB:{GMSTBA2_762}": _row(2, 7.62)}
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, _read(7.62), lines=(["GMSTBA 2,5/ 2-G-7,62", "1766343"],),
                            part="1766343", lib=lib, lands=lands)
    assert ok and run.fp[0][0] == f"kicad:Connector_Phoenix_GMSTB:{GMSTBA2_762}", st["tried"]


# ---------------------------------------------------------------- N5: the texts beside a type
def test_a_type_beside_an_ordinary_cell_is_found_and_beside_a_piece_of_a_name_is_not():
    lib, want = _lib(**PHOENIX), [f"TerminalBlock_Phoenix:{PT35H}"]
    for line in ([T35, "-40 °C ... 105 °C", "1984617"], [T35, "-", "1984617", "250"], [T35, "\u2013", "1984617"],
                 [T35, "+105 °C", "1984617"], [T35, ".5 mm", "1984617"], [T35, "/ 250 pcs", "1984617"],
                 ["Order No.", T35, "1984617"], ["PCB terminal block,", T35, "1984617"], ["Typ.", T35, "Art.-Nr.", "1984617"],
                 ["1.", T35, "1984617"], ["-", T35, "1984617"], [f"- {T35} 1984617"], ["Type:", f"- {T35}", "1984617"]):
        assert lib.type_lands([line], "Phoenix Contact") == want, line
    # a piece of a name set as a text of its own beside it (where nothing tells how far): the name goes on
    for line in ([T35, "-LR", "1984617"], [T35, "-5,08", "1984617"], [T35, "-40", "1984617"], ["FK-", T35, "1984617"],
                 ["FK/", T35, "1984617"], ["FK", f"- {T35}", "1984617"]):
        assert lib.type_lands([line], "Phoenix Contact") == [], line


@lite
def test_how_a_text_sits_tells_a_far_cell_or_the_next_row_from_a_piece_of_the_name(tmp_path, monkeypatch):
    if not _pdf_lib():
        return
    lib, want = _lib(**PHOENIX), [f"TerminalBlock_Phoenix:{PT35H}"]
    end = 300 + _wide(T35)
    # a cell that starts with a dash, set far from the type (a temperature column), or close to it
    far = ORDER_LINES(_pdf([(300, 600, 8, T35), (400, 600, 8, "-40"), (460, 600, 8, "1984617")]), "1984617")
    near = ORDER_LINES(_pdf([(300, 600, 8, T35), (end + 9, 600, 8, "-40"), (460, 600, 8, "1984617")]), "1984617")
    assert [len(x) for x in far + near] == [3, 3], (far, near)
    assert far[0][0].gap_after > L.TOUCH >= near[0][0].gap_after > 0.5, (far[0][0].gap_after, near[0][0].gap_after)
    assert far[0][1].gap_before > L.TOUCH and far[0][0].gap_before is None and far[0][2].gap_after is None
    assert lib.type_lands(far, "Phoenix Contact") == want and lib.type_lands(near, "Phoenix Contact") == []
    # what is set under the type in its column: nothing, the next row, a colour, a piece of its name
    under = lambda *items: ORDER_LINES(_pdf(_table("1984617", T35, more=items)), "1984617")
    nothing = under()
    nxt = under((40, 588, 8, "PCB terminal block"), (300, 588, 8, "PT 1,5/3-3,5-H"), (420, 588, 8, "1984620"))
    colour, latch = under((300, 590, 8, "BK")), under((300, 590, 8, "-LR"))
    assert [lines[0][1].below for lines in (nothing, nxt, colour, latch)] == ["", "PT 1,5/3-3,5-H", "BK", "-LR"]
    assert [str(t) for t in nothing[0]] == ["PCB header, nominal current 12 A", T35, "1984617", "250"]
    for lines, cut in ((nothing, False), (nxt, False), (colour, True)):
        got = set()
        assert lib.type_lands(lines, "Phoenix Contact", cut=got) == want and bool(got) == cut, (lines, got)
    assert lib.type_lands(latch, "Phoenix Contact") == []
    # plain texts (no place known): the cell may wrap
    got = set()
    assert lib.type_lands([[T35, "1984617"]], "Phoenix Contact", cut=got) == want and got == set(want)
    got = set()
    assert lib.type_lands([[f"Type {T35} - 1984617"]], "Phoenix Contact", cut=got) == want and not got


SPT, SPT_PLAIN = "Connector_Phoenix_SPT", "PhoenixContact_SPT_2.5_2-H-5.0_1x02_P5.0mm_Horizontal"
SPT_EX = "PhoenixContact_SPT_2.5_2-H-5.0-EX_1x02_P5.0mm_Horizontal"


@lite
def test_a_type_printed_whole_is_its_own_land_though_a_longer_type_has_the_same_holes(tmp_path, monkeypatch):
    if not _pdf_lib():
        return
    lib = _lib(Connector_Phoenix_SPT=[SPT_PLAIN, SPT_EX])
    lands = {f"{SPT}:{SPT_PLAIN}": _row(2, 5.0), f"{SPT}:{SPT_EX}": _row(2, 5.0)}         # KiCad's: the same holes
    pdf = lambda *more: ORDER_LINES(_pdf(_table("1990001", "SPT 2,5/ 2-H-5,0", more=more)), "1990001")
    cases = dict(title=[["PCB terminal block - SPT 2,5/ 2-H-5,0 - 1990001"]], alone=pdf(),
                 next_row=pdf((40, 588, 8, "PCB header"), (300, 588, 8, "SPT 2,5/ 3-H-5,0"), (420, 588, 8, "1990002")),
                 cell=[["PCB header", "SPT 2,5/ 2-H-5,0", "1990001", "250"]], ex_under=pdf((300, 590, 8, "EX")),
                 dash_ex_under=pdf((300, 590, 8, "-EX")))
    got = {}
    for name, lines in cases.items():
        got[name] = _adopt(tmp_path, monkeypatch, _read(5.0), lines=lines, part="1990001", lib=lib, lands=lands)
    # in a title, or in a cell with nothing or the next row set under it: the type is printed whole
    for name in ("title", "alone", "next_row"):
        ok, st, run, _ = got[name]
        assert ok and run.fp[0][0] == f"kicad:{SPT}:{SPT_PLAIN}", (name, st["tried"])
    # a cell that may wrap (its text alone, or a piece of a name set under it): not chosen between
    for name in ("cell", "ex_under"):
        ok, st, run, _ = got[name]
        assert not ok and not run.fp and "for a longer type" in st["tried"][-1], (name, st["tried"])
    ok, st, run, _ = got["dash_ex_under"]                                       # the name goes on under it
    assert not ok and not run.fp and not st["tried"], st["tried"]


# ---------------------------------------------------------------- the first fixer's open risk (#6)
@lite
def test_a_type_whose_cell_goes_on_under_it_is_no_type_though_kicad_has_no_land_for_the_longer_one(tmp_path, monkeypatch):
    if not _pdf_lib():
        return
    line = "J57,1,TERM BLK 2POS,,1984999,Phoenix Contact,TERM BLK 2POS SIDE ENT 3.5MM PCB"
    run = lambda name, *under: _bom(tmp_path / name, monkeypatch, block([RING, PIN1]), _lib(**PHOENIX),
                                    {f"TerminalBlock_Phoenix:{PT35H}": K_PT35H}, line,
                                    data=_pdf(_table("1984999", T35, *under, desc="PCB terminal block, with latch")))
    it = run("lr", "-LR")
    assert it["status"] == "held" and not str(it["source"]["footprint"] or "").startswith("kicad:"), it["source"]
    for name, under in (("alone", ()), ("colour", ("BK",))):
        it = run(name, *under)
        assert it["status"] == "ready" and it["source"]["footprint"] == f"kicad:TerminalBlock_Phoenix:{PT35H}", \
            (name, it["source"], it["librarian"]["tried"])


# ---------------------------------------------------------------- N4: the holes' pitch, hole by hole
def _poles(n, pitch, per_pole=1, back=5.0, drill=1.3):
    """A 1 x n terminal block whose every pole has per_pole solder pins of its own number, `back` mm behind each
    other, the courtyard as _row's."""
    pads = [(str(i + 1), round(i * pitch, 4), round(k * back, 4), drill) for i in range(n) for k in range(per_pole)]
    return _mod(pads, (-3.0, -5.71, round((n - 1) * pitch + 3.0, 4), round(5.1 + (per_pole - 1) * back, 4)), copper=2.6)


def test_holes_a_pitch_apart_are_compared_by_place_a_number_on_two_holes_too():
    for short, long_, ways in ((5.0, 5.08, (2, 3, 4)), (7.5, 7.62, (2, 3)), (2.5, 2.54, (2, 4))):
        for n in ways:
            ok, why = L.holes_agree(_poles(n, long_, 2), _poles(n, short, 2))
            assert not ok and "another pitch" in why, (short, n, why)
            assert not L.holes_agree(_poles(n, short, 2), _poles(n, long_, 2))[0], (short, n)
            assert L.holes_agree(_poles(n, long_, 2), _poles(n, long_, 2))[0], (long_, n)
    ok, why = L.holes_agree(_poles(2, 5.0, 2, back=5.08), _poles(2, 5.0, 2))      # the poles' own two pins
    assert not ok and "numbered" in why and "another pitch" in why, why
    # 1.27 is not 1.25 (0.02 apart: KiCad's closest through-hole pitches)
    assert L.PITCH_TOL == 0.015
    for n in (2, 6, 8):
        ok, why = L.holes_agree(_poles(n, 1.27, drill=0.5), _poles(n, 1.25, drill=0.5))
        assert not ok and "another pitch" in why, (n, why)
    # a hundredth off, as two drawings of one part are: the same land
    assert L.holes_agree(_poles(4, 3.8, 2, drill=1.2), _poles(4, 3.81, 2, drill=1.2))[0]
    # a read drawn a quarter turn round: its holes are paired with KiCad's as it lies on them
    def turned(n, pitch, back):
        pads = [(str(i + 1), -round(k * back, 4), round(i * pitch, 4), 1.3) for i in range(n) for k in range(2)]
        return _mod(pads, (round(-5.1 - back, 4), -3.0, 5.71, round((n - 1) * pitch + 3.0, 4)), copper=2.2)
    assert L.holes_agree(turned(2, 5.0, 4.0), _poles(2, 5.0, 2, back=4.0))[0]
    ok, why = L.holes_agree(turned(2, 5.08, 4.0), _poles(2, 5.0, 2, back=4.0))
    assert not ok and "another pitch" in why, why


@lite
def test_a_127_read_is_never_put_on_a_125_land(tmp_path, monkeypatch):
    name = "TerminalBlock_Phoenix_XK-1,25-2_1x02_P1.25mm_Horizontal"
    spec = block([RING], dx=1.27, drill=0.5, body={"x1": -2.5, "y1": -4.6, "x2": 3.77, "y2": 5.21},
                 name="TerminalBlock_1x02_P1.27mm_Horizontal")
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, spec, lines=(["XK 1,25/ 2", "1999001"],), part="1999001",
                            lib=_lib(TerminalBlock_Phoenix=[name]),
                            lands={f"TerminalBlock_Phoenix:{name}": _row(2, 1.25, drill=0.5, copper=0.9)})
    assert not ok and not run.fp and "another pitch" in st["tried"][-1], st["tried"]
    monkeypatch.setattr(L, "holes_agree", lambda a, b: (True, "agreed"))          # the name's pitch alone
    ok, st, run, _ = _adopt(tmp_path, monkeypatch, spec, lines=(["XK 1,25/ 2", "1999001"],), part="1999001",
                            lib=_lib(TerminalBlock_Phoenix=[name]),
                            lands={f"TerminalBlock_Phoenix:{name}": _row(2, 1.25, drill=0.5, copper=0.9)})
    assert not ok and not run.fp and "1.25 mm pitch, the read 1.27 mm" in st["tried"][-1], st["tried"]
