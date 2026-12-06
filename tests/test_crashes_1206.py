"""Crashes and small robustness faults from the 2026-11-23 review ("Smaller items"). Run:
python3 -m tests.test_crashes_1206"""
import contextlib, io, os, sys
from pathlib import Path

from ecadlib import cli
from tests.fixtures_lite import lite


@contextlib.contextmanager
def narrow_stdout(encoding="cp1252"):
    """sys.stdout as a Windows pipe gives it: a narrow code page that raises on a character it cannot hold."""
    class Raw(io.BytesIO):
        def close(self):                                # keep the bytes readable after the wrapper has gone
            pass
    raw = Raw()
    old = sys.stdout
    sys.stdout = io.TextIOWrapper(raw, encoding=encoding, errors="strict", newline="\n")
    try:
        yield raw
    finally:
        try:
            sys.stdout.flush()
        except UnicodeEncodeError:
            pass
        finally:
            sys.stdout = old


def _odd_folder(tmp_path, monkeypatch):
    d = tmp_path / "Łódź Ω lab"
    d.mkdir()
    monkeypatch.chdir(d)
    for v in ("ECADLIB_LIB", "ECADLIB_WORKSPACE", "ECADLIB_CONFIG"):
        monkeypatch.setenv(v, "")
        os.environ.pop(v, None)
    monkeypatch.setenv("ECADLIB_NO_STORED_KEYS", "1")
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    return d


@lite
def test_status_prints_a_folder_name_the_console_cannot_hold(tmp_path, monkeypatch):
    d = _odd_folder(tmp_path, monkeypatch)
    (d / "ecadlib_workspace").mkdir()
    (d / "ecadlib.toml").write_text('[naming]\nprefix = "X"\n', encoding="utf-8")   # status prints this file's path
    with narrow_stdout() as raw:
        code = cli.main(["status"])
        sys.stdout.flush()
    text = raw.getvalue().decode("cp1252")
    assert code in (0, 1), code
    assert "lab" in text and "?" in text, text          # the name is printed, with "?" for what cannot be shown


