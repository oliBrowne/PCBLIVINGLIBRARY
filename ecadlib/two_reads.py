"""Two whole datasheet reads of one part by different models: did they build the same part, and did either say it guessed?

    judge(first, second) -> {"status": "agreed" | "disagreed" | "unchecked", "why": [...]}
    a read: {"model", "land" (.kicad_mod text), "pins" [(num, name)], "notes" [text]}

Agreed needs all of this, and anything short of it says why:
  the models are different (two reads by one model make the same mistake: KBU4A, 2026-12-08)
  both reads built a land: the same pad numbers, places, sizes and holes (same_copper)
  the body stands on the same side of the pads (S10B-PH-K's shell, drawn on the wrong side by one read, had
  every pad right)
  both list the same pins, with the same names and active-low marks (crosscheck.compare_pins, same_names)
  neither read says in its notes that it chose what the page does not print (guesses): two models fall back on the same
  convention, so agreeing on a guess proves nothing (FTSH-105, a header whose page prints no pin 1; 2026-12-22)
  neither read says a name is printed with a bar over it and then lists the name without one (bars_in_notes)
  every number the footprint stands on is printed in the PDF, all of them on one page (a page that shows a pad layout,
  when the read gives the pads), and every hole passes its lead (sizes_not_printed). The notes alone cannot tell: a read can choose a size and not say so (review 2026-12-22)

Measured 2026-12-22 on 187 parts read by two Claude models: 46 agree, and none of them had a wrong pin or a pad in a
wrong place when checked against the datasheet or KiCad's part (88 agreed before the numbers and whole names were checked,
none wrong either). Two models that misread a printed page the same way still agree. The notes are free text, so the
words that tell a guess are wide: a needless hold is the price."""
import re

PLACE = SIZE = 0.05  # mm, after centring: two reads of one drawing copy the same numbers (another source's land: 0.15)
OUTLINE = 0.5        # mm: the same courtyard edge; two reads round a body's size differently, a body on the other side is mm off
_NOT = r"(?:not|never|no longer|isn't|aren't|wasn't|weren't|doesn't|don't|does not|do not)"
_NOT_PRINTED = _NOT + (r" (?:\w+ ){0,2}?(?:print|number|mark|give|show|state|label|identif|indicat|specif|dr[ae]w|nam|say|designat)\w*")
_PIN = r"(?:pins?|pads?|terminals?|electrodes?|contacts?|leads?|positions?)"
_ASSUMED = r"(?:assign|assum|infer|guess|convention|arbitrar|chosen|chose|usual|by default|taken|placed|put|presum)\w*"
# the page prints no pin numbers, or the read gave them itself. Wide on purpose: a needless hold, never a shared guess
_NUMBERS = re.compile(
    rf"(?i)\bno {_PIN}[ -]*(?:number|numbering|\d)|\bprints? no {_PIN}|\bunnumbered\b|\bnumbers? no {_PIN}"
    rf"|\b{_PIN}(?: ?\d+)?\b[^.;]{{0,40}}?(?<![A-Za-z]){_NOT_PRINTED}|(?<![A-Za-z]){_NOT_PRINTED}[^.;]{{0,30}}\b{_PIN}\b"
    rf"|\b(?:numbering|numbers?|numbered|rows?)\b[^.;]{{0,60}}\b{_ASSUMED}|\b{_ASSUMED}[^.;]{{0,30}}\b(?:numbering|numbers?|numbered)\b"
    rf"|\bstandard (?:left|numbering|order)|\b(?:numbered|assigned|counted) (?:from |by position |left|here|in|along|counter|clockwise)")
# the read chose where pin 1 is or which end is positive: wrong is a part turned round
_TURNED = re.compile(
    rf"(?i)\b(?:{_PIN} 1|pin one)\b(?![=:])[^.;]{{0,40}}?(?:\b{_ASSUMED}|{_NOT_PRINTED})|\b{_ASSUMED}[^.;]{{0,20}}\b{_PIN} 1\b"
    rf"|\b(?:orientation|polarity|cathode|anode|positive|negative|plus)\b[^.;]{{0,50}}?(?:{_NOT_PRINTED}|\b{_ASSUMED}|\bunknown\b)"
    rf"|(?:{_NOT_PRINTED}|\b{_ASSUMED})[^.;]{{0,30}}\b(?:orientation|polarity|cathode|anode)\b"
    r"|\bpolarity must come\b|\bno \+/- mark|\+ (?:is )?(?:taken|assumed)")
