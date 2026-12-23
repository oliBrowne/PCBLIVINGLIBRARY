"""Findings of the 2026-12-06 full code review, release side (D1 D2 D3 of r3_datasheet, R1 R2 R3 R4 of r1_release).
Each reviewer case that must stay held is a test, with an ordinary right input beside it that is still released.
Plain functions, no pytest needed: python3 -m tests.run_all test_review1206_release"""
import copy

from ecadlib import ai_review as AR, crosscheck as CC, datasheet as D, librarian as L, mpn_decode as MD, \
    pin_drawing as PD, pin_text as PT, stdparts as SP
from tests.fixtures_lite import lite, no_scan

QUIET = lambda *a, **k: None
HEAD = "Designator,Qty,Value,Footprint,MPN,Manufacturer,Description\n"


# ---------------------------------------------------------------- D1: the exposed pad's net name needs evidence
DFN8 = {"1": "OUT", "2": "IN-", "3": "IN+", "4": "V-", "5": "REF", "6": "FB", "7": "V+", "8": "EN"}


def _pad_case(monkeypatch, pad_name, note, labels=DFN8, per_side=None, title="", packages=("DFN-8-1EP_3x3mm_P0.5mm", "8-DFN"),
              extra_words=()):
    """pin_drawing.judge on a drawing of the leads only (the pad drawn with no number), a symbol with one pin more
    named pad_name, and a page whose text layer carries the drawing's numbers and names and the sentence `note`."""
    n = len(labels)
    per = per_side or n // 2
    sides = ("left", "bottom", "right", "top") if per != n // 2 else ("left", "right")
    terms, words = [], []
    for i in range(n):
        num, side, k = str(i + 1), sides[i // per], i % per
        terms.append({"number": num, "label": labels[num], "side": side,
                      "position": k + 1 if side in ("left", "bottom") else per - k})
        x, y = {"left": (100.0, 500.0 - 12 * k), "right": (100.0 + (30 if per == n // 2 else 12 * (per + 1)), 500.0 - 12 * (per - 1 - k)),
                "bottom": (112.0 + 12 * k, 500.0 - 12 * per), "top": (112.0 + 12 * (per - 1 - k), 512.0)}[side]
        dx, dy = {"left": (-20, 0), "right": (20, 0), "bottom": (0, -14), "top": (0, 14)}[side]
        words += [(num, x, y), (labels[num], x + dx, y + dy)]
    words += list(extra_words)
    rd = {"found": True, "title": title, "view": "top", "printed": True, "terminals": terms, "connections": {},
          "notes": "", "instructions": []}
    wf = lambda d, p: words
    monkeypatch.setattr(PD, "page_words", wf)
    text = "\n".join(f"{k} {v}" for k, v in labels.items()) + "\n" + note
    return PD.judge(rd, list(labels.items()) + [(str(n + 1), pad_name)], "other", list(packages), data=b"%PDF",
                    page_list=[1], texts={1: text}, placed=lambda m: PD.placed_names(b"%PDF", [1], m, words_of=wf))


@lite
def test_a_pad_named_for_a_net_is_not_confirmed_when_the_page_says_it_is_something_else(monkeypatch):
    # review 2026-12-06 (r3 A1): #332 set the symbol's pad pin aside and compared nothing, so GND was confirmed for a
    # pad the same page calls the switch node, a negative rail or floating
    for name, note in (("GND", "Exposed pad is tied to the negative supply rail inside the part, never connect it to ground"),
                       ("VSS", "Thermal pad must be left floating: do not connect"),
                       ("PGND", "Exposed pad is the SW node"),
                       ("GND", "The exposed pad is the switch node of the converter. Do not tie it to ground."),
                       ("PGND", "Exposed pad: internally tied to the negative rail (-5 V). Never connect to ground."),
                       ("VSS", "The exposed pad must be left floating."),
                       ("GND", "The exposed pad is internally tied to ground. It must be left floating."),
                       ("GND", "The exposed pad may be connected to ground or left open."),
                       ("GND", "Connect the exposed pad to V- for best performance."),
                       ("GND", "Exposed pad: connect to PGND."),          # another ground than the symbol's
                       ("VSS", "Exposed pad: connect to ground."),        # VSS is not always ground: the page must say VSS
                       ("GND", "Solder the exposed pad to the board for thermal performance."),   # says no net
                       ("GND", "")):                                        # says nothing of the pad
        v = _pad_case(monkeypatch, name, note)
        assert v["status"] == "unchecked" and "exposed pad" in v["why"], (name, note, v)


@lite
def test_a_pad_the_page_calls_ground_or_a_pin_named_for_the_pad_is_still_confirmed(monkeypatch):
    for name, note in (("GND", "Exposed thermal pad: connect to GND"),
                       ("GND", "The exposed pad must be soldered to the ground plane."),
                       ("GND", "EP Exposed pad. Connect to GND."),
                       ("PGND", "Thermal pad. Connect the thermal pad to PGND."),
                       ("VSS", "The exposed pad should be connected to VSS."),
                       ("EP", ""), ("PAD", ""), ("Exposed Pad", "The exposed pad is the switch node."),   # no net claimed
                       ("ThermalPad", "")):
        v = _pad_case(monkeypatch, name, note)
        assert v["status"] == "agreed", (name, note, v)
    v = _pad_case(monkeypatch, "SW", "The exposed pad is the switch node.")        # as before #332 and after
    assert v["status"] == "disagreed", v


# BQ25601RTWR, the part #332 won. The second read of its drawing (tests/2026-12-01 answer pool, pins-4bc8c05b29) and
# KiCad's Battery_Management:BQ25601 pin names; pin 25 is the pad, named GND. The page's text is a MODEL of TI's
# pin-function row for the thermal pad: the real PDF was not on the machine that wrote this test (see the PR text)
BQ25601 = dict(zip(map(str, range(1, 25)), (
    "VAC", "PSEL", "/PG", "STAT", "SCL", "SDA", "/INT", "NC", "/CE", "NC", "TS", "/QON", "BAT", "BAT", "SYS", "SYS",
    "GND", "GND", "SW", "SW", "BTST", "REGN", "PMID", "VBUS")))
BQ_ROW = ("VBUS 24 P Charger input voltage. Bypass it with a 1 uF capacitor to GND.\n"
          "Thermal Pad - P Ground reference of the device that is also the thermal pad used to conduct heat from\n"
          "the device. This connection serves as a thermal path.")


@lite
def test_a_qfn_whose_pin_table_calls_the_thermal_pad_the_ground_reference_stays_released(monkeypatch):
    kw = dict(labels=BQ25601, per_side=6, title="RTW Package 24-Pin WQFN",
              packages=("Texas_RTW_WQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm_ThermalVias", "24-WFQFN Exposed Pad"))
    v = _pad_case(monkeypatch, "GND", BQ_ROW, **kw)
    assert v["status"] == "agreed" and "24 pins agree" in v["why"], v
    v = _pad_case(monkeypatch, "GND", "Thermal Pad - P Connected to SW inside the device.", **kw)
    assert v["status"] == "unchecked", v
    v = _pad_case(monkeypatch, "GND", "25 Thermal Pad", **kw)          # the drawing's label only: no evidence
    assert v["status"] == "unchecked", v


def test_what_a_page_says_of_the_pad():
    pins = [("1", "VIN"), ("2", "SW"), ("3", "GND"), ("4", "FB"), ("9", "GND")]
    ok = lambda text, name="GND": PD.pad_is_ground(name, {1: text}, [1], pins) is None
    assert ok("The exposed thermal pad should be connected\nto ground.")              # a sentence over two lines
    assert ok("GND 3 Ground\nSW 2 Switch node\nGND 9 Exposed pad, ground.")           # a table: each row its own line
    assert ok("PowerPAD must be soldered to GND.")
    assert not ok("GND 3 Ground\nEP 9 Exposed pad\nSW 2 Switch node, connect to the inductor")   # no ground by the pad
    assert not ok("The exposed pad is not connected to ground internally.")
    assert not ok("Exposed pad. Connect to FB.")                                      # another pin's name
    assert not ok("The pad of pin 3 is ground.")                                      # not the exposed pad
    assert not ok("The exposed pad is ground.", name="AGND") is False                 # 'ground' stands for any xGND
    assert not ok("")
    assert PD.pad_is_ground("GND", {1: "Exposed pad: GND.", 2: "The thermal pad must float."}, [1, 2], pins)   # any page


PAD_PINS = [("1", "VIN"), ("2", "SW"), ("3", "GND"), ("4", "FB"), ("5", "EN"), ("6", "BST"), ("7", "PG"), ("8", "SS"),
            ("9", "GND")]


def _pad_says(text, name="GND"):
    pins = PAD_PINS[:-1] + [("9", name)]
    return PD.pad_is_ground(name, text if isinstance(text, dict) else {1: text}, [1], pins)


def test_a_ground_that_is_not_said_of_the_pad_is_no_evidence():
    # second review of this branch: each of these confirmed a pad that is not ground. The ground must FOLLOW the pad
    # word in its own sentence or row with only linking words between
    for text in (
            "GND pin: connect to the ground plane near the thermal pad.",                # a sentence about another pin
            "GND 3 Ground. Connect to the ground plane near the thermal pad",
            "Connect GND (pin 3) to the ground plane close to the exposed pad.",
            "Place the bypass capacitor close to the GND pad.",                           # its own GND is no evidence
            "GND pad", "ground pad", "Ground pad (pin 3)", "The ground pad must be soldered.",
            "The exposed pad is connected to the drain. Place ground vias around the exposed pad.",
            "EP\nDrain connection of the power FET\nGND\nGround",                         # table cells on their own lines
            "Exposed pad\nCathode\nGND\nGround",
            "The exposed pad is the anode; connect the anode to ground through R1",
            "PART-2: exposed pad is ground.\nPART-1: exposed pad is the drain",           # one variant only
            "For the PART-1 the exposed pad is ground; for the PART-2 the exposed pad is VOUT.",
            "Exposed pad: connect to GND\nthrough a 10 nF capacitor.",
            "Exposed pad: connect to GND through a 0 ohm resistor",
            "Exposed pad: connect to GND via a ferrite bead",
            "Exposed pad (DRAIN). GND", "EP Drain. GND 3 Ground", "The exposed pad is the cathode. GND",
            "The exposed pad is the output (OUT). GND", "Exposed pad tied to source. Source is normally grounded",
            "Die attach paddle is connected to the collector. Ground", "Thermal pad: high-side MOSFET drain; GND pin 3",
            "Exposed pad = BOOT. GND", "Exposed pad, HV. Keep away from ground",          # a name the page gives the pad
            "Exposed Pad: PVIN. Ground plane clearance required.", "Thermal pad: connected to LX. Ground return GND",
            "Thermal pad 9 - Connect to PVDD plane; GND", "EP LX Ground return of the inductor",
            "The backside paddle is the RF and DC ground of pin 2 only for the B part; in the A part it is the collector",
            "Exposed pad, 5 V, ground", "Exposed pad is live. Do NOT ground.",
            "Exposed pad must be connected to the same potential as pin 4. Ground",
            "Exposed pad. Connect to GND\nDo not connect it to the power ground.",        # the next line carries it on
            "Exposed pad. Connect GND pin 3 to the plane with a short trace.",            # GND is what is connected
            "EP - Exposed Pad. Tie the GND pins together.",
            "Exposed pad should be tied to analog ground AGND"):
        assert _pad_says(text), text
    for text in ("Exposed pad: VSS. VSS = -15 V typ",                                    # the net itself is no ground
                 "Exposed pad: VSS\nVSS is the negative supply, -15 V", "EP VSS\nNegative supply input",
                 "VSS 9 Exposed pad\nNegative power supply", "Exposed pad: VSS (most negative supply)",
                 "Exposed pad: connect to VSS.\nSupply range: VSS -5 V to -15 V", "Exposed pad: connect to GND"):
        assert _pad_says(text, "VSS"), text
    assert _pad_says("Exposed pad: connect to GND. In this circuit GND = -5 V.")


def test_ordinary_rows_and_sentences_that_call_the_pad_ground_are_confirmed():
    for text in (
            "EP - Exposed Pad. Internally connected to GND. Connect to a large ground plane to maximize thermal "
            "performance.",                                                              # Maxim's row
            "9 EP Exposed pad, connect to ground\n8 EN Enable input",                     # the next row is another pin's
            "Thermal pad - Connect to GND\nNC - No connection",
            "EP GND Exposed pad, connect to ground", "- Thermal pad - Connect to GND plane for heat dissipation.",
            "Exposed Pad. The exposed pad must be connected to ground.",
            "EPAD Exposed Pad. Connect the exposed pad to GND.",
            "Exposed pad should be soldered to PCB ground for optimal thermal performance.",
            "The exposed thermal pad is internally connected to GND. Solder it to a large ground plane.",
            "GND 9 (EP) Ground. The exposed pad must be soldered to a large PCB and connected to GND for maximum power "
            "dissipation.",
            "The exposed pad must be connected to\nGND. Use several vias.",               # a sentence broken before GND
            "Exposed pad: connect to the ground plane through multiple thermal vias.",
            "The exposed pad is at ground potential.",
            "NOTES\n1. EXPOSED PAD. THE EXPOSED PAD MUST BE CONNECTED TO GND.",
            "EXPOSED PAD (PIN 9) MUST BE SOLDERED TO THE PCB GROUND PLANE"):
        assert _pad_says(text) is None, (text, _pad_says(text))
    assert _pad_says("Exposed pad: VSS\nVDD 8 Supply, 1.8 V to 5.5 V", "VSS") is None
    assert _pad_says("EP Exposed pad. Must be connected to VSS.", "VSS") is None
    assert _pad_says("Thermal pad: PGND", "PGND") is None
    # held, and that is accepted: a choice; a ground before the pad's word or in a sentence of its own
    assert _pad_says("Exposed pad. Connect to the ground plane or copper pour connected to GND")
    assert _pad_says("9 GND Exposed pad. Ground.") and _pad_says("GND 9 Exposed pad")


def test_a_page_stuffed_with_pad_words_is_held_quickly():
    import time
    for text in ("EP " * 66000, "exposed pad " * 17000, ("exposed pad GND " + "VIN " * 20 + "\n") * 2500,
                 ("The exposed pad is connected to ground and " + "x " * 50 + "\n") * 1500, "a" * 200000,
                 "Exposed pad: connect to GND. " + "EP is ground. " * 60):
        t0 = time.time()
        assert _pad_says(text), text[:40]
        assert time.time() - t0 < 1.0, (text[:40], time.time() - t0)


def test_the_pad_number_guard_sees_brackets_and_a_number_inside_the_drawing():
    def qfn(per, pitch=12.0):
        half, out, k = pitch * (per + 1) / 2, [], 1
        for side in range(4):
            for i in range(per):
                d = -half + pitch * (i + 1)
                out.append((str(k),) + ((-half, -d), (d, -half), (half, d), (-d, half))[side])
                k += 1
        return out
    for per in (4, 6, 8, 12):                                      # review 2026-12-06 (r3 A1b): QFN-24 and up were missed
        n = 4 * per
        for extra in ((str(n + 1), 0.0, 0.0), (f"({n + 1})", 0.0, 0.0), (str(n + 1), 30.0, -20.0)):
            words = qfn(per) + [extra]
            assert PD.pad_printed(b"x", [1], n, lambda d, p: words), (n, extra)
        assert not PD.pad_printed(b"x", [1], n, lambda d, p: qfn(per))             # no such number: not held for it
        far = qfn(per) + [(str(n + 1), 400.0, 400.0)]                               # a number elsewhere on the page
        assert not PD.pad_printed(b"x", [1], n, lambda d, p: far)


def _qfn_words(per, pitch=12.0):
    half, out, k = pitch * (per + 1) / 2, [], 1
    for side in range(4):
        for i in range(per):
            d = -half + pitch * (i + 1)
            out.append((str(k),) + ((-half, -d), (d, -half), (half, d), (-d, half))[side])
            k += 1
    return out


def test_a_footnote_mark_or_list_number_by_the_drawing_does_not_switch_the_pad_number_guard_off():
    # second review of this branch: the brackets were stripped from every word before the first test, so '(1)' beside
    # the drawing was a second pin 1, no whole drawing was found and the pad pin was set aside (main holds the page)
    strays = [("(1)", -50.0, 10.0), ("1.", 44.0, -8.0), ("[2]", 10.0, 46.0), ("(3)", -8.0, -47.0), ("2)", 47.0, 20.0),
              ("3:", -47.0, -20.0)]
    for per in (2, 4, 6, 8, 12):
        n, half = 4 * per, 12.0 * (per + 1) / 2
        marks = [(t, x * half / 30.0, y * half / 30.0) for t, x, y in strays]      # just outside the ring of leads
        for k in range(1, len(marks) + 1):
            for centre in (str(n + 1), f"({n + 1})"):
                words = _qfn_words(per) + [(centre, 0.0, 0.0)] + marks[:k]
                assert PD.pad_printed(b"x", [1], n, lambda d, p: words), (n, centre, k)
            words = _qfn_words(per) + marks[:k]                    # the marks alone are never the pad's number
            assert not PD.pad_printed(b"x", [1], n, lambda d, p: words), (n, k)
    # main's own test is asked first, on the words as printed: a drawing of 1..9 with '(1)' beside it
    dfn = [(str(i + 1), 0.0, -12.0 * i) for i in range(4)] + [(str(8 - i), 30.0, -12.0 * i) for i in range(4)]
    words = dfn + [("9", 15.0, -18.0), ("(1)", -14.0, 0.0), ("1.", 44.0, -36.0)]
    assert PD.pad_printed(b"x", [1], 8, lambda d, p: words)
    assert not PD.pad_printed(b"x", [1], 8, lambda d, p: dfn + [("(1)", -14.0, 0.0)])


# ---------------------------------------------------------------- R1: an error after the write holds the part
PINS = [("1", "IN"), ("2", "GND"), ("3", "EN"), ("4", "NC"), ("5", "OUT")]
URL = "https://www.ti.com/lit/ds/symlink/tlv700.pdf"
LDO = "U1,1,TLV70033,SOT-23-5,TLV70033DBVR,Texas Instruments,LDO 3.3V 200mA\n"


def _read(**sidecar):
    spec = copy.deepcopy(SP.packages()["SOT-23-5"])
    spec.update(name="SOT-23-5", height_max={"max": 1.45})
    return {"spec": spec, "symbol": {"pins": [{"num": n, "name": s, "type": "passive"} for n, s in PINS]},
            "sidecar": dict({"pdf": {"url": URL, "where": "BOM"}}, **sidecar), "needs_review": []}


class _Reader:
    cfg, estimate_only, model, offline, key, assistant, results, http = {"pin_drawing_check": "off"}, False, "m", False, \
        "k", None, None, None

    def __init__(self):
        self.jobs = {}

    def flush(self):
        return {k: _read() for k in self.jobs}

    def answered(self, *a):
        return True


def _job(item, mpn):
    return {"url": URL, "where": "BOM", "part": mpn, "name": item["name"], "data": b"%PDF-1.4", "key": item["name"]}


def _now(self, st, item, ln, row, kind, mpn, fp_name, sym_name, **sidecar):
    self.reader = self.reader if isinstance(self.reader, _Reader) else _Reader()
    self.put_datasheet(st, _read(**sidecar), _job(item, mpn), fp_name, sym_name)


def _batch(self, st, item, ln, row, kind, mpn, fp_name, sym_name):
    self.reader = self.reader if isinstance(self.reader, _Reader) else _Reader()
    job = _job(item, mpn)
    self.reader.jobs[job["key"]] = job
    self.waiting.append((st, job, fp_name, sym_name))


def _boom(*a, **k):
    raise ValueError("made-up internal error in the pin text check")


def _lib(tmp_path, line, sources=("standard", "datasheet")):
    (tmp_path / "bom.csv").write_text(HEAD + line, encoding="utf-8")
    return L.run(tmp_path / "bom.csv", out=tmp_path / "out", sources=list(sources), offline=True,
                 cache=tmp_path / "cache", rules={}, log=QUIET)[0]


def _cut_short(it):
    return [h for h in it.get("hold_reasons") or () if "an error stopped its checks (ValueError)" in h]


@lite
def test_a_read_whose_checks_raise_is_held_in_the_batch_pass_too(tmp_path, monkeypatch):
    # review 2026-12-06 (r1 F1): flush_datasheets caught the exception and added no hold: ready with a model-read symbol
    monkeypatch.setattr(PT, "check_pdf", _boom)
    for k, stub in enumerate((_now, _batch)):
        monkeypatch.setattr(L.Run, "src_datasheet", stub)
        d = tmp_path / str(k)
        d.mkdir()
        it = _lib(d, LDO)
        assert it["status"] == "held" and str(it["source"]["symbol"]).startswith("datasheet:"), (stub.__name__, it["status"])
        assert _cut_short(it) and "symbol from datasheet" in _cut_short(it)[0], (stub.__name__, it.get("hold_reasons"))


@lite
def test_a_read_whose_checks_raise_is_held_by_fill_plan(tmp_path, monkeypatch):
    it = _lib(tmp_path, LDO, sources=("standard",))
    assert it["status"] == "held" and not it["source"]["symbol"], it.get("hold_reasons")
    monkeypatch.setattr(PT, "check_pdf", _boom)
    monkeypatch.setattr(L.Run, "src_datasheet", _now)
    it = D.fill_plan(tmp_path / "out" / "plan.json", _Reader(), rules={}, log=QUIET)[0]
    assert it["status"] == "held" and str(it["source"]["symbol"]).startswith("datasheet:"), it["status"]
    assert _cut_short(it), it.get("hold_reasons")


@lite
@no_scan
def test_a_read_whose_checks_run_and_agree_is_still_released_in_every_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "agreed", "pins": 5, "page": 3, "where": "pin table"})
    for k, stub in enumerate((_now, _batch)):
        monkeypatch.setattr(L.Run, "src_datasheet", stub)
        d = tmp_path / str(k)
        d.mkdir()
        it = _lib(d, LDO)
        assert it["status"] == "ready" and str(it["source"]["symbol"]).startswith("datasheet:"), it.get("hold_reasons")
    d = tmp_path / "fill"
    d.mkdir()
    _lib(d, LDO, sources=("standard",))
    monkeypatch.setattr(L.Run, "src_datasheet", _now)
    it = D.fill_plan(d / "out" / "plan.json", _Reader(), rules={}, log=QUIET)[0]
    assert it["status"] == "ready", it.get("hold_reasons")


def test_the_helper_names_only_the_half_the_failed_call_built():
    old = {"file": "a"}
    st = {"symbol": {"file": "s"}, "footprint": old, "verify": []}
    assert L.checks_cut_short(st, (None, old), "datasheet", ValueError("x")) == ["symbol"]
    assert st["verify"] == ["symbol from datasheet: an error stopped its checks (ValueError): compare with the datasheet"]
    st = {"symbol": None, "footprint": old, "verify": []}
    assert L.checks_cut_short(st, (None, old), "datasheet", ValueError("x")) == [] and st["verify"] == []


# ---------------------------------------------------------------- D2: pads turn only with a body both reads give
def _two_pad(pads, body=(5.0, 3.2)):
    s = {"name": "X", "package_type": "custom", "pin_count": 2, "body_length": body[0], "body_width": body[1],
         "pad_table": {"unit": "mm", "origin": "center", "pads": pads}}
    return CC.critical({k: v for k, v in s.items() if v is not None})


ENDS = [{"number": "1", "x": -2.2, "y": 0, "w": 1.2, "h": 2.6}, {"number": "2", "x": 2.2, "y": 0, "w": 1.2, "h": 2.6}]
ACROSS = [{"number": "1", "x": 0, "y": 2.2, "w": 2.6, "h": 1.2}, {"number": "2", "x": 0, "y": -2.2, "w": 2.6, "h": 1.2}]
ENDS_180 = [{"number": "1", "x": 2.2, "y": 0, "w": 1.2, "h": 2.6}, {"number": "2", "x": -2.2, "y": 0, "w": 1.2, "h": 2.6}]


def test_pads_a_quarter_turn_against_the_body_disagree_when_the_second_read_leaves_a_body_number_out():
    # review 2026-12-06 (r3 C1): a missing body number counted as 'square', so every turn was allowed
    first = _two_pad(ENDS)
    for body in ((5.0, 3.2), (None, 3.2), (5.0, None), (None, None)):
        r = CC.compare(first, _two_pad(ACROSS, body))
        assert r["status"] == "disagreed" and "pads" in [d["field"] for d in r["disagreed"]], (body, r["status"])
    r = CC.compare(_two_pad(ENDS, (None, 3.2)), _two_pad(ACROSS))             # the first read left it out
    assert r["status"] == "disagreed", r["status"]


def test_pads_the_same_way_round_or_turned_with_the_body_still_agree():
    first = _two_pad(ENDS)
    for second in (_two_pad(ENDS), _two_pad(ENDS, (None, 3.2)), _two_pad(ENDS, (5.0, None)),   # a land page: no body
                   _two_pad(ENDS_180, (None, 3.2)),                                            # drawn upside down
                   _two_pad(ACROSS, (3.2, 5.0))):                                              # turned with its body
        r = CC.compare(first, second)
        assert "pads" in r["agreed"] and r["status"] == "agreed", (r["status"], r["disagreed"])
    r = CC.compare(_two_pad(ENDS, (4.0, 4.0)), _two_pad(ACROSS, (4.0, 4.0)))  # a square body does not say which way
    assert "pads" in r["agreed"], r["disagreed"]


# ---------------------------------------------------------------- R2: the read against the land's body and pad
def _clash(real, listed, drop=()):
    spec = copy.deepcopy(SP.spec(real))
    for k in drop:
        spec.pop(k, None)
    return L.read_land_clash(spec, SP.build(listed)[0], listed)


def _pick(prefix):
    return sorted(n for n in SP.packages() if n.startswith(prefix))[0]


def test_a_read_naming_another_body_holds_a_land_of_the_same_pin_count_and_pitch():
    # review 2026-12-06 (r1 F2): only pin count, pitch and a gull-wing's span (when span and foot were both read)
    for real, listed in (("DFN-8-1EP_2x2mm_P0.5mm", "DFN-8-1EP_3x3mm_P0.5mm"), ("DFN-8-1EP_3x3mm_P0.5mm", "DFN-8-1EP_2x2mm_P0.5mm"),
                         ("QFN-16-1EP_3x3mm_P0.5mm", "QFN-16-1EP_4x4mm_P0.5mm"), ("QFN-16-1EP_4x4mm_P0.5mm", "QFN-16-1EP_3x3mm_P0.5mm"),
                         ("QFN-28-1EP_4x5mm_P0.5mm", "QFN-28-1EP_5x5mm_P0.5mm"), ("QFN-48-1EP_7x7mm_P0.5mm", "QFN-48-1EP_8x8mm_P0.5mm")):
        got = _clash(_pick(real), _pick(listed))
        assert got and "mm body" in got, (real, listed, got)
    for drop in (("terminal_length",), ("lead_span",), ("lead_span", "terminal_length")):
        for real, listed in (("SOIC-16W_7.5x10.3mm_P1.27mm", "SOIC-16_3.9x9.9mm_P1.27mm"),
                             ("SOIC-16_3.9x9.9mm_P1.27mm", "SOIC-16W_7.5x10.3mm_P1.27mm")):
            assert _clash(real, listed, drop), (real, listed, drop)
    got = _clash("TQFP-44_10x10mm_P0.8mm", "Microchip_PQFP-44_10x10mm_P0.8mm")       # the same body, a longer lead
    assert got and "lead span" in got, got
    spec = copy.deepcopy(SP.spec(_pick("DFN-8-1EP_2x2mm_P0.5mm")))                    # no body read: the exposed pad
    del spec["body_length"], spec["body_width"]
    listed = _pick("DFN-8-1EP_3x3mm_P0.5mm")
    got = L.read_land_clash(spec, SP.build(listed)[0], listed)
    assert got and "exposed pad" in got, got


def test_no_table_land_is_held_against_its_own_package():
    """The windows must not hold right parts: every no-lead, QFP and gull-wing land of the standard table against its
    own entry, whole and with each number a read may leave blank, says nothing new."""
    drops = ((), ("terminal_length",), ("lead_span",), ("lead_span", "lead_span_y"), ("body_length",), ("body_width",),
             ("lead_span", "terminal_length"), ("body_length", "body_width"))
    pairs, bad = 0, []
    for name in sorted(SP.packages()):
        spec = SP.spec(name)
        if spec.get("package_type") not in ("gullwing", "qfp", "qfn"):
            continue
        land = SP.build(name)[0]
        for drop in drops:
            s = copy.deepcopy(spec)
            for k in drop:
                s.pop(k, None)
            pairs += 1
            got = L.read_land_clash(s, land, name)
            # CDFN-4_2.5x3.2mm_P2.1mm: its four corner pads are 2.0 mm apart the other way, which the pitch check of
            # #333 reads as the pitch (the same on main before this change; left as it is, it only holds)
            if got and not (name == "CDFN-4_2.5x3.2mm_P2.1mm" and "mm pitch" in got):
                bad.append((name, drop, got))
    print(f"read_land_clash: {pairs} land / own-entry pairs checked, {len(bad)} held")
    assert pairs > 3000 and not bad, bad[:5]


def test_a_same_body_land_with_another_exposed_pad_variant_is_not_held():
    fam = sorted(n for n in SP.packages() if n.startswith("QFN-32-1EP_5x5mm_P0.5mm"))
    assert len(fam) > 1
    for a in fam:
        for b in fam:
            assert _clash(a, b) is None, (a, b)


def _code_clash(land, mpn, maker):
    it = {"parameters": [{"name": "Manufacturer Part Number", "value": mpn}], "folder": "", "description": ""}
    return L.package_clash({"footprint": {"source": "standard:Package_TO_SOT_SMD:" + land}}, it,
                           {"manufacturer": maker, "mpn": mpn}, {"src_package": "", "src_description": ""}, None)


def test_the_three_lead_sot23_ordering_code_holds_another_land():
    # review 2026-12-06 (r1 F2.2): the code's text was DigiKey's 'TO-236-3, SC-59, SOT-23-3', which names no one land
    assert MD.ic_package("TL431AIDBZR", "Texas Instruments", 3) == ("SOT-23", "DBZ")
    got = _code_clash("SOT-323_SC-70", "TL431AIDBZR", "Texas Instruments")
    assert got and "package code 'DBZ'" in got and "SOT-23" in got, got
    assert _code_clash("SOT-23", "TL431AIDBZR", "Texas Instruments") is None          # the right land: nothing said
    assert _code_clash("SOT-23", "LM4040AIM3-2.5", "Texas Instruments") is None       # no code read: nothing said


# ---------------------------------------------------------------- R3: a re-run asks the line's clash holds again
RES = "R1,1,10k,0603,RC0603FR-0710KL,Yageo,RES 10k 1% 0603\n"


@lite
def test_a_rerun_holds_a_ready_part_whose_description_or_maker_now_contradicts_it(tmp_path):
    # review 2026-12-06 (r1 F3): the fingerprint leaves the description and the manufacturer out, the part was skipped
    for k, (line, said) in enumerate((("R1,1,10k,0603,RC0603FR-0710KL,Yageo,RES 22k 1% 0603\n", "names another value"),
                                      ("R1,1,10k,0603,RC0603FR-0710KL,Murata,RES 10k 1% 0603\n", "is Yageo's"),
                                      ("R1,1,10k,0603,RC0603FR-0710KL,Yageo,RES 10k 1% 0805\n",       # (no land fits both
                                       "RES 10k 1% 0603 -> RES 10k 1% 0805) and this run could not build"))):   # sizes)
        d = tmp_path / str(k)
        d.mkdir()
        assert _lib(d, RES, ("standard",))["status"] == "ready"
        it = _lib(d, line, ("standard",))
        assert it["status"] == "held" and any(said in h for h in it["hold_reasons"]), (line, it.get("hold_reasons"))
        again = _lib(d, line, ("standard",))                                   # and it says so once, run after run
        assert again["hold_reasons"] == it["hold_reasons"], again["hold_reasons"]


@lite
def test_a_rerun_leaves_a_ready_part_alone_when_the_edit_contradicts_nothing(tmp_path):
    # (since 2026-12-22 the edited line builds the part again, as its description may name another kind of part: it
    # comes out as the revision that was released, and nothing waits for a person)
    lands = lambda: {f.name: f.read_bytes() for f in (tmp_path / "out" / "models").rglob("*") if f.suffix in (".PcbLib", ".kicad_mod")}
    assert _lib(tmp_path, RES, ("standard",))["status"] == "ready"
    was = lands()
    for line in (RES, "R1,1,10k,0603,RC0603FR-0710KL,Yageo,Thick film resistor 10k 1% 0603 100mW\n",
                 "R1,1,10k,0603,RC0603FR-0710KL,YAGEO,RES 10k 1% 0603\n"):
        it = _lib(tmp_path, line, ("standard",))
        assert it["status"] == "ready" and not it.get("hold_reasons"), (line, it.get("hold_reasons"))
        assert (it.get("change") or {}).get("state") != "held" and lands() == was and len(was) == 2, (line, it.get("change"))


R22, R33 = RES.replace("RES 10k", "RES 22k"), RES.replace("RES 10k", "RES 33k")


@lite
def test_a_rerun_hold_goes_when_the_line_is_corrected_and_never_piles_up(tmp_path):
    # second review of this branch: the holds a skipped re-run added were never taken out again (22k, then 33k, then
    # the description put back: two holds, where a new folder says ready)
    assert _lib(tmp_path, RES, ("standard",))["status"] == "ready"
    a = _lib(tmp_path, R22, ("standard",))
    assert a["status"] == "held" and len(a["hold_reasons"]) == 1 and "22k" in a["hold_reasons"][0], a["hold_reasons"]
    b = _lib(tmp_path, R33, ("standard",))
    assert b["status"] == "held" and len(b["hold_reasons"]) == 1 and "33k" in b["hold_reasons"][0], b["hold_reasons"]
    assert _lib(tmp_path, R33, ("standard",))["hold_reasons"] == b["hold_reasons"]
    back = _lib(tmp_path, RES, ("standard",))                      # ready when built, and the line is as built again
    assert back["status"] == "ready" and not back.get("hold_reasons"), back.get("hold_reasons")
    assert _lib(tmp_path, RES, ("standard",))["status"] == "ready"


@lite
def test_a_rerun_never_takes_out_a_hold_the_build_gave(tmp_path, monkeypatch):
    import json
    built = []
    build, triage = L.Run.resolve, L.T.triage
    monkeypatch.setattr(L.Run, "resolve", lambda self, it, *a, **k: built.append(it["name"]) or build(self, it, *a, **k))

    def run(case, line=R22):                                       # the part search files the resistor under this case
        listed = {"status": "found", "src_package": case, "src_package_from": "digikey", "src_description": "RES 10K OHM 1% 1/10W"}
        monkeypatch.setattr(L.T, "triage", lambda *a, **k: [dict(r, **listed) for r in triage(*a, **k)])
        return _lib(tmp_path, line, ("standard",))
    a = run("0603 (1608 Metric)")                                  # held by the build itself for the 22k
    assert a["status"] == "held" and len(a["hold_reasons"]) == 1 and "22k" in a["hold_reasons"][0], a["hold_reasons"]
    b = run("0805 (2012 Metric)")                                  # the re-run adds its own, the build's stays
    assert b["status"] == "held" and len(b["hold_reasons"]) == 2, b["hold_reasons"]
    for _ in range(2):                                             # the re-run's goes; the build's is never lifted here
        c = run("0603 (1608 Metric)")
        assert c["status"] == "held" and c["hold_reasons"] == a["hold_reasons"], c["hold_reasons"]
    st = json.loads((tmp_path / "out" / "librarian_state.json").read_text(encoding="utf-8"))
    part = next(v for v in st.values() if isinstance(v, dict) and v.get("verify"))
    assert not part.get("rerun_clashes"), part.get("rerun_clashes")
    # a hold of another kind the part carries (not a line clash) survives a clash coming and going
    part["verify"].append("symbol X matched by a near name")
    (tmp_path / "out" / "librarian_state.json").write_text(json.dumps(st), encoding="utf-8")
    for case in ("0805 (2012 Metric)", "0603 (1608 Metric)"):
        c = run(case)
        assert c["status"] == "held" and any("near name" in h for h in c["hold_reasons"]) \
            and any("22k" in h for h in c["hold_reasons"]), (case, c["hold_reasons"])
    assert len(built) == 1, built                                  # all of it on skipped re-runs
    back = run("0603 (1608 Metric)", RES)                          # the line put right: built from it, and released
    assert back["status"] == "ready" and len(built) == 2, (back["hold_reasons"], built)


# ---------------------------------------------------------------- R4: the assistant does not review its own read
def _held_read(tmp_path, monkeypatch, **sidecar):
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "no pin table"})
    monkeypatch.setattr(L.Run, "src_datasheet", lambda self, *a: _now(self, *a, **sidecar))
    return _lib(tmp_path, LDO)


