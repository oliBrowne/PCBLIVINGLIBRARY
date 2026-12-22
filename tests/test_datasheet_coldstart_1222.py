"""scripts/datasheet_coldstart.py: what a new user's downloads get, per part, with nothing saved and no model asked.
Offline (every site is faked). python3 -m tests.test_datasheet_coldstart_1222"""
import contextlib, csv, importlib.util, io, json, sys
from pathlib import Path

from tests.fixtures_lite import lite
from tests.test_datasheet_downloads import Scripted
from tests.test_distributor_copies_1119 import pdf

_spec = importlib.util.spec_from_file_location("datasheet_coldstart", Path(__file__).resolve().parent.parent / "scripts/datasheet_coldstart.py")
CS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CS)
ROWS = [("GOOD1234", "https://a.example/good.pdf"), ("NOLINK99", ""), ("SHUT5678", "https://b.example/shut.pdf"),
        ("GONE4321", "https://c.example/gone.pdf"), ("SERIES777", "https://d.example/series.pdf"),
        ("NOTICE555", "https://e.example/notice.pdf")]


def _setup(tmp_path):
    from tests import test_datasheet_batch as TB
    f = tmp_path / "triage.csv"
    with open(f, "w", encoding="utf-8-sig", newline="") as h:
        w = csv.DictWriter(h, ["mpn", "manufacturer", "src", "src_datasheet"])
        w.writeheader()
        w.writerows({"mpn": m, "manufacturer": "", "src": "mouser", "src_datasheet": u} for m, u in ROWS)
    web = dict(zip([u for _, u in ROWS], [[pdf("GOOD1234")], None, [403], [404], [pdf("OTHER888")],
                                         [TB.pdf_with(["Product Change Notification for the NOTICE555 and other parts of this line"])]]))
    return f, Scripted({k: v for k, v in web.items() if k})


def _run(*argv, http):
    with contextlib.redirect_stdout(io.StringIO()):
        return CS.main([str(a) for a in argv], http=http, sleep=lambda s: None)


@lite
def test_each_part_gets_one_outcome_and_no_model_is_asked(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "plain")
    f, http = _setup(tmp_path)
    assert _run(f, "-o", tmp_path / "out", http=http) == 0
    rows = {r["mpn"]: r for r in map(json.loads, (tmp_path / "out/parts.jsonl").read_text(encoding="utf-8").splitlines())}
    assert {m: r["outcome"] for m, r in rows.items()} == {
        "GOOD1234": "pdf", "NOLINK99": "no_link", "SHUT5678": "blocked", "GONE4321": "dead", "SERIES777": "unnamed",
        "NOTICE555": "wrong"}, rows
    good = rows["GOOD1234"]
    assert (good["rank"], good["names"], good["source"], good["way"]) == (1, "yes", "part search", "plain"), good
    s = json.loads((tmp_path / "out/summary.json").read_text(encoding="utf-8"))
    assert s["parts"] == 6 and s["parts that met a wrong document on the way"] == 2, s
    assert set(http.fetched) <= {u for _, u in ROWS}, http.fetched      # the parts' links and nothing else
    # a used folder is refused; --resume asks for nothing twice
    n = len(http.fetched)
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            _run(f, "-o", tmp_path / "out", http=http)
            raise AssertionError("a used folder was taken")
        except SystemExit:
            pass
    assert _run(f, "-o", tmp_path / "out", "--resume", http=http) == 0 and len(http.fetched) == n


@lite
def test_a_finished_runs_folder_says_which_parts_wanted_a_datasheet(tmp_path, monkeypatch):
    f, _ = _setup(tmp_path)
    name = lambda m: [{"name": "Manufacturer Part Number", "value": m}]
    (tmp_path / "plan.json").write_text(json.dumps([
        {"name": "A", "parameters": name("GOOD1234"), "librarian": {"tried": ["datasheet: failed (no PDF)"]}},
        {"name": "B", "parameters": name("SHUT5678"), "librarian": {"tried": ["kicad: footprint"]}}]), encoding="utf-8")
    link = ["https://k.example/x.pdf", "KiCad symbol X"]
    (tmp_path / "librarian_state.json").write_text(json.dumps({"parts": {"A": {"found": {"datasheet": link}}}}), encoding="utf-8")
    got = CS.parts(tmp_path)
    assert [r["mpn"] for r, _ in got] == ["GOOD1234"] and got[0][1]["datasheet"] == link, got
    assert len(CS.parts(tmp_path, everything=True)) == len(ROWS)


def test_links_are_written_without_passwords_or_signed_tokens():
    got = CS.no_secrets({"url": "https://me:pw1@x.example/a.pdf?fileId=5546d46a&X-Amz-Signature=pw2&token=pw3#page=2",
                         "tried": ["BOM: HTTPSConnectionPool(host='x', port=443): Max retries exceeded with url: /a.pdf?sig=pw4&id=7 "
                                   "(also tried http://u:pw5@y.example/b.pdf?Expires=9&api_key=pw6)"], "rank": 1})
    text = json.dumps(got)
    assert "pw" not in text and "me:" not in text and got["rank"] == 1, text
    assert "fileId=5546d46a" in text and "id=7" in text and "x.example/a.pdf" in text and "#page=2" in text, text


@lite
def test_the_output_files_hold_no_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("ECADLIB_DOWNLOAD", "plain")
    f, link = tmp_path / "t.csv", "https://me:pw1@a.example/good.pdf?token=pw2"
    f.write_text(f"mpn,manufacturer,src,src_datasheet\nGOOD1234,,mouser,{link}\nGONE4321,,mouser,{link}&x=1\n", encoding="utf-8")
    assert _run(f, "-o", tmp_path / "out", http=Scripted({link: [pdf("GOOD1234")], link + "&x=1": [404]})) == 0
    for name in ("parts.jsonl", "parts.csv", "summary.json"):
        text = (tmp_path / "out" / name).read_text(encoding="utf-8-sig")
        assert "pw1" not in text and "pw2" not in text, (name, text)


if __name__ == "__main__":
    from tests import run_all
    sys.exit(run_all.main(["test_datasheet_coldstart_1222"]))
