"""Audit 2026-12-22, fourth look, a person's own libraries: a maker's own land for the package named is right; a land of another
package is not, and the note says what was named. Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_own_second"""
import re

from ecadlib import altium_lib as AL, confirm as CF, librarian as L, messages as MS, parity as PY, resolve as RV
from ecadlib.app import Workspace
from tests import test_audit1221_run_again as RA, test_mcp_asks_1222 as MA
from tests.fixtures_lite import lite
from tests.test_audit1222_own import _land, _own, _said

PAD = '(pad "{}" smd rect (at {} {}) (size {} {}) (layers "F.Cu" "F.Paste" "F.Mask"))'


def _pads_at(*pads):
    return '(footprint "MY" (layer "F.Cu") (attr smd) ' + " ".join(PAD.format(*p) for p in pads) + ")"


def _two(apart, long_, wide):
    return _pads_at(("1", -apart / 2, 0, long_, wide), ("2", apart / 2, 0, long_, wide))


def test_a_makers_own_sma_smb_or_smc_land_is_not_held():
    dio = dict(folder="Diodes", kind="D", value="SS14")
    for said, *pads in (("SMA", 3.58, 1.70, 1.68), ("SMB", 3.8745, 1.7155, 2.18), ("SMC", 6.41, 1.72, 3.20),       # Vishay's
                        ("SMA", 4.0, 2.0, 2.0),                                                                    # onsemi's
                        ("SMA", 5.8, 3.6, 1.7), ("SMB", 5.8, 3.6, 1.7)):          # KiCad's D_SMA-SMB_Universal_Handsoldering
        assert _own("MYDIO", _two(*pads), description=f"DIODE SCHOTTKY 40V 1A {said}", **dio) == (None, None), (said, pads)
    for said, std in (("SMA", "D_SMB"), ("SMB", "D_SMA"), ("SMA", "D_SOD-123"), ("SMC", "D_SMB"), ("SMA", "D_SMC")):
        assert _own("MYDIO", _land(std), description=f"DIODE SCHOTTKY 40V 1A {said}", **dio)[0], (said, std)


def test_a_sot89_of_plain_rectangles_is_not_held():
    legs = [("1", -1.95, -1.5, 1.3, 0.9), ("3", -1.95, 1.5, 1.3, 0.9)]
    ln = dict(value="XC6206", description="IC REG LINEAR 3.3V 200MA SOT-89-3")
    for tab in ([("2", -1.95, 0, 1.3, 0.9), ("2", 0.45, 0, 3.1, 1.733)], [("2", -0.3, 0, 4.6, 1.733)],
                [("2", -1.95, 0, 1.3, 0.9), ("4", 0.45, 0, 3.1, 1.733)]):
        assert _own("MYSOT", _pads_at(*legs, *tab), symbol="local:Mine:X", **ln) == (None, None), tab
    assert _own("MYSOT", _land("SOT-23"), symbol="local:Mine:X", **ln)[0]


def _rows(pins, pitch, apart, long_, wide, *more):
    """Two rows of pads, numbered round, their centres `apart`."""
    n = pins // 2
    return _pads_at(*[(str(k + 1 if k < n else pins + n - k), (-apart if k < n else apart) / 2, round(pitch * (k % n - (n - 1) / 2), 3),
                       long_, wide) for k in range(pins)], *more)


def test_another_package_of_the_same_pitch_is_held():
    for said, text in (("8SOIC", _rows(8, 1.27, 3.6, 1.5, 0.6)),                      # legs under the body
                       ("10-DFN (3x3)", _rows(10, 0.5, 4.2, 1.5, 0.3)), ("10MSOP", _rows(10, 0.5, 2.9, 0.8, 0.25, ("11", 0, 0, 1.6, 2.4))),
                       ("8-DFN (3x3)", _rows(8, 0.5, 1.9, 0.6, 0.25, ("9", 0, 0, 0.8, 1.6)))):
        hold, note = _own("MYIC", text, symbol="local:Mine:X", value="X1", mpn="X1", maker="Acme", description=f"IC THING {said}")
        assert hold and said in hold, (said, hold, note)
    for said, text in (("16SSOP", _rows(16, 0.65, 7.2, 1.5, 0.4)),                    # an outline the table lacks, and test pads
                       ("8SOIC", _rows(8, 1.27, 4.95, 1.95, 0.6, ("9", -5, -1.9, 1, 1), ("10", 5, 1.9, 1, 1)))):
        assert _own("MYIC", text, symbol="local:Mine:X", value="X1", mpn="X1", maker="Acme", description=f"IC THING {said}")[0] is None, said


