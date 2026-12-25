"""Audit 2026-12-21, usability: what a run, its review and its errors say to an engineer who does not know ecadlib (U6,
U8, U9, U15, U18, U19). Words only: which parts are released is not touched by anything tested here.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_usability"""
import contextlib, io, json, os, re

from ecadlib import firstrun as F, messages as M
from tests.fixtures_lite import lite, skip


# ------------------------------------------------------------------ U8: the advice never switches the part number rule off
def _held(why, n=3, **kw):
    return [{"part": f"P{i}", "status": "held", "why": why, "tried": "", **kw} for i in range(n)]


def test_u8_the_run_never_advises_to_stop_asking_for_the_part_number():
    """Taking the part number out of the required fields releases parts nothing identifies (2,185 in 360 real BOMs)."""
    both = "fields: Manufacturer Part Number is empty; fields: Description is empty"
    for why, rules in ((both, None), ("fields: Manufacturer Part Number is empty", None),
                       ("fields: MPN is empty; fields: Description is empty", {"parameters": {"names": {
                           "Manufacturer Part Number": "MPN"}}})):
        (msg, fix), = F.blockers(_held(why), rules)
        assert msg.startswith("3 parts are held only because of"), msg
        assert "required" not in fix and "take" not in fix, fix
        assert fix.startswith("add ") and "to the BOM" in fix, fix
    (_, fix), = F.blockers(_held("fields: Description is empty"))              # the description names no part: still said
    assert fix.endswith("or take Description out of [parameters] required in ecadlib.toml"), fix


# ------------------------------------------------------------------ U9: the hold reasons
NO_MPN = "fields: Manufacturer Part Number is empty"
CHIP = ("the BOM line's Value 'UUD1H101MNL1GS' says 'UUD1H101MNL1GS', which is not read as part of a plain two-pad chip "
        "capacitor (value, tolerance, rating, dielectric, size): with no part number the part is not released as a generic "
        "one; give its part number, or take the word out if it is a plain chip")
POLAR = ("the BOM line says 'Polarised' ('Capacitor (SMD Polarised Electrolytic)'): a capacitor with a + side is not a generic "
         "chip of its value and size; give its part number")
BOM_LINES = [          # raw reasons of real BOMs whose own sentence says to correct the BOM: 2,335 parts in 292 of 586
    "verify: BOM line J5, J6, J105, J106, J205: the line has no part number, and the column 'MANUFACTURER #' holds "
    "'PRPC023DAAN-RC', where 'PRPC023DAAN-RC' reads like a part number: that column is not read; if it is the part's number, "
    "put it in the MPN column (or name the column in [bom.columns]); if it is not, empty the cell",
    "verify: BOM line C2: row 98 has 10 cells but the header has 8 (an unquoted comma?): its cells after the comma are in the "
    "wrong columns; quote the cell or fix the row",
    "verify: BOM lines L8 and L7 have no part number and are built as one part IND-1210-15u (same value and footprint), but "
    "are described differently ('15uH, 1210 Inductor' vs 'Ferrite Bead, 1K@100MHz'): give them part numbers if they are two "
    "parts, or one description if they are one",
    "verify: BOM lines C1 C2 and C4 have no part number and are built as one part CAP-470uF (same value and footprint), but "
    "are described differently in other columns (board 'Main board' vs 'Power supply board'): give them part numbers if they "
    "are two parts, or the same cells if they are one",
    f"verify: BOM line C30 is one of 9 lines with no part number built as one part CAP-100uF (same value and footprint), and "
    f"{CHIP}",
    "verify: BOM lines U1 and U2 are one part TPS62130ARGTR but differ (Value 'TPS62130 3.3V Buck' vs 'TPS62130 1.2V Buck'): "
    "fix the BOM so the lines agree, or give them their own MPNs",
    "verify: BOM lines R21 and R24 are one part RES-1206-0R on two footprints ('R_1206_3216Metric' vs 'R_0805_2012Metric'): "
    "give the lines their own MPNs or one footprint",
    "verify: BOM line C16: the MPN cell holds 490-10756-2-ND, a DigiKey order number, not the maker's part number: left out "
    "of the MPN (kept as the DigiKey part number); put the maker's part number in the MPN column",
    "verify: BOM line C1: the 'Manufacturer / Part Number' cell 'Generic 470uF' could not be read as a maker and a part "
    "number: write the maker and the part number in their own columns",
    "verify: BOM line ?: the cell under 'Origin' is longer than 1000 characters and was not read whole: what it says about "
    "the part past that is not known: shorten the cell",
    f"{NO_MPN}: {CHIP}", f"{NO_MPN}: {POLAR}",
    "fields: Value 'Cap' has no number, so it names no capacitance: write the value in the BOM",
    "fields: Value 'DNP' says the part is not fitted, but the library part still needs its resistance: write the value in the "
    "BOM and mark the line DNP in its own column",
    "fields: Value '10nF' is a capacitance, but the part is a resistor (its folder is Resistors): the BOM's value and its part "
    "do not match; fix the BOM line",
    "fields: name '10_µF_≥10_V' has characters Altium libraries can't store ('≥'); rename it: named '10_µF__10_V' instead",
    "fields: name 'Orange\\tSML210' has a line break or control character ('\\t'); rename it: named 'Orange_SML210' instead",
    "footprint: chip size: MPN C0603X104K5RACTU is a 0603 C but the footprint is C_0402_1005Metric (0402): the BOM's footprint "
    "and its part number name two sizes; fix the BOM line",
    "verify: thermistor: NTC or PTC is not said by the line, its part number or the part search; write it in the description",
]


def test_u9_a_reason_to_correct_the_bom_never_says_release_it_anyway():
    for raw in BOM_LINES:
        e = M.explain(raw)
        assert e["code"] not in ("verify.other", "footprint.other", "other"), (raw, e)
        assert "elease" not in e["fix"] and "approve" not in e["fix"], (raw, e["fix"])
        assert "run again" in e["fix"], (raw, e["fix"])
        words = e["text"] + " " + e["fix"]
        for inner in ("MPN cell holds" if "order number" not in raw else "~", "plain two-pad", "generic", "verify:", "fields:"):
            assert inner not in words, (inner, words)


