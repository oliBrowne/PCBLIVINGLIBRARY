"""Which number sits on which pad: the finished footprint's against the numbers the maker's drawing prints (drawing_check.numbers).
Plain functions: python3 -m tests.run_all test_pad_numbers_1222"""
import json

from ecadlib import drawing_check as DC, drawing_read as DR, kicad_land_check as KL
from tests.test_drawing_check_1222 import H, SOIC_LAND, SOIC_LEADS, V, answer, dim, message, pad, seen, soic

ROWS = {"left": ["1", "2", "3", "4"], "right": ["8", "7", "6", "5"], "top": [], "bottom": []}


def numbered(pads, nums):
    return [dict(p, num=str(n)) for p, n in zip(pads, nums)]


def turn(pads, k):
    for _ in range(k):
        pads = [dict(p, c=(-p["c"][1], p["c"][0]), s=(p["s"][1], p["s"][0])) for p in pads]
    return pads


SO8 = [1, 2, 3, 4, 8, 7, 6, 5]                       # soic(): the left row down, then the right row down


def land(rows=ROWS, **k):
    return dict(SOIC_LAND, pins=rows, **k)


def say(nums, d=None, kind="lands", pads=None):
    return DC.numbers(numbered(pads or soic(), nums), seen(**{kind: [d or land()]}))


def test_the_printed_numbers_on_their_pads_match_in_any_turn():
    for k in range(4):
        assert DC.numbers(turn(numbered(soic(), SO8), k), seen(lands=[land()])) == "match", k


def test_numbers_on_other_pads_differ():
    late = [n % 8 + 1 for n in SO8]
    for bad in (late, [n % 8 + 1 for n in late], [1, 2, 3, 4, 5, 6, 7, 8], [2, 1, 3, 4, 8, 7, 6, 5], [1, 3, 2, 4, 8, 7, 6, 5],
                [1, 3, 5, 7, 2, 4, 6, 8], [2, 3, 1, 4, 8, 7, 6, 5], [8, 7, 6, 5, 1, 2, 3, 4]):
        assert say(bad) == "differs", bad


def moved(pads, left=0.0, right=0.0):
    return [dict(p, c=(p["c"][0], p["c"][1] + (left if p["c"][0] < 0 else right))) for p in pads]


def test_two_rows_slid_along_each_other_are_not_proved_by_the_leads():
    dims = SOIC_LEADS["dims"]
    ok = lambda pads: DC.check_leads(pads, {"unit": "mm", "pads_drawn": len(pads), "dims": dims})["status"]
    assert ok(soic()) == ok(moved(soic(), .05, -.05)) == "agrees"
    for s in (.5, .635, .75, 1.0, 1.27):
        assert ok(moved(soic(), s / 2, -s / 2)) == ok(moved(soic(), s)) == ok(turn(moved(soic(), 0, s), 1)) == "unproven", s
    for gone in range(8):                                # a pin left out: no printed number says which one
        seven = [p for i, p in enumerate(soic()) if i != gone]
        assert ok(seven) == ok(moved(seven, .5)) == "unproven", gone
    six = [p for i, p in enumerate(soic()) if i not in (1, 5)]          # the same gap in both rows
    assert ok(six) == "unproven"
    sot = lambda right: [pad(-1.14, y, 1.3, .6) for y in (-.95, 0, .95)] + [pad(1.14, y, 1.3, .6) for y in right]
    small = lambda pads: DC.check_leads(pads, {"unit": "mm", "pads_drawn": len(pads), "dims": [
        dim("lead_span", H, None, 2.6, 3.0), dim("lead_width", V, None, .3, .5), dim("lead_length", H, None, .3, .6),
        dim("lead_pitch", V, .95)]})["status"]
    three = lambda y: [p for p in sot([y]) if p["c"] != (-1.14, 0)]
    assert small(sot((-.95, .95))) == small(three(0)) == "agrees"
    assert small(sot((-.475, .475))) == small(sot((0, .95))) == small(three(.95)) == small(three(-.95)) == "unproven"     # opposite a lead, not its place


