"""pin_text: what a row of the PDF's own text may confirm (diagnosis 2026-12-06, D2 / E1 / E2).
Run:  python3 -m tests.test_pin_text_rows_1206

Every named pin must still agree, on its own number, in one table: these rules only read more tables correctly."""
from ecadlib import pin_text as PT

# BUK9Y4R4-40E (Nexperia LFPAK56): page 1 is the quick reference data, page 2 the pinning table, which gives the
# mounting base as 'mb D mounting base; connected to drain' (no pin number)
BUK_P1 = """Quick reference data
Symbol Parameter Conditions Min Typ Max Unit
VDS drain-source voltage Tj >= 25 C; Tj <= 175 C - - 40 V
ID drain current VGS = 5 V; Tmb = 25 C; Fig. 1 [1] - - 100 A
Ptot total power dissipation Tmb = 25 C; Fig. 2 - - 147 W"""
BUK_P2 = """5. Pinning information
Table 2. Pinning information
Pin Symbol Description Simplified outline Graphic symbol
1 S source
2 S source
3 S source
4 G gate
mb D mounting base; connected to
drain"""


def test_a_terminal_word_in_a_spec_line_names_no_pin():
    # D2 F7: 'ID drain current VGS = 5 V' matched the read's 'D' on pin 5 through the word 'drain': a false 'agreed'
    v = PT.check({1: BUK_P1, 2: BUK_P2}, [("1", "S"), ("2", "S"), ("3", "S"), ("4", "G"), ("5", "D")])
    assert v["status"] != "agreed", v


def test_a_terminal_word_that_is_the_rows_name_still_counts():
    # '1 Gate ...': the row's own name, written out, is the read's G (onsemi's tables, Infineon's drawings)
    page = "Pin Name Description\n1 Gate gate input\n2 Source source\n3 Drain drain"
    assert PT.check({1: page}, [("1", "G"), ("2", "S"), ("3", "D")])["status"] == "agreed"
    page = "Name Pin Description\nGate 1 gate input\nSource 2 source\nDrain 3 drain"
    assert PT.check({1: page}, [("1", "G"), ("2", "S"), ("3", "D")])["status"] == "agreed"
    # and still on its own number only
    assert PT.check({1: page}, [("1", "G"), ("2", "D"), ("3", "S")])["status"] != "agreed"


# ---- D2 F1: the exposed pad of a two-row QFN (DFN), the same printed D2 x E2 in both reads
def _r(n, t=0.05):
    return {"min": round(n - t, 3), "nom": n, "max": round(n + t, 3)}


def _dfn(ep, terminal=True):
    """CSD17578Q3A's 8-pin SON 3.3 x 3.3: pins 1-4 and 5-8 on the left and right, the pad D2 x E2 as printed."""
    s = {"name": "SON-8", "package_type": "qfn", "pin_count": 8, "pitch": _r(0.65, 0), "pins_left_right": 4,
         "pins_top_bottom": 0, "body_length": _r(3.15, 0.1), "body_width": _r(3.3, 0.1),
         "exposed_pad": {"length": _r(ep[0], 0.1), "width": _r(ep[1], 0.1)}}
    if terminal:
        s.update(terminal_length=_r(0.4, 0.1), terminal_width=_r(0.3, 0.05))
    return s


def _second(ep):
    """A second read: D2 x E2 as printed, no terminal length and no row split (crosscheck._parse)."""
    from ecadlib import crosscheck as CC
    s = _dfn(ep, terminal=False)
    for k in ("pins_left_right", "pins_top_bottom"):
        s.pop(k)
    return CC.critical(s)


def test_the_same_printed_exposed_pad_agrees_in_both_reads():
    from ecadlib import crosscheck as CC
    first = CC.critical(_dfn((2.45, 1.74)))          # turned to clear the terminals: 2.45 > 3.15 - 2 x 0.4
    assert (first["ep_length"][0], first["ep_width"][0]) == (1.74, 2.45)
    c = CC.against_read(first, _second((2.45, 1.74)), [], [])
    assert not [d for d in c["disagreed"] if d["field"].startswith("ep_")], c
    assert {"ep_length", "ep_width"} <= set(c["agreed"])
    # the second read printing it the other way round (already across the rows) agrees as before
    c = CC.against_read(first, _second((1.74, 2.45)), [], [])
    assert {"ep_length", "ep_width"} <= set(c["agreed"]), c


