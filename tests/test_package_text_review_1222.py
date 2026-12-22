"""Review of 2026-12-22: wrong lands the datasheet text confirmed that a person used to be asked about. Each group is one way
a text was read for more than it says; what is not plainly said is open, and open stays held (ecadlib.package_text).
Plain functions, no pytest needed: python3 -m tests.run_all test_package_text_review_1222"""
import time

from ecadlib import package_text as P
from ecadlib import stdparts as SP

PAD = "Absolute maximum ratings and electrical characteristics at 25 C ambient unless noted otherwise.\n" * 4
SOIC8, SOIC16, MSOP8 = "SOIC-8_3.9x4.9mm_P1.27mm", "SOIC-16_3.9x9.9mm_P1.27mm", "MSOP-8_3x3mm_P0.65mm"
DIODE = dict(diode=True, three=True)


def _pages(text, end):
    pages = [text] if isinstance(text, str) else list(text)
    return [pages[0] + "\n" + PAD] + pages[1:] if end else [PAD + pages[0]] + pages[1:]


def _ok(text, mpn, built, **k):
    """Confirmed for a KiCad land, wherever the text stands on its page (the title area or below it)?"""
    return any(P.confirms(_pages(text, end), mpn, built, **k)[0] for end in (True, False))


def _reads(text, mpn, land, **k):
    """The same for a read that found `land` (a KiCad name, or a footprint_gen spec)."""
    spec = SP.spec(land) if isinstance(land, str) else land
    return any(P.confirms_read(_pages(text, end), mpn, P.read_shape(spec), **k)[0] for end in (True, False))


def _spec(name, pins, w, l, span=None):
    s = {"name": name, "package_type": "gullwing", "pin_count": pins, "body_width": {"nom": w}, "body_length": {"nom": l}}
    return dict(s, lead_span={"nom": span}) if span else s


def test_a_body_is_taken_from_the_same_name_and_code_only():
    head = "D (SOIC, 16) 9.9 mm x 6 mm\nSOIC (16) 9.90 mm x 3.91 mm\nNS (SOP, 16) 10.2 mm x 7.8 mm\n"
    row = "AM26LS31CNSR Active Production SOP (NS) | 16 2000 | LARGE T&R"
    assert not _ok(head + row, "AM26LS31CNSR", SOIC16) and not _reads(head + row, "AM26LS31CNSR", SOIC16)
    assert _reads(head + row, "AM26LS31CNSR", _spec("SOP-16_5.3x10.2mm_P1.27mm", 16, 5.3, 10.2, span=7.8))
    assert not _ok("SOIC (8) 4.90 mm x 3.91 mm\nQ1234PS SOP (PS) | 8 2000", "Q1234PS", SOIC8)
    assert not _ok("Q1234Z SOIC-8 2500\nQ1234Y 8-lead SOIC 3.9 x 4.9 mm", "Q1234Z", SOIC8)


def test_a_lead_count_is_the_rows_own():
    text = "LMV324IPWR ACTIVE TSSOP PW 14 2000 Green (RoHS\nTSSOP (8) 4.40 mm x 3.00 mm\nLMV358IPWR ACTIVE TSSOP PW 8 2000 Green"
    assert not _ok(text, "LMV324IPWR", "TSSOP-8_4.4x3mm_P0.65mm") and not _reads(text, "LMV324IPWR", "TSSOP-8_4.4x3mm_P0.65mm")
    text = "LMV358ID ACTIVE SOIC D 8 75 Green (RoHS\n14-pin SOIC (14) 8.65 mm x 3.91 mm"
    assert not _ok(text, "LMV358ID", "SOIC-14_3.9x8.7mm_P1.27mm")
    assert not _ok("Q1234Z TSSOP 2000\n8-pin TSSOP 4.4 x 3 mm", "Q1234Z", "TSSOP-8_4.4x3mm_P0.65mm")
    assert _ok("TSSOP: PW (TSSOP, 14) 5 mm x 4.4 mm\nLMV324IPWR ACTIVE TSSOP PW 14 2000", "LMV324IPWR", "TSSOP-14_4.4x5mm_P0.65mm")


