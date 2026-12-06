"""Security leftovers looked at on 2026-12-06 (the 2026-11-23 review's group 2 and the 2026-11-25 security table).
Every key and address here is made up."""
import time

from ecadlib import bom_triage as BT, providers as P
from tests.fixtures_lite import lite


# ------------------------------------------------------------------ 2.10 a long cell does not tie the BOM reader up
def test_a_very_long_cell_is_not_compared_with_every_maker_name():
    """A cell of thousands of short pieces between '/', ' - ' or brackets was compared piece by piece with every
    maker ecadlib knows: 4,000 characters took seconds and a megabyte took minutes, for one cell."""
    for cell in ("ab (cd) " * 20000, "ab - cd - " * 20000, "ab/" * 50000, "Murata (x) " * 20000):
        t = time.time()
        assert BT.maker_only_mpn(cell, "Yageo") is False
        assert P.same_maker(cell, "Murata") is False and P.same_maker("Murata", cell) is False
        assert time.time() - t < 2.0, (cell[:12], time.time() - t)


def test_maker_names_of_any_real_length_read_as_before():
    for a, b in (("Analog Devices Inc./Maxim Integrated", "Maxim"), ("Aratas (Formerly Omron Components)", "Omron"),
                 ("EPCOS - TDK Electronics", "TDK"), ("Murata Power Solutions", "Murata"),
                 ("Texas Instruments (formerly National Semiconductor) / Burr-Brown - a TI company " * 2, "TI")):
        assert len(a) <= P.MAKER_NAME_MAX and P.same_maker(a, b) and P.same_maker(b, a), a
    assert not P.same_maker("Micron", "Micronas")
    assert BT.maker_only_mpn("onsemi:") and BT.maker_only_mpn("Texas Instruments") and BT.maker_only_mpn("x" * 500 + ":")
    assert not BT.maker_only_mpn("RC0603FR-0710KL", "Yageo")


@lite
def test_a_bom_with_a_megabyte_cell_is_read_at_once(tmp_path):
    f = tmp_path / "bom.csv"
    f.write_text("Designator,Qty,MPN,Manufacturer\nR1,1," + "ab (cd) " * 125000 + "," + "ef (gh) " * 125000
                 + "\nR2,1,RC0603FR-0710KL,Yageo\n", encoding="utf-8")
    t = time.time()
    lines = BT.read_bom(f)[0]
    assert time.time() - t < 20.0, time.time() - t
    assert len(lines) == 2 and lines[1]["mpn"] == "RC0603FR-0710KL", [x.get("mpn", "")[:20] for x in lines]


# ------------------------------------------------------------------ the setup page's key check follows no redirect
@lite
def test_the_key_check_does_not_follow_a_redirect_with_the_key(monkeypatch):
    """requests takes only Authorization off when a redirect names another host: an x-api-key header would go along."""
    import requests
    from ecadlib import easy_setup as ES
    seen = []

    class Moved:
        status_code = 302
        headers = {"Location": "https://elsewhere.example/models"}

    def get(url, **kw):
        seen.append((url, kw))
        return Moved()
    monkeypatch.setattr(requests, "get", get)
    key = "sk-" + "made-up-" + "0123456789"
    for provider in ("anthropic", "openai"):
        r = ES.check_key({"provider": provider, "key": key})
        assert r["ok"] is False and "302" in r["message"] and key not in r["message"], r
    assert len(seen) == 2 and all(kw.get("allow_redirects") is False for _, kw in seen), seen
    assert seen[0][0].startswith("https://api.anthropic.com/") and seen[0][1]["headers"]["x-api-key"] == key
