"""Audit 2026-12-21, group app-route: a check must not depend on which way the part was made (REL-1, REL-4, U1, REL-11).
Real App class, real librarian, real datasheet reader, real change control; only the network is faked.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_app_route"""
import contextlib, json, os, re, tempfile
from pathlib import Path
from unittest import mock

import requests

from ecadlib import altium_lib as AL, change_cli as CC, change_gate as CG, datasheet as D, footprint_rules as FR
from ecadlib import fingerprint as FP, fp_edit as FE, fsutil, kicad_export as KX, kicad_import as K, ledger as LG, librarian as L
from ecadlib import plugins as PL, providers as P, release_check as RC, resolve as RS, stdparts as SP, userconfig as UC
from ecadlib.app import Workspace
from tests import test_change_control as CH, test_crosscheck as TC, test_datasheet as TD, test_datasheet_batch as TB
from tests import test_footprint_rulebook as RK, test_librarian as TL, test_rebuild_keeps_release_1201 as RB, test_release_check as RG
from tests.fixtures_lite import lite

URL = "https://maker.example/ds.pdf"
HEAD = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,LCSC Part Number,Description,Datasheet\n"


# ---------------------------------------------------------------- kit
def _read(pkg, pins, page=2):
    """A model's answer that reads the standard package `pkg` right, with these pins."""
    s = SP.spec(pkg)

    def dim(label, v):
        v = {"nom": v} if isinstance(v, (int, float)) else v
        if v is None:
            return None
        mn, nom, mx = v.get("min"), v.get("nom"), v.get("max")
        if v.get("tol") and mn is None and mx is None:
            mn, mx = nom - v["tol"], nom + v["tol"]
        return TD.dim(label, mn, nom, mx, page=page, figure="outline")
    p = {"name": pkg, "description": pkg, "package_type": s.get("package_type"), "pin_count": s.get("pin_count"),
         "pitch": dim("e", s.get("pitch")), "body_length": dim("D", s.get("body_length")),
         "body_width": dim("E1", s.get("body_width")), "lead_span": dim("E", s.get("lead_span")),
         "terminal_length": dim("L", s.get("terminal_length")), "terminal_width": dim("b", s.get("terminal_width")),
         "height_max": TD.dim("A", None, None, 1.45, page=page), "pins_left_right": s.get("pins_left_right"),
         "pins_top_bottom": s.get("pins_top_bottom"), "exposed_pad": None, "unresolved": [], "drawing": "D",
         **({"pin_positions": [dict(q) for q in s["pin_positions"]]} if s.get("pin_positions") else {})}
    return TD._complete({
        "package": p, "pin_table": {"page": page, "figure": "Pin Functions", "rows": len(pins)},
        "pins": [{"num": str(n), "name": nm, "type": "passive", "side": "left" if i < (len(pins) + 1) // 2 else "right",
                  "page": page} for i, (n, nm) in enumerate(pins)],
        "symbol_description": "part", "notes": [], "embedded_instructions": []})


def _second(ext):
    """The second read's answer that agrees with `ext`."""
    p = ext["package"]
    return TC.check_answer(pins=[{"num": x["num"], "name": x["name"]} for x in ext["pins"]], pin_rows=None,
                           **{k: p[k] for k in ("name", "package_type", "pin_count", "pitch", "body_length", "body_width",
                                                "lead_span", "exposed_pad", "terminal_length", "terminal_width")})


def _search(listings):
    """A part search that answers as DigiKey does: {mpn: {"package", "device", "desc", "maker"}}; any other number is not found."""
    class Fake(P.Provider):
        name, auth, env, official = "digikey", "none", (), True

        def lookup(self, line):
            g, m = listings.get((line.get("mpn") or "").strip()), (line.get("mpn") or "").strip()
            return P.SourceResult(self.name, found=False, mpn=m) if g is None else \
                P.SourceResult(self.name, found=True, mpn=m, manufacturer=g.get("maker", "ACME"), package=g["package"],
                               extra={"description": g["desc"], "device_package": g.get("device", "")})
    return Fake


class App:
    """One BOM line in a workspace, as the app has it: click() the free pass, read() the approved AI read."""

    def __init__(self, ws, line, listings):
        self.ws, self.listings = ws, listings
        self.bom = ws.save_upload("bom.csv", (HEAD + line).encode())
        self.out = ws._librarian_dir(ws._bom_path(self.bom))

    def item(self):
        return json.loads((self.out / "plan.json").read_text(encoding="utf-8"))[0]

    def state(self, change=None):
        f = self.out / "librarian_state.json"
        st = json.loads(f.read_text(encoding="utf-8"))
        if change:
            for v in st.values():
                change(v)
            f.write_text(json.dumps(st), encoding="utf-8")
        return next(iter(st.values()))

    def bom_line(self, line):
        self.ws._bom_path(self.bom).write_bytes((HEAD + line).encode())

    def click(self):
        self.asked = self.ws.librarian_run(self.bom, ai=False)["ai"]
        return self.item()

    def read(self):
        self.ws.ai_read(self.bom, approved_usd=self.asked["approve_usd"], over_limit_ok=True)
        return self.item()

    def run(self, **k):
        """One librarian run with a key: the lookups and the read in one step."""
        self.ws.librarian_run(self.bom, ai=True, **k)
        return self.item()

    def answers(self, first, second=None, look=None):
        """What the datasheet reads (and the look at the package drawing) answer from now on; the answers kept so far are forgotten."""
        self.said.update(read=first, check=second)
        self.api.look = look or self.api.look
        for f in (self.ws.root / "http_cache/datasheet_results").glob("*.json"):
            f.unlink()

    def ledger(self):
        return LG.Ledger(self.out)

    def pins(self):
        """The symbol's pins as they are on disk: {number: name}."""
        return {n: q["name"] for n, q in FP.of_item(self.item(), self.out)["symbol"]["pins"].items()}


@contextlib.contextmanager
def app(line, pdf, first, listings=None, second=None):
    """pdf: the bytes of URL, or {url: bytes}."""
    listings = {} if listings is None else listings
    said, pdfs = {"read": first, "check": second}, pdf if isinstance(pdf, dict) else {URL: pdf}
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env["ECADLIB_HOME"] = str(Path(d) / "home")
        api = TC.API(lambda kind, m, b: said["read"] if kind == "read" else (said["check"] or _second(said["read"])),
                     TC.LEADS if line.startswith("U") else TC.NO_LOOK)            # (the transistor's sheet draws no package)
        with mock.patch.dict(os.environ, env, clear=True), TB.patched(api), \
                mock.patch.object(requests.Session, "request", side_effect=requests.exceptions.ProxyError("no network")), \
                mock.patch.object(PL, "select", lambda *a, **k: [_search(listings)]):
            UC.set_key("ANTHROPIC_API_KEY", TB.KEY)
            ws = Workspace(str(Path(d) / "ws"), [], providers=["digikey"])
            for u in pdfs:
                D.PdfStore(ws.root / "http_cache", TB.PdfHTTP(pdfs), offline=False).fetch(u)
            a = App(ws, line, listings)
            a.said, a.api = said, api
            yield a


def _pdf(*pages):
    return TC.TR.pdf_lines([p.split("\n") for p in pages])


BJT_PINS = [("1", "B"), ("2", "E"), ("3", "C")]
BJT_PDF = _pdf("XYZ99W NPN transistor\nsurface mount, for general purpose switching and amplification",
               "Pinning\nPIN SYMBOL DESCRIPTION\n1 B base\n2 E emitter\n3 C collector", "Package outline")
BJT = f"Q1,1,XYZ99W,SOT-23,ACME,XYZ99W,,NPN transistor,{URL}\n"
SOT23 = {"XYZ99W": {"package": "TO-236-3, SC-59, SOT-23-3", "desc": "TRANS NPN 45V 0.1A SOT23-3"}}
BUCK_PDF = _pdf("XYZ500 3 A buck converter\nAvailable in 16-pin VQFN (RGT) and 16-pin TSSOP (PW)\nXYZ500PW",
                "Pin Functions\nPIN NAME DESCRIPTION\n"
                + "\n".join(f"{p['num']} {p['name']} function" for p in TD.GOOD["pins"]),
                "RGT0016C VQFN package outline", "PW0016A TSSOP package outline")
BUCK = f"U1,1,XYZ500,QFN-16,ACME,XYZ500PW,,Buck converter,{URL}\n"
VQFN = {"XYZ500PW": {"package": "16-VFQFN Exposed Pad", "device": "16-VQFN (3x3)", "desc": "IC REG BUCK 3A 16VQFN"}}   # the package read


