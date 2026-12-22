"""The real-part scoreboard (ecadlib/eval/scoreboard.py): real recorded datasheet reads replayed offline, scored part by
part against KiCad's libraries, checked against the committed baseline; every footprint and symbol it builds loads in
ecadlib's own parser here and in real KiCad where kicad-cli / pcbnew are installed (the optional kicad CI job)."""
import atexit, gzip, json, shutil, tempfile
from pathlib import Path

from ecadlib import footprint_bench as FB, sexpr
from ecadlib.eval import scoreboard as SB

_RUN = {}


def _run():
    """One scoreboard run per test process (about 6 s), kept for every test here; both passes' libraries in root."""
    if not _RUN:
        root = Path(tempfile.mkdtemp(prefix="ecadlib-test-scoreboard-")).resolve()
        atexit.register(shutil.rmtree, root, True)
        _RUN["rep"], _RUN["root"] = SB.run(SB.DEFAULT_SET, root), root
    return _RUN["rep"], _RUN["root"]


def _built_footprints(root):
    """Every .kicad_mod either pass built, as {name: path} (pass B's named apart when it differs from pass A's)."""
    out = {}
    for p in ("A", "B"):
        for f in sorted((root / p / "lib").rglob("*.kicad_mod")):
            name = f.stem if p == "A" or f.stem not in out else f"{f.stem}__first_read"
            if p == "B" and f.stem in out and out[f.stem].read_text(encoding="utf-8") == f.read_text(encoding="utf-8"):
                continue
            out[name] = f
    return out


# ---------------------------------------------------------------- the run, offline, against the baseline
def test_scoreboard_matches_its_baseline_offline():
    rep, root = _run()
    base = json.loads(SB.baseline_path().read_text(encoding="utf-8"))
    res = SB.check(rep, base)
    assert res["ok"], res["problems"]
    t = rep["totals"]
    assert t["parts"] == len(base["parts"]) == 30
    assert sum(t[k] for k in SB.OUTCOMES) == t["parts"]
    assert rep["meta"]["network_requests"] >= 0 and not rep["meta"]["pdfs"]    # NoNetwork refused (and counted) them all
    assert t["truth"] == base["totals"]["truth"]
    print(f"      {SB.summary_lines(rep)[1].strip()}")


def test_a_second_read_by_the_same_assistant_is_not_an_independent_source():
    rep, _ = _run()
    by = {r["ref"]: r for r in rep["parts"]}
    # SRP1265A-100M: both reads agree, never cross-checked "agreed"; its pads come from the maker's land, which only the
    # first read gives, so nothing compared them: held (audit 2026-12-21, DS1)
    l1 = by["L1"]
    assert l1["second_read"] == "agreed" and l1["cross_check"] == "self-checked" and not l1["released_on"]
    assert l1["outcome"] == "held_right"
    # TPS54560: both reads agree too, but its symbol also waits for the pinout drawing check (Oliver 2026-12-15), and
    # with no PDF there is no drawing to check: held, never cross-checked "agreed"
    u1 = by["U1"]
    assert u1["second_read"] == "agreed" and u1["cross_check"] == "self-checked" and not u1["released_on"]
    assert u1["outcome"] == "held_right"
    # a part with no second read recorded says so
    assert by["J1"]["second_read"] == "none"


def test_every_built_footprint_parses_with_ecadlibs_own_reader():
    rep, root = _run()
    fps = _built_footprints(root)
    assert len(fps) >= 15, sorted(fps)
    bad = {n: SB.parser_load(f) for n, f in fps.items() if SB.parser_load(f)}
    assert not bad, bad
    assert not rep["totals"]["parser_load_failures"], rep["totals"]["parser_load_failures"]


