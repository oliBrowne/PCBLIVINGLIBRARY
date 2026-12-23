"""Held parts whose footprint, built from a datasheet read, is KiCad's own land for the part's series (2026-12-09,
"Win back parts held on symbol checks", topic C). KiCad's land is found from the MPN, the maker and the part's
description only (never from the read) and only ever CHECKS the read's land, pad for pad; it is never a land choice.

1. Series lands in every library (KiCadLibrary.named_series_lands): switches, relays, trimmers, oscillators named
   after the maker and the series, a whole first word or a bare stem, and Taiyo Yuden's 'NR-40xx' for the NRS type
   when the part's PDF and KiCad's land both print 'NR series'. A series name does not say which variant KiCad drew,
   so the read's land is confirmed only when every land the name finds is the read's land.
2. A plain connector's numbers-only symbol (Run.plain_symbol, numbered_only).
4. KiCad lands that number the pads one contact joins alike (grouped_lands_agree): checked against the pads the read
   itself joins."""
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
    # the whole first word: KiCad's x is C&K's force letter (PTS645SJ43SMTR92: another force, the same land); the
    # J-lead type (PTS645SM43JSMTR92) and another number (...SMTR93, ...SMTR921) are not that land
    assert lib.series_lands("PTS645SJ43SMTR92 LFS", "C&K", SWITCH) == ["Button_Switch_SMD:SW_SPST_PTS645Sx43SMTR92"]
    for mpn in ("PTS645SM43JSMTR92 LFS", "PTS645SJ43SMTR93 LFS", "PTS645SM43SMTR921 LFS"):
        assert lib.series_lands(mpn, "C&K", SWITCH) == [], mpn
    # a lower-case name is no part number (Lattice_iCE40_csBGA-132 for an iCE40 QFN), nor a size ('1x02')
    assert lib.series_lands("ICE40UP5K-SG48I", "Lattice", "IC FPGA") == []
    assert lib.series_lands("1X02-HEADER", "Molex", "CONN HEADER") == []


def test_only_the_longest_series_name_and_at_most_three_lands_are_found():
    lib = _lib()
    more = lambda *names: dict(lib.footprints, **{n: ["Button_Switch_SMD"] for n in names})
    lib.footprints = more("SW_SPST_Omron_B3FS-10xxP")                         # a shorter name of the same series
    assert lib.series_lands("B3FS-1000P", "Omron", SWITCH) == ["Button_Switch_SMD:SW_SPST_Omron_B3FS-100xP"]
    lib.footprints = more("SW_SPST_Omron_B3FS-100xP_Vertical", "SW_SPST_Omron_B3FS-100xP_Angled")
    assert len(lib.series_lands("B3FS-1000P", "Omron", SWITCH)) == 3          # three lands named alike: all three
    lib.footprints = more("SW_SPST_Omron_B3FS-100xP_Short")                   # four: too many to say which is the part's
    assert lib.series_lands("B3FS-1000P", "Omron", SWITCH) == []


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


def _yard(xy):
    """A courtyard around the pads' places, 1 mm out: the housing's place, which a land named after its maker must share."""
    xs, ys = [x for x, _ in xy], [y for _, y in xy]
    return (f'  (fp_rect (start {min(xs) - 1} {min(ys) - 1}) (end {max(xs) + 1} {max(ys) + 1}) '
            '(stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))\n')


def _pads(*pads):
    """A .kicad_mod with SMD pads (num, x, y, w, h)."""
    return '(footprint "X" (layer "F.Cu")\n' + _yard([p[1:3] for p in pads]) + "".join(
        f'  (pad "{n}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
        for n, x, y, w, h in pads) + ")\n"


# SG-210STF's land as KiCad draws it (Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm): 1 BL, 2 BR, 3 TR, 4 TL
SG210 = [("1", -0.85, 0.65, 1.1, 0.9), ("2", 0.85, 0.65, 1.1, 0.9), ("3", 0.85, -0.65, 1.1, 0.9),
         ("4", -0.85, -0.65, 1.1, 0.9)]
SELF = {"mode": "auto", "status": "self-checked",
        "checks": [{"source": "second read", "via": "assistant", "status": "agreed", "against": "second read",
                    "agreed": ["pin_count"], "same_pages": "your assistant"}]}


def _case(tmp_path, monkeypatch, built, kicad, mpn="SG-210STF 25.0000ML3", maker="Epson", desc=OSC, pdf=None,
          review=(), spec=None, pins=(), folder=None):
    """A Run with KiCad's lands {ref: .kicad_mod text} as its whole index, and the part as put_datasheet has it."""
    (tmp_path / "x.kicad_mod").write_text(built, encoding="utf-8")
    monkeypatch.setattr(K, "load_footprint", lambda ref, http: (kicad[ref], ref))
    r = L.Run.__new__(L.Run)
    r.out, r.http, r._kicad = tmp_path, None, L.KiCadLibrary.__new__(L.KiCadLibrary)
    r._kicad.footprints = {ref.split(":")[1]: [ref.split(":")[0]] for ref in kicad}
    r._kicad.symbols = {}
    st = {"footprint": {"source": "datasheet:x.pdf", "kicad_mod": "x.kicad_mod"}, "tried": [], "maker": maker,
          "found": {"description": (desc, "")}, "folder": folder}
    res = {"cross_check": dict(SELF), "needs_review": list(review), "spec": spec or {},
           "symbol": {"pins": [{"num": n, "name": nm} for n, nm in pins]}}
    return r, st, res, {"part": mpn, "data": pdf, "search_description": desc}


def _run(tmp_path, monkeypatch, built, kicad, **kw):
    r, st, res, job = _case(tmp_path, monkeypatch, built, kicad, **kw)
    return r.series_land_agrees(st, res, job), st


def _gate(tmp_path, monkeypatch, built, kicad, got=("footprint",), **kw):
    """The release gate as Run.put_datasheet runs it: the series land check, then read_confirmed with plain_symbol
    while PLAIN_SYMBOL_RELEASE is on -> (why released or None, the cross-check's status, tried)."""
    r, st, res, job = _case(tmp_path, monkeypatch, built, kicad, **kw)
    res = r.series_land_agrees(st, res, job)
    plain = r.plain_symbol(st, res, job, list(got)) if L.PLAIN_SYMBOL_RELEASE else None
    checked = L.read_confirmed(res, job, list(got), plain=plain)
    return checked, res["cross_check"]["status"], st["tried"]


OSC_LAND = "Oscillator:Oscillator_SMD_SeikoEpson_SG210-4Pin_2.5x2.0mm"


@lite
def test_the_reads_land_is_confirmed_by_kicads_land_for_its_series(tmp_path, monkeypatch):
    res, st = _run(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210)})
    assert res["cross_check"]["status"] == "agreed", st["tried"]
    assert res["cross_check"]["checks"][-1]["against"].startswith(f"KiCad's {OSC_LAND}")
    assert any("an independent source agrees" in t for t in st["tried"])


@lite
def test_a_read_land_that_is_not_kicads_is_not_confirmed(tmp_path, monkeypatch):
    near = [("1", -0.85 - 0.05, 0.65, 1.1 + 0.05, 0.9)] + SG210[1:]                 # 0.05 mm: within 0.15 (the control)
    res, st = _run(tmp_path, monkeypatch, _pads(*near), {OSC_LAND: _pads(*SG210)})
    assert res["cross_check"]["status"] == "agreed", st["tried"]
    moved = [("1", -0.85 - 0.5, 0.65, 1.1, 0.9)] + SG210[1:]                        # one pad 0.5 mm out
    bigger = [("1", -0.85, 0.65, 1.1 + 0.4, 0.9)] + SG210[1:]                       # one pad 0.4 mm bigger
    swapped = [("2",) + SG210[0][1:], ("1",) + SG210[1][1:]] + SG210[2:]          # pads 1 and 2 swapped
    smaller = [(n, x * 0.8, y * 0.8, w, h) for n, x, y, w, h in SG210]              # the series' smaller size
    for built in (moved, bigger, swapped, smaller):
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


@lite
def test_only_a_land_built_from_the_read_and_a_record_with_no_disagreement_are_checked(tmp_path, monkeypatch):
    """KiCad's own land chosen for the part is not the read's land; a cross-check that found a disagreement stays so."""
    r, st, res, job = _case(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210)})
    assert r.series_land_agrees(st, res, job)["cross_check"]["status"] == "agreed"       # the control
    for fp in ({"source": f"kicad:{OSC_LAND}", "kicad_mod": "x.kicad_mod"}, {"source": "datasheet:x.pdf"}):
        r, st, res, job = _case(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210)})
        st["footprint"] = fp
        assert r.series_land_agrees(st, res, job) is res and res["cross_check"]["status"] == "self-checked", fp
    for status in ("disagreed", "agreed", "pending"):
        r, st, res, job = _case(tmp_path, monkeypatch, _pads(*SG210), {OSC_LAND: _pads(*SG210)})
        res["cross_check"] = dict(SELF, status=status)
        assert r.series_land_agrees(st, res, job)["cross_check"]["status"] == status
        assert L.series_land_check(res["cross_check"], _pads(*SG210), [(OSC_LAND, _pads(*SG210))]) is None, status
    assert L.series_land_check(dict(SELF), _pads(*SG210), [(OSC_LAND, _pads(*SG210))])[1] == OSC_LAND


NR40 = '(footprint "L_Taiyo-Yuden_NR-40xx" (descr "Inductor, Taiyo Yuden, NR series, Taiyo-Yuden_NR-40xx, ' \
       '4.0mmx4.0mm") (layer "F.Cu")\n' \
       '  (pad "1" smd rect (at -1.4 0) (size 1.2 3.7) (layers "F.Cu" "F.Paste" "F.Mask"))\n' \
       '  (pad "2" smd rect (at 1.4 0) (size 1.2 3.7) (layers "F.Cu" "F.Paste" "F.Mask"))\n)\n'


