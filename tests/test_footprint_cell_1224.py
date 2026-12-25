"""A Footprint cell that says something else than the part that was built (2026-12-24). The size of a plain resistor, capacitor or coil is taken from its part
number, its Value or its Description when the Footprint cell names none, and until now nothing asked what that cell does say: 'RF-C0402' beside the number of
an 0201, 'MELF' or 'SM0603' beside '10k 0805' went out as if it were empty. (The standard table asked, KiCad's library did not.)
With a part number only what CONTRADICTS the chip holds it; without one every word of the cell must be understood of that chip, for nothing else vouches for it.
Plain functions, no pytest needed: python3 -m tests.run_all test_footprint_cell_1224"""
from unittest import mock

from ecadlib import librarian as L, release_check as RC, stdparts as SP
from tests import test_librarian as TL
from tests.fixtures_lite import lite
from tests.test_size_names_1224 import _plan, _why

FOLDER = {"R": "Passives/Resistors", "C": "Passives/Capacitors", "L": "Passives/Inductors"}
LIB = {"R": "Resistor_SMD", "C": "Capacitor_SMD", "L": "Inductor_SMD"}
METRIC = {"0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012", "1206": "3216"}


def _asked(land, cell, kind, number="", maker="", value="", description="", **fp):
    """What package_clash says of a line whose part was built on that land ('0603', or a KiCad land's own name)."""
    if land in METRIC:
        land = f"{LIB[kind]}:{kind}_{land}_{METRIC[land]}Metric"
    item = {"folder": FOLDER[kind], "description": description, "parameters": [{"name": "Manufacturer Part Number", "value": number}]}
    line = {"footprint": cell, "value": value, "description": description, "mpn": number, "manufacturer": maker}
    return L.package_clash({"footprint": {"source": f"kicad:{land}", "pads": 2, **fp}}, item, line, {}, kind) or ""


SIZES = {"0402": ("RF-C0402", "RF-R0402", "rlc_402_smd_small", "0402WGF1210TCE", "ERJ2RKF1210X", "FP-RC0402FR-071210L", "GRM155R71C104KA88D", "C1005X5R1C105K050BC", "MY0402", "0402S", "R0402L",
                  "1.0x0.5", "0402X4", "4X0402", "IPC-0402-HD"),
         "0603": ("SM0603", "RES0603W", "RESC1609X55X30ML15T15", "RES_1608-0603", "BLM18SP221SN1D_BEADC1608X95N", "J1-0603", "R-0603-2", "0603WAJ0221T5E", "C1608", "R1608", "1608", "C1608Kx", "R603",
                  "RN0603", "C0603S", "FP-C0603C105K3PACTU-MFG", "CAP_SM0603_YAGEOCC2_N", "1.6x0.8", "alecot:ERJ3EKF1210V"),
         "0805": ("RESC2013X60X40LL20T25_A", "2012", "FP-C0805C-DN-MFG", "2.0x1.25mm", "M0805", "RC0805FR-0710K(L)"), "1206": ("C1206YageoX7R", "3216-18", "SMD3216", "RES1206W"),
         "2010": ("12Z-2010",), "2512": ("SMD-6332",)}
NO_SIZE = ("", "~", "SMD", "RES", "Observed_R6", "RevA_Dense100_50_R768", "MELF", "0207/10", "AXIAL-0.3", "SOD-323", "HC49", "FP-GRM31C-0_2-e0_3_0_8-IPC_C", "LQM2HPN2R2MJ0L", "XYZ12F1210", "PAD_12100",
           "X0603123", "6032-28", "CASE-A", "0.06x0.03", "CL05B104KO5NNNC1", "TO-220", "SMA")


def test_the_sizes_a_footprint_name_holds():
    """Every way a size code is glued into a name; the digits of a part number's value ('1210' is 121 ohms there) are no size."""
    for size, cells in SIZES.items():
        for cell in cells:
            assert SP.cell_sizes(cell, "R") == {size} or SP.cell_sizes(cell, "C") == {size}, (cell, size, SP.cell_sizes(cell, "R"), SP.cell_sizes(cell, "C"))
    for cell in NO_SIZE:
        for kind in ("R", "C", "L"):
            assert not SP.cell_sizes(cell, kind), (cell, kind, SP.cell_sizes(cell, kind))
    assert SP.cell_sizes("RESC0402_N", "R") == SP.cell_sizes("CAPC0402_M", "C") == {"0402", "01005"}      # (IPC-7351 counts tenths of a millimetre, many write inches there)
    assert SP.cell_sizes("0603/0805", "R") == {"0603", "0805"} and SP.cell_sizes("DO-201", "D") == set()


