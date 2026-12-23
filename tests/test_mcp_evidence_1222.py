"""What holds a part when the evidence came from the assistant, and what a re-run must not lose (MCP review 2026-12-22):
a datasheet link in a BOM the assistant uploaded, a sibling part's sheet, a person's rejection, the sign-off policy.
    python3 -m tests.run_all test_mcp_evidence_1222"""
import copy, json
from pathlib import Path
from unittest import mock

from ecadlib import confirm as CF, datasheet as D, ds_assistant as DA, librarian as L, messages as MS
from ecadlib.app import Workspace
from tests import test_crosscheck as TC, test_datasheet as TD, test_datasheet_batch as TB, test_ds_assistant as TA
from tests.fixtures_lite import lite
from tests.test_mcp_assistant_reads import _body, _rpc, _waiting

PART = "TPS62130RGTR"
ELSEWHERE, MAKER = "https://files.example.com/a.pdf", "https://www.ti.com/lit/ds/symlink/tps62130.pdf"
MOUSER = "https://www.mouser.com/datasheet/2/405/a.pdf"
NAMES = {str(p["num"]): p["name"] for p in TD.GOOD["pins"]}


def _bom(link, part=PART):
    return ("Designator,Quantity,Value,Footprint,Manufacturer,MPN,Datasheet,Description\n"
            f"U1,1,{part},,Texas Instruments,{part},{link},Buck converter\n")


def _pdf(head="TPS62130 step-down converter"):
    """Three pages with a running header; page 2 is the pin table the reads agree with."""
    import io, pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    pages = [[head, "Device comparison: TPS62130 3 A  TPS62140 2 A"],
             [head, "Pin Functions", "PIN NAME NO. TYPE DESCRIPTION"]
             + [f"{NAMES[n]} {n} I/O terminal {NAMES[n]}" for n in sorted(NAMES, key=int)],
             [head, "Package outline RGT0016C VQFN-16 3.0 x 3.0 mm pitch 0.5 mm exposed pad 1.68 x 1.68 mm"]]
    w = pypdf.PdfWriter()
    font = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject(
        "/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")}))
    for lines in pages:
        page, cs = w.add_blank_page(612, 792), DecodedStreamObject()
        cs.set_data(("BT /F1 10 Tf 40 760 Td 12 TL\n" + "\n".join(f"({x}) Tj T*" for x in lines) + "\nET").encode())
        page[NameObject("/Contents")] = w._add_object(cs)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def _ws(d, links=(), pdf=None):
    ws = Workspace(d, [], providers=["digikey"], offline=True)
    for url in links:
        D.PdfStore(ws.root / "http_cache", TB.PdfHTTP({url: pdf or _pdf()}), offline=False).fetch(url)
    return ws


def _upload(ws, text, name="board.csv"):
    return _body(_rpc(ws, [("upload_bom", {"filename": name, "content": text})])[1])["bom"]


def _item(ws, bom, part=PART):
    plan = json.loads((ws._librarian_dir(ws._bom_path(bom)) / "plan.json").read_text(encoding="utf-8"))
    return next((i for i in plan if i["name"] == part), None)


def _look(span="3.0"):
    """The separate look at the package drawing (ecadlib.drawing_read): the leads the part's pads are built for."""
    dim = lambda kind, axis, v: {"text": v, "value": v, "min": "", "max": "", "axis": axis, "kind": kind, "sure": True}
    return {"lands": [], "notes": "", "outlines": [{
        "page": 1, "title": "VQFN-16", "for_part": "yes", "pads_drawn": 17, "generic": False, "unit": "mm", "view": "bottom",
        "pins": {"left": [], "right": [], "top": [], "bottom": []}, "dims": [
            dim("lead_span", "both", span), dim("lead_width", "both", "0.24"), dim("lead_length", "both", "0.4"),
            dim("lead_pitch", "both", "0.5"), dim("exposed_size", "both", "1.68")]}]}


