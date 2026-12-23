"""A round two-lead LED lamp (5 mm T-1 3/4, 3 mm T-1) read from its datasheet: KiCad's own land and symbol for it.

The reader has no package type for a radial lamp, so one read calls it a pin header and the next 'custom', and a header
would be drawn with a strip's outline (L-7113GD, LTL-307EE, WP7113SRC/DU, 2026-12-23). KiCad draws the lamp itself:
LED_THT:LED_D5.0mm / LED_D3.0mm, 2.54 mm between two 0.9 mm holes, pad 1 at the flat of the lens, with Device:LED, whose
pin 1 is the cathode. Nothing is built from the read's numbers: they only have to show that the part is that lamp.
land() says yes only when all of it was found, each as a list of what is allowed."""
import re

# lens: (diameter from, to, the flange's from, to, KiCad's land, the words a datasheet prints for the size)
LAMPS = ((4.8, 5.2, 5.5, 6.1, "LED_D5.0mm", re.compile(r"T-?\s?1\s*-?\s*3/4\s*\(\s*5(?:\.0)?\s*mm\s*\)", re.I)),
         (2.8, 3.2, 3.2, 4.0, "LED_D3.0mm", re.compile(r"T-?\s?1\s*\(\s*3(?:\.0)?\s*mm\s*\)", re.I)))
PITCH, HOLE = 2.54, 0.9           # KiCad's
LEAD = 0.6                        # mm: a 0.6 mm square lead is 0.85 over its corners
TYPES = {"pin_header", "custom"}
MAY_DIFFER = {"package_type", "body_length", "body_width"}     # the lens or the flange, and a word for the lamp
OPEN = re.compile(r"\s*(?:drill|holes?|land_diameter|pad_table|pad)\b", re.I)    # KiCad's hole and copper are used

# what the part search may call it, word by word: any other word (infrared, bi-colour, blinking, a resistor, a holder, a
# phototransistor) is not known to be one plain lamp
COLOURS = {"red", "green", "blue", "yellow", "amber", "orange", "white"}
WORDS = COLOURS | {"led", "leds", "lamp", "single", "color", "colour", "standard", "through", "hole", "t/h", "th", "radial",
                   "round", "lens", "domed", "top", "dome", "clear", "water", "diffused", "transparent", "colorless", "tinted",
                   "hi-eff", "high", "efficiency", "super", "bright", "ultra", "hyper", "pure", "warm", "cool", "discrete",
                   "indication", "indicator", "visible", "light", "emitting", "diode", "t-1", "t-1-3/4", "3/4", "5mm", "3mm",
                   "5.0mm", "3.0mm", "mm", "5", "3", "-"}
CATHODE, ANODE = re.compile(r"^(?:k|c|cathode|cath|kathode)$", re.I), re.compile(r"^(?:a|anode)$", re.I)
_MARK = r"(?:flat(?:/dot)?(?:\s+side)?|short(?:er)?(?:\s+(?:lead|one))?|dot|notch)\b"


def _side(pole):
    q = r"[\"'\u2018\u2019\u201c\u201d]?"
    name = rf"{q}{pole}{q}(?:\s+lead)?"
    return re.compile(rf"\b{name}\s*\(\s*(?:the\s+)?{_MARK}|\b{name}\s+(?:is|marks|at|on|(?:is|sits)\s+(?:on|at))\s+(?:the\s+)?{_MARK}|"
                      rf"\b(?:dot|flat(?:\s+side)?|notch|short(?:er)?\s+lead)\s+(?:denotes|marks|is)\s+(?:the\s+)?{pole}\b", re.I)


CATHODE_SIDE, ANODE_SIDE = _side("cathode"), _side("anode")
UNSURE = re.compile(r"\?|\bunclear|\bnot (?:clear|sure|certain)|\bassum|\bprobabl|\blikely|\bpresum|\bguess|\bconvention|\btypical|\busual", re.I)


def says_cathode_side(texts):
    """A read says that the drawing marks the cathode at the lamp's flat side, dot or shorter lead -> True; False when
    any of them puts the anode there; None when none says it (or only as a guess)."""
    out = None
    for t in texts or ():
        for part in re.split(r"[.;](?=\s|$)|\n", str(t or "")):
            if ANODE_SIDE.search(part):
                return False
            if CATHODE_SIDE.search(part) and not UNSURE.search(part):
                out = True
    return out


