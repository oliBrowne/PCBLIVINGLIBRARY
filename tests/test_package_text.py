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
    assert P.land_shape("QFN-16-1EP_3x3mm_P0.5mm_EP1.45x1.45mm") is None and P.land_shape("TO-252-5_TabPin3") is None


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


# ---------------------------------------------------------------- a land built from the datasheet read (REL-2)
def _dim(x):
    return {"nom": x}


def _spec(name, kind, pins, w, l, span=None, ep=False):
    s = {"name": name, "package_type": kind, "pin_count": pins, "body_width": _dim(w), "body_length": _dim(l)}
    if span:
        s["lead_span"] = _dim(span)
    if ep:
        s["exposed_pad"] = {"length": _dim(1.7), "width": _dim(1.7)}
    return s


QFN16 = _spec("VQFN-16-1EP_3x3mm_P0.5mm_EP1.68x1.68mm", "qfn", 16, 3, 3, ep=True)
TSSOP16 = _spec("TSSOP-16_4.4x5mm_P0.65mm", "gullwing", 16, 4.4, 5, 6.4)
HTSSOP16 = _spec("HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3x3mm", "gullwing", 16, 4.4, 5, 6.4, ep=True)
SOIC14 = _spec("SOIC-14_3.9x8.7mm_P1.27mm", "gullwing", 14, 3.9, 8.65, 6)
SOP14 = _spec("SOP-14_5.3x10.2mm_P1.27mm", "gullwing", 14, 5.3, 10.2, 7.8)


def _reads(text, mpn, spec, **k):
    pages = [text] if isinstance(text, str) else list(text)
    return P.confirms_read([PAD + pages[0]] + pages[1:], mpn, P.read_shape(spec), **k)[0]


def test_a_read_of_one_of_the_sheets_packages_needs_the_sheet_to_give_it_to_this_number():
    two = "Available in 16-pin VQFN (RGT) and 16-pin TSSOP (PW)\n"
    assert not _reads(two + "Ordering: XYZ500RGT VQFN-16\nXYZ500PW TSSOP-16", "XYZ500PW", QFN16)
    assert _reads(two + "Ordering: XYZ500RGT VQFN-16\nXYZ500PW TSSOP-16", "XYZ500PW", TSSOP16)
    assert _reads(two + "Ordering: XYZ500RGT VQFN-16\nXYZ500PW TSSOP-16", "XYZ500RGT", QFN16)
    assert not _reads(two + "XYZ500PW buck converter", "XYZ500PW", QFN16)           # the sheet does not say which
    assert not _reads(two + "XYZ500PW buck converter", "XYZ500PW", TSSOP16)
    assert _reads("XYZ500PW buck converter in a 16-pin VQFN", "XYZ500PW", QFN16)    # one package only: evidence
    assert not _reads("XYZ500 buck converter in a 16-pin VQFN", "ABC700", QFN16)    # another part's sheet
    assert not _reads("XYZ500PW VQFN-20", "XYZ500PW", QFN16) and not _reads("XYZ500PW 16-pin VQFN 4 x 4 mm", "XYZ500PW", QFN16)
    apart = [PAD + "XYZ500PW buck converter\nin a 16-pin VQFN"]
    assert P.confirms_read(apart, "XYZ500PW", P.read_shape(QFN16))[0]
    assert not P.confirms_read(apart, "XYZ500PW", P.read_shape(QFN16), whole=False)[0]      # the pages not read may name another


def test_a_read_and_tis_rows():
    head = "D (SOIC, 14) 8.65mm x 6mm\nNS (SOP, 14) 10.2mm x 7.8mm\n"
    rows = "CD4066BM Obsolete Production SOIC (D) | 14 - - Call TI\nCD4066BNS Obsolete Production SOP (NS) | 14 - - Call TI"
    assert _reads(head + rows, "CD4066BM", SOIC14) and _reads(head + rows, "CD4066BNS", SOP14)
    assert not _reads(head + rows, "CD4066BM", SOP14) and not _reads(head + rows, "CD4066BNS", SOIC14)
    assert not _reads(rows, "CD4066BM", SOIC14)                       # no size anywhere: 3.9 or 5.3 mm is not said
    reel = "TPS26600PWPR Active Production HTSSOP (PWP) | 16 2000 | LARGE T&R\nTPS26600RHFR Active Production VQFN (RHF) | 24 3000"
    assert _reads(reel, "TPS26600PWP", HTSSOP16) and not _reads(reel, "TPS26600PWP", TSSOP16)       # its pad is said
    assert not _reads(reel, "TPS26600", HTSSOP16)                     # the base number comes in both
    assert not _reads("LM2576 regulator\nLM2576T TO-220 5\nLM2576S TO-263 5", "LM2576", _spec("TO-263-5", "gullwing", 5, 9, 10))


