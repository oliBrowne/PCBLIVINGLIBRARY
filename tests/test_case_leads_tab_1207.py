"""A part search's case that counts its leads beside the tab ('TO-263-6, D2PAK (5 Leads + Tab), TO-263BA') names the
land with that many leads: the family word D2PAK in it is KiCad's two-lead TO-263-2, which case_land answered for the
five- and seven-lead D2PAK too (LM2575D2T-5R4G, found 2026-12-07; the standard step refused it later, the case
comparisons that ask case_land did not)."""
from ecadlib import librarian as L
from ecadlib import stdparts as SP


def test_a_two_lead_dpak_or_d2pak_case_names_its_land_as_before():
    assert L.case_land("TO-263-3, D2PAK (2 Leads + Tab), TO-263AB", "U") == "TO-263-2"
    assert L.case_land("TO-252-3, DPAK (2 Leads + Tab), SC-63", "Q") == "TO-252-2"
    assert L.case_or_device_land("TO-252-3, DPAK (2 Leads + Tab), SC-63", "TO-252-3", "Q") == "TO-252-2"
    assert L.case_land("D2PAK", "U") == "TO-263-2"
    assert SP.leads_tab_clash("TO-263-3, D2PAK (2 Leads + Tab), TO-263AB", "TO-263-2") is None
    assert SP.leads_tab_clash("SOT-223", "SOT-223-3_TabPin2") is None and SP.leads_tab_clash("", "TO-263-2") is None
    assert SP.leads_tab_clash("8-SOIC (2 Leads + Tab)", "SOIC-8_3.9x4.9mm_P1.27mm") is None      # no tab land: not judged


def test_a_case_with_another_lead_count_does_not_name_the_two_lead_land():
    for case, n in (("TO-263-6, D2PAK (5 Leads + Tab), TO-263BA", 5), ("TO-263-8, D2PAK (7 Leads + Tab), TO-263CA", 7),
                    ("TO-263-4, D2PAK (3 Leads + Tab), TO-263AA", 3), ("D2PAK (5 Leads + Tab)", 5),
                    ("TO-252-4, DPAK (3 Leads + Tab)", 3), ("DPAK (4 leads+tab)", 4)):
        assert L.case_land(case, "U") is None and L.case_land(case, "Q") is None, case
        for device in ("D2PAK-5", "D2PAK", "DPAK", ""):
            assert L.case_or_device_land(case, device, "U") is None, (case, device)
    assert SP.leads_tab_clash("TO-263-6, D2PAK (5 Leads + Tab), TO-263BA", "TO-263-2") == 5
    assert SP.leads_tab_clash("D2PAK (1 Lead + Tab)", "TO-263-2") == 1


# review 2026-12-09 (F2): the case's bracketed "(5 Leads + Tab)" pattern took the name of the read's "2 Leads + Tab"
# pattern (one module global, the later one won), so a read whose own words say "D2PAK 2 Leads + Tab" without brackets
# was no longer the datasheet's two-lead name and its cut middle lead was held
LEADS2 = [{"number": "1", "side": "L", "offset": -2.54}, {"number": "3", "side": "L", "offset": 2.54}]
D2PAK_READ = {"package_type": "gullwing", "pin_count": 3, "tab": {"number": "4", "side": "R"}, "pin_positions": LEADS2,
              "body_length": {"min": 9.65, "nom": 10.16, "max": 10.67}, "body_width": {"min": 8.38, "nom": 9.0, "max": 9.65},
              "pitch": 2.54, "lead_span": {"min": 14.61, "nom": 15.24, "max": 15.88}}
D2PAK_PINS = [("1", "G"), ("2", "D"), ("3", "S"), ("4", "D")]


def test_review_1209_a_reads_two_leads_and_tab_in_any_wording_names_the_two_lead_package():
    for words in ("D2PAK 2 LEADS + TAB", "D2PAK (2 LEADS + TAB)", "TO-263 2-LEAD + TAB", "D2PAK, 2 LEADS AND TAB",
                  "DPAK 2 LEADS PLUS THE TAB", "D2PAK 2 LEADS & TAB"):
        assert SP._two_leads_said(words, "TO-263") and SP._two_leads_said(words, "TO-252"), words
    for name in ("D2PAK 2 Leads + Tab", "D2PAK (2 Leads + Tab)", "D2PAK, 2 leads and tab"):
        read = dict(D2PAK_READ, name=name)
        assert SP.identify_tab(read, D2PAK_PINS, "TO-263-2")[0] == "TO-263-2", name
        assert SP.stub_unconfirmed(read, "TO-263-2", D2PAK_PINS, "TO-263-2") is None, name


def test_review_1209_three_leads_beside_the_tab_still_stop_the_boms_two_and_the_case_rule_stays_bracketed():
    for name in ("D2PAK 3 Leads + Tab", "D2PAK (3 Leads + Tab)", "D2PAK, 3 leads and tab", "D2PAK 5 LEADS PLUS TAB"):
        read = dict(D2PAK_READ, name=name)
        assert not SP._two_leads_said(name.upper(), "TO-263"), name
        assert SP.identify_tab(read, D2PAK_PINS, "TO-263-2")[0] != "TO-263-2", name
    assert SP.leads_tab_clash("TO-263-8, D2PAK (7 Leads + Tab), TO-263CA", "TO-263-2") == 7      # two digits too
    assert SP.leads_tab_clash("TO-263-6, D2PAK (5 Leads+Tab)", "TO-263-2") == 5
    assert SP.leads_tab_clash("D2PAK, 5 leads and tab", "TO-263-2") is None    # a case text says it in brackets only


def test_review_1209_no_module_level_name_is_bound_twice():
    """The root of F2: two module globals of one name, the later silently replacing the earlier for every user. A
    rebinding that reads the name itself (a transform of the first value) is one name on purpose. Every module since
    2026-12-22: two branches had each given librarian.py a _COLOUR of its own, and git joined them with no conflict."""
    import ast, collections
    from pathlib import Path
    for f in sorted(Path(SP.__file__).parent.glob("*.py")):
        seen = collections.defaultdict(list)
        for node in ast.parse(f.read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                seen[node.name].append(node)
            elif isinstance(node, ast.Assign):
                for tg in node.targets:
                    for el in (tg.elts if isinstance(tg, ast.Tuple) else [tg]):
                        if isinstance(el, ast.Name):
                            seen[el.id].append(node)
        twice = sorted(n for n, nodes in seen.items() if len(nodes) > 1 and not all(
            any(isinstance(x, ast.Name) and x.id == n for x in ast.walk(v.value)) for v in nodes[1:] if isinstance(v, ast.Assign)))
        assert not twice, (f.name, twice)