def _holds(it):
    return " | ".join(it.get("hold_reasons") or [])


# ---------------------------------------------------------------- REL-1: the app's second click asks the finishing checks
def test_the_apps_two_clicks_hold_a_package_only_the_bom_names():
    # a SOT-323 part whose BOM line says SOT-23: held by one librarian run, released by the app's free pass + AI read
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS)) as a:
        assert a.click()["status"] == "held"
        it = a.read()
        assert it["source"]["footprint"].endswith(":SOT-23") and str(it["source"]["symbol"]).startswith("datasheet:"), it["source"]
        assert it["status"] == "held" and "only this BOM says which package XYZ99W has" in _holds(it), _holds(it)
        assert "found no listing of this part number" in _holds(it), _holds(it)     # the search's row is known here too
        it = a.click()                                                              # and the same BOM run again keeps it
        assert it["status"] == "held" and "only this BOM says which package" in _holds(it), _holds(it)


def test_the_apps_two_clicks_release_a_package_the_listing_confirms():
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        assert a.click()["status"] == "held"
        it = a.read()
        assert it["status"] == "ready" and str(it["source"]["symbol"]).startswith("datasheet:"), _holds(it)
        assert a.click()["status"] == "ready"


def test_the_apps_two_clicks_hold_a_listing_that_names_another_package():
    listing = {"XYZ500PW": {"package": '16-TSSOP (0.173", 4.40mm Width)', "desc": "IC REG BUCK 3A 16TSSOP"}}
    with app(BUCK, BUCK_PDF, TC.first(), listing, TC.check_answer()) as a:
        a.click()
        it = a.read()
        assert it["status"] == "held" and not it["source"]["footprint"], (it["source"], _holds(it))
    with app(BUCK, BUCK_PDF, TC.first(), VQFN, TC.check_answer()) as a:
        a.click()
        it = a.read()
        assert it["status"] == "ready" and str(it["source"]["footprint"]).startswith("datasheet:"), _holds(it)


def test_a_state_an_older_ecadlib_saved_is_held_until_the_bom_is_run_again():
    # an upgrade between the two clicks: librarian_state.json has no line and no row, so there is nothing to check the read against
    for listings, status in (({}, "held"), (SOT23, "ready")):
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), listings) as a:
            a.click()
            assert a.state()["given"]["line"]["footprint"] == "SOT-23"
            a.state(lambda st: st.pop("given"))
            it = a.read()
            assert it["status"] == "held" and "does not keep the part's BOM line" in _holds(it), (listings, _holds(it))
            it = a.click()                          # what the hold says to do: the read is kept, and the checks are run
            assert it["status"] == status, (listings, _holds(it))
            assert ("only this BOM says which package" in _holds(it)) == (status == "held"), _holds(it)


def test_a_new_finishing_check_is_asked_on_both_routes():
    # one last step for every route: whatever finish_part holds in a librarian run, it holds after the app's AI read
    was = L.Run.finish_part

    def finish(self, st, item, ln, row, kind):
        was(self, st, item, ln, row, kind)
        if st["symbol"] and "check: planted" not in st["verify"]:
            assert ln["designator"] == "Q1" and row["src_package"] and item["description"] == "NPN transistor", (ln, row)
            st["verify"].append("check: planted")
        return st
    with mock.patch.object(L.Run, "finish_part", finish), app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        it = a.read()
        assert it["status"] == "held" and "check: planted" in _holds(it), _holds(it)

    def boom(self, *a):
        raise TypeError("odd line")
    with mock.patch.object(L.Run, "finish_part", boom), app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()                                   # a check that fails holds the part, and the run goes on
        it = a.read()
        assert it["status"] == "held" and "the line check could not read this line (TypeError)" in _holds(it), _holds(it)


def test_the_read_after_the_free_pass_is_the_one_that_was_priced():
    # the estimate and the read ask for the same links, the part search's saved ones included (datasheet._saved_line)
    priced, seen = [], []
    was, urls = L.Run.src_datasheet, D.datasheet_urls

    def ask(*a, **k):
        priced.append([u for u, _ in urls(*a, **k)])
        return urls(*a, **k)

    def src(self, st, item, ln, row, *a):
        seen.append(([u for u, _ in urls(item, ln, row, st["found"])], row.get("src_package")))
        return was(self, st, item, ln, row, *a)
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        a.state(lambda st: st["given"]["row"].update(src_datasheet="https://other.example/x.pdf", lcsc="C123",
                                                     src_datasheet_more="https://other.example/y.pdf"))
        with mock.patch.object(D, "datasheet_urls", ask):
            D.estimate_plan(a.out / "plan.json", D.Reader(a.out, a.ws.root / "http_cache", rules={}, http=None, key="k"))
        with mock.patch.object(L.Run, "src_datasheet", src):
            a.read()
    assert priced == [seen[0][0]] and priced[0][:2] == [URL, "https://other.example/x.pdf"] and len(priced[0]) == 4, (priced, seen)
    assert seen[0][1] == SOT23["XYZ99W"]["package"], seen


def test_a_variants_alternate_on_the_base_parts_land_is_still_held_after_the_read():
    # the hold for an alternate part (alternate_footprint) reads the BOM line: the second step had none
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        a.state(lambda st: st["given"]["line"].update(altium_mpn_source="Alternate"))
        it = a.read()
        assert it["status"] == "held" and "alternate" in _holds(it).lower(), _holds(it)


def test_the_symbols_other_land_is_said_once():
    run = object.__new__(L.Run)
    run.waiting = []
    st = {"name": "U1", "symbol": None, "footprint": None, "tried": [], "review": [], "verify": [], "found": {},
          "hint_fp": "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"}
    it, ln = {"name": "U1", "parameters": [], "footprint": {}, "symbol": {}}, {"footprint": "TSSOP-8_4.4x3mm_P0.65mm"}
    for _ in range(2):
        run.sources_done(st, it, ln, {}, None)
    assert len(st["verify"]) == 1 and "the symbol's Footprint property is" in st["verify"][0], st["verify"]
    assert st["given"] == {"line": ln, "row": {}}


# ---------------------------------------------------------------- REL-4: a corrected BOM line never gets the old land back
TSSOP = BUCK.replace("QFN-16", "TSSOP-16")


def test_a_package_corrected_in_the_bom_never_brings_the_old_land_back():
    with app(BUCK, BUCK_PDF, TC.first(), VQFN, TC.check_answer()) as a:
        a.click()
        it = a.read()
        assert it["status"] == "ready" and it["footprint"]["ref"] == "QFN-16", _holds(it)
        a.bom_line(TSSOP)                                       # the person corrects the package, and runs the free pass
        for _ in range(2):                                      # and runs it again
            it = a.click()
            assert it["status"] == "held" and not it["footprint"]["file"] and not it["source"]["footprint"], it["footprint"]
            assert "the BOM line changed (QFN-16 -> TSSOP-16) and this run could not build the part again" in _holds(it), _holds(it)
        assert a.asked["parts"] == 1                            # and the app still offers to read it
        CG.Guard(a.out, "hand-edit").finish(items := [it])      # a publisher's own look keeps it held, said once
        assert items[0]["status"] == "held" and _holds(items[0]).count("the BOM line changed") == 1, _holds(items[0])
        a.bom_line(BUCK)                                        # the line put back: the released revision is this line's
        it = a.click()
        assert it["status"] == "ready" and it["footprint"]["ref"] == "QFN-16", _holds(it)
        assert str(it["source"]["footprint"]).startswith("datasheet:") and str(it["source"]["symbol"]).startswith("datasheet:")
        assert "the BOM line changed" not in _holds(it)


def _demo(tmp_path, monkeypatch=None):
    """A released AO3401A (test_rebuild_keeps_release_1201's), built from a BOM line with its footprint SOT-23."""
    plan, lib = CH.demo()
    RB._run(lib, lambda l, its: (RB._sym(l, "desc A"), CH.item(its, RB.P).update(built_from=dict(LINE), source=dict(FROM))),
            chosen_by=CH.ANN)
    head = LG.Ledger(lib).head(RB.P)
    assert head["built_from"] == LINE and head["source"]["footprint"] == FROM["footprint"], head.get("built_from")
    return lib


LINE = {"mpn": "AO3401A", "lcsc": "", "value": "AO3401A", "footprint": "SOT-23", "datasheet": "https://x.example/a.pdf"}
FROM = {"symbol": "datasheet:https://x.example/a.pdf", "footprint": "kicad:Package_TO_SOT_SMD:SOT-23"}


