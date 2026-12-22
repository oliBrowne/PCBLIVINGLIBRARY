"""The extraction accuracy score: what counts as right, wrong, missing, disputed and unknown."""
import contextlib
import copy
import io
import json

from ecadlib.eval import extraction_score as X
from tests.fixtures_lite import lite

EMPTY = {"pins": [], "footprint": "", "numbers": None, "hand": {}, "skip": []}


def read(pins=(), doc="", pages=None, **spec):
    return {"part": "P", "ext": {"pins": [{"num": n, "name": s} for n, s in pins], "package": {"name": spec.pop("name", "")}},
            "spec": spec, "review": [], "pages": pages, "file": "", "error": "", "doc": doc}


def truth(**k):
    return dict(copy.deepcopy(EMPTY), **k)


def got(rd, tr, kind=None):
    return {(r["kind"], r["fact"]): r["verdict"] for r in X.facts(rd, tr) if kind in (None, r["kind"])}


def test_names_forgive_typesetting_never_a_bar():
    same = lambda a, b, **k: bool(X.same_name(a, b, [a], [b], **k))
    assert same("GPIO_1", "GPIO1") and same("V CC", "VCC", strict=True)
    assert not same("SHDN", "~{SHDN}") and not same("SHDN", "~{SHDN}", strict=True)
    assert not same("RD/SCLK", "~{RD}/SCLK", strict=True)
    assert same("~{RD}/SCLK", "~{RD}/SCLK", strict=True)
    assert same("VSS", "GND") and not same("VSS", "GND", strict=True)       # a KiCad spelling, not the printed one


def test_a_sign_is_a_name():
    assert X.same_name("-", "\u2212", ["-"], ["-"]) and not X.same_name("+", "-", ["+"], ["-"])
    t = truth(hand={"pins": {"1": ["-", "+"], "2": ["~"]}, "pins_all": True})
    assert set(got(read([("1", "+"), ("2", "~")]), t, "pin_name").values()) == {"right"}
    assert got(read([("1", "~"), ("2", "~")]), t)["pin_name", "1"] == "wrong"


def test_a_bridges_two_ends_are_opposite():
    t = truth(hand={"pins": {"1": ["-", "+"], "2": ["~"], "3": ["~"], "4": ["+", "-"]}, "pins_all": True})
    for a, b, want in (("+", "-", ["right"] * 2), ("-", "+", ["right"] * 2), ("+", "+", ["right", "wrong"])):
        v = got(read([("1", a), ("2", "~"), ("3", "~"), ("4", b)]), t)
        assert [v["pin_name", "1"], v["pin_name", "4"]] == want, (a, b)


def test_a_bar_over_part_of_a_name():
    assert not X.same_name("VCC_LO", "~{VCC}_LO", ["VCC_LO"], ["~{VCC}_LO"], strict=True)


def test_a_wide_range_or_a_wrong_nominal_is_not_right():
    for g, w in (({"min": 5, "max": 40}, 35.0), ({"min": 6.9, "nom": 9, "max": 9}, 7.0),
                 ({"min": 4.8, "nom": 9.9, "max": 5.0}, {"min": 4.8, "max": 5.0})):
        assert not X._dim_is(g, w, 0.05), (g, w)
    for g, w in (({"min": 6.9, "max": 7.1}, 7.0), ({"nom": 7}, 7.0), ({"max": 35.0}, 35.0), ({"nom": 4.9}, {"min": 4.8, "max": 5.0})):
        assert X._dim_is(g, w, 0.05), (g, w)


def test_kicad_only_confirms_hand_decides():
    k = truth(pins=[["1", "VDD"], ["2", "OUT"], ["3", "A"]])
    r = read([("1", "VCC"), ("2", "OUT"), ("4", "B")])
    v = got(r, k)
    assert v["pin_name", "1"] == "disputed" and v["pin_name", "2"] == "right"
    assert v["pin_number", "3"] == "disputed" and v["pin_number", "4"] == "disputed"
    k["hand"] = {"pins": {"1": ["VCC"], "2": ["OUT"], "3": ["A"]}, "pins_all": True}
    v = got(r, k)
    assert v["pin_name", "1"] == "right" and v["pin_number", "3"] == "missing" and v["pin_number", "4"] == "wrong"


