"""One plain two-lead diode whose package only its own datasheet names (SDM10U45-7-F, 2026-12-23: the part search gives no
case, and the drawing numbers no lead, so a read has no pin list and nothing was built).

A line of the parts list that names the case gets the checked D_* land and the diode symbol, whose pin and pad 1 are the
cathode, with no read at all. land() asks the datasheet's own text for the same three facts: it is one plain diode (its
title), in this case (the only one it names), with the cathode at the band. The drawing, read twice, then has to have that
land's size. Never the read's own pads: their numbers would be the reader's choice, and the diode could be turned."""
import re

TITLE = re.compile(r"\b(?:DIODES?|RECTIFIERS?)\b", re.I)
# a title of one plain diode, word by word; any other (dual, array, bridge, TVS, PIN, tunnel, bidirectional, LED ...) is
# not known to be one
WORDS = set("""surface mount mounted schottky barrier switching diode rectifier zener silicon epitaxial planar small signal fast
    high speed low vf voltage forward drop leakage power ultra super general purpose recovery trench smd current ultrafast superfast
    ultra-fast high-speed high-voltage low-voltage regulator plastic chip glass passivated the a in data sheet datasheet product""".split())
SIZE = re.compile(r"\d+(?:\.\d+)?(?:m?a|m?v|m?w|kv|amps?|volts?|watts?)?|/|&|-", re.I)
CASE = re.compile(r"\b(?:SO[DT]-?\s?\d+\w*(?:-\d+\w*)?|SC-?\d{2}\w*|DO-?\s?\d{2,3}\w*|SM[ABC]F?|(?:Mini|Micro)-?MELF|MELF|TO-?\d{2,3}\w*|"
                  r"\w*DFN\w*(?:-\d+)?|QFN\w*|DSN\w*|PowerDI\w*|SMPC|TSSOP\S*|SOIC\S*|LL-?\d{2}|\d{4} ?(?:chip|case|package))\b", re.I)
CASE_LINE = re.compile(r"^\W*(?:case|package)(?:\s+style|\s+type)?\s*:\s*(?:JEDEC\s+)?([A-Za-z]+-?\d+[A-Za-z]*)\s*\.?(?:\s+molded plastic\.?)?\s*$", re.I | re.M)
BAND = re.compile(r"cathode band\b|(?:color |colour )?band (?:denotes|indicates|marks|on|at) (?:the )?cathode|cathode (?:is )?(?:marked|indicated|denoted) by (?:a |the )?"
                  r"(?:color |colour |polarity |laser )*band", re.I)
NOT_BAND = re.compile(r"no cathode band|anode band|band (?:denotes|indicates|marks|on|at) (?:the )?anode|bi-?directional|(?:without|not) (?:a |the )?(?:cathode )?band|"
                      r"\banode\b[^.;:\u2022]{0,60}\bband\b|\bband\b[^.;\u2022]{0,60}\banode\b", re.I)       # (any sentence with both)
# "reverse" is a word of every diode's sheet: these are what it may stand before; before any other word (polarity, version, type,
# mount, nothing at all) the sheet may sell the part the other way round too
REVERSE = re.compile(r"\brevers\w*(?:[\W\d_]*([a-z]+))?", re.I)
ELECTRICAL = re.compile(r"voltages?|currents?|recover\w*|leakage|bias\w*|breakdown|blocking|stand|standoff|working|peak|repetitive|dc|max(?:imum)?|min(?:imum)?|typ(?:ical)?|rms|applied|engineer|"
                        r"power|energy|surge|avalanche|pulse|charge|capacitance|characteristics?|transfer|operation|zener|v|i|[vi]rw?m?s?|trr", re.I)
GUARDED = re.compile(r"\brevers\w*[\s-]+(?:polarity|battery)[\s-]+protect\w+|\bprotect\w*\s+(?:against|from)\s+(?:a\s+)?revers\w*[\s-]+(?:polarity|battery)\b", re.I)
OTHER_WAY = re.compile(r"\bopposite\b|\binvert\w*|\binverse\b|\bother (?:way|end)\b|\b(?:swapped|exchanged|interchanged)\b|\b(?:both|either|two|normal|standard|alternat\w+|optional) polarit\w+|"
                       r"\bsuffix\w*\W{0,4}(?:letter\W{0,4})?R\b|\bR\W{0,4}suffix", re.I)
BODY_TOL = 0.15


def turned_version(text):
    """Does a sheet speak of a version with the poles the other way round ("suffix R: reverse polarity"), or of reversing in words
    that are not known? Then its band, flat or drawing is not known to be this part's. Protection against a reversed supply and a
    diode's reverse ratings are no such version."""
    flat = GUARDED.sub(" ", " ".join(str(text or "").split()))
    return bool(OTHER_WAY.search(flat)) or any(not ELECTRICAL.fullmatch(m[1] or "") for m in REVERSE.finditer(flat))