def _read(ws, bom, part=PART, look=None):
    """Both reads and the look at the drawing answered, agreeing with each other and with the PDF's text -> the part as the plan has it."""
    first = copy.deepcopy(TC.first())
    for p in first["pins"]:
        if "page" in p:
            p["page"] = 2
    check = TC.check_answer(pins=[{"num": n, "name": NAMES[n]} for n in sorted(NAMES, key=int)])
    with TB.patched(TA._api()):
        for _ in range(4):
            w = _waiting(ws, bom)[1].get(part)
            if not w:
                break
            got = _rpc(ws, [("assistant_answer", {"bom": bom, "id": w["id"], "answer":
                                                  D.to_wire(first) if w["kind"] == "first" else
                                                  look or _look() if w["kind"] == "pads" else check})])[1]
            assert not got["isError"], got
    return _item(ws, bom, part)


# ---------------------------------------------------------------- A: a link in a BOM the assistant uploaded
@lite
def test_a_link_in_a_bom_the_assistant_uploaded_waits_for_a_person(tmp_path):
    ws = _ws(tmp_path / "a", [ELSEWHERE])
    it = _read(ws, _upload(ws, _bom(ELSEWHERE)))
    line = next((str(h) for h in it["hold_reasons"] + it["librarian"]["review"]
                 if "the BOM your assistant uploaded" in str(h)), "")
    assert it["status"] == "held" and ELSEWHERE in line, (it["status"], it["hold_reasons"], it["librarian"])
    assert L.unsure_read(line) and L.not_this_part(line)
    assert f"link {ELSEWHERE} came from the BOM your assistant uploaded" in MS.explain_all([line])[0]["text"], line
    # the person then uploads the same BOM on the page: the link is theirs, and the part is looked at again
    assert _read(ws, str(ws.save_upload("board.csv", _bom(ELSEWHERE).encode())))["status"] == "ready"
    # an upload by the assistant that continues the person's BOM of that name, with another link: held
    other = "https://files.example.com/b.pdf"
    D.PdfStore(ws.root / "http_cache", TB.PdfHTTP({other: _pdf("TPS62130 converter")}), offline=False).fetch(other)
    assert _read(ws, _upload(ws, _bom(other)))["status"] != "ready"


@lite
def test_a_maker_or_distributor_link_in_that_bom_still_releases(tmp_path):
    for n, link in enumerate((MAKER, MOUSER)):
        ws = _ws(tmp_path / str(n), [link])
        it = _read(ws, _upload(ws, _bom(link)))
        assert it["status"] == "ready", (link, it["hold_reasons"], it["librarian"])


@lite
def test_two_agreeing_reads_wait_for_the_look_at_the_drawing(tmp_path):
    ws = _ws(tmp_path, [MAKER])
    it = _read(ws, _upload(ws, _bom(MAKER)), look=_look("4.0"))          # both reads took a package 1 mm too small
    assert it["status"] == "held" and any("do not fit the maker's drawing" in h for h in it["hold_reasons"]), it["hold_reasons"]


