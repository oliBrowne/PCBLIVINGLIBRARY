"""Code audit 2026-12-21, group library-sync: the library a person already has never loses their work, never gets
stuck, and never quietly keeps a part that is held now (Altium DbLib, altium-pkg, KiCad export / install / package,
change control). Offline, no pytest needed: python3 -m tests.run_all test_audit1221_library_sync"""
import contextlib, io, json, re, zipfile
from pathlib import Path

from ecadlib import altium_dblib_sync as S
from tests.fixtures_lite import lite
from tests.test_dblib_sync import _actions, _item, _models, _plan

CAP = lambda **k: _item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF", **k)
RES = lambda **k: _item("RES-0603-10k", "Resistors", "Resistor", "R_0603_1608Metric", Value="10k", **k)
WHY = "the datasheet says this part is 0805, not 0603"


def _held(item, why=WHY):
    return dict(item, status="held", hold_reasons=[why])


def _rows(lib, name="ecadlib"):
    return {r["Part Number"]: (t, r) for t, (_, rs) in S.read_tables(lib / f"{name}.xlsx").items() for r in rs
            if "Library Ref" in r}


def _cli(main, *argv):
    """A command's exit code and everything it printed."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = main([str(a) for a in argv])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


# ---------------------------------------------------------------- X2: delivered before, held now
@lite
def test_x2_a_part_held_after_it_was_delivered_is_named_with_why_and_the_way_out(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    never = _held(_item("X1", "Crystals", None, "C_0402_1005Metric"), "files: no symbol model (.SchLib)")
    out = S.sync(_plan(d, [CAP(), RES(), never]), lib)
    assert "held_in_library" not in out and "warning" not in out, out     # X1 never was in the library: nothing to say
    plan = _plan(d, [CAP(), _held(RES()), never])
    out = S.sync(plan, lib)
    assert out["held_in_library"] == [{"name": "RES-0603-10k", "table": "Resistors", "why": [WHY]}], out
    for part in ("RES-0603-10k", WHY, "ecadlib.DbLib", "ecadlib review", "delete its row in ecadlib.xlsx"):
        assert part in out["warning"], (part, out["warning"])             # what the web UI and MCP show
    assert _rows(lib)["RES-0603-10k"][1]["Library Ref"] == "Resistor"     # the owner's decision: nothing taken out
    assert (lib / "SchLib/Resistor.SchLib").is_file()
    code, text = _cli(S.main, plan, "--to", lib)
    assert code in (None, 0) and f"RES-0603-10k (sheet Resistors): {WHY}." in text, text
    assert "1 held now but still in the library" in text and "delete its row in ecadlib.xlsx" in text, text
    assert S.sync(plan, lib, dry_run=True)["held_in_library"], "a dry run (MCP shows it first) says it too"
    out = S.sync(_plan(d, [CAP(), RES(), never]), lib)                     # released again: nothing left to say
    assert "held_in_library" not in out and "warning" not in out, out


@lite
def test_x2_the_way_out_it_prints_works(tmp_path):
    import openpyxl
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP(), RES()]), lib)
    plan = _plan(d, [CAP(), _held(RES())])
    wb = openpyxl.load_workbook(lib / "ecadlib.xlsx")
    wb["Resistors"].delete_rows(2)
    wb.save(lib / "ecadlib.xlsx")
    out = S.sync(plan, lib, prune=True)
    assert "held_in_library" not in out and set(_rows(lib)) == {"CAP-0402-100nF"}, out
    assert "RES-0603-10k" not in (lib / "ecadlib.csv").read_text(encoding="utf-8")
    assert not (lib / "SchLib/Resistor.SchLib").exists() and (lib / "SchLib/Capacitor.SchLib").exists()


@lite
def test_x2_a_failed_recheck_and_a_part_waiting_for_sign_off_are_said_too(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP(), RES()]), lib)
    items = [CAP(), dict(RES(), status="awaiting_approval")]
    out = S.sync(_plan(d, items), lib)
    assert [p["name"] for p in out["held_in_library"]] == ["RES-0603-10k"] and "waiting for sign-off" in out["warning"], out
    house = d / "house.toml"                                              # still "ready" in the plan, but the check made
    house.write_text('[parameters]\nrequired = ["Voltage"]\n')            # again (with a stricter house rule) now fails
    out = S.sync(_plan(d, [CAP(Voltage="50 V"), RES()]), lib, rules=house)
    assert next(r for r in out["results"] if r["name"] == "RES-0603-10k").get("recheck"), out
    assert [p["name"] for p in out["held_in_library"]] == ["RES-0603-10k"] and "Voltage" in out["warning"], out


@lite
def test_x2_a_row_typed_by_hand_is_not_called_ecadlibs_old_version(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    tabs = S.read_tables(lib / "ecadlib.xlsx", keep=True)
    tabs["Capacitors"][1].append({"Part Number": "RES-0603-10k", "Library Ref": "Mine", "Description": "my own"})
    S.write_xlsx(lib / "ecadlib.xlsx", tabs)
    out = S.sync(_plan(d, [CAP(), _held(RES())]), lib)
    assert "held_in_library" not in out, out


@lite
def test_x2_the_altium_package_names_it(tmp_path):
    from ecadlib import altium_pkg as PKG
    d, pkg = tmp_path, tmp_path / "pkg"
    _models(d)
    PKG.build(_plan(d, [CAP(), RES()]), pkg)
    plan = _plan(d, [CAP(), _held(RES())])
    code, text = _cli(PKG.main, plan, "-o", pkg)
    assert code == 0 and f"RES-0603-10k (sheet Resistors): {WHY}." in text and "delete its row in ecadlib.xlsx" in text, text
    rep = json.loads((pkg / "altium_pkg.json").read_text(encoding="utf-8"))
    assert [p["name"] for p in rep["held_in_library"]] == ["RES-0603-10k"], rep
    assert "`ecadlib dblib-sync --prune` deletes" in " ".join(text.split()), text        # (altium-pkg has no --prune itself)
    _edit(pkg, lambda wb: wb["Resistors"].delete_rows(2))
    code, text = _cli(S.main, plan, "--to", pkg, "--prune")
    assert code in (None, 0) and not (pkg / "SchLib/Resistor.SchLib").exists() and (pkg / "SchLib/Capacitor.SchLib").exists(), text


def _kicad(d):
    """PART1 and PART2 exported to `d`/k once; then PART2 is held -> plan.json."""
    from ecadlib import kicad_export as KX, release_check as RC
    from tests.test_release_check import make
    ok, two = make(d), make(d, name="PART2", fp_name="SOIC-8_other")
    RC.apply([ok, two], d)
    assert (ok["status"], two["status"]) == ("ready", "ready"), (ok, two)
    (d / "plan.json").write_text(json.dumps([ok, two]))
    KX.export(d / "plan.json", d / "k", "mylib", log=lambda *a, **k: None)
    (d / "plan.json").write_text(json.dumps([ok, _held(two)]))
    return d / "plan.json"


@lite
def test_x2_kicad_export_and_install_say_it_and_the_way_out_works(tmp_path):
    from ecadlib import kicad_export as KX, kicad_install as KI
    quiet = lambda *a, **k: None
    plan, k = _kicad(tmp_path), tmp_path / "k"
    env = {"KICAD_CONFIG_HOME": str(tmp_path / "cfg")}
    clean = KI.install(k, dry_run=True, environ=env, templates=[], log=quiet)
    assert not any("held" in w for w in clean["warnings"]), clean["warnings"]       # nothing is held in it yet
    rep = KX.export(plan, k, "mylib", log=quiet)
    assert KX.kept_parts(rep) == [{"name": "PART2", "why": [WHY]}], rep["skipped"]
    assert any(w.startswith("PART2: held") and "delete mylib.kicad_sym here and export again" in w for w in rep["warnings"]), rep
    said = [w for w in KI.install(k, dry_run=True, environ=env, templates=[], log=quiet)["warnings"] if "held" in w]
    assert len(said) == 1 and "PART2" in said[0] and "PART1" not in said[0] and "ecadlib review" in said[0], said
    (k / "mylib.kicad_sym").unlink()                                       # the way out it prints
    rep = KX.export(plan, k, "mylib", log=quiet)
    text = (k / "mylib.kicad_sym").read_text(encoding="utf-8")
    assert '"PART1"' in text and '"PART2"' not in text and KX.kept_parts(rep) == [], rep["kept"]
    assert not (k / "mylib.pretty/SOIC-8_other.kicad_mod").exists()
    assert not any("held" in w for w in KI.install(k, dry_run=True, environ=env, templates=[], log=quiet)["warnings"])


@lite
def test_x2_the_kicad_package_names_it(tmp_path):
    from ecadlib import kicad_pcm as PCM
    plan, lines, z = _kicad(tmp_path), [], tmp_path / "z"
    first = json.loads(plan.read_text())
    (tmp_path / "plan.json").write_text(json.dumps([dict(i, status="ready", hold_reasons=[]) for i in first]))
    assert PCM.build(plan, z, "mylib", log=lines.append)["held_in_library"] == []
    assert not any("PART2" in ln for ln in lines), lines
    (tmp_path / "plan.json").write_text(json.dumps(first))
    rep = PCM.build(plan, z, "mylib", log=lines.append)
    assert rep["held_in_library"] == [{"name": "PART2", "why": [WHY]}], rep
    assert any("PART2" in ln and WHY in ln and "to take it out, delete" in ln for ln in lines), lines


@lite
def test_x2_the_app_shows_it(tmp_path):
    from ecadlib import app as APP
    (tmp_path / "ws").mkdir()
    ws = APP.Workspace(tmp_path / "ws")
    (ws.root / "bom.csv").write_text("RefDes,MPN\nR1,RES-0603-10k\n", encoding="utf-8")
    d = ws._librarian_dir(ws.root / "bom.csv")
    d.mkdir(parents=True, exist_ok=True)
    _models(d)
    _plan(d, [CAP(), RES()])
    assert ws.export_dblib("bom.csv")["held_in_library"] == []
    _plan(d, [CAP(), _held(RES())])
    r = ws.export_dblib("bom.csv")
    assert [p["name"] for p in r["held_in_library"]] == ["RES-0603-10k"] and WHY in r["warning"], r


# ---------------------------------------------------------------- X3: the workbook is the person's too
def _sheet(ws):
    return [[c.value for c in r] for r in ws.iter_rows()]


@lite
def test_x3_sheets_columns_and_cells_ecadlib_did_not_write_stay(tmp_path):
    import openpyxl
    from openpyxl.comments import Comment
    from openpyxl.styles import PatternFill
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    wb = openpyxl.load_workbook(x)
    log = wb.create_sheet("Change log")
    for r in (["Change log for the parts library"], [], ["Date", "Who", "What"], ["2026-12-01", "Ana", "checked all capacitors"]):
        log.append(r)
    log["D3"], log["A3"].fill = "=COUNTA(B4:B99)", PatternFill("solid", fgColor="FFFF00")
    log.column_dimensions["C"].width = 60
    notes = wb.create_sheet("Notes", 0)
    notes["A2"], notes["B2"], notes["C3"] = "Supplier", "Phone", 5550100
    prices = wb.create_sheet("Prices")                                      # by part number, and still not a parts table
    for r in (["Part Number", "Price", "Price"], ["CAP-0402-100nF", 1, 2], ["R1", 3, 4]):
        prices.append(r)
    caps = wb["Capacitors"]
    n = caps.max_column
    caps.cell(1, n + 1, "Stock"), caps.cell(2, n + 1, 1200), caps.cell(2, n + 3, "no heading above")
    caps["A2"].comment, caps.column_dimensions["A"].width = Comment("ask Ana", "Jo"), 33
    wb.save(x)
    want = {n: _sheet(wb[n]) for n in ("Change log", "Notes", "Prices")}

    out = S.sync(_plan(d, [CAP(Description="a new text"), RES()]), lib)     # a changed row, a new sheet
    assert [r["action"] for r in out["results"] if r.get("kind", "part") == "part"] == ["updated", "added"], out["results"]
    assert not any(r["name"] == "R1" for r in out["results"]), out["results"]
    wb = openpyxl.load_workbook(x)
    assert {n: _sheet(wb[n]) for n in want} == want and wb.sheetnames[0] == "Notes"
    assert wb["Change log"]["A3"].fill.fgColor.rgb == "00FFFF00" and wb["Change log"].column_dimensions["C"].width == 60
    caps = wb["Capacitors"]
    assert (caps.cell(2, n + 1).value, caps.cell(2, n + 3).value) == (1200, "no heading above"), _sheet(caps)
    assert caps["A2"].comment.text == "ask Ana" and caps.column_dimensions["A"].width == 33
    assert _rows(lib)["CAP-0402-100nF"][1]["Description"] == "a new text" and _rows(lib)["RES-0603-10k"][0] == "Resistors"
    text = (lib / "ecadlib.DbLib").read_text(encoding="utf-8")
    assert "Prices" not in text and "Notes" not in text and "TableName=Resistors$" in text
    before = x.read_bytes()
    assert S.sync(d / "plan.json", lib)["written"] == [] and x.read_bytes() == before


@lite
def test_x3_a_row_that_goes_or_moves_takes_nothing_else_with_it(tmp_path):
    import openpyxl
    from openpyxl.styles import Font
    L = openpyxl.utils.get_column_letter
    for lines in (False, True):                          # (True: something in the workbook goes by the lines of this sheet)
        d = tmp_path / str(lines)
        d.mkdir()
        lib, x = d / "lib", d / "lib" / "ecadlib.xlsx"
        _models(d)
        S.sync(_plan(d, [R1(f"R{i}") for i in range(1, 5)]), lib)
        wb = openpyxl.load_workbook(x)
        ws = wb["Resistors"]
        c = ws.max_column + 1
        for r, h in enumerate(["Price", 1, 2, 3, 4], 1):
            ws.cell(r, c, h)
            ws.cell(r, c + 1, f'={L(c)}{r}*2&" LOG10(E{r})"' if r > 1 else "Twice")
        ws.cell(4, c).font, ws.row_dimensions[4].height = Font(bold=True), 40
        if lines:
            ws.cell(5, c).hyperlink = "https://example.com/r4"
            ws.cell(9, 1, "Total"), ws.cell(9, c, f"=SUM({L(c)}2:{L(c)}5)")
            wb.create_sheet("Mine")["A1"] = f"=Resistors!{L(c)}5+Resistors!{L(c)}3"
        wb.save(x)
        # R2 leaves the plan, R3 becomes a part of another category
        out = S.sync(_plan(d, [R1("R1"), R1("R3", "Special"), R1("R4")]), lib, prune=True)
        wb = openpyxl.load_workbook(x)
        ws, sp = wb["Resistors"], wb["Special"]
        names = [ws.cell(r, 1).value for r in range(1, ws.max_row + 1)]
        r4 = names.index("R4") + 1
        assert (ws.cell(r4, c).value, ws.cell(r4, c + 1).value) == (4, f'={L(c)}{r4}*2&" LOG10(E5)"'), _sheet(ws)
        if lines:                                       # the lines that went are empty, and it says so
            assert names == ["Part Number", "R1", None, None, "R4", None, None, None, "Total"] and ws.cell(5, c).hyperlink.ref == f"{L(c)}5"
            assert ws.cell(9, c).value == f"=SUM({L(c)}2:{L(c)}5)" and wb["Mine"]["A1"].value == f"=Resistors!{L(c)}5+Resistors!{L(c)}3"
            assert "sheet Resistors" in out["warning"] and "are empty now (3; 4)" in out["warning"], out["warning"]
        else:
            assert names == ["Part Number", "R1", "R4"] and "empty now" not in out["warning"], (names, out["warning"])
        head = {h.value: h.column for h in sp[1]}
        price, twice = sp.cell(2, head["Price"]), sp.cell(2, head["Twice"])
        assert price.value == 3 and price.font.bold and twice.value == f'={L(head["Price"])}2*2&" LOG10(E4)"' and sp.row_dimensions[2].height == 40
        assert set(_rows(lib)) - {"Total"} == {"R1", "R3", "R4"} and _sound(x)
        assert S.sync(d / "plan.json", lib, prune=True)["written"] == []


@lite
def test_x3_a_category_named_like_a_sheet_of_yours_gets_a_sheet_beside_it(tmp_path):
    import openpyxl
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    wb = openpyxl.load_workbook(lib / "ecadlib.xlsx")
    wb.create_sheet("Resistors")["A1"] = "which resistors to buy next"
    wb.save(lib / "ecadlib.xlsx")
    for _ in range(2):
        out = S.sync(_plan(d, [CAP(), RES()]), lib)
        assert _rows(lib)["RES-0603-10k"][0] == "Resistors~2", out["results"]
    assert out["written"] == [], out
    assert openpyxl.load_workbook(lib / "ecadlib.xlsx")["Resistors"]["A1"].value == "which resistors to buy next"
    assert "TableName=Resistors~2$" in (lib / "ecadlib.DbLib").read_text(encoding="utf-8")


# ---------------------------------------------------------------- review 1: what a person wrote in the workbook
R1 = lambda n="R1", t="Resistors", **k: _item(n, t, "Resistor", "R_0603_1608Metric", Value="1k", **k)


def _edit(lib, fn, name="ecadlib"):
    """The person's own work in the workbook: fn(workbook)."""
    import openpyxl
    wb = openpyxl.load_workbook(lib / f"{name}.xlsx")
    fn(wb)
    wb.save(lib / f"{name}.xlsx")


