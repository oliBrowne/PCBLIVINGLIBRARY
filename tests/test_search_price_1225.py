"""The price shown before "Read with AI" counts what the yes buys (for the version after 0.4.2): also the web searches Claude makes
for the parts with no datasheet, and the reads of what they find.

Up to 0.4.2 a list with one linked datasheet and nine parts without one was priced as one read, and a list without any link had no
price, so nothing could be bought for it. Nothing is sent anywhere: a pretend API answers. python3 -m tests.test_search_price_1225"""
import contextlib
import io
import json
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

import requests

from ecadlib import (ai_cost as AC, bom_triage as BT, datasheet as D, ds_search as WS, mcp_server as MS, messages as M, rules as RU,
                     userconfig as UC)
from ecadlib.app import Workspace
from tests import test_datasheet as TD, test_datasheet_batch as TB
from tests.test_ds_search import _answer
from tests.test_paid_searches_and_private_links_1224 import CLAUDE, KEY, MIXED, NOT_CLAUDE

SHEET, FOUND = "https://example.com/ds.pdf", "https://maker.example/{}.pdf"
HEAD = "Designator,MPN,Footprint,Datasheet\n"
LINKED, SECOND, THIRD = f"U1,QX1001Z,SOIC-8,{SHEET}\n", "U2,QX1002Z,SOIC-8,\n", "U3,QX1003Z,SOIC-8,\n"
ONE_READ = '[datasheet]\ncross_check = "off"\npin_drawing_check = "off"\npad_drawing_check = "off"\nweb_search = true\n'


class Api(TB.FakeAPI):
    """Claude: a web search for a part finds `links` for it (none: it found nothing), a read gets the same good answer."""

    def __init__(self, links=()):
        super().__init__(tokens=20000)
        self.links, self.searched = dict(links), []

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        if not (json or {}).get("tools"):
            return super().post(url, headers, json, timeout)
        part = re.search(r"electronic part (\w+)", json["messages"][0]["content"])[1]
        self.searched.append(part)
        self.calls.append(("POST", "search", headers, json))
        return TB.R(200, dict(_answer(self.links.get(part, [])), model=json["model"]))

    def reads(self):
        return [c[3]["messages"][0]["content"][1]["text"].split("\n")[0].split(": ", 1)[1] for c in self.of("/v1/messages")]


def sheet(part, pages):
    """A real PDF of so many pages that names the part."""
    return TB.pdf_with([f"{part} package outline drawing and pin configuration, page {i + 1}" for i in range(pages)])


@contextlib.contextmanager
def page(lines, settings=CLAUDE + ONE_READ, api=None, pdfs=None, key=KEY):
    """The ecadlib page on a workspace with these settings and lines. No site answers; pdfs {url: bytes} were downloaded before."""
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env["ECADLIB_HOME"] = str(Path(d) / "home")
        env.pop("ECADLIB_NO_WEB_SEARCH", None)
        api = api or Api()
        down = mock.patch.object(requests.Session, "request", side_effect=requests.exceptions.ProxyError("no network"))
        with mock.patch.dict(os.environ, env, clear=True), TB.patched(api), down, mock.patch("time.sleep"):
            for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY") if key else ():
                UC.set_key(name, key)
            ws = Workspace(str(Path(d) / "ws"), [], providers=["digikey"])
            ws.save_rules(settings, overwrite=True)
            store = D.PdfStore(ws.root / "http_cache", TB.PdfHTTP(pdfs or {SHEET: sheet("QX1001Z", 4)}), offline=False)
            for url in store.http.pdfs:
                store.fetch(url)
            yield ws, ws.save_upload("bom.csv", (HEAD + lines).encode()), api


def price(ws, bom):
    return ws.librarian_run(bom, ai=False)["ai"]


def row(r, part):
    return next(x for x in r["review"] if x["part"] == part)


