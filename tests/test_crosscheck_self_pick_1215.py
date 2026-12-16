"""A standard table entry picked by the read's own package name only shows the read fits its own name: settle() never
accepts it, so it must not stop the second read either (U4, U6, U7, U10 were held with nothing that could confirm them).
An entry the BOM's package picked is independent and still stands in for the second read."""
from tests.fixtures_lite import lite

SOIC8 = {"name": "SOIC-8_3.9x4.9mm_P1.27mm", "package_type": "gullwing", "pin_count": 8, "pitch": 1.27,
         "body_length": {"min": 4.8, "nom": 4.9, "max": 5.0}, "body_width": {"min": 3.8, "nom": 3.9, "max": 4.0},
         "lead_span": {"min": 5.8, "nom": 6.0, "max": 6.2}, "terminal_length": 0.6, "terminal_width": 0.42}
NAMES = ["VIN", "GND", "EN", "NC", "FB", "SW", "BST", "VOUT"]


class _Reader:
    cfg = {}
    effort = "high"
    out = None


def _res():
    return {"spec": dict(SOIC8), "symbol": {"pins": [{"num": str(i + 1), "name": n} for i, n in enumerate(NAMES)]}}


def _mock_second_read(monkeypatch, calls):
    """A second read that reads the same numbers and pin names as the first (an agreeing independent read)."""
    from ecadlib import crosscheck as CC

    def fake(reader, job, first, first_pins, model, own_only=False):
        calls.append(job["part"])
        rec = {"source": "second read", "against": "second read (m)", "model": "m", "via": "api"}
        rec.update(CC.against_read(first, CC.critical(SOIC8), first_pins, list(first_pins)))
        return rec
    monkeypatch.setattr(CC, "second_read", fake)


@lite
def test_a_table_entry_picked_by_the_reads_own_name_does_not_stop_the_second_read(monkeypatch):
    from ecadlib import crosscheck as CC
    calls = []
    _mock_second_read(monkeypatch, calls)
    # the BOM names no package: the only table entry is the one the read's own package name picks
    job = {"part": "U4", "fp_needed": True}
    assert [w for w, _ in CC.standard_matches(None, SOIC8["name"], None)] == ["the read's package name"]
    rec = CC.run(_Reader(), job, _res(), "m")
    assert calls == ["U4"], (calls, rec)                  # the second read was asked for
    table = [c for c in rec["checks"] if c.get("source") == "standard table"]
    assert table and all(CC._self(c) for c in table), rec
    assert any(c.get("source") == "second read" for c in rec["checks"]), rec
    assert rec["status"] == "agreed", rec                 # the independent second read can now confirm the part


@lite
def test_without_a_second_read_a_self_picked_table_agreement_stays_self_checked(monkeypatch):
    """When the second read could not be made (no key, no answer yet), the part is not accepted on the entry its own
    read picked: it stays self-checked, as before."""
    from ecadlib import crosscheck as CC

    def unavailable(reader, job, first, first_pins, model, own_only=False):
        return {"source": "second read", "against": "second read (m)", "status": "unchecked", "why": "no key",
                "compared": [], "agreed": [], "disagreed": [], "not_compared": []}
    monkeypatch.setattr(CC, "second_read", unavailable)
    rec = CC.run(_Reader(), {"part": "U6", "fp_needed": True}, _res(), "m")
    assert rec["status"] == "self-checked", rec


@lite
def test_a_table_entry_picked_by_the_bom_package_still_skips_the_second_read(monkeypatch):
    from ecadlib import crosscheck as CC
    calls = []
    _mock_second_read(monkeypatch, calls)
    job = {"part": "U9", "bom_package": "SOIC-8_3.9x4.9mm_P1.27mm", "fp_needed": True}
    assert [w for w, _ in CC.standard_matches(job["bom_package"], SOIC8["name"], None)] == ["BOM package"]
    rec = CC.run(_Reader(), job, _res(), "m")
    assert calls == [], (calls, rec)                      # an independent table entry stands in for it: not paid for
    assert any(c.get("via") == "BOM package" and c["status"] == "agreed" for c in rec["checks"]), rec
    assert rec["status"] == "agreed", rec


def test_the_gate_replays_second_read_agrees_with_its_first_read():
    """The accuracy gate's replayed second read (eval/gate.synth_check, the 'perfect' check answer) must carry the check
    schema's numbers (its dims list): without them it had no exposed pad, and 25 parts of the set were held as
    disagreeing once a self-picked table entry stopped skipping the second read. The committed pack is the same."""
    from ecadlib import crosscheck as CC
    from ecadlib.eval import gate as G
    pack = G.load_replay(G.replay_path("kicad-v1"))
    for part, ext in pack["answers"].items():
        assert pack["checks"][part] == G.synth_check(ext), f"{part}: the committed pack is stale (run make_replay)"
        f, fp, _ = CC.parse(G._message("m", ext))
        s, sp, _ = CC.parse(G._message("m", pack["checks"][part]))
        c = CC.against_read(f, s, fp, sp)
        assert c["status"] != "disagreed", (part, c.get("disagreed"))