def _as_lxml(x):
    """The workbook as openpyxl writes it where lxml is installed: a formula nobody has worked out is <v></v>, not <v />."""
    parts = _parts(x)
    with zipfile.ZipFile(x, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, re.sub(rb"<v ?/>", b"<v></v>", b) if "/worksheets/" in n else b)


def _book(lib):
    import openpyxl
    return openpyxl.load_workbook(lib / "ecadlib.xlsx")


def _column(lib, sheet, heading):
    """The cells under this very heading."""
    ws = _book(lib)[sheet]
    [c] = [h.column for h in ws[1] if h.value == heading]
    return [ws.cell(r, c).value for r in range(2, ws.max_row + 1)]


def _add_column(sheet, heading, values, at=None):
    def do(wb):
        ws = wb[sheet]
        if at:
            ws.insert_cols(at)
        c = at or ws.max_column + 1
        for r, v in enumerate([heading, *values], 1):
            ws.cell(r, c, v)
    return do


def _copies(lib):
    return sorted(p.name for p in lib.glob("* before *.xlsx"))


def _parts(x):
    with zipfile.ZipFile(x) as z:
        return {n: z.read(n) for n in z.namelist()}


SHEET = """sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection protectedRanges scenarios autoFilter sortState
dataConsolidate customSheetViews mergeCells phoneticPr conditionalFormatting dataValidations hyperlinks printOptions pageMargins pageSetup
headerFooter rowBreaks colBreaks customProperties cellWatches ignoredErrors smartTags drawing legacyDrawing legacyDrawingHF drawingHF picture
oleObjects controls webPublishItems tableParts extLst""".split()


def _sound(x):
    """No Excel opens the workbook here, so what it is known to refuse a file for: a part that is not there or has no type, lines, cells or
    elements out of order, a text or a format that does not exist, a formula in its list that is gone."""
    from posixpath import dirname, join, normpath
    from xml.etree import ElementTree as ET
    parts = _parts(x)
    xml = {p: ET.fromstring(b) for p, b in parts.items() if p.endswith((".xml", ".rels"))}
    name = lambda e: e.tag.rpartition("}")[2]
    find = lambda root, tag: [e for e in root.iter() if name(e) == tag]
    types = xml["[Content_Types].xml"]
    over = {e.get("PartName").lstrip("/") for e in find(types, "Override")}
    ext = {e.get("Extension").lower() for e in find(types, "Default")}
    assert over <= set(parts) and all(p in over or p.rpartition(".")[2].lower() in ext for p in parts if p != "[Content_Types].xml"), (over, ext)
    rels = {p: {e.get("Id"): normpath(join("/", dirname(dirname(p)), e.get("Target"))).lstrip("/") for e in find(xml[p], "Relationship")
                if e.get("TargetMode") != "External"} for p in parts if p.endswith(".rels")}
    assert all(t in parts for r in rels.values() for t in r.values()), rels
    book = xml["xl/workbook.xml"]
    rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    sheets = {e.get("name"): rels["xl/_rels/workbook.xml.rels"][e.get(rid)] for e in find(book, "sheet")}
    assert len({t.casefold() for t in sheets}) == len(sheets) == len({e.get("sheetId") for e in find(book, "sheet")}), sheets
    sst = find(xml["xl/sharedStrings.xml"], "sst")[0] if "xl/sharedStrings.xml" in xml else []
    formats = len(find(xml["xl/styles.xml"], "cellXfs")[0])
    assert not len(sst) or int(sst.get("uniqueCount", len(sst))) == len(sst)
    chain = {(c.get("i"), c.get("r")) for c in find(xml["xl/calcChain.xml"], "c")} if "xl/calcChain.xml" in xml else set()
    number = lambda ref: (int("".join(filter(str.isdigit, ref))), len(ref.rstrip("0123456789")), ref.rstrip("0123456789"))
    for part in (p for p in sheets.values() if "/worksheets/" in p):
        order = [SHEET.index(name(e)) for e in xml[part]]
        rows = [r for r in find(xml[part], "row")]
        at = [int(r.get("r")) for r in rows]
        assert order == sorted(order) and at == sorted(set(at)) and at[-1:] <= [1048576], (part, order, at[:9])
        for r in rows:
            cells = [number(c.get("r")) for c in r]
            assert cells == sorted(set(cells)) and all(c[0] == int(r.get("r")) for c in cells), (part, cells)
            for c in r:
                v = "".join(e.text or "" for e in c if name(e) == "v")
                assert int(c.get("s", 0)) < formats and (c.get("t") != "s" or int(v) < len(sst)), (part, c.attrib, v)
    assert not chain or all(any(name(f) == "f" for f in c) for part in sheets.values() for c in find(xml[part], "c") if c.get("r") in {r for _, r in chain})
    return True