def test_a_size_the_text_leaves_out_is_open_when_kicad_has_two():
    row = "AD7616BSTZ -40°C to +125°C 80-Lead Low Profile Quad Flat Package [LQFP] ST-80-2"
    for land in ("LQFP-80_12x12mm_P0.5mm", "LQFP-80_14x14mm_P0.65mm"):
        assert not _reads(row, "AD7616BSTZ", land) and not _ok(row, "AD7616BSTZ", land), land
    assert _reads(row.replace("[LQFP]", "[LQFP] 14 mm x 14 mm"), "AD7616BSTZ", "LQFP-80_14x14mm_P0.65mm")
    assert not _reads("C8051F320-GQ 25 16k LQFP-32", "C8051F320-GQ", "LQFP-32_5x5mm_P0.5mm")
    for land in (SOIC8, "SOIC-8_5.3x5.3mm_P1.27mm", "SOIC-8_7.5x5.85mm_P1.27mm"):
        assert not _reads("IRF7341TRPBF MOSFET\nSO-8 package", "IRF7341TRPBF", land), land
    assert not _reads("LM393DR Active Production SOIC (D) | 8 2500", "LM393DR", "SOP-8_3.76x4.96mm_P1.27mm")
    assert not _ok("XYZ99 SSOP-16 2500", "XYZ99", "QSOP-16_3.9x4.9mm_P0.635mm")       # or 5.3 x 6.2 mm
    quad = dict(_spec("QFN-16-1EP_3x5mm_P0.5mm_EP1.65x3.65mm", 16, 3, 5), package_type="qfn", exposed_pad={"length": {"nom": 3}, "width": {"nom": 1}})
    row = "XYZ99 16-pin %s 3 mm x 5 mm\nExposed pad"
    assert _reads(row % "QFN", "XYZ99", quad) and not _reads(row % "DFN", "XYZ99", quad)
    # one land of that name and lead count: its size need not be said
    assert _reads("AD5274BRMZ-100 -40°C to +125°C 10-Lead MSOP RM-10 DED", "AD5274BRM", _spec("MSOP-10_3x3mm_P0.5mm", 10, 3, 3))
    assert not _reads("XYZ500PW buck converter in a 16-pin VQFN package", "XYZ500PW", "QFN-16-1EP_3x3mm_P0.5mm_EP1.45x1.45mm")


def test_a_pad_or_its_size_the_text_leaves_out_is_open():
    ep48, flat48 = "LQFP-48-1EP_7x7mm_P0.5mm_EP3.6x3.6mm", "LQFP-48_7x7mm_P0.5mm"
    row = "ADAU1702JSTZ 48-Lead LQFP 7 mm x 7 mm ST-48"
    assert not _reads(row, "ADAU1702JSTZ", ep48) and _reads(row, "ADAU1702JSTZ", flat48)
    soep = "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.62x3.51mm"
    assert not _reads("SI4401BDY-T1-E3 SO-8 4.9 x 3.9 mm", "SI4401BDY-T1-E3", soep)
    # KiCad has HTSSOP-16 with several pads: 'exposed pad' alone picks none of its lands
    two = [n for n in SP.packages() if n.startswith("HTSSOP-16-1EP_4.4x5mm_P0.65mm")]
    text = "TPS26600PWPR HTSSOP (PWP) | 16 2000\nPWP (HTSSOP, 16) 5 mm x 4.4 mm"
    assert two and not any(_ok(text, "TPS26600PWPR", n) for n in two)


def test_a_line_that_prints_another_part_confirms_nothing():
    for text in ("XYZ340 in SMC (DO-214AB)\nReplaces SS34", "XYZ340 Schottky SMC\nSimilar to SS34",
                 "Cross reference\nSS34 XYZ340 SMC", "Industry part  Recommended  Package\nXYZ340  SS34  SMC",
                 "ABC123 SMB\nCross reference: competitor SS34 SMC replaced by ABC123",
                 "SK34 SS34 SMC 3000", "SS34 equivalent in SMC"):
        assert not _ok(text, "SS34", "D_SMC", **DIODE) and not _reads(text, "SS34", "D_SMC"), text
    assert _ok("SS34 SMC 3000 / reel", "SS34", "D_SMC", **DIODE)
    assert _ok("SS32 THRU SS36 Schottky rectifiers\nCase: SMC\nSS34 40 V", "SS34", "D_SMC", **DIODE)
    # the marking on TI's rows is this part's own number, cut short
    assert _ok("PW (TSSOP, 14) 5 mm x 4.4 mm\nLMV324IPWR ACTIVE TSSOP PW 14 2000 Level-1-260C MV324I", "LMV324IPWR",
               "TSSOP-14_4.4x5mm_P0.65mm")


