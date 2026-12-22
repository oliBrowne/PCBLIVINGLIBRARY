"""PR 467, review of 2026-12-22: a sentence is no ordering row, a package that another component comes in is not this part's, and a
package this part comes in that no table knows is another package (ecadlib.package_text). Plain functions, no pytest needed:
python3 -m tests.run_all test_package_text_prose_1222"""
from ecadlib import package_text as P

PAD = "Absolute maximum ratings and electrical characteristics at 25 C ambient unless noted otherwise.\n" * 4
S6, S5, S8 = "SOT-23-6", "SOT-23-5", "SOIC-8_3.9x4.9mm_P1.27mm"


def _ok(text, mpn="ABC1234", land=S6, **k):
    pages = [text] if isinstance(text, str) else list(text)
    return P.confirms([pages[0] + "\n" + PAD] + pages[1:], mpn, land, **k)[0]


def test_another_components_package_is_not_this_parts():
    head = "ABC1234 Boost Controller\nThe ABC1234 comes in a small package.\n"
    for x in ("Use an external N-channel MOSFET in a SOT-23-6 package.", "Use an external N-channel MOSFET in a\nSOT-23-6 package.",
              "Use an external N-channel MOSFET in a small\nSOT-23-6\npackage.", "Q1 is available in a SOT-23-6 package.",
              "A Schottky diode in a SOT-23-6 package is recommended.", "The inductor and the transistor are offered in SOT-23-6.",
              "Recommended MOSFET\nPackage\nSOT-23-6", "External switch: SOT-23-6 package", "\u2022 Drives a MOSFET in SOT-23-6 package",
              "Q1 SOT-23-6", "PMOS SOT-23-6", "USE AN EXTERNAL MOSFET IN A SOT-23-6 PACKAGE", "Footprint for the load switch in a SOT-23-6 package",
              "The device pairs with a level shifter available in SOT-23-6", "Companion device available in SOT-23-6 package",
              "Choose a MOSFET with a low gate charge. It is available in a SOT-23-6 package.", "The Si3456 has a low charge.\nIt is available in a SOT-23-6 package.",
              "ABC1234 pass transistor in a SOT-23-6 package", "power switch in SOT-23-6 package is enough", "Suggested load switch\nPackage: SOT-23-6",
              "Table 3. Op amps\nPart Package\nSi2302 SOT-23-6", "A low charge MOSFET keeps losses low.\nThe device is offered in SOT-23-6."):
        assert not _ok(head + x), x
        assert not _ok([head + x, x]), x


def test_a_negated_package_is_not_this_parts():
    for x in ("The ABC1234 is not available in a SOT-23-6 package.", "ABC1234 is no longer offered in SOT-23-6", "Available in all packages except SOT-23-6",
              "The device cannot be supplied in a SOT-23-6 package", "Never available in SOT-23-6", "Available without SOT-23-6 package",
              "The SOT-23-6 package is discontinued", "The device was formerly available in SOT-23-6"):
        assert not _ok("ABC1234 Boost Controller\n" + x), x
        assert not _ok("ABC1234 Boost Controller\n" + x.replace("SOT-23-6", "\nSOT-23-6")), x


def test_a_sentence_is_no_ordering_row():
    for x in ("ABC1234 drives a MOSFET in a SOT-23-6 package", "ABC1234 is not available in SOT-23-6", "ABC1234 with MOSFET in SOT-23-6",
              "ABC1234 controls PMOS in SOT-23-6", "ABC1234 + external MOSFET, SOT-23-6", "ABC1234: no SOT-23-6 package",
              "ABC1234 except SOT-23-6", "ABC1234 DRIVES A MOSFET IN A SOT-23-6 PACKAGE", "ABC1234 evaluation board SOT-23-6",
              "ABC1234 pairs well SOT-23-6 switches", "The ABC1234 needs one\nABC1234 SOT-23-6 MOSFET"):
        assert not _ok(x), x
        assert not _ok(PAD + x + "\nABC1234 DW 3000"), x


def test_an_ordering_row_and_a_label_still_confirm():
    for x in ("ABC1234 SOT-23-6 3000 / Tape & Reel", "ABC1234 Active Production SOT-23 (DBV) | 6 3000 | LARGE T&R Yes NIPDAU Level-1-260C-UNLIM -40 to 125 PLJI",
              "ABC1234 LTGG 6-Lead Plastic SOT-23 -40\u00b0C to 125\u00b0C", "ABC1234 2.93 Push-Pull RESET ZK SOT-23-6",
              "ABC1234 Boost Controller\n\u2022 Available in a Tiny 6-Pin SOT-23 Package", "ABC1234 Boost Controller\nThe device is available in a SOT-23-6 package.",
              "ABC1234 Boost Controller\nPackage: SOT-23-6", "ABC1234 Boost Controller\nThe ABC1234 is housed in a space-saving\nSOT-23-6 package."):
        assert _ok(x), x


def test_a_package_no_table_knows_is_another_package():
    label = "ABC1234 Boost Controller\nSOT-23-6 package\n"
    assert _ok(label + "The ABC1234 comes in a small package.")
    for x in ("a 6-ball chip scale package", "a wafer level package", "a 0.8 mm x 1.2 mm chip-scale package", "bare die", "wafer form", "die form",
              "a 6-bump package", "a 6-bump\nultra small package", "an 8-pin leadless package", "a flip-chip package", "a 10-lead package",
              "the UMT6 package", "the MCPH6 package", "a USP-6C package", "tested die", "an 8-pin ceramic package", "chip scale"):
        assert not _ok(label + f"The ABC1234 comes in {x}."), x


def test_the_parts_own_row_with_an_unknown_package_word_is_not_its_siblings():
    sheet = ("MMBT2907A\nPNP Switching Transistor\nSOT-23 package\n" + PAD + "ORDERING INFORMATION\nPart Number Marking Package Quantity\n"
             "MMBT2907A-7 2F SOT-23 3000\nMMBT2907AMC-7 ZF %s 3000\n")
    assert P.confirms([sheet % "MCPH3"], "MMBT2907A-7", "SOT-23", three=True)[0]
    for name in ("MCPH3", "CPH3", "SSM", "VESM", "SMCP", "TSMT3", "USP-3", "S-MINI", "1.0 x 0.6 mm 3-land", ""):
        assert not P.confirms([sheet % name], "MMBT2907AMC-7", "SOT-23", three=True)[0], name


def test_a_transistors_own_words_are_no_other_component():
    ok = lambda t: P.confirms([t + "\n" + PAD], "Q1234", "SOT-23", three=True)[0]
    assert ok("Q1234 N-Channel MOSFET\n\u2022 Compact Industry Standard SOT-23 Surface Mount Package") and ok("Q1234 500 V MOSFET in SOT-23 package")
    assert not ok("Q1234 N-Channel MOSFET\nUse an external diode in a SOT-23 package") and not ok("Q1234 needs an external SOT-23 diode")


def test_the_parts_own_line_with_a_makers_package_code():
    for x in ("USP-6C", "CPH6", "MCPH6", "S-FLAT", "SNT-6A", "HVSOF6", "MicroPak"):
        assert not _ok(f"ABC1234 Boost Controller\nSOT-23-6\nABC1234 {x} 3000/Reel\nABC1235 SOT-23-6 3000/Reel"), x