def test_an_exposed_pad_that_really_differs_still_disagrees():
    from ecadlib import crosscheck as CC
    first = CC.critical(_dfn((2.45, 1.74)))
    for ep in ((2.45, 1.2), (1.9, 1.74), (2.0, 1.2)):
        c = CC.against_read(first, _second(ep), [], [])
        assert c["status"] == "disagreed" and [d for d in c["disagreed"] if d["field"].startswith("ep_")], (ep, c)
    # a first read that was not turned: the second read is not turned either
    first = CC.critical(_dfn((2.0, 1.74)))
    c = CC.against_read(first, _second((1.74, 2.0)), [], [])
    assert c["status"] == "disagreed", c


# ---- D2 F2: the active-low bar of a pin, read from that pin's own row
A4988_P18 = """Terminal List Table
Name Number Description
CP1 4 Charge pump capacitor terminal
CP2 5 Charge pump capacitor terminal
MS1 9 Logic input
 ¯R¯  ¯E¯  ¯S¯  ¯E¯  ¯T¯  12 Logic input
ROSC 13 Timing set
VDD 15 Logic supply
GND 3, 18 Ground*
NC 7, 20, 25 No connection
PAD – Exposed pad for enhanced thermal dissipation*
*The GND pins must be tied together externally by connecting to the PAD ground plane
under the device."""
A4988_PINS = [("4", "CP1"), ("5", "CP2"), ("9", "MS1"), ("13", "ROSC"), ("15", "VDD"), ("3", "GND"), ("18", "GND")]


def test_a_name_barred_letter_by_letter_is_one_barred_name():
    v = PT.check({18: A4988_P18}, A4988_PINS + [("12", "~{RESET}")])
    assert v["status"] == "agreed", v
    v = PT.check({18: A4988_P18}, A4988_PINS + [("12", "RESET")])     # the bar the read left out: still a difference
    assert v["status"] == "disagreed", v
    assert PT._unbar(" ¯R¯  ¯E¯  ¯S¯  ¯E¯  ¯T¯  12 Logic") == " R̅E̅S̅E̅T̅ 12 Logic"


def test_a_table_numbering_its_pins_with_a_hash():
    # Epson SG-210: '#1 S̅ T̅' (each letter with a combining overline, spaced), '#2 GND'
    page = "Pin # Connection\n#1 S̅ T̅\n#2 GND\n#3 OUT\n#4 VCC\nLocation of Pin #1"
    assert PT.check({24: page}, [("1", "~{ST}"), ("2", "GND"), ("3", "OUT"), ("4", "VCC")])["status"] == "agreed"
    assert PT.check({24: page}, [("1", "ST"), ("2", "GND"), ("3", "OUT"), ("4", "VCC")])["status"] == "disagreed"
    assert PT.check({24: page}, [("1", "~{ST}"), ("2", "OUT"), ("3", "GND"), ("4", "VCC")])["status"] != "agreed"
    # only a leading '#N' is a pin number: 'Pin #1' in a sentence names nothing
    assert PT._unbar("Location of Pin #1") == "Location of Pin #1"


# ---- D2 F3: the exposed pad the symbol names by its net
ADM_P6 = """Table 6. Pin Function Descriptions
Pin No. Mnemonic Description
1 VOUT Regulated Output Voltage. Bypass this pin to GND with a 4.7 uF or greater capacitor.
2 VOUT Regulated Output Voltage. This pin is internally connected to Pin 1.
3 SENSE Sense Input.
4 SS Soft Start.
5 EN Regulator Enable.
6 GND Ground.
7 VIN Regulator Input Supply. Bypass this pin to GND with a 4.7 uF or greater capacitor.
8 VIN Regulator Input Supply. This pin is internally connected to Pin 7.
 EP Exposed Pad. The exposed pad is on the bottom of the package. The exposed pad enhances thermal
performance and is electrically connected to {net} inside the package. Connect the exposed pad to the
{plane} plane on the board to ensure proper operation."""
ADM_PINS = [("1", "VOUT"), ("2", "VOUT"), ("3", "SENSE"), ("4", "SS"), ("5", "EN"), ("6", "GND"), ("7", "VIN"),
            ("8", "VIN"), ("9", "GND")]


