"""A ball-grid read that names its balls only with their own numbers (2026-12-08 paid 110-part run): EPM240F100's
datasheet is the MAX II family handbook, which prints no ball map, and the read listed all 100 balls named "A1" ..
"K10", their own ball numbers. Every ball had a pin, so neither the pin-out file finder (a read naming fewer than half
the balls) nor the missing-balls check fired, and the symbol was built with those names: built wrong. A ball named
only with its own number is a placeholder, not a name: such balls count as unnamed, as balls the read left out do.
"""
from ecadlib import datasheet as D, ds_route as DR, messages as M
from tests import test_datasheet as TD, test_pinout_files_1208 as T
from tests.fixtures_lite import lite


def placeholders(balls, real=None):
    real = real or {}
    return [{"num": b, "name": real.get(b, b)} for b in balls]


def processed(ext):
    return D.process(ext, "EPM240F100C5N", "https://x.example/ds.pdf")


def test_balls_named_only_with_their_own_number_are_unnamed_and_held():
    res = processed(T.bga_ext(placeholders(T.FBGA)))
    miss = [r for r in res["needs_review"] if r.startswith("symbol: pins missing")]
    assert miss and "(balls of the 10 x 10 grid" in miss[0] and "as ball A1 'A1'" in miss[0], res["needs_review"]
    assert any(DR.BALLS_UNNAMED.match(r) for r in DR.hold_reasons(res)), DR.hold_reasons(res)
    e = M.explain(miss[0])
    assert e["code"] == "symbol.ball_placeholders" and "100 of the balls" in e["text"] and "'A1'" in e["text"], e
    # "Ball A1", "pin_a1": the same placeholder, written another way
    res = processed(T.bga_ext([{"num": b, "name": ("Ball " if i % 2 else "pin_") + b.lower()}
                               for i, b in enumerate(T.FBGA)]))
    assert any(r.startswith("symbol: pins missing") for r in res["needs_review"]), res["needs_review"]


def test_an_address_line_on_the_ball_of_its_own_name_keeps_its_name():
    # an SRAM's address lines A0 .. A17, A3 happening to sit on ball A3: a name, since A0, A1 ... sit on other balls
    real = {b: f"IO_{b}" for b in T.FBGA}
    spots = [b for b in T.FBGA if b[0] in "CDE"][:18]
    real.update({b: f"A{i}" for i, b in enumerate(spots)})
    real.update({"A3": "A3", spots[3]: "DQ15"})
    res = processed(T.bga_ext(placeholders(T.FBGA, real)))
    assert not any(r.startswith("symbol: pins missing") for r in res["needs_review"]), res["needs_review"]
    assert {p["num"]: p["name"] for p in res["symbol"]["pins"]}["A3"] == "A3"


def test_two_balls_left_named_with_their_own_number_among_real_names_are_unnamed():
    # 98 real names and K9 "K9", K10 "K10": no other name is of their letters, so they are no names
    real = {b: f"IO_{b}" for b in T.FBGA}
    del real["K9"], real["K10"]
    res = processed(T.bga_ext(placeholders(T.FBGA, real)))
    miss = [r for r in res["needs_review"] if r.startswith("symbol: pins missing")]
    assert miss and "'K9', 'K10'" in miss[0] and "2 of them" in miss[0], res["needs_review"]
    assert any(DR.BALLS_UNNAMED.match(r) for r in DR.hold_reasons(res)), DR.hold_reasons(res)