def test_u9_the_words_of_the_most_common_reasons():
    say = lambda raw: (M.explain(raw)["text"], M.explain(raw)["fix"])
    assert say(NO_MPN) == ("There is no manufacturer part number, so nothing says which part this is.",
                           "Add it to the BOM line, in a column named MPN, then run again.")
    assert say(BOM_LINES[0]) == (
        "The BOM line J5, J6, J105 (and 2 more) has no part number, but its column 'MANUFACTURER #' holds 'PRPC023DAAN-RC', "
        "which looks like one. ecadlib does not read that column.",
        "If it is the part number, copy it into the MPN column; if the BOM has none, rename that column to MPN. If it is not, "
        "give the line its part number or empty the cell. Then run again.")
    assert say(BOM_LINES[1])[0] == ("Row 98 of the BOM (C2) has 10 cells but the header has 8, so its cells are in the wrong "
                                    "columns.")
    text, fix = say(BOM_LINES[4])                                         # was 60+ words
    assert text == ("The BOM line C30 has no part number, and its Value says 'UUD1H101MNL1GS', so it may not be a plain chip "
                    "capacitor."), text
    assert fix == ("Add the part number to the BOM line, or write its value (100nF) if it is a plain chip. Then run "
                   "again."), fix                                         # (it is the whole Value: never "take it out")
    text, fix = say(BOM_LINES[4].replace("Value 'UUD1H101MNL1GS'", "Value '100uF UUD1H101MNL1GS'"))
    assert fix == ("Add the part number to the BOM line, or take 'UUD1H101MNL1GS' out if it is a plain chip. Then run "
                   "again."), fix
    text, fix = say("verify: symbol Transistor_FET:DMG1012T matched by name + ordering suffix '7' (check the variant)")
    assert "ordering suffix" not in text and "'7'" in text and "pins" in text and "datasheet" in fix, (text, fix)
    text, _ = say("verify: symbol A:B1 matched by name with KiCad x wildcards, but the MPN also fits A:B2, whose pinout differs "
                  "(check the variant)")
    assert "A:B2" in text and "other pins" in text, text                  # the other symbol is still named
    assert say("verify: symbol A:B1x matched by name with KiCad x wildcards")[0] == ("The symbol A:B1x covers several versions of "
                                                                                     "this part.")
    text, _ = say("verify: footprint Resistor_SMD:R_0603_1608Metric chosen by shortest KiCad name starting with "
                  "'Resistors_SMD:R_0603': compare with the datasheet land pattern")
    assert text.endswith("it is the shortest KiCad name that starts with 'R_0603'."), text       # not with the BOM's library


def test_u9_the_second_half_of_a_reason_is_kept():
    e = M.explain("fields: Value is empty: the part's Comment shows it ('=Value'), so the placed part would show no value; add a "
                  "Value column to the BOM or write the value in the description")
    assert e["text"] == "Value is empty, so the placed part would show no value." and "Value column" in e["fix"], e
    e = M.explain(f"{NO_MPN}: {POLAR}")
    assert "'Polarised'" in e["text"] and "+ side" in e["text"], e
    e = M.explain("fields: Tolerance is empty: the house rules ask for it")   # a reason nobody has written yet
    assert e["text"] == "Tolerance is empty: the house rules ask for it.", e
    e = M.explain("fields: Tolerance is empty")
    assert e["text"] == "Tolerance is empty." and "Tolerance" in e["fix"], e


def _why(hold, tried=(), name="X1"):
    item = {"name": name, "status": "held", "hold_reasons": hold, "librarian": {"tried": list(tried), "review": []}}
    return [(e["text"], e["fix"]) for e in M.explain_all(hold, item)]


def test_u9_a_missing_symbol_or_footprint_says_why():
    sym, fp, desc = "files: no symbol model (.SchLib)", "files: no footprint model (.PcbLib)", "fields: Description is empty"
    got = _why([sym, NO_MPN, desc])
    assert got[0][0] == "There is no symbol yet: without a part number there is nothing to look one up with.", got
    assert got[2][0] == "The description is empty: without a part number none can be looked up.", got
    assert _why([sym])[0][0] == "There is no symbol for this part yet.", got       # (it has one: the datasheet can help)
    none, odd, own = (["kicad: no footprint for 'X1'"], ["kicad: no footprint for 'HDR2X30'"],
                      ["kicad: no footprint for 'pmd:ADI_LGA-16'"])
    assert _why([fp], none)[0][0] == "There is no footprint yet: the BOM line names none that ecadlib knows."
    assert _why([fp], odd)[0][0] == "There is no footprint yet: ecadlib does not know 'HDR2X30', the one the BOM line names."
    text, fix = _why([fp], own)[0]
    assert "'pmd:ADI_LGA-16'" in text and "`ecadlib setup`" in fix and "--lib" in fix, (text, fix)
    assert _why([fp])[0][0] == "There is no footprint for this part yet."          # nothing says what the BOM named
    assert "read its datasheet" in fix and "read its datasheet" not in _why([fp, NO_MPN], odd)[0][1]    # it has a part number
    for name in ("0603", "SOT223", "SO8"):                                         # a package ecadlib does know
        text, fix = _why([fp, NO_MPN], [f"kicad: no footprint for '{name}'"])[0]
        assert "does not know" not in text and "standard package" not in fix and "what the part is" in fix, (text, fix)
        assert _why([fp], [f"kicad: no footprint for '{name}'"])[0][1].startswith("Have ecadlib read its datasheet")


def test_u9_an_order_number_on_the_line_is_not_nothing():
    hold = [NO_MPN, "files: no symbol model (.SchLib)", "fields: Description is empty"]
    item = {"name": "U1", "status": "held", "hold_reasons": hold, "librarian": {"tried": [], "review": []},
            "parameters": [{"name": "Supplier 1", "value": "LCSC"}, {"name": "Supplier Part Number 1", "value": "C129366"}]}
    said = M.explain_all(hold, item)
    assert all("order number" in e["text"] and "Check the order number and run again" in e["fix"] for e in said), said
    assert len(said) == 3, said
    assert "order number" not in " ".join(e["text"] for e in M.explain_all(hold, dict(item, parameters=[])))