@lite
def test_a_read_your_assistant_made_gets_a_hold_the_ai_reviewer_may_not_pass(tmp_path, monkeypatch):
    # review 2026-12-06 (r1 F4, r4 F4): its only hold was the look the opt-in reviewer -- the same assistant -- passes
    it = _held_read(tmp_path, monkeypatch, via="assistant")
    assert it["status"] == "held"
    assert any("your assistant read it" in h for h in it["hold_reasons"]), it["hold_reasons"]
    assert any(h.startswith("verify: datasheet reader output (") for h in it["hold_reasons"])
    assert AR.looks_only(it) is None


@lite
def test_a_read_made_through_the_api_keeps_the_one_look_the_ai_reviewer_may_take(tmp_path, monkeypatch):
    it = _held_read(tmp_path, monkeypatch, via="sync")
    assert it["status"] == "held" and not any("your assistant" in h for h in it["hold_reasons"]), it["hold_reasons"]
    assert AR.looks_only(it) == it["release_check"]["failures"] and len(it["release_check"]["failures"]) == 1


@lite
@no_scan
def test_a_read_your_assistant_made_that_the_pdf_text_confirms_is_still_released(tmp_path, monkeypatch):
    # #310's win-back: the land agrees with the standard table the BOM's package names and every pin with the PDF's
    # own text layer (no model in either): nothing waits for a person, so the R4 hold is not given
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "agreed", "pins": 5, "page": 3, "where": "pin table"})
    monkeypatch.setattr(L.Run, "src_datasheet", lambda self, *a: _now(self, *a, via="assistant"))
    it = _lib(tmp_path, LDO)
    assert it["status"] == "ready" and str(it["source"]["symbol"]).startswith("datasheet:"), it.get("hold_reasons")
    assert not any("assistant" in h for h in it.get("hold_reasons") or ()) and not it.get("verify"), it
    assert any("confirmed" in t and "text layer" in t for t in it["librarian"]["tried"]), it["librarian"]["tried"]

    class Assistant(_Reader):                       # the reader itself is the assistant, not only the read's record
        assistant, assistant_asked = tmp_path / "asked", set()

    def now(self, *a):
        self.reader = Assistant()
        _now(self, *a, via="assistant")
    monkeypatch.setattr(L.Run, "src_datasheet", now)
    d = tmp_path / "reader"
    d.mkdir()
    it = _lib(d, LDO)
    assert it["status"] == "ready" and not it.get("verify"), it.get("hold_reasons")
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "no pin table"})
    d = tmp_path / "held"
    d.mkdir()
    it = _lib(d, LDO)                               # the same read with nothing model-free behind it: held, by a person
    assert it["status"] == "held" and any("your assistant read it" in h for h in it["hold_reasons"]), it["hold_reasons"]


