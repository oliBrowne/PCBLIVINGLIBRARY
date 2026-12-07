"""Benchmark scorer: two spellings of ONE pin agree, and every named pin must agree (TOL["names"] 1.0, it was 0.8).

The 0.8 share scored a part right with a fifth of its pins given another function's name (full review 2026-11-23,
4.2), and still failed right parts on spelling alone (12-07 paid run, AL8860MP: 7 'N/C' vs 'NC', 9 'EP' vs 'GND').
Each rule here was measured on the saved 10-23 answers and the 12-06 / 12-07 paid reports; each test of a rule is
followed by the wrong-pin cases its guard must keep failing.
python3 -m tests.run_all test_eval_names_1207"""
from ecadlib.eval import score as S


def names(ours, ref, **kw):
    """symbol_names of two name lists numbered 1.. (ours, KiCad's)."""
    return S.score_symbol(list(enumerate(ours, 1)), list(enumerate(ref, 1)), **kw)["symbol_names"]


# ---------------------------------------------------------------- A. a no-connect pin's spellings
def test_no_connect_spellings_are_one_name():
    for s in ("N/C", "N.C.", "N.C", "NC", "N / C", "n/c", "n.c.", "N/C.", " N /C "):
        assert S.norm_name(s) == "NC", s
        assert S.NC_RX.match(S.norm_name(s)), s
    r = names(["SET", "GND", "N/C", "VIN"], ["SET", "GND", "NC", "VIN"])
    assert r["ok"] and (r["matched"], r["named"]) == (4, 4), r
    assert names(["SET", "GND", "NC", "VIN"], ["SET", "GND", "N/C", "VIN"])["ok"]


def test_no_connect_fix_keeps_the_slash_rules():
    # a multi-function pin: the same functions in any order (KiCad's TA0.2/P1.3 is the datasheet's P1.3/TA0.2)
    assert S.norm_name("TA0.2/P1.3") == S.norm_name("P1.3/TA0.2") == "P1.3TA0.2"
    assert S.norm_name("NC/FB") == S.norm_name("FB/NC") != "NC"        # a pin that is FB or left open is not NC
    assert S.norm_name("I/O") == "IO" and S.norm_name("N/A") != "NC" and S.norm_name("NIC") != "NC"
    # one name spelled with a slash is not two (Greptile #184): N/C is no-connect, not N or C
    assert not S.one_of("C", "N/C") and not S.one_of("N", "N/C") and not S.one_of("NC", "FB/NC")
    ref = ["N/C"] * 5 + ["IN", "OUT", "GND", "EN", "FB"]
    assert not names(["C"] * 5 + ref[5:], ref)["ok"]
    assert not names(["FB", "OUT"], ["N/C", "OUT"])["ok"] and not names(["N/C", "OUT"], ["FB", "OUT"])["ok"]


# ---------------------------------------------------------------- B1. ours lists the pin's functions, KiCad names one
def test_one_of_our_listed_functions_is_kicads_name():
    # C8051F320-GQ, MKE02Z16VLD4, BQ24004 (saved 10-23 answers): the datasheet's 'P0.7/VREF', KiCad's 'P0.7'
    assert S.listed("P0.7/VREF", "P0.7") and S.listed("PTA5/RESET", "PTA5") and S.listed("GND/HEATSINK", "GND")
    assert S.listed("PTC4/SWD_CLK", "SWD_CLK") and S.listed("P0.6 / CNVSTR", "CNVSTR")
    ref = ["P0.7", "P0.6", "VDD", "GND", "P0.3", "P0.2"]
    r = names(["P0.7/VREF", "P0.6/CNVSTR", "VDD", "GND", "P0.3/XTAL2", "P0.2/XTAL1"], ref)
    assert r["ok"] and (r["matched"], r["named"]) == (6, 6), r
    assert names(["GND", "GND/HEATSINK", "IN", "OUT"], ["GND", "GND", "IN", "OUT"])["ok"]      # BQ24004 pin 10