def test_other_spellings_of_a_balls_own_number_are_placeholders_too():
    for name in ("a-1", "(A1)", "[A1]", "A 1", "A_1", "A01", "BGA_A1", "Ball-A01", "PIN A1", "pin_a1", "Ball #A1",
                 " A1 "):
        assert D._named_as_ball("A1", name), name
    # a separator only between the letters and the digits, a word only before them: these can be signals' names
    for name in ("IO1_A1", "IO_A1", "PA1", "A1N", "A10", "~{A1}", "/A1", "A1#", "#A1", "A1*", "A1'", "A1.0",
                 "A1 (NC)", "VCC", "", None, 1):
        assert not D._named_as_ball("A1", name), name
    for ball, name in (("P10", "P1.0"), ("P10", "P1_0"), ("P10", "P1[0]"), ("P1", "P0_1"), ("P1", "P0.1"),
                       ("P11", "P0_11"), ("A10", "A1_0")):
        assert not D._named_as_ball(ball, name), (ball, name)      # a port's bit (LPC "P1_0"), not ball P10
    assert D._named_as_ball("P10", "P_10") and D._named_as_ball("A01", "A1") and D._named_as_ball("AB12", "ab-12")
    assert not D._named_as_ball("12", "12") and not D._named_as_ball(None, "A1") and not D._named_as_ball(["A1"], "A1")


def test_a_written_out_placeholder_among_address_lines_is_no_name():
    # an SRAM's address lines A0 .. A17 elsewhere: "Ball A3" or "pin_a4" on balls A3, A4 is never a signal's name
    real = {b: f"IO_{b}" for b in T.FBGA}
    spots = [b for b in T.FBGA if b[0] in "CDE"][:18]
    real.update({b: f"A{i}" for i, b in enumerate(spots)})
    real.update({spots[3]: "DQ14", spots[4]: "DQ15", "A3": "Ball A3", "A4": "pin_a4"})
    res = processed(T.bga_ext(placeholders(T.FBGA, real)))
    miss = [r for r in res["needs_review"] if r.startswith("symbol: pins missing")]
    assert miss and "['A3', 'A4']" in miss[0] and "as ball A3 'Ball A3'" in miss[0], res["needs_review"]


def test_a_ball_named_like_a_signal_that_sits_on_another_ball_is_no_name():
    # the data bus D0 .. D15 on rows F and G; ball D3 left named "D3" while the signal D3 is on another ball
    real = {b: f"IO_{b}" for b in T.FBGA}
    spots = [b for b in T.FBGA if b[0] in "FG"][:16]
    real.update({b: f"D{i}" for i, b in enumerate(spots)})
    real["D3"] = "D3"
    res = processed(T.bga_ext(placeholders(T.FBGA, real)))
    miss = [r for r in res["needs_review"] if r.startswith("symbol: pins missing")]
    assert miss and "['D3']" in miss[0], res["needs_review"]


def test_real_names_that_happen_to_match_their_balls_stay_names():
    import itertools
    from ecadlib import footprint_adv as FA

    def grid(r, c):
        return [f"{FA.row_name(i)}{j}" for i, j in itertools.product(range(r), range(1, c + 1))]
    # a 20-ball level translator, ports A1 .. A8 and B1 .. B8: A1, B2 and B3 sit on the balls of their own names
    g = grid(5, 4)
    names = dict(zip(g, ["A1", "A5", "B5", "B1", "A2", "B2", "B3", "A6", "A3", "A7", "B7", "B6", "A4", "A8", "B8", "B4",
                         "VCCA", "GND", "OE", "VCCB"]))
    pins = [{"num": b, "name": names[b]} for b in g]
    assert sum(D._named_as_ball(p["num"], p["name"]) for p in pins) == 3
    assert D.placeholder_balls(pins, 20) == set(), D.placeholder_balls(pins, 20)
    # a 15 x 15 MCU whose ports P10, P11, P12 land on balls P10, P11, P12, with P13 and P14 elsewhere
    g = grid(15, 15)
    names = {b: f"IO{k}" for k, b in enumerate(g)}
    names.update({"P10": "P10", "P11": "P11", "P12": "P12", "C3": "P13", "C4": "P14"})
    assert D.placeholder_balls([{"num": b, "name": names[b]} for b in g], 225) == set()
    # ... and an LPC's P1_0 on ball P10: no placeholder at all
    names.update({"P10": "P1_0", "P1": "P0_1", "P11": "P1[1]"})
    pins = [{"num": b, "name": names[b]} for b in g]
    assert not any(D._named_as_ball(p["num"], p["name"]) for p in pins if p["num"] in ("P10", "P1", "P11"))
    assert D.placeholder_balls(pins, 225) == set()