def reader(d, settings=CLAUDE + ONE_READ, http=None, client=None, **kw):
    f = Path(d) / "ecadlib.toml"
    f.write_text(settings, encoding="utf-8")
    kw = {"key": KEY, "estimate": True, **kw}
    rd = D.Reader(Path(d) / "out", Path(d) / "cache", rules=RU.load(f), http=http or TB.PdfHTTP({}), client=client,
                  log=lambda *a: None, sleep=lambda s: None, handoff=False, **kw)
    rd.count_tokens = False
    return rd


# ---------------------------------------------------------------- the price
def test_the_price_counts_the_parts_whose_datasheet_a_search_has_to_find():
    with page(LINKED) as (ws, bom, api):
        one = price(ws, bom)
        assert one["parts"] == 1 and one["searches"] == [] and "search" not in one["text"], one
    with page(LINKED + SECOND + THIRD) as (ws, bom, api):
        q = price(ws, bom)
        assert q["names"] == ["QX1001Z", "QX1002Z", "QX1003Z"] and q["parts"] == 3 and q["searches"] == ["QX1002Z", "QX1003Z"], q
        assert q["text"].startswith("3 parts need the datasheet read by AI, 2 of them after a web search for it (claude-opus-5-6 at "
                                    "api.anthropic.com): about $"), q["text"]
        assert q["usd"] > one["usd"] * 3 and q["usd_max"] > one["usd_max"] + 2 * WS.estimate(WS.DEFAULT_MODEL), (one, q)
        assert not api.calls, "a price sends nothing"
        again = ws.ai_quote(bom)                                         # the second look at the same plan says the same
        assert {k: again[k] for k in ("names", "searches", "usd", "usd_max", "text")} == {k: q[k] for k in
                                                                                          ("names", "searches", "usd", "usd_max", "text")}


def test_a_datasheet_nobody_has_seen_is_priced_like_one_of_30_pages():
    with tempfile.TemporaryDirectory() as d:
        known = reader(d, http=TB.PdfHTTP({SHEET: sheet("QX1001Z", D.URL_PAGES)}))
        a = known.estimate([known.job("QX1001Z", [(SHEET, "BOM")], "SOIC-8")])
        b = known.estimate([known.job("QX1002Z", [], "SOIC-8")])
        about, most = WS.typical(WS.DEFAULT_MODEL), WS.estimate(WS.DEFAULT_MODEL)
        for k, more in (("usd", about), ("usd_max", most), ("usd_max_route", most)):
            assert abs(b[k] - a[k] - more) < 0.01, (k, a[k], b[k], more)
        assert 0.02 < about < 0.035 and about < most                     # (2.2 to 3.5 cents each in the paid run of 2026-12-21)
        assert b["searches"] == ["QX1002Z"] and a["searches"] == [] and abs(b["searches_usd"] - about) < 1e-6
        assert not b["rows"][0]["pages_total"], "nobody knows how many pages it has"


def test_a_list_without_any_link_has_a_price_and_can_be_read():
    api = Api({p: [FOUND.format(p)] for p in ("QX1002Z", "QX1003Z")})
    with page(SECOND + THIRD, api=api, pdfs={FOUND.format(p): sheet(p, 9) for p in ("QX1002Z", "QX1003Z")}) as (ws, bom, api):
        q = price(ws, bom)
        assert q["text"].startswith("2 parts need the datasheet read by AI, after a web search for it (claude-opus-5-6 at "), q
        assert not api.calls
        try:
            ws.ai_read(bom, over_limit_ok=True)                          # no yes: nothing is bought
            raise AssertionError("bought without a yes")
        except ValueError as e:
            assert "approve the cost first" in str(e) and not api.calls, e
        r = ws.ai_read(bom, approved_usd=q["approve_usd"], over_limit_ok=True)
        assert api.searched == ["QX1002Z", "QX1003Z"] and set(api.reads()) == {"QX1002Z", "QX1003Z"}, (api.searched, api.reads())
        for part in ("QX1002Z", "QX1003Z"):
            assert row(r, part)["symbol_from"] == "datasheet:" + FOUND.format(part), row(r, part)
        assert 0 < r["ai_cost"]["actual_usd"] <= q["usd_max"], r["ai_cost"]