def _item(name, *hold):
    return {"name": name, "status": "held", "hold_reasons": list(hold), "librarian": {"tried": [], "review": [], "notes": []},
            "source": {}, "parameters": []}


def _line(refs, col="MFP", cell="LTC3245EDE"):
    return (f"verify: BOM line {refs}: the line has no part number, and the column {col!r} holds {cell!r}, where {cell!r} reads "
            "like a part number: that column is not read; if it is the part's number, put it in the MPN column (or name the "
            "column in [bom.columns]); if it is not, empty the cell")


def _explained(*hold, **item):
    return [(e["text"], e["fix"]) for e in M.explain_all(hold, {"name": "X1", "hold_reasons": hold, **item})]


def test_u9_the_same_said_of_several_bom_lines_is_said_once():
    (text, _), = _explained(_line("C1"), _line("C4,C7"), _line("R2, R3"))
    assert text.startswith("The BOM lines C1, C4, C7 (and 2 more) have no part number, but their column 'MFP' holds"), text
    assert len(_explained(_line("C1"), _line("C4", cell="LTC3245IDE"))) == 2        # (two numbers: two lines to correct)


def test_u9_an_order_number_that_differs_is_called_one():
    text = M.explain("verify: BOM lines D1 and D2 are one part LED but differ (Supplier Part Number 1 'C2286' vs 'C2290'): fix the "
                     "BOM so the lines agree, or give them their own MPNs")["text"]
    assert text == "The BOM lines D1 and D2 are the same part, LED, but the lines differ in order number 'C2286' vs 'C2290'.", text


def test_u9_a_column_that_holds_the_values_is_told_from_one_with_part_numbers():
    text, fix = _explained(_line("C1", "Designation", "1N4148W"), cleared=["Value"])[0]      # (the line has no Value)
    assert "no part number and no value, but its column 'Designation' holds '1N4148W'" in text, text
    assert "rename it to Value (or put value = 'Designation' under bom.columns" in fix and "rename it to MPN" in fix, fix
    text, fix = _explained(_line("C1", "", "1N4148W"), cleared=["Value"])[0]
    assert "its column without a name holds" in text and "bom.columns" not in fix, (text, fix)
    assert "to Value" not in _explained(_line("C1"))[0][1]


def test_u9_a_header_that_is_not_separated_is_named_and_said_first():
    row = ("verify: BOM line C1: row 3 has 6 cells but the header has 1 (an unquoted comma?): its cells after the comma are in "
           "the wrong columns; quote the cell or fix the row")
    got = _explained(NO_MPN, "fields: Description is empty", row)
    assert got[0][0].startswith("The header of the BOM is one cell, but its rows have 6") and len(got) == 3, got
    assert "separator" in got[0][1] and "quotes" not in got[0][1] and "Do this first" in got[0][1], got
    assert "Do this first" not in _explained(row)[0][1]                             # (nothing else to settle)


def test_u9_the_missing_value_of_a_chip_is_said_before_what_follows_from_it():
    hold = (NO_MPN, "fields: Description is empty", "fields: Value 'Cap' has no number, so it names no capacitance: write the value "
            "in the BOM")
    got = _explained(*hold, folder="Components/Capacitors")
    assert got[0][0].startswith("Value 'Cap' has no number") and "Do this first" in got[0][1] and len(got) == 3, got
    got = _explained(*hold, folder="Components/ICs")                    # an IC is found by its number, not by its Value
    assert got[0][0].startswith("There is no manufacturer part number") and "Do this first" not in str(got), got


def test_u9_a_part_with_a_number_says_how_its_datasheet_gets_read():
    for tried, how in (("datasheet: no datasheet URL known", "Add a link to its datasheet in a BOM column named Datasheet"),
                       ("needs datasheet reader (no API key): https://x.test/a.pdf (page 1)", "Set up datasheet reading (`ecadlib setup`"),
                       ("datasheet: --offline: datasheet not read", "Run again without --offline"),
                       ("datasheet: waiting for your OK to read it with AI (https://x.test/a.pdf)", "Press Read with AI"),
                       ("datasheet: waiting for your OK to read it with AI (after a web search for it)",
                        "Press Read with AI (it shows the cost first), so that ecadlib can search the web for its datasheet"),
                       ("kicad: no symbol", "Have ecadlib read its datasheet and draw one")):
        text, fix = _why(["files: no symbol model (.SchLib)"], [tried])[0]
        assert fix.startswith(how) and fix.endswith(", or pick a symbol yourself."), (tried, fix)


def test_u9_a_value_that_says_none_is_shown():
    raw = ("fields: Value is empty: the part's Comment shows it ('=Value'), so the placed part would show no value; add a Value "
           "column to the BOM or write the value in the description")
    assert _explained(raw, parameters=[{"name": "Value", "value": "?"}]) == [
        ("The Value on the BOM line is '?', which says no value.", "Write the value there, then run again.")]
    assert "add a Value column" in _explained(raw, parameters=[{"name": "Value", "value": ""}])[0][1]
    fix = M.explain("fields: Value 'Cap' has no number, so it names no capacitance: write the value in the BOM")["fix"]
    assert fix.endswith("then run again (a plain chip with a value needs no part number)."), fix


