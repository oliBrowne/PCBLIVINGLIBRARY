"""A datasheet that spells the part number only field by field (2026-12-07, the 1000-part run): a fuse series' sheet
never prints 0451002.MRL whole. It prints the series' part-numbering key, one line with a sample number set out in
fields ("0451  001.  M  R  L"), and a table of the ampere codes ("2.00 002. 125"). The name check (mentions_part) said
the PDF "doesn't mention 0451002.MRL", so a person had to confirm a read whose land the PDF's own printed numbers
already agreed with. Now such a key names the part (numbering_key), and only such a key: every case below that a wrong
PDF could show (another series, a code the document does not list, two fields that differ, a sample of another length
or form, a plain number as the code) stays unnamed. Plain functions (tests.run_all, no pytest).
    python3 -m tests.test_numbering_key_1207"""
from ecadlib import datasheet as D, librarian as L
from tests.fixtures_lite import lite
from tests.test_datasheet_reading_1019 import _placed_pdf

HEAD = ("Surface Mount Fuses > Very Fast-Acting > 451/453 Series\n"
        "Description: a very small, square surface mount fuse for secondary circuit protection in space-constrained boards.\n")
TABLE = ("Electrical Characteristics\nAmpere Rating (A) Amp Code Max Voltage Rating (V)\n"
         "1.00 001. 125\n2.00 002. 125\n3.00 003. 125\n")
KEY = "0451       001.   M     R    L"
NUMBERING = ("Part Numbering System\n" + KEY + "\nSeries\nAmp Code: refer to the Amp Code column of the electrical "
             "characteristics table\nQuantity Code M = 1000\nPackaging Code R = tape and reel\nL = lead-free\n")
PAGES = [HEAD + TABLE, NUMBERING]
FUSE = "0451002.MRL"


def _with_key(key, table=TABLE):
    return [HEAD + table, NUMBERING.replace(KEY, key)]


def test_a_part_numbering_key_names_the_part_the_datasheet_never_prints_whole():
    assert FUSE.replace(".", "") not in "".join(PAGES).replace(" ", "").replace(".", "")      # never printed whole
    assert D.mentions_part(PAGES, FUSE) is True
    assert D.numbering_key(PAGES, FUSE) == ("0451 001. M R L", "002.")
    assert D.mentions_part(PAGES, "0451003.MRL") is True                # every code the document lists
    assert D.mentions_part([p.lower() for p in PAGES], FUSE.lower()) is True
    assert D.mentions_part([HEAD + TABLE], FUSE) is False, "the table of codes alone names no part"
    assert D.mentions_part([HEAD, NUMBERING], FUSE) is False, "the key alone names its sample, not this part"
    # the sample itself is printed (in fields): the name check always took it, with no key
    assert D.mentions_part(PAGES, "0451001.MRL") is True and D.numbering_key(PAGES, "0451001.MRL") is None


def test_another_makers_ordering_key_is_read_the_same_way():
    """A tantalum capacitor's sheet: "293D 107 X9 010 D 2WE3" with the reel codes listed apart."""
    pages = ["Solid Tantalum Chip Capacitors, Standard Industrial Grade\nORDERING INFORMATION\n293D 107 X9 010 D 2WE3\n"
             "TYPE CAPACITANCE TOLERANCE DC VOLTAGE RATING CASE CODE TERMINATION AND PACKAGING\n"
             "2TE3 : matte tin, 7 in reel\n2WE3 : matte tin, 13 in reel\n"]
    assert D.numbering_key(pages, "293D107X9010D2TE3") == ("293D 107 X9 010 D 2WE3", "2TE3")
    assert D.numbering_key(pages, "293D226X9010D2TE3") is None          # two fields differ: the key says nothing
    assert D.numbering_key(pages, "293D107X9010D2XE3") is None          # a reel code the document does not list


