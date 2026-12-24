"""A repaired symbol reaches Altium 365. Every version up to 0.4.1 wrote some supply pins hidden and on no net (test_stacked_pins_1224).
Built again and approved, such a part differs from the published one only in which pins are hidden. The push compared pin numbers,
names, types and pads, said `up_to_date`, sent nothing and wrote down that the repaired revision was published, so the workspace kept
the faulty symbol for good (found 2026-12-24 by following the upgrade steps with a library of 0.4.1).
The workspace is the pretend one of test_change_control. Plain functions: python3 -m tests.run_all test_a365_hidden_pins_1224"""
import re
from unittest import mock

from ecadlib import altium_lib as AL, change_cli as CC, change_gate as CG, fallbacks as FB, kicad_import as K
from ecadlib import ledger as LG, release_check as RC, rules as RU
from tests.fixtures_lite import clean_all, fresh_home
from tests.test_change_control import ANN, FakeA365, demo, gate, item, items_of
from tests.test_fix1026_a365 import _push_lib

WS, PART = "https://test.365.altium.com", "AMS1117-3.3"
PINS = (("1", "GND", "power"), ("2", "VO", "output"), ("3", "VI", "power"))


class Library:
    """The demo library and a pretend workspace to push it to."""
    def __init__(self):
        self.plan, self.lib = demo()
        self.nx, self.rules = FakeA365(), RU.load(None, start=self.lib)

    def write(self, part=PART, pins=PINS, hide=(), net=None, unit_2=None, approve=True, **symbol):
        """A new version of the part's symbol: `hide` lists the hidden pins, `net` the net they are on, `unit_2` the pins of a second
        unit (None: there is no second one)."""
        items, g = items_of(self.plan), gate(self.lib)
        it = item(items, part)
        drawn = [dict({"num": n, "name": name, "type": t, "side": "left"}, **({"hidden": True, "net": net} if n in hide else {}))
                 for n, name, t in pins]
        sym = AL.ic_symbol(it["symbol"]["ref"], drawn, layout=False, **symbol)
        if unit_2 is not None:
            sym.update(parts=2, prim_parts=[2 if p[0] == "pin" and p[1]["num"] in unit_2 else 1 for p in sym["prims"]])
        AL.write_schlib(self.lib / it["symbol"]["file"], [sym])
        return self.settle(items, g, part, approve)

    def cut_corner(self, mm):
        """A new version of the land: pad 3 gets a shape of its own, its box with one corner cut off by `mm`."""
        items, g = items_of(self.plan), gate(self.lib)
        foot = item(items, PART)["footprint"]
        mod = self.lib / foot["kicad_mod"]
        text = mod.read_text(encoding="utf-8")
        pads = [i for i in range(len(text)) if text.startswith("(pad ", i)]
        i = next(i for i in pads if text.startswith('(pad "3"', i))
        j = next(j for j in range(i + 1, len(text) + 1) if text[i:j].count("(") == text[i:j].count(")"))
        at = re.search(r"\(at [^)]*\)", text[i:j]).group(0)
        text = text[:i] + (f'(pad "3" smd custom {at} (size 1 1) (layers "F.Cu" "F.Mask" "F.Paste") (options (clearance outline) '
                           f'(anchor rect)) (primitives (gr_poly (pts (xy -1 -0.75) (xy 1 -0.75) (xy 1 {0.75 - mm}) (xy {1 - mm} 0.75) '
                           '(xy -1 0.75)) (width 0) (fill yes))))') + text[j:]
        fp, tree = K.convert_footprint(text, foot["ref"])
        K.add_body(fp, tree, None, None)
        AL.write_pcblib(self.lib / foot["file"], [fp])
        mod.write_text(text, encoding="utf-8")
        return self.settle(items, g, PART, True)

    def settle(self, items, g, part, approve):
        """-> did the change wait for a person? One who says yes is there with `approve`."""
        g.settle(items)
        CG.write_plan(self.plan, items)
        waits = (item(items_of(self.plan), part).get("change") or {}).get("state") == "held"
        if waits and approve:
            CC.approve(self.plan, [part], who=ANN)
        return waits

    def push(self, **kw):
        """-> ({part: what the push did}, what it sent)."""
        self.nx.calls.clear()
        done = _push_lib(self.plan, self.lib, self.nx, WS, self.rules, **kw)
        return done, [c for c in self.nx.calls if c[0] in ("release", "update_params", "upload")]

    def hidden_in_workspace(self, part=PART):
        (self.lib / "seen.SchLib").write_bytes(self.nx.component_models(self.nx.comps[part]["id"])["symbols"][0])
        recs = AL.read_schlib(self.lib / "seen.SchLib")[1][0]["records"]
        return [r["num"] for r in recs if r["RECORD"] == "2" and r["conglomerate"] & 0x04]

    def published(self, part=PART):
        return LG.Ledger(self.lib).published(part, f"altium365:{WS}")["revision"]


