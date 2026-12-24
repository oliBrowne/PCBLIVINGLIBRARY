"""A library symbol whose pins are right and whose names are not the maker's: KiCad calls the ULN2003A's pins I1, GND and
O1 where TI prints 1B, E and 1C, and draws a bar over the INA226's Alert that TI prints nowhere. Such a symbol can never
agree with the datasheet name by name. No half match decides: the maker's own names are taken from the datasheet, written on
the symbol, and the symbol so named goes through the usual checks.

maker_names() gives those names only when the PDF's text layer prints them twice, and code read both:
  - one ruled pin table (pin_grid), in this part's own number column, with a row for every pin and no other;
  - a pinout drawing that numbers every pin around its outline (pin_drawing.placed_names), headed for no other package.
and only where the symbol's name and the maker's are the same pin's (_spelling):
  - nothing but the active-low bar differs, and no other pin has the name; or
  - the two names are one name in two spellings: the same letters, two spellings of one word (SAME), or a transistor array's
    inputs and outputs named by its transistors' leads (_array). Any other pair of names is held, however well its row fits.
KiCad's bar always stays, on the function it stands over: the maker's text layer loses bars, and what the sheet's prose says of a
level cannot be read with certainty, while a lost bar turns the pin's sense round. It is held unless the sheet's words call that pin
active low (_low_in_words), and when they call it active high (pin_sources.high_said) or prints a pin of that name with a bar too (_both). A bar is never added: a mark the maker prints and the
symbol lacks is a difference."""
import re

from . import pin_grid as PG, pin_text as PT

OUT = {"output", "open_collector", "open_emitter", "tri_state", "tristate", "power_out"}
SUPPLY = {"power_in", "power_out", "passive"}
# the first words of a row beside the name: the maker's type column -> KiCad's pin types it may stand for
_TYPES = ((re.compile(r"(?i)(?:I/O|input/output|bidirectional|(?:digital|analog)\s+(?:I/O|input/output))(?=\s|$)"), {"bidirectional", "tri_state", "tristate"}),
          (re.compile(r"(?:I|(?i:(?:digital |analog )?input))(?=\s|$)"), {"input"}),
          (re.compile(r"(?:O|(?i:(?:digital |analog )?output))(?=\s|$)"), OUT),
          (re.compile(r"(?:[—–-]|P|G|PWR|GND|(?i:power|ground|supply))(?=\s|$)"), SUPPLY))
# the spellings of one word: a name is another's when each of its words (its digits apart) is the same or stands in one set with it.
# Only words that cannot be another pin's: a short form and its long one. Never two functions, however near (EN / SHDN, RX / TX)
SAME = tuple(frozenset(x.split()) for x in (
    "I IN INPUT", "O OUT OUTPUT", "VI VIN", "VO VOUT", "GND GROUND", "EN ENABLE", "RST RESET", "SHDN SHUTDOWN", "FLT FAULT", "FLG FLAG",
    "INT INTERRUPT", "CLK CLOCK", "ADR ADDR ADDRESS", "SEL SELECT", "ADJ ADJUST", "FB FEEDBACK", "COMP COMPENSATION", "SW SWITCH",
    "BST BOOST", "BOOT BOOTSTRAP"))
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+\-]{0,15}(?:/[A-Za-z0-9][A-Za-z0-9_.+\-]{0,15}){0,3}")


def _type_fits(kicad, say):
    """Is the type the row prints first the symbol pin's?"""
    return next((str(kicad) in types for rx, types in _TYPES if rx.match(say.strip())), False)


def _word(name):
    """A function's letters and signs, and its numbers: 'V_{OUT}1' -> ('VOUT', ['1']), '1IN' and 'IN1' alike."""
    s = PT.norm_name(name)
    return re.sub(r"[\d_{}^]", "", s), re.findall(r"\d+", s)


def _array(theirs):
    """Does the table name a transistor array's pins by the transistors' leads: a base nB for every collector nC, two at least?"""
    leads = {k: sorted(_word(x)[1] for x in theirs.values() if _word(x)[0] == k) for k in "BC"}
    return len(leads["B"]) >= 2 and leads["B"] == leads["C"] and all(len(n) == 1 for n in leads["B"])


