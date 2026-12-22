"""Audit 2026-12-22: a part and the BOM lines it was made from. The line of a part was looked for by its value in the whole
BOM: a line took the footprint of another one, or found none at all, and of two lines that are one part only the first
was read. Each wrong list has its right twin.
Plain functions, no pytest needed: python3 -m tests.run_all test_own_lines_1222"""
import json

from ecadlib import altium365 as A365, bom_triage as T, ledger as LG, librarian as L, messages as M
from tests.fixtures_lite import lite

C6, C8, R6 = "C_0603_1608Metric", "C_0805_2012Metric", "R_0603_1608Metric"


def _run(folder, head, *rows, **kw):
    folder.mkdir(exist_ok=True)
    (folder / "bom.csv").write_text("\n".join((head, *rows)) + "\n", encoding="utf-8")
    items = L.run(folder / "bom.csv", out=folder / "out", sources=["standard"], offline=True, cache=folder / "cache", gen_step=False,
                  log=lambda *a, **k: None, **kw)
    return {i["name"]: i for i in items}


def _why(item):
    return " / ".join(item["hold_reasons"])


@lite
def test_a_line_without_a_footprint_never_takes_another_lines(tmp_path):
    head = "Designator,Value,Footprint,Description"
    for n, (rows, name) in enumerate((((f"C1,10uF,{C6},", "C2,10uF,,"), "CAP-10uF"),
                                      ((f"R1,10k,{R6},RES 10k 1%", "R2,10k,see drawing,RES 1k 1%"), "RES-10k"),
                                      ((f"C1,10uF,{C6},ceramic capacitor", "C2,10uF,,CAP CER 10uF 25V X5R"), "CAP-10uF"))):
        got = _run(tmp_path / f"a{n}", head, *rows)
        alone = _run(tmp_path / f"b{n}", head, rows[1])
        own = next(i for i in got.values() if i["name"] != name)
        assert own["status"] == "ready", own["hold_reasons"]                    # the line that has one is built as before
        assert got[name]["status"] == alone[name]["status"] == "held" and not got[name]["footprint"]["file"], got[name]
        assert got[name]["hold_reasons"] == alone[name]["hold_reasons"]          # what it says alone, and nothing of the other line
    got = _run(tmp_path / "right", head, f"C1,10uF,{C6},", f"C2,10uF,{C8},CAP 10uF 0805")
    assert [i["status"] for i in got.values()] == ["ready"] * 2 and got["CAP-0805-10uF"]["source"]["footprint"].endswith(C8)


@lite
def test_two_lines_of_one_value_are_each_compared_with_their_own_words(tmp_path):
    """The size stands only in the descriptions: every 10k line was compared with the first one's 0603."""
    got = _run(tmp_path / "a", "Designator,Value,Description", "R1,10k,RES 10k 1% 0603", "R2,10k,RES 1k 1% 0805", "R3,10k,RES 10k 1% 1206")
    assert {n: i["status"] for n, i in got.items()} == {"RES-0603-10k": "ready", "RES-0805-10k": "held", "RES-1206-10k": "ready"}, got
    assert "names another value" in _why(got["RES-0805-10k"]) and "0603" not in _why(got["RES-0805-10k"])


@lite
def test_a_list_without_a_value_column_is_read_whole(tmp_path):
    head = "Designator,Description,Footprint,Type"
    for n, (row, word) in enumerate(((f"C1,CAP CER 1uF 16V X7R,{C6},tantalum", "tantalum"), (f"R1,RES 10K 1%,{R6},wirewound", "wirewound"))):
        item, = _run(tmp_path / f"a{n}", head, row).values()
        assert item["status"] == "held" and word in _why(item), item["hold_reasons"]
    for n, row in enumerate((f"C1,CAP CER 1uF 16V X7R,{C6},ceramic", f"R1,RES 10K 1%,{R6},thick film")):
        item, = _run(tmp_path / f"b{n}", head, row).values()
        assert item["status"] == "ready", item["hold_reasons"]