def test_a_letter_more_is_another_part():
    sot = _spec("SOT-23", "gullwing", 3, 1.3, 2.9, 2.4)
    assert not _reads("BC847BW SOT-23 3000", "BC847B", sot)
    assert not P._continues("BC847BW", "BC847B", "") and not P._continues("LM2576T", "LM2576", "LM2576T TO-220 (T) | 5")
    assert P._continues("CY14U256LA-BA35XI", "CY14U256LA-BA", "") and P._continues("AT24CS01-MAHM-T", "AT24CS01-MAHM", "")
    assert P._continues("AD5274BRMZ-100", "AD5274BRM", "") and not P._continues("2N7002ZT", "2N7002", "")


def test_an_ordering_key_and_a_headed_drawing():
    key = "AT24CS01-MAHM-T Tape and Reel\nSS = JEDEC SOIC\nX = TSSOP\nMA = UDFN\n8-lead UDFN, 8-lead TSSOP"
    dfn = _spec("DFN-8-1EP_3x2mm_P0.5mm_EP1.3x1.5mm", "qfn", 8, 2, 3, ep=True)
    assert _reads(key, "AT24CS01-MAHM", dfn) and not _reads(key, "AT24CS01-SSHM", dfn) and not _reads(key, "AT24CS01-XHM", dfn)
    lin = ("LTC4060EDHC and LTC4060EFE\nDHC Package\n16-Lead Plastic DFN (5mm x 3mm)\nFE Package\n16-Lead Plastic TSSOP (4.4mm)\n"
           "exposed pad")
    dhc = _spec("DFN-16-1EP_3x5mm_P0.5mm_EP1.65x4.4mm", "qfn", 16, 3, 5, ep=True)
    assert _reads(lin, "LTC4060EDHC", dhc) and not _reads(lin, "LTC4060EFE", dhc)
    ms = ("LTC3630EMSE#PBF 16-Lead Plastic MSOP\nLTC3630EMS#PBF 16-Lead Plastic MSOP\nMS Package\n16-Lead Plastic MSOP\n"
          "MSE Package\n16-Lead Plastic MSOP, Exposed Die Pad")
    flat = _spec("MSOP-16_3x4mm_P0.5mm", "gullwing", 16, 3, 4, 4.9)
    epad = _spec("MSOP-16-1EP_3x4mm_P0.5mm_EP1.65x2.85mm", "gullwing", 16, 3, 4, 4.9, ep=True)
    assert _reads(ms, "LTC3630EMS", flat) and _reads(ms, "LTC3630EMSE", epad)
    assert not _reads(ms, "LTC3630EMSE", flat) and not _reads(ms, "LTC3630EMS", epad)


def test_other_parts_packages_do_not_count_against_a_sheet():
    front = "LTC9999 gauge in a 6-Lead (2mm x 3mm) Plastic DFN\n"
    dfn = _spec("DFN-6-1EP_2x3mm_P0.5mm_EP1.65x1.35mm", "qfn", 6, 2, 3, ep=True)
    assert _reads([front, "Related Parts\nLTC1 charger MSOP-10\nLTC2 charger 14-Lead DFN"], "LTC9999", dfn)
    assert not _reads([front, "LTC9999 also in MSOP-10"], "LTC9999", dfn)
    assert _reads([front, "Soldering: 240 C for SSOP and SON"], "LTC9999", dfn)