def _pdf(*lines):
    """A one-page PDF whose text layer is the lines given (pypdf writes it; page_texts reads it back)."""
    import io
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    page = w.add_blank_page(612, 792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    s = DecodedStreamObject()
    s.set_data("\n".join(f"BT /F1 12 Tf 72 {700 - 16 * i} Td ({t}) Tj ET" for i, t in enumerate(lines)).encode())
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


# 2. A connector's symbol that names its pins only by their own numbers (S5 NUMONLY): when those are exactly the land's
#    numbered pads it claims nothing a datasheet could contradict, so its symbol half is confirmed once the footprint
#    half is. It lets through a symbol poorer than the datasheet, never a wrong one. Only for a part the description
#    positively calls a plain header / socket strip / terminal block / FFC-FPC / wire housing (an allow-list), never for
#    one it names a contact family with named signals, and never when the PDF's text layer names the contacts.
CONN = "Components/Connectors"
KK = "Headers & Wire Housings KK 254 Solid Header, Vert., w/ Friction Lock, 4 Pos., 2.54 m Matte Tin (Sn) Pltg"
NUM4 = [(str(i), str(i)) for i in range(1, 5)]
SHEET = {1: "KK 254 Solid Header, Vertical, 2.54mm pitch\nPart number Circuits A B\n22-23-2041 4 10.16 7.62"}


def _plain(desc, n=4, land="datasheet:x.pdf", texts=SHEET, folder=CONN):
    pins = [(str(i), str(i)) for i in range(1, n + 1)]
    return L.numbered_only(pins, {str(i) for i in range(1, n + 1)}, desc, folder, land, texts)


def test_a_numbers_only_header_symbol_on_its_own_pads_makes_no_claim():
    assert L.numbered_only(NUM4, {"1", "2", "3", "4"}, KK, CONN, "datasheet:https://x/22-23-2041.pdf", SHEET)
    dual = [(str(i), str(i)) for i in range(1, 7)]
    assert L.numbered_only(dual, set("123456"), "CONN HEADER VERT 6POS 2.54MM", CONN, "datasheet:x.pdf", SHEET)
    df40 = [(str(i), str(i)) for i in range(1, 31)]
    assert L.numbered_only(df40, {str(i) for i in range(1, 31)}, "CONN RCPT 30POS 0.4MM SMD GOLD", CONN,
                           "kicad:Connector_Hirose_DF40:Hirose_DF40C-30DS-0.4V_2x15_P0.4mm", SHEET)
    # KiCad's mounting pads ('MP') are no contacts; a blank name is no claim either
    assert L.numbered_only([("1", ""), ("2", "")], {"1", "2", "MP"}, "CONN HEADER SMD 2POS 1MM", CONN,
                           "kicad:Connector_JST:JST_SH_SM02B-SRSS-TB_1x02-1MP_P1.00mm_Horizontal", SHEET)


def test_a_symbol_that_names_a_pin_or_misses_a_pad_is_not_confirmed_so():
    named = [("1", "VCC"), ("2", "2"), ("3", "3"), ("4", "GND")]
    assert L.numbered_only(named, set("1234"), KK, CONN, "datasheet:x.pdf", SHEET) is None      # for the pin table
    swapped = [("1", "2"), ("2", "1"), ("3", "3"), ("4", "4")]                                     # a number named as another
    assert L.numbered_only(swapped, set("1234"), KK, CONN, "datasheet:x.pdf", SHEET) is None
    assert L.numbered_only(NUM4, set("12345"), KK, CONN, "datasheet:x.pdf", SHEET) is None        # one pad more than pins
    assert L.numbered_only(NUM4, set("123"), KK, CONN, "datasheet:x.pdf", SHEET) is None          # one pin more than pads
    assert L.numbered_only(NUM4, {"1", "2", "3", "4", "SH"}, KK, CONN, "datasheet:x.pdf", SHEET) is None   # a shield pad
    assert L.numbered_only(NUM4 + [("4", "4")], set("1234"), KK, CONN, "datasheet:x.pdf", SHEET) is None   # a number twice
    assert L.numbered_only([], set(), KK, CONN, "datasheet:x.pdf", SHEET) is None


def test_only_a_plain_connector_symbol_makes_no_claim():
    two = [("1", "1"), ("2", "2")]
    # a two-terminal polarised part (a battery holder filed with the connectors, J68 at the BOM), a relay, a switch
    assert L.numbered_only(two, {"1", "2"}, "BATTERY HOLDER 18650 SMD", CONN,
                           "kicad:Battery:BatteryHolder_Keystone_1042_1x18650", SHEET) is None
    six = [(str(i), str(i)) for i in (1, 2, 5, 6, 9, 10)]
    assert L.numbered_only(six, {"1", "2", "5", "6", "9", "10"}, "Low Signal Relays - PCB ThruHole SPDT",
                           "Components/Misc", "datasheet:x.pdf", SHEET) is None
    assert L.numbered_only(NUM4, set("1234"), "SWITCH TACTILE SPST-NO 0.05A 24V", "Components/Misc",
                           "datasheet:x.pdf", SHEET) is None
    # not filed as a connector, or the description names none, or KiCad's land is no connector's
    assert _plain(KK, folder="Components/ICs") is None
    assert _plain("") is None
    assert _plain(KK, land="kicad:Package_SO:SOIC-4_4.55x2.6mm_P1.27mm") is None
    assert _plain(KK, land="easyeda:C12345") is None
    assert _plain(KK, land="kicad:Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical")              # the control


# Each word that makes a description a plain connector's (PLAIN_WORDS): taking one out of the list fails this test.
PLAIN_DESCS = [
    "CONN HEADER VERT 4POS",                          # \bHEADERS?\b
    "CONN HDR 4POS W/POLARIZING KEY",                 # \bHDR\b
    "WIRE HOUSING 4 CIRCUITS",                        # WIRE HOUSING
    "WIRE-TO-BOARD RECEPTACLE 4 CIRCUITS",            # WIRE-TO-BOARD
    "CONN RCPT HSG 4POS",                             # \bHSG\b
    "CONN RCPT HOUSING 4POS",                         # \bHOUSING\b
    "TERM BLK 4POS SIDE ENTRY 5MM PCB",               # TERM BLK (DigiKey)
    "TERMINAL BLOCK 4POS 5MM",                        # TERMINAL BLOCK
    "CONN FFC BOTTOM 4POS 0.5MM R/A",                 # \bFFC\b
    "CONN FPC TOP 4POS 0.5MM R/A",                    # \bFPC\b
    "CONN SOCKET STRIP 4POS GOLD",                    # SOCKET STRIP
    "CONN IC DIP SOCKET 4POS TIN",                    # DIP SOCKET
    "CONN SOCKET SIP 4POS GOLD",                      # SOCKET SIP
    "CONN RCPT 4POS 0.1 TIN PCB",                     # a receptacle strip of a pitch: '0.1'
    "CONN RCPT 4POS 2.54MM GOLD",                     # ... '2.54MM'
]


def test_a_plain_connector_is_one_the_description_names_so():
    for desc in PLAIN_DESCS:
        assert _plain(desc), desc
    # a receptacle, socket or plug alone, with no pitch: an interface socket listed without its standard's name
    for desc in ("CONN RCPT 19POS SMD R/A", "CONN RCPT 30POS SMD GOLD", "CONN SOCKET PLCC 4POS TIN",
                 "CONN CAM SOCKET 4POS GOLD", "PHOTO INTERRUPTER SOCKET", "SOCKET ADAPTER SOIC TO 8DIP",
                 "CONN PLUG 2POS MALE PCB", "Connectors", "CONN 4POS"):
        assert _plain(desc) is None, desc


# Each word that names a contact family with named signals or roles (NAMED_WORDS), in a description that is a plain
# connector's but for it: taking one word out of the list fails this test.
NAMED_DESCS = [
    ("CONN HEADER USB2.0 4POS 2.54MM", "USB2.0"), ("CONN RCPT USB3.1 4POS 0.5MM SMD", "USB3.1"),
    ("CONN RCPT TYPEC 4POS 0.5MM SMD", "TYPEC"), ("CONN RCPT TYPE-C 4POS 0.5MM", "TYPE-C"),
    ("CONN RCPT TYP C 4POS 0.5MM", "TYP C"),
    ("CONN RCPT MAGJACK 4POS 1.02MM", "MAGJACK"), ("CONN HEADER JACK 4POS 2.54MM", "JACK"),
    ("CONN RCPT RJ45 4POS 1.02MM", "RJ45"), ("CONN RCPT MODULAR 4POS 1.02MM", "MODULAR"),
    ("CONN RCPT ETHERNET 4POS 1.02MM", "ETHERNET"),
    ("CONN RCPT Phone 4POS 3.5MM SMT", "Phone"), ("CONN HEADER AUDIO 4POS 2.54MM", "AUDIO"),
    ("CONN RCPT STEREO 4POS 2.54MM", "STEREO"),
    ("CONN RCPT DC 4POS 2.54MM", "DC"), ("CONN HEADER POWER 4POS 2.54MM", "POWER"),
    ("CONN HEADER PWR 4POS 2.54MM", "PWR"), ("CONN RCPT BARREL 4POS 2.54MM", "BARREL"),
    ("CONN HEADER XT30 4POS PCB", "XT30"), ("CONN HEADER ANDERSON 4POS", "ANDERSON"),
    ("CONN RCPT COAX 4POS 2.54MM", "COAX"), ("CONN RCPT RF 4POS 2.54MM", "RF"),
    ("CONN SMA RCPT 4POS 2.54MM", "SMA"), ("CONN SMB PLUG STR 4POS 2.54MM", "SMB"),
    ("CONN SMP PLUG 4POS 2.54MM", "SMP"), ("CONN MCX RCPT 4POS 2.54MM", "MCX"),
    ("CONN MMCX PLUG STR 4POS 2.54MM", "MMCX"), ("CONN BNC RCPT 4POS 2.54MM", "BNC"),
    ("CONN TNC RCPT 4POS 2.54MM", "TNC"), ("CONN U.FL RCPT 4POS 2.54MM", "U.FL"),
    ("CONN W.FL RCPT 4POS 2.54MM", "W.FL"), ("CONN MHF4 RCPT 4POS 2.54MM", "MHF"),
    ("CONN UMC RCPT 4POS 2.54MM", "UMC"), ("CONN IPEX RCPT 4POS 2.54MM", "IPEX"),
    ("CONN RCPT STR 50 OHM 4POS 2.54MM", "50 OHM"), ("CONN RCPT 75OHM 4POS 2.54MM", "75OHM"),
    ("CONN RCPT ANTENNA 4POS 2.54MM", "ANTENNA"),
    ("CONN RCPT CARD 4POS 2.54MM", "CARD"), ("CONN RCPT SIM 4POS 2.54MM", "SIM"),
    ("CONN SKT SODIMM 4POS 0.5MM", "SODIMM"), ("CONN RCPT MEMORY 4POS 2.54MM", "MEMORY"),
    ("CONN RCPT SD 4POS 2.54MM", "SD"), ("CONN RCPT MICROSD 4POS 2.54MM", "MICROSD"),
    ("CONN SOCKET TRANSFLASH 4POS 1.1MM", "TRANSFLASH"), ("CONN RCPT COMPACTFLASH 4POS 1.27MM", "COMPACTFLASH"),
    ("CONN RCPT HDMI 4POS 0.5MM", "HDMI"), ("CONN RCPT DISPLAYPORT 4POS 0.5MM", "DISPLAYPORT"),
    ("CONN RCPT DVI 4POS 1.9MM", "DVI"), ("CONN RCPT THUNDERBOLT 4POS 0.5MM", "THUNDERBOLT"),
    ("CONN RCPT FIREWIRE 4POS 1MM", "FIREWIRE"), ("CONN ESATA RCPT 4POS 1.27MM", "SATA"),
    ("CONN RCPT PCIE 4POS 1MM", "PCIE"), ("CONN SOCKET M.2 4POS 0.5MM", "M.2"),
    ("CONN RCPT MINI DIN 4POS 2.54MM", "DIN"), ("CONN RCPT XLR 4POS 2.54MM", "XLR"),
    ("CONN RCPT MIDI 4POS 2.54MM", "MIDI"), ("CONN RCPT SPEAKON 4POS 2.54MM", "SPEAKON"),
    ("CONN RCPT D-SUB 4POS 2.77MM", "D-SUB"), ("CONN RCPT DB9 4POS 2.77MM", "DB9"),
    ("CONN RCPT QWIIC 4POS 1MM SMD", "QWIIC"), ("CONN HEADER STEMMA 4POS 2MM", "STEMMA"),
    ("CONN FAN HEADER 4POS 2.54MM", "FAN"), ("CONN CAMERA SOCKET 4POS 0.4MM", "CAMERA"),
    ("CONN SOCKET LGA 4POS 1MM", "LGA"), ("CONN SOCKET BGA 4POS 1MM", "BGA"), ("CONN SOCKET PGA 4POS 2.54MM", "PGA"),
    ("CONN SOCKET PLCC 4POS 1.27MM", "PLCC"), ("CONN SOCKET CPU 4POS 1MM", "CPU"),
    ("CONN HEADER BATTERY 4POS", "BATTERY"), ("CONN BATT HEADER 4POS 2.54MM", "BATT"),
    ("CONN HEADER CELL 4POS 2.54MM", "CELL"), ("CONN SOCKET COIN 4POS 2.54MM", "COIN"),
    ("CONN SOCKET CR2032 4POS 2.54MM", "CR2032"),
    ("CONN HEADER R/A 4POS 2.54MM W/ SWITCH", "SWITCH"), ("CONN HEADER RELAY 4POS 2.54MM", "RELAY"),
    ("CONN RCPT 4POS 0.1 GOLD PCB LED", "LED"), ("CONN HEADER DIODE 4POS 2.54MM", "DIODE"),
    ("CONN HEADER FUSE 4POS 2.54MM", "FUSE"), ("CONN HEADER BUZZER 4POS 2.54MM", "BUZZER"),
    ("CONN HEADER TRANSDUCER 4POS 2.54MM", "TRANSDUCER"), ("CONN HEADER SPEAKER 4POS 2.54MM", "SPEAKER"),
    ("CONN HEADER MOTOR 4POS 2.54MM", "MOTOR"), ("CONN HEADER CRYSTAL 4POS 2.54MM", "CRYSTAL"),
    ("CONN HEADER OSCILLATOR 4POS 2.54MM", "OSCILLATOR"), ("CONN TRANSIST SOCKET 4POS 2.54MM", "TRANSIST"),
    ("CONN HEADER MOSFET 4POS 2.54MM", "MOSFET"), ("CONN HEADER SENSOR 4POS 2.54MM", "SENSOR"),
    ("CONN HEADER IC 4POS 2.54MM", "IC"), ("CONN HEADER REGULATOR 4POS 2.54MM", "REGULATOR"),
    ("CONN HEADER INDUCTOR 4POS 2.54MM", "INDUCTOR"), ("CONN HEADER CAPACITOR 4POS 2.54MM", "CAPACITOR"),
    ("CONN HEADER RESISTOR 4POS 2.54MM", "RESISTOR"), ("CONN HEADER POTENTIOMETER 4POS 2.54MM", "POTENTIOMETER"),
    ("CONN HEADER TRIMMER 4POS 2.54MM", "TRIMMER"), ("CONN HEADER POLARIZED 4POS 2.54MM", "POLARIZED"),
    ("CONN HEADER LAMP 4POS 2.54MM", "LAMP"),
]


def test_a_contact_family_with_named_signals_is_never_a_plain_connector():
    for desc, word in NAMED_DESCS:
        assert _plain(desc) is None, (desc, word)
        assert _plain(desc.replace(word, "")), (desc, word)       # (the description is a plain connector's but for it)
    # a DIP / SIP socket is one: the IC it takes is the next part's business; not an IC socket of another kind
    assert _plain("CONN IC DIP SOCKET 4POS TIN") and _plain("IC & Component Sockets 4POS") is None
    # a DIN rail terminal block is a plain one; a DIN socket is not
    assert _plain("TERMINAL BLOCK 4POS DIN RAIL 5MM") and _plain("TERMINAL BLOCK 4POS DIN 5MM") is None


def test_a_pdf_that_names_the_contacts_is_not_one_a_numbers_only_symbol_can_stand_for():
    usb = {1: "Pin Assignment\nPin Name Function\n1 VBUS Power\n2 D- Data\n3 D+ Data\n4 GND Ground"}
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts=usb) is None
    # name first, then the number; the table over two pages
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "VBUS 1\nD- 2", 2: "D+ 3\nGND 4"}) is None
    # names with digits in them (a USB-C receptacle's CC1, SBU1; a card's DAT0), number first or name first, and a
    # number per package before the name
    cc = {1: "Pin Name\n1 VBUS\n2 GND\n3 SDA\n4 SCL\n5 CC1\n6 CC2"}
    assert _plain("CONN HEADER VERT 10POS 2.54MM", n=10, texts=cc) is None
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "1 CC1\n2 SBU1\n3 DAT0\n4 DAT1"}) is None
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "CC1 1\nSBU1 2\nDAT0 3\nDAT1 4"}) is None
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "1 4 VBUS\n2 3 D-\n3 2 D+\n4 1 GND"}) is None
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "01 VBUS\n02 D-\n03 D+\n04 GND"}) is None
    # a sheet with only an ordering table, dimensions or a single named row: nothing named
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts=SHEET)
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "Dimensions\nA 10.16 B 7.62\n1 Housing PA66"})
    # a drawing's notes: '4 PLACES', '3 PLACES' ... (not counting up, one word); 'FIG 1', 'FIG 2' (one word); an address
    notes = {1: "4 PLACES +-0.2\n3 PLACES +-0.2\n2 PLACES +-0.2\n1 PLACE +-0.2\nFIG 1\nFIG 2\nFIG 3\nFIG 4"}
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts=notes)
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "1 VBUS\nnotes\n3 D+\nScale 2 :1\n2 D-\n4 GND"})
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "1 End\n2 Pins\n3 Housing\n4 Ramp-down"})
    # no text layer (a scan): whether it names the contacts is not known
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts={1: "  "}) is None
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts=None) is None
    # a 20-contact header's parts list (1 HOUSING, 2 CONTACT, 3 PLATING) names no contacts; half of them named does
    parts = {1: "ITEM DESCRIPTION MATERIAL\n1 HOUSING PA46\n2 CONTACT BRASS\n3 PLATING TIN"}
    assert _plain("CONN HEADER VERT 20POS 2.54MM", n=20, texts=parts)
    assert _plain("CONN HEADER VERT 4POS 2.54MM", texts=parts) is None
    names = ["VCC", "GND", "SDA", "SCL", "TX", "RX", "CS", "MOSI", "MISO", "SCK"]
    half = {1: "\n".join(f"{i} {nm}" for i, nm in enumerate(names, 1))}
    assert _plain("CONN HEADER VERT 20POS 2.54MM", n=20, texts=half) is None
    nine = {1: "\n".join(f"{i} {nm}" for i, nm in enumerate(names[:9], 1))}
    assert _plain("CONN HEADER VERT 20POS 2.54MM", n=20, texts=nine)


