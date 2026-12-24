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

# what the part search may call it, word by word: any other word (infrared, bi-colour, blinking, a resistor, a holder, a
# phototransistor) is not known to be one plain lamp
COLOURS = {"red", "green", "blue", "yellow", "amber", "orange", "white"}
WORDS = COLOURS | {"led", "leds", "lamp", "single", "color", "colour", "standard", "through", "hole", "t/h", "th", "radial",
                   "round", "lens", "domed", "top", "dome", "clear", "water", "diffused", "transparent", "colorless", "tinted",
                   "hi-eff", "high", "efficiency", "super", "bright", "ultra", "hyper", "pure", "warm", "cool", "discrete",
                   "indication", "indicator", "visible", "light", "emitting", "diode", "t-1", "t-1-3/4", "3/4", "5mm", "3mm",
                   "5.0mm", "3.0mm", "mm", "5", "3", "-"}
CATHODE, ANODE = re.compile(r"^(?:k|c|cathode|cath|kathode)$", re.I), re.compile(r"^(?:a|anode)$", re.I)

# Which lead is the cathode is taken from a read's own sentences. A sentence that names the lens's flat, a dot, a notch or how
# long a lead is counts only when it says, in words that are all known, that the cathode is there: a list of what is allowed.
# Any other one ("the flat side is at the anode", "opposite the flat", "for the suffix P only", "at pin 2") holds the part
_Q = r"[\"'\u2018\u2019\u201c\u201d]?"
_POLE = rf"{_Q}\bcathode\b{_Q}(?:\s+(?:lead|terminal|side|pin))?"
_MARK = r"(?:flat(?:/dot)?|short(?:er)?|dot|notch)\b"
_AT = r"(?:(?:is|sits|stands|lies)\s+)?(?:(?:marked|labell?ed|identified|indicated)\s+)?(?:(?:at|on|by)\s+)?(?:the\s+)?"
_NUM = r"(?<![A-Za-z0-9_.])\d*\.?\d+"
PLACED = re.compile(r"\b(?:flat|dots?|notch\w*|short\w*|long(?:er|est)?)\b", re.I)
OTHER = re.compile(r"\b(?:chamfer\w*|bevel\w*|cut\w*|truncat\w*|indent\w*|tab|spot|stripe|band|ring|bar)\b", re.I)     # (beside a pole's name)
SHOWN = re.compile(rf"{_POLE}\s*[(:]?\s*{_AT}{_MARK}|\b(?:flat|dot|notch|short(?:er)?)(?:\s+(?:side|lead))?\s+"
                   rf"(?:denotes|marks|indicates|identifies|is(?:\s+(?:at|on))?)\s+(?:the\s+)?{_POLE}", re.I)
NOT_CATHODE = re.compile(r"\b(?:anode|positive|plus)\b|[\"'\u2018\u201c(]\s*(?-i:A)\s*[\"'\u2019\u201d)]|\b(?-i:A)\s+(?:lead|terminal|pin|side|is|at)\b|(?<!\d)\+(?![\d.\s/])", re.I)
# said of the pin list or of the drawing, not of where a lead is: taken out before the words are looked at
NEUTRAL = re.compile(
    r"\b(?:the\s+)?anode\s+(?:lead\s+)?(?:is|has)\s+the\s+longer(?:\s+(?:lead|one))?\b|"
    r"\bcathode\s+and\s+(?:the\s+)?anode(?:\s+leads?)?(?=\W*$)|\bshort[ -]?circuit\w*|"
    r"\bshort(?:er)?\s+than\s+the\s+other(?:\s+(?:one|lead))?\b|\bonly\s+an?\s+cathode\s+label\s+beside\s+one\s+lead\b|\bthe\s+only\s+marking\s+is\b|"
    r"\bno\s+(?:numbered\s+)?pin\s+(?:numbers?|names?|list|table)\s+(?:is|are|was|were)?\s*(?:printed|given|shown)\b|"
    r"\b(?:(?:pin|lead|terminal|cathode|anode/cathode|cathode/anode|numbers?|names?|and|or)\s+)*(?:numbers?|names?|order)\s+(?:(?:is|are|was|were)\s+)?"
    r"(?:not\s+(?:printed|given|assigned|shown)|left\s+blank)\b", re.I)
