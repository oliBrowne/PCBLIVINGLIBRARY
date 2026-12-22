"""A package only the BOM names is held (Oliver 12-06) until something that has not read the BOM says the same. The part's
own datasheet is such a source when its text lists this very part number with the package built, size variant included
(ecadlib.package_text). Everything a text leaves open stays held. Plain functions, no pytest needed:
python3 -m tests.run_all test_package_text"""
from ecadlib import librarian as L
from ecadlib import package_text as P

PAD = "Absolute maximum ratings and electrical characteristics at 25 C ambient unless noted otherwise.\n" * 4
SOIC8, SOIC8W = "SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-8_5.3x5.3mm_P1.27mm"


def _ok(text, mpn, built, **k):
    pages = [text] if isinstance(text, str) else list(text)
    return P.confirms([PAD + pages[0]] + pages[1:], mpn, built, **k)[0]


def test_an_ordering_row_with_this_part_number_confirms():
    row = "NCP662SQ15T1G 1.5 LGY SC-82AB 3,000 Units\nNCP662SQ18T1G 1.8 LGZ SC\u221282AB 3,000 Units"
    assert _ok(row, "NCP662SQ15", "SC-82AB") and _ok(row, "NCP662SQ18", "SC-82AB")
    assert not _ok(row, "NCP662SQ15", "SOT-343_SC-70-4") and not _ok(row, "NCP662SQ15", "SOT-23")
    assert not _ok(row, "NCP662SQ33", "SC-82AB")                      # another version's rows
    assert _ok("B130LAW-7-F SOD-123 3000/Tape & Reel", "B130LAW-7-F", "D_SOD-123")
    assert _ok("MBRS340T3G SMC 2,500 / Tape & Reel", "MBRS340", "D_SMC")
    assert _ok("BSS84P PG-SOT-23 H6327:3000pcs/r.", "BSS84PH6327XTSA2", "SOT-23", three=True)


def test_the_boms_wrong_package_stays_held():
    for built in ("D_SOD-323", "D_SOD-123F", "D_SOD-323F", "D_SOD-523", "D_SMA", "SOT-23"):
        assert not _ok("B130LAW-7-F SOD-123 3000/Tape & Reel", "B130LAW-7-F", built, diode=True), built
    fa = "SS34FA SOD-123FA 3000 Units / Tape & Reel"
    for built in ("D_SMC", "D_SMA", "D_SOD-123", "D_SOD-123F"):
        assert not _ok(fa, "SS34FA", built), built
    assert not _ok("0468003.NR 1206 fuse 3 A\nCase 0603", "0468003.NR", "Fuse_0603_1608Metric")   # chip sizes: never read
    for right, others in (("SMA", "D_SMB D_SMC D_SMF"), ("SMB", "D_SMA D_SMC"), ("DO-214AB", "D_SMA D_SMB")):
        for built in others.split():
            assert not _ok(f"SS14X {right} 1800 Tape", "SS14X", built), (right, built)


def test_the_size_variant_must_be_said():
    assert not _ok("XY1234Z SOT-23 3000", "XY1234Z", "SOT-23-5") and not _ok("XY1234Z SOT-23 3000", "XY1234Z", "SOT-23")
    assert _ok("XY1234Z SOT-23 (DBV) | 5 3000", "XY1234Z", "SOT-23-5")
    assert not _ok("XY1234Z TSOT23-5 3000", "XY1234Z", "SOT-23-5") and _ok("XY1234Z TSOT23-5 3000", "XY1234Z", "TSOT-23-5")
    assert _ok("XY1234Z SOT-23 3000", "XY1234Z", "SOT-23", three=True)
    assert not _ok("XY1234Z SOT-23 3000\nDual in a 6-lead body", "XY1234Z", "SOT-23", three=True)
    assert not _ok("XY1234Z SOIC-8 2500", "XY1234Z", SOIC8) and not _ok("XY1234Z SOIC-8 2500", "XY1234Z", SOIC8W)
    assert _ok("SOIC-8 150-mil 16M-bit XY1234Z", "XY1234Z", SOIC8)
    assert not _ok("SOIC-8 208-mil 16M-bit XY1234Z", "XY1234Z", SOIC8)
    assert _ok("XY1234Z SOIC (8) 4.90 mm x 3.91 mm", "XY1234Z", SOIC8)
    assert not _ok("XY1234Z SOIC (8) 4.90 mm x 3.91 mm", "XY1234Z", "SOP-8_3.76x4.96mm_P1.27mm")   # KiCad's near twin
    assert _ok("XY1234Z MSOP-8 2500", "XY1234Z", "MSOP-8_3x3mm_P0.65mm")           # JEDEC gives it one body
    assert not _ok("XY1234Z VSSOP-8 2500", "XY1234Z", "MSOP-8_3x3mm_P0.65mm")      # 3 x 3 or 2.3 x 2 mm
    assert not _ok("XY1234Z TSSOP-20 2500", "XY1234Z", "TSSOP-20_4.4x6.5mm_P0.65mm")   # or 4.4 x 5 mm at 0.5 mm
    assert _ok("XY1234Z 48-lead LQFP 7 x 7 mm", "XY1234Z", "LQFP-48_7x7mm_P0.5mm")
    assert not _ok("XY1234Z TO-252-5", "XY1234Z", "TO-252-2") and not _ok("XY1234Z TO-263 (5 leads)", "XY1234Z", "TO-263-2")