def test_which_links_of_that_bom_are_trusted():
    it = {"bom_from": "assistant", "parameters": [{"name": "ComponentLink2URL", "value": ELSEWHERE}]}
    ln = {"mpn": PART, "manufacturer": "Texas Instruments", "datasheet": ELSEWHERE}
    where = dict(D.datasheet_urls(it, ln, {}, {}))
    assert where[ELSEWHERE] == DA.BOM_LINK, where
    assert list(where)[-1] == ELSEWHERE and len(where) > 1, where      # the maker's own address is tried first
    assert dict(D.datasheet_urls(it, ln, {"src": "digikey", "src_datasheet": ELSEWHERE}, {}))[ELSEWHERE] == "digikey datasheet link"
    marked = dict(ln, datasheet_from=DA.BOM_LINK)      # (each line of such a BOM as read_bom gives it: bom_triage.not_the_persons)
    assert dict(D.datasheet_urls(it, marked, {}, {}))[ELSEWHERE] == DA.BOM_LINK and not D.own_link(DA.BOM_LINK)
    assert dict(D.datasheet_urls(it, marked, {"src": "digikey", "src_datasheet": ELSEWHERE}, {}))[ELSEWHERE] == "digikey datasheet link"
    assert dict(D.datasheet_urls({}, ln, {}, {}))[ELSEWHERE] == "BOM"
    prov = lambda url, **k: {"where": DA.BOM_LINK, "url": url, "final_url": url, **k}
    assert DA.bom_link(prov(ELSEWHERE), "Texas Instruments") and DA.bom_link(prov(MAKER), "Murata")
    assert DA.bom_link(prov(MAKER, final_url=ELSEWHERE), "Texas Instruments")            # an address that leads elsewhere
    assert DA.bom_link(prov("https://web.archive.org/x", archived={"of": ELSEWHERE}), "Texas Instruments")
    assert DA.bom_link(prov("https://web.archive.org/x", archived={"of": MAKER}), "Texas Instruments") is None
    assert DA.bom_link(prov(MAKER), "Texas Instruments") is None and DA.bom_link(prov(MOUSER), "TI") is None
    assert DA.bom_link(dict(prov(ELSEWHERE), where="BOM"), "Texas Instruments") is None


@lite
def test_the_mark_of_an_assistants_bom_is_kept_and_not_listed(tmp_path):
    ws = _ws(tmp_path)
    mine, theirs = str(ws.save_upload("board.csv", _bom(MAKER).encode())), _upload(ws, _bom(ELSEWHERE))
    assert not DA.assistant_bom(ws._bom_path(mine)) and DA.assistant_bom(ws._bom_path(theirs))
    assert sorted(ws._uploaded_boms()) == sorted([mine, theirs])
    for bom, marked in ((theirs, True), (mine, False)):                # a table exported from it can be given back as a BOM
        with TB.patched(TA._api()):
            _waiting(ws, bom)
        assert DA.assistant_bom(ws.root / ws.export_parts(bom, include_held=True)["file"]) is marked


def test_a_free_check_against_such_a_link_waits_for_a_person():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        run = L.Run(Path(d) / "out", TB.PdfHTTP({ELSEWHERE: _pdf()}), None, [], ["kicad"])
        ln = {"mpn": "XX62130", "datasheet": ELSEWHERE}
        st = {"verify": [], "found": {}, "maker": "Texas Instruments"}
        run.datasheet_pdf({"name": "TPS62130", "bom_from": "assistant"}, ln, {}, st, "TPS62130")
        assert len(st["verify"]) == 1 and "the BOM your assistant uploaded" in st["verify"][0], st
        st["verify"] = []
        assert run.datasheet_pdf({"name": "TPS62130"}, ln, {}, st, "TPS62130")[0] and st["verify"] == [], st


# ---------------------------------------------------------------- B: a sibling part's sheet
SIBLING, SIB_LINK = "TPS62140 step-down converter", "https://www.ti.com/lit/ds/symlink/tps62140.pdf"


@lite
def test_a_siblings_sheet_handed_over_waits_also_from_the_makers_site(tmp_path):
    ws = _ws(tmp_path / "a")
    bom = str(ws.save_upload("board.csv", _bom("").encode()))
    with TB.patched(TA._api()):
        _waiting(ws, bom)
        with mock.patch.object(D.PdfStore, "fetch", lambda *a, **k: (_pdf(SIBLING), {"url": SIB_LINK, "final_url": SIB_LINK})):
            got = _body(_rpc(ws, [("put_datasheet", {"bom": bom, "part": PART, "url": SIB_LINK})])[1])
    assert "names TPS62140, not TPS62130RGTR" in got["note"] and "waits for a person" in got["note"], got
    it = _read(ws, bom)
    line = next((str(h) for h in it["hold_reasons"] if "names TPS62140" in str(h)), "")
    assert it["status"] == "held" and line, (it["status"], it["hold_reasons"], it["librarian"])
    assert L.not_this_part(line) and "TPS62140" in MS.explain_all([line])[0]["text"], MS.explain_all([line])


