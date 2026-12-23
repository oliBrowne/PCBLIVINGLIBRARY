"""A pad edit a person saved with `ecadlib fp-edit` belongs to the datasheet read it was made on (stress test 2026-12-22,
R6 and R7). It was kept by the part's name alone, so a rename that uncrossed the pads of one read crossed those of the
next, right one, and the cross-check, which had seen the unedited read, released the part. And a held part that had its
files was skipped by the next run, so the edit was never built. The reads are given by the test, no network."""
import copy, json

from ecadlib import crosscheck as CC, drawing_read as DR, fp_edit as FE, librarian as L
from ecadlib.eval.bait import look
from tests.fixtures_lite import lite

PIN = '(pin passive line (at {x} 0 {a}) (length 2.54) (name "{n}" (effects (font (size 1.27 1.27)))) (number "{i}" (effects (font (size 1.27 1.27)))))'
SYM = ('(kicad_symbol_lib (version 20231120) (generator "x") (symbol "XABC5120" (in_bom yes) (on_board yes) '
       + "".join(f'(property "{k}" "{v}" (at 0 {y} 0) (effects (font (size 1.27 1.27))))'
                 for k, v, y in (("Reference", "U", 5), ("Value", "XABC5120", -5), ("Footprint", "", 0)))
       + '(symbol "XABC5120_1_1" ' + PIN.format(x=-5.08, a=0, n="IN", i=1) + PIN.format(x=5.08, a=180, n="OUT", i=2) + ")))")


def _spec(big, small, **more):
    """A two-pad part whose IN pad is the larger one, on the left; big / small: the numbers the read gives them."""
    return {"name": "XPART-2", "package_type": "custom", "pin_count": 2, "pitch": 4.0, "body_length": 5.0, "body_width": 3.0,
            "height_max": 1.2, "unresolved": [], "pad_table": {"unit": "mm", "y_axis": "up", "view": "top", "origin": "center", "pads": [
                {"number": big, "x": -2.0, "y": 0, "w": 2.0, "h": 2.4, **more}, {"number": small, "x": 2.0, "y": 0, "w": 0.9, "h": 1.2}],
                "body": {"x1": -2.5, "y1": -1.5, "x2": 2.5, "y2": 1.5}}}


def _read(spec, names=("IN", "OUT")):
    return {"spec": copy.deepcopy(spec), "symbol": {"name": "XABC5120", "footprint": "XPART-2", "pins": [
        {"num": p["number"], "name": n, "type": "passive"} for p, n in zip(spec["pad_table"]["pads"], names)]}}


RIGHT, CROSSED = _spec("1", "2"), _spec("2", "1")
OFF = copy.deepcopy(CROSSED)
OFF["pad_table"]["pads"][0]["w"] = 3.0                 # the second read of the first PDF gives another pad: the part is held
FIRST, SECOND = "https://x.example/first.pdf", "https://x.example/right.pdf"
AS_IT_IS, CROSS = {"1": 2.0, "2": 0.9}, {"2": 2.0, "1": 0.9}      # pad widths: IN is the large one, and the symbol's pin 1


class _Reader:
    estimate_only, model, offline, key, assistant, effort = False, "m", False, "k", None, "x"

    def __init__(self, out):
        self.out, self.cfg = out, {}

    def _page_texts(self, data, digest):
        return [""]

    def drawings(self, job, package=None):
        """A separate look at the maker's land (drawing_read): both pads, and nothing of their numbers."""
        sizes = look("lands", 2, pad_size=[(2.0, 2.4), (0.9, 1.2)], centres=(4.0, None))
        return dict(DR.parse({"content": [{"type": "text", "text": json.dumps(sizes)}]}, [1]), status="read", why="", pages=[1])