@lite
def test_r1_a_column_whose_heading_differs_only_in_case_is_the_persons(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2")]), lib)
    mine = ["MINE: only for the lab", "MINE: 2nd source ok"]
    _edit(lib, _add_column("Resistors", "DESCRIPTION", mine, at=1))                 # left of ecadlib's: Altium reads this one
    _edit(lib, _add_column("Resistors", "voltage", ["MINE: measured 48 V", "MINE: ask Jo"]))
    before = (lib / "ecadlib.xlsx").read_bytes()
    out = S.sync(d / "plan.json", lib)                                              # the plan did not change
    assert (lib / "ecadlib.xlsx").read_bytes() == before and set(_actions(out).values()) == {"up_to_date"}, out
    assert all(w in out["warning"] for w in ("'DESCRIPTION'", "'Description'", "Resistors")), out["warning"]
    plan = _plan(d, [dict(R1(Voltage="50 V"), description="new words"), R1("R2", Voltage=""), R1("R3", Voltage="16 V")])
    for _ in range(2):
        out = S.sync(plan, lib)
        assert _column(lib, "Resistors", "DESCRIPTION") == [*mine, None], out
        assert _column(lib, "Resistors", "voltage") == ["MINE: measured 48 V", "MINE: ask Jo", None], out
        assert all(w in out["warning"] for w in ("'voltage'", "'Voltage'", "'DESCRIPTION'")), out["warning"]
    assert out["written"] == [] and not _copies(lib), out
    code, text = _cli(S.main, plan, "--to", lib)
    assert code in (None, 0) and "'voltage'" in text, text
    _edit(lib, lambda wb: [setattr(c, "value", {"DESCRIPTION": "Lab", "voltage": "Measured"}.get(c.value, c.value)) for c in wb["Resistors"][1]])
    out = S.sync(plan, lib)                                                         # renamed, as it said
    assert "warning" not in out and _column(lib, "Resistors", "Voltage") == ["50 V", None, "16 V"], out
    assert _column(lib, "Resistors", "Measured") == ["MINE: measured 48 V", "MINE: ask Jo", None] and _column(lib, "Resistors", "Lab")[:2] == mine


@lite
def test_r1_a_part_number_column_of_the_persons_does_not_double_the_library(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2")]), lib)
    _edit(lib, _add_column("Resistors", "PART NUMBER", ["ACME-1", "ACME-2"], at=1))        # the company's own number
    out = S.sync(_plan(d, [R1(), R1("R2", Tolerance="1%")]), lib)
    assert _actions(out) == {"R1": "up_to_date", "R2": "updated"} and "'PART NUMBER'" in out["warning"], out
    assert _column(lib, "Resistors", "PART NUMBER") == ["ACME-1", "ACME-2"] and _column(lib, "Resistors", "Part Number") == ["R1", "R2"]


@lite
def test_r1_what_a_person_wrote_in_a_column_of_the_same_name_stays(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2"), R1("R3")]), lib)
    _edit(lib, _add_column("Resistors", "Finish", ["MINE: matt", None, 25]))
    out = S.sync(_plan(d, [R1(Finish="tin"), R1("R2", Finish="tin"), R1("R3", Finish="")]), lib)
    assert _column(lib, "Resistors", "Finish") == ["MINE: matt", "tin", 25], out        # (an empty cell is filled)
    assert "R1" in out["warning"] and "MINE: matt" in out["warning"] and "R3" not in out["warning"], out["warning"]
    out = S.sync(_plan(d, [R1(Finish="tin"), R1("R2", Finish="gold"), R1("R3", Finish="silver")]), lib)
    assert _column(lib, "Resistors", "Finish") == ["MINE: matt", "gold", 25], out        # ecadlib's own cell follows the plan
    assert "R3" in out["warning"] and not _copies(lib), out


@lite
def test_r1_ecadlibs_own_column_under_another_spelling_is_still_its_own(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(RoHS="Yes")]), lib)
    st = json.loads((lib / S.STATE).read_text())
    for older in (False, True):                                                    # (True: the record an older ecadlib left)
        if older:
            (lib / S.STATE).write_text(json.dumps({k: v for k, v in st.items() if k != "columns"}))
        out = S.sync(_plan(d, [R1(ROHS="No" if older else "yes", RoHS="")]), lib)
        assert _column(lib, "Resistors", "RoHS") == ["No" if older else "yes"] and "warning" not in out, out
    assert "RoHS" in json.loads((lib / S.STATE).read_text())["columns"]["Resistors"]


@lite
def test_r1_a_dated_copy_is_kept_when_the_plan_writes_over_what_a_person_wrote(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2"), R1("R3")]), lib)
    out = S.sync(_plan(d, [R1(Tolerance="1%"), R1("R2"), R1("R3")]), lib)             # ecadlib's own cells: no copy
    assert "warning" not in out and not _copies(lib), out

    def edit(wb):
        head = {c.value: c.column for c in wb["Resistors"][1]}
        wb["Resistors"].cell(2, head["Description"]).value = "MINE: better words"
        wb["Resistors"].cell(3, head["Supplier 2"]).value = "MINE: Mouser"             # the plan clears this field
    _edit(lib, edit)
    before = (lib / "ecadlib.xlsx").read_bytes()
    plan = _plan(d, [R1(Tolerance="1%"), _held(R1("R2")), R1("R3")])
    out = S.sync(plan, lib, dry_run=True)
    assert "MINE: better words" in out["warning"] and not _copies(lib), out
    out = S.sync(plan, lib)
    assert _copies(lib) and (lib / _copies(lib)[0]).read_bytes() == before, out
    assert all(w in out["warning"] for w in ("R1", "MINE: better words", _copies(lib)[0])) and "Mouser" not in out["warning"], out["warning"]
    assert _column(lib, "Resistors", "Description")[0] == "R1 desc" and _column(lib, "Resistors", "Supplier 2")[1] == "MINE: Mouser"
    out = S.sync(_plan(d, [R1(Tolerance="1%"), R1("R2"), R1("R3")]), lib)              # R2 is released again, days after the edit
    assert "MINE: Mouser" in out["warning"] and len(_copies(lib)) == 2, out
    assert "warning" not in S.sync(d / "plan.json", lib) and len(_copies(lib)) == 2
    lib.rename(d / "moved")                                                          # ecadlib still knows its own cells
    out = S.sync(_plan(d, [R1(Tolerance="1%"), dict(R1("R2"), description="other words"), R1("R3")]), d / "moved")
    assert _actions(out)["R2"] == "updated" and "warning" not in out, out
    out = S.sync(_plan(d, [R1("r1", Tolerance="5%"), R1("R2"), R1("R3")]), d / "moved")    # nor is its own text under the old name
    assert _actions(out)["r1"] == "updated" and "warning" not in out, out


@lite
def test_r1_a_dated_copy_is_kept_when_a_row_goes_with_what_a_person_wrote_in_it(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2"), R1("R3")]), lib)
    _edit(lib, _add_column("Resistors", "Stock", [None, 1200, None]))
    out = S.sync(_plan(d, [R1(), R1("R2")]), lib, prune=True)                         # R3: nothing of the person's in it
    assert _actions(out)["R3"] == "removed" and "warning" not in out and not _copies(lib), out
    out = S.sync(_plan(d, [R1()]), lib, prune=True)
    assert _actions(out)["R2"] == "removed" and len(_copies(lib)) == 1 and all(w in out["warning"] for w in ("R2", "Stock", "1200")), out


# ---------------------------------------------------------------- review 2: a sheet of that name that is empty
def _tables(lib, name="ecadlib"):
    """The sheets the .DbLib names, and the sheets of the workbook that hold parts."""
    import openpyxl
    secs = S._sections((lib / f"{name}.DbLib").read_text(encoding="utf-8"))
    return [S._kv(b)["TableName"].rstrip("$") for n, b in secs if n.startswith("Table")], \
        [ws.title for ws in openpyxl.load_workbook(lib / f"{name}.xlsx").worksheets if ws["A2"].value]


@lite
def test_r2_an_empty_sheet_takes_the_parts_of_its_name(tmp_path):
    from openpyxl.chart import BarChart
    clear = lambda wb: [setattr(c, "value", None) for r in wb["Resistors"].iter_rows() for c in r]
    mine = lambda wb: setattr(wb.create_sheet("RESISTORS").column_dimensions["A"], "width", 60)      # (the person's, only formatted)

    def chart(wb):
        wb.create_chartsheet("Resistors").add_chart(BarChart())
    for case, first, edit, sheet in (("cleared by hand", [CAP(), RES()], clear, "Resistors"), ("another case", [CAP()], mine, "RESISTORS"),
                                     ("a chart", [CAP()], chart, "Resistors~2")):
        d = tmp_path / case.split()[0]
        d.mkdir()
        lib = d / "lib"
        _models(d)
        S.sync(_plan(d, first), lib)
        _edit(lib, edit)
        for i in range(3):
            out = S.sync(_plan(d, [CAP(), RES()]), lib)
            named, held = _tables(lib)
            assert sorted(held) == sorted(["Capacitors", sheet]) and set(held) <= set(named), (case, i, named, held)
        assert out["written"] == [] and set(_actions(out).values()) == {"up_to_date"}, (case, out)


# ---------------------------------------------------------------- review 3, 5, 7: the workbook as Excel, and a person, leave it
RID = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MS = "http://schemas.microsoft.com/office"


def _excel(x, cells, person="Mine"):
    """The workbook as Excel 365 saves it (written by hand after files of it, no Excel is here): the root and lines of a sheet with
    names of its own, `cells` {address: xml} in Resistors, results of formulas, and what openpyxl drops when it saves: a picture in a
    cell, a sheet's background and the logo in its header, a threaded note, a sparkline, a button, a label, SharePoint's columns."""
    parts = _parts(x)
    names = [n for n, _ in re.findall(r'<sheet [^>]*name="([^"]*)"[^>]*r:id="([^"]*)"', parts["xl/workbook.xml"].decode())]
    at = {n: f"xl/worksheets/sheet{i}.xml" for i, n in enumerate(names, 1)}
    root = (f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{RID}" xmlns:mc="http://schemas.openxmlformats.org/'
            f'markup-compatibility/2006" mc:Ignorable="x14ac xr" xmlns:x14ac="{MS}/spreadsheetml/2009/9/ac" xmlns:xr="{MS}/spreadsheetml/2014/revision" '
            'xr:uid="{00000000-0001-0000-0000-000000000000}">')
    for n in ("Resistors", person):
        t = re.sub(r"<worksheet [^>]*>", root, parts[at[n]].decode())
        t = re.sub(r'<row r="(\d+)"[^>]*>', r'<row r="\1" spans="1:30" x14ac:dyDescent="0.25">', t)
        for ref, c in cells.items() if n == "Resistors" else ():
            t = re.sub(rf'(<row r="{re.sub("[A-Z]", "", ref)}" .*?)</row>', lambda m: f"{m[1]}{c}</row>", t, count=1)
        parts[at[n]] = t.encode()
    texts = {}
    for p in at.values():
        parts[p] = re.sub(r'<c r="([A-Z]+\d+)" t="inlineStr"><is>(.*?)</is></c>', lambda m: f'<c r="{m[1]}" t="s"><v>{texts.setdefault(m[2], len(texts))}</v></c>',
                          parts[p].decode()).encode()
    sst = "".join(f"<si>{t}</si>" for t in texts)
    parts["xl/sharedStrings.xml"] = ('<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="99" '
                                     f'uniqueCount="{len(texts)}">{sst}</sst>').encode()
    ext = f'<extLst><ext uri="{{05C60535-1F16-4fd2-B633-F4F36F0B64E0}}" xmlns:x14="{MS}/spreadsheetml/2009/9/main"/></extLst>'
    parts[at[person]] = parts[at[person]].replace(b"</worksheet>", f'<legacyDrawingHF r:id="rId8"/><picture r:id="rId9"/>{ext}</worksheet>'.encode())
    rels = lambda *r: ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="{i}" Type="{t}" Target="{to}"/>' for i, t, to in r) + "</Relationships>").encode()
    parts[f"xl/worksheets/_rels/{at[person].rpartition('/')[2]}.rels"] = rels(
        ("rId9", f"{RID}/image", "../media/image1.png"), ("rId8", f"{RID}/vmlDrawing", "../drawings/vmlDrawing1.vml"),
        ("rId7", "http://schemas.microsoft.com/office/2017/10/relationships/threadedComment", "../threadedComments/threadedComment1.xml"),
        ("rId6", f"{RID}/ctrlProp", "../ctrlProps/ctrlProp1.xml"))
    parts.update({
        "xl/media/image1.png": b"\x89PNG\r\n\x1a\n the photo", "xl/drawings/vmlDrawing1.vml": b'<xml xmlns:v="urn:schemas-microsoft-com:vml"/>',
        "xl/threadedComments/threadedComment1.xml": f'<ThreadedComments xmlns="{MS}/spreadsheetml/2018/threadedcomments"/>'.encode(),
        "xl/ctrlProps/ctrlProp1.xml": f'<formControlPr xmlns="{MS}/spreadsheetml/2009/9/main"/>'.encode(),
        "xl/richData/richValueRel.xml": f'<richValueRels xmlns="{MS}/spreadsheetml/2022/richvaluerel" xmlns:r="{RID}"><rel r:id="rId1"/></richValueRels>'.encode(),
        "xl/richData/_rels/richValueRel.xml.rels": rels(("rId1", f"{RID}/image", "../media/image1.png")),
        "xl/metadata.xml": b'<metadata xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>',
        "xl/calcChain.xml": b'<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><c r="T2" i="1"/></calcChain>',
        "docMetadata/LabelInfo.xml": f'<clbl:labelList xmlns:clbl="{MS}/2020/mipLabelMetadata"/>'.encode(),
        "customXml/item1.xml": f"<p:properties xmlns:p='{MS}/2006/metadata/properties'/>".encode()})
    more = "".join(f'<Relationship Id="rId{90 + i}" Type="{t}" Target="{to}"/>' for i, (t, to) in enumerate([
        (f"{RID}/calcChain", "calcChain.xml"), (f"{RID}/sheetMetadata", "metadata.xml"), (f"{RID}/customXml", "../customXml/item1.xml"),
        (f"{MS}/2022/10/relationships/richValueRel", "richData/richValueRel.xml"), (f"{RID}/sharedStrings", "sharedStrings.xml")]))
    parts["xl/_rels/workbook.xml.rels"] = parts["xl/_rels/workbook.xml.rels"].replace(b"</Relationships>", f"{more}</Relationships>".encode())
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        b"</Types>", b'<Default Extension="png" ContentType="image/png"/><Default Extension="vml" ContentType="application/vnd.openxmlformats-'
        b'officedocument.vmlDrawing"/>' + b"".join(b'<Override PartName="/xl/%s.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                                                   b'spreadsheetml.%s+xml"/>' % (k, k) for k in (b"calcChain", b"sharedStrings")) + b"</Types>")
    parts["xl/workbook.xml"] = re.sub(rb"<calcPr[^>]*/>", b'<calcPr calcId="191029"/>', parts["xl/workbook.xml"])
    with zipfile.ZipFile(x, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return at


@lite
def test_r3_what_excel_keeps_in_a_workbook_stays(tmp_path):
    import openpyxl
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [R1(f"R{i}") for i in range(1, 5)]), lib)

    def edit(wb):
        ws = wb["Resistors"]
        for c, h in zip("STUV", ("Photo", "Twice", "Sum", "Stock")):
            assert ws[f"{c}1"].value is None
            ws[f"{c}1"] = h
        wb.create_sheet("Mine")["A1"] = "Part photos"
    _edit(lib, edit)
    cells = {}
    for r in range(2, 6):                                # (a formula filled down is kept once, in its first cell)
        cells[f"S{r}"] = f'<c r="S{r}" t="e" vm="{r}"><v>#VALUE!</v></c>'
        down = '<f t="shared" ref="T2:T5" si="0">V2*2</f>' if r == 2 else '<f t="shared" si="0"/>'
        cells[f"T{r}"] = f'<c r="T{r}">{down}<v>{r * 200}</v></c>'
        cells[f"U{r}"] = '<c r="U5"><f>SUM(V$2:V$5)</f><v>1400</v></c>' if r == 5 else ""
        cells[f"V{r}"] = f'<c r="V{r}"><v>{r * 100}</v></c>'
    at = _excel(x, cells)
    was = _parts(x)
    assert _sound(x)
    out = S.sync(_plan(d, [R1(Tolerance="1%"), R1("R2"), R1("R3", "Special"), R1("R4"), R1("R5")]), lib)
    assert _actions(out) == {"R1": "updated", "R2": "up_to_date", "R3": "updated", "R4": "up_to_date", "R5": "added"}, out
    now = _parts(x)
    assert _sound(x) and {p for p in was if now.get(p) != was[p]} == {
        at["Resistors"], "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "[Content_Types].xml", "xl/sharedStrings.xml", "xl/calcChain.xml"}
    outside = lambda b: re.sub(r"<dimension[^>]*>|<sheetData>.*</sheetData>", "", b.decode(), flags=re.S)
    sheet = now[at["Resistors"]].decode()
    assert outside(now[at["Resistors"]]) == outside(was[at["Resistors"]])
    assert all(c in sheet for c in (cells["S2"], cells["S3"], cells["V5"])) and 'x14ac:dyDescent="0.25"' in sheet
    # the result of a formula stays where nothing it reads changed; else Excel works it out, and it says so
    assert all(c in sheet for c in ("<f>V3*2</f><v>600</v>", "<f>V5*2</f><v>1000</v>", "<f>V2*2</f></c>", "<f>SUM(V$2:V$5)</f></c>")), sheet[-3000:]
    assert b'fullCalcOnLoad="1"' in now["xl/workbook.xml"] and b'calcId="191029"' in now["xl/workbook.xml"]
    assert "save it there once" in out["warning"] and "Resistors, Special" in out["warning"] and not _copies(lib), out["warning"]
    # R3 took its picture, its number and its formula along
    [new] = set(now) - set(was)
    assert ' vm="4"><v>#VALUE!</v></c>' in now[new].decode() and "x14ac" not in now[new].decode(), now[new]
    sp = openpyxl.load_workbook(io.BytesIO(x.read_bytes()), read_only=True)["Special"]  # from memory: Windows keeps an open file
    head = {c.value: c.column_letter for c in sp[1]}
    assert (sp[f"{head['Stock']}2"].value, sp[f"{head['Twice']}2"].value) == (400, f"={head['Stock']}2*2"), _sheet(sp)
    before = x.read_bytes()
    out = S.sync(d / "plan.json", lib)
    assert out["written"] == [] and x.read_bytes() == before and "warning" not in out, out


@lite
def test_r3_a_look_up_in_another_sheet_keeps_its_result_and_goes_with_its_row(tmp_path):
    import openpyxl
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [R1(f"R{i}") for i in range(1, 5)]), lib)
    look = lambda r: f"VLOOKUP(A{r},'My stock'!A:B,2,FALSE)+_xlfn.XLOOKUP(A{r},'My stock'!A$2:A$5,'My stock'!B$2:B$5)"
    c = openpyxl.utils.get_column_letter(_book(lib)["Resistors"].max_column + 1)

    def edit(wb):
        _add_column("Resistors", "Stock", [f"={look(r)}" for r in range(2, 6)])(wb)
        _add_column("Resistors", "Twice", [f"=SUM({c}{r}:{c}{r})*2" if r == 5 else f"={c}{r}*2" for r in range(2, 6)])(wb)
        _add_column("Resistors", "Share", ["=1/Count!A2"] * 4)(wb)
        ws, wb.create_sheet("Count")["A1"], wb["Count"]["A2"] = wb.create_sheet("My stock"), '=COUNTIF(Resistors!A:A,"R*")', "=A1*2"
        for r in range(2, 6):
            ws.cell(r, 1, f"R{r - 1}"), ws.cell(r, 2, 100)
        ws["D1"] = "=SUM(B2:B5)"
    _edit(lib, edit)
    parts = {p: re.sub(rb"</f><v ?/>|</f><v></v>", b"</f><v>200</v>", b) for p, b in _parts(x).items()}         # (Excel has worked them out)
    with zipfile.ZipFile(x, "w") as z:
        [z.writestr(p, b) for p, b in parts.items()]
    out = S.sync(_plan(d, [R1(Tolerance="1%"), R1("R3", "Special"), R1("R4")]), lib, prune=True)
    assert "empty now" not in out["warning"] and "the sheet Resistors, Special have to be" in out["warning"], out["warning"]
    got = [re.findall(r"<f>(.*?)</f>(?:<v>(\d+)</v>)?", b.decode()) for p, b in _parts(x).items() if "/sheet" in p]
    # R1 changed, R2 went, R3 moved: what reads them, or what reads that, is worked out anew; R4 went up a line with its results
    assert got[0] == [(look(2), ""), (f"{c}2*2", ""), ("1/Count!A2", ""), (look(3), "200"), (f"SUM({c}3:{c}3)*2", "200"), ("1/Count!A2", "")], got[0]
    assert got[1:3] == [[("SUM(B2:B5)", "200")], [('COUNTIF(Resistors!A:A,"R*")', ""), ("A1*2", "")]] and got[3][0] == (look(2), ""), got[1:]
    assert _sound(x) and S.sync(d / "plan.json", lib, prune=True)["written"] == []


@lite
def test_r3_a_workbook_ecadlib_cannot_change_for_certain_is_left_as_it_was(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2")]), lib)
    parts = _parts(x)                                    # the standard lets a program leave out where a cell stands
    parts["xl/worksheets/sheet1.xml"] = re.sub(rb'<c r="[A-Z]+\d+"', b"<c", parts["xl/worksheets/sheet1.xml"])
    with zipfile.ZipFile(x, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    before = x.read_bytes()
    plan = _plan(d, [R1(Tolerance="1%"), R1("R2")])
    for dry in (True, False):
        _raises(lambda: S.sync(plan, lib, dry_run=dry), "ecadlib.xlsx", "left as it was")
    code, text = _cli(S.main, plan, "--to", lib)
    assert code == 2 and "save it there once" in text and "Traceback" not in text and x.read_bytes() == before, (code, text)
    _edit(lib, lambda wb: None)                          # as it said: another program saves it anew
    assert _actions(S.sync(plan, lib))["R1"] == "updated" and _column(lib, "Resistors", "Tolerance") == ["1%", None] and _sound(x)


@lite
def test_a_notes_sheet_named_almost_like_a_table_does_not_move_its_parts(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1()]), lib)
    _edit(lib, lambda wb: wb.create_sheet("Resistor's").__setitem__("A1", "MINE"))
    for parts in ([R1()], [R1(), R1("R2", "Resistor's")]):
        out = S.sync(_plan(d, parts), lib)
        assert _tables(lib) == (["Resistors"], ["Resistors"]) and _actions(out)["R1"] == "up_to_date" and "warning" not in out, out
    assert len(_rows(lib)) == 2 and _book(lib)["Resistor's"]["A1"].value == "MINE"


@lite
def test_r3_a_text_of_any_kind_reads_back_as_it_was_written(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    odd = ["a\r\nb\rc", " 5 k ", "<b>&amp; \"q\" 'a'", "x\ufffe\x0b", "=1+1", "\u03a9 \U0001f600", "0402", "TRUE", "x" * 40000, "\n"]
    params = {f"Field {i}": v for i, v in enumerate(odd)}
    S.sync(_plan(d, [R1(**params)]), lib)
    got = _rows(lib)["R1"][1]
    assert [got[k] for k in params] == [S.cell_text(v) for v in odd] and got["Field 0"] == "a\nb\nc" and S.cell_text("\ud800x") == " x" and _sound(lib / "ecadlib.xlsx")
    for person in (None, lambda wb: None):               # (written anew by another program)
        _edit(lib, person) if person else None
        assert S.sync(d / "plan.json", lib)["written"] == [], person


@lite
def test_r3_a_cell_of_ecadlibs_typed_anew_in_excel_is_text_again(tmp_path):
    """Entering =Value or 0402 again makes a formula or a number of it, and Altium's Excel connection then gives nothing for it."""
    def again(wb):
        for ws in wb.worksheets:
            head = {c.value: c.column_letter for c in ws[1]}
            ws[f"{head['Comment']}2"], ws[f"{head['Tolerance']}2"] = "=Value", 5
    for lxml in (False, True):
        d = tmp_path / f"lxml_{lxml}"
        d.mkdir()
        lib = d / "lib"
        _models(d)
        S.sync(_plan(d, [R1(Tolerance="5"), R1("R2", "Special", Tolerance="5")]), lib)
        _edit(lib, _add_column("Resistors", "Stock", [1200]))
        for moved in (False, True):                      # (and once R2 changes its category as well)
            _edit(lib, again)
            if lxml:
                _as_lxml(lib / "ecadlib.xlsx")
            out = S.sync(_plan(d, [R1(Tolerance="5"), R1("R2", "Resistors" if moved else "Special", Tolerance="5")]), lib)
            assert _actions(out) == {"R1": "updated", "R2": "updated"} and "warning" not in out, (lxml, out)
            cells = [{h.value: (c.value, c.data_type) for h, c in zip(ws[1], r)} for ws in _book(lib).worksheets for r in ws.iter_rows(min_row=2)]
            assert len(cells) == 2 and all((c["Comment"][0], c["Tolerance"]) == ("=Value", ("5", "s")) for c in cells) and cells[0]["Stock"] == (1200, "n")
            assert not any(b"<f>" in b for p, b in _parts(lib / "ecadlib.xlsx").items() if "/sheet" in p) and S.sync(d / "plan.json", lib)["written"] == []


@lite
def test_r5_a_part_that_changes_category_takes_every_cell_of_its_row(tmp_path):
    from openpyxl.comments import Comment
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [R1(f"R{i}") for i in range(1, 5)]), lib)

    def edit(wb):
        ws, sp = wb["Resistors"], wb.create_sheet("Special")
        for c in ws[1]:
            sp.cell(1, c.column, c.value)
        sp["A2"] = "MINE: a title over some columns"
        sp.merge_cells("A2:D4")
        n = ws.max_column
        for c, v in ((n + 1, "Price"), (n + 2, "Price")):
            ws.cell(1, c, v), ws.cell(3, c, f"MINE {c}")
        ws.cell(3, n + 9, "MINE: do not buy")           # no heading above it
        ws.cell(4, 1).comment = Comment("MINE: ask Ana", "Jo")
    _edit(lib, edit)
    mine = lambda: sorted(str(c.value) for ws in _book(lib).worksheets for r in ws.iter_rows() for c in r if "MINE" in str(c.value))
    was = mine()
    plan = _plan(d, [R1(), R1("R2", "Special"), R1("R3", "Special"), R1("R4")])
    for i in range(2):
        out = S.sync(plan, lib)
        sp = _book(lib)["Special"]
        assert [str(m) for m in sp.merged_cells.ranges] == ["A2:D4"] and sp["A5"].value == "R2" and mine() == was and _sound(x), out
        assert sum("MINE" in str(c.value) for c in sp[5]) == 3 and {t for t, _ in _rows(lib).values()} == {"Resistors", "Special"}, _sheet(sp)
        # a note stays with its line, so R3 does: it is said, with what to do
        assert _rows(lib)["R3"][0] == "Resistors" and _book(lib)["Resistors"]["A3" if i else "A4"].value in ("R3", None)
        assert all(w in out["warning"] for w in ("R3 stays in the sheet Resistors", "a note", "the sheet Special")), out["warning"]
    assert out["written"] == [], out


@lite
def test_r5_a_part_changes_category_also_in_a_workbook_whose_elements_have_a_prefix(tmp_path):
    """So write programs built on Microsoft's Open XML SDK."""
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2"), R1("R3")]), lib)
    _edit(lib, _add_column("Resistors", "Stock", [1, 2, "=A4"]))
    parts = _parts(x)
    for p in ("xl/workbook.xml", "xl/worksheets/sheet1.xml"):
        parts[p] = re.sub(r"<(/?)(\w+)(?=[\s/>])", r"<\1x:\2", parts[p].decode()).replace(' xmlns="', ' xmlns:x="').encode()
    with zipfile.ZipFile(x, "w") as z:
        [z.writestr(p, b) for p, b in parts.items()]
    S.sync(_plan(d, [R1(Tolerance="1%"), R1("R2", "Special"), R1("R3")]), lib)
    assert (_column(lib, "Resistors", "Stock"), _column(lib, "Special", "Stock")) == ([1, "=A3"], [2]) and _sound(x)
    assert S.sync(d / "plan.json", lib)["written"] == []


@lite
def test_r7_a_stray_value_at_the_end_of_the_sheet_and_a_long_table(tmp_path):
    import time
    d, lib = tmp_path, tmp_path / "lib"
    x = lib / "ecadlib.xlsx"
    _models(d)
    S.sync(_plan(d, [R1(), R1("R2")]), lib)
    _edit(lib, lambda wb: [wb["Resistors"].__setitem__(c, "MINE") for c in ("A1048576", "XFD2")])
    out = S.sync(_plan(d, [R1(), R1("R2"), R1("R3", Tolerance="1%")]), lib)
    assert _actions(out)["R3"] == "added" and _column(lib, "Resistors", "Part Number")[:4] == ["R1", "R2", "R3", None], out
    assert [_book(lib)["Resistors"][c].value for c in ("A1048576", "XFD2")] == ["MINE", "MINE"] and _sound(x)
    # taking rows out took a step through the whole sheet for each of them (250 of 5,000 rows: minutes)
    cols = [*S.COLUMNS, *(f"P{i}" for i in range(12))]
    S.write_xlsx(x, {"Resistors": (cols, [{c: f"{c} {i}" for c in cols} for i in range(1500)])})
    took = []
    for keep in (lambda i: i != 7, lambda i: i % 3):
        book, old = S.open_tables(x)
        t = time.process_time()
        _, got, _, _ = S.change_tables(book, old, {"Resistors": (cols, [r for i, r in enumerate(old["Resistors"][1]) if keep(i)])}, x.name)
        took.append(time.process_time() - t)
        assert [r["P1"] for r in got["Resistors"][1]] == [f"P1 {i}" for i in range(1500) if keep(i)]
    assert took[1] < 5 * took[0], took


@lite
def test_a_long_life_of_a_library(tmp_path):
    """30 syncs: parts come, change, are held, renamed, moved and dropped, and the person works in the same workbook in between.
    Nothing of theirs changes, each part has one row with the plan's values, and the .DbLib names the sheets they are in."""
    import copy, random
    from openpyxl.comments import Comment
    from openpyxl.styles import PatternFill
    rnd, d, lib = random.Random(1221), tmp_path, tmp_path / "lib"
    _models(d)
    plan = {f"R{i}": R1(f"R{i}") for i in range(1, 5)}
    cats = ["Resistors", "Special", "resistors", "Driver's ICs", "Res|new"]
    mine, typed, seen = {}, {}, set()                    # {part: {what: the person's}}, {a row typed by hand: its words}, what was done
    sheet = {"A1": "who ordered what", "B2": 17, "C3": "=SUM(B1:B9)"}

    def rows(wb):
        at = {}
        for ws in wb.worksheets:
            head = {c.value: c.column for c in ws[1] if c.value}
            for r in range(2, ws.max_row + 1) if "Library Ref" in head else ():
                at.setdefault(ws.cell(r, head["Part Number"]).value, []).append((ws, r, head))
        at.pop(None, None)
        return at

    def work(wb):
        if "Mine" not in wb.sheetnames:
            ws = wb.create_sheet("Mine", 0)
            [ws.__setitem__(a, v) for a, v in sheet.items()]
        for what in rnd.sample(["Stock", "loose", "note", "colour", "typed", "sort"], 2):
            at = rows(wb)
            n = rnd.choice(sorted(set(at) - set(typed)))
            [(ws, r, head)], me, v = at[n], mine.setdefault(n, {}), f"{what} {i}"
            if what == "Stock":
                c = head.get(what, ws.max_column + 1)
                ws.cell(1, c).value, ws.cell(r, c).value, me[what] = what, 100 + i, 100 + i
            elif what == "loose" and what not in me:
                ws.cell(r, ws.max_column + 2).value = me[what] = v
            elif what == "note":
                ws.cell(r, 1).comment, me[what] = Comment(v, "Jo"), v
            elif what == "colour":
                ws.cell(r, 1).fill, me[what] = PatternFill("solid", fgColor=f"0000AA{i:02d}"), f"0000AA{i:02d}"
            elif what == "typed":
                r = ws.max_row + 1
                ws.cell(r, head["Part Number"]).value, ws.cell(r, head["Description"]).value, typed[f"HAND{i}"] = f"HAND{i}", v, v
            elif what == "sort" and not any(c.comment for line in ws for c in line):
                lines = [[(c.value, copy.copy(c._style)) for c in line] for line in ws.iter_rows(min_row=2)]
                for line, old in zip(ws.iter_rows(min_row=2), reversed(lines)):
                    for c, (c.value, c._style) in zip(line, old):
                        pass

    for i in range(30):
        n = rnd.choice(sorted(plan))
        what = ("add", "change", "move", "hold", "rename", "move", "release", "add", "drop", "move")[i % 10]
        if what == "add":
            plan[f"N{i}"] = R1(f"N{i}", rnd.choice(cats), **{f"Field {i % 3}": "f"})
        elif what in ("change", "move"):
            plan[n] = dict(plan[n], **{"change": {"description": f"words {i}"}, "move": {"folder": f"Components/{rnd.choice(cats)}"}}[what])
        elif what == "hold":
            plan[n] = _held(plan[n])
        elif what == "release":
            plan = {k: dict(v, status="ready", hold_reasons=[]) for k, v in plan.items()}
        else:
            it = plan.pop(n)
            plan.update({f"{n}x": dict(it, name=f"{n}x")} if what == "rename" else {})
        if i:
            _edit(lib, work)
        out = S.sync(_plan(d, copy.deepcopy(list(plan.values()))), lib, prune=i % 10 == 9)
        did, wb, (named, _) = _actions(out), _book(lib), _tables(lib)
        seen |= {(what, did.get(n)), *did.values()}
        [mine.pop(k, None) for k, a in did.items() if a == "removed"]                    # (it is in the dated copy)
        at, step = rows(wb), (i, what, n, out["results"], out.get("warning"))
        assert {ws.title for x in at.values() for ws, _, _ in x} <= set(named) <= set(wb.sheetnames) and len(set(named)) == len(named), (step, named)
        assert all(wb["Mine"][a].value == v for a, v in sheet.items() if i) and _sound(lib / "ecadlib.xlsx"), step
        for k, it in plan.items():
            if did[k] in ("added", "updated", "up_to_date"):
                [(ws, r, head)] = at[k]
                assert ws.cell(r, head["Description"]).value == it["description"], (step, k)
                assert S.table_key(ws.title) == S.table_key(S.table_of(it)) or f"{k} stays in the sheet {ws.title}" in out["warning"], (step, k)
        for k, me in mine.items():
            [(ws, r, head)] = at[k]
            got = {"Stock": "Stock" in head and ws.cell(r, head["Stock"]).value, "loose": [c.value for c in ws[r] if str(c.value).startswith("loose")],
                   "note": [c.comment.text for c in ws[r] if c.comment], "colour": ws.cell(r, head["Part Number"]).fill.fgColor.rgb}
            assert all(v == got[w] or [v] == got[w] for w, v in me.items()), (step, k, me, got)
        assert all(ws.cell(r, head["Description"]).value == v for k, v in typed.items() for ws, r, head in [*at[k]]), step
        assert i % 5 or S.sync(d / "plan.json", lib)["written"] == [], step
    assert {"added", "updated", "removed", "held", "up_to_date"} <= seen and len(mine) > 3 and len(typed) > 3, (seen, mine, typed)


# ---------------------------------------------------------------- older items: names that broke the .DbLib
@lite
def test_two_columns_that_differ_only_in_case_are_one(tmp_path):
    import openpyxl
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    two = CAP(RoHS="", ROHS="Yes")
    S.sync(_plan(d, [two]), lib)
    ws = openpyxl.load_workbook(lib / "ecadlib.xlsx")["Capacitors"]
    heads = [str(c.value).casefold() for c in ws[1]]
    assert heads.count("rohs") == 1 and _rows(lib)["CAP-0402-100nF"][1]["RoHS"] == "Yes", heads
    text = (lib / "ecadlib.DbLib").read_text(encoding="utf-8").casefold()
    assert text.count("fieldnameonly=rohs|") == 1, text
    assert (lib / "ecadlib.csv").read_text(encoding="utf-8").splitlines()[0].casefold().split(",").count("rohs") == 1
    assert S.sync(d / "plan.json", lib)["written"] == []
    out = S.sync(_plan(d, [CAP(**{"part number": "EVIL"})]), lib)          # nor does a parameter replace the key column
    assert _rows(lib)["CAP-0402-100nF"][1]["Part Number"] == "CAP-0402-100nF", out


@lite
def test_a_bar_or_a_line_break_in_a_category_does_not_damage_the_dblib(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [dict(CAP(), folder="Components/Caps|ceramic"), dict(RES(), folder="Components/Res\nthin")]), lib)
    assert {t for t, _ in _rows(lib).values()} == {"Caps_ceramic", "Res_thin"}
    secs = S._sections((lib / "ecadlib.DbLib").read_text(encoding="utf-8"))
    assert [S._kv(b)["TableName"] for n, b in secs if n.startswith("Table")] == ["Caps_ceramic$", "Res_thin$"]
    for n, b in secs:
        if n.startswith("FieldMap"):
            assert dict(p.split("=", 1) for p in S._kv(b)["Options"].split("|"))["TableNameOnly"] in ("Caps_ceramic$", "Res_thin$"), b


