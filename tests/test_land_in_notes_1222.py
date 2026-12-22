"""A read that left the maker's land in its notes and the foot blank is asked for the land (2026-12-22).

LTV-352T (Lite-On; the paid run of 2026-12-08): the read's note said "Recommended land (page 11): pads 0.8 (along row) x 1.0
(across), row centre-to-centre 6.5 mm", its land was empty and terminal_length blank. The feedback turn is sent for a
"failed" verdict only and this read is "incomplete", and page 11 prints its sizes in a picture, so the page text could
not show the land either: nothing was asked, the read failed and EasyEDA's land, 0.7 mm off, was built. Now the note
itself makes the verdict "failed" and the one turn asks for the land. It is never parsed into pads."""
import json, tempfile

from ecadlib import datasheet as D, ds_route as DR
from ecadlib.llm import run as LR
from tests.test_ds_route import reader

NOTE = "Recommended land (page 11): pads 0.8 (along row) x 1.0 (across), row centre-to-centre 6.5 mm, pitch 2.54 mm."
LAND = {"pad_length": 1.0, "pad_width": 0.8, "pad_center": 3.25}


def answer(notes=(NOTE,), foot=None, land=None):
    dims = [("body_length", "3.85"), ("body_width", "4.40"), ("lead_span", "7.00"), ("terminal_width", "0.40"),
            ("pitch", "2.54")] + ([("terminal_length", foot)] if foot else [])
    a = {"package": {"name": "SOP-4_4.4x3.85mm_P2.54mm", "package_type": "gullwing", "drawing": "",
                     "unresolved": [] if foot else ["terminal_length"],
                     "dims": [{"name": n, "label": "", "min": "", "nom": v, "max": "", "unit": "mm", "page": 3,
                               "figure": "2.1"} for n, v in dims],
                     "other_json": json.dumps(dict({"pin_count": 4}, **({"land": land} if land else {})))},
         "pin_table": {"page": 3, "figure": "pins", "rows": 4},
         "pins": [{"num": str(i), "name": n, "type": "passive", "side": "left", "page": 3}
                  for i, n in enumerate(["Anode", "Cathode", "Emitter", "Collector"], 1)],
         "symbol_description": "photocoupler", "notes": list(notes), "embedded_instructions": []}
    return {"content": [{"type": "text", "text": json.dumps(a)}], "stop_reason": "end_turn"}


def read(msg):
    return D.process(D.parse_message(msg), "LTV-352T", "http://example.com/x.pdf", "claude-opus-5-5", 0, msg)


def _reader(d):
    rd = reader(d, {})
    def judge(job, rec):
        res = read(rec["message"])
        return DR.assess(res) + (res,)
    rd._judge, rd._land_pages = judge, lambda job, pullback=False: []      # (the page text shows no land)
    return rd


def test_the_blank_foot_with_the_land_in_the_notes_fails_and_asks_for_the_land():
    with tempfile.TemporaryDirectory() as d:
        kind, why = _reader(d)._verdict({"url": "u"}, answer())
        assert kind == "failed" and why[0].startswith("land pattern: your notes") and "pad_center" in why[0], (kind, why)
        assert "6.5 mm" in why[0] and any("terminal_length" in w for w in why[1:]), why


def test_the_feedback_turn_is_sent_and_its_land_is_kept():
    sent = []

    def send(body):
        sent.append(body)
        return dict(answer(land=LAND if len(sent) > 1 else None), usage={})
    inf = {"ep": {"provider": "anthropic", "name": "a", "ref": "m"}, "prof": {"tier": "frontier"},
           "plan": {"rails": ["feedback_retry"], "guided": False, "tier": "frontier", "assist": "auto"}, "sampling": {}}
    job = {"url": "u", "model": "m", "body": {"model": "m", "messages": [{"role": "user", "content": []}],
                                              "output_config": {"format": {"schema": D.wire_schema() if hasattr(
                                                  D, "wire_schema") else {}}}}}
    with tempfile.TemporaryDirectory() as d:
        rd = _reader(d)
        msg = LR.ask(job, inf, send, lambda m: rd._verdict(job, m), prefer=rd._prefer(job, 1))
    assert len(sent) == 2 and "recommended land" in json.dumps(sent[1]["messages"][-1]), len(sent)
    assert msg["ecadlib"]["feedback"]["kept"] == "retry", msg["ecadlib"]
    assert read(msg)["spec"]["land"] == LAND


def test_nothing_is_asked_when_the_land_would_not_help_or_is_not_the_makers():
    with tempfile.TemporaryDirectory() as d:
        rd = _reader(d)
        for msg in (answer(land=LAND), answer(notes=["The foot length is not dimensioned."]),
                    answer(notes=["No recommended land pattern is printed; IPC pads 0.8 x 1.05 mm."])):
            kind, why = rd._verdict({"url": "u"}, msg)
            assert not any(w.startswith("land pattern:") for w in why), why
        short = answer()
        a = json.loads(short["content"][0]["text"])
        a["package"]["dims"] = [x for x in a["package"]["dims"] if x["name"] != "lead_span"]   # the span blank too:
        short["content"][0]["text"] = json.dumps(a)                                              # no land mends that
        assert rd._verdict({"url": "u"}, short)[0] == "incomplete"


def test_what_a_note_must_say():
    spec = {"package_type": "gullwing"}
    for n in (NOTE, "The maker's recommended land pattern is printed on page 11: pads 1.0 x 0.8 mm, 6.5 mm apart.",
              "Suggested pad layout: 0.8 x 1.2, 2.3 between rows."):
        assert D.land_in_notes(spec, [n]), n
    for n in ("No recommended land pattern on the pages sent; lead 0.40 wide, 7.00 span.",
              "The recommended land (0.8 x 1.0 mm) is for another package.",
              "Land pattern pads 1.55 x 0.6 are KiCad's.", "Recommended land: see page 11.",
              "Recommended solder pad layout: tab 6.2 x 6.5 mm; the gap is not dimensioned.",
              "The recommended pads 0.8 x 1.05 are my own choice.", "Lead 0.40 wide, span 7.00 mm."):
        assert not D.land_in_notes(spec, [n]), n
    assert not D.land_in_notes({"package_type": "custom"}, [NOTE])
    assert not D.land_in_notes(dict(spec, pad_table={"pads": []} or None, land=LAND), [NOTE])
    assert not D.land_in_notes(spec, None) and not D.land_in_notes(spec, [None, 3])


def test_a_read_that_builds_ipc_pads_beside_such_a_note_is_held():
    spec = read(answer(foot="0.6"))["spec"]
    line = D.land_noted_unread(spec, [NOTE])
    assert line and line.startswith("no footprint:") and "6.5 mm" in line
    assert D.land_noted_unread(dict(spec, land=LAND), [NOTE]) is None