# anything else a pad or a pin stands on that the read chose: names or numbers by position do not excuse it
_CHOSEN = r"(?:assum|infer|guess|arbitrar|presum|chosen|chose|usual|typical pinout|not certain|unsure|unclear)\w*"
_FACT = (r"(?:names?|pin-?outs?|functions?|assignments?|views?|top|bottom|pitch|spacing|holes?|drills?|pads?|lands?|copper|"
         r"footprint|package|variant|mirror\w*)")
_FACTS = re.compile(rf"(?i)\b{_CHOSEN}(?:[^.]|\.\d){{0,60}}\b{_FACT}\b|\b{_FACT}\b(?:[^.]|\.\d){{0,60}}\b{_CHOSEN}")
_NO_POLARITY = re.compile(r"(?i)\bnon[- ]?polar|\bno polarity\b|\bnot (?:\w+ or )?polari[sz]ed\b|\bunpolari[sz]ed\b")
_BAR = re.compile(r"(?i)\b(?:over|under)?-?bars?\b|\boverbars?\b|\boverlin(?:e|es|ed)\b|\boverscor\w*|\bmacron\b|\bline (?:above|over)\b")
_HIGH = re.compile(r"(?i)\bactive[- ]high\b|\blogic high\b|\bno (?:over)?bar\b|\bwithout (?:an? )?(?:over)?bar\b")


def _notes(read):
    n = read.get("notes") or []
    return [str(x) for x in ([n] if isinstance(n, str) else n)]


def _real_name(num, name):
    """The name says what the pin does: not blank, nor only a number under some word (P1, Contact 1, Circuit 1)."""
    s = re.sub(r"(?i)^(?:pins?|p|pads?|terminals?|contacts?|circuits?|positions?|ways?|ch|no\.?|#)[ _#.-]*(?=\d+$)", "", str(name or "").strip())
    return bool(s) and not s.isdecimal() and s != str(num) and bool(re.search(r"[A-Za-z+\-~\u2212]", s))


def guesses(read, strict=False):
    """What the read says it chose itself and a board would suffer from -> [text]. A number the page does not print
    does no harm where every pin has a printed name (G, S and D by their places) or the part has two equal ends.
    strict: only half the part comes from the read, so the other half's pin numbers are somebody else's: names help no
    more."""
    pins, notes = list(read.get("pins") or ()), _notes(read)
    out = [f"the read chose something the page leaves open: {n[:160]}" for n in notes if _FACTS.search(n)][:1]
    named = bool(pins) and all(_real_name(n, s) for n, s in pins) and not strict
    equal_ends = len(pins) == 1 or len(pins) == 2 and any(_NO_POLARITY.search(n) for n in notes) and \
        not any(re.search(r"(?i)[ak+\-]|cath|anod", str(s or "")) for _, s in pins)
    if equal_ends:
        return out
    turned = [n for n in notes if _TURNED.search(n)]
    numbers = [n for n in notes if _NUMBERS.search(n)]
    if turned:
        out.append(f"the read chose how the part is turned: {turned[0][:160]}")
    elif numbers and not named and not out:
        out.append(f"the read numbered the pins itself: {numbers[0][:160]}")
    return out


