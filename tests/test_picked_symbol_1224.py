"""A symbol that a person picked (`ecadlib resolve`), and the footprint beside it.

The footprint of many parts is the one that KiCad names in the symbol its name search found. When a person picked another symbol, the part kept
the footprint of the symbol that was replaced and went out with it, though that symbol was the only one to say which package the part has (a
SOIC-8 land under the MSOP-8 variant's symbol). And when such a part was built again, that footprint was not looked for any more: the released
part was proposed without its footprint, 3D model and datasheet link (review of the hidden pins, 2026-12-24; both in 0.4.1 too).
Plain functions: python3 -m tests.run_all test_picked_symbol_1224"""
import json
from pathlib import Path
from unittest import mock

from ecadlib import altium_lib as AL, change_cli, kicad_import as K, ledger as LG, librarian as L, release_check as RC, resolve as R, stdparts as SP
from tests import test_librarian as TL, test_sister_part_land_1222 as SISTER
from tests.fixtures_lite import lite

SOIC, MSOP, TSSOP, SMA = ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "Package_SO:MSOP-8_3x3mm_P0.65mm", "Package_SO:TSSOP-8_4.4x3mm_P0.65mm",
                          "Diode_SMD:D_SMA")
HEAD = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description\n"
PINS = [str(i) for i in range(1, 9)]
SYMBOLS = {"Regulator_Test:OTHER8": TL.ksym("OTHER8", PINS), "Regulator_Test:TPS1234DGK": TL.ksym("TPS1234DGK", PINS, footprint=MSOP)}
NEAR, EXACT = "TPS1234DSGQ", "TPS1234DSG"               # KiCad has TPS1234DSG, in SOIC-8; Q is no packing code, so that name is held for a look


def library(**symbols):
    with mock.patch.dict(TL.FOOTS, {land: SP.build(land.split(":")[1])[0] for land in (MSOP, TSSOP, SMA)}):
        return TL.FakeHTTP(syms={**SYMBOLS, **{name.replace("__", ":"): text for name, text in symbols.items()}})


def build(folder, http, mpn, cell="", line="U1,1,{},{},ACME,{},Test regulator\n", **kw):
    items, _ = TL.run(folder, http, HEAD + line.format(mpn, cell, f'"{mpn}"'), sources=["kicad"], **kw)
    return next(iter(items.values()))


def pick(folder, http, part, name, kind="symbol", **kw):
    R.choose(Path(folder) / "out/plan.json", part, kind, "kicad:" + name, src=R.Sources(Path(folder) / "cache", http=http),
             **({"user": "A Person <a@example.com>"} if kw.get("approve", True) else {}), **kw)
    return next(i for i in json.loads((Path(folder) / "out/plan.json").read_text(encoding="utf-8")) if i["name"] == part)


def drawn(folder, item):
    sym, = AL.read_schlib(Path(folder) / "out" / item["symbol"]["file"])[1]
    return sorted((r["num"], r["name"]) for r in sym["records"] if r.get("RECORD") == "2")


def told(item):
    return item["source"], item["status"], item["hold_reasons"]


@lite
def test_a_part_with_a_picked_symbol_is_the_same_part_when_it_is_built_again(tmp_path):
    n = 0
    for mpn, cell in ((NEAR, ""), (EXACT, ""), (NEAR, SOIC.split(":")[1]), (EXACT, MSOP.split(":")[1]), ("XYZ999", SOIC.split(":")[1])):
        for symbol in ("TPS1234DSG", "TPS1234DGK", "OTHER8"):
            d, http = tmp_path / str(n), library()
            d.mkdir()
            n += 1
            first = build(d, http, mpn, cell)
            was = pick(d, http, first["name"], "Regulator_Test:" + symbol)
            waits = first["status"] == "ready" and symbol == "TPS1234DGK"      # a released part stays as it is while the pick is asked about
            assert was["source"]["footprint"] and was["source"]["symbol"].endswith("TPS1234DSG" if waits else symbol)
            for how in ({}, {"refresh": [first["name"]]}):
                now = build(d, http, mpn, cell, **how)
                case = mpn, cell, symbol, how
                assert now["source"] == was["source"] and now["parameters"] == was["parameters"], (case, was["source"], now["source"])
                assert now.get("change") == was.get("change") if waits else not now.get("change"), (case, now.get("change"))
                assert waits or told(now) == told(was), (case, told(was), told(now))