def test_u9_the_advice_for_pins_pads_and_packages_can_be_followed():
    say = lambda raw: (M.explain(raw)["text"], M.explain(raw)["fix"])
    assert say("pins: pads without a symbol pin: 3-4")[1].endswith("release it anyway only if they are mounting pads that need no net.")
    assert "release it anyway" in say("footprint: pin1: no pad numbered 1")[1]            # no jack (T, R, S) has a pad 1
    assert "release it anyway if it needs none (a logo" in say("footprint: courtyard: no courtyard on F.CrtYd")[1]
    text, fix = say("pins: the symbol links footprint SOT-23_ALT, not the part's SOT-23")
    assert "Altium would place the linked one" in text and "release" not in fix, (text, fix)     # it would place a wrong one
    text, fix = say("verify: footprint sma-edge: copper not written to the .PcbLib (B.Cu x2, Edge.Cuts x1, text on F.Cu x1); draw "
                    "it in Altium or choose another footprint")
    assert "also has 2 shapes on B.Cu (the bottom copper), 1 shape on Edge.Cuts (the board outline), 1 text on F.Cu," in text, text
    assert fix.startswith("If you only use KiCad, release it anyway. For Altium, pick another footprint"), fix
    assert say("verify: symbol pinout Q_NMOS_GSD from the BSS138LT1G (onsemi) family table (ecadlib.stdparts): check pins 1-3 "
               "against the datasheet")[1].startswith("Check pins 1-3 against the datasheet")    # (a space in the number)
    assert say("footprint: chip size: MPN 0468003.NR is a 1206 F but the footprint is 0603 (0603): the BOM's footprint and its "
               "part number name two sizes; fix the BOM line")[0].endswith("0468003.NR is a 1206 part, but the footprint is 0603.")
    text, fix = say("verify: thermistor: NTC or PTC is not said by the line, its part number or the part search; write it in the "
                    "description")                            # (test points TH2, TH3; a 4.7k "thermistor pull-up")
    assert "takes this part for a thermistor" in text and "If it is no thermistor" in fix, (text, fix)
    text, _ = say("verify: footprint Diode_SMD:D_SMA: KiCad's symbol is Vishay's part; onsemi's SS34 may be in another package (no "
                  "case text confirms it): compare with the datasheet")
    assert text.endswith("onsemi's SS34 may be in another package."), text


def test_u9_where_the_bom_and_the_symbol_name_two_footprints_the_used_one_is_said():
    raw = ("verify: footprint: the BOM names SODFL3718X115 but the symbol's Footprint property is Diode_SMD:D_SOD-123: check which "
           "package the part comes in")
    for source, end in (("kicad:Diode_SMD:D_SOD-123", "names Diode_SMD:D_SOD-123. ecadlib used the symbol's."),
                        ("kicad:Diode_SMD:D_SMA", "names Diode_SMD:D_SOD-123. ecadlib used Diode_SMD:D_SMA."),
                        (None, "names Diode_SMD:D_SOD-123.")):
        text, fix = _explained(raw, source={"footprint": source})[0]
        assert text.endswith(end) and "If the footprint used is that one, release it anyway" in fix, (text, fix)


def test_u9_a_fix_that_holds_for_ten_reasons_is_said_once():
    from ecadlib import review_cli as RV, term as TM
    hold = [f"footprint: copper: pads 2 and {n} overlap by 2.286 mm" for n in (7, 8, 9)] + [NO_MPN]
    out = io.StringIO()
    RV.show_part(TM.Term(out, width=100), {"name": "X1", "status": "held", "hold_reasons": hold}, "plan.json", {})
    said = " ".join(out.getvalue().split())
    assert said.count("overlap by") == 3 and said.count("fix: Pick another footprint or fix the pad sizes") == 1, said
    assert said.count("fix: Add it to the BOM line") == 1, said


def test_u9_the_review_says_an_equal_reason_once_at_the_top():
    from ecadlib import reports as R
    items = [_item(f"P{i}", NO_MPN, "fields: Description is empty") for i in range(40)]
    items[7]["hold_reasons"].append("pins: symbol pins without a pad: 9")
    items.append(_item("Q1", "pins: symbol has no pins"))
    doc = R.review_doc(items, "b.csv")
    md, page = R.to_md(doc), R.to_html(doc)
    said, nxt = "There is no manufacturer part number, so nothing says which part this is.", "Add it to the BOM line, in a column"
    for out in (md, page):
        assert out.count(said) == 1 and out.count(nxt) == 1, out.count(said)
        assert out.index(said) < out.index("Held: fix these first (41)")       # before the parts
    top = md.split("## Held: fix these first (41)")[0]
    assert "## Reasons shared by three or more parts" in top and "40 parts" in top and "P0, P1, P2" in top, top
    own = md.split("### P7 (held)")[1].split("### P8")[0]
    assert "Symbol pin 9 has no pad on the footprint." in own and "reasons 1 and 2" in own, own    # its own, and which shared
    alone = md.split("### Q1 (held)")[1]
    assert "The symbol has no pins." in alone and "reasons 1" not in alone, alone                  # said by one part: there
    two = R.to_md(R.review_doc([_item("Q1", NO_MPN), _item("Q2", NO_MPN)], "b.csv"))
    assert two.count(said) == 2 and "reason 1" not in two, two                                  # two parts: no list to jump to


@lite
def test_u9_every_place_that_shows_a_held_part_gives_the_same_cause(tmp_path, monkeypatch):
    """The page, its queue, the MCP answer, a request to confirm, the KiCad and Altium dialogs, the reports, the commands."""
    import json
    from ecadlib import altium_menu as AM, confirm as CF, kicad_export as KX
    from ecadlib.app import Workspace
    monkeypatch.chdir(tmp_path)
    ws = Workspace(tmp_path / "ws", [], providers=["digikey"], offline=True)
    bom = ws.save_upload("b.csv", b"Designator,Value,Footprint,MPN,Description\nJ1,SWD,HDR2X30,,\nR1,10k,0402,,RES 10k 0402\n")
    ws.librarian_run(bom, sources=["standard"])
    plan = ws._plan(bom)[1]
    items = json.loads(plan.read_text(encoding="utf-8"))
    j1 = next(i for i in items if i["status"] == "held")
    j1["librarian"]["tried"].append("kicad: no footprint for 'HDR2X30'")
    plan.write_text(json.dumps(items), encoding="utf-8")
    rc, table = _cli("release-check", plan)
    shown = {"table": table, "report": (plan.parent / "release_check.md").read_text(encoding="utf-8"),
             "queue": str(ws.held_parts(bom)["held"]), "page": str(ws.library_parts(bom, False)["parts"][0]["reasons"]),
             "confirm": "\n".join(CF.describe({"kind": "release_anyway", "show": {"parts": [j1["name"]], "plan": str(plan)}})),
             "write out": "\n".join(CF.describe({"kind": "export_held", "show": {"parts": [j1["name"]], "plan": str(plan)}})),
             "kicad": str(KX.export(plan, tmp_path / "k", "k", log=lambda *a: None)["skipped"]),
             "resolve list": _cli("resolve", plan, "list")[1], "resolve show": _cli("resolve", plan, "--part", j1["name"], "show")[1],
             "review": _cli("review", plan, "--yes", "--offline", "--limit", "0")[1]}
    for where, text in shown.items():
        text = text.replace("\\'", "'")
        assert "ecadlib does not know 'HDR2X30'" in text or where == "table" and "without a part number" in text, (where, text)
        assert "no footprint for this part yet" not in text and "no symbol for this part yet" not in text, (where, text)
    j1["hold_reasons"] = [r for r in j1["hold_reasons"] if not r.startswith("files:")]
    assert AM.releasable(j1) == [e["text"] for e in M.explain_all(j1["hold_reasons"], j1)] and "without a part number" in str(AM.releasable(j1))


