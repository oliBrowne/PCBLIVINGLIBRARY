"""A librarian run with no API key still builds a part from a datasheet answer saved earlier (2026-12-01).
Answers your assistant gave over MCP (assistant_answer), or a paid read from an earlier run, are kept in the read
cache. `ecadlib librarian --refresh` without a key used to say "needs datasheet reader (no API key)" for those parts
and drop the symbol and footprint the saved answer had built.
    python3 -m tests.test_nokey_saved_read_1201"""
import json

from ecadlib import datasheet as D, ds_assistant as DA, librarian as L
from tests import test_crosscheck as TC, test_datasheet_batch as TB, test_ds_assistant as TA
from tests import test_mcp_assistant_reads as MA
from tests.fixtures_lite import lite


def _plan(out):
    plan = json.loads((out / "plan.json").read_text(encoding="utf-8"))
    return {i["name"]: i for i in (plan if isinstance(plan, list) else plan["items"])}


def _no_key_refresh(ws, bom, monkeypatch):
    """`ecadlib librarian --refresh` with no key (the Reader is made without one), online, reading the PDFs the MCP reads downloaded."""
    bom_path = ws._bom_path(bom)
    out = ws._librarian_dir(bom_path)
    pdf = TB.pdf_with(["DSPART1 DSPART2 buck converter", "Pin Functions", "Package outline RGT0016C"])
    http = TB.PdfHTTP({u: pdf for u in MA.URLS})             # nothing goes to the network
    rd = D.Reader(out, ws.root / "http_cache", None, ws.rules(), http, batch=False, log=lambda *a: None, handoff=False)
    assert not rd.key and not rd.estimate_only and getattr(rd, "assistant", None) is None
    L.run(str(bom_path), ws.libs + [str(ws.root / "footprints")], out, None, [], False, [], False,
          ws.root / "http_cache", 0.5, [], http=http, log=lambda *a: None, rules=ws.rules(), reader=rd)
    return _plan(out)


@lite
def test_a_no_key_refresh_builds_from_the_answers_saved_over_mcp(tmp_path, monkeypatch):
    api = TA._api()                                          # fails the test on any send
    ws, bom = MA._workspace(tmp_path)
    with TB.patched(api):
        r, wait = MA._waiting(ws, bom)
        MA._rpc(ws, [("assistant_answer", {"bom": bom, "id": wait["DSPART1"]["id"], "answer": D.to_wire(TC.first())})])
        r, wait = MA._waiting(ws, bom)
        MA._rpc(ws, [("assistant_answer", {"bom": bom, "id": wait["DSPART1"]["id"], "answer": TC.check_answer()})])
        MA._waiting(ws, bom)
        before = _plan(ws._librarian_dir(ws._bom_path(bom)))["DSPART1"]
        assert str(before["source"]["footprint"] or "").startswith("datasheet:"), before["source"]

        it = _no_key_refresh(ws, bom, monkeypatch)
    assert api.calls == []
    one = it["DSPART1"]
    tried = " | ".join(one["librarian"]["tried"])
    assert "needs datasheet reader (no API key)" not in tried, tried
    assert one["source"] == before["source"], (one["source"], before["source"])
    assert one["symbol"] and one["footprint"], (one["symbol"], one["footprint"])
    # a part with no saved answer still says what it needs
    assert "needs datasheet reader (no API key)" in " | ".join(it["DSPART2"]["librarian"]["tried"])


@lite
def test_a_no_key_run_with_nothing_saved_downloads_nothing(tmp_path, monkeypatch):
    """With no answer saved at all, the run does not fetch PDFs it could not read (as before)."""
    ws, bom = MA._workspace(tmp_path)
    out = ws._librarian_dir(ws._bom_path(bom))
    seen = []

    class Watch(TB.PdfHTTP):
        def get(self, url, *a, **k):
            seen.append(url)
            return super().get(url, *a, **k)
    http = Watch({})
    rd = D.Reader(out, ws.root / "http_cache", None, ws.rules(), http, batch=False, log=lambda *a: None, handoff=False)
    assert not rd.results.any()
    L.run(str(ws._bom_path(bom)), ws.libs + [str(ws.root / "footprints")], out, None, [], False, [], False,
          ws.root / "http_cache", 0.5, [], http=http, log=lambda *a: None, rules=ws.rules(), reader=rd)
    assert not [u for u in seen if u in MA.URLS], seen
    assert "needs datasheet reader (no API key)" in " | ".join(_plan(out)["DSPART1"]["librarian"]["tried"])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