def test_a_listed_function_guards():
    assert not S.listed("P0.7/VREF", "P0.6") and not S.listed("P0.7", "P0.7") and not S.listed("", "P0.7")
    assert not S.listed("P0.7/VREF", "")
    # one name spelled with a slash is not two, and a pin left open is no pin's function
    assert not S.listed("N/C", "C") and not S.listed("I/O", "I") and not S.listed("NC/FB", "FB")
    assert not S.listed("FB/NC", "NC") and not S.listed("/RESET", "RESET")
    # ground and supply in one name is no one pin's name: it must not pass as KiCad's GND, nor as its VCC
    assert not S.listed("VCC/GND", "GND") and not S.listed("VDD/VSS", "VDD") and not S.listed("GND/VBAT", "VBAT")
    assert not names(["VCC/GND", "VCC/GND", "IN", "OUT"], ["VCC", "GND", "IN", "OUT"])["ok"]
    # another function, or two multi-function pins swapped
    assert not names(["P0.7/VREF", "P0.6", "VDD", "GND"], ["P0.5", "P0.6", "VDD", "GND"])["ok"]
    assert not names(["SCL/SCK", "SDA/SDI", "VCC", "GND"], ["SDA", "SCL", "VCC", "GND"])["ok"]
    # a function listed on two pins that KiCad names apart names neither (both names on both pins)
    r = names(["SDA/SCL", "SCL/SDA", "VCC", "GND"], ["SDA", "SCL", "VCC", "GND"])
    assert not r["ok"] and r["matched"] == 2, r
    # ... but the same function on several pins KiCad gives one name is that name (GND/HEATSINK on two GND pins)
    assert names(["GND/HEATSINK", "GND/HEATSINK", "IN", "OUT"], ["GND", "GND", "IN", "OUT"])["ok"]
    # ours' whole name is KiCad's name of another pin: that pin's name moved here, not this pin's functions listed
    # (a mutant of the saved 10-23 MKE02Z16VLD4 symbol: ours VSSA/VSS of pin 8 and VSS of pin 11 exchanged)
    ref = ["VSS/VSSA", "VSS", "VDD", "PTA5"]
    assert names(["VSSA/VSS", "VSS", "VDD", "PTA5/RESET"], ref)["ok"]
    r = names(["VSS", "VSSA/VSS", "VDD", "PTA5/RESET"], ref)
    assert not r["ok"] and (r["matched"], r["moved"]) == (3, 1), r


def test_a_listed_functions_active_low_mark_is_compared_on_that_function():
    # the mark of the function KiCad names, not of the whole name (which reads none in a name with a "/" inside)
    assert names(["PC6/~{RESET}", "VCC", "GND"], ["~{RESET}", "VCC", "GND"])["ok"]
    assert names(["~{RESET}", "VCC", "GND"], ["PC6/~{RESET}", "VCC", "GND"])["ok"]            # one_of, the same way
    r = names(["PC6/~{RESET}", "VCC", "GND"], ["RESET", "VCC", "GND"])                         # active low in ours only
    assert not r["ok"] and r["inverted"] == 1, r
    r = names(["PC6/RESET", "VCC", "GND"], ["~{RESET}", "VCC", "GND"])                         # in KiCad's only
    assert not r["ok"] and r["inverted"] == 1, r
    r = names(["RESET", "VCC", "GND"], ["PC6/~{RESET}", "VCC", "GND"])
    assert not r["ok"] and r["inverted"] == 1, r
    assert names(["/RST/C2CK", "VDD"], ["~{RST}/C2CK", "VDD"])["ok"]                           # C8051F320 pin 9, as before


def test_letters_from_across_listed_functions_are_no_short_form():
    # short_form read KiCad's SDA as a short form of ours "SDA/SCL" (norm_name sorts and joins: SCLSDA, letters S, D, A
    # in order), which let one of two pins that both list both names pass; listed() names the function KiCad has
    assert not S.short_form("SDA/SCL", "SDA") and not S.short_form("SCK/SDI", "SDI")
    assert not S.short_form("CLKIN/XTAL1", "CX1")
    # as before: part by part, a leading "/" (an active-low mark), a name in brackets, a spelled-out word
    assert S.short_form("GND/HEATSINK", "GND/HS") and S.short_form("/SHUTDOWN", "SHDN") and S.short_form("Adj (GND)", "GND")
    assert S.short_form("Switch Collector", "SwC") and S.short_form("PowerPAD", "PAD")


def test_kicads_name_of_another_pin_is_no_spelled_out_form_of_this_one():
    # AD7616 (saved 10-23 answers): KiCad's REFGND on 32 and REFINOUTGND on 34 are two pins, and REFGND is letters of
    # REFINOUTGND in order: ours REFINOUTGND copied onto 32 passed as the name KiCad's REFGND is short for
    ref = ["REFGND", "REFINOUTGND", "VCC", "GND"]
    assert names(["REFGND", "REFINOUTGND", "VCC", "GND"], ref)["ok"]
    r = names(["REFINOUTGND", "REFINOUTGND", "VCC", "GND"], ref)
    assert not r["ok"] and (r["matched"], r["moved"]) == (3, 1), r
    # as before where the spelled-out name is no pin of KiCad's (MC33063, BCV61, TPS70345's pad beside its GND pin)
    assert names(["Switch Collector", "Switch Emitter", "VCC", "GND"], ["SwC", "SwE", "VCC", "GND"])["ok"]
    assert names(["Reference GND", "REFINOUTGND", "VCC", "GND"], ref)["ok"]
    assert names(["GND", "GND/HEATSINK", "IN", "OUT"], ["GND", "GND/HS", "IN", "OUT"])["ok"]
    assert names(["GND", "GND", "IN", "OUT"], ["GND", "GND/HS", "IN", "OUT"])["ok"]              # one_of, as before


# ---------------------------------------------------------------- B2. the exposed pad: its own name, or its ground net
AL8860 = ["SET", "GND", "GND", "CTRL", "SW", "SW", "NC", "VIN", "GND"]          # KiCad's AL8860MP: 9 is the pad