def test_an_exposed_pad_is_never_a_plain_land():
    for t in ("XY1234Z HTSSOP (PWP) | 14 2000", "XY1234Z TSSOP-14-EP 5 x 4.4 mm", "XY1234Z TSSOP14E 5 x 4.4 mm",
              "XY1234Z 14-lead TSSOP 4.4 x 5 mm\nThe exposed pad (pin 15) is GND."):
        assert not _ok(t, "XY1234Z", "TSSOP-14_4.4x5mm_P0.65mm"), t
    assert _ok("XY1234Z 14-lead TSSOP 4.4 x 5 mm", "XY1234Z", "TSSOP-14_4.4x5mm_P0.65mm")
    assert P.land_shape("SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm") is None      # the pad's size is not in such texts
    assert P.land_shape("QFN-16-1EP_3x3mm_P0.5mm_EP1.45x1.45mm") is None and P.land_shape("SOT-223-3_TabPin2") is None


def test_the_whole_document_counts_only_when_it_names_one_package():
    one = "BAV300 to BAV303 switching diodes\nCase: MicroMELF"
    assert _ok(one, "BAV300", "D_MicroMELF") and not _ok(one, "BAV300", "D_MiniMELF") and not _ok(one, "BAV300", "D_MELF")
    assert not _ok(one, "BAV200", "D_MicroMELF")                       # does not print this part number
    assert not _ok(one, "BAV300", "D_MicroMELF", whole=False)          # pages not read may name another
    assert not _ok(one + "\nalso in SOD-80", "BAV300", "D_MicroMELF")
    assert not _ok(one + "\nalso in DFN1006", "BAV300", "D_MicroMELF")
    # the package named once, deep in the text, is as likely another part's ('use a SOT-23 regulator')
    assert not _ok(["XY1234Z regulator", "", "small SOT-23-5 pass device"], "XY1234Z", "SOT-23-5")


def test_a_line_about_another_part_or_two_packages_confirms_nothing():
    assert not _ok("BC847B SOT-23 3000", "BC847BW", "SOT-23", three=True)
    assert not _ok("BC847B, BC847BW SOT-323", "BC847B", "SOT-323_SC-70", three=True)
    assert not _ok("BC847B SOT-23\nBC847B in SOT-323 on request", "BC847B", "SOT-23", three=True)
    assert not _ok("PN2222ATA PN2222A TO-92 3L Ammo", "PN2222ATA", "TO-92_Inline", three=True)      # bent leads
    assert _ok("PN2222ABU PN2222A TO-92 3L Bulk", "PN2222ABU", "TO-92_Inline", three=True)
    assert not P.confirms(["B130LAW SOD-123"], "B130LAW", "D_SOD-123")[0]                            # a scan's few words


def _hold(mpn, built, pdf, row=None, **line):
    item = {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}], "folder": "Components/Diodes"}
    st = {"footprint": {"source": f"standard:Diode_SMD:{built}"}, "symbol": {"source": "standard:X"}, "verify": [], "tried": []}
    return L.package_unconfirmed(st, item, dict({"mpn": mpn, "footprint": built}, **line), row or {}, "D", pdf=pdf), st


def test_the_librarian_asks_the_datasheet_last_and_says_what_it_found():
    text, asked, real = PAD + "B130LAW-7-F SOD-123 3000/Tape & Reel", [], P.page_texts
    pdf = lambda: (asked.append(1), (b"%PDF-", "https://maker/b130law.pdf"))[1]
    P.page_texts = lambda data, limit=0: ([text], True)
    try:
        note, st = _hold("B130LAW-7-F", "D_SOD-123", pdf)
        assert note is None and "confirmed by the datasheet's own text: page 1" in st["tried"][0]
        note, st = _hold("B130LAW-7-F", "D_SOD-323", pdf)              # 12-06: the BOM was wrong about its own part
        assert note.startswith("package: only this BOM") and "not confirmed" in st["tried"][0]
        n = len(asked)
        assert _hold("B130LAW-7-F", "D_SOD-123", pdf, row={"src_package": "SOD-123", "src_several": "yes"})[0]
        assert _hold("B130LAW-7-F", "D_SOD-123", pdf, row={"status": "dnp"})[0]
        assert _hold("B130LAW-7-F", "D_SOD-123", pdf, row={"src_package": "SMA"})[0]    # the listing says another one
        assert _hold("B130LAW-7-F", "D_0603_1608Metric", pdf)[0]
        assert len(asked) == n                                         # none of these asks for the PDF
        assert _hold("B130LAW-7-F", "D_SOD-123", None)[0] and _hold("B130LAW-7-F", "D_SOD-123", lambda: (None, None))[0]
        assert _hold("B130LAW-7-F", "D_SOD-123", lambda: 1 / 0)[0]     # a failed fetch holds the part, never the run
    finally:
        P.page_texts = real


def test_reads_a_pdfs_text():
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length 48 >>\nstream\nBT /F1 12 Tf 20 100 Td (B130LAW SOD-123) Tj ET  \nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % x
    texts, whole = P.page_texts(out)
    assert whole and "B130LAW SOD-123" in texts[0]
    assert P.page_texts(b"not a pdf") == ([], False)