def test_what_is_not_printed_proves_nothing():
    none = {k: [] for k in ROWS}
    assert say(SO8, land(none)) == "open" and say(SO8, dict(SOIC_LAND)) == "open"
    assert say(SO8, land(dict(none, left=["1", "", "", ""]))) == "open"                  # pin 1 alone: seven others unknown
    assert say(SO8, land(dict(none, left=["1", "...", "4"], right=["8", "...", "5"]))) == "match"
    assert say([1, 3, 2, 4, 8, 7, 6, 5], land(dict(none, left=["1", "...", "4"], right=["8", "...", "5"]))) == "differs"
    assert say([2, 1, 3, 4, 8, 7, 6, 5], land(dict(none, left=["1", "...", "4"], right=["8", "...", "5"]))) == "differs"
    assert say(SO8, land(dict(none, left=["1", "", "", "4"], right=["8", "", "", "5"]))) == "match"
    assert say(SO8, land(dict(none, left=["1", "2", "", ""], right=["8", "", "", ""]))) == "open"        # four pads never said
    assert say([1, 2, 4, 3, 8, 7, 6, 5], land(dict(none, left=["1", "2", "", ""], right=["8", "", "", ""]))) == "open"
    assert say(SO8, land(dict(none, left=["#1", "2", "", ""], right=["N", "", "", ""]))) == "open"      # N: the last pin's
    assert say([2, 1, 3, 4, 8, 7, 6, 5], land(dict(none, left=["#1", "2", "", ""], right=["N", "", "", ""]))) == "differs"
    assert say(SO8, land(dict(none, left=["1", "2", "3"], right=["6", "5", "4"]))) == "open"   # rows of another count
    assert say(SO8, land(dict(none, left=["A", "B", "C", "D"], right=["H", "G", "F", "E"]))) == "open"   # names, not our numbers
    assert say(SO8, land(for_part="no")) == "open" and say(SO8, land(for_part="unclear")) == "open"


def test_an_outline_seen_from_below_is_mirrored():
    below = dict(ROWS, left=ROWS["right"], right=ROWS["left"])
    out = lambda rows, view: dict(for_part="yes", unit="mm", pads_drawn=8, dims=[], page=1, pins=rows, view=view)
    assert say(SO8, out(ROWS, "top"), "outlines") == "match" and say(SO8, out(below, "bottom"), "outlines") == "match"
    assert say(SO8, out(below, "top"), "outlines") == "differs" and say(SO8, out(ROWS, "unclear"), "outlines") == "open"
    assert DC.numbers(numbered(soic(), SO8), seen(lands=[land()], outlines=[out(below, "top")])) == "differs"


def test_four_corners_need_to_be_the_right_way_round():
    """A crystal's four pads: numbers started one pad late are the same as the land turned by 90 degrees, and it is not square."""
    pads = [pad(x, y, 1.4, 1.2) for x, y in ((-1.1, .85), (1.1, .85), (1.1, -.85), (-1.1, -.85))]      # 1 lower left, on round
    rows = {"left": ["4", "1"], "right": ["3", "2"], "top": [], "bottom": []}
    dims = [dim("pad_size", H, 1.4), dim("pad_size", V, 1.2), dim("centres", H, 2.2), dim("centres", V, 1.7)]
    d = {"pads_drawn": 4, "unit": "mm", "for_part": "yes", "page": 1, "dims": dims, "pins": rows}
    for k in range(4):
        assert DC.numbers(turn(numbered(pads, [1, 2, 3, 4]), k), seen(lands=[d])) == "match", k
    assert DC.numbers(numbered(pads, [3, 4, 1, 2]), seen(lands=[d])) == "match"           # half a turn: the same footprint
    for bad in ([2, 3, 4, 1], [4, 1, 2, 3], [4, 3, 2, 1], [2, 1, 3, 4]):
        assert DC.numbers(numbered(pads, bad), seen(lands=[d])) == "differs", bad
    assert DC.numbers(numbered(pads, [1, 2, 3, 4]), seen(lands=[dict(d, dims=[])])) == "open"      # which way round is not said