# ---------------------------------------------------------------- D3: the SOT-23 layout needs the name itself
def test_no_sot23_layout_for_another_outline_whose_text_mentions_sot23():
    # review 2026-12-06 (r3 D1): 'SOT-89 (also available in SOT-23)' in the description gave a SOT-89 the SOT-23 layout
    base = {"pin_count": 3, "pitch": 1.5, "body_length": 4.5}
    for name, desc in (("SOT-89", "SOT-89 (also available in SOT-23)"), ("SOT-89-5", "SOT-89-5, pin compatible with SOT-23-5"),
                       ("DBV", "SOT-23"), ("", "3-lead SOT-23"),                    # the name itself does not say it
                       ("SOT-23", "SOT-23 or TO-92"), ("SOT-23", "replaces the SOT-223 version"),
                       ("SOT-23 / SOT-89", ""), ("SOT-23", "also in DFN-6")):
        spec = dict(base, name=name, description=desc)
        assert D.sot_layout(spec, {"name": name, "drawing": ""}) is None, (name, desc)
    spec = dict(base, name="SOT-23", pitch=0.95, body_length=2.9)
    assert D.sot_layout(spec, {"name": "SOT-23", "drawing": "SOT-89"}) is None      # the drawing's title names another


def test_a_sot23_family_read_still_gets_its_layout():
    for name, desc, drawing, n in (("SOT-23", "", "", 3), ("SOT-23-5", "5-lead SOT-23 (DBV)", "DBV0005A", 5),
                                   ("SOT-23 (TO-236AB)", "TO-236", "", 3), ("SC-70-5", "SC-70 / SOT-353", "", 5),
                                   ("TSOT-23-5", "thin SOT-23", "", 5), ("SOT-23", "small outline transistor", "SOT23", 3)):
        e, d = (0.65, 2.0) if "SC-70" in name else (0.95, 2.9)
        spec = {"pin_count": n, "pitch": e, "body_length": d, "name": name, "description": desc}
        lay = D.sot_layout(spec, {"name": name, "drawing": drawing})
        assert lay and len(lay) == n, (name, desc, drawing)