def test_a_quarter_of_the_balls_named_with_their_numbers_are_all_placeholders():
    # 30 of 100 balls named with their own number: no ball map, even where A0 .. A17 elsewhere could spare "A3"
    real = {b: f"IO_{b}" for b in T.FBGA}
    spots = [b for b in T.FBGA if b[0] in "CDE"][:18]
    real.update({b: f"A{i}" for i, b in enumerate(spots)})
    real.update({b: b for b in T.FBGA if b[0] in "AB" or b in ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9",
                                                                   "F10")})
    pins = placeholders(T.FBGA, real)
    ph = D.placeholder_balls(pins, 100)
    assert len(ph) == 30 and {"A3", "A4"} <= ph, sorted(ph)


def test_a_grid_read_with_no_rows_or_cols_is_held_for_placeholder_names_too():
    ext = T.bga_ext(placeholders(T.FBGA))
    ext["package"].update(rows=None, cols=None)
    res = processed(ext)
    miss = [r for r in res["needs_review"] if r.startswith("symbol: pins missing")]
    assert miss and "own ball number" in miss[0], res["needs_review"]
    assert any(DR.BALLS_UNNAMED.match(r) for r in DR.hold_reasons(res)), DR.hold_reasons(res)


def test_a_pad_table_grid_read_is_held_for_placeholder_names_but_a_connectors_is_not():
    # an LGA module read with a pad table (custom) names its pads A1 .. like balls: the same check; a connector's
    # contacts are named by their place, and right so
    pins = placeholders(T.FBGA[:12])
    ext = {"pins": pins, "pin_table": {"rows": 12}, "package": {"description": "LGA power module"}}
    for kind, held in (("bga", True), ("custom", True), (None, True), ("connector", False), ("pin_header", False)):
        review = []
        D.check_pins({"package_type": kind, "pin_count": 12}, ext, review)
        assert any(DR.BALLS_UNNAMED.match(r) for r in review) == held, (kind, review)


def test_a_relays_coil_or_a_sim_holders_contacts_named_like_their_numbers_are_no_grid():
    # IEC relay terminals (coil A1/A2, contacts 11, 12, 14), a latching relay's second coil B1/B2, a SIM holder's
    # C1 .. C8 in one row: the read rightly names them with their marks; typed custom, they are held for nothing
    cases = (["A1", "A2", "11", "12", "14"], ["A1", "A2", "B1", "B2", "11", "12", "14", "21", "22", "24"],
             [f"C{i}" for i in range(1, 9)])
    for nums in cases:
        review = []
        ext = {"pins": [{"num": x, "name": x} for x in nums], "pin_table": {"rows": len(nums)}, "package": {}}
        D.check_pins({"package_type": "custom", "pin_count": len(nums)}, ext, review)
        assert not any("own ball number" in r for r in review), (nums, review)
    assert D._ball_grid(T.FBGA[:12]) and not D._ball_grid(["A1", "A2", "B1", "B2", "11", "12"])


def test_a_ball_grid_read_with_a_pad_numbered_otherwise_is_still_held():
    # no rows/cols and an exposed pad numbered "EP": the numbers are no pure grid, but the balls are still unnamed
    ext = T.bga_ext(placeholders(T.FBGA) + [{"num": "EP", "name": "GND"}])
    ext["package"].update(rows=None, cols=None)
    res = processed(ext)
    assert any(DR.BALLS_UNNAMED.match(r) for r in DR.hold_reasons(res)), res["needs_review"]


def test_the_message_quotes_the_placeholder_and_reads_for_one_ball():
    # one ball listed twice, first with a real name: the note quotes the name that is the ball's own number
    real = {b: f"IO_{b}" for b in T.FBGA}
    real["K9"] = "K9"
    pins = placeholders(T.FBGA, real) + [{"num": "K9", "name": "VCCIO2"}]
    pins.insert(0, pins.pop())                        # the real name first
    review = []
    D.check_pins({"package_type": "bga", "pin_count": 100}, {"pins": pins, "pin_table": {"rows": 101}}, review)
    line = next(r for r in review if "own ball number" in r)
    assert "as ball K9 'K9'" in line, line
    e = M.explain(line)
    assert e["code"] == "symbol.ball_placeholders" and "gives 1 of the balls only their own" in e["text"], e


