"""Other ways to write the size of a plain resistor, capacitor or coil (2026-12-24). In 2,141 real parts lists about 1,000 such parts waited for nothing
but the spelling of their footprint cell: a leading zero a spreadsheet took (603), EAGLE's C0603K and 0207/10, IPC's RESC1608N without a height, 0603R,
and the names KiCad gave its hand-solder lands before it drew their pads anew. Each is read only when it is the WHOLE cell: a letter more is another land.
Plain functions, no pytest needed: python3 -m tests.run_all test_size_names_1224"""
import json
from unittest import mock

from ecadlib import librarian as L, stdparts as SP
from tests import test_librarian as TL
from tests.fixtures_lite import lite

HEAD = "Designator,Qty,Value,Footprint,MPN,Description"


def _plan(folder, *rows, head=HEAD, http=None, sources=("standard",), **run):
    """{part name: plan item} of a list built offline (or from a fake KiCad library)."""
    folder.mkdir(exist_ok=True)
    (folder / "bom.csv").write_text("\n".join((head, *rows)) + "\n", encoding="utf-8")
    more = {"http": http} if http else {"offline": True}
    L.run(folder / "bom.csv", out=folder / "lib", sources=list(sources), cache=folder / "cache", log=lambda *a, **k: None, **more, **run)
    return {i["name"]: i for i in json.loads((folder / "lib" / "plan.json").read_text(encoding="utf-8"))}


def _why(item):
    return " | ".join(map(str, item.get("hold_reasons") or []))


# what the whole cell may be, by the kind of the line's part
READ = {"R": {"603": "0603", "402": "0402", "805": "0805", "201": "0201", "R_402": "0402", "RESC1608N": "0603", "RESC1005N": "0402", "RESC3216N": "1206",
              "RESC6432N": "2512", "RESC1608M": "0603", "RESC1608L": "0603", "RESC1608N.lht": "0603", "RESC2013X65N": "0805", "RESC6432X90N": "2512",
              "RESC3115X65N": "1206", "RESC1607X60N": "0603", "RESC0603(1608)_N": "0603", "RESC2512(6432)_N": "2512", "RESC0402(1005)40_L": "0402",
              "R1608_N": "0603", "CR1608-0603": "0603", "CR2012-0805": "0805", "0603R": "0603", "0402R": "0402", "RES0603R": "0603", "RES1206R": "1206"},
        "C": {"603": "0603", "805": "0805", "C_805": "0805", "C0603K": "0603", "C0402K": "0402", "C1206K": "1206", "C1210K": "1210", "CAPC1608N": "0603",
              "CAPC2012N": "0805", "CAPC3225N": "1210", "CAPC2013X140N": "0805", "CAPC5650X165N": "2220", "CAPC0603(1608)100_N": "0603",
              "CAPC0805(2012)130_N": "0805", "C3216_N": "1206", "CC1005-0402": "0402", "CC2012-0805": "0805", "0603C": "0603", "0603CAP": "0603",
              "CAP0402R": "0402"},
        "L": {"402": "0402", "805": "0805", "INDC1608N": "0603", "INDC3216": "1206", "INDC0603(1608)_L": "0603", "IND0402R": "0402", "0805L": "0805",
              "0402INDUCTOR": "0402"}}

# M0805 and M1206 are EAGLE's MELF, 0402 and 0603 behind RESC may be the metric or the inch code, 1005 may be 01005 without its zero, a letter more is
# another land (C0603S, 4X.., RESC1608N-4 with four pads), and two codes that do not agree are no size
NOT_READ = ("M0805", "M1206", "RESC0402N", "RESC0603N", "CAPC0402N", "CAPC0603N", "RESC0805N", "1005", "2012", "206", "504", "806", "123", "60", "6030", "603.1",
            "603 ohm", "603R", "603-2", "R603", "C805", "C0603S", "C0603KX", "C0603K4", "C0603K-2", "KC0603K", "C1608K", "C1608", "S1206", "SM0603", "SMD2012",
            "RESCAV1608N", "RESC1608N-4", "4XRESC1608N", "RESC1608X55N-4", "RESC2016N", "RESC1612N", "INDC2016X100N", "INDC2015X152N", "RESC0603(2012)_N",
            "RESC1608(0603)_N", "CR1608-0805", "CC0603-1608", "CS1608-0603", "0603RC", "0603X", "RES0603RN", "RESX0603R", "RES_ARRAY0603R", "R0603K", "0603K",
            "YC164", "0207/10", "0204", "R_0603_1608Metric_red")