def _same(a, b, kicad="", say="", array=False):
    """Are two functions' names two spellings of one (SAME; array: _array, with the pin's type)?"""
    (x, m), (y, n) = _word(a), _word(b)
    if m != n or not x:
        return False
    if x == y or any(x in g and y in g for g in SAME):
        return True
    return array and (y == "B" and x in ("I", "IN", "INPUT") and str(kicad) == "input" or y == "C" and x in ("O", "OUT", "OUTPUT") and
                      str(kicad) in OUT or y == "E" and x in ("GND", "GROUND") and bool(re.search(r"(?i)\bground\b", say)))


def _spelling(num, name, kicad, row, mine, theirs):
    """(the maker's name for a pin (theirs[num], from `row`) with the bars of the symbol's `name`, None), or (None, why it may be
    another pin's). mine / theirs: {number: name} of the symbol and of the table."""
    from .eval.score import active_low
    from .pin_sources import _SAID_LOW, _name_parts
    new, say = theirs[num], row["say"]
    differ = f"pin {num} is {name} in the symbol and {new} in the table"
    if not _NAME.fullmatch(new) or any(w["barred"] or any(w["over"]) for ln in row["name"] for w in ln) or active_low(new) \
            or any(k for _, k in _name_parts(new)):
        return None, f"pin {num} is printed {new} with a mark"
    a, b = PT.norm_name(name), PT.norm_name(new)
    others = [PT.norm_name(x) for d in (mine, theirs) for n, x in d.items() if n != num]
    low = {p for p, k in _name_parts(name) if k}
    if a == b:                                        # (Q beside Q-bar: which of the two is the bare one?)
        twice = a in others or any(p in low for d in (mine, theirs) for n, x in d.items() if n != num for p, _ in _name_parts(x))
        return (None, f"another pin is called {new} too") if twice else (name, None)
    if _SAID_LOW.search(say) and not low:
        return None, f"the row of pin {num} calls it active low"
    if a in others or b in others:
        return None, f"{name} or {new} is another pin's name too"
    had, got = [p for p, _ in _name_parts(name)], new.split("/")
    if len(had) != len(got) or not all(_same(p, q, kicad, say, _array(theirs) and not low) for p, q in zip(had, got)):
        return None, differ
    if not _type_fits(kicad, say):
        return None, f"the type of pin {num} {new} is not the symbol's ({kicad})"
    return "/".join("~{" + q + "}" if p in low else q for p, q in zip(had, got)), None


def table_names(data, pins, types, part, package):
    """({number: maker's name} of the pins it calls otherwise, each with the symbol's bars; {number: name} of every row, as printed;
    page; {number: the row's words}) from the one ruled pin table that has a row for each pin of the symbol in this part's column,
    or ({}, {}, why, {})."""
    from . import pin_sources as PS
    mine = {str(n).strip(): str(nm or "").strip() for n, nm in pins}
    if len(mine) != len(pins) or len(mine) < 4 or not all(mine.values()) or set(mine) != {str(k) for k in range(1, len(mine) + 1)}:
        return {}, {}, "not a symbol with one name for each of the pins 1 to N", {}
    found = []
    for t in PG.tables(data):
        if PT._titled_for(t["title"]) and PT._others_only(t["title"], part) or PG._titled_other(t, part, package):
            continue
        for k in PG._own_columns(t, set(mine), package, part)[0]:
            col, pads = PG._column(t, k)
            if set(col) == set(mine):
                found.append((t, col, pads, k))
    if len(found) != 1:
        return {}, {}, "no pin table with a row for each pin" if not found else "several pin tables have a row for each pin", {}
    t, col, pads, k = found[0]
    if t["unclear"] or pads or any(len(rows) != 1 or PG._series(rows[0], k) is not None or len(rows[0]["name"]) != 1 for rows in col.values()):
        return {}, {}, f"some rows of page {t['page']}'s pin table cannot be told apart", {}
    row = {n: rows[0] for n, rows in col.items()}
    theirs = {n: PG._NOTE.sub("", PG._name_text(r)) for n, r in row.items()}
    names, loose, out = list(mine.values()), PT.loose_names(pins), {}
    for n, nm in mine.items():
        if PG.same_name(nm, row[n], loose, names) and PG._marks(nm, row[n], names) is None:
            if PS._unmarked(nm, names) and PS._SAID_LOW.search(row[n]["say"]):
                return {}, {}, f"the row of pin {n} calls it active low", {}
            continue
        out[n], why = _spelling(n, nm, types.get(n), row[n], mine, theirs)
        if why:
            return {}, {}, f"page {t['page']}'s pin table: {why}", {}
    return out, theirs, t["page"], {n: r["say"] for n, r in row.items()}


