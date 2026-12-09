"""A U.FL (or SMA, MMCX ...) receptacle on KiCad's own coaxial land gets KiCad's own Connector:Conn_Coaxial symbol, as a
USB connector on KiCad's USB land gets KiCad's USB symbol (clear-rate run 2026-12-01: U.FL-R-SMT-1(01) built its
footprint from KiCad, named after the part, and was held with "no symbol model")."""
from ecadlib import librarian as L
from tests.fixtures_lite import lite

LAND = "kicad:Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical"
FILTERS = "*BNC* *SMA* *SMB* *SMC* *Cinch* *LEMO* *UMRF* *MCX* *U.FL*"


class Stub:
    http = None


def fake_kicad(monkeypatch, pins=("1", "2"), filters=FILTERS, asked=None):
    def load(ref, http):
        if asked is not None:
            asked.append(ref)
        return [ref], None
    monkeypatch.setattr(L.K, "load_symbol", load)
    monkeypatch.setattr(L.K, "convert_symbol", lambda chain, *a, **k: {"prims": [("pin", {"num": p}) for p in pins]})
    monkeypatch.setattr(L.K, "_props", lambda chain: {"ki_fp_filters": filters})


@lite
def test_a_coax_receptacle_on_kicads_land_gets_kicads_coax_symbol(monkeypatch):
    asked = []
    fake_kicad(monkeypatch, asked=asked)
    got = L.Run.land_symbol(Stub(), {}, LAND, {"1", "2"}, "J23", "U.FL micro coaxial receptacle, SMT")
    assert got and got[0] == "Connector:Conn_Coaxial" and asked == ["Connector:Conn_Coaxial"]


@lite
def test_only_on_a_connector_designator_with_exactly_pads_1_and_2(monkeypatch):
    fake_kicad(monkeypatch)
    S = lambda pads, ref, land=LAND: L.Run.land_symbol(Stub(), {}, land, pads, ref, "")
    assert S({"1", "2"}, "U23") is None                       # not a connector's designator: held as before
    assert S({"1", "2", "3"}, "J23") is None                  # a third pad: not the two-pin symbol
    assert S({"1", "2"}, "J23", "standard:Connector_Coaxial:U.FL") is None   # not KiCad's own land


@lite
def test_kicads_filter_must_name_the_land(monkeypatch):
    fake_kicad(monkeypatch, filters="*BNC* *SMA*")
    assert L.Run.land_symbol(Stub(), {}, LAND, {"1", "2"}, "J23", "") is None
