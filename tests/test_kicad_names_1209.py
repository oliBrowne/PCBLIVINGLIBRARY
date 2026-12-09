"""KiCad symbols and lands matched by name (topic D, 2026-12-09): two holes closed and more confirmations.
Every input here is made up in the shape the real sources give it (KiCad's symbol properties, a part search's row,
the text layer of a PDF page); no network, no PDF."""
from ecadlib import librarian as L


# ---------------------------------------------------------------- 1. another maker's same-numbered part
def _other(case="", ours="onsemi", theirs="Vishay", several="", src_maker="", makers=""):
    st = {"sym_maker": theirs, "tried": []}
    row = {"src_package": case, "src_package_from": "digikey", "src_several": several,
           "src_manufacturer": src_maker, "src_makers": makers}
    return L.Run.other_makers_land(st, {"manufacturer": ours}, row, None, "SS34", "Diode_SMD:D_SMA"), st


def test_no_maker_named_is_not_kicads_maker():
    """KiCad's Diode:SS34 links Vishay's sheet and carries D_SMA; onsemi's and Taiwan Semiconductor's SS34 are SMC.
    A line that names no maker is not 'KiCad's maker's part': with several makers listing the number, or no listing
    at all, KiCad's land is held for a look (a clone's SMA listing first must not release it on D_SMA)."""
    why, _ = _other("DO-214AC, SMA", ours="", several="yes", makers="Slkor; onsemi; Taiwan Semiconductor")
    assert why.startswith("footprint Diode_SMD:D_SMA: KiCad's symbol is Vishay's part; ") and "no maker" in why
    assert "several makers" in why and why.endswith("compare with the datasheet")
    why, _ = _other("", ours="")                                  # no listing, no maker: nothing says whose part it is
    assert "no maker" in why and why.endswith("compare with the datasheet")
    why, _ = _other("DO-214AB, SMC", ours="", several="yes")      # (the first listing another land: held too)
    assert why


def test_no_maker_named_one_listing_confirms():
    """One listing of this exact number (one maker, the part search fills the maker): its case confirms or holds it
    as for a named maker."""
    why, st = _other("DO-214AC, SMA", ours="", src_maker="Vishay")      # the listing's maker is KiCad's: as before
    assert why == ""
    why, st = _other("DO-214AC, SMA", ours="", src_maker="onsemi")      # another maker, its case names D_SMA
    assert why == "" and any("D_SMA" in t for t in st["tried"])
    why, _ = _other("DO-214AB, SMC", ours="", src_maker="onsemi")       # another maker, its case names SMC
    assert "DO-214AB, SMC" in why


def test_named_makers_unchanged():
    assert "DO-214AB, SMC" in _other("DO-214AB, SMC")[0]                 # onsemi's SS34 is an SMC
    assert "no case text" in _other("")[0]
    assert _other("DO-214AC, SMA")[0] == ""
    assert _other("", ours="Vishay")[0] == ""                            # the BOM names KiCad's maker
    assert _other("", ours="", theirs="")[0] == ""                       # KiCad's maker not known: no claim made
    assert "compare" in _other("DO-214AC, SMA", several="yes")[0]
