"""The names of a diode's pins in KiCad's symbols, put right by the symbol's own drawing.
KiCad's BAV99 calls pin 1 "K" and pin 2 "A" and hides both names, while it draws pin 1 to an anode and pin 2 to a cathode, as
the maker's datasheet has it (found 2026-12-24 by holding 305 released parts against their sheets). Its one-way TVS diodes
(SM6T6V8A and those derived from it, SMAJ5.0A among them) call the cathode A1. A board wired by the drawing is right; a script or
an assistant that goes by the pins' names turns the diode round, and a check that compares names with a datasheet sees a fault.
Of the two the drawing is what everybody sees: in each of the 10 general double diodes of KiCad's Device library whose
names and drawing differ, the order in the symbol's own name (D_Schottky_Dual_Series_ACK_Parallel) is the drawn one.
Only a drawing that is understood whole changes a name: nothing but diodes (the A of the USB protector SN65220 is a data line),
each a triangle with a bar at its tip and every end of it on a pin."""
import re

from . import sexpr

NEAR = 0.03                                            # mm
_NAME = re.compile(r"(A|ANODE)\d?|(K|CATHODE)\d?", re.I)
_OTHER = re.compile(r"(?:COM(?:MON)?|NC|~)?", re.I)          # a pin between two diodes, or one without a name


def _on(p, a, b):
    d = b - a
    t = min(1.0, max(0.0, ((p - a) * d.conjugate()).real / abs(d) ** 2)) if abs(d) > NEAR else 0.0
    return abs(a + t * d - p) < NEAR


def _across(a, b, axis):
    return abs(b - a) > NEAR and abs(((b - a) * axis.conjugate()).real) < 0.05 * abs(b - a) * abs(axis)


def _lines(items):
    """(triangles, straight lines, pins {number: line}) of a unit's drawing, points as complex numbers."""
    triangles, open_, lines, pins = [], [], [], []
    for it in items:
        if it[0] == "polyline":
            pts = [complex(float(p[1]), float(p[2])) for p in sexpr.find(sexpr.first(it, "pts") or [], "xy")]
            pts = [p for i, p in enumerate(pts) if not i or abs(p - pts[i - 1]) > NEAR]
            if len(pts) == 4 and abs(pts[0] - pts[3]) < NEAR:
                triangles.append(pts[:3])
            elif len(pts) == 3:
                open_.append(pts)
            else:
                lines += zip(pts, pts[1:])
        elif it[0] == "pin":
            at, length = sexpr.first(it, "at"), float((sexpr.first(it, "length") or [0, 2.54])[1])
            end = complex(float(at[1]), float(at[2]))
            way = {0: 1, 90: 1j, 180: -1, 270: -1j}[int(float(at[3])) % 360 if len(at) > 3 else 0]
            pins.append((str(sexpr.first(it, "number")[1]), (end, end + length * way)))
    for pts in open_:                                  # two sides of a triangle whose third is a line of its own (BPW34), or a bent line
        if any(_on(pts[0], *x) and _on(pts[2], *x) for x in lines):
            triangles.append(pts)
        else:
            lines += zip(pts, pts[1:])
    return triangles, lines, pins


def drawn_to(items):
    """{pin number: {'A'}, {'K'} or {'A', 'K'}} for the pins of one unit's drawing: the ends of its diodes they are drawn to. None
    when a diode's end has no pin, or the drawing joins both ends of one."""
    triangles, lines, pins = _lines(items)
    diodes = []
    for t in triangles:
        for k in range(3):
            tip, a, b = t[k], t[k - 1], t[k - 2]
            axis = tip - (a + b) / 2
            if _across(a, b, axis) and any(_across(*x, axis) and _on(tip, *x) for x in lines):
                diodes.append(((a, b), (a + b) / 2, tip))
    parts = [(None, x) for x in lines] + [(n, x) for n, x in pins]
    for _, base, tip in diodes:                        # a line runs through the triangle: it ends at the base and goes on at the tip
        cut = []
        for n, (a, b) in parts:
            ta, tb = (((p - base) / (tip - base)) for p in (a, b))
            if abs(a - b) < NEAR or max(abs(ta.imag), abs(tb.imag)) * abs(tip - base) > NEAR:
                cut.append((n, (a, b)))
                continue
            lo, hi = sorted((ta.real, tb.real))
            cut += [(n, (base + x * (tip - base), base + y * (tip - base))) for x, y in ((lo, min(hi, 0.0)), (max(lo, 1.0), hi)) if y - x > 1e-6]
        parts = cut
    parts += [(("A", d), base) for d, (base, _, _) in enumerate(diodes)]
    parts += [(("K", d), (tip, tip)) for d, (_, _, tip) in enumerate(diodes)]
    net = list(range(len(parts)))
    for i, (_, x) in enumerate(parts):
        for j, (_, y) in enumerate(parts[:i]):
            if net[i] != net[j] and (_on(x[0], *y) or _on(x[1], *y) or _on(y[0], *x) or _on(y[1], *x)):
                net = [net[j] if k == net[i] else k for k in net]
    ends = {n: net[i] for i, (n, _) in enumerate(parts) if isinstance(n, tuple)}
    wired = {net[i] for i, (n, _) in enumerate(parts) if isinstance(n, str)}
    if not diodes or any(ends["A", d] == ends["K", d] for d in range(len(diodes))) or not set(ends.values()) <= wired:
        return None
    out = {}
    for i, (n, _) in enumerate(parts):
        if isinstance(n, str):
            out.setdefault(n, set()).update(e for (e, _), k in ends.items() if k == net[i])
    return out


def name_as_drawn(symbol):
    """Give the diode pins of a KiCad symbol (its node, changed in place) the names its drawing shows, where a name says the
    opposite: A, K, or COM for a pin between two diodes -> [(number, old name, new name)], empty when nothing was wrong."""
    units, pins = {}, []
    for sub in sexpr.find(symbol, "symbol"):
        unit, style = (int(x) for x in str(sub[1]).rsplit("_", 2)[1:])
        items = [x for x in sub[2:] if isinstance(x, list) and x]
        pins += [it for it in items if it[0] == "pin" and sexpr.first(it, "number")]
        if style < 2:                                  # (2: the other way to draw the same unit)
            units.setdefault(unit, []).extend(items)
    called = lambda it: str((sexpr.first(it, "name") or ["", ""])[1])
    said = {id(it): _NAME.fullmatch(called(it)) for it in pins}
    if not any(said.values()) or not all(said[id(it)] or _OTHER.fullmatch(called(it)) for it in pins):
        return []
    drawn, everywhere = {}, units.pop(0) if len(units) > 1 and 0 in units else []       # (unit 0: drawn in every unit)
    for items in units.values():
        got = drawn_to(items + everywhere)
        if got is None:
            return []
        for n, ends in got.items():
            drawn.setdefault(n, set()).update(ends)
    names = {n: "COM" if len(ends) > 1 else next(iter(ends)) for n, ends in drawn.items() if ends}
    number = lambda it: str(sexpr.first(it, "number")[1])
    if not any(m and names.get(number(it)) == ("K" if m[1] else "A") for it in pins for m in [said[id(it)]]):
        return []
    changed = []
    for it in pins:
        new, name = names.get(number(it)), sexpr.first(it, "name")
        if said[id(it)] and new and str(name[1]) != new:
            changed.append((number(it), str(name[1]), new))
            name[1] = type(name[1])(new)
    return list(dict.fromkeys(changed))