@lite
def test_plain_symbol_reads_the_parts_own_land(tmp_path):
    r = L.Run.__new__(L.Run)
    r.out = tmp_path
    (tmp_path / "x.kicad_mod").write_text(_pads(*[(str(i), i * 2.54, 0, 1.7, 2.0) for i in range(1, 5)]),
                                          encoding="utf-8")
    st = {"footprint": {"source": "datasheet:x.pdf", "kicad_mod": "x.kicad_mod"}, "folder": CONN,
          "found": {"description": (KK, "mouser")}}
    res = {"symbol": {"pins": [{"num": n, "name": nm} for n, nm in NUM4]}}
    job = {"search_description": "", "data": _pdf("KK 254 Solid Header 2.54mm pitch")}
    assert r.plain_symbol(st, res, job, ["footprint", "symbol"])
    assert r.plain_symbol(st, res, job, ["footprint"]) is None                                 # no symbol built
    res3 = {"symbol": {"pins": [{"num": n, "name": nm} for n, nm in NUM4[:3]]}}
    assert r.plain_symbol(st, res3, job, ["footprint", "symbol"]) is None
    assert r.plain_symbol(st, res, dict(job, data=None), ["footprint", "symbol"]) is None      # no PDF to look at
    named = _pdf("Pin Assignment", "1 VBUS Power", "2 D- Data", "3 D+ Data", "4 GND Ground")   # the PDF names them
    assert r.plain_symbol(st, res, dict(job, data=named), ["footprint", "symbol"]) is None
    # a broken input: no reason, no exception
    assert r.plain_symbol(st, {"symbol": {"pins": ["1", "2"]}}, job, ["footprint", "symbol"]) is None
    assert r.plain_symbol(st, res, dict(job, data=b"%PDF-1.4 not a pdf"), ["footprint", "symbol"]) is None


def test_a_circled_or_raised_digit_is_no_contact_number():
    """Second review C, MEDIUM 3: str.isdigit() is true for a circled or raised digit and int() refuses it (Hirose's
    DF40 sheet starts a line with U+2776 'Series Name'): such a cell is no contact number, and the check runs on."""
    for mark in ("❶", "¹", "①"):
        assert mark.isdigit()                                                  # (what made int() raise)
        sheet = {1: f"1 2 3\n{mark} Series Name DF40 {mark} Contact Pitch 0.4mm\nDF40 {mark} series\nPC board layout"}
        assert L.table_names_contacts(sheet, ["1", "2"]) is None, mark
        named = {1: f"{mark} Series Name DF40\nDF40 {mark} series\n1 VBUS\n2 D-\n3 D+\n4 GND"}
        assert L.table_names_contacts(named, ["1", "2", "3", "4"]) == 1, mark   # the table beside them is still seen


@lite
def test_a_plain_symbol_check_that_breaks_says_so(tmp_path, monkeypatch):
    r = L.Run.__new__(L.Run)
    r.out = tmp_path
    (tmp_path / "x.kicad_mod").write_text(_pads(*[(str(i), i * 2.54, 0, 1.7, 2.0) for i in range(1, 5)]),
                                          encoding="utf-8")
    st = {"footprint": {"source": "datasheet:x.pdf", "kicad_mod": "x.kicad_mod"}, "folder": CONN,
          "found": {"description": (KK, "mouser")}, "tried": []}
    res = {"symbol": {"pins": [{"num": n, "name": nm} for n, nm in NUM4]}}
    job = {"search_description": "", "data": _pdf("KK 254 Solid Header 2.54mm pitch")}
    assert r.plain_symbol(st, res, job, ["footprint", "symbol"]) and st["tried"] == []      # the control

    def broken(texts, nums):
        raise ValueError("made-up break in the contact table check")
    monkeypatch.setattr(L, "table_names_contacts", broken)
    assert r.plain_symbol(st, res, job, ["footprint", "symbol"]) is None
    assert st["tried"] == ["plain connector symbol: the check could not run (ValueError): not confirmed by it"]


# 4. A KiCad land that numbers the pads one contact joins alike (a tact switch's 1, 1, 2, 2) checks a read that numbers
#    the same copper 1 to 4 only when, under every turn that fits, KiCad's numbers join exactly the pads the read
#    itself says are joined (its same_net, kept or set aside for want of a shared pin name).
B3FS = "Button_Switch_SMD:SW_SPST_Omron_B3FS-100xP"
B3FS_KICAD = [("1", -4.0, -2.25, 1.6, 1.4), ("1", 4.0, -2.25, 1.6, 1.4), ("2", -4.0, 2.25, 1.6, 1.4),
              ("2", 4.0, 2.25, 1.6, 1.4)]
B3FS_READ = [("1", -4.0, -2.25, 1.6, 1.4), ("2", 4.0, -2.25, 1.6, 1.4), ("3", -4.0, 2.25, 1.6, 1.4),
             ("4", 4.0, 2.25, 1.6, 1.4)]