def bars_in_notes(pins, notes):
    """{pin number: name with its mark} for pins the read's own notes call printed with a bar and its list gives none
    ("Pin 1 is printed CS with an overbar", pin 1 "CS": MCP4131, by two models). Only a bar on the page counts, not
    "active low" alone; a clause that also says active high is left alone (TPS2051B's shared drawing)."""
    from .eval.score import active_low
    names, out = [str(s or "") for _, s in pins or ()], {}
    marked = {m for s in names for m in re.findall(r"~\{([^{}]*)\}", s)} | {s.strip("/#") for s in names if s.strip("/#") != s}
    said = []
    for n in [notes] if isinstance(notes, str) else notes or ():
        both = re.search(r"(?i)\ball enables are active high\b", str(n))      # one note about one shared drawing
        said += [c for c in re.split(r"(?<=[.;])\s+", str(n)) if _BAR.search(c) and not _HIGH.search(c) and not both]
    for num, name in pins or ():
        s = str(name or "").strip()
        parts = s.split("/")
        by_number = [c for c in said if re.search(rf"(?i)\bpins?\b(?:[\s,]|and|\d)*(?<!\d){re.escape(str(num))}(?!\d)", c)]
        for i, word in enumerate(parts):
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", word) or active_low(word, names) or "" in parts:
                continue
            if word in marked:                        # a pair, G and its barred twin (AM26LS31CN): the bar is the other's
                continue
            if any(re.search(rf"(?<![A-Za-z0-9_~{{/]){re.escape(word)}(?![A-Za-z0-9_#}}])", c) for c in said) or \
                    by_number and len(parts) == 1 and not any(m in c for c in by_number for m in marked):
                out[str(num)] = "/".join(parts[:i] + ["~{" + word + "}"] + parts[i + 1:])
                break
    return out


_INCH = 25.4
# a page that shows where the pads go: only its numbers prove a pad (any table, graph or note prints "1.0" and "2.0")
_LAND_PAGE = re.compile(
    r"(?i)land[\s-]*(?:pattern|dimension|layout|size)|(?:pad|board|pcb|p\.?\s?c\.?\s?b?\.?(?:\s*board)?|copper)[\s-]*(?:layout|pattern|dimension)"
    r"|foot[\s-]*pattern|(?:recommended|suggested|soldering|mounting|pcb|p\.?c\.?b?\.?)\s+(?:\w+\s+)?footprint|footprint\s+(?:information|dimension|layout|for\s+(?:reflow|wave))|solder(?:ing)?[\s-]*(?:pad|land|pattern)|mounting[\s-]*(?:pad|hole|pattern)"
    r"|p\.?\s?c\.?\s?(?:b\.?|board)?\s*mounting|pcb pad|recommended (?:pcb|layout|lands?|holes?|p\.?c\.?)|hole layout|drilling")

_BODY_PAGE = re.compile(r"(?i)\boutline|mechanical|\bdimensions?\b|package\s+(?:drawing|information|details)|\bsymbol\b[\s\S]{0,80}\bmax")
_NO_LENGTH = r"(?!\s?(?:[munpk\u00b5\u03bcMG]?(?:V|A|W|Hz|F|H|s|S|\u03a9|\u2126|ohm)(?![A-Za-z])|\u00b0|%))"      # 1.8 V, 0.25 ns: no size


def _printed(text):
    """The sizes in a page's text, in reading order: numbers with a decimal point (or NXP's comma), or whole ones with
    mm. Not a tolerance ("\u00b10.05"), and not a bare whole number: that is as likely a pin, a page or a footnote."""
    t = re.sub(r"(?:\u00b1|\+/-|\+-)\s*\d*[.,]?\d+", " ", str(text or ""))
    t = re.sub(r"(?<![\d.,])(\d{1,2}),(\d{2,3}|(?<=0,)\d)(?![\d,])", r"\1.\2", t)
    return [float(m[1]) for m in re.finditer(r"(?<![\d.])(\d{0,3}\.\d{1,4}|\d{1,3}(?=\s?mm\b))(?!\d)" + _NO_LENGTH, t)]


def _tolerances(text):
    """The numbers a page prints after a plus-minus sign (mm; an inch one is as good in mm)."""
    got = [float(m[1].replace(",", ".")) for m in re.finditer(r"(?:\u00b1|\+/-|\+-)\s*(\d*[.,]?\d+)", str(text or ""))]
    return got + [t * _INCH for t in got if t < 0.1]


