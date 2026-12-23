"""What an independent stress test still got out of the parts list checks (2026-12-23): 16 of its 236 wrong lines, all of which name a
part number and say something else beside it. The number says what the part is; a line that contradicts it waits for a person.
Plain functions, no pytest needed: python3 -m tests.run_all test_stress_gaps_1223"""
from ecadlib import bom_inputs as BI, librarian as L, mpn_decode as MD, order_codes as OC, stdparts as SP
from tests.fixtures_lite import lite
from tests.test_audit1221_bom_values import _run, _why
from tests.test_order_codes_1223 import CAN, DIODES, FET, GATE, LDO, _ready

HEAD = ["Designator", "Value", "Footprint", "Manufacturer Part Number", "Manufacturer", "Description"]
R4R7, C22U, COIL, TANT = "RC0805FR-074R7L", "GRM31CR61E226KE15L", "LQM21FN100M70L", "T491A106K016AT"


def _built(tmp_path, *rows, head=HEAD):
    """(status, why held, the symbol) of the one part that lines of one part number make."""
    item, = _run(tmp_path, head, *rows)
    return item["status"], _why(item), str((item.get("source") or {}).get("symbol") or "").split(":")[-1]


def _hold(**line):
    """What the reader holds one BOM line for ('' = nothing)."""
    MD.fill_lines([line])
    return line.get("bom_hold") or ""


# ------------------------------------------------------------------ the size a later line names
@lite
def test_a_later_line_with_another_chip_size_holds_the_part(tmp_path):
    """The first line of a part names no footprint: nothing compared the second one's with the land built."""
    for first, value, mpn, maker, own, others in (("R8", "4.7R", R4R7, "Yageo", "R_0805_2012Metric", ("R_0603_1608Metric", "1206", "Resistor_SMD:R_1206_3216Metric")),
                                                  ("C1", "22uF", C22U, "Murata", "C_1206_3216Metric", ("C_0805_2012Metric",)),
                                                  ("L1", "10uH", COIL, "Murata", "L_0805_2012Metric", ("L_1206_3216Metric",))):
        blank = [first, value, "", mpn, maker, ""]
        line = lambda ref, land: [first[0] + ref, value, land, mpn, maker, ""]
        status, why, _ = _built(tmp_path, blank, line("9", own))
        assert status == "ready", (mpn, why)
        for land in others:
            for rows in ([blank, line("9", land)], [blank, line("9", own), line("10", land)]):
                status, why, _ = _built(tmp_path, *rows)
                assert status == "held" and land in why and why.count("footprint:") == 1, (mpn, land, status, why)


# ------------------------------------------------------------------ what the number's own series is
CERAMIC = (("GRM188R61E475KE11D", "Murata", "4.7uF", "C_0603_1608Metric"), ("C0805C474K5RACTU", "KEMET", "470nF", "C_0805_2012Metric"), (C22U, "Murata", "22uF", "C_1206_3216Metric"))


@lite
def test_a_ceramic_number_with_another_capacitors_words_is_held_and_drawn_plain(tmp_path):
    """'4.7uF tant' on a Murata GRM number came out ready with a polarized capacitor's symbol."""
    for (mpn, maker, value, land), cells in ((CERAMIC[0], {"Value": "4.7uF tant", "Description": "CAP CER 4.7UF 25V X5R 0603"}), (CERAMIC[0], {"Description": "Electrolytic 4.7uF"}),
                                             (CERAMIC[1], {"Description": "CAP FILM 0.47UF 50V"}), (CERAMIC[2], {"Description": "CAP TANT 22UF 25V 1206"}),
                                             (CERAMIC[2], {"Footprint": "Capacitor_Tantalum_SMD:CP_EIA-3216-18_Kemet-A", "Description": "CAP CER 22UF 25V X5R 1206"}),
                                             (CERAMIC[2], {"Type": "Tantalum"}), (CERAMIC[2], {"Description": "Kondensator, Elko 22uF"})):
        line = dict(zip(HEAD, ["C12", value, land, mpn, maker, ""]), **cells)
        status, why, symbol = _built(tmp_path, list(line.values()), head=list(line))
        assert status == "held" and f"{mpn} is a ceramic capacitor by its series" in why, (cells, status, why)
        assert symbol == ("" if "Footprint" in cells else "C"), (cells, symbol)                     # (a tantalum's land: nothing is built)


def test_the_part_searchs_word_for_this_very_number_still_counts():
    """The number is read by its letters; a listing that calls that very number a tantalum knows it better."""
    line = dict(texts=["C_1206_3216Metric"], kind="C", mpn=C22U, maker="Murata")
    assert SP.resolve(**line, value="22uF tant")["symbol"] == "C" and SP.resolve(**line, value="22uF", search="CAP TANT 22UF 25V 1206")["symbol"] != "C"
    item = {"folder": "Components/Capacitors", "footprint": {"ref": "C_1206_3216Metric"}, "parameters": [{"name": "Manufacturer Part Number", "value": C22U}]}
    assert L.passive_kind(item, {"value": "22uF tant"}) == "C" and L.passive_kind(item, {"value": "22uF"}, "CAP TANT 22UF 25V 1206") == "CP"