def _lose_symbol(line, tried="needs datasheet reader (no API key): ds.pdf (link)", ref=None):
    def write(lib, items):
        it = CH.item(items, RB.P)
        it["symbol"] = {"ref": it["symbol"]["ref"], "file": None}
        it["source"] = {"symbol": None, "footprint": "standard:Package_TO_SOT_SMD:SOT-323_SC-70"}
        it.setdefault("librarian", {})["tried"] = [tried]
        it["built_from"] = line
        if ref:
            it["footprint"] = dict(it["footprint"], ref=ref)
    return write


@lite
def test_the_same_bom_line_without_a_key_keeps_the_released_part(tmp_path, monkeypatch):
    # what #323 was made for: a run that reads nothing never un-releases a good part, however often it runs
    lib = _demo(tmp_path)
    for _ in range(3):
        _, items = RB._run(lib, _lose_symbol(dict(LINE)))
        it = CH.item(items, RB.P)
        assert it["status"] == "ready" and it["symbol"]["file"] and it["source"] == FROM, (it["status"], it["source"], _holds(it))
        assert LG.Ledger(lib).proposal(RB.P) is None and it["built_from"] == LINE


@lite
def test_an_edited_bom_line_that_could_not_be_built_again_is_held(tmp_path, monkeypatch):
    for cell, new in (("footprint", "SOT-323"), ("mpn", "AO3400A"), ("value", "2N7002"),
                      ("datasheet", "https://x.example/b.pdf")):      # (the LCSC cell: test_followup_1223)
        lib = _demo(tmp_path)
        for tried in ("needs datasheet reader (no API key): ds.pdf (link)", "cross-check (auto): disagreed: package type"):
            _, items = RB._run(lib, _lose_symbol(dict(LINE, **{cell: new}), tried))
            it = CH.item(items, RB.P)
            assert it["status"] == "held" and not it["symbol"]["file"], (cell, it["status"], it["symbol"])
            assert f"the BOM line changed ({LINE[cell] or 'empty'} -> {new})" in _holds(it), (cell, _holds(it))
            assert it["source"]["footprint"].endswith("SOT-323_SC-70") and LG.Ledger(lib).proposal(RB.P) is None, it["source"]


@lite
def test_a_revision_an_older_ecadlib_released_is_compared_by_its_own_fields(tmp_path, monkeypatch):
    plan, lib = CH.demo()
    f = lib / "library.ledger.jsonl"                            # as from before this ecadlib: no "built_from" on it
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    f.write_text("".join(json.dumps({k: v for k, v in r.items() if k != "built_from"}, sort_keys=True) + "\n" for r in rows),
                 encoding="utf-8")
    head = LG.Ledger(lib).head(RB.P)
    was = {p["name"]: p["value"] for p in head["item"]["parameters"]}
    line = {"mpn": was["Manufacturer Part Number"], "lcsc": was["Supplier Part Number 1"], "value": was.get("Value", ""),
            "footprint": "sot23 as the BOM wrote it", "datasheet": ""}
    _, items = RB._run(lib, _lose_symbol(line))
    assert CH.item(items, RB.P)["status"] == "ready", _holds(CH.item(items, RB.P))
    _, items = RB._run(lib, _lose_symbol(dict(line, footprint="SOT-323"), ref="SOT-323"))
    it = CH.item(items, RB.P)
    assert it["status"] == "held" and f"({head['item']['footprint']['ref']} -> SOT-323)" in _holds(it), _holds(it)


@lite
def test_a_cell_written_another_way_that_builds_the_same_part_keeps_it_released(tmp_path, monkeypatch):
    lib = _demo(tmp_path)
    again = dict(LINE, footprint="SOT-23-3")                    # a name of two lands, built again as the released revision
    RB._run(lib, lambda l, its: CH.item(its, RB.P).update(built_from=dict(again)))
    n = len(LG.Ledger(lib).history(RB.P))
    RB._run(lib, lambda l, its: CH.item(its, RB.P).update(built_from=dict(again)))
    assert len(LG.Ledger(lib).history(RB.P)) == n               # recorded once
    for line in (again, LINE):
        _, items = RB._run(lib, _lose_symbol(dict(line)))
        assert CH.item(items, RB.P)["status"] == "ready", (line, _holds(CH.item(items, RB.P)))


def test_another_spelling_of_the_same_land_or_file_is_no_corrected_line():
    # a free pass cannot build the symbol again: the released part comes back only when the line means what it meant
    for was, now, status in (("SOT-23", "SOT23", "ready"), ("SOT-23", "TO-236", "ready"), (URL, URL + "#page=2", "ready"),
                             ("SOT-23", "SOT-323", "held"), ("SOT-23", "SOT-23-3", "held"), (",SOT-23,", ",,", "held"),   # (-3: two
                             (URL, URL2, "held"), (URL, "", "held")):                                    # lands have that name)
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
            a.click()
            assert a.read()["status"] == "ready", _holds(a.item())
            a.bom_line(BJT.replace(was, now))
            for _ in range(2):
                it = a.click()
                assert it["status"] == status and ("the BOM line changed" in _holds(it)) == (status == "held"), (now, _holds(it))
                assert status == "held" or a.pins() == dict(BJT_PINS) and it["footprint"]["ref"] == "SOT-23"


def test_a_released_land_is_compared_by_what_it_is_not_by_the_file_name_it_got():
    def edited(cell, land, old):
        """What change control says of a part whose cell reads `cell` now; old: the released revision's cell or ref."""
        item = {"parameters": [{"name": "Manufacturer Part Number", "value": "AO3401A"}, {"name": "Value", "value": "AO3401A"},
                               {"name": "ComponentLink2URL", "value": LINE["datasheet"]}], "footprint": {"ref": old}}
        now = {"name": "X", "built_from": dict(LINE, footprint=cell), "source": {"footprint": land}, **item, "footprint": {"ref": cell}}
        with tempfile.TemporaryDirectory() as d:
            g = CG.Guard(d, "librarian")
            return [bool(g._bom_edited(now, dict({"source": {"footprint": land}, "item": item}, **line)))
                    for line in ({}, {"built_from": dict(LINE, footprint=old)})]        # an older ecadlib's revision, today's
    std = "standard:Package_TO_SOT_SMD:SOT-23"
    assert edited("SOT-23", std, "SOT-23") == edited("SOT23", std, "SOT-23") == [False, False]
    assert edited("SOT-323", std, "SOT-23") == [True, True]
    assert not edited("SOT-23", std, "SOT-23_2")[0] and edited("SOT-323", std, "SOT-23_2")[0]   # its land got a name of its own
    assert edited("SOT-23", "local:My:SOT-23", "SOT23") == [True, True]          # two lands of one's own library
    assert edited("sot-23", "local:My:SOT-23", "SOT-23") == [False, False]
    blank = ("", "N/A", "DNP", "TBD", "-")                                       # no part number, however the cell says it
    assert all(CG._same_cell("mpn", x, y) for x in blank for y in blank) and not CG._same_cell("mpn", "DNP", "AO3401A")


@lite
def test_a_held_change_puts_the_source_back_and_an_approval_takes_the_new_one(tmp_path, monkeypatch):
    lib = _demo(tmp_path)
    new = {"symbol": "easyeda:C1", "footprint": "kicad:Package_TO_SOT_SMD:SOT-23"}

    def rebuild(l, items):
        it = CH.item(items, RB.P)
        AL.write_schlib(l / it["symbol"]["file"], [AL.ic_symbol(it["symbol"]["ref"], [dict(p, name=p["name"] + "1") for p in RB.PINS],
                                                                RB.DESC, "Q?", it["footprint"]["ref"])])
        it.update(source=dict(new), built_from=dict(LINE, value="AO3401A-2"))
    _, items = RB._run(lib, rebuild)
    it = CH.item(items, RB.P)
    assert it["change"]["state"] == "held" and it["source"] == FROM and it["built_from"] == LINE, (it.get("change"), it["source"])
    CC.approve(lib / "plan.json", [RB.P], who=CH.ANN, comment="checked")
    it = CH.item(CH.items_of(lib / "plan.json"), RB.P)
    assert it["source"] == new and it["built_from"]["value"] == "AO3401A-2", (it["source"], it["built_from"])
    assert LG.Ledger(lib).head(RB.P)["built_from"]["value"] == "AO3401A-2"


