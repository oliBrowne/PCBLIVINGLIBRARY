"""What a yes to a price pays for, and which datasheet links an AI provider gets to see (found by the site audit on
2026-12-24, for 0.4.2):

  1. Claude's web search is made only when Claude is the model that was picked, whatever key is stored;
  2. a yes to $0 is a limit of $0, never "no limit", and without a yes nothing is bought;
  3. a link into a private network, or with a login or an access signature in it, goes to no AI provider: ecadlib downloads
     it here, takes the part's next public link, or holds the part and says why.

Nothing is sent anywhere: pretend servers answer. python3 -m tests.test_paid_searches_and_private_links_1224"""
import contextlib
import json
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

import requests

import ecadlib
from ecadlib import (ai_cost as AC, crosscheck as CC, datasheet as D, ds_search as WS, messages as M, rules as RU, userconfig as UC,
                     visual_check as VC)
from ecadlib.app import Workspace
from tests import test_datasheet_batch as TB
from tests.test_ds_search import Client, _answer

KEY, PDF = TB.KEY, TB.PDF
MAKER = "https://maker.example/ds.pdf"                   # (names under .example are looked up nowhere)

# the person's model is not Claude, and a Claude key is stored all the same (kept from before, or used elsewhere)
NOT_CLAUDE = {
    "a model on this computer": '[ai]\nprovider = "ollama"\nmodel = "qwen3:32b"\n',
    "OpenAI": '[ai]\nprovider = "openai"\nmodel = "gpt-5"\n',
    "Gemini": '[ai]\nprovider = "gemini"\nmodel = "gemini-2.5-flash"\n',
    "OpenRouter's Claude": '[ai]\nprovider = "openrouter"\nmodel = "anthropic/claude-opus-5.6"\n',
    "a route of two models on this computer": '[ai.endpoints.local]\nprovider = "ollama"\n'
                                              '[datasheet]\nroute = "ladder"\nladder = ["local:qwen3:4b", "local:qwen3:32b"]\n'}
CLAUDE = '[ai]\nprovider = "anthropic"\nmodel = "claude-opus-5-6"\n'
# a model on this computer reads the easy parts and Claude the hard ones: the price of an easy part is $0
MIXED = ('[ai.endpoints.local]\nprovider = "ollama"\n'
         '[datasheet]\nroute = "ladder"\nladder = ["local:qwen3:32b", "claude-opus-5-6"]\nescalate = false\n')


def with_search(settings):
    """The settings with the web search as it ships (the test suite turns it off: tests/__init__.py)."""
    on = "web_search = true\nweb_search_package = true\ncross_check = \"off\"\npin_drawing_check = \"off\"\n"
    return settings + on if "[datasheet]" in settings else settings + "[datasheet]\n" + on


class Net:
    """requests.post / get for every AI provider: Claude's web search answers that it found nothing, nobody else answers."""

    def __init__(self):
        self.sent = []

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        self.sent.append((url, json))
        if (json or {}).get("tools"):
            return TB.R(200, _answer([]))
        raise requests.exceptions.ConnectionError("nobody answers")

    def get(self, url, **kw):
        self.sent.append((url, None))
        raise requests.exceptions.ConnectionError("nobody answers")

    def at_anthropic(self):
        return ["search" if (body or {}).get("tools") else url for url, body in self.sent if "anthropic" in url]


SHEET = "https://example.com/ds.pdf"
# one part with a datasheet to read, two with no link: only a web search could find theirs
LINES = f"Designator,MPN,Footprint,Datasheet\nU1,QX1001Z,SOIC-8,{SHEET}\nU2,QX1002Z,SOIC-8,\nU3,QX1003Z,SOIC-8,\n"