# ------------------------------------------------------------------ U9: the commands `ecadlib review --yes` prints work as printed
def _printed(text, start):
    """The words of each command printed after `start` (a Windows path read with /)."""
    import shlex
    return [shlex.split(ln.split(start, 1)[1].split("  # ")[0].replace("\\", "/")) for ln in text.splitlines()
            if ln.strip().startswith(start)]


def test_u9_a_release_anyway_is_printed_only_where_every_next_step_ends_in_one():
    from ecadlib import review_cli as RV
    said = lambda *hold: [c for _, c in RV.fix_commands("p.json", {"name": "C1", "hold_reasons": list(hold)}, [])]
    guess = "verify: footprint SOT-23 chosen by name: compare with the datasheet land pattern"
    assert M.explain(guess)["code"] == "librarian.footprint_guess", M.explain(guess)
    assert said(guess) == ['ecadlib release-check p.json --allow C1 --reason "compared with the datasheet"']
    assert said("verify: look at it") == ['ecadlib release-check p.json --allow C1 --reason "checked by hand"']
    for hold in ([NO_MPN], [guess, NO_MPN], [guess, "files: no symbol model (.SchLib)"], BOM_LINES[:1], [],
                 [guess, "pins: pads without a symbol pin: 4"], ["pins: symbol pins without a pad: 9-17"]):
        assert said(*hold) == [], hold                        # the BOM line is to be corrected, a file is missing, pins differ
    for code, (_, fix, _) in M.CODES.items():                 # no other wording of "release it" goes unseen
        said_so = re.search(r"\brelease\b", fix) and code != "approval.changed"
        assert bool(RV.ANYWAY.search(fix)) == bool(said_so), (code, fix)


@lite
def test_u9_the_commands_of_a_review_run_as_printed(tmp_path, monkeypatch):
    import json
    from ecadlib import ledger as LG
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ECADLIB_USER", "ann")
    (tmp_path / "my bom.csv").write_text("Designator,Value,Footprint,MPN,Description\nR1,10k,0402,ERJ-2RKF1002X,RES 10k 0402\n"
                                         "C3,,0402,,\nC4,22n,0402,,CAP 22nF 0402\n", encoding="utf-8")
    assert _cli("librarian", "my bom.csv", "--offline", "--sources", "standard")[0] == 2
    plan = tmp_path / "out" / "librarian" / "plan.json"
    items = json.loads(plan.read_text(encoding="utf-8"))
    r1 = next(i for i in items if "10k" in i["name"])["name"]
    next(i for i in items if i["name"] == r1)["verify"] = ["look at the drawing"]      # held for a person's look
    plan.write_text(json.dumps(items), encoding="utf-8")
    _cli("release-check", "out/librarian/plan.json")
    rc, out = _cli("review", "out/librarian/plan.json", "--yes", "--offline")
    assert rc == 2 and "C3" in out and "--allow C3" not in out, out
    (allow,), (again,) = _printed(out, "if it is right: ecadlib"), [w for w in _printed(out, "ecadlib") if w[0] == "librarian"]
    _cli(*allow)                                              # (exit 2: C3 is still held)
    now = {i["name"]: i["status"] for i in json.loads(plan.read_text(encoding="utf-8"))}
    assert now[r1] == "ready" and now["C3"] == "held", now
    assert "checked by hand" in (plan.parent / LG.LEDGER).read_text(encoding="utf-8")
    assert again == ["librarian", "my bom.csv"], again        # the same folder as before, without -o
    _cli(*again, "--offline", "--sources", "standard")
    assert [p.name for p in (tmp_path / "out").iterdir() if p.name.startswith("librarian")] == ["librarian"]
    _cli("librarian", "my bom.csv", "--offline", "--sources", "standard", "-o", "my lib")
    out = _cli("review", "my lib/plan.json", "--yes", "--offline")[1]
    cmds = _printed(out, "ecadlib")
    assert ["review", "my lib/plan.json"] in cmds and ["librarian", "my bom.csv", "-o", "my lib"] in cmds, out
    (tmp_path / "my bom.csv").unlink()                        # gone: no command that cannot work
    assert "ecadlib librarian" not in _cli("review", "my lib/plan.json", "--yes", "--offline")[1]


@lite
def test_u9_the_printed_bom_is_short_in_a_folder_with_two_names(tmp_path, monkeypatch):
    """Windows gives a folder a short name too (C:\\Users\\RUNNER~1), and the current folder can carry it while the
    plan's BOM is written in full."""
    from ecadlib import firstrun as FR, review_cli as RV
    real, other = tmp_path / "boards", tmp_path / "BOARDS~1"
    (real / "out" / "librarian").mkdir(parents=True)
    bom, plan = real / "my bom.csv", real / "out" / "librarian" / "plan.json"
    bom.write_text("Designator,Value\n", encoding="utf-8")
    try:
        other.symlink_to(real, target_is_directory=True)
    except OSError:
        skip("no right to make a link here")
    monkeypatch.setattr(FR, "_plan_bom_path", lambda out: bom.resolve())
    monkeypatch.setattr(os, "getcwd", lambda: str(other))
    assert RV.run_again(plan).split(" -o ")[0].replace("'", '"') == 'ecadlib librarian "my bom.csv"', RV.run_again(plan)