JOINED = "same_net: the read lists pads {} as one net, but the pin table does not give them one name: not used, " \
         "so those pads may not overlap"


def _holes(*holes):
    """Unnumbered NPTH holes (x, y, d) to add to _pads' text."""
    return "".join(f'  (pad "" np_thru_hole circle (at {x} {y}) (size {d} {d}) (drill {d}) (layers "*.Cu" "*.Mask"))\n'
                   for x, y, d in holes)


def test_the_reads_joined_pads_are_its_same_net_and_its_set_aside_groups():
    assert L.read_joins({"needs_review": [JOINED.format("1,2; 3,4")]}) == [["1", "2"], ["3", "4"]]
    assert L.read_joins({"spec": {"same_net": [["1", "3"], [2, 4], ["5"]]}}) == [["1", "3"], ["2", "4"]]
    assert L.read_joins({"needs_review": ["same_net: pads 1,2 overlap"], "spec": {}}) == []
    assert L.read_joins({}) == []


def test_kicads_repeated_numbers_must_join_the_reads_joined_pads():
    built, kicad = _pads(*B3FS_READ), _pads(*B3FS_KICAD)
    assert L.lands_agree(built, kicad) == (False, "other pad numbers")
    ok, how = L.grouped_lands_agree(built, kicad, [["1", "2"], ["3", "4"]])
    assert ok and "join the read's joined pads 1,2; 3,4" in how, how
    # a tact switch read whose same_net pairs the wrong pads, or says nothing, or one pair only
    for groups in ([["1", "3"], ["2", "4"]], [["1", "4"], ["2", "3"]], [], [["1", "2"]], [["1", "2", "3", "4"]]):
        assert not L.grouped_lands_agree(built, kicad, groups)[0], groups
    # groups naming a pad the land lacks, or one pad twice
    assert not L.grouped_lands_agree(built, kicad, [["1", "2"], ["3", "5"]])[0]
    assert not L.grouped_lands_agree(built, kicad, [["1", "2"], ["2", "3"]])[0]
    # one pad moved 0.5 mm, one pad 0.4 mm bigger, one pad missing; 0.05 mm is within the tolerance
    moved = [("1", -4.5, -2.25, 1.6, 1.4)] + B3FS_READ[1:]
    bigger = [("1", -4.0, -2.25, 2.0, 1.4)] + B3FS_READ[1:]
    for read in (moved, bigger, B3FS_READ[:3]):
        assert not L.grouped_lands_agree(_pads(*read), kicad, [["1", "2"], ["3", "4"]])[0], read
    near = [("1", -4.05, -2.25, 1.65, 1.4)] + B3FS_READ[1:]
    assert L.grouped_lands_agree(_pads(*near), kicad, [["1", "2"], ["3", "4"]])[0]
    # a KiCad land with no repeated number is lands_agree's alone (even the read's own land, nothing joined)
    assert not L.grouped_lands_agree(built, _pads(*B3FS_READ), [["1", "2"], ["3", "4"]])[0]
    ok, why = L.grouped_lands_agree(built, built, [])
    assert not ok and "repeated pad numbers" in why, why
    # the read numbering two pads alike is not a read numbered pad by pad
    assert not L.grouped_lands_agree(_pads(*B3FS_KICAD), kicad, [["1", "2"]])[0]


def test_a_square_land_that_fits_turned_both_ways_checks_nothing():
    """Four pads on a square: turned 90 degrees the copper fits again, but KiCad's numbers then join the other pairs,
    so which pads the land joins is not settled by the copper."""
    sq_kicad = [("1", -3.0, -3.0, 1.5, 1.5), ("1", 3.0, -3.0, 1.5, 1.5), ("2", -3.0, 3.0, 1.5, 1.5),
                ("2", 3.0, 3.0, 1.5, 1.5)]
    sq_read = [("1", -3.0, -3.0, 1.5, 1.5), ("2", 3.0, -3.0, 1.5, 1.5), ("3", -3.0, 3.0, 1.5, 1.5),
               ("4", 3.0, 3.0, 1.5, 1.5)]
    ok, why = L.grouped_lands_agree(_pads(*sq_read), _pads(*sq_kicad), [["1", "2"], ["3", "4"]])
    assert not ok and "join other pads" in why


def test_unnumbered_holes_must_match_holes():
    """Panasonic EVQ-PUL: four numbered pads (KiCad 1, 1, 2, 2 across the part) and two unnumbered holes."""
    kicad = _pads(("1", -2.625, -0.85, 1.55, 1.0), ("1", 2.625, -0.85, 1.55, 1.0), ("2", -2.625, 0.85, 1.55, 1.0),
                  ("2", 2.625, 0.85, 1.55, 1.0))
    kicad = kicad[:-2] + _holes((0, -1.375, 0.75), (0, 1.375, 0.75)) + ")\n"
    read = _pads(("3", -2.625, -0.85, 1.55, 1.0), ("4", -2.625, 0.85, 1.55, 1.0), ("1", 2.625, -0.85, 1.55, 1.0),
                 ("2", 2.625, 0.85, 1.55, 1.0))
    with_holes = read[:-2] + _holes((0, -1.375, 0.75), (0, 1.375, 0.75)) + ")\n"
    ok, how = L.grouped_lands_agree(with_holes, kicad, [["1", "3"], ["2", "4"]])
    assert ok, how
    assert not L.grouped_lands_agree(with_holes, kicad, [["1", "2"], ["3", "4"]])[0]
    assert not L.grouped_lands_agree(read, kicad, [["1", "3"], ["2", "4"]])[0]                    # holes left out
    moved = read[:-2] + _holes((0, -1.375, 0.75), (0.5, 1.375, 0.75)) + ")\n"
    assert not L.grouped_lands_agree(moved, kicad, [["1", "3"], ["2", "4"]])[0]


@lite
def test_a_tact_switch_read_is_confirmed_by_kicads_series_land_with_its_joined_pads(tmp_path, monkeypatch):
    kw = dict(mpn="B3FS-1000P", maker="Omron", desc=SWITCH)
    res, st = _run(tmp_path, monkeypatch, _pads(*B3FS_READ), {B3FS: _pads(*B3FS_KICAD)},
                   review=[JOINED.format("1,2; 3,4")], **kw)
    assert res["cross_check"]["status"] == "agreed", st["tried"]
    assert "join the read's joined pads 1,2; 3,4" in res["cross_check"]["checks"][-1]["how"]
    res, st = _run(tmp_path, monkeypatch, _pads(*B3FS_READ), {B3FS: _pads(*B3FS_KICAD)},
                   spec={"same_net": [["1", "2"], ["3", "4"]]}, **kw)
    assert res["cross_check"]["status"] == "agreed", st["tried"]
    # the wrong pairs, no pairs, or a pad 0.5 mm out: not confirmed
    for review, read in (([JOINED.format("1,3; 2,4")], B3FS_READ), ([], B3FS_READ),
                         ([JOINED.format("1,2; 3,4")], [("1", -4.5, -2.25, 1.6, 1.4)] + B3FS_READ[1:])):
        res, st = _run(tmp_path, monkeypatch, _pads(*read), {B3FS: _pads(*B3FS_KICAD)}, review=review, **kw)
        assert res["cross_check"]["status"] == "self-checked", (review, read, st["tried"])


def _mod(pads=(), tht=(), holes=()):
    """A .kicad_mod: SMD pads (num, x, y, w, h), through-hole pads (num, x, y, w, h, drill) where drill is a number
    (round hole) or (w, h) (a slot), and unnumbered NPTH holes (x, y, d)."""
    def drill(d):
        return f"(drill oval {d[0]} {d[1]})" if isinstance(d, tuple) else f"(drill {d})"
    return ('(footprint "X" (layer "F.Cu")\n' + _yard([p[1:3] for p in [*pads, *tht]] or [(0, 0)]) + "".join(
        f'  (pad "{n}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu" "F.Paste" "F.Mask"))\n'
        for n, x, y, w, h in pads) + "".join(
        f'  (pad "{n}" thru_hole {"oval" if isinstance(d, tuple) else "circle"} (at {x} {y}) (size {w} {h}) '
        f'{drill(d)} (layers "*.Cu" "*.Mask"))\n' for n, x, y, w, h, d in tht) + _holes(*holes) + ")\n")


# A KiCad land that numbers its contacts once each and its shell / mounting pads alike (MP, MP; SH x4): the read's
# contacts keep their numbers (only the pads KiCad numbers alike are compared as the read's joined group), so a read
# counted from the wrong end, mirrored, or with one pair swapped is never KiCad's land (review C, finding 1).
FFC = "Connector_FFC-FPC:Amphenol_F32Q-1A7x1-11010_1x10-1MP_P0.5mm_Horizontal"
FFC_KICAD = [(str(i), round(-2.25 + 0.5 * (i - 1), 2), -2.9, 0.3, 1.1) for i in range(1, 11)] + \
    [("MP", -4.5, -1.775, 2.1, 1.95), ("MP", 4.5, -1.775, 2.1, 1.95)]
FFC_TABS = [("11",) + FFC_KICAD[10][1:], ("12",) + FFC_KICAD[11][1:]]
FFC_KW = dict(mpn="F32Q-1A7H1-11010", maker="Amphenol", desc="CONN FFC BOTTOM 10POS 0.5MM R/A", folder=CONN,
              review=[JOINED.format("11,12")], pins=[(str(i), str(i)) for i in range(1, 13)])
USBC = "Connector_USB:USB_C_Receptacle_G-Switch_GT-USB-7051x"
USBC_TOP = ["A1", "A4", "A5", "A6", "A7", "A8", "A9", "A12"]
USBC_SMD = [(n, round(-2.78 + 0.79 * i, 2), -0.76, 0.3, 1.0) for i, n in enumerate(USBC_TOP)] + \
    [(n, round(2.75 - 0.79 * i, 2), 0.76, 0.3, 1.0) for i, n in enumerate(["B1", "B4", "B5", "B6", "B7", "B8", "B9",
                                                                          "B12"])]
USBC_SH = [(x, y) for x in (-2.4, 2.4) for y in (-2.15, 2.15)]
USBC_HOLES = [(-3.75, 0, 0.66), (3.75, 0, 0.66)]
USBC_KW = dict(mpn="GT-USB-7051A", maker="G-Switch", desc="CONN RCPT USB2.0 TYPEC 16POS SMD R/A",
               spec={"same_net": [["S1", "S2", "S3", "S4"]]})
JSTSH = "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal"
JSTSH_KICAD = [(str(i), -2.5 + i, -2.0, 0.6, 1.55) for i in range(1, 5)] + \
    [("MP", -2.8, 1.875, 1.2, 1.8), ("MP", 2.8, 1.875, 1.2, 1.8)]
JSTSH_KW = dict(mpn="SM04B-SRSS-TB(LF)(SN)", maker="JST", desc="CONN HEADER SMD R/A 4POS 1MM", folder=CONN,
                review=[JOINED.format("5,6")], pins=[(str(i), str(i)) for i in range(1, 7)])


def _usbc(numbers=None, sh=("SH",) * 4, drill=0.7):
    rename = numbers or {}
    return _mod([(rename.get(n, n),) + tuple(p) for n, *p in USBC_SMD],
                [(s, x, y, 1.1, 1.1, drill) for s, (x, y) in zip(sh, USBC_SH)], USBC_HOLES)