@lite
def test_the_footprint_that_came_with_a_replaced_symbol_is_asked_about(tmp_path):
    http = library()
    first = build(tmp_path, http, NEAR)
    assert first["source"]["footprint"] == "kicad:" + SOIC and "check the variant" in " ".join(first["hold_reasons"])
    now = pick(tmp_path, http, first["name"], "Regulator_Test:OTHER8")
    assert now["status"] == "held" and len(now["hold_reasons"]) == 1, now["hold_reasons"]
    assert "Regulator_Test:TPS1234DSG" in now["hold_reasons"][0] and "kicad:" + SOIC in now["hold_reasons"][0], now["hold_reasons"]
    now = pick(tmp_path, http, first["name"], SOIC, "footprint")                                # the person's own footprint settles it
    assert (now["status"], now["hold_reasons"]) == ("ready", []), now["hold_reasons"]
    now = build(tmp_path, http, NEAR, refresh=[first["name"]])
    assert (now["status"], now["hold_reasons"], now.get("change")) == ("ready", [], None), (now["hold_reasons"], now.get("change"))


@lite
def test_a_picked_symbol_that_kicad_draws_for_another_package_is_asked_about(tmp_path):
    ask = "the symbol picked is drawn for MSOP-8_3x3mm_P0.65mm but the land built is SOIC-8_3.9x4.9mm_P1.27mm: check which package the part has"
    for n, (mpn, cell) in enumerate(((NEAR, ""), ("XYZ999", SOIC.split(":")[1]))):
        d, http = tmp_path / str(n), library()
        d.mkdir()
        now = pick(d, http, build(d, http, mpn, cell)["name"], "Regulator_Test:TPS1234DGK")
        assert now["status"] == "held" and sum(ask in h for h in now["hold_reasons"]) == 1, (mpn, now["hold_reasons"])
        assert cell or len(now["hold_reasons"]) == 1, now["hold_reasons"]                        # (one question for the one footprint)
    http = library()
    first = build(tmp_path, http, EXACT)                                               # a released part stays the released one meanwhile
    now = pick(tmp_path, http, first["name"], "Regulator_Test:TPS1234DGK")
    assert told(now) == told(first) and now["status"] == "ready" and ask in now["change"]["refused"], (told(now), now.get("change"))


@lite
def test_a_footprint_you_confirm_is_not_asked_about_again(tmp_path):
    """Pick the footprint too, the one built or another, or say yes to the part as it is: it goes out and no later run asks the same again. So it
    does for a part that is released already, where the symbol picked waits as a change until then."""
    dgk, words = "Regulator_Test:TPS1234DGK", "U1,1,{},{},ACME,{},Test regulator with other words\n"
    runs = {}, {"line": words}, {"refresh": []}, {"line": words, "refresh": []}                       # (a run before the answer)
    for n, (mpn, run, answer) in enumerate((m, r, a) for m, r in ((NEAR, {}), (NEAR, {"line": words}), *((EXACT, r) for r in runs))
                                           for a in (SOIC, MSOP, "yes")):
        d, http = tmp_path / str(n), library()
        d.mkdir()
        first, plan, case = build(d, http, mpn), d / "out" / "plan.json", (mpn, run, answer)
        now = pick(d, http, first["name"], dgk)
        now = build(d, http, mpn, **run) if run else now
        asked = now["hold_reasons"] or now["change"]["asked"]
        assert len(asked) == 1 and "check which package the part has" in asked[0], (case, asked)
        assert mpn == NEAR or told(now) == told(first), (case, told(now))                 # (the released part stays the released one meanwhile)
        if answer != "yes":
            now = pick(d, http, first["name"], answer, "footprint")
        else:
            if mpn == EXACT:
                change_cli.approve(plan, [first["name"]], who="A Person <a@example.com>")
            else:
                assert RC.main([str(plan), "--allow", first["name"], "--reason", "checked with the datasheet"]) == 0
            now = next(i for i in json.loads(plan.read_text(encoding="utf-8")) if i["name"] == first["name"])
        pair = {"symbol": "kicad:" + dgk, "footprint": "kicad:" + (SOIC if answer == "yes" else answer)}
        for how in (None, {}, {"line": words}, {"line": words, "refresh": [first["name"]]}, {"line": words, "refresh": []}):
            now = now if how is None else build(d, http, mpn, **how)
            assert told(now) == (pair, "ready", []) and not now.get("change"), (case, how, told(now), now.get("change"))


