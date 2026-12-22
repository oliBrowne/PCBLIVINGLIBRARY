"""A port pin named with its alternate functions ("PTD1/KBI1_P1/FTM2_CH3/SPI1_MOSI") where KiCad has the port name alone
("PTD1"): MKE02Z16VLD4, Sonnet 5.6 run of 2026-12-21, 7/44 names. NXP's Table 19 lists those functions in the pin's row.
Accepted only when the datasheet prints the pin's number, KiCad's name and every other function in one row, and every
other pin of the symbol agrees too, so an invented or swapped name still fails.
python3 -m tests.run_all test_score_joined_names_1222"""
from ecadlib.eval import runner as R, score as S

KICAD = [("1", "PTD1"), ("2", "PTD0"), ("3", "PTE7"), ("4", "VDD"), ("5", "VSS"), ("6", "~{AL}")]
OURS = [("1", "PTD1/KBI1_P1/FTM2_CH3/SPI1_MOSI"), ("2", "PTD0/KBI1_P0/FTM2_CH2/SPI1_SCK"), ("3", "PTE7/FTM2_CLK/FTM1_CH1"),
        ("4", "VDD"), ("5", "VSS"), ("6", "~{AL}/IRQ")]
# rows as the PDF's text gives them: two packages' pin numbers, then the names; "PTD11" is PTD1 with footnote mark 1
TEXT = """Table 19. Pin availability by package pin-count
1 1 PTD11 KBI1_P1 FTM2_CH3 SPI1_MOSI \u2014
2 2 PTD01 KBI1_P0 FTM2_CH2 SPI1_SCK \u2014
5 3 PTE7 \u2014 FTM2_CLK \u2014 FTM1_CH1
7 4 \u2014 \u2014 \u2014 VDD
8 5 \u2014 \u2014 \u2014 VSS
9 6 AL IRQ \u2014 \u2014"""


def run(ours, ref=KICAD, text=TEXT):
    fields = S.score_symbol(ours, ref)
    sc = {"fields": fields, "pass": S.verdict(fields),
          "errors": [f"{k}: {f['error']}" for k, f in fields.items() if not f["ok"]]}
    return R.joined_names(sc, ours, ref, text), sc


def swap(n, name, pins=OURS):
    return [(k, name if k == n else v) for k, v in pins]


def fails(ours, ref=KICAD, text=TEXT):
    got, sc = run(ours, ref, text)
    return not got and not sc["pass"] and not sc["fields"]["symbol_names"]["ok"] and bool(sc["errors"])


def test_a_port_pin_named_with_its_listed_functions_is_that_pin():
    assert not S.score_symbol(OURS, KICAD)["symbol_names"]["ok"]        # the scorer without the rule: as before
    for altium in ("A\\L\\/IRQ", "~{AL}/I\\R\\Q\\"):                     # the bars as our own .SchLib gives them back
        assert run(swap("6", altium))[0], altium
    got, sc = run(OURS)
    f = sc["fields"]["symbol_names"]
    assert got and sc["pass"] and not sc["errors"] and f["ok"], sc
    assert f["joined"] == ["1", "2", "3", "6"] and f["matched"] == 2 and f["named"] == 6      # reported, not hidden


def test_no_segment_is_kicads_name():
    assert fails(swap("1", "PTD9/KBI1_P1/FTM2_CH3/SPI1_MOSI"))
    assert fails(swap("1", "KBI1_P1/FTM2_CH3/SPI1_MOSI"))


def test_a_segment_that_is_another_pins_name_fails():
    text = TEXT.replace("SPI1_MOSI", "SPI1_MOSI PTD0")                 # even printed in the row
    assert fails(swap("1", OURS[0][1] + "/PTD0"), text=text)
    assert fails(swap("1", "PTD1/PTD0"), text=TEXT.replace("KBI1_P1", "PTD0"))
    assert fails([("1", OURS[1][1]), ("2", OURS[0][1])] + OURS[2:])     # two pins swapped
    kicad = KICAD[:4] + [("5", "VSS/VSSA"), KICAD[5]]                    # one of the names KiCad joins on another pin
    assert fails(swap("1", "PTD1/VSSA", swap("5", "VSS/VSSA")), kicad, TEXT.replace("KBI1_P1", "VSSA"))