@lite
def test_a_siblings_sheet_on_the_makers_site_in_the_assistants_bom_waits(tmp_path):
    """The security audit's a1d: the link is on the maker's site, the sheet is a sibling's."""
    ws = _ws(tmp_path / "a", [SIB_LINK], _pdf(SIBLING))
    it = _read(ws, _upload(ws, _bom(SIB_LINK)))
    assert it["status"] == "held" and "names TPS62140" in str(it["hold_reasons"]), it["hold_reasons"]
    # a distributor's family sheet is often headed by one member (audit s1: 5 of 217 right sheets): not asked there,
    # nor for a link in the person's own BOM. The link is no question then; the pin table still is: one headed for the
    # sibling alone confirms no pin names (pin_text.sister_doubt), so the two reads wait for a person as unchecked
    ws = _ws(tmp_path / "b", [MOUSER], _pdf(SIBLING))
    b = _read(ws, _upload(ws, _bom(MOUSER)))
    ws = _ws(tmp_path / "c", [SIB_LINK], _pdf(SIBLING))
    c = _read(ws, str(ws.save_upload("board.csv", _bom(SIB_LINK).encode())))
    for it in (b, c):
        assert "names TPS62140" not in str(it["hold_reasons"]) and DA.LINK_LINE not in str(it["hold_reasons"]), it["hold_reasons"]
        assert it["status"] == "held" and it["cross_check"]["pins"] == "unchecked", it
    ws = _ws(tmp_path / "d", [MOUSER])                # the same link with the part's own sheet: nothing left to ask
    assert _read(ws, _upload(ws, _bom(MOUSER)))["status"] == "ready"


# ---------------------------------------------------------------- C: a person's rejection outlives the plan's line
ANN, BOB = "Ann Lee <ann@example.com>", "Bob Ray <bob@example.com>"
OTHER_LINE = "R1,1,10k,Resistor_SMD:R_0603_1608Metric,YAGEO,RC0603FR-0710KL,,10k 1% 0603\n"


def _run(ws, text, name="board.csv"):
    """The BOM as the person runs it on the page, already read and ready -> its path."""
    bom = str(ws.save_upload(name, text.encode()))
    _read(ws, bom)
    return bom


def _decide(ws, bom, decision, who, comment="pin 9 is V3"):
    ws.approve_part(bom, PART, decision, who, comment=comment)


@lite
def test_a_rejection_holds_the_part_when_its_line_comes_back(tmp_path):
    ws = _ws(tmp_path, [ELSEWHERE])
    full = _bom(ELSEWHERE) + OTHER_LINE
    bom = _run(ws, full)
    assert _item(ws, bom)["status"] == "ready"
    _decide(ws, bom, "reject", ANN)
    ws.release_check(bom)
    assert _item(ws, bom)["status"] == "awaiting_approval" and len(_item(ws, bom)["approvals"]) == 1   # not added twice
    _run(ws, full.splitlines(True)[0] + OTHER_LINE)                              # without the line, then with it again
    bom = _run(ws, full)
    it = _item(ws, bom)
    assert it["status"] == "awaiting_approval" and "Ann Lee" in str(it["approval"]["missing"]), it.get("approval")
    assert "pin 9 is V3" in str(it["approval"]["missing"]) and "board" in str(it["approval"]["missing"])
    _decide(ws, bom, "approve", BOB)                                             # only she takes it back
    assert _item(ws, bom)["status"] == "awaiting_approval"
    _decide(ws, bom, "approve", ANN)
    assert _item(ws, bom)["status"] == "ready"
    _run(ws, full.splitlines(True)[0] + OTHER_LINE)
    it = _item(ws, _run(ws, full))
    assert it["status"] == "ready" and not it.get("approvals"), it.get("approvals")   # approvals are not carried over