@lite
def test_init_prints_a_folder_name_the_console_cannot_hold(tmp_path, monkeypatch):
    _odd_folder(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    with narrow_stdout() as raw:
        code = cli.main(["init"])
        sys.stdout.flush()
    assert code in (0, 1), (code, raw.getvalue())
    assert b"lab" in raw.getvalue()


@lite
def test_any_print_survives_a_narrow_console_and_the_callers_stream_is_put_back(tmp_path, monkeypatch):
    """The protection is set once for every command, not call by call."""
    seen = {}

    def fake(argv):
        seen["errors"] = sys.stdout.errors
        print("10 kΩ in Łódź")
        return 0
    monkeypatch.setattr(cli, "_main", fake)
    with narrow_stdout() as raw:
        assert cli.main(["anything"]) == 0
        assert sys.stdout.errors == "strict"            # an embedding caller keeps its own setting
    assert seen["errors"] == "replace"
    assert raw.getvalue().decode("cp1252").strip() == "10 k? in ?ód?"


def _utf16_settings(d):
    f = d / "ecadlib.toml"
    f.write_bytes('[naming]\ncomponent = "X-{mpn}"\n\n[setup]\nworkspace = "ws16"\n'.encode("utf-16"))   # Notepad "Unicode"
    return f


def _quiet_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for v in ("ECADLIB_LIB", "ECADLIB_WORKSPACE", "ECADLIB_CONFIG"):
        monkeypatch.setenv(v, "")
        os.environ.pop(v, None)
    monkeypatch.setenv("ECADLIB_NO_STORED_KEYS", "1")
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


@lite
def test_init_and_doctor_read_a_utf16_settings_file(tmp_path, monkeypatch):
    _quiet_env(tmp_path, monkeypatch)
    _utf16_settings(tmp_path)
    for argv in (["doctor"], ["init", "--yes"]):
        code, out, err = _run(argv)
        assert "not readable text" not in err and "UTF-8" not in err, (argv, err)
        assert code in (0, 1), (argv, code, err)          # 1: doctor found something else to fix on this computer
    from ecadlib import rules as RU
    text = RU.read_file(tmp_path / "ecadlib.toml")         # init kept the user's settings when it rewrote the file
    assert RU.parse_text(text)["naming"]["component"] == "X-{mpn}", text


@lite
def test_every_reader_of_the_settings_file_takes_utf16_and_a_utf8_bom(tmp_path, monkeypatch):
    from ecadlib import doctor, easy_setup, firstrun, house_style, rules as RU, rules_infer
    _quiet_env(tmp_path, monkeypatch)
    for data in ('[setup]\nworkspace = "ws16"\n'.encode("utf-16"), '[setup]\nworkspace = "ws16"\n'.encode("utf-16-le").join([b"\xff\xfe", b""]),
                 b"\xfe\xff" + '[setup]\nworkspace = "ws16"\n'.encode("utf-16-be"),
                 b"\xef\xbb\xbf" + b'[setup]\nworkspace = "ws16"\n'):
        f = tmp_path / "ecadlib.toml"
        f.write_bytes(data)
        assert RU.read_file(f) == '[setup]\nworkspace = "ws16"\n', data
        assert Path(firstrun.setup_workspace(tmp_path)).name == "ws16", data
        assert easy_setup._ws_rules_raw(tmp_path)["setup"]["workspace"] == "ws16", data
        assert house_style._rules_raw(f)["setup"]["workspace"] == "ws16", data
        assert doctor.locate(f"{f}: setup.workspace is wrong", f) == 2, data
        got = rules_infer.save('[setup]\nworkspace = "ws16"\n', f)
        assert got.get("unchanged"), (data, got)


@lite
def test_a_settings_file_in_another_encoding_is_named_in_the_message(tmp_path, monkeypatch):
    _quiet_env(tmp_path, monkeypatch)
    (tmp_path / "ecadlib.toml").write_bytes('[setup]\nworkspace = "Ω"\n'.encode("cp1253"))
    for argv in (["doctor"], ["init", "--yes"], ["rules", "check"]):
        code, out, err = _run(argv)
        assert code not in (0, None), (argv, code)
        assert "Traceback" not in err, err
        assert "ecadlib.toml" in out + err and "Excel" not in out + err, (argv, out, err)


def _mirrored_soic8(d):
    import json
    from ecadlib import stdparts as S
    s = S.spec("SOIC-8_3.9x4.9mm_P1.27mm")
    s["name"] = "SOIC8_mirrored"                           # numbered clockwise: the footprint's own check says error
    s["pin_positions"] = [{"number": str(i + 1), "side": "R", "offset": -1.905 + 1.27 * i} for i in range(4)] + \
                         [{"number": str(8 - i), "side": "L", "offset": -1.905 + 1.27 * i} for i in range(4)]
    (d / "s.json").write_text(json.dumps(s), encoding="utf-8")
    return d / "s.json"


@lite
def test_footprint_gen_writes_nothing_when_its_own_check_reports_an_error(tmp_path, monkeypatch):
    spec = _mirrored_soic8(tmp_path)
    code, out, err = _run(["footprint", "gen", str(spec), "-o", str(tmp_path / "out.pretty")])
    assert code not in (0, None), code
    assert "not written" in err and "clockwise" in err, err
    assert not list((tmp_path / "out.pretty").glob("*.kicad_mod"))
    code, out, err = _run(["footprint", "gen", str(spec), "-o", str(tmp_path / "out.pretty"), "--write-failed"])
    assert code not in (0, None), code                     # asked for: the file is there, the command still fails
    assert [p.name for p in (tmp_path / "out.pretty").glob("*.kicad_mod")] == ["SOIC8_mirrored.kicad_mod"]


@lite
def test_footprint_gen_still_writes_a_good_footprint(tmp_path, monkeypatch):
    import json
    from ecadlib import stdparts as S
    (tmp_path / "s.json").write_text(json.dumps(S.spec("SOIC-8_3.9x4.9mm_P1.27mm")), encoding="utf-8")
    code, out, err = _run(["footprint", "gen", str(tmp_path / "s.json"), "-o", str(tmp_path / "out.pretty")])
    assert code in (0, None), (code, err)
    assert len(list((tmp_path / "out.pretty").glob("*.kicad_mod"))) == 1


# ---------------------------------------------------------------- 3D models
def _bbox(solids, name):
    v = [p for s in solids if name in s.name for p in s.verts]
    assert v, (name, [s.name for s in solids])
    return [(min(c), max(c)) for c in zip(*v)]


def _mid(solids, name):
    return [(lo + hi) / 2 for lo, hi in _bbox(solids, name)]


def _sod123(pin1_side):
    other = "L" if pin1_side == "R" else "R"
    return dict(name=f"SOD-123_K_{pin1_side}", package_type="gullwing", pin_count=2, lead_span={"min": 3.55, "max": 3.85},
                body_width={"min": 2.55, "max": 2.85}, body_length={"min": 1.4, "max": 1.8},
                terminal_width={"min": 0.5, "max": 0.7}, terminal_length={"min": 0.25, "max": 0.4},
                pin_positions=[{"number": "1", "side": pin1_side, "offset": 0}, {"number": "2", "side": other, "offset": 0}],
                polarized=True, height_max=1.2)


def test_3d_polarity_band_sits_at_the_pad_1_end_of_the_footprint():
    """Geometry, against the footprint that is built from the same spec: the band lies between the body's middle and
    pad 1 (the cathode of a diode), whichever side pad 1 is on, and stays there when the model is turned to the pads."""
    from ecadlib import footprint_gen as F, step_gen as SG
    for side in ("L", "R"):
        spec = _sod123(side)
        F.validate(spec)
        _, rep = F.build(spec)
        pad1 = next(p for p in rep["pads"] if str(p["num"]) == "1")
        pad2 = next(p for p in rep["pads"] if str(p["num"]) == "2")
        assert (pad1["x"] > 0) == (side == "R") and abs(pad1["y"]) < 1e-6, pad1
        solids, _ = SG.build(spec)
        (bx0, bx1), (by0, by1), _z = _bbox(solids, "polarity band")
        lead1 = _mid(solids, "pin 1")
        assert abs(lead1[0] - pad1["x"]) < 0.6, (lead1, pad1)            # the model's lead 1 is on the footprint's pad 1
        assert bx0 * pad1["x"] > 0 and bx1 * pad1["x"] > 0, (side, bx0, bx1, pad1["x"])    # all of it on pad 1's half
        mid = (bx0 + bx1) / 2
        assert abs(mid - pad1["x"]) < abs(mid - pad2["x"]), (side, mid)
        assert by0 < 0 < by1                                             # across the body, not a dot in a corner
        body = _bbox(solids, "body")
        assert body[0][0] <= bx0 and bx1 <= body[0][1], (body, bx0, bx1)   # on the body, not out over the lead


def test_3d_polarity_mark_is_at_lead_1_in_every_two_lead_family_and_follows_the_pads():
    from ecadlib import step_gen as SG
    n = 0
    for name in ("D_SOD-123", "D_SMA", "CP_EIA-3528-21_Kemet-B", "LED_0603_1608Metric", "D_MiniMELF", "D_SOD-323"):
        spec = SG.spec_from_name(name)
        if not spec or not spec.get("polarized"):
            continue
        n += 1
        solids, _ = SG.build(spec)
        mark = next(s.name for s in solids if "band" in s.name or "mark" in s.name)
        one = "terminal 1" if any(s.name == "terminal 1" for s in solids) else "pin 1"
        two = one[:-1] + "2"
        m, a, b = _mid(solids, mark)[0], _mid(solids, one)[0], _mid(solids, two)[0]
        assert abs(m - a) < abs(m - b), (name, mark, m, a, b)
        # the footprint drawn with pad 1 on the right: the model is turned to it and the mark goes with lead 1
        w = 0.8
        pads = [{"designator": "1", "x": abs(a), "y": 0.0, "w": w, "h": w, "rot": 0},
                {"designator": "2", "x": -abs(a), "y": 0.0, "w": w, "h": w, "rot": 0}]
        text, info = SG.generate(spec, pads=pads)
        assert info["rotation"] == 180 and info["leads_on_pads"], (name, info)
        turned, _ = SG.build(dict(spec, rotation=180))
        assert _mid(turned, mark)[0] > 0, name
    assert n >= 4, n


def test_3d_small_two_lead_part_is_turned_to_a_footprint_drawn_upright_or_the_other_way_round():
    """A small part's leads are within the slack of its pads in more than one turn, the spec's own included: the
    model of an 0603 LED or a small diode stayed lying across a footprint drawn upright (pad 1 at the top or the
    bottom), and an 0201 LED kept its mark at pad 2 of a footprint with pad 1 on the right. The nearest turn wins."""
    import math
    from ecadlib import footprint_gen as F, step_gen as SG
    n = 0
    for name in ("LED_0603_1608Metric", "LED_0201_0603Metric", "D_SOD-523", "CP_EIA-3216-18_Kemet-A", "R_0402_1005Metric"):
        spec = SG.spec_from_name(name)
        _, rep = F.build(spec)
        flat = [{"designator": str(p["num"]), "x": p["x"], "y": -p["y"], "w": p["w"], "h": p["h"], "rot": 0}
                for p in rep["pads"]]
        for turn in (0, 90, 180, 270):
            pads = []
            for p in flat:
                x, y = SG._turn(p["x"], p["y"], turn)
                pads.append(dict(p, x=x, y=y, rot=turn))
            _, info = SG.generate(spec, pads=pads)
            assert info["rotation"] == turn and info["leads_on_pads"], (name, turn, info)
            solids, _ = SG.build(dict(spec, rotation=info["rotation"]))
            one = "terminal 1" if any(s.name == "terminal 1" for s in solids) else "pin 1"
            p1 = next(p for p in pads if p["designator"] == "1")
            p2 = next(p for p in pads if p["designator"] == "2")
            lead = _mid(solids, one)
            assert math.hypot(lead[0] - p1["x"], lead[1] - p1["y"]) < 0.5 * math.hypot(lead[0] - p2["x"], lead[1] - p2["y"]), \
                (name, turn, lead, p1)
            if spec.get("polarized"):
                mark = _mid(solids, next(s.name for s in solids if "band" in s.name or "mark" in s.name))
                assert math.hypot(mark[0] - p1["x"], mark[1] - p1["y"]) < math.hypot(mark[0] - p2["x"], mark[1] - p2["y"]), \
                    (name, turn, mark, p1)
            n += 1
    assert n == 20, n


def test_3d_qfp_read_the_other_way_round_gets_a_real_model_on_its_pads():
    """LQFP-128 14x20 with JEDEC's labels (body_length 20 although lead_span 16 crosses the 14 mm side): the footprint
    turns the body; the model does the same instead of failing with a division by zero."""
    from ecadlib import footprint_gen as F, step_gen as SG
    q = dict(name="LQFP-128_14x20mm_P0.5mm", package_type="qfp", pin_count=128, pitch=0.5, body_length={"nom": 20},
             body_width={"nom": 14}, lead_span={"nom": 16}, lead_span_y={"nom": 22}, pins_left_right=38, pins_top_bottom=26,
             terminal_length={"min": 0.45, "max": 0.75}, terminal_width={"min": 0.17, "max": 0.27}, height_max=1.6)
    F.validate(q)
    _, rep = F.build(q)
    solids, info = SG.build(q)
    assert sum(1 for s in solids if s.name.startswith("pin ") and s.name[4:].isdigit()) == 128
    (bx0, bx1), (by0, by1), _z = _bbox(solids, "body")
    assert abs(bx1 - bx0 - 14) < 0.01 and abs(by1 - by0 - 20) < 0.01, (bx0, bx1, by0, by1)    # as the footprint draws it
    pads = [{"designator": str(p["num"]), "x": p["x"], "y": -p["y"], "w": p["w"], "h": p["h"], "rot": 0} for p in rep["pads"]]
    text, info = SG.generate(q, pads=pads)                                  # footprint y is down, the model's is up
    assert info["leads_on_pads"] and info["rotation"] == 0, info
    for num in ("1", "38", "39", "64", "65", "128"):                        # each lead's foot over its own pad
        p = next(p for p in pads if p["designator"] == num)
        foot = _bbox([s for s in solids if s.name == f"pin {num}"], "pin")
        assert foot[0][0] - 0.3 <= p["x"] <= foot[0][1] + 0.3 and foot[1][0] - 0.3 <= p["y"] <= foot[1][1] + 0.3, (num, p, foot)
    mark = _mid(solids, "pin 1 mark")
    p1 = next(p for p in pads if p["designator"] == "1")
    assert mark[0] * p1["x"] > 0 and mark[1] * p1["y"] > 0, (mark, p1)       # the dot in pad 1's corner


@lite
def test_mcp_save_rules_and_propose_rules_read_a_utf16_settings_file_and_keep_the_gates(tmp_path):
    """The MCP server read the settings file on its own (UTF-8 only): with Notepad's "Unicode" file save_rules and
    propose_rules stopped with "'utf-8' codec can't decode byte 0xff". It reads it as every other reader does; what
    an agent may not change stays refused, and a file in an encoding nothing reads is refused, never replaced."""
    import json
    from ecadlib import mcp_server as M
    from ecadlib.app import Workspace

    def call(name, **args):
        r = M.handle(ws, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]
        return r["isError"], r["content"][0]["text"]
    ws = Workspace(tmp_path / "ws")
    ws.mcp_options = M.Options(confine=True)
    f = ws.root / "ecadlib.toml"
    base = '[release]\nparity = "hold"\n[parameters]\nrequired = ["Manufacturer", "Tolerance"]\n'
    for enc in ("utf-16", "utf-16-be", "utf-8-sig"):
        data = (base if enc != "utf-16-be" else "\ufeff" + base).encode(enc)
        f.write_bytes(data)
        err, text = call("propose_rules")
        assert not err and "codec" not in text, (enc, text[:300])
        err, text = call("save_rules", toml=base.replace('"hold"', '"warn"'), overwrite=True)
        assert err and "save_rules cannot change release.parity" in text, (enc, text[:300])
        assert f.read_bytes() == data, enc
        err, text = call("save_rules", toml=base + '[naming]\ncase = "upper"\n', overwrite=True)
        assert not err and json.loads(text)["saved"], (enc, text[:300])
        assert f.read_text(encoding="utf-8") == base + '[naming]\ncase = "upper"\n', enc
    data = (base + '# caf\u00e9\n').encode("cp1252")                    # Notepad's "ANSI": nothing reads it
    f.write_bytes(data)
    err, text = call("save_rules", toml=base + '[naming]\ncase = "upper"\n', overwrite=True)
    assert err and "not UTF-8" in text and f.read_bytes() == data, text[:300]


# ---------------------------------------------------------------- held parts written with --include-held
def _held_export(tmp_path, held_names):
    import json
    from ecadlib import kicad_export as X
    from tests import test_kicad_export as TX
    plan, items, http = TX._plan(str(tmp_path))
    pl = json.loads(plan.read_text(encoding="utf-8"))
    for it in pl:
        if it["name"] in held_names:
            it["status"] = "held"
            it["hold_reasons"] = ["polarity: cathode pad not confirmed"]
    plan.write_text(json.dumps(pl, indent=1), encoding="utf-8")
    out = tmp_path / "kx"
    rep = X.export(plan, out, "ecadlib", include_held=True, http=http, log=lambda *a, **k: None)
    return plan, out, rep, http


def _descr(f):
    from ecadlib import sexpr
    d = next(iter(sexpr.find(sexpr.parse(f.read_text(encoding="utf-8")), "descr")), None)
    return str(d[1]).strip('"') if d else ""


@lite
def test_include_held_marks_the_footprint_and_the_database_row_too(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from ecadlib import kicad_dblib as KD, kicad_export as X
    plan, out, rep, http = _held_export(tmp_path, {"LED-RED-0603"})
    held = [p for p in rep["parts"] if p.get("held") and p.get("symbol")]
    assert [p["part"] for p in held] == ["LED-RED-0603"], rep["parts"]
    fpn = held[0]["footprint"]
    assert not [q["part"] for q in rep["parts"] if q.get("footprint") == fpn and not q.get("held")]   # its own footprint
    d = _descr(out / "ecadlib.pretty" / f"{fpn}.kicad_mod")
    assert d.startswith(X.HELD_MARK) and "cathode pad not confirmed" in d, d
    for p in rep["parts"]:                                  # a released part's footprint carries no mark
        if not p.get("held") and p.get("footprint"):
            assert X.HELD_MARK not in (out / "ecadlib.pretty" / f"{p['footprint']}.kicad_mod").read_text(encoding="utf-8"), p
    KD.build(plan, out, "ecadlib", include_held=True, log=lambda *a, **k: None)
    rows = {}
    with closing(sqlite3.connect(out / "ecadlib.sqlite")) as con:
        for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            cols = [c[1] for c in con.execute(f'PRAGMA table_info("{t}")')]
            for r in con.execute(f'SELECT * FROM "{t}"').fetchall():
                row = dict(zip(cols, r))
                rows[row["Part ID"]] = row
    led = rows["LED-RED-0603"]
    assert led["Description"].startswith(X.HELD_MARK + " (polarity: cathode pad not confirmed)"), led
    assert led["ecadlib Status"].startswith(X.HELD_MARK), led
    others = [r for k, r in rows.items() if k != "LED-RED-0603"]
    assert others and not any(X.HELD_MARK in str(v) for r in others for v in r.values()), others


@lite
def test_the_held_mark_leaves_the_footprint_when_the_part_is_released(tmp_path, monkeypatch):
    import json
    from ecadlib import kicad_export as X
    plan, out, rep, http = _held_export(tmp_path, {"LED-RED-0603"})
    fpn = next(p["footprint"] for p in rep["parts"] if p["part"] == "LED-RED-0603")
    f = out / "ecadlib.pretty" / f"{fpn}.kicad_mod"
    assert X.HELD_MARK in f.read_text(encoding="utf-8")
    pl = json.loads(plan.read_text(encoding="utf-8"))
    for it in pl:
        if it["name"] == "LED-RED-0603":
            it["status"] = "ready"
            it.pop("hold_reasons", None)
    plan.write_text(json.dumps(pl, indent=1), encoding="utf-8")
    rep2 = X.export(plan, out, "ecadlib", http=http, log=lambda *a, **k: None)
    led = next(p for p in rep2["parts"] if p["part"] == "LED-RED-0603")
    if not led.get("held") and led.get("symbol"):          # released here: the mark is gone with no warning of an edit
        assert X.HELD_MARK not in f.read_text(encoding="utf-8")
        assert not [w for w in rep2["warnings"] if fpn in w and "edited" in w], rep2["warnings"]
    else:                                                  # this fixture's release check holds it: then it stays marked
        assert not f.is_file() or X.HELD_MARK in f.read_text(encoding="utf-8")


# ---------------------------------------------------------------- odd input: a plain message, not "internal error"
@lite
def test_odd_input_files_get_a_plain_message_and_a_failing_exit(tmp_path, monkeypatch):
    _quiet_env(tmp_path, monkeypatch)
    (tmp_path / "junk.json").write_text('[1, 2, "x", null]', encoding="utf-8")
    (tmp_path / "obj.json").write_text('{"a": 1}', encoding="utf-8")
    (tmp_path / "cut.kicad_mod").write_text('(footprint "x" (pad', encoding="utf-8")
    for argv, want in ((["dedupe", "junk.json"], "not a librarian plan"), (["dedupe", "obj.json"], "not a librarian plan"),
                       (["step-gen", "junk.json"], "not a package spec"),
                       (["check", "cut.kicad_mod"], "cannot be read as a KiCad footprint")):
        code, out, err = _run(argv)
        assert code not in (0, None), (argv, code)
        assert "internal error" not in out + err and "Traceback" not in out + err, (argv, out, err)
        assert want in out + err, (argv, out, err)



@lite
def test_a_settings_file_with_windows_line_ends_reads_as_read_text_did(tmp_path):
    """Windows writes CRLF. `init --yes` run twice compares the file's text with what it would write: with the CR kept
    it never said "already says this" (Windows CI, 2026-12-06)."""
    from ecadlib import rules as RU
    f = tmp_path / "ecadlib.toml"
    f.write_bytes(b'[setup]\r\ntool = "kicad"\r\n')
    assert RU.read_file(f) == '[setup]\ntool = "kicad"\n'
    f.write_bytes('[setup]\r\ntool = "kicad"\r\n'.encode("utf-16"))
    assert RU.read_file(f) == '[setup]\ntool = "kicad"\n'

if __name__ == "__main__":
    for _n, _f in sorted(globals().items()):
        if _n.startswith("test_") and callable(_f):
            _f()
            print("ok", _n)
