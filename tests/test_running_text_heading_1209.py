"""A datasheet refused as a notice (2026-12-09: TDK InvenSense's ICM-42688-P datasheet was refused 'the PDF opens as
"Process Change", not a datasheet'). Its first page opens "ICM-42688-P Datasheet" and then carries a legal sentence
that wraps so that one text line reads "specified Product / Process Change Notification Method": the rest of a running
sentence, not a heading. A line that goes on with the sentence of the line before it (it starts with a lower-case
letter, after a line of running text cut off mid-sentence) is no heading; a real notice's title still is.
The texts are SYNTHETIC, written in the shape pypdf gives the real first pages.
Plain functions, no pytest needed: python3 -m tests.run_all test_running_text_heading_1209"""
from ecadlib import datasheet as D

# the shape of the ICM-42688-P first page (the sentence is reworded; the wrap is the real one's)
WRAPPED = (" TESTPART-42 Datasheet \nHigh Precision 6-Axis Motion Sensor \n \n"
           "Example Inc. reserves the right to change specifications \nand information herein without notice unless the "
           "product \nis in mass production and the datasheet has been \ndesignated by Example in writing as subject to a \n"
           "specified Product / Process Change Notification Method \nregulation. \nExample Inc., 1 Example Drive \n")
RULES = (D.OTHER_DOC, D.NOTICE, D.NEVER_DATASHEET)


def test_a_line_that_goes_on_with_a_running_sentence_is_no_heading():
    for rx in RULES:
        assert D.not_a_datasheet([WRAPPED, "page 2"], rx) is None, rx.pattern[:40]
    assert D.a_notice([WRAPPED]) is None
    # the same for any phrase of the rule, wherever the sentence breaks
    for line in ("notification of changes in writing", "product discontinuation notice is given", "change notification",
                 "user guide of the evaluation board", "process change notice method"):
        first = f"TESTPART Datasheet\nThe maker keeps the right to change this document subject to the \n{line} \nFeatures"
        assert D.not_a_datasheet([first]) is None, line


def test_a_notice_s_own_title_is_still_a_heading():
    for first in (
            # Abracon's real notice opens so (ASTMHTFL-25.000MHZ-AK-E-T, an EOL notice)
            "  Engineering/Process Change Notice \n \nForm #7020 | Rev. G | Effective: 02/22/2021 |   Page 1 of 1 \n",
            "Product Change Notification PCN-2023-118\nAffected parts: TESTPART",
            "PRODUCT CHANGE NOTICE\nTESTPART assembly site transfer",
            # a title in lower case is a heading when the line before it is no running sentence cut off: a blank line,
            # a name or a short line, a sentence ended, a salutation
            "Example Corp\nproduct change notification\nAffected parts",
            "Example Semiconductor Corporation\nprocess change notice\nTESTPART",
            " \nproduct change notification\nTESTPART",
            "This notice is sent to every customer of the part.\nprocess change notification\nTESTPART",
            "Dear Valued Customer,\nthis is a product change notice\nTESTPART",
            "Dear valued customer\nproduct change notice"):
        for rx in RULES:
            assert D.not_a_datasheet([first, "page 2"], rx), (first, rx.pattern[:40])
        assert D.a_notice([first]), first
    # the first line has no line before it: a lower-case title there is a heading
    assert D.not_a_datasheet(["process change notification\nTESTPART"])
    # a sentence that runs on into an upper-case line: that line is still judged as a heading (it may be a title)
    assert D.not_a_datasheet(["TESTPART Datasheet\nInformation herein is subject to a\nProduct Change Notification\n"])


def test_the_banners_and_pointers_stay_as_they_were():
    for first in ("MAX1234\nEvaluation Kit Available\nGeneral Description",
                  "LM1234\nSee application note AN-1 for the layout\nFeatures", "END OF LIFE\nLM9999 amplifier\nFeatures"):
        assert D.not_a_datasheet([first]) is None, first
    assert D.not_a_datasheet(["  AOS Green Policy  \nAs a responsible global citizen"], D.NEVER_DATASHEET)
    assert D.not_a_datasheet([]) is None and D.not_a_datasheet([""]) is None and D.not_a_datasheet([None]) is None
    assert D.not_a_datasheet(["\n\n\n"]) is None