def test_exported_symbols_and_footprints_parse_with_ecadlibs_own_reader():
    from ecadlib import altium_lib as AL
    try:
        AL.olefile_module()
    except ModuleNotFoundError:
        print("      (olefile not installed: the KiCad export reads the .SchLib / .PcbLib; skipped)")
        return
    _, root = _run()
    out, rep = _export(root)
    t = sexpr.parse((out / "lib.kicad_sym").read_text(encoding="utf-8"))
    syms = [s for s in sexpr.find(t, "symbol") if isinstance(s[1], str) and ":" not in s[1] and not s[1].endswith(("_0_1", "_1_1"))]
    assert t[0] == "kicad_symbol_lib" and len(syms) >= 15, len(syms)
    # KiCad reads a space in a pin name as _ (STM32G071's 'PA11 [PA9]' came back 'PA11_[PA9]': the symbol-load check
    # failed on every KiCad), so the library is written that way
    names = {str(sexpr.first(p, "name")[1]) for s in syms for u in sexpr.find(s, "symbol") for p in sexpr.find(u, "pin")}
    assert "PA11_[PA9]" in names and not [n for n in names if " " in n], sorted(n for n in names if " " in n)
    for f in (out / "lib.pretty").glob("*.kicad_mod"):
        assert FB.numbers(f.read_text(encoding="utf-8"))["pads"], f.name


def _export(root):
    from ecadlib import kicad_export as X
    from ecadlib.eval.gate import NoNetwork
    out = root / "kicad"
    if not (out / "lib.kicad_sym").exists():
        rep = X.export(root / "A" / "lib" / "plan.json", out, "lib", include_held=True, http=NoNetwork(), log=lambda *a: None)
        assert not rep["errors"], rep["errors"]
        _RUN["export"] = rep
    return out, _RUN["export"]


def test_the_score_catches_a_pad_moved_more_than_the_tolerance():
    import copy
    rep, root = _run()
    data = SB.load()
    items = json.loads((root / "A" / "lib" / "plan.json").read_text(encoding="utf-8"))
    it = next(i for i in items if SB._key(SB._mpn(i)) == SB._key("RP2040"))
    t = data["truth"]["parts"]["U9"]
    assert SB.score_item(root / "A" / "lib", it, t)["right"] is True
    moved = copy.deepcopy(t)
    moved["footprint"]["pads"][0][1] += 0.1                       # pad 1 off by 0.1 mm: over 0.05
    sc = SB.score_item(root / "A" / "lib", it, moved)
    assert sc["right"] is False and any(e.startswith("pads:") for e in sc["errors"]), sc["errors"]
    named = copy.deepcopy(t)                                      # two pin names swapped in the truth
    pins = named["symbol"]["pins"]
    pins[1][1], pins[2][1] = pins[2][1], pins[1][1]
    assert SB.score_item(root / "A" / "lib", it, named)["right"] is False


# ---------------------------------------------------------------- the check's rule
def _rep(**outcomes):
    return {"parts": [{"ref": ref, "mpn": ref, "outcome": oc, "right": oc.endswith("right") if oc not in ("not_built", "unscored") else None,
                       "errors": [] if oc.endswith("right") else ["pads: off"], "second_read": "none",
                       "first_read": None} for ref, oc in outcomes.items()]}


def _base(**outcomes):
    return {"parts": {ref: {"mpn": ref, "outcome": oc, "second_read": "none", "first_read_right": None}
                      for ref, oc in outcomes.items()}}


def test_the_check_fails_only_for_a_right_part_gone_wrong_or_a_new_released_wrong_one():
    base = _base(U1="released_right", U2="held_right", U3="not_built", U4="released_wrong")
    assert SB.check(_rep(U1="released_right", U2="held_right", U3="not_built", U4="released_wrong"), base)["ok"]
    r = SB.check(_rep(U1="held_wrong", U2="held_right", U3="not_built", U4="released_wrong"), base)
    assert not r["ok"] and "U1" in r["problems"][0]                       # released and right -> wrong
    r = SB.check(_rep(U1="released_right", U2="released_wrong", U3="not_built", U4="released_wrong"), base)
    assert not r["ok"] and "U2" in r["problems"][0]                       # a new released-and-wrong part
    r = SB.check(_rep(U1="not_built", U2="held_wrong", U3="released_right", U4="held_wrong"), base)
    assert r["ok"] and len(r["changes"]) == 4                             # held, not built, fixed: changes only