def _is_printed(v, seq):
    """v (mm) is one of a page's numbers, in mm or in inches, or the middle of two that stand side by side (a table's
    min and max: Silicon Labs prints 1.25 1.35, and the read takes 1.30)."""
    near = lambda n: abs(n - v) < 0.0051 or 0.004 < n < 2 and abs(n * _INCH - v) < 0.0131
    return any(near(n) for n in seq) or \
        any(0 < abs(a - b) <= min(0.25 * max(a, b), 0.21) and near((a + b) / 2) for a, b in zip(seq, seq[1:]))


def _lead_max(spec):
    """The widest the lead gets (mm), 0 when the read gives no width."""
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    w = spec.get("terminal_width")
    if isinstance(w, dict):
        vals = [w.get(k) for k in ("min", "nom", "max")]
        vals.append(w["nom"] + w["tol"] if num(w.get("nom")) and num(w.get("tol")) else 0)
    else:
        vals = w if isinstance(w, (list, tuple)) else [w]
    return max((v for v in vals if num(v)), default=0)


def _states_pads(spec):
    """The read gives pads or holes itself. Without any, ecadlib works the land out from the body and the leads."""
    return bool(spec.get("pad_table") or spec.get("drill") or spec.get("land_diameter")
                or any(v for v in (spec.get("land") or {}).values()))


def _unproven_axis(pads, seq):
    """Pads along one axis [(centre, size)] -> a distance that no printed number gives, or None. Two places are tied
    when the distance between their middles, their near edges or their far edges is printed; all must hang together.
    A place halfway between two tied ones (an exposed pad) needs no number of its own."""
    at = {}
    for c, size in pads:
        at.setdefault(round(c, 3), set()).add(round(size, 3))
    left = sorted(at)
    keys = [left[0]]
    for c in left[1:]:                                # one place read twice with rounding between
        if c - keys[-1] < 0.006:
            at[keys[-1]] |= at[c]
        else:
            keys.append(c)
    tied, todo = {keys[0]}, set(keys[1:])
    known = {}

    def says(d):
        d = round(d, 3)
        if d not in known:
            known[d] = d > 0.02 and _is_printed(d, seq)
        return known[d]
    while todo:
        hit = next((c for c in sorted(todo) for t in sorted(tied, key=lambda q: abs(q - c)) if says(abs(c - t)) or any(
            says(abs(c - t) + k * (a + b) / 2) for a in at[c] for b in at[t] for k in (1, -1))), None)
        if hit is None:                               # the middle: of the tied ones, or a new one whose far twin is tied
            hit = next((c for c in todo for t in tied if any(abs((t + u) / 2 - c) < 0.006 for u in tied if u != t)), None)
        if hit is None:                               # ends tied to each other but not to the first place: 1-3, then 2
            pair = next(((c, d) for c in todo for d in todo if c < d and abs((c + d) / 2 - (min(tied) + max(tied)) / 2) < 0.006
                         and (says(d - c) or any(says(d - c + k * (a + b) / 2) for a in at[c] for b in at[d] for k in (1, -1)))), None)
            if pair is None:
                c = min(todo)
                return min(abs(c - t) for t in tied)
            tied |= set(pair)
            todo -= set(pair)
            continue
        tied.add(hit)
        todo.discard(hit)
    return None


def _body_facts(spec):
    """Every length the read gives for the package, its heights apart: {min, nom, max} or a bare number, the exposed
    pad's sides and a lead form's own fields among them."""
    out = []
    for k, v in spec.items():
        if k in ("land", "pad_table") or "height" in k or "standoff" in k:
            continue
        if isinstance(v, dict) and not {"min", "nom", "max"} & set(v):
            out += _body_facts(v)
        elif isinstance(v, (dict, list, tuple)) or isinstance(v, float) or k.startswith("pitch"):
            out.append(v)
    return out