@contextlib.contextmanager
def page(settings, lines=LINES):
    """The ecadlib page on a workspace with these settings: a Claude key and one for the other providers are stored, SHEET
    was downloaded before, and no site answers."""
    with tempfile.TemporaryDirectory() as d:
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
        env["ECADLIB_HOME"] = str(Path(d) / "home")
        net = Net()
        down = mock.patch.object(requests.Session, "request", side_effect=requests.exceptions.ProxyError("no network"))
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.multiple(D.requests, post=net.post, get=net.get), \
                down, mock.patch("time.sleep"):
            for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
                UC.set_key(name, KEY)
            ws = Workspace(str(Path(d) / "ws"), [], providers=["digikey"])
            ws.save_rules(with_search(settings), overwrite=True)
            D.PdfStore(ws.root / "http_cache", TB.PdfHTTP({SHEET: PDF}), offline=False).fetch(SHEET)
            yield ws, ws.save_upload("bom.csv", lines.encode()), net


def read_all(ws, bom):
    """"Read with AI", with a yes to exactly the price shown -> that price, and what the run noted on the parts."""
    q = ws.librarian_run(bom, ai=False)["ai"]
    ws.ai_read(bom, approved_usd=q["approve_usd"], over_limit_ok=True, price_unknown_ok=True)
    [plan] = ws.root.glob("librarian/*/plan.json")
    return q, " ".join(t for i in json.loads(plan.read_text(encoding="utf-8")) for t in i["librarian"]["tried"])


def reader(d, settings, http=None, client=None, **kw):
    f = Path(d) / "ecadlib.toml"
    f.write_text(with_search(settings), encoding="utf-8")
    return D.Reader(Path(d) / "out", Path(d) / "cache", key=KEY, rules=RU.load(f), http=http or TB.PdfHTTP({}), client=client,
                    log=lambda *a: None, sleep=lambda s: None, handoff=False, **kw)


def refused(call, *args, **kw):
    try:
        call(*args, **kw)
    except (D.DatasheetError, CC.Unavailable, ValueError) as e:
        return str(e)
    raise AssertionError("it was sent")


# ---------------------------------------------------------------- 1. no search at Anthropic unless Claude was picked
def test_a_stored_claude_key_pays_for_no_search_when_another_model_was_picked():
    for who, settings in NOT_CLAUDE.items():
        with page(settings) as (ws, bom, net):
            _, said = read_all(ws, bom)
            assert not net.at_anthropic(), (who, net.at_anthropic())
            assert said.count("not searched: the web search is Claude's") == 2, (who, said)   # the two parts with no link


def test_with_claude_picked_the_search_is_made():
    with page(CLAUDE) as (ws, bom, net):
        assert read_all(ws, bom)[0]["usd_max"] > 0
        assert net.at_anthropic().count("search") == 2, net.at_anthropic()


def test_none_of_the_three_searches_is_made_for_another_model_and_it_says_why():
    for who, settings in NOT_CLAUDE.items():
        for kind in ("datasheet", "package", "pinout"):
            with tempfile.TemporaryDirectory() as d:
                cl, said = Client(_answer([MAKER])), []
                assert reader(d, settings, client=cl)._search_links("TESTPART", "SOIC-8", said, kind=kind) is None, (who, kind)
                assert not cl.sent and "not searched: the web search is Claude's" in said[-1]["error"], (who, kind, said)
    # not even when the settings name a Claude model for the search: the model picked for the reads decides
    with tempfile.TemporaryDirectory() as d:
        cl = Client(_answer([MAKER]))
        rd = reader(d, NOT_CLAUDE["OpenAI"] + '[datasheet]\nweb_search_model = "claude-haiku-5-5"\n', client=cl)
        assert rd._search_links("TESTPART", "SOIC-8", []) is None and not cl.sent


def test_a_route_with_a_claude_model_in_it_may_search():
    with tempfile.TemporaryDirectory() as d:
        cl = Client(_answer([MAKER]))
        assert reader(d, MIXED, client=cl)._search_links("TESTPART", "SOIC-8", []) == [MAKER] and len(cl.sent) == 1