@lite
def test_the_footprint_goes_with_the_symbol_that_waits_for_it_and_with_no_other(tmp_path):
    dgk, who = "Regulator_Test:TPS1234DGK", "A Person <a@example.com>"
    both, before = {"symbol": "kicad:" + dgk, "footprint": "kicad:" + MSOP}, "kicad:Regulator_Test:TPS1234DSG"

    def released(name, **kw):
        d, http = tmp_path / name, library()
        d.mkdir()
        return d, http, pick(d, http, build(d, http, EXACT)["name"], dgk, **kw)
    d, http, it = released("map", pin_map={"1": "2", "2": "1"})                            # with its pin map, also when it is built again
    for now in (pick(d, http, it["name"], MSOP, "footprint"), build(d, http, EXACT, refresh=[it["name"]])):
        assert told(now) == (both, "ready", []) and drawn(d, now)[:2] == [("1", "P2"), ("2", "P1")], (told(now), drawn(d, now))
    d, http, it = released("rejected")                                                     # somebody said no to that symbol
    change_cli.reject(d / "out" / "plan.json", [it["name"]], who=who, comment="another chip")
    assert pick(d, http, it["name"], MSOP, "footprint")["source"] == {**both, "symbol": before}
    d, http, it = released("assistant", approve=False)                                     # nobody said yes to that one yet
    now = pick(d, http, it["name"], SOIC, "footprint")
    assert now["source"]["symbol"] == before and now["change"]["state"] == "held", (told(now), now.get("change"))
    d, http, it = released("silent")                                                       # its library does not answer now: nothing is changed
    files = lambda: {f: f.read_bytes() for f in (d / "out" / "models").rglob("*.*Lib")}
    was, real = files(), K.load_symbol
    with mock.patch.object(K, "load_symbol", lambda ref, *a, **k: real(ref, *a, **k) if "DGK" not in ref else (_ for _ in ()).throw(OSError("no answer"))):
        try:
            pick(d, http, it["name"], MSOP, "footprint")
        except OSError:
            pass
        else:
            raise AssertionError("the footprint was put under the released symbol")
    now = build(d, http, EXACT)
    assert files() == was and told(now) == told(it) and now["change"]["state"] == "held", (told(now), now.get("change"))
    assert told(pick(d, http, it["name"], MSOP, "footprint")) == (both, "ready", [])
    d, http = tmp_path / "other", library(Regulator_Test__TEN=TL.ksym("TEN", [*PINS, "9", "10"]))      # what waits is a symbol whose pins do not fit,
    d.mkdir()                                                                                       # and the question is about the one the part has
    name = build(d, http, EXACT)["name"]
    with mock.patch.object(L.Run, "picked_sym_land", lambda *a: None):                              # (as 0.4.1 released it)
        pick(d, http, name, dgk)
    assert "check which package the part has" in str(build(d, http, EXACT, refresh=[name])["hold_reasons"])
    assert pick(d, http, name, "Regulator_Test:TEN")["change"]["state"] == "held"
    now = pick(d, http, name, MSOP, "footprint")
    assert told(now) == (both, "ready", []), (told(now), now.get("change"))