def test_a_word_that_only_looks_like_a_package_name_does_not_stop_the_sot23_layout():
    # second review of this branch: 'dip' matched in any case, so a 'voltage dip detector' in SOT-23 lost its layout
    base = {"pin_count": 3, "pitch": 0.95, "body_length": 2.9, "name": "SOT-23"}
    for desc in ("voltage dip detector", "Supply dip and brown-out monitor, SOT-23", "sop for the reset output",
                 "reset on a dip below 2.9 V", "son of the earlier family", "for this reason", "one per person"):
        assert D.sot_layout(dict(base, description=desc), {"name": "SOT-23", "drawing": ""}), desc
    for desc in ("also in DIP-8", "also in dip-8", "PDIP version available", "SOIC", "soic-8", "TSSOP-8 and SOT-23",
                 "MSOP", "DFN", "dfn-6", "WSON", "son-8", "LQFP48", "also in soic", "msop", "Tssop", "wson", "pdip", "SOP", "DIP", "qfn"):
        assert D.sot_layout(dict(base, description=desc), {"name": "SOT-23", "drawing": ""}) is None, desc



# The pad's row of a pin table that goes on over the page (998-part replay, 2026-12-07: BQ25601RTWR was held because
# the drawing is on page 5 and the 'Thermal Pad' row on page 6, under 'Table 7-1. Pin Functions (continued)').
PIN_TABLE_P5 = ("7 Pin Configuration and Functions\nFigure 7-1. RTW Package 24-Pin WQFN Top View\n"
                "Table 7-1. Pin Functions\nPIN\nTYPE(1) DESCRIPTION\nNAME NO.\nGND\n17\nP Ground.\n18\n"
                "NC\n8\n- No Connect. Keep the pins float.\n10\n")