# ---------------------------------------------------------------- 2. a yes to $0 is a limit of $0
def test_a_yes_to_zero_dollars_pays_for_nothing():
    with page(MIXED) as (ws, bom, net):
        q = ws.librarian_run(bom, ai=False)["ai"]              # one read that is free, two searches that are not (named since the
        assert q["approve_usd"] > 0 and "2 of them after a web search" in q["text"], q      # version after 0.4.2: it said $0 before)
        assert "more than the $0" in refused(ws.ai_read, bom, approved_usd=0), q
        rd = ws._datasheet_reader(ws._librarian_dir(ws._bom_path(bom)), batch=False)
        rd.hold_to(0)                                          # ... and should a run ever start on a yes to $0: nothing is bought
        D.fill_plan(ws._librarian_dir(ws._bom_path(bom)) / "plan.json", rd, ws.rules(), log=lambda *a: None)
        said = json.dumps(ws.librarian_run(bom, ai=False)["review"])
        assert not net.at_anthropic(), (net.at_anthropic(), said)


def test_nothing_is_bought_without_a_yes():
    """Parts without a datasheet link: only a web search could find theirs, and it waits for a yes like the reads."""
    with page(CLAUDE, "Designator,MPN,Footprint\nU1,QX1002Z,SOIC-8\nU2,QX1003Z,SOIC-8\n") as (ws, bom, net):
        assert ws.librarian_run(bom, ai=False)["ai"]["searches"] == ["QX1002Z", "QX1003Z"]
        for buy, kw in ((ws.ai_read, {}), (ws.datasheet_batch, {}), (ws.datasheet_batch, {"sync": True})):
            assert "approve the cost first" in refused(buy, bom, over_limit_ok=True, **kw)
        assert not net.at_anthropic(), net.at_anthropic()
    # a plan with nothing left to price (the searches found nothing a moment ago): no yes, and nothing is bought
    with page(CLAUDE, "Designator,MPN,Footprint\nU1,QX1002Z,SOIC-8\n") as (ws, bom, net):
        ws.librarian_run(bom, ai=False)
        found = WS.Found(ws._librarian_dir(ws._bom_path(bom)) / "datasheet")
        found.put("QX1002Z", WS.Found.none(WS.NO_DATASHEET))
        assert ws.ai_quote(bom) is None
        for buy, kw in ((ws.ai_read, {}), (ws.datasheet_batch, {}), (ws.datasheet_batch, {"sync": True})):
            buy(bom, **kw)
        assert not net.at_anthropic(), net.at_anthropic()


def test_approving_zero_dollars_is_not_approving_any_price():
    q = {"price_known": True, "over_limit": False, "usd": 0.0, "usd_max": 0.0, "limit_usd": 1.0, "model": "claude-next"}
    assert AC.approve(q, 0) == (0.0, False)
    # a cent more than the yes: refused; the half cent of leeway is for a price, not for "free"
    for usd in (0.004, 0.01):
        try:
            AC.approve(dict(q, usd=usd, usd_max=usd), 0)
            raise AssertionError(usd)
        except ValueError as e:
            assert "more than the $0" in str(e), e
    assert AC.approve(dict(q, usd=1.0, usd_max=1.004), 1.0)[0] == 1.004
    # a price nobody knows, approved as such: no amount at all, which is not $0
    assert AC.approve(dict(q, price_known=False), price_unknown_ok=True) == (None, True)