@lite
def test_a_rejection_holds_the_part_in_a_bom_of_another_name(tmp_path):
    ws = _ws(tmp_path, [ELSEWHERE])
    first = _run(ws, _bom(ELSEWHERE))
    _decide(ws, first, "reject", ANN)
    bom = _run(ws, _bom(ELSEWHERE), "renamed.csv")
    it = _item(ws, bom)
    assert it["status"] == "awaiting_approval" and "board" in str(it["approval"]["missing"]), it.get("approval")
    from ecadlib import release_check as RC
    assert RC.publish_problems(it, ws._librarian_dir(ws._bom_path(bom)))
    third = _run(ws, _bom(ELSEWHERE), "third.csv")
    _decide(ws, bom, "approve", ANN)
    assert _item(ws, bom)["status"] == "ready"
    for b, status in ((bom, "ready"), (third, "ready"), (first, "awaiting_approval")):    # taken back: for the libraries
        ws.release_check(b)                                                # it was carried to; not her own record's
        assert _item(ws, b)["status"] == status, (b, _item(ws, b).get("approval"))


def _plan(root, name, part, mpn, maker, audit=()):
    d = Path(root) / "librarian" / name
    d.mkdir(parents=True, exist_ok=True)
    if audit:
        (d / "approvals_audit.jsonl").write_text("".join(json.dumps(e) + "\n" for e in audit) + "{broken\n")
    return d, {"name": part, "status": "ready", "parameters": [{"name": "Manufacturer Part Number", "value": mpn},
                                                                {"name": "Manufacturer", "value": maker}]}


@lite
def test_a_rejection_stays_with_the_same_part_only(tmp_path):
    from ecadlib import approvals as AP
    no = {"ts": "2026-12-01T00:00:00+00:00", "part": "CH340C", "who": ANN, "decision": "reject", "comment": "wrong",
          "result": "recorded", "hash": "v2:0", "mpn": "CH340C", "maker": "WCH"}
    _plan(tmp_path, "a", "CH340C", "CH340C", "WCH", [no])

    def rejected(part, mpn, maker, more=(), folder="b"):
        d, it = _plan(tmp_path, folder, part, mpn, maker, more)
        AP.post_check([it], d)
        AP.post_check([it], d)
        assert len(it.get("approvals") or []) <= 1, it
        return it["status"] == "awaiting_approval"
    assert rejected("CH340C", "CH340C", "WCH") and rejected("CH340C", "ch340c", "") and rejected("U1-CH340C", "CH340C", "WCH")
    assert not rejected("CH340N", "CH340N", "WCH") and not rejected("CH340C", "CH340C", "Texas Instruments")
    assert not rejected("CH340C", "CH340G", "WCH") and not rejected("CH340C", "CH340C", "WCH", folder="../elsewhere/b")
    yes = dict(no, ts="2026-12-02T00:00:00+00:00", decision="approve", comment="")
    for e, holds in ((dict(yes, who=BOB), True), (dict(yes, result="refused: no"), True), (yes, False)):
        assert rejected("CH340C", "CH340C", "WCH", [e], "c") is holds, e
    # a log an older ecadlib wrote has no part number or maker: the plan's part name decides
    (tmp_path / "librarian/c/approvals_audit.jsonl").unlink()
    _plan(tmp_path, "a", "", "", "", [{k: v for k, v in no.items() if k not in ("mpn", "maker")}])
    assert rejected("CH340C", "CH340C", "WCH") and not rejected("CH340N", "CH340N", "WCH")