def test_one_part_reads_well():
    with page(SECOND) as (ws, bom, api):
        assert price(ws, bom)["text"].startswith("1 part needs the datasheet read by AI, after a web search for it (claude-")
    q = {"parts": 5, "looks": ["A", "B"], "searches": ["C"], "model": "claude-opus-5-6", "host": "", "key_set": True, "price_known": True,
         "usd": 1.0, "usd_max": 2.0, "cross_check": False, "over_limit": False}
    assert AC.text(q) == ("3 parts need the datasheet read by AI, 1 of them after a web search for it, and 2 finished footprints can be "
                          "compared with the maker's drawing (claude-opus-5-6): about $1.00, at most $2.00.")


# ---------------------------------------------------------------- no search will be made: none is priced
def test_a_run_that_makes_no_search_prices_none():
    off = {**{who: s + ("" if "[datasheet]" in s else "[datasheet]\n") + ONE_READ.split("\n", 1)[1] for who, s in NOT_CLAUDE.items()},
           "turned off": CLAUDE + ONE_READ.replace("web_search = true", "web_search = false"),
           "no search allowed": CLAUDE + ONE_READ + "web_search_max_uses = 0\n",
           "a search model nobody knows the price of": CLAUDE + ONE_READ + 'web_search_model = "claude-next"\n',
           "only an assistant reads": CLAUDE + ONE_READ + 'reader = "assistant"\n'}
    for who, settings in off.items():
        with page(LINKED + SECOND, settings) as (ws, bom, api):
            q = price(ws, bom)
            assert not api.searched and not api.of("/v1/messages") and (q is None or q["searches"] == [] and q["names"] == ["QX1001Z"] and "search" not in q["text"]), (who, q)
        with page(SECOND, settings) as (ws, bom, api):
            assert price(ws, bom) is None, who
    with page(LINKED + SECOND, key=None) as (ws, bom, api):              # no key: as before, and no search is promised
        q = price(ws, bom)
        assert not q["key_set"] and q["parts"] == 1 and q["searches"] == [] and "No API key" in q["text"], q


def test_a_route_that_reads_the_easy_parts_here_searches_with_claude():
    settings = MIXED + ONE_READ.split("\n", 1)[1]
    with page(SECOND, settings) as (ws, bom, api):
        q = price(ws, bom)
        assert q["searches"] == ["QX1002Z"] and q["usd"] > 0, q          # the read is free, the search is not
        with mock.patch.object(D.Reader, "_claude_key", lambda self, model=None: None):    # ... and without Claude's key there is none
            assert ws.ai_quote(bom) is None


def test_a_search_that_found_nothing_is_not_priced_again():
    with page(LINKED + SECOND) as (ws, bom, api):
        q = price(ws, bom)
        assert q["searches"] == ["QX1002Z"]
        ws.ai_read(bom, approved_usd=q["approve_usd"], over_limit_ok=True)
        assert api.searched == ["QX1002Z"]
        assert price(ws, bom) is None and ws.ai_quote(bom) is None, "it was asked for a moment ago and found nothing"
        assert api.searched == ["QX1002Z"]