def test_a_numbered_pad_never_pairs_with_an_unnumbered_hole():
    """KiCad's 1, 1, 2, 2 and a hole in the middle; the read puts its pad 2 where KiCad's hole is and a hole where
    KiCad's pad 1 is (copper and holes alike): the copper fits, but a numbered pad is no unnumbered hole."""
    at = {"A": (0, 0), "B": (4, 0), "C": (0, 3), "D": (4, 3), "H": (2, 1.5)}
    kicad = _mod(tht=[(n, *at[k], 1.2, 1.2, 1.2) for n, k in (("1", "A"), ("1", "B"), ("2", "C"), ("2", "D"))]) \
        .replace(")\n)\n", ")\n  " + '(pad "" np_thru_hole circle (at 2 1.5) (size 1.2 1.2) (drill 1.2) (layers "*.Cu"))\n)\n')
    read = _mod(tht=[(n, *at[k], 1.2, 1.2, 1.2) for n, k in (("1", "A"), ("2", "H"), ("3", "C"), ("4", "D"))]) \
        .replace(")\n)\n", ")\n  " + '(pad "" np_thru_hole circle (at 4 0) (size 1.2 1.2) (drill 1.2) (layers "*.Cu"))\n)\n')
    ok, why = L.grouped_lands_agree(read, kicad, [["3", "4"]])
    assert not ok, why


def test_kicads_once_numbered_pads_keep_their_numbers_beside_a_repeated_one():
    kicad = _pads(*FFC_KICAD)
    right = _pads(*FFC_KICAD[:10], *FFC_TABS)
    ok, how = L.grouped_lands_agree(right, kicad, [["11", "12"]])
    assert ok and "join the read's joined pads 11,12" in how, how
    wrong_end = _pads(*[(str(11 - int(n)),) + tuple(p) for n, *p in FFC_KICAD[:10]], *FFC_TABS)
    one_pair = _pads(*[({"4": "5", "5": "4"}.get(n, n),) + tuple(p) for n, *p in FFC_KICAD[:10]], *FFC_TABS)
    for read in (wrong_end, one_pair):
        ok, why = L.grouped_lands_agree(read, kicad, [["11", "12"]])
        assert not ok and "numbers" in why, why
    # a read numbering a contact with KiCad's repeated number: not a contact KiCad numbers once
    tab_as_one = _pads(("MP",) + FFC_KICAD[0][1:], *FFC_KICAD[1:10], ("1",) + FFC_KICAD[10][1:], FFC_TABS[1])
    assert not L.grouped_lands_agree(tab_as_one, kicad, [["1", "12"]])[0]
    # the shell numbered S1..S4 and joined: the USB-C contacts keep KiCad's names
    assert L.grouped_lands_agree(_usbc(sh=("S1", "S2", "S3", "S4")), _usbc(), [["S1", "S2", "S3", "S4"]])[0]


@lite
def test_a_contact_numbering_kicad_disagrees_with_is_never_released_on_a_shell_group(tmp_path, monkeypatch):
    """At the release gate (series land check, then read_confirmed with the plain connector's symbol, switched on)."""
    monkeypatch.setattr(L, "PLAIN_SYMBOL_RELEASE", True)
    sheet = _pdf("F32Q series FFC connector, 0.5 mm pitch, 10 positions")
    right = _pads(*FFC_KICAD[:10], *FFC_TABS)
    checked, status, tried = _gate(tmp_path, monkeypatch, right, {FFC: _pads(*FFC_KICAD)}, got=("footprint", "symbol"),
                                   pdf=sheet, **FFC_KW)
    assert checked and status == "agreed", tried                            # the control: KiCad's own numbers
    # an FFC read counted from the wrong end (contact 1 at the other side), tabs 11, 12 joined
    wrong_end = _pads(*[(str(11 - int(n)),) + tuple(p) for n, *p in FFC_KICAD[:10]], *FFC_TABS)
    checked, status, tried = _gate(tmp_path, monkeypatch, wrong_end, {FFC: _pads(*FFC_KICAD)},
                                   got=("footprint", "symbol"), pdf=sheet, **FFC_KW)
    assert not checked and status == "self-checked", tried
    # a USB-C land mirrored (CC1 <-> SBU1, D+ <-> D- ...), the shell S1..S4 one net
    mirror = {"A1": "A12", "A4": "A9", "A5": "A8", "A6": "A7", "A7": "A6", "A8": "A5", "A9": "A4", "A12": "A1",
              "B1": "B12", "B4": "B9", "B5": "B8", "B6": "B7", "B7": "B6", "B8": "B5", "B9": "B4", "B12": "B1"}
    sh = ("S1", "S2", "S3", "S4")
    checked, status, tried = _gate(tmp_path, monkeypatch, _usbc(sh=sh), {USBC: _usbc()}, **USBC_KW)
    assert checked and status == "agreed", tried                            # the control
    checked, status, tried = _gate(tmp_path, monkeypatch, _usbc(mirror, sh=sh), {USBC: _usbc()}, **USBC_KW)
    assert not checked and status == "self-checked", tried
    # a JST SH header with contacts 2 and 3 swapped, its two mounting pads 5, 6 joined
    jst = lambda swap: _pads(*[(swap.get(n, n),) + tuple(p) for n, *p in JSTSH_KICAD[:4]],
                             ("5",) + JSTSH_KICAD[4][1:], ("6",) + JSTSH_KICAD[5][1:])
    checked, status, tried = _gate(tmp_path, monkeypatch, jst({}), {JSTSH: _pads(*JSTSH_KICAD)},
                                   got=("footprint", "symbol"), pdf=sheet, **JSTSH_KW)
    assert checked and status == "agreed", tried                            # the control
    checked, status, tried = _gate(tmp_path, monkeypatch, jst({"2": "3", "3": "2"}), {JSTSH: _pads(*JSTSH_KICAD)},
                                   got=("footprint", "symbol"), pdf=sheet, **JSTSH_KW)
    assert not checked and status == "self-checked", tried


# The series check compares the holes too (review C, finding 2): a hole on both or on neither, the drill within 0.2 mm,
# a slot by both its sizes. The other callers of lands_agree (same_copper, measured_land, kicad_land_confirmed: KiCad's
# land against KiCad's, or KiCad's chosen land, whose holes are what gets built) keep comparing the copper only.
G5V1 = "Relay_THT:Relay_SPDT_Omron_G5V-1"
G5V1_AT = [("1", 0.0, 0.0), ("2", 0.0, 2.54), ("5", 0.0, 10.16), ("6", 5.08, 10.16), ("9", 5.08, 2.54),
           ("10", 5.08, 0.0)]
G5V1_KW = dict(mpn="G5V-1-DC5", maker="Omron", desc="Low Signal Relays - PCB ThruHole SPDT 5VDC",
               folder="Components/Relays")


def _g5v1(drill=1.0):
    return _mod(tht=[(n, x, y, 2.0, 2.0, drill) for n, x, y in G5V1_AT])


def test_the_series_check_compares_each_pads_hole():
    kicad = _g5v1()
    assert L.lands_agree(_g5v1(1.0), kicad, holes=True)[0]
    assert L.lands_agree(_g5v1(1.1), kicad, holes=True)[0]                     # 0.1 mm: within 0.2
    for drill in (0.5, 0.7, 1.35, 2.0):                                          # the pin's width for the hole ...
        ok, why = L.lands_agree(_g5v1(drill), kicad, holes=True)
        assert not ok and "hole" in why, (drill, why)
        assert L.lands_agree(_g5v1(drill), kicad)[0]                             # copper only: today's other callers
    smd = _mod([(n, x, y, 2.0, 2.0) for n, x, y in G5V1_AT])                     # no holes at all, the same copper
    ok, why = L.lands_agree(smd, kicad, holes=True)
    assert not ok and "hole" in why, why
    assert not L.lands_agree(kicad, smd, holes=True)[0]
    assert L.lands_agree(smd, _mod([(n, x, y, 2.0, 2.0) for n, x, y in G5V1_AT]), holes=True)[0]   # SMD on both
    # a hole within the drill tolerance of none (0.15 mm) is still a hole the other land lacks
    assert not L.lands_agree(_g5v1(0.15), smd, holes=True)[0] and not L.lands_agree(smd, _g5v1(0.15), holes=True)[0]
    assert not L.same_hole((0.15, 0.15), (0.0, 0.0)) and L.same_hole((0.15, 0.15), (0.3, 0.3))
    # one hole of six wrong; the land turned 90 degrees keeps its holes
    one = _mod(tht=[(n, x, y, 2.0, 2.0, 0.6 if n == "9" else 1.0) for n, x, y in G5V1_AT])
    assert not L.lands_agree(one, kicad, holes=True)[0]
    turned = _mod(tht=[(n, -y, x, 2.0, 2.0, 1.0) for n, x, y in G5V1_AT])
    assert L.lands_agree(turned, kicad, holes=True)[0]


def test_a_hole_exactly_the_tolerance_off_is_judged_alike_whatever_its_size():
    """Second review C, LOW 7: abs(a - b) <= 0.2 on floats agreed for 0.8 / 1.0 and refused 0.6 / 0.8 (binary
    rounding): exactly LAND_DRILL_TOL off is within it for every size, a hundredth more is not."""
    for k10 in range(6, 31):
        kicad = k10 / 10
        for read in (round(kicad - 0.2, 2), round(kicad + 0.2, 2)):
            assert L.same_hole((kicad, kicad), (read, read)) and L.same_hole((read, read), (kicad, kicad)), (read, kicad)
            assert L.same_hole((kicad, kicad + 0.5), (read, kicad + 0.5)), (read, kicad)       # a slot's width
        for read in (round(kicad - 0.21, 2), round(kicad + 0.21, 2)):
            assert not L.same_hole((kicad, kicad), (read, read)), (read, kicad)
            assert not L.same_hole((kicad + 0.5, kicad), (kicad + 0.5, read)), (read, kicad)  # a slot's height


def test_a_slot_is_compared_by_both_its_sizes_and_turns_with_the_land():
    kicad = _mod(tht=[("1", 0, 0, 1.6, 2.4, (0.8, 1.6)), ("2", 5.0, 0, 1.6, 2.4, (0.8, 1.6))])
    same = _mod(tht=[("1", 0, 0, 1.6, 2.4, (0.9, 1.7)), ("2", 5.0, 0, 1.6, 2.4, (0.9, 1.7))])
    assert L.lands_agree(same, kicad, holes=True)[0]
    round_ = _mod(tht=[("1", 0, 0, 1.6, 2.4, 1.6), ("2", 5.0, 0, 1.6, 2.4, 1.6)])          # a round hole for the slot
    across = _mod(tht=[("1", 0, 0, 1.6, 2.4, (1.6, 0.8)), ("2", 5.0, 0, 1.6, 2.4, (1.6, 0.8))])   # the slot across
    short = _mod(tht=[("1", 0, 0, 1.6, 2.4, (0.8, 1.1)), ("2", 5.0, 0, 1.6, 2.4, (0.8, 1.1))])    # 0.5 mm shorter
    for read in (round_, across, short):
        assert not L.lands_agree(read, kicad, holes=True)[0], read
    turned = _mod(tht=[("1", 0, 0, 2.4, 1.6, (1.6, 0.8)), ("2", 0, 5.0, 2.4, 1.6, (1.6, 0.8))])  # the land turned 90
    assert L.lands_agree(turned, kicad, holes=True)[0]
    # a pad drawn upright and turned 90 degrees by its own (at x y 90): its slot lies across on the board, as KiCad's
    upright = _mod(tht=[("1", 0, 0, 1.6, 2.4, (0.8, 1.6)), ("2", 5.0, 0, 1.6, 2.4, (0.8, 1.6))])
    by_angle = upright.replace("(at 0 0)", "(at 0 0 90)").replace("(at 5.0 0)", "(at 5.0 0 90)")
    across = _mod(tht=[("1", 0, 0, 2.4, 1.6, (1.6, 0.8)), ("2", 5.0, 0, 2.4, 1.6, (1.6, 0.8))])
    assert by_angle != upright and L.land_holes(by_angle)[0][6:] == [1.6, 0.8]
    assert L.lands_agree(by_angle, across, holes=True)[0]
    assert not L.lands_agree(upright, across, holes=True)[0]