@lite
def test_a_pick_that_was_not_released_is_built_again_as_itself_or_not_at_all(tmp_path):
    """The files on disk are the released ones then. The next build took them for the picked ones: the released drawing got the name of the symbol
    that had been refused, also of one that somebody had rejected."""
    ten, words = "Regulator_Test:TEN", "U1,1,{},{},ACME,{},Test regulator with other words\n"
    for name, symbol, cell in (("pins", ten, ""), ("asked", "Regulator_Test:TPS1234DGK", ""), ("cell", ten, SOIC.split(":")[1])):
        for rejected in (False, True):
            d, http = tmp_path / f"{name}{rejected}", library(Regulator_Test__TEN=TL.ksym("TEN", [*PINS, "9", "10"]))
            d.mkdir()
            first = build(d, http, EXACT, cell)
            assert first["status"] == "ready", first["hold_reasons"]
            was, lg = drawn(d, first), LG.Ledger(d / "out")
            picked = pick(d, http, first["name"], symbol)
            assert told(picked) == told(first) and picked["change"]["state"] == "held", (told(picked), picked.get("change"))
            if rejected:
                change_cli.reject(d / "out" / "plan.json", [first["name"]], who="A Person <a@example.com>", comment="another chip")
            for how in ({"line": words}, {"line": words}, {"line": words, "refresh": [first["name"]]}, {"line": words, "refresh": []}):
                now, case = build(d, http, EXACT, cell, **how), (name, rejected, how)
                assert told(now) == told(first) and drawn(d, now) == was, (case, told(now), drawn(d, now))
                assert lg.head(first["name"])["source"]["symbol"] == first["source"]["symbol"], (case, lg.head(first["name"])["source"])
                waits = lg.proposal(first["name"])
                assert bool(waits) != rejected and bool(now.get("change")) != rejected, (case, waits, now.get("change"))
                if waits:
                    text = lg.get_bytes(waits["files"]["symbol"]["sha256"])
                    (d / "waits.SchLib").write_bytes(text)
                    pins = [r for r in AL.read_schlib(d / "waits.SchLib")[1][0]["records"] if r.get("RECORD") == "2"]
                    assert waits["source"]["symbol"] == "kicad:" + symbol and len(pins) == (10 if symbol == ten else 8), (case, waits["source"], len(pins))


@lite
def test_a_footprint_that_was_refused_leaves_nothing_behind(tmp_path):
    """A footprint picked against the BOM's own package waits with that question. A person who then picks the released one again, or says no, is
    done with it, also after a run in between."""
    cell = SOIC.split(":")[1]
    for n, (between, answer) in enumerate((b, a) for b in ((), ({"refresh": []},), ({"refresh": []}, {})) for a in (SOIC, "no", "yes")):
        d, http = tmp_path / str(n), library()
        d.mkdir()
        first, plan, case = build(d, http, EXACT, cell), d / "out" / "plan.json", (between, answer)
        now = pick(d, http, first["name"], MSOP, "footprint")
        assert told(now) == told(first) and now["change"]["asked"], (case, told(now), now.get("change"))
        for how in between:
            now = build(d, http, EXACT, cell, **how)
        assert now["source"] == first["source"] and LG.Ledger(d / "out").proposal(first["name"])["asked"], (case, now["source"])
        if answer == SOIC:
            now = pick(d, http, first["name"], SOIC, "footprint")
        elif answer == "no":
            change_cli.reject(plan, [first["name"]], who="A Person <a@example.com>", comment="the other package")
            now = build(d, http, EXACT, cell, refresh=[first["name"]])
        elif not between:                                                    # (after a run the released part is asked too: the list is wrong then)
            change_cli.approve(plan, [first["name"]], who="A Person <a@example.com>")
            now = next(i for i in json.loads(plan.read_text(encoding="utf-8")) if i["name"] == first["name"])
        else:
            continue
        pair = {**first["source"], "footprint": "kicad:" + (MSOP if answer == "yes" else SOIC)}
        for how in (None, {}, {"refresh": []}):
            now = now if how is None else build(d, http, EXACT, cell, **how)
            assert told(now) == (pair, "ready", []), (case, how, told(now))


@lite
def test_what_a_replaced_symbol_says_of_the_package_goes_with_it(tmp_path):
    http = library()
    first = build(tmp_path, http, NEAR, MSOP.split(":")[1])
    assert first["source"]["footprint"] == "kicad:" + MSOP and "but the symbol's Footprint property is" in " ".join(first["hold_reasons"])
    now = pick(tmp_path, http, first["name"], "Regulator_Test:TPS1234DGK")
    assert "SOIC" not in " ".join(now["hold_reasons"]), now["hold_reasons"]