class Lib:
    """One BOM line whose symbol is in the person's own library and whose land comes from a datasheet read."""

    def __init__(self, d, monkeypatch):
        self.d, self.mp, self.plan, self.said = d, monkeypatch, d / "out" / "plan.json", []
        (d / "klib").mkdir()
        (d / "klib" / "My.kicad_sym").write_text(SYM, encoding="utf-8")

    def run(self, spec, second, link):
        """One librarian run, the read and the second read given -> (status, {pad: width}, hold reasons)."""
        def second_read(reader, job, first, first_pins, model):
            rec = {"source": "second read", "against": "second read (m)", "model": "m"}
            rec.update(CC.against_read(first, CC.critical(second), first_pins, first_pins), pages=None, via="api")
            return rec

        def src(run, st, item, ln, r, kind, m, fp_name, sym_name):
            run.reader = _Reader(self.d / "out")
            res = dict(_read(spec), sidecar={"pdf": {"url": link, "where": "BOM"}}, needs_review=[])
            res["symbol"].update(name=sym_name, footprint=fp_name)
            job = {"url": link, "where": "BOM", "part": m, "name": item["name"], "data": b"%PDF-1.4", "package": fp_name,
                   "src_hash": link, "fp_needed": True, "search_package": "", "search_description": "LOAD SWITCH"}
            res["cross_check"] = CC.run(run.reader, job, res, "m")
            run.put_datasheet(st, res, job, fp_name, sym_name)
        self.mp.setattr(L.Run, "src_datasheet", src)
        self.mp.setattr(CC, "second_read", second_read)
        (self.d / "bom.csv").write_text("Designator,Qty,Value,Footprint,MPN,Manufacturer,Description,Datasheet\n"
                                        f"U1,1,XABC5120,,XABC5120,Acme,part,{link}\n", encoding="utf-8")
        self.said.clear()
        it, = L.run(self.d / "bom.csv", libs=[self.d / "klib"], out=self.d / "out", sources=["datasheet"], offline=True,
                    cache=self.d / "cache", rules={}, log=lambda m="", *a, **k: self.said.append(str(m)))
        from ecadlib import sexpr as SX
        f = it["footprint"].get("kicad_mod")
        pads = SX.pads(SX.parse((self.d / "out" / f).read_text(encoding="utf-8"))) if f else []
        return it["status"], {q["number"]: q["w"] for q in pads}, it["hold_reasons"]

    def edit(self, cmd, spec, **k):
        FE.edit(self.plan, "XABC5120", cmd, got=_read(spec), by="pat", **k)

    def built_again(self):
        return not any(m.strip().startswith("skip ") for m in self.said)


@lite
def test_an_edit_made_on_one_read_is_not_used_on_another(tmp_path, monkeypatch):
    lib = Lib(tmp_path, monkeypatch)
    assert lib.run(CROSSED, OFF, FIRST)[:2] == ("held", CROSS)
    lib.edit("rename", CROSSED, pairs=["1=2", "2=1"])              # right for that read
    status, pads, holds = lib.run(RIGHT, RIGHT, SECOND)            # the BOM's link put right: the read is right as it is
    assert (status, pads) == ("held", AS_IT_IS), (status, pads)
    assert any("pad 1 was at 2, 0 mm and is at -2, 0 mm now" in h and "rename 1=2 2=1; pat" in h for h in holds), holds
    lib.edit("undo", RIGHT)                                        # looked at, and dropped: released as read
    assert lib.run(RIGHT, RIGHT, SECOND)[:2] == ("ready", AS_IT_IS)


@lite
def test_an_edit_of_a_held_part_is_built_by_the_next_run_and_only_once(tmp_path, monkeypatch):
    lib = Lib(tmp_path, monkeypatch)
    lib.run(CROSSED, OFF, FIRST)
    lib.edit("rename", CROSSED, pairs=["1=2", "2=1"])
    assert lib.run(CROSSED, OFF, FIRST)[1] == AS_IT_IS and any("edited by hand: built again" in m for m in lib.said), lib.said
    assert lib.run(CROSSED, OFF, FIRST)[1] == AS_IT_IS and not lib.built_again(), lib.said
    lib.edit("undo", CROSSED)
    assert lib.run(CROSSED, OFF, FIRST)[1] == CROSS                # dropped: as read again
    assert lib.run(CROSSED, OFF, FIRST)[1] == CROSS and not lib.built_again(), lib.said