def test_unnumbered_holes_are_compared_by_their_drill():
    kicad = _pads(*SG210)[:-2] + _holes((0, -2.0, 1.0), (0, 2.0, 1.0)) + ")\n"
    assert L.lands_agree(_pads(*SG210)[:-2] + _holes((0, -2.0, 1.1), (0, 2.0, 1.1)) + ")\n", kicad, holes=True)[0]
    wrong = _pads(*SG210)[:-2] + _holes((0, -2.0, 1.0), (0, 2.0, 1.5)) + ")\n"
    assert not L.lands_agree(wrong, kicad, holes=True)[0]


def test_kicads_repeated_numbers_land_compares_the_holes_too():
    """A through-hole tact switch (KiCad's SW_PUSH_6mm: 1, 1, 2, 2 with 1.1 mm holes)."""
    at = [(0.0, 0.0), (6.5, 0.0), (0.0, 4.5), (6.5, 4.5)]
    kicad = _mod(tht=[(n, x, y, 2.0, 2.0, 1.1) for n, (x, y) in zip("1122", at)])
    read = lambda d: _mod(tht=[(n, x, y, 2.0, 2.0, d) for n, (x, y) in zip("1234", at)])
    assert L.grouped_lands_agree(read(1.1), kicad, [["1", "2"], ["3", "4"]])[0]
    for d in (0.6, 1.6):
        assert not L.grouped_lands_agree(read(d), kicad, [["1", "2"], ["3", "4"]])[0], d
    smd = _pads(*[(n, x, y, 2.0, 2.0) for n, (x, y) in zip("1234", at)])
    assert not L.grouped_lands_agree(smd, kicad, [["1", "2"], ["3", "4"]])[0]
    assert not L.read_land_agrees(read(0.6), kicad, [["1", "2"], ["3", "4"]])[0]


# Each pad of the other land is taken once (second review C, HIGH 1): a read land whose pad of a repeated number lies
# on (or beside) its twin, its own place empty, is not KiCad's land, though every read pad has a KiCad pad of its number
# within the tolerance.
def test_each_pad_of_the_other_land_is_taken_once():
    kicad = _pads(*B3FS_KICAD)
    p1 = B3FS_KICAD[0]
    for twin in ((p1[0], p1[1] + 0.1, p1[2], p1[3], p1[4]),             # 0.1 mm beside the first pad 1
                 (p1[0], p1[1], p1[2], p1[3] + 0.05, p1[4])):            # on its place, 0.05 mm wider
        read = _pads(p1, twin, *B3FS_KICAD[2:])
        for holes in (False, True):
            assert not L.lands_agree(read, kicad, holes=holes)[0], (twin, holes)
            assert not L.lands_agree(kicad, read, holes=holes)[0], (twin, holes)
        assert not L.read_land_agrees(read, kicad, [["1", "2"], ["3", "4"]])[0]
    assert L.lands_agree(kicad, kicad)[0] and L.lands_agree(kicad, kicad, holes=True)[0]          # the control
    # a pad drawn twice at one place: each copy pairs with a copy of its own, so the land still agrees with itself;
    # a read with a third pad 1 on that place and none at its own is not that land
    twice = [("1", 0, 0, 1.0, 1.0), ("1", 0, 0, 1.0, 1.0), ("1", 3.0, 0, 1.0, 1.0), ("2", 6.0, 0, 1.0, 1.0)]
    assert L.lands_agree(_pads(*twice), _pads(*twice))[0] and L.lands_agree(_pads(*twice), _pads(*twice), holes=True)[0]
    third = twice[:2] + [("1", 0.1, 0, 1.0, 1.0), twice[3]]
    assert not L.lands_agree(_pads(*third), _pads(*twice))[0] and not L.lands_agree(_pads(*twice), _pads(*third))[0]


@lite
def test_a_read_with_a_pad_on_its_twins_place_is_never_released_on_kicads_series_land(tmp_path, monkeypatch):
    """At the release gate: a read numbering the tact switch as KiCad does (1, 1, 2, 2), one pad 1 drawn beside the
    other and none at its own corner."""
    kw = dict(mpn="B3FS-1000P", maker="Omron", desc=SWITCH, folder="Components/Switches")
    checked, status, tried = _gate(tmp_path, monkeypatch, _pads(*B3FS_KICAD), {B3FS: _pads(*B3FS_KICAD)}, **kw)
    assert checked and status == "agreed", tried                             # the control: KiCad's own land
    p1 = B3FS_KICAD[0]
    for twin in ((p1[0], p1[1] + 0.1, p1[2], p1[3], p1[4]), (p1[0], p1[1], p1[2], p1[3] + 0.05, p1[4])):
        built = _pads(p1, twin, *B3FS_KICAD[2:])
        checked, status, tried = _gate(tmp_path, monkeypatch, built, {B3FS: _pads(*B3FS_KICAD)}, **kw)
        assert not checked and status == "self-checked", (twin, tried)


@lite
def test_a_through_hole_read_with_other_holes_is_never_released_on_kicads_series_land(tmp_path, monkeypatch):
    checked, status, tried = _gate(tmp_path, monkeypatch, _g5v1(), {G5V1: _g5v1()}, **G5V1_KW)
    assert checked and status == "agreed", tried                             # the control: KiCad's own holes
    smd = _mod([(n, x, y, 2.0, 2.0) for n, x, y in G5V1_AT])
    for built in (_g5v1(0.5), smd):
        checked, status, tried = _gate(tmp_path, monkeypatch, built, {G5V1: _g5v1()}, **G5V1_KW)
        assert not checked and status == "self-checked", tried


# 5. A series land drawn with no centre pad (K4 R5): DigiKey's case says 'Exposed Pad', KiCad drew the land for the
#    part's own series without it (the maker says no copper under the die pad). The same package only for the part's
#    own series, the same family / count / body, and a symbol with no pad pin.
SHT4X = "Sensor_Humidity:Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad"
SHT_PINS = [("1", "SDA"), ("2", "SCL"), ("3", "VDD"), ("4", "VSS")]
DFN_NAMES = ["Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad", "DFN-4-1EP_2x2mm_P1mm_EP0.7x1.6mm"]


def test_the_series_own_land_with_no_centre_pad_is_the_exposed_pad_case():
    args = ("4-WDFN Exposed Pad", "4-DFN (1.5x1.5)", SHT4X)
    assert L.no_centre_pad_land("SHT40-AD1B-R2", *args, SHT_PINS, DFN_NAMES)
    assert L.no_centre_pad_land("SHT45-AD1B-R2", *args, SHT_PINS, DFN_NAMES)


def test_no_centre_pad_needs_the_parts_own_series_package_and_a_padless_symbol():
    case, device = "4-WDFN Exposed Pad", "4-DFN (1.5x1.5)"
    for mpn in ("SHT401", "SHT4-AD1B", "SHT31-DIS-B", "STS40-AD1B-R2", ""):         # not the SHT4x series
        assert not L.no_centre_pad_land(mpn, case, device, SHT4X, SHT_PINS, DFN_NAMES), mpn
    for c, d in (("4-WDFN", device), ("6-WDFN Exposed Pad", "6-DFN (1.5x1.5)"), (case, "4-DFN (2x2)"),
                 ("4-UFQFN Exposed Pad", "4-QFN (1.5x1.5)"), (case, "")):
        assert not L.no_centre_pad_land("SHT40-AD1B-R2", c, d, SHT4X, SHT_PINS, DFN_NAMES), (c, d)
    for pins in (SHT_PINS + [("5", "EP")], SHT_PINS[:3] + [("4", "EPAD")], SHT_PINS[:3] + [("4", "VSS/PAD")],
                 SHT_PINS[:3], SHT_PINS[:3] + [("5", "VSS")], []):
        assert not L.no_centre_pad_land("SHT40-AD1B-R2", case, device, SHT4X, pins, DFN_NAMES), pins
    for land in ("Sensor_Humidity:Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x",        # not a no-centre-pad land
                 "Package_DFN_QFN:DFN-4_1.5x1.5mm_P0.8mm_NoCentralPad"):           # no series named
        assert not L.no_centre_pad_land("SHT40-AD1B-R2", case, device, land, SHT_PINS, DFN_NAMES), land
    # another land of that family, count and body with another pitch: the case does not tell them apart
    other = DFN_NAMES + ["DFN-4_1.5x1.5mm_P0.65mm"]
    assert not L.no_centre_pad_land("SHT40-AD1B-R2", case, device, SHT4X, SHT_PINS, other)


# 6. Smaller ones. A 32.768 kHz crystal named after its series' land is that land as an MHz one is (S3).
def test_a_khz_crystal_is_named_after_its_series_land_as_an_mhz_one_is():
    X = "Crystal:Crystal_SMD_Abracon_ABS25-4Pin_8.0x3.8mm"
    assert L.land_named_after(X, "ABS25-32.768KHZ-T", None, case="4-SOJ, 5.50mm pitch")
    assert L.land_named_after(X, "ABS25-32.768KHZ-T", None, case="4-SMD")
    assert not L.land_named_after(X, "ABS25-32.768KHZ-T", None, case="2-SMD, No Lead")     # another pad count
    assert not L.land_named_after(X, "ABS25-32.768KHZ-T", None)                            # pad count unconfirmed
    assert not L.land_named_after(X, "ABS25A-32.768KHZ-T", None, case="4-SOJ, 5.50mm pitch")   # another series
    assert not L.land_named_after(X, "ABS25-32.768KHZ-T", "L", case="4-SOJ, 5.50mm pitch")
    assert not L.land_named_after(X, "ABS25-32.768HZ-T", None, case="4-SOJ, 5.50mm pitch")     # no unit read
    assert not L.land_named_after(X, "ABS25-32.768KHZ-T-XTRA-LONG-CODE", None, case="4-SOJ, 5.50mm pitch")


# A memory card socket on KiCad's own Connector_Card land (S5 CARD-CONTACTS): the one KiCad card symbol whose
# footprint filter names the land and whose pins are exactly the land's pads; only a symbol with the card's own
# contacts and the shield: a card detect, write protect or switch pin waits for the part's own PDF (the makers number
# those contacts their own ways).
CARD = "kicad:Connector_Card:microSD_HC_Molex_47219-2001"
MICROSD = {"1": "DAT2", "2": "DAT3/CD", "3": "CMD", "4": "VDD", "5": "CLK", "6": "VSS", "7": "DAT0", "8": "DAT1",
           "SH": "SHIELD"}
