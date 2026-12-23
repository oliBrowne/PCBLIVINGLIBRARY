"""A library symbol against the maker's own pin table: which pins does the datasheet clearly name otherwise?

A KiCad symbol taken by its name was released without a look at the datasheet. pin_text says "agreed" only when every
pin's name is printed as the symbol has it, and says nothing of a symbol that is right but for one pin. This check asks
the other question, pin by pin, of the same free evidence (the PDF's text layer, no model, no network):

  1. every page's lines are read as pin-table rows: a run of pin-number cells (one per package or device) beside a name,
     and the rows of one table are taken together over the pages it runs on (tables);
  2. the number column that is this part's is the one whose names agree with the symbol's on nearly every pin. A column
     that says nothing against the symbol, or no column that agrees well, or columns that agree as well and do not say
     the same: nothing is said against the symbol;
  3. a pin that column names otherwise counts only when the two names cannot be one signal (clash): another port pin, a
     supply of another domain, a no-connect against a signal, the inverse input; or two pins' names swapped. Other spellings, a function more or
     less and a name this check does not know are left alone;
  4. and only when the row stands among rows that agree with the symbol, is not for some versions only ('bq24005 and
     bq24006 only'), and nothing else in the PDF prints the symbol's own name by that number: another column or table
     that agrees as well, a pinout drawing (drawings) or a sentence ('Pin 15 is N/C on ...').

A pinout drawing's lines ('GND 4 5 PB0') look like a table's rows and are kept out of the tables: they speak for the
symbol, never against it (a drawing's names are often printed on another line than their numbers, or are a sister's).

Its verdict can only hold a part, never release one."""
import re

from . import pin_text as PT

# a pin-number cell: a number, a ball (never a port pin's name, PA11), or a list of them
_NUM = re.compile(r"^(?!P[A-K]\d)(?:\d{1,3}|[A-Z]{1,2}\d{1,2})(?:,(?:\d{1,3}|[A-Z]{1,2}\d{1,2}))*,?$")
_DASH = {"-", "–", "—", "‒", "−"}
_NOTE = re.compile(r"(?:\(\d{1,2}\))+")                            # a footnote mark: 'PA9(3)', '(1)(2)'
# the words of a table's type column: where one stands in the name's place, the name is printed on another line
_TYPE = re.compile(r"(?i)^(?:I/O\S*|O/?I|I|O|S|P|AI|AO|DI|DO|DIO|AIO|AI/O|PWR|FT\w*|TT\w*|TC|input|output|power|supply|"
                   r"analog|digital|ground|bidirectional|passive|type|name|pin|no\.?|description)$")
_NC = re.compile(r"^(?:NC\d*|DNC|DNU|NU|NIC|NOCONNECT(?:ION)?|NOTCONNECTED|UNCONNECTED|NOTUSED|UNUSED)$")
_PORT = re.compile(r"^(?:P[A-K]\d{1,2}|GPIO\d{1,3}|P\d{1,2}\.\d{1,2}|R[A-K]\d{1,2})(?:C)?$")
_RAIL = re.compile(r"^([ADP]?)V(?:DD|CC)(.*)$")
_GROUND = re.compile(r"^(?:[ADPS]?V?(?:GND|VSS|SS|EE)\w*|GROUND|V-|VEE\w*|EP|EPAD|PAD|THERMALPAD|EXPOSEDPAD)$")
_SECTION = re.compile(r"^\d{1,2}(?:\.\d{1,2})+\.?\s+[A-Z][a-z]{2,}")          # '7.5 Electrical Characteristics'
_BREAK = re.compile(r"(?i)^table\s*\d|^pin\s+(?:functions?|descriptions?|configurations?|assignments?)\b")
_CONT = re.compile(r"(?i)\bcont(?:inued|'d|\.)")