def _size(cell, kind):
    """The size a footprint cell gives a line of that kind: nothing when a word beside it is not understood."""
    size = SP.chip_size(cell, strict=True, kind=kind)
    return None if not size or size.startswith("conflict") or SP.unread_words(cell, kind, footprint=True) else size


def test_the_body_in_millimetres_behind_a_size_may_be_rounded_another_way():
    """'2512 (6432 Metric)' names one size: 2512 is 6.35 x 3.2 mm, which KiCad calls 6332 and most makers 6432. Alone such a code says too little ('3215 Metric' is a crystal),
    and a tenth is a lot on a small chip: ROHM's LED '0402 (1006 Metric)' is 0.6 mm wide, an 0402 chip 0.5 mm."""
    for text, size in (("750R 1W 1% 2512 (6432 Metric)  SMD", "2512"), ("0805 (2013 Metric)", "0805"), ("CAP 0805 (2125 Metric)", None), ("2220 (5650 Metric)", "2220"), ("2010 [5026 metric]", "2010"),
                       ("2512 (6332 Metric)", "2512"), ("0805 (6432 Metric)", None), ("3215 Metric", None), ("6432 Metric", None), ("0603 (3216 Metric)", None),
                       ("0402 (1006 Metric)", None), ("0603 (1609 Metric)", None)):
        got = SP.chip_size(text)
        assert got == size or size is None and str(got).startswith("conflict"), (text, got)


def test_the_size_in_other_spellings():
    for kind, texts in READ.items():
        for text, size in texts.items():
            for cell in (text, f"mylib:{text}", f" {text} ", text.lower()):
                assert _size(cell, kind) == size, (cell, kind, _size(cell, kind))
    for text in NOT_READ:
        for kind in ("R", "C", "L"):
            assert _size(text, kind) is None, (text, kind, _size(text, kind))


def test_a_size_given_both_ways():
    """Inches and millimetres in one name: 0603 and 0402 are codes of both, so the other one says which is meant. 'RESC0201(0603)_N' and '0603 (0.6x0.3mm)'
    are an 0201; both were built as an 0603 when the size came from the name by way of KiCad's library."""
    for cell, size in {"RESC0201(0603)_N": "0201", "RESC0201(0603)33_L": "0201", "RESC0201[0603]_N": "0201", "RESC0201_0603_N": "0201", "RESC01005(0402)_N": "01005", "CR0603-0201": "0201",
                       "0201 (0603 Metric)": "0201", "0603 (0.6x0.3mm)": "0201", "R0603 0.6x0.3": "0201", "0402 (0.4x0.2mm)": "01005", "0402 1.0x0.5mm": "0402", "0603 (1.6x0.8mm)": "0603",
                       "0805 2.0x1.25mm": "0805", "R_0603_1608Metric_Pad0.98x0.95mm_HandSolder": "0603", "RESC0603(1608)_N": "0603", "RESC0603_N 0201": "0201"}.items():
        assert SP.chip_size(cell, strict=True, kind="R") == size, (cell, size, SP.chip_size(cell, strict=True, kind="R"))
        if "RESC" not in cell and "CR" not in cell:
            assert SP.chip_size(f"RES 10K 1% {cell}") == size, (cell, size, SP.chip_size(f"RES 10K 1% {cell}"))
    for cell in ("RESC0402(0603)_N", "RESC1608-0805", "RESC0603-0805", "0603 (2.0x1.25mm)", "0805 (1.6x0.8mm)", "0402 1.6x0.8", "RESC0201(0402)_N"):
        for strict in (True, False):
            size = SP.chip_size(cell, strict=strict, kind="R")
            assert not size or size.startswith("conflict"), (cell, strict, size)
        assert SP.footprint_for([cell], "R")[0] is None, cell


