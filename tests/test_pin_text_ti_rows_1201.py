"""Two ways a TI "Pin Functions" table hid pins from the text-layer pin check (clear-rate run 2026-12-01): a wrapped
description glued to the row's name, and a pin named like a ball ("L1") with a list of numbers. And the exposed pad,
printed by name only. Page texts copied from the PDFs' text layers (TPS563201, TPS63020)."""
from ecadlib import pin_text as PT

TPS563201 = """Pin Functions
PIN
I/O DESCRIPTION
NAME NO.
Ground pin Source terminal of low-side power NFET as well as the ground terminal forGND 1 — controller circuit. Connect sensitive VFB to this GND at a single point.
SW 2 O Switch node connection between high-side NFET and low-side NFET.
VIN 3 I Input voltage supply pin. The drain terminal of high-side power NFET.
VFB 4 I Converter feedback input. Connect to output voltage with feedback resistor divider.
EN 5 I Enable input control. Active high and must be pulled up to enable the device.
Supply input for the high-side NFET gate drive circuit. Connect 0.1 µF capacitor betweenVBST 6 O VBST and SW pins."""

TPS563201_PINS = [("1", "GND"), ("2", "SW"), ("3", "VIN"), ("4", "VFB"), ("5", "EN"), ("6", "VBST")]

TPS63020 = """Pin Functions
PIN
I/O DESCRIPTION
NAME NO.
EN 12 I Enable input (1 enabled, 0 disabled) , must not be left open
FB 3 I Voltage feedback of adjustable versions, must be connected to VOUT on fixed output voltage
versions
GND 2 Control / logic ground
L1 8, 9 I Connection for inductor
L2 6, 7 I Connection for inductor
PS/SYNC 13 I Enable / disable power save mode (1 disabled, 0 enabled, clock signal for synchronization), must
not be left open
PG 14 O Output power good (1 good, 0 failure; open drain)
PGND PowerPAD™ Power ground
VIN 10, 11 I Supply voltage for power stage
VOUT 4, 5 O Buck-boost converter output
VINA 1 I Supply voltage for control stage
PowerPAD™ Must be connected to PGND. Must be soldered to achieve appropriate power dissipation."""

TPS63020_PINS = [("1", "VINA"), ("2", "GND"), ("3", "FB"), ("4", "VOUT"), ("5", "VOUT"), ("6", "L2"), ("7", "L2"),
                 ("8", "L1"), ("9", "L1"), ("10", "VIN"), ("11", "VIN"), ("12", "EN"), ("13", "PS/SYNC"),
                 ("14", "PG"), ("15", "PGND")]


def test_name_glued_to_a_wrapped_description():
    v = PT.check({4: TPS563201}, TPS563201_PINS)
    assert v["status"] == "agreed" and v["pins"] == 6, v


def test_glued_name_with_a_wrong_number_still_disagrees():
    pins = [("1", "SW"), ("2", "GND")] + TPS563201_PINS[2:]
    assert PT.check({4: TPS563201}, pins)["status"] != "agreed"


def test_a_name_that_starts_lower_case_is_never_split():
    assert PT._GLUED.match("nRESET") is None and PT._GLUED.match("xRST") is None
    assert PT._GLUED.match("forGND").groups() == ("for", "GND")
    text = "nRESET 1 I Reset input\nVCC 2 Supply\nGND 3 Ground"
    v = PT.check({1: text}, [("1", "RESET"), ("2", "VCC"), ("3", "GND")])
    assert v["status"] != "agreed", v                  # RESET is not nRESET


def test_ball_like_name_with_a_list_of_numbers():
    v = PT.check({4: TPS63020}, TPS63020_PINS[:14])
    assert v["status"] == "agreed" and v["pins"] == 14, v


def test_exposed_pad_printed_by_name():
    v = PT.check({4: TPS63020}, TPS63020_PINS)
    assert v["status"] == "agreed" and v["pins"] == 15, v


def test_exposed_pad_with_another_name_is_not_confirmed():
    v = PT.check({4: TPS63020}, TPS63020_PINS[:14] + [("15", "VIN")])
    assert v["status"] != "agreed", v                  # VIN is printed with other numbers: disagreed


def test_pin_one_above_the_rest_printed_with_its_number():
    text = "A 1 x\nB 2 x\nC 3 x\nD 4 x"
    v = PT.check({1: text}, [("1", "A"), ("2", "B"), ("3", "C"), ("4", "D")])
    assert v["status"] == "agreed" and v["pins"] == 4, v


def test_exposed_pad_only_one_above_a_full_run():
    assert PT._ep_pin([("1", "A"), ("2", "B"), ("4", "C")]) is None           # 3 left out: not an exposed pad
    assert PT._ep_pin([("1", "A"), ("2", "B"), ("3", "EP")]) == ("3", "EP")
    assert PT._ep_pin([("1", "A"), ("2", "B"), ("3", "EP")], pin_count=3) is None


def test_exposed_pad_name_the_table_never_prints():
    v = PT.check({4: TPS63020}, TPS63020_PINS[:14] + [("15", "AGND")])
    assert v["status"] == "unchecked" and "exposed pad" in v["why"], v


def test_a_left_out_top_pin_is_not_taken_for_an_exposed_pad():
    text = "PIN NAME FUNCTION\n1 OUTA Output A\n2 -INA Inverting input A\n3 +INA Noninverting\n4 V- Negative supply"
    pins = [("1", "OUTA"), ("2", "-INA"), ("3", "+INA"), ("4", "V-"), ("5", "NC")]
    assert PT._ep_pin(pins) is None                                       # a no-connect is no exposed pad
    assert PT.check({3: text}, pins)["status"] == "unchecked"            # the NC row the table leaves out
    assert PT.check({3: text.rsplit("\n", 1)[0]}, pins[:4])["status"] != "agreed"   # V- missing: not the pad


def test_the_plain_check_still_sees_the_no_connects():
    text = ("Pin Functions: SOT-23\nNAME SOT-23\nEN 3 I Enable input.\nGND 2 Common ground.\nIN 1 I Input supply.\n"
            "OUT 5 O Regulated output.")
    pins = [("1", "IN"), ("2", "GND"), ("3", "EN"), ("4", "NC"), ("5", "OUT")]
    assert PT._ep_pin(pins) == ("5", "OUT")                               # the top pin of a full run: a candidate
    assert PT.check({3: text}, pins, blank=True)["status"] == "unchecked"  # NC 4 has no row: not agreed, as before