def test_swapped_names_are_not_forgiven():
    t = truth(hand={"pins": {"1": ["IN"], "2": ["OUT"]}, "pins_all": True})
    v = got(read([("1", "OUT"), ("2", "IN")]), t)
    assert v["pin_name", "1"] == v["pin_name", "2"] == "wrong"


def test_pin_list_in_another_document():
    t = truth(pins=[["A1", "IO1"], ["A2", "GND"]], hand={"pins_elsewhere": True})
    assert not [k for k in got(read(), t) if k[0].startswith("pin_")]
    assert got(read([("A1", "A1")]), t)["pin_name", "A1"] == "unknown"


def test_package_not_printed():
    t = truth(hand={"package": {"body": False, "pitch": False}, "land": False})
    assert ("package", "pitch") not in got(read(), t)
    v = got(read(pitch=0.5, land={"pad_length": 1.0}), t)
    assert v["package", "pitch"] == "wrong" and v["land", "pad_length"] == "wrong"


def test_package_against_the_printed_ranges():
    t = truth(hand={"package": {"body": [{"min": 4.8, "max": 5.0}, {"min": 3.8, "max": 4.0}], "pitch": [1.27]}})
    body = dict(body_length={"min": 3.8, "max": 4.0}, body_width={"min": 4.8, "max": 5.0})
    assert got(read(pitch=1.27, **body), t)["package", "body"] == "right"          # which side is the length is free
    body["body_width"] = {"min": 5.8, "max": 6.2}                                  # the span over the leads
    assert got(read(pitch=1.27, **body), t)["package", "body"] == "wrong"


def test_kicad_missing_package_value_is_disputed():
    t = truth(footprint="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", numbers={"pads": [[str(i), 0, i, 1, 1, 0] for i in range(1, 9)]})
    assert got(read(), t)["package", "pitch"] == "disputed"


def test_land_values_ranges_and_missing():
    t = truth(hand={"land": {"pad_length": [1.25, 1.35], "pad_width": 0.4, "ep_across": {"any": [2.0, 3.0]}}})
    v = got(read(land={"pad_length": 1.3, "pad_width": 0.5, "ep_across": 3.0}), t, "land")
    assert v == {("land", "pad_length"): "right", ("land", "pad_width"): "wrong", ("land", "ep_across"): "right"}
    assert set(got(read(land={}), t, "land").values()) == {"missing"}
    t["hand"]["page"] = {"land": 9}
    assert "page not sent" in X.cause_hint(read(pages=[1, 2]), t, {"kind": "land", "fact": "pad_length", "got": None, "want": 1.3})


def test_tab_distance_does_not_depend_on_the_origin():
    t = truth(hand={"land": {"tab_pitch": 6.3}})
    for a, b in ((3.15, 3.15), (6.3, 0.0)):
        assert got(read(land={"pad_center": a, "tab_center": b}), t, "land")["land", "tab_pitch"] == "right"


def test_kicads_land_confirms_or_says_nothing():
    pads = [["1", -2.0, 0, 1.0, 0.5, 0], ["2", 2.0, 0, 1.0, 0.5, 0]]
    t = truth(numbers={"pads": pads}, footprint="X:Y")
    ok = got(read(land={"pad_length": 1.0, "pad_width": 0.5, "pad_center": 2.0}), t, "land")
    assert set(ok.values()) == {"right"}
    assert set(got(read(land={"pad_length": 1.4, "pad_width": 0.5}), t, "land").values()) == {"unknown"}


