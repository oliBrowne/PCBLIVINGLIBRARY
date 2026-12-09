"""A table check of the pin count alone (a pad-table entry of the standard table: SOD, SMA, TO-220, and since 2026-12-07
the plain DIP, SOT-553, SOT-23-8, TSOP-II-44 rows) neither settles nor accepts a read, so it no longer stops
crosscheck.held_anyway: a read the librarian holds whatever a second read says is not read again for it (review
2026-12-09, F4; the cost of a second read, no outcome). A pin-count check that disagrees still runs the whole cross-check:
its disagreement holds the part before any rescue is tried.
    python3 -m tests.run_all test_crosscheck_weak_table_1209"""
from ecadlib import crosscheck as CC
from tests.fixtures_lite import lite


class Reader:
    cfg = {"cross_check": "auto"}


DIP8 = {"name": "DIP-8_W7.62mm", "package_type": "custom", "pin_count": 8,
        "pad_table": {"unit": "mm", "y_axis": "down", "origin": "pin1", "footprint_origin": "pin1",
                      "default_pad": {"type": "tht", "shape": "circle", "d": 1.6, "drill": 0.8},
                      "arrays": [{"count": 4, "x": 0, "y": 0, "dx": 0, "dy": 2.54, "first_number": 1},
                                 {"count": 4, "x": 7.62, "y": 7.62, "dx": 0, "dy": -2.54, "first_number": 5}]}}
SOIC8 = {"name": "SOIC-8_3.9x4.9mm_P1.27mm", "package_type": "gullwing", "pin_count": 8,
         "pitch": {"min": 1.27, "nom": 1.27, "max": 1.27}, "body_length": {"min": 4.8, "nom": 4.9, "max": 5.0},
         "body_width": {"min": 3.8, "nom": 3.9, "max": 4.0}, "lead_span": {"min": 5.8, "nom": 6.0, "max": 6.2}}
SECOND = {"source": "second read", "against": "a second read", "status": "agreed", "compared": ["pin_count"],
          "agreed": ["pin_count"], "disagreed": [], "not_compared": []}


def _run(monkeypatch, spec, held="self-check: pad 1 is far from the package's"):
    calls = {"held": 0, "second": 0}

    def held_anyway(*a, **k):
        calls["held"] += 1
        return held

    def second_read(*a, **k):
        calls["second"] += 1
        return dict(SECOND)
    monkeypatch.setattr(CC, "held_anyway", held_anyway)
    monkeypatch.setattr(CC, "second_read", second_read)
    monkeypatch.setattr(CC, "land_printed", lambda job, res: None)
    out = CC.run(Reader(), {"part": "X", "data": None}, {"spec": spec, "symbol": {"pins": []}}, "claude-haiku-5-5")
    return out, calls


def test_the_pin_count_check_is_weak_and_the_body_check_strong():
    weak = [CC.against_table(CC.critical(DIP8), n, w) for w, n in CC.standard_matches(None, DIP8["name"], None)]
    assert [len(c["compared"]) for c in weak] == [1] and weak[0]["status"] == "agreed", weak
    strong = [CC.against_table(CC.critical(SOIC8), n, w) for w, n in CC.standard_matches(None, SOIC8["name"], None)]
    assert strong and len(strong[0]["compared"]) >= 2, strong


@lite
def test_a_held_read_with_only_a_pin_count_check_is_not_read_again(monkeypatch):
    out, calls = _run(monkeypatch, DIP8)
    assert out["status"] == "skipped" and "no second read was made" in out["why"], out
    assert calls == {"held": 1, "second": 0}, calls


@lite
def test_a_pin_count_check_that_disagrees_still_runs_the_whole_cross_check(monkeypatch):
    out, calls = _run(monkeypatch, dict(DIP8, pin_count=6))           # the read counts 6, the table's DIP-8 has 8
    assert calls == {"held": 0, "second": 1}, calls
    assert out["status"] == "disagreed", out


@lite
def test_a_read_held_for_nothing_still_gets_its_second_read(monkeypatch):
    out, calls = _run(monkeypatch, DIP8, held=None)
    assert calls == {"held": 1, "second": 1} and out["status"] != "skipped", (calls, out)


@lite
def test_a_strong_table_check_or_none_is_as_before(monkeypatch):
    out, calls = _run(monkeypatch, SOIC8)                             # a body check: held_anyway is never asked
    assert calls["held"] == 0 and out["status"] != "skipped", (calls, out)
    out, calls = _run(monkeypatch, dict(DIP8, name="my own land"))    # no table names it: held, not paid for
    assert out["status"] == "skipped" and calls == {"held": 1, "second": 0}, (calls, out)
