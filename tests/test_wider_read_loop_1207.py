"""Free reads (reader = "assistant"): a read is asked again with more pages only when more pages can help (MCP
end-to-end test 2026-12-07). DRV8316CRRGFR's land, read from TI's example board layout as outer ends where the drawing
dimensions pad centres, failed the land check and was asked again with 6, then 12, then 26 pages, the same failure each
time and each listed as kind "first". Offline: no PDF, no key, no model.
    python3 -m tests.run_all test_wider_read_loop_1207"""
import json

from ecadlib import datasheet as D, ds_assistant as DA, ds_route as DR
from tests.fixtures_lite import lite

LAND = ["land pattern: the row pads (0.6 x 0.25 mm at 2.1) would not solder the lead read from the same drawing: outer "
        "end at 2.4 mm, short of the lead tip at 2.45 (check land pad_length / pad_width / pad_center against the "
        "drawing)",
        "land pattern: pads 1 and 40 overlap by 0.054 mm (check land pad_width / pad_center / pad_length against the "
        "drawing)"]
SPAN = ["pins per side: 12 + 8 + 12 + 8 does not make pin_count 44"]


def _reader(tmp_path, monkeypatch, verdicts, land_pages=(94,), assistant=True, levels=3):
    """A Reader whose answers are judged as `verdicts` says, per key; steps (0, level) -> key k<level+1>."""
    rd = D.Reader(tmp_path / "out", tmp_path / "cache", log=None)
    rd.assistant = (tmp_path / "assistant") if assistant else None
    monkeypatch.setattr(rd, "_judge", lambda job, rec: verdicts[job["key"]] + ({"spec": {"unresolved": []}},))
    monkeypatch.setattr(rd, "_land_pages", lambda job, pullback=False: list(land_pages))
    monkeypatch.setattr(rd, "_package_retry", lambda *a: None)
    rd.results = {k: {"message": {}} for k in verdicts}

    def at(job, rung, level):
        return dict(job, rung=rung, level=level, key=f"k{level + 1}", offset=list(range(1, 6 * (level + 1) + 1)),
                    final=False)
    monkeypatch.setattr(rd, "_at", at)
    rd.router = DR.Router({"max_attempts": 4})
    job = {"key": "k1", "rung": 0, "level": 0, "levels": [[1]] * levels, "model": "m", "offset": list(range(1, 7)),
           "route": {"attempts": []}}
    return rd, job


@lite
def test_a_land_check_failure_on_the_land_page_already_read_asks_no_wider_read(tmp_path, monkeypatch):
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", LAND), "k2": ("failed", LAND), "k3": ("failed", LAND)})
    out = rd._walk(job)
    assert out["final"] is True and out["key"] == "k1", out["key"]
    stop = out["route"]["stopped"]
    assert stop["land"] and "page 94" in stop["why"] and "more pages would not change it" in stop["why"], stop
    assert [a["pages"] for a in out["route"]["attempts"]] == [6], out["route"]["attempts"]


@lite
def test_the_hold_says_why_no_more_pages_and_where_to_look(tmp_path, monkeypatch):
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", LAND)})
    out = rd._walk(job)
    res = {"needs_review": list(LAND), "spec": {"unresolved": []},
           "sidecar": {"route": {k: v for k, v in out["route"].items() if k not in ("picked", "best")}}}
    held = D.read_hold(res)
    assert held.startswith(D.HELD_FAILED) and "short of the lead tip" in held, held
    assert "page 94 of the datasheet" in held and "pad centres" in held and "fix the read" in held, held
    # without the route's word, the hold reads as before
    assert D.read_hold({"needs_review": list(LAND), "spec": {"unresolved": []}}) == \
        f"{D.HELD_FAILED}: {'; '.join(LAND)[:400]}"
    # a land note never rides on a hold that is not about the land (the symbol's checks only)
    sym = "symbol: bank B has no pins 1-4 of bank A"
    res2 = dict(res, needs_review=[sym])
    if DR.hold_reasons(res2, False):
        assert "page 94" not in D.read_hold(res2, False)


@lite
def test_a_wider_read_that_fell_short_the_same_way_is_not_widened_again(tmp_path, monkeypatch):
    """Not a land failure (no land page to point at): the first wider read is still asked, but not a second one with
    the very same reasons."""
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", SPAN), "k2": ("failed", SPAN), "k3": ("failed", SPAN)},
                      land_pages=())
    out = rd._walk(job)
    assert out["key"] == "k2" and out["final"] is True, out["key"]
    assert "fell short the same way" in out["route"]["stopped"]["why"] and not out["route"]["stopped"]["land"]


@lite
def test_more_pages_are_still_asked_where_they_can_help(tmp_path, monkeypatch):
    # an answer that left something out: wider
    unres = ["unresolved: exposed_pad.length (not printed)"]
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("incomplete", unres), "k2": ("ok", []), "k3": ("ok", [])})
    assert rd._walk(job)["key"] == "k2"
    # the land fails but its page was not among those read: wider
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", LAND), "k2": ("ok", []), "k3": ("ok", [])}, land_pages=())
    assert rd._walk(job)["key"] == "k2"
    # a land failure beside another hard failure: wider (the other may be on a page not read)
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", LAND + SPAN), "k2": ("ok", []), "k3": ("ok", [])})
    assert rd._walk(job)["key"] == "k2"
    # different reasons after the wider read: wider again
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", SPAN), "k2": ("failed", ["pins per side: other"]),
                                              "k3": ("ok", [])}, land_pages=())
    assert rd._walk(job)["key"] == "k3"


