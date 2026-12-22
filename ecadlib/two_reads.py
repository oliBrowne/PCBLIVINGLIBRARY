"""Two whole datasheet reads of one part by different models: did they build the same part, and did either say it guessed?

    judge(first, second) -> {"status": "agreed" | "disagreed" | "unchecked", "why": [...]}
    a read: {"model", "land" (.kicad_mod text), "pins" [(num, name)], "notes" [text]}

Agreed needs all of this, and anything short of it says why:
  the models are different (two reads by one model make the same mistake: KBU4A, 2026-12-08)
  both reads built a land: the same pad numbers, places, sizes and holes (librarian.lands_agree)
  the body stands on the same side of the pads (outline: S10B-PH-K's shell, drawn on the wrong side by one read, had
  every pad right)
  both list the same pins, with the same names and active-low marks (crosscheck.compare_pins)
  neither read says in its notes that it chose what the page does not print (guesses): two models fall back on the same
  convention, so agreeing on a guess proves nothing (FTSH-105, a header whose page prints no pin 1; 2026-12-22)
  neither read says a name is printed with a bar over it and then lists the name without one (bars_in_notes)

Measured 2026-12-22 on 115 parts of the 998-part BOM: 75 built the same, and none of them had a wrong pin or a pad in a
wrong place when checked against the datasheet."""
import re

PLACE = 0.1          # mm, after centring: two reads of one drawing; lands_agree allows 0.15, for another source's land
OUTLINE = 0.5        # mm: the same courtyard edge; two reads round a body's size differently, a body on the other side is mm off
_NOT_PRINTED = r"(?:not|n't|never|no longer) (?:\w+ )?(?:printed|numbered|marked|given|shown|stated|labell?ed)"
# the page prints no pin numbers, or the read gave them itself
_NUMBERS = re.compile(
    r"(?i)\bno (?:pin|pad|terminal)s? (?:number|numbering)|\bprints? no (?:pin|pad|terminal)s? number"
    r"|\b(?:pins?|pads?|terminals?|electrodes?|contacts?)(?: numbers?| numbering)?\b[^.;]{0,40}?\b" + _NOT_PRINTED +
    r"|\b(?:numbering|numbers?|rows?)\b[^.;]{0,30}\b(?:assigned|assumed|inferred|by convention)\b"
    r"|\bnumbers? no pins?\b")
# the read chose where pin 1 is or which side is positive: wrong is a part turned round
_TURNED = re.compile(
    r"(?i)\bpin 1 (?:is |was )?(?:placed|assumed|put|chosen)\b"
    r"|\b(?:orientation|polarity)\b[^.;]{0,40}\b(?:" + _NOT_PRINTED + r"|assumed|inferred|guessed|unknown)\b"
    r"|\bpolarity must come\b|\bno \+/- marking\b")
_NO_POLARITY = re.compile(r"(?i)\bnon[- ]?polar|\bno polarity\b|\bnot polari[sz]ed\b|\bnot (?:\w+ or )polari[sz]ed\b")
_BAR = re.compile(r"(?i)\b(?:over|under)?-?bars?\b|\boverbars?\b|\boverlin(?:e|es|ed)\b")
_HIGH = re.compile(r"(?i)\bactive[- ]high\b|\blogic high\b|\bno (?:over)?bar\b|\bwithout (?:an? )?(?:over)?bar\b")


def _notes(read):
    n = read.get("notes") or []
    return [str(x) for x in ([n] if isinstance(n, str) else n)]


def _real_name(num, name):
    """The name says what the pin does: not blank, not the pin's own number under another spelling."""
    s = re.sub(r"(?i)^(?:pin|pad|terminal|#)[ _#]*", "", str(name or "").strip())
    return bool(s) and s != str(num) and bool(re.search(r"[A-Za-z+\-]", s))


def guesses(read):
    """What the read says it chose itself and a board would suffer from -> [text]. A number the page does not print
    does no harm where every pin has a printed name (G, S and D by their places) or the part has two equal ends."""
    pins, notes, out = list(read.get("pins") or ()), _notes(read), []
    turned = [n for n in notes if _TURNED.search(n) and not _NO_POLARITY.search(n)]
    if turned:
        out.append(f"the read chose how the part is turned: {turned[0][:160]}")
    named = pins and all(_real_name(n, s) for n, s in pins)
    equal_ends = len(pins) == 1 or len(pins) == 2 and any(_NO_POLARITY.search(n) for n in notes)
    numbers = [n for n in notes if _NUMBERS.search(n)]
    if numbers and not named and not equal_ends and not turned:
        out.append(f"the read numbered the pins itself: {numbers[0][:160]}")
    return out