def _msop8_ep():
    """A footprint_bench.numbers() dict: eight leads in two rows and the exposed pad 9 between them."""
    pads = [[str(i + 1), -2.2, -0.975 + 0.65 * i, 1.4, 0.4, 0.0] for i in range(4)]
    pads += [[str(8 - i), 2.2, -0.975 + 0.65 * i, 1.4, 0.4, 0.0] for i in range(4)]
    return {"pads": pads + [["9", 0.0, 0.0, 1.5, 1.8, 0.0]], "courtyard": [-3.2, -1.75, 3.2, 1.75]}


def test_a_pad_word_on_the_footprints_exposed_pad_is_kicads_ground():
    # AL8860MP (12-07 paid run): 9 'EP' vs 'GND'; AT24CS01-MAHM (saved 10-23 answers): 9 'EP' vs 'GND'
    ours = AL8860[:6] + ["N/C", "VIN", "EP"]
    r = names(ours, AL8860, pads=["9"])
    assert r["ok"] and (r["matched"], r["named"], r["pads"]) == (9, 9, ["9"]), r
    for word in ("EP", "EPAD", "PAD", "TAB", "Thermal Pad", "Exposed Pad", "PowerPAD", "GNDPAD", "ep"):
        for net in ("GND", "VSS", "AGND", "PGND"):
            assert names(AL8860[:8] + [word], AL8860[:8] + [net], pads=["9"])["ok"], (word, net)
    # score() takes the pad from KiCad's footprint (ep_numbers): the big pad's number
    fp = _msop8_ep()
    sc = S.score(fp, fp, list(enumerate(ours, 1)), list(enumerate(AL8860, 1)))
    assert sc["pass"] and sc["fields"]["symbol_names"]["pads"] == ["9"], sc["errors"]


def test_a_pad_word_guards():
    ours = AL8860[:8] + ["EP"]
    # the footprint must say the pin is the exposed pad: unknown (no footprint given), or another pin's number
    assert not names(ours, AL8860)["ok"] and not names(ours, AL8860, pads=[])["ok"]
    assert not names(ours, AL8860, pads=["3"])["ok"]
    # a pad word on an ordinary pin: a signal (4 CTRL), and a ground lead that is not the pad (2 GND)
    assert not names(AL8860[:3] + ["EP"] + AL8860[4:], AL8860, pads=["9"])["ok"]
    assert not names(["SET", "PAD"] + AL8860[2:], AL8860, pads=["9"])["ok"]
    # a pad on a net that is not ground must carry the net's name: EP hides a VIN / SW / drain / V- pad
    for net in ("VIN", "SW", "D", "V-", "VEE", "OUT", "GND1", "GNDS"):
        r = names(AL8860[:8] + ["EP"], AL8860[:8] + [net], pads=["9"])
        assert not r["ok"], net
    # a name that is no pad word, on the pad
    assert not names(AL8860[:8] + ["FB"], AL8860, pads=["9"])["ok"]
    assert not names(AL8860[:8] + ["VIN"], AL8860, pads=["9"])["ok"]
    # no footprint, no pad: a symbol scored on its own keeps the strict rule
    assert not S.score(None, None, list(enumerate(ours, 1)), list(enumerate(AL8860, 1)))["fields"]["symbol_names"]["ok"]
    # a part of two pads has no exposed pad (ep_numbers needs three)
    two = {"pads": [["1", -1.0, 0.0, 1.0, 1.0, 0.0], ["2", 1.0, 0.0, 3.0, 3.0, 0.0]], "courtyard": []}
    assert not S.score(two, two, [("1", "A"), ("2", "EP")], [("1", "A"), ("2", "GND")])["fields"]["symbol_names"]["ok"]


def test_the_makers_ground_on_kicads_pad_word():
    # A4950K (9 PAD), DAC60504 (17 EP), TXB0104RGY (15 Pad): ours GND / VSS / GNDPAD, ground still on KiCad's GND pin
    a4950 = ["GND", "IN2", "IN1", "VREF", "VBB", "OUT1", "LSS", "OUT2", "PAD"]
    for pad in ("PAD", "EP", "Pad", "EPAD"):
        for net in ("GND", "VSS", "GNDPAD"):
            r = names(a4950[:8] + [net], a4950[:8] + [pad])
            assert r["ok"] and r["matched"] == 9 and r["moved"] == 0, (pad, net, r)


def test_the_makers_ground_on_kicads_pad_word_guards():
    a4950 = ["GND", "IN2", "IN1", "VREF", "VBB", "OUT1", "LSS", "OUT2", "PAD"]
    # ground taken off its own pin and put on the pad is a swap
    r = names(["PAD"] + a4950[1:8] + ["GND"], a4950)
    assert not r["ok"] and r["moved"] >= 1, r
    # no pin that both call ground: nothing says the pad is ground
    assert not names(["A", "B", "C", "GND"], ["A", "B", "C", "EP"])["ok"]
    assert not names(["VSS", "B", "C", "GND"], ["VBB", "B", "C", "EP"])["ok"]
    # a supply or a signal on KiCad's pad
    for net in ("VBB", "VCC", "OUT1", "SW", "NC"):
        assert not names(a4950[:8] + [net], a4950)["ok"], net
    # KiCad's no-connect pin is not its pad: the maker's ground there is not moved, and not agreed either
    r = names(["VIN", "GND", "EN", "GND", "VOUT"], ["VIN", "GND", "EN", "NC", "VOUT"])
    assert not r["ok"] and r["moved"] == 0 and r["matched"] == 4, r


