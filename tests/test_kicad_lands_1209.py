"""Held parts whose footprint, built from a datasheet read, is KiCad's own land for the part's series (2026-12-09,
"Win back parts held on symbol checks", topic C). KiCad's land is found from the MPN, the maker and the part's
description only (never from the read) and only ever CHECKS the read's land, pad for pad; it is never a land choice.

1. Series lands in every library (KiCadLibrary.named_series_lands): switches, relays, trimmers, oscillators named
   after the maker and the series, a whole first word or a bare stem, and Taiyo Yuden's 'NR-40xx' for the NRS type
   when the part's PDF and KiCad's land both print 'NR series'. A series name does not say which variant KiCad drew,
   so the read's land is confirmed only when every land the name finds is the read's land."""
from ecadlib import kicad_import as K
from ecadlib import librarian as L
from tests.fixtures_lite import lite

# real KiCad land names (kicad-footprints, index of 2026-10-29), with neighbours that must NOT be found
LANDS = {
    "Button_Switch_SMD": ["SW_SPST_Omron_B3FS-100xP", "SW_SPST_Omron_B3FS-101xP", "SW_SPST_Omron_B3FS-105xP",
                          "Panasonic_EVQPUL_EVQPUC", "SW_SPST_PTS645Sx43SMTR92", "SW_SPST_TL3342", "SW_SPST_B3U-1000P",
                          "SW_SPST_PTS810"],
    "Button_Switch_THT": ["SW_Tactile_SPST_Angled_PTS645Vx31-2LFS", "SW_PUSH_6mm"],
    "Potentiometer_SMD": ["Potentiometer_Bourns_TC33X_Vertical"],
    "Relay_THT": ["Relay_SPDT_Omron_G5V-1", "Relay_DPDT_Omron_G5V-2"],
    "Oscillator": ["Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm",
                   "Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm_HandSoldering"],
    "Crystal": ["Crystal_SMD_Abracon_ABS25-4Pin_8.0x3.8mm", "Crystal_SMD_3225-4Pin_3.2x2.5mm"],
    "Inductor_SMD": ["L_Taiyo-Yuden_NR-30xx", "L_Taiyo-Yuden_NR-40xx", "L_Taiyo-Yuden_NR-50xx",
                     "L_Taiyo-Yuden_NR-40xx_HandSoldering", "L_Bourns_SRN6045TA", "L_Wuerth_WE-TPC-3816",
                     "L_Wuerth_LQFS-4818", "L_CommonModeChoke_Wuerth_WE-SL5", "L_Coilcraft_XxL4020"],
    "Package_BGA": ["Lattice_iCE40_csBGA-132_8x8mm_Layout14x14_P0.5mm"],
    "Connector_Molex": ["Molex_KK-254_AE-6410-02A_1x02_P2.54mm_Vertical"],
}


def _lib():
    k = L.KiCadLibrary.__new__(L.KiCadLibrary)
    k.footprints = {n: [lib] for lib, names in LANDS.items() for n in names}
    k.symbols = {}
    return k


SWITCH, RELAY, TRIM, OSC, IND = ("SWITCH TACTILE SPST-NO 0.05A 12V", "Low Signal Relays - PCB ThruHole SPDT",
                                 "TRIMMER 10K OHM 0.15W J LEAD TOP", "XTAL OSC XO 25.0000MHZ CMOS SMD",
                                 "FIXED IND 10UH 1.2A 180 MOHM SMD")


