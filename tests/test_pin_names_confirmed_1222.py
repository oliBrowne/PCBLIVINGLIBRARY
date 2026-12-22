"""Right parts held because nothing separate confirmed their pin names, though the maker's own page says them
(2026-12-22). The page texts are short stand-ins, not the PDFs'."""
from ecadlib import pin_drawing as PD, pin_text as PT

MOS = [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")]
MB = ("Table 2. Pinning information\nPin Symbol Description Simplified outline\n1 S source\n2 S source\n3 S source\n"
      "4 G gate\nmb D mounting base; connected to\ndrain\n6. Ordering information\n")


def test_a_mounting_base_row_confirms_the_tab_by_its_name():
    # Nexperia counts the mounting base among the package's pins (SOT669: 5) and prints it as 'mb'
    v = PT.check({2: MB}, MOS, pin_count=5)
    assert v["status"] == "agreed" and v["pins"] == 5, v
    assert PT.check({2: MB}, MOS, pin_count=4)["status"] == "agreed"
    fin = "Pin No. Pin Name Pin Function\n1 Vcc Power Supply Pin\n2 N.C. No Connection\n3 Vo Output Pin\nFIN GND GND\n"
    rom = [("1", "Vcc"), ("2", "N.C."), ("3", "Vo"), ("4", "GND")]
    assert PT.check({3: fin}, rom, pin_count=3)["status"] == "agreed"
    assert PT.check({3: fin.replace("FIN", "TAB")}, rom, pin_count=3)["status"] == "agreed"


def test_a_tab_row_with_another_name_or_none_confirms_nothing():
    for text in (MB.replace("mb D", "mb S"), MB.replace("mb D mounting base; connected to\n", ""),
                 MB.replace("mb D", "mb DS"), MB + "mb G mounting base\n"):
        assert PT.check({2: text}, MOS, pin_count=5)["status"] != "agreed", text
    for pins in ([("1", "S"), ("2", "S"), ("3", "S"), ("4", "D"), ("5", "G")],
                 [("1", "G"), ("2", "S"), ("3", "S"), ("4", "S"), ("5", "D")], MOS[:4] + [("5", "~{D}")]):
        assert PT.check({2: MB}, pins, pin_count=5)["status"] != "agreed", pins


def test_a_number_the_table_gives_to_a_lead_is_not_the_tab():
    # the read left out the row of lead 5 and called it by the tab's name
    text = MB.replace("mb D", "5 KS Kelvin source\nmb D")
    assert PT.check({2: text}, MOS, pin_count=5)["status"] != "agreed"
    assert PT.check({2: text.replace("5 KS", "5. KS")}, MOS, pin_count=5)["status"] != "agreed"


def test_a_part_with_no_tab_row_keeps_the_plain_checks_words():
    # pin 3 has another name in the table: said so, not that an exposed pad is missing
    text = "Pin Name Description\n1 IN Input\n2 GND Ground\n3 EN Enable\n4 OUT Output\n5 SW Switch\n"
    pins = [("1", "IN"), ("2", "GND"), ("3", "FB"), ("4", "OUT"), ("5", "SW")]
    v = PT.check({1: text}, pins, pin_count=5)
    assert v == PT.check({1: text}, pins, pin_count=5, _ep=False) and "exposed pad" not in v["why"], v


def test_a_tab_no_row_names_stays_held():
    # BAT160C: columns A, C and S with other pinouts, the tab numbered 4 as the leads are
    text = "PINNING\nPIN\nBAT160\nA C S\n1 k1 a1 a1\n2 n.c. n.c. n.c.\n3 k2 a2 k2\n4 a1, a2 k1, k2 k1, a2\n"
    pins = [("1", "a1"), ("2", "n.c."), ("3", "a2"), ("4", "k1, k2")]
    assert PT.check({3: text}, pins, pin_count=4)["status"] != "agreed"


DRV = [("1", "SYNC"), ("2", "EN"), ("3", "VREG"), ("4", "OC"), ("5", "RT"), ("6", "GND"), ("7", "SW"), ("8", "VCC"),
       ("9", "GND")]
PAD_TABLE = ("Table 6-1. Pin Functions\nEN 2 I Enable input.\nGND 6 G Return for the control and power signals.\n"
             "OC 4 I Sets the current limit.\nRT 5 I Frequency setting.\nSW 7 O Switch node.\nSYNC 1 I Clock input.\n"
             "VCC 8 P Supply input.\nVREG 3 O Internal regulated reference.\n"
             "Thermal Pad - Connect this pad to GND pin to provide thermal management for the device.\n")


def test_a_pad_named_as_a_lead_is_no_contradiction_when_the_page_ties_it_to_that_lead():
    v = PT.check({4: PAD_TABLE}, DRV, pin_count=8)
    # no difference, and no confirmation either: an un-numbered pad row alone never confirms a net (review B,
    # 2026-12-06), so the second read of the pinout drawing decides
    assert v["status"] == "unchecked" and not v.get("doubt") and "names 8 of 9 pins" in v["why"], v


def test_a_pad_the_page_does_not_tie_to_the_lead_stays_a_difference():
    for a, b in (("Connect this pad to GND pin", "Leave this pad floating or connect it to GND pin"),
                 ("Connect this pad to GND pin", "Connect this pad to SW pin"),
                 ("Thermal Pad - Connect this pad to GND pin", "The device needs thermal vias")):
        v = PT.check({4: PAD_TABLE.replace(a, b)}, DRV, pin_count=8)
        assert v["status"] == "disagreed", (b, v)


def test_a_wrong_lead_beside_a_tied_pad_is_still_a_difference():
    swap = lambda i, j: [(n, dict(DRV)[{i: j, j: i}.get(n, n)]) for n, _ in DRV]
    for i, j in (("1", "2"), ("6", "7"), ("8", "9"), ("3", "6")):
        assert PT.check({4: PAD_TABLE}, swap(i, j), pin_count=8)["status"] == "disagreed", (i, j)
    assert PT.check({4: PAD_TABLE}, DRV[:8] + [("9", "SW")], pin_count=8)["status"] == "disagreed"
    assert PT.check({4: PAD_TABLE}, DRV[:8] + [("9", "~{GND}")], pin_count=8)["status"] == "disagreed"
    # a lead 9 the table does number is a lead, not the pad
    assert PT.check({4: PAD_TABLE.replace("SW 7 O", "SW 7, 9 O")}, DRV, pin_count=8)["status"] == "disagreed"


GRID = {"A1": "GND", "A2": "VOS", "B1": "VIN", "B2": "SW", "C1": "VSET", "C2": "EN"}


def _grid_words(names, cols="12", rows="ABC", x=100, y=500, step=40):
    """The words of a drawn ball grid as page_words gives them: column numbers above, row letters to the left."""
    def word(t, cx, cy):
        w = 5.0 * len(t)
        box = [(cx - w / 2 + 5 * i, cy - 4, cx - w / 2 + 5 * i + 5, cy + 4) for i in range(len(t))]
        return (t, cx, cy, cx - w / 2, cx + w / 2, 8.0, tuple(box))
    out = [word(c, x + step * i, y + step) for i, c in enumerate(cols)]
    out += [word(r, x - step, y - step * j) for j, r in enumerate(rows)]
    return out + [word(names[r + c], x + step * i, y - step * j) for j, r in enumerate(rows) for i, c in enumerate(cols)
                  if names.get(r + c)]


def _grid(pins, *pages):
    return PD.ball_grid(b"", range(1, len(pages) + 1), list(pins.items()), words_of=lambda d, p: pages[p - 1])


def test_a_ball_grid_is_confirmed_by_its_printed_headers_in_either_view():
    assert _grid(GRID, _grid_words(GRID)) is None
    assert _grid(GRID, _grid_words(GRID, cols="21")) is None            # seen from below: the headers run the other way
    assert _grid(GRID, _grid_words(GRID, rows="CBA")) is None
    assert _grid(GRID, _grid_words({}), _grid_words(GRID)) is None      # an outline drawing with no names says nothing


def test_a_wrong_ball_grid_is_not():
    page, at = _grid_words(GRID), list(GRID)
    turned = {"mirrored": {k: GRID[k[0] + "21"[int(k[1]) - 1]] for k in at},
              "upside down": {k: GRID["CBA"["ABC".index(k[0])] + k[1]] for k in at},
              "half a turn": dict(zip(at, [GRID[k] for k in at[::-1]])),
              "shifted": dict(zip(at, [GRID[k] for k in at[1:] + at[:1]])),
              "two swapped": dict(GRID, A1="VOS", A2="GND"), "a bar added": dict(GRID, C2="~{EN}"),
              "a ball short": {k: v for k, v in GRID.items() if k != "C2"}, "a ball too many": dict(GRID, D1="NC"),
              "a name made up": dict(GRID, B2="LX")}
    for what, pins in turned.items():
        assert _grid(pins, page) is not None, what
    # another grid of the same size elsewhere in the PDF with these names on other balls: which is this part's?
    assert _grid(GRID, page, _grid_words(turned["two swapped"])) is not None
    assert _grid(GRID, _grid_words(GRID, cols="123")) is not None        # a bigger grid's corner
    assert _grid(GRID, _grid_words({})) is not None


def test_the_drawing_read_compares_a_ball_grid_ball_by_ball():
    # two balls of one row share a side and a place along it: that is no contradiction (BQ51051B, CY14U256LA)
    terms = [{"number": n, "label": s, "side": "left", "position": "ABC".index(n[0]) + 1} for n, s in GRID.items()]
    rd = {"found": True, "title": "6-Ball BGA", "view": "top", "printed": False, "terminals": terms, "connections": {},
          "notes": "", "instructions": []}
    text = {1: " ".join(GRID.values())}
    ask = lambda pins, rd=rd: PD.judge(rd, list(pins.items()), "other", ["TFBGA-6"], b"%PDF", (1,), text,
                                       placed=lambda m: _grid(pins, _grid_words(GRID)))["status"]
    assert ask(GRID) == "agreed"
    assert ask(dict(GRID, A1="VOS", A2="GND")) == "disagreed"
    assert ask(GRID, dict(rd, title="6-Ball WLCSP TSSOP-6")) == "unchecked"
    twice = dict(rd, terminals=terms[:5] + [dict(terms[5], number="A1")])
    assert ask(GRID, twice) == "unchecked"


def test_the_same_words_on_both_sides_are_no_difference():
    # BCV61: pin 2 'collector TR1' and the drawing's 'collector TR1', beside pin 1's 'collector TR2; base TR1 and TR2'
    pins = [("1", "collector TR2; base TR1 and TR2"), ("2", "collector TR1"), ("3", "emitter TR1"), ("4", "emitter TR2")]
    assert PD.compare("dual", pins, dict(pins)) == []
    swapped = dict(pins, **{"3": "emitter TR2", "4": "emitter TR1"})
    assert [n for n, _, _ in PD.compare("dual", pins, swapped)] == ["3", "4"]
    assert not PD.same_pin("other", "2", "EN", "~{EN}", (["EN", "GND"], ["~{EN}", "GND"]))
    assert not PD.same_pin("other", "2", "", "", (["", "GND"], ["", "GND"]))


def test_two_names_of_one_outline_are_one_package():
    assert PD.same_package("SOT457 (TSOP6)", ["SC-74-6", "", "SC-74-6_1.5x2.9mm_P0.95mm"]) is None
    for title, package in (("SOT457", "SOT-363_SC-70-6"), ("SOT457", "TSSOP-6"), ("SC-88", "SC-74-6"), ("SOT-223", "SOT-23")):
        assert PD.same_package(title, [package]), (title, package)


def test_a_lead_row_anywhere_in_the_tabs_table_is_seen():
    """The read dropped lead 5 and gave its number to the tab: lead 5's row stands after the tab's, or the tab's stands first."""
    head, lead = "Pin Functions\nPin No. Pin Name Pin Function\n", "1 IN Input\n2 SW Switch\n3 OUT Output\n4 FB Feedback\n"
    read = [(str(i + 1), nm) for i, nm in enumerate("IN SW OUT FB GND".split())]
    for body in ("TAB GND Ground\n" + lead + "5 EN Enable\n", lead + "FIN GND Ground\n5 EN Enable\n"):
        for count in (4, 5):
            assert PT.check({2: head + body}, read, pin_count=count)["status"] != "agreed", (body, count)
    for body in ("TAB GND Ground\n" + lead, lead + "TAB GND Ground\n"):
        assert PT.check({2: head + body}, read, pin_count=5)["status"] == "agreed", body


def test_a_ball_grid_on_a_sister_parts_page_confirms_nothing():
    """The sister's grid is text and this part's own is a picture: the page names the sister only."""
    page = _grid_words(GRID)
    ask = lambda text: PD.ball_grid(b"", (1,), list(GRID.items()), words_of=lambda d, p: page, part="XYZ6001YZR", texts={1: text})
    assert "XYZ6001R" in ask("XYZ6001R 6-Ball DSBGA (Top View)\nGND\nVOS")
    assert ask("XYZ6001 6-Ball DSBGA (Top View)\nGND\nVOS") is None
    assert ask("6-Ball DSBGA (Top View)\nGND\nVOS") is None