def test_an_outline_says_which_way_round_four_corners_lie():
    crystal = [pad(x, y, 1.4, 1.2) for x, y in ((-1.1, .85), (1.1, .85), (1.1, -.85), (-1.1, -.85))]
    below = {"left": [], "right": [], "top": ["#2", "#1"], "bottom": ["#3", "#4"]}
    body = lambda h, v, *more: [dim("body", H, h), dim("body", V, v), *more]
    d = dict(for_part="yes", unit="mm", pads_drawn=4, page=1, pins=below, view="bottom", dims=body(3.2, 2.5))
    good, late = [4, 3, 2, 1], [1, 4, 3, 2]
    for k in range(4):
        assert DC.numbers(turn(numbered(crystal, good), k), seen(outlines=[d])) == "match", k
        assert DC.numbers(turn(numbered(crystal, late), k), seen(outlines=[d])) == "differs", k
    for dims in (body(2.5, 2.5), []):
        assert DC.numbers(numbered(crystal, good), seen(outlines=[dict(d, dims=dims)])) == "open"
    # an optocoupler: leads out of the top and bottom sides, their span printed across in the side view
    opto = [pad(x, y, .8, 1.2) for x, y in ((-.635, 3.1), (.635, 3.1), (.635, -3.1), (-.635, -3.1))]
    d = dict(d, view="top", pins={"left": [], "right": [], "top": ["4", "3"], "bottom": ["1", "2"]}, dims=body(2.6, 4.55, dim("lead_span", H, 7.0)))
    for k in range(4):
        assert DC.numbers(turn(numbered(opto, [1, 2, 3, 4]), k), seen(outlines=[d])) == "match", k
        assert DC.numbers(turn(numbered(opto, [2, 3, 4, 1]), k), seen(outlines=[d])) == "differs", k


def test_leads_whose_span_was_not_read_do_not_follow_the_body():
    """Four leads out of the long sides of the body: the land is long across it. Without the span nothing says so."""
    none = {k: [] for k in ROWS}
    mb6s = [pad(x, y, 1.5, .9) for x, y in ((-3, -1.25), (-3, 1.25), (3, 1.25), (3, -1.25))]
    sc82 = [pad(x, y, .8, .5) for x, y in ((-.95, -.65), (-.95, .65), (.95, .65), (.95, -.65))]
    for pads, across, along, span in ((mb6s, 3.9, 4.7, 6.8), (sc82, 1.25, 2.0, 2.1)):
        for view in ("top", "bottom"):
            for more in ([], [dim("lead_span", H, span)], [dim("other", H, span)]):
                if view == "bottom" and pads is sc82 and more[:1] != [dim("lead_span", H, span)]:
                    continue            # (limit: few, but some small ones with leads, drawn from below, span not read)
                rows = dict(none, left=["1", "2"], right=["4", "3"]) if view == "top" else dict(none, left=["4", "3"], right=["1", "2"])
                d = dict(for_part="yes", unit="mm", pads_drawn=4, page=1, view=view, pins=rows,
                         dims=[dim("body", H, across), dim("body", V, along), *more])
                for bad in ([2, 3, 4, 1], [4, 1, 2, 3]):
                    assert DC.numbers(numbered(pads, bad), seen(outlines=[d])) != "match", (span, view, more)
                assert DC.numbers(numbered(pads, [1, 2, 3, 4]), seen(outlines=[d])) != "differs", (span, view, more)


