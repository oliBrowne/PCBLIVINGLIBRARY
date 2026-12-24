"""A library symbol whose pins are right and whose names are not the maker's: KiCad calls the ULN2003A's pins I1, GND and
O1 where TI prints 1B, E and 1C, and draws a bar over the INA226's Alert that TI prints nowhere. Such a symbol can never
agree with the datasheet name by name. No list of other spellings and no half match decides: the maker's own names are
taken from the datasheet, written on the symbol, and the symbol so named goes through the usual checks.

maker_names() gives those names only when the PDF's text layer prints them twice, and code read both:
  - one ruled pin table (pin_grid), in this part's own number column, with a row for every pin and no other;
  - a pinout drawing that numbers every pin around its outline (pin_drawing.placed_names), headed for no other package.
and only where the symbol's name and the maker's can be one pin's:
  - nothing but the active-low bar differs, the row does not call the pin active low, and no other pin has the name; or
  - the row's type is the symbol's (I / O / I/O / a supply), the numbers in the two names are the same (I3 is 3B, never
    2B), and neither name stands at another pin on the other side: a pair of names exchanged is no other spelling.
Adding a bar is never done here: a mark the maker prints and the symbol lacks is a difference."""
import re

from . import pin_grid as PG, pin_text as PT

OUT = {"output", "open_collector", "open_emitter", "tri_state", "tristate", "power_out"}
SUPPLY = {"power_in", "power_out", "passive"}
# the first words of a row beside the name: the maker's type column -> KiCad's pin types it may stand for
_TYPES = ((re.compile(r"(?i)(?:I/O|input/output|bidirectional|(?:digital|analog)\s+(?:I/O|input/output))(?=\s|$)"), {"bidirectional", "tri_state", "tristate"}),
          (re.compile(r"(?:I|(?i:(?:digital |analog )?input))(?=\s|$)"), {"input"}),
          (re.compile(r"(?:O|(?i:(?:digital |analog )?output))(?=\s|$)"), OUT),
          (re.compile(r"(?:[—–-]|P|G|PWR|GND|(?i:power|ground|supply))(?=\s|$)"), SUPPLY))
# a row that says what a level does ('Logic low turns on ...', 'Drive below 0.4 V'), or where that is said: a bar stays
_LEVEL = re.compile(r"(?i)\b(?:low|lows|lower|high|below|under|above|less|gnd|ground(?:ed|ing)?|zero|negative|falling|invert\w*|complement\w*|assert\w*|(?:truth|function|logic)\s+table|V_?I[LH])\b|[<>]|=\s*[01LH]\b|\b[LH01]\s*=|\b0\s?V\b")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+\-]{0,15}")


def _type_fits(kicad, say):
    """Is the type the row prints first the symbol pin's?"""
    return next((str(kicad) in types for rx, types in _TYPES if rx.match(say.strip())), False)


def _spelling(num, name, kicad, row, mine, theirs):
    """Why the maker's name for a pin (theirs[num], from `row`) may be another pin's than the symbol's `name`, or None.
    mine / theirs: {number: name} of the symbol and of the table."""
    from .eval.score import active_low
    from .pin_sources import _SAID_LOW
    new, say = theirs[num], row["say"]
    if not _NAME.fullmatch(new) or any(w["barred"] or any(w["over"]) for ln in row["name"] for w in ln) or active_low(new):
        return f"pin {num} is printed {new} with a mark"
    a, b = PT.norm_name(name), PT.norm_name(new)
    others = [PT.norm_name(x) for d in (mine, theirs) for n, x in d.items() if n != num]
    if _SAID_LOW.search(say):
        return f"the row of pin {num} calls it active low"
    if a == b and active_low(name) and _LEVEL.search(say):
        return f"the row of pin {num} says what its level does, and {new} has no mark"
    if a == b:
        return f"another pin is called {new} too" if a in others else None
    if active_low(name):
        return f"pin {num} is {name} in the symbol and {new} in the table"
    if a in others or b in others:
        return f"{name} or {new} is another pin's name too"
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return f"pin {num} is {name} in the symbol and {new} in the table"
    if not _type_fits(kicad, say):
        return f"the type of pin {num} {new} is not the symbol's ({kicad})"
    rail = PT.loose_class(name)
    if rail in ("pos", "neg") and PT.loose_class(new) != rail and not (rail == "neg" and re.search(r"(?i)\bground\b", say)) \
            or PT.loose_class(new) in ("pos", "neg") and PT.loose_class(new) != rail:
        return f"pin {num} is {name} in the symbol and {new} in the table"
    return None