@lite
def test_kicads_symbol_of_the_very_number_keeps_its_say_on_the_footprint(tmp_path):
    http = library()
    first = build(tmp_path, http, EXACT)
    assert first["status"] == "ready", first["hold_reasons"]
    now = pick(tmp_path, http, first["name"], "Regulator_Test:OTHER8")                 # only drawn another way: the number still finds SOIC-8
    assert now["status"] == "ready" and now["source"]["footprint"] == "kicad:" + SOIC, now["hold_reasons"]


@lite
def test_your_assistants_pick_stays_held_when_the_part_is_built_again(tmp_path):
    for n, mpn in enumerate((EXACT, NEAR)):
        d, http = tmp_path / str(n), library()
        d.mkdir()
        was = pick(d, http, build(d, http, mpn)["name"], "Regulator_Test:OTHER8", approve=False)
        now = build(d, http, mpn, refresh=[was["name"]])
        assert told(now) == told(was) and "your assistant picked the symbol" in " ".join(now["hold_reasons"]), (told(was), told(now))


@lite
def test_what_the_number_says_against_the_footprint_survives_another_symbol(tmp_path):
    """Picking any other symbol released an SS34 on SMA with no maker named, and a part whose own datasheet lists it in another package."""
    (tmp_path / "sheets").mkdir()
    (tmp_path / "sheets" / "XCA9306DP1,125.pdf").write_bytes(
        SISTER._placed_pdf([(40, 800 - 14 * i, text) for i, text in enumerate(SISTER.NXP.splitlines())]))
    diode = TL.ksym("SS34", ["1", "2"], "D", SMA, "https://www.vishay.com/docs/88751/ss32.pdf", "40V 3A Schottky Barrier Rectifier Diode")
    http = library(Diode__SS34=diode, Device__D_Schottky=TL.ksym("D_Schottky", ["1", "2"], "D"), Interface__XCA9306DP=TL.ksym("XCA9306DP", PINS, footprint=TSSOP))
    for name, mpn, line, other, says in (("a", "SS34", "D1,1,{},{},,{},Schottky\n", "Device:D_Schottky", "its whole series on this one land"),
                                         ("b", "XCA9306DP1,125", "U1,1,XCA9306,{1},NXP,{2},Level shifter\n", "Regulator_Test:OTHER8", "as SOT505-2, another package")):
        d = tmp_path / name
        d.mkdir()
        (d / "ecadlib.toml").write_text(f'[datasheet]\nfolder = "{(tmp_path / "sheets").as_posix()}"\n')
        first = build(d, http, mpn, line=line)
        assert says in " ".join(first["hold_reasons"]), (mpn, first["hold_reasons"])
        for now in (pick(d, http, first["name"], other), build(d, http, mpn, line=line, refresh=[first["name"]])):
            assert now["status"] == "held" and len(now["hold_reasons"]) == 1 and says in now["hold_reasons"][0], (mpn, now["hold_reasons"])


@lite
def test_your_own_footprint_settles_the_package_against_the_symbols_word(tmp_path):
    http = library()
    first = build(tmp_path, http, NEAR, MSOP.split(":")[1])
    now = pick(tmp_path, http, first["name"], MSOP, "footprint")
    assert "but the symbol's Footprint property is" in " ".join(first["hold_reasons"]) and "Footprint" not in " ".join(now["hold_reasons"]), now["hold_reasons"]