def test_a_reader_held_to_an_approved_amount():
    paid = lambda rd: rd.job("TESTPART", [(MAKER, "BOM")], "SOIC-8")
    with tempfile.TemporaryDirectory() as d:
        http = TB.PdfHTTP({MAKER: PDF})
        rd = reader(d, CLAUDE + "[datasheet]\nmax_cost_usd = 50\n", http, Client(_answer([MAKER])))
        rd.hold_to(0)                                          # a read, a search and a second read: each costs money
        assert "over the approved $0; nothing sent" in refused(rd.read_now, paid(rd))
        said = []
        assert rd._search_links("TESTPART", "SOIC-8", said) is None and "would pass the approved $0" in said[-1]["error"], said
        job = paid(rd)
        assert "over the approved $0" in refused(rd.check_message, job, rd.model, {}, job["body"], "k2")
        assert not rd._fixed_client.sent and rd.committed_usd == 0
        rd.hold_to(None)                                       # a price nobody knew: the person's own cap stays
        assert rd._cap() == 50
        rd.hold_to(0.05)
        assert rd._search_links("TESTPART", "SOIC-8", []) == [MAKER] and len(rd._fixed_client.sent) == 1
    with tempfile.TemporaryDirectory() as d:                   # a model on this computer: $0 is enough
        rd = reader(d, NOT_CLAUDE["a model on this computer"], TB.PdfHTTP({MAKER: PDF}))
        rd.hold_to(0)
        rd._guard_cost([paid(rd)])
        assert rd.committed_usd == 0
    with tempfile.TemporaryDirectory() as d:                   # a yes to $10 is a limit, the $10 nobody set only a safety net:
        rd = reader(d, CLAUDE, TB.PdfHTTP({MAKER: 403}))       # a datasheet sent as its link may have any number of pages
        rd.cfg["web_search"] = False
        job = paid(rd)
        rd.hold_to(10)
        assert "over the approved $10; nothing sent" in refused(rd._guard_cost, [job]) and rd.committed_usd == 0
        rd.hold_to(None)
        rd._guard_cost([job])
        assert 0 < rd.committed_usd < 10


def test_zero_in_the_settings_file_still_means_no_cap():
    with tempfile.TemporaryDirectory() as d:
        cl = Client(_answer([MAKER]))
        rd = reader(d, CLAUDE + "[datasheet]\nmax_cost_usd = 0\n", client=cl)
        assert rd._cap() is None and rd._search_links("TESTPART", "SOIC-8", []) == [MAKER]
        rd.set_cap(0)                                          # --max-cost-usd 0
        assert rd._cap() is None


def test_the_picture_check_is_held_to_the_approved_amount():
    """[agent.proof] max_cost_usd = 0 is "no cap of its own" (the default); an approved $0 beside it is $0."""
    est = {"usd": 0.02, "usd_max": 0.05}
    for own, approved, sent in ((0, None, True), (0, 0.0, False), (5, 0.0, False), (0.01, 1.0, False), (0, 0.05, True), (5, 0.05, True)):
        assert (VC.over_cap(est, own, approved) == "") is sent, (own, approved)


# ---------------------------------------------------------------- 3. which links an AI provider may see
PRIVATE = [
    "https://10.0.0.5/ds.pdf", "http://192.168.1.5/f3.pdf", "https://172.16.4.4/ds.pdf", "https://[fd00::12]/ds.pdf",
    "http://127.0.0.1:8080/ds.pdf", "http://intranet/falcon8.pdf", "https://files.acme.corp/f1.pdf", "http://nas.local/ds.pdf",
    "https://pat:secret@files.maker.example/ds.pdf", "https://pat@files.maker.example/ds.pdf",
    "https://files.maker.example/f1.pdf?token=SECRET123", "https://b.maker.example/f2.pdf?X-Amz-Signature=abc&X-Amz-Expires=60",
    "https://files.maker.example/f.pdf?sv=2022&sig=abc%3D", "https://files.maker.example/f.pdf?access_token=x",
    "https://files.maker.example/f.pdf?a=1&Key-Pair-Id=K1&Signature=x", "https://files.maker.example/f.pdf#access_token=x",
    "https://files.maker.example/doc;jsessionid=1F2E?id=7", "https://files.maker.example/f.pdf?jwt=eyJ0", "https://files.maker.example/f.pdf?pwd=1234",
    "https://view.maker.example/?url=https%3A%2F%2F10.0.0.5%2Fds.pdf", "https://view.maker.example/?file=https://b.maker.example/f.pdf?sig=abc",
    "file:///C:/ds.pdf", "ftp://maker.example/ds.pdf"]
