"""Hold words named, never copied (ecadlib.holds). Architecture review: ds_route.SOFT_FAILED repeated, word for word,
datasheet.TOO_FAR and datasheet.NO_EP, so rewording either made a hard hold (a body far from its name, a part built
without its exposed pad) quietly into advice. Now both sides name the words in ecadlib.holds.
Offline: no key, no network, no model.
    python3 -m tests.run_all test_holds"""
import re, subprocess, sys
from pathlib import Path

from ecadlib import change_cli as CL, change_gate as CG, datasheet as D, ds_route as DR, holds as H, release_check as RC

ROOT = Path(__file__).resolve().parent.parent

# a QFN whose name gives a 3 x 3 mm body and an exposed pad, read as 3 x 30 mm with the pad's pin 17 but no pad
SPEC = {"name": "QFN-16-1EP_3x3mm_P0.5mm", "package_type": "qfn", "pin_count": 16, "pitch": 0.5,
        "body_width": {"nom": 3}, "body_length": {"nom": 30}}
EXT = {"pins": [{"num": str(i), "name": f"P{i}"} for i in range(1, 18)]}

# SOFT_FAILED as it was, words copied: the new one must sort every line the same way
OLD_SOFT = re.compile(r"^(schema:|self-check:(?!.*(?:too far apart to build from|would be built without its exposed pad))|"
                      r"footprint_gen\.build failed|altium_lib\.symbol_from_json failed|symbol:(?!.* bank has no ))", re.I)


def _lines():
    review = []
    D.self_check(SPEC, EXT, review)
    return review


def test_the_modules_share_one_set_of_words():
    assert D.TOO_FAR is H.TOO_FAR and D.NO_EP is H.NO_EP
    assert RC.CHANGE_HOLD is H.CHANGE_HOLD and CG.CHANGE_HOLD is H.CHANGE_HOLD and CL.CHANGE_HOLD is H.CHANGE_HOLD
    assert re.escape(H.TOO_FAR) in DR.SOFT_FAILED.pattern and re.escape(H.NO_EP) in DR.SOFT_FAILED.pattern


def test_a_far_body_and_a_missing_exposed_pad_are_held_the_rest_is_advice():
    review = _lines()
    far = [r for r in review if H.TOO_FAR in r]
    no_ep = [r for r in review if H.NO_EP in r]
    assert far and no_ep, review
    hard = DR.hard_failures(review, SPEC)
    assert set(far + no_ep) <= set(hard), hard
    advice = [r for r in review if r not in far + no_ep]
    assert advice and not set(advice) & set(hard), (advice, hard)


def test_the_soft_lines_are_the_ones_they_were():
    lines = _lines() + [
        "self-check: pitch 0.45 mm is not a standard pitch (0.3, 0.35 ...): unit or reading error?",
        "self-check: name says body 3x3 mm, the drawing gives 3x3.2 mm",
        "self-check: x: " + H.TOO_FAR + " (another row of the table, or a unit?)",
        "self-check: x, and the pin table lists pin 9 for it: " + H.NO_EP,
        "SELF-CHECK: x: " + H.TOO_FAR.upper(),
        "schema: missing pitch", "symbol: 3 pins without a pad", "symbol: the B bank has no B1",
        "footprint_gen.build failed: the pads would short", "altium_lib.symbol_from_json failed: x", "pad_table: x"]
    for line in lines:
        assert bool(DR.SOFT_FAILED.match(line)) == bool(OLD_SOFT.match(line)), line


_REWORDED = r"""
import ecadlib.holds as H
H.TOO_FAR, H.NO_EP = "REWORDED: the body is nowhere near its name", "REWORDED: no exposed pad would be built"
from ecadlib import datasheet as D, ds_route as DR
import tests.test_holds as T
review = []
D.self_check(T.SPEC, T.EXT, review)
far = [r for r in review if H.TOO_FAR in r]
no_ep = [r for r in review if H.NO_EP in r]
assert far and no_ep, review
assert set(far + no_ep) <= set(DR.hard_failures(review, T.SPEC)), review
print("held", len(far + no_ep))
"""


def test_rewording_the_words_keeps_the_hold_hard():
    """Reword both phrases in ecadlib.holds before anything else loads: the reader writes the new words and the route
    still holds them (with the words copied, both lines became advice)."""
    out = subprocess.run([sys.executable, "-c", _REWORDED], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0 and "held 2" in out.stdout, out.stdout + out.stderr


def test_no_module_copies_the_words():
    """The phrases are written once, in ecadlib.holds; code that writes or drops a change-control reason names
    CHANGE_HOLD instead of spelling it."""
    copied = []
    for f in sorted((ROOT / "ecadlib").rglob("*.py")):
        if f.name == "holds.py":
            continue
        text = f.read_text(encoding="utf-8")
        for phrase in (H.TOO_FAR, H.NO_EP, "would be built without its exposed pad"):
            if phrase in text:
                copied.append(f"{f.relative_to(ROOT)}: {phrase}")
        for m in re.finditer(r"""startswith\(\s*f?["']change control:|\bf["']change control:""", text):
            copied.append(f"{f.relative_to(ROOT)}: {m.group(0)}")
    assert not copied, copied