def test_a_tantalums_number_with_a_ceramics_words_is_held():
    for text in ("CAP CER 10UF 16V X5R 1206", "MLCC 10uF 16V", "10uF 16V ceramic"):
        said = _hold(designator="C1", value="10uF", mpn=TANT, manufacturer="KEMET", description=text)
        assert f"{TANT} is a polarized capacitor" in said and text in said, (text, said)
    assert "TAJ" in _hold(designator="C1", value="10uF", mpn="TAJA106K016RNJ", manufacturer="AVX", description="CAP CER 10UF 16V")
    assert not _hold(designator="U1", value="TPS7A2033", mpn="TPS7A2033PDBVR", manufacturer="Texas Instruments", description="LDO 3.3V, stable with ceramic capacitors")


@lite
def test_a_right_line_with_such_a_word_stays_ready(tmp_path):
    for (mpn, maker, value, land), text in ((CERAMIC[0], "CAP CER 4.7UF 25V X5R 0603"), (CERAMIC[0], "MLCC 4.7uF 25V, replaces the tantalum"),
                                            (CERAMIC[2], "CAP CER 22UF 25V X5R 1206 polymer termination"), (CERAMIC[2], "22uF 25V 1206"), (CERAMIC[2], "non-polarized 22uF")):
        status, why, symbol = _built(tmp_path, ["C1", value, land, mpn, maker, text])
        assert status == "ready" and symbol == "C", (text, status, symbol, why)
    status, why, symbol = _built(tmp_path, ["C1", "10uF", "CP_EIA-3216-18_Kemet-A", TANT, "KEMET", "CAP TANT 10UF 16V 10% 1206"])
    assert status == "ready" and symbol == "C_Polarized", (status, symbol, why)


@lite
def test_a_coils_number_is_a_coil_whatever_the_words(tmp_path):
    """'FERRITE BEAD 10 OHM' on a 10 uH coil is a slip; '4.7uH Ferrite Bead Inductor' says the coil itself, drawn as a bead until now."""
    land = "L_0805_2012Metric"
    status, why, symbol = _built(tmp_path, ["L2", "10uH", land, COIL, "Murata", "FERRITE BEAD 10 OHM"])
    assert status == "held" and f"{COIL} is an inductor by its series" in why and symbol == "L", (status, symbol, why)
    status, why, symbol = _built(tmp_path, ["L2", "10uH", land, COIL, "Murata", "10uH Ferrite Bead Inductor"])
    assert status == "ready" and symbol == "L", (status, symbol, why)
    assert SP.is_ferrite("L1", "4.7uH Ferrite Bead Inductor", "LQM18FN4R7M00D") is False
    for mpn, text in (("CIS10P121AC", "FERRITE BEAD 120 OHM 0603 1LN"), ("782853680", "Ferrite bead 68 ohm"), ("BLM18PG121SN1D", ""), ("", "Ferrite Bead 600R")):
        assert SP.is_ferrite("L1", text, mpn) is True, (mpn, text)


# ------------------------------------------------------------------ a rectifier's volts and amperes
def test_a_rectifier_of_fewer_volts_or_amperes_than_asked_is_held():
    """Three lines of 589 real lists: 60 V asked of a B240A, 40 V of an MBR230LSF, 1000 V of a 1N4002."""
    for mpn, text, is_ in (("B240A-13-F", "Diode Schottky 60V 2A Surface Mount SMA", "40V 2A"), ("MBR230LSFT1G", "40V 1A Schottky Barrier Rectifier Diode, DO-41", "30V"),
                           ("1N4002W", "1000V 1A General Purpose Rectifier Diode, DO-41", "100V 1A"), ("B340A-13-F", "DIODE SCHOTTKY 60V 3A SMA", "40V 3A"),
                           ("B340A-13-F", "DIODE SCHOTTKY 40V 5A", "40V 3A"), ("SS14", "60V Schottky", "40V 1A"), ("SS310", "150V 3A", "100V 3A"), ("1N5819", "Schottky 60V", "40V 1A"),
                           ("S1D", "400V 1A", "200V 1A"), ("ES1J-13-F", "800V", "600V 1A"), ("US1M", "1200V 1A", "1000V 1A"), ("M4", "1000V", "400V 1A"), ("MBR0540T1G", "60V 0.5A", "40V"),
                           ("MBR10100CT", "150V", "100V"), ("MBR1660", "100V", "60V"), ("SB560", "100V 5A", "60V 5A")):
        said = _hold(designator="D1", mpn=mpn, value="", description=text)
        assert f"{mpn} is a {is_} diode by its series code" in said, (mpn, text, said)
    assert "40V" in _hold(designator="D1", mpn="SS34", value="60V", description="")