# found by the review and the stress test of the first version: the addresses the file stores download from, a key that is
# not a plain ?name=value, and a link that stands somewhere else in the link
STORES = [
    "https://drive.google.com/file/d/1aB/view", "https://drive.usercontent.google.com/download?id=1aB&export=download", "https://docs.google.com/uc?id=1aB",
    "https://doc-0s-bc-docs.googleusercontent.com/docs/securesc/1aB/ds.pdf", "https://acme.sharepoint.com/sites/x/ds.pdf", "https://acme-my.sharepoint.com/x/ds.pdf",
    "https://acme.sharepoint-mil.us/x/ds.pdf", "https://onedrive.live.com/?id=1aB", "https://1drv.ms/b/s!1aB", "https://public.bn.files.1drv.com/y4m1aB/ds.pdf",
    "https://onedrive.com/x/ds.pdf", "https://api.onedrive.com/v1.0/shares/u!1aB/root/content", "https://storage.live.com/items/1aB",
    "https://my.microsoftpersonalcontent.com/personal/1aB/ds.pdf", "https://x.livefilestore.com/y4m1aB/ds.pdf", "https://d.docs.live.net/1aB/ds.pdf",
    "https://www.dropbox.com/s/1aB/ds.pdf?dl=0", "https://dl.dropboxusercontent.com/s/1aB/ds.pdf", "https://db.tt/1aB",
    "https://acme.box.com/s/1aB", "https://public.boxcloud.com/d/1/1aB/download", "https://acme.box.net/shared/1aB.pdf",
    "https://acme.365.altium.com/files/1aB", "https://365.altium.com/files/1aB",
    "https://we.tl/t-1aB", "https://wetransfer.com/downloads/1aB", "https://acme.sharefile.com/d-s1aB", "https://acme.egnyte.com/dl/1aB",
    "https://www.icloud.com/iclouddrive/01aB#ds", "https://mega.nz/file/1aB#k1", "https://files.slack.com/files-pri/T1-F1/ds.pdf", "https://www.notion.so/1aB",
    "https://acme.atlassian.net/wiki/download/attachments/1/ds.pdf", "https://workdrive.zohopublic.com/file/1aB", "https://acme.feishu.cn/file/1aB",
    "https://acme.quickconnect.to/sharing/1aB", "https://acme.synology.me/sharing/1aB"]
HIDDEN = [f"https://files.maker.example{x}" for x in (
    "/f.pdf?a=1;token=x1", "/f.pdf%3Ftoken=x1", "/f.pdf?a=1%26token%3Dx1", "/f.pdf?token%3Dx1", "/f.pdf?token%253Dx1", "/f.pdf&token=x1", "/f.pdf?a=1&amp;token=x1",
    "/f.pdf?token_id=x1", "/f.pdf?tokenId=x1", "/f.pdf?secret_id=x1", "/f.pdf?token[]=x1", "/f.pdf?token[0]=x1", "/f.pdf?q[token]=x1", "/f.pdf?token%20=x1", "/f.pdf?token+=x1",
    "/f.pdf?__token__=x1", "/f.pdf?%74oken=x1", "/f.pdf?bearer=x1", "/f.pdf?data=token%3Dx1", "/f.pdf?hdnts=exp=1~acl=/*~hmac=x1", "/f.pdf#a;token=x1", "/f.pdf#!/x?token=x1",
    "/token=x1/f.pdf", "/get;token=x1/f.pdf", "/f.pdf?u=maker.example/b.pdf?token=x1", "/f.pdf?t=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.x1",
    # ... and the other link
    "/viewer/https://10.0.0.1/b.pdf", "/viewer/https%3A%2F%2F10.0.0.1%2Fb.pdf", "/viewer/https:/10.0.0.1/b.pdf", "/viewer/10.0.0.1/b.pdf", "/viewer/https://nas.local/b.pdf",
    "/viewer/http/nas.acme.corp/b.pdf", "/v3/__https://acme.sharepoint.com/x/b.pdf__;!!x1", "/viewer/acme.sharepoint.com/x/b.pdf", "/viewer?u=//192.168.1.5/b.pdf",
    "/viewer?u=https:%5C%5C10.0.0.1%5Cb.pdf", "/viewer?u=nas.local/b.pdf", "/viewer/https://intranet/b.pdf", "/viewer/https://pat:x1@maker.example/b.pdf", "/viewer#https://nas.local/b.pdf")]