def plain_lamp(said):
    """The part search's (or the BOM's) own words name one plain visible LED: every word known, one colour at most."""
    words = [w for w in re.split(r"[\s,;()&]+", str(said or "").lower().replace("r/a", "right-angle")) if w]
    if not words or not {"led", "leds"} & set(words) or any(w not in WORDS for w in words):
        return False
    return len(COLOURS & set(words)) <= 1


def _nom(v):
    if isinstance(v, dict):
        v = v.get("nom") if v.get("nom") is not None else v.get("max") if v.get("min") is None else None
    elif isinstance(v, (tuple, list)):
        v = v[0] if v else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def land(spec, pins, notes, checks, said, text=""):
    """spec: the first read's package in mm; pins: its [(number, name)]; notes: its notes; checks: the cross-check's
    records, one of them the second read's (with crosscheck's second_two); said: the part search's or the BOM's words;
    text: the PDF's text layer -> (KiCad's land, how) or (None, why not)."""
    seconds = [c for c in checks or () if c.get("source") == "second read" and c.get("status") in ("agreed", "disagreed")]
    if spec.get("pin_count") != 2 or spec.get("package_type") not in TYPES or spec.get("pad_table") or spec.get("land"):
        return None, "not a two-lead read without a land"
    if len(seconds) != 1 or not seconds[0].get("second_two"):
        return None, "no second read to compare with"
    c, two = seconds[0], seconds[0]["second_two"]
    if any(x is not c and x.get("status") == "disagreed" for x in checks) or \
            any(d["field"] not in MAY_DIFFER for d in c.get("disagreed") or ()) or \
            not {"pin_count", "pitch"} <= set(c.get("agreed") or ()) or two.get("package_type") not in TYPES or \
            c.get("doubts") or c.get("embedded_instructions"):
        return None, "the two reads differ in more than the name of the package and which of its diameters they give"
    if any(not OPEN.match(str(u)) for u in spec.get("unresolved") or ()):
        return None, "the read left something open"
    if not plain_lamp(said):
        return None, f"nothing outside the reads calls it one plain LED ({str(said)[:60]!r})"
    if str(spec.get("mount") or "tht") != "tht":
        return None, "not a through-hole part"
    if abs((_nom(spec.get("pitch")) or 0) - PITCH) > 0.05:
        return None, "its leads are not 2.54 mm apart"
    bodies = [b for b in (_nom(s.get(k)) for s in (spec, two) for k in ("body_length", "body_width")) if b is not None]
    lamp = next((x for x in LAMPS if bodies and all(x[0] <= b <= x[1] or x[2] <= b <= x[3] for b in bodies)
                 and (any(x[0] <= b <= x[1] for b in bodies) or x[5].search(text or ""))), None)
    if not lamp:
        return None, "no 3 or 5 mm lens found"
    if any(x is not lamp and x[5].search(text or "") for x in LAMPS):
        return None, "the datasheet prints more than one lens size"
    leads = [_nom(s.get("terminal_width")) for s in (spec, two)]
    if not any(leads) or any(w is not None and not 0.3 <= w <= LEAD for w in leads):
        return None, "its lead is not known to go into a 0.9 mm hole"
    if spec.get("drill") is not None and abs((_nom(spec["drill"]) or 0) - HOLE) > 0.051:
        return None, "the maker's hole is not KiCad's 0.9 mm"
    names = [str(n or "").strip() for _, n in pins or ()]
    if len(names) != 2 or sum(bool(CATHODE.match(n)) for n in names) != 1 or sum(bool(ANODE.match(n)) for n in names) != 1:
        return None, "the read does not name one cathode and one anode"
    words = [list(map(str, notes or ())), list(map(str, two.get("says") or ()))]
    sides = [says_cathode_side(w) for w in words]
    if False in sides or True not in sides or not all(re.search(r"cathode", " ".join(w), re.I) for w in words):
        return None, "the reads do not both find the cathode marked, one of them at the flat side, the dot or the shorter lead"
    return lamp[4], (f"a round {lamp[4][5:-4]} mm two-lead LED, leads {PITCH} mm apart, the cathode marked on the maker's "
                     "drawing: KiCad's own land and symbol for that lamp (pad 1 = cathode, at the flat side)")