def test_the_other_kind_of_part_is_no_size():
    """'0603C' on a resistor, 'RESC1608N' on a capacitor are not read: a line that says no more waits, and beside a part number the number decides."""
    for kind, mpn, cells in (("R", "RC0603FR-0710KL", ("0603C", "C0603K", "CAPC1608N", "CC1608-0603", "INDC1608N", "C_603")),
                             ("C", "CL10B104KB8NNNC", ("0603R", "RESC1608N", "CR1608-0603", "RES0603R", "R_603")),
                             ("L", "", ("0603R", "C0603K", "CAP0402R"))):
        for cell in cells:
            assert SP.chip_size(cell, strict=True, kind=kind) is None and SP.footprint_for([cell], kind)[0] is None, (cell, kind)
            assert not mpn or SP.footprint_for([cell], kind, mpn=mpn)[0] == f"{kind}_0603_1608Metric", (cell, kind, SP.footprint_for([cell], kind, mpn=mpn))
    for kind in ("D", "LED", "F", None):                      # '201' on a diode is DO-201, '805' on nothing known is a number
        for cell in ("201", "402", "603", "805"):
            assert SP.chip_size(cell, strict=True, kind=kind) is None and SP.footprint_for([cell], kind)[0] is None, (cell, kind)


def test_a_bare_603_is_a_size_only_in_a_footprint_cell():
    """In a Value or a Description 603 is a number like any other: 603 ohm, 603 pF."""
    for text in ("603", "402", "805", "201", "603R", "0603R", "RESC1608N"):
        assert SP.chip_size(text) is None and SP.chip_size(text, kind="R") is None, (text, SP.chip_size(text))
    assert SP.footprint_for([], "R", weak=["603"])[0] is None


@lite
def test_a_plain_part_goes_out_when_its_cell_writes_the_size_another_way(tmp_path):
    """Every such cell gives the very land the plain spelling gives, and the part goes out."""
    for kind, ref, unit, said in (("R", "R", "k", "RES {}kΩ"), ("C", "C", "nF", "CAP {}nF")):
        rows = [(f"{ref}{n}", 10 + n, text, size) for n, (text, size) in enumerate(READ[kind].items(), 1)]
        plan = _plan(tmp_path / kind, *(f'{r},1,{v}{unit},"{text}",,' for r, v, text, _ in rows))
        for r, v, text, size in rows:
            item, = (i for i in plan.values() if i["description"].startswith(said.format(v)))
            assert item["status"] == "ready", (text, item["status"], _why(item))
            assert item["source"]["footprint"].split(":")[-1].startswith(f"{kind}_{size}_"), (text, item["source"])


@lite
def test_a_part_number_of_another_size_still_holds_the_line(tmp_path):
    """Real lines (2026-12-24): 805 beside a KEMET 0603, 201 beside a Yageo 0402, IPC's name of an 0805 beside a UNI-ROYAL 0402. While the cell was not
    read, nothing said that the two disagree."""
    plan = _plan(tmp_path / "a", "C1,1,22PF,805,C0603C220J1GACTU,CAP CER 22PF 100V C0G/NP0 0603", "R1,1,33R,201,RC0402JR-0733RL,RES 33 OHM 5% 1/16W 0402",
                 "R2,1,4.7k,RESC2013X65N,0402WGF4701TCE,Chip Resistor 4.7kOhm 1% 1/16W 0402")
    assert len(plan) == 3
    for item in plan.values():
        assert item["status"] == "held" and "its part number name two sizes" in _why(item), (item["name"], item["status"], _why(item))