PRIVATE += STORES + HIDDEN
PUBLIC = [
    MAKER, "http://maker.example/ds.pdf", "https://www.ti.com/lit/gpn/lm358", "https://www.ti.com/lit/ds/symlink/tps62130.pdf?ts=1700000000000&ref_url=https%253A%252F%252Fwww.ti.com%252Fproduct",
    "https://www.st.com/resource/en/datasheet/stm32f103c8.pdf#page=80", "https://www.mouser.com/datasheet/2/308/BC846-D-1810.pdf",
    "https://datasheet.lcsc.com/lcsc/1811081616_Texas-Instruments-LM358DR_C7950.pdf", "https://www.lcsc.com/datasheet/C9999.pdf",
    "https://www.vishay.com/doc?91000", "https://www.nxp.com/docs/en/data-sheet/PCA9555.pdf?pspll=1", "https://ww1.microchip.com/downloads/en/DeviceDoc/doc2545.pdf",
    "https://product.maker.example/getfile?design=7&keyword=LM358&partkeys=1&signal=usb", "https://www.würth.example/ds.pdf",
    "https://web.archive.org/web/2019/https://www.ti.com/lit/ds/symlink/lm358.pdf", "https://view.maker.example/https%3A%2F%2Fwww.st.com%2Fds.pdf",
    "https://www.maker.example/ds.pdf#key", "https://www.maker.example/ds.pdf#signature", "https://www.maker.example/v1.2.3.4/ds.pdf", "https://www.maker.example/10.1.pdf?rev=2.0.1",
    "https://docs.maker.example/ds.pdf?id=1;rev=2", "https://www.google.com/url?q=https://www.st.com/ds.pdf&usg=x1", "https://altium.com/ds.pdf", "https://www.toolbox.com/ds.pdf",
    "https://www.idropbox.example/ds.pdf", "https://live.com.maker.example/ds.pdf", "https://maker.example/box.com.pdf", "https://maker.example/Token-ring/key-features.pdf",
    "https://maker.example/ds.pdf?part=KEY-01", "https://maker.example/ds.pdf?q=low+pass", "https://maker.example/ds.pdf?file=ds.local.pdf"]


def without_lookup():
    return mock.patch.object(D, "_resolve", side_effect=AssertionError("a name was looked up"))


def test_a_private_link_is_told_from_a_public_one_by_its_text():
    with without_lookup():
        for url in PRIVATE:
            assert D.private_link(url, resolve=False), url
        for url in PUBLIC:
            assert D.private_link(url, resolve=False) is None, (url, D.private_link(url, resolve=False))
    inside = lambda host: ["10.2.3.4"] if "acme" in host else ["93.184.216.34"]     # a public name that leads into this network
    with mock.patch.object(D, "_resolve", side_effect=inside):
        assert "private network" in D.private_link("https://files.acme-parts.com/f1.pdf")
        assert D.private_link("https://files.maker-parts.com/f1.pdf") is None


def test_the_reason_does_not_repeat_the_secret():
    for url in PRIVATE:
        why = D.private_link(url, resolve=False)
        assert not re.search(r"SECRET123|secret|abc|eyJ0|1234|1F2E", why), (url, why)


