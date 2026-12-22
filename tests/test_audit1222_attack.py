"""Audit 2026-12-22, fourth look: a wrong value that no rule asked about. Each wrong line has its right twin.
Plain functions, no pytest needed: python3 -m tests.run_all test_audit1222_attack"""
from ecadlib import bom_triage as T, mpn_decode as MD
from tests.fixtures_lite import lite

R6, R8 = "Resistor_SMD:R_0603_1608Metric", "Resistor_SMD:R_0805_2012Metric"


def _hold(**line):
    ln = {"designator": "R1", "value": "", "mpn": "", "footprint": "", "description": "", **line}
    MD.fill_lines([ln])
    return ln.get("bom_hold") or ""


def test_a_bare_470_is_ohms_and_not_the_code_of_47_ohms():
    for value, wrong, right in (("470", "ERJ-3GEYJ470V", "ERJ-3GEYJ471V"), ("100", "0603WAJ0100T5E", "0603WAJ0101T5E"), ("220", "WR08X220JTL", "WR08X221JTL"),
                                ("100", "FRC0603J100TS", "FRC0603J101TS"), ("1000", "0603WAF1000T5E", "0603WAF1001T5E"), ("1000", "FRC0603F1000TS", "FRC0603F1001TS")):
        assert "one of the two is wrong" in _hold(value=value, mpn=wrong), (value, wrong)
        assert not _hold(value=value, mpn=right), (value, right)
    for value, mpn in (("103", "FRC0603J103TS"), ("472", "WR06X472JTL"), ("1002", "ERJ-3EKF1002V"), ("22", "ERJ-3GEYJ220V"), ("0", "ERJ-3GEY0R00V")):
        assert not _hold(value=value, mpn=mpn), (value, mpn)             # a code that is no usual number of ohms stays one


def test_the_series_read_since_this_round_have_their_watts():
    for mpn in ("WR06X103JTL", "FRC0603F1002TS", "0603SAF1002T5E", "0603WAF1002T5E", "RC0603FR-0710KL"):
        assert "asks for 0.25 W" in _hold(value="10k 1/4W", mpn=mpn, footprint=R6), mpn
        assert not _hold(value="10k 0.1W", mpn=mpn, footprint=R6), mpn
    for mpn in ("ERJ-PA3F1002V", "RNCP0603FTD10K0"):                    # series of more power
        assert not _hold(value="10k 1/4W", mpn=mpn, footprint=R6), mpn


def test_precision_film_chips_have_the_watts_of_their_makers_table():
    for mpn, land, less, enough in (("ERA-3AEB103V", R6, "1/4W", "0.1W"), ("ERA-6AEB103V", R8, "1/4W", "1/8W"), ("CPF0603B10KE1", R6, "0.1W", "1/16W"),
                                    ("CPF0805B10KE1", R8, "1/8W", "0.1W"), ("RNCF0603FTC10K0", R6, "1/4W", "1/10W")):
        assert "the part is worse than the line asks for" in _hold(value=f"10k {less}", mpn=mpn, footprint=land), (mpn, less)
        assert not _hold(value=f"10k {enough}", mpn=mpn, footprint=land), (mpn, enough)
    for mpn in ("TNPW060310K0BEEA", "RK73H1JTTD1002F"):                 # one has a mode of more power, the other's table was not read
        assert not _hold(value="10k 1/4W", mpn=mpn, footprint=R6), mpn


def test_a_capacitor_of_more_than_its_chip_size_is_sold_with():
    for value, land in (("100u", "C_0402_1005Metric"), ("100uF", "C0402"), ("10u", "C_01005_0402Metric_Pad0.57x0.30mm_HandSolder"), ("47uF", "C_0201_0603Metric"),
                        ("220uF", "C_0603_1608Metric"), ("470uF", "C_0805_2012Metric"), ("1000uF", "C_1206_3216Metric"), ("2200uF", "C_1210_3225Metric")):
        assert "capacitor has: one of the two is wrong" in _hold(designator="C1", value=value, footprint=land), (value, land)
    assert "no 0201 capacitor has" in _hold(designator="Cout4,C47", value="22uF", footprint="C_0201_0603Metric")          # (0626ed3d7b)
    for value, land in (("100n", "C_0402_1005Metric"), ("47uF", "C_0402_1005Metric"), ("10uF", "C_0201_0603Metric"), ("100uF", "C_0603_1608Metric"), ("220uF", "C_0805_2012Metric"),
                        ("1", "C_01005_0402Metric"), ("220", "C_0402_1005Metric"), ("470uF", "CP_Radial_D8.0mm_P3.50mm"), ("4700uF", "CP_Elec_16x17.5"), ("1mF", "")):
        assert not _hold(designator="C1", value=value, footprint=land), (value, land)


