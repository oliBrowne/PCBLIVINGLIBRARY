"""Small things the last looks of the audit left open (2026-12-23): two wrong lines the review thread still got through, ratings that stood
only in a column of their own and were lost, and connectors that waited for no good reason.
Plain functions, no pytest needed: python3 -m tests.run_all test_followup_1223"""
import csv
import json
import tempfile

from ecadlib import change_diff as CD, change_gate as CG, connectors as CN, librarian as L, mpn_decode as MD, providers as PV, stdparts as SP
from tests.fixtures_lite import lite
from tests.test_audit1221_bom_values import _run, _why

HEAD = ["Designator", "Value", "Footprint", "Manufacturer Part Number", "Manufacturer", "Description"]


def _hold(**line):
    """What the reader holds one BOM line for ('' = nothing)."""
    MD.fill_lines([line])
    return line.get("bom_hold") or ""


# ------------------------------------------------------------------ two wrong lines
def test_the_lowest_diode_of_a_family_beside_the_highest_ones_volts_is_held():
    """1N4001 beside '1000V 1A' is the likeliest slip in that family, and 50 V to 1000 V is just 20 times: it was taken for a surge."""
    for mpn in ("1N4001", "S1A", "M1", "US1A", "RS1A"):
        why = _hold(designator="D1", mpn=mpn, value="", description="1000V 1A")
        assert f"{mpn} is a 50V" in why, (mpn, why)
    for mpn, said in (("1N4007", "1000V 1A, surge 30A"), ("1N4001", "50V 1A, surge 30A"), ("1N5819", "40V 1A, 25A surge"), ("SS34", "Schottky 40 V, 3 A, surge 80A"), ("S1A", "50V 1A, 1000V isolated board")):
        assert not _hold(designator="D1", mpn=mpn, value="", description=said), (mpn, said)


COILS = ("LQH32CN4R7M53L", "LQW18AN56NJ00D", "LQG15HS47NJ02D", "SRR1260-100M", "SRN8040-100M", "SRP7030-4R7M", "SRU8043-100Y", "SDR0403-100ML", "CDRH104R-100NC", "CDRH6D28NP-100NC",
         "IHLP2525CZER2R2M01", "XAL6060-222MEC", "XFL4020-222MEC", "MSS1048-103MLC", "LPS4018-103MRB", "DO1608C-103MLC", "VLS3015CX-100M", "VLF10040T-100M4R0", "SLF7045T-100M1R3-PF", "CLF7045NIT-100M-D",
         "NRS4018T100MDGJ", "NR5040T100M", "SWPA3015S100MT", "MWSA0603S-4R7MT", "SPM6530T-4R7M", "DFE252012F-1R0M", "7447789004", "744032100")


def test_a_coils_number_is_no_beads_whatever_the_line_calls_it():
    """'ferrite bead 600R' beside a coil's number came out with a bead's symbol: only the numbers with a chip size in them were known as coils."""
    for mpn in COILS:
        why = _hold(designator="L1", mpn=mpn, value="", description="ferrite bead 600R")
        assert f"{mpn} is an inductor by its series" in why, (mpn, why)
        assert not SP.is_ferrite("FB1", "ferrite bead 600R", mpn), mpn
        for said in ("4.7uH", "FIXED IND 10UH", "Shielded ferrite drum core", "4.7uH Ferrite Bead Inductor", ""):
            assert not _hold(designator="L1", mpn=mpn, value="", description=said), (mpn, said)
    for mpn in ("BLM18PG121SN1D", "MPZ1608S601ATA00", "MMZ1608Y301BTA00", "742792651", "BKP1608HS121-T", "HZ0603A601R-10", "MH1608-601Y", "ILBB0603ER601V", "FBMH3216HM501NT"):
        assert SP.is_ferrite(mpn=mpn) and not _hold(designator="FB1", mpn=mpn, value="", description="ferrite bead"), mpn
    assert "SRR1260-100M is an inductor's by its series" in _hold(designator="R5", mpn="SRR1260-100M", value="10k", description="")
    for mpn in ("NRF52832-QFAA-R", "NR", "DO-214AC", "LQFP64", "LPS22HBTR", "LPS25HB", "SRP", "CR1220", "MSS", "SPM0405HD4H", "744", "74HC595D", "XFL"):          # chips, a cell holder, a pressure sensor, a microphone
        assert not SP.COIL_MPN.match(SP._norm(mpn)), mpn