# ---------------------------------------------------------------- a corrected BOM line: its change waits whole, and the old part with it
URL2 = "https://maker.example/right.pdf"                       # the first link was another maker's part: other pins
RIGHT = [("1", "E"), ("2", "B"), ("3", "C")]
TWO_PDFS = {URL: BJT_PDF, URL2: _pdf("XYZ99W NPN transistor\nsurface mount, for switching and amplification, the right one",
                                     "Pinning\nPIN SYMBOL DESCRIPTION\n1 E emitter\n2 B base\n3 C collector", "Package outline")}
OLD_LINE = "and released r1 is the old line's part"


@contextlib.contextmanager
def _corrected(by="read"):
    """XYZ99W released from the wrong datasheet, its link then corrected and the right one read: by the app's two clicks
    ("read") or one run with a key ("run")."""
    with app(BJT, TWO_PDFS, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        assert a.read()["status"] == "ready" and a.pins() == dict(BJT_PINS)
        a.answers(_read("SOT-23", RIGHT))
        a.bom_line(BJT.replace(URL, URL2))
        if by == "run":
            a.run()
        else:
            a.click()
            a.read()
        yield a


def _output(pkg, pins):
    """A read that calls the last pin an output: another pin type, nothing a check doubts."""
    x = _read(pkg, pins)
    x["pins"][-1]["type"] = "output"
    return x


def _events(a):
    return [e["event"] for e in a.ledger().history("XYZ99W")]


def test_a_corrected_link_never_ships_the_old_pins_under_the_new_link():
    for by in ("read", "run"):
        with _corrected(by) as a:
            waits = a.ledger().proposal("XYZ99W")
            for again in (a.item, a.click, a.click, a.run):         # as the correction left it, and after every further run
                it = again()
                assert it["status"] == "held" and f"({URL} -> {URL2}) {OLD_LINE}" in _holds(it), (by, _holds(it))
                assert a.pins() == dict(BJT_PINS) and it["source"]["symbol"].endswith(URL) and it["built_from"]["datasheet"] == URL
                assert a.ledger().proposal("XYZ99W")["digest"] == waits["digest"] and _events(a) == ["release", "hold"], _events(a)
            rep = KX.export(a.out / "plan.json", a.ws.root / "kicad", "t", log=lambda *x: None)
            assert not rep["symbols"] and "the part is held, so it is not exported" in " ".join(rep["warnings"]), rep["warnings"]
            CC.approve(a.out / "plan.json", ["XYZ99W"], who=CH.ANN, comment="the right sheet")
            for again in (a.item, a.click):
                it = again()
                assert it["status"] == "ready" and a.pins() == dict(RIGHT) and it["source"]["symbol"].endswith(URL2), _holds(it)
            assert a.ledger().head("XYZ99W")["built_from"]["datasheet"] == URL2
            assert _events(a) == ["release", "hold", "approve", "release"], _events(a)


def test_a_rejected_correction_keeps_the_released_part_whole():
    with _corrected() as a:
        row = CC.reject(a.out / "plan.json", ["XYZ99W"], who=CH.ANN, comment="the first sheet was right")[0]
        assert "released r1 stays this part" in row["kept"], row
        for again in (a.item, a.click, a.click, lambda: a.run(refresh=[])):       # also when the same change is built again
            it = again()
            assert it["status"] == "ready" and a.pins() == dict(BJT_PINS) and it["source"]["symbol"].endswith(URL), _holds(it)
        assert a.ledger().head("XYZ99W")["revision"] == 1
        a.answers(_read("SOT-23", [("1", "E"), ("2", "C"), ("3", "B")]))           # another change from that line: asked again
        it = a.run(refresh=[])
        assert it["status"] == "held" and OLD_LINE in _holds(it), _holds(it)


def test_a_bom_line_put_back_ends_its_change():
    for by, again in (("read", "click"), ("run", "click"), ("read", "run")):
        with _corrected(by) as a:
            a.bom_line(BJT)
            a.answers(_read("SOT-23", BJT_PINS))
            it = getattr(a, again)()
            assert it["status"] == "ready" and a.pins() == dict(BJT_PINS) and not it.get("change"), (by, again, _holds(it))
            assert a.ledger().proposal("XYZ99W") is None and a.ledger().head("XYZ99W")["revision"] == 1


def test_a_change_with_the_bom_line_as_it_was_keeps_the_released_part_ready():
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        assert a.read()["status"] == "ready"
        a.answers(_output("SOT-23", BJT_PINS))
        a.run(refresh=[])                                           # the same sheet read again: pin 3 is an output now
        waits = a.ledger().proposal("XYZ99W")
        for again in (a.item, a.click, a.click):
            it = again()
            assert it["status"] == "ready" and a.pins() == dict(BJT_PINS) and it["change"]["state"] == "held", _holds(it)
            assert a.ledger().proposal("XYZ99W") == waits and a.ledger().head("XYZ99W")["revision"] == 1


def test_a_corrected_package_waits_with_both_its_halves():
    leads = TC.look("outlines", 16, lead_span=(6.4, None), lead_width=(None, 0.235), lead_length=(0.6, None), lead_pitch=(None, 0.65))
    for drawn in (leads, TC.LEADS):                                 # the datasheet draws the TSSOP too, or only the old QFN
        listing = dict(VQFN)
        with app(BUCK, BUCK_PDF, TC.first(), listing, TC.check_answer()) as a:
            a.click()
            assert a.read()["status"] == "ready"
            listing["XYZ500PW"] = {"package": '16-TSSOP (0.173", 4.40mm Width)', "desc": "IC REG BUCK 3A 16TSSOP"}
            a.bom_line(TSSOP)
            a.answers(_read("TSSOP-16_4.4x5mm_P0.65mm", [(p["num"], p["name"]) for p in TD.GOOD["pins"] if p["num"] != "17"]), look=drawn)
            a.click()
            it = a.read()
            files = {k: r["sha256"] for k, r in a.ledger().proposal("XYZ500PW")["files"].items()}
            for again in (a.item, a.click, a.click):
                it = again()
                assert it["status"] == "held" and it["footprint"]["ref"] == "QFN-16" and f"(QFN-16 -> TSSOP-16) {OLD_LINE}" in _holds(it)
                assert {k: r["sha256"] for k, r in a.ledger().proposal("XYZ500PW")["files"].items()} == files   # not the old symbol
            try:
                CC.approve(a.out / "plan.json", ["XYZ500PW"], who=CH.ANN, comment="checked")                # on the new land
                refused = ""
            except CG.ChangeError as e:
                refused = str(e)
            assert ("TSSOP-16_4.4x5mm_P0.65mm does not fit the maker's drawing" in refused) == (drawn is TC.LEADS), refused
            it = a.click()
            if drawn is leads:
                assert it["status"] == "ready" and "TSSOP-16" in it["source"]["footprint"], (it["source"], _holds(it))
            else:
                assert it["status"] == "held" and it["footprint"]["ref"] == "QFN-16", (it["footprint"], _holds(it))


def test_an_edit_by_hand_while_a_corrected_line_waits_does_not_free_the_old_part():
    with _corrected() as a:
        it = a.item()
        f = a.out / it["symbol"]["file"]
        AL.write_schlib(f, [AL.ic_symbol(it["symbol"]["ref"], [dict(p, name=p["name"] + "X") for p in RB.PINS], footprint="SOT-23")])
        CG.publish_guard(a.out / "plan.json", items := [it], "kicad", log=lambda *x: None)
        assert items[0]["status"] == "held" and OLD_LINE in _holds(items[0]), _holds(items[0])
        assert a.ledger().proposal("XYZ99W")["writer"] == "hand-edit"
        it = a.click()
        assert it["status"] == "held" and a.pins() == dict(BJT_PINS) and it["source"]["symbol"].endswith(URL), _holds(it)
        a.bom_line(BJT)                                             # the line put back: only the hand edit waits
        it = a.click()
        assert it["status"] == "ready" and a.ledger().proposal("XYZ99W")["writer"] == "hand-edit", _holds(it)


def test_a_library_an_older_ecadlib_left_ready_is_held_at_the_next_run():
    with _corrected() as a:
        f, p = a.out / LG.LEDGER, a.ledger().proposal("XYZ99W")
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
        f.write_text("".join(json.dumps({k: v for k, v in r.items() if k not in ("built", "built_from")}, sort_keys=True) + "\n"
                             for r in rows), encoding="utf-8")
        a.ledger().save_proposal({k: v for k, v in p.items() if k not in ("edited", "built_from")})
        plan = a.out / "plan.json"
        plan.write_text(json.dumps([dict(a.item(), status="ready", hold_reasons=[])]), encoding="utf-8")
        for _ in range(2):
            it = a.click()
            assert it["status"] == "held" and OLD_LINE in _holds(it) and a.pins() == dict(BJT_PINS), _holds(it)
            assert a.ledger().head("XYZ99W")["revision"] == 1 and a.ledger().proposal("XYZ99W")["digest"] == p["digest"]


def test_a_cell_edited_twice_is_asked_twice():
    # a change of the fields alone (nothing was built): the second edit is the one that waits, as before
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        assert a.read()["status"] == "ready"
        for maker in ("Acme Corp", "Acme Semiconductors"):
            a.listings["XYZ99W"]["maker"] = maker
            a.bom_line(BJT.replace("ACME", maker))
            it = a.click()
            p = a.ledger().proposal("XYZ99W")
            said = {x["name"]: x["value"] for x in (p or it if p is None else p["item"])["parameters"]}["Manufacturer"]
            assert said == maker, (said, it["status"], _holds(it))


def test_an_older_revision_can_be_put_back_while_a_corrected_line_waits():
    with _corrected() as a:
        plan = a.out / "plan.json"
        CC.approve(plan, ["XYZ99W"], who=CH.ANN, comment="ok")
        a.bom_line(BJT.replace(URL, URL2).replace(",1,XYZ99W,", ",1,XYZ99W NPN,"))
        a.answers(_output("SOT-23", RIGHT))
        it = a.run()
        assert it["status"] == "held" and "released r2 is the old line's part" in _holds(it), _holds(it)
        CC.revert(plan, "XYZ99W@1", who=CH.ANN, comment="back to the first")
        for again in (a.item, a.click):
            it = again()
            assert it["status"] == "ready" and a.pins() == dict(BJT_PINS), _holds(it)


# ---------------------------------------------------------------- picks: the last checks of a run are asked of a picked part too
BC847, SOT23_LAND = "kicad:Transistor_BJT:BC847", "kicad:Package_TO_SOT_SMD:SOT-23"
ONLY_BOM = "only this BOM says which package XYZ99W has"


class KiCad(TL.FakeHTTP):
    """KiCad's library with one transistor and its land (longer, wider pads than ecadlib's own: another revision)."""

    def __init__(self):
        self.routes, self.calls = {}, []
        land = re.sub(r'\(size [\d.]+ [\d.]+\)(\s*\(layers "F.Cu")', r"(size 1.6 0.7)\1", RK.gold("SOT-23"))
        for repo, lib, files, ext in (("symbols", "Transistor_BJT.kicad_symdir", {"BC847": TL.ksym("BC847", "123", "Q")}, "kicad_sym"),
                                      ("footprints", "Package_TO_SOT_SMD.pretty", {"SOT-23": land}, "kicad_mod")):
            for n, text in files.items():
                self.routes[K.GITLAB.format(repo=f"kicad-{repo}", path=f"{lib}/{n}.{ext}")] = text


def _pick(a, cid, approve=True):
    """A person's pick (approve) or the assistant's of one half of the app's one part."""
    with tempfile.TemporaryDirectory() as d:
        RS.choose(a.out / "plan.json", a.item()["name"], "symbol" if "BJT" in cid else "footprint", cid,
                  src=RS.Sources(d, http=KiCad()), user=CH.ANN, approve=approve)
    return a.item()


def test_a_picked_symbol_does_not_say_which_package_the_part_has():
    for approve in (True, False):
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS)) as a:      # the free pass: the BOM's SOT-23 land, no symbol
            a.click()
            for again in (lambda: _pick(a, BC847, approve), a.click, lambda: a.run(refresh=[])):
                it = again()
                assert it["status"] == "held" and _holds(it).count(ONLY_BOM) == 1, (approve, _holds(it))
            it = _pick(a, SOT23_LAND)                                 # a person says which land: that settles it
            assert ONLY_BOM not in _holds(it) and (it["status"] == "ready") == approve, (approve, _holds(it))
            if not approve:
                assert _pick(a, BC847)["status"] == "ready", _holds(a.item())
            for again in (a.click, lambda: a.run(refresh=[])):
                assert again()["status"] == "ready", (approve, _holds(a.item()))
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:      # a listing says it too: nothing to ask
            a.click()
            it = _pick(a, BC847, approve)
            assert (it["status"] == "ready") == approve and ONLY_BOM not in _holds(it), _holds(it)