PAGES = 120               # the pages read for a pin table (an STM32H7's runs on from page 62 to 88)
LEAST = 4                 # pins that must agree before a column is taken for this part's
AGREE = 0.8               # ... of the named pins the column has a row for
COVER = 0.5               # of the symbol's named pins that must have a row
NEAR = 3                  # pins that must agree on that row's page or the pages beside it, for a row to speak against the symbol
_ONLY = re.compile(r"(?i)\b(?:for|on|in)\b(?=[^.]{0,60}\bonly\b)[^.]*?\b(?=\w*\d)(?=\w*[a-z])[\w-]{5,}|"
                   r"\bonly\s+(?:for|on|in|available)\b[^.]*?\b(?=\w*\d)(?=\w*[a-z])[\w-]{5,}")   # a row of some versions only
_SAID = re.compile(r"(?i)\bpins?\s+(\d{1,3}|[A-Z]{1,2}\d{1,2})\s+(?:is|are|=)\s+(?:an?\s+|the\s+)?([\w/.+-]+)")


# names a maker gives a pin that is not for the circuit: no signal a symbol's no-connect hides ('Not' is the first word
# of a cell that says 'Not connected')
_IDLE = re.compile(r"^(?:NC\d*|DNC|DNU|NU|NIC|IC|NO|NOT\w*|DONOT\w*|LEAVE\w*|OPEN|FLOAT\w*|N\d*|RFU\w*|RES|RSV\w*|RESERVED\w*|"
                   r"UN(?:CONNECTED|USED)|TEST\w*|TP\d*|EP|EPAD|PAD|DAP)$")


def plain(name):
    """A pin's name as compared: no bars, notes, subscript marks, spaces or underscores; upper case."""
    s = re.sub(r"[_^]\{([^}]*)\}", r"\1", str(name or ""))         # KiCad's subscript 'V_{DD}'
    s = PT.norm_name(_NOTE.sub("", s).replace("_", "").replace("/", "").replace("#", ""))
    return re.sub(r"[^A-Z0-9+\-.]|(?<!\d)\.|\.(?!\d)", "", s)


def functions(name):
    """The functions a printed name lists, each plain(): 'PC14-OSC32_IN (PC14)' -> {PC14, OSC32IN}."""
    s = re.sub(r"[_^]\{([^}]*)\}", r"\1", _NOTE.sub("", str(name or "")))
    s = s.replace("−", "-").replace("–", "-")
    return {p for p in (plain(x) for x in re.split(r"[/\s()\[\],;|]+|(?<=[A-Za-z0-9])-(?=[A-Za-z])", s)) if p}


def rail(f):
    """A positive supply's domain ('' the plain one, 'A' analog, 'IO2' ...), or None: AVDD and VDDA are one, DVDD and
    VDD are one (a maker writes either)."""
    if f in ("V+", "+V", "VS", "VS+", "+VS"):
        return ""
    if f in ("VBAT", "VBUS", "VDDUSB"):
        return f
    m = _RAIL.match(f)
    if not m or m.group(2).startswith(("EN", "SEL", "OK", "GD", "PG")):
        return None
    return "".join(sorted((m.group(1) + m.group(2)).replace("D", "", 1) if m.group(1) == "D" else m.group(1) + m.group(2))).strip("+")