def test_a_land_named_after_the_maker_and_the_series_is_found_in_any_library():
    lib = _lib()
    assert lib.series_lands("B3FS-1000P", "Omron", SWITCH) == ["Button_Switch_SMD:SW_SPST_Omron_B3FS-100xP"]
    assert lib.series_lands("TC33X-2-103E", "Bourns", TRIM) == ["Potentiometer_SMD:Potentiometer_Bourns_TC33X_Vertical"]
    assert lib.series_lands("G5V-1-DC5", "Omron", RELAY) == ["Relay_THT:Relay_SPDT_Omron_G5V-1"]
    # KiCad's 'SeikoEpson' is the maker Epson; '-4Pin' is the pad count (the pad comparison checks it)
    assert lib.series_lands("SG-210STF 25.0000ML3", "Epson", OSC) == \
        ["Oscillator:Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm"]
    # a letters-only series after the maker, the MPN going on with a digit
    assert lib.series_lands("EVQ-PUL02K", "Panasonic", SWITCH) == ["Button_Switch_SMD:Panasonic_EVQPUL_EVQPUC"]


def test_a_land_named_after_the_whole_first_word_or_a_stem_of_the_parts_kind():
    lib = _lib()
    assert lib.series_lands("PTS645SM43SMTR92 LFS", "C&K", SWITCH) == ["Button_Switch_SMD:SW_SPST_PTS645Sx43SMTR92"]
    assert lib.series_lands("TL3342F160QG/TR", "E-Switch", SWITCH) == ["Button_Switch_SMD:SW_SPST_TL3342"]


def test_the_inductor_lands_are_found_as_before():
    lib = _lib()
    assert lib.series_lands("NR3015T2R2M", "Taiyo Yuden", IND) == ["Inductor_SMD:L_Taiyo-Yuden_NR-30xx"]
    assert lib.series_lands("XFL4020-102MEB", "Coilcraft", IND) == ["Inductor_SMD:L_Coilcraft_XxL4020"]


def test_another_series_variant_maker_or_kind_is_never_found():
    lib = _lib()
    assert lib.series_lands("B3FS-1010P", "Omron", SWITCH) == ["Button_Switch_SMD:SW_SPST_Omron_B3FS-101xP"]
    # after the maker's name the series must be the part's maker's ('B3FS-100xP' + '-R100' for Omron only); a land
    # named after the whole orderable number (B3FS-1000P) is that part's whoever lists it
    assert lib.series_lands("B3FS-1000P-R100", "Omron", SWITCH) == ["Button_Switch_SMD:SW_SPST_Omron_B3FS-100xP"]
    assert lib.series_lands("B3FS-1000P-R100", "Alps", SWITCH) == []
    assert lib.series_lands("G5V-2-DC5", "Omron", RELAY) == ["Relay_THT:Relay_DPDT_Omron_G5V-2"]   # never G5V-1
    assert lib.series_lands("G5V-12-DC5", "Omron", RELAY) == []            # 'G5V-1' + a digit: another number
    assert lib.series_lands("TC33X-2-103E", "Murata", TRIM) == []          # KiCad's land is Bourns'
    assert lib.series_lands("SRN6045-100M", "Bourns", IND) == []           # SRN6045TA is another series
    assert lib.series_lands("744042100", "Wurth Elektronik", IND) == []    # LQFS-4818 / WE-TPC: no series in the MPN
    # a stem only on a land of the part's own kind, and only with letters after it (TL33421 is another number)
    assert lib.series_lands("TL3342F160QG/TR", "E-Switch", RELAY) == []
    assert lib.series_lands("TL3342F160QG/TR", "E-Switch", "") == []
    assert lib.series_lands("TL33421F160", "E-Switch", SWITCH) == []
    # the whole first word: the J type (PTS645SJ43SMTR92) is not KiCad's G type land, nor the angled THT ones
    assert lib.series_lands("PTS645SJ43SMTR93 LFS", "C&K", SWITCH) == []
    # a lower-case name is no part number (Lattice_iCE40_csBGA-132 for an iCE40 QFN), nor a size ('1x02')
    assert lib.series_lands("ICE40UP5K-SG48I", "Lattice", "IC FPGA") == []
    assert lib.series_lands("1X02-HEADER", "Molex", "CONN HEADER") == []