def _body_unproven(spec, seq, tols=()):
    """The body and lead dimensions the land is worked out from that a page does not print -> [mm]. A range whose ends
    are not printed ("4.9 \u00b1 0.1", read as 4.8 to 5.0) needs its middle and its tolerance."""
    near = lambda t: any(abs(t - x) < 0.0061 for x in tols)
    out, num = [], lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    for v in _body_facts(spec):
        given = [x for x in ((v.get(k) for k in ("min", "nom", "max")) if isinstance(v, dict) else v if isinstance(v, (list, tuple)) else [v])
                 if num(x)]
        miss = [x for x in given if not _is_printed(x, seq)]
        lo, hi = min(given, default=0), max(given, default=0)
        if miss and hi > lo and _is_printed((lo + hi) / 2, seq) and near((hi - lo) / 2):
            miss = []
        tol = v.get("tol") if isinstance(v, dict) else None
        if num(tol) and tol and not near(tol):
            miss.append(tol)
        out += miss
    return out


def sizes_not_printed(spec, pages, land=None, dip=False):
    """Why a read's footprint is not the datasheet's own numbers, or None. pages: {page: its text}; land: the
    .kicad_mod text built from spec. Where the read gives the pads, one page that shows a pad layout must print every
    pad and hole size and tie every pad's place to the others; where ecadlib works them out, one page must print the
    body and lead dimensions they come from. A drawing that is a picture has no text, and nothing here can tell its
    numbers from invented ones: that is said too. dip: the pads and holes are KiCad's DIP ones, so only their places are
    looked up. What this cannot see: a misread both reads share of a number that is printed, and a pad or a peg hole
    both leave out."""
    from . import librarian as L
    if not land:
        return "no footprint to look up"
    table = spec.get("pad_table") or {}
    if any(q.get("polygon") for q in [table.get("default_pad") or {}, *(table.get("pads") or ()), *(table.get("arrays") or ())]):
        return "a pad drawn as a polygon is not looked up"
    pads = [(str(p[0]), *map(float, (p[1], p[2], p[3], p[4], p[6], p[7]))) for p in L.land_holes(land)]
    if dip:
        left = [[d for d in (_unproven_axis([(p[1 + i], p[3 + i]) for p in pads], _printed(t)) for i in (0, 1)) if d]
                for t in (pages or {}).values() if _BODY_PAGE.search(t or "")]
        best = min(left, key=len, default=None)
        return None if best == [] else "the spacing of the pins is not printed" + (f": {best[0]:g} mm" if best else "")
    lead = _lead_max(spec)
    for n, _, _, _, _, hw, hh in pads:
        if n and max(hw, hh) and max(hw, hh) <= lead:
            return f"a {max(hw, hh):g} mm hole for a lead of up to {lead:g} mm"
    if not _states_pads(spec):
        if spec.get("pin_positions"):
            return "the read places the pins itself, which is not looked up"
        if str(spec.get("package_type") or "").startswith("pin_header"):
            return "the read gives no hole or pad size, so they would be ecadlib's usual ones"
        best = min((_body_unproven(spec, _printed(t), _tolerances(t)) for t in (pages or {}).values() if _BODY_PAGE.search(t or "")),
                   key=len, default=None)
        if best is None:
            return "no page whose text gives the package's dimensions"
        return "not in the PDF's text on one page: " + ", ".join(f"{v:g}" for v in best[:6]) + " mm" if best else None
    best = None
    for text in (pages or {}).values():
        if not _LAND_PAGE.search(text or ""):
            continue
        seq = _printed(text)
        body = [x for k in ("body_length", "body_width") for v in [spec.get(k)] for x in (v.values() if isinstance(v, dict) else [v])
                if isinstance(x, (int, float))]
        apart = [x for x in seq if not any(abs(x - b) < 0.0051 for b in body)]      # a body's side is no pad spacing
        why = set()
        for i in (0, 1):                              # x with w, y with h
            line = [(p[1 + i], p[3 + i]) for p in pads]
            for size in {round(p[3 + i], 3) for p in pads}:
                if _is_printed(size, seq):
                    continue
                # not printed itself, but what lies between two printed edges: (outer - inner) / 2
                mine = [c for c, s in line if round(s, 3) == size]
                spans = {round(max(mine) - min(mine), 3)} - {0.0}
                if not any(_is_printed(d + size, seq) and _is_printed(d - size, seq) for d in spans if d > size):
                    why.add(size)
            far = _unproven_axis(line, apart)
            if far:
                why.add(round(far, 3))
        why |= {round(h, 3) for p in pads for h in p[5:7] if h and not _is_printed(h, seq)}
        if best is None or len(why) < len(best):
            best = why
    if best is None:
        return "no page whose text shows a pad layout"
    return "not on one page that shows a pad layout: " + ", ".join(f"{v:g}" for v in sorted(best)[:6]) + " mm" if best else None