def clash(ours, theirs):
    """Why the symbol's name and the datasheet's cannot be one pin's, or None (one signal, or not known)."""
    a, b = functions(ours), functions(theirs)
    if not a or not b:
        return None
    nc_a, nc_b = all(_NC.match(x) for x in a), all(_NC.match(x) for x in b)
    if nc_a and any(_IDLE.match(x) for x in b):
        return None
    if nc_a != nc_b:
        # (a pin the maker calls NC and the symbol a ground: 'NC. Reserved, connect to ground' is drawn so)
        return "nc" if nc_a else "nc-ds" if not any(_GROUND.match(x) for x in a) else None
    ra, rb = {rail(x) for x in a} - {None}, {rail(x) for x in b} - {None}
    if a & b:
        return "supply-lost" if rb and not ra and not any(_PORT.match(x) for x in a) else None
    pa, pb = ({re.sub(r"C$", "", x) for x in s if _PORT.match(x)} for s in (a, b))
    if pa and pb and not pa & pb:
        return "port"
    if pa and pb:
        return None
    ga, gb = any(_GROUND.match(x) for x in a), any(_GROUND.match(x) for x in b)
    if ra and gb and not rb or rb and ga and not ra:
        return "supply-ground"
    if ra and rb and not ra & rb and not any(x == "" and y.isdigit() for x in ra | rb for y in ra | rb):
        return "supply"
    if (pa and (rb or gb)) or (pb and (ra or ga)):
        return "port-supply"
    if len(a) == len(b) == 1:
        x, y = next(iter(a)), next(iter(b))
        d = [i for i in range(min(len(x), len(y))) if x[i] != y[i]]
        if len(x) == len(y) >= 2 and len(d) == 1 and {x[d[0]], y[d[0]]} in ({"P", "N"}, {"+", "-"}):
            return "inverse"
        if ga and gb:
            m, n = re.search(r"\d+$", x), re.search(r"\d+$", y)
            if m and n and m.group() != n.group():
                return "ground"
    return None


def same(ours, theirs):
    """Do the two names plainly say one signal (spelling, a function more or less set aside)?"""
    a, b = functions(ours), functions(theirs)
    if a & b or plain(ours) == plain(theirs):
        return True
    ca, cb = PT.loose_class(ours), PT.loose_class(theirs)
    if ca and ca == cb:
        return True
    return any(len(x) >= 2 and len(y) >= 2 and (x in y or y in x) for x in a for y in b)


_MARK_NUM = re.compile(r"^(\d{1,3})[*\u2020\u2021]+$")
_MARK_CELL = re.compile(r"^[a-z*\u2020\u2021]$")


def _unmark(cells):
    """A footnote mark inside a table row is not part of the pin: '1*' is pin 1, and the lone letter in 'IO47 c 24'
    (a footnote on the name) is dropped when a pin number follows, unless the cell before it is a bare number (then it is the
    name of that pin: '1 e 10 g') or it is an 'x' (a size). Without this the row read as the wrong pin or
    not at all, and the pin went unchecked."""
    out = []
    for k, c in enumerate(cells):
        m = _MARK_NUM.match(c)
        if m:
            out.append(m.group(1))
        elif _MARK_CELL.match(c) and out and c != "x" and not re.fullmatch(r"\d{1,3}", out[-1]) \
                and k + 1 < len(cells) and (_NUM.match(cells[k + 1]) or _MARK_NUM.match(cells[k + 1])):
            continue                     # (not after a bare number: '1 e 10 g' names pin 1 'e'; not 'x': '10 x 10 x 14' is a size)
        else:
            out.append(c)
    return out


def _row(line):
    """A line as a pin-table row -> ('num' or 'name' first, [number cells, '' for a dash], name) or None."""
    cells = _unmark(PT._cells(PT._unbar(line)))
    i = 0
    while i < len(cells) and (cells[i] in _DASH or _NUM.match(cells[i])):
        i += 1
    ends = i == len(cells) or i < len(cells) and _TYPE.match(cells[i])
    if i >= 2 and ends and cells[0][0].isalpha() and "," not in cells[0]:
        i = 0                                          # 'A1 2 19 I/O': a pin named like a ball before its numbers
    elif i >= 2 and ends and cells[i - 1][0].isalpha():
        i -= 1                                         # '1 A0 Input': the name after its number
    if i and any(c not in _DASH for c in cells[:i]):
        if i == len(cells):
            return None
        name = []
        for c in cells[i:i + 4]:
            if _TYPE.match(c):
                break
            if _NOTE.fullmatch(c):
                continue
            if name and not re.match(r"^[\[(/]", c) and not name[-1].endswith("/"):
                break
            name.append(c)
        return ("num", ["" if c in _DASH else c.strip(",") for c in cells[:i]], " ".join(name))
    k = 1 if len(cells) > 1 and _NUM.match(cells[0]) else \
        next((j for j, c in enumerate(cells) if _NUM.match(c) and c[0].isdigit() or c in _DASH), None)
    if not k or k > 4:
        return None
    j = k
    while j < len(cells) and (cells[j] in _DASH or _NUM.match(cells[j])):
        j += 1
    if not any(c not in _DASH for c in cells[k:j]):
        return None
    name = [c for c in cells[:k] if not _NOTE.fullmatch(c)]
    return ("name", ["" if c in _DASH else c.strip(",") for c in cells[k:j]], " ".join(name)) if name else None