def bars_in_notes(pins, notes):
    """{pin number: name with its mark} for pins the read's own notes call printed with a bar and its list gives none
    ("Pin 1 is printed CS with an overbar", pin 1 "CS": MCP4131, by two models). Only a bar on the page counts, not
    "active low" alone; a note that also says active high is left alone (TPS2051B's shared drawing)."""
    from .eval.score import active_low
    names, out = [str(s or "") for _, s in pins or ()], {}
    marked = {m for s in names for m in re.findall(r"~\{([^{}]*)\}", s)} | {s.strip("/#") for s in names if s.strip("/#") != s}
    said = [c for n in ([notes] if isinstance(notes, str) else notes or ()) for c in re.split(r"(?<=[.;])\s+", str(n))
            if _BAR.search(c) and not _HIGH.search(str(n))]
    for num, name in pins or ():
        s = str(name or "").strip()
        parts = s.split("/")
        for i, word in enumerate(parts):
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", word) or active_low(word, names) or "" in parts:
                continue
            if word in marked:                        # a pair, G and its barred twin (AM26LS31CN): the bar is the other's
                continue
            if any(re.search(rf"(?<![A-Za-z0-9_~{{/]){re.escape(word)}(?![A-Za-z0-9_#}}])", c) for c in said):
                out[str(num)] = "/".join(parts[:i] + ["~{" + word + "}"] + parts[i + 1:])
                break
    return out


def _turned(box, k):
    for _ in range(k):
        x0, y0, x1, y1 = box
        box = (-y1, x0, -y0, x1)
    return box


def outline(a, b):
    """The two .kicad_mod texts' courtyards lie the same way round their pads, both lands turned alike -> why not, or
    None. Called for lands whose pads agree: a connector's body on the wrong side of its pin row moves no pad."""
    from . import footprint_bench as B
    A, Z = B.numbers(a), B.numbers(b)
    if not A["courtyard"] or not Z["courtyard"]:
        return "a footprint has no courtyard"

    def centred(n):
        xs, ys = [p[1] for p in n["pads"]], [p[2] for p in n["pads"]]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        c = n["courtyard"]
        return [(str(p[0]), p[1] - cx, p[2] - cy) for p in n["pads"]], (c[0] - cx, c[1] - cy, c[2] - cx, c[3] - cy)
    (pa, ca), (pb, cb) = centred(A), centred(Z)
    worst = None
    for k in range(4):
        t = pa
        for _ in range(k):
            t = [(n, -y, x) for n, x, y in t]
        if all(any(n == m and abs(x - u) <= PLACE and abs(y - v) <= PLACE for m, u, v in pb) for n, x, y in t):
            off = max(abs(p - q) for p, q in zip(_turned(ca, k), cb))
            worst = off if worst is None else min(worst, off)
    if worst is None or worst > OUTLINE:
        return "the body stands elsewhere" + (f" ({worst:.2f} mm)" if worst is not None else "")
    return None


def of_result(res, model):
    """datasheet.process()'s result as a read for judge(): the land its own numbers build and the symbol's pins."""
    from . import datasheet as D, ds_route as DR, footprint_gen as F
    spec = res["spec"]
    try:
        land = F.build((D.standard_dip_holes(spec) if spec.get("pad_table") else None) or spec)[0]
    except Exception:                                 # noqa: BLE001 -- blanks or numbers that don't add up: no land
        land = None
    return {"model": model, "land": land, "notes": (res.get("sidecar") or {}).get("notes"), "hold": D.read_hold(res),
            "unresolved": DR.open_unresolved(spec),
            "pins": [(p["num"], p["name"]) for p in (res.get("symbol") or {}).get("pins") or []]}


def judge(first, second):
    from . import crosscheck as CC, librarian as L
    a, b = str(first.get("model") or ""), str(second.get("model") or "")
    if not a or not b or a == b:
        return {"status": "unchecked", "why": ["both reads are by the same model" if a else "a read does not say its model"]}
    for r in (first, second):
        if not r.get("land") or not r.get("pins"):
            return {"status": "unchecked", "why": [f"{r['model']} gave no " + ("pins" if r.get("land") else "footprint")]}
    diff = [f"{d['field']}: {d['first']} / {d['second']}" for d in CC.compare_pins(first["pins"], second["pins"])]
    same, how = L.lands_agree(first["land"], second["land"], holes=True)
    if not same:
        diff.append(f"pads: {how}")
    else:
        off = outline(first["land"], second["land"])
        if off:
            diff.append(f"outline: {off}")
    if diff:
        return {"status": "disagreed", "why": diff}
    doubt = []
    for r in (first, second):
        if r.get("hold") or r.get("unresolved"):
            doubt.append(f"{r['model']}: " + str(r.get("hold") or "left open: " + ", ".join(r["unresolved"]))[:200])
        doubt += [f"{r['model']}: {g}" for g in guesses(r)]
        doubt += [f"{r['model']}: pin {n} is printed with a bar ({s}) and listed without one"
                  for n, s in bars_in_notes(r["pins"], r.get("notes")).items()]
    if doubt:
        return {"status": "unchecked", "why": doubt}
    return {"status": "agreed", "why": [f"{a} and {b} built the same {how} and named the same {len(first['pins'])} pins"]}