# ---------------------------------------------------------------- names KiCad has given up, and EAGLE's for a resistor with wires
PADS = {"R_0603": "0.98x0.95", "R_0805": "1.20x1.40", "R_1206": "1.30x1.75", "C_0603": "1.08x0.95", "C_0805": "1.18x1.45", "L_0805": "1.05x1.20", "C_2220": "1.97x5.40"}
NOW = {**{f"{k[0]}_{k[2:]}_{m}Metric_Pad{b}mm_HandSolder": f"{k[0]}_{k[2:]}_{n}Metric_Pad{PADS[k]}mm_HandSolder" for k, m, b, n in (
           ("R_0603", "1608", "1.05x0.95", "1608"), ("R_0805", "2012", "1.15x1.40", "2012"), ("R_1206", "3216", "1.42x1.75", "3216"),
           ("C_0603", "1608", "1.05x0.95", "1608"), ("C_0805", "2012", "1.15x1.40", "2012"), ("L_0805", "2012", "1.15x1.40", "2012"),
           ("C_2220", "5650", "1.97x5.40", "5750"))},                                                  # (KiCad has corrected the 2220's metric code too)
       "R_0805_HandSoldering": "R_0805_2012Metric_Pad1.20x1.40mm_HandSolder", "C_0603_HandSoldering": "C_0603_1608Metric_Pad1.08x0.95mm_HandSolder",
       "R_0603_HandSolder": "R_0603_1608Metric_Pad0.98x0.95mm_HandSolder",
       "CP_EIA-3528-12_Kemet-T_Pad1.50x2.35mm_HandSolder": "CP_EIA-3528-12_Kemet-T_HandSolder"}
AXIAL = {"0204/5": "DIN0204_L3.6mm_D1.6mm_P5.08mm_Horizontal", "0204/7": "DIN0204_L3.6mm_D1.6mm_P7.62mm_Horizontal", "0204V": "DIN0204_L3.6mm_D1.6mm_P2.54mm_Vertical",
         "0207/7": "DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal", "0207/10": "DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", "0207_2V": "DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical",
         "0207/15": "DIN0207_L6.3mm_D2.5mm_P15.24mm_Horizontal", "0309/12": "DIN0309_L9.0mm_D3.2mm_P12.70mm_Horizontal"}


def test_the_name_kicad_has_today():
    names = SP.kicad_names()
    for kind in ("R", "C", "L", None):
        for cell, now in NOW.items():
            assert SP.kicad_name_now(cell, kind, names) == SP.kicad_name_now(f"Resistors_SMD:{cell}", kind, names) == now and now in names, (cell, now)
            assert SP.kicad_name_now(now, kind, names) is None, now                                    # a name the library has needs no other
        for cell, now in AXIAL.items():
            assert SP.kicad_name_now(cell, kind, names) == (f"R_Axial_{now}" if kind == "R" else None), (cell, kind)
    # a metric code of another size, a size that has no such land (any more), somebody's own copy, another land; 0309 on 10.16 mm, 0207 on 5.08 mm or 9 mm
    # and 0411 are none of KiCad's; 0204, 0207 alone do not say how far apart the holes are
    for cell in ("R_0603_2012Metric_Pad1.05x0.95mm_HandSolder", "C_1806_4516Metric_Pad1.57x1.80mm_HandSolder", "R_0603_1608Metric_red", "R_0805_HandSoldering_TopLabel",
                 "R_0603_1608Metric_Pad1.05x0.95mm", "R_Array_Convex_4x0603_HandSolder", "D_SMA_Handsolder", "CP_EIA-3528-12_Kemet-Q_Pad1.50x2.35mm_HandSolder", "0309/10", "0207/5",
                 "0207/9", "0411/12", "0204", "0207", "0207/", "0204/7X", "AXIAL-0.3", "R0207/10", "", None):
        assert SP.kicad_name_now(cell, "R", names) is None, (cell, SP.kicad_name_now(cell, "R", names))


def _kicad(*names):
    """A small KiCad library with these footprints beside the usual few: the copper of R_0603, and two holes for a resistor with wires."""
    smd, foots = TL.FOOTS["Resistor_SMD:R_0603_1608Metric"], {}
    for n in names:
        name = n.split(":")[1]
        pitch = float(name.split("_P")[1].split("mm")[0]) if "Axial" in name else None
        foots[n] = smd.replace("R_0603_1608Metric", name) if pitch is None else f"""(footprint "{name}" (version 20240108) (generator "test") (layer "F.Cu") (attr through_hole)
  (property "Reference" "REF**" (at {pitch / 2} -2.4 0) (layer "F.SilkS") (effects (font (size 1 1) (thickness 0.15))))
  (property "Value" "{name}" (at {pitch / 2} 2.4 0) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))
  (fp_rect (start 1.93 -1.25) (end {pitch - 1.93} 1.25) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab"))
  (fp_line (start 1.81 -1.37) (end {pitch - 1.81} -1.37) (stroke (width 0.12) (type solid)) (layer "F.SilkS"))
  (fp_line (start 1.81 1.37) (end {pitch - 1.81} 1.37) (stroke (width 0.12) (type solid)) (layer "F.SilkS"))
  (fp_rect (start -1.05 -1.5) (end {pitch + 1.05} 1.5) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))
  (pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask"))
  (pad "2" thru_hole oval (at {pitch} 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask")))"""
    with mock.patch.object(TL, "FOOTS", {**TL.FOOTS, **foots}):
        return TL.FakeHTTP(syms={"Device:C": TL.ksym("C", ["1", "2"], "C", desc="Unpolarized capacitor")})


