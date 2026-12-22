"""Audit 2026-12-21, usability: what a run, its review and its errors say to an engineer who does not know ecadlib (U6,
U8, U9, U15, U18, U19). Words only: which parts are released is not touched by anything tested here.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_usability"""
import contextlib, io

from ecadlib import firstrun as F, messages as M
from tests.fixtures_lite import lite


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
        "which looks like one. That column is not read.",
        "If it is the part number, copy it into the MPN column. If not, empty the cell. Then run again.")
    assert say(BOM_LINES[1])[0] == ("Row 98 of the BOM (C2) has 10 cells but the header has 8, so its cells are in the wrong "
                                    "columns.")
    text, fix = say(BOM_LINES[4])                                         # was 60+ words
    assert text == ("The BOM line C30 has no part number, and its Value says 'UUD1H101MNL1GS', so it may not be a plain chip "
                    "capacitor."), text
    assert fix == ("Add the part number to the BOM line, or take 'UUD1H101MNL1GS' out if it is a plain chip. Then run "
                   "again."), fix
    text, fix = say("verify: symbol Transistor_FET:DMG1012T matched by name + ordering suffix '7' (check the variant)")
    assert "ordering suffix" not in text and "'7'" in text and "pins" in text and "datasheet" in fix, (text, fix)
    text, _ = say("verify: symbol A:B1 matched by name with KiCad x wildcards, but the MPN also fits A:B2, whose pinout differs "
                  "(check the variant)")
    assert "A:B2" in text and "other pins" in text, text                  # the other symbol is still named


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
    assert "'pmd:ADI_LGA-16'" in text and "`libs`" in fix, (text, fix)
    assert _why([fp])[0][0] == "There is no footprint for this part yet."          # nothing says what the BOM named


def _item(name, *hold):
    return {"name": name, "status": "held", "hold_reasons": list(hold), "librarian": {"tried": [], "review": [], "notes": []},
            "source": {}, "parameters": []}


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
    assert "40 parts" in top and "P0, P1, P2" in top, top
    own = md.split("### P7 (held)")[1].split("### P8")[0]
    assert "Symbol pin 9 has no pad on the footprint." in own and "reasons 1 and 2" in own, own    # its own, and which shared
    alone = md.split("### Q1 (held)")[1]
    assert "The symbol has no pins." in alone and "reasons 1" not in alone, alone                  # said by one part: there
    two = R.to_md(R.review_doc([_item("Q1", NO_MPN), _item("Q2", NO_MPN)], "b.csv"))
    assert two.count(said) == 2 and "reason 1" not in two, two                                  # two parts: no list to jump to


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


NUMBERS = "STM32F405RGT6", "TPS54331DR", "AO3401A7", "SN74LVC1G08DBVR"


@lite
def test_u6_part_numbers_in_the_value_column_are_said_once_with_what_to_do(tmp_path, monkeypatch):
    down = _HTTP("offline: not in cache")
    rows = "".join(f"U{i},{v},\n" for i, v in enumerate(NUMBERS, 1))
    # nothing but part numbers in the column: the exact lines to paste, and pasting them works
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Comment,Package\n" + rows, down, "--offline")
    assert out.count("their Value looks like one") == 1 and "4 held parts have no part number" in out, out
    assert "    [bom.columns]\n    mpn = \"Comment\"\n" in out, out
    (tmp_path / "ecadlib.toml").write_text('[bom.columns]\nmpn = "Comment"\n', encoding="utf-8")
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Comment,Package\n" + rows, down, "--offline", "--rules",
                      str(tmp_path / "ecadlib.toml"))
    assert "their Value looks like one" not in out and "no manufacturer part number" not in \
        (tmp_path / "out" / "review.md").read_text(encoding="utf-8"), out
    (tmp_path / "ecadlib.toml").unlink()
    # plain values beside them (10k): named as the part number column, those lines would lose their value
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Comment,Package\n" + rows + "R1,10k,0603\n", down, "--offline")
    assert "[bom.columns]" not in out and "add a column named MPN to the BOM and copy the part numbers from the Comment " \
        "column into it" in out, out
    # the BOM has the column already: its own name
    rc, out, _ = _run(tmp_path, monkeypatch, "Ref,Value,Package,Mfr Part #\n" + rows.replace(",\n", ",,\n"), down, "--offline")
    assert "copy the part numbers into the BOM's Mfr Part # column" in out, out


@lite
def test_u6_values_and_one_or_two_part_numbers_say_nothing(tmp_path, monkeypatch):
    bom = "Ref,Value,Package\nR1,10k,0603\nC1,100nF,0603\nU1,STM32F405RGT6,\nU2,TPS54331DR,\nD1,LED,\nJ1,Conn_01x04,\n" \
        "J2,USB_C_Receptacle_USB2.0_14P,\nJ3,RJ45_Amphenol_RJMG1BD3B8K1ANR,\n"           # (KiCad's symbol names)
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