CARD_PADS = set(MICROSD)
SD = {"1": "CD/DAT3", "2": "CMD", "3": "VSS", "4": "VDD", "5": "CLK", "6": "VSS", "7": "DAT0", "8": "DAT1", "9": "DAT2",
      "SH": "SHELL"}
SIM = {"C1": "VCC", "C2": "RST", "C3": "CLK", "C5": "GND", "C6": "VPP", "C7": "I/O", "SH": "SH"}
CARD_SYMS = {  # name -> (footprint filter, {pin: name}), as KiCad's Connector library has them
    "Micro_SD_Card": ("microSD*", MICROSD),
    "Micro_SD_Card_Det1": ("microSD*", dict(MICROSD, **{"9": "DET"})),
    "Micro_SD_Card_Det2": ("microSD*", dict(MICROSD, **{"9": "DET_B", "10": "DET_A"})),
    "Micro_SD_Card_Det_Hirose_DM3AT": ("Hirose*DM3AT*", dict(MICROSD, **{"9": "DET_B", "10": "DET_A"})),
    "SD_Card_Receptacle": ("SD*", dict(SD, **{"10": "CARD_DETECT", "11": "WRITE_PROTECT"})),
    "SD_Card_Device": ("SD*Device*", SD),
    "JAE_SIM_Card_SF72S006": ("JAE*SIM*Card*SF72S006*", dict(SIM, C6="VPP/SWP", CSW="CSW", DSW="DSW")),
    "SIM_Card_Shielded": ("*SIM*Card*Holder*", SIM),
    "USB_A": ("USB*", {"1": "VBUS", "2": "D-", "3": "D+", "4": "GND", "5": "Shield"}),
}


class CardStub:
    http = None

    def __init__(self, syms=CARD_SYMS):
        k = L.KiCadLibrary.__new__(L.KiCadLibrary)
        k.symbols, k.footprints = {n: ["Connector"] for n in syms}, {}
        self._k, self.syms = k, syms

    def kicad(self):
        return self._k


def _card_kicad(monkeypatch, syms=CARD_SYMS, asked=None):
    monkeypatch.setattr(L.K, "load_symbol", lambda ref, http: (asked.append(ref) if asked is not None else None,
                                                                ([ref.split(":")[1]], None))[1])
    monkeypatch.setattr(L.K, "convert_symbol", lambda chain, *a, **k: {
        "prims": [("pin", {"num": p, "name": nm}) for p, nm in sorted(syms[chain[0]][1].items())]})
    monkeypatch.setattr(L.K, "_props", lambda chain: {"ki_fp_filters": syms[chain[0]][0]})


@lite
def test_a_card_socket_on_kicads_card_land_gets_the_one_card_symbol_drawn_for_it(monkeypatch):
    asked = []
    _card_kicad(monkeypatch, asked=asked)
    got = L.Run.land_symbol(CardStub(), {}, CARD, set(CARD_PADS), "J73", "MICRO SD CARD CONN")
    assert got and got[0] == "Connector:Micro_SD_Card", got
    assert "USB_A" not in " ".join(asked)                          # only the card symbols are looked at
    # the card's own contacts and its shield only: a full-size SD land, a shielded SIM holder
    got = L.Run.land_symbol(CardStub(), {}, "kicad:Connector_Card:SD_Card_Device_Wide", set(SD), "J2", "")
    assert got and got[0] == "Connector:SD_Card_Device", got
    got = L.Run.land_symbol(CardStub(), {}, "kicad:Connector_Card:SIM_Card_Holder_X", set(SIM), "J3", "")
    assert got and got[0] == "Connector:SIM_Card_Shielded", got


@lite
def test_a_socket_listed_for_another_card_gets_no_card_symbol(monkeypatch):
    """Stress test 2026-12-22: a SIM socket (Molex 475532001) whose BOM line named a microSD land was released as a
    microSD socket."""
    _card_kicad(monkeypatch)
    S = lambda land, pads, desc: L.Run.land_symbol(CardStub(), {}, land, set(pads), "J73", desc)
    for desc in ("CONN SIM CARD 6POS R/A SMD", "Nano-SIM socket", "CONN SD CARD PUSH-PUSH", "COMPACT FLASH HEADER", "CONN SIMCARD 6POS",
                 "SDCARD SOCKET", "MINISD CONN", "MEMORY STICK CONN", "CARD CONNECTOR 8POS"):
        assert S(CARD, CARD_PADS, desc) is None, desc
    for desc in ("CONN MICRO SD CARD R/A", "microSDHC socket", "TF card socket", "CONN SIM/MICRO SD COMBO", "MICROSD_CARD"):
        assert S(CARD, CARD_PADS, desc)[0] == "Connector:Micro_SD_Card", desc
    assert S("kicad:Connector_Card:SD_Card_Device_Wide", SD, "MICRO SD CARD CONN") is None


@lite
def test_a_card_symbol_with_detect_protect_or_switch_pins_waits_for_the_parts_own_pdf(monkeypatch):
    """KiCad's SD_Card_Receptacle (10 CARD_DETECT, 11 WRITE_PROTECT, drawn after one maker's part) fits several makers'
    lands by its pad set; whether a maker numbers its switch contacts so is in that maker's PDF, not in KiCad."""
    _card_kicad(monkeypatch)
    S = lambda land, pads: L.Run.land_symbol(CardStub(), {}, land, set(pads), "J73", "")
    assert S(CARD, CARD_PADS | {"9"}) is None                                     # Micro_SD_Card_Det1: DET
    assert S(CARD, CARD_PADS | {"9", "10"}) is None                               # Det2: DET_A, DET_B
    assert S("kicad:Connector_Card:SD_Kyocera_145638009211859+", set(SD) | {"10", "11"}) is None   # CD, WP
    assert S("kicad:Connector_Card:JAE_SIM_Card_SF72S006", set(SIM) | {"CSW", "DSW"}) is None       # switch pins
    assert L.card_extra_pin("DET") and L.card_extra_pin("CARD_DETECT") and L.card_extra_pin("WRITE_PROTECT")
    assert L.card_extra_pin("CSW") and L.card_extra_pin("~{CD}") and L.card_extra_pin("WP")
    for name in ("DAT3/CD", "CD/DAT3", "SHIELD", "SH", "VSS", "CLK"):
        assert not L.card_extra_pin(name), name


@lite
def test_a_card_symbol_is_given_only_when_every_pin_is_a_card_contact_or_the_shield(monkeypatch):
    """Second review C, LOW 6: an allow-list, not a deny-list of detect / protect / switch names: a card symbol with any
    other pin (a name the deny-list never heard of, an ExpressCard's bus pins, a SIM's SWP) waits for the part's PDF."""
    for name in ("DAT0", "DAT1", "DAT2", "DAT3", "CD/DAT3", "DAT3/CD", "CMD", "CLK", "VDD", "VSS", "VCC", "GND", "RST",
                 "VPP", "I/O", "SH", "SHIELD", "SHELL", "dat0", " Shield "):
        assert not L.card_extra_pin(name), name
    for name in ("CARD_IN", "INSERT", "C_SENSE", "SW_A", "NC", "", None, "VPP/SWP", "USBD+", "REFCLK-", "DAT4", "CD",
                 "~{CD}", "WP", "DET", "MP", "COMMON"):
        assert L.card_extra_pin(name), name
    _card_kicad(monkeypatch)
    S = lambda syms, land, pads: L.Run.land_symbol(CardStub(syms), {}, land, set(pads), "J73", "")
    assert S(CARD_SYMS, CARD, CARD_PADS)[0] == "Connector:Micro_SD_Card"           # the control
    for extra in ({"9": "CARD_IN"}, {"9": "INSERT", "10": "COMMON"}, {"9": "NC"}):
        syms = dict(CARD_SYMS, Micro_SD_Card=("microSD*", dict(MICROSD, **extra)))
        _card_kicad(monkeypatch, syms=syms)
        assert S(syms, CARD, CARD_PADS | set(extra)) is None, extra
    _card_kicad(monkeypatch)
    sim = dict(SIM, C6="VPP/SWP")
    syms = dict(CARD_SYMS, SIM_Card_Shielded=("*SIM*Card*Holder*", sim))
    _card_kicad(monkeypatch, syms=syms)
    assert S(syms, "kicad:Connector_Card:SIM_Card_Holder_X", set(sim)) is None


@lite
def test_a_card_symbol_needs_a_connector_designator_the_exact_pads_and_no_rival(monkeypatch):
    _card_kicad(monkeypatch)
    S = lambda pads, ref="J73", land=CARD, stub=None: L.Run.land_symbol(stub or CardStub(), {}, land, pads, ref, "")
    assert S(set(CARD_PADS))[0] == "Connector:Micro_SD_Card"                     # the control
    assert S(set(CARD_PADS), "U7") is None                                        # not a connector designator
    assert S(CARD_PADS - {"SH"}) is None                                          # no symbol has exactly these
    assert S(set(CARD_PADS), land="standard:Connector_Card:microSD_HC_Molex_47219-2001") is None
    # two card symbols drawn for this land with these pads: nothing to choose by
    twin = dict(CARD_SYMS, Micro_SD_Card_Twin=("microSD*", MICROSD))
    _card_kicad(monkeypatch, syms=twin)
    assert S(set(CARD_PADS), stub=CardStub(twin)) is None
    # the filter must name the land
    other = dict(CARD_SYMS, Micro_SD_Card=("SDcard*", MICROSD))
    _card_kicad(monkeypatch, syms=other)
    assert S(set(CARD_PADS), stub=CardStub(other)) is None


# The wiring of this topic's checks into the release gates (review C finding 4: none had a test).
@lite
def test_read_confirmed_takes_a_plain_symbol_only_after_its_own_holds(monkeypatch):
    from ecadlib import pin_text as PT
    res = {"needs_review": [], "symbol": {"pins": [{"num": "1", "name": "1"}, {"num": "2", "name": "2"}]}, "spec": {}}
    job = {"data": b"%PDF stand-in"}
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "no pin table found"})
    assert L.read_confirmed(res, job, ["symbol"], plain="PLAIN") == "PLAIN"
    assert L.read_confirmed(res, job, ["symbol"], plain=None) is None             # it is the plain reason that releases
    # a review item that says the PDF may not be this part's comes first
    unsure = dict(res, needs_review=["datasheet from your folder: x.pdf (check it is this part's)"])
    assert L.read_confirmed(unsure, job, ["symbol"], plain="PLAIN") is None
    # the pin table disagrees: never released on the plain reason
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "disagreed", "page": 2, "why": "page 2 prints 1"})
    assert L.read_confirmed(res, job, ["symbol"], plain="PLAIN") is None
    # ... nor beside a doubt (the text prints these numbers in a way the check could not settle)
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "doubt": True, "page": 2,
                                                          "why": "page 2 gives these pins other numbers in another column"})
    assert L.read_confirmed(res, job, ["symbol"], plain="PLAIN") is None