def test_pads_close_together_under_a_long_body_do_not_say_which_way():
    pads = [pad(x, y, 1, .6) for x, y in ((-1, -.5), (-1, .5), (1, .5), (1, -.5))]       # land 3.0 x 1.6 under a body of 2.6 x 3.2
    d = dict(for_part="yes", unit="mm", pads_drawn=4, page=1, view="bottom", dims=[dim("body", H, 2.6), dim("body", V, 3.2)],
             pins={"left": ["4", "3"], "right": ["1", "2"], "top": [], "bottom": []})
    for nums in ([1, 2, 3, 4], [2, 3, 4, 1], [4, 1, 2, 3]):
        assert DC.numbers(numbered(pads, nums), seen(outlines=[d])) == "open", nums


def test_a_longer_row_needs_no_body():
    six = [pad(x, y, 1.1, .6) for x in (-1.3, 1.3) for y in (-.95, 0, .95)]                 # a SOT-23-6: the body is long along the rows
    d = dict(for_part="yes", unit="mm", pads_drawn=6, page=1, view="top", pins={"left": ["1", "", "3"], "right": ["6", "", "4"], "top": [],
             "bottom": []}, dims=[dim("body", H, 1.6), dim("body", V, 2.9), dim("lead_span", H, 2.8)])
    assert DC.numbers(numbered(six, [1, 2, 3, 6, 5, 4]), seen(outlines=[d])) == "match"
    assert DC.numbers(numbered(six, [2, 3, 4, 1, 6, 5]), seen(outlines=[d])) == "differs"


def test_a_turn_that_moves_the_copper_and_the_numbers_is_open():
    """The same numbers fit one way round and not the other, and the drawing does not say which way is meant."""
    none = {k: [] for k in ROWS}
    # one odd pad (SOT-143): half a turn on, the wide pad carries another number
    odd = [pad(-1, -.95, 1.2, 1.4), pad(-1, .95, 1.2, .8), pad(1, .95, 1.2, .8), pad(1, -.95, 1.2, .8)]
    d = dict(pads_drawn=4, unit="mm", for_part="yes", page=1, pins=dict(none, left=["1", "2"], right=["4", "3"]),
             dims=[dim("pad_size", H, 1.2), dim("pad_size", V, .8), dim("pad_size", V, 1.4), dim("centres", H, 2), dim("centres", V, 1.9)])
    for nums in ([1, 2, 3, 4], [3, 4, 1, 2]):
        assert DC.numbers(numbered(odd, nums), seen(lands=[d])) == "open", nums
    # an oblong package with as many pads on every side, numbered on its outline
    ys, xs = [-.75, -.25, .25, .75], [-.75, -.25, .25, .75]
    qfn = lambda w, h: [pad(-w, y, .8, .25) for y in ys] + [pad(x, h, .25, .8) for x in xs] + \
        [pad(w, -y, .8, .25) for y in ys] + [pad(-x, -h, .25, .8) for x in xs]
    out = lambda *body: dict(pads_drawn=16, unit="mm", for_part="yes", page=1, view="top", dims=[dim("body", a, v) for a, v in zip((H, V), body)],
                             pins={"left": ["1", "", "", "4"], "bottom": ["5", "", "", "8"], "right": ["12", "", "", "9"], "top": ["16", "", "", "13"]})
    on = lambda k: [(i + k) % 16 + 1 for i in range(16)]
    for k, said in ((0, "match"), (4, "differs"), (8, "match"), (12, "differs")):
        assert DC.numbers(numbered(qfn(1.45, 1.95), on(k)), seen(outlines=[out(3, 4)])) == said, k
        assert DC.numbers(numbered(qfn(1.45, 1.95), on(k)), seen(outlines=[out()])) == "open", k
        assert DC.numbers(numbered(qfn(1.45, 1.45), on(k)), seen(outlines=[out(3, 3)])) == "match", k     # the same copper