# ---------------------------------------------------------------- B3. ground by its domain, on KiCad's one ground
def test_a_ground_by_its_domain_is_kicads_one_ground():
    # LT8610 (saved 10-23 answers): the datasheet's PGND on 7 and 8 and GND on the pad 17, KiCad's GND on all three
    ref = ["SYNC", "VIN", "GND", "GND", "SW", "FB", "GND"]
    r = names(["SYNC", "VIN", "PGND", "PGND", "SW", "FB", "GND"], ref)
    assert r["ok"] and (r["matched"], r["moved"]) == (7, 0), r
    # the plain ground on one side, the ground by its domain on the other: either way round
    for ours, kicads in (("AGND", "GND"), ("PGND", "GND"), ("GND", "DGND"), ("VSS", "AGND"), ("DGND", "VSS"),
                         ("AVSS", "GND"), ("GND", "PGND"), ("SGND", "GND"), ("VSSA", "VSS"), ("GND", "AVSS")):
        assert names(["A", ours, "VDD"], ["A", kicads, "VDD"])["ok"], (ours, kicads)


def test_a_ground_by_its_domain_guards():
    # KiCad's symbol with two grounds draws two nets: PGND where it has AGND is a real difference, and so is one
    # name of ours on both (the difference KiCad draws is lost)
    ref = ["IN", "AGND", "PGND", "OUT"]
    r = names(["IN", "PGND", "AGND", "OUT"], ref)
    assert not r["ok"] and r["matched"] == 2, r
    assert not names(["IN", "GND", "GND", "OUT"], ref)["ok"] and not names(["IN", "PGND", "PGND", "OUT"], ref)["ok"]
    assert not names(["IN", "AGND", "GND", "OUT"], ref)["ok"]
    assert names(["IN", "AGND", "PGND", "OUT"], ref)["ok"]
    # two domains name two different grounds, even on KiCad's only ground: PGND is not AGND
    for ours, kicads in (("PGND", "AGND"), ("DGND", "AGND"), ("AVSS", "DGND"), ("SGND", "PGND"), ("AGND", "VSSD")):
        assert not names(["A", ours, "VDD"], ["A", kicads, "VDD"])["ok"], (ours, kicads)
    # the two grounds of an isolator are two nets, and never one ground spelled two ways
    assert not names(["VDD1", "GND2", "GND1", "VDD2"], ["VDD1", "GND1", "GND2", "VDD2"])["ok"]
    assert not names(["A", "GND2", "VDD"], ["A", "GND1", "VDD"])["ok"]
    assert not names(["A", "GND1", "VDD"], ["A", "GND", "VDD"])["ok"]
    # a negative rail is not a ground (V- / VEE beside GND on a dual-supply part), nor is a ground sense pin
    for ours in ("VEE", "V-", "GNDS", "GND_SENSE", "GNDSNS", "0V"):
        assert not names(["A", ours, "VDD"], ["A", "GND", "VDD"])["ok"], ours
    assert not names(["V+", "GND", "VEE", "OUT"], ["V+", "V-", "GND", "OUT"])["ok"]              # swapped with the rail
    assert not names(["V+", "PGND", "V-", "OUT"], ["V+", "VEE", "GND", "OUT"])["ok"]             # KiCad: GND and VEE
    # ground on a supply pin, or on a signal pin, is still wrong
    r = names(["PGND", "VDD", "A"], ["VDD", "GND", "A"])
    assert not r["ok"] and r["moved"], r
    assert not names(["A", "AGND", "VDD"], ["A", "FB", "VDD"])["ok"]


def test_a_gnd_and_a_vss_of_kicads_own_symbol_are_two_nets():
    # AD5274BRM (VSS on 4, GND on 6) and IR4301 (GND on 2, VSS on 7) are the two KiCad symbols of the 331 with both
    # names: VSS is the negative supply there, no spelling of GND. One name of ours on both pins names one of them
    # wrong (a mutant of the saved 10-23 AD5274BRM symbol, which the plain-ground spellings let through)
    ref = ["VDD", "VSS", "A", "GND", "SCL"]
    assert names(["VDD", "VSS", "A", "GND", "SCL"], ref)["ok"]
    for ours in ("VSS", "GND"):
        r = names(["VDD", ours, "A", ours, "SCL"], ref)
        assert not r["ok"] and (r["matched"], r["moved"]) == (4, 1), (ours, r)
    r = names(["VDD", "GND", "A", "VSS", "SCL"], ref)                                             # swapped, as before
    assert not r["ok"] and (r["matched"], r["moved"]) == (3, 2), r
    # where KiCad's symbol has the one name, a maker's VSS is still its GND (ENS210), on every pin of it
    assert names(["VDD", "VSS", "A", "VSS", "SCL"], ["VDD", "GND", "A", "GND", "SCL"])["ok"]
    assert names(["VDD", "GND", "A", "GND", "SCL"], ["VDD", "VSS", "A", "VSS", "SCL"])["ok"]
    # and KiCad's GNDPAD is its ground's own pad (LTC4060EDHC: ours GND on 16 and on the pad 17), beside a VSS too
    assert names(["VCC", "GND", "GND"], ["VCC", "GND", "GNDPAD"])["ok"]
    assert names(["VCC", "VSS", "VSS"], ["VCC", "GND", "GNDPAD"])["ok"]
    assert names(["VDD", "VSS", "GND", "GND"], ["VDD", "VSS", "GND", "GNDPAD"])["ok"]
    assert not names(["VDD", "VSS", "GND", "VSS"], ["VDD", "VSS", "GND", "GNDPAD"])["ok"]