def test_the_note_names_the_package_the_line_names():
    text = _pads_at(("1", -0.51, 0, 0.54, 0.64), ("2", 0.51, 0, 0.54, 0.64), ("1", -0.51, 1.5, 0.8, 0.8), ("2", 0.51, 1.5, 0.8, 0.8))
    hold, note = _own("MYR", text, folder="Resistors", kind="R", value="10k", description="RES 10K OHM 1% 1/10W 0603")
    assert not hold and "the BOM description names one ('RES 10K OHM 1% 1/10W 0603')" in note and "neither" not in note
    said = MS.explain(note)
    assert "RES 10K OHM 1% 1/10W 0603" in said["text"] and "write the package" not in said["fix"], said


@lite
def test_an_own_land_is_compared_again_when_the_part_search_answers_later(tmp_path, monkeypatch):
    (tmp_path / "My.pretty").mkdir()
    (tmp_path / "My.pretty/MYRES.kicad_mod").write_text(re.sub(r'^\(footprint "[^"]*"', '(footprint "MYRES"', _land("R_0402_1005Metric")), encoding="utf-8")
    row = "R1,1,10k,MYRES,ABC123,Acme,RES 10K OHM 1%\n"
    RA._search(monkeypatch, {})                                              # no key yet: nothing names the package
    assert RA._run(tmp_path, row, [tmp_path])[0]["status"] == "ready"
    for said, held in (("0603 (1608 Metric)", 1), ("0603 (1608 Metric)", 1), ("0402 (1005 Metric)", 0)):       # a key, and the same list
        RA._search(monkeypatch, {"ABC123": ("Acme", said, "RES 10K OHM 1% 1/10W " + said[:4])})
        now, _ = RA._run(tmp_path, row, [tmp_path])
        assert len([h for h in now["hold_reasons"] if "the land built is MYRES" in h]) == held, (said, now["status"], now["hold_reasons"])


@lite
def test_a_name_that_turns_a_default_into_another_field_is_asked(tmp_path):
    ws = Workspace(tmp_path / "ws", offline=True)
    f = ws.root / "ecadlib.toml"
    old = '[parameters.defaults]\n"Class" = "50V"\n'
    f.write_text(old)
    err, said = MA._save_rules(ws, old + '[parameters.names]\n"Voltage Rating" = "Class"\n')
    assert err and f.read_text() == old, said                       # "Class" would be the Voltage Rating of every part
    assert 'Voltage Rating: "50V" (now nothing)' in "\n".join(CF.describe(CF.pending(ws.root)[0], ws.root))


@lite
def test_the_wrong_kind_of_altium_library_is_no_bug_of_ecadlib(tmp_path):
    (tmp_path / "a.kicad_mod").write_text(_land("R_0603_1608Metric"), encoding="utf-8")
    AL.write_schlib(tmp_path / "a.PcbLib", [])                               # a .SchLib, picked by mistake
    code, said = _said(PY.main, "pair", tmp_path / "a.kicad_mod", tmp_path / "a.PcbLib")
    assert code == 2 and "a.PcbLib is not a .PcbLib" in said and "looks like a .SchLib" in said, (code, said)


def test_a_connector_with_no_part_number_goes_when_none_is_required():
    def asked(value, land, sym, folder):
        st = {"footprint": {"source": f"kicad:{land}"}, "symbol": {"source": f"kicad:{sym}"}, "verify": [], "tried": []}
        return L.package_unconfirmed(st, {"name": value, "folder": f"Components/{folder}", "parameters": []},
                                     {"value": value, "footprint": land, "designator": "X1"}, {}, None, unnumbered=True)
    assert asked("Conn_01x04", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", "Connector_Generic:Conn_01x04", "Connectors") is None
    assert "no part number to look it up by" in asked("SS54", "Diode_SMD:D_SMA", "Device:D_Schottky", "Diodes")


@lite
def test_an_own_footprint_picked_by_hand_is_compared_as_one_of_kicads_is(tmp_path, monkeypatch):
    (tmp_path / "My.pretty").mkdir()
    for name, std in (("MYRES", "R_0402_1005Metric"), ("MYOK", "R_0603_1608Metric")):
        (tmp_path / f"My.pretty/{name}.kicad_mod").write_text(re.sub(r'^\(footprint "[^"]*"', f'(footprint "{name}"', _land(std)), encoding="utf-8")
    RA._search(monkeypatch, {})
    part = RA._run(tmp_path, "R1,1,10k,R_0603_1608Metric,RC0603FR-0710KL,Yageo,RES 10K OHM 1% 1/10W 0603\n", [tmp_path])[0]
    assert part["status"] == "ready", part["hold_reasons"]

    pick = lambda name: _said(RV.main, tmp_path / "out/plan.json", "--part", part["name"], "--lib", tmp_path, "--offline", "--cache",
                              tmp_path / "cache", "choose", "footprint", f"local:My:{name}")[1]
    said = pick("MYRES")
    assert "now ready" not in said and "the land built is MYRES" in said, said
    assert "now ready" in pick("MYOK")