def test_no_request_can_be_made_with_a_private_link():
    """Whatever comes before: the two places that write a link into a request refuse it, and no third one exists."""
    for url in PRIVATE:
        for build in (lambda: D.build_request(("url", url), "TESTPART"),
                      lambda: CC.build_request(("url", url), "TESTPART", None, D.MODEL, "high")):
            assert "not given to the AI service" in refused(build), url
    source = lambda b: b["messages"][0]["content"][0]["source"]
    assert source(D.build_request(("url", "http://maker.example/ds.pdf"), "TESTPART")[1]) == {"type": "url", "url": MAKER}
    assert source(CC.build_request(("url", MAKER), "TESTPART", None, D.MODEL, "high")[1]) == {"type": "url", "url": MAKER}
    root = Path(ecadlib.__file__).parent
    found = [f"{f.relative_to(root)}: {line.strip()[:90]}" for f in sorted(root.rglob("*.py")) for line in
             f.read_text(encoding="utf-8").splitlines() if re.search(r"""["']type["']\s*:\s*["']url["']\s*,\s*["']url["']""", line)]
    assert len(found) == 1 and found[0].startswith("datasheet.py"), found


def test_the_house_style_shows_no_link():
    """The house style's AI step sent a network path, or a link without its https://, that stands in a field of the user's library with
    the example parts. No link and no file's path is shown, whatever its field is called, and none can be changed."""
    from ecadlib import house_style as H
    from tests.test_house_style import FakeModel, _rules, plan_items
    links = {"Datasheet Link": "https://acme-my.sharepoint.com/falcon.pdf", "HelpURL": "www.maker.example/falcon.pdf?token=K1",
             "Sheet": r"\\nas\sheets\falcon.pdf", "File": "file:///C:/sheets/falcon.pdf", "Local copy": r"C:\sheets\falcon.pdf"}
    old = [{"name": f"RES-0603-{v}", "category": "Resistors", "description": f"RES {v} 0603 https://nas.local/falcon.pdf", "footprint": "R_0603",
            "params": {"Value": v, "Power": "0.1W", **links}} for v in ("1k", "2k", "3k")]
    prof = {"examples": H.pick_examples(old), "descriptions": H.infer_descriptions(old), "param_formats": H.infer_param_formats(old)}
    prof["examples"]["Resistors"][0]["parameters"].update(links)                        # (a profile saved by an older version)
    items = plan_items()
    items[0]["parameters"] += [{"name": k, "value": v} for k, v in links.items()]
    items[1]["description"] += " https://nas.local/falcon.pdf"
    before = json.loads(json.dumps(items))
    fake = FakeModel([{"parts": [{"name": i["name"], "description": "RES 10k 1% 0603" if i is items[0] else "CAP", "comment": "",
                                  "parameters": [{"name": k, "value": "none"} for k in links]} for i in items[:2]]}])
    H.adapt_with_model(items, prof, _rules("claude-opus-5-5"), send=fake)
    shown = json.dumps(fake.bodies)
    assert len(fake.bodies) == 3 and "0.1W" in shown and "Tolerance" in shown and "Resistor 10k 1% 0603" in shown
    assert not re.search(r"falcon|sharepoint|nas|K1|sheets", shown), re.findall(r".{60}(?:falcon|sharepoint|nas|K1|sheets)", shown)
    assert items[0]["description"] == "RES 10k 1% 0603" and items[1]["description"] == before[1]["description"]
    assert [i["parameters"] for i in items] == [i["parameters"] for i in before]


def test_a_part_with_only_a_private_link_waits_and_says_why():
    for url in PRIVATE[:21]:
        with tempfile.TemporaryDirectory() as d:
            rd = reader(d, CLAUDE, TB.PdfHTTP({url: 403}))
            rd.cfg["web_search"] = False
            why = refused(rd.job, "TESTPART", [(url, "BOM")], "SOIC-8")
            # (a link to this computer itself, and one with a login before the path, is not even downloaded)
            here = "127.0.0.1" in url or "@" in url
            assert why.startswith("no datasheet link gave a PDF") and (": not downloaded (" if here else "not given to the AI service") \
                in why and "download it by hand into a folder and set [datasheet] folder" in why, why