def test_the_exposed_pad_named_by_its_net_agrees_with_its_un_numbered_row():
    v = PT.check({6: ADM_P6.format(net="GND", plane="ground")}, ADM_PINS, pin_count=8)
    assert v["status"] == "agreed" and v["pins"] == 9, v
    # Allegro: 'PAD – Exposed pad ...*' and the footnote it points to
    v = PT.check({18: A4988_P18}, A4988_PINS + [("12", "~{RESET}"), ("29", "GND")], pin_count=28)
    assert v["status"] == "agreed" and v["pins"] == 9, v


def test_the_exposed_pad_row_stating_another_net_or_none_does_not_agree():
    for net, plane in (("VIN", "VIN"), ("VOUT", "copper"), ("GND or VIN", "ground")):
        v = PT.check({6: ADM_P6.format(net=net, plane=plane)}, ADM_PINS, pin_count=8)
        assert v["status"] != "agreed", (net, v)
    no_row = ADM_P6.split(" EP ")[0]
    assert PT.check({6: no_row}, ADM_PINS, pin_count=8)["status"] != "agreed"
    # the pad named by another net than its row states
    pins = ADM_PINS[:-1] + [("9", "VIN")]
    assert PT.check({6: ADM_P6.format(net="GND", plane="ground")}, pins, pin_count=8)["status"] != "agreed"
    # the pin count not known: no pin is taken for the pad
    assert PT.check({6: ADM_P6.format(net="GND", plane="ground")}, ADM_PINS)["status"] != "agreed"
    # a table that prints the pad's number itself decides by its row, as before
    numbered = ADM_P6.format(net="GND", plane="ground").replace(" EP Exposed", "9 VIN Exposed")
    assert PT.check({6: numbered}, ADM_PINS, pin_count=8)["status"] != "agreed"
    # every other pin must agree as well
    pins = [("1", "VOUT"), ("2", "VOUT"), ("3", "SS"), ("4", "SENSE")] + ADM_PINS[4:]
    assert PT.check({6: ADM_P6.format(net="GND", plane="ground")}, pins, pin_count=8)["status"] != "agreed"


def _pdf(items, bars=()):
    """A one-page PDF: items (x, y, size, text) in Helvetica, bars (x0, x1, y) drawn as thin lines."""
    import io
    content = b" ".join(b"BT /F1 %g Tf %g %g Td (%s) Tj ET" % (sz, x, y, t.encode()) for x, y, sz, t in items)
    if bars:
        content += b" 0.5 w " + b" ".join(b"%g %g m %g %g l" % (a, y, b, y) for a, b, y in bars) + b" S"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def _table(rows, bars=(), extra=()):
    """A pin table, one row a line: (number, name, size of a subscript run after the name or None, subscript)."""
    items, y = [(100, 720, 10, "Pin Name Function")], 700
    wide = {"V": 6.67, "C": 7.22, "P": 6.67, "B": 6.67}           # Helvetica, 10 pt: the subscript starts where the name ends
    for num, name, size, sub in rows:
        items += [(100, y, 10, num), (140, y, 10, name)]
        if sub:
            items.append((140 + sum(wide.get(c, 6.67) for c in name), y - 2, size, sub))
        items.append((230, y, 10, "Output"))
        y -= 20
    return _pdf(items + list(extra), bars)


def _has_pdfium():
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