@lite
def test_a_plan_of_0_4_1_is_asked_the_same(tmp_path):
    http = library()
    first = build(tmp_path, http, NEAR)
    f = tmp_path / "out" / "librarian_state.json"
    state = json.loads(f.read_text(encoding="utf-8"))
    del state[first["name"]]["hint_by"]
    f.write_text(json.dumps(state), encoding="utf-8")
    now = pick(tmp_path, http, first["name"], "Regulator_Test:OTHER8")
    assert now["status"] == "held" and "is the one of Regulator_Test:TPS1234DSG, a near match of TPS1234DSGQ" in now["hold_reasons"][0], now["hold_reasons"]
    # a symbol that was picked under 0.4.1: which land its library draws it for is looked up when the part is built again
    now = pick(tmp_path, http, first["name"], "Regulator_Test:TPS1234DGK")
    ask, = now["hold_reasons"]
    state = json.loads(f.read_text(encoding="utf-8"))
    assert state[first["name"]]["symbol"].pop("own_land") == MSOP and ask == "verify: " + state[first["name"]]["verify"][0], (ask, state[first["name"]]["verify"])
    state[first["name"]]["verify"] = []
    f.write_text(json.dumps(state), encoding="utf-8")
    now = build(tmp_path, http, NEAR, line="U1,1,{},{},ACME,{},Test regulator with other words\n")
    assert now["hold_reasons"] == [ask], now["hold_reasons"]
    state = json.loads(f.read_text(encoding="utf-8"))
    del state[first["name"]]["symbol"]["own_land"]
    f.write_text(json.dumps(state), encoding="utf-8")
    real = K.load_symbol

    def silent(ref, *a, **k):                                                                                # nothing is let out for want of an answer
        if "DGK" in ref:
            raise OSError("no answer")
        return real(ref, *a, **k)
    with mock.patch.object(K, "load_symbol", silent):
        now = build(tmp_path, http, NEAR, refresh=[first["name"]])
    assert now["status"] == "held" and "is drawn for a land that could not be looked up but" in " ".join(now["hold_reasons"]), now["hold_reasons"]


@lite
def test_a_released_part_of_0_4_1_with_a_pin_lost_takes_one_answer(tmp_path):
    """Its symbol was picked by hand and lost a pin that KiCad hides; it is drawn for another package too. Built again as its hold says, it is
    asked about the footprint: the answer goes onto the symbol drawn anew, not under the one with the lost pin (which could not go out)."""
    dgk, real = "Regulator_Test:TPS1234DGK", K.convert_symbol

    def older(*a, **k):
        sym = real(*a, **k)
        for prim in sym["prims"]:
            if prim[0] == "pin" and prim[1]["num"] == "8":
                prim[1]["hidden"] = True
        return sym
    for answer in (SOIC, MSOP):
        d, http = tmp_path / answer.split(":")[1][:4], library()
        d.mkdir()
        first = build(d, http, EXACT)
        with mock.patch.object(K, "convert_symbol", older), mock.patch.object(RC, "hidden_on_no_net", lambda *a, **k: ""), \
                mock.patch.object(L.Run, "picked_sym_land", lambda *a: None):
            was = pick(d, http, first["name"], dgk)
        pair = {"symbol": "kicad:" + dgk, "footprint": "kicad:" + SOIC}
        assert told(was) == (pair, "ready", []), told(was)
        now = build(d, http, EXACT)
        assert now["status"] == "held" and [h.split(":")[0] for h in now["hold_reasons"]] == ["pins"], now["hold_reasons"]
        now = build(d, http, EXACT, refresh=[first["name"]])
        assert now["status"] == "held" and "check which package the part has" in str(now["hold_reasons"]), now["hold_reasons"]
        now = pick(d, http, first["name"], answer, "footprint")
        for how in (None, {}, {"refresh": []}):
            now = now if how is None else build(d, http, EXACT, **how)
            assert told(now) == ({**pair, "footprint": "kicad:" + answer}, "ready", []) and not now.get("change"), (answer, how, told(now))
            assert not RC.hidden_on_no_net(AL.read_schlib(d / "out" / now["symbol"]["file"])[1]), (answer, how)