OTHERS = ((f"C1,1uF,{C6},,,", f"C2,1uF,{C6},CAP 1uF 0805,,", "says 0805", "CAP 1uF 0603"),
          (f"C1,1uF,{C6},,,", f"C2,1u,{C6},CAP 1uF 0805,,", "says 0805", "CAP 1uF 0603"),
          (f"C1,1uF,{C6},,,", f"C2,1uF,{C6},,1206,", "column 'Package' says 1206", "0603"),
          (f"R1,10k,{R6},,,", f"R2,10k,{R6},RES 1k 1%,,", "names another value", "RES 10k 1%"),
          (f"R1,10k,{R6},,,RC0603FR-0710KL", f"R2,10k,{R6},RES 22K 1%,,RC0603FR-0710KL", "names another value", "RES 10K 1%"))


@lite
def test_every_line_of_a_part_is_asked(tmp_path):
    head = "Designator,Value,Footprint,Description,Package,MPN"
    for n, (first, second, why, right) in enumerate(OTHERS):
        for k, rows in enumerate(((first, second), (second, first))):            # whichever line comes first
            item, = _run(tmp_path / f"a{n}{k}", head, *rows).values()
            assert item["status"] == "held" and why in _why(item), (rows, item["hold_reasons"])
        cells = second.split(",")
        cells[3 if cells[3] else 4] = right
        item, = _run(tmp_path / f"b{n}", head, first, ",".join(cells)).values()
        assert item["status"] == "ready", (first, cells, item["hold_reasons"])


@lite
def test_the_hold_names_the_line_and_ends_with_its_correction(tmp_path):
    head, one, two = "Designator,Value,Footprint,Description", f"C1,1uF,{C6},", f'"C2,C3",1uF,{C6},CAP 1uF '
    item, = _run(tmp_path, head, one, two + "0805").values()
    said = M.explain(item["hold_reasons"][0])
    assert said["code"] == "librarian.chip_size_clash" and said["text"].startswith("BOM line C2, C3: The footprint built is a 0603 chip"), said
    state = json.loads((tmp_path / "out" / "librarian_state.json").read_text(encoding="utf-8"))
    (x, _), = state[item["name"]]["given"]["line"]["other_lines"]                # kept for the steps that come back to the part
    assert x["designator"] == "C2,C3" and "other_lines" not in x
    item, = _run(tmp_path, head, one, two + "0805").values()                      # the same list again: held once, not twice
    assert item["status"] == "held" and len(item["hold_reasons"]) == 1, item["hold_reasons"]
    item, = _run(tmp_path, head, one, two + "0603").values()                      # the line put right
    assert item["status"] == "ready", item["hold_reasons"]
    item, = _run(tmp_path, head, one, two + "0805").values()                      # and wrong again, on a finished part
    assert item["status"] == "held", item


@lite
def test_what_the_part_search_said_of_another_line_outlasts_a_search_that_fails(tmp_path, monkeypatch):
    """R2's LCSC number is a 1k: the hold must not go when the next run reaches no part search."""
    listing = {"src_lcsc": "1kΩ ±1% 100mW 0603 Chip Resistor - Surface Mount", "src_lcsc_mpn": "0603WAF1001T5E", "src_lcsc_package": "0603"}
    real, answers = T.triage, [True]

    def triage(lines, *a, **k):
        return [{**row, **(listing if ln.get("lcsc") == "C21190" and answers[0] else {})} for ln, row in zip(lines, real(lines, *a, **k))]
    monkeypatch.setattr(T, "triage", triage)
    head, one, two = "Designator,Value,Footprint,LCSC", f"R1,10k,{R6},", f"R2,10k,{R6},C21190"
    item, = _run(tmp_path, head, one, two).values()
    assert item["status"] == "held" and "BOM line R2: value" in _why(item), item["hold_reasons"]
    answers[0] = False
    for again in (None, []):                                                        # skipped as finished, and built again
        item, = _run(tmp_path, head, one, two, refresh=again).values()
        assert item["status"] == "held" and "BOM line R2: value" in _why(item), (again, item["hold_reasons"])


