"""A released part rebuilt with nothing new (2026-12-01, the 74LVC1T45W6-7 e2e run): a rebuild that could not read the
datasheet again proposed "symbol removed"; the librarian's own same-fingerprint rebuild was later blamed as "edited
outside ecadlib" (twice); and a stale held change outlived a rebuild that came out as the released revision.
    python3 -m tests.test_rebuild_keeps_release_1201"""
import json

from ecadlib import altium_lib as AL, change_gate as CG, fingerprint as FP, ledger as LG
from tests.fixtures_lite import lite
from tests.test_change_control import ANN, demo, item, items_of

P = "AO3401A"
PINS = [{"num": "1", "name": "G", "type": "input", "side": "left"},
        {"num": "2", "name": "S", "type": "passive", "side": "right"},
        {"num": "3", "name": "D", "type": "passive", "side": "right"}]


DESC = "P-channel MOSFET"


def _sym(lib, desc):
    """The librarian's own write of P's .SchLib (and its recipe, which write_schlib writes and announces). desc is the
    gate pin's description: written in the file and the recipe, and not fingerprinted (the symbol's own description is,
    since fingerprint schema 8), so "desc A" and "desc B" are the same revision in other bytes."""
    it = item(items_of(lib / "plan.json"), P)
    pins = [dict(p, description=desc) if p["num"] == "1" else p for p in PINS]
    AL.write_schlib(lib / it["symbol"]["file"], [AL.ic_symbol(it["symbol"]["ref"], pins, DESC, "Q?", it["footprint"]["ref"])])


def _run(lib, write=None, writer="librarian", chosen_by=None):
    """One writer pass on the library: begin, the writer's own writes (write(lib, items)), settle -> (rows, items)."""
    items = items_of(lib / "plan.json")
    g = CG.Guard(lib, writer, chosen_by=chosen_by)
    g.begin(items)
    if write:
        write(lib, items)
    rows = g.settle(items)
    g.close()
    (lib / "plan.json").write_text(json.dumps(items, indent=2), encoding="utf-8")
    return rows, items


def _events(lib, part=P):
    return [e["event"] for e in LG.Ledger(lib).history(part)]


def _released(tmp):
    """P released with an ic_symbol (gate pin description A): a person's choice in resolve is its approval."""
    plan, lib = demo()
    rows, _ = _run(lib, lambda l, its: _sym(l, "desc A"), chosen_by=ANN)
    assert LG.Ledger(lib).head(P)["revision"] == 2, rows
    return lib


@lite
def test_a_rebuild_that_lost_a_half_keeps_the_release_without_a_proposal(tmp_path, monkeypatch):
    """A rebuild whose datasheet read was not done this run (no key, priced only, upgrade changed the read's cache
    key) builds no symbol: the released revision stays, and no "symbol removed" change waits for a person."""
    lib = _released(tmp_path)

    def lose_symbol(l, items):
        it = item(items, P)
        it["symbol"] = {"ref": it["symbol"]["ref"], "file": None}
        it["source"] = dict(it.get("source") or {}, symbol="")
        it.setdefault("librarian", {})["tried"] = ["needs datasheet reader (no API key): ds.pdf (link)"]
    rows, items = _run(lib, lose_symbol)
    assert LG.Ledger(lib).proposal(P) is None, (rows, LG.Ledger(lib).proposal(P))
    assert "hold" not in _events(lib), _events(lib)
    assert (item(items, P).get("change") or {}).get("state") != "held", item(items, P).get("change")
    assert item(items, P)["symbol"]["file"], item(items, P)["symbol"]          # the released half is back


@lite
def test_the_librarians_own_same_fingerprint_rebuild_is_no_outside_edit(tmp_path, monkeypatch):
    """The librarian rebuilds P with another pin description (not fingerprinted: the same digest, other bytes). A later run
    that does not rebuild P must not call the librarian's recipe "edited outside ecadlib" and put back half a pair."""
    lib = _released(tmp_path)
    head = LG.Ledger(lib).head(P)
    it = item(items_of(lib / "plan.json"), P)
    S = lib / it["symbol"]["file"]
    _run(lib, lambda l, its: _sym(l, "desc B"))                               # same digest, other bytes
    assert FP.of_item(it, lib)["hashes"]["digest"] == head["digest"]
    _run(lib)                                                                # a later run that skips P
    _run(lib)
    assert "overwritten" not in _events(lib), _events(lib)
    assert _events(lib).count("rebuilt") == 1, _events(lib)                  # recorded once, not every run
    side = S.with_name(S.name + ".ecadbuild")                                # the file and its recipe stay one pair
    assert not CG._built_by_recipe(S)
    assert ("desc B" in side.read_text()) == (LG.sha_bytes(S.read_bytes()) != head["files"]["symbol"]["sha256"]), \
        "the .SchLib and its recipe are from different builds"