_PLAIN = frozenset("""a an the is are as this pin pins signal input output inputs outputs i o io active low open drain collector logic
    digital level ttl cmos compatible schmitt trigger internal pullup pull up""".split())
# words that are a function of their own: heard only of a pin with that name ("The fault output is active low" says nothing of EN)
_FUNCTIONS = tuple((frozenset(names.split()), frozenset(words.split())) for names, words in (
    ("EN ENABLE CE OE", "enable"), ("CS CE SS", "chip select"), ("OE", "output enable"), ("RST RESET MR CLR", "reset clear"), ("SHDN SD SHUTDOWN", "shutdown shut down"),
    ("INT IRQ INTERRUPT", "interrupt request"), ("ALERT ALRT", "alert"), ("FAULT FLT FLAG FLG", "fault flag error"), ("WP", "write protect"),
    ("RDY READY BUSY", "ready busy")))


_DEVICE = re.compile(r"(?<![A-Za-z0-9])(?=[A-Z0-9]*\d{3})[A-Z]{1,6}\d[A-Z0-9]{2,}(?![a-z])")       # a part number of any device


def _low_in_words(num, name, say, texts, theirs):
    """Does the sheet itself call this pin active low: in its own table row, or in a sentence that names it and no other pin? Only a
    sentence wholly made of the pin's name and _PLAIN words counts: 'in the XY2004A', 'not', 'clears the active low flag', 'can be
    configured' say it of something else. (pin_sources.low_unmarked objects and hears more; here the words prove a bar only KiCad has.)"""
    from . import pin_sources as PS
    mine = {p for p, low in PS._name_parts(name) if low}
    plain = _PLAIN.union(*(w for names, w in _FUNCTIONS if mine & names))
    others = {p for x in theirs.values() for p, _ in PS._name_parts(x)} - mine

    def says(part, named):
        words = re.findall(r"[^\W_]+(?:_[^\W_]+)*", re.sub(r"\bpull-(?=up)", "pull ", part))
        found = {PT.norm_name(w) for w in words}
        return bool(PS._SAID_LOW.search(part)) and (named or mine <= found) and not {PT.norm_name(w) for w in words if w.isupper() and len(w) > 1} & others \
            and "?" not in part and all(w.lower() in plain or PT.norm_name(w) in mine for w in words)
    if any(says(part, True) for part in re.split(r"(?<=[.;])\s+", str(say or ""))) and not _DEVICE.search(str(say)):
        return True
    for text in (texts.values() if isinstance(texts, dict) else texts or ()):
        before = ""                                   # ("XY2004A version. EN is active low.": said of the device named just before)
        for part in re.split(r"(?<=[.;])\s+|\n\s*\n", str(text or "")):
            if says(part, False) and not _DEVICE.search(before[-200:]):
                return True
            before += " " + part
    return False


def _both(data, names, part, package):
    """The names (without their bar) that the PDF prints with one at a pin of any of its pin tables, or on a page with a pinout
    drawing: which of the two is this part's pin the bare one does not say then."""
    from . import drawing_caption as DC, pin_drawing as PD, pin_sources as PS
    seen, look = set(), PD.Pages(data, part, package)
    for t in PG.tables(data):
        for r in t["rows"]:
            for ln in r["name"]:
                seen |= {p for p, low in PS._run_parts([(w["x0"], w["text"], w["barred"], w["over"]) for w in ln])[1] if low is not False}
            seen |= {PT.norm_name(PG._LOW_N.sub("", p)) for p in PG._name_text(r).split("/") if PG._LOW_N.match(p)}
    drawn = [p for p, x in PT.page_texts(data).items() if any(nm in PT.norm_name(x) for nm in names) and DC._outlines(look.words(p), 0)]
    for lines in PS.bar_words(data, drawn).values():
        seen |= {p for ln in lines for _, w, barred, over in ln for p, low in PS._word_parts(w, barred, over) if low}
    return sorted(set(names) & seen)