@lite
def test_a_part_on_a_land_kicad_has_renamed(tmp_path):
    """It goes out on today's land and under today's name: the old one tells a size of pads the land no longer has. Running again changes nothing."""
    r, c, ax = "Resistor_SMD:" + NOW["R_0805_HandSoldering"], "Capacitor_SMD:" + NOW["C_0603_HandSoldering"], "Resistor_THT:R_Axial_" + AXIAL["0207/10"]
    http = _kicad(r, c, ax)
    rows = ("R1,1,1k,Resistors_SMD:R_0805_HandSoldering,,", "R2,1,2k,Resistor_SMD:R_0805_2012Metric_Pad1.15x1.40mm_HandSolder,,", f"R3,1,3k,{r},,",
            "C1,1,1nF,C_0603_1608Metric_Pad1.05x0.95mm_HandSolder,,", "R4,1,4k,rcl:0207/10,,", f"R5,1,5k,{ax},,")
    for turn in range(2):
        plan = _plan(tmp_path, *rows, http=http, sources=("kicad", "standard"))
        assert len(plan) == 6 and all(i["status"] == "ready" for i in plan.values()), {n: (i["status"], _why(i)) for n, i in plan.items()}
        for name, land, was, said in (("RES-0805-1k", r, "R_0805_HandSoldering", "RES 1kΩ 0805"), ("RES-0805-2k", r, "R_0805_2012Metric_Pad1.15x1.40mm_HandSolder", "RES 2kΩ 0805"),
                                      ("RES-0805-3k", r, None, "RES 3kΩ 0805"), ("CAP-0603-1nF", c, "C_0603_1608Metric_Pad1.05x0.95mm_HandSolder", "CAP 1nF 0603")):
            item, foot = plan[name], plan[name]["footprint"]
            assert item["source"]["footprint"] == f"kicad:{land}" and item["description"] == said, (turn, name, item["source"], item["description"])
            assert foot["ref"] == land.split(":")[1] and foot.get("bom_ref") == was and land.split(":")[1] in foot["file"], (turn, name, foot)
        for name in ("RES-4k", "RES-5k"):
            assert plan[name]["source"]["footprint"] == f"kicad:{ax}", (turn, name, plan[name]["source"])
        assert plan["RES-4k"]["footprint"]["ref"] == "0207/10"                                         # (the list's own name says nothing wrong)
    assert "KiCad has given up the name R_0805_HandSoldering" in json.dumps(plan["RES-0805-1k"], ensure_ascii=False)


@lite
def test_an_older_name_of_another_kind_of_part_is_held(tmp_path):
    """A capacitor on 'R_0805_HandSoldering' and a coil on '0207/10' wait as they do with the names KiCad has today."""
    r, ax = "Resistor_SMD:" + NOW["R_0805_HandSoldering"], "Resistor_THT:R_Axial_" + AXIAL["0207/10"]
    plan = _plan(tmp_path, "C1,1,1nF,R_0805_HandSoldering,,", f"C2,1,2nF,{r},,", "L1,1,10uH,0207/10,,", "C3,1,3nF,0207/10,,", http=_kicad(r, ax), sources=("kicad", "standard"))
    assert len(plan) == 4 and all(i["status"] == "held" for i in plan.values()), {n: i["status"] for n, i in plan.items()}
    old, new = (_why(i) for n, i in sorted(plan.items()) if n.startswith("CAP-0805"))
    assert "another kind's land" in old and "another kind's land" in new, (old, new)
