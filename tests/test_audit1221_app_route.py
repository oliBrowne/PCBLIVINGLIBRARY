"""Audit 2026-12-21, group app-route: a check must not depend on which way the part was made (REL-1, REL-4, U1, REL-11).
Real App class, real librarian, real datasheet reader, real change control; only the network is faked.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1221_app_route"""
import contextlib, json, os, tempfile
from pathlib import Path
from unittest import mock

import requests

from ecadlib import datasheet as D, librarian as L, plugins as PL, providers as P, stdparts as SP, userconfig as UC
from ecadlib.app import Workspace
from tests import test_crosscheck as TC, test_datasheet as TD, test_datasheet_batch as TB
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
    """A part search that answers as DigiKey does: {mpn: {"package", "desc", "maker"}}; any other number is not found."""
    class Fake(P.Provider):
        name, auth, env, official = "digikey", "none", (), True

        def lookup(self, line):
            g, m = listings.get((line.get("mpn") or "").strip()), (line.get("mpn") or "").strip()
            return P.SourceResult(self.name, found=False, mpn=m) if g is None else \
                P.SourceResult(self.name, found=True, mpn=m, manufacturer=g.get("maker", "ACME"), package=g["package"],
                               extra={"description": g["desc"]})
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


@contextlib.contextmanager
def app(line, pdf, first, listings=None, second=None):
    listings = {} if listings is None else listings
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env["ECADLIB_HOME"] = str(Path(d) / "home")
        api = TC.API(lambda kind, m, b: first if kind == "read" else (second or _second(first)))
        with mock.patch.dict(os.environ, env, clear=True), TB.patched(api), \
                mock.patch.object(requests.Session, "request", side_effect=requests.exceptions.ProxyError("no network")), \
                mock.patch.object(PL, "select", lambda *a, **k: [_search(listings)]):
            UC.set_key("ANTHROPIC_API_KEY", TB.KEY)
            ws = Workspace(str(Path(d) / "ws"), [], providers=["digikey"])
            D.PdfStore(ws.root / "http_cache", TB.PdfHTTP({URL: pdf}), offline=False).fetch(URL)
            yield App(ws, line, listings)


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
    listing["XYZ500PW"] = {"package": "16-VFQFN Exposed Pad", "desc": "IC REG BUCK 3A 16VQFN"}       # the package read
    with app(BUCK, BUCK_PDF, TC.first(), listing, TC.check_answer()) as a:
        a.click()
        it = a.read()
        assert it["status"] == "ready" and str(it["source"]["footprint"]).startswith("datasheet:"), _holds(it)


def test_a_state_an_older_ecadlib_saved_is_held_or_released_by_what_it_kept():
    # an upgrade between the two clicks: librarian_state.json has no line and no row
    for listings, status in (({}, "held"), (SOT23, "ready")):
        with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), listings) as a:
            a.click()
            assert a.state()["given"]["line"]["footprint"] == "SOT-23"
            a.state(lambda st: st.pop("given"))
            it = a.read()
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
    # the row's own links are not passed on: estimate_plan priced the links the plan has
    seen = []
    was = L.Run.src_datasheet

    def src(self, st, item, ln, row, *a):
        seen.append((D.datasheet_urls(item, ln, row, st["found"]), row.get("src_package")))
        return was(self, st, item, ln, row, *a)
    with app(BJT, BJT_PDF, _read("SOT-23", BJT_PINS), SOT23) as a:
        a.click()
        a.state(lambda st: st["given"]["row"].update(src_datasheet="https://other.example/x.pdf", lcsc="C123",
                                                     src_datasheet_more="https://other.example/y.pdf"))
        with mock.patch.object(L.Run, "src_datasheet", src):
            a.read()
    assert [u for u, _ in seen[0][0]] == [URL] and seen[0][1] == SOT23["XYZ99W"]["package"], seen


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
