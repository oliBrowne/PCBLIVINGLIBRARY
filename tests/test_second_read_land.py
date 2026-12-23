"""A land that only the first read gives must not go out on "two agreeing reads": the second read has to be asked for it.
Found on MP2307DN-LF-Z (SOIC8N, exposed pad): pad_center 2.7 mm read as 2.5 or 2.9 was released, the land never compared."""
from ecadlib import crosscheck


def test_land_of_an_exposed_pad_gullwing_is_asked_of_the_second_read():
    spec = {"name": "SOIC-8-1EP_3.9x4.9mm_P1.27mm", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27,
            "body_length": {"min": 4.8, "max": 5.0}, "body_width": {"min": 3.8, "max": 4.0},
            "lead_span": {"min": 5.8, "max": 6.2}, "terminal_length": {"min": 0.41, "max": 1.27},
            "terminal_width": {"min": 0.33, "max": 0.51},
            "exposed_pad": {"length": {"min": 3.15, "max": 3.45}, "width": {"min": 2.26, "max": 2.56}},
            "land": {"pad_length": 1.6, "pad_width": 0.61, "pad_center": 2.7, "ep_across": 2.62, "ep_along": 3.51}}
    assert "pads" in crosscheck.critical(spec)["build"]


def test_a_second_reads_copy_of_the_land_decides():
    import copy
    ref = {"name": "SOIC-8-1EP_3.9x4.9mm_P1.27mm", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27,
           "body_length": 4.9, "body_width": 3.9, "lead_span": 6.0, "terminal_length": {"min": 0.41, "max": 1.27},
           "terminal_width": {"min": 0.33, "max": 0.51}, "exposed_pad": {"length": 3.3, "width": 2.4},
           "land": {"pad_length": 1.6, "pad_width": 0.61, "pad_center": 2.7, "ep_across": 2.62, "ep_along": 3.51}}
    ys = (1.905, 0.635, -0.635, -1.905)
    pads = [{"num": str(i + 1), "x": -2.7, "y": y, "w": 1.6, "h": 0.61} for i, y in enumerate(ys)] + \
        [{"num": str(8 - i), "x": 2.7, "y": y, "w": 1.6, "h": 0.61} for i, y in enumerate(ys)] + \
        [{"num": "9", "x": 0, "y": 0, "w": 2.62, "h": 3.51}]
    table = lambda ps: {"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": ps}
    second = {**{k: v for k, v in ref.items() if k != "land"}, "pad_table": table(pads)}
    status = lambda first, sec: crosscheck.compare(crosscheck.critical(first), crosscheck.critical(sec))
    assert "pads" in status(ref, second)["agreed"], status(ref, second)
    for key, wrong in (("pad_center", 2.5), ("pad_center", 2.9), ("pad_center", 3.2), ("pad_width", 0.9), ("pad_length", 1.2)):
        bad = copy.deepcopy(ref)
        bad["land"][key] = wrong
        assert status(bad, second)["status"] == "disagreed", (key, wrong)
        plain = {k: v for k, v in second.items() if k != "pad_table"}             # the second read gives no land: not compared
        assert "pads" in crosscheck.uncompared(crosscheck.critical(bad), [status(bad, plain)]), (key, wrong)
    # the sheet draws the land a quarter turn round (MP2307DN's: its rows along the top and bottom): the same land
    turned = dict(second, pad_table=table([dict(p, x=-p["y"], y=p["x"], w=p["h"], h=p["w"]) for p in pads]))
    assert "pads" in status(ref, turned)["agreed"], status(ref, turned)
    assert status(dict(ref, land=dict(ref["land"], pad_center=2.9)), turned)["status"] == "disagreed"
    # a land read with no thermal pad: the second read drew the maker's, larger than the package's own that is built
    lead_only = dict(ref, land={k: ref["land"][k] for k in ("pad_length", "pad_width", "pad_center")})
    assert "pads" in status(lead_only, second)["not_compared"]            # (the part waits for a person)
    # a sheet whose land sizes none: the leads' pads agree, the thermal pad stays the package's own size
    second = dict(second, pad_table=table(pads[:-1]))
    assert "pads" in status(lead_only, second)["agreed"]
    no_ep = {k: v for k, v in second.items() if k != "exposed_pad"}
    left = crosscheck.uncompared(crosscheck.critical(lead_only), [dict(status(lead_only, no_ep), status="agreed")])
    assert "ep_length" in left and "pads" not in left, left
