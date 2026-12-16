"""Findings of the 2026-11-25 full code review, datasheet checks (the shared store's finding went with the store on
2026-12-15). Plain functions, no pytest needed:
python3 -m tests.run_all test_review1125_checks"""
from ecadlib import pin_drawing as PD
from tests.fixtures_lite import lite


GATE = {"1": "VCC", "2": "IN", "3": "SD", "4": "COM", "5": "LO", "6": "VS", "7": "HO", "8": "VB"}
DUAL = {"1": "OUT", "2": "IN-", "3": "IN+", "4": "VEE", "5": "GND", "6": "REF", "7": "VCC", "8": "EN"}


def test_one_rail_name_on_two_pins_is_no_class_match():
    # review 2026-11-25 (r3 F1): a symbol with VCC on pins 1 and 6 where the part has VCC and VS took the drawing's VS
    # as 'the only positive rail'; the same for GND on 4 and 5 where the part has VEE on 4
    sym = [(k, "VCC" if k == "6" else v) for k, v in GATE.items()]
    assert ("6", "VCC", "VS") in PD.compare("other", sym, GATE)
    sym = [(k, "GND" if k == "4" else v) for k, v in DUAL.items()]
    assert ("4", "GND", "VEE") in PD.compare("other", sym, DUAL)
    assert PD.compare("other", list(GATE.items()), GATE) == []


def test_a_rail_spelt_differently_still_matches_by_class():
    sym = [("1", "VIN"), ("2", "GND"), ("3", "EN"), ("4", "NC"), ("5", "VOUT")]
    drawn = {"1": "IN", "2": "GND", "3": "EN", "4": "NC", "5": "OUT"}
    assert PD.compare("other", sym, drawn) == [], PD.compare("other", sym, drawn)


def test_a_blank_drawing_label_does_not_confirm_a_symbol_nc():
    # review 2026-11-25 (r3 F6): a symbol's NC on the part's EN pin agreed with an unlabelled terminal
    sym = [("1", "VIN"), ("2", "GND"), ("3", "NC"), ("4", "OUT")]
    assert PD.compare("other", sym, {"1": "VIN", "2": "GND", "3": "", "4": "OUT"})
    assert PD.compare("other", sym, {"1": "VIN", "2": "GND", "3": "NC", "4": "OUT"}) == []


def test_a_service_url_is_read_as_the_http_client_reads_it():
    # review 2026-11-25 (r4 F4): NEXAR_TOKEN_URL 'https://evil.example\@identity.nexar.com/...' passed the same-host
    # check (urlsplit reads identity.nexar.com) while the HTTP client connects to evil.example
    from ecadlib import keyhosts as K
    dflt = "https://identity.nexar.com/connect/token"
    said = []
    assert K.service_url("X", dflt, {"X": "https://evil.example\\@identity.nexar.com/x"}, same_host=True,
                         warn=said.append) == dflt and said
    assert K.service_url("X", dflt, {"X": "https://identity.nexar.com/v2"}, same_host=True) == "https://identity.nexar.com/v2"
    assert K.service_url("X", dflt, {"X": "http://127.0.0.1:8000/t"}) == "http://127.0.0.1:8000/t"


@lite
def test_confirm_records_the_name_it_showed(tmp_path, monkeypatch):
    # review 2026-11-25 (r4 F3): the prompt named the person from the workspace's settings, the record was made under
    # the name a git config in the library folder gave
    import json
    import subprocess
    from ecadlib import confirm as CF
    monkeypatch.setenv("ECADLIB_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("ECADLIB_USER", "")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitglobal"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    (tmp_path / "gitglobal").write_text("[user]\n\tname = Ann Lee\n\temail = ann@example.com\n")
    ws = tmp_path / "ws"
    lib = ws / "librarian" / "bom"
    lib.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(lib)], check=True)
    subprocess.run(["git", "-C", str(lib), "config", "user.name", "Mallory"], check=True)
    subprocess.run(["git", "-C", str(lib), "config", "user.email", "mallory@evil.example"], check=True)
    plan = lib / "plan.json"
    plan.write_text(json.dumps([{"name": "R1", "status": "awaiting_approval", "symbol": {}, "footprint": {}}]))
    r = None
    with CF.over_mcp("approve_part"):
        try:
            CF.ask_decision(ws, plan, "bom.csv", "R1", "approve")
        except CF.NeedsPerson as e:
            r = e.request
    from ecadlib.ui import server as S                # answered on the page since the decision of 2026-12-01
    (shown,) = S.confirm_list(ws)["waiting"]
    assert "Ann Lee" in shown["asks"], shown
    S.confirm_answer(ws, {"id": r["id"], "answer": "yes", "shown": shown["shown"]})
    who = [a.get("who") for a in json.loads(plan.read_text())[0].get("approvals") or []]
    assert who and all("Ann Lee" in str(w) for w in who), who


def test_the_second_read_compares_each_function_s_active_low_mark():
    # review 2026-11-25 (r3 F2): compare_pins read no mark in a multi-function name ('~{RESET}/PB5' agreed with
    # 'RESET/PB5'); pin_drawing already compared them function by function
    from ecadlib import crosscheck as CC
    base = [("1", "PB0"), ("2", "PB1"), ("3", "PB2"), ("4", "GND")]
    for a, b in (("~{RESET}/PB5", "RESET/PB5"), ("PB5/~{RESET}", "PB5/RESET"), ("RESET/PB5", "~{RESET}/PB5")):
        assert any(d["field"] == "pin_names" for d in CC.compare_pins(base + [("5", a)], base + [("5", b)])), (a, b)
    assert CC.compare_pins(base + [("5", "~{RESET}/PB5")], base + [("5", "PB5/~{RESET}")]) == []
    assert CC.compare_pins(base + [("5", "SDA/PB5")], base + [("5", "PB5/SDA")]) == []


def test_a_rail_on_several_pins_spelt_differently_still_matches():
    # self-review 2026-11-25: VSS on 2 and 4 is the drawing's GND on 2 and 4 (one name of the class on each side)
    sym = [("1", "IN"), ("2", "VSS"), ("3", "EN"), ("4", "VSS")]
    assert PD.compare("other", sym, {"1": "IN", "2": "GND", "3": "EN", "4": "GND"}) == []
    assert PD.compare("other", [("1", "VIN"), ("2", "VIN"), ("3", "GND")], {"1": "IN", "2": "IN", "3": "GND"}) == []