@lite
def test_r6_a_heading_with_a_line_break_or_a_bar_does_not_cut_the_dblib_and_a_cut_one_heals(tmp_path):
    from ecadlib import altium_export as X
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [R1(), CAP()]), lib)
    ini = lambda: (lib / "ecadlib.DbLib").read_bytes().decode()
    clean = ini()
    _edit(lib, _add_column("Resistors", "Lead time\n(weeks)", [12]))
    _edit(lib, _add_column("Resistors", "Min|Max", [3]))
    for i in range(3):
        out = S.sync(_plan(d, [R1(), CAP()]), lib)
        assert ini() == clean and all(w in out["warning"] for w in ("Lead time", "Min|Max", "sheet Resistors")), out
    assert out["written"] == [] and _column(lib, "Resistors", "Min|Max") == [3], out
    # what older versions left: two more maps per sync for these headings, a category cut in two, a column mapped twice
    fm = clean.count("[FieldMap")
    older = [ln for i, c in enumerate(["Lead time\n(weeks)", "Min|Max"] * 3 + ["VALUE"], fm + 1) for ln in X.fieldmap_section(i, "Resistors$", c)]
    bad = clean.replace("Capacitors$", "Caps\nceramic$") + "\r\n".join(older).replace("\n(", "\r\n(") + "\r\n"
    bad = bad.replace("FieldNameOnly=Comment|FieldType=1|ParameterName=Comment|", "FieldNameOnly=Comment|FieldType=1|ParameterName=Mine|")
    (lib / "ecadlib.DbLib").write_bytes(bad.encode())
    S.sync(_plan(d, [R1(), dict(CAP(), folder="Components/Caps\nceramic")]), lib)
    got = ini()
    assert "\nceramic" not in got and "weeks" not in got and "Min|" not in got and got.count("TableName=Caps_ceramic$") == 1, got
    maps = [S._options(b) for n, b in S._sections(got) if n.startswith("FieldMap")]
    names = [m["FieldName"].casefold() for m in maps]
    assert len(names) == len(set(names)) and {m["TableNameOnly"] for m in maps} == {"Resistors$", "Capacitors$", "Caps_ceramic$"}, names
    assert got.count("ParameterName=Mine|") == 2, "what was set in Altium's editor stays"
    assert [n for n, _ in S._sections(got) if n.startswith("FieldMap")] == [f"FieldMap{i + 1}" for i in range(len(maps))]