# ---------------------------------------------------------------- B4. the one supply: VCC or VDD
def test_the_one_supply_spelled_vcc_or_vdd():
    # TLP2361, TLP2745, AM26LS31CN (saved 10-23 answers): the datasheet's VCC, KiCad's VDD; 16550: VDD and VCC
    r = names(["A", "NC", "K", "GND", "VO", "VCC"], ["A", "NC", "K", "GND", "VO", "VDD"])
    assert r["ok"] and r["matched"] == 6, r
    assert names(["VDD", "GND", "D0"], ["VCC", "GND", "D0"])["ok"]
    assert names(["VCC", "VCC", "GND"], ["VDD", "VDD", "GND"])["ok"]                             # one name on two pins


def test_the_one_supply_guards():
    # two supplies are two rails: swapped, or one name of ours on both
    ref = ["VCC", "VDD", "GND", "OUT"]
    r = names(["VDD", "VCC", "GND", "OUT"], ref)
    assert not r["ok"] and r["matched"] == 2 and r["moved"] == 2, r
    assert not names(["VDD", "VDD", "GND", "OUT"], ref)["ok"] and not names(["VCC", "VCC", "GND", "OUT"], ref)["ok"]
    # another supply name on either side: the symbol has two rails, each keeps its exact name
    assert not names(["VCC", "VDDIO", "GND"], ["VDD", "VDDIO", "GND"])["ok"]
    assert not names(["VCC", "AVCC", "GND"], ["VDD", "REF", "GND"])["ok"]
    assert not names(["VCC", "VBAT", "GND"], ["VDD", "VBAT", "GND"])["ok"]
    # only the plain pair: a rail with its domain, bank or battery in the name is another name
    for ours, kicads in (("AVDD", "VDD"), ("VCCA", "VDD"), ("VBAT", "VCC"), ("VDD", "VCC1"), ("VDDIO", "VCC"),
                         ("V+", "VDD"), ("VIN", "VDD"), ("VS", "VCC")):
        assert not names(["A", ours, "GND"], ["A", kicads, "GND"])["ok"], (ours, kicads)
    # a supply on a ground pin is a short, and a supply on a signal pin a wrong name
    r = names(["GND", "VCC", "A"], ["VDD", "GND", "A"])
    assert not r["ok"] and r["moved"], r
    assert not names(["A", "VCC", "GND"], ["A", "EN", "GND"])["ok"]


# ---------------------------------------------------------------- B5. the one input, the one output
def test_the_one_input_or_output_however_it_is_spelt():
    # OPA569DWP (saved 10-23 answers): ours VO on 14 and 15, KiCad's OUT; a regulator's IN / OUT, VIN / VOUT, VI / VO
    for o, k in (("OUT", "VOUT"), ("VOUT", "OUT"), ("VO", "OUT"), ("OUT", "VO"), ("Output", "VOUT")):
        assert names(["GND", o, "EN"], ["GND", k, "EN"])["ok"], (o, k)
    for o, k in (("IN", "VIN"), ("VIN", "IN"), ("IN", "VI"), ("VI", "IN"), ("Input", "VIN")):
        assert names(["GND", o, "EN"], ["GND", k, "EN"])["ok"], (o, k)
    assert names(["IN", "GND", "OUT"], ["VIN", "GND", "VOUT"])["ok"] and names(["VIN", "GND", "VOUT"], ["VI", "GND", "VO"])["ok"]
    assert names(["V+", "VO", "VO", "V-"], ["V+", "OUT", "OUT", "V-"])["ok"]                     # one name on two pins


def test_the_one_input_or_output_guards():
    # a numbered or lettered output is another pin: OUT1 / VOUT2, OUT / OUTB, IN / IN1, VOUT / VOUT2
    for o, k in (("OUT1", "VOUT2"), ("OUT", "OUTB"), ("OUTB", "OUT"), ("IN", "IN1"), ("VOUT", "VOUT2"), ("OUT1", "VOUT1"),
                 ("VOUT1", "OUT"), ("INA", "VIN"), ("OUT", "VOUTSNS")):
        assert not names(["GND", o, "EN"], ["GND", k, "EN"])["ok"], (o, k)
    # two names of the class on one side are two pins (a switch's logic IN beside its supply VIN): exact names only
    ref = ["VIN", "IN", "GND", "OUT"]
    assert names(["VIN", "IN", "GND", "OUT"], ref)["ok"]
    assert not names(["IN", "IN", "GND", "OUT"], ref)["ok"]
    assert names(["VI", "IN", "GND", "OUT"], ref)["ok"]         # VI is VIN whatever else the symbol has, as before
    assert names(["IN", "GND", "VO", "OUT"], ["IN", "GND", "VOUT", "OUT"])["ok"]                 # and VO is VOUT
    assert not names(["IN", "GND", "OUT", "OUT"], ["IN", "GND", "VOUT", "OUT"])["ok"]            # but OUT is not
    r = names(["IN", "VIN", "GND", "OUT"], ref)
    assert not r["ok"] and r["moved"] == 2, r
    assert not names(["IN", "VIN", "GND"], ["VIN", "EN", "GND"])["ok"]                           # two of ours
    # input and output swapped, in any spelling
    assert not names(["OUT", "GND", "IN"], ["VIN", "GND", "VOUT"])["ok"]
    assert not names(["VOUT", "GND", "VIN"], ["VI", "GND", "VO"])["ok"]
    assert not names(["VO", "GND", "VI"], ["IN", "GND", "OUT"])["ok"]