def test_the_nr_type_letter_needs_both_sides_to_print_the_series_word():
    lib = _lib()
    assert lib.series_lands("NRS4018T100MDGJ", "Taiyo Yuden", IND) == []          # no word test: as before
    assert lib.series_lands("NRS4018T100MDGJ", "Taiyo Yuden", IND, lambda w, ref: False) == []
    asked = []
    got = lib.series_lands("NRS4018T100MDGJ", "Taiyo Yuden", IND, lambda w, ref: asked.append((w, ref)) or True)
    assert got == ["Inductor_SMD:L_Taiyo-Yuden_NR-40xx"] and asked == [("NR", "Inductor_SMD:L_Taiyo-Yuden_NR-40xx")]
    yes = lambda w, ref: True
    assert lib.series_lands("NRS5020T4R7MMGJ", "Taiyo Yuden", IND, yes) == ["Inductor_SMD:L_Taiyo-Yuden_NR-50xx"]
    assert lib.series_lands("NRSV4018T100M", "Taiyo Yuden", IND, yes) == []      # two letters: not one type letter
    assert lib.series_lands("NRS40181T100M", "Taiyo Yuden", IND, yes) == []      # 'NR-40xx' + a digit: another size
    assert lib.series_lands("NRS4018T100MDGJ", "Bourns", IND, yes) == []         # another maker


def test_the_series_word_is_printed_as_a_word():
    assert L.printed_series("SMD Power Inductors (NR series S type)", "NR")
    assert L.printed_series("Inductor, Taiyo Yuden, NR series, Taiyo-Yuden_NR-40xx, 4.0mmx4.0mm", "NR")
    assert not L.printed_series("SMD Power Inductors (MNR series)", "NR")
    assert not L.printed_series("NR3015 inductor", "NR")
    assert not L.printed_series("", "NR")


def _pads(*pads):
    """A .kicad_mod with SMD pads (num, x, y, w, h)."""
    return '(footprint "X" (layer "F.Cu")\n' + "".join(
        f'  (pad "{n}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
        for n, x, y, w, h in pads) + ")\n"


# SG-210STF's land as KiCad draws it (Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm): 1 BL, 2 BR, 3 TR, 4 TL
SG210 = [("1", -0.85, 0.65, 1.1, 0.9), ("2", 0.85, 0.65, 1.1, 0.9), ("3", 0.85, -0.65, 1.1, 0.9),
         ("4", -0.85, -0.65, 1.1, 0.9)]
SELF = {"mode": "auto", "status": "self-checked",
        "checks": [{"source": "second read", "via": "assistant", "status": "agreed", "against": "second read",
                    "agreed": ["pin_count"], "same_pages": "your assistant"}]}


def _run(tmp_path, monkeypatch, built, kicad, mpn="SG-210STF 25.0000ML3", maker="Epson", desc=OSC, pdf=None):
    (tmp_path / "x.kicad_mod").write_text(built, encoding="utf-8")
    monkeypatch.setattr(K, "load_footprint", lambda ref, http: (kicad[ref], ref))
    r = L.Run.__new__(L.Run)
    r.out, r.http, r._kicad = tmp_path, None, L.KiCadLibrary.__new__(L.KiCadLibrary)
    r._kicad.footprints = {ref.split(":")[1]: [ref.split(":")[0]] for ref in kicad}
    r._kicad.symbols = {}
    st = {"footprint": {"source": "datasheet:x.pdf", "kicad_mod": "x.kicad_mod"}, "tried": [], "maker": maker,
          "found": {"description": (desc, "")}}
    res = r.series_land_agrees(st, {"cross_check": dict(SELF), "needs_review": []},
                               {"part": mpn, "data": pdf, "search_description": desc})
    return res, st


OSC_LAND = "Oscillator:Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm"


@lite
def test_the_reads_land_is_confirmed_by_kicads_land_for_its_series(tmp_path, monkeypatch):
    res, st = _run(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210)})
    assert res["cross_check"]["status"] == "agreed", st["tried"]
    assert res["cross_check"]["checks"][-1]["against"].startswith(f"KiCad's {OSC_LAND}")
    assert any("an independent source agrees" in t for t in st["tried"])