# ---------------------------------------------------------------- X4: a run stopped anywhere is continued by the next
class _Stop(BaseException):
    """The run is over here: killed, the window closed, the disk full."""


def _stop_at(mp, n, exc=_Stop, only=""):
    """The nth file put in its place, or deleted, from now on raises `exc` instead (only: files whose name ends so);
    a PermissionError (open in another program) at every later try too: on Windows ecadlib tries again for a while.
    -> the count, {"n": how many there were}."""
    import os
    seen, (rep, unl) = {"n": 0, "at": ""}, (os.replace, Path.unlink)

    def hit(p):
        if str(p).endswith(only) and not str(p).endswith((".tmp", ".lock")):
            seen["n"] += 1
            if seen["n"] == n or seen["n"] > n and exc is PermissionError:
                seen["at"] = Path(p).name
                raise exc(13, "in use", str(p))
    mp.setattr(os, "replace", lambda a, b, **k: (hit(b), rep(a, b, **k))[1])
    mp.setattr(Path, "unlink", lambda self, *a, **k: (hit(self) if self.exists() else None, unl(self, *a, **k))[1])
    return seen


def _library(lib):
    """What a DbLib folder holds, less what is new in every build (plan ids, dates)."""
    st = json.loads((lib / S.STATE).read_text(encoding="utf-8"))
    return {"rows": {n: (t, dict(r)) for n, (t, r) in _rows(lib).items()}, "csv": (lib / "ecadlib.csv").read_text(encoding="utf-8"),
            "dblib": (lib / "ecadlib.DbLib").read_text(encoding="utf-8"), "state": [st["rows"], st["files"], st["columns"], sorted(st)],
            "models": sorted(p.relative_to(lib).as_posix() for d in ("SchLib", "PcbLib") for p in (lib / d).iterdir())}