# (kind, number, maker, value, the number's size), what may stand in the Footprint cell beside it, and what speaks against it
NUMBERS = (("R", "RC0603FR-0710KL", "Yageo", "10k", "0603"), ("C", "GRM188R71H104KA93D", "Murata", "100nF", "0603"), ("C", "GRM033R61A104KE15D", "Murata", "100nF", "0201"))
AGREES = {"0603": ("", "~", "SMD", "SMD resistor", "SM0603", "RES0603W", "0603L", "RES_1608-0603", "J1-0603", "R-0603-2", "RESC1609X55X30ML15T15", "RESC0603_N", "C1608", "Observed_R6",
                   "RevA_Dense100_50_R768", "MYLIB:RES", "custom", "ERJ3EKF1210V", "rlc_603_smd_small", "FP-C0603C105K3PACTU-MFG", "YAGEO", "FP-GRM188-0_1-e0_2_0_5-MFG", "C1", "0603/0805"),
          "0201": ("", "SMD", "ccer_201_smd_small", "CAPC0603_M", "GRM033", "C0201_X", "X-0603M", "CAP-0201-3")}
OTHER_SIZE = ("RF-C0402", "RF-R0402", "SM1206", "RES1206W", "1812L", "12Z-2010", "R805", "rlc_402_smd_small", "C2012", "2012", "RESC2013X60X40LL20T25_A", "2.0x1.25mm", "SMD-6332", "0402X4",
              "FP-C0805C476M9PACTU-MFG", "ERJ8ENF1210V", "INDC2012N")
OTHER_BODY = ("MELF", "MiniMELF", "RESMELF3516", "AXIAL-0.3", "CAP_RADIAL_5MM", "DISC-5", "SOD-323", "D_SOD-123", "SMA", "SMB", "TO-220", "SOT-23", "DIP-8", "THT", "TH", "RES_TH_0.25W", "HC49", "CASE-B", "CASE A",
              "6032-28", "7343-31", "through hole", "R_VERTICAL", "0207/10", "0309/12", "0204V")


def test_beside_a_part_number():
    """The number decides what is built: a cell that contradicts it holds the part, one that says little does not."""
    for kind, number, maker, value, size in NUMBERS:
        for cell in AGREES[size]:
            assert not _asked(size, cell, kind, number, maker, value), (number, cell, _asked(size, cell, kind, number, maker, value))
        for cell in OTHER_SIZE:
            why = _asked(size, cell, kind, number, maker, value)
            assert f"the land built is {size}" in why and cell in why and "check which size the part is" in why, (number, cell, why)
        for cell in (*OTHER_BODY, *(("CAP-TANT-A", "C_ELEC", "CPOL-EU") if kind == "C" else ())):
            why = _asked(size, cell, kind, number, maker, value)
            assert "the land built is" in why and "says" in why and "check wh" in why, (number, cell, why)


# cells of real lists beside a Value or a Description that names the size: each is the plain chip of that size
PLAIN = {"0603": ("", "~", "SMD", "RES_1608-0603", "COMMON0603:Common_0603", "Cap_1608-0603", "CAP_1608-0603", "RC0603N", "0603R-1k", "R0603", "0603", "0603 (1608 Metric)", "mylib:R_0603", "RES-0603"),
         "0402": ("CAPC0402_M", "C0402"), "0805": ("RESC2013X38N-0805-NOOVERLAY", "RC0805FR-0710K(L)"), "1206": ("RES1206W", "R1206")}
ODD = ("RN0603", "0603X4", "4X0603", "M0603", "MELF", "MiniMELF", "AXIAL-0.3", "SOD-323", "HC49", "TH", "CASE A", "CASE-B", "A", "NS", "BIG", "0603 frobnic", "SOT-23", "RES ARRAY 0603", "XYZ 0603")


