"""A symbol that a person picked (`ecadlib resolve`), and the footprint beside it.

The footprint of many parts is the one that KiCad names in the symbol its name search found. When a person picked another symbol, the part kept
the footprint of the symbol that was replaced and went out with it, though that symbol was the only one to say which package the part has (a
SOIC-8 land under the MSOP-8 variant's symbol). And when such a part was built again, that footprint was not looked for any more: the released
part was proposed without its footprint, 3D model and datasheet link (review of the hidden pins, 2026-12-24; both in 0.4.1 too).
Plain functions: python3 -m tests.run_all test_picked_symbol_1224"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ecadlib import altium_lib as AL, change_cli, change_gate as CG, fingerprint as FP, holds as HL, kicad_import as K, ledger as LG, librarian as L, release_check as RC, resolve as R, stdparts as SP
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


def answered(folder, part, answer):
    """A person says yes or no to the change that waits, or lets the part out as it is -> the part."""
    plan, who = Path(folder) / "out" / "plan.json", "A Person <a@example.com>"
    if answer == "anyway":
        assert RC.main([str(plan), "--allow", part, "--reason", "checked with the datasheet"]) == 0
    elif answer == "yes":
        change_cli.approve(plan, [part], who=who)
    else:
        change_cli.reject(plan, [part], who=who, comment="another chip")
    return next(i for i in json.loads(plan.read_text(encoding="utf-8")) if i["name"] == part)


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
    ask = "the symbol picked (Regulator_Test:TPS1234DGK) is drawn for MSOP-8_3x3mm_P0.65mm but the land built is SOIC-8_3.9x4.9mm_P1.27mm: check which package the part has"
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
def test_the_footprint_you_pick_answers_any_question_about_the_package(tmp_path):
    """The list names one package and KiCad's symbol of that number another: the footprint picked next went under the released symbol."""
    other, cell = "Regulator_Test:OTHER8", MSOP.split(":")[1]
    http = library(Regulator_Test__OTHER8=TL.ksym("OTHER8", PINS).replace('(name "P', '(name "O'))
    d = tmp_path / "list"
    d.mkdir()
    was = answered(d, build(d, http, EXACT, cell)["name"], "anyway")
    now = pick(d, http, was["name"], other)
    assert told(now) == told(was) and "the BOM names MSOP-8" in now["change"]["asked"][0], (told(now), now.get("change"))
    now = pick(d, http, was["name"], SOIC, "footprint")                                                 # (not the list's: it waits, as one pair)
    assert told(now) == told(was) and "the land built is SOIC-8" in now["change"]["asked"][0], (told(now), now.get("change"))
    assert LG.Ledger(d / "out").proposal(was["name"])["source"] == {"symbol": "kicad:" + other, "footprint": "kicad:" + SOIC}
    now = pick(d, http, was["name"], MSOP, "footprint")
    for how in (None, {}, {"refresh": []}):
        now = now if how is None else build(d, http, EXACT, cell, **how)
        assert told(now) == ({"symbol": "kicad:" + other, "footprint": "kicad:" + MSOP}, "ready", []) and not now.get("change"), (how, told(now))
        assert drawn(d, now)[0] == ("1", "O1"), (how, drawn(d, now))
    # where only another footprint waits, the symbol is the released one and is not drawn anew
    d, cell, newer = tmp_path / "land", SOIC.split(":")[1], library(Regulator_Test__OTHER8=TL.ksym("OTHER8", PINS).replace('(name "P', '(name "N'))
    d.mkdir()
    was = pick(d, http, build(d, http, EXACT, cell)["name"], other)
    assert was["status"] == "ready" and pick(d, http, was["name"], MSOP, "footprint")["change"]["asked"]
    now = pick(d, newer, was["name"], SOIC, "footprint")
    assert told(now) == told(was) and drawn(d, now) == drawn(d, was) and not now.get("change"), (told(now), drawn(d, now), now.get("change"))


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
def test_a_symbol_you_rejected_and_then_pick_again_is_your_pick(tmp_path):
    """The no stayed on it: the footprint picked next went under the symbol that was to be replaced, and that pair was released. An assistant's
    pick of the same symbol takes no person's no back."""
    dgk, words = "Regulator_Test:TPS1234DGK", {"line": "U1,1,{},{},ACME,{},Test regulator with other words\n"}
    for n, (between, after) in enumerate((b, a) for b in ((), ({},), (words,)) for a in ((), ({},), (words, {"refresh": []}))):
        answer = (MSOP, SOIC, "yes")[(n + n // 3) % 3]
        d, http, case = tmp_path / str(n), library(), (between, after, answer)
        d.mkdir()
        name = build(d, http, EXACT)["name"]
        pick(d, http, name, dgk)
        answered(d, name, "no")
        for how in between:
            assert not build(d, http, EXACT, **how).get("change"), case
        now = pick(d, http, name, dgk, approve=False)
        assert now["change"].get("rejected_by") or between == (words,), (case, now["change"])                 # (with other words it is another change)
        assert now["source"]["symbol"] == "kicad:Regulator_Test:TPS1234DSG", (case, told(now))
        now = pick(d, http, name, dgk)
        for how in (None, *after):
            now = now if how is None else build(d, http, EXACT, **how)
            assert now["status"] == "ready" and now["source"]["symbol"] == "kicad:Regulator_Test:TPS1234DSG", (case, how, told(now))
            assert now["change"]["asked"] and not now["change"].get("rejected_by"), (case, how, now["change"])
        now = answered(d, name, "yes") if answer == "yes" else pick(d, http, name, answer, "footprint")
        pair = {"symbol": "kicad:" + dgk, "footprint": "kicad:" + (SOIC if answer == "yes" else answer)}
        for how in (None, {}, {"refresh": []}):
            now = now if how is None else build(d, http, EXACT, **how)
            assert told(now) == (pair, "ready", []) and not now.get("change"), (case, how, told(now), now.get("change"))
    d, http = tmp_path / "twice", library()
    d.mkdir()
    name = build(d, http, EXACT)["name"]
    for _ in range(2):                                                                      # a second no counts like the first
        pick(d, http, name, dgk)
        answered(d, name, "no")
    assert pick(d, http, name, MSOP, "footprint")["source"] == {"symbol": "kicad:Regulator_Test:TPS1234DSG", "footprint": "kicad:" + MSOP}


@lite
def test_a_yes_for_one_symbol_is_no_yes_for_another(tmp_path):
    """Two symbols drawn for the same other package: the question named the packages only, so the answer for the first released the second."""
    http, cell = library(Regulator_Test__SAMELAND=TL.ksym("SAMELAND", PINS, footprint=SOIC)), MSOP.split(":")[1]
    was = build(tmp_path, http, "XYZ999", cell)
    for symbol, extra in (("SAMELAND", {}), ("TPS1234DSG", {}), ("TPS1234DSG", {"pin_map": {"1": "2", "2": "1"}}), ("SAMELAND", {})):
        now = pick(tmp_path, http, was["name"], "Regulator_Test:" + symbol, **extra)
        released = was["status"] == "ready"                                                 # (then the part stays as it is and the pick waits)
        asked = [q for q in (now["change"]["asked"] if released else now["hold_reasons"]) if "the symbol picked" in q]
        assert len(asked) == 1 and f"(Regulator_Test:{symbol}{', pin map 1->2, 2->1' if extra else ''}) is drawn for SOIC-8" in asked[0], (symbol, extra, asked)
        assert told(now) == told(was) if released else now["status"] == "held", (symbol, extra, told(now))
        was = answered(tmp_path, was["name"], "yes" if released else "anyway")
        for how in (None, {}, {"refresh": []}):
            now = was if how is None else build(tmp_path, http, "XYZ999", cell, **how)
            assert told(now) == ({"symbol": "kicad:Regulator_Test:" + symbol, "footprint": "kicad:" + MSOP}, "ready", []), (symbol, extra, how, told(now))
            assert not now.get("change") and (drawn(tmp_path, now)[0] == ("1", "P2")) == bool(extra), (symbol, extra, how, drawn(tmp_path, now))


@lite
def test_a_no_leaves_the_picks_that_were_released_before(tmp_path):
    """A person's no is for the pick that waits. What the released part has was picked by hand too: the next build forgot it, held the part or
    proposed KiCad's own symbol in its place, and one with a pin map without it."""
    words, swap = {"line": "U1,1,{},{},ACME,{},Test regulator with other words\n"}, {"1": "2", "2": "1"}
    after = (words, {}, {**words, "refresh": []}, {"refresh": []})
    dsg, dgk, ten = "Regulator_Test:TPS1234DSG", "Regulator_Test:TPS1234DGK", "Regulator_Test:TEN"
    for n, (mpn, cell, picks, other) in enumerate((("XYZ999", MSOP.split(":")[1], ((dsg, "symbol", {}), "anyway"), dgk),
                                                   (NEAR, "", (("Regulator_Test:OTHER8", "symbol", {}), (TSSOP, "footprint", {})), ten),
                                                   (EXACT, "", ((dsg, "symbol", {"pin_map": swap}),), dgk),
                                                   (EXACT, "", ((MSOP, "footprint", {}),), "Regulator_Test:OTHER8"),
                                                   (EXACT, "", ((dgk, "symbol", {"pin_map": swap}), (MSOP, "footprint", {})), dsg))):
        d, http = tmp_path / str(n), library(Regulator_Test__TEN=TL.ksym("TEN", [*PINS, "9", "10"]))
        d.mkdir()
        name = build(d, http, mpn, cell)["name"]
        for p in picks:
            was = answered(d, name, p) if p == "anyway" else pick(d, http, name, *p[:2], **p[2])
        pins = drawn(d, was)
        assert was["status"] == "ready" and not was.get("change"), (n, told(was), was.get("change"))
        for waits in ((), (words, {"refresh": []})):                                        # (at once, and built again while it waits)
            now = pick(d, http, name, other, pin_map={"3": "4", "4": "3"}, approve=False)
            assert told(now) == told(was) and now["change"]["state"] == "held", (n, waits, told(now), now.get("change"))
            for how in waits:
                assert build(d, http, mpn, cell, **how)["change"]["state"] == "held", (n, how)
            answered(d, name, "no")
            for how in after:
                now = build(d, http, mpn, cell, **how)
                assert told(now) == told(was) and drawn(d, now) == pins and not now.get("change"), (n, waits, how, told(now), now.get("change"))


@lite
def test_a_pick_you_took_back_with_revert_is_not_built_again(tmp_path):
    """`part revert` puts the older files back. The next run gave them the names of the picks taken back, and --refresh proposed the symbol of the
    one with the footprint of the other."""
    dgk, other, who = "Regulator_Test:TPS1234DGK", "Regulator_Test:OTHER8", "A Person <a@example.com>"
    words = {"line": "U1,1,{},{},ACME,{},Test regulator with other words\n"}
    both = (dgk, "symbol"), (MSOP, "footprint")
    for n, (before, picks) in enumerate(((None, both), (None, ((other, "symbol"),)), (None, ((MSOP, "footprint"),)), ((other, "symbol"), ((MSOP, "footprint"),)))):
        for m, run in enumerate(({}, words, {"refresh": []})):
            d, http = tmp_path / f"{n}{m}", library(Regulator_Test__OTHER8=TL.ksym("OTHER8", PINS).replace('(name "P', '(name "O'))
            d.mkdir()
            was, plan, out = build(d, http, EXACT), d / "out" / "plan.json", lambda: LG.Ledger(d / "out").head(name)["revision"]
            name = was["name"]
            was = pick(d, http, name, *before) if before else was
            rev, pins = out(), drawn(d, was)
            if before:                                                                                    # (a revision of other words in between)
                build(d, http, EXACT, **words)
            for p in picks:
                now = pick(d, http, name, *p)
            picked, new, newest = told(now), drawn(d, now), out()
            assert picked != told(was) and picked[1] == "ready" and newest > rev, (n, picked)
            change_cli.revert(plan, f"{name}@{rev}", who=who, comment="back")
            forth = m == 0 and n % 2 == 0
            for how in ({}, {}) if forth else (run, {}, {**words, "refresh": []}, {}):
                now = build(d, http, EXACT, **how)
                assert told(now) == told(was) and drawn(d, now) == pins and not now.get("change"), (n, run, how, told(now), now.get("change"))
            change_cli.revert(plan, f"{name}@{newest}", who=who, comment="and forth")                     # the picks are the part's again (once it was
            for how in ({}, words, {"refresh": []}):                                                      # built without them, they are proposed away)
                now = build(d, http, EXACT, **how)
                assert told(now) == picked and drawn(d, now) == new, (n, run, how, told(now), drawn(d, now))
                assert not forth or not now.get("change"), (n, run, how, now.get("change"))
    d, http = tmp_path / "next", library()                                                                # the footprint picked next goes with the
    d.mkdir()                                                                                             # symbol the part has
    name = build(d, http, EXACT)["name"]
    pick(d, http, name, other)
    change_cli.revert(d / "out" / "plan.json", f"{name}@1", who=who, comment="back")
    now = pick(d, http, name, MSOP, "footprint")
    for how in (None, {}, {"refresh": []}):
        now = now if how is None else build(d, http, EXACT, **how)
        assert told(now) == ({"symbol": "kicad:Regulator_Test:TPS1234DSG", "footprint": "kicad:" + MSOP}, "ready", []), (how, told(now))
        assert drawn(d, now)[0] == ("1", "P1") and not now.get("change"), (how, drawn(d, now), now.get("change"))


def test_which_build_the_released_part_is():
    """The build record is the last build's. Guard.build_held says when the released part is another one: only then are its files not the record's."""
    a, b, c = (dict(event="release", writer="librarian", digest=d) for d in "abc")
    by = lambda line, writer, **kw: {**line, "writer": writer, **kw}
    waits, undone = by(b, "resolve", event="hold", built=True), lambda line: by(line, "revert", event="revert")
    for lines, held in (([a], ""), ([a, waits], "b"), ([a, by(waits, "librarian", built=False)], ""), ([a, waits, by(b, "approve")], ""),
                        ([a, waits, by(b, "librarian", event="superseded")], ""), ([a, by(c, "style")], ""), ([by(a, "adopt")], ""),
                        ([a, b, undone(a)], "b"), ([a, b, undone(a), undone(b)], ""), ([a, b, undone(a), undone(b), undone(a)], "b"),
                        ([a, b, by(c, "style"), undone(a)], "b"), ([a, b, by(c, "style"), undone(a), undone(c)], ""),            # (c: b in another style)
                        ([a, b, undone(a), by(c, "style")], "b"), ([a, waits, by(b, "approve"), undone(a)], "b"),
                        ([c, a, waits, by(b, "revert", event="superseded"), undone(c)], "b"),
                        ([c, a, waits, by(b, "librarian", event="superseded"), undone(c)], "a")):
        ledger = SimpleNamespace(history=lambda part: list(lines), digests=lambda line: {line["digest"]})
        assert CG.Guard.build_held(SimpleNamespace(ledger=ledger), "P") == held, ([(x["event"], x["writer"], x["digest"]) for x in lines], held)


@lite
def test_a_pick_of_what_the_part_has_already(tmp_path):
    """Another symbol waits, and a person picks the released one again: the other one is off the table. The build record said the released one
    then, and a yes for what still waited put the other drawing out under that name. The released footprint picked again says nothing of the symbol."""
    dsg, dgk, ten = "Regulator_Test:TPS1234DSG", "Regulator_Test:TPS1234DGK", "Regulator_Test:TEN"
    after = {}, {"line": "U1,1,{},{},ACME,{},Test regulator with other words\n"}, {"refresh": []}, {}
    for n, (waits, kw) in enumerate(((dgk, {"approve": False}), (dgk, {}), (ten, {}), (dsg, {"pin_map": {"1": "2", "2": "1"}, "approve": False}))):
        for m, run in enumerate(((), ({"refresh": []},))):
            d, http = tmp_path / f"{n}{m}", library(Regulator_Test__TEN=TL.ksym("TEN", [*PINS, "9", "10"]))
            d.mkdir()
            first = build(d, http, EXACT)
            name, pins, waiting = first["name"], drawn(d, first), lambda: LG.Ledger(d / "out").proposal(name)
            assert pick(d, http, name, waits, **kw)["change"]["state"] == "held"
            for how in run:
                build(d, http, EXACT, **how)
            now = pick(d, http, name, SOIC, "footprint", approve=False)                                    # (which it has: nothing is done)
            assert waiting() and now["change"]["state"] == "held", (waits, kw, run)
            now = pick(d, http, name, dsg)
            for how in (None, *after):
                now = now if how is None else build(d, http, EXACT, **how)
                assert told(now) == told(first) and drawn(d, now) == pins, (waits, kw, run, how, told(now))
                assert not now.get("change") and not waiting(), (waits, kw, run, how, now.get("change"))
            now = pick(d, http, name, MSOP, "footprint")
            assert told(now) == ({"symbol": "kicad:" + dsg, "footprint": "kicad:" + MSOP}, "ready", []) and drawn(d, now) == pins, (waits, kw, run, told(now))
    for n, answer in enumerate(("yes", "no")):
        d, http = tmp_path / f"land{n}", library(Regulator_Test__OTHER8=TL.ksym("OTHER8", PINS).replace('(name "P', '(name "O'))
        d.mkdir()
        first = build(d, http, EXACT)
        name = first["name"]
        pick(d, http, name, "Regulator_Test:OTHER8", approve=False)
        now = pick(d, http, name, SOIC, "footprint")
        assert told(now) == told(first) and now["change"]["state"] == "held", (told(now), now.get("change"))
        was = answered(d, name, answer)
        for how in (None, *after):
            now = was if how is None else build(d, http, EXACT, **how)
            assert now["source"]["symbol"] == ("kicad:Regulator_Test:OTHER8" if answer == "yes" else "kicad:" + dsg), (answer, how, told(now))
            assert drawn(d, now)[0] == ("1", "O1" if answer == "yes" else "P1"), (answer, how, drawn(d, now))
            assert now["source"]["footprint"] == "kicad:" + SOIC and now["status"] == "ready" and not now.get("change"), (answer, how, told(now), now.get("change"))


@lite
def test_the_symbol_you_picked_before_stays_when_you_pick_the_footprint_while_another_waits(tmp_path):
    """The build record is the one of the symbol that waits then, so what the released part had was taken for nobody's pick: --refresh proposed
    KiCad's own symbol in its place."""
    http = library(Regulator_Test__TPS1234PW=TL.ksym("TPS1234PW", PINS, footprint=TSSOP))
    name = build(tmp_path, http, NEAR)["name"]
    pick(tmp_path, http, name, "Regulator_Test:TPS1234PW")
    was = answered(tmp_path, name, "anyway")
    assert pick(tmp_path, http, name, "Regulator_Test:OTHER8", approve=False)["change"]["state"] == "held" and was["status"] == "ready"
    now = pick(tmp_path, http, name, TSSOP, "footprint")
    for how in (None, {}, {"refresh": []}, {"line": "U1,1,{},{},ACME,{},Test regulator with other words\n", "refresh": []}):
        now = now if how is None else build(tmp_path, http, NEAR, **how)
        assert told(now) == ({"symbol": "kicad:Regulator_Test:TPS1234PW", "footprint": "kicad:" + TSSOP}, "ready", []), (how, told(now))
        assert not now.get("change"), (how, now["change"])


@lite
def test_your_pick_takes_nothing_from_what_your_assistant_picked_and_nobody_approved(tmp_path):
    """Your assistant's pick waits, and a person picks the other half: the released part's own symbol stays, with its own pins and as it is drawn."""
    dsg, pw = "Regulator_Test:TPS1234DSG", "Regulator_Test:TPS1234PW"
    kept = lambda: json.loads((d / "out" / "librarian_state.json").read_text(encoding="utf-8"))[name]["symbol"]
    d, http = tmp_path / "map", library()
    d.mkdir()
    first = build(d, http, EXACT)
    name, pins = first["name"], drawn(d, first)
    assert pick(d, http, name, dsg, pin_map={"1": "2", "2": "1"}, approve=False)["change"]["state"] == "held"
    now = pick(d, http, name, MSOP, "footprint")
    assert not kept().get("pin_map") and not kept().get("chosen"), kept()
    for how in (None, {}, {"refresh": []}):
        now = now if how is None else build(d, http, EXACT, **how)
        assert told(now) == ({"symbol": "kicad:" + dsg, "footprint": "kicad:" + MSOP}, "ready", []), (how, told(now))
        assert drawn(d, now) == pins and not now.get("change"), (how, drawn(d, now), now.get("change"))
    d, text = tmp_path / "drawing", TL.ksym("TPS1234PW", PINS, footprint=TSSOP)
    d.mkdir()
    http, newer = library(Regulator_Test__TPS1234PW=text), library(Regulator_Test__TPS1234PW=text.replace('(name "P', '(name "O'))
    build(d, http, EXACT)
    assert pick(d, http, name, pw)["change"]["asked"]
    now = pick(d, http, name, TSSOP, "footprint")
    assert told(now) == ({"symbol": "kicad:" + pw, "footprint": "kicad:" + TSSOP}, "ready", []) and drawn(d, now) == pins, told(now)
    assert HL.PICK_ASKS.match(pick(d, http, name, MSOP, "footprint", approve=False)["change"]["asked"][0])
    now = pick(d, newer, name, SOIC, "footprint")
    assert told(now) == ({"symbol": "kicad:" + pw, "footprint": "kicad:" + SOIC}, "ready", []) and drawn(d, now) == pins, (told(now), drawn(d, now))


@lite
def test_your_pick_of_one_half_is_no_yes_to_the_half_your_assistant_picked(tmp_path):
    """The package was taken out of the line, so the part built from it waits. Your assistant picked one half of that one, a person the other: it
    went out with both, and what the symbol says of its package was not asked either, as of a footprint that a person has picked."""
    pw, cell, words = "Regulator_Test:TPS1234PW", TSSOP.split(":")[1], "U1,1,{},{},ACME,{},Test regulator with other words\n"
    both, n = {"symbol": "kicad:" + pw, "footprint": "kicad:" + MSOP}, 0

    def changed(d, http):
        name = build(d, http, EXACT, cell)["name"]
        first = answered(d, name, "anyway")
        assert first["status"] == "ready" and "the BOM line changed" in " ".join(build(d, http, EXACT)["hold_reasons"])
        return name, first
    for assistants, yours in (((MSOP, "footprint"), (pw,)), ((pw,), (MSOP, "footprint"))):
        half = (*assistants, "symbol")[1]
        its = HL.assistant_pick(half, {"source": "kicad:" + assistants[0]})
        for run in (None, {}, {"refresh": []}, {"line": words}):
            for answer in ("yes", "pick"):
                d, http = tmp_path / str(n), library(Regulator_Test__TPS1234PW=TL.ksym("TPS1234PW", PINS, footprint=TSSOP))
                n, case = n + 1, (half, run, answer)
                d.mkdir()
                name, first = changed(d, http)
                pick(d, http, name, *assistants, approve=False)
                now = pick(d, http, name, *yours)
                for how in (None, run)[:1 if run is None else 2]:
                    now = now if how is None else build(d, http, EXACT, **how)
                    asked = LG.Ledger(d / "out").proposal(name)["asked"]["verify"]
                    assert now["status"] == "held" and now["source"] == first["source"], (case, how, told(now))
                    assert [q for q in asked if HL.ASSISTANT_PICK.match(q)] == [its] and its in str(now["hold_reasons"]), (case, how, asked)
                    assert len(asked) == (2 if half == "footprint" else 1), (case, asked)          # (the footprint beside your symbol is your assistant's)
                now = answered(d, name, "yes") if answer == "yes" else pick(d, http, name, *assistants)
                for how in (None, {}, {"refresh": []}):
                    now = now if how is None else build(d, http, EXACT, **{**(run or {}), **how})
                    assert told(now) == (both, "ready", []) and not now.get("change"), (case, how, told(now), now.get("change"))
        for run in (None, {"line": words}):                                              # your yes to the change says yes to it, with no pick of yours
            d, http = tmp_path / str(n), library(Regulator_Test__TPS1234PW=TL.ksym("TPS1234PW", PINS, footprint=TSSOP))
            n += 1
            d.mkdir()
            name, first = changed(d, http)
            now = pick(d, http, name, *assistants, approve=False)
            assert now["status"] == "held" and now["source"] == first["source"] and its in str(now["hold_reasons"]), (half, told(now))
            if run:
                build(d, http, EXACT, **run)
            now = answered(d, name, "yes")
            for how in (None, {}, {"refresh": []}):
                now = now if how is None else build(d, http, EXACT, **{**(run or {}), **how})
                assert now["source"][half] == "kicad:" + assistants[0] and now["status"] == "ready" and not now.get("change"), (half, run, how, told(now))
    d, http = tmp_path / "pins", library(Regulator_Test__TEN=TL.ksym("TEN", [*PINS, "9", "10"]))          # a yes answers a question, it mends no fault
    d.mkdir()
    name, first = changed(d, http)
    pick(d, http, name, "Regulator_Test:TEN", approve=False)
    try:
        answered(d, name, "yes")
        raise AssertionError("approved with two pins that have no pad")
    except CG.ChangeError as e:
        assert "symbol pins without a pad: 9-10" in str(e), e
    assert told(build(d, http, EXACT))[:2] == (first["source"], "held")


@lite
def test_your_assistants_pick_that_waited_when_the_line_changed_is_nobodys_yes(tmp_path):
    """It waited for a person while the line was the released one. Then the line changed, the part was built from it with that pick, and a person's pick
    of the other half let both out."""
    http, line = library(Regulator_Test__OPINS=TL.ksym("OPINS", PINS).replace('(name "P', '(name "O')), "U1,1,REG {},{},ACME,{},Test regulator\n"
    own = {"symbol": "Regulator_Test:TPS1234DSG", "footprint": SOIC}
    for half, assistants, yours in (("symbol", "Regulator_Test:OPINS", (SOIC, "footprint")), ("footprint", MSOP, (own["symbol"],))):
        its, both = HL.assistant_pick(half, {"source": "kicad:" + assistants}), {k: "kicad:" + x for k, x in {**own, half: assistants}.items()}
        for answer in ("yes", "pick", None):
            d = tmp_path / f"{half}{answer}"
            d.mkdir()
            first = build(d, http, EXACT)
            assert told(pick(d, http, first["name"], assistants, half, approve=False)) == told(first)
            now = build(d, http, EXACT, line=line)
            assert "the BOM line changed" in str(now["hold_reasons"]) and now["source"] == first["source"], told(now)
            if answer:
                now = pick(d, http, first["name"], *yours)
                assert now["status"] == "held" and now["source"] == first["source"] and its in str(now["hold_reasons"]), (half, told(now))
            now = pick(d, http, first["name"], assistants, half) if answer == "pick" else answered(d, first["name"], "yes")
            for how in (None, {}, {"refresh": []}):
                now = now if how is None else build(d, http, EXACT, line=line, **how)
                assert told(now) == (both, "ready", []) and not now.get("change"), (half, answer, how, told(now), now.get("change"))
            now = build(d, http, EXACT)                                                  # it is the released part's own now: nobody is asked again whose it was
            assert its not in str(pick(d, http, first["name"], *yours)["hold_reasons"]), (half, answer)


@lite
def test_the_parts_own_symbol_picked_back_onto_another_land_is_asked_about(tmp_path):
    """SOIC says the list, and so says the symbol that the number finds. A person let another symbol out on your assistant's MSOP; then the part's own
    symbol came back onto that MSOP with no question, since the list and that symbol agree."""
    http, own, soic = library(), "Regulator_Test:TPS1234DSG", SOIC.split(":")[1]
    name = build(tmp_path, http, NEAR, soic)["name"]
    pick(tmp_path, http, name, MSOP, "footprint", approve=False)
    pick(tmp_path, http, name, "Regulator_Test:OTHER8")
    was = answered(tmp_path, name, "anyway")
    assert told(was) == ({"symbol": "kicad:Regulator_Test:OTHER8", "footprint": "kicad:" + MSOP}, "ready", [])
    now = pick(tmp_path, http, name, own)
    assert told(now) == told(was) and f"({own}) is drawn for {soic} but the land built is MSOP-8" in now["change"]["refused"], (told(now), now.get("change"))
    now = pick(tmp_path, http, name, SOIC, "footprint")
    for how in (None, {}):
        now = now if how is None else build(tmp_path, http, NEAR, soic, **how)
        assert told(now) == ({"symbol": "kicad:" + own, "footprint": "kicad:" + SOIC}, "ready", []) and not now.get("change"), (how, told(now))
    d, msop = tmp_path / "listed", MSOP.split(":")[1]                                    # the list names the land built: one question, as without a pick
    d.mkdir()
    first = build(d, http, EXACT, msop)
    now = pick(d, http, first["name"], own)
    assert told(now) == told(first) and len(now["hold_reasons"]) == 1 and "the symbol's Footprint property is" in now["hold_reasons"][0], told(now)


@lite
def test_a_symbol_picked_for_one_of_two_parts_that_share_the_file(tmp_path):
    """Resistors have one symbol file, so what is picked for one of them waits for both. When the other one was built, the pick counted as its own:
    after a no the released drawing had the name of the refused symbol, and went out as that. And a yes is for both or for none: when a person
    picked the released symbol again, the change was off for that part only, and a yes for the other one wrote the file of the two."""
    r, ry, r3 = "Device:R", "Device:R_Y", "Device:R3"
    symbols = {"Device__R_Y": TL.ksym("R_Y", PINS[:2], "R").replace('(name "', '(name "Y'), "Device__R3": TL.ksym("R3", PINS[:3], "R")}
    for n, steps in enumerate(("bot a R3, words a, all, no a, all, run", "pick b R3, only a, only b, no a, all", "words a, pick b R3, only b, bot b R_Y, no a, bot a R_Y, all, run",
                               "bot a R_Y, pick a R, YES a, run, all", "bot a R_Y, pick a R, run, YES b, run", "bot a R_Y, pick b R, YES b, all", "bot a R_Y, pick b R, all, YES a, run")):
        d, http, words = tmp_path / str(n), library(**symbols), {"a": "Resistor", "b": "Resistor"}
        d.mkdir()
        run = lambda **kw: TL.run(d, http, HEAD + f"R1,1,10k,R_0603_1608Metric,YAGEO,,{words['a']}\nR2,1,4.7k,R_0603_1608Metric,YAGEO,,{words['b']}\n", sources=["kicad"], **kw)
        part = dict(zip("ab", sorted(run()[0], key=lambda name: "4.7" in name)))
        said_yes = False
        for step in steps.split(", "):
            what, which, name = (step.split() + ["", ""])[:3]
            said_yes |= what == "YES"
            if what in ("bot", "pick"):
                pick(d, http, part[which], "Device:" + name, **({"approve": False} if what == "bot" else {}))
            elif what in ("no", "YES"):
                answered(d, part[which], what.lower())
            else:
                words.update({which: "Resistor thick film"} if what == "words" else {})
                run(**({"refresh": []} if what == "all" else {"refresh": [part[which]]} if what == "only" else {}))
            items, ledger = {i["name"]: i for i in json.loads((d / "out" / "plan.json").read_text(encoding="utf-8"))}, LG.Ledger(d / "out")
            for name in part.values():
                it, head = items[name], ledger.head(name)
                assert FP.of_item(it, d / "out")["hashes"]["digest"] in ledger.digests(head) and it["status"] == "ready", (steps, step, name, told(it))
                assert drawn(d, it)[0] == ("1", "YP1" if said_yes else "P1"), (steps, step, name, drawn(d, it))
                assert it["source"]["symbol"] == head["source"]["symbol"] == "kicad:" + (ry if said_yes and name == part["a"] else r) or \
                    said_yes and name == part["b"], (steps, step, name, it["source"], head["source"])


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


def by_0_4_1(folder, http, mpn, cell, *picks):
    """A library in which these were picked by hand under 0.4.1: it asked nothing of the footprint beside a picked symbol -> the part."""
    now = build(folder, http, mpn, cell)
    with mock.patch.object(L.Run, "picked_sym_land", lambda *a: None), mock.patch.object(L, "replaced_guess", lambda *a: None):
        for p in picks:
            now = answered(folder, now["name"], p) if p == "anyway" else pick(folder, http, now["name"], *p)
    f = Path(folder) / "out" / "librarian_state.json"
    state = json.loads(f.read_text(encoding="utf-8"))
    st = state[now["name"]]
    st["symbol"].pop("own_land", None)
    st["built_with"]["ecadlib"] = "0.4.1"
    if st["footprint"]["source"] == f"kicad:{st['hint_fp']}":                 # (which it did not take away with the symbol)
        st["kicad_pair"] = st["hint_fp"]
    for k in ("hint_by", "released_picks"):
        st.pop(k, None)
    f.write_text(json.dumps(state), encoding="utf-8")
    assert now["status"] == "ready" and not now.get("change"), told(now)
    return now


@lite
def test_a_part_that_0_4_1_released_is_asked_about_on_the_next_run(tmp_path):
    """A finished part is not built again, so nothing asked about its footprint until somebody ran --refresh. One question, and one answer ends it."""
    dgk, other, words = "Regulator_Test:TPS1234DGK", "Regulator_Test:OTHER8", "U1,1,{},{},ACME,{},Test regulator with other words\n"
    near = "is the one of Regulator_Test:TPS1234DSG, a near match of TPS1234DSGQ"
    for n, ((mpn, cell, picks, says), answer) in enumerate(
            (c, a) for c in ((EXACT, "", ((dgk,),), "(Regulator_Test:TPS1234DGK) is drawn for MSOP-8"), (NEAR, "", ((dgk,),), "is drawn for MSOP-8"),
                             (NEAR, "", ((other,),), near), ("XYZ999", SOIC.split(":")[1], ((dgk,), "anyway"), "is drawn for MSOP-8"))
            for a in ((MSOP, SOIC, "anyway") if not c[1] else (SOIC, "anyway"))):                             # (MSOP: against the list's own word)
        d, http, again, case = tmp_path / str(n), library(), n % 2, (mpn, picks, answer)
        d.mkdir()
        was = by_0_4_1(d, http, mpn, cell, *picks)
        for _ in range(1 + again):
            now = build(d, http, mpn, cell)
            asked = [h for h in now["hold_reasons"] if HL.PICK_ASKS.match(h.removeprefix("verify: "))]
            assert now["source"] == was["source"] and now["status"] == "held" and len(asked) == 1 and says in asked[0], (case, told(now))
            assert not now.get("change") and drawn(d, now) == drawn(d, was), (case, now.get("change"))
        now = answered(d, now["name"], answer) if answer == "anyway" else pick(d, http, now["name"], answer, "footprint")
        pair = {**was["source"], "footprint": "kicad:" + (SOIC if answer == "anyway" else answer)}
        for how in (None, {}, {"line": words}, {}, {"refresh": []}):
            now = now if how is None else build(d, http, mpn, cell, **how)
            assert told(now) == (pair, "ready", []) and not now.get("change"), (case, how, told(now), now.get("change"))
    for n, (mpn, cell, picks) in enumerate(((EXACT, "", (("Regulator_Test:TPS1234DSG",),)), (EXACT, "", ((other,),)),                 # nothing to ask
                                            (EXACT, "", ((dgk,), (MSOP, "footprint"))), (NEAR, "", ((other,), (TSSOP, "footprint"))),
                                            ("XYZ999", MSOP.split(":")[1], ((dgk,), "anyway")))):
        d, http = tmp_path / f"quiet{n}", library()
        d.mkdir()
        was = by_0_4_1(d, http, mpn, cell, *picks)
        for how in ({}, {}, {"refresh": []}):
            assert told(build(d, http, mpn, cell, **how)) == told(was), (mpn, picks, how, told(was))
    d, http = tmp_path / "silent", library()                                                 # its library does not answer: asked for, and asked again later
    d.mkdir()
    was, real = by_0_4_1(d, http, EXACT, MSOP.split(":")[1], (MSOP, "footprint"), (dgk,)), K.load_symbol
    f = d / "out" / "librarian_state.json"
    state = json.loads(f.read_text(encoding="utf-8"))
    del state[was["name"]]["footprint"]["chosen"]
    f.write_text(json.dumps(state), encoding="utf-8")
    with mock.patch.object(K, "load_symbol", lambda ref, *a, **k: real(ref, *a, **k) if "DGK" not in ref else (_ for _ in ()).throw(OSError("no answer"))):
        now = build(d, http, EXACT, MSOP.split(":")[1])
    assert now["status"] == "held" and "drawn for a land that could not be looked up" in str(now["hold_reasons"]), told(now)
    assert "drawn for" not in str(build(d, http, EXACT, MSOP.split(":")[1])["hold_reasons"])


@lite
def test_a_pick_that_waits_since_0_4_1_is_no_question_about_the_released_part(tmp_path):
    """0.4.1 left the name of the symbol that waits (or was refused) in the plan, so the next run took its record for the released part's: a right part was
    held for one run, with a question about a symbol it does not have (review 2026-12-24)."""
    ten = library(Regulator_Test__TEN=TL.ksym("TEN", [*PINS, "9", "10"], footprint=MSOP),
                  Regulator_Test__KPINS=TL.ksym("KPINS", PINS, footprint=MSOP).replace('(name "P', '(name "K'))
    for n, (symbol, who, no) in enumerate((("TEN", {}, False), ("KPINS", {"approve": False}, False), ("TEN", {}, True))):
        d = tmp_path / str(n)
        d.mkdir()
        first = build(d, ten, EXACT)
        with mock.patch.object(L.Run, "picked_sym_land", lambda *a: None):
            pick(d, ten, first["name"], "Regulator_Test:" + symbol, **who)
        if no:
            answered(d, first["name"], "no")
        plan, records, lg = d / "out" / "plan.json", d / "out" / "librarian_state.json", LG.Ledger(d / "out")
        items, state = json.loads(plan.read_text(encoding="utf-8")), json.loads(records.read_text(encoding="utf-8"))
        items[0]["source"]["symbol"] = state[first["name"]]["symbol"]["source"]
        assert items[0]["source"]["symbol"].endswith(symbol) and state[first["name"]]["symbol"].pop("own_land") == MSOP
        for k in ("hint_by", "released_picks"):
            state[first["name"]].pop(k, None)
        plan.write_text(json.dumps(items), encoding="utf-8")
        records.write_text(json.dumps(state), encoding="utf-8")
        if not no:
            lg.save_proposal({k: v for k, v in lg.proposal(first["name"]).items() if k != "asked"})
        for how in ({}, {}, {"line": "U1,1,{},{},ACME,{},Test regulator with other words\n"}, {}, {"refresh": []}):
            now = build(d, ten, EXACT, **how)
            assert told(now) == told(first) and drawn(d, now) == drawn(d, first), (symbol, who, no, how, told(now))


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
            return run.picked_sym_land(st, {}, None)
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