@fresh_home
def test_the_repaired_symbol_of_an_older_version_goes_up_once():
    lib = Library()
    with mock.patch.object(RC, "hidden_on_no_net", lambda *a: ""):         # 0.4.1 did not ask, and released it
        assert lib.write(hide=("1",)) and lib.push()[0][PART]["action"] == "release"
    assert lib.hidden_in_workspace() == ["1"] and lib.published() == 2
    done, sent = lib.push()
    assert done[PART]["action"] == "skip" and "joined to no net" in done[PART]["detail"] and not sent, (done[PART], sent)

    assert lib.write(), "a pin that is shown now waits for a person"
    dry, sent = lib.push(dry=True)
    assert dry[PART]["action"] == "new_revision" and dry[PART]["detail"]["changed"] == ["symbol"] and not sent, dry[PART]
    done, sent = lib.push()
    assert done[PART]["action"] == "new_revision", done[PART]
    assert [c for c in sent if c[0] == "release"] == [("release", PART, True, False)], "its symbol, no other part, no footprint"
    assert lib.hidden_in_workspace() == [] and lib.published() == 3 and len(lib.nx.comps[PART]["revisions"]) == 2

    done, sent = lib.push()
    assert not sent and {r["action"] for n, r in done.items() if n != "CH340C"} == {"up_to_date"}, (done, sent)


@fresh_home
def test_a_change_nobody_approved_is_not_sent():
    lib = Library()
    lib.write(hide=("1",), net="GND")
    lib.push()
    assert lib.write(approve=False)
    for refuse in (False, True):
        if refuse:
            CC.reject(lib.plan, [PART], who=ANN, comment="not now")
        done, sent = lib.push()
        assert done[PART]["action"] == "up_to_date" and not sent, (refuse, done[PART], sent)
        assert lib.hidden_in_workspace() == ["1"] and lib.published() == 2


@fresh_home
def test_every_change_of_the_pins_that_waits_for_a_person_goes_up():
    """Hidden, on another net, shown again, in a second unit, in the other unit: none of it changes a pin's number, name or type."""
    lib = Library()
    lib.write()
    lib.push()
    for n, how in enumerate(({"hide": ("1",), "net": "GND"}, {"hide": ("1",), "net": "AGND"}, {}, {"unit_2": ("3",)}, {"unit_2": ("1", "3")}), 3):
        assert lib.write(**how), how
        done, sent = lib.push()
        assert done[PART]["action"] == "new_revision" and lib.published() == n, (how, done[PART])
        assert lib.hidden_in_workspace() == list(how.get("hide", ())) and not lib.push()[1], how


@fresh_home
def test_a_pad_with_another_shape_in_the_same_box_goes_up():
    lib = Library()
    lib.cut_corner(0.25)
    lib.push()
    assert lib.cut_corner(0.75), "waits for a person"
    head = LG.Ledger(lib.lib).head(PART)["revision"]
    done, sent = lib.push()
    assert done[PART]["action"] == "new_revision" and done[PART]["detail"]["changed"] == ["footprint"], done[PART]
    assert lib.published() == head and not lib.push()[1]


@fresh_home
def test_a_change_that_waits_for_nobody_makes_no_new_revision():
    """A text in the symbol file is no reason to update every board that uses the part."""
    lib = Library()
    lib.write()
    lib.push()
    assert not lib.write(description="low dropout regulator"), "released without a person"
    assert LG.Ledger(lib.lib).head(PART)["revision"] == 3
    done, sent = lib.push()
    assert done[PART]["action"] == "up_to_date" and not sent, (done[PART], sent)


@fresh_home
def test_a_library_that_lost_its_old_records_is_pushed_as_before():
    """Without the stored files of the published revision (.ecadlib/ deleted, a sync tool cut them) only the hashes can be compared.
    That is said, and is no error: it would come back on every push. Where the hashes differ it stays one."""
    another = (("1", "GND", "power"), ("2", "VI", "power"), ("3", "VO", "output"))
    for lose in (lambda f: f.unlink(), lambda f: f.write_bytes(f.read_bytes()[:9])):
        for change, want in (({"description": "low dropout regulator"}, "up_to_date"), ({"pins": another}, "error")):
            lib = Library()
            lib.write()
            lib.push()
            blobs = [f for f in (lib.lib / ".ecadlib" / "blobs").rglob("*") if f.is_file()]
            lib.write(**change)
            for f in blobs:
                lose(f)
            FB.take()
            done, sent = lib.push()
            assert done[PART]["action"] == want and not sent, (done[PART], sent)
            said = [n for n in FB.take() if PART in n and "r2" in n and "hidden" in n]
            assert (lib.published(), len(said)) == ((3, 1) if want == "up_to_date" else (2, 0)), said


@fresh_home
def test_a_symbol_that_two_parts_share_goes_up_once_for_both():
    lib = Library()
    two, pins = ("RES-0603-10k", "RES-0603-4.7k"), (("1", "1", "passive"), ("2", "2", "passive"))
    lib.write(two[0], pins)
    lib.push()
    assert lib.write(two[0], pins, hide=("2",), net="X")
    done, sent = lib.push()
    assert [done[p]["action"] for p in two] == ["new_revision"] * 2, [done[p] for p in two]
    assert len([c for c in sent if c[0] == "upload"]) == 1 and [lib.hidden_in_workspace(p) for p in two] == [["2"]] * 2, sent
    assert not lib.push()[1]


clean_all(globals())