def _pairs(cells):
    """[(i, j)] of the number cells that stand next to each other, or with a word or two of the drawing's middle between
    them ('D+ 4 C8051F320 21 P1.5')."""
    at = [i for i, c in enumerate(cells) if re.fullmatch(r"\d{1,3}", c)]
    out, k = [], 0
    while k + 1 < len(at):
        i, j = at[k], at[k + 1]
        if j - i <= 4 and int(cells[i]) < int(cells[j]):
            out.append((i, j))
            k += 1
        k += 1
    return out


def drawings(lines):
    """The pinout drawings a page prints as text -> ({line index}, [{pin number: [names]}]). A package's two facing
    sides are numbered down one and up the other, so the two numbers on every line of it have one sum ('GND 4 5 PB0':
    9), with a name after the second; a table's columns do not do that. Three such lines in a row (nearly) are a
    drawing; two drawings side by side are two."""
    found, seen = [], []
    for n, line in enumerate(lines):
        cells = PT._cells(line)
        pairs = _pairs(cells)
        for k, (i, j) in enumerate(pairs):
            a, b = int(cells[i]), int(cells[j])
            after = cells[j + 1:pairs[k + 1][0] if k + 1 < len(pairs) else None]
            before = cells[pairs[k - 1][1] + 1 if k else 0:i]
            strict = j == i + 1 and bool(after) and not _TYPE.match(after[0])
            seen.append((n, k, a, b, strict, before if not k else before[-1:],
                         after if k + 1 == len(pairs) else after[:1]))
    for n, k, a, b, strict, before, after in seen:
        g = next((g for g in reversed(found) if g["sum"] == a + b and g["k"] == k and g["a"] < a <= g["a"] + 4
                  and n - g["n"] <= 6), None)
        if g is None:
            g = {"sum": a + b, "k": k, "strict": 0, "lines": set(), "pins": {}}
            found.append(g)
        g.update(n=n, a=a, strict=g["strict"] + strict)
        g["lines"].add(n)
        for num, name in ((a, before), (b, after)):
            if name:
                g["pins"].setdefault(str(num), []).append(" ".join(name))
    found = [g for g in found if g["strict"] >= 3]
    return {n for g in found for n in g["lines"]}, [g["pins"] for g in found]


def _whole_lists(lines):
    """A row whose list of pins runs on in the next line ('N/C 1, 6, 11, No connect.' / '15, 20') with the whole list."""
    out = list(lines)
    for i in range(len(out) - 1):
        cells, more = PT._cells(out[i]), PT._cells(out[i + 1])
        at = [k for k, c in enumerate(cells) if c.endswith(",") and _NUM.match(c)]
        if len(at) == 1 and len(more) == 1 and _NUM.match(more[0]):
            cells[at[0]] += more[0]
            out[i], out[i + 1] = " ".join(cells), ""
    return out


def tables(texts):
    """{page: text} -> [{(column, pin number): [(name, page)]}], one per table: its rows are of one shape (the number
    first or the name first, one count of number cells), on one page or on pages that follow, up to the next table's
    title. A pinout drawing's lines are not rows, nor is a row the sheet says is some versions' only."""
    out, open_, titles = [], {}, set()
    for page in sorted(texts):
        lines = _whole_lists(PT._joined_lines(texts[page]))
        drawn = drawings(lines)[0]
        for at, line in enumerate(lines):
            if at in drawn:
                continue
            if (_BREAK.search(line.strip()) or _SECTION.match(line.strip())) and len(line.split()) < 16:
                title = " ".join(line.split()).lower()
                if not _CONT.search(line) and ". . ." not in line and "...." not in line and title not in titles:
                    open_ = {}                         # (a title printed again is a page's running header)
                    titles.add(title)
                continue
            got = _row(line)
            if not got:
                continue
            first, nums, name = got
            key = (first, len(nums))
            t = open_.get(key)
            if t is None or page - t["page"] > 1:
                t = open_[key] = {"page": page, "rows": {}, "width": len(nums), "first": first}
                out.append(t)
            t["page"] = page
            some = bool(_ONLY.search(line))
            for c, cell in enumerate(nums):
                for n in PT._numbers(cell):
                    if n:
                        t["rows"].setdefault((c, n), []).append((name, page, some))
    return out


