"""A plain DIP whose read says honestly that no hole or land is printed gets KiCad's DIP land (2026-12-22).

Three DIPs of the 110-part benchmark were sent for more pages twice and then held with nothing built, by reads that were
right. 16550: the read named its package "PDIP-40_13.97x52.58mm", so the DIP rescue took it for no plain DIP-40, and it
gave the body as X, Y (13.97 across, 52.58 along). AM26LS31CN: TI's outline gives the body and the lead span but no
hole and no land. 27C256: "pad_table pad size" was listed unread beside "drill"; the drill alone was let through."""
from ecadlib import ds_route as DR, stdparts as SP

PINS = lambda n: [str(i) for i in range(1, n + 1)]
V = lambda lo, hi: {"min": lo, "nom": round((lo + hi) / 2, 3), "max": hi}
P16550 = {"name": "PDIP-40_13.97x52.58mm", "package_type": "custom", "pin_count": 40, "body_length": {"nom": 13.97},
          "body_width": {"nom": 52.58}, "unresolved": ["pitch", "lead_span", "drill", "land_diameter", "pad_table"]}
AM26 = {"name": "PDIP-16_6.35x19.3mm_P2.54mm", "package_type": "custom", "pin_count": 16, "pitch": 2.54,
        "body_length": V(6.10, 6.60), "body_width": V(18.92, 19.69), "lead_span": V(7.62, 8.26),
        "terminal_width": V(0.38, 0.53), "unresolved": ["drill", "land_diameter", "pad_table"]}
TI = "PART PACKAGE BODY SIZE (NOM)\nPDIP (40) 52.58 mm x 13.97 mm\n"


def job(read, n, texts, **kw):
    return SP.dip_job(read, PINS(n), dict({"package": f"DIP-{n}", "part": "X1"}, **kw), texts)[0]


def test_a_dip_named_with_its_sizes_is_a_plain_dip():
    assert job(P16550, 40, [TI]) == "DIP-40_W15.24mm"
    for name in ("DIP-40", "DIP-40_W15.24mm", "PDIP-40_W15.24mm_P2.54mm"):
        assert job(dict(P16550, name=name), 40, [TI]) == "DIP-40_W15.24mm", name


def test_sizes_that_are_not_this_dips_stop_it():
    for name in ("DIP-40_W25.4mm", "DIP-40_W10.16mm", "PDIP-40_P1.778mm", "PDIP-40_13.97x37.0mm", "PDIP-42_13.97x52.58mm",
                 "SDIP-40_13.97x52.58mm", "DIP-40_W15.24mm_SMD", "PDIP-40_6.35x52.58mm"):
        assert job(dict(P16550, name=name), 40, [TI]) is None, name


def test_a_drawn_dip_with_no_hole_or_land_printed():
    assert job(AM26, 16, ["N (R-PDIP-T**) outline"]) == "DIP-16_W7.62mm"
    wide = dict(AM26, name="DIP-28", pin_count=28, body_length=V(13.46, 13.97), body_width=V(35.0, 35.9),
                lead_span=V(15.24, 15.875))
    assert job(wide, 28, ["28P6"]) == "DIP-28_W15.24mm"


def test_a_drawn_dip_that_is_anything_else_stays_held():
    for change in ({"lead_span": V(9.4, 10.4)},                          # gull-wing or 10.16 mm lead form
                   {"lead_span": V(15.24, 15.875)},                      # 600 mil leads on a 300 mil body
                   {"terminal_width": V(0.6, 0.9)},                      # leads too wide for the 0.8 mm hole
                   {"pitch": 1.778}, {"pitch": None}, {"lead_span": None},
                   {"body_width": V(24.0, 25.0)},                        # longer than KiCad's body
                   {"unresolved": ["pad_table"]},                        # the hole is not said to be unprinted
                   {"unresolved": ["drill", "lead_span"]}, {"unresolved": ["drill", "pitch"]},
                   {"drill": {"nom": 0.9}}, {"land": {"pad_length": 1.0}}, {"terminal_length": {"nom": 3.2}},
                   {"description": "gull-wing lead form"}, {"package_type": "gullwing"}, {"pin_count": 14}):
        assert job(dict(AM26, **change), 16, ["outline"]) is None, change
    assert job(AM26, 16, []) is None                                     # no page text: no telling what is printed
    land = "PDIP-16 RECOMMENDED LAND PATTERN\n1.6 0.9 2.54 7.62\n"
    assert job(AM26, 16, [land]) is None                                 # the maker prints a land for it
    assert job(AM26, 16, ["outline"], search_description="Optocoupler 16-DIP") is None


def test_only_the_pad_size_of_a_plain_dips_table_is_let_through():
    table = {"unit": "mm", "y_axis": "down", "view": "top", "origin": "pin1", "footprint_origin": "pin1",
             "default_pad": {"type": "tht"},
             "arrays": [{"count": 14, "x": 0, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1, "number_step": 1},
                        {"count": 14, "x": 15.24, "y": 0, "dx": 0, "dy": 2.54, "first_number": 28, "number_step": -1}]}
    dip = {"package_type": "custom", "pin_count": 28, "name": "DIP-28_W15.24mm", "terminal_width": V(0.356, 0.559),
           "body_length": V(13.462, 13.97), "body_width": V(36.703, 37.338), "pitch": 2.54, "pad_table": table}
    for u in ("pad_table pad size", "pad size", "pad_table: pad size (not printed)", "pad diameter not given"):
        assert DR.unread_copper(dict(dip, unresolved=["drill", u])) == [], u
    for u in ("pad_table row spacing", "pad_table pad size and row spacing", "pad 3 size", "pad_table", "pad size blurred",
              "pad_table pad positions"):
        assert DR.unread_copper(dict(dip, unresolved=["drill", u])), u
    header = dict(dip, package_type="connector", name="HDR", pin_count=14, pad_table=dict(table, arrays=table["arrays"][:1]))
    assert DR.unread_copper(dict(header, unresolved=["drill", "pad_table pad size"]))   # one row: no DIP
