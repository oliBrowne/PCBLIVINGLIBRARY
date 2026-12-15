"""A pad with no number is not a numbered pin.

MCP test 2026-12-15: the check read is told to give "number": "" to a pad the pages do not number
(crosscheck.SYSTEM_PADS). ESP32-S3-MINI-1's 8 unnumbered centre GND pads were sent that way, with role thermal, and
the pad-table check counted "" as one more pin: "pin_count is 65 but the table has 66 numbered pins", so the part could
never build. The table below is a small stand-in: 8 numbered pins round the edge and 4 unnumbered thermal pads."""
from ecadlib import footprint_adv as FA
from ecadlib.eval import gate


def _table(blank=""):
    pads = [{"number": str(i + 1), "x": -2.0, "y": 1.5 - i, "w": 0.8, "h": 0.4} for i in range(4)]
    pads += [{"number": str(i + 5), "x": 2.0, "y": -1.5 + i, "w": 0.8, "h": 0.4} for i in range(4)]
    pads += [{"number": blank, "x": x, "y": y, "w": 0.8, "h": 0.8, "role": "thermal"}
             for x in (-0.5, 0.5) for y in (-0.5, 0.5)]
    return {"unit": "mm", "y_axis": "up", "view": "top", "origin": "center",
            "default_pad": {"type": "smd", "shape": "rect"}, "pads": pads}


def _spec(blank=""):
    return {"name": "MODULE-8", "package_type": "custom", "pin_count": 8, "pad_table": _table(blank),
            "body_length": 5.0, "body_width": 5.0}


def test_unnumbered_thermal_pads_are_not_counted_as_a_pin():
    for blank in ("", " "):
        errs = [p["message"] for p in FA.check_pad_table(_spec(blank)) if p["level"] == "error"]
        assert not any("numbered pins" in m for m in errs), (repr(blank), errs)


def test_the_part_builds_and_says_its_own_pin_count():
    txt, rep, pads = FA._table(_spec(), "B")
    assert "| 8 pins" in rep["descr"]
    assert sum(1 for p in pads if not p["num"].strip()) == 4


def test_the_gate_counts_the_numbered_pins_only():
    assert gate._pin_count(_table()) == 8
    assert gate._pin_count(_table(" ")) == 8


def test_a_real_extra_pin_still_fails_the_count():
    spec = _spec()
    spec["pin_count"] = 7
    errs = [p["message"] for p in FA.check_pad_table(spec) if p["level"] == "error"]
    assert any("pin_count is 7 but the table has 8 numbered pins" in m for m in errs), errs
