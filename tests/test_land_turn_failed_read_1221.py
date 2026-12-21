"""A read that fails on a blank foot with the maker's land only in its notes is asked for the land too (2026-12-21).

LTV-352T (Lite-On datasheet, p11 recommended land: pads 0.8 x 1.0, 6.5 mm across): the 12-08 paid read wrote the land in its
notes, left terminal_length blank, and failed; the land turn went out only for answers that passed, so EasyEDA's land,
0.7 mm off KiCad's, was built. The land sizes every pad and needs no foot, so the same turn now asks for it."""
import tempfile

from tests.test_ds_route import reader

SPEC = {"package_type": "gullwing", "pin_count": 4, "pitch": 2.54, "unresolved": ["terminal_length"]}
MSG = {"stop_reason": "end_turn", "content": []}


def test_a_failed_foot_with_land_in_notes_is_asked_for_the_land():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {})
        rd._judge = lambda job, rec: ("incomplete", ["unresolved: terminal_length"], {"spec": SPEC})
        rd._land_pages = lambda job: [11]
        kind, why = rd._verdict({"url": "https://example.com/x.pdf"}, MSG)
        assert kind == "incomplete" and why[0] == "unresolved: terminal_length", (kind, why)
        assert len(why) == 2 and why[1].startswith("land pattern:") and "pad_length" in why[1], why


def test_no_land_page_or_a_land_already_given_adds_nothing():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, {})
        rd._judge = lambda job, rec: ("incomplete", ["unresolved: terminal_length"], {"spec": SPEC})
        rd._land_pages = lambda job: []
        assert rd._verdict({"url": "https://example.com/x.pdf"}, MSG) == ("incomplete", ["unresolved: terminal_length"])
        done = dict(SPEC, land={"pad_length": 1.0, "pad_width": 0.8, "pad_center": 3.25})
        rd._judge = lambda job, rec: ("incomplete", ["unresolved: terminal_length"], {"spec": done})
        rd._land_pages = lambda job: [11]
        assert rd._verdict({"url": "https://example.com/x.pdf"}, MSG)[1] == ["unresolved: terminal_length"]