def test_the_plan_says_which_lines_each_part_was_made_from():
    lines = [{"designator": "R1", "value": "10k", "footprint": R6}, {"designator": "J3", "value": "", "dnp": True},
             {"designator": "R2", "value": "10k"}, {"designator": "R3", "value": "10K", "footprint": R6},
             {"designator": "U1", "mpn": "TPS62133-RGTR"}, {"designator": "J1", "mpn": "TPS62133RGTR"}]
    at = {}
    items = A365.plan(lines, made_from=at)
    assert sorted(sum(at.values(), [])) == [0, 2, 3, 4, 5] and set(at) == {i["name"] for i in items}, at      # (J3: a place left empty)
    assert at["RES-0603-10k"] == [0, 3] and at["RES-10k"] == [2] and at["TPS62133-RGTR"] == [4, 5], at
    assert json.dumps(items) == json.dumps(A365.plan(lines))                        # nothing of it goes into plan.json


def test_the_other_lines_kept_are_those_that_say_something_new():
    ln = {"designator": "C1", "value": "1uF", "footprint": C6, "description": "CAP 1uF", "other_cells": "Price: 0.1 | Voltage: 16V"}
    same = [dict(ln, designator="C2", qty="4"), {"designator": "C3", "value": "1UF"}, dict(ln, other_cells="Price: 0.2"), dict(ln, datasheet="http://x")]
    new = [dict(ln, designator="C5", description="CAP 1uF 0805"), dict(ln, designator="C6", other_cells="Voltage: 50V")]
    lines = [ln, *same, *new, *[dict(x, designator="C9") for x in new]]
    assert [x["designator"] for x, _ in L._other_lines(ln, lines, [{}] * len(lines))] == ["C5", "C6"]


@lite
def test_the_confirm_page_lists_the_parts_whose_own_line_would_take_a_footprint(tmp_path):
    from ecadlib import confirm as C
    (tmp_path / "footprints").mkdir()
    (tmp_path / "librarian").mkdir()
    _run(tmp_path / "librarian" / "b", "Designator,Value,Footprint,Description", f"R1,10k,{R6},", "R2,10k,,RES 10k 0805", "R3,10k,,RES 10k 1206")
    for n in ("bom.csv", "cache"):
        (tmp_path / "librarian" / "b" / n).rename(tmp_path / n)
    (tmp_path / "librarian" / "b" / "out").rename(tmp_path / "librarian" / "bom")
    for name, part in ((R6, "RES-0603-10k"), ("R_0805_2012Metric", "RES-0805-10k"), ("R_1206_3216Metric", "RES-1206-10k")):
        assert [t["part"] for t in C._takers(tmp_path, name)] == [part], name


@lite
def test_a_quantity_and_an_empty_mark_are_no_difference_between_two_lines(tmp_path):
    for n, (head, one, two) in enumerate((("Designator,Q-ty,Value,Footprint", f"C1,1,1uF,{C6}", f'"C2,C3",2,1uF,{C6}'),
                                          ("Designator,Q'ty,Value,Footprint", f"C1,1,1uF,{C6}", f'"C2,C3",2,1uF,{C6}'),
                                          ("Designator,Value,Footprint,Datasheet", f"C1,1uF,{C6},~", f"C2,1uF,{C6},https://example.com/c.pdf"))):
        item, = _run(tmp_path / f"a{n}", head, one, two).values()
        assert item["status"] == "ready", (head, item["hold_reasons"])
    item, = _run(tmp_path / "b", "Designator,Value,Footprint,Color", f"C1,1uF,{C6},red", f"C2,1uF,{C6},green").values()
    assert item["status"] == "held" and "described differently" in _why(item), item["hold_reasons"]      # another column still is one