def test_a_picked_land_answers_for_the_line_it_was_picked_for():
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS)) as a:
        a.click()
        assert _pick(a, SOT23_LAND)["status"] == "held"                      # (no symbol yet)
        for cell, asked in (("SOT23", False), ("SOT-23-3", True)):               # another spelling; a name of two lands
            a.bom_line(BJT.replace("SOT-23", cell))
            a.click()
            it = _pick(a, BC847)
            assert it["status"] == "held" and (f"{ONLY_BOM} (its footprint '{cell}'" in _holds(it)) == asked, _holds(it)
        assert _pick(a, SOT23_LAND)["status"] == "ready", _holds(a.item())


def test_a_picked_land_the_line_speaks_against_waits_until_the_line_is_put_right():
    line, listing = "R1,1,10k,R_0603_1608Metric,ACME,RES10K,,Resistor 10k 0603,\n", {}
    with app(line, BJT_PDF, _read("SOT-23", BJT_PINS), listing) as a:
        a.click()
        for again in (lambda: _pick(a, "spec:R_0805_2012Metric"), a.click):       # at once, not only in the next run
            it = again()
            assert it["status"] == "held" and "but the BOM description says 0603" in _holds(it), _holds(it)
        a.bom_line(line.replace("10k 0603", "10k 0805"))
        assert a.click()["status"] == "ready", _holds(a.item())
    listing["RES10K"] = {"package": "0805 (2012 Metric)", "desc": "RES 10K OHM 1% 1/8W 0805"}
    with app(line, BJT_PDF, _read("SOT-23", BJT_PINS), listing) as a:
        a.click()
        assert "but the part search package says 0805" in _holds(_pick(a, "spec:R_0603_1608Metric")), _holds(a.item())
        listing.clear()                                                  # a later run that finds no listing forgets nothing
        assert a.click()["status"] == "held", a.item()["source"]
        listing.update(RES10K={"package": "0805 (2012 Metric)", "desc": "RES 10K OHM 1% 1/8W 0805"})
        assert _pick(a, "spec:R_0805_2012Metric")["source"]["footprint"] == "spec:R_0805_2012Metric"


def test_a_pick_goes_onto_the_part_the_corrected_line_built():
    # never the picked land under the old line's symbol (or the other way round)
    with _corrected() as a:
        it = _pick(a, SOT23_LAND)
        assert it["status"] == "ready" and a.pins() == dict(RIGHT) and it["source"]["symbol"].endswith(URL2), _holds(it)
        assert a.ledger().head("XYZ99W")["built_from"]["datasheet"] == URL2 and a.ledger().proposal("XYZ99W") is None
        assert a.click()["status"] == "ready" and a.pins() == dict(RIGHT), _holds(a.item())
    with _corrected() as a:
        for again in (lambda: _pick(a, SOT23_LAND, approve=False), a.click):
            it = again()
            assert it["status"] == "held" and OLD_LINE in _holds(it) and a.pins() == dict(BJT_PINS), _holds(it)
            assert a.ledger().proposal("XYZ99W")["source"]["symbol"].endswith(URL2)
        CC.approve(a.out / "plan.json", ["XYZ99W"], who=CH.ANN, comment="checked")
        for again in (a.item, a.click):
            it = again()
            assert it["status"] == "ready" and a.pins() == dict(RIGHT) and it["source"]["footprint"] == SOT23_LAND, _holds(it)


def test_a_pick_that_fails_changes_nothing():
    def files(a):
        return {str(p): p.read_bytes() for p in sorted(a.out.rglob("*")) if p.is_file() and p.suffix != ".lock"}
    for hand in (False, True):
        with _corrected() as a:
            if hand:                                        # an edit by hand took the place of the part built from the new line
                it = a.item()
                AL.write_schlib(a.out / it["symbol"]["file"], [AL.ic_symbol(it["symbol"]["ref"], RB.PINS, footprint="SOT-23")])
                CG.publish_guard(a.out / "plan.json", [it], "kicad", log=lambda *x: None)
            was = files(a)
            try:
                _pick(a, SOT23_LAND if hand else SOT23_LAND + "-9")
                raise AssertionError("picked")
            except RS.ResolveError as e:
                assert hand and "an edit made by hand waits" in str(e) and "--refresh XYZ99W" in e.hint, e
            except (IOError, ValueError):
                assert not hand
            assert files(a) == was, [k for k in was if files(a).get(k) != was[k]]