@lite
def test_a_held_librarian_change_goes_when_its_rebuild_is_the_release_again(tmp_path, monkeypatch):
    """A librarian change held earlier (here: the pin S renamed) is stale once the librarian's own rebuild comes out as
    the released revision again: it is superseded, not shown as "r2 kept: a change waits for approval"."""
    lib = _released(tmp_path)
    renamed = [dict(p, name="SRC") if p["num"] == "2" else dict(p, description="desc A") if p["num"] == "1" else p
               for p in PINS]

    def rename(l, items):
        it = item(items, P)
        AL.write_schlib(l / it["symbol"]["file"], [AL.ic_symbol(it["symbol"]["ref"], renamed, DESC, "Q?",
                                                                it["footprint"]["ref"])])
    _run(lib, rename)
    assert LG.Ledger(lib).proposal(P), _events(lib)
    rows, items = _run(lib, lambda l, its: _sym(l, "desc A"))                # the librarian builds r2 again
    assert LG.Ledger(lib).proposal(P) is None, (rows, item(items, P).get("change"))
    assert (item(items, P).get("change") or {}).get("state") != "held", item(items, P).get("change")
    rows, items = _run(lib)                                                  # a run that skips P keeps nothing stale
    assert (item(items, P).get("change") or {}).get("state") != "held"


@lite
def test_a_held_hand_edit_survives_a_rebuild_that_is_the_release(tmp_path, monkeypatch):
    """Not over-cleared: a change someone else proposed (a hand edit held by a publisher's settle) stays for a person
    even when the librarian rebuilds the released revision."""
    lib = _released(tmp_path)
    it = item(items_of(lib / "plan.json"), P)
    renamed = [dict(p, name="SRC") if p["num"] == "2" else dict(p, description="desc A") if p["num"] == "1" else p
               for p in PINS]
    AL.write_schlib(lib / it["symbol"]["file"], [AL.ic_symbol(it["symbol"]["ref"], renamed, DESC, "Q?",
                                                              it["footprint"]["ref"])])
    _run(lib, writer="hand-edit")
    assert LG.Ledger(lib).proposal(P), _events(lib)
    _run(lib, lambda l, its: _sym(l, "desc A"))
    assert LG.Ledger(lib).proposal(P), _events(lib)

@lite
def test_an_emptied_recipe_beside_a_resaved_file_still_goes_back(tmp_path, monkeypatch):
    """Outside ecadlib: P's .SchLib re-saved (other bytes, the released content) and its recipe stripped of the symbol's
    lines. Altium's own rebuild would ship an empty library, so a writer's run puts the released recipe back and keeps
    the edit (review of this change, 2026-12-01: an emptied recipe "builds" any file and was let through). Only an
    ecadlib rebuild's own pair, recorded by a `rebuilt` line, is left as it is."""
    lib = _released(tmp_path)
    head = LG.Ledger(lib).head(P)
    S = lib / item(items_of(lib / "plan.json"), P)["symbol"]["file"]
    _sym(lib, "desc B")                                                       # no run: an outside save
    side = S.with_name(S.name + ".ecadbuild")
    side.write_text("".join(l for l in side.read_text().splitlines(True)
                            if not l.startswith(("SYMBOL", "PIN", "PARAM"))))
    for writer in ("librarian", "approve"):
        _run(lib, writer=writer)
        assert "overwritten" in _events(lib), (writer, _events(lib))
        assert head["files"]["symbol"]["ecadbuild"] in LG.eol_shas(side.read_bytes())     # the released recipe
        assert "rebuilt" not in _events(lib), _events(lib)


@lite
def test_a_recipe_edited_after_ecadlibs_own_rebuild_still_goes_back(tmp_path, monkeypatch):
    """The `rebuilt` line vouches for the pair as ecadlib wrote it, and for nothing edited after."""
    lib = _released(tmp_path)
    head = LG.Ledger(lib).head(P)
    S = lib / item(items_of(lib / "plan.json"), P)["symbol"]["file"]
    _run(lib, lambda l, its: _sym(l, "desc B"))                               # ecadlib's own same-fingerprint rebuild
    side = S.with_name(S.name + ".ecadbuild")
    side.write_text(side.read_text().replace("desc B", "desc C"))              # then an edit outside ecadlib
    _run(lib, writer="approve")
    assert "overwritten" in _events(lib), _events(lib)
    assert head["files"]["symbol"]["ecadbuild"] in LG.eol_shas(side.read_bytes())


@lite
def test_a_rebuild_whose_new_read_was_held_still_shows_the_change(tmp_path, monkeypatch):
    """Review 2026-12-01: only a run that did not read the datasheet keeps the release quietly. A read that came back
    and was held (here: the cross-check disagrees, nothing written), or a run that says nothing of the datasheet,
    still proposes "symbol removed" for a person, as before this change."""
    for tried, cc in ((["datasheet reader: held, the cross-check disagrees (see datasheet/*.review.md)"],
                       {"status": "disagreed", "summary": "pin names read 1 G, second read 1 S"}),
                      (["needs datasheet reader (no API key): ds.pdf (link)"], {"status": "disagreed"}),
                      (["datasheet reader (link): footprint; 2 review items", "datasheet: queued for the batch (x)"], None),
                      ([], None)):
        lib = _released(tmp_path)

        def held(l, items):
            it = item(items, P)
            it["symbol"] = {"ref": it["symbol"]["ref"], "file": None}
            it["source"] = dict(it.get("source") or {}, symbol="")
            it.setdefault("librarian", {})["tried"] = list(tried)
            if cc:
                it["cross_check"] = cc
        rows, items = _run(lib, held)
        prop = LG.Ledger(lib).proposal(P)
        assert prop and "symbol removed" in str(prop.get("changes")), (tried, rows, prop)
        assert "hold" in _events(lib), (tried, _events(lib))