def _turned(box, k):
    for _ in range(k):
        x0, y0, x1, y1 = box
        box = (-y1, x0, -y0, x1)
    return box


def same_copper(a, b):
    """Why two .kicad_mod texts are not one land drawn by two reads, or None: every pad's number, place, size and hole
    within PLACE / SIZE, and the courtyard the same way round them (a connector's body on the wrong side of its pin row
    moves no pad), both turned alike."""
    from . import footprint_bench as B, librarian as L

    def centred(text):
        pads, c = [(str(p[0]), *map(float, (p[1], p[2], p[3], p[4], p[6], p[7]))) for p in L.land_holes(text)], B.numbers(text)["courtyard"]
        cx, cy = ((min(p[i] for p in pads) + max(p[i] for p in pads)) / 2 for i in (1, 2))
        return [(n, x - cx, y - cy, *r) for n, x, y, *r in pads], c and (c[0] - cx, c[1] - cy, c[2] - cx, c[3] - cy)
    try:
        (pa, ca), (pb, cb) = centred(a), centred(b)
    except Exception as e:                            # noqa: BLE001 -- a land that cannot be measured agrees with none
        return f"pads: not readable ({type(e).__name__})"
    if sorted(p[0] for p in pa) != sorted(p[0] for p in pb):
        return "pads: other pad numbers"
    if not ca or not cb:
        return "outline: a footprint has no courtyard"
    lim = (PLACE, PLACE, SIZE, SIZE, SIZE, SIZE)
    worst = None
    for k in range(4):
        left = list(pb)
        for n, x, y, w, h, hw, hh in pa:
            for _ in range(k):
                x, y, w, h, hw, hh = -y, x, h, w, hh, hw
            hit = next((q for q in left if q[0] == n and all(abs(u - v) <= t + 1e-6 for u, v, t in
                                                             zip((x, y, w, h, hw, hh), q[1:], lim))), None)
            if hit is None:
                break
            left.remove(hit)
        else:
            off = max(abs(p - q) for p, q in zip(_turned(ca, k), cb))
            worst = off if worst is None else min(worst, off)
    if worst is None:
        return f"pads: a pad's place, size or hole differs by more than {PLACE:g} mm"
    return f"outline: the body stands elsewhere ({worst:.2f} mm)" if worst > OUTLINE else None


_LEG = {"CATHODE": "K", "ANODE": "A", "GATE": "G", "SOURCE": "S", "DRAIN": "D", "BASE": "B", "COLLECTOR": "C", "EMITTER": "E",
        "ENABLE": "EN", "GROUND": "GND", "INPUT": "IN", "OUTPUT": "OUT", "PLUS": "+", "MINUS": "-"}
_EP = {"EP", "EPAD", "PAD", "EXPOSED", "THERMAL", "POWERPAD", "HEATSINK", "DAP", "SLUG"}
_MINUS = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"), "-")