KNOWN = frozenset("""a an the of one on at is are and with it its so cathode lead leads lens flange body rim edge end view side flat dot
    notch short shorter drawing draws drawn datasheet package outline figure fig page pdf sent prints printed shows shown labels label labelled labeled
    marks mark marked denotes indicates indicated identifies identified called named sits stands lies mm in by""".split())
# (the lead beside the cathode is the other one: these words may stand before it only where it is the mark that is there)
BESIDE = r"\b(?:lead|one|side)\s+(?:is\s+)?(?:by|at|on|with|of)\s+(?:the\s+)?cathode|\b(?:by|with|of)\s+(?:the\s+)?cathode"
TURNED = re.compile(BESIDE + r"|\b(?:revers\w*|opposite|swap\w*|invert\w*|interchang\w*|vice|contrary|except\w*|unlike|other way|bottom view|differs?|variants?)\b", re.I)
NOT_MARKED = re.compile(r"\b(?:not|no|nor|never|without|neither|un\w+ed)\b", re.I)
ON_DRAWING = re.compile(r"\b(?:mark\w*|label\w*|unmarked|unlabell?ed|identif\w*|indicat\w*|shown|printed|polarity)\b", re.I)


def says_cathode_side(texts):
    """A read says that the drawing marks the cathode at the lamp's flat side, dot or shorter lead -> True; False when a
    sentence puts anything else there, or speaks of it in words that are not known, or says that the cathode is not marked;
    None when none speaks of it."""
    out = None
    for t in texts or ():
        for part in re.split(r"[.;](?=\s|$)|\n", str(t or "")):
            left = NEUTRAL.sub(" ", part)
            pole = re.search(r"\b(?:cathode|anode|polarity)\b", part, re.I)
            if TURNED.search(part) or NOT_CATHODE.search(left) and (PLACED.search(part) or re.search(r"\bmark", part, re.I)) or \
                    pole and NOT_MARKED.search(left) and ON_DRAWING.search(left):
                return False
            if PLACED.search(left) or pole and OTHER.search(left):
                if not SHOWN.search(left) or any(w not in KNOWN for w in re.findall(r"[^\W\d_\u00f8\u03c6\u2300]+", left.lower())) or "?" in left:
                    return False
                out = True
    return out


def _numbers(said):
    """The sizes a few printed words give: each number with a decimal point or a "mm", and one with what its tolerance adds; not
    the same size again in brackets, in inches (a bracket that says more, "(0.7 max)", is read)."""
    said = re.sub(r"\[[\d.,\s]*(?:in|\")?\s*\]|\([\d.,\s]*(?:in|\")?\s*\)", " ", re.sub(r"(?<=\d),(?=\d)", ".", str(said or "")))
    return [float(x) for x in re.findall(_NUM + r"(?=\s*mm\b)|(?<![A-Za-z0-9_.])\d*\.\d+", said)] + \
        [float(a) + float(b) for a, b in re.findall(rf"({_NUM})\s*(?:mm\s*)?(?:\+/-|\+|\u00b1)\s*(\d*\.?\d+)", said)]


def largest(value, label=""):
    """The largest size a dimension prints: its numbers, or its label's ("0.5 +0.25/-0.1", read as 0.5 alone) -> a number in
    the dimension's unit, or None."""
    v = value if isinstance(value, dict) else {"nom": value}
    got = [float(v[k]) for k in ("min", "nom", "max") if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool)]
    return max(got + _numbers(label)) if got else None


def second_sizes(pkg):
    """The largest lead and the hole a second read's own dims give, in mm: {"lead_max", "drill"}, each only when given."""
    from . import datasheet as D
    out = {}
    for d in pkg.get("dims") or () if isinstance(pkg.get("dims"), list) else ():
        if isinstance(d, dict) and d.get("name") in ("terminal_width", "drill") and D.TO_MM.get(d.get("unit")):
            try:
                v = D._wire_dim(d, d["name"])
            except D.DatasheetError:                  # a hole that cannot be read is not KiCad's
                v = {"nom": 0.0}
            big = largest(v, d.get("label")) if d["name"] == "terminal_width" else _nom(v)
            if big is not None:
                key = "lead_max" if d["name"] == "terminal_width" else "drill"
                out[key] = round(max(out.get(key, 0), big * D.TO_MM[d["unit"]]), 4)
    return out