def test_the_same_read_given_again_keeps_the_edit():
    """The numbers of one drawing read again: rounded another way, printed in another unit, its pins spelled another way."""
    saved = {"rename": {"1": "2", "2": "1"}, "read": FE.made_on(_read(CROSSED))}
    rounded, inches = copy.deepcopy(CROSSED), copy.deepcopy(CROSSED)
    rounded["pad_table"]["pads"][0].update(x=-2.004, w=2.01)
    inches["pad_table"]["unit"] = "in"
    for p in inches["pad_table"]["pads"]:
        p.update({k: round(p[k] / 25.4, 4) for k in ("x", "y", "w", "h")})
    below = copy.deepcopy(CROSSED)                                 # drawn from below: the same land
    below["pad_table"]["view"] = "bottom"
    for p in below["pad_table"]["pads"]:
        p["x"] = -p["x"]
    for spec, names in ((CROSSED, ("IN", "OUT")), (rounded, ("IN", "OUT")), (inches, ("IN", "OUT")), (below, ("IN", "OUT")),
                        (CROSSED, ("in", "out "))):
        assert FE.other_read(saved, _read(spec, names)) == "", (spec, names)
    json.loads(json.dumps(saved))                                  # (kept in footprint_edits.json)


def test_what_makes_it_another_read():
    more = copy.deepcopy(CROSSED)
    more["pad_table"]["pads"].append({"number": "3", "x": 0, "y": 2, "w": 1, "h": 1})
    wider = copy.deepcopy(CROSSED)
    wider["pad_table"]["pads"][1]["w"] = 2.0
    rename, net, hole = {"rename": {"1": "2", "2": "1"}}, {"same_net": [["1", "2"]]}, {"hole": 0.8}
    for edit, spec, names, why in ((rename, RIGHT, ("IN", "OUT"), "pad 1 was at 2, 0 mm and is at -2, 0 mm now"),
                                   (rename, more, ("IN", "OUT"), "its pads were 1, 2 and are 1, 2, 3 now"),
                                   (rename, wider, ("IN", "OUT"), "pad 1 was 0.9 x 1.2 mm and is 2 x 1.2 mm now"),
                                   (rename, CROSSED, ("OUT", "IN"), "pin 1 was OUT and is IN now"),
                                   (net, CROSSED, ("OUT", "IN"), "pin 1 was OUT and is IN now"),
                                   (hole, _spec("2", "1", type="tht", drill=1.3), ("IN", "OUT"), "pad 2 is no longer the same kind of pad")):
        got = FE.other_read(dict(edit, read=FE.made_on(_read(CROSSED)), by="pat"), _read(spec, names))
        assert why in got and "pat" in got, (edit, why, got)
    holes = [_spec("1", "2", type="tht", drill=d) for d in (None, 1.3)]     # no hole printed, 0.8 mm confirmed; now 1.3 is
    saved = {"hole": 0.8, "read": FE.made_on(_read(holes[0]))}
    assert "pad 1 had no hole printed and has a 1.3 mm hole now" in FE.other_read(saved, _read(holes[1]))
    assert "older ecadlib" in FE.other_read(rename, _read(CROSSED))         # saved before the read was kept: not known


@lite
def test_a_new_edit_starts_from_the_read_as_it_is_now(tmp_path):
    plan = tmp_path / "plan.json"
    FE.edit(plan, "X", "rename", pairs=["1=2", "2=1"], got=_read(CROSSED), by="ann")
    FE.edit(plan, "X", "same-net", groups=["1,2"], got=_read(CROSSED), by="ann")
    assert {"rename", "same_net"} <= set(FE.load(tmp_path)["X"])            # two edits of one read add up
    FE.edit(plan, "X", "same-net", groups=["1,2"], got=_read(RIGHT), by="bob")
    now = FE.load(tmp_path)["X"]
    assert "rename" not in now and now["by"] == "bob" and FE.other_read(now, _read(RIGHT)) == "", now