def _three_plans(d):
    """What a library goes through: two parts; one changes, one leaves, one of a new category comes; its text changes."""
    new = lambda text: _item("RES-1k", "Special", "Resistor", "R_0603_1608Metric", Value="1k", Description=text)
    cap = lambda text: _item("CAP-0402-100nF", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="100nF", Description=text)
    ic = _item("IC-1", "ICs", "Capacitor", "R_0603_1608Metric", Value="x")
    return [cap("one"), ic], [cap("two"), new("first")], [cap("two"), new("second")]


@lite
def test_x4_a_sync_stopped_at_any_write_is_finished_by_the_next_run(tmp_path, monkeypatch):
    def start(name):
        d = tmp_path / name
        d.mkdir()
        _models(d)
        one, two, three = _three_plans(d)
        S.sync(_plan(d, one), d / "lib")
        return d, d / "lib", two, three
    d, lib, two, three = start("clean")
    S.sync(_plan(d, two), lib, prune=True)
    done = _library(lib)
    S.sync(_plan(d, three), lib, prune=True)
    changed = _library(lib)
    assert {n for n in done["rows"]} == {"CAP-0402-100nF", "RES-1k"} and "unfinished" not in done["state"][2], done
    n, stops = 0, []
    while True:
        n += 1
        d, lib, two, three = start(f"stop{n}")
        plan = _plan(d, two)
        seen = _stop_at(monkeypatch, n)
        try:
            S.sync(plan, lib, prune=True)
            monkeypatch.undo()
            break                                                       # fewer than n writes: every one was tried
        except _Stop:
            monkeypatch.undo()
        stops.append(seen["at"])
        later = n % 2 == 0                                              # the next run: the same plan, or one changed since
        out = S.sync(_plan(d, three) if later else plan, lib, prune=True)
        bad = [r for r in out["results"] if r["action"] == "error"]
        assert not bad, (n, seen["at"], bad)
        assert _library(lib) == (changed if later else done), (n, seen["at"])
        assert S.sync(d / "plan.json", lib, prune=True)["written"] == [], (n, seen["at"])
    assert {"ecadlib.xlsx", "ecadlib.csv", "ecadlib.DbLib", S.STATE, "Resistor.SchLib"} <= set(stops), stops


@lite
def test_x4_a_model_file_copied_before_the_stop_gives_way_to_a_newer_one(tmp_path, monkeypatch):
    from ecadlib import altium_lib as AL, altium_native as AN
    from tests import test_altium_edit_guard as G
    plan, lib = G._src(tmp_path), tmp_path / "lib"
    src = tmp_path / f"models/PcbLib/{G.FP}.PcbLib"
    for f in tmp_path.rglob("*" + AN.EXT):                              # (no recipe: no .ecadstate either)
        f.unlink()
    _stop_at(monkeypatch, 1, only=S.STATE)
    try:
        S.sync(plan, lib)
        raise AssertionError("not stopped")
    except _Stop:
        monkeypatch.undo()
    assert (lib / "PcbLib" / src.name).read_bytes() == src.read_bytes() and not (lib / S.STATE).exists()
    G._altium_builds(src, dict(G._fp(), description="newer"))
    out = S.sync(plan, lib)
    assert not [r for r in out["results"] if r["action"] == "error"], out["results"]
    assert (lib / "PcbLib" / src.name).read_bytes() == src.read_bytes()


@lite
def test_x4_a_row_typed_after_the_stop_is_not_taken_for_ecadlibs(tmp_path, monkeypatch):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    plan = _plan(d, [CAP(), RES()])
    _stop_at(monkeypatch, 1, only="ecadlib.xlsx")
    try:
        S.sync(plan, lib)
        raise AssertionError("not stopped")
    except _Stop:
        monkeypatch.undo()
    assert "RES-0603-10k" in json.loads((lib / S.STATE).read_text())["rows"] and "RES-0603-10k" not in _rows(lib)
    tabs = S.read_tables(lib / "ecadlib.xlsx", keep=True)
    tabs["Capacitors"][1].append({"Part Number": "RES-0603-10k", "Library Ref": "Mine", "Description": "my own"})
    S.write_xlsx(lib / "ecadlib.xlsx", tabs)
    out = S.sync(plan, lib)
    assert _actions(out)["RES-0603-10k"] == "error" and _rows(lib)["RES-0603-10k"][1]["Library Ref"] == "Mine", out["results"]
    assert json.loads((lib / S.STATE).read_text())["rows"] == ["CAP-0402-100nF"]


@lite
def test_x4_a_library_an_older_version_left_stuck_goes_on(tmp_path):
    """The rows are in the workbook, and neither ecadlib_sync.json nor the ledger names them (the state after a stop)."""
    d, lib, other = tmp_path, tmp_path / "lib", tmp_path / "other"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    before = (lib / S.STATE).read_bytes()
    S.sync(_plan(d, [CAP(), RES()]), other)                             # the same rows, made elsewhere
    for f in ("ecadlib.xlsx", "SchLib/Resistor.SchLib", "PcbLib/R_0603_1608Metric.PcbLib"):
        (lib / f).write_bytes((other / f).read_bytes())
    assert (lib / S.STATE).read_bytes() == before
    out = S.sync(d / "plan.json", lib)
    assert _actions(out)["RES-0603-10k"] == "up_to_date", out["results"]
    assert "RES-0603-10k" in json.loads((lib / S.STATE).read_text())["rows"]


@lite
def test_x4_with_the_workbook_open_in_excel_prune_deletes_no_model_file(tmp_path, monkeypatch):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP(), RES()]), lib)
    before = _library(lib)
    plan = _plan(d, [CAP()])
    _stop_at(monkeypatch, 1, PermissionError, only="ecadlib.xlsx")
    out = S.sync(plan, lib, prune=True)
    monkeypatch.undo()
    assert _library(lib) == before and out["removed"] == [], out                 # the row is there: so are its files
    assert _actions(out)["SchLib/Resistor.SchLib"] == "error" and "open in Altium or Excel" in out["warning"], out
    _stop_at(monkeypatch, 1, PermissionError, only="Resistor.SchLib")            # now the library is open in Altium
    out = S.sync(plan, lib, prune=True)
    monkeypatch.undo()
    assert _actions(out)["SchLib/Resistor.SchLib"] == "error" and "RES-0603-10k" not in _rows(lib), out["results"]
    out = S.sync(plan, lib, prune=True)
    assert _actions(out)["SchLib/Resistor.SchLib"] == "removed" and not (lib / "SchLib/Resistor.SchLib").exists(), out["results"]


# ---------------------------------------------------------------- X5: an edited library whose .ecadstate is gone
def _edit_case(d, lost):
    """A library synced, one footprint file edited in Altium, its .ecadstate gone (or cut), and a newer version of the
    footprint in the plan -> (plan, lib, the edited file, its bytes)."""
    from ecadlib import altium_lib as AL, altium_native as AN
    from tests import test_altium_edit_guard as G
    d.mkdir()
    plan, lib = G._src(d), d / "lib"
    S.sync(plan, lib)
    f = lib / "PcbLib" / f"{G.FP}.PcbLib"
    if lost != "built":
        G._altium_builds(f, G._edited())
    else:
        G._altium_builds(f)                                             # Altium's own build of ecadlib's drawing
    st = f.with_name(f.name + AN.STATE_EXT)
    st.unlink() if lost != "cut" else st.write_text("{")
    AL.write_pcblib(d / f"models/PcbLib/{G.FP}.PcbLib", [dict(G._fp(), description="newer")])
    return plan, lib, f, f.read_bytes()


@lite
def test_x5_a_library_changed_in_altium_is_kept_when_its_record_is_missing(tmp_path):
    from ecadlib import altium_native as AN, altium_pkg as PKG
    for lost in ("gone", "cut"):
        plan, lib, f, mine = _edit_case(tmp_path / lost, lost)
        out = S.sync(plan, lib, dry_run=True)
        assert len(out["kept_edits"]) == 1 and AN.state_of(f) is None, out          # a dry run says it, writes nothing
        code, text = _cli(S.main, plan, "--to", lib)
        assert f.read_bytes() == mine and f"PcbLib/{f.name}" in text and "changed in Altium" in text, (lost, text)
        assert f"PcbLib/{f.name}" in AN.write(lib)["edited"], lost                 # nor does Altium's rebuild take it
        code, text = _cli(PKG.main, plan, "-o", lib)                             # (altium-pkg syncs the same way)
        assert f.read_bytes() == mine and "changed in Altium" in text, (lost, text)
        S.sync(plan, lib, overwrite_edits=True)                                  # the way out the note names
        assert f.read_bytes() != mine and AN.lib_state(f) == "new"


@lite
def test_x5_ecadlibs_own_file_is_still_replaced_when_its_record_is_missing(tmp_path):
    from ecadlib import altium_lib as AL, altium_native as AN
    from tests import test_altium_edit_guard as G
    # Altium's build of ecadlib's own drawing: nothing of anyone's in it
    for record in ("older", "built"):
        plan, lib, f, was = _edit_case(tmp_path / record, "built")
        if record == "older":
            st = json.loads((lib / S.STATE).read_text())
            del st["writers"]["files"]                                  # (as an older ecadlib left it)
            (lib / S.STATE).write_text(json.dumps(st))
        out = S.sync(plan, lib, dry_run=True)
        assert not out["kept_edits"] and "updated" in out["results"][0]["detail"], (record, out["results"])
        out = S.sync(plan, lib)
        assert f.read_bytes() != was and not out["kept_edits"], (record, out["results"])
    # ecadlib's bytes as they were written, only the .ecadstate is gone (a folder kept in git without it)
    f.with_name(f.name + AN.STATE_EXT).unlink()
    src = tmp_path / f"built/models/PcbLib/{G.FP}.PcbLib"
    AL.write_pcblib(src, [dict(G._fp(), description="newer still")])
    out = S.sync(plan, lib)
    assert not out["kept_edits"] and f.read_bytes() == src.read_bytes(), out["results"]