def test_the_look_at_the_pinout_drawing_is_in_the_price():
    """A PDF that only draws its pins is looked at once more. The paid run of 2026-12-21 (Claude Sonnet 5.6) made 20 such looks for its 87 read
    parts, 3.0 cents each and 5.6 at most; no price said so."""
    one, two = [{"part": "A", "model": "claude-sonnet-5-6", "input_tokens": 30000}], [{"part": p, "model": "claude-opus-5-6", "input_tokens": 9} for p in "AB"]
    about, most = AC.pinout_cost(one, {})
    assert 0 < about - 20 / 87 * 0.0302 < 0.0025 and 0.0561 < most < 0.5, (about, most)
    assert abs(AC.pinout_cost(two, {})[0] - 4 * about) < 1e-6            # (Opus: twice the price)
    assert AC.pinout_cost(one, {"pin_drawing_check": "off"}) == (0.0, 0.0)
    assert AC.pinout_cost([{"model": "claude-unpriced-9"}], {}) is None
    est = {"rows": one, "usd": .3, "usd_max": .9}
    q = lambda **k: AC.quote(est, {"datasheet": {"ask_above_usd": 9, **k}})
    on, off = q(), q(pin_drawing_check="off")
    assert abs(on["usd"] - off["usd"] - about) < 1e-3 and abs(on["usd_max"] - off["usd_max"] - most) < 1e-3
    said = "(with the cross-check's second read, a look at the pad drawing and one at the pinout drawing if the PDF has no pin table)."
    assert on["text"].endswith(said), on["text"]
    assert off["text"].endswith("(with the cross-check's second read and a look at the pad drawing)."), off["text"]
    only = q(cross_check="off", pad_drawing_check="off")["text"]
    assert only.endswith("(with a look at the pinout drawing if the PDF has no pin table)."), only
    assert q(cross_check="off", pad_drawing_check="off", pin_drawing_check="off")["usd"] == .3


# ---------------------------------------------------------------- a line without a part number
NAMES = "Designator,Value,Footprint,Datasheet\n"
NO_NUMBER = ("D3,,DIODE-X1,\nX1,LOGO,Logo-Back-3.5mm,\nJ4,Conn_01x04_Male,MY-HEADER,\nR7,\"66.5k,1%\",MY-RES,\nC9,22uF25V,MY-CAP,\n"
             "SJ2,SolderJumper,Small Jumper,\nY1,16Mhz,RESONATOR-PTH,\nS1,S1,SWITCH-T8014,\n")


def test_a_name_that_is_no_part_number_is_not_searched_for():
    """On 83 real lists 892 of the 1,564 searches asked Claude for the likes of "D3", "LOGO" and "RES-0603-10K" (2.5 cents each)."""
    with page("", api=Api()) as (ws, _, api):
        bom = ws.save_upload("names.csv", (NAMES + NO_NUMBER).encode())
        assert price(ws, bom) is None, ws.ai_quote(bom)
        bom = ws.save_upload("one.csv", (NAMES + NO_NUMBER + "U8,TMP9117 0x48,MY-SOT,\n").encode())
        q = price(ws, bom)
        [name] = q["searches"]                                            # its Value holds a number beside an address
        assert name.startswith("TMP9117") and q["names"] == [name], q
        ws.ai_read(bom, approved_usd=q["approve_usd"], over_limit_ok=True)
        assert [x[:7] for x in api.searched] == ["TMP9117"], api.searched  # the run asks for what was priced, and no more
        held = row(ws.librarian_run(bom, ai=False), "LOGO")
        assert "datasheet: no datasheet URL known; web search: not searched: the line has no part number" in held["tried"], held
        assert "Add the part number or a link to its datasheet to the BOM line" in str(held["says"]), held["says"]


