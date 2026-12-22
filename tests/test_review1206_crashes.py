"""Findings of the 2026-12-06 full code review, crashes / hangs / data loss (r6 C1-C6, C8, C9; r2 F5, F8). Plain
functions, no pytest needed: python3 -m tests.run_all test_review1206_crashes"""
import contextlib, io, json, random, re, threading, time, zlib
from pathlib import Path

from ecadlib import altium_lib as AL, bom_triage as T, cli, cliutil, fp_edit as FE, fsutil, kicad_export as X
from ecadlib import librarian as L, stdparts as SP, step_gen as SG
from tests.fixtures_lite import lite

QUIET = lambda *a, **k: None
PKG = Path(SG.__file__).parent / "package_specs"
GOT = {"spec": {"name": "X", "package_type": "connector", "pad_table": {"pads": [
    {"number": "T", "x": 0, "y": 0, "w": 1, "h": 1}, {"number": "R", "x": 3, "y": 0, "w": 1, "h": 1}]}}}
HEAD = "Designator,Qty,Value,Footprint,Manufacturer,MPN,Description\n"


def _cli(*argv):
    """(exit code, what was printed) of one `ecadlib` command, run in this process."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = cli.main([str(a) for a in argv]) or 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            out.write(str(e.code))
    return code, out.getvalue()


def _plain(code, text):
    return code == 2 and "internal error" not in text and "Traceback" not in text


def _bom(tmp_path, *rows, name="bom.csv"):
    p = tmp_path / name
    p.write_text(HEAD + "\n".join(rows) + "\n", encoding="utf-8")
    return p


def _librarian(tmp_path, bom):
    return L.run(bom, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=QUIET)


# ---------------------------------------------------------------- C1: hand footprint edits are not lost
@lite
def test_a_damaged_edits_file_is_refused_and_never_saved_over(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text("[]")
    for p in ("PART-A", "PART-B", "PART-C"):
        FE.edit(plan, p, "rename", pairs=["T=1", "R=2"], by="oliver", got=GOT)
    f = tmp_path / FE.FILE
    whole = f.read_text()
    for damaged in (whole[:len(whole) // 2], "[]", "null", '"x"', '{"PART-A": 5}', ""):
        f.write_text(damaged)
        for call in (lambda: FE.load(tmp_path),
                     lambda: FE.edit(plan, "PART-D", "rename", pairs=["T=1"], by="oliver", got=GOT),
                     lambda: FE.edit(plan, "PART-A", "undo", got=GOT)):
            try:
                call()
            except FE.DamagedEdits as e:
                assert str(f) in str(e) and "nothing is saved over it" in str(e), e
            else:
                raise AssertionError(f"{damaged[:20]!r} was read as edits")
        assert f.read_text() == damaged                          # kept as it was: the person can still repair it
    f.write_text(whole)                                          # the good copy back: everything is there again
    assert sorted(FE.edit(plan, "PART-D", "rename", pairs=["T=1"], by="oliver", got=GOT)) == \
        ["PART-A", "PART-B", "PART-C", "PART-D"]


@lite
def test_no_edits_file_is_no_edits_and_an_ordinary_edit_is_saved(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text("[]")
    assert FE.load(tmp_path) == {}
    FE.edit(plan, "P1", "rename", pairs=["T=1"], by="ann", got=GOT)
    FE.edit(plan, "P1", "same-net", groups=["1,R"], by="ann", got=GOT)
    FE.edit(plan, "P2", "hole", mm=0.8, by="bob", got=GOT)
    saved = FE.load(tmp_path)
    assert saved["P1"]["rename"] == {"T": "1"} and saved["P1"]["same_net"] == [["1", "R"]] and saved["P2"]["hole"] == 0.8
    assert sorted(FE.edit(plan, "P1", "undo", got=GOT)) == ["P2"] and sorted(FE.load(tmp_path)) == ["P2"]


@lite
def test_two_edits_at_once_keep_both(tmp_path, monkeypatch):
    # the CLI and the ecadlib page (an edit asked over MCP) each read the file, changed their part and wrote it whole:
    # the second write dropped the first one's part. Here the second edit starts while the first is between its read
    # and its write: it must wait for the first, then add its own part to what the first saved
    plan = tmp_path / "plan.json"
    plan.write_text("[]")
    real, started, other = FE.load, [], []

    def load(base):
        got = real(base)
        if not started:
            started.append(1)
            t = threading.Thread(target=lambda: FE.edit(plan, "P2", "rename", pairs=["R=2"], by="page", got=GOT))
            t.start()
            t.join(0.5)                                          # it has not saved: it waits for this edit's lock
            other.append(t)
        return got
    monkeypatch.setattr(FE, "load", load)
    FE.edit(plan, "P1", "rename", pairs=["T=1"], by="cli", got=GOT)
    other[0].join(20)
    assert not other[0].is_alive()
    assert sorted(real(tmp_path)) == ["P1", "P2"], real(tmp_path)


@lite
def test_an_edit_made_from_a_copy_read_earlier_does_not_drop_a_newer_one(tmp_path):
    # `ecadlib fp-edit` read the edits, then the page saved another part's, then the CLI saved its copy whole
    plan = tmp_path / "plan.json"
    plan.write_text("[]")
    early = FE.load(tmp_path)
    FE.edit(plan, "P2", "rename", pairs=["R=2"], by="page", got=GOT)
    FE.edit(plan, "P1", "rename", pairs=["T=1"], by="cli", got=GOT, edits=early)
    assert sorted(FE.load(tmp_path)) == ["P1", "P2"]


@lite
def test_fp_edit_command_says_a_damaged_edits_file_in_plain_words(tmp_path):
    (tmp_path / "plan.json").write_text("[]")
    (tmp_path / FE.FILE).write_text('{"P1": {"rename"')
    code, text = _cli("fp-edit", tmp_path / "plan.json", "--part", "P1", "show")
    assert _plain(code, text) and FE.FILE in text and "cannot be read" in text, (code, text)
    assert (tmp_path / FE.FILE).read_text() == '{"P1": {"rename"'


@lite
def test_the_page_s_yes_to_an_edit_goes_through_the_same_check_and_lock(tmp_path, monkeypatch):
    from ecadlib import confirm as CF
    from tests.test_mcp_footprint_edit_1201 import _held_tht
    from tests.test_security1123_approvals import ANN, _answer, _call, _demo
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "home"))
    ws, bom, part = _demo(tmp_path)
    plan = _held_tht(ws, bom, part)
    err, text = _call(ws, "edit_footprint", bom=bom, part=part, action="hole")
    assert err and "Not saved" in text, text
    rid = next(r["id"] for r in CF.pending(ws.root) if r["kind"] == "footprint_edit")
    f = plan.parent / FE.FILE
    f.write_text('{"OTHER-PART": {"rename": {"T": "1"}')            # cut off by a sync tool
    assert _answer(ws.root, rid, "yes", ANN) == 2                   # refused in plain words (a ValueError), not saved
    assert f.read_text() == '{"OTHER-PART": {"rename": {"T": "1"}'
    assert [r["id"] for r in CF.pending(ws.root)] == [rid]          # still waiting: answered again once repaired
    f.write_text('{"OTHER-PART": {"rename": {"T": "1"}}}')
    locked = []
    real = FE._locked
    monkeypatch.setattr(FE, "_locked", lambda p: (locked.append(str(p)), real(p))[1])
    assert _answer(ws.root, rid, "yes", ANN) == 0
    saved = FE.load(plan.parent)
    assert saved[part]["hole"] == 1.5 and saved["OTHER-PART"] == {"rename": {"T": "1"}} and locked, (saved, locked)


@lite
def test_a_datasheet_part_is_held_when_its_hand_edits_cannot_be_read(tmp_path, monkeypatch):
    from tests.test_review1125_release import _run
    line = "U1,1,TLV70033,SOT-23-5,TLV70033DBVR,Texas Instruments,LDO 3.3V SOT-23-5"
    (tmp_path / "ok").mkdir()
    ok = _run(tmp_path / "ok", monkeypatch, line)
    assert not any(FE.FILE in str(h) for h in ok[0].get("hold_reasons") or ())
    out = tmp_path / "bad" / "out"
    out.mkdir(parents=True)
    (out / FE.FILE).write_text("[1, 2]")
    bad = _run(tmp_path / "bad", monkeypatch, line)
    assert bad[0]["status"] == "held" and any(FE.FILE in str(h) for h in bad[0]["hold_reasons"]), bad[0]
    assert (out / FE.FILE).read_text() == "[1, 2]"


# ---------------------------------------------------------------- C2: a JSON file that is not a plan
def test_one_plan_loader_says_not_a_plan_in_plain_words():
    assert X.PlanError.plain_error and cliutil.friendly(X.PlanError("x: not a librarian plan"))[2] == 2


@lite
def test_the_plan_loader_takes_a_plan_and_refuses_other_json(tmp_path):
    f = tmp_path / "plan.json"
    f.write_text(json.dumps([{"name": "R-0603-10k", "status": "ready"}, {"name": "U1"}]))
    assert [i["name"] for i in X.load_plan(f)] == ["R-0603-10k", "U1"]
    f.write_text("[]")
    assert X.load_plan(f) == []
    for other in ("null", "{}", '{"version": 0}', '"x"', "[null]", '[{"x": 1}]', '[{"name": null}]', "7"):
        f.write_text(other)
        try:
            X.load_plan(f)
        except X.PlanError as e:
            assert str(f) in str(e)
        else:
            raise AssertionError(f"{other} was read as a plan")


@lite
def test_commands_given_another_json_file_as_the_plan_say_so(tmp_path):
    lock = tmp_path / "library.lock.json"                           # picked by mistake (tab completion)
    lock.write_text(json.dumps({"bom": {"file": "bom.csv"}, "settings": {}, "parts": {"R1": {}}}))
    for argv in (("approve", lock, "status"), ("approve", lock, "approve", "--all", "--user", "bob"), ("parity", lock),
                 ("resolve", lock, "list"), ("review", lock, "--yes", "--offline"),
                 ("where-used", "--projects", tmp_path, "--plan", lock)):
        code, text = _cli(*argv)
        assert _plain(code, text) and "not a librarian plan" in text, (argv[0], code, text)
    assert json.loads(lock.read_text())["parts"] == {"R1": {}}      # nothing written into it


@lite
def test_a_plan_json_of_the_wrong_shape_stops_part_show_and_the_librarian_in_plain_words(tmp_path):
    lib = tmp_path / "lib"
    bom = _bom(tmp_path, "R1,1,10k,0603,,,")
    assert [i["status"] for i in _librarian(tmp_path, bom)] == ["ready"]
    good = (lib / "plan.json").read_text()
    for other in ("null", "{}", '{"version": 0}', "[null]", '[{"x": 1}]'):
        (lib / "plan.json").write_text(other)
        code, text = _cli("part", "show", lib, "RES-0603-10k")
        assert _plain(code, text), (other, code, text)
        code, text = _cli("librarian", bom, "--offline", "--sources", "standard", "-o", lib)
        assert _plain(code, text) and "plan.json" in text, (other, code, text)
        assert (lib / "plan.json").read_text() == other             # not built over
    (lib / "plan.json").write_text(good)                            # the plan back: the same commands work
    code, text = _cli("part", "show", lib, "RES-0603-10k")
    assert code == 0 and "RES-0603-10k" in text, (code, text)
    assert [i["status"] for i in _librarian(tmp_path, bom)] == ["ready"]


# ---------------------------------------------------------------- C3: a damaged .xlsx
def _xlsx(path, rows=40):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["Designator", "Qty", "Value", "Footprint", "Manufacturer", "Mfr. Part #"])
    for i in range(rows):
        wb.active.append([f"R{i + 1}", 1, "10k", "R_0603_1608Metric", "Yageo", f"RC0603FR-07{i}KL"])
    wb.save(path)
    return path


@lite
def test_a_workbook_with_damaged_compressed_data_is_a_plain_message(tmp_path, monkeypatch):
    import zipfile
    f = _xlsx(tmp_path / "bom.xlsx")
    assert len(T.read_bom(f)[0]) == 40                              # the good file reads
    real = zipfile.ZipFile.read
    for exc in (zlib.error("Error -3 while decompressing data: invalid distance too far back"), EOFError("cut off")):
        def read(self, name, *a, _exc=exc, **k):
            if str(getattr(name, "filename", name)).startswith("xl/worksheets/"):
                raise _exc
            return real(self, name, *a, **k)
        monkeypatch.setattr(zipfile.ZipFile, "read", read)
        try:
            T.read_bom(f)
        except ValueError as e:
            assert "not a readable Excel workbook" in str(e) and "bom.xlsx" in str(e), e
        else:
            raise AssertionError("a damaged workbook was read")
        code, text = _cli("triage", f, "--offline", "-o", tmp_path / "t")
        assert _plain(code, text) and "not a readable Excel workbook" in text, (code, text)
        monkeypatch.setattr(zipfile.ZipFile, "read", real)


@lite
def test_a_workbook_with_two_bytes_flipped_in_a_sheet_is_a_plain_message(tmp_path):
    import zipfile
    f = _xlsx(tmp_path / "bom.xlsx", rows=400)
    b = bytearray(f.read_bytes())
    i = zipfile.ZipFile(f).getinfo("xl/worksheets/sheet1.xml")
    off = i.header_offset + 30 + len(i.filename) + 200
    b[off] ^= 0xFF
    b[off + 1] ^= 0xFF
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(bytes(b))
    code, text = _cli("triage", bad, "--offline", "-o", tmp_path / "t")
    assert _plain(code, text) and "not a readable Excel workbook" in text, (code, text)


# ---------------------------------------------------------------- C4 / F5: very long cells
@lite
def test_a_mapped_cell_over_the_cap_holds_the_line_and_is_not_read(tmp_path):
    long_fp = "0603 " * 400                                          # 2,000 characters in the Footprint cell
    lines, _ = T.read_bom(_bom(tmp_path, f'R1,1,10k,"{long_fp}",Yageo,RC0603FR-0710KL,x', "R9,1,1k,0603,,,"))
    held, ok = lines
    assert not held.get("footprint") and "Footprint" in held["bom_hold"] and "1999 characters" in held["bom_hold"], held
    assert "was not read" in held["bom_hold"] and "shorten the cell" in held["bom_hold"]
    assert "bom_hold" not in ok and ok["footprint"] == "0603"
    for field, row in (("MPN", 'R1,1,10k,0603,Yageo,"{}",x'), ("Value", 'R1,1,"{}",0603,Yageo,RC0603FR-0710KL,x'),
                       ("Qty", 'R1,"{}",10k,0603,Yageo,RC0603FR-0710KL,x'),
                       ("Manufacturer", 'R1,1,10k,0603,"{}",RC0603FR-0710KL,x'),
                       ("Description", 'R1,1,10k,0603,Yageo,RC0603FR-0710KL,"{}"')):
        ln = T.read_bom(_bom(tmp_path, row.format("1" * (T.CELL_MAX_BY_FIELD.get(field.lower(), T.CELL_MAX) + 1))))[0][0]
        assert field in ln.get("bom_hold", "") and "1" * 50 not in json.dumps(ln), (field, ln)


@lite
def test_cells_up_to_the_cap_are_read_as_before(tmp_path):
    fp = "R_0603_1608Metric" + " " * 3000                            # trailing blanks do not count
    desc = "Thick film resistor, 1%, 100 ppm, AEC-Q200. " * 22       # 968 characters: a long real description
    url = "https://www.example.com/datasheets/" + "a" * 3000 + ".pdf"
    p = tmp_path / "bom.csv"
    p.write_text("Designator,Qty,Value,Footprint,Manufacturer,MPN,Description,Datasheet\n"
                 f'R1,1,10k,"{fp}",Yageo,RC0603FR-0710KL,"{desc}",{url}\n', encoding="utf-8")
    ln = T.read_bom(p)[0][0]
    assert "bom_hold" not in ln and ln["footprint"] == "R_0603_1608Metric" and ln["description"] == desc.strip(), ln
    assert ln["datasheet"] == url


@lite
def test_a_long_designator_list_is_read_whole_and_a_longer_one_than_a_cell_holds_is_held(tmp_path):
    refs = ", ".join(f"C{i}" for i in range(1, 3001))               # 3,000 decoupling capacitors: 19,891 characters
    assert T.CELL_MAX < len(refs) < T.CELL_MAX_BY_FIELD["designator"]
    lines, _ = T.read_bom(_bom(tmp_path, f'"{refs}",3000,100n,0603,,,', "R9,1,1k,0603,,,"))
    assert "bom_hold" not in lines[0] and T.count_refs(lines[0]["designator"]) == 3000
    items = _librarian(tmp_path, tmp_path / "bom.csv")
    assert [i["status"] for i in items] == ["ready", "ready"], [(i["name"], i.get("hold_reasons")) for i in items]
    refs = ", ".join(f"C{i}" for i in range(1, 6001))               # 40,891 characters: more than a cell can hold
    (tmp_path / "big").mkdir()
    big = _bom(tmp_path / "big", f'"{refs}",6000,100n,0603,,,', "R9,1,1k,0603,,,")
    lines, _ = T.read_bom(big)
    assert "Designator" in lines[0]["bom_hold"] and "40891 characters" in lines[0]["bom_hold"], lines[0]
    items = _librarian(tmp_path / "big", big)
    assert [i["status"] for i in items] == ["held", "ready"], [(i["name"], i["status"]) for i in items]
    assert any("40891 characters" in h for h in items[0]["hold_reasons"]), items[0]["hold_reasons"]


@lite
def test_the_librarian_holds_the_line_with_the_long_cell_and_releases_the_one_beside_it(tmp_path):
    bom = _bom(tmp_path, 'R1,1,10k,"{}",,,'.format("0603 " * 400), "R9,1,1k,0603,,,")
    items = _librarian(tmp_path, bom)
    assert [i["status"] for i in items] == ["held", "ready"], [(i["name"], i["status"]) for i in items]
    assert any("1999 characters" in h and "Footprint" in h for h in items[0]["hold_reasons"]), items[0]["hold_reasons"]


@lite
def test_a_long_cell_of_blanks_or_a_long_note_row_holds_nothing(tmp_path):
    lines, _ = T.read_bom(_bom(tmp_path, 'R1,1,10k,0603,,,"{}"'.format(" " * 5000), "R9,1,1k,0603,,,",
                               ',,,,,,"{}"'.format("All parts RoHS. " * 300)))
    assert [ln["designator"] for ln in lines] == ["R1", "R9"] and not any("bom_hold" in ln for ln in lines), lines


@lite
def test_a_row_of_designators_beside_an_unread_cell_is_not_joined_to_the_line_above(tmp_path):
    # 'R1,R2 / Qty 3' then a row with only a designator continues the list above; with a part number too long to
    # read beside it, it is a line of its own, held
    lines, _ = T.read_bom(_bom(tmp_path, '"R1, R2",3,10k,0603,,,', 'R3,,,,,"{}",'.format("X" * 1500)))
    assert [ln["designator"] for ln in lines] == ["R1, R2", "R3"] and "MPN" in lines[1]["bom_hold"], lines
    lines, _ = T.read_bom(_bom(tmp_path, '"R1, R2",3,10k,0603,,,', "R3,,,,,,"))
    assert [ln["designator"] for ln in lines] == ["R1, R2, R3"], lines   # the ordinary wrapped list still joins


@lite
def test_long_cells_take_seconds_not_minutes(tmp_path):
    # before: Footprint '0603 ' x 4,000 took 12 s, a Designator of 20,000 letters 6.5 s, a Description of 80,000
    # blanks a minute, and each grew with the square of the length (r6 C4, r2 F5)
    t = time.time()
    for k, (field, cell) in enumerate((("fp", "0603 " * 16000), ("des", "x" * 32000), ("desc", " " * 80000),
                                       ("mpn", "RC0603FR-0710KL" + "." * 50000), ("des", "R" * 32000))):
        row = {"des": "R1", "fp": "0603", "mpn": "RC0603FR-0710KL", "desc": "x"}
        row[field] = cell
        (tmp_path / str(k)).mkdir()
        bom = _bom(tmp_path / str(k), f'"{row["des"]}",1,10k,"{row["fp"]}",Yageo,"{row["mpn"]}","{row["desc"]}"')
        T.read_bom(bom)
        _librarian(tmp_path / str(k), bom)
    assert time.time() - t < 30, time.time() - t


def test_the_designator_letters_search_is_linear_and_finds_what_it_found():
    old = re.compile(r"[A-Za-z]+(?=\d)")
    rnd = random.Random(2)
    for _ in range(20000):
        s = "".join(rnd.choice("aBc1_ ,-9") for _ in range(rnd.randint(0, 10)))
        assert SP._REF_LETTERS.findall(s) == old.findall(s), s
    t = time.time()
    assert SP._REF_LETTERS.findall("x" * 400000 + " FB12") == ["FB"]
    assert not SP.is_ferrite("x" * 200000) and SP.is_ferrite("FB1, FB2")
    assert time.time() - t < 5


def test_line_breaks_in_a_cell_become_one_space_in_linear_time():
    old = lambda c: re.sub(r"\s*[\r\n  \x85\x0b\x0c\x1c-\x1e]+\s*", " ", c)
    rnd = random.Random(1)
    for _ in range(20000):
        c = "".join(rnd.choice("ab \t\n\r\x0b\x1c \xa0\x1f") for _ in range(rnd.randint(0, 9)))
        assert T._one_line(c) == old(c), repr(c)
    assert T._one_line("RES 10k\n0603") == "RES 10k 0603"
    t = time.time()
    assert T._one_line(" " * 300000) == " " * 300000 and T._one_line(" " * 300000 + "\n" + " " * 300000) == " "
    assert time.time() - t < 2


def test_the_maker_in_the_mpn_cell_is_found_in_linear_time_and_as_before():
    old = re.compile(r"(.+?)\s*(?:[(\[]\s*([^()\[\]]+?)\s*[)\]]|\s+[-–,]\s*([^,()\[\]]+?)|,\s*([^,()\[\]]+?))")
    rnd = random.Random(3)
    for alpha in ("aB1 ,-–()[] \t", "ab -(),", "a -–", "a ()[]"):
        for _ in range(15000):
            s = "".join(rnd.choice(alpha) for _ in range(rnd.randint(0, 11)))
            m = old.fullmatch(s)
            want = (m.group(1), next(g for g in m.groups()[1:] if g)) if m else None
            if want and not (want[0].strip() and want[1].strip()):
                want = None                                          # blanks only: no part number / no maker either way
            assert T._name_after(s) == want, (s, want, T._name_after(s))
    assert T._drop_maker("C0603C104K5RACTU (KEMET)", "KEMET") == ("C0603C104K5RACTU", True)
    assert T._drop_maker("RK73H1JTTD1002F - KOA Speer", "KOA Speer") == ("RK73H1JTTD1002F", True)
    assert T._drop_maker("Yageo RC0603FR-07470RL", "Yageo") == ("RC0603FR-07470RL", True)
    assert T._drop_maker("B2B-XH-A(LF)(SN)", "JST") == ("B2B-XH-A(LF)(SN)", False)
    t = time.time()
    for s in ("LM358" + " " * 4000, "LM358 " + "- " * 2000, " - ".join(["RC0603FR-0710KL"] * 200), "LM358" + "\t" * 4000):
        assert T._drop_maker(s, "Texas Instruments") == (s, False)   # 4,000 blanks took 98 s
    assert time.time() - t < 2


# ---------------------------------------------------------------- C5: step-gen / footprint gen spec checks
def _spec(tmp_path, name="SOIC-8_3.9x4.9mm_P1.27mm.json", raw=None, **change):
    spec = json.loads((PKG / name).read_text(encoding="utf-8-sig"))
    spec.update(change)
    f = tmp_path / f"spec{len(list(tmp_path.glob('spec*.json')))}.json"
    f.write_text(raw(json.dumps(spec)) if raw else json.dumps(spec))
    return f


@lite
def test_step_gen_checks_a_spec_file_as_footprint_gen_does(tmp_path):
    for change, word in (({"body_width": "3.9"}, "body_width"), ({"body_length": [4.8, 5.0]}, "body_length"),
                         ({"pin_count": "8"}, "pin_count"), ({"pitch": None}, "pitch"),
                         ({"body_width": {"nom": float("nan")}}, "body_width/nom"),
                         ({"body_width": {"nom": float("inf")}}, "body_width/nom"),
                         ({"body_width": {"nom": 1e308}}, "too large"), ({"pin_count": 100000}, "pin_count")):
        f = _spec(tmp_path, **change)
        t = time.time()
        code, text = _cli("step-gen", f, "-o", tmp_path / "x.step")
        assert _plain(code, text) and word in text and "no 3D model made" in text, (change, code, text)
        assert time.time() - t < 10 and not (tmp_path / "x.step").exists()
    f = _spec(tmp_path, raw=lambda s: s.replace("12345.5", "1e999"), height_max={"max": 12345.5})
    code, text = _cli("step-gen", f, "-o", tmp_path / "x.step")
    assert _plain(code, text) and "height_max/max" in text, (code, text)


@lite
def test_step_gen_still_makes_the_bundled_packages_and_a_large_one(tmp_path):
    bad = [(f.name, SG.spec_problem(json.loads(f.read_text(encoding="utf-8-sig")))) for f in sorted(PKG.rglob("*.json"))]
    assert len(bad) > 30 and not [b for b in bad if b[1]], [b for b in bad if b[1]]
    code, text = _cli("step-gen", PKG / "SOIC-8_3.9x4.9mm_P1.27mm.json", "-o", tmp_path / "soic.step")
    assert code == 0 and (tmp_path / "soic.step").stat().st_size > 1000, (code, text)
    code, text = _cli("step-gen", _spec(tmp_path, pin_count=8.0), "-o", tmp_path / "f.step")   # 8.0 is 8
    assert code == 0, (code, text)
    bga = next(f for f in sorted(PKG.rglob("BGA-*.json")))
    big = json.loads(bga.read_text(encoding="utf-8-sig"))
    big.update(name="BGA-900", rows=30, cols=30, pin_count=900, body_length={"nom": 31.0}, body_width={"nom": 31.0})
    for k in ("depopulated", "ball_map"):
        big.pop(k, None)
    assert SG.spec_problem(big) is None and SG.spec_problem(dict(big, pin_count=SG.MAX_COUNT)) is None
    assert "pin_count" in SG.spec_problem(dict(big, pin_count=SG.MAX_COUNT + 1))


@lite
def test_footprint_gen_takes_a_count_written_as_a_whole_float(tmp_path):
    from ecadlib import footprint_gen as F
    f = _spec(tmp_path, "DFN-8-1EP_3x3mm_P0.5mm_EP1.66x2.38mm.json", pins_top_bottom=0.0)
    code, text = _cli("footprint", "gen", f, "-o", tmp_path / "fp")
    assert code == 0 and list((tmp_path / "fp").glob("*.kicad_mod")), (code, text)
    spec = json.loads(f.read_text())
    assert F.whole_counts(spec)["pins_top_bottom"] == 0 and isinstance(F.whole_counts(spec)["pins_top_bottom"], int)
    assert F.whole_counts(dict(spec, pin_count=8.5))["pin_count"] == 8.5     # not a whole number: left for the checks
    plain = json.loads((PKG / "DFN-8-1EP_3x3mm_P0.5mm_EP1.66x2.38mm.json").read_text())
    assert F.whole_counts(plain) is plain


# ---------------------------------------------------------------- C6: symbol
@lite
def test_a_symbol_name_altium_cannot_store_is_a_plain_error(tmp_path):
    pins = tmp_path / "pins.csv"
    pins.write_text("num,name,type\n1,VCC,power_in\n2,GND,power_in\n")
    code, text = _cli("symbol", pins, "-o", tmp_path / "x.SchLib", "--name", "Ω-sensor \U0001f525")
    assert _plain(code, text) and "can't store" in text and "rename it" in text, (code, text)
    assert not (tmp_path / "x.SchLib").exists()
    for bad in (lambda: AL.lib_name("a\nb"), lambda: AL.lib_name("\U0001f525"), lambda: AL.pin_number("α")):
        try:
            bad()
        except AL.Unstorable as e:
            assert isinstance(e, ValueError) and cliutil.friendly(e)[2] == 2
        else:
            raise AssertionError("stored")
    code, text = _cli("symbol", pins, "-o", tmp_path / "ok.SchLib", "--name", "Ω-sensor")   # the ohm sign is kept
    assert code == 0 and (tmp_path / "ok.SchLib").stat().st_size > 0, (code, text)


@lite
def test_a_symbol_too_large_for_altium_says_so(tmp_path):
    big = tmp_path / "big.csv"
    big.write_text("num,name,type\n" + "".join(f"{i},P{i},bidirectional\n" for i in range(1, 20001)))
    code, text = _cli("symbol", big, "-o", tmp_path / "big.SchLib")
    assert _plain(code, text) and "too large for one Altium symbol" in text, (code, text[:300])
    try:
        AL.pin_rec("1", "A", "passive", 0, 40000, 0, 20)
    except AL.Unstorable as e:
        assert "too large" in str(e)
    else:
        raise AssertionError("packed")
    assert AL.pin_rec("1", "A", "passive", 0, 32767, -32768, 20)
    ok = tmp_path / "ok.csv"
    ok.write_text("num,name,type\n" + "".join(f"{i},P{i},bidirectional\n" for i in range(1, 401)))
    code, text = _cli("symbol", ok, "-o", tmp_path / "ok.SchLib")
    assert code == 0 and "400 pins" in text, (code, text)


# ---------------------------------------------------------------- C8: record files of the wrong shape
@lite
def test_read_state_takes_an_object_and_refuses_other_json_in_plain_words(tmp_path):
    f = tmp_path / "state.json"
    f.write_text('{"R1": {"key": "k"}, "U1": {}}')
    assert fsutil.read_state(f, "a record", each=True) == {"R1": {"key": "k"}, "U1": {}}
    f.write_text('{"rows": ["a"], "n": 1}')
    assert fsutil.read_state(f, "a record", keys={"rows": list, "files": list})["rows"] == ["a"]
    for other, kw in (("null", {}), ("[]", {}), ('"x"', {}), ("7", {}), ('{"version": 0}', {"each": True}),
                      ('{"rows": 5}', {"keys": {"rows": list}})):
        f.write_text(other)
        try:
            fsutil.read_state(f, "a record", **kw)
        except fsutil.StateError as e:
            assert str(f) in str(e) and "not a record" in str(e) and cliutil.friendly(e)[2] == 2, e
        else:
            raise AssertionError(f"{other} was read")
    for broken, why in (('{"a": ', "cut short"), ("", "empty"), ("\0" * 40, "cut short")):          # not JSON at all
        f.write_text(broken)
        try:
            fsutil.read_state(f, "a record")
        except fsutil.StateError as e:
            assert str(f) in str(e) and f"a record is {why}" in str(e) and cliutil.friendly(e)[2] == 2, e
        else:
            raise AssertionError(f"{broken!r} was read")


@lite
def test_state_files_of_the_wrong_shape_are_plain_messages(tmp_path):
    from ecadlib import ledger as LG
    lib = tmp_path / "lib"
    bom = _bom(tmp_path, "R1,1,10k,0603,,,")
    assert [i["status"] for i in _librarian(tmp_path, bom)] == ["ready"]
    for name, shapes in (("librarian_state.json", ("null", "[]", '"x"', '{"version": 0}', '{"parts": []}', "", '{"RES-0603-10k": {')),
                         (LG.USAGE, ("null", "[]", '"x"', '{"projects": []}', '{"projects": {"a": 5}}',
                                     '{"projects": {"a": {"parts": {"R1": 5}}}}', '{"schema_version": "x"}'))):
        good = (lib / name).read_text()
        for other in shapes:
            (lib / name).write_text(other)
            code, text = _cli("librarian", bom, "--offline", "--sources", "standard", "-o", lib)
            assert _plain(code, text) and name in text, (name, other, code, text[-300:])
            if name == LG.USAGE:
                try:
                    LG.used_in(lib, "RES-0603-10k")
                except fsutil.StateError:
                    pass
                else:
                    raise AssertionError(f"{other} was read as the usage record")
        (lib / name).write_text(good)
    assert [i["status"] for i in _librarian(tmp_path, bom)] == ["ready"]      # the good files: as before
    assert LG.used_in(lib, "RES-0603-10k")


@lite
def test_the_dblib_sync_record_of_the_wrong_shape_is_a_plain_message(tmp_path):
    from ecadlib import altium_dblib_sync as DS
    f = tmp_path / DS.STATE
    for other in ("null", "[]", '{"rows": 5}', '{"rows": [1]}', '{"files": {}}', '{"writers": []}',
                  '{"writers": {"rows": 5}}'):
        f.write_text(other)
        try:
            DS._read_state(f)
        except fsutil.StateError as e:
            assert DS.STATE in str(e)
        else:
            raise AssertionError(f"{other} was read as the sync record")
    good = {"rows": ["R1"], "files": ["SchLib/a.SchLib"], "writers": {"plans": {}, "rows": {"R1": ["p"]}, "files": {}}}
    f.write_text(json.dumps(good))
    assert DS._read_state(f) == good
    f.write_text("{}")
    assert DS._read_state(f) == {}


# ---------------------------------------------------------------- C9 / F8: numbers of thousands of digits
@lite
def test_a_designator_or_qty_of_thousands_of_digits_is_not_an_error(tmp_path):
    assert T.count_refs("R" + "1" * 5000) == 1 and T.count_refs("R1-R" + "9" * 5000) == 1
    assert T.count_refs("R1, R2, R5-R8") == 6 and T.count_refs("R1-R99999999999") == 99999999999   # as before
    assert T.count_refs("U1A, U1B, R1_CH1") == 2
    for k, row in enumerate(("R" + "1" * 5000 + ",1,10k,0603,,,", "R1," + "1" * 30 + ",10k,0603,,,",
                             "R1," + "1" * 900 + ",10k,0603,,,", "R1," + "1" * 4301 + ",10k,0603,,,",
                             '"R1, R2",' + "9" * 25 + ",10k,0603,,,\nR3,,,,,,")):
        (tmp_path / str(k)).mkdir()
        bom = _bom(tmp_path / str(k), row, "R9,1,1k,0603,,,")
        lines, _ = T.read_bom(bom)
        assert lines[-1]["designator"] == "R9"
        items = _librarian(tmp_path / str(k), bom)                   # ran to the end
        assert items[-1]["status"] == "ready", [(i["name"], i["status"]) for i in items]
    code, text = _cli("triage", _bom(tmp_path, "R" + "1" * 5000 + ",1,10k,0603,,,"), "--offline", "-o", tmp_path / "t")
    assert code == 0 and "internal error" not in text, (code, text[-300:])


@lite
def test_a_qty_that_does_not_match_the_designators_is_still_said(tmp_path):
    from ecadlib.kicad_index import KiCadIndex
    for qty, said in (("3", "Qty 3 but 2 designator(s)"), ("9" * 25, "Qty " + "9" * 20 + " but 2 designator(s)"), ("2", "")):
        (tmp_path / qty[:3]).mkdir()
        lines, _ = T.read_bom(_bom(tmp_path / qty[:3], f'"R1, R2",{qty},10k,0603,,,'))
        note = str(T.triage(lines, KiCadIndex([]), [], None)[0])
        assert (said in note) if said else ("designator(s)" not in note), (qty, note[:400])


# ================================================================ second round: what the review of this branch found
PICO = "Comment,Description,Designator,Footprint,LibRef,Pins,Quantity\n"
BLANK_ROW = '"","",",,","","","",3\n'                             # a real export's row of empty cells and commas
PICO_ROWS = '"10uf 0603","Capacitor SMD 0603","C1,C9","C_0603_1608Metric","","",2\n' \
            '"10k","Resistor SMD 0603","R1","R_0603_1608Metric","","",1\n'


def _plan_commands(plan):
    return {f"{c[0]} {c[-1] if len(c) > 2 else ''}": _cli(*c) for c in (("approve", plan, "status"), ("parity", plan),
                                                   ("resolve", plan, "list"))}


# ---------------------------------------------------------------- a plan the librarian wrote is read back
@lite
def test_a_plan_with_a_part_of_no_name_is_read_as_it_was_before(tmp_path):
    # the librarian wrote such plans (a BOM row of empty cells and commas became a held part named ""), and then its
    # own re-run, approve status, parity and resolve list refused the plan it had written
    bom = _bom(tmp_path, "R1,1,10k,0603,Yageo,RC0603FR-0710KL,x", "C1,1,100n,0603,,,")
    _librarian(tmp_path, bom)
    plan = tmp_path / "lib" / "plan.json"
    items = json.loads(plan.read_text())
    before = _plan_commands(plan)
    held = dict(items[0], name="", status="held", hold_reasons=["no part number and no value"], designators=",,")
    plan.write_text(json.dumps(items + [held]))
    assert [i["name"] for i in X.load_plan(plan)] == [i["name"] for i in items] + [""]
    after = _plan_commands(plan)
    for cmd, (code, text) in after.items():
        assert code == before[cmd][0] and "is not a part" not in text and "internal error" not in text, (cmd, code, text)
    _librarian(tmp_path, bom)                                       # the re-run reads the plan too: no PlanError
    for name in (" ", 7, 2.5):
        X.check_plan([{"name": name}], "plan.json", names_only=True)
    for entry in (5, None, [], {}, {"name": None}, {"name": ["a"]}, {"mpn": "X"}):
        try:
            X.check_plan([entry], "plan.json", names_only=True)
        except X.PlanError as e:
            assert "entry #1 is not a part" in str(e)
        else:
            raise AssertionError(f"{entry!r} was taken as a part")
    X.check_plan([dict(held)], "plan.json")                         # the publishers leave a held one out (2026-12-21, X1)
    try:                                                            # and still want a name to publish under
        X.check_plan([dict(held, status="ready")], "plan.json")
    except X.PlanError as e:
        assert "entry #1" in str(e)
    else:
        raise AssertionError("a ready part with no name was taken by a publisher's check")


@lite
def test_a_bom_row_of_empty_cells_and_commas_is_no_part_and_the_commands_work(tmp_path):
    bom = tmp_path / "bom_PicoBoot.csv"
    bom.write_text(PICO + BLANK_ROW + PICO_ROWS, encoding="utf-8")
    lines, _ = T.read_bom(bom)
    assert [ln["designator"] for ln in lines] == ["C1,C9", "R1"], lines
    for k in (1, 2):                                               # the second run reads the first one's plan
        items = _librarian(tmp_path, bom)
        assert all(str(i["name"]).strip() for i in items), [i["name"] for i in items]
    for cmd, (code, text) in _plan_commands(tmp_path / "lib" / "plan.json").items():
        assert "is not a part" not in text and "internal error" not in text and code in (0, 1), (cmd, code, text)


@lite
def test_a_row_that_names_a_part_beside_a_designator_of_commas_is_still_a_line(tmp_path):
    bom = tmp_path / "bom.csv"
    bom.write_text(PICO + '"10uf 0603","Capacitor",",,","C_0603_1608Metric","","",3\n' + BLANK_ROW.replace(",,", " ; , ")
                   + PICO_ROWS, encoding="utf-8")
    lines, _ = T.read_bom(bom)
    assert [(ln["designator"], ln["value"]) for ln in lines] == [(",,", "10uf 0603"), ("C1,C9", "10uf 0603"), ("R1", "10k")], lines


@lite
def test_approve_status_reads_the_plan_altium365_plan_writes(tmp_path):
    bom = tmp_path / "bom.csv"
    bom.write_text(PICO + BLANK_ROW + PICO_ROWS, encoding="utf-8")
    plan = tmp_path / "plan.json"
    code, text = _cli("altium365", "plan", bom, "-o", plan)
    assert code == 0 and plan.exists(), (code, text)
    code, text = _cli("approve", plan, "status")
    assert code == 0 and "is not a part" not in text, (code, text)
    items = json.loads(plan.read_text())                           # and one written before this fix, with the blank part
    plan.write_text(json.dumps(items + [dict(items[0], name="")]))
    code, text = _cli("approve", plan, "status")
    assert code == 0 and "is not a part" not in text, (code, text)


# ---------------------------------------------------------------- long cells: every reader, and the search itself
SCH = Path(__file__).parent / "fixtures" / "kicad_sch"
REASON = "characters long (the most read there is 1000) and was not read"


def _long_field_holds(tmp_path, src):
    import shutil
    lines, _ = T.read_bom(src)
    one = next(ln for ln in lines if ln.get("footprint"))
    cell = ("0603 " * 4000)[:19999] + "x"                           # 20,000 characters: took 23.6 s in a schematic
    d = tmp_path / "p"
    shutil.copytree(SCH, d)
    text = src.read_text(encoding="utf-8")
    assert text.count(one["footprint"]) >= 1
    (d / src.name).write_text(text.replace(one["footprint"], cell, 1), encoding="utf-8")
    t = time.time()
    got, _ = T.read_bom(d / src.name)
    held = [ln for ln in got if "bom_hold" in ln]
    assert len(held) == 1 and "20000 " + REASON in held[0]["bom_hold"] and "footprint" in held[0]["bom_hold"].lower(), held
    assert "shorten" in held[0]["bom_hold"] and not held[0].get("footprint") and "0603 0603" not in json.dumps(got)
    rest = [ln for ln in got if "bom_hold" not in ln]
    assert rest and all(ln in lines for ln in rest), rest           # the other lines are read as they were
    items = L.run(d / src.name, out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "c", log=QUIET)
    assert time.time() - t < 15, time.time() - t
    said = [i for i in items if any("20000 characters long" in h for h in i.get("hold_reasons") or [])]
    assert len(said) == 1 and said[0]["status"] == "held", [(i["name"], i["status"], i.get("hold_reasons")) for i in items]


@lite
def test_a_long_field_in_a_schematic_holds_its_line_in_seconds(tmp_path):
    _long_field_holds(tmp_path, SCH / "board.kicad_sch")


@lite
def test_a_long_field_in_a_netlist_holds_its_line_in_seconds(tmp_path):
    _long_field_holds(tmp_path, SCH / "board_netlist_kicad7.xml")
    (tmp_path / "net").mkdir()
    _long_field_holds(tmp_path / "net", SCH / "board_netlist_kicad7.net")


def test_lines_from_any_reader_are_capped_in_one_place():
    lines = [{"designator": "R1" * 40000, "value": "v" * 1001, "description": "d" * 4000, "datasheet": "u" * 4001, "dnp": False,
              "bom_note": "n" * 5000, "other_cells": "o" * 5000, "bom_hold": "already held"},
             {"designator": ", ".join(f"C{i}" for i in range(3000)), "mpn": "GRM188R71C104KA01D", "qty": "3000"}]
    T.cap_lines(lines)
    a, b = lines
    assert len(a["designator"]) == 80000 and a["value"] == "" and a["datasheet"] == "" and a["description"] == "d" * 4000 and len(a["bom_note"]) == 5000, a
    assert a["bom_hold"].startswith("already held; ") and "'value' is 1001 characters long (the most read there is 1000)" \
        in a["bom_hold"] and "'datasheet' is 4001 characters long (the most read there is 4000)" in a["bom_hold"], a
    assert "bom_hold" not in b and T.count_refs(b["designator"]) == 3000


def test_the_size_search_does_not_grow_with_the_square_of_the_text():
    # called directly with a text no reader would pass: 80,000 characters took minutes
    for unit in ("0603 ", "RC0603FR-0710KL, ", "EIA 0603 ", "mm 0603 ", "0603 metric ", "0603-"):
        for strict in (False, True):
            t = time.time()
            SP.chip_size((unit * 20000)[:80000], strict=strict)
            assert time.time() - t < 5, (unit, strict, time.time() - t)
    # and what it reads is what it read: the text next to the code decides, however long the text before it
    for text, want in (("R_0603_1608Metric", "0603"), ("Capacitor SMD 0603 (1608 Metric), square end terminal", "0603"),
                       ("SRR1210A", None), ("CMR-1206S", None), ("RES-0603-10k", "0603"), ("43045-1210", None),
                       ("4x0603", None), ("0603USB", None), ("RESC1608X55N", "0603"), ("0603 [mm]", "0201"),
                       ("C0805-10uF", "0805"), ("FV1206-1", None), ("10k 0603 1%", "0603")):
        assert SP.chip_size(text) == want, (text, SP.chip_size(text), want)
        pad = "resistor thick film " * 200                         # 4,000 characters of words before it
        assert SP.chip_size(pad + text) == want, (text, SP.chip_size(pad + text))
        assert SP._in_part_number("X" * 500 + "-0603", 501, 505) and not SP._in_part_number("x " * 300 + "RES-0603", 604, 608)
    long = "0603 " + "resistor " * 3000                            # past the most the search reads: the head is read
    assert len(long) > SP.CHIP_TEXT_MAX and SP.chip_size(long) == "0603"


# ---------------------------------------------------------------- a long description is read
@lite
def test_a_description_of_1400_characters_is_read_whole_and_the_line_released(tmp_path):
    desc = ("Generic 0603 thick film chip resistor for general purpose use; " * 30)[:1400].strip()   # Flux.ai's style
    assert 1300 < len(desc) <= 1400 and T.CELL_MAX < len(desc) < T.CELL_MAX_BY_FIELD["description"] == 4000
    bom = _bom(tmp_path, f'R1,1,10k,0603,Yageo,RC0603FR-0710KL,"{desc}"', "R9,1,1k,0603,,,")
    ln = T.read_bom(bom)[0][0]
    assert ln["description"] == desc and "bom_hold" not in ln, ln
    items = _librarian(tmp_path, bom)                              # built from the whole line, as before the cap
    assert not [h for i in items for h in i.get("hold_reasons") or [] if "characters long" in h or "not read" in h], items
    assert desc in json.dumps(items[0]) and items[1]["status"] == "ready", items[0]
    ln = T.read_bom(_bom(tmp_path, 'R1,1,10k,0603,Yageo,RC0603FR-0710KL,"{}"'.format("d" * 4001)))[0][0]
    assert "Description" in ln["bom_hold"] and "4001 characters long (the most read there is 4000)" in ln["bom_hold"], ln
    ln = T.read_bom(_bom(tmp_path, 'R1,1,"{}",0603,Yageo,RC0603FR-0710KL,x'.format("1" * 1001)))[0][0]
    assert "Value" in ln["bom_hold"] and "(the most read there is 1000)" in ln["bom_hold"], ln   # the others keep 1,000
    t = time.time()                                                 # the slowest pattern found at the cap
    for unit in (" ", "0603 ", "10uF ", "RC0603FR-0710KL, ", "a,"):
        _librarian(tmp_path, _bom(tmp_path, 'R1,1,10k,0603,,,"{}"'.format((unit * 4000)[:3999] + "x"), name="slow.csv"))
    assert time.time() - t < 30, time.time() - t


# ---------------------------------------------------------------- step-gen: the bound, and the specs it built before
@lite
def test_step_gen_takes_up_to_4096_pins_and_makes_a_2500_ball_package_quickly(tmp_path):
    assert SG.MAX_COUNT == 4096                                     # the largest real BGAs have about 2,900 balls
    bga = json.loads(next(f for f in sorted(PKG.rglob("BGA-*.json"))).read_text(encoding="utf-8-sig"))
    for k in ("depopulated", "ball_map"):
        bga.pop(k, None)
    bga.update(name="BGA-2500", rows=50, cols=50, pin_count=2500, body_length={"nom": 52.0}, body_width={"nom": 52.0})
    f = tmp_path / "bga.json"
    f.write_text(json.dumps(bga))
    t = time.time()
    code, text = _cli("step-gen", f, "-o", tmp_path / "bga.step")
    assert code == 0 and (tmp_path / "bga.step").stat().st_size > 100000 and time.time() - t < 120, (code, text, time.time() - t)
    for change in ({"pin_count": 4097}, {"rows": 5000}, {"rows": 100, "cols": 100, "pin_count": 10000},
                   {"rows": 200, "cols": 200, "pin_count": 100}, {"rows": 65, "cols": 64}):
        f.write_text(json.dumps(dict(bga, **change)))
        t = time.time()
        code, text = _cli("step-gen", f, "-o", tmp_path / "no.step")
        assert _plain(code, text) and "4096" in text and not (tmp_path / "no.step").exists() and time.time() - t < 5, (change, text)


@lite
def test_step_gen_still_builds_a_spec_with_notes_of_its_own_or_a_bare_number(tmp_path):
    # both built before the check was added: keys the builder does not know (a note, the datasheet's name) are not
    # read, and a dimension written as a bare number is its nominal
    n = 0
    for src in sorted(PKG.glob("*.json")):
        spec = json.loads(src.read_text(encoding="utf-8-sig"))
        base = SG.generate(str(src))[0]
        f = tmp_path / "s.json"
        f.write_text(json.dumps(dict(spec, my_note="hand note", datasheet="x.pdf")))
        assert SG.generate(str(f))[0] == base, src.name
        for k, v in spec.items():
            if isinstance(v, dict) and set(v) <= {"min", "nom", "max", "tol"} and (v.get("max") or v.get("nom")):
                num = v["nom"] if "nom" in v else v["max"]
                f.write_text(json.dumps(dict(spec, **{k: num})))
                try:
                    SG.generate(str(f))
                except ValueError as e:
                    assert "isn't valid" not in str(e), (src.name, k, str(e))   # not refused by the check
                n += 1
    assert n > 15, n
    soic = json.loads((PKG / "SOIC-8_3.9x4.9mm_P1.27mm.json").read_text(encoding="utf-8-sig"))
    f.write_text(json.dumps(dict(soic, body_width=3.9, note="x")))
    want = SG.generate(dict(soic, body_width=3.9))[0]              # as the builder takes the same dict
    assert SG.generate(str(f))[0] == want
    for change, word in (({"body_width": "3.9"}, "body_width"), ({"body_width": True}, "body_width"),
                         ({"pin_count": {"nom": 8}}, "pin_count"), ({"body_width": {"nom": 3.9, "note": "x"}}, "body_width"),
                         ({"body_width": -3.9}, "body_width")):
        f.write_text(json.dumps(dict(soic, **change)))
        code, text = _cli("step-gen", f, "-o", tmp_path / "x.step")
        assert _plain(code, text) and word in text and "no 3D model made" in text, (change, code, text)


# ---------------------------------------------------------------- hand edits: the inside of the file too
@lite
def test_edits_of_the_wrong_shape_inside_are_refused_like_a_damaged_file(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text("[]")
    f = tmp_path / FE.FILE
    for bad in ({"A": {"rename": "T=1"}}, {"A": {"rename": []}}, {"A": {"rename": {"T": {"x": 1}}}}, {"A": {"same_net": 5}},
                {"A": {"same_net": ["T,R"]}}, {"A": {"same_net": [["T", 2, None]]}}, {"A": {"same_net": [[["T"], "R"]]}},
                {"A": {"hole": "big"}}, {"A": {"hole": True}}, {"A": {"hole": [1]}}, {"A": {"rename": {"T": "1"}},
                                                                                     "B": {"rename": "T=1"}}):
        f.write_text(json.dumps(bad))
        for call in (lambda: FE.load(tmp_path), lambda: FE.edit(plan, "PART-D", "rename", pairs=["T=1"], by="o", got=GOT),
                     lambda: FE.apply(FE.for_part(FE.load(tmp_path), "A"), {"spec": dict(GOT["spec"]), "symbol": {"pins": []}})):
            try:
                call()
            except FE.DamagedEdits as e:
                assert str(f) in str(e) and "nothing is saved over it" in str(e), e
            else:
                raise AssertionError(f"{bad!r} was read as edits")
        assert json.loads(f.read_text()) == bad                    # never saved over
        code, text = _cli("fp-edit", "--part", "A", plan, "show")
        assert _plain(code, text) and "cannot be read" in text, (bad, code, text)
    good = {"A": {"rename": {"T": "1", "R": 2}, "same_net": [["1", "2"], ["3", "4"]], "hole": 0.8, "by": "oliver", "at": "2026-12-06"},
            "B": {"hole": 1, "rename": {}, "same_net": []}, "C": {}}
    f.write_text(json.dumps(good))
    assert FE.load(tmp_path) == good
    res, notes = FE.apply(FE.for_part(FE.load(tmp_path), "A"), {"spec": json.loads(json.dumps(GOT["spec"])), "symbol": {"pins": []}})
    assert [p["number"] for p in res["spec"]["pad_table"]["pads"]] == ["1", "2"], res


@lite
def test_an_edit_that_waits_for_another_command_says_so(tmp_path, monkeypatch):
    from ecadlib.approvals import plan_lock_dir
    plan = tmp_path / "plan.json"
    plan.write_text("[]")
    monkeypatch.setattr(FE, "WAIT_SAY", 0.3)
    holding, release = threading.Event(), threading.Event()

    def hold():
        with fsutil.plan_lock(plan_lock_dir(plan), wait=True):
            holding.set()
            release.wait(10)
    th = threading.Thread(target=hold, daemon=True)
    th.start()
    assert holding.wait(5)
    threading.Timer(1.2, release.set).start()
    err = io.StringIO()
    t = time.time()
    with contextlib.redirect_stderr(err):
        FE.edit(plan, "P1", "rename", pairs=["T=1"], by="o", got=GOT)
    th.join(5)
    assert time.time() - t >= 0.9 and "P1" in FE.load(tmp_path)    # it waited, then saved
    assert err.getvalue().count("waiting for another ecadlib command to finish") == 1, err.getvalue()
    err = io.StringIO()
    with contextlib.redirect_stderr(err):                           # nobody holds it: nothing said
        FE.edit(plan, "P2", "rename", pairs=["T=1"], by="o", got=GOT)
    assert err.getvalue() == "" and set(FE.load(tmp_path)) == {"P1", "P2"}