def test_a_hand_entry_holds_for_its_edition_only():
    t = truth(hand={"doc": ["abcd"], "package": {"pitch": 0.5}})
    assert got(read(pitch=0.65, doc="abcd1234"), t)["package", "pitch"] == "wrong"
    assert got(read(pitch=0.65, doc="ffff1234"), t)["package", "pitch"] == "unknown"
    assert got(read(pitch=0.65), t)["package", "pitch"] == "wrong"                 # edition not known: the entry is used


def test_the_split_never_moves():
    assert [X.half_of(m) for m in ("ABC-1", "abc1", "LM393DR", "7M-16.000MAAJ-T")] == ["tune", "tune", "check", "check"], \
        [X.half_of(m) for m in ("ABC-1", "abc1", "LM393DR", "7M-16.000MAAJ-T")]


def test_no_read_at_all_is_an_error():
    assert X.verdict(X.facts(None, truth()))["state"] == "error"
    assert X.verdict(X.facts(read(pitch=0.5), truth()))["state"] == "open"         # nothing to judge it by


@lite
def test_a_run_folder_and_the_check_half_stays_hidden(tmp_path):
    parts = json.loads((X.HERE / "aside.json").read_text(encoding="utf-8"))["parts"]
    assert {X.half_of(m) for m in parts} == {"tune", "check"}
    for i, (m, e) in enumerate(parts.items()):
        ext = {"pins": [{"num": n, "name": s} for n, s in e.get("pins") or []], "package": {"name": "X", "package_type": "other"}}
        (tmp_path / f"{i}.extraction.json").write_text(json.dumps({"part": m, "extraction": ext, "pdf": {"sha256": "ab12"}}), encoding="utf-8")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        X.main([str(tmp_path), "--set", "aside", "--parts", "--facts", *X.VERDICTS, "--json", str(tmp_path / "o.json")])
    text = out.getvalue() + (tmp_path / "o.json").read_text(encoding="utf-8")
    for m in parts:
        assert (json.dumps(m)[1:-1] in text or m in text) == (X.half_of(m) == "tune"), m
    assert {r["doc"] for r in X.load_reads(tmp_path).values()} == {"ab12"}


@lite
def test_an_assistant_pool_first_reads_only(tmp_path):
    for i, key in enumerate(("0123456789abcdef-x", "check-1", "pins-2")):
        d = tmp_path / f"p{i}"
        d.mkdir()
        (d / "job.json").write_text(json.dumps({"part": "P" if i == 0 else f"Q{i}", "key": key, "n_pages": 2}), encoding="utf-8")
        (d / "answer.json").write_text("{}", encoding="utf-8")                     # not an answer: an error, never a crash
    r = X.load_reads(tmp_path)
    assert list(r) == ["P"] and r["P"]["doc"] == "0123456789abcdef" and r["P"]["error"]


@lite
def test_the_hidden_folder_is_refused(tmp_path):
    d = tmp_path / "hidden_DO_NOT_TUNE"
    d.mkdir()
    try:
        X.load_reads(d)
    except SystemExit as e:
        assert "not opened" in str(e)
    else:
        raise AssertionError("opened")


@lite
def test_pins_after_the_apps_corrections(tmp_path):
    (tmp_path / "P.json").write_text(json.dumps({"pins": [{"num": "1", "name": "~{EN}"}]}), encoding="utf-8")
    r = dict(read([("1", "EN")]), file=str(tmp_path / "P.extraction.json"))
    t = truth(pins=[["1", "~{EN}"]])
    assert got(r, t)["pin_name", "1"] == "disputed" and got(X.with_final_pins(r), t)["pin_name", "1"] == "right"


def test_hand_truth_says_where_it_was_seen():
    for m, e in X.load_hand().items():
        assert e["why"] and e["checked"], m
        assert e.get("page") or e.get("pins_elsewhere"), m
        assert set(e) <= {"pins", "pins_all", "pins_elsewhere", "not_pins", "optional_pins", "package", "land", "land_all",
                          "land_optional", "pads", "page", "doc", "why", "checked"}, m