PIN_TABLE_P6 = ("Table 7-1. Pin Functions (continued)\nPIN\nTYPE(1) DESCRIPTION\nNAME NO.\n"
                "VAC 1 AI Charge input voltage sense. This pin must be connected to VBUS pin.\n"
                "Thermal Pad — P\nThermal pad and ground reference. This pad is ground reference for the device and "
                "it is also the \nthermal pad used to conduct heat from the device. This pad should be tied externally "
                "to a ground plane \nthrough PCB vias under the pad.\n(1) AI = Analog input, P = Power\n")


def test_the_pad_row_on_the_continued_page_of_the_pin_table_is_read():
    pins = [(str(i), n) for i, n in sorted(BQ25601.items(), key=lambda kv: int(kv[0]))] + [("25", "GND")]
    pages = lambda texts, page_list: PD.pad_pages(texts, page_list)
    texts = {5: PIN_TABLE_P5, 6: PIN_TABLE_P6, 7: "8 Specifications\nThe thermal pad must float."}
    assert pages(texts, [5, 52]) == [5, 6, 52]                    # the table goes on over the page: that page too
    assert PD.pad_is_ground("GND", texts, [5], pins)              # page 5 alone says nothing of the pad
    assert PD.pad_is_ground("GND", texts, pages(texts, [5]), pins) is None
    # a continued page that says the pad is something else holds, as on any page
    bad = {**texts, 6: PIN_TABLE_P6.replace("Thermal pad and ground reference. This pad is ground reference",
                                         "Thermal pad. This pad is connected to SW")}
    assert PD.pad_is_ground("GND", bad, pages(bad, [5]), pins)
    # the next page is read only when it carries the table on, and only one table deep per page that does
    assert pages({5: PIN_TABLE_P5, 6: "8 Specifications\nExposed pad: connect to GND."}, [5]) == [5]
    assert pages({5: PIN_TABLE_P5, 6: "Table 7-2. Device Comparison (continued)\nGND"}, [5]) == [5]
    assert pages({5: "a drawing with no table", 6: PIN_TABLE_P6}, [5]) == [5]
    more = {5: PIN_TABLE_P5, 6: PIN_TABLE_P6, 7: PIN_TABLE_P6}
    assert pages(more, [5]) == [5, 6, 7]