# a hole or a land that a read speaks of beside its numbers: only KiCad's own, as any other is another lamp's or for bent leads
HOLES = re.compile(r"\b(?:holes?|drill\w*|land|layout|pcb|(?:pre)?formed|spread)\b", re.I)
THICK = re.compile(r"\bleads?\b.*\b(?:section|square|thick\w*|width|wide|diameter|kink)\b|\b(?:section|square|thick\w*|width|diameter)\b.*\bleads?\b", re.I)


def _sizes(words, of):
    """The sizes in mm that a read's sentences about something (of) print."""
    return [x for t in words for part in re.split(r"[.;](?=\s|$)|\n", t) if of.search(part) for x in _numbers(part)]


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


def land(spec, pins, notes, checks, said, text="", dims=None):
    """spec: the first read's package in mm; pins: its [(number, name)]; notes: its notes; checks: the cross-check's
    records, one of them the second read's (with crosscheck's second_two); said: the part search's or the BOM's words;
    text: the PDF's text layer; dims: the read's own record of each dimension, with its printed label -> (KiCad's land, how)
    or (None, why not)."""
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
    from .ds_route import spare_blank
    if any(not spare_blank(u) for u in spec.get("unresolved") or ()):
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
    from .plain_diode import turned_version
    if turned_version(text):
        return None, "its datasheet speaks of a version with the opposite polarity"
    words = [list(map(str, notes or ())), list(map(str, two.get("says") or ()))]
    label = lambda k: str(((dims or {}).get(k) or {}).get("label") or "")
    hole = _nom(spec.get("drill"))
    if any(h is not None and abs(h - HOLE) > 0.051 for h in (hole, two.get("drill"))) or spec.get("drill") is not None and hole is None:
        return None, "the maker's hole is not KiCad's 0.9 mm"
    if any(min(abs(x - y) for y in (HOLE, PITCH)) > 0.051 for w in words for x in _sizes(w, HOLES)):
        return None, "a read speaks of another hole or land than KiCad's"
    leads = [_nom(s.get("terminal_width")) for s in (spec, two)]
    unit = lambda k: {"in": 25.4, "mil": 0.0254}.get(((dims or {}).get(k) or {}).get("unit"), 1.0)
    big = [largest(spec.get("terminal_width")), two.get("lead_max"), *(x for w in words for x in _sizes(w, THICK) if x < PITCH - 0.1)]
    if leads[0] is not None:
        big.append(largest(leads[0] / unit("terminal_width"), label("terminal_width")) * unit("terminal_width"))
    own = hole is not None and any(abs(x * unit("drill") - HOLE) <= 0.051 for x in _numbers(label("drill")))
    if not any(leads) or any(w is not None and not 0.3 <= w <= LEAD for w in leads) or \
            not own and any(x is not None and x > LEAD + 1e-6 for x in big):       # (own: the maker prints that very hole for it)
        return None, "its lead is not known to go into a 0.9 mm hole"
    names = [str(n or "").strip() for _, n in pins or ()]
    if len(names) != 2 or sum(bool(CATHODE.match(n)) for n in names) != 1 or sum(bool(ANODE.match(n)) for n in names) != 1:
        return None, "the read does not name one cathode and one anode"
    sides = [says_cathode_side(w) for w in words]
    if False in sides or True not in sides or not all(re.search(r"cathode", " ".join(w), re.I) for w in words):
        return None, "the reads do not both find the cathode marked, one of them at the flat side, the dot or the shorter lead"
    return lamp[4], (f"a round {lamp[4][5:-4]} mm two-lead LED, leads {PITCH} mm apart, the cathode marked on the maker's "
                     "drawing: KiCad's own land and symbol for that lamp (pad 1 = cathode, at the flat side)")
