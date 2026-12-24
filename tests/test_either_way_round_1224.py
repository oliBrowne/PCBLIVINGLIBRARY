"""Two-pad parts with no polarity (2026-12-24): a tactile switch with one contact (434121025816), a piezo transducer
driven from outside (CMT-1603-SMT-TR). A name, a polarity or another kind of part gives nothing.
Plain functions: python3 -m tests.run_all test_either_way_round_1224"""
from ecadlib import datasheet as D, librarian as L
from tests.test_letters_on_the_outline_1224 import pdf


def pins(a="1", b="2", **k):
    return [dict({"num": n, "name": s, "type": "passive", "side": side, "page": 1}, **k) for n, s, side in
            (("1", a, "left"), ("2", b, "right"))]


SWITCH, PIEZO = "SWITCH TACTILE SPST-NO 0.05A 12V", "BUZZER PIEZO 3V 16X16MM SMD"
DRIVEN = "PIEZO BUZZER TRANSDUCER low current externally driven"


def why(said=SWITCH, text="", p=None, notes=(), pads=("1", "2"), **pkg):
    p = pins() if p is None else p
    ext = {"package": dict({"name": "X"}, **pkg), "pins": p, "notes": list(notes)}
    res = {"spec": dict({"name": "X", "pin_count": 2}, **pkg), "symbol": {"pins": p}, "sidecar": {"extraction": ext}}
    return L.either_way_round(res, {"search_description": said, "data": pdf([(text or "sheet", 60, 700)])}, pads)


def test_a_switch_with_one_contact():
    assert "one contact" in why()
    for said in ("SWITCH TACTILE SPDT 0.05A 12V", "SWITCH TACTILE DPST-NO 0.05A 12V", "SWITCH TACTILE SPST-NO ILLUM RED", "",
                 "SWITCH SLIDE SPST 0.05A 12V", "LED RED 2SMD", "DIODE 100V 1A", "CAP TANT 10UF 16V", SWITCH + " WITH LED"):
        assert why(said) is None, said
    assert why(pads=("1", "2", "3")) is None and why(pads=("1", "2", "MP")) is None
    assert why(p=pins("A", "K")) is None and why(p=pins("+", "-")) is None
    assert why(pin_count=4) is None and why(same_net=[["1", "2"]]) is None and why(polarized=True) is None
    assert why(notes=["the pad with the dot is the lamp's cathode"]) is None


def test_the_sheets_own_words_of_a_polarity_or_a_lamp_hold():
    for text in ("the LED's anode is pin 1", "polarity: see page 2", "terminal (+)", "illuminated version", "with lamp", "backlight", "lighted type", ""):
        assert L.either_way_round({"spec": {}, "symbol": {"pins": pins()}, "sidecar": {"extraction": {"pins": pins()}}},
                                  {"search_description": SWITCH, "data": pdf([(text, 60, 700)])}, ("1", "2")) is None, text
    assert why(PIEZO, DRIVEN + " positive terminal marked") is None


def test_a_piezo_transducer_driven_from_outside():
    assert "piezo" in why(PIEZO, DRIVEN)
    assert why(PIEZO, DRIVEN, notes=["No pin numbers or polarity are printed; 1 and 2 are assigned."])
    assert why(PIEZO, DRIVEN, notes=["No pin numbers or polarity are printed on page 1; the + terminal is on page 2."]) is None
    for text in ("PIEZO BUZZER low current", "PIEZO BUZZER INDICATOR internally driven", "piezo transducer self driven",
                 DRIVEN + " or internally driven", "PIEZO BUZZER externally driven"):
        assert why(PIEZO, text) is None, text
    for said in ("BUZZER MAGNETIC 3V 9X9MM SMD", "AUDIO PIEZO INDICATOR 3-20V TH", "SPEAKER 8OHM 1W"):
        assert why(said, DRIVEN) is None, said


def test_a_note_that_says_no_polarity_is_printed_is_no_polarity():
    marks = lambda n: D.polarity_marks({}, {"notes": [n]})
    assert not marks("No pin numbers or polarity are printed") and marks("Pin numbers and polarity are printed")
    assert marks("No pin numbers are printed; polarity mark at the left") and marks("No pin numbers or polarity are printed; pad K left")