def _nc_drawn(name, kind):
    """The symbol makes the pin a no-connect: by its name, or by its electrical type ('NC/PA9', drawn hidden)."""
    f = functions(name)
    return bool(f) and all(_NC.match(x) for x in f) or kind == "no_connect"


def columns(texts, pins):
    """Every number column of every table held against the symbol's pins [(num, name, type)] -> [verdict], the best
    agreement first: agree / compared / named (counts of named pins), says {num: (the datasheet's names, page, why they
    clash or None, whether one is plainly the symbol's)}."""
    want = {str(p[0]): (str(p[1] or "").strip(), p[2] if len(p) > 2 else "") for p in pins or ()}
    named = {n for n, (nm, kind) in want.items() if functions(nm) and not _nc_drawn(nm, kind)}
    out = []
    for t in tables(texts):
        for c in range(t["width"]):
            says, some = {}, set()
            for n, (ours, kind) in want.items():
                rows = [(nm, pg) for nm, pg, _ in t["rows"].get((c, n), ()) if functions(nm)]
                if any(x[2] for x in t["rows"].get((c, n), ())):
                    some.add(n)
                if not rows or not (functions(ours) or kind == "no_connect"):
                    continue
                nc = _nc_drawn(ours, kind)
                # (a pin drawn not connected under the very name the datasheet has, ST's 'AT0': one name, no clash)
                whys = [None if plain(ours) == plain(nm) else clash("NC" if nc else ours, nm) for nm, _ in rows]
                says[n] = (list(dict.fromkeys(nm for nm, _ in rows)), rows[0][1], whys[0] if all(whys) else None,
                           any(not w and (nc or same(ours, nm)) for w, (nm, _) in zip(whys, rows)))
            seen = [n for n in says if n in named]
            if seen:
                out.append({"agree": sum(1 for n in seen if says[n][3] or says[n][2] == "supply-lost"),
                            "compared": len(seen), "named": len(named), "says": says, "table": t, "col": c, "some": some})
    return sorted(out, key=lambda v: -v["agree"])


def _own_name(ours, kind, theirs):
    """Does the datasheet's name plainly say the symbol's for a pin (a no-connect: any name of a pin not connected)?"""
    nc = _nc_drawn(ours, kind)
    return not clash("NC" if nc else ours, theirs) and (nc or same(ours, theirs))


def spoken_for(texts, pins):
    """The pins {num} whose own name in the symbol the PDF prints by their number outside the tables: on a pinout drawing
    whose names are the symbol's (as nearly all as a column's), or in a sentence ('Pin 15 is N/C on bq24004PWP only')."""
    want = {str(p[0]): (str(p[1] or "").strip(), p[2] if len(p) > 2 else "") for p in pins or ()}
    out = set()
    for page in texts:
        for d in drawings(_whole_lists(PT._joined_lines(texts[page])))[1]:
            at = {n: any(_own_name(*want[n], nm) for nm in names) for n, names in d.items() if n in want and functions(want[n][0])}
            if sum(at.values()) >= LEAST and sum(at.values()) >= AGREE * len(at):
                out |= {n for n, ok in at.items() if ok}
        for n, name in _SAID.findall(" ".join(str(texts[page]).split())):
            if n in want and _own_name(*want[n], name):
                out.add(n)
    return out


