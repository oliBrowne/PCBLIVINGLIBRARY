"""A four-pad crystal that is not on pads 1 and 3 (ABS25: 1 and 4, 2026-12-24): the sheet's sentence gives every pad's role,
and KiCad's land of the part has to number the maker's pads the same way round.
Plain functions: python3 -m tests.run_all test_crystal_by_its_land_1224"""
from types import SimpleNamespace

from ecadlib import librarian as L, pin_sources as PS, rules as RU
from tests.fixtures_lite import lite
from tests.test_letters_on_the_outline_1224 import pdf

SAID = "Pin 2 and 3 are not connected to the GND (Floating)"
AT = {"1": (-2.75, -1.6), "2": (2.75, -1.6), "3": (2.75, 1.6), "4": (-2.75, 1.6)}            # seen from the top, y up
KICAD = '(footprint "X" (layer "F.Cu")\n' + "".join(f'  (pad "{n}" smd rect (at {x} {y} 270) (size 1.3 1.9) (layers "F.Cu"))\n' for n, x, y in (
    ("1", -1.6, -2.75), ("2", -1.6, 2.75), ("3", 1.6, 2.75), ("4", 1.6, -2.75))) + ")\n"       # y down
PINS = ("XTAL", "NC", "NC", "XTAL")


def reason(tmp, said=SAID, names=PINS, at=AT, w=1.3, land=KICAD, source="kicad:Crystal:Crystal_SMD_X-4Pin", what="CRYSTAL 32.7680KHZ 12.5PF SMD", **res):
    (tmp / "x.kicad_mod").write_text(land, encoding="utf-8")
    spec = {"name": "X", "package_type": "custom", "pin_count": 4, "pad_table": {
        "unit": "mm", "y_axis": "up", "view": "top", "pads": [{"number": n, "x": x, "y": y, "w": w, "h": 1.9} for n, (x, y) in at.items()]}}
    r = dict({"spec": spec, "symbol": {"pins": [{"num": n, "name": s} for n, s in zip("1234", names)]}, "needs_review": []}, **res)
    return L.Run.crystal_by_its_land(SimpleNamespace(out=tmp, rules=RU.DEFAULTS), {"footprint": {"source": source, "kicad_mod": "x.kicad_mod"}},
                                     r, {"data": pdf([(said, 60, 700)]), "search_description": what})


@lite
def test_the_sentence_and_the_land_together_settle_the_pads(tmp_path):
    assert "PDF page 1" in reason(tmp_path)
    turned = {n: (-x, -y) for n, (x, y) in AT.items()}
    assert reason(tmp_path, at=turned)                                       # the same land, turned half round


@lite
def test_a_mirrored_or_exchanged_numbering_is_held_though_every_read_has_it(tmp_path):
    for order in ("2143", "4321", "3214", "1432", "2134", "1243", "1324"):   # seen from below; two pads exchanged
        assert reason(tmp_path, at={m: AT[n] for n, m in zip("1234", order)}) is None, order
    assert reason(tmp_path, at={n: (x + (0.3 if n == "1" else 0), y) for n, (x, y) in AT.items()}) is None
    assert reason(tmp_path, w=1.6) is None                                   # another size


@lite
def test_a_land_read_as_sizes_only_has_no_numbers_of_the_sheets(tmp_path):
    sizes = {"name": "X", "package_type": "gullwing", "pin_count": 4, "pitch": 5.5, "lead_span": {"min": 3.8, "nom": 3.8, "max": 3.8},
             "land": {"pad_length": 1.3, "pad_width": 1.9, "pad_center": 1.6}}
    assert reason(tmp_path, spec=sizes) is None


@lite
def test_a_symbol_the_sentence_does_not_bear_out_is_held(tmp_path):
    for names in (("XTAL", "XTAL", "NC", "NC"), ("XTAL", "NC", "XTAL", "NC"), ("NC", "XTAL", "XTAL", "NC"),
                  ("XTAL", "GND", "GND", "XTAL"), ("OUT", "GND", "NC", "VCC")):
        assert reason(tmp_path, names=names) is None, names
    for said in ("", "Pins 2 and 3 are not connected to each other", "Pins 2 and 3 are not connected to pin 1", "2 and 3 are not connected",
                 SAID + ". Pin 2 and 4 are not connected.", "Pin 2 is not connected", SAID + " Pin 1: VCC"):
        assert reason(tmp_path, said=said) is None, said
    assert reason(tmp_path, what="XTAL OSC XO 32.7680KHZ") is None
    assert reason(tmp_path, source="datasheet:x") is None
    assert reason(tmp_path, needs_review=["X.pdf saved by your assistant doesn't mention X25: check it is this part's datasheet"]) is None


def test_the_text_alone_still_confirms_no_crystal_on_other_pads():
    pins = list(zip("1234", PINS))
    assert PS._crystal(pdf([(SAID, 60, 700)]), pins, "CRYSTAL 32.7680KHZ") is None
    assert PS._crystal(pdf([(SAID, 60, 700)]), pins, "CRYSTAL 32.7680KHZ", compared=True)["status"] == "agreed"