# ---------------------------------------------------------------- package_unconfirmed on a land the read built
def _read_land(text, mpn, spec, line=None, row=None, maker="", **st):
    pars = [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Manufacturer", "value": maker}]
    item = {"parameters": pars, "folder": "Components/ICs", "description": ""}
    st = dict({"footprint": {"source": "datasheet:https://maker.example/ds.pdf"}, "symbol": {"source": "datasheet:x"},
               "verify": [], "tried": [], "read_package": P.read_shape(spec)}, **st)
    pages, was = [PAD + text], P.page_texts
    P.page_texts = lambda data, limit=80: (pages, True)
    try:
        return L.package_unconfirmed(st, item, dict({"mpn": mpn, "footprint": "QFN-16", "manufacturer": maker}, **(line or {})),
                                     row or {}, None, pdf=lambda: (b"%PDF", "ds.pdf"))
    finally:
        P.page_texts = was


BOTH = "Ordering: XYZ500RGT VQFN-16\nXYZ500PW TSSOP-16"


def test_a_read_land_the_bom_alone_chose_is_held():
    msg = _read_land(BOTH, "XYZ500PW", QFN16)
    assert msg and msg.startswith("package: only this BOM says which package XYZ500PW has") and "datasheet:" in msg, msg
    assert _read_land(BOTH, "XYZ500RGT", QFN16) is None
    dnp = _read_land(BOTH, "XYZ500PW", QFN16, row={"status": "dnp"})
    assert dnp and "do-not-populate" in dnp
    assert _read_land(BOTH, "XYZ500RGT", QFN16, row={"status": "dnp"}) is None       # its sheet says so all the same
    # the BOM names no package (nothing, or the part's own number): the read chose from the part number alone
    assert _read_land(BOTH, "XYZ500PW", QFN16, line={"footprint": ""}) is None
    assert _read_land("", "XYZ500PW", QFN16, line={"footprint": "ACME_XYZ500PW"}) is None
    assert _read_land("", "XYZ500PW", QFN16, line={"footprint": "", "description": "Buck converter, VQFN-16"})
    # a maker's land that replaced the standard land the BOM chose is still the BOM's choice
    was = {"source": "standard:Package_TO_SOT_SMD:SOT-23"}
    sot = _spec("SOT-23", "gullwing", 3, 1.3, 2.9, 2.4)
    assert _read_land("XYZ99W SC-70-3 3000", "XYZ99W", sot, line={"footprint": "SOT-23"}, maker_land_from=was)


def test_a_listing_or_the_part_numbers_code_confirms_a_read_land():
    q = {"src_package": "16-VFQFN Exposed Pad", "src_package_device": "16-VQFN (3x3)"}
    assert _read_land("", "XYZ500RGT", QFN16, row=q) is None
    assert _read_land("", "XYZ500RGT", QFN16, row=dict(q, src_package_device="16-VQFN (4x4)"))
    assert _read_land("", "XYZ500RGT", QFN16, row={"src_package": "16-VFQFN Exposed Pad"})      # 3 x 3 or 4 x 4 mm
    assert _read_land(BOTH, "XYZ500RGT", QFN16, row={"src_package": '16-TSSOP (0.173", 4.40mm Width)'})   # two sources disagree
    assert _read_land("", "XYZ500RGT", QFN16, row=dict(q, src_several="yes"))
    ti = "Texas Instruments"
    assert _read_land("", "TPS62130PWR", TSSOP16, line={"footprint": "TSSOP-16"}, maker=ti) is None
    assert _read_land("", "TPS62130PWR", QFN16, maker=ti)


def test_nxp_key_sot223_and_lfpak():
    """Right lands the maker's own sheet names were still held: their names had no reading here."""
    key = "MKL24Z32VLK4\n32-pin QFN (FM)\n64-pin LQFP (LH)\n80-pin LQFP (LK)\nLH = 64 LQFP (10 mm x 10 mm)\nLK = 80 LQFP (12 mm x 12 mm)"
    q80 = _spec("LQFP-80_12x12mm_P0.5mm", "qfp", 80, 12, 12, 14)
    q64 = _spec("LQFP-64_10x10mm_P0.5mm", "qfp", 64, 10, 10, 12)
    assert _reads(key, "MKL24Z32VLK4", q80) and not _reads(key, "MKL24Z32VLH4", q80) and not _reads(key, "MKL24Z32VLK4", q64)
    say = lambda text, mpn, land: P.confirms([PAD + text], mpn, land)[0]
    for land in ("SOT-223", "SOT-223-3_TabPin2"):
        assert say("ABC160A diode in a SOT223 (SC-73) package", "ABC160A", land)
        assert not say("ABC160A in SOT223 or TO252\nABC160A", "ABC160A", land) and not say("ABC160A in SOT223-5", "ABC160A", land)
        assert not say("ABC160A diode in a SOT89", "ABC160A", land)
    assert say("ABC5R2-60YL MOSFET in LFPAK56", "ABC5R2-60YL", "LFPAK56")
    for other in ("LFPAK33", "LFPAK56D", "LFPAK", "PowerPAK SO-8"):
        assert not say(f"ABC5R2-60YL MOSFET in {other}", "ABC5R2-60YL", "LFPAK56"), other