def test_placeholder_names_take_the_makers_pinout_file():
    res, fetched = T._read({T.TXT: T.altera_txt()}, ext=T.bga_ext(placeholders(T.FBGA)))
    pins = {p["num"]: p["name"] for p in res["symbol"]["pins"]}
    assert len(pins) == 100 and pins["A1"] == "IO1_A1", list(pins.items())[:3]
    assert T.TXT in fetched
    assert any(r.startswith("the pins came from the maker's pin-out file") for r in res["needs_review"])
    assert not any(r.startswith("symbol: pins missing") for r in res["needs_review"]), res["needs_review"]
    # the cross-check compares only the balls the datasheet itself names: none here
    assert res["sidecar"]["pins_own"] == [], res["sidecar"]["pins_own"][:3]


def test_real_names_among_placeholders_are_still_checked_against_the_file():
    file_names = {b: f"IO1_{b}" for b in T.FBGA[:30]}
    res, _ = T._read({T.TXT: T.altera_txt()}, ext=T.bga_ext(placeholders(T.FBGA, file_names)))
    pins = {p["num"]: p["name"] for p in res["symbol"]["pins"]}
    assert pins.get("A1") == "IO1_A1", list(pins.items())[:3]
    assert [n for n, _ in res["sidecar"]["pins_own"]] == T.FBGA[:30]
    # a real name the file contradicts: not this part's file, whatever the placeholders say
    clash = dict(file_names, A1="VCCIO9")
    res, _ = T._read({T.TXT: T.altera_txt()}, ext=T.bga_ext(placeholders(T.FBGA, clash)))
    assert not any(r.startswith("the pins came from") for r in res["needs_review"]), res["needs_review"]
    assert any("ball A1 is 'VCCIO9' in the datasheet" in r for r in res["needs_review"]), res["needs_review"]


def test_placeholder_names_with_no_file_hold_the_part():
    res, _ = T._read({}, ext=T.bga_ext(placeholders(T.FBGA)))
    assert any(DR.BALLS_UNNAMED.match(r) for r in DR.hold_reasons(res)), res["needs_review"]


def test_a_numbered_package_keeps_pin_names_that_are_numbers():
    # pins named "1", "2" on a package numbered 1..N are numbered pins, not balls: unchanged
    import copy
    good = copy.deepcopy(TD.GOOD)
    good["pins"] = [dict(p, name=str(p["num"])) for p in good["pins"]]
    res = D.process(good, "X", "https://x.example/ds.pdf")
    assert not any("own ball number" in r for r in res["needs_review"]), res["needs_review"]


def test_a_connectors_contacts_named_by_their_place_are_not_balls():
    # a two-row connector whose contacts carry their place as their name (a1 .. b4): not a ball grid read
    import copy
    ext = copy.deepcopy(TD.GOOD)
    ext["package"].update(package_type="connector", pin_count=8)
    ext["pins"] = [dict(ext["pins"][0], num=f"{r}{c}", name=f"{r}{c}") for r in "AB" for c in range(1, 5)]
    ext["pin_table"] = dict(ext["pin_table"], rows=8)
    res = D.process(ext, "X", "https://x.example/ds.pdf")
    assert not any("own ball number" in r for r in res["needs_review"]), res["needs_review"]


def test_a_ball_grid_reads_own_words_never_skip_the_check():
    # the read's package words are no way out: "socket-compatible" or a connector read as a ball grid are still held
    for desc in ("100-pin FineLine BGA, socket-compatible", "100-position BGA-attach mezzanine connector"):
        ext = T.bga_ext(placeholders(T.FBGA))
        ext["package"].update(description=desc)
        res = processed(ext)
        assert any(DR.BALLS_UNNAMED.match(r) for r in DR.hold_reasons(res)), (desc, res["needs_review"])
    # and the pin-out file finder still looks for the file
    ext = T.bga_ext(placeholders(T.FBGA))
    ext["package"].update(description="100-pin FineLine BGA, socket-compatible")
    res, fetched = T._read({T.TXT: T.altera_txt()}, ext=ext)
    assert T.TXT in fetched and {p["num"]: p["name"] for p in res["symbol"]["pins"]}["A1"] == "IO1_A1"