def test_a_key_of_another_series_never_names_the_part():
    for series in ("0452", "0453", "0154", "0461", "1451", "045"):
        assert D.mentions_part(_with_key(KEY.replace("0451", series)), FUSE) is False, series
        assert D.numbering_key(_with_key(KEY.replace("0451", series)), FUSE) is None, series
    # the first field is the series, whole: a longer or shorter start is another series' key
    assert D.numbering_key(_with_key("045 1001. M R L"), FUSE) is None
    assert D.numbering_key(_with_key("04 51001. M R L"), FUSE) is None


def test_a_code_the_document_does_not_list_never_names_the_part():
    assert D.mentions_part(_with_key(KEY, TABLE.replace("2.00 002. 125\n", "")), FUSE) is False
    for row in ("2.00 1002. 125", "2.00 002.5 125", "2.00 0002. 125", "2.00 A002. 125", "2.00 002.A 125",
                "2.00 002 . 125", "2.00 002 125", "2.00 002, 125", "2.00 0 02. 125"):
        pages = _with_key(KEY, TABLE.replace("2.00 002. 125", row))
        assert D.mentions_part(pages, FUSE) is False, row
    # the key's own line does not list a code: a line that holds both is one line
    assert D.numbering_key([HEAD, "Part Numbering System\n0451 001. M R L\n"], "0451001.MRL") is None


def test_two_fields_that_differ_never_name_the_part():
    for key in ("0451 001. N R L", "0451 001. M T L", "0451 001. M R F", "0451 001. M RL X", "0451 003. X R L"):
        assert D.mentions_part(_with_key(key), FUSE) is False, key
        assert D.numbering_key(_with_key(key), FUSE) is None, key


def test_a_sample_of_another_length_or_form_never_names_the_part():
    # a field more (0154 001. D R T L for 0154002.DRT), a field less, a code of another length
    assert D.mentions_part(_with_key("0154     001.  D  R  T  L"), "0154002.DRT") is False
    for key in ("0451 001. M R", "0451 001. M R L L", "0451 01. M R L", "0451 0001. M R L", "0451 001. MR L T"):
        assert D.mentions_part(_with_key(key), FUSE) is False, key
    # digit for digit, letter for letter, the same punctuation: 01.5 or 2R5 is no code of a "001." key
    table = TABLE + "1.50 01.5 125\n2.50 02.5 125\n2.50 2R5. 125\n2.00 002- 125\n"
    for part in ("045101.5MRL", "045102.5MRL", "04512R5.MRL", "0451002-MRL"):
        assert D.mentions_part(_with_key(KEY, table), part) is False, part
        assert D.numbering_key(_with_key(KEY, table), part) is None, part


def test_a_plain_number_or_a_word_as_the_code_never_names_the_part():
    """ "002", "100" or "TR" is in any datasheet's text: only a code that reads as one (002., 2R5, 4K7) is looked for."""
    table = TABLE.replace("001.", "001").replace("002.", "002").replace("003.", "003")
    assert D.mentions_part(_with_key("0451 001 M R L", table), "0451002MRL") is False
    assert D.numbering_key(_with_key("0451 001 M R L", table), "0451002MRL") is None
    words = [HEAD + "Packaging codes\nBLK bulk\nTRA tape and reel\n", "Ordering key\nAB1234 BLK XY\n"]
    assert D.numbering_key(words, "AB1234TRAXY") is None
    short = [HEAD + "Codes\n2. first\n3. second\n4K third\n", "Ordering key\nAB1234 1. XYZ\nAB1234 2K XYZ\n"]
    assert D.numbering_key(short, "AB12342.XYZ") is None and D.numbering_key(short, "AB12344KXYZ") is None


