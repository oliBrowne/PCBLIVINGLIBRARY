"""Hold wording that more than one module writes or matches, kept in one place.

A hold reason is written in one module and recognised in another (ds_route sorts a datasheet read's review lines into
hard holds and advice; the release check and change control filter their own reasons). When the recogniser copies the
words instead of naming them, rewording the writer quietly changes the decision: a hard hold becomes advice. So the
words live here, both sides name them, and this module imports nothing, so the lightest module (ds_route, imported for
token counts and page texts alone) can use it without loading the datasheet reader.

    python3 -m tests.run_all test_holds"""
import re

# a self-check line that is no longer advice (ds_route.SOFT_FAILED): the read's body is not the body its own name
# states, by more than a rounded name explains (over a quarter of the side and 0.5 mm): the pads are placed from it
TOO_FAR = "too far apart to build from"
# ... and one more: the name and the pin table both give an exposed pad the read left out
NO_EP = "the part would be built without its exposed pad"

# most of the read's matched numbers are not the dimension table's beside them (datasheet.table_check): a family sheet's
# table for another package, or a misread. The librarian releases no footprint on it that only a second read agreed with
TABLE_OFF = "another package's table, or a misread"

# a held change to a released part that no release check or --allow clears (`ecadlib part approve`): release_check,
# change_gate and change_cli write it, and each drops its own earlier one by this prefix before adding the new one
CHANGE_HOLD = "change control:"

# a symbol or footprint your assistant picked (choose_part over MCP): resolve.choose and a librarian re-run write it, a
# person's own pick of that half (release_check.clear_doubts) or their release ends it, and the AI hold reviewer never
# passes it (MCP test 2026-12-22: any candidate put on a held part released it, a 0402 resistor land on an inductor)
ASSISTANT_PICK = re.compile(r"your assistant picked the (symbol|footprint) ")

# what the librarian's last step (Run.finish_part) asks about the footprint beside a symbol that somebody picked: it is asked of that symbol, never
# of the released part that has another one (change_gate, librarian.pick_waits), and a footprint that a person picks answers it (resolve.choose)
PICK_ASKS = re.compile(r"footprint: the symbol picked \(.+\) is drawn for |package: the land built \(\S+\) is the one of \S+, a near match of .+ "
                       r"that somebody replaced by another symbol")
# ... and what is asked of any part whose sources name two packages: the footprint a person picks is the answer to it too
PACKAGE_ASKS = re.compile(r": check which package the \w+ has$")


def map_said(rec):
    """'pin map 1->2, 2->1' of a picked symbol's build record, "" for one with none."""
    pm = ", ".join(f"{a}->{b}" for a, b in (rec.get("pin_map") or {}).items())
    return f"pin map {pm}" if pm else ""


def assistant_pick(kind, rec):
    """The hold for one half (`rec`: its build record) an assistant picked."""
    pm = map_said(rec)
    return (f"your assistant picked the {kind} {rec.get('source')}{f' ({pm})' if pm else ''}, no person has: "
            "compare it with the datasheet")


# ---------------------------------------------------------------- reason codes
# Every coded reason keeps its words unchanged (what a person reads, what plan.json and the messages page store); the
# code rides along on the line itself (Reason, a str) from where it is raised to the code that decides on it in the same
# run. A code only ever adds a hold: a line coded as a hold is held whatever its words say, and a line with no code
# (read back from a file, or written by code not coded yet) is decided by its words as before. Codes are stable: never
# reuse or rename one; add a new one.
#   kind  hold    a failed check that can make the part wrong: held before anything is built (ds_route.hard_failures)
#         unsure  the PDF, or its drawing, may not be this part's: a person looks (librarian.UNSURE_READ)
#   also  this_part  ...and of those, the ones a person confirms, never the AI hold reviewer (librarian.NOT_THIS_PART)
#         pinout     the pins came from the maker's pin-out file (librarian.PINOUT_FILE)
CODES = {
    # datasheet route: the read against its own package name (datasheet.self_check / process)
    "ds.too_far": ("hold", (), "the read's body, pitch, span or pad is too far from what its own package name states"),
    "ds.no_exposed_pad": ("hold", (), "the name and the pin table both give an exposed pad the read left out"),
    # datasheet route: where the PDF came from (datasheet.Reader._result)
    "ds.sent_as_url": ("unsure", (), "the PDF was sent as a link, not downloaded and checked here"),
    "ds.web_search": ("unsure", ("this_part",), "the datasheet was found by a web search"),
    "ds.unnamed": ("unsure", ("this_part",), "the PDF does not seem to name the part"),
    "ds.other_maker": ("unsure", ("this_part",), "the datasheet read is another maker's"),
    "ds.assistant_pdf": ("unsure", ("this_part",), "the PDF was handed over by the assistant, from no link of the part's"),
    "ds.assistant_link": ("unsure", ("this_part",), "the datasheet link came from a BOM the assistant uploaded"),
    "ds.from_folder": ("unsure", (), "a family datasheet, or one named for another part, from the user's folder"),
    "ds.drawing_elsewhere": ("unsure", ("this_part",), "the package drawing came from another document"),
    "ds.no_drawing": ("unsure", ("this_part",), "the datasheet has no drawing of this package, only its number"),
    "ds.injection": ("unsure", ("this_part",), "the PDF holds instruction-like text (ignored)"),
    "ds.pinout_file": ("unsure", ("this_part", "pinout"), "the pins came from the maker's pin-out file"),
    # what the first or the second read says against itself, in its notes or its unresolved list (ds_route.read_doubt)
    "ds.read_doubted": ("unsure", ("this_part",), "a read says itself that the sheet, package or pins may not be this part's"),
    "ds.pads_doubted": ("unsure", ("this_part",), "a read says itself that it guessed or could not read the pads"),
    "ds.pins_doubted": ("unsure", ("this_part",), "a read says itself that it took the numbers or places of the pins for granted"),
    # cross-check (crosscheck.run, as the reader and the librarian report it)
    "xcheck.set_aside": ("unsure", ("this_part",), "the cross-check agreed once a difference was set aside"),
    "xcheck.disagreed": ("hold", (), "the cross-check disagreed: nothing was written"),
}
HARD = frozenset(c for c, (kind, _, _) in CODES.items() if kind == "hold")
UNSURE = frozenset(c for c, (kind, _, _) in CODES.items() if kind == "unsure")
THIS_PART = frozenset(c for c, (_, also, _) in CODES.items() if "this_part" in also)
PINOUT = frozenset(c for c, (_, also, _) in CODES.items() if "pinout" in also)
DOUBTED = frozenset(("ds.read_doubted", "ds.pads_doubted", "ds.pins_doubted"))      # (datasheet.doubt_line)


class Reason(str):
    """A review or hold line: its words, as before, plus .code (a key of CODES). Compares, hashes, prints and writes
    to JSON as the plain words; str(), slicing and formatting give plain words with no code (so a copy that was
    rebuilt is decided by its words, as an uncoded line)."""
    __slots__ = ("code",)

    def __new__(cls, text, code):
        if code not in CODES:
            raise ValueError(f"unknown hold code {code!r}")
        self = super().__new__(cls, text)
        self.code = code
        return self

    def __reduce__(self):                             # copy, deepcopy and pickle keep the code
        return Reason, (str(self), self.code)


def coded(code, text):
    """text as a Reason with this code (code None: text unchanged)."""
    return text if code is None else Reason(text, code)


def code_of(line):
    """The line's code, or None (plain words: a line read back from a file, or one not coded yet)."""
    return getattr(line, "code", None)