def test_a_datasheet_an_earlier_search_found_for_a_name_is_used_again():
    """0.4.1 and 0.4.2 searched for such lines: a part a person released from what was found is still built from it."""
    link = FOUND.format("LOGO")
    with page("", api=Api(), pdfs={link: sheet("LOGO", 4)}) as (ws, _, api):
        bom = ws.save_upload("names.csv", (NAMES + NO_NUMBER).encode())
        assert price(ws, bom) is None
        [found] = [p.parent for p in ws.root.rglob("librarian_state.json")] or [None]
        WS.Found(found / "datasheet").put("LOGO", link)
        q = price(ws, bom)
        assert q["names"] == ["LOGO"] and q["searches"] == [], q
        ws.ai_read(bom, approved_usd=q["approve_usd"], over_limit_ok=True)
        assert api.reads() == ["LOGO"] and api.searched == [], (api.reads(), api.searched)
    for estimate in (True, False):                    # its link is dead by now: nothing is bought, and it is not forgotten
        with tempfile.TemporaryDirectory() as d:
            rd = reader(d, http=TB.PdfHTTP({link: 404}), client=Api(), estimate=estimate)
            WS.Found(rd.dir).put("LOGO", link)
            try:
                rd.job("LOGO", [], None, find=False)
            except D.DatasheetError as e:
                assert "not searched: the line has no part number" in str(e) or estimate, str(e)
            else:
                raise AssertionError("no datasheet, but a job")
            assert WS.Found(rd.dir).get("LOGO") == link


def test_a_link_of_a_line_without_a_part_number_is_read():
    with page("", api=Api(), pdfs={SHEET: sheet("LOGO", 4)}) as (ws, _, api):
        bom = ws.save_upload("names.csv", (NAMES + f"X1,LOGO,Logo-Back-3.5mm,{SHEET}\nX2,LOGO2,Logo-3.5mm,https://gone.example/a.pdf\n").encode())
        q = price(ws, bom)
        assert len(q["names"]) == 2 and q["searches"] == [], q


def test_which_values_hold_a_part_number():
    for v in ("STM32F103C8T6", "STM32G071GBUx", "TMP117 0x48", "LM317_TO-220", "MCP1700-3302E_SOT23", "NA(TLV431BSN1T1G(SOT23-3))",
              "SN74ALVC244PWR(TSSOP-20)", "B2B-XH-A_LF__SN_", "SRP5030TA-100M, 10uH", "TL1105LF160Q or TL1105F160Q", "1N4148W T4"):
        assert BT.number_in(v), v
    # makers of connectors, switches and fuses number their parts with digits alone (23 of the 915 names left out on 83 real lists)
    digits = ("1757242", "0395311004", "1571610-2", "5-104068-1", "61729-1011BLF", "Molex 15-24-4441", "Molex 1050270001", "20021121-00010C4LF",
              "Littlefuse 0437007.WR 7A 35V Fast Blow", "MOLEX 47018-2000 female")
    for v in digits:
        assert BT.number_in(v) and BT.number_in(v, {"J"}), v
    for v in ("1200805", "2000805", "10000000"):                           # 120 ohm 0805 typed as one word; 10 Mohm
        assert not BT.number_in(v, {"R"}) and not BT.number_in(v, {"C", "R"}), v
    for v in ("", None, "D3", "LOGO", "GREEN", "10k", "66.5k,1%", "22uF25V", "100nF50VX7R0603", "4.7uF/LowESR", "16Mhz", "600Ohm@100MHz", "3.3V",
              "Conn_01x04_Male", "HEADER_MALE_1X1", "Raspberry Pi 4", "Zener 5.1V", "Schottky 2A 40V SOD-123F", "DIP-40 round-pin socket",
              "Box 12x8x2", "TestPoint", "SOT-23", "0603", "Jumper_3_Open", "should be 10k potentiometer", "CONN HEADER R/A 4POS 2.54MM",
              "7400", "3.7V 2000mAh LiPo", "100,000,000", "1000.0000", "5013"):
        assert not BT.number_in(v), v


# ---------------------------------------------------------------- what is known already counts
def test_a_datasheet_an_earlier_search_found_is_read_at_its_own_size():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, http=TB.PdfHTTP({FOUND.format("QX1002Z"): sheet("QX1002Z", 3)}))
        WS.Found(rd.dir).put("QX1002Z", FOUND.format("QX1002Z"))
        job = rd.job("QX1002Z", [], "SOIC-8")
        est = rd.estimate([job])
        assert job["data"] and est["searches"] == [] and est["rows"][0]["pages_total"] == 3, est
        # its link is dead by now: a new search is priced, and nothing is forgotten by asking for a price
        rd = reader(d, http=TB.PdfHTTP({FOUND.format("QX1002Z"): 404}))
        rd.store.dir = Path(d) / "another cache"
        assert rd.estimate([rd.job("QX1002Z", [], "SOIC-8")])["searches"] == ["QX1002Z"]
        assert WS.Found(rd.dir).get("QX1002Z") == FOUND.format("QX1002Z")