def _outline_boxes(look, page, n):
    """The places of the page's outlines that carry the pin numbers 1..n around them in order (two rows or four sides):
    never a table's column of numbers."""
    from . import pin_drawing as PD
    nums = [w[:3] for w in look.words(page) if w[0].isdecimal() and int(w[0]) >= 1]
    return [(min(nums[i][1] for i in g), min(nums[i][2] for i in g), max(nums[i][1] for i in g), max(nums[i][2] for i in g))
            for g in PD.two_row(nums, n) + PD.four_row(nums, n)]


def drawn_as(data, mapping, pins, part, package):
    """The page of the pinout drawing that prints each of the maker's names (mapping) by its pin's number around the
    outline, marked as the symbol's pins are, and None; or (None, why)."""
    from . import datasheet as D, pin_drawing as PD
    look = PD.Pages(data, part, package)
    if not D.mentions_part(look.texts, part):
        return None, f"the datasheet does not name {part}"
    pages = PD.pages(data, part, packages=package, look=look)
    found = []
    why = PD.placed_names(data, pages, mapping, dual=PD.dual_row(package) and len(mapping) % 2 == 0, quad=PD.quad_row(package),
                          pins=pins, packages=package, found=found)
    found = [] if why else [f for f in found if any(max(abs(a - b) for a, b in zip(f[1], box)) < 1 for box in _outline_boxes(look, f[0], len(mapping)))]
    if not found:
        return None, why or "no pinout drawing prints the names around its outline"
    why = PD.another_name(look, part, package, pages, found, mapping.values()) or PD.said_otherwise(look.texts, part, mapping)
    if not why and pages != PD.own_text_pages(look, data, part, package):
        why = PD.not_alone(look, pages)
    return (None, why) if why else (found[0][0], None)


def maker_names(data, pins, types, part, package):
    """The names of the pins a library symbol calls otherwise than the maker does -> ({number: the maker's name, with the symbol's
    bars}, words that say what proves them), or ({}, why not). A pin whose bar alone is KiCad's keeps its name: it is in the answer as it
    was. pins: [(number, name)]; types: {number: KiCad pin type}. The names as the maker prints them have to pass the check any
    library symbol gets (pin_sources.check_library)."""
    from . import drawing_caption as DC, pin_sources as PS
    if not data or not part or not package:
        return {}, "no datasheet, part number or package to check with"
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins]
    new, theirs, page, says = table_names(data, pins, types, part, package)
    if not new:
        return {}, page if isinstance(page, str) else "the names are the maker's already"
    barred = {n: nm for n, nm in new.items() if any(low for _, low in PS._name_parts(nm))}
    named = [(n, theirs[n] if n in new else nm) for n, nm in pins]
    v = PS.check_library(data, named, part=part, package=package, barred=frozenset(barred))
    if v.get("status") != "agreed":
        return {}, f"with the maker's names: {v.get('why')}"
    texts = DC.page_texts(data)
    low = [x for x in PS.low_unmarked(data, named, texts) if x.split()[1] in new and x.split()[1] not in barred]
    if low:
        return {}, f"the datasheet calls {', '.join(low)} active low"
    high = PS.high_said(data, barred, {n: says[n] for n in barred}, texts, theirs.values())
    if high:
        return {}, f"the symbol marks pin {', '.join(high)} active low, and the datasheet calls it active high"
    said_low = {n for n, nm in barred.items() if _low_in_words(n, nm, says[n], texts, theirs)}
    unsaid = [f"{n} {new[n]}" for n in barred if n not in said_low]
    if unsaid:                                        # (KiCad's library has wrong bars too: only the sheet's own words prove one)
        return {}, f"the symbol marks pin {', '.join(unsaid)} active low, and nothing in the datasheet's text says so"
    both = _both(data, [p for nm in barred.values() for p, k in PS._name_parts(nm) if k], part, package) if barred else []
    if both:
        return {}, f"the datasheet prints {', '.join(both)} with an active-low mark and without one"
    drawn, why = drawn_as(data, theirs, named, part, package)
    if why:
        return {}, f"with the maker's names: {why}"
    said = [f"{theirs[n]} for pin {n}" for n in new]
    kept = f" (the active-low bar of pin {', '.join(barred)} is KiCad's: the datasheet's text prints none)" if barred else ""
    return new, f"the pin table on page {page} and the pinout drawing on page {drawn} both print " + \
        ", ".join(said[:4]) + (f" and {len(said) - 4} more" if len(said) > 4 else "") + kept