# ---------------------------------------------------------------- B6. a small n after the name: active low
def test_a_small_n_after_the_name_is_the_active_low_mark():
    # STULPI01A (saved 10-23 answers): ST prints RESETn, CSn/PWRDN, PSWn ("active low"), KiCad ~{RESET}, ~{CS}/PWRDN
    r = names(["CSn/PWRDN", "RESETn", "PSWn", "CLK"], ["~{CS}/PWRDN", "~{RESET}", "~{PSW}", "CLK"])
    assert r["ok"] and (r["matched"], r["inverted"]) == (4, 0), r
    assert names(["~{RESET}", "INT1n"], ["RESETn", "~{INT1}"])["ok"]                             # either side
    assert names(["RESETn", "A"], ["RESET#", "A"])["ok"] and names(["RESETn", "A"], ["nRESET", "A"])["ok"]


def test_a_small_n_guards():
    # only where the other side marks that pin active low: beside a name with no mark the small n is a letter of the
    # name, as it was (RESETn is KiCad's RESETN, and is not its RESET)
    r = names(["RESETn", "CSn/PWRDN", "CLKn", "CSn"], ["RESETN", "CSN/PWRDN", "CLKN", "CSN"])
    assert r["ok"] and (r["matched"], r["inverted"]) == (4, 0), r
    assert names(["RESETN", "A"], ["RESETn", "A"])["ok"] and names(["RESETn", "A"], ["RESETn", "A"])["ok"]
    r = names(["RESETn", "CLK"], ["RESET", "CLK"])
    assert not r["ok"] and r["matched"] == 1 and "'RESETn' vs 'RESET'" in r["error"], r
    assert not names(["RESET", "CLK"], ["RESETn", "CLK"])["ok"]
    # the mark must be on the same function: ours CSn where KiCad marks PWRDN is another pin's sense
    assert not names(["CSn/PWRDN", "A"], ["CS/~{PWRDN}", "A"])["ok"]
    assert S.small_n("CSn/PWRDN", "CS/~{PWRDN}") == "CSn/PWRDN" and S.small_n("CSn/PWRDN", "~{CS}/PWRDN") == "~{CS}/PWRDN"
    assert S.small_n("RESETn", "RESETN") == "RESETn" and S.small_n("RESETn", "nRESET") == "~{RESET}"
    assert S.small_n("RESETn", "R\\E\\S\\E\\T\\") == "~{RESET}" and S.small_n("RESET", "~{RESET}") == "RESET"
    # an upper-case N may be a letter of the name (SDN, EN, GAIN, RTN): RESETN is not ~{RESET}
    assert not names(["RESETN", "CLK"], ["~{RESET}", "CLK"])["ok"] and not names(["SDN", "CLK"], ["~{SD}", "CLK"])["ok"]
    assert not names(["EN", "CLK"], ["~{E}", "CLK"])["ok"] and not names(["Vin", "CLK"], ["~{VI}", "CLK"])["ok"]
    assert not names(["Dn", "CLK"], ["~{D}", "CLK"])["ok"]                                       # one letter: no name
    # the negative leg of a pair is not an active-low pin: CLKn beside CLKp
    r = names(["CLKp", "CLKn", "A"], ["CLK_P", "CLK_N", "A"])
    assert r["ok"] and r["inverted"] == 0, r
    assert not names(["CLKp", "CLKn", "A"], ["CLKP", "~{CLK}", "A"])["ok"]
    # another name with the mark is still another name
    assert not names(["RESETn", "CLK"], ["~{INT}", "CLK"])["ok"] and not names(["CSn", "CLK"], ["~{RESET}", "CLK"])["ok"]


