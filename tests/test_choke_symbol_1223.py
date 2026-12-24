"""2026-12-23: a common-mode choke's own symbol went into the file every plain inductor shares. New ones have a file of
their own (#479); here: what a library already built with the shared file does on the next run (review of #492)."""
from pathlib import Path

from ecadlib import librarian as LB, stdparts as SP
from tests import test_datasheet_batch as TB, test_librarian as TL
from tests.fixtures_lite import lite

SO8 = "SOIC-8_3.9x4.9mm_P1.27mm"
HEAD = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"
A, B = "DLW21SN900SQ2L", "744231091"
NAMES = {A: "IND-SOIC8-90R", B: "IND-SOIC8-90R-744231091"}      # the parts, and so their own symbols


def _run(d, bom, monkeypatch=None, said=None):
    """The librarian on a BOM whose chokes are in KiCad's library, each with eight pins of its own names."""
    http = TB.PdfHTTP({}, syms={f"Lib:{m}": TL.ksym(m, [str(i) for i in range(1, 9)], "L", f"Package_SO:{SO8}") for m in (A, B)})
    if said is not None:
        real = getattr(LB.T.triage, "real", LB.T.triage)
        said_so = lambda *a, **k: [dict(r, src_description=said, src_mpn=r["mpn"] if said else "") for r in real(*a, **k)]
        said_so.real = real
        monkeypatch.setattr(LB.T, "triage", said_so)
    b = Path(d) / "bom.csv"
    b.write_text(HEAD + bom, encoding="utf-8")
    return {LB._mpn_of(i): i for i in LB.run(b, [], Path(d) / "out", cache=Path(d) / "cache", http=http, log=lambda *a: None,
                                         sources=["kicad", "standard"])}


def _choke(des, mpn, desc="Common mode choke 90 ohm"):
    return f"{des},1,90R,{SO8},{'Murata' if mpn.startswith('DLW') else 'Würth Elektronik'},{mpn},,{desc},\n"


def _as_before(monkeypatch):
    """The Library Ref of before 2026-12-23: a part with its own pins stays on the shared one."""
    was = LB.own_symbol_ref

    def old(item, ln, search=""):
        ref, com = item["symbol"]["ref"], item.get("comment")
        got = was(item, ln, search)
        if got not in LB.SHARED_REFS:
            item["symbol"]["ref"], item["comment"], got = ref, com, ref
        return got
    monkeypatch.setattr(LB, "own_symbol_ref", old)
    return was


@lite
def test_a_released_choke_alone_on_the_shared_file_is_kept_as_built(tmp_path, monkeypatch):
    now = _as_before(monkeypatch)
    one = _run(tmp_path, _choke("L1", A))[A]
    assert one["status"] == "ready" and one["symbol"]["ref"] == "Inductor", one.get("hold_reasons")
    monkeypatch.setattr(LB, "own_symbol_ref", now)
    two = _run(tmp_path, _choke("L1", A))[A]
    assert two["status"] == "ready" and two["symbol"] == one["symbol"] and two["comment"] == one["comment"]
    assert not two.get("change")


@lite
def test_two_released_chokes_on_one_file_are_built_again(tmp_path, monkeypatch):
    now = _as_before(monkeypatch)
    bom = _choke("L1", A) + _choke("L2", B)
    one = _run(tmp_path, bom)
    assert one[A]["symbol"]["file"] == one[B]["symbol"]["file"]
    monkeypatch.setattr(LB, "own_symbol_ref", now)
    two = _run(tmp_path, bom)
    state = LB.json.loads((tmp_path / "out/librarian_state.json").read_text(encoding="utf-8"))
    assert {n: Path(state[two[n]["name"]]["symbol"]["file"]).stem for n in (A, B)} == NAMES
    assert two[B]["change"]["state"] == "held"           # its pins may change, so a person approves it: the released one stays
    from ecadlib import change_cli
    done = change_cli.approve(tmp_path / "out/plan.json", [two[B]["name"]], who="kim", comment="ok")
    assert {d["result"] for d in done} == {"released"}, done
    assert {n: i["symbol"]["ref"] for n, i in _run(tmp_path, bom).items()} == NAMES


@lite
def test_a_part_search_that_says_nothing_today_renames_no_released_choke(tmp_path, monkeypatch):
    bom, refs = _choke("L1", A, ""), []
    for said in ("CMC 330MA 2LN 90 OHM SMD", "", "CMC 330MA 2LN 90 OHM SMD"):
        got = _run(tmp_path, bom, monkeypatch, said)[A]
        refs.append((got["status"], got["symbol"]["ref"], bool(got.get("change"))))
    assert refs == [("ready", NAMES[A], False)] * 3, refs


def _item(folder, mpn, desc="", value="", ref="Inductor", comment="=Value"):
    return {"name": mpn, "folder": folder, "description": desc, "comment": comment, "symbol": {"ref": ref},
            "footprint": {"ref": "", "kicad": ""},
            "parameters": [{"name": "Manufacturer Part Number", "value": mpn}, {"name": "Value", "value": value}]}


def test_a_choke_only_the_part_search_calls_one_is_no_two_pin_inductor():
    """DLW21SN900SQ2L on a BOM line with nothing but its number: DigiKey's 'CMC 330MA 2LN 90 OHM SMD' says four pads."""
    it = _item("Passives/Inductors", "DLW21SN900SQ2L")
    assert LB.passive_kind(it, {}, "CMC 330MA 2LN 90 OHM SMD") is None
    assert LB.passive_kind(it, {}, "FIXED IND 4.7UH 1.2A 80 MOHM SMD") == "L"
    r = SP.resolve("L", "", "", "DLW21SN900SQ2L", search="CMC 330MA 2LN 90 OHM SMD")
    assert not r.get("symbol"), r


def test_a_part_with_its_own_pins_never_takes_the_shared_symbol_file():
    a, b, ind = (_item("Passives/Inductors", m) for m in ("DLW21SN900SQ2L", "744231091", "SRN4018-4R7M"))
    assert LB.own_symbol_ref(a, {}, "CMC 330MA 2LN 90 OHM SMD") == a["symbol"]["ref"] == "DLW21SN900SQ2L"
    assert LB.own_symbol_ref(b, {}, "CMC 370MA 2LN 90 OHM SMD") == "744231091"
    assert LB.own_symbol_ref(ind, {}, "FIXED IND 4.7UH 1.2A 80 MOHM SMD") == "Inductor"
    assert a["comment"] == "DLW21SN900SQ2L" and ind["comment"] == "=Value"      # no Value to show: its number
    v = _item("Passives/Inductors", "744232601", value="90R")
    LB.own_symbol_ref(v, {}, "CMC 330MA 2LN 90 OHM SMD")
    assert v["comment"] == "=Value"
    assert LB.own_symbol_ref(a, {}, "CMC 330MA 2LN 90 OHM SMD") == "DLW21SN900SQ2L"      # every run, the same


def test_t_1_3_4_is_a_lamp_size_not_four_terminals():
    assert SP.multi_terminal("LED RED CLEAR T-1 3/4 T/H") is None
    for t in ("4T shunt 1mOhm", "RES 4-T 1m 2512", "shunt 4 T", "RES 470 OHM 1% 4T/SMD", "RES SMD/4T", "RES 1206/4T", "RES 0603/4 T"):
        assert SP.multi_terminal(t), t