def test_without_a_part_number():
    """Nothing but the line's words says what the part is, so none of them may be left over."""
    for size, cells in PLAIN.items():
        for cell in cells:
            kind = "C" if cell.upper().startswith("C") and not cell.startswith("COMMON") else "R"
            for more in ({"value": f"10k {size}"}, {"description": f"SMD {size}"}):
                assert not _asked(size, cell, kind, **more), (size, cell, more, _asked(size, cell, kind, **more))
    for cell in ODD:
        if not SP.chip_size(cell, strict=True, kind="R"):                                 # (a cell that names the size as a whole is asked by the standard table)
            why = _asked("0603", cell, "R", value="10k 0603")
            assert "the land built is" in why and cell in why, (cell, why)
    for cell in ("RF-C0402", "SM0805", "MELF"):                                            # the number may stand in another cell: only a contradiction holds then
        for more in ({"value": "RC0603FR-0710KL"}, {"description": "Yageo RC0603FR-0710KL"}):
            assert "the land built is" in _asked("0603", cell, "R", **more), (cell, more)
            assert not _asked("0603", "NS", "R", **more) and not _asked("0603", "Observed_R6", "R", **more), more


def test_a_person_s_pick_settles_the_words():
    """Who picked the footprint for this very line has read its cell, another size in it too: that is what the pick answers. A cell changed after it is asked about."""
    pick = lambda cell, was: _asked("0603", cell, "R", value="10k 0603", chosen=True, chosen_for=["", was])
    for cell in ("BIG", "SM0805", "MELF", "RF-C0402"):
        assert not pick(cell, cell) and "the land built is" in pick(cell, "0603") and "the land built is" in pick(cell, None), cell
        assert not _asked("0603", cell, "R", value="10k 0603", chosen=True), cell                        # (picked with an older version, which kept no record of the line)
        assert "the land built is" in _asked("0603", cell, "R", value="10k 0603", chosen_for=["", "0603"]), cell


def test_the_names_kicad_gave_up():
    """KiCad drew some hand-solder lands anew under another name: the old one in the cell is no contradiction."""
    old, new = "C_2220_5650Metric_Pad1.97x5.40mm_HandSolder", "C_2220_5750Metric_Pad1.97x5.40mm_HandSolder"
    assert SP.kicad_name_now(old, "C", SP.kicad_names()) == new
    for cell in (old, f"Capacitor_SMD:{old}", new, f"Capacitor_SMD:{new}"):
        assert not _asked(f"Capacitor_SMD:{new}", cell, "C", value="10uF"), cell


def test_a_count_behind_the_size():
    """'0603X4' is four resistors in one body, like '4X0603' and '0603 x4'; 'C1608X7R' is a dielectric, 'RESC1608X55' a height."""
    for cell in ("0603X4", "R0603X4", "RN0402x4", "R_0402x4", "0402 x4", "4X0603", "0603x2"):
        assert SP.multi_terminal(cell) and SP.not_plain_chip([cell]), cell
        assert SP.footprint_for([cell], "R")[0] is None, cell
    for cell in ("C1608X7R", "CC0603X5R", "RESC1608X55", "RESC1608X55N", "0603X0.8", "1206X5R", "C1608X5R1C105K", "GRM0603X", "0402X", "3216X180X20", "MFNSMF0758X2"):
        assert not SP.multi_terminal(cell), cell


# a land that is no chip, and words that say the part is one
WIRES = {"R": ("Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", "Resistor_THT:R_Axial_DIN0204_L3.6mm_D1.6mm_P7.62mm_Horizontal", "Resistor_SMD:R_MELF_MMB-0207", "Diode_SMD:D_SOD-123"),
         "C": ("Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm", "Capacitor_THT:C_Rect_L7.0mm_W2.0mm_P5.00mm")}


def test_a_chip_size_beside_a_part_with_wires():
    """The same question the other way round: '10k 0805' on an axial resistor's land."""
    for kind, value in (("R", "10k"), ("C", "100nF")):
        for land in WIRES[kind]:
            cell = land.split(":")[1]
            for more in ({"value": f"{value} 0805"}, {"value": value, "description": "SMD 0805 5%"}, {"value": value, "description": "0603"}):
                why = _asked(land, cell, kind, **more)
                assert f"the land built is {cell}" in why and "check which package the part has" in why, (cell, more, why)
            for more in ({"value": value}, {"value": "1206"}, {"value": value, "description": "1/4W 5%"}, {"value": value, "description": "through hole"}, {"value": f"{value} 5%"}):
                assert not _asked(land, cell, kind, **more), (cell, more, _asked(land, cell, kind, **more))
    assert not _asked(WIRES["R"][1], "0204/7", "R", value="10k 0204")                      # (0204 and 0207 are the axial body's own names)