def _span(v):
    v = v if isinstance(v, dict) else {"nom": v}
    got = [v[k] for k in ("min", "nom", "max") if isinstance(v.get(k), (int, float)) and not isinstance(v.get(k), bool)]
    return (min(got), max(got)) if got else None


def title_kind(texts, part):
    """The diode symbol the headings of the datasheet's first page name ('D_Schottky'), or None: every heading line with
    the word diode or rectifier says one plain diode, and all of them the same one."""
    from . import stdparts as SP
    first = str((texts or {}).get(min(texts, default=1)) or "")
    head = re.split(r"(?im)^\W*(?:features|description|mechanical data|applications)\b", first)[0]
    lines = [" ".join(x.split()) for x in head.splitlines()]
    key = lambda s: re.sub(r"[^A-Z0-9]", "", str(s).upper())
    kinds = set()
    for line in (x for x in lines if TITLE.search(x) and not re.search(r"\u00a9|www\.|copyright|\bInc\b|Incorporated", x, re.I)):
        for w in re.split(r"[\s,()]+", line):
            w = w.strip(".:;\u00ae\u2122")
            if w and w.lower() not in WORDS and w.lower().rstrip("s") not in WORDS and not SIZE.fullmatch(w) and \
                    not (len(key(w)) >= 5 and key(part).startswith(key(w))):
                return None
        kinds.add(SP.single_diode_kind(line))
    return kinds.pop() if len(kinds) == 1 else None


def land(spec, checks, texts, part, said):
    """spec: the read's package in mm; checks: its cross-check's records; texts: {page: the PDF's text}; part: the part
    number; said: the part search's or the BOM's words for it -> (the checked land's name, the symbol, how) or (None, None, why)."""
    from . import stdparts as SP
    no = lambda why: (None, None, why)
    every = "\n".join(str(t or "") for t in (texts or {}).values())
    kind = title_kind(texts, part) if every.strip() else None
    if not kind:
        return no("its datasheet's title does not name one plain diode")
    if SP.single_diode_kind(said) != kind:
        return no(f"the part search does not call it the same diode ({str(said)[:60]!r})")
    named = {re.sub(r"\s", "", c).upper() for c in CASE_LINE.findall(every)}
    seen = {re.sub(r"\s", "", c).upper() for c in CASE.findall(every)}
    if len(named) != 1 or seen - named:
        return no("its datasheet does not name one case only")
    case = named.pop()
    name = SP.named_package(case, diode=True, kind="D")[0]
    if not str(name or "").startswith("D_") or SP.spec_pins(name) != 2:
        return no(f"no checked two-lead diode land is named {case}")
    flat = " ".join(every.split())
    if not BAND.search(flat) or NOT_BAND.search(flat):
        return no("its datasheet does not say that the band is the cathode")
    if turned_version(flat):
        return no("its datasheet speaks of a version with the opposite polarity")
    second = [c for c in checks or () if c.get("source") == "second read"]
    if any(c.get("status") == "disagreed" for c in checks or ()) or len(second) != 1 or second[0].get("status") != "agreed" or \
            not {"pin_count", "body_length", "body_width", "lead_span"} <= set(second[0].get("agreed") or ()) or second[0].get("doubts"):
        return no("the outline has no agreeing second read")
    if spec.get("pin_count") != 2 or spec.get("exposed_pad") or spec.get("unresolved"):
        return no("the read is not of a two-lead package, or left something open")
    t = SP.spec(name).get("pad_table") or {}
    body, pads = t.get("body"), t.get("pads") or []
    sizes, tips = sorted(filter(None, (_span(spec.get(k)) for k in ("body_length", "body_width")))), _span(spec.get("lead_span"))
    if not body or len(pads) != 2 or len(sizes) != 2 or not tips or abs(pads[0]["y"] - pads[1]["y"]) > 1e-6:
        return no("the outline gives no body and lead span to compare")
    want = sorted((abs(body["x2"] - body["x1"]), abs(body["y2"] - body["y1"])))
    outer = max(abs(p["x"]) + p["w"] / 2 for p in pads)
    inner = max(abs(p["x"]) - p["w"] / 2 for p in pads)
    if any(not lo - BODY_TOL <= w <= hi + BODY_TOL for (lo, hi), w in zip(sizes, want)) or \
            not inner < tips[0] / 2 or not tips[1] / 2 <= outer + 0.05:
        return no(f"the outline read is not {name}'s")
    return name, kind, (f"its datasheet's title names one plain diode, its text only the case {case} and the band as the cathode, and "
                        f"the outline read twice has that case's size: the checked {name} land and {kind}, pin and pad 1 the cathode, "
                        "as for a parts list that names the case")