def test_the_last_pad_needs_a_number_of_its_own():
    three = land(dict(ROWS, right=["8", "7", "6", ""]))
    assert say(SO8, three) == "match" and say([1, 2, 3, 4, 8, 7, 6, 4], three) == "open"
    ep = lambda n: numbered([*soic(), pad(0, 0, 2, 2, ep=True)], [*SO8, n])
    d = dict(land(), pads_drawn=9, dims=[*SOIC_LAND["dims"], dim("exposed_size", "both", 2)])
    assert DC.numbers(ep(9), seen(lands=[d])) == "match" and DC.numbers(ep(5), seen(lands=[d])) == "open"
    # two pads that share a number, both printed: no question
    joined = land(dict(ROWS, left=["1", "2", "3", "3"]))
    assert say([1, 2, 3, 3, 8, 7, 6, 5], joined) == "match"


def test_the_answer_is_read_and_an_old_one_has_none():
    a = answer()
    a["lands"][0]["pins"] = dict(ROWS, top=[7, None])
    got = DR.parse(message(a), [29, 30])["lands"][0]["pins"]
    assert got["left"] == ["1", "2", "3", "4"] and got["top"] == ["7", ""]
    del a["lands"][0]["pins"]
    assert DR.parse(message(a), [29, 30])["lands"][0]["pins"] == {k: [] for k in ROWS}
    a["lands"][0]["pins"] = "1 2 3"
    assert DR.parse(message(a), [29, 30])["lands"][0]["pins"] == {k: [] for k in ROWS}
    need = DR.schema()["properties"]
    assert "pins" in need["lands"]["items"]["required"] and {"pins", "view"} <= set(need["outlines"]["items"]["required"])
    assert json.dumps(DR.schema())


def test_what_the_numbers_mean_for_pads_built_from_a_read():
    good = {"status": "maker", "land": "agrees", "own": True, "page": 3}
    for numbers, listed, held in (("match", True, False), ("match", False, False), ("differs", True, True), ("differs", False, True),
                                  ("open", False, False), ("open", True, True), (None, True, True)):
        assert (KL.judge_read(dict(good, numbers=numbers), listed)[0] == KL.HELD) is held, (numbers, listed)
    assert DC.verdict(numbered(soic(), SO8), seen(lands=[land()]))["numbers"] == "match"
    two = [pad(x, 0, 1, 2, num=str(n)) for n, x in ((1, -2), (2, 2))]
    assert DC.verdict(two, seen(lands=[dict(SOIC_LAND, pads_drawn=2)]))["numbers"] is None    # two pads: nothing to mix up here
    assert KL.judge_read(dict(good, numbers=None, pads=2), True)[0] == KL.FITS


def grid(rows, cols, name=None, px=.4, py=.4):
    """A ball grid as KiCad draws it: letters down, numbers across. name(row, col): what a wrong one calls the ball there."""
    name = name or (lambda r, c: (r, c))
    return [dict(pad((c - (cols - 1) / 2) * px, (r - (rows - 1) / 2) * py, .24, .24), num=(lambda q: f"{'ABCDEFGH'[q[0]]}{q[1] + 1}")(name(r, c)))
            for r in range(rows) for c in range(cols)]


def ball_map(rows, cols, style="edge", px=.4, py=.4, **k):
    r_, c_ = "ABCDEFGH"[:rows], [str(c + 1) for c in range(cols)]
    pins = {"edge": {"top": [r_[0] + c for c in c_], "bottom": [r_[-1] + c for c in c_], "left": [r + "1" for r in r_], "right": [r + c_[-1] for r in r_]},
            "labels": {"top": c_, "left": list(r_), "right": [], "bottom": []}, "two sides": {"top": [r_[0] + c for c in c_],
            "bottom": [r_[-1] + c for c in c_], "left": [], "right": []}, "letters": {"left": list(r_), "right": [], "top": [], "bottom": []}}[style]
    return dict({"page": 1, "unit": "mm", "for_part": "yes", "generic": False, "pads_drawn": rows * cols, "title": "", "pad_shape": "plain", "pins": pins,
                 "dims": [dim("pad_size", "both", .24), dim("pitch", H, px), dim("pitch", V, py)]}, **k)