def _run(folder, sources, *rows):
    """[plan item]: every line in a list of its own (two lines of one value and size are one part), KiCad's library holding the lands of all five sizes."""
    lands, out = {f"{LIB[k]}:{k}_{size}_{mm}Metric": SP.build(f"{k}_{size}_{mm}Metric")[0] for k in LIB for size, mm in METRIC.items()}, []
    with mock.patch.object(TL, "FOOTS", {**TL.FOOTS, **lands}):
        http = TL.FakeHTTP(syms={"Device:C": TL.ksym("C", ["1", "2"], "C", desc="Unpolarized capacitor")}) if "kicad" in sources else None
    folder.mkdir(exist_ok=True)
    for n, row in enumerate(rows):
        plan = _plan(folder / f"{sources[0]}{n}", row, http=http, sources=sources, head="Designator,Qty,Value,Footprint,MPN,Manufacturer,Description")
        assert len(plan) == 1, (row, list(plan))
        out.append(next(iter(plan.values())))
    return out


@lite
def test_on_both_ways_to_a_footprint(tmp_path):
    """KiCad's library comes first in ordinary use and the standard table when it has nothing: both ask, and a cell that agrees goes out on both."""
    good = (("C1,1,100nF,ccer_201_smd_small,GRM033R61A104KE15D,Murata,", "0201"), ("R1,1,10k,SMD,RC0603FR-0710KL,Yageo,", "0603"), ("R1,1,10k 0603,RES_1608-0603,,,", "0603"),
            ("R1,1,10k 0805,,,,", "0805"), ("R1,1,10k,0603C,RC0603FR-0710KL,Yageo,", "0603"))
    bad = ("C1,1,100nF,RF-C0402,GRM033R61A104KE15D,Murata,", "R1,1,1k,12Z-2010,RC0603FR-071KL,Yageo,", "R1,1,10k,MELF,RC0603FR-0710KL,Yageo,", "R1,1,10k 0805,MELF,,,", "R1,1,10k 0805,SM0603,,,",
           "R1,1,10k,AXIAL-0.3,,,RES SMD 10K 0603", "R1,1,10k 0603,RN0603,,,", "R1,1,10k,0603X4,,,", "R1,1,10k 0603,0603C,,,")
    for sources in (("standard",), ("kicad", "standard")):
        for (row, size), item in zip(good, _run(tmp_path / "good", sources, *(r for r, _ in good))):
            assert item["status"] == "ready" and SP.chip_size(str(item["source"]["footprint"]).split(":")[-1], strict=True) == size, (sources, row, item["source"], _why(item))
        for row, item in zip(bad, _run(tmp_path / "bad", sources, *bad)):
            assert item["status"] == "held" and _why(item), (sources, row, item["source"])


@lite
def test_two_lines_of_one_number_get_one_question(tmp_path):
    """Two lines of one part number that name two footprints were asked which one it is already; what the second cell says against the chip is that same question.
    A second cell that names no footprint is asked about by itself, for the first question does not see it."""
    head = "Designator,Qty,Value,Footprint,MPN,Manufacturer,Description"
    for n, (first, second, words) in enumerate((("0603", "0805", "on two footprints"), ("R_0603_1608Metric", "R_1206_3216Metric", "on two footprints"),
                                                ("SMD", "RES0805W", "on two footprints"),
                                                ("", "0805", "but the BOM footprint says"), ("", "RES0805W", "but the BOM footprint says"))):
        rows = [f"{ref},1,10k,{cell},RC0603FR-0710KL,Yageo," for ref, cell in (("R1", first), ("R2", second))]
        plan = _plan(tmp_path / str(n), *rows, head=head)
        item = next(iter(plan.values()))
        asked = [r for r in item["hold_reasons"] if "footprint" in r]
        assert len(plan) == 1 and item["status"] == "held" and len(asked) == 1 and words in asked[0], (first, second, item["hold_reasons"])