@lite
def test_an_update_holds_a_part_an_older_version_released_on_another_lines_footprint(tmp_path, monkeypatch):
    head, one, two = "Designator,Value,Footprint,Description", f"C1,10uF,{C6},", "C2,10uF,,"
    real = L._line_for
    for n, kept in enumerate((False, True)):                    # kept: that version wrote down the line it built the part from
        folder = tmp_path / f"a{n}"
        monkeypatch.setattr(L, "_line_for", lambda it, lines, rows: real(it, [dict(x, footprint=x.get("footprint") or C6) for x in lines], rows))
        got = _run(folder, head, one, two)
        assert got["CAP-10uF"]["status"] == "ready" and got["CAP-10uF"]["source"]["footprint"].endswith(C6)      # as it was
        monkeypatch.setattr(L, "_line_for", real)
        if not kept:
            book = LG.Ledger(folder / "out")
            old = [json.loads(x) for x in book.path.read_text(encoding="utf-8").splitlines()]
            book.path.write_text("".join(json.dumps({k: v for k, v in e.items() if k != "built_from"}, sort_keys=True, ensure_ascii=False) + "\n"
                                         for e in old), encoding="utf-8")
        for _ in range(2):
            got = _run(folder, head, one, two)
            assert got["CAP-0603-10uF"]["status"] == "ready", got["CAP-0603-10uF"]["hold_reasons"]
            assert got["CAP-10uF"]["status"] == "held" and f"the BOM line changed ({C6} -> empty)" in _why(got["CAP-10uF"]), (kept, _why(got["CAP-10uF"]))


@lite
def test_a_value_read_from_a_description_is_not_cut_at_the_slash_of_its_watts(tmp_path):
    from ecadlib.altium_export import description_value as value
    for words, want in (("SMD RES 10K-1%-1/16W;0402", "10K-1%-1/16W"), ("SMD RES 0R-1/4W;0603", "0R-1/4W"), ("RES 10K 1/16W", "10K"), ("10R/2W", "10R"),
                        ("0R1/2W", "0R1"), ("4R7/3W", "4R7"), ("4.7K/1/4W", "4.7K"), ("4.7K-1/8W / 10K-1/8W", "")):
        assert value(words, "Resistors") == want, (words, value(words, "Resistors"))
    item, = _run(tmp_path, "Designator,Description,MPN,Manufacturer", "R1,SMD RES 10K-1%-1/16W;0402,RC0402FR-0710KL,YAGEO").values()
    assert item["status"] == "ready" and item["built_from"]["mpn"], item["hold_reasons"]
    assert next(p["value"] for p in item["parameters"] if p["name"] == "Value") == "10K-1%-1/16W"


@lite
def test_another_parts_designator_in_a_description_is_no_value(tmp_path):
    """'same part as R18/R19' was read as 0.18 and 0.19 ohm, now that every line of a part is compared; 'SHUNT R10 1%' is 0.1 ohm."""
    from ecadlib.altium_export import description_values as values
    for words in ("same part as R18/R19", "CH2 shunt (as R2)", "RES, see R4, R5 and R6", "sense resistor across the R12", "resistor in series with R7-R9",
                  "dropper from 15V_ISO (with R75 470R)", "current sense resistor with R5 (7 mOhm)", "EN divider, with R14 47k bottom"):
        assert not values(words, "Resistors", loose=True), (words, values(words, "Resistors", loose=True))
    for words, want in (("SHUNT R10 1% 2512", 0.1), ("shunt of R010", 0.01), ("RES R47, as R12", 0.47), ("RES 10K as R2", 1e4), ("10 k with R12", 1e4),
                        ("100k top, with R14 47k bottom", 1e5), ("RES same as R2, 10k 1%", 1e4), ("resistor for R2 10k 1%", 1e4)):
        assert [float(v) for _, v in values(words, "Resistors", loose=True)] == [want], (words, values(words, "Resistors", loose=True))
    assert not values("in parallel with C12 10uF", "Capacitors", loose=True) and len(values("CAP 100nF, in parallel with C12 10uF", "Capacitors")) == 1
    head = "Designator,Value,Footprint,Description,MPN"
    item, = _run(tmp_path / "a", head, "R2,100R,R_0805_2012Metric,CH1 shunt,RT0805BRD07100RL",
                 "R4,100R,R_0805_2012Metric,CH2 shunt (as R2),RT0805BRD07100RL").values()
    assert item["status"] == "ready", item["hold_reasons"]
    item, = _run(tmp_path / "b", head, "R2,100R,R_0805_2012Metric,CH1 shunt,RT0805BRD07100RL",
                 "R4,100R,R_0805_2012Metric,CH2 shunt R20 (as R2),RT0805BRD07100RL").values()
    assert item["status"] == "held" and "names another value" in _why(item), item["hold_reasons"]
