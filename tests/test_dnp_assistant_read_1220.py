"""A DNP line is read by the calling assistant (MCP test 2026-12-20): ESP32-C3FH4 at Qty 0 got its PDF through
put_datasheet, was told "it reads ESP32-C3FH4 from this PDF and lists the read it needs", and no read was ever listed,
because DNP lines skip the datasheet source (no paid read). The assistant's read is free, so it is asked; a paid
reader still skips it. And a password-protected PDF is said as such, not as "FileNotDecryptedError".
    python3 -m tests.run_all test_dnp_assistant_read_1220"""
import io
import tempfile
from pathlib import Path

from ecadlib import ds_assistant as DA
from tests import test_no_link_assistant_pdf_1120 as NL
from tests.fixtures_lite import lite

DNP = NL.NO_LINK.replace("U3,1,DSPART1,", "U3,0,DSPART1,")


def _run(d, rules):
    import ecadlib.datasheet as D
    from tests import test_datasheet_batch as TB, test_ds_assistant as TA, test_librarian as TL
    assert DNP != NL.NO_LINK
    http = TB.PdfHTTP({"https://www.lcsc.com/datasheet/C9999.pdf": TB.PDF})
    rd = D.Reader(Path(d) / "out", Path(d) / "cache", key=TB.KEY, http=http, batch=False, poll=0,
                  sleep=lambda s: None, log=lambda *a: None, rules=rules)
    with TB.patched(TA._api()):
        items, _ = TL.run(d, http=http, bom=DNP, reader=rd, rules=rules)
    return items["DSPART1"]


def test_a_dnp_line_is_asked_of_the_assistant_but_not_of_a_paid_reader():
    with tempfile.TemporaryDirectory() as d:
        pdfs = DA.pdf_folder(DA.root(Path(d) / "out"))
        pdfs.mkdir(parents=True)
        (pdfs / "DSPART1.pdf").write_bytes(NL._named())
        tried = _run(d, NL.ASSIST)["librarian"]["tried"]
        assert any(t.startswith("DNP line") and "assistant's datasheet read is free" in t for t in tried), tried
        assert any("waiting for your assistant" in t for t in tried), tried
    with tempfile.TemporaryDirectory() as d:
        tried = _run(d, {"datasheet": {"reader": "api"}})["librarian"]["tried"]
        assert "DNP line: built for the schematic/PCB (not assembled), from the free sources only" in tried, tried
        assert not any(str(t).startswith("datasheet") for t in tried), tried       # no paid read for a DNP line


@lite
def test_a_password_protected_pdf_is_said_so(tmp_path):
    import pypdf
    from ecadlib.app import Workspace
    from tests import test_datasheet_batch as TB
    ws = Workspace(tmp_path, [], providers=["digikey"], offline=True)
    import json
    bom = str(ws.save_upload("bom.csv", b"Designator,Qty,Mfr. Part #\nU1,1,DSPART1\n"))
    out = ws._librarian_dir(ws._bom_path(bom))
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps([{"name": "DSPART1", "status": "held", "parameters": [
        {"name": "Manufacturer Part Number", "value": "DSPART1"}]}]), encoding="utf-8")
    w = pypdf.PdfWriter()
    for p in pypdf.PdfReader(io.BytesIO(TB.pdf_with(["DSPART1 buck converter"]))).pages:
        w.add_page(p)
    w.encrypt(user_password="secret", owner_password="o")
    buf = io.BytesIO()
    w.write(buf)
    try:
        ws.put_datasheet(bom, part="DSPART1", content=buf.getvalue())
    except ValueError as e:
        msg = str(e)
    else:
        raise AssertionError("a password-protected PDF was saved")
    assert "password-protected" in msg and "nothing saved" in msg and "FileNotDecrypted" not in msg, msg


if __name__ == "__main__":
    test_a_dnp_line_is_asked_of_the_assistant_but_not_of_a_paid_reader()
    test_a_password_protected_pdf_is_said_so()
    print("ok")