# ------------------------------------------------------------------ what an update from 0.4.1 held for no reason (100 real libraries)
def test_a_line_read_better_is_no_changed_line():
    """'the BOM line changed (empty -> C272875)' held 12 released parts of a list nobody had touched: 0.4.1 did not read the title of its
    LCSC column. The part number is the same, and it says which part the line is."""
    line = {"mpn": "CC0402KRX7R9BB473", "lcsc": "", "value": "47nF", "footprint": "C0402", "datasheet": ""}

    def edited(was, now):
        item = {"parameters": [{"name": n, "value": was[k]} for n, k in (("Manufacturer Part Number", "mpn"), ("Value", "value"),
                                                                       ("LCSC Part #", "lcsc")) if was[k]], "footprint": {"ref": "C0402"}}
        it = {"name": "X", "built_from": now, "source": {}, "footprint": {"ref": "C0402"}, "parameters": [
            {"name": "Manufacturer Part Number", "value": now["mpn"]}, {"name": "Value", "value": now["value"]}]}
        with tempfile.TemporaryDirectory() as d:
            g = CG.Guard(d, "librarian")
            return [g._bom_edited(it, dict({"source": {}, "item": item}, **head)) for head in ({"built_from": was}, {})]  # (.. by 0.4.1)
    for change in ({"lcsc": "C272875"}, {"value": "47n"}, {"value": "0.047uF"}, {"value": "47n / 47nF"}):
        assert edited(line, dict(line, **change)) == ["", ""], change
    assert edited(dict(line, lcsc="C272875"), line)[0] == ""
    for change in ({"mpn": "CC0402KRX7R9BB104"}, {"value": "100nF"}, {"mpn": "", "lcsc": "C272875"}, {"mpn": "CC0402KRX7R9BB104", "lcsc": "C1525"}):
        assert all(edited(line, dict(line, **change))), change
    assert edited(dict(line, lcsc="C272875"), dict(line, lcsc="C1525"))[0] == "C272875 -> C1525"       # another number for one that was there
    bare = dict(line, mpn="")                                              # no part number: every cell counts as before
    assert edited(bare, dict(bare, lcsc="C272875"))[0] == "empty -> C272875" and edited(bare, dict(bare, value="47n"))[0] == "47nF -> 47n"


def test_a_makers_other_name_and_a_fuses_two_currents():
    for name in ("Royal Electronic Factory", "Royal Electronic Factory (Thailand) Co Ltd", "Royal Ohm", "UNI-ROYAL(Uniroyal Elec)"):
        assert PV.same_maker("UNI-ROYAL", name) and SP.maker_is("uni-royal", name) and not PV.same_maker("Yageo", name), name
    assert not PV.same_maker("UNI-ROYAL", "Royal Philips") and PV.same_maker("Vishay", "Visha Dale")
    for said in ("6V Fuse 3A Hold 5A Trip", "Fuse, trip 1A, hold 0.5A", "PTC resettable fuse"):
        assert SP.symbol_differs("Polyfuse", said) is None and SP.symbol_differs("Fuse", said) == ("plain fuse", "resettable fuse"), said
    assert SP.symbol_differs("Polyfuse", "Fuse 3A fast") == ("resettable fuse", "plain fuse")