@lite
def test_u9_a_part_without_its_file_is_not_offered_a_release_anyway(tmp_path):
    import json
    from ecadlib import review_cli as RV
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps([dict(_item("U1", NO_MPN, "files: no symbol model (.SchLib)"), folder="IC", symbol={}, footprint={})]),
                    encoding="utf-8")
    before, asked, answers = plan.read_bytes(), [], iter(["a", "q"])
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        rc = RV.main([str(plan), "--limit", "0"], inp=lambda p: asked.append(p) or next(answers))
    assert rc == 2 and len(asked) == 2 and not any("release anyway" in p or "why may it" in p for p in asked), asked
    assert "This one cannot be released anyway." in out.getvalue() and plan.read_bytes() == before, out.getvalue()


# ------------------------------------------------------------------ U15: a part search that does not answer; U6: the column to name
class _HTTP:
    """A client no site answers (kind: the error every request gets), in place of httpcache.CachedHTTP."""
    def __init__(self, error, status=0):
        self.error, self.status, self.log, self.offline = error, status, [], "offline" in error

    def __call__(self, *a, **k):
        return self

    def get(self, url, headers=None, **kw):
        from ecadlib.httpcache import Response
        return Response(self.status, "", error=self.error)

    def post(self, url, body, headers=None, **kw):
        return self.get(url)


def _run(tmp_path, monkeypatch, bom, http, *more, tty=False):
    """(exit code, stdout, stderr) of a librarian run on the BOM text with the client `http`."""
    from ecadlib import librarian as L
    f = tmp_path / "bom.csv"
    f.write_text(bom, encoding="utf-8")
    monkeypatch.setattr(L, "CachedHTTP", http)
    out, err = (io.StringIO(), io.StringIO()) if not tty else (_TTY(), _TTY())
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = L.main([str(f), "-o", str(tmp_path / "out"), "--sources", "standard", "--cache", str(tmp_path / "c"), *more])
    return rc, out.getvalue(), err.getvalue()


class _TTY(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True


ICS = ("Designator,Value,Footprint,MPN,Description\n"
       "U1,op amp,SOIC-8,LM358DR,Dual op amp SOIC-8\nU2,mcu,LQFP-48,STM32F103C8T6,MCU LQFP-48\nR1,10k,0603,,\n")


@lite
def test_u15_a_part_search_that_does_not_answer_is_said_once(tmp_path, monkeypatch):
    rc, out, _ = _run(tmp_path, monkeypatch, ICS, _HTTP("ProxyError: proxy CONNECT refused (403 Forbidden)"))
    said = [ln for ln in out.splitlines() if "JLCPCB" in ln]
    assert rc == 2 and len(said) == 1, out
    assert said[0] == ("network: the JLCPCB / LCSC part search for 2 of 3 BOM lines was refused or could not be reached "
                       "(ProxyError)"), said
    assert "run again online" in out and "DigiKey or Mouser key" in out, out
    rc, out, _ = _run(tmp_path, monkeypatch, ICS, _HTTP("", 403))                 # JLCPCB blocks automated searches
    assert "(JLCPCB refused the request (403))" in out and out.count("part search for") == 1, out
    rc, out, _ = _run(tmp_path, monkeypatch, ICS, _HTTP("offline: not in cache"), "--offline")
    assert "part search for 2 of 3 BOM lines: not in the download cache (--offline)" in out and "network:" not in out, out


@lite
def test_u15_nothing_is_said_when_the_search_answered_or_nothing_is_held(tmp_path, monkeypatch):
    held, ready = [{"status": "held"}], [{"status": "ready"}]
    f = tmp_path / "triage.csv"
    f.write_text("line,notes\n1,jlcpcb_search: JLCPCB refused the request (403); lcsc_search: not found\n"
                 "2,not configured: digikey\n", encoding="utf-8")
    assert F.search_down(held, tmp_path) == []                             # LCSC's own search looked line 1 up
    f.write_text("line,notes\n1,jlcpcb_search: HTTP 500; lcsc_search: the jlcsearch parts index refused the request (403)\n",
                 encoding="utf-8")
    assert F.search_down(ready, tmp_path) == [] and len(F.search_down(held, tmp_path)) == 1
    assert F.search_down(held, tmp_path / "nowhere") == []


NUMBERS = "USB4105-GF-A", "DM3AT-SF-PEJM5", "TYPE-C-31-M-12", "SM04B-SRSS-TB"


@lite
def test_u6_part_numbers_in_the_value_column_are_said_once_with_what_to_do(tmp_path, monkeypatch):
    down = _HTTP("offline: not in cache")
    rows = "".join(f"J{i},{v},\n" for i, v in enumerate(NUMBERS, 1))
    # a connector's Value may be what is plugged in, so it is not read as its number: the exact lines to paste if it is
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Comment,Package\n" + rows + "R1,10k,0603\n", down, "--offline")
    assert out.count("their Value looks like one") == 1 and "4 held parts have no part number" in out, out
    assert "    [bom.columns]\n    mpn = \"Comment\"\n" in out and "stays the Value too" in out, out
    # pasting them works, and the resistor beside them keeps its value
    (tmp_path / "ecadlib.toml").write_text('[bom.columns]\nmpn = "Comment"\n', encoding="utf-8")
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Comment,Package\n" + rows + "R1,10k,0603\n", down, "--offline", "--rules",
                      str(tmp_path / "ecadlib.toml"))
    assert "their Value looks like one" not in out, out
    plan = json.loads((tmp_path / "out" / "plan.json").read_text(encoding="utf-8"))
    got = {p["Value"]: (p.get("Manufacturer Part Number", ""), i["status"]) for i in plan for p in [{x["name"]: x["value"] for x in i["parameters"]}]}
    assert got.pop("10k") == ("", "ready") and got == {v: (v, "held") for v in NUMBERS}, got
    (tmp_path / "ecadlib.toml").unlink()
    # a chip's Value is read as its number with nothing to paste
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Comment,Package\nU1,STM32F405RGT6,\nU2,TPS54331DR,\nQ1,AO3401A7,\n", down, "--offline")
    assert "their Value looks like one" not in out and "part number from Comment on 3 lines" in out, out
    # the BOM has the column already: its own name
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Value,Package,Mfr Part #\n" + rows.replace(",\n", ",,\n"), down, "--offline")
    assert "copy the part numbers into the BOM's Mfr Part # column" in out, out
    # however the empty part number is worded in the plan (another check may add what the Value says)
    bom = tmp_path / "bom.csv"
    held = [{"status": "held", "parameters": [{"name": "Value", "value": v}], "hold_reasons": [
        f"fields: Manufacturer Part Number is empty: the Value says '{v}': if that is the part's number, put it in the column"]}
            for v in NUMBERS]
    assert "copy the part numbers into" in F.number_in_value(held, bom)[0][1] and not F.number_in_value(held[:2], bom)