@lite
def test_a_read_land_that_is_not_kicads_is_not_confirmed(tmp_path, monkeypatch):
    moved = [("1", -0.85 - 0.3, 0.65, 1.1, 0.9)] + SG210[1:]                        # one pad 0.3 mm out
    swapped = [("2",) + SG210[0][1:], ("1",) + SG210[1][1:]] + SG210[2:]          # pads 1 and 2 swapped
    smaller = [(n, x * 0.8, y * 0.8, w, h) for n, x, y, w, h in SG210]              # the series' smaller size
    for built in (moved, swapped, smaller):
        res, st = _run(tmp_path, monkeypatch, _pads(*built), {OSC_LAND: _pads(*SG210)})
        assert res["cross_check"]["status"] == "self-checked", (built, st["tried"])


@lite
def test_every_land_the_series_name_finds_must_be_the_reads(tmp_path, monkeypatch):
    """Two lands for one series name (KiCad drew two variants): the read agreeing with one says nothing."""
    other = "Oscillator:Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm_Wide"
    wide = [(n, x * 1.3, y, w, h) for n, x, y, w, h in SG210]
    res, st = _run(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210), other: _pads(*wide)})
    assert res["cross_check"]["status"] == "self-checked", st["tried"]
    assert any("are not all the read's land" in t for t in st["tried"])
    res, st = _run(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210), other: _pads(*SG210)})
    assert res["cross_check"]["status"] == "agreed", st["tried"]


NR40 = '(footprint "L_Taiyo-Yuden_NR-40xx" (descr "Inductor, Taiyo Yuden, NR series, Taiyo-Yuden_NR-40xx, ' \
       '4.0mmx4.0mm") (layer "F.Cu")\n' \
       '  (pad "1" smd rect (at -1.4 0) (size 1.2 3.7) (layers "F.Cu" "F.Paste" "F.Mask"))\n' \
       '  (pad "2" smd rect (at 1.4 0) (size 1.2 3.7) (layers "F.Cu" "F.Paste" "F.Mask"))\n)\n'


def _pdf(text):
    """A one-page PDF whose text layer is text (pypdf writes it; page_texts reads it back)."""
    import io
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    page = w.add_blank_page(612, 792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    s = DecodedStreamObject()
    s.set_data(f"BT /F1 12 Tf 72 700 Td ({text}) Tj ET".encode())
    page[NameObject("/Contents")] = w._add_object(s)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


@lite
def test_the_nr_type_is_checked_with_kicads_nr_land_when_both_print_the_series(tmp_path, monkeypatch):
    built = _pads(("1", -1.4, 0, 1.2, 3.7), ("2", 1.4, 0, 1.2, 3.7))
    land = {"Inductor_SMD:L_Taiyo-Yuden_NR-40xx": NR40}
    kw = dict(mpn="NRS4018T100MDGJ", maker="Taiyo Yuden", desc=IND)
    res, st = _run(tmp_path, monkeypatch, built, land, pdf=_pdf("SMD Power Inductors (NR series S type)"), **kw)
    assert res["cross_check"]["status"] == "agreed", st["tried"]
    # the part's PDF does not call it an NR series part: no check
    res, st = _run(tmp_path, monkeypatch, built, land, pdf=_pdf("SMD Power Inductors (NRS type)"), **kw)
    assert res["cross_check"]["status"] == "self-checked", st["tried"]
    res, st = _run(tmp_path, monkeypatch, built, land, pdf=None, **kw)
    assert res["cross_check"]["status"] == "self-checked", st["tried"]
    # KiCad's land does not say so either
    res, st = _run(tmp_path, monkeypatch, built, {"Inductor_SMD:L_Taiyo-Yuden_NR-40xx": NR40.replace("NR series", "")},
                   pdf=_pdf("SMD Power Inductors (NR series S type)"), **kw)
    assert res["cross_check"]["status"] == "self-checked", st["tried"]