def test_a_link_that_cannot_be_downloaded_here_is_searched_for_too():
    """The run searches before it hands the link to the API, so its price has both."""
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, http=TB.PdfHTTP({SHEET: 403}))
        with_search = rd.estimate([rd.job("QX1001Z", [(SHEET, "BOM")], "SOIC-8")])
        rd.cfg["web_search"] = False
        without = rd.estimate([rd.job("QX1001Z", [(SHEET, "BOM")], "SOIC-8")])
        assert with_search["searches"] == ["QX1001Z"] and without["searches"] == [] and with_search["parts"] == without["parts"] == 1
        assert abs(with_search["usd"] - without["usd"] - WS.typical(WS.DEFAULT_MODEL)) < 1e-4
        assert abs(with_search["usd_max"] - without["usd_max"] - WS.estimate(WS.DEFAULT_MODEL)) < 1e-4
        assert with_search["rows"][0]["url"] == SHEET


def test_only_the_reads_are_half_price_in_a_batch():
    with tempfile.TemporaryDirectory() as d:
        now, batch = (reader(d, batch=b).estimate for b in (False, True))
        jobs = lambda b: [reader(d, batch=b).job("QX1002Z", [], "SOIC-8")]
        a, b = now(jobs(False)), batch(jobs(True))
        about = WS.typical(WS.DEFAULT_MODEL)
        assert b["mode"].startswith("batch") and b["usd"] - about < (a["usd"] - about) * 0.5, (a["usd"], b["usd"])
        assert b["searches_usd"] == a["searches_usd"] and b["usd"] > about


# ---------------------------------------------------------------- the same everywhere
def test_the_command_line_names_the_searches():
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d)
        said = D.format_estimate(rd.estimate([rd.job("QX1002Z", [], "SOIC-8")]))
        assert "1 of them after a web search for the datasheet (about $0.025, at most $0.041, in these figures)" in said, said
        assert re.search(r"QX1002Z .*rough: 6 pages x 3000, of a datasheet the search has yet to find", said), said
    with page(SECOND) as (ws, bom, api):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}):
            D.main(["estimate", str(ws.root / bom), "--out", str(ws.root / "cli"), "--rules", str(ws.root / "ecadlib.toml")])
        assert "after a web search for the datasheet" in out.getvalue() and not api.calls, out.getvalue()


def test_an_assistant_sees_the_searches_in_the_quote():
    with page(SECOND) as (ws, bom, api):
        price(ws, bom)
        q = MS.call_tool(ws, "ai_quote", {"bom": bom})
        assert q["searches"] == ["QX1002Z"] and "after a web search for it" in q["text"], q


def test_the_held_part_says_what_the_yes_would_do():
    with page(SECOND) as (ws, bom, api):
        r = ws.librarian_run(bom, ai=False)
        held = row(r, "QX1002Z")
        assert held["status"] == "held" and "waiting for your OK to read it with AI (after a web search for it)" in held["tried"], held
        assert "no datasheet URL known" not in held["tried"]
    said = M.explain("datasheet: waiting for your OK to read it with AI (after a web search for it)")
    assert said["text"].startswith("No datasheet was found for this part") and "costs money" in said["text"], said
    assert said["fix"].startswith("Click Read with AI (it shows the model and the cost first), add a link to its datasheet"), said
    assert M.explain("datasheet: waiting for your OK to read it with AI (https://x.example/a.pdf)")["text"].startswith("The datasheet is not read yet")


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