# ---------------------------------------------------------------- a dash from PDF text
def test_a_dash_or_minus_sign_is_a_hyphen():
    # LTM4671 (saved 10-23 answers): the datasheet's TSENSE0– and VOSNS0– (an en dash), KiCad's TSENSE0^{-}
    for dash in "\u2013\u2212\u2010\u2011":           # en dash, minus sign, hyphen, non-breaking hyphen
        assert S.norm_name("TSENSE0" + dash) == S.norm_name("TSENSE0^{-}") == S.norm_name("TSENSE0-"), repr(dash)
    r = names(["VOSNS0–", "VOSNS0+", "TSENSE3–"], ["VOSNS0^{-}", "VOSNS0^{+}", "TSENSE3^{-}"])
    assert r["ok"] and r["matched"] == 3, r
    # the signs swapped still differ, and a digit for a letter is another name (LTM4671's pinout table prints V0SNS0+
    # for VOSNS0+: D0 and DO are two pins, so only the datasheet's own text credits it, runner.printed_names)
    assert not names(["VOSNS0–", "VOSNS0+"], ["VOSNS0^{+}", "VOSNS0^{-}"])["ok"]
    assert not names(["V0SNS0+", "GND"], ["VOSNS0^{+}", "GND"])["ok"]
    assert not names(["V0SNS2+", "GND"], ["VOSNS2", "GND"])["ok"]


# ---------------------------------------------------------------- a plus sign on a name that has no minus leg
def test_a_plus_sign_on_a_name_with_no_minus_leg():
    # LTM4671 (saved 10-23 answers): J10 is VOSNS1 in the datasheet's pin functions and in KiCad, VOSNS1+ in its
    # pinout table and circuits. Channels 0 and 3 have the pair VOSNS0+ / VOSNS0-, channels 1 and 2 one sense pin
    ref = ["VOSNS0^{+}", "VOSNS0^{-}", "VOSNS1", "VOSNS2", "GND"]
    r = names(["VOSNS0+", "VOSNS0–", "VOSNS1+", "VOSNS2+", "GND"], ref)
    assert r["ok"] and (r["matched"], r["inverted"]) == (5, 0), r
    assert names(["VOSNS0+", "VOSNS0-", "VOSNS1", "GND"], ["VOSNS0^{+}", "VOSNS0^{-}", "VOSNS1^{+}", "GND"])["ok"]   # either side
    assert names(["SENSE+", "SENSE+", "GND"], ["SENSE", "SENSE", "GND"])["ok"]                   # one name on two pins
    assert S.plus_leg("VOSNS1+", "VOSNS1", []) and S.plus_leg("VOSNS1", "VOSNS1^{+}", [("GND", "GND"), ("VOSNS2+", "VOSNS2")])


def test_a_plus_sign_guards():
    # the name has a minus leg: the plus is one leg of a pair, and the bare name is not it
    r = names(["VOSNS0+", "VOSNS0–", "GND"], ["VOSNS0", "VOSNS0^{-}", "GND"])
    assert not r["ok"] and r["matched"] == 2 and "'VOSNS0+' vs 'VOSNS0'" in r["error"], r
    assert not names(["IN+", "IN-", "OUT"], ["IN", "INB", "OUT"])["ok"]                          # the leg on our side only
    assert not names(["IN+", "INN", "OUT"], ["IN", "IN-", "OUT"])["ok"]                          # on KiCad's side only
    # a minus sign is the other leg, never the bare name (norm_name drops a dash): VOSNS1- is not VOSNS1+
    assert not names(["VOSNS1–", "GND"], ["VOSNS1^{+}", "GND"])["ok"] and not names(["VOSNS1+", "GND"], ["VOSNS1^{-}", "GND"])["ok"]
    assert not S.plus_leg("VOSNS1-", "VOSNS1+", []) and not S.plus_leg("VOSNS1^{+}", "VOSNS1 –", [])
    # the bare name, or the name with its plus, on another pin too: two pins, and the plus tells them apart
    assert not names(["OUT+", "OUT", "GND"], ["OUT", "OUTB", "GND"])["ok"]
    assert not names(["OUT+", "FB", "GND"], ["OUT", "OUT+", "GND"])["ok"]
    assert not S.plus_leg("VOSNS1+", "VOSNS1", [("VOSNS1", "FB")]) and not S.plus_leg("VOSNS1+", "VOSNS1", [("FB", "VOSNS1+")])
    # another name, the same name, and a sign with no name (or one letter) before it
    assert not names(["VOSNS2+", "GND"], ["VOSNS1", "GND"])["ok"] and not S.plus_leg("VOSNS1+", "VOSNS1+", [])
    assert not S.plus_leg("", "+", []) and not S.plus_leg("+", "IN", []) and not S.plus_leg("A+", "A", [])
    assert not names(["+", "GND"], ["IN", "GND"])["ok"]
    # a rail of a pair: VCC+ beside VCC- is not the one VCC
    assert not names(["VCC+", "VCC-", "OUT"], ["VCC", "VEE", "OUT"])["ok"]