@lite
def test_u6_values_and_one_or_two_part_numbers_say_nothing(tmp_path, monkeypatch):
    bom = "Ref,Value,Package\nR1,10k,0603\nC1,100nF,0603\nU1,STM32F405RGT6,\nU2,TPS54331DR,\nD1,LED,\nJ1,Conn_01x04,\n" \
        "J2,USB_C_Receptacle_USB2.0_14P,\nJ3,RJ45_Amphenol_RJMG1BD3B8K1ANR,\nC2,10uFx10,\nC3,22uFx4,\n"   # (KiCad's symbol names)
    rc, out, _ = _run(tmp_path, monkeypatch, bom, _HTTP("offline: not in cache"), "--offline")
    assert "their Value looks like one" not in out, out


@lite
def test_u19_what_waits_for_your_assistant_starts_on_its_own_line(tmp_path, monkeypatch):
    """On a terminal the live progress line stood in front of it: "no footprint yet1 datasheet read(s) wait for ..."."""
    from ecadlib import ds_assistant as DA, term as TM
    for k in (*TM.CI_VARS, "NO_COLOR", "TERM"):
        monkeypatch.setenv(k, "xterm" if k == "TERM" else "")
    monkeypatch.setattr(DA, "waiting", lambda root: ["one"])
    _, _, err = _run(tmp_path, monkeypatch, ICS, _HTTP("offline: not in cache"), "--offline", "--read-with-assistant", tty=True)
    i = err.index("1 datasheet read(s) wait for your assistant")
    assert TM._ANSI.sub("", err) != err and err[:i].endswith(("\r\x1b[2K", "\n")), repr(err[max(0, i - 90):i + 20])


# ------------------------------------------------------------------ U18, U19: errors that say what is wrong and what to do
def _cli(*argv):
    """(exit code, stdout + stderr) of `ecadlib argv`, with the line's words also in sys.argv, as in a terminal."""
    import sys
    from ecadlib import cli
    out, old = io.StringIO(), sys.argv
    sys.argv = ["ecadlib", *map(str, argv)]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = cli.main(list(map(str, argv)))
    except SystemExit as e:                                  # (a text: Python prints it and exits 1)
        rc = e.code if isinstance(e.code, int) else print(e.code, file=out) or 1
    finally:
        sys.argv = old
    return rc, out.getvalue()


EAGLE = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE eagle SYSTEM "eagle.dtd">\n<eagle version="9.6.2">\n<drawing>\n'
         "<schematic>\n</schematic></drawing></eagle>\n")


@lite
def test_u18_a_pdf_or_an_eagle_file_given_as_the_bom_is_named(tmp_path):
    pdf, sch = tmp_path / "part.pdf", tmp_path / "board.sch"
    pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n")
    sch.write_text(EAGLE, encoding="utf-8")
    for f, what, fix in ((pdf, "this is a PDF, not a BOM", "as CSV or Excel"), (sch, "this is an EAGLE file, not a BOM", "bom.ulp")):
        for cmd in (["librarian", f, "-o", tmp_path / "o", "--offline"], ["triage", f]):
            rc, out = _cli(*cmd)
            assert rc == 2 and what in out and fix in out.split("hint:")[1], out
            assert "header" not in out and "[bom.columns]" not in out, out
    pdf.write_bytes(b"%PDF-1.7\n\x00\x01\x02 stream")                                    # one with binary data in its first page
    assert "this is a PDF, not a BOM" in _cli("librarian", pdf, "-o", tmp_path / "o", "--offline")[1]