def test_a_rectifier_good_enough_for_its_line_is_not_held():
    for mpn, text in (("SS34", "DIODE SCHOTTKY 40V 3A DO214AB"), ("SS34", "24V rail, 2A"), ("SS34", "3A 40V 550mV@3A 80A surge"), ("B340A-13-F", "SCHOTTKY 40V 3A SMA"),
                      ("1N4007", "Rectifier 1kV 1A"), ("MBR2045CT", "DIODE ARRAY SCHOTTKY 45V 20A"), ("MBRS2040LT3G", "40V 2A"), ("S2M", "1000V 1.5A"), ("MBR0520LT1G", "20V 500mA"),
                      ("1N4148W-7-F", "100V 300mA"), ("BAT54S", "30V 200mA"), ("SMBJ5.0A", "TVS 9.2V"), ("B0540W-7-F", "40V 0.5A"),
                      ("B250C1500", "bridge 250V 1.5A"), ("SS10P4", "40V 10A"), ("M1F70", "700V 1A"), ("SS14", "40V 1A, 30A surge")):
        assert not _hold(designator="D1", mpn=mpn, value="", description=text), (mpn, text)
    assert not _hold(designator="J1", mpn="S2B-PH-SM4-TB", value="", description="battery, 700V 9A")


# ------------------------------------------------------------------ another kind of chip, two in the place of one
def test_the_words_of_another_kind_of_chip_are_heard():
    K = OC.other_kind
    for text, facts, said in (("RS485 transceiver", CAN, "RS-485"), ("op amp dual", CAN, "op amp"), ("shift register 8 bit", "74xx ; Hex inverter schmitt trigger ; HCMOS not inverter ; SN74HC14DR", "shift register"),
                              ("IC EEPROM 256KBIT I2C 8SOIC", LDO, "EEPROM"), ("Hex inverter", LDO, "inverter"), ("dual N-channel MOSFET", FET, "dual"), ("TVS diode", GATE, "diode"), ("NPN transistor SOT-23", GATE, "transistor"),
                              ("single schottky diode", "Diode ; Dual schottky barrier diode, in series, SOT-23 ; schottky diode ; BAT54S,215", "single"), ("Microcontroller", GATE, "microcontroller")):
        assert K(text, facts) == said, (text, K(text, facts))
    for text, facts in (("CAN transceiver for the RS485 board", CAN), ("Transceiver CAN 5V", CAN), ("LDO regulator, 3.3V", LDO), ("", CAN), ("U7", LDO), ("N-CH 60V 0.3A SOT-23", FET),
                        ("DIODE ARRAY GP 100V 215MA", DIODES), ("AND gate or level shifter", GATE), ("Low-dropout regulator with flash filter", LDO), ("dual footprint", FET)):
        assert not K(text, facts), (text, K(text, facts))


@lite
def test_a_line_that_describes_another_chip_is_held(tmp_path):
    chip = dict(name="MCP2551-I-SN", lib="Interface_CAN_LIN", desc="High-Speed CAN Transceiver, 1Mbps, 5V supply, SOIC-8")
    for i, (text, status, said) in enumerate((("CAN transceiver", "ready", ""), ("RS485 transceiver", "held", "RS-485"), ("op amp dual", "held", "op amp"))):
        (tmp_path / str(i)).mkdir()
        got, why, _ = _ready(tmp_path / str(i), f"U7,1,MCP2551,SOIC-8,Microchip,MCP2551-I/SN,{text},", **chip)
        assert got == status and said in why, (text, got, why)


# ------------------------------------------------------------------ letters glued on under Value
def test_a_value_that_is_the_number_with_letters_glued_on_is_another_part():
    for value, mpn, held in (("BSS138W", "BSS138", True), ("2N7002K", "2N7002", True), ("BAT54SW", "BAT54S", True), ("BC847B", "BC847", False), ("BSS138", "BSS138LT1G", False),
                             ("BSS138LT1G", "BSS138", False), ("BSS138", "BSS138", False), ("BSS138", "BSS138W-7-F", False), ("BSS138 NPN", "BSS138", False)):
        said = _hold(designator="Q3", mpn=mpn, value=value, description="")
        assert bool(said) is held and (not held or "two different parts" in said), (value, mpn, said)


# ------------------------------------------------------------------ the description a person wrote on a schematic
@lite
def test_a_netlists_own_description_is_read(tmp_path):
    """KiCad's .net file: the field a person filled in counts, not the symbol library's text (the XML form was read so already)."""
    net = ('(export (version "E") (components (comp (ref "C1") (value "10uF") (footprint "Capacitor_SMD:C_1206_3216Metric") '
           '(fields (field (name "Description") "Tantalum 10uF 16V") (field (name "Footprint") "") (field (name "MPN") "T491A106K016AT")) '
           '(libsource (lib "Device") (part "C") (description "Unpolarized capacitor")))))')
    (tmp_path / "b.net").write_text(net, encoding="utf-8")
    rows, _ = BI.read_kicad_netlist(tmp_path / "b.net")
    row = rows.iloc[0].to_dict() if hasattr(rows, "iloc") else rows[0]
    assert "Tantalum 10uF 16V" in str(row) and "Unpolarized" not in str(row) and "C_1206_3216Metric" in str(row), row