@lite
def test_r4_altiums_build_of_the_same_part_stays_and_a_later_edit_still_shows_without_its_record(tmp_path):
    from ecadlib import altium_native as AN
    from tests import test_altium_edit_guard as G
    plan, lib = G._src(tmp_path), tmp_path / "lib"
    S.sync(plan, lib)
    f = lib / "PcbLib" / f"{G.FP}.PcbLib"
    st = f.with_name(f.name + AN.STATE_EXT)
    G._altium_builds(f)
    st.unlink()
    built = f.read_bytes()
    for dry in (True, False):
        out = S.sync(plan, lib, dry_run=dry)
        assert f.read_bytes() == built and _actions(out) == {"RES-0603-10k": "up_to_date"} and not out["kept_edits"], out
    assert AN.lib_state(f) == "built" and f"PcbLib/{f.name}" not in AN.write(lib)["libraries"]      # (Altium need not build it again)
    G._altium_builds(f, G._edited())
    out = S.sync(plan, lib)
    assert f.read_bytes() != built and len(out["kept_edits"]) == 1, out


@lite
def test_x5_altium_pkg_from_a_folder_keeps_a_dated_copy_when_nothing_says_whose_it_is(tmp_path):
    from ecadlib import altium_lib as AL, altium_native as AN, altium_pkg as PKG
    from tests import test_altium_edit_guard as G
    G._src(tmp_path)
    out, src = tmp_path / "pkg", tmp_path / f"models/PcbLib/{G.FP}.PcbLib"
    PKG.collect(tmp_path / "models", out)
    f = out / "PcbLib" / src.name
    G._altium_builds(f, G._edited())
    mine = f.read_bytes()
    f.with_name(f.name + AN.STATE_EXT).unlink()
    AL.write_pcblib(src, [dict(G._fp(), description="newer")])
    kept = []
    PKG.collect(tmp_path / "models", out, kept)
    copies = list(f.parent.glob("*.bak"))
    assert f.read_bytes() == src.read_bytes() and len(copies) == 1 and copies[0].read_bytes() == mine, kept
    assert len(kept) == 1 and copies[0].name in kept[0], kept
    PKG.collect(tmp_path / "models", out, kept)
    assert len(list(f.parent.glob("*.bak"))) == 1


# ---------------------------------------------------------------- older item: the .DbLib is open in Altium
@lite
def test_a_part_in_a_table_the_locked_dblib_does_not_list_is_not_reported_added(tmp_path, monkeypatch):
    from ecadlib import ledger as LG
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    S.sync(_plan(d, [CAP()]), lib)
    plan = _plan(d, [CAP(Description="new"), RES(), _item("CAP-2", "Capacitors", "Capacitor", "C_0402_1005Metric", Value="1u")])
    _stop_at(monkeypatch, 1, PermissionError, only="ecadlib.DbLib")
    code, text = _cli(S.main, plan, "--to", lib)
    monkeypatch.undo()
    assert code and "ecadlib.DbLib is open in Altium" in text and "1 error" in text, (code, text)
    published = lambda pn: any(e.get("event") == "publish" for e in LG.Ledger(d).history(pn))
    # the parts of a table Altium already shows are in the library; the one of the new table is not, nor recorded so
    assert published("CAP-2") and not published("RES-0603-10k")
    out = S.sync(plan, lib)
    assert _actions(out)["RES-0603-10k"] == "up_to_date" and published("RES-0603-10k") and "warning" not in out, out
    assert "TableName=Resistors$" in (lib / "ecadlib.DbLib").read_text(encoding="utf-8")


# ---------------------------------------------------------------- X9, X10: record files lost, cut or damaged
def _raises(fn, *words):
    """fn() is refused in plain words (a StateError / ValueError naming what), not a crash."""
    try:
        fn()
    except ValueError as e:
        text = f"{e} {getattr(e, 'hint', '')}"
        assert all(w in text for w in words), text
        return text
    raise AssertionError("not refused")


@lite
def test_x9_another_plans_kicad_library_is_not_replaced_when_the_record_of_its_writer_is_lost(tmp_path):
    from ecadlib import kicad_export as KX, release_check as RC
    from tests.test_release_check import make
    quiet = lambda *a, **k: None
    a, b, k = tmp_path / "a", tmp_path / "b", tmp_path / "k"
    for d, name in ((a, "PART1"), (b, "PART2")):
        d.mkdir()
        it = make(d, name=name)
        RC.apply([it], d)
        (d / "plan.json").write_text(json.dumps([it]))
    KX.export(a / "plan.json", k, "mylib", log=quiet)
    owner, sym = k / ".ecadlib_owner.json", k / "mylib.kicad_sym"
    whole, text = owner.read_text(), sym.read_text()
    for damage, said in ((None, ("another plan folder", "--take-over")), (whole[:40], (".ecadlib_owner.json", "damaged")),
                         ('{"claims": [["kicad-export:mylib", "x"]], "plans": {}}', (".ecadlib_owner.json",))):
        owner.unlink() if damage is None else owner.write_text(damage)
        _raises(lambda: KX.export(b / "plan.json", k, "mylib", log=quiet), *said)
        assert sym.read_text() == text, damage
        owner.write_text(whole)
    owner.unlink()
    assert not KX.export(a / "plan.json", k, "mylib", log=quiet)["errors"]            # its own plan goes on as before
    owner.unlink()
    KX.export(b / "plan.json", k, "mylib", log=quiet, take_over=True)                 # and the way out works
    assert '(symbol "PART2"' in sym.read_text() and '(symbol "PART1"' not in sym.read_text()