def test_a_broken_build_record_is_named_with_the_way_out():
    for cut in (lambda t: "", lambda t: t[:len(t) // 2]):                    # emptied, cut short: a full disk, a sync tool
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
            a.click()
            assert _pick(a, SOT23_LAND)["status"] == "held" and a.read()["status"] == "ready", _holds(a.item())
            f, plan = a.out / "librarian_state.json", (a.out / "plan.json").read_bytes()
            f.write_text(cut(f.read_text(encoding="utf-8")), encoding="utf-8")
            for go in (a.click, lambda: _pick(a, BC847), lambda: D.estimate_plan(a.out / "plan.json", None),
                       lambda: D.fill_plan(a.out / "plan.json", None, log=lambda *x: None)):
                try:
                    go()
                except fsutil.StateError as e:
                    assert str(f) in str(e) and "delete it and run the BOM again (released parts stay as they are" in str(e), e
                else:
                    raise AssertionError("a broken record was read")
            assert (a.out / "plan.json").read_bytes() == plan
            f.unlink()                                                        # and what it says is so
            assert a.click()["status"] == "ready" and a.pins() == dict(BJT_PINS), _holds(a.item())
            assert a.item()["source"]["footprint"] == SOT23_LAND


def test_a_pick_on_a_released_part_is_not_mixed_with_another_waiting_change():
    pin3 = lambda a: FP.of_item(a.item(), a.out)["symbol"]["pins"]["3"]["type"]
    for approve in (True, False):
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
            a.click()
            a.read()
            was = pin3(a)
            a.answers(_output("SOT-23", BJT_PINS))
            a.run(refresh=[])                                # the BOM line as it was: another pin type waits, r1 stays ready
            it = _pick(a, SOT23_LAND, approve)
            assert it["status"] == "ready" and pin3(a) == was, _holds(it)
            if not approve:                                  # an assistant's pick waits; a person approves it
                assert it["change"]["state"] == "held" and it["source"]["footprint"].startswith("standard:"), it["source"]
                CC.approve(a.out / "plan.json", ["XYZ99W"], who=CH.ANN, comment="ok")
            for again in (a.item, a.click, a.click):
                it = again()
                assert it["status"] == "ready" and it["source"]["footprint"] == SOT23_LAND and pin3(a) == was, _holds(it)
                assert a.ledger().head("XYZ99W")["revision"] >= 2 and a.ledger().proposal("XYZ99W") is None


# ---------------------------------------------------------------- parts on one footprint file while a change of one of them waits
PADS1, PADS2 = (1.6, 0.7), (1.2, 0.5)                          # KiCad's SOT-23 as A7 was released on it, and as it is now
A7, B8 = (f"{q},1,{n},SOT-23,ACME,{n},,NPN transistor,https://maker.example/{n}.pdf\n" for q, n in (("Q1", "PARTA7"), ("Q2", "PARTB8")))
A7_CORRECTED = A7.replace("SOT-23", "SOT-223")


class Shelf:
    """A library built from KiCad's symbols and lands alone."""

    def __init__(self, d):
        self.d, self.plan = d, Path(d) / "out" / "plan.json"

    def kicad(self, pads, silk="0.12"):
        """KiCad's library while its SOT-23 has pads this big and silkscreen this wide."""
        t = re.sub(r'\(size [\d.]+ [\d.]+\)(?=\s*\(layers "F.Cu")', "(size {} {})".format(*pads), RK.gold("SOT-23"))
        t = re.sub(r'\(width [\d.]+\)(?=\s*\(type \w+\)\s*\)\s*\(layer "F.SilkS"\))', f"(width {silk})", t)
        return mock.patch.dict(TL.FOOTS, {SOT23_LAND[6:]: t, "Package_TO_SOT_SMD:SOT-223-3_TabPin2": RK.gold("SOT-223-3_TabPin2")})

    def run(self, bom, pads, silk="0.12", **k):
        """One run while KiCad's SOT-23 is that -> {part: item}."""
        package = {"PARTA7": "Package_TO_SOT_SMD:SOT-223-3_TabPin2"} if A7_CORRECTED in bom else {}
        syms = {f"Transistor_BJT:{n}": TL.ksym(n, "123", "Q", package.get(n, SOT23_LAND[6:]), f"https://maker.example/{n}.pdf", "NPN")
                for n in ("PARTA7", "PARTB8")}
        with self.kicad(pads, silk):
            return TL.run(self.d, TL.FakeHTTP(syms=syms), HEAD + bom, sources=["kicad"], **k)[0]

    def pads(self, it):
        pad = next(r for r in AL.read_pcblib(self.plan.parent / it["footprint"]["file"])[0]["records"] if r["type"] == "pad")
        return round(AL.to_mm(pad["w"]), 2), round(AL.to_mm(pad["h"]), 2)

    def ledger(self):
        return LG.Ledger(self.plan.parent)


@contextlib.contextmanager
def _shelf():
    with tempfile.TemporaryDirectory() as d:
        a = Shelf(d)
        assert a.run(A7, PADS1)["PARTA7"]["status"] == "ready"
        yield a


def test_a_new_part_never_stands_on_a_land_change_control_put_back():
    def later(a):                                                   # KiCad's land is another one now: A7's change waits
        a.run(A7, PADS2, refresh=["PARTA7"])

    def rejected(a):
        later(a)
        CC.reject(a.plan, ["PARTA7"], who=CH.ANN, comment="no")

    def taken_back(a):
        later(a)
        CC.approve(a.plan, ["PARTA7"], who=CH.ANN, comment="ok")
        CC.revert(a.plan, "PARTA7@1", who=CH.ANN, comment="back")
    for way, before, bom, refresh in (("the same run", None, A7 + B8, ["PARTA7"]), ("listed above it", None, B8 + A7, ["PARTA7"]),
                                      ("a later run", later, A7 + B8, None), ("rejected", rejected, A7 + B8, None),
                                      ("taken back", taken_back, A7 + B8, None), ("corrected", None, A7_CORRECTED + B8, None)):
        with _shelf() as a:
            if before:
                before(a)
            for again in (refresh, None):
                got = a.run(bom, PADS2, refresh=again)
                old, new = got["PARTA7"], got["PARTB8"]
                assert a.pads(old) == PADS1 and old["footprint"]["ref"] == "SOT-23", (way, a.pads(old))
                assert new["status"] == "ready" and a.pads(new) == PADS2, (way, a.pads(new), _holds(new))    # as it was built
    with _shelf() as a:                                             # the released land itself is still shared
        got = a.run(A7 + B8, PADS1, refresh=[])
        assert got["PARTB8"]["status"] == "ready" and got["PARTB8"]["footprint"]["file"] == got["PARTA7"]["footprint"]["file"]


def test_a_picked_land_is_not_shared_with_a_file_a_revert_put_back():
    with _shelf() as a:
        for pads, refresh in ((PADS1, None), (PADS2, [])):
            a.run(A7 + B8, pads, refresh=refresh)                   # both parts on one file, then both on KiCad's new land
        CC.approve(a.plan, ["PARTA7"], who=CH.ANN, comment="ok")
        CC.revert(a.plan, "PARTA7@1", who=CH.ANN, comment="back")   # and both back, the build record still says the new one
        with tempfile.TemporaryDirectory() as d, a.kicad(PADS2):
            RS.choose(a.plan, "PARTB8", "footprint", SOT23_LAND, src=RS.Sources(d, http=TL.FakeHTTP()), user=CH.ANN)
        old, new = json.loads(a.plan.read_text(encoding="utf-8"))
        assert (new["name"], new["status"], a.pads(new)) == ("PARTB8", "ready", PADS2), (a.pads(new), _holds(new))
        assert (old["name"], old["status"], a.pads(old)) == ("PARTA7", "ready", PADS1), (a.pads(old), _holds(old))


def test_a_part_built_on_a_shared_file_leaves_the_change_that_waits_there_alone():
    for silk in ("0.12", "0.2"):
        with _shelf() as a:
            a.run(A7_CORRECTED, PADS1)
            waits = a.ledger().proposal("PARTA7")
            assert waits["edited"] == "SOT-23 -> SOT-223" and "SOT-223" in waits["source"]["footprint"]
            other_text = B8.replace("NPN transistor", "NPN transistor 45 V")
            for b8, pads, refresh in ((B8, PADS1, None), (B8, PADS1, None), (other_text, PADS1, ["PARTB8"]), (B8, PADS2, ["PARTB8"])):
                got = a.run(A7_CORRECTED + b8, pads, silk, refresh=refresh)
                assert got["PARTA7"]["status"] == "held" and OLD_LINE in _holds(got["PARTA7"]), _holds(got["PARTA7"])
                assert a.ledger().proposal("PARTA7") == waits and a.ledger().head("PARTA7")["revision"] == 1
                assert got["PARTB8"]["status"] == "ready" and got["PARTB8"]["footprint"]["ref"] == "SOT-23", _holds(got["PARTB8"])
                assert a.pads(got["PARTB8"]) == PADS1
                if b8 is other_text and silk == "0.12":             # its own new text waits for nobody
                    assert a.ledger().head("PARTB8")["revision"] == 2 and not a.ledger().proposal("PARTB8")
            assert "size 1.6 x 0.7 -> 1.2 x 0.5 mm" in str(a.ledger().proposal("PARTB8")["changes"])     # asked, not lost


# ---------------------------------------------------------------- U1: a reversed diode is stopped under any footprint name
def _named(land, name):
    """KiCad's land as ecadlib keeps it: under the BOM's text or the part number."""
    return re.sub(r'^\((footprint|module) "?[^"\s]+"?', f'(footprint "{name}"', RK.gold(land), count=1)


def _pinmap(text, pins, sym="local:My:PART", land="", known=True):
    return [m for lvl, r, m in FR.check(text, filename="x.kicad_mod", symbol_pins=dict(zip("12", pins)), geometry=False,
                                        source={"symbol": sym, "footprint": land} if known else None)
            if r == "pinmap" and lvl == "error"]


KICAD_LANDS = (("Diode_SMD:D_SMA", ("K", "A")), ("Diode_SMD:D_SOD-123", ("Cathode", "Anode")),
               ("LED_SMD:LED_0603_1608Metric", ("K", "A")), ("Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal", ("K", "A")),
               ("Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A", ("+", "-")),
               ("Capacitor_THT:CP_Radial_D5.0mm_P2.00mm", ("+", "-")))


def test_a_reversed_part_is_held_whatever_name_the_footprint_got():
    for land, right in KICAD_LANDS:
        kind = land.split(":")[1]
        for name in (kind, "SMA (DO-214AC)", "SS310", "LEDC1608X80N"):
            for src in ("kicad:", "standard:"):
                t = _named(kind, name)
                assert _pinmap(t, right[::-1], land=src + land), (land, name)
                assert "backwards" in _pinmap(t, right[::-1], land=src + land)[0]
                assert not _pinmap(t, right, land=src + land), (land, name)
                assert not _pinmap(t, ("", ""), land=src + land)          # C_Polarized names no pin: + is pin 1
                assert not _pinmap(t, ("A1", "A2"), land=src + land)      # a TVS for both ways has no end
    odd = _named("D_SOD-123", "SOD-123W")                                 # a diode land KiCad does not call D_
    assert _pinmap(odd, ("A", "K"), land="kicad:Diode_SMD:Nexperia_CFP3_SOD-123W")
    assert not _pinmap(odd, ("K", "A"), land="kicad:Diode_SMD:Nexperia_CFP3_SOD-123W")


def test_a_land_that_marks_no_end_holds_a_part_with_two_named_ends():
    plain, chip = _named("R_0603_1608Metric", "PART"), "standard:Resistor_SMD:R_0603_1608Metric"
    for pins in (("K", "A"), ("A", "K"), ("+", "-"), ("-", "+")):
        assert "nothing says which end of this footprint pad 1 is" in _pinmap(plain, pins, land=chip)[0], pins
        assert _pinmap(plain, pins, "kicad:Device:LED", "easyeda:C2286")   # a land and a symbol nobody paired
        assert _pinmap(plain, pins, "datasheet:u", "datasheet:u")          # a read's land with no polarity mark drawn
        assert not _pinmap(plain, pins, "easyeda:C2286", "easyeda:C2286")  # one component's own pair
        assert not _pinmap(plain, pins, "local:My:LED", "local:My:LED")    # the user's own pair
        assert not _pinmap(plain, pins, "datasheet:u", "standard:Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical")   # numbered leads
        assert not _pinmap(plain, pins, known=False)                       # `ecadlib footprint check FILE`: no source known
    for pins in (("", ""), ("~", "~"), ("1", "2"), ("A1", "A2")):          # a resistor, a fuse, a two-way TVS
        assert not _pinmap(plain, pins, land=chip), pins


def test_a_pin_name_is_read_by_its_leading_word_and_its_sign():
    sma, res = _named("D_SMA", "SMA (DO-214AC)"), _named("R_0603_1608Metric", "PART")
    for a, k in (("A1", "K1"), ("A", "CAT"), ("AN", "KA"), ("A", "K@1"), ("+A", "-K"), ("A(+)", "K(-)"), ("+/A", "-/K"), ("A_", "K_"),
                 ("Anode (A)", "Cathode (K)"), ("BAT+", "BAT-"), ("C+", "C-"), ("POS", "NEG"), ("+", "?"),       # "?": a SchLib's
                 ("A", ""), ("ANODE", "2"), ("", "K"), ("A", "NC"), ("N.C.", "K"), ("+", "~")):    # printed minus; one name alone
        assert "backwards" in _pinmap(sma, (a, k), land="kicad:Diode_SMD:D_SMA")[0], (a, k)
        assert not _pinmap(sma, (k, a), land="kicad:Diode_SMD:D_SMA"), (k, a)
        assert "nothing says which end" in _pinmap(res, (k, a), land="easyeda:C1")[0], (k, a)
    for pins in (("VIN", "VOUT"), ("A1", "A2"), ("P1", "P2"), ("A", "B"), ("C", "E"), ("L", "N"), ("I/O", "GND"), ("COM", "NC"), ("N", ""),
                 ("ANT", "GND"), ("Pin_1", "Pin_2"), ("In", "Ext"), ("", "")):                 # names that say no end
        for p in (pins, pins[::-1]):
            assert not _pinmap(sma, p, land="kicad:Diode_SMD:D_SMA") and not _pinmap(res, p, land="easyeda:C1"), p


def test_kicads_nonpolar_can_land_has_its_plus_end_at_pad_1():
    """Its outline has the can's two cut corners at pad 1, as every CP_Elec_ land has them beside the +."""
    can = "kicad:Capacitor_SMD:C_Elec_5x5.4"
    for name in ("C_Elec_5x5.4", "EEE-1EA100SR"):
        assert not _pinmap(_named("R_0603_1608Metric", name), ("", ""), "kicad:Device:C_Polarized", can)
        assert not _pinmap(_named("R_0603_1608Metric", name), ("+", "-"), land=can)
        assert "capacitor would be placed backwards" in _pinmap(_named("R_0603_1608Metric", name), ("-", "+"), land=can)[0]


def test_a_two_lead_power_land_does_not_say_which_lead_is_the_cathode():
    for land in ("TO-220-2_Vertical", "TO-220F-2_Vertical", "TO-247-2_Vertical"):
        for pins in (("K", "A"), ("A", "K")):
            text = _named("R_0603_1608Metric", land)
            for src in ("kicad:", "standard:"):
                assert "nothing says which end" in _pinmap(text, pins, land=f"{src}Package_TO_SOT_THT:{land}")[0], (land, pins)
            assert not _pinmap(text, pins, "easyeda:C1", "easyeda:C1")        # one component's own pair
        assert not _pinmap(text, ("", ""), land=f"kicad:Package_TO_SOT_THT:{land}")                 # a TO-220 resistor
    for land in ("Package_TO_SOT_THT:TO-92-2", "Package_TO_SOT_SMD:SOT-23", "TerminalBlock_Phoenix:X_1x02", "Connector_JST:JST_XH_1x02"):
        assert not _pinmap(_named("R_0603_1608Metric", "X"), ("+", "-"), land="kicad:" + land), land     # leads with numbers


def test_kicads_own_symbol_on_the_land_it_names_is_not_asked_which_end_pad_1_is():
    """A photodiode: K and A, on a land with no mark that KiCad drew for it. Whoever names the land (the symbol, the BOM)."""
    ref, name = "OptoDevice:Osram_DIL2_4.3x4.65mm_P5.08mm", "PD43"
    sym = TL.ksym(name, "12", "D", ref, "https://example.com/pd43.pdf", "Photodiode").replace('"P1"', '"K"').replace('"P2"', '"A"')
    land = {ref: _named("R_0603_1608Metric", ref.split(":")[1])}
    for cell in ("", ref):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(TL.FOOTS, land):
            http = TL.FakeHTTP(syms={f"Sensor_Optical:{name}": sym, "Sensor_Optical:PD44": sym.replace(name, "PD44").replace(ref, "")})
            bom = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description,Datasheet\n" \
                  f"D1,1,{name},{cell},ACME,{name},Photodiode,https://example.com/pd43.pdf\n"
            it = TL.run(d, http, bom, sources=["kicad"])[0][name]
            assert it["status"] == "ready" and it["source"]["footprint"] == f"kicad:{ref}", (cell, _holds(it))
            plan, src = Path(d) / "out/plan.json", RS.Sources(d, http=http)
            for sid, pins, status in ((f"Sensor_Optical:{name}", {"1": "2", "2": "1"}, "held"), ("Sensor_Optical:PD44", None, "held")):
                RS.choose(plan, name, "symbol", f"kicad:{sid}", src=src, user=CH.ANN, pin_map=pins)      # no longer that pair
                it = json.loads(plan.read_text(encoding="utf-8"))[0]
                assert "nothing says which end of this footprint pad 1 is" in _holds(it), (cell, sid, _holds(it))


def test_a_plan_with_no_source_is_not_asked_for_a_polarity_mark():
    """`altium365 plan` on a person's own folder: both halves are theirs, made for one another, and it records no source."""
    with tempfile.TemporaryDirectory() as d:
        item = RG.make(d, kmod=_named("D_SOD-123", "SOD-123"), fp_name="SOD-123")
        AL.write_schlib(Path(d) / item["symbol"]["file"], [AL.ic_symbol(
            item["symbol"]["ref"], [{"num": n, "name": e, "type": "passive", "side": "left"} for n, e in (("1", "K"), ("2", "A"))],
            footprint="SOD-123")])
        said = lambda source: [m for _, m in RC.check_item(dict(item, source=source), d)[0] if "pinmap" in m]
        assert not said({}) and not said(None)
        assert not said({"symbol": "kicad:Diode:B130LAW", "footprint": "standard:Diode_SMD:D_SOD-123"})
        assert "nothing says which end" in said({"symbol": "kicad:Diode:B130LAW", "footprint": "easyeda:C1"})[0]


def test_the_polarity_text_a_land_prints_is_read():
    def printed(*marks):
        x = "".join(f'(fp_text user "{t}" (at {x} 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))' for t, x in marks)
        t = _named("R_0603_1608Metric", "PART").rstrip()
        return t[:-1] + x + ")"
    xt = "kicad:Connector_AMASS:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal"   # KiCad's XT60: - at pad 1, + at pad 2
    assert not _pinmap(printed(("-", -2), ("+", 2)), ("-", "+"), land=xt)
    assert "prints the other end's mark" in _pinmap(printed(("-", -2), ("+", 2)), ("+", "-"), land=xt)[0]
    assert not _pinmap(printed(("K", -2)), ("K", "A"), "datasheet:u", "easyeda:C1")
    assert _pinmap(printed(("K", -2)), ("A", "K"), "datasheet:u", "easyeda:C1")
    assert "nothing says" in _pinmap(printed(("+", 0)), ("+", "-"), "datasheet:u", "easyeda:C1")[0]     # over the middle


@lite
def test_a_users_reversed_diode_symbol_on_the_sma_land_is_held(tmp_path, monkeypatch):
    # the BOM calls the package "SMA (DO-214AC)", a listing confirms it, the user's own symbol has the anode on pin 1
    fx = "(effects (font (size 1.27 1.27)))"
    for pins, cell, status in ((("A", "K"), "SMA (DO-214AC)", "held"), (("K", "A"), "SMA (DO-214AC)", "ready"),
                               (("A", "K"), "D_SMA", "held"), (("K", "A"), "D_SMA", "ready")):
        d = tmp_path / f"{pins[0]}{cell[:5]}".replace(" ", "")
        (d / "My").mkdir(parents=True)
        pin = "".join(f'(pin passive line (at {x} 0 {r}) (length 2.54) (name "{n}" {fx}) (number "{k}" {fx}))'
                      for n, k, x, r in zip(pins, (1, 2), (-3.81, 3.81), (0, 180)))
        prop = " ".join(f'(property "{k}" "{v}" (at 0 0 0) {fx})' for k, v in
                        (("Reference", "D"), ("Value", "SS310"), ("Footprint", ""), ("Datasheet", ""), ("Description", "Schottky diode")))
        (d / "My/My.kicad_sym").write_text(
            f'(kicad_symbol_lib (version 20231120) (generator "kicad_symbol_editor") (symbol "SS310" (in_bom yes) (on_board yes) '
            f'{prop} (symbol "SS310_1_1" {pin})))\n', encoding="utf-8")
        (d / "bom.csv").write_text(HEAD + f'D1,1,SS310,{cell},MDD,SS310,,"Schottky diode 100V 3A",\n', encoding="utf-8")
        listing = {"SS310": {"package": "SMA(DO-214AC)", "desc": "100V 3A Schottky Diodes SMA(DO-214AC)", "maker": "MDD"}}
        with mock.patch.object(PL, "select", lambda *a, **k: [_search(listing)]):
            it = L.run(d / "bom.csv", out=d / "out", libs=[str(d / "My")], sources=["standard"], providers=["digikey"],
                       offline=True, cache=d / "cache", rules={}, log=lambda *a, **k: None)[0]
        assert it["source"]["footprint"] == "standard:Diode_SMD:D_SMA" and it["source"]["symbol"] == "local:My:SS310", it["source"]
        assert it["status"] == status, (pins, cell, _holds(it))
        assert ("pinmap: the symbol puts the anode on pin 1" in _holds(it)) == (status == "held"), _holds(it)


# ---------------------------------------------------------------- REL-11: a footprint edit settles only what it changed
def _body(side):
    """The buck's reads (both alike) with a body of `side` mm: its name says 3 x 3."""
    r = {"min": side - 0.1, "nom": side, "max": side + 0.1}
    first = TC.first()
    for k in ("body_length", "body_width"):
        first["package"][k].update(r)
    d = lambda label: {"label": label, "unit": "mm", "page": 1, "figure": "outline", **r}
    return first, TC.check_answer(body_length=d("D"), body_width=d("E"))


def test_a_saved_edit_that_was_skipped_or_says_nothing_about_it_leaves_the_reads_hold():
    vqfn = BUCK.replace("QFN-16", "VQFN-16")
    old, net = {"rename": {"T": "1"}, "by": "olly", "at": "2026-11-20"}, {"same_net": [["1", "2"]], "by": "olly", "at": "2026-11-20",
                                                                                 "read": {"pads": [], "pins": {}}}
    for side, edit, built, said in ((4.5, None, False, ""), (4.5, old, False, ""), (4.5, net, True, "too far apart to build from"),
                                    (3.0, None, True, ""), (3.0, old, True, "")):
        first, second = _body(side)
        with app(vqfn, BUCK_PDF, first, VQFN, second) as a:
            a.click()
            if edit:
                (a.out / FE.FILE).write_text(json.dumps({"XYZ500PW": edit}), encoding="utf-8")
            it = a.read()
            assert bool(it["footprint"]["file"]) == built, (side, edit, it["librarian"]["tried"])
            assert it["status"] == ("ready" if side == 3.0 else "held"), (side, edit, _holds(it))
            assert ("the saved footprint edit does not settle" in _holds(it)) == bool(said) and said in _holds(it), _holds(it)


def test_only_an_edit_that_was_made_settles_a_check():
    res = {"spec": {"package_type": "custom"}, "sidecar": {}, "needs_review": [
        "pad_table: no pad numbered 1 (pads T, 2, 3)", "self-check: name says body 3x3 mm, the drawing gives 4.5x4.5 mm: too far apart to "
        "build from (another row of the table, or a unit?)", "drill 0.1 mm is implausible: a hole under 0.2 mm"]}
    assert not FE.applied([]) and not FE.applied(["footprint edited: rename skipped, no such pad: T -> 1 (olly, 2026)"])
    assert FE.applied(["footprint edited: rename skipped, no such pad: X -> 9", "footprint edited: pads renamed by hand: T -> 1"])
    assert [x[:10] for x in FE.left_open({"rename": {"T": "1"}}, res)] == ["self-check", "drill 0.1 "]
    assert [x[:10] for x in FE.left_open({"hole": 1.5}, res)] == ["self-check"]