def test_the_whole_document_must_be_this_parts():
    one = "\nCase: SMC"
    assert _ok("SS34 Schottky rectifier" + one, "SS34", "D_SMC", **DIODE)
    assert not _ok("XYZ340 Schottky rectifier" + one + "\nSS34 40 V", "SS34", "D_SMC", **DIODE)
    assert not _ok("XYZ340 regulator" + one + "\n" + PAD * 3 + "D1 is an SS34", "SS34", "D_SMC", **DIODE)


def test_a_word_no_list_knows_beside_the_name_is_open():
    for x in ("SMA (Flat lead)", "SMA, flat leads", "Flat SMA", "SMA with flat leads", "SMA (FL)", "Low-profile SMA", "SMA low profile",
              "Compact SMA", "eSMA", "SMA-LP", "Ultra-thin SMA", "Zorg SMA", "SMA zorg"):
        for text in (f"SS34 {x} 3000 / reel", f"SS34 rectifier\nCase: {x}"):
            assert not _ok(text, "SS34", "D_SMA", **DIODE) and not _reads(text, "SS34", "D_SMA"), text
    for x in ("five-lead SOT-23", "SOT-23 five lead", "Six-lead SOT-23", "SOT-23 with 5 leads", "SOT-23 flat lead", "SOT-23, 5 terminals"):
        assert not _ok(f"Q1234Z {x} 3000", "Q1234Z", "SOT-23", three=True), x
    assert not _ok(["Q1234Z SOIC-8 EIAJ 2500", "SOIC-8 150 mil outline"], "Q1234Z", SOIC8)
    assert not _ok("Q1234Z SOIC-8 EIAJ 150 mil", "Q1234Z", SOIC8)
    for x in ("MSOP-8 with bottom heat sink", "MSOP-8 thermal slug", "MSOP-8 ePad", "MSOP-8 with heat spreader"):
        assert not _ok(f"Q1234Z {x} 2500", "Q1234Z", MSOP8), x
    assert not _ok("Q1234Z MSOP-8 2500\nBackside thermal tab must be soldered", "Q1234Z", MSOP8)
    assert _ok("SS34 SMA 3000 / Tape & Reel", "SS34", "D_SMA", **DIODE) and _ok("Q1234Z MSOP-8 2500", "Q1234Z", MSOP8)


def test_a_package_word_no_table_knows_is_another_package():
    for x in ("CFP15", "TSON-8", "SMini3", "USC", "PowerFLAT", "HSOF-8", "XQZ9"):
        for text in (f"Q1234Z in {x}\nQ1234 series: power as good as SMA", f"Q1234Z {x} package\nSMA package",
                     f"Q1234Z diode\nPackage: {x}\nCase: SMA"):
            assert not _ok(text, "Q1234Z", "D_SMA", **DIODE), text
    assert _ok("Q1234Z diode\nCase: SMA", "Q1234Z", "D_SMA", **DIODE)


def test_a_long_ordering_table_is_read_in_a_second():
    shape = P.read_shape(SP.spec(SOIC8))
    big = [PAD + "\n".join(f"ABC{i}D SOIC-8 (D) | 8 2500 tape" for i in range(4000))]
    wide = [PAD + "SOIC " * 400 + "\nABC12D SOIC-8", PAD + "8-lead " * 5000, PAD + "SOIC-8 " + "." * 100000]
    for pages in (big, wide):
        t = time.time()
        P.confirms_read(pages, "ABC12D", shape)
        P.confirms(pages, "ABC12D", SOIC8)
        assert time.time() - t < 3, time.time() - t            # (0.5 s here; quadratic before: 71 s and 31 s)


def test_sot223_of_five_leads_by_tis_row():
    spec = _spec("SOT-223-5_6.5x3.56mm_P1.5mm", 5, 3.56, 6.5)
    row = "LP38693MP-1.8/NOPB Active Production SOT-223 (NDC) | 5 1000 | SMALL T&R\nLP38693MP-1.8/NOPB SOT-223 NDC 5 1000 178.0 16.4"
    assert _reads(row, "LP38693MP-1.8", spec)
    assert not _ok(row, "LP38693MP-1.8", "SOT-223") and not _ok(row, "LP38693MP-1.8", "SOT-223-3_TabPin2")
    four = dict(spec, name="SOT-223", pin_count=4)
    assert not _reads(row, "LP38693MP-1.8", four)
    assert _reads("LM317DCYR Active Production SOT-223 (DCY) | 4 2500 | LARGE T&R", "LM317DCYR", four)