def with_placeholders(named):
    """The balls a read names, and every other ball named with its own number."""
    have = {p["num"] for p in named}
    return list(named) + [{"num": b, "name": b} for b in T.FBGA if b not in have]


@lite
def test_two_reads_that_fill_the_unnamed_balls_with_their_numbers_agree_on_the_named_ones(monkeypatch):
    import tempfile
    from pathlib import Path
    from tests import test_datasheet_batch as TB
    from tests import test_pinout_review3_1208 as R3
    from tests.test_ds_route import pdf_lines
    first = with_placeholders(R3.few_balls())
    for second, held in ((with_placeholders(R3.few_balls()), False),
                         (with_placeholders([dict(p, name="TCK") if p["name"] == "TMS" else p for p in R3.few_balls()]),
                          True)):
        monkeypatch.setattr(D.Reader, "check_message", lambda self, job, model, headers, body, key, pages_sent=None,
                            s=second: (TD.message(T.bga_ext(s)), "sync"))
        api = TB.FakeAPI(answer=lambda p: TD.message(T.bga_ext(first)))
        with tempfile.TemporaryDirectory() as d, TB.patched(api):
            rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, log=None, sleep=lambda s: None, poll=0,
                          http=TB.PdfHTTP({T.PAGE: T.HTML, T.SHEET: pdf_lines(R3.SHEET_TEXT), T.TXT: T.altera_txt()}),
                          rules={"datasheet": {"cross_check": "auto", "web_search": False}})
            try:
                res = rd.read_now(rd.job("EPM240F100C5N", [(T.PAGE, "BOM")], "BGA-100"))
            except D.DatasheetError as e:                     # the datasheet's own balls read two ways: held
                assert held and "cross-check disagrees" in str(e), e
                continue
        assert not held, "a disagreement on the datasheet's own balls went through"
        cc = res["cross_check"]
        assert cc["status"] == "agreed" and cc["pins"] == "file", cc
        pins = {p["num"]: p["name"] for p in res["symbol"]["pins"]}
        assert len(pins) == 100 and pins["A1"] == "IO1_A1", list(pins.items())[:3]


def test_with_the_file_a_second_read_is_compared_without_any_ball_named_with_its_own_number():
    # the first read named C1 .. C3 and left the rest as their numbers; a second read names the same three and ball A3
    # "A3": alone, A3 could be an address line (A0 is named), but with the file giving the pins it is just not compared
    from ecadlib import crosscheck as CC
    named = [{"num": "C1", "name": "A0"}, {"num": "C2", "name": "TMS"}, {"num": "C3", "name": "TCK"}]
    first = [(p["num"], p["name"]) for p in named]
    second = named + [{"num": "A3", "name": "A3"}]

    class Reader:
        cfg, effort = {}, "high"

        def check_message(self, job, model, headers, body, key, pages_sent=None):
            return TD.message(T.bga_ext(second)), "sync"
    job = {"part": "EPM240F100C5N", "package": "BGA-100", "url": "https://x.example/ds.pdf", "data": None}
    crit = CC.critical(processed(T.bga_ext(placeholders(T.FBGA)))["spec"])
    rec = CC.second_read(Reader(), job, crit, first, "claude-opus-5-5", own_only=True)
    assert "pins" in rec["compared"] and "pins" not in [d["field"] for d in rec["disagreed"]], rec
    # the first read's own list is filtered the same way (a placeholder kept in pins_own is no name either)
    rec = CC.second_read(Reader(), job, crit, first + [("A3", "A3"), ("A4", "Ball A4")], "claude-opus-5-5",
                         own_only=True)
    assert "pins" not in [d["field"] for d in rec["disagreed"]], rec
    # without the file the read's names are the symbol's, every one compared
    rec = CC.second_read(Reader(), job, crit, first, "claude-opus-5-5")
    assert "pins" in [d["field"] for d in rec["disagreed"]], rec