@lite
def test_a_paid_route_is_unchanged(tmp_path, monkeypatch):
    """Through the API the route's last answer gets the feedback turn with the checks' errors: not stopped here."""
    rd, job = _reader(tmp_path, monkeypatch, {"k1": ("failed", LAND), "k2": ("ok", []), "k3": ("ok", [])},
                      assistant=False)
    assert rd._walk(job)["key"] == "k2"


@lite
def test_a_wider_read_is_listed_as_kind_wider(tmp_path, monkeypatch):
    base = tmp_path / "assistant"
    first = {"part": "DRV8316CRRGFR", "name": "DRV8316CRRGFR", "key": "c42d6ece82-a", "level": 0,
             "data": b"%PDF-1.4\n%%EOF\n"}
    monkeypatch.setattr(DA, "_pages", lambda pdf, d, again=True: [])
    d1 = DA.request(base, first)
    d2 = DA.request(base, dict(first, key="c42d6ece82-b", level=1))
    k1, k2 = DA.describe(base, d1), DA.describe(base, d2)
    assert k1["kind"] == "first" and k1["what"] == DA.KIND_SAYS["first"], k1
    assert k2["kind"] == "wider" and "more pages" in k2["what"], k2
    assert "wider" not in json.loads((d1 / "job.json").read_text(encoding="utf-8"))
    # still a read of the part's datasheet: an answered wider read that built nothing is listed with its reason
    (d2 / "answer.json").write_text("{}", encoding="utf-8")
    st = {"DRV8316CRRGFR": {"tried": ["datasheet: failed (DatasheetError: held: the last read still fails)"]}}
    assert [r["id"] for r in DA.rejected(base, st)] == [d2.name]


def _drv(pad_center, pad_center_y):
    """DRV8316CRRGFR (TI RGF0040E, VQFN-40 5 x 7 mm) as the assistant read it, with the land's pad centres given."""
    dim = lambda n, lab, mn, mx, nom="": {"name": n, "label": lab, "min": mn, "nom": nom, "max": mx, "unit": "mm",
                                          "page": 5, "figure": "RGF0040E"}
    sides = {"left": range(1, 13), "bottom": range(13, 21), "right": range(21, 33), "top": range(33, 41)}
    pins = [{"num": str(n), "name": f"P{n}", "type": "passive", "side": s, "page": 2} for s, r in sides.items()
            for n in r] + [{"num": "41", "name": "GND", "type": "power_in", "side": "bottom", "page": 2}]
    other = {"description": "VQFN 40-pin 5x7 mm, 0.5 mm pitch, exposed thermal pad", "pin_count": 40,
             "pins_left_right": 12, "pins_top_bottom": 8,
             "pin_sides": {s: [str(n) for n in r] for s, r in sides.items()},
             "land": {"pad_length": 0.6, "pad_width": 0.25, "pad_center": pad_center, "pad_center_y": pad_center_y,
                      "ep_across": 3.7, "ep_along": 5.7}}
    ans = {"package": {"name": "VQFN-40-1EP_5x7mm_P0.5mm_EP3.7x5.7mm", "package_type": "qfn", "drawing": "RGF0040E",
                       "unresolved": [],
                       "dims": [dim("body_length", "D", "4.9", "5.1"), dim("body_width", "E", "6.9", "7.1"),
                                dim("terminal_width", "b", "0.2", "0.3"), dim("terminal_length", "L", "0.3", "0.5"),
                                dim("pitch", "e", "", "", "0.5"), dim("height_max", "A", "", "1"),
                                dim("exposed_pad.length", "D2", "3.6", "3.8"),
                                dim("exposed_pad.width", "E2", "5.6", "5.8")],
                       "other_json": json.dumps(other)},
           "pin_table": {"page": 2, "figure": "Pin Functions", "rows": 40}, "pins": pins,
           "symbol_description": "test", "notes": [], "embedded_instructions": []}
    msg = {"type": "message", "role": "assistant", "model": "assistant", "stop_reason": "end_turn",
           "content": [{"type": "text", "text": json.dumps(ans)}], "usage": {}}
    return D.process(D.parse_message(msg), "DRV8316CRRGFR", "u", "assistant", list(range(1, 7)), msg,
                     package="DRV8316CRRGFR")


def test_tis_land_read_as_printed_passes_the_land_check_and_the_misread_does_not():
    """The land check is not too strict for the maker's own land: TI's (4.8) and (6.8) run between pad centres
    (pad_center 2.4 / 3.4, the pads' outer ends 0.2 mm past the 5 x 7 mm body's edge), and that passes. Read as the
    pads' outer ends (pad_center 2.1 / 3.1), the pads stop short of the leads and touch the thermal pad: held."""
    good = _drv(2.4, 3.4)
    assert DR.assess(good)[0] == "ok" and D.read_hold(good) is None, DR.assess(good)
    bad = _drv(2.1, 3.1)
    kind, why = DR.assess(bad)
    assert kind == "failed" and DR.hard_failures(why, bad["spec"]), why
    assert all(w.startswith("land pattern:") for w in DR.hard_failures(why, bad["spec"])), why
    assert any("short of the lead tip" in w for w in why) and any("and 41 overlap" in w for w in why), why
