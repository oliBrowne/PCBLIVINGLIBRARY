"""A read's own pad table (custom), which a second read placed pad for pad the same way while calling the part
gullwing, builds the same footprint whatever the word: the pads are built as the read lists them, and each one's
place and size is what the second read confirmed. PTS645SM43 (a 4-pad SMT switch), free MCP batch 2026-12-12: held
only on "custom vs gullwing" with pin count, pitch, body, lead span, every pad and the pin numbers agreeing.
A second read that gives no pads, or pads in other places, still holds.
python3 -m tests.run_all test_label_only_pads_1212"""
from ecadlib import crosscheck as CC


def r(nom):
    return {"min": nom - 0.1, "nom": nom, "max": nom + 0.1}


def pads(dx=0.0):
    return {"unit": "mm", "pads": [
        {"number": str(n), "x": x + (dx if n == 1 else 0), "y": y, "w": 1.55, "h": 1.3, "type": "smd"}
        for n, (x, y) in enumerate(((-3.975, 2.25), (3.975, 2.25), (-3.975, -2.25), (3.975, -2.25)), 1)]}


def spec(t, table=True, dx=0.0):
    s = {"package_type": t, "name": "PTS645", "pin_count": 4, "body_length": r(6.0), "body_width": r(6.0)}
    if table:
        s["pad_table"] = pads(dx)
    return s


def read(a, b):
    return CC.against_read(CC.critical(a), CC.critical(b), None, None)


def test_custom_read_with_the_same_pads_settles_a_gullwing_word():
    c = read(spec("custom"), spec("gullwing"))
    assert c["status"] == "agreed", c
    assert "pads" in c["agreed"], c
    assert any("a word only" in t for t in c.get("notes", []) + c.get("tie_breaks", [])), c


def test_a_second_read_with_no_pads_still_holds():
    c = read(spec("custom"), spec("gullwing", table=False))
    assert c["status"] == "disagreed", c


def test_pads_in_other_places_still_hold():
    c = read(spec("custom"), spec("gullwing", dx=0.8))
    assert c["status"] == "disagreed", c


def test_a_gullwing_read_is_not_settled_by_a_custom_word():
    # the build stands on the gullwing builder's own pads there, not on the table the second read confirmed
    c = read(spec("gullwing"), spec("custom"))
    assert c["status"] == "disagreed", c