@lite
def test_x10_a_damaged_workbook_or_record_is_named_with_what_to_do(tmp_path):
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    plan = _plan(d, [CAP(), RES()])
    S.sync(plan, lib)
    x, st = lib / "ecadlib.xlsx", lib / S.STATE
    whole, rows = x.read_bytes(), _rows(lib)
    for bad in (whole[:len(whole) // 2], b"", b"hello"):
        x.write_bytes(bad)
        _raises(lambda: S.sync(plan, lib), "ecadlib.xlsx", "damaged", "restore it from a backup")
        assert x.read_bytes() == bad
    x.unlink()                                                          # the way out the hint names
    S.sync(plan, lib)
    assert _rows(lib) == rows
    record = st.read_text()
    for bad in (record[:len(record) // 2], ""):
        st.write_text(bad)
        text = _raises(lambda: S.sync(plan, lib), S.STATE, "cannot be read", "backup")
        assert "plan.json" not in text


# ---------------------------------------------------------------- X12: a damaged released copy
@lite
def test_x10_a_workbook_with_a_password_is_not_called_damaged(tmp_path):
    """Review 6 (B, F8): "it is damaged, restore it from a backup" for a workbook Excel opens after asking for its password."""
    from ecadlib import fsutil as FS
    lib = tmp_path / "lib"
    _models(tmp_path)
    plan = _plan(tmp_path, [CAP()])
    S.sync(plan, lib)
    locked = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 2000             # what Excel writes for an encrypted .xlsx
    (lib / "ecadlib.xlsx").write_bytes(locked)
    try:
        S.sync(plan, lib)
        raise AssertionError("synced into a workbook it cannot read")
    except FS.StateError as e:
        assert "password" in str(e) and "without a password" in e.hint and "damaged" not in str(e) + e.hint, (str(e), e.hint)
    assert (lib / "ecadlib.xlsx").read_bytes() == locked


@lite
def test_a_dated_copy_cut_short_by_a_full_disk_does_not_stay(tmp_path, monkeypatch):
    """Review 6 (B, F9): "ecadlib before 2026-12-22.xlsx" with the first half of the workbook in it looked like a good copy."""
    import errno
    from ecadlib import altium_native as AN, fsutil as FS, xlsx_edit as XE
    book, lib = tmp_path / "ecadlib.xlsx", tmp_path / "R.PcbLib"
    for f in (book, lib):
        f.write_bytes(b"x" * 1000)
    kept = [keep(f) for keep, f in ((XE.keep_copy, book), (AN.keep_copy, lib), (XE.keep_copy, book))]
    assert [k.read_bytes() for k in kept] == [b"x" * 1000] * 3 and len({k.name for k in kept}) == 3, kept
    there = sorted(p.name for p in tmp_path.iterdir())

    def full(fd):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(FS.os, "fsync", full)
    for keep, f in ((XE.keep_copy, book), (AN.keep_copy, lib)):
        try:
            keep(f)
            raise AssertionError(f"{f.name}: a copy was made on a full disk")
        except OSError as e:
            assert e.errno == errno.ENOSPC
    assert sorted(p.name for p in tmp_path.iterdir()) == there


@lite
def test_x12_a_damaged_released_copy_is_never_written_over_the_library_file(tmp_path):
    from ecadlib import altium_lib as AL, ledger as LG
    d, lib = tmp_path, tmp_path / "lib"
    _models(d)
    plan = _plan(d, [CAP(), RES()])
    S.sync(plan, lib)
    f = d / "models/PcbLib/R_0603_1608Metric.PcbLib"
    good, lg = f.read_bytes(), LG.Ledger(d)
    sha = LG.sha_bytes(good)
    blob = lg._blob(sha)
    assert blob.read_bytes() == good and lg.get_bytes(sha) == good
    f.write_bytes((d / "models/PcbLib/C_0402_1005Metric.PcbLib").read_bytes())          # an edit the gate holds
    edit = f.read_bytes()
    for bad in (good[:len(good) // 2], b"", good.replace(b"R_0603", b"R_0604")):
        blob.write_bytes(bad)
        try:
            S.sync(plan, lib)
            raise AssertionError("the damaged copy was used")
        except FileNotFoundError as e:                                      # (as a missing copy is)
            assert sha in str(e) and "damaged" in str(e), e
        assert f.read_bytes() == edit, "the damaged copy was written over the library file"
    assert lg.put_bytes(good) == sha and lg.get_bytes(sha) == good                       # the right bytes heal it
    S.sync(plan, lib)
    assert f.read_bytes() == good and AL.read_pcblib(lib / "PcbLib/R_0603_1608Metric.PcbLib")


# ---------------------------------------------------------------- X8: kicad-install
def _kicad_settings(cfg):
    from tests.test_kicad_install import _cfg
    return _cfg(cfg, "9.0", "(sym_lib_table\n  (version 7)\n)\n", "(fp_lib_table\n  (version 7)\n)\n", {})


def _table(d, name="sym-lib-table"):
    from ecadlib import kicad_install as KI
    return {n: uri for _, _, n, _, uri in KI._rows((d / name).read_text(encoding="utf-8"))}


@lite
def test_x8_two_libraries_installed_at_once_are_both_there(tmp_path, monkeypatch):
    import threading
    from ecadlib import kicad_install as KI
    from tests.test_kicad_install import _env, _lib
    d = _kicad_settings(tmp_path / "cfg")
    a, b = _lib(tmp_path / "a", "liba"), _lib(tmp_path / "b", "libb")
    quiet, other = lambda *x: None, []
    put = lambda lib: KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=quiet)
    real = KI._one

    def one(*x, **k):                              # the first has read KiCad's tables and is about to write them
        if not other:
            other.append(threading.Thread(target=put, args=(b,)))
            real_write = KI._write

            def write(*w, **kw):
                if len(other) == 1:
                    other.append("started")
                    other[0].start()
                    other[0].join(1.5)             # (it finishes in this time, unless it waits for the first)
                return real_write(*w, **kw)
            monkeypatch.setattr(KI, "_write", write)
        return real(*x, **k)
    monkeypatch.setattr(KI, "_one", one)
    put(a)
    other[0].join(30)
    for t in ("sym-lib-table", "fp-lib-table"):
        assert {"liba", "libb"} <= set(_table(d, t)), _table(d, t)
    vs = json.loads((d / "kicad_common.json").read_text())["environment"]["vars"]
    assert {"ECADLIB_DIR_LIBA", "ECADLIB_DIR_LIBB"} <= set(vs), vs


@lite
def test_x8_two_similar_names_get_a_variable_each(tmp_path):
    from ecadlib import kicad_install as KI
    from tests.test_kicad_install import _env, _lib
    d, env, said = _kicad_settings(tmp_path / "cfg"), _env(tmp_path / "cfg"), []
    a = _lib(tmp_path / "a", "acme-parts", model="${ECADLIB_DIR_ACME_PARTS}/acme-parts.3dshapes/R.step")
    b = _lib(tmp_path / "b", "acme_parts", model="${ECADLIB_DIR_ACME_PARTS}/acme_parts.3dshapes/R.step")
    put = lambda lib, **k: KI.install(lib, environ=env, templates=[], log=lambda *x: None, **k)
    where = lambda n: KI._common(d)[1]["environment"]["vars"].get(n)
    assert put(a)["var"] == "ECADLIB_DIR_ACME_PARTS"
    for _ in range(2):
        rep = put(b)
        assert rep["var"] != "ECADLIB_DIR_ACME_PARTS" and Path(where(rep["var"])) == b.resolve(), rep
        assert Path(where("ECADLIB_DIR_ACME_PARTS")) == a.resolve(), "the first library's variable was moved"
    assert rep["versions"]["9.0"]["status"] == "already installed"
    assert any("--models-var " + rep["var"] in w for w in rep["warnings"]), rep["warnings"]     # its 3D paths name the other
    tab = _table(d)
    assert tab["acme-parts"].startswith("${ECADLIB_DIR_ACME_PARTS}/") and tab["acme_parts"].startswith(f"${{{rep['var']}}}/"), tab
    assert KI.own_var("acme_parts", b, environ=env) == rep["var"] and KI.own_var("acme-parts", a, environ=env) == "ECADLIB_DIR_ACME_PARTS"
    bad = put(b, var="ECADLIB_DIR_ACME_PARTS")                               # asked for by name: said, nothing broken
    assert "acme-parts" in bad["versions"]["9.0"]["status"] and Path(where("ECADLIB_DIR_ACME_PARTS")) == a.resolve(), bad
    put(b, uninstall=True)
    assert set(_table(d)) >= {"acme-parts"} and "acme_parts" not in _table(d) and where(rep["var"]) is None
    assert Path(where("ECADLIB_DIR_ACME_PARTS")) == a.resolve()


# ---------------------------------------------------------------- X7: an approval stopped half way
@lite
def test_x7_an_approval_stopped_at_any_write_is_finished_by_the_same_person(tmp_path, monkeypatch):
    from ecadlib import change_cli as CC, ledger as LG
    ann, n, stops = "Ann Lee <ann@example.com>", 0, []
    real = LG.Ledger.append
    while True:
        n += 1
        d = tmp_path / str(n)
        d.mkdir()
        _models(d)
        S.sync(_plan(d, [RES()]), d / "lib")
        changed = json.loads((d / "plan.json").read_text())
        next(p for p in changed[0]["parameters"] if p["name"] == "Value")["value"] = "22k"
        (d / "plan.json").write_text(json.dumps(changed))
        S.sync(d / "plan.json", d / "lib")                                      # another value: held
        lg = lambda: LG.Ledger(d)
        assert lg().proposal("RES-0603-10k") and _rows(d / "lib")["RES-0603-10k"][1]["Value"] == "10k"
        seen = _stop_at(monkeypatch, n)

        def append(self, e, *a, **k):                                           # a ledger line counts as a write too
            seen["n"] += 1
            if seen["n"] == n:
                seen["at"] = f"the {e['event']} line"
                raise _Stop()
            return real(self, e, *a, **k)
        monkeypatch.setattr(LG.Ledger, "append", append)
        try:
            CC.approve(d / "plan.json", ["RES-0603-10k"], who=ann, comment="22k on the new board")
            monkeypatch.undo()
            break
        except _Stop:
            monkeypatch.undo()
        stops.append(seen["at"])
        if lg().proposal("RES-0603-10k") and lg().head("RES-0603-10k")["revision"] == 1:
            [r] = CC.approve(d / "plan.json", ["RES-0603-10k"], who=ann)
            assert r["result"] == "released" and r["approvals"] == 1, (n, seen["at"], r)
        out = S.sync(d / "plan.json", d / "lib")
        head = lg().head("RES-0603-10k")
        assert head["revision"] == 2 and head["approved_by"] == [ann], (n, seen["at"], head)
        if seen["at"] == "the release line":                                    # (the approval was on record: its words stay)
            assert head.get("reason") == "22k on the new board", head
        assert not lg().proposal("RES-0603-10k"), (n, seen["at"], "the old value is proposed as a new change")
        assert _rows(d / "lib")["RES-0603-10k"][1]["Value"] == "22k", (n, seen["at"], out["results"])
    assert {"the approve line", "the release line", "plan.json"} <= set(stops), stops


@lite
def test_x7_an_approval_of_two_parts_on_one_file_is_finished_too(tmp_path, monkeypatch):
    from ecadlib import altium_lib as AL, change_cli as CC, ledger as LG
    a, b, ann, n = "RES-0603-10k", "RES-0603-22k", "Ann Lee <ann@example.com>", 0
    real = LG.Ledger.append
    while True:
        n += 1
        d = tmp_path / str(n)
        d.mkdir()
        _models(d)
        plan = _plan(d, [RES(), dict(RES(), name=b)])
        S.sync(plan, d / "lib")
        pins = [{"num": "1", "name": "IN", "type": "input", "side": "left"}, {"num": "2", "name": "OUT", "type": "output", "side": "right"}]
        AL.write_schlib(d / "models/SchLib/Resistor.SchLib", [AL.ic_symbol("Resistor", pins, layout=False)])
        S.sync(plan, d / "lib")                                                 # the symbol both use changed: both held
        waiting = lambda: [p["part"] for p in LG.Ledger(d).proposals()]
        assert waiting() == [a, b], waiting()
        seen = _stop_at(monkeypatch, n)

        def append(self, e, *args, **k):
            seen["n"] += 1
            if seen["n"] == n:
                seen["at"] = f"the {e['event']} line of {e['part']}"
                raise _Stop()
            return real(self, e, *args, **k)
        monkeypatch.setattr(LG.Ledger, "append", append)
        try:
            CC.approve(plan, [a], who=ann)
            monkeypatch.undo()
            break
        except _Stop:
            monkeypatch.undo()
        for left in waiting()[:1]:
            assert {r["result"] for r in CC.approve(plan, [left], who=ann)} == {"released"}, (n, seen["at"])
        S.sync(plan, d / "lib")
        assert not waiting() and {LG.Ledger(d).head(p)["revision"] for p in (a, b)} == {2}, (n, seen["at"], waiting())
    assert n > 9, n


@lite
def test_x7_two_approvals_still_need_two_people(tmp_path):
    from ecadlib import change_cli as CC, change_gate as CG
    d = tmp_path
    _models(d)
    (d / "ecadlib.toml").write_text("[change]\napprovers = 2\n")
    S.sync(_plan(d, [RES()]), d / "lib")
    changed = json.loads((d / "plan.json").read_text())
    next(p for p in changed[0]["parameters"] if p["name"] == "Value")["value"] = "22k"
    (d / "plan.json").write_text(json.dumps(changed))
    S.sync(d / "plan.json", d / "lib")
    [r] = CC.approve(d / "plan.json", ["RES-0603-10k"], who="Ann <ann@example.com>")
    assert r["result"] == "approval recorded" and (r["approvals"], r["needed"]) == (1, 2), r
    try:
        CC.approve(d / "plan.json", ["RES-0603-10k"], who="Ann <ann@example.com>")
        raise AssertionError("one person approved twice")
    except CG.ChangeError as e:
        assert "approved this change already" in str(e), e
    [r] = CC.approve(d / "plan.json", ["RES-0603-10k"], who="Bob <bob@example.com>")
    assert r["result"] == "released" and r["approvals"] == 2, r


@lite
def test_a_file_held_open_is_named_and_the_next_run_goes_on(tmp_path, monkeypatch):
    from ecadlib import cli, fsutil as FS, messages as M
    real = FS.replace
    for n, name in enumerate(("ecadlib.xlsx", "ecadlib.csv", "ecadlib.DbLib", "ecadlib_sync.json")):
        d = tmp_path / str(n)
        d.mkdir()
        _models(d)
        S.sync(_plan(d, [CAP()]), d / "lib")
        plan = _plan(d, [CAP(), RES()])

        def held(src, dst, *a, **k):
            if Path(dst).name == name:
                raise PermissionError(13, "being used by another process", str(dst))
            return real(src, dst, *a, **k)
        monkeypatch.setattr(FS, "replace", held)
        code, text = _cli(cli.main, "dblib-sync", plan, "--to", d / "lib")
        monkeypatch.undo()
        assert name in text and "Traceback" not in text and "internal error" not in text, (name, code, text)
        assert "CAP-0402-100nF" in _rows(d / "lib"), name
        if name in ("ecadlib.xlsx", "ecadlib.csv"):                             # (the library's default name: no module of ours)
            assert f"{name} (the DbLib table) is open" in text or f"{name} is open" in text, (name, text)
        code, text = _cli(cli.main, "dblib-sync", plan, "--to", d / "lib")
        assert code in (None, 0) and set(_rows(d / "lib")) == {"CAP-0402-100nF", "RES-0603-10k"}, (name, code, text)
        assert not list((d / "lib").rglob("*.tmp")), name
    assert M.clean("no pins (ecadlib.kicad_import), see ecadlib.parity") == "no pins, see", M.clean("no pins (ecadlib.kicad_import), see ecadlib.parity")


# ---------------------------------------------------------------- X11: the commands it prints work for every part name
def _held_change(d, name):
    """A released part of this name whose value is changed in the plan, and what the sync that held the change printed."""
    _models(d)
    plan = _plan(d, [CAP(), dict(RES(), name=name)])
    S.sync(plan, d / "lib")
    items = json.loads(plan.read_text())
    next(p for p in items[1]["parameters"] if p["name"] == "Value")["value"] = "22k"
    plan.write_text(json.dumps(items))
    return plan, _cli(S.main, plan, "--to", d / "lib")[1]


def _run(line):
    """An `ecadlib part ...` command as printed, run word for word as a shell would split it."""
    import shlex
    from ecadlib import change_cli as CC
    return _cli(CC.main, *shlex.split(line)[2:])


@lite
def test_x11_the_printed_commands_work_for_every_part_name(tmp_path):
    import shlex
    from ecadlib import librarian as LB, release_check as RC
    for n, name in enumerate(("RES-0603-10k", "MAX232CPE+", "A:B-1", "LM358@NOPB", "CAP 10uF 0603", "a  two blanks", "-X7R",
                              "SM04B-SRSS-TB(LF)(SN)")):
        d = tmp_path / f"{n} it's here"                                       # (a folder that needs quoting too)
        d.mkdir()
        plan, said = _held_change(d, name)
        [show] = re.findall(r"\((ecadlib part show .*)\)$", said, re.M)
        new = dict(json.loads(plan.read_text())[1], change={"state": "held", "base": None, "summary": "a new part"})
        RC.apply([new], d)                                                     # the release check and review.csv name the command too
        [checked] = re.findall(r"\((ecadlib part show .*)\)$", new["hold_reasons"][-1])
        [row] = LB.review_rows([{**new, "source": {"symbol": "", "footprint": ""}, "librarian": {"tried": [], "review": []}, "hold_reasons": []}])
        assert shlex.split(row["why"].partition("held (a new part): ")[2])[-2:] == ["plan.json", name], row
        for cmd in (show, checked):
            code, text = _run(cmd)
            assert code in (None, 0) and "from 10k to 22k" in text, (name, cmd, text)
        [diff], [approve] = re.findall(r"(ecadlib part diff .*)$", text, re.M), re.findall(r"(ecadlib part approve .*)$", text, re.M)
        code, text = _run(diff)
        assert code in (None, 0) and "from 10k to 22k" in text, (name, diff, text)
        code, text = _run(approve)
        assert code in (None, 0) and "released" in text, (name, approve, text)


@lite
def test_x11_a_version_is_read_by_the_whole_part_name_first(tmp_path):
    from ecadlib import change_cli as CC, change_gate as CG
    d = tmp_path
    _models(d)
    names = ["LM358", "LM358@NOPB", "A:B-1", "MAX232CPE+"]
    plan = _plan(d, [dict(RES(), name=n, parameters=RES(**{"Manufacturer Part Number": f"M{i}"})["parameters"]) for i, n in enumerate(names)])
    S.sync(plan, d / "lib")
    for n in names:
        assert CC.version(f"{plan}:{n}")[0] == f"{n} now" and CC.version(n, plan)[0] == f"{n} now", n
        assert CC.version(f"{d}:{n}@1")[0] == f"{n}@1" and CC.version(f"{n}@head", plan)[0] == f"{n}@1", n
    both = f"{d / 'models/SchLib/Resistor.SchLib'}+{d / 'models/PcbLib/R_0603_1608Metric.PcbLib'}"      # files joined with "+"
    assert CC.version(both)[1]["hashes"]["gid"] and CC.version(both)[0] == both
    for spec, why in ((f"{plan}:NOPE", "not a part of this plan"), (f"{plan}:LM358@7", "no revision 7"), ("LM358@1", "which library"),
                      (f"{plan}:LM358@x", "no revision x"), (f"{plan}:", "PLAN:PART")):
        try:
            CC.version(spec)
            raise AssertionError(f"{spec} was read")
        except (CG.ChangeError, ValueError) as e:
            assert why in str(e), (spec, e)