@lite
def test_refresh_draws_a_picked_symbol_anew_and_nothing_else_does(tmp_path):
    """A converter that is put right later: only --refresh, which a person asks for, brings its symbol to a part that has a picked one."""
    http, real = library(), K.convert_symbol

    def older(*a, **k):
        sym = real(*a, **k)
        for prim in sym["prims"]:
            if prim[0] == "pin" and prim[1]["name"] == "P8":
                prim[1]["name"] = "WRONG"
        return sym
    first = build(tmp_path, http, EXACT)
    with mock.patch.object(K, "convert_symbol", older):
        was = pick(tmp_path, http, first["name"], "Regulator_Test:OTHER8", pin_map={"1": "2", "2": "1"})
    names = [("1", "P2"), ("2", "P1"), *((n, f"P{n}") for n in PINS[2:7])]
    assert drawn(tmp_path, was) == [*names, ("8", "WRONG")]
    line = "U1,1,{},{},ACME,{},Test regulator with other words\n"
    now = build(tmp_path, http, EXACT, line=line)
    assert drawn(tmp_path, now) == [*names, ("8", "WRONG")] and now["source"] == was["source"]
    now = build(tmp_path, http, EXACT, line=line, refresh=[], keep_picked=True)                             # (`ecadlib rebuild`: files picked by hand stay)
    assert drawn(tmp_path, now) == [*names, ("8", "WRONG")] and now["source"] == was["source"]
    http.routes = {url: text for url, text in http.routes.items() if "OTHER8" not in url}                  # (KiCad does not answer: kept as picked)
    for f in (tmp_path / "cache").rglob("*"):
        if f.is_file() and "OTHER8" in f.read_text(encoding="utf-8", errors="replace"):
            f.unlink()
    now = build(tmp_path, http, EXACT, line=line, refresh=[first["name"]])
    assert drawn(tmp_path, now) == [*names, ("8", "WRONG")] and now["source"] == was["source"], (now["source"], now["hold_reasons"])
    now = build(tmp_path, library(), EXACT, line=line, refresh=[first["name"]])
    waits = now.get("change") or {}
    assert now["source"] == was["source"] and (drawn(tmp_path, now) == [*names, ("8", "P8")] or "WRONG" in str(waits)), (drawn(tmp_path, now), waits)


@lite
def test_a_part_of_your_own_library_keeps_its_footprint_too(tmp_path):
    http = library()
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine" / "Mine.kicad_sym").write_text(TL.ksym("XYZ999", PINS, footprint=SOIC), encoding="utf-8")
    (tmp_path / "bom.csv").write_text(HEAD + "U1,1,XYZ999,,ACME,XYZ999,Test regulator\n", encoding="utf-8")
    built = lambda **kw: L.run(tmp_path / "bom.csv", [str(tmp_path / "mine")], tmp_path / "out", cache=tmp_path / "cache", http=http,
                               log=lambda *a: None, sources=["kicad"], **kw)[0]
    first = built()
    assert first["source"] == {"symbol": "local:Mine:XYZ999", "footprint": "kicad:" + SOIC}, first["source"]
    was = pick(tmp_path, http, first["name"], "Regulator_Test:OTHER8")
    now = built(refresh=[first["name"]])
    assert told(now) == told(was) and not now.get("change"), (told(was), told(now), now.get("change"))