def test_a_bar_over_a_pins_own_row_marks_it_whatever_the_counts():
    if not _has_pdfium():
        return
    from ecadlib import pdf_overline as PO
    # RESET barred on its own row (pin 2), plain three times in sentences lower on the page: the counts (1 : 3) do
    # not mark it, its row does
    plain = [(100, 400 - 20 * k, 10, "RESET") for k in range(3)]
    data = _table([("1", "VDD", None, None), ("2", "RESET", None, None), ("3", "GND", None, None)],
                  bars=[(140, 179, 688.5)], extra=plain)
    pins = [("1", "VDD"), ("2", "RESET"), ("3", "GND")]
    assert PT.row_bars(data, pins) == {"2": True}
    counts = PO.overlined(data)
    assert counts["RESET"] == [1, 3]
    out, done = PO.mark([{"num": n, "name": nm} for n, nm in pins], counts, PT.row_bars(data, pins))
    assert [p["name"] for p in out] == ["VDD", "~{RESET}", "GND"] and done == ["RESET"]
    # no bar on the row: nothing added, and a read that has the bar keeps it (a bar is never taken away)
    data = _table([("1", "VDD", None, None), ("2", "RESET", None, None), ("3", "GND", None, None)], extra=plain)
    assert PT.row_bars(data, pins) == {}
    out, _ = PO.mark([{"num": "2", "name": "~{RESET}"}, {"num": "1", "name": "VDD"}], PO.overlined(data),
                     PT.row_bars(data, [("2", "~{RESET}"), ("1", "VDD")]))
    assert out[0]["name"] == "~{RESET}"


def test_a_bar_on_another_pins_row_or_a_row_that_disagrees_adds_nothing():
    if not _has_pdfium():
        return
    pins = [("1", "VDD"), ("2", "RESET"), ("3", "GND")]
    # the bar is over pin 1's name, not RESET's
    data = _table([("1", "VDD", None, None), ("2", "RESET", None, None), ("3", "GND", None, None)],
                  bars=[(140, 162, 708.5)])
    assert "2" not in PT.row_bars(data, pins)
    # the table prints pin 2 plain, a second row (a drawing's '2 RESET') barred: the PDF does not settle it
    data = _table([("1", "VDD", None, None), ("2", "RESET", None, None), ("3", "GND", None, None)],
                  bars=[(140, 179, 488.5)], extra=[(100, 480, 10, "2"), (140, 480, 10, "RESET")])
    assert PT.row_bars(data, pins) == {}


def test_a_bar_over_a_name_with_a_subscript_after_it():
    if not _has_pdfium():
        return
    # STM6601: VCC with a bar, LO printed small after it (one run of the text layer, 'VCCLO'); PB with OUT after it
    # and no bar
    data = _table([("7", "VCC", 7, "LO"), ("8", "PB", 7, "OUT"), ("9", "VREF", None, None)], bars=[(140, 160, 708.5)])
    got = PT.row_bars(data, [("7", "VCCLO"), ("8", "PBOUT"), ("9", "VREF")])
    assert got == {"7": True}, got


def test_a_second_read_with_one_side_of_the_pad_is_compared_as_printed():
    from ecadlib import crosscheck as CC
    # ADM7170 (LFCSP-8 3 x 3): the first read's 2.44 x 1.6 pad turned to clear the terminals; the second read gives E2
    # 1.6 only (it took the 2.44 line for a terminal span): the same printed side agrees, the other is not compared
    first = CC.critical(dict(_dfn((2.44, 1.6)), body_length=_r(3.0, 0.1), body_width=_r(3.0, 0.1)))
    assert (first["ep_length"][0], first["ep_width"][0]) == (1.6, 2.44)
    second = dict(_second((2.44, 1.6)), ep_length=None)
    c = CC.against_read(first, second, [], [])
    assert not [d for d in c["disagreed"] if d["field"].startswith("ep_")], c
    assert "ep_width" not in c["agreed"]
    # the second read printing 2.44 as E2: it differs from the first as printed
    second = dict(_second((2.44, 2.44)), ep_length=None)
    c = CC.against_read(first, second, [], [])
    assert [d for d in c["disagreed"] if d["field"].startswith("ep_")], c