def test_the_balls_inside_a_grid_are_settled_by_the_named_ones_round_them():
    """A look copies the numbers along the edges only, so every right grid of 4 x 6 balls or more was held (audit 2026-12-23)."""
    for rows, cols in ((4, 6), (5, 5), (3, 4)):
        say = lambda name, style, **k: DC.numbers(grid(rows, cols, name), seen(lands=[ball_map(rows, cols, style, **k)]))
        inner = lambda r, c: (r, {1: 2, 2: 1}.get(c, c)) if r == 1 else (r, c)          # two inner balls change names
        for style in ("edge", "labels"):
            for k in range(4):
                assert DC.numbers(turn(grid(rows, cols), k), seen(lands=[ball_map(rows, cols, style)])) == "match", (rows, cols, style, k)
            assert say(lambda r, c: (r, cols - 1 - c), style) == say(lambda r, c: (rows - 1 - r, c), style) == "differs"       # mirrored
            assert say(inner, style) != "match", (rows, cols, style)
        assert say(None, "letters") == "open" and say(None, "two sides") == "open"        # half the names are not the whole map
    assert DC.numbers(grid(4, 4, lambda r, c: (c, r)), seen(lands=[ball_map(4, 4, "labels")])) == "differs"               # letters and numbers changed over


def test_the_last_ball_of_a_grid_with_balls_left_out_needs_its_own_name():
    """Twelve edge balls named, one of three inner ones there: its name has to be its own place's, not a missing ball's."""
    for name, want in (("B3", "match"), ("B2", "open"), ("B4", "open"), ("E9", "open")):
        pads = [dict(p, num=name if p["num"] == "B3" else p["num"]) for p in grid(3, 5) if p["num"] not in ("B2", "B4")]
        assert DC.numbers(pads, seen(lands=[ball_map(3, 5)])) == want, name


def test_a_ball_map_seen_from_below_and_one_whose_copper_lies_the_other_way():
    low = dict(ball_map(4, 6, "labels"), view="bottom")
    assert DC.numbers(grid(4, 6), seen(outlines=[low])) == "differs"                      # numbers from the left, seen from below: mirrored from above
    low["pins"] = dict(low["pins"], top=low["pins"]["top"][::-1])
    assert DC.numbers(grid(4, 6), seen(outlines=[low])) == "match"
    assert DC.numbers(grid(4, 6), seen(outlines=[dict(low, view="unclear")])) == "open"
    oblong = ball_map(4, 4, "labels", px=.4, py=.5)                                       # letters along the wider pitch
    assert DC.numbers(grid(4, 4, px=.4, py=.5), seen(lands=[oblong])) == "match"
    assert DC.numbers(grid(4, 4, px=.5, py=.4), seen(lands=[oblong])) == "differs"
    part = ball_map(4, 6, "labels")
    part["pins"] = dict(part["pins"], left=["A", "...", "D"])
    assert DC.numbers(grid(4, 6), seen(lands=[part])) == "open"


if __name__ == "__main__":
    import sys
    from tests import run_all
    sys.exit(run_all.main(["test_pad_numbers_1222"]))


# ---------------------------------------------------------------- a land drawn from the solder side
MIRRORED = [8, 7, 6, 5, 1, 2, 3, 4]


def test_a_land_seen_from_below_numbers_no_pad():
    below = dict(ROWS, left=ROWS["right"], right=ROWS["left"])
    for title in ("PCB layout (bottom view)", "Recommended land, solder side", "P.C.B. holes viewed from below", "Land pattern - underside", "Hole layout (back side)",
                  "PCB mounting holes (soldering side view)", "Copper side", "Mirrored land", "Leiterplatte, L\u00f6tseite", "\u710a\u63a5\u9762"):
        look = seen(lands=[land(below, title=title)])
        for nums in (SO8, MIRRORED):
            v = DC.verdict(numbered(soic(), nums), look)
            assert (v["status"], v["numbers"]) == ("maker", "open") and KL.judge_read(v, True)[0] == KL.HELD, (title, nums)
            assert KL.judge(v, "SOIC-8")[0] == KL.FITS                                    # KiCad's own numbers were not the question
    for title in ("PCB layout (top view)", "Solder pads", "Recommended solder land", "PC board layout, side entry type", "for 0.56 uH and below", ""):
        assert say(SO8, land(title=title)) == "match" and say(MIRRORED, land(title=title)) == "differs", title