def _told(name):
    """The functions a pin name gives, in order, each with its own sign: "REFIN1(\u2212)" and "-REFIN1" are REFIN1-,
    "OUT (P)" is OUTP."""
    from .house_style import pin_low
    s = str(pin_low(str(name or ""))[0] or name or "").translate(_MINUS).upper().replace("\uff0b", "+")
    s = re.sub(r"\b(?:NO CONNECT(?:ION)?|NOT CONNECTED|N/C|N\.C\.)(?!\w)", "NC", s)
    s = re.sub(r"(?<=[A-Z0-9])\s*[(\[{]\s*([+\-PN])\s*[)\]}]", r"\1", s)
    s = re.sub(r"(?<=[A-Z0-9])-(?=[A-Z0-9])", "/", s)                     # PA0-WKUP: a hyphen, not a minus
    out = [_LEG.get(t, t) for t in re.split(r"[^A-Z0-9+\-]+", s) if t]
    out = [re.sub(r"^([+\-])([A-Z0-9]+)$", r"\2\1", t) for t in out]
    return [t for i, t in enumerate(out) if t not in out[:i]]


def told_alike(first, second):
    """The name that goes out says nothing the other read does not: the same functions, or the first read's are some of
    the other's and both start with the same one ("LGATE" / "LGATE/OCS"; not "LGATE/PGOOD" / "LGATE", nor "PA9" /
    "PA11 [PA9]"). Words for the exposed pad say no function, so "SGND/EPAD" is SGND, but "EP (VIN)" is not "EP".
    crosscheck.names_agree is content with one name in common: it asks if two reads mean one part."""
    full, other = _told(first), _told(second)
    a, b = [t for t in full if t not in _EP], [t for t in other if t not in _EP]
    if not full or not other or not a and not b or a == b:
        return True                                   # (blank or marks alone: same_names' own rules)
    glued = lambda ts: "".join(ts) if not any(x[-1].isdigit() and y[0].isdigit() for x, y in zip(ts, ts[1:])) else ts
    if glued(a) == glued(b):                          # VCC_5V / VCC5V, but P1_10 is not P11_0
        return True
    return bool(a and b) and a[0] == b[0] and set(a) <= set(b)


def same_names(a, b):
    """What crosscheck.compare_pins leaves open between two pin lists -> [text]: a name only one read gives, + and - (it
    normalises both away), a mark or a leading N that only one read has (EN, NEN), and one name's words in another order."""
    from . import crosscheck as CC
    out, other = [], {str(n): str(s or "").strip() for n, s in b}
    plain = lambda s: re.sub(r"[^A-Z0-9+\-~]", "", s.upper().replace("\u2212", "-").replace("\u223c", "~"))
    tokens = lambda s: [t for t in re.split(r"[^A-Z0-9+\-~]+", s.upper()) if t]
    star = lambda s: bool(re.search(r"[*\u0304\u0305\u033f]", s))
    for n, s in a:
        x, y = str(s or "").strip(), other.get(str(n), "")
        if _real_name(n, x) != _real_name(n, y):
            out.append(f"pin {n}: only one read names it ({x or 'blank'} / {y or 'blank'})")
        elif tokens(x) != tokens(y) and sorted(tokens(x)) == sorted(tokens(y)) or star(x) != star(y):
            out.append(f"pin {n}: {x} / {y}")         # "GND (S)" and "S (GND)": which is the pin's own name?
        elif (not CC.norm_pin_name(x) or not CC.norm_pin_name(y)) and plain(x) != plain(y):
            out.append(f"pin {n}: {x} / {y}")
        elif plain(x) != plain(y) and re.sub(r"[+\-~]", "", plain(x)) in ("N" + re.sub(r"[+\-~]", "", plain(y)),) or \
                plain(x) != plain(y) and "N" + re.sub(r"[+\-~]", "", plain(x)) == re.sub(r"[+\-~]", "", plain(y)):
            out.append(f"pin {n}: {x} / {y}")
        elif not told_alike(x, y):
            out.append(f"pin {n}: {x} / {y}")
    return out


def model_id(name):
    """One name for one model: "openrouter:anthropic/claude-opus-5.5", "claude-opus-5-5-20261001" and
    "us.anthropic.claude-opus-5-5-v1:0" are claude-opus-5-5."""
    from .datasheet import base_model
    s = str(base_model(name) or "").strip().lower()
    s = re.sub(r"\[[^\]]*\]$", "", s)
    s = re.sub(r"^.*/", "", s)
    s = re.sub(r"^[a-z][\w-]*:(?=[a-z])", "", s)
    s = re.sub(r"(?:@.*|-latest|:\w+|-v\d+(?::\d+)?|-\d{8}|-\d{4}-\d\d-\d\d)$", "", s).replace(".", "-")
    m = re.search(r"claude-.*", s)
    return m[0] if m else s