@lite
def test_u18_a_web_address_and_a_folder_are_named_as_what_they_are(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rc, out = _cli("librarian", "https://github.com/x/y/raw/main/bom.csv", "-o", "o")
    assert rc == 2 and "https://github.com/x/y/raw/main/bom.csv is a web address" in out and "download the file" in out, out
    assert "file not found" not in out, out
    lib = tmp_path / "my out" / "board B"
    lib.mkdir(parents=True)
    (lib / "plan.json").write_text("[]", encoding="utf-8")
    for cmd in ("kicad-export", "review", "release-check"):
        rc, out = _cli(cmd, lib, *(["-o", "k", "--name", "x"] if cmd == "kicad-export" else []))
        assert rc == 2 and "expected a file but got a folder" in out, out
        assert f"give the plan inside it: '{lib / 'plan.json'}'" in out or f'give the plan inside it: "{lib / "plan.json"}"' in out, out
    (tmp_path / "empty").mkdir()
    assert "name the file inside that folder" in _cli("review", "empty")[1]


@lite
def test_u18_a_plan_that_is_cut_short_is_named_with_what_to_do(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "bom.csv").write_text("Designator,Value,Footprint\nR1,10k,0603\n", encoding="utf-8")
    (tmp_path / "cut").mkdir()
    (tmp_path / "cut" / "plan.json").write_text('[\n {\n  "name": "R1",\n  "sta', encoding="utf-8")
    for cmd in (["review", "cut/plan.json"], ["resolve", "cut/plan.json", "list"], ["approve", "cut/plan.json", "status"],
                ["release-check", "cut/plan.json"], ["dedupe", "cut/plan.json"], ["parity", "cut/plan.json"],
                ["kicad-export", "cut/plan.json", "-o", "k", "--name", "x"],
                ["librarian", "bom.csv", "-o", "cut", "--offline", "--sources", "standard"]):
        rc, out = _cli(*cmd)
        said = [ln for ln in out.splitlines() if ln.startswith(f"ecadlib {cmd[0]}: ")]
        assert rc == 2 and said and "plan.json: not valid JSON: cut short or damaged at line 4 column 3" in said[0], (cmd, out)
        assert cmd[0] == "parity" or "put back an earlier copy" in out and "`ecadlib librarian`" in out, (cmd, out)
        assert "Unterminated" not in out and "char " not in out, (cmd, out)
    for cmd in (["kicad-dblib", "cut/plan.json", "-o", "k"], ["export-parts", "cut/plan.json"]):
        out = _cli(*cmd)[1].replace("\\", "/")
        assert "cut/plan.json: not valid JSON: cut short or damaged at line 4 column 3" in out, (cmd, out)
    (tmp_path / "cut" / "plan.json").rename(tmp_path / "cut" / "old.json")               # the next step it gives works
    _cli("librarian", "bom.csv", "-o", "cut", "--offline", "--sources", "standard")
    assert (tmp_path / "cut" / "plan.json").is_file()


@lite
def test_u18_a_windows_path_in_double_quotes_is_shown_as_it_must_be_written(tmp_path):
    from ecadlib import rules as RU
    f = tmp_path / "ecadlib.toml"
    for line, right in ((r'libs = ["C:\Users\me\lib"]', r"libs = ['C:\Users\me\lib']"),
                        (r'workspace = "D:\projects\board"', r"workspace = 'D:\projects\board'")):
        f.write_text("[setup]\n" + line + "\n", encoding="utf-8")
        try:
            RU.load(f)
            raise AssertionError("loaded")
        except RU.RulesError as e:
            assert "line 2" in str(e) and right in str(e) and "single quotes" in str(e), e
            assert "hex" not in str(e) and "not valid TOML" in str(e), e
    f.write_text("[setup]\nlibs = [\n", encoding="utf-8")                                 # another mistake: its own words
    try:
        RU.load(f)
        raise AssertionError("loaded")
    except RU.RulesError as e:
        assert "single quotes" not in str(e), e


@lite
def test_u18_a_file_given_in_place_of_a_command_says_which_command_takes_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, cmd in (("my bom.csv", "librarian"), ("board.kicad_sch", "librarian"), ("plan.json", "review"), ("part.pdf", "datasheet")):
        (tmp_path / name).write_text("x", encoding="utf-8")
        rc, out = _cli(name)
        assert rc == 2 and f"{name} is a file, not a command" in out and f"`ecadlib {cmd} " in out, out
    assert '"my bom.csv"' in _cli("my bom.csv")[1] or "'my bom.csv'" in _cli("my bom.csv")[1]
    assert "unknown command 'frobnicate'" in _cli("frobnicate")[1]


@lite
def test_u18_footprint_gen_says_what_it_takes(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rc, out = _cli("footprint", "gen", "SOIC-8", "-o", "fp")
    assert rc == 1 and "Errno" not in out and "SOIC-8: not written: file not found: SOIC-8" in out, out
    own = next(ln for ln in out.splitlines() if "hint:" in ln)
    assert "package file" in own and "SOIC-8_3.9x4.9mm_P1.27mm.json" in own, out
    again = own.split("ecadlib footprint gen ")[1].strip("`'\" ")
    assert not _cli("footprint", "gen", again, "-o", "fp")[0] and list((tmp_path / "fp").glob("SOIC-8*.kicad_mod")), again
    assert "package_specs" in _cli("footprint", "gen", "XYZ-99", "-o", "fp")[1]
    (tmp_path / "bom.csv").write_text("Designator,Value\nR1,10k\n", encoding="utf-8")
    out = _cli("footprint", "gen", "bom.csv", "-o", "fp")[1]
    assert "bom.csv: not written: not a package file" in out and "package_specs" in out and "char 0" not in out, out


@lite
def test_u18_a_blocked_datasheet_read_says_what_could_not_be_reached(tmp_path, monkeypatch):
    import requests
    from ecadlib import datasheet as D
    def refuse(url, **kw):
        raise error
    monkeypatch.setattr(D.requests, "post", refuse)
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    long = "HTTPSConnectionPool(host='api.anthropic.com', port=443): Max retries exceeded with url: /v1/messages"
    for error, says in ((requests.exceptions.ProxyError(long), "api.anthropic.com could not be reached (ProxyError)"),
                        (requests.exceptions.ReadTimeout(long), "api.anthropic.com did not answer in time (ReadTimeout)")):
        try:
            D.Client("k").messages({"model": "m", "max_tokens": 1, "messages": []})
            raise AssertionError("no error")
        except D.APIError as e:
            assert says in str(e) and "HTTPSConnectionPool" not in str(e), e
            assert ("may have reached the API" in str(e)) == isinstance(error, requests.exceptions.ReadTimeout), e
            assert ("internet connection or proxy" in str(e)) == isinstance(error, requests.exceptions.ProxyError), e


@lite
def test_u18_status_fails_when_a_plan_cannot_be_read(tmp_path):
    lib = tmp_path / "ws" / "librarian" / "b"
    lib.mkdir(parents=True)
    (lib / "plan.json").write_text('[{"name": "R1", "status": "ready"}]', encoding="utf-8")
    assert _cli("status", "--workspace", tmp_path / "ws")[0] == 0
    (lib / "plan.json").write_text('[{"name": "R1", "sta', encoding="utf-8")
    rc, out = _cli("status", "--workspace", tmp_path / "ws")
    assert rc == 1 and "librarian/b/plan.json: unreadable (cut short or damaged)" in out and "no library yet" not in out, out
