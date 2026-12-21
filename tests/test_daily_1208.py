"""Daily MCP test 12-08. (1) With the assistant reading, a part whose datasheet prints its own land (TPS70933DBVR) was
held "waiting for your assistant's second read", and the standard land stayed even once it was answered: an assistant's
second read is the same reader on the same PDF, never an independent check. (2) SS-13D07VG4 and MSK-12C02 had no
numeric core (the only digits are in the last -segment), so the assistant's PDF that prints SS-13D07VG4 on every page
was held as "has no text to tell by (a scan?)"."""
from types import SimpleNamespace

from ecadlib import datasheet as D, librarian as L
from tests.fixtures_lite import lite


@lite
def test_an_assistant_is_never_asked_for_a_maker_land_second_read():
    st = {"footprint": {"source": "standard:SOT-23-5", "kicad_mod": "x.kicad_mod"}, "symbol": {"pins": [1]},
          "review": [], "verify": []}
    res = {"spec": {"land": {"pad_length": 1.1, "pad_width": 0.6, "pad_center": 2.6}}, "needs_review": []}
    run = SimpleNamespace(reader=SimpleNamespace(assistant=object(), estimate_only=False, cfg=None))
    assert L.Run.maker_land(run, st, res, {}, "SOT-23-5", None) is None
    assert st["verify"] == [], st["verify"]                         # nothing waits on the assistant
    assert any("not an independent check" in r and "standard land SOT-23-5 is used" in r for r in st["review"]), st


@lite
def test_an_mpn_whose_only_digits_are_in_its_last_segment_is_told_by_its_pdf():
    page = "SS-13D07VG4 slide switch. Rating 0.3 A 30 V DC. Contact resistance 50 mOhm max. " * 4
    for mpn in ("SS-13D07VG4", "MSK-12C02"):
        assert D.mentions_part([page.replace("SS-13D07VG4", mpn)], mpn) is True, mpn
    assert D.mentions_part([page], "MSK-12C02") is False                # another switch's sheet is still told apart
    assert D._numeric_core("ATTINY85-20PU", None) == len("ATTINY85")    # speed/package code still dropped