def test_an_active_low_bar_on_one_side_only_fails():
    assert fails(swap("6", "AL/IRQ"))
    assert fails(OURS, [(n, "AL" if n == "6" else s) for n, s in KICAD])


def test_an_invented_or_moved_function_fails():
    assert fails(swap("1", "PTD1/KBI1_P1/FTM2_CH3/SPI1_MISO"))           # printed nowhere
    assert fails(swap("1", "PTD1/KBI1_P1/FTM2_CH3/SPI1_SCK"))            # printed, in another pin's row
    assert fails(swap("1", "PTD1/KBI1_P1/KBI1_P1"))                      # the same function twice
    assert fails(swap("3", "PTE7/FTM2_CLK/FTM1_CH11"))                   # a footnote mark is KiCad's name's only
    assert fails(OURS, text="") and fails(OURS, text=None)               # nothing to check the functions against
    assert fails(OURS, text=TEXT.replace("2 2 PTD01", "2 12 PTD01").replace("2 12", "12 12"))   # not pin 2's row
    many = [f"F{i}X" for i in range(S.MAX_JOINED)]
    assert fails(swap("1", "/".join(["PTD1"] + many)), text=TEXT.replace("PTD11", "PTD11 " + " ".join(many)))


def test_words_of_the_rows_description_are_not_functions():
    kicad = [("1", "OUT"), ("2", "ADJ"), ("3", "VIN")]
    text = "1 OUT Output voltage, see FB and EN\n2 ADJ Adjust\n3 VIN Supply input"
    assert fails(swap("1", "OUT/FB", kicad), kicad, text)
    assert fails(swap("1", "OUT/VOLTAGE", kicad), kicad, text)
    assert fails([("1", "OUT/EN"), ("2", "ADJ/ADJUST"), ("3", "VIN/SUPPLY")], kicad, text)
    assert fails(swap("2", "ADJ/Adjust", kicad), kicad, text)             # as printed, yet a word and not a name
    assert fails(swap("1", "OUT/FB", kicad), kicad, "1 OUT Output FB")     # a word between
    assert fails(swap("1", "OUT/FB", kicad), kicad, "1 OUT (FB)")          # more than spaces, slashes and dashes between
    for row in ("1 OUT FB Output voltage", "1 OUT/FB Output voltage", "1 OUT \u2014 - FB"):
        assert run(swap("1", "OUT/FB", kicad), kicad, row)[0], row


def test_a_row_with_three_packages_pin_numbers_and_a_footnote_mark():
    assert run(OURS, text=TEXT.replace("1 1 PTD11", "1 1 1 PTD11"))[0]


def test_one_wrong_name_beside_joined_ones_fails():
    # 80 % of the names is enough where names are compared alone (T7 of the 12-21 audit); never with this rule
    kicad = KICAD + [(str(n), f"PA{n}") for n in range(7, 17)]
    ours = OURS + kicad[6:]
    assert run(ours, kicad)[0]
    assert fails(swap("10", "BOOST", ours), kicad)


def test_the_report_gives_the_result_with_and_without_the_rule():
    row = lambda i, joined, ok=True: {
        "id": i, "family": "qfp", "mpn": i, "pass": ok, "source": "standard", "usd": 0, "tokens_in": 0, "tokens_out": 0,
        "tried": [], "errors": [], "status": "held", "pads_of": 6, "pads_right": 6,
        "fields": {"symbol_names": {"ok": ok, "error": "", "matched": 2, "named": 6, **({"joined": joined} if joined else {})}}}
    s = R.summarize([row("A", ["1", "2", "3", "6"]), row("B", None), row("C", ["1"], ok=False)])
    assert s["outcome"]["right"] == 2
    assert s["joined_names"] == {"right_without": 1, "parts": {"A": {"joined": 4, "named": 6, "share": 0.6667}}}
    assert "1/3 without the joined-name rule" in R.joined_line(s) and "A (4 of 6 names)" in R.joined_line(s)
    assert R.joined_line(R.summarize([row("B", None)])) == ""