def test_the_next_public_link_is_taken_instead():
    private, public, last = PRIVATE[0], "https://maker.example/a.pdf", "https://maker.example/b.pdf"
    with tempfile.TemporaryDirectory() as d:
        rd = reader(d, CLAUDE, TB.PdfHTTP({private: 403, PRIVATE[10]: 403, public: 403, last: 403}))
        rd.cfg["web_search"] = False
        job = rd.job("TESTPART", [(private, "BOM"), (public, "KiCad"), (PRIVATE[10], "BOM"), (last, "KiCad")], "SOIC-8")
        assert job["url"] == public and [u for u, _ in job["more_urls"]] == [last], (job["url"], job["more_urls"])
        assert private not in json.dumps(job["body"]) and "SECRET123" not in json.dumps(job["body"])
        after = rd._next_link(job, "API request failed: invalid_request_error: unable to download the file")
        assert after["url"] == last and rd._next_link(after, "unable to download the file") is None


def test_a_name_no_server_answers_to_is_not_passed_on():
    """https://files.acme-parts.com with the VPN off: nobody outside can fetch it either, so its name stays here."""
    url = "https://files.acme-parts.com/f1.pdf"

    class Off(TB.PdfHTTP):
        def get_bytes(self, u):
            return (0, None, "", u, "ConnectionError: (NameResolutionError) Failed to resolve 'files.acme-parts.com'")
    with tempfile.TemporaryDirectory() as d, mock.patch.object(D, "_resolve", return_value=[]):
        rd = reader(d, CLAUDE, Off({}))
        rd.cfg["web_search"] = False
        assert "no datasheet link gave a PDF" in refused(rd.job, "TESTPART", [(url, "BOM")], "SOIC-8")


def test_the_command_for_one_datasheet_downloads_a_private_link_here():
    asked = []

    class Got:
        def __init__(self, body):
            self.content = body

        def raise_for_status(self):
            if self.content is None:
                raise requests.exceptions.HTTPError("403 Forbidden")

        def close(self):
            pass
    pdf = TB.pdf_with(["one", "two", "three"])
    for body in (pdf, None):
        with mock.patch.object(D.requests, "get", lambda url, **kw: asked.append(url) or Got(body)):
            for url in ("https://10.0.0.5/ds.pdf", PRIVATE[10]):
                if body:
                    assert D.load_source(url)[0] == ("base64", pdf)
                    assert D.load_source(url, pages=(2, 3))[0][0] == "base64"
                else:
                    assert "fetch failed" in refused(D.load_source, url)
            asked.clear()
            assert D.load_source(MAKER) == (("url", MAKER), 0, None) and not asked       # a public link goes as a link


def test_a_list_with_private_links_reads_the_other_parts_and_holds_these():
    links = {"U1": "https://pat:hush@files.maker.example/f1.pdf", "U2": "https://files.maker.example/f2.pdf?token=hush"}
    lines = "Designator,MPN,Footprint,Datasheet\n" + "".join(f"{u},QX100{i}Z,SOIC-8,{x}\n" for i, (u, x) in enumerate(links.items()))
    with page(CLAUDE, lines + "U3,QX1007Z,SOIC-8,https://files.maker.example/f3.pdf\n") as (ws, bom, net):
        q = ws.librarian_run(bom, ai=False)["ai"]
        # none can be downloaded here: each is searched for first, and only the third's link may then go to the API
        assert q["names"] == q["searches"] == ["QX1000Z", "QX1001Z", "QX1007Z"], q
        r = ws.ai_read(bom, approved_usd=q["approve_usd"], over_limit_ok=True)
        assert "hush" not in json.dumps(net.sent) and "files.maker.example/f3.pdf" in json.dumps(net.sent)
        rows = {x["part"]: x for x in r["review"]}
        for name in ("QX1000Z", "QX1001Z"):
            assert rows[name]["status"] == "held", rows[name]
    plain = M.explain("datasheet: failed (DatasheetError: no datasheet link gave a PDF: https://10.0.0.5/ds.pdf: HTTP 403; not "
                       "given to the AI service to fetch: 10.0.0.5 is a private network's address; download it by hand into a "
                       "folder and set [datasheet] folder)")
    assert plain["code"] == "datasheet.private_link" and "10.0.0.5" in plain["text"] and "folder" in plain["fix"], plain


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