def test_a_plus_sign_left_over_after_the_datasheets_printed_names():
    # LTM4671 as the runner scores it: the pinout table prints "G8 V0SNS0+" (a zero for the O) and "J10 VOSNS1+".
    # printed_names stands in for G8, but J10 is no difference to it (it compares names without their signs), so
    # with every pin now needed the part failed on J10 alone until the plus rule
    from ecadlib.eval import runner as R
    ref = [("F8", "VOSNS0^{-}"), ("G8", "VOSNS0^{+}"), ("J10", "VOSNS1"), ("A1", "GND")]
    ours = [("F8", "VOSNS0–"), ("G8", "V0SNS0+"), ("J10", "VOSNS1+"), ("A1", "GND")]
    sc = S.score(None, None, ours, ref)
    sc = {"pass": False, "fields": dict(sc["fields"]), "errors": list(sc["errors"])}
    f = sc["fields"]["symbol_names"]
    assert not f["ok"] and (f["matched"], f["named"]) == (3, 4) and "G8: 'V0SNS0+' vs 'VOSNS0^{+}'" in f["error"], f
    assert R.printed_names(sc, ours, ref, "PIN ID FUNCTION F8 VOSNS0– G8 V0SNS0+ H8 PGOOD1 J10 VOSNS1+ K10 FREQ12")
    assert sc["fields"]["symbol_names"]["ok"] and sc["fields"]["symbol_names"]["printed"] == ["G8"]
    # a text that does not print the name at its pin credits nothing
    sc = {"pass": False, "fields": dict(S.score(None, None, ours, ref)["fields"]), "errors": []}
    assert not R.printed_names(sc, ours, ref, "VOSNS0+ (G8), VOSNS3+ (N11): Positive Input to the Differential Amplifier")


# ---------------------------------------------------------------- C. every named pin must agree
def test_every_named_pin_must_agree():
    assert S.TOL["names"] == 1.0
    # a fifth of the pins given another function's name was scored right (full review 2026-11-23, 4.2)
    ref = ["VIN", "GND", "EN", "FB", "SW", "BST", "PG", "SS", "RT", "CLKOUT"]
    r = names(ref[:8] + ["CLKOUT", "RESET"], ref)
    assert not r["ok"] and (r["matched"], r["named"]) == (8, 10), r
    r = names(ref[:9] + ["RESET"], ref)
    assert not r["ok"] and (r["matched"], r["named"], r["moved"]) == (9, 10, 0) and "10: 'RESET' vs 'CLKOUT'" in r["error"], r
    assert names(ref, ref)["ok"]
    # the looser share can still be asked for (--tol names=0.8)
    assert names(ref[:9] + ["RESET"], ref, tol={"names": 0.8})["ok"]


def test_real_differences_of_the_saved_runs_still_fail():
    # 2ED21824S06J read from the 2ED2184 datasheet: IN and /SD where the part has HIN and LIN
    ref = ["HIN", "LIN", "VSS", "COM", "LO", "VCC", "VS", "HO", "VB", "NC"]
    assert not names(["IN", "/SD"] + ref[2:], ref)["ok"]
    # KBU4A: the bridge's + and - leads swapped
    assert not S.score_symbol([("1", "-"), ("2", "~"), ("3", "~"), ("4", "+")],
                              [("1", "+"), ("2", "~"), ("3", "~"), ("4", "-")])["symbol_names"]["ok"]
    # FDMT800100DC (12-06 paid run): 'S' where KiCad has 'D', with D on its own pin too
    r = names(["S", "G", "S"], ["S", "G", "D"])
    assert not r["ok"], r
    # 27C256's O0..O7 where KiCad has D0..D7, SM6T100A's K / A for A1 / A2: only a checked erratum settles those
    assert not names(["O0", "O1", "VCC", "GND"], ["D0", "D1", "VCC", "GND"])["ok"]
    assert not names(["K", "A"], ["A1", "A2"])["ok"]
    # OPA569DWP: a spelled-out name KiCad abbreviates another way, and an active-low flag without its bar
    assert not names(["Current Limit Set", "V+"], ["ISET", "V+"])["ok"]
    assert not names(["TFLAG", "V+"], ["~{TFLAG}", "V+"])["ok"]


def test_a_second_scoring_keeps_the_exposed_pad():
    # the runner scores the names again for a checked erratum and for names the datasheet prints: with the exposed
    # pad the first scoring had (the footprint's), or a part with both would fail on its pad the second time
    from ecadlib.eval import runner as R
    fp = _msop8_ep()
    ref = list(enumerate(["IN", "GND", "X7", "NC", "A", "B", "C", "D", "GND"], 1))
    ours = list(enumerate(["IN", "GND", "Mode Select", "NC", "A", "B", "C", "D", "EP"], 1))

    def scored():
        sc = S.score(fp, fp, ours, ref)
        f = sc["fields"]["symbol_names"]
        assert not sc["pass"] and (f["matched"], f["named"], f["pads"]) == (8, 9, ["9"]), f
        return sc
    sc = scored()
    assert R.printed_names(sc, ours, ref, "1 IN 2 GND 3 Mode Select 4 NC") and sc["pass"], sc["fields"]["symbol_names"]
    sc = scored()
    erratum = {"symbol_names": {"ours": [["3", "Mode Select"]], "why": "datasheet p3: pin 3 is Mode Select"}}
    assert R.apply_errata(sc, ours, erratum, ref) == ["symbol_names"] and sc["pass"], sc["fields"]["symbol_names"]
    # the pad is still needed: the same symbol scored with no footprint is not credited
    sc = S.score(None, None, ours, ref)
    sc = {"pass": False, "fields": dict(sc["fields"]), "errors": list(sc["errors"])}
    assert not R.printed_names(sc, ours, ref, "1 IN 2 GND 3 Mode Select 4 NC")
    assert R.apply_errata(sc, ours, erratum, ref) == []