# ---------------------------------------------------------------- D: the sign-off policy of a workspace
@lite
def test_a_policy_in_the_workspace_folder_covers_every_plan(tmp_path):
    ws = _ws(tmp_path, [ELSEWHERE])
    bom = _run(ws, _bom(ELSEWHERE))
    assert _item(ws, bom)["status"] == "ready"
    (ws.root / "approvals.json").write_text('{"required": 1}')
    ws.release_check(bom)
    assert _item(ws, bom)["status"] == "awaiting_approval"
    assert ws.approval_status(bom)["policy_file"] == "approvals.json"
    (ws._librarian_dir(ws._bom_path(bom)) / "approvals.json").write_text('{"required": 0}')    # its own one wins
    ws.release_check(bom)
    assert _item(ws, bom)["status"] == "ready"


@lite
def test_a_new_name_does_not_drop_the_policy_beside_another_plan(tmp_path):
    from ecadlib import release_check as RC
    ws = _ws(tmp_path, [MAKER])
    first = _run(ws, _bom(MAKER))
    policy = ws._librarian_dir(ws._bom_path(first)) / "approvals.json"
    policy.write_text('{"required": 2}')
    bom = _upload(ws, _bom(MAKER), "renamed.csv")
    it, base = _read(ws, bom), ws._librarian_dir(ws._bom_path(bom))
    said = str(it["approval"]["missing"])
    assert it["status"] == "awaiting_approval" and "board@csv/approvals.json" in said and "copy" in said.lower(), said
    assert "sign-off: awaiting approval" in str(RC.publish_problems(dict(it, status="ready"), base))
    assert ws.approval_status(bom)["awaiting_approval"] == 1
    _decide(ws, bom, "approve", ANN)                                   # one approval does not stand in for that policy
    _decide(ws, bom, "approve", BOB)
    assert _item(ws, bom)["status"] == "awaiting_approval"
    (base / "approvals.json").write_text(policy.read_text())           # copied: the approvals given count
    ws.release_check(bom)
    assert _item(ws, bom)["status"] == "ready"
    (base / "approvals.json").unlink()
    policy.write_text('{"required": 0}')                               # a policy that asks for nothing asks nothing here
    ws.release_check(bom)
    assert _item(ws, bom)["status"] == "ready"
    policy.write_text('{"required": ')                                 # one that cannot be read might ask
    ws.release_check(bom)
    assert _item(ws, bom)["status"] == "awaiting_approval"


# ---------------------------------------------------------------- E: merging duplicates never makes a held part ready
@lite
def test_merging_duplicates_leaves_a_held_part_held(tmp_path):
    """A held part whose own footprint file is missing or fails a check was given another part's file and went ready."""
    from ecadlib import release_check as RC
    from tests.test_release_check import make
    ws = _ws(tmp_path)
    bom = str(ws.save_upload("board.csv", _bom("").encode()))
    base = ws._librarian_dir(ws._bom_path(bom))
    base.mkdir(parents=True)
    items = [make(base), make(base, name="PART2", fp_name="SOIC-8_3.9x4.9mm_P1.27mm_COPY")]
    items[1]["parameters"] = [dict(p, value="PART2") if p["name"] == "Manufacturer Part Number" else p
                              for p in items[1]["parameters"]]
    (base / items[1]["footprint"]["file"]).unlink()                    # (its .kicad_mod is there: the same pads)
    RC.apply(items, base)
    assert [i["status"] for i in items] == ["ready", "held"], items
    items = [dict(i, librarian={"review": [], "tried": []}) for i in items]
    (base / "plan.json").write_text(json.dumps(items))
    r = ws.find_duplicates(bom, merge=True)
    now = _item(ws, bom, "PART2")
    assert now["status"] == "held" and now["footprint"]["ref"] == "SOIC-8_3.9x4.9mm_P1.27mm_COPY", (now, r["mapping"])
    assert any("PART2" in m["note"] and "held" in m["note"] for m in r["mapping"]), r["mapping"]