def table_names(data, pins, types, part, package):
    """({number: maker's name} of the pins it calls otherwise, {number: name} of every row, page) from the one ruled pin
    table that has a row for each pin of the symbol in this part's column, or ({}, {}, why)."""
    from . import pin_sources as PS
    mine = {str(n).strip(): str(nm or "").strip() for n, nm in pins}
    if len(mine) != len(pins) or len(mine) < 4 or not all(mine.values()) or set(mine) != {str(k) for k in range(1, len(mine) + 1)}:
        return {}, {}, "not a symbol with one name for each of the pins 1 to N"
    found = []
    for t in PG.tables(data):
        if PT._titled_for(t["title"]) and PT._others_only(t["title"], part) or PG._titled_other(t, part, package):
            continue
        for k in PG._own_columns(t, set(mine), package, part)[0]:
            col, pads = PG._column(t, k)
            if set(col) == set(mine):
                found.append((t, col, pads, k))
    if len(found) != 1:
        return {}, {}, "no pin table with a row for each pin" if not found else "several pin tables have a row for each pin"
    t, col, pads, k = found[0]
    if t["unclear"] or pads or any(len(rows) != 1 or PG._series(rows[0], k) is not None or len(rows[0]["name"]) != 1 for rows in col.values()):
        return {}, {}, f"some rows of page {t['page']}'s pin table cannot be told apart"
    row = {n: rows[0] for n, rows in col.items()}
    theirs = {n: PG._NOTE.sub("", PG._name_text(r)) for n, r in row.items()}
    names, loose, out = list(mine.values()), PT.loose_names(pins), {}
    for n, nm in mine.items():
        if PG.same_name(nm, row[n], loose, names) and PG._marks(nm, row[n], names) is None:
            if PS._unmarked(nm, names) and PS._SAID_LOW.search(row[n]["say"]):
                return {}, {}, f"the row of pin {n} calls it active low"
            continue
        why = _spelling(n, nm, types.get(n), row[n], mine, theirs)
        if why:
            return {}, {}, f"page {t['page']}'s pin table: {why}"
        out[n] = theirs[n]
    return out, theirs, t["page"]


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
    """The maker's names for the pins a library symbol calls otherwise -> ({number: name}, words that say what proves
    them), or ({}, why not). pins: [(number, name)]; types: {number: KiCad pin type}. The renamed symbol has to pass the
    check any library symbol gets (pin_sources.check_library), as it stands."""
    from . import drawing_caption as DC, pin_sources as PS
    if not data or not part or not package:
        return {}, "no datasheet, part number or package to check with"
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins]
    new, theirs, page = table_names(data, pins, types, part, package)
    if not new:
        return {}, page if isinstance(page, str) else "the names are the maker's already"
    named = [(n, new.get(n, nm)) for n, nm in pins]
    v = PS.check_library(data, named, part=part, package=package)
    if v.get("status") != "agreed":
        return {}, f"with the maker's names: {v.get('why')}"
    low = [x for x in PS.low_unmarked(data, named, DC.page_texts(data)) if x.split()[1] in new]
    if low:
        return {}, f"the datasheet calls {', '.join(low)} active low"
    drawn, why = drawn_as(data, theirs, named, part, package)
    if why:
        return {}, f"with the maker's names: {why}"
    return new, f"the pin table on page {page} and the pinout drawing on page {drawn} both print " + \
        ", ".join(f"{nm} for pin {n}" for n, nm in list(new.items())[:4]) + (f" and {len(new) - 4} more" if len(new) > 4 else "")