def _again(folder, *rows):
    """One more run on the library in this folder: {name: item} of its plan."""
    with open(folder / "bom.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([HEAD, *rows])
    L.run(folder / "bom.csv", out=folder / "lib", sources=["standard"], offline=True, cache=folder / "cache", log=lambda *a, **k: None)
    return {i["name"]: i for i in json.loads((folder / "lib" / "plan.json").read_text(encoding="utf-8"))}


@lite
def test_a_name_that_was_kept_once_is_kept_on_every_later_run(tmp_path, monkeypatch):
    """The Value of a released part written another way (200 ohm sign / 200) kept its name on the first run after it and lost it on the next:
    a placed RES-0201-200Ohm was then a part the library no longer listed."""
    line = lambda value: ["R1", value, "Resistor_SMD:R_0201_0603Metric", "RC0201FR-07200RL", "YAGEO", ""]
    for first, then in (("200\u03a9", "200"), ("0.2k", "200R")):
        d = tmp_path / then
        d.mkdir()
        name, = _again(d, line(first))
        for _ in range(3):
            got = _again(d, line(then))
            assert list(got) == [name] and got[name]["status"] == "ready", (name, {n: _why(i) for n, i in got.items()})
        assert list(_again(d, line(first))) == [name]                      # and the old spelling is that part again
        assert list(_again(d, line("220"))) != [name]                      # another value is another part, as before


def test_what_a_resistor_is_there_for_says_nothing_against_a_plain_one():
    """'USB-C configuration resistor' on a 5.1k R_0603 held the part: a short word the tool did not know. The bus, the supply and the signal are."""
    for kind, said in (("R", "USB-C configuration resistor"), ("R", "I2C pull-up resistor"), ("R", "CAN termination resistor"), ("R", "CAN bus termination"),
                       ("C", "LDO input/output capacitor"), ("C", "MCU decoupling capacitor"), ("R", "BOOT0 pull-down resistor for SW2"),
                       ("R", "Resistor, LED current limit"), ("R", "Status LED resistor"), ("C", "USB VCC bypass"), ("R", "GPIO0 pull-up"),
                       ("C", "CAP 47pF SM0603 NPO 50V"), ("C", "10 nF \u226550 V X7R \u00b110%"), ("R", "4k7\u03a9"), ("R", "1k5 ohm")):
        assert SP.unread_words(said, kind) == [], (said, SP.unread_words(said, kind))
    for kind, said in (("C", "SMD CAN"), ("C", "ALUM CAN 16V"), ("R", "LED, 0603, SMD"), ("R", "LED red"), ("R", "USB NTC"), ("R", "I2C resistor array"),
                       ("R", "LDO sense resistor"), ("C", "TAN for the LDO"), ("C", "MCU supply, TAJA106K010"), ("R", "USBLC6"), ("C", "LED1206"),
                       ("C", "GND +"), ("R", "UART 4P2R"), ("R", "LED array, current limit")):
        assert SP.unread_words(said, kind), said


def test_a_passive_described_only_as_another_part_is_held():
    """'5.1k, 0603' described as 'LDO', 'USB' or 'I2C EEPROM' came out as a plain resistor once those words said nothing (stress test 2026-12-23):
    they are left out only where the text also says what the resistor or capacitor is or does there."""
    for said, word in (("LDO", "LDO"), ("LDO regulator", "LDO"), ("CAN bus termination module", "CAN"), ("USB", "USB"), ("USB-C", "USB-C"), ("I2C EEPROM", "I2C"), ("MCU", "MCU"), ("SPI flash", "SPI"), ("ADC", "ADC"),
                       ("USB current limit switch", "USB"), ("LDO regulator, 5V output", "LDO"), ("DAC, 16 bit", "DAC"), ("CAN bus transceiver", "CAN"), ("USB ESD protection", "USB"),
                       # what a chip has or is, not what a resistor does
                       ("LDO with reset", "LDO"), ("LDO with enable", "LDO"), ("LDO with soft start", "LDO"), ("LDO with output discharge", "LDO"), ("LDO reset supervisor", "LDO"),
                       ("MCU with reset", "MCU"), ("USB load switch", "USB"), ("USB filter", "USB"), ("I2C address expander", "I2C"), ("USB condenser microphone", "USB"), ("USB series A connector", "USB")):
        for kind in ("R", "C"):
            assert any(w.lower().startswith(word.lower()[:3]) for w in SP.unread_words(said, kind)), (kind, said, SP.unread_words(said, kind))
    for kind, said in (("C", "LDO input"), ("C", "LDO output"), ("C", "Buck input / LDO input / LDO output"), ("C", "LDO input local"), ("C", "Wejscie LDO"), ("C", "Wyj\u015bcie LDO"),
                       ("C", "MCU & Support"), ("C", "ADC settling filter"), ("C", "MCU analog/reference bulk"), ("C", "LDO caps"), ("C", "USB-C input high-frequency bypass"),
                       ("R", "Termination, ADC filter, or transceiver idle pull-up"), ("R", "MODE strap: fitted = fixed-frequency PWM (lowest noise)"), ("R", "PWM input damping"),
                       ("R", "USB VBUS discharge"), ("R", "I2C Pullups"), ("R", "USB series termination"), ("R", "LDO feedback, top"), ("R", "I2C address"), ("R", "ADC divider"), ("R", "LDO enable"), ("R", "MCU reset"), ("R", "CAN bus terminator (optional)"),
                       ("C", "U9 VDD"), ("C", "/VCC_3V3"), ("C", "flash VCC"), ("R", "2=GND"), ("R", "1=ADC_VREF"), ("R", "2=GPIO10_R"), ("R", "USB_DP"), ("R", "USB D+"), ("R", "I2C_SDA"),
                       ("R", "150 V rating comfortably exceeds USB VBUS.")):
        assert SP.unread_words(said, kind) == [], (kind, said, SP.unread_words(said, kind))


def test_a_resistor_of_a_voltage_divider_is_a_plain_one():
    """'feedback divider top' held a 10k R_0603: a divider in one body says two values, a ratio or that its halves are matched."""
    for said in ("feedback divider top", "voltage divider", "divider", "VBUS sense divider", "Battery ADC divider upper (1% for measurement accuracy)", "Voltage-divider low-side resistor",
                 "15 k, divider top", "Pot divider", "potential divider"):
        assert SP.unread_words(said, "R") == [], (said, SP.unread_words(said, "R"))
    for said in ("Voltage divider 10k/10k", "divider 10:1", "Voltage divider, matched", "divider array", "dual divider", "divider network", "current sense divider 4T", "divider 1k + 9k",
                 "divider module", "divider ratio 10"):
        assert SP.unread_words(said, "R"), said
    assert SP.unread_words("divider", "C")


@lite
def test_the_resistors_of_a_divider_come_out_ready(tmp_path, monkeypatch):
    head = ["Designator", "Value", "Footprint", "Description", "Manufacturer Part Number"]
    got = {i["name"]: i["status"] for i in _run(tmp_path, head, ["R1", "10k", R0603, "feedback divider top", ""], ["R2", "11k", R0603, "VBUS sense divider", ""],
                                                ["R3", "12k", R0603, "Voltage divider 10k/2k", ""], ["R4", "13k", R0603, "Voltage divider", "XQ7-13K"])}
    assert got["RES-0603-10k"] == got["RES-0603-11k"] == "ready" and got["RES-0603-12k"] == "held", got
    assert all(s == "held" for n, s in got.items() if "13" in n), got          # an unknown number may be a chip divider's


# ------------------------------------------------------------------ ratings in columns of their own
C0603, R0603 = "Capacitor_SMD:C_0603_1608Metric", "Resistor_SMD:R_0603_1608Metric"


def _said(folder, header, *rows):
    """{name: (status, description)} of a library made of these rows, and again of the same rows: a second run changes nothing."""
    def once():
        L.run(folder / "bom.csv", out=folder / "lib", sources=["standard"], offline=True, cache=folder / "cache", log=lambda *a, **k: None)
        return {i["name"]: (i["status"], i["description"]) for i in json.loads((folder / "lib" / "plan.json").read_text(encoding="utf-8"))}
    folder.mkdir()
    with open(folder / "bom.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([header, *rows])
    first = once()
    assert once() == first
    return first


@lite
def test_ratings_in_columns_of_their_own_are_in_the_parts_description(tmp_path, monkeypatch):
    """A list with the columns Dielectric, Tollerance and Voltage gave 'CAP 4.7uF 0603': nobody could tell from the library which one to buy."""
    head = ["Designator", "Value", "Footprint", "Dielectric", "Tollerance", "Voltage"]
    got = _said(tmp_path / "a", head, ["C1", "4u7", C0603, "X7R", "10%", "16 V"], ["C2", "100n", C0603, "", "", "-- mixed values --"],
                ["C3", "1u 25V", C0603, "X5R", "", "25V"], ["C4", "10u", C0603, "", "", ""], ["C5", "10u", C0603, "X5R", "20%", "6V3"], ["R1", "10k", R0603, "", "1%", ""])
    assert got == {"CAP-0603-4u7": ("ready", "CAP 4.7uF 10% 16V X7R 0603"), "CAP-0603-100n": ("ready", "CAP 100nF 0603"),
                   "CAP-0603-1u25V": ("ready", "CAP 1uF 25V X5R 0603"), "CAP-0603-10u": ("ready", "CAP 10uF 20% 6.3V X5R 0603"),
                   "RES-0603-10k": ("ready", "RES 10k\u03a9 1% 0603")}, got
    got = _said(tmp_path / "b", ["Designator", "Value", "Footprint", "Description", "Rating"],
                ["C1", "4u7", C0603, "Ceramic capacitor", "16V, X7R, 10%"], ["C2", "1u", C0603, "Ceramic capacitor, 3.3V rail", "10V"],
                ["C3", "2u2", C0603, "Ceramic capacitor 16V X5R 10%", "16V"], ["R1", "10k", R0603, "Pull-up", "1%, 1/10 W"], ["R2", "4k7", R0603, "", "10/500mW"])
    assert {n: d for n, (_, d) in got.items()} == {
        "CAP-0603-4u7": "Ceramic capacitor 10% 16V X7R", "CAP-0603-1u": "Ceramic capacitor, 3.3V rail 10V", "CAP-0603-2u2": "Ceramic capacitor 16V X5R 10%",
        "RES-0603-10k": "Pull-up 1% 0.1W", "RES-0603-4k7": "RES 4.7k\u03a9 0.5W 0603"}, got


@lite
def test_two_lines_of_one_part_with_two_voltages_stay_held(tmp_path, monkeypatch):
    head = ["Designator", "Value", "Footprint", "Voltage"]
    items = _run(tmp_path, head, ["C1", "4u7", C0603, "16V"], ["C2", "4u7", C0603, "50V"])
    assert all(i["status"] == "held" and "50V" in _why(i) and "16V" in _why(i) for i in items), [(i["name"], _why(i)) for i in items]


@lite
def test_words_and_column_that_say_two_ratings_hold_a_part_without_a_number(tmp_path, monkeypatch):
    """'ceramic 16V X7R' beside a Voltage of 25V was released with both in its description (stress test 2026-12-23)."""
    head = ["Designator", "Value", "Footprint", "Description", "Voltage", "Tolerance", "Dielectric"]
    rows = {"C1": ("4u7", C0603, "Ceramic 16V X7R", "25V", "", ""), "C2": ("1u 10V", C0603, "", "16V", "", ""), "C3": ("2u2", C0603, "Ceramic X5R", "", "", "X7R"),
            "R1": ("10k 1%", R0603, "", "", "5%", ""), "R2": ("4k7", R0603, "resistor 1%", "", "5%", ""), "C4": ("1u 10V", C0603, "MLCC 0603 16V", "", "", ""),
            # no contradiction: the same said twice, a circuit's voltage, a lowest one that the other meets, one side silent
            "C5": ("4n7", C0603, "Ceramic 16V X7R", "16 V", "", "X7R"), "C6": ("10n", C0603, "3.3V rail bypass", "10V", "", ""), "C7": ("22n", C0603, "24V input bulk", "50V", "", ""),
            "C8": ("33n", C0603, "ceramic >=16V", "25V", "", ""), "C9": ("47n", C0603, "ceramic, min. 16V", "25V", "", ""), "C10": ("68n", C0603, "Ceramic", "50V", "10%", "X7R"),
            "C11": ("1n 50V", C0603, "decoupling 5V", "", "", ""), "R3": ("22k", R0603, "pull-up to 5V", "", "1%", ""), "C12": ("15n", C0603, "ceramic, 16V or higher", "50V", "", "")}
    said = {i["name"]: (i["status"], _why(i)) for i in _run(tmp_path, head, *([ref, *cells] for ref, cells in rows.items()))}
    for name, a, b in (("CAP-0603-4u7", "16V", "25V"), ("CAP-0603-1u10V", "10V", "16V"), ("CAP-0603-2u2", "X5R", "X7R"), ("RES-0603-10k1%", "1%", "5%"), ("RES-0603-4k7", "1%", "5%")):
        got = next((v for n, v in said.items() if n.split("-MLCC")[0].replace(" ", "").startswith(name)), None)
        assert got and got[0] == "held" and a in got[1] and b in got[1] and "part number" in got[1], (name, got, sorted(said))
    for name in ("CAP-0603-4n7", "CAP-0603-10n", "CAP-0603-22n", "CAP-0603-33n", "CAP-0603-47n", "CAP-0603-68n", "CAP-0603-1n50V", "RES-0603-22k", "CAP-0603-15n"):
        assert said[name][0] == "ready", (name, said[name])


def test_one_rating_in_two_spellings_and_a_column_of_another_voltage_are_no_contradiction():
    """'10uF 6V3' beside 6.3V was held: read as 6 V in one place. A test voltage, the voltage applied and the watts a resistor turns to heat are not its ratings."""
    line = lambda value, desc="", **cells: {"value": value, "description": desc, "other_cells": " | ".join(f"{k.replace('_', ' ')}: {v}" for k, v in cells.items())}
    for kind, x in (("C", line("10uF 6V3", Voltage="6.3V")), ("C", line("10uF/6V3", "cap 6.3V X5R")), ("C", line("10uF", "ceramic 6.3V X5R", Voltage="6V3")), ("C", line("10uF_6V3", "ceramic 6V3")),
                    ("C", line("1nF", "1kV", Voltage="1000")), ("C", line("10uF", "16 volts", Voltage="16")), ("C", line("10uF", Voltage="16V", Test_voltage="40V")),
                    ("C", line("10uF", Voltage="16V", Working_voltage="5V")), ("C", line("10uF", "25V", Applied="12V")), ("C", line("10uF", Voltage="25V", **{"Voltage_(applied)": "12V"})),
                    ("R", line("10k", Power="0.1W", Dissipation="12mW")), ("R", line("10k", "1/16W", Power="0.063W")),
                    ("R", line("10k", Voltage="3.3V", Max_Voltage="75V")), ("C", line("10uF", "16V", Voltage="5V")), ("R", line("10k", "1/16W", Power="0.06W")),
                    ("C", line("10uF", "16V/25V ceramic", Voltage="25V")), ("C", line("10uF", "16V or 25V")), ("C", line("10uF", "X5R/X7R", Dielectric="X7R")), ("R", line("10k", "1/16W (63mW)")),
                    ("C", line("10uF 25V", "Ceramic 25V X5R for 12V input")), ("C", line("10uF", "16V", Notes="derated: 25V part on 12V"))):
        assert not MD.two_ratings(x, kind), (x, MD.two_ratings(x, kind))
    for kind, x in (("C", line("10uF 6V3", Voltage="16V")), ("C", line("10uF/6V3", "ceramic capacitor 10V")), ("C", line("1kV 1nF", "2kV ceramic")), ("C", line("10uF", "16V", Voltage_Rating="25 VDC")),
                    ("C", line("10uF", "condensateur 16 V", Tension="25V")), ("C", line("10uF", "16V X7R", Notes="must be 25V")), ("R", line("10k", "1/10W", Max_Power="1/4W")),
                    ("R", line("10k", "1/16W", Power="1/10W")), ("C", line("10uF", Voltage="16V", Notes="use 50V part")),
                    # both in one cell, each with a word of its own
                    ("C", line("10uF", "16V ceramic 25V")), ("C", line("10uF", "X7R ceramic X5R")), ("R", line("10k", "1/4W resistor 1/10W"))):
        assert MD.two_ratings(x, kind), x


def test_a_part_without_a_number_whose_rating_changes_is_another_part():
    """The Voltage of a released 4u7 went from 16V to 25V and only its description moved, without a word (stress test 2026-12-23)."""
    def said(a, b, mpn=""):
        out = []
        CD._fields({"identity": {"mpn": mpn}, "fields": {"Description": a}}, {"identity": {"mpn": mpn}, "fields": {"Description": b}}, out)
        return [(c["class"], c["text"]) for c in out]
    for a, b in (("CAP 4.7uF 16V X7R 0603", "CAP 4.7uF 25V X7R 0603"), ("CAP 4.7uF X7R 0603", "CAP 4.7uF X5R 0603"), ("Ceramic capacitor 10%", "Ceramic capacitor 20%"),
                 ("RES 10k 0.1W 0603", "RES 10k 0.25W 0603"), ("bulk 16V", "bulk 25V")):
        (cls, text), = said(a, b)
        assert cls == "identity" and "another rating" in text, (a, b, cls, text)
        assert said(a, b, "GRM188R61E475KE11D")[0][0] == "cosmetic"                      # its number says which part it is
    for a, b in (("CAP 4.7uF 0603", "CAP 4.7uF 16V X7R 0603"), ("CAP 4.7uF 16V 0603", "CAP 4.7uF 0603"), ("Ceramic, 3.3V rail 10V", "Ceramic, 5V rail 10V"),
                 ("CAP 4.7uF 16V COG 0603", "capacitor 4.7uF 16 VDC NP0"), ("5V rail bypass 16V", "10V rail bypass 16V")):
        assert [c for c, _ in said(a, b)] == ["cosmetic"], (a, b, said(a, b))


@lite
def test_a_voltage_changed_after_the_release_waits_and_put_back_it_is_gone(tmp_path, monkeypatch):
    def once(volts):
        with open(tmp_path / "bom.csv", "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([["Designator", "Value", "Footprint", "Voltage"], ["C1", "4u7", C0603, volts]])
        L.run(tmp_path / "bom.csv", out=tmp_path / "lib", sources=["standard"], offline=True, cache=tmp_path / "cache", log=lambda *a, **k: None)
        item, = json.loads((tmp_path / "lib" / "plan.json").read_text(encoding="utf-8"))
        return item["status"], item["description"], (item.get("change") or {}).get("state"), (item.get("change") or {}).get("summary") or ""
    released = ("ready", "CAP 4.7uF 16V 0603", None, "")
    assert once("16V") == released
    for _ in range(2):                                     # the released one stays in the library until a person says yes
        status, said, state, why = once("25V")
        assert (status, said, state) == ("ready", "CAP 4.7uF 16V 0603", "held") and "25V" in why and "another rating" in why, (status, said, state, why)
    assert once("16V") == once("16 V") == released         # the line is as it was: nothing waits
    assert once("25V")[2] == "held"
    assert once("")[:3] == ("ready", "CAP 4.7uF 0603", None)      # less said is no other part ..
    for _ in range(2):                                     # .. but what it was released with first is not forgotten (second reader, 2026-12-24)
        status, said, state, why = once("25V")
        assert (status, said, state) == ("ready", "CAP 4.7uF 0603", "held") and "16V" in why and "25V" in why, (status, said, state, why)
    assert once("16V") == once("16 V") == released


@lite
def test_a_note_with_two_voltages_is_not_two_lines_of_one_part(tmp_path, monkeypatch):
    """'BOM lines C1 and C1 .. are described differently (Notes 50V vs 12V)': one line, compared with itself. Two of 589 real lists had one."""
    head = ["Designator", "Value", "Footprint", "Voltage", "Notes"]
    item, = _run(tmp_path, head, ["C1", "100n", C0603, "50V", "rated 50V, runs at 12V"])
    assert item["status"] == "ready", _why(item)
    (tmp_path / "two").mkdir()
    items = _run(tmp_path / "two", head, ["C1", "100n", C0603, "", "on the 50V side"], ["C2", "100n", C0603, "", "on the 12V side"])
    assert all(i["status"] == "held" and "C1 and C2" in _why(i) for i in items), [_why(i) for i in items]


def test_a_parts_number_says_its_ratings_not_the_column():
    line = {"designator": "C1", "value": "4u7", "description": "", "other_cells": "Voltage: 16V"}
    assert MD.ratings_beside(line, "C")["voltage"] == "16V"
    for number, want in (("", "Cap 16V"), ("GRM188R61E475KE11D", "Cap")):
        item = {"folder": "Capacitors", "description": "Cap", "parameters": [{"name": "Manufacturer Part Number", "value": number}]}
        assert L._with_ratings(item, line) == want
    for title, cell in (("Supply voltage", "3.3V"), ("Net", "12V"), ("Alternative", "50V X7R"), ("Notes", "24V input, keep short"), ("Voltage", "TBD"), ("Tolerance", "")):
        assert not any(MD.ratings_beside(dict(line, other_cells=f"{title}: {cell}"), "C").values()), (title, cell)


# ------------------------------------------------------------------ plugs and headers without a part number
def test_what_stands_on_the_board_for_a_cable_has_pins_and_a_flat_cable_goes_into_its_connector():
    """'Conn_01x02_Pin' (KiCad's own symbol) on a JST land was a word its name does not say, as 'Conn_01x22_Female' was on a flat cable's
    connector: 37 lines of the 589 real lists."""
    pins, takes = ("Pin", "Male"), ("Socket", "Female")
    for lib, name, rows, yes, no in (
            ("JST", "JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal", "01x02", pins, takes), ("JST", "JST_GH_SM04B-GHS-TB_1x04-1MP_P1.25mm_Horizontal", "01x04", pins, takes),
            ("Molex", "Molex_PicoBlade_53048-0410_1x04_P1.25mm_Horizontal", "01x04", pins, takes), ("Molex", "Molex_KK-254_AE-6410-06A_1x06_P2.54mm_Vertical", "01x06", pins, takes),
            ("Molex", "Molex_Micro-Fit_3.0_43650-0200_1x02_P3.00mm_Horizontal", "01x02", pins, takes), ("Phoenix_MC", "PhoenixContact_MC_1,5_2-G-3.81_1x02_P3.81mm_Horizontal", "01x02", pins, takes),
            ("FFC-FPC", "Hirose_FH12-22S-0.5SH_1x22-1MP_P0.50mm_Horizontal", "01x22", takes, pins), ("PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "01x02", pins, takes),
            ("PinSocket_2.54mm", "PinSocket_1x02_P2.54mm_Vertical", "01x02", takes, pins)):
        f = CN.pair(f"kicad:Connector_Generic:Conn_{rows}", f"kicad:Connector_{lib}:{name}")
        for sex in yes:
            assert CN.strangers(f"Conn_{rows}_{sex}", f) == [] and CN.pair(f"kicad:Connector:Conn_{rows}_{sex}", f"kicad:Connector_{lib}:{name}"), (name, sex)
        for sex in no:
            assert CN.strangers(f"Conn_{rows}_{sex}", f) == [sex] and not CN.pair(f"kicad:Connector:Conn_{rows}_{sex}", f"kicad:Connector_{lib}:{name}"), (name, sex)
    jst = CN.pair("kicad:Connector_Generic:Conn_01x02", "kicad:Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal")
    assert CN.strangers("pin header 1x02", jst) and CN.strangers("Pin header", jst) and CN.strangers("pin socket", jst)       # that is another part
    for name in ("Molex_SlimStack_54722-0164_2x08_P0.50mm_Vertical", "Molex_Picoflex_90325-0004_2x02_P1.27mm_Vertical"):           # not known which side it is
        f = CN.pair("kicad:Connector_Generic:Conn_02x%02d_Odd_Even" % int(name.split("_2x")[1][:2]), f"kicad:Connector_Molex:{name}")
        assert CN.strangers("Pin", f) and CN.strangers("Socket", f), name