# ---------------------------------------------------------------- the independent review of these fixes (2026-12-22)
@lite
def test_another_maker_or_a_packing_tail_does_not_drop_a_rejection_in_an_assistants_bom(tmp_path):
    from ecadlib import approvals as AP
    no = {"ts": "2026-12-01T00:00:00+00:00", "part": "TPS62130RGTR", "who": ANN, "decision": "reject", "comment": "wrong",
          "result": "recorded", "hash": "v2:0", "mpn": "TPS62130RGTR", "maker": "Texas Instruments"}
    _plan(tmp_path, "a", "TPS62130RGTR", "TPS62130RGTR", "Texas Instruments", [no])

    def rejected(mpn, maker, by):
        d, it = _plan(tmp_path, "b", mpn, mpn, maker)
        it.update({"bom_from": by} if by else {})
        AP.post_check([it], d)
        return it["status"] == "awaiting_approval"
    assert rejected("TPS62130RGTR", "Murata", "assistant") and rejected("TPS62130RGTR/NOPB", "TI", "assistant")
    assert not rejected("TPS62130RGTR", "Murata", None) and not rejected("TPS62140RGTR", "TI", "assistant")


@lite
def test_a_long_log_is_read_through_once(tmp_path):
    """1000 parts against 20 logs of 1000 decisions took 23 s."""
    import time
    from ecadlib import approvals as AP
    row = {"ts": "2026-12-01T00:00:00+00:00", "who": ANN, "comment": "", "result": "recorded", "hash": "v2:0", "maker": "TI"}
    for k in range(10):
        _plan(tmp_path, f"a{k}", "X", "X", "TI", [dict(row, part=f"P{n}", mpn=f"P{n}", decision="approve" if n else "reject")
                                                    for n in range(1000)])
    d, it = _plan(tmp_path, "b", "P0", "P0", "TI")
    items = [copy.deepcopy(it) for _ in range(1000)]
    for n, i in enumerate(items[1:], 1):
        i["name"] = f"P{n}"
        next(p for p in i["parameters"] if p["name"] == "Manufacturer Part Number")["value"] = f"P{n}"
    AP._logged(d)                                                      # (reading the files is not what is timed)
    t = time.time()
    AP.carry_rejects(items, d)
    assert time.time() - t < 5 and items[0]["approvals"] and not any(i.get("approvals") for i in items[1:])


def test_a_forum_is_not_the_makers_or_the_distributors_site():
    for u in ("https://e2e.ti.com/cfs-file/x.pdf", "https://e2echina.ti.com/x.pdf", "https://community.st.com/x.pdf",
              "https://ez.analog.com/x.pdf", "https://forum.digikey.com/x.pdf", "https://www.element14.com/community/x.pdf"):
        assert not DA.vouched_site(u) and not DA.own_links([(u, DA.BOM_LINK)]), u
    for u, m in (("https://www.ti.com/lit/ds/symlink/a.pdf", "TI"), ("https://www.ti.com.cn/cn/lit/gpn/a", "Texas Instruments"),
                 ("https://product.tdk.com/a.pdf", "TDK"), ("https://www.yageo.com/a.pdf", "Yageo"),
                 ("https://www.mouser.com/datasheet/2/a.pdf", "Yageo")):
        assert DA.vouched_site(u, m), u
    assert not DA.vouched_site("https://nottdk.com/a.pdf", "TDK") and not DA.vouched_site("https://www.tdk.com/a.pdf", "TI")


@lite
def test_a_policy_on_one_bom_does_not_stop_the_persons_other_boms(tmp_path):
    ws = _ws(tmp_path, [MAKER])
    first = _run(ws, _bom(MAKER))
    (ws._librarian_dir(ws._bom_path(first)) / "approvals.json").write_text('{"required": 1}')
    other = _run(ws, _bom(MAKER), "other.csv")
    assert _item(ws, other)["status"] == "ready"