def test_the_looks_notes_may_say_that_the_land_is_seen_from_below():
    said = lambda note: DC.numbers(numbered(soic(), SO8), seen(lands=[land()], notes=note))
    for note in ("The land drawing is captioned bottom view.", "No list. The PCB holes are drawn as seen from the solder side"):
        assert said(note) == "open", note
    for note in ("", "The outline shows the underside. The land prints its numbers.", "The land is printed below the outline"):
        assert said(note) == "match", note
    a = answer()
    a["notes"] = "The land is a bottom view"
    assert DR.parse(message(a), [29, 30])["notes"] == a["notes"]


def test_an_outline_still_numbers_the_pads_beside_a_land_from_below():
    look = seen(lands=[land(title="bottom view")], outlines=[dict(SOIC_LEADS, pins=ROWS, view="top")])
    assert DC.numbers(numbered(soic(), SO8), look) == "match" and DC.numbers(numbered(soic(), MIRRORED), look) == "differs"


# ---------------------------------------------------------------- two named pads under a housing on one side
def test_two_ends_that_matter_need_their_printed_numbers():
    two = lambda a, b: [pad(-1, 0, 1.2, 1.7, num=a), pad(1, 0, 1.2, 1.7, num=b)]
    draw = {"page": 1, "unit": "mm", "for_part": "yes", "pads_drawn": 2, "dims": [dim("pad_size", H, 1.2), dim("pad_size", V, 1.7), dim("centres", H, 2.0)]}
    rows = lambda **k: dict({s: [] for s in ROWS}, **k)

    def held(pads, ends=True, **k):
        v = DC.verdict(pads, seen(lands=[dict(draw, **k)]), ends=ends)
        assert v["status"] == "maker"
        return KL.judge_read(v, True)[0] == KL.HELD
    for pins in (rows(), rows(left=["1"], right=[""]), rows(left=["+"], right=["-"])):
        assert held(two("1", "2"), pins=pins) and held(two("2", "1"), pins=pins) and not held(two("1", "2"), ends=False, pins=pins), pins
    for pins in (rows(left=["1"], right=["2"]), rows(bottom=["1", "2"])):
        assert not held(two("1", "2"), pins=pins) and held(two("2", "1"), pins=pins)       # never by half a turn
        assert held(two("1", "2"), pins=pins, title="solder side")
    # a land that prints every number the other way round differs, and no other source outweighs it
    seen_by = {"numbers": "KiCad land", "row": {"row": "X", "page": 1}}
    line = lambda *n: [pad(2 * i - len(n) + 1, 0, 1.2, 1.7, num=x) for i, x in enumerate(n)]
    for n in (2, 3, 5):
        nums = [str(i + 1) for i in range(n)]
        for back in (False, True):
            v = DC.verdict(line(*nums[::-1 if back else 1]), seen(lands=[dict(draw, pads_drawn=n, pins=rows(bottom=nums))]), ends=True)
            assert v["numbers"] == ("differs" if back else "match") and (KL.judge_read(v, True, seen_by)[0] == KL.HELD) is back, (n, back)
    v = DC.verdict(two("2", "1"), seen(lands=[dict(draw, pins=rows(bottom=["1", ""]))]), ends=True)
    assert v["numbers"] == "open" and KL.judge_read(v, True, seen_by)[0] == KL.FITS          # one number alone: KiCad's land settles it
    assert KL.judge_read(dict(v, status="unproven", numbers="differs", unread=[1]), True, seen_by)[0] == KL.HELD