def _mask(spec):
    """The mask, paste and keep-out figures a read gives, which same_copper does not see."""
    out, table = {k: v for k, v in (spec.get("land") or {}).items() if "mask" in k and v}, spec.get("pad_table") or {}
    if table.get("keepouts"):
        out["keepouts"] = table["keepouts"]
    for q in [table.get("default_pad") or {}, *(table.get("pads") or ()), *(table.get("arrays") or ())]:
        for k, v in q.items():
            if v and ("mask" in k or "paste" in k):
                out.setdefault(k, []).append(v)
    return out


def of_result(res, model, pages=None):
    """datasheet.process()'s result as a read for judge(): the land its own numbers build and the symbol's pins.
    pages: {page: text} of the PDF, for sizes_not_printed."""
    from . import datasheet as D, ds_route as DR, footprint_gen as F, librarian as L
    spec = res["spec"]
    dip = D.standard_dip_holes(spec) if spec.get("pad_table") else None      # KiCad's DIP holes, not the read's
    try:
        land = F.build(dip or spec)[0]
    except Exception:                                 # noqa: BLE001 -- blanks or numbers that don't add up: no land
        land = None
    return {"model": model, "land": land, "notes": (res.get("sidecar") or {}).get("notes"), "hold": D.read_hold(res),
            "unresolved": DR.open_unresolved(spec), "sizes": sizes_not_printed(spec, pages, land, bool(dip)),
            "mask": _mask(spec),
            "unsure": [str(r) for r in res.get("needs_review") or () if L.unsure_read(r) and not L.WORD_ONLY.fullmatch(str(r))],
            "pins": [(p["num"], p["name"]) for p in (res.get("symbol") or {}).get("pins") or []]}


def judge(first, second, strict=False):
    """strict: the part built takes only its footprint or only its symbol from the read (guesses)."""
    from . import crosscheck as CC
    a, b = str(first.get("model") or ""), str(second.get("model") or "")
    if not a or not b or model_id(a) == model_id(b):
        return {"status": "unchecked", "why": ["both reads are by the same model" if a and b else "a read does not say its model"]}
    for r in (first, second):
        if not r.get("land") or not r.get("pins"):
            return {"status": "unchecked", "why": [f"{r['model']} gave no " + ("pins" if r.get("land") else "footprint")]}
    diff = [f"{d['field']}: {d['first']} / {d['second']}" for d in CC.compare_pins(first["pins"], second["pins"])]
    diff = diff or same_names(first["pins"], second["pins"])
    copper = same_copper(first["land"], second["land"])
    if copper:
        diff.append(copper)
    if (first.get("mask") or {}) != (second.get("mask") or {}):
        diff.append("mask: the reads give other solder mask, paste or keep-out figures")
    if diff:
        return {"status": "disagreed", "why": diff}
    doubt = []
    for r in (first, second):
        if r.get("hold") or r.get("unresolved") or r.get("unsure"):
            doubt.append(f"{r['model']}: " + str(r.get("hold") or r.get("unsure") and r["unsure"][0]
                                                or "left open: " + ", ".join(r["unresolved"]))[:200])
        if "sizes" not in r or r["sizes"]:            # never looked for is not printed
            doubt.append(f"{r['model']}: pad sizes " + (r.get("sizes") or "were not looked for in the PDF"))
        doubt += [f"{r['model']}: {g}" for g in guesses(r, strict)]
        doubt += [f"{r['model']}: pin {n} is printed with a bar ({s}) and listed without one"
                  for n, s in bars_in_notes(r["pins"], r.get("notes")).items()]
    if doubt:
        return {"status": "unchecked", "why": doubt}
    return {"status": "agreed", "why": [f"{a} and {b} built the same pads and named the same {len(first['pins'])} pins"]}