@lite
def test_ecadlibs_own_reports_of_an_assistants_bom_are_the_assistants_too(tmp_path):
    """reports/triage_<bom>.csv and the plan folder's csv files are BOMs as well: run as one, the mark was gone, and with it
    the policy and the hold."""
    ws = _ws(tmp_path, [MAKER])
    for bom, theirs in ((_upload(ws, _bom(MAKER), "renamed.csv"), True), (str(ws.save_upload("mine.csv", _bom(MAKER).encode())), False)):
        ws.triage(bom)
        report = ws.root / "reports" / f"triage_{ws._key(ws._bom_path(bom))}.csv"
        assert report.is_file() and DA.assistant_bom(report) is theirs, bom
        ws.librarian_run(bom, ai=False)
        copies = [f for f in ws._librarian_dir(ws._bom_path(bom)).rglob("*.csv")]
        with CF.over_mcp("librarian_run"):                             # any table ecadlib wrote, run by the assistant
            assert copies and all(DA.assistant_bom(f, ws.root) for f in copies), copies
            assert not DA.assistant_bom(ws.root / "own.csv", ws.root) and not DA.assistant_bom(ws._bom_path(str(ws.save_upload("p.csv", b"a,b"))), ws.root)
        assert not any(DA.assistant_bom(f, ws.root) for f in copies), "run by the person: their choice"


def test_a_forum_path_is_seen_however_it_is_written():
    for u in ("https://www.ti.com//community/a.pdf", "https://www.ti.com/%63ommunity/a.pdf", "https://www.st.com/en/community/a.pdf"):
        assert not DA.vouched_site(u), u


@lite
def test_a_table_ecadlib_exported_is_not_the_persons_bom_when_the_assistant_runs_it(tmp_path):
    ws = _ws(tmp_path, [ELSEWHERE])
    out = ws.root / "altium" / "board@csv" / "ecadlib.csv"
    out.parent.mkdir(parents=True)
    out.write_text(_bom(ELSEWHERE))
    bom = ws.rel(out)
    _rpc(ws, [("librarian_run", {"bom": bom})])
    assert _item(ws, bom).get("bom_from") == "assistant"
    ws.librarian_run(bom, ai=False)                                    # the person runs it on the page
    assert _item(ws, bom).get("bom_from") is None


@lite
def test_a_persons_bom_in_their_own_folder_of_the_workspace_stays_theirs(tmp_path):
    """Review 6 (A, F1): every sub-folder but uploads/ counted as ecadlib's own, so <workspace>/hardware/board.csv, the
    person's own BOM, was held for "the BOM your assistant uploaded" when their assistant ran it."""
    ws = _ws(tmp_path, [ELSEWHERE])
    for own in ("hardware", "boms/rev B"):
        f = ws.root / own / "board.csv"
        f.parent.mkdir(parents=True)
        f.write_text(_bom(ELSEWHERE))
        with CF.over_mcp("librarian_run"):
            assert not DA.assistant_bom(f, ws.root), own
        _rpc(ws, [("librarian_run", {"bom": ws.rel(f)})])
        assert _item(ws, ws.rel(f)).get("bom_from") is None, own


@lite
def test_an_assistants_upload_renamed_or_saved_again_in_its_folder_is_still_the_assistants(tmp_path):
    """Review 6 (A, F4): the mark stays with the old name (board.csv opened in Excel and saved as "board rev B.csv"), so the
    assistant's link was the person's: the part was released, nobody asked."""
    ws = _ws(tmp_path, [ELSEWHERE])
    f = ws.root / _upload(ws, _bom(ELSEWHERE))
    f.with_name("board rev B.csv").write_bytes(f.read_bytes())
    it = _read(ws, ws.rel(f.with_name("board rev B.csv")))
    assert it["status"] == "held" and it["bom_from"] == "assistant" and any(DA.LINK_LINE in r for r in it["hold_reasons"]), it
