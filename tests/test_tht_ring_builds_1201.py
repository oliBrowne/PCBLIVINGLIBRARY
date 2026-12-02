"""Through-hole parts whose datasheet prints the hole but not the copper ring round it (clear-rate run 2026-12-01: a
JST PH header, a USB-B socket, two tactile switches and a relay were held unbuilt). The word "pad" made the entry read
as an exposed pad, so the part was held as "built without it"; the builder sizes such pads by KiCad's connector rule."""
from ecadlib import ds_route as DR, footprint_adv as FA


def header(unresolved, **pad):
    default = {"type": "tht", "drill": 0.7}
    default.update(pad)
    return {"package_type": "connector", "name": "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "pin_count": 2,
            "pitch": 2.0, "unresolved": unresolved,
            "pad_table": {"unit": "mm", "y_axis": "up", "origin": "pin1", "default_pad": default,
                          "pads": [{"number": "1", "x": 0, "y": 0, "shape": "rect"}, {"number": "2", "x": -2, "y": 0}],
                          "body": {"x1": -3.95, "y1": -1.7, "x2": 1.95, "y2": 2.8}}}


RING_WORDINGS = (
    "copper pad (annular ring) size: not printed, only the hole φ0.7 +0.1/0",          # B2B-PH-K-S
    "copper pad (annular ring) sizes for the 0.92 and 2.3 holes: not printed",               # 292303-1
    "copper pad / annular ring size (no land or pad size printed on any of the 9 pages; only hole diameter and hole spacing)",
    "copper pad (annular ring) diameter: not printed, only the 1±0.1 dia. hole",         # B3F-1000
    "pad (annular ring) diameter not printed: only hole size 5孔-φ1.3",               # SRD-05VDC-SL-C
)


def test_ring_round_a_printed_hole_builds():
    for u in RING_WORDINGS:
        s = header([u])
        assert DR.unread_copper(s) == [], u
        assert DR.hold_reasons({"spec": s, "needs_review": []}) == [], u


def test_ring_round_a_printed_hole_is_still_reviewed():
    for u in RING_WORDINGS:                     # built, not released: a person still checks the read
        assert DR.open_unresolved(header([u])) == [u], u


def test_pads_get_kicads_connector_size():
    pads = FA.table_layout(header([RING_WORDINGS[0]]))[0]
    FA.tht_pad_size(pads, 2.0)
    assert [(p["w"], p["h"], tuple(p["drill"])) for p in pads] == [(1.2, 1.7, (0.7, 0.7))] * 2   # KiCad PH: 1.2 x 1.75


def test_ring_entry_still_holds_without_printed_holes():
    s = header(["drill (not printed)", RING_WORDINGS[0]])
    s["pad_table"]["default_pad"].pop("drill")
    assert DR.unread_copper(s)                  # the hole is the read's guess: held as before


def test_ring_entry_still_holds_when_the_read_sized_the_pads():
    s = header([RING_WORDINGS[0]], d=1.2)       # the read gave a size it says it could not read
    assert DR.unread_copper(s)


def test_ring_entry_still_holds_when_a_pad_has_no_hole():
    s = header([RING_WORDINGS[0]])
    s["pad_table"]["pads"].append({"number": "3", "x": -4, "y": 0, "type": "smd", "w": 1, "h": 1})
    assert DR.unread_copper(s)


def test_exposed_pad_and_position_entries_still_hold():
    for u in ("exposed pad size not printed", "thermal pad dimensions not given", "EP size unclear",
              "pad spacing and size not printed", "pad positions not dimensioned, pad size 1.8 x 0.82"):
        assert DR.unread_copper(header([u])), u


def test_ring_regex():
    assert all(DR.RING_ONLY.search(u) for u in RING_WORDINGS)
    assert not DR.RING_ONLY.search("weight not stated")
