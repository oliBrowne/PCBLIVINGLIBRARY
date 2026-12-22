"""An exposed pad the datasheet marks Do Not Connect is a pad, not a symbol pin (2026-12-16).

LTC2942-1 (Analog Devices datasheet, DFN-6 pin table): "Exposed Pad (Pin 7): Do Not Connect". The 12-08 paid read gave
it as a 7th pin "EP" typed no-connect, and KiCad's symbol has the 6 leads only. The pad stays in the footprint (pad 7);
a pad that is wired to a net (ground, thermal) is still a symbol pin, as before."""
from ecadlib import datasheet as D, ds_route as DR
from tests.test_merged_pads_sides_1029 import ext_for

SPEC = {"name": "DFN-6-1EP_2x3mm_P0.5mm", "package_type": "qfn", "pin_count": 6, "pitch": 0.5,
        "body_length": {"nom": 3.0}, "body_width": {"nom": 2.0}, "terminal_length": {"nom": 0.4},
        "terminal_width": {"nom": 0.25}, "pins_left_right": 3, "pins_top_bottom": 0,
        "exposed_pad": {"length": {"nom": 1.65}, "width": {"nom": 1.35}}}
LEADS = [{"num": str(i), "name": n} for i, n in enumerate(["SDA", "SCL", "GND", "VDD", "ALCC", "CHG"], 1)]


def run(pad):
    ext = ext_for(SPEC, LEADS + [pad])
    ext["pins"][-1]["type"] = pad["type"]                            # (ext_for types every pin passive)
    return D.process(ext, "LTC2942-1", "http://example.com/ds.pdf")


def test_a_do_not_connect_pad_is_not_a_symbol_pin():
    res = run({"num": "7", "name": "EP", "type": "nc"})
    assert [p["num"] for p in res["symbol"]["pins"]] == ["1", "2", "3", "4", "5", "6"], res["symbol"]["pins"]
    assert any("exposed pad 7" in r and "do not connect" in r for r in res["needs_review"]), res["needs_review"]
    assert len(res["sidecar"]["pins"]) == 7                          # the read's own list is kept whole


def test_a_pad_named_do_not_connect_in_words_too():
    res = run({"num": "7", "name": "Exposed Pad (DO NOT CONNECT)", "type": "passive"})
    assert len(res["symbol"]["pins"]) == 6, res["symbol"]["pins"]


def test_a_pad_on_a_net_stays_a_symbol_pin():
    res = run({"num": "7", "name": "GND", "type": "passive"})
    assert [p["num"] for p in res["symbol"]["pins"]][-1] == "7"


def test_a_lead_typed_no_connect_stays():
    leads = [dict(p, type="nc") if p["num"] == "5" else p for p in LEADS]
    ext = ext_for(SPEC, leads + [{"num": "7", "name": "GND"}])
    ext["pins"][4]["type"] = "nc"
    res = D.process(ext, "LTC2942-1", "http://example.com/ds.pdf")
    assert "5" in [p["num"] for p in res["symbol"]["pins"]]


def test_leaving_the_pad_out_is_no_failed_read():
    # review 2026-12-21: the pin left out on purpose was then called missing ("symbol: pins missing ['7']"), so a right
    # read came back incomplete, and a paid reader bought another one
    for pad in ({"num": "7", "name": "EP", "type": "nc"}, {"num": "7", "name": "Exposed Pad (DO NOT CONNECT)", "type": "passive"}):
        res = run(pad)
        assert DR.assess(res) == ("ok", []), (pad, DR.assess(res))


def test_a_ground_pad_typed_no_connect_keeps_its_pin():
    for name in ("GND", "AGND", "VSS", "GND/NC", "VOUT"):
        res = run({"num": "7", "name": name, "type": "nc"})
        assert [p["num"] for p in res["symbol"]["pins"]][-1] == "7", name
        assert DR.assess(res) == ("ok", []), (name, DR.assess(res))


def test_a_lead_really_missing_beside_the_pad_is_still_a_failed_read():
    ext = ext_for(SPEC, LEADS[:4] + LEADS[5:] + [{"num": "7", "name": "EP"}])
    ext["pins"][-1]["type"] = "nc"
    res = D.process(ext, "LTC2942-1", "http://example.com/ds.pdf")
    kind, why = DR.assess(res)
    assert kind == "incomplete" and any("pins missing ['5']" in w for w in why), (kind, why)
