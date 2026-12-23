"""A footprint a person picks for a released part and the BOM line contradicts waits as a held change with what the release
check asks of it. Approving that change answers it: the next librarian run asks the same words again and used to hold
the part just approved (audit 2026-12-21). Only what was shown with the change is answered, never a later question."""
from ecadlib import change_cli as CC, change_gate as CG, ledger as LG, librarian as L, release_check as RC, resolve as R
from tests.fixtures_lite import lite

ANN, BOB = "Ann Lee <ann@example.com>", "Bob Ray <bob@example.com>"
HEAD = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
LINE = "D1,1,RED,LED_0603_1608Metric,Hubei KENTO Elec,KT-0603R,LED red 0603\n"
STANDARD, PICKED = "standard:LED_SMD:LED_0603_1608Metric", "spec:LED_0805_2012Metric"
LOOK = "footprint: the land built is 0805 (LED_0805_2012Metric) but the BOM description says 0603"


class Lib:
    """One BOM line in a library folder, built with ecadlib's own lands only (no network), released by a person."""

    def __init__(self, d, approvers=1):
        self.d, self.lib, self.plan = d, d / "lib", d / "lib" / "plan.json"
        self.lib.mkdir()
        (self.lib / "ecadlib.toml").write_text(f"[change]\napprovers = {approvers}\n", encoding="utf-8")
        self.run(allow=("KT-0603R",), user=ANN, reason="package compared with the datasheet")
        assert self.now() == ("ready", STANDARD), self.part

    def run(self, line=LINE, **k):
        (self.d / "bom.csv").write_text(HEAD + line, encoding="utf-8")
        self.part, = L.run(self.d / "bom.csv", out=self.lib, sources=["standard"], offline=True, cache=self.d / "cache",
                           log=lambda *a, **k: None, **k)
        return self.part

    def now(self):
        self.part, = CC._load(self.plan)[1]
        return self.part["status"], self.part["source"]["footprint"]

    def pick(self, who=ANN):
        R.choose(self.plan, "KT-0603R", "footprint", PICKED, user=who, src=R.Sources(self.d / "cache", (), True))
        return CG.asked_of(LG.Ledger(self.lib).proposal("KT-0603R"))

    def approve(self, who=ANN):
        return CC.approve(self.plan, ["KT-0603R"], who=who, comment="an 0805 land on purpose")[0]


@lite
def test_an_approved_footprint_stays_released_on_the_next_run(tmp_path):
    lib = Lib(tmp_path)
    asked = lib.pick()
    assert lib.now() == ("ready", STANDARD), "the pick waits as a held change, the released land stays"
    assert len(asked) == 1 and asked[0].startswith(LOOK), asked
    assert lib.part["change"]["asked"] == asked          # the web page prints it beside its Approve button
    row = lib.approve()
    assert row["result"] == "released" and LOOK in row["warning"], row
    assert lib.now() == ("ready", PICKED), lib.part["hold_reasons"]
    for _ in range(2):
        lib.run()
        assert lib.now() == ("ready", PICKED), lib.part["hold_reasons"]
    last = RC.allow_events(lib.lib)["KT-0603R"]          # the ledger names who answered what, and why
    assert (last["by"], last["reason"], last["failures"]) == (ANN, "an 0805 land on purpose", [f"verify: {asked[0]}"]), last


@lite
def test_the_approval_answers_nothing_else(tmp_path):
    lib = Lib(tmp_path)
    lib.pick()
    lib.approve()
    lib.run(LINE.replace("LED red 0603", "LED red 1206"))        # another contradiction, of a line edited afterwards
    assert lib.part["status"] == "held" and any("1206" in h for h in lib.part["hold_reasons"]), lib.part["hold_reasons"]
    lib.run(LINE.replace("LED red 0603", "LED red 0805"))        # the line put right: nothing is asked any more
    assert lib.part["status"] == "ready", lib.part["hold_reasons"]
    assert not any("0603" in v or "1206" in v for v in lib.part["verify"]), lib.part["verify"]


@lite
def test_with_two_approvers_the_second_one_sees_and_answers_it(tmp_path):
    lib = Lib(tmp_path, approvers=2)
    if lib.part.get("change"):                                   # the first release itself waits for a second person here
        lib.approve(BOB)
    asked = lib.pick()                                           # the pick counts as Ann's approval
    assert lib.now() == ("ready", STANDARD) and asked and asked[0].startswith(LOOK), (lib.part, asked)
    assert lib.part["change"]["asked"] == asked
    row = lib.approve(BOB)
    assert row["result"] == "released" and LOOK in row["warning"], row
    lib.run()
    assert lib.now() == ("ready", PICKED), lib.part["hold_reasons"]
    assert RC.allow_events(lib.lib)["KT-0603R"]["by"] == BOB


@lite
def test_a_part_on_a_persons_land_keeps_its_symbol_when_it_is_built_again(tmp_path):
    """The standard symbol is made with the standard land; a person's own land under it used to leave the part with no
    symbol, held, at the next new build: any edit of its description, or --refresh."""
    lib = Lib(tmp_path)
    lib.pick()
    lib.approve()
    for line, more in ((LINE.replace("LED red 0603", "LED red"), {}), (LINE.replace("LED red 0603", "LED red"), {"refresh": []})):
        lib.run(line, **more)
        assert lib.now() == ("ready", PICKED), (more, lib.part["hold_reasons"])
        assert lib.part["source"]["symbol"] == "standard:LED" and lib.part["symbol"]["file"], lib.part["source"]
    lib.run(LINE.replace("LED_0603", "D_0603").replace("RED", "5.1V").replace("LED red 0603", "Zener diode 5.1V"))
    assert lib.part["status"] == "held" and not lib.part["source"]["symbol"], lib.part["source"]   # never the old one by habit


@lite
def test_a_run_between_the_pick_and_its_approval_asks_the_released_part_only(tmp_path):
    """The build record holds the picked land while the released one is on disk: a plain run asked the pick's question of the
    released part, held it, and the approval was refused for the very question it answers (review 5, 2026-12-22)."""
    for n in (1, 2):
        (tmp_path / str(n)).mkdir()
        lib = Lib(tmp_path / str(n), approvers=n)
        if lib.part.get("change"):
            lib.approve(BOB)
        lib.pick()
        for _ in range(2):
            lib.run()
            assert lib.now() == ("ready", STANDARD), lib.part["hold_reasons"]
        assert lib.approve(BOB)["result"] == "released"
        lib.run()
        assert lib.now() == ("ready", PICKED), lib.part["hold_reasons"]
    (tmp_path / "no").mkdir()
    lib = Lib(tmp_path / "no")
    lib.pick()
    CC.reject(lib.plan, ["KT-0603R"], who=ANN, comment="no")
    lib.run()
    assert lib.now() == ("ready", STANDARD), lib.part["hold_reasons"]          # a rejected pick asks nothing of the released part