@lite
def test_the_size_in_a_second_column(tmp_path):
    """A 'Package' or 'Case' column beside 'Footprint' is read as the footprint cell is: '0603R' there is a size and is compared with the land, and
    KiCad's own 'C_0402_1005Metric' is that land's name and no case letter C. (18 lines of one real list waited for the second.)"""
    head = "Designator,Qty,Value,Footprint,Description,{}"
    good = ("R1,1,10k,0402,,R_0402_1005Metric", "C1,1,100nF,C_0402_1005Metric,,C_0402_1005Metric", "C1,1,100nF,0603,,C0603K", "R1,1,10k,0603,,0603R", "R1,1,10k,0603,,RES0603R", "R1,1,10k,,,0603R",
            "R1,1,10k,0603,,603")
    other = ("R1,1,10k,0402,,0603R", "R1,1,10k,0402,,RES0603R", "C1,1,100nF,0402,,C0603K", "C1,1,100nF,C_0402_1005Metric,,C_0603_1608Metric", "R1,1,10k,0402,,603")
    no_chip = ("C1,1,100nF,0402,,C", "C1,1,100nF,0402,,R_0402_1005Metric", "R1,1,10k,0402,,0402 X4", "R1,1,10k,0402,,MELF")
    n = 0
    for sources in (("standard",), ("kicad", "standard")):
        for title in ("Package", "Case"):
            for rows, status, words in ((good, "ready", ""), (other, "held", "check which size the part is"), (no_chip, "held", "")):
                for row in rows:
                    lands = {f"{LIB[k]}:{k}_{size}_{mm}Metric": SP.build(f"{k}_{size}_{mm}Metric")[0] for k in LIB for size, mm in METRIC.items()}
                    with mock.patch.object(TL, "FOOTS", {**TL.FOOTS, **lands}):
                        http = TL.FakeHTTP(syms={"Device:C": TL.ksym("C", ["1", "2"], "C", desc="Unpolarized capacitor")}) if "kicad" in sources else None
                    n += 1
                    item = next(iter(_plan(tmp_path / str(n), row, http=http, sources=sources, head=head.format(title)).values()))
                    assert item["status"] == status and words in _why(item), (sources, title, row, item["source"], item["hold_reasons"])
    item = next(iter(_plan(tmp_path / "lcsc", "C1,1,100nF,C_0402_1005Metric,,C0603", sources=("standard",), head=head.format("Supplier Device Package")).values()))
    assert item["status"] == "held" and "check which size the part is" in _why(item), item["hold_reasons"]      # (a size, no order number of LCSC's: none begins with 0)


# ------------------------------------------------------------------ a library that an older version made
@lite
def test_a_released_part_is_asked_the_same_on_every_run(tmp_path):
    """Released while '805' was not read. A run that builds nothing asks which size the part is; one that builds it again found two sizes and so no footprint,
    proposed 'footprint removed' and left the part ready: 'Redo all' took the question away, and so did the next version's second run (found 2026-12-25)."""
    rows = ("C1,1,100nF,805,CL10B104KB8NNNC,", "R1,1,47k,RESC2013X65N,RC0402FR-0747KL,", "R2,1,10k,0603C,RC0603FR-0710KL,", "R3,1,22k,MELF,RC0603FR-0722KL,")
    with mock.patch.object(SP, "other_size_name", lambda *a, **k: None), mock.patch.object(L, "line_clashes", lambda st, *a, **k: st.setdefault("verify", []) and []):
        first = _plan(tmp_path, *rows)                                           # (as 0.4.2 read these cells: nothing in them)
    assert len(first) == 4 and {i["status"] for i in first.values()} == {"ready"}, {n: _why(i) for n, i in first.items()}
    asked = {n: _why(i) for n, i in _plan(tmp_path, *rows).items()}
    assert set(asked) == set(first) and [w.rpartition("check ")[2] for n, w in sorted(asked.items())] == ["which size the part is", "", "which package the part has", "which size the part is"], asked

    def same(want, **run):
        now = _plan(tmp_path, *rows, **run)
        got = {n: (i["status"], _why(i), (i.get("change") or {}).get("summary")) for n, i in now.items()}
        assert got == {n: ("held" if w else "ready", w, None) for n, w in want.items()}, (run, got)
        assert all(i["source"]["footprint"] == first[n]["source"]["footprint"] for n, i in now.items()), now
    for run in ({"refresh": []}, {}, {"refresh": []}):
        same(asked, **run)
    with mock.patch.object(L, "__version__", "99"):                              # (another version builds a held part again by itself)
        same(asked)
        same(asked)
    assert RC.main([str(tmp_path / "lib" / "plan.json"), *(x for n in first for x in ("--allow", n)), "--reason", "the number is right"]) == 0
    for run in ({}, {"refresh": []}, {}):                                        # a yes lasts
        same(dict.fromkeys(first, ""), **run)