@lite
def test_the_value_column_is_found_by_its_cells(tmp_path):
    def lines(head, *rows):
        (tmp_path / "bom.csv").write_text("\n".join((head, *rows)) + "\n", encoding="utf-8")
        return T.read_bom(tmp_path / "bom.csv")[0]
    head = "ID,{},Designator,Footprint,Quantity,Manufacturer Part,Manufacturer,Supplier,Supplier Part"
    rows = "1,22pF,C1,C0402,1,GRM1555C1H221JA01D,muRata,LCSC,C1561", "2,10kΩ,R1,R0603,1,0603WAF1002T5E,UNI-ROYAL,LCSC,C25804", "3,LM358DR,U1,SOIC-8,1,LM358DR,TI,LCSC,C7950"
    for name in ("Name", "Item", "Type", "Component", "Resistance"):
        got = lines(head.format(name), *rows)
        assert [ln["value"] for ln in got] == ["22pF", "10kΩ", "LM358DR"], (name, got)
        MD.fill_lines(got)                                                # EasyEDA's own export: 22pF on a 220 pF part was released
        assert "22pF" in got[0]["bom_hold"] and not got[1].get("bom_hold")
    for cells in (("RC0603FR-0710KL", "CL05B104KO5NNNC"), ("1%", "10%"), ("Resistor", "Capacitor")):       # part numbers, a tolerance, a word
        got = lines("Designator,Name,Footprint,MPN", f"R1,{cells[0]},R0603,RC0603FR-0710KL", f"C1,{cells[1]},C0402,CL05B104KO5NNNC")
        assert not any(ln.get("value") for ln in got), (cells, got)
    got = lines("Designator,Value,Name,Footprint", "R1,10k,1k,R0603", "R2,10k,1k,R0603")
    assert [ln["value"] for ln in got] == ["10k", "10k"]                  # a Value column of its own is the Value


def test_the_pad_of_a_hand_solder_land_is_no_body():
    from ecadlib.stdparts import chip_size
    for size, land in (("01005", "C_01005_0402Metric_Pad0.57x0.30mm_HandSolder"), ("01005", "Resistor_SMD:R_01005_0402Metric_Pad0.57x0.30mm_HandSolder"),
                       ("0201", "C_0201_0603Metric_Pad0.64x0.40mm_HandSolder"), ("0603", "C_0603_1608Metric_Pad1.05x0.95mm_HandSolder"), ("0603", "C 1.6x0.8mm 0603")):
        assert chip_size(land) == size, land


def test_a_maker_before_the_number_makes_no_second_false_sentence():
    from ecadlib.librarian import value_unchecked
    ln = {"designator": "C1", "value": "10nF", "mpn": "Samsung CL10B104KB8NNNC", "footprint": "C0603", "description": ""}
    MD.fill_lines([ln])
    item = {"folder": "Passives/Capacitors", "parameters": [{"name": "Manufacturer Part Number", "value": ln["mpn"]}, {"name": "Value", "value": "10nF"}]}
    assert "which is 100nF" in ln["bom_hold"] and "8nF" not in str(value_unchecked(item, {}, ln))


def test_a_fuses_amperes_and_a_crystals_hertz_are_compared_with_the_listing():
    from ecadlib.librarian import words_clash
    says = lambda value, text: words_clash({}, {}, {"value": value, "mpn": "X"}, {"src_description": text}) or ""
    for value, text in (("500mA", "PTC RESET FUSE 30V 200MA 1206"), ("12MHz", "CRYSTAL 16.0000MHZ 18PF SMD"), ("32.768MHz", "CRYSTAL 32.7680KHZ 12.5PF SMD"), ("3A", "DIODE SCHOTTKY 40V 1A SMA")):
        assert "names another" in says(value, text), (value, text)
    for value, text in (("500mA", "PTC RESET FUSE 13.2V 500MA 1206"), ("0.5A", "PTC RESET FUSE 13.2V 500MA 1206"), ("16 MHz", "CRYSTAL 16.0000MHZ 18PF SMD"), ("32.768kHz", "CRYSTAL 32.7680KHZ 12.5PF SMD"),
                        ("2A", "FUSE BOARD MOUNT 2A 63VDC 1206"), ("SS14", "DIODE SCHOTTKY 40V 1A SMA"), ("600R@100MHz", "FERRITE BEAD 600 OHM 0603 1LN"), ("8MHz", "CRYSTAL SMD")):
        assert not says(value, text), (value, text)