def test_put_datasheet_hands_the_plain_symbol_to_the_release_check():
    import inspect
    src = inspect.getsource(L.Run.put_datasheet)
    src = " ".join(src.split())
    call = ('(self.plain_symbol(st, res, job, got) if PLAIN_SYMBOL_RELEASE or '
            'CC.none_named((res.get("cross_check") or {}).get("checks")) else None')
    assert call in src and src.index("self.series_land_agrees(st, res, job)") < src.index(call), \
        "put_datasheet must pass plain_symbol to read_confirmed, after the series land check, only while switched on " \
        "or when an agreeing second read found no printed names either (12-22)"


@lite
def test_the_plain_symbol_is_never_released_while_its_switch_is_off(tmp_path, monkeypatch):
    """Second review C, MEDIUM 2 + LOW 5: the numbers-only connector symbol path is switched off (its contact-table
    check sees one table form only). At the real gate (Run.put_datasheet in a whole run of one BOM line), a plain reason
    that the check would give releases nothing while PLAIN_SYMBOL_RELEASE is False."""
    from ecadlib import pin_text as PT
    from tests import test_review1206_release as R
    assert L.PLAIN_SYMBOL_RELEASE is False
    monkeypatch.setattr(PT, "check_pdf", lambda *a, **k: {"status": "unchecked", "why": "no pin table found"})
    monkeypatch.setattr(L.Run, "plain_symbol", lambda self, *a: "PLAIN-REASON stand-in")
    monkeypatch.setattr(L.Run, "src_datasheet", R._now)
    (tmp_path / "off").mkdir()
    it = R._lib(tmp_path / "off", R.LDO)
    assert it["status"] == "held" and "PLAIN-REASON" not in str(it), it.get("hold_reasons")
    monkeypatch.setattr(L, "PLAIN_SYMBOL_RELEASE", True)           # the control: switched on, the reason releases
    (tmp_path / "on").mkdir()
    it = R._lib(tmp_path / "on", R.LDO)
    assert it["status"] == "ready" and "PLAIN-REASON" in str(it), it.get("hold_reasons")


class _VRun(L.Run):
    """Only what variant_agrees needs: the PDF given, a drawing check that agrees, KiCad's DFN lands."""
    def __init__(self, data):
        self.data, self.asked = data, []

    def datasheet_pdf(self, item, ln, row, st, mpn):
        return self.data, "https://maker.example/sht4x.pdf"

    def drawn_kicad_pins(self, st, item, row, mpn, pins, data, packages, logic=None):
        self.asked.append(mpn)
        return {"status": "agreed", "why": "4 pins agree with the pinout drawing", "pages": [3]}

    def kicad(self):
        k = L.KiCadLibrary.__new__(L.KiCadLibrary)
        k.footprints = {n: ["Sensor_Humidity"] for n in DFN_NAMES}
        return k


SHT_TABLE = ("Pin Name Comments", "1 SDA Serial data", "2 SCL Serial clock", "3 VDD Supply voltage", "4 VSS Ground")


def _sht(lines, case="4-WDFN Exposed Pad", pins=SHT_PINS, data=None, sym_ref="Sensor_Humidity:SHT4x"):
    from tests.test_name_match_autocheck import _chain
    run = _VRun(data or _pdf(*lines))
    st = {"hint_fp": SHT4X, "tried": []}
    row = {"src_package": case, "src_package_device": "4-DFN (1.5x1.5)", "src_package_from": "digikey",
           "src_several": "", "src_mpn": "SHT40-AD1B-R2"}
    ok = run.variant_agrees(st, {"footprint": {"kicad": ""}, "description": "", "name": "SHT40-AD1B-R2"},
                            {"footprint": "", "description": "", "value": ""}, row, None, "SHT40-AD1B-R2",
                            sym_ref, _chain("SHT4x", pins, SHT4X))
    return ok, st["tried"], run.asked


def _pdf_pages(*pages):
    """A PDF with one page per list of lines (each as _pdf writes it)."""
    import io
    import pypdf
    w = pypdf.PdfWriter()
    for lines in pages:
        w.add_page(pypdf.PdfReader(io.BytesIO(_pdf(*lines))).pages[0])
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


@lite
def test_variant_agrees_takes_the_series_land_with_no_centre_pad_for_the_exposed_pad_case():
    ok, tried, _ = _sht(SHT_TABLE)
    assert ok and "confirmed" in tried[-1] and "NoCentralPad" in tried[-1], tried
    ok, tried, _ = _sht(SHT_TABLE, pins=SHT_PINS + [("5", "EP")])                # a symbol with a pad pin: held
    assert not ok, tried


@lite
def test_a_no_centre_pad_land_is_never_confirmed_beside_a_pad_row_or_with_no_table():
    """LOW 5 of review C: the pin table that confirms the land's pins must print no pad row (EP, exposed / thermal pad);
    with no pin table in the text layer, no drawing confirms it either (whether the drawing has a pad is not checked)."""
    for row in ("5 EP Exposed pad, solder to VSS", "EP PAD Thermal pad, must be soldered to ground",
                "5 Exposed pad Not connected", "EPAD - connect to VSS"):
        ok, tried, _ = _sht(SHT_TABLE + (row,))
        assert not ok and "pad" in tried[-1], (row, tried)
    ok, tried, asked = _sht(("SHT4x humidity sensor, 1.5 x 1.5 mm DFN",))
    assert not ok and not asked, tried
    # prose about the die pad under the table is no pad row (SHT4x: 'The die pad is not directly connected')
    ok, tried, _ = _sht(SHT_TABLE + ("The die pad is not directly connected to any pin.", "pad soldered (K/W)"))
    assert ok, tried
    assert L.pad_row_printed("5 EP Exposed pad") and not L.pad_row_printed("Heater off, die\npad soldered")


# Second review C, LOW 4: a pad row in the forms pin tables print it, case-blind; a ROW begins with at most a pin number
# or a dash and at most one pin-name cell, then a pad word (EP, EPAD, E-PAD, PAD, TAB, PowerPAD, exposed / thermal / die /
# centre / center pad), and goes on after it as a table cell does (or had the number / name cell before it)
PAD_ROWS = ["Exposed Pad - Connect to VSS", "Exposed pad Connect to ground", "Thermal Pad Connect to GND plane",
            "Die pad Internally connected to VSS", "Die Pad (center pad) VSS", "Center pad VSS Ground",
            "Centre pad Connect to VSS", "- EP Exposed pad", "\u2014 Exposed pad Ground", "\u2013 EP Ground",
            "5 GND Exposed pad, connect to ground", "5 VSS Thermal pad", "5 Pad Ground", "5 ePAD Ground",
            "5 (EP) Ground", "ePad VSS", "Epad Ground", "Pad VSS Ground", "PowerPAD Ground", "5 Tab Drain",
            "5 NC Exposed pad, leave floating", "E-Pad: connect to VSS", "GND exposed pad", "EP(5) Ground",
            "Backside pad VSS", "Bottom pad Connect to VSS", "Heat sink VSS", "Paddle VSS", "5 EXP Ground",
            "DAP Die attach pad, connect to VSS", "Heat slug - Connect to GND"]
# the real SHT4x page's prose and its thermal table's headings (Sensirion, page 17), its next page's footnote, and
# figure labels alone on their lines
SHT_PROSE = ["below. The die pad is not directly connected to any pin.", "Heater off, die", "pad soldered", "(K/W)",
             "Heater on, die", "die pad", "die pad  ", " not soldered", "5.5 Thermal Information",
             "assumed. Soldering of the die pad is not recommended, therefore the two right hand side columns are bold.",
             "16 US 10,281,442 ;  EP 2871152 ; CN 104627945", "Table 10. Typical values for thermal metrics.",
             "Figure 18. Pin assignment (transparent top view).", "Pad", "exposed pad", "pad is soldered to the board",
             "Tab", "heat sink", "die pad internally connected to VSS"]


def test_a_pad_row_is_seen_in_the_forms_pin_tables_print_it():
    for row in PAD_ROWS:
        assert L.pad_row_printed("\n".join(SHT_TABLE + (row,))), row
    for line in SHT_PROSE:
        assert not L.pad_row_printed("\n".join(SHT_TABLE + (line,))), line
    assert not L.pad_row_printed("\n".join(SHT_PROSE))


@lite
def test_a_no_centre_pad_land_is_held_beside_a_pad_row_in_any_of_its_forms():
    for row in (r for r in PAD_ROWS if r.isascii()):            # (_pdf writes Latin-1 text only: no long dash)
        ok, tried, _ = _sht(SHT_TABLE + (row,))
        assert not ok and "pad row" in tried[-1], (row, tried)
    ok, tried, _ = _sht(SHT_TABLE + tuple(SHT_PROSE))                         # the control: prose and headings only
    assert ok, tried


@lite
def test_the_page_after_the_table_is_checked_for_a_pad_row_too():
    """LOW 9 (b21: no_centre_pad_table's second page had no test), LOW 4 (always the next page): the table on page 1,
    its pad row carried over to page 2."""
    data = _pdf_pages(SHT_TABLE, ("Table 2 (continued)", "5 EP Exposed pad, solder to VSS"))
    ok, tried, _ = _sht((), data=data)
    assert not ok and "page 2's pin table prints a pad row" in tried[-1], tried
    ok, tried, _ = _sht((), data=_pdf_pages(SHT_TABLE, ("Table 2 (continued)", "Package outline")))   # the control
    assert ok, tried
    data = _pdf_pages(SHT_TABLE, ("Table 2 (continued)",), ("5 EP Exposed pad, solder to VSS",))   # two pages on
    assert _sht((), data=data)[0]


@lite
def test_a_no_centre_pad_land_is_never_confirmed_by_the_gate_pin_or_elimination_checks(monkeypatch):
    """LOW 9 (b21: the merge line 'if not nocentre:' in Run.variant_agrees had no test): a land with no centre pad is
    confirmed only by a whole agreeing table with no pad row, never by topic D's gate-pin or elimination checks. Tested
    alone: the pad row check passes the verdict through, no drawing agrees, and both checks would confirm."""
    monkeypatch.setattr(L, "no_centre_pad_table", lambda v, data: v)
    monkeypatch.setattr(_VRun, "drawn_kicad_pins", lambda self, *a, **k: {"status": "unchecked", "why": "stand-in"})
    monkeypatch.setattr(_VRun, "eliminated_pin", lambda self, *a, **k: "STAND-IN elimination")
    monkeypatch.setattr(_VRun, "text_gate_pins", lambda self, *a, **k: "STAND-IN gate pins")
    three = SHT_TABLE[:4]                                         # names 3 of the 4 pins: unchecked, no doubt
    for sym_ref in ("Sensor_Humidity:SHT4x", "74xGxx:SHT4x"):     # (a logic library's symbol: the gate pin check)
        ok, tried, _ = _sht(three, sym_ref=sym_ref)
        assert not ok and "STAND-IN" not in " ".join(tried), (sym_ref, tried)
    # the control: the same land taken as one with a centre pad, both checks confirm
    import re
    monkeypatch.setattr(L, "NO_CENTRE_PAD", re.compile(r"(?!)"))
    monkeypatch.setattr(L, "case_fits_land", lambda *a, **k: True)
    for sym_ref, how in (("Sensor_Humidity:SHT4x", "STAND-IN elimination"), ("74xGxx:SHT4x", "STAND-IN gate pins")):
        ok, tried, _ = _sht(three, sym_ref=sym_ref)
        assert ok and how in tried[-1], (sym_ref, tried)