@lite
def test_only_a_footprint_shown_to_be_the_same_is_no_question(tmp_path):
    """The land that the picked symbol is drawn for against the one built. A list of what is another package would miss most of them: of 2,302
    pairs of lands that KiCad's symbols of one name and other packages have, words alone told about one in seven apart."""
    text = {land: SP.build(land)[0] for land in ("SOIC-8_3.9x4.9mm_P1.27mm", "MSOP-8_3x3mm_P0.65mm", "SOT-23", "SOT-23-3", "SOT-23-5", "TSOT-23-5", "SOT-223",
                                                 "SOT-223-3_TabPin2", "QSOP-24_3.9x8.7mm_P0.635mm", "TSSOP-24_4.4x7.8mm_P0.65mm")}
    soic, msop = "SOIC-8_3.9x4.9mm_P1.27mm", "MSOP-8_3x3mm_P0.65mm"
    text["SO-8_3.9x4.9mm_P1.27mm"] = text[soic]
    longer = SP.build(soic, "A")[0]                              # the same package with longer pads, as a datasheet or a house draws it
    other_way = longer.replace('(pad "1"', '(pad "x"').replace('(pad "8"', '(pad "1"').replace('(pad "x"', '(pad "8"')
    (tmp_path / "mine" / "Mine.pretty").mkdir(parents=True)
    (tmp_path / "mine" / "Mine.pretty" / "SO8.kicad_mod").write_text(longer, encoding="utf-8")

    def land(ref, http):
        name = ref.split(":")[1]
        if name not in text:
            raise FileNotFoundError(ref)
        return text[name], ref
    run = L.Run(tmp_path, None, None, [str(tmp_path / "mine")], [])

    def asked(src, pads, drawn, sym="kicad:Lib:PART", **more):
        (tmp_path / "x.kicad_mod").write_text(pads, encoding="utf-8")
        st = {"symbol": {"source": sym, "own_land": drawn, "chosen": True}, "footprint": {"source": src, "kicad_mod": "x.kicad_mod", **more}}
        with mock.patch.object(K, "load_footprint", land):
            return run.picked_sym_land(st, None)
    so, sot, dfn = "Package_SO:", "Package_TO_SOT_SMD:", "Package_DFN_QFN:"
    for src, pads, drawn, sym in (("kicad:" + so + soic, text[soic], so + soic, "kicad:Lib:PART"),
                                  ("kicad:" + so + soic, text[soic], so + "SO-8_3.9x4.9mm_P1.27mm", "kicad:Lib:PART"),
                                  ("standard:" + so + soic, text[soic], soic, "kicad:Lib:PART"),                       # (a symbol that leaves out the library)
                                  ("kicad:" + sot + "SOT-23-5", text["SOT-23-5"], sot + "SOT-23-5_HandSoldering", "kicad:Lib:PART"),   # (not read at all)
                                  ("kicad:" + sot + "SOT-23", text["SOT-23"], sot + "SOT-23-3", "kicad:Lib:PART"),
                                  ("datasheet:https://maker.example/x.pdf", longer, so + soic, "kicad:Lib:PART"),
                                  ("easyeda:C1", longer, so + soic, "kicad:Lib:PART"),
                                  ("local:Mine:SO8", longer, "Mine:SO8", "local:Mine:PART"),
                                  ("kicad:" + so + soic, text[soic], "Mine:SO8", "local:Mine:PART"),
                                  ("local:Mine:SO8", longer, so + soic, "kicad:Lib:PART"),
                                  ("kicad:" + so + soic, text[soic], "", "kicad:Lib:PART")):                           # (its library names none)
        assert asked(src, pads, drawn, sym) is None, (src, drawn, asked(src, pads, drawn, sym))
    for src, pads, drawn, sym in (("kicad:" + so + soic, text[soic], so + msop, "kicad:Lib:PART"),
                                  ("kicad:" + sot + "SOT-23-5", text["SOT-23-5"], sot + "TSOT-23-5", "kicad:Lib:PART"),        # (as of a BOM's name)
                                  ("kicad:" + sot + "SOT-223", text["SOT-223"], sot + "SOT-223-3_TabPin2", "kicad:Lib:PART"),  # (tab: pad 4, pad 2)
                                  ("standard:" + so + "QSOP-24_3.9x8.7mm_P0.635mm", text["QSOP-24_3.9x8.7mm_P0.635mm"],
                                   so + "TSSOP-24_4.4x7.8mm_P0.65mm", "kicad:Lib:PART"),                                        # (pads within 0.3 mm)
                                  ("kicad:" + so + soic, text[soic], "Package_BGA:BGA-9_1.6x1.6mm_Layout3x3_P0.5mm", "kicad:Lib:PART"),
                                  ("kicad:" + so + soic, text[soic], dfn + "Diodes_UDFN2020-6_Type-F", "kicad:Lib:PART"),
                                  ("datasheet:https://maker.example/x.pdf", longer, so + msop, "kicad:Lib:PART"),
                                  ("datasheet:https://maker.example/x.pdf", other_way, so + soic, "kicad:Lib:PART"),
                                  ("local:Mine:SOIC-8_3.9x4.9mm_P1.27mm", text[msop], so + soic, "kicad:Lib:PART"),             # (one's own name)
                                  ("kicad:" + so + msop, text[msop], "Mine:SO8", "local:Mine:PART"),
                                  ("kicad:" + so + soic, text[soic], "Elsewhere:SO8", "local:Mine:PART")):                      # (cannot be read)
        said = asked(src, pads, drawn, sym)
        assert said and f"drawn for {drawn.split(':')[-1]} but the land built is " in said and said.endswith(": check which package the part has"), (src, drawn, said)
        assert asked(src, pads, drawn, sym, chosen=True) is None                              # the person's own footprint too: their pair
        assert asked(src, pads, drawn, sym, chosen=True, chosen_by="assistant") == said
    assert "is the one read from the datasheet (8 pads at 1.27 mm pitch, 5.05 x 3.81 mm between the outer ones): check" in \
        asked("datasheet:https://maker.example/x.pdf", longer, so + msop)                                     # (which land it was asked about)
