"""Daily MCP test 12-07: the request to save a footprint the assistant generated showed every exposed-pad package one pad
short, said nothing of the exposed pad, and gave a two-sided DFN a land span top to bottom it does not have."""
from ecadlib import confirm as CF
from ecadlib.app import Workspace
from tests.fixtures_lite import lite

DFN = {"name": "DFN-8-1EP_3x3mm_P0.5mm_EP1.6x2.4mm", "package_type": "qfn", "pin_count": 8, "pitch": 0.5,
       "pins_left_right": 4, "pins_top_bottom": 0, "body_length": {"nom": 3.0, "tol": 0.05},
       "body_width": {"nom": 3.0, "tol": 0.05}, "terminal_length": {"min": 0.3, "max": 0.5},
       "terminal_width": {"min": 0.18, "max": 0.3}, "exposed_pad": {"length": {"nom": 1.6}, "width": {"nom": 2.4}}}


@lite
def test_the_facts_count_the_exposed_pad_and_a_dfn_has_one_land_span(tmp_path):
    f = Workspace(tmp_path, offline=True).footprint_facts(DFN)
    assert f["pads"] == 9 and f["exposed_pad"] == [1.6, 2.4]
    assert len(f["span"]) == 1                        # toe to toe across the two rows only
    line = CF._footprint_lines({"name": DFN["name"], "facts": f})[0]
    assert line.startswith("  9 pads (one is the exposed pad, 1.6 x 2.4 mm), pitch 0.5 mm"), line


@lite
def test_a_package_without_an_exposed_pad_is_shown_as_before(tmp_path):
    soic = {"name": "SOIC-8_3.9x4.9mm_P1.27mm", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27,
            "body_length": {"nom": 4.9}, "body_width": {"nom": 3.9}, "lead_span": {"min": 5.8, "max": 6.2},
            "terminal_length": {"min": 0.4, "max": 1.27}, "terminal_width": {"min": 0.31, "max": 0.51}}
    f = Workspace(tmp_path, offline=True).footprint_facts(soic)
    assert f["pads"] == 8 and f["exposed_pad"] == []
    assert "exposed pad" not in CF._footprint_lines({"name": soic["name"], "facts": f})[0]