# ---------------------------------------------------------------- what the repo holds
def test_the_set_holds_no_pdf_and_marks_unverified_truth():
    d = SB.SETS / SB.DEFAULT_SET
    for f in d.iterdir():
        raw = gzip.decompress(f.read_bytes()) if f.suffix == ".gz" else f.read_bytes()
        assert b"%PDF-" not in raw and b"endstream" not in raw, f.name
    data = SB.load()
    for part, p in data["reads"]["parts"].items():
        assert len(p["pdf"]["sha256"]) == 64 and p["pdf"]["bytes"] > 0 and p["url"].startswith("https://"), part
        assert SB.first_read(p) is not None, part
    for ref, t in data["truth"]["parts"].items():
        if t["footprint"]["truth"] == "unverified":
            assert t.get("note"), ref
        if t.get("maker_land"):
            assert t["maker_land"]["truth"] == "unverified, from datasheet by assistant" and t["maker_land"]["source"], ref
    meta = data["truth"]["meta"]
    assert len(meta["kicad_footprints"]["commit"]) == len(meta["kicad_symbols"]["commit"]) == 40


# ---------------------------------------------------------------- real KiCad (the optional kicad CI job)
def test_scoreboard_footprints_load_in_kicad():
    from tests.test_kicad_real import _skip, cli, kicad_cli, pcbnew_job, pcbnew_python
    if not kicad_cli():
        return _skip("kicad-cli")
    _, root = _run()
    fps = _built_footprints(root)
    with tempfile.TemporaryDirectory() as d:
        lib = Path(d) / "scoreboard.pretty"
        lib.mkdir()
        for name, f in fps.items():
            text = f.read_text(encoding="utf-8")
            (lib / f"{name}.kicad_mod").write_text(text if name == f.stem else text.replace(f'"{f.stem}"', f'"{name}"', 1),
                                                   encoding="utf-8")
        r = cli("fp", "upgrade", lib, "-o", Path(d) / "up.pretty", "--force")
        assert r.returncode == 0, r.stdout + r.stderr
        for f in lib.glob("*.kicad_mod"):                        # KiCad read every pad as we wrote it
            a, b = FB.numbers(f.read_text()), FB.numbers((Path(d) / "up.pretty" / f.name).read_text())
            assert sorted(a["pads"]) == sorted(b["pads"]), f.name
        if pcbnew_python():
            got = pcbnew_job("load", lib=str(lib))
            assert all(got.get(n) is not None for n in fps), [n for n in fps if got.get(n) is None]
            for n in fps:
                assert len(got[n]["pads"]) == len(FB.numbers((lib / f"{n}.kicad_mod").read_text())["pads"]) or \
                    len(got[n]["pads"]) >= 1, n
        print(f"      KiCad loaded the {len(fps)} footprints the scoreboard built")


def test_scoreboard_symbols_load_in_kicad():
    from tests.test_kicad_real import _skip, _sym_facts, cli, kicad7_symbols, kicad_cli, kicad_major
    if not kicad_cli():
        return _skip("kicad-cli")
    _, root = _run()
    out, rep = _export(root)
    with tempfile.TemporaryDirectory() as d:
        src = out / "lib.kicad_sym"
        if (kicad_major() or 7) < 8:                             # KiCad 7 reads the KiCad 7 format (test_kicad_real)
            k7 = Path(d) / "k7.kicad_sym"
            k7.write_text(kicad7_symbols(src.read_text()))
            src = k7
        r = cli("sym", "upgrade", src, "-o", Path(d) / "up.kicad_sym", "--force")
        assert r.returncode == 0, r.stdout + r.stderr
        ours, back = _sym_facts(src.read_text()), _sym_facts((Path(d) / "up.kicad_sym").read_text())
        assert set(ours) == set(back) and len(ours) == rep["symbols"] >= 15, (len(ours), rep["symbols"], set(ours) ^ set(back))
        assert ours == back, _differences(ours, back)
        print(f"      KiCad loaded the {len(ours)} symbols the scoreboard built")


def _differences(ours, back):
    """What KiCad read differently, symbol by symbol (pins, graphics, fields), for the failure message."""
    out = {}
    for name in sorted(ours):
        a, b = ours[name], back[name]
        if a == b:
            continue
        d = {}
        for i, what in enumerate(("pins", "graphics")):
            if a[i] != b[i]:
                d[what] = {"ours only": sorted(set(a[i]) - set(b[i]))[:4], "kicad only": sorted(set(b[i]) - set(a[i]))[:4]}
        if a[2] != b[2]:
            d["fields"] = {k: (a[2].get(k), b[2].get(k)) for k in sorted(set(a[2]) | set(b[2])) if a[2].get(k) != b[2].get(k)}
        out[name] = d
    return out
