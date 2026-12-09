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
Offline: no network, no model.
    python3 -m tests.run_all test_tht_land_1209"""
from ecadlib import librarian as L
from tests import test_fix1026_rd as T
from tests.fixtures_lite import lite
from tests.test_tht_land_1207 import (K_PT35H, MC2, MKDS2, MKDS2_508, PHOENIX, PIN1, PT35H, QUIET, RING, ROW, SKIPPED,
                                      _Reader, _adopt, _lib, _mod, block)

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
    (its courtyard 0.5 mm past); its pitch is `holes` unless kw gives another."""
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
    for left in ("FK-", "FK" + chr(0x2011), "-"):
        assert lib.type_lands([[left, "MKDS 1,5/ 2", "1700000"]], "Phoenix Contact") == [], ascii(left)
    assert lib.type_lands([[f"FK{chr(0x2011)}MKDS 1,5/ 2 - 1700000"]], "Phoenix Contact") == []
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
    # the type's cell gives only the shorter name (the pitch wrapped before its dash, or set in a cell of its own):
    # no text can tell, the holes' pitch does
    for line in (["MKDS 1,5/ 2", ORDER], ["MKDS 1,5/ 2", "5,08", ORDER]):
        ok, st, run, _ = adopt(_read(5.08), line)
        assert not ok and not run.fp and st["footprint"] is None and "another pitch" in st["tried"][-1], st["tried"]
    # ... and a 5.00 mm part on that line is the 5.00 mm land's
    ok, st, run, _ = adopt(_read(5.0), ["MKDS 1,5/ 2", "1715022"])
    assert ok and run.fp[0][0] == f"kicad:TerminalBlock_Phoenix:{MKDS2}", st["tried"]
    # a read that gives a pitch its own holes do not have: not the land of either
    ok, st, run, _ = adopt(_read(5.08, pitch=5.0), [f"MKDS 1,5/ 2-5,08", ORDER])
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
def _pdf(items):
    """A one-page PDF whose text layer gives the characters of DASHES as themselves (a ToUnicode map: byte 0x80 + i
    is DASHES[i], every other byte itself); items (x, y, size, text)."""
    import io
    code = {c: 0x80 + i for i, c in enumerate(DASHES)}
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
             "pin_count missing: pin numbers not checked", "symbol: pins missing ['3'] (expected 1..3)")
SOME_PAGES = "only some pages were sent (pages 1-3 of 12): check nothing was missed"


@lite
def test_a_read_whose_values_have_no_source_confirms_no_land(tmp_path, monkeypatch):
    for note in NO_SOURCE:
        ok, st, run, _ = _adopt(tmp_path, monkeypatch, block([RING]), review=[note])
        assert not ok and not run.fp and st["footprint"] is None and "have no source" in st["tried"][-1], (note, st["tried"])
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
