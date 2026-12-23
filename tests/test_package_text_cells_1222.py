"""PR 467, 2026-12-22: PDF text that comes out one cell to a line. Which cell belongs to the part's row is then not certain, so such
text confirms nothing (ecadlib.package_text reads one printed line as a row).
No pytest needed: python3 -m tests.run_all test_package_text_cells_1222"""
from ecadlib import package_text as P

FILL = "Absolute maximum ratings and electrical characteristics at 25 C ambient unless noted otherwise.\n" * 4
SAYS = ("The ABC123 is available in a SOT-23-5 package\n", "SOT-23-5 package outline\n")
HEADS = ("Device\nPackage\nShipping\n", "Order Number\nPackage\nShipping\n", "Part No.\nPackage\nQty\n", "Product\nMarking\nReel\n",
         "Model Package Packing\n", "P/N Package\n", "Model\nPackage\nPacking\n", "P/N\nPackage\n", "Ordering information\n", "")
WORDS = ("CPH5", "VML0806", "EFCP1313", "PLP1616-5")


def _ok(text, mpn="ABC123DBVR", land="SOT-23-5"):
    return P.confirms(["ABC123 low dropout regulator\n" + FILL + text], mpn, land)[0]


def _held(layouts, words=WORDS, heads=HEADS):
    wrong = [(says, head, cells, w) for says in SAYS for head in heads for cells in layouts for w in words if _ok(f"{says}{head}{cells % w}\n")]
    assert not wrong, (len(wrong), wrong[:5])


def test_a_strange_cell_behind_the_number_holds():
    _held(("ABC123DBVR\n%s\n3000", "ABC123DBVR\n%s 3000", "ABC123DBVR\n%s 3000 / Tape & Reel", "ABC123DBVR\n\n%s\n3000", "ABC123DBVR\n3000\n%s",
           "ABC123DBVR\nActive\n3000\n-40 to 125\n%s", "ABC123DBVR 3000\n%s", "ABC123DBVR\n%s"))


def test_a_strange_cell_before_the_number_holds():
    _held(("%s\nABC123DBVR\n3000", "3000\n%s\nABC123DBVR", "%s\n3000\nABC123DBVR", "ABC123DCKR\n%s\nABC123DBVR\nSOT-23-5"))


def test_a_table_by_columns_holds():
    _held(("ABC123DBVR\nABC123DBVT\nABC123DCKR\nSOT-23-5\nSOT-23-5\n%s\n3000\n250\n3000", "ABC123DCKR\nABC123DBVR\nSOT-23-5\n%s\n3000\n3000",
           "%s\nSOT-23-5\nABC123DBVR\nABC123DCKR", "ABC123DCKR\nABC123DBVR\nABC123DBVT\nPackage\n%s\nSOT-23-5\nSOT-23-5",
           "ABC123DBVR ABC123DCKR\n%s SOT-23-5\n3000 3000"))


def test_a_name_in_small_letters_holds_in_a_table():
    _held(("ABC123DBVR\n%s\n3000", "%s\nABC123DBVR\n3000"), ("Flatpack", "Zorg", "MicroLead"))