def test_a_first_field_that_is_no_series_never_names_the_part():
    table = TABLE
    assert D.numbering_key([HEAD + table, "Part Numbering System\nF45 001. M R L\n"], "F45002.MRL") is None      # 3 characters
    assert D.numbering_key([HEAD + table, "Part Numbering System\nNANO 001. M R L\n"], "NANO002.MRL") is None    # no digit
    assert D.numbering_key([HEAD + table, "Part Numbering System\nA-51 001. M R L\n"], "A-51002.MRL") is None  # 3 letters and digits
    assert D.numbering_key([HEAD + table, "Part Numbering System\nA451 001. M R L\n"], "A451002.MRL") == ("A451 001. M R L", "002.")
    assert D.numbering_key([HEAD + table, "Part Numbering System\n0451 001.MRL\n"], FUSE) is None                # two fields: no key


def test_a_key_over_several_lines_or_inside_a_sentence_never_names_the_part():
    assert D.mentions_part(_with_key("0451\n001.\nM\nR\nL"), FUSE) is False
    assert D.mentions_part(_with_key("0451 001.\nM R L"), FUSE) is False
    assert D.mentions_part(_with_key("Order 0451 001. M R L from stock"), FUSE) is False
    assert D.mentions_part(_with_key("0451 001. M R L is a sample part number"), FUSE) is False


def test_a_running_header_and_a_whole_number_search_never_use_the_key():
    assert D.mentions_part(PAGES, FUSE, short=True) is False
    assert not D.mentions_part(PAGES, FUSE, whole=True)


def test_what_cannot_be_told_stays_untold_and_odd_input_never_raises():
    assert D.mentions_part([KEY + "\n002.\n"], FUSE) is None             # too little text to tell by: never a yes
    assert D.mentions_part(PAGES, "MRL") is None and D.mentions_part(PAGES, "") is None
    for texts in (None, [], [None, ""], ["\n\n", None], PAGES):
        for mpn in (None, "", "0451", "0451 002.MRL", "0451002.MRL\n", 451002, FUSE + "/X"):
            D.numbering_key(texts, mpn)
            D.mentions_part(texts, mpn)
    assert D.numbering_key(PAGES, "0451 002.MRL") is None                # a part number with a space in it: not looked for


def _page(key, row="2.00 002. 125"):
    words = [(72, 720, "Surface Mount Fuses, Very Fast-Acting, 451/453 Series"),
             (72, 700, "A very small, square surface mount fuse for secondary circuit protection"),
             (72, 660, "Ampere Rating (A) Amp Code Max Voltage Rating (V)"), (72, 648, "1.00 001. 125"), (72, 636, row),
             (72, 600, "Part Numbering System"), (72, 580, key), (72, 560, "Series Amp Code Quantity Packaging Lead-free")]
    return _placed_pdf(words)


def test_a_saved_pdf_with_the_key_is_this_parts_and_one_with_another_key_is_not():
    """Reader._not_this_part is the test of a file taken on its name (<MPN>.pdf in the assistant's pdfs folder)."""
    assert D.Reader._not_this_part(_page(KEY), FUSE) is None
    assert D.Reader._not_this_part(_page(KEY.replace("0451", "0452")), FUSE) == ("unnamed", None)
    assert D.Reader._not_this_part(_page(KEY, "2.00 003. 125"), FUSE) == ("unnamed", None)
    assert D.Reader._not_this_part(_page("0154     001.  D  R  T  L"), "0154002.DRT") == ("unnamed", None)


@lite
def test_a_free_check_takes_the_saved_pdf_only_when_its_key_names_the_part(tmp_path):
    folder = tmp_path / "sheets"
    folder.mkdir()
    run = L.Run.__new__(L.Run)
    run._pdfs, run.http, run.reader, run.rules, run.out = None, None, None, {"datasheet": {"folder": str(folder)}}, tmp_path / "out"
    (folder / (FUSE + ".pdf")).write_bytes(_page(KEY.replace("0451", "0453")))
    assert run.own_pdf(FUSE) == (None, None)
    (folder / (FUSE + ".pdf")).write_bytes(_page(KEY))
    assert run.own_pdf(FUSE)[1] == FUSE + ".pdf in the datasheet folder"


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_numbering_key_1207"]))