def check(texts, pins):
    """{page: text}, the symbol's [(num, name, electrical type)] -> {"status": "contradicted", "pins": [(num, the
    symbol's name, the datasheet's, page, why)]} / {"status": "agreed"} (nothing against it in this part's column) /
    {"status": "unchecked", "why": ...}."""
    cols = columns(texts, pins)
    mine = [v for v in cols if v["agree"] >= LEAST and v["agree"] >= AGREE * v["compared"]
            and v["compared"] >= COVER * v["named"]]
    if not mine:
        return {"status": "unchecked", "why": "no pin table whose names are the symbol's was found in the PDF's text"}
    best = mine[0]
    names = {str(p[0]): str(p[1] or "").strip() for p in pins}
    bad, says, spoken = [], best["says"], None
    near = {}                                          # page -> the pins that agree there
    for n, x in says.items():
        near[x[1]] = near.get(x[1], 0) + bool(x[3])

    def swapped(n):
        """Another pin m of the symbol has the datasheet's name for n, and the datasheet gives m the symbol's for n."""
        at = {f for nm in says[n][0] for f in functions(nm)}
        return not says[n][3] and any(
            m != n and not x[3] and functions(names[m]) & at and functions(names[n]) & {f for nm in x[0] for f in functions(nm)}
            for m, x in says.items())
    for n, (theirs, page, why, _) in says.items():
        why = why or ("swapped" if swapped(n) else None)
        if not why or n in best["some"] or sum(near.get(page + d, 0) for d in (-1, 0, 1)) < NEAR or any(v["says"].get(n, (0, 0, 0, False))[3] for v in cols
                          if v is not best and v["agree"] >= AGREE * v["compared"] and v["agree"] >= LEAST):
            continue                                   # another column or table prints the symbol's own name there
        spoken = spoken_for(texts, pins) if spoken is None else spoken
        if n in spoken:
            continue
        bad.append((n, names[n], theirs[0], page, why))
    v = {"agree": best["agree"], "compared": best["compared"], "named": best["named"], "column": best["col"] + 1,
         "page": best["table"]["page"]}
    return {"status": "contradicted", "pins": bad, **v} if bad else {"status": "agreed", **v}


def check_pdf(data, pins):
    """check() on a PDF's printed lines (pin_sources.visual_texts)."""
    from . import pin_sources as PS
    texts = PS.visual_texts(data, limit=PAGES) if data else {}
    if not texts:
        return {"status": "unchecked", "why": "the PDF has no text that can be read"}
    return check(texts, pins)


def drawn_pins(chain):
    """A KiCad symbol (kicad_import.load_symbol's chain) -> its pins [(num, name, electrical type, hidden)], each once."""
    from . import sexpr
    out = []

    def walk(node):
        for x in node:
            if not isinstance(x, list) or not x:
                continue
            if x[0] == "symbol":
                walk(x)
            elif x[0] == "pin" and len(x) > 1:
                num, name = sexpr.first(x, "number"), sexpr.first(x, "name")
                if num and len(num) > 1:
                    hide = "hide" in x or any(isinstance(y, list) and y[:1] == ["hide"] and y[1:2] != ["no"] for y in x)
                    out.append((str(num[1]), str(name[1]) if name and len(name) > 1 else "", str(x[1]), hide))
    walk(chain[-1])
    return list(dict.fromkeys(out))


def hidden_signals(pins):
    """The pins a symbol draws as not connected although their own name holds a port pin ('NC/PA9', type no_connect):
    the signal is on the package and cannot be wired -> [(num, name)]. Needs no datasheet."""
    return [(p[0], p[1]) for p in pins if p[2] == "no_connect" and any(_PORT.match(f) for f in functions(p[1]))]


def said(bad, most=6):
    """'pin 19 is NC/PA9 in the symbol and PA9 in the datasheet; ...' for check()'s pins."""
    out = [f"pin {n} is {ours or 'unnamed'} in the symbol and {theirs} in the datasheet" for n, ours, theirs, _, _ in bad]
    return "; ".join(out[:most] + ([f"{len(out) - most} more"] if len(out) > most else []))
