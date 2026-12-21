"""A free, model-free second source for a symbol's pin table: the datasheet's own text layer.

check(page_texts, pins) compares a pin list (number, name) with the pin tables printed in the PDF's text, line by
line, with no model and no network. A pin agrees when one line of a page carries its name and its number, and the
pins as a whole agree when, on ONE page, every pin is found on its own line AND every number sits in the same column
of those lines (a table with SOIC and SOT-23 columns prints each name with several numbers: the read must have taken
one column for all of them, not a mix). The result is

    {"status": "agreed", "page": n, "column": c, "pins": k}     every pin found, one page, one column
    {"status": "disagreed", "why": ...}                         a name printed with other numbers only, in one column
    {"status": "unchecked", "why": ...}                         no text layer, no table found, ambiguous: no verdict
                                                                ("doubt": True when names are printed with other
                                                                numbers or columns disagree: a doubt, not a gap)

A table whose other columns give the same pins other numbers (SOIC and SOT-23 columns, or a variant with its
supplies swapped) is unchecked even when one column agrees: the text does not say which column is this part's. So is
an agreeing table when another page names every pin too but prints some only with other numbers (a variant's own
table on another page), whichever page comes first.
Only "agreed" lets a part through without a person; "unchecked" keeps the hold it had. A scanned PDF (no text) is
always unchecked. Pins named N.C. / NC / DNC are not looked for by name (tables often print them as one row
"NC 1, 5, 8"), but once the named pins agree the table's row for such a pin's number must be a no-connect row
(_quiet; no row the check recognises for it: unchecked), and the active-low marks are compared on their own
(_marks)."""
import re

EMPTY = {"—", "–", "-", "--", "‒", "N/A", "NA"}     # a dash in a table column: no pin in that package
NC = re.compile(r"(?i)^(?:N\.?C\.?|DNC|NO\s*CONNECT(?:ION)?|RESERVED|RSVD)$")
_OVER = re.compile(r"[~{}̅/#*_]|\\")
_LIST = re.compile(r"(?<=\d)\s*,\s*(?=\d)")          # "2, 3" (one cell listing two pins) -> "2,3"
_RANGE = re.compile(r"\b(\d{1,3})\s*[–-]\s*(\d{1,3})\b")   # "5–12" -> 5..12
_LEAD_NUM = re.compile(r"^\d{1,3}-$")                 # "1-": a pin number that leads a list line. Not "1:": a test
# circuit's terminals, a connector's legend and an outline's list are printed so too ("1: VIN 2: GND 3: VOUT")
_CELL_NUM = re.compile(r"^(?:\d{1,3}|[A-Z]{1,2}\d{1,2})(?:,(?:\d{1,3}|[A-Z]{1,2}\d{1,2}))*$")


def norm_name(s):
    """Pin name for comparing: case, spaces, active-low marks and minus/plus signs as printed."""
    s = str(s or "").replace("−", "-").replace("–", "-").replace("–", "-")
    s = _OVER.sub("", s)
    return re.sub(r"\s+", "", s).upper()


# Names two sources write differently for one pin. KiCad draws an op-amp's or comparator's inputs as '+' and '-' and
# its rails as V+ / V-; datasheets print '1IN+', '+IN A', 'INPUT2-', 'VCC', 'GND'. A CMOS part's rails are VDD / VSS in
# one text and VCC / GND in the other. The number must still be the same: only the spelling is set aside.
_INPUT = {"+": {"+", "IN+", "+IN", "INPUT+", "+INPUT", "VIN+"}, "-": {"-", "IN-", "-IN", "INPUT-", "-INPUT", "VIN-"}}
RAILS = ({"V+", "+V", "VCC", "VDD", "VCC+", "VS", "VS+", "+VS", "VDD+"},
         {"V-", "-V", "VEE", "VSS", "VCC-", "VS-", "-VS", "GND", "VEE-"})


def name_class(name):
    """'+' / '-' for an amplifier input however its channel is written (1IN+, IN1+, +INA, INPUT2- ...), 'pos' / 'neg'
    for a supply rail's usual names, else None. One channel mark (1-4 or A-D) may stand anywhere in an input's name."""
    s = norm_name(name)
    for sign, forms in _INPUT.items():
        if s in forms or any(s[:i] + s[i + 1:] in forms for i, c in enumerate(s) if c in "1234ABCD"):
            return sign
    return "pos" if s in RAILS[0] else "neg" if s in RAILS[1] else None


IO = {"vin": {"IN", "VIN", "VI", "INPUT"}, "vout": {"OUT", "VOUT", "VO", "OUTPUT"}}
GROUND_ADJ = {"ADJGND", "GNDADJ",                   # a fixed regulator's ground pin, printed 'ADJ/GND' or 'GND/ADJ',
              "GROUNDADJUST", "ADJUSTGROUND", "GROUNDADJ", "ADJGROUND"}   # or spelt out ('1- Ground/Adjust': AMS1117)


def loose_class(name):
    """name_class, plus 'vin' / 'vout' for a regulator's or switch's single input / output however it is spelt (IN,
    VIN, VI; OUT, VOUT, VO) and 'neg' for 'ADJ/GND'."""
    got = name_class(name)
    if got:
        return got
    s = norm_name(name)
    if s in GROUND_ADJ:
        return "neg"
    return next((k for k, forms in IO.items() if s in forms), None)


def loose_names(pins):
    """The pins' names that may be matched by class (name_class) instead of letter for letter: an amplifier input
    written as the bare sign ('+', '-': KiCad's way, which no datasheet prints), and a rail when it is the symbol's
    only name of its class (a part with VCC and VDD, or GND and V-, keeps them apart by their exact names)."""
    names = {norm_name(nm) for _, nm in pins}
    out = {n for n in names if n in ("+", "-")}
    for sign in ("+", "-"):                           # the part's only input of that sign (INA226: Vin+ is TI's IN+)
        mine = {n for n in names if name_class(n) == sign}
        if len(mine) == 1:
            out |= mine
    for rails in RAILS:
        mine = names & rails
        if len(mine) == 1:
            out |= mine
    for forms in IO.values():                          # the part's only input / output pin (a regulator's VI, VO)
        mine = names & forms
        if len(mine) == 1:
            out |= mine
    return out


_TAB = re.compile(r"(?<=\d)\s*,\s*(?i:tab)\b")
_DASH_IN = re.compile(r"(?<=\d)[\u2010\u2011\u2012\u2013\u2212](?=\d)")      # '5\u201312': a range's dash, however it is printed


def _cells(line):
    """A text line -> its tokens, with "2, 3" kept as one cell and ranges written out."""
    line = _TAB.sub("", line)                           # 'OUT 2, Tab': pin 2 (the tab is that pin too)
    line = _LIST.sub(",", _DASH_IN.sub("-", line.replace("–", "-")))
    cells = line.split()
    # a pin list written "1- Ground/Adjust" / "2- VOUT" / "3- VIN" (AMS1117 p1, MCP test 2026-12-15): the number with
    # the dash glued on is the row's number cell
    if len(cells) >= 2 and _LEAD_NUM.match(cells[0]):
        cells[0] = cells[0][:-1]
    return cells


def _numbers(cell):
    out = []
    for part in cell.split(","):
        m = _RANGE.fullmatch(part)
        if m and int(m.group(1)) < int(m.group(2)) <= 300:
            out += [str(i) for i in range(int(m.group(1)), int(m.group(2)) + 1)]
        else:
            out.append(part)
    return out


# A cell that prints a run of pins ('5-12', '1,3-5'). It is a number cell only in a no-connect row, where a table
# prints such a run: first on the line and then the no-connect name ('5-12 N.C. No connection'), or right after it
# ('N.C. 5-12'); never before any other word ('1-4 Gbps data rate', '10-20 mA typical', a contents line '7-8 Bluetooth
# LE', a footer '1-2 Chapter 1': review 2026-12-09, 7) nor further in ('VCC supply current 25-100 uA'), and only when
# it runs upwards from a pin number (1 or more).
_CELL_RUN = re.compile(r"^\d{1,3}(?:-\d{1,3})?(?:,\d{1,3}(?:-\d{1,3})?)*$")
RUN_MOST = 64             # the longest run of pins one cell may print


def _run_cell(cell):
    if "-" not in cell or not _CELL_RUN.match(cell):
        return False
    for part in cell.split(","):
        a, _, b = part.partition("-")
        if b and not 1 <= int(a) < int(b) <= min(300, int(a) + RUN_MOST):
            return False
    return True


def _nc_name(words):
    """Are these words a no-connect name ('N.C.', 'No connect', 'Reserved')? A dash is none here ('- 1-32 MHz
    oscillator' is a list's item)."""
    name = " ".join(words)
    return bool(words) and bool(_NC_ROW.match(name.strip(" .,;:()"))) and not _DASHES.match(name)


def _number_cell(cells, i, started):
    """Is cells[i] a pin-number cell? One number, a ball, a list of them; or a run of pins (_run_cell) in a
    no-connect row."""
    c = cells[i]
    if _CELL_NUM.match(c):
        return True
    if not _run_cell(c):
        return False
    if i == 0:                                         # '5-12 N.C.', '5-12 No connect', '5-12 Do not connect'
        return any(_nc_name(cells[1:j]) for j in (2, 3, 4))
    return not started and i <= 3 and _nc_name(cells[:i])


_LONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9+\-−–_/#~]{0,11}$")
# A bar the text layer gives letter by letter (D2 F2): Allegro's '¯R¯ ¯E¯ ¯S¯ ¯E¯ ¯T¯ 12' (a macron round each
# letter), Epson's '#1 S̅ T̅' (a combining overline after each, the letters spaced). Joined into one barred name, each
# letter with its combining overline (R̅E̅S̅E̅T̅), as one cell.
_MACRON_RUN = re.compile(r"(?:¯[A-Za-z0-9]¯[ \t]*)+")
_SPACED_BAR = re.compile(r"(?<!\S)[A-Za-z0-9]\u0305(?:[ \t]+[A-Za-z0-9]\u0305)+(?!\S)")
_HASH_NUM = re.compile(r"^(\s*)#(\d{1,3})(?=\s)")     # '#1 S̅T̅': a table that prints its pin numbers '#1', '#2'


def _unbar(line):
    """A text line with a name barred letter by letter joined into one name (R̅E̅S̅E̅T̅), and a leading '#N' pin number
    read as N."""
    line = _MACRON_RUN.sub(lambda m: "".join(c + "\u0305" for c in re.findall(r"¯([A-Za-z0-9])¯", m.group())) + " ", line)
    line = _SPACED_BAR.sub(lambda m: re.sub(r"[ \t]+", "", m.group()), line)
    return _HASH_NUM.sub(r"\1\2", line)


def _joined_lines(text):
    """A page's lines, with a table row the text layer broke in two joined again: a line that is one pin-like name
    ('Vref', 'RS') followed by a line that is one pin number ('5') and then the row's type and description ('O SN65HVD230
    and ...') is the row 'Vref 5'. A number after a sentence, and a drawing's labels and values ('IN+B' / '2' / 'IN+A 2'
    in a layout example), are left alone."""
    lines = [_unbar(ln) for ln in str(text or "").splitlines()]
    out, i = [], 0
    while i < len(lines):
        a = lines[i].strip()
        b = lines[i + 1].strip() if i + 1 < len(lines) else ""
        c = (lines[i + 2].split() if i + 2 < len(lines) else [])
        if _LONE_NAME.match(a) and re.fullmatch(r"\d{1,3}", b) and len(c) >= 3 and not re.fullmatch(r"[\d,]+", c[1]):
            out.append(f"{a} {b}")
            i += 2
            continue
        out.append(lines[i])
        i += 1
    return out


# a row's name glued to the end of a description that wraps into the row (TI's "Pin Functions": "Ground pin ... the
# ground terminal forGND 1 — controller circuit", "Connect 0.1 uF capacitor betweenVBST 6 O VBST and SW pins";
# TPS563201, clear-rate run 2026-12-01: 4 of 6 pins found, the symbol held). Only a lower-case word of three letters
# or more before an upper-case name, and only when there is text before it on the line: "nRESET", "xRST" and a name
# that starts the line are never split. The word may end its sentence first: TI's TPD2E2U06 "Connect these pins to the
# data line as close to the connector as possible.IO2 5 2 I/O" (the IO2 row on the end of the IO1 row's description;
# 2026-12-15: 2 of 3 pins found).
_GLUED = re.compile(r"^([a-z]{3,}[.;:]?)([A-Z][A-Z0-9_+\-/#]{1,11})$")

# A row that names several pins at once, a range of names and one number for each ("1I0 to 4I0  2, 5, 11, 14":
# Nexperia's 74HC157, 2026-12-15: 9 of 15 pins found). Written out as one row a pin only when it can be read one way:
# the two names differ in one number only (1I0 / 4I0: 1 to 4), the row's every number cell lists exactly as many plain
# pin numbers, each above the last. Any other row (counts that differ, numbers out of order, a name range two ways)
# stays one row, as it was.
_RANGE_WORDS = {"to", "through", "thru", "-", "..", "…"}
_RANGE_MOST = 64


def _name_series(a, b):
    """'1I0', '4I0' -> ['1I0', '2I0', '3I0', '4I0']; 'LED0', 'LED15' -> LED0 .. LED15; None unless the two names are
    the same but for one number that rises (no leading zeros: 'D00' is not read; a bare number '1' to '3' is no name)."""
    pa, pb = re.split(r"(\d+)", a), re.split(r"(\d+)", b)
    if len(pa) != len(pb) or len(pa) < 2 or not all(re.match(r"[A-Za-z0-9]", x) and re.search(r"[A-Za-z]", x) for x in (a, b)):
        return None
    differ = [i for i, (x, y) in enumerate(zip(pa, pb)) if x != y]
    if len(differ) != 1 or differ[0] % 2 == 0:          # one part differs, and it is a number (odd places of the split)
        return None
    i = differ[0]
    lo, hi = pa[i], pb[i]
    if any(len(s) > 1 and s.startswith("0") for s in (lo, hi)) or not 0 <= int(lo) < int(hi) or int(hi) - int(lo) >= _RANGE_MOST:
        return None
    return ["".join(pa[:i] + [str(k)] + pa[i + 1:]) for k in range(int(lo), int(hi) + 1)]


def _range_row(cells, nums):
    """A row named by a range of names (_name_series) -> one row per name, [(cells, nums)], or None: see above."""
    words = cells[:nums[0][0]]
    if len(words) == 3 and words[1].lower() in _RANGE_WORDS:
        a, b = words[0], words[2]
    elif len(words) == 1 and (words[0].count("-") == 1 or words[0].count("..") == 1 or words[0].count("…") == 1):
        a, b = re.split(r"\.\.|…|-", words[0])
    else:
        return None
    names = _name_series(a, b) if a and b else None
    if not names:
        return None
    columns = []
    for _, c in nums:
        if not c:
            columns.append(None)                       # a dash column: no pin in that package, for each name
            continue
        vals = c.split(",")
        if len(vals) != len(names) or not all(re.fullmatch(r"\d{1,3}", v) for v in vals) \
                or any(int(x) >= int(y) for x, y in zip(vals, vals[1:])):
            return None
        columns.append(vals)
    if all(v is None for v in columns):
        return None
    rest = cells[nums[-1][0] + 1:]
    out = []
    for k, nm in enumerate(names):
        mid = [cells[i] if v is None else v[k] for (i, _), v in zip(nums, columns)]
        out.append(([nm] + mid + rest, [(1 + j, "" if v is None else v[k]) for j, v in enumerate(columns)]))
    return out


def _num_run(cells, start=0):
    """The table's number cells of a line's cells, from `start`: one run of them ("1 1", "6,7,8 1", "— 4"), not the
    numbers in the description after it. -> [(index, cell)], '' for a dash."""
    nums, started = [], False
    for i in range(start, len(cells)):
        c = cells[i]
        if _number_cell(cells, i, started):
            nums.append((i, c))
            started = True
        elif started and c in EMPTY:
            nums.append((i, ""))
        elif started:
            break
    return nums


_CONT_OPEN = re.compile(r"^\((?=[^)]*[A-Z])[A-Za-z0-9+\-/#~_]{2,10}\)$")      # '(IO3)'; not a footnote's '(1)', '(a)'
_JOINER = {"or", "and", "/", "&"}


def _wrapped(cells, nums, lines, li):
    """The second line of a name cell the table wrapped, as cells, or None: a row that prints its number first and
    then only its name ('7 /HOLD or /RESET': one to three words, no type or description after them), and a next line
    that goes on with the name: it starts with a bracketed other name ('(IO3) I/O Hold or Reset Input') or the row's
    last word hands over to it ('7 /HOLD or' over '/RESET I/O ...'). A next line that is a row of its own (it starts
    with a pin number), a heading or blank is none, and a no-connect row is never added to."""
    if nums[0][0] != 0 or li + 1 >= len(lines) or not all(c[:1].isdigit() for _, c in nums if c):
        return None                                    # (a ball table's rows are left as they were read)
    words = cells[nums[-1][0] + 1:]
    if not 1 <= len(words) <= 3 or _TABLE_HEAD.search(lines[li + 1]) or _NC_ROW.match(" ".join(words).strip(" .,;:()")):
        return None
    more = _cells(lines[li + 1])
    if not more or _number_cell(more, 0, False) or more[0] in EMPTY:
        return None
    hands_over = len(words) >= 2 and (words[-1].lower() in _JOINER or len(words[-1]) > 1 and words[-1][-1] in "/&")
    return more if _CONT_OPEN.match(more[0]) or hands_over else None


_BALL_ROWS = "ABCDEFGHJKLMNPRTUVWY"                  # the letters JEDEC gives a ball grid's rows (no I, O, Q, S, X, Z)


def _ball_grid(tokens):
    """Are these cells ('A1', 'B2', 'C1') the balls of a grid, as a table's BGA column prints them: two or more row
    letters, running on from A with none left out? Such cells are balls whatever stands beside them."""
    letters = {re.sub(r"\d+$", "", t) for t in tokens}
    if any(len(x) != 1 for x in letters):
        return True                                    # 'AA12': a big grid's row
    if any(x not in _BALL_ROWS for x in letters):
        return False
    at = sorted(_BALL_ROWS.index(x) for x in letters)
    return len(at) >= 2 and at == list(range(len(at)))


_SYMBOL_WORD = re.compile(r"^[a-z]{3,}$")


def _terminal_symbol(cells, i):
    """Is cells[i] ('A1', 'E2', 'I1') a terminal's symbol, a pin NAME that only looks like a ball? Only when the row
    itself says so: the cell right after it is the word the symbol stands for, written out in lower case and
    beginning with the symbol's letter ('A1 anode (diode 1)', 'E1 emitter TR1', 'I1 input (base) TR1'; K is the
    cathode), as a discrete part's 'Pin | Symbol | Description' table prints it. A ball table prints the pin's name
    there ('1 A1 VIN I Input'), in whatever rows of the grid its balls stand (review 2026-12-09, 3: the corner balls
    A1 A3 C1 C3, a continuation page's rows D and E, were taken for names)."""
    c = cells[i]
    word = cells[i + 1].strip("(),;:.") if i + 1 < len(cells) else ""
    if not re.fullmatch(r"[A-Z]\d{1,2}", c) or not _SYMBOL_WORD.match(word):
        return False
    return word[0] == c[0].lower() or c[0] == "K" and word.startswith("cathode")


_ROWS = {}                 # a page's text -> (its rows, their line numbers)
_WINDOWS = {}              # a line's name words -> (the names they may spell, the names they may start with)
_LOOSE = {}                # a name -> its loose class
KEPT = 50000               # how many of each are kept (review 2026-12-09, 6: a PDF's pages are read once for the first
#                            reading and once more for the second, each page's rows again for every pin and every check)


def _rows(text, at=None):
    """Lines of a page -> [(joined name candidates, [cells that are pin-number cells])]. at: a list that is given
    each row's line number (in _joined_lines). A page's rows are read once and kept (_ROWS): the list handed out is
    the caller's own, its rows are not to be changed."""
    key = text if isinstance(text, str) else str(text or "")
    got = _ROWS.get(key)
    if got is None:
        if len(_ROWS) > KEPT // 100:
            _ROWS.clear()
        got = _ROWS[key] = _read_rows(key)
    if at is not None:
        at.extend(got[1])
    return list(got[0])


def _read_rows(text):
    """_rows' reading of one page: (its rows, the line number of each)."""
    rows, where = [], []
    lines = _joined_lines(text)
    named = []                                         # (row, how many of its number cells are plain numbers)
    for li, raw in enumerate(lines):
        cells = _cells(raw)
        if len(cells) < 2:
            continue
        if len(cells) > 3 and cells[1].lower() in _RANGE_WORDS:   # "D0 to D3 2, 3, 4, 5": a range of names that a
            run = _num_run(cells, 3)                              # ball-like name (D0) would start the number run
            while run and not run[-1][1]:
                run.pop()
            got = _range_row(cells, run) if run else None
            if got:                                               # (only when it reads one way: else as before)
                for row in got:
                    rows.append(row)
                    where.append(li)
                continue
        nums = _num_run(cells)
        if len(nums) >= 2 and nums[0][0] == 0 and not nums[0][1][0].isdigit() and "," not in nums[0][1] \
                and (re.fullmatch(r"\d{1,3}(?:,\d{1,3})*", nums[1][1]) or not nums[1][1]):
            nums = nums[1:]                            # "A0 1 1 — 1": a pin NAMED like a ball, then its numbers
            # ("L1 8, 9": TPS63020's inductor pins, a list of two numbers)
        while nums and not nums[-1][1]:
            nums.pop()
        if not any(c for _, c in nums):
            continue
        k = nums[0][0] - 1
        m = _GLUED.match(cells[k]) if k >= 1 else None
        if m:                                          # "...terminal forGND 1 —": a wrapped description glued to the
            cells = cells[:k] + [m.group(1), m.group(2)] + cells[k + 1:]   # row's name; the name is its own cell
            nums = [(i + 1, c) for i, c in nums]
        got = _range_row(cells, nums)                  # "1I0 to 4I0 2, 5, 11, 14": a row per name
        if got:
            rows.extend(got)
            where.extend([li] * len(got))
            continue
        more = _wrapped(cells, nums, lines, li)
        words = cells[nums[-1][0] + 1:]
        if more:                                       # the name cell's second line belongs to this row
            cells = cells + more
        rows.append((cells, nums))
        where.append(li)
        k = next((j for j, (_, c) in enumerate(nums) if not c or not c[0].isdigit()), len(nums))
        if nums[0][0] == 0 and 0 < k < len(nums) and all(c and not c[0].isdigit() and "," not in c for _, c in nums[k:]):
            named.append((len(rows) - 1, k))           # "1 A1 anode": pin 1, and a name that looks like a ball?
        if more and len(words) == 3:                   # a name of four words or more ('/HOLD or /RESET (IO3)'): the
            rows.append((cells[:nums[-1][0] + 1] + ["".join(words)] + more, nums))   # first line's words as one
            where.append(li)
    # The cells after the pin numbers that look like balls are names only when every such row of the page says so
    # itself (_terminal_symbol): one cell, with the word it stands for after it. One row that does not (a ball
    # table's), or cells that are a grid's rows from A on, and they are all a column of balls, as they were read.
    if named and all(k == len(rows[r][1]) - 1 and _terminal_symbol(rows[r][0], rows[r][1][k][0]) for r, k in named) \
            and not _ball_grid({c for r, k in named for _, c in rows[r][1][k:]}):
        for r, k in reversed(named):                   # names, not a second column of balls: the row read that way too
            rows.insert(r + 1, (rows[r][0], rows[r][1][:k]))
            where.insert(r + 1, where[r])
    if any(len(n) >= 2 and n[0][0] == 0 and n[1][0] == 1 and n[0][1].isdigit() and n[1][1].isdigit() for _, n in rows):
        for k, (cells, nums) in enumerate(rows):       # a table with two number columns: the dash that leads a row is
            if cells[0] in EMPTY and nums[0][0] == 1:  # the first column's empty cell ("- 3 CE": no such pin in that
                rows[k] = (cells, [(0, "")] + nums)    # package), not the row's name
    return rows, where


def _windows(words):
    """The names a line's name words may spell: any one to three of them in a row, joined (norm_name), and those of
    them that start with the first word. Kept by the words (_WINDOWS)."""
    key = tuple(words)
    got = _WINDOWS.get(key)
    if got is None:
        if len(_WINDOWS) > KEPT:
            _WINDOWS.clear()
        got = _WINDOWS[key] = (
            frozenset(norm_name("".join(words[k:j])) for k in range(len(words)) for j in range(k + 1, min(len(words), k + 3) + 1)),
            frozenset(norm_name("".join(words[:j])) for j in range(1, min(len(words), 3) + 1)))
    return got


def _index(rows):
    """What each line of `rows` may be named, to look a name up in: ({name: [lines]}, the same for the names that
    start a line's words, {loose class: lines}: filled when first asked for). The name is printed before the line's
    numbers ("OUT A 1 1 O ...": any one to three words of them) or after them ("1 OUT A ...": of the first three
    words)."""
    named, lead = {}, {}
    for k, (cells, nums) in enumerate(rows):
        every, first = _windows(cells[:nums[0][0]] or cells[nums[-1][0] + 1:][:3])
        for w in every:
            named.setdefault(w, []).append(k)
        for w in first:
            lead.setdefault(w, []).append(k)
    return named, lead, {}


def _loose_of(name):
    """loose_class, kept by the name (_LOOSE). The answer is handed back from a local: another thread may empty the
    store between the look and the read (review 2026-12-09, round 2: a KeyError then)."""
    got = _LOOSE.get(name, _LOOSE)                     # (the store itself: not kept yet; None is an answer too)
    if got is _LOOSE:
        if len(_LOOSE) > KEPT:
            _LOOSE.clear()
        got = _LOOSE[name] = loose_class(name)
    return got


def _naming(rows, name, loose=False, more=(), index=None):
    """The lines that name `name`, as their numbers in `rows` followed by `more`, in order. loose: the name may be
    matched by its class (loose_names), but only when no line of `rows` prints it letter for letter. more: lines
    matched the same way that do not count as printing it. index: _index of rows + more, when the caller has it."""
    named, lead, kinds = index or _index(list(rows) + list(more))
    target = norm_name(name)
    hit = set(named.get(target, ()))
    # 'GATE' is the 'G' of a transistor's drawing, and back; but only as the row's own name, its leading words (D2 F7:
    # 'ID drain current VGS = 5 V', a spec line, 'named' D on 5)
    for alt in TERMINAL_ALT.get(target, ()):
        hit.update(lead.get(alt, ()))
    if not loose:
        return sorted(hit)
    if target in ("+", "-"):                           # a bare sign is printed only as a whole name: the '-' cell
        exact = any(norm_name("".join(c[:n[0][0]] or c[n[-1][0] + 1:][:3])) == target   # of '15 IN2 -' in a
                    and all(re.fullmatch(r"[\d,]+", x) for _, x in n) for c, n in rows)        # drawing is IN2-'s
    else:
        exact = any(k < len(rows) for k in hit)
    kind = None if exact else _loose_of(target)
    if kind:
        if not kinds:                                  # the lines by the class of each name they may spell
            for w, ks in named.items():
                if _loose_of(w):
                    kinds.setdefault(_loose_of(w), set()).update(ks)
            kinds[None] = ()
        hit.update(kinds.get(kind, ()))
    return sorted(hit)


def _named_rows(rows, name, loose=False, more=(), index=None):
    """Which lines name `name` (_naming): [bool], one for each of `rows` and then of `more`."""
    out = [False] * (len(rows) + len(more))
    for k in _naming(rows, name, loose, more, index):
        out[k] = True
    return out


def _find(rows, name, num, found=None, loose=False, index=None):
    """Columns (index among the line's number cells) where `num` is printed on a line that names `name` (_naming),
    and whether the name was printed at all (with any numbers). found: {column: [the line's number cells]} of the
    lines that matched, for the variant check in check(). loose: the name may be matched by its class
    (loose_names), but only when no line of the page prints it letter for letter. index: _index(rows), when the
    caller looks many names up in the same rows."""
    cols, seen, num = set(), False, str(num)
    for k in _naming(rows, name, loose, index=index):
        seen = True
        nums = rows[k][1]
        for col, (_, c) in enumerate(nums):
            if c and num in _numbers(c):
                cols.add(col)
                if found is not None:
                    found.setdefault(col, [x for _, x in nums])
    return cols, seen


def _other_package(lines, col, k, most, table=()):
    """Column k of the matched lines is plainly another package than column `col`'s numbered one: it prints a pin
    number above this part's highest (a 14-pin TSSOP column beside the 8-pin ones, a 16-pin QFN beside the 14-pin
    SOIC), or ball names (B1, C2: a DSBGA column) where this part's pins are plain numbers. table: every row of the
    table's span (its number cells), so a pin the symbol leaves unnamed counts too."""
    span = [c for f in lines for c in [f.get(col)] if c] + [c for c in table if len(c) > max(col, k)]
    vals = [x for c in span if k < len(c) for x in _numbers(c[k]) if x]
    mine = [x for c in span if col < len(c) for x in _numbers(c[col]) if x]
    if not vals or not mine or not all(x.isdigit() for x in mine):
        return False
    return any(not x.isdigit() for x in vals) or bool(most) and any(int(x) > most for x in vals if x.isdigit())


def variant_columns(lines, col, most=0, table=()):
    """The other number columns of the matched lines that give some pin another number than column `col` does (a
    table with SOIC and SOT-23 columns, or MCP6L01 / MCP6L01R): '' when every column agrees or there is no other.
    most: this part's highest pin number, table: the table's rows: a column that is plainly another package
    (_other_package) is not counted."""
    out = []
    width = max((len(c) for f in lines for c in f.values()), default=0)
    for k in range(width):
        if k == col or _other_package(lines, col, k, most, table):
            continue
        if any(c and k < len(c) and not any(_numbers(c[k])) and any(_numbers(c[col])) for c in (f.get(col) for f in lines)):
            continue                                   # no number for a pin this part names: a package without that pin
        for f in lines:
            cells = f.get(col)
            if cells and k < len(cells) and set(_numbers(cells[k])) != set(_numbers(cells[col])) \
                    and not set(_numbers(cells[k])) & set(_numbers(cells[col])):
                out.append(f"column {k + 1}")
                break
    return ", ".join(out)


def _span(rows, lines, col):
    """The number cells of every row of the table the pins matched in (column `col`): from the first to the last
    matched row, and on to the rows next to them while they have as many number cells (its unnamed pins, its N.C.s)."""
    hit = [f[col] for f in lines if f.get(col)]
    cells = [[x for _, x in nums] for _, nums in rows]
    at = [i for i, c in enumerate(cells) if c in hit]
    if not at:
        return []
    lo, hi, wide = min(at), max(at), max(len(c) for c in hit)
    while lo > 0 and len(cells[lo - 1]) == wide:
        lo -= 1
    while hi + 1 < len(cells) and len(cells[hi + 1]) == wide:
        hi += 1
    return cells[lo:hi + 1]


def _top(rows, pins, loose=()):
    """The highest pin number printed on the lines of `rows` that name one of `pins` (0 when none). loose: the names
    matched by class (loose_names), as _find matches them: 4IN+ names the symbol's '+'."""
    names, top = {norm_name(nm) for _, nm in pins}, 0
    kinds = {loose_class(n) for n in loose} - {None}
    for cells, nums in rows:                          # a table row only: the name is all that comes before the numbers
        before = cells[:nums[0][0]]                   # ("4OUT 20 Output"), or what starts after them ("1 OUTA ..."),
        after = cells[nums[-1][0] + 1:][:3]           # never a name inside a sentence or a spec line ("VCC supply
        cand = {norm_name("".join(before))} if before else {norm_name("".join(after[:j])) for j in (1, 2, 3)}
        if not before and not after or not (cand & names or kinds and any(loose_class(c) in kinds for c in cand)):
            continue                                  # current 25 100")
        top = max([top] + [int(x) for _, c in nums for x in _numbers(c) if x.isdigit()])
    return top


def _row_names(cells, nums):
    """What a table row is named, when the line is one: the name is all that comes before its numbers ("4OUT 20
    Output"), or what starts after them ("1 OUTA ..."); never a name inside a sentence or a spec line."""
    before, after = cells[:nums[0][0]], cells[nums[-1][0] + 1:][:3]
    return {norm_name("".join(before))} if before else {norm_name("".join(after[:j])) for j in (1, 2, 3) if after[:j]}


def _a_table_names(rows, names, loose=()):
    """Does some line of `rows` name one of `names` as a table row does (_row_names; a loose name by its class)? A
    page of spec lines that only mentions the pins ('VI = 5.5 V or GND 0 to 5.5 V 5 uA') does not."""
    want = {norm_name(n) for n in names}
    kinds = {loose_class(n) for n in want if n in loose} - {None}
    return any(c in want or kinds and loose_class(c) in kinds for cells, nums in rows for c in _row_names(cells, nums))


def _fewer_channels(rows, pins):
    """The page is the table of a device with fewer amplifiers than the symbol: the symbol has two or more inputs of
    one sign ('+' on 3 and 5), the page fewer rows naming an input of that sign (the single's IN+ row beside the
    dual's table elsewhere in a family datasheet)."""
    for sign in ("+", "-"):
        mine = sum(1 for _, nm in pins if norm_name(nm) == sign)
        if mine >= 2 and sum(1 for cells, nums in rows if any(name_class(c) == sign for c in _row_names(cells, nums))) < mine:
            return True
    return False


def _figure_rows(text):
    """figure_lines' "NAME NUMBER" lines as _rows gives a table's (a name such as E0 or A1 is not taken for a number)."""
    rows = []
    for line in str(text or "").splitlines():
        cells = line.split()
        if len(cells) >= 2 and _INT.match(cells[-1]):
            rows.append((cells, [(len(cells) - 1, cells[-1])]))
    return rows


# Package families a pin table's header may name, one per number column ('NAME SOT-23 SC70', 'NAME X2SON SOT-23').
# Longest first, so 'TSOT23' is not read as 'SOT23' and 'HTSSOP' not as 'TSSOP'. A name not in this list is no
# package: a header with one is not used.
FAMILIES = sorted({"X2SON", "WSON", "VSON", "USON", "SON", "WQFN", "VQFN", "UQFN", "QFN", "TQFN", "TDFN", "WDFN", "UDFN",
                   "DFN", "HVQFN", "DHVQFN", "DSBGA", "WCSP", "BGA", "LGA", "HTSSOP", "TSSOP", "MSOP", "VSSOP", "HVSSOP", "SSOP", "QSOP",
                   "TSOP", "SOIC", "SO", "PDIP", "DIP", "SOT223", "TSOT23", "SOT23", "SOT353", "SOT363", "SOT323",
                   "SOT553", "SOT563", "SOT89", "SC70", "SC88", "SC59", "SC74", "TO220", "TO92", "TO263", "TO252", "DPAK",
                   "D2PAK", "LCCC", "CDIP", "CFP", "TQFP", "LQFP", "QFP", "PLCC", "CSP", "SOIJ"}, key=len, reverse=True)


def _family(token):
    """'SOT-23' / 'SOT23' / 'SOT-23-5' / '8-SOIC' / 'SC70' -> its family ('SOT23', 'SOIC', 'SC70'), else ''. A token
    that is a family and more ('SOT-23-THN', 'SOICW') is none."""
    t = str(token or "").strip().strip("(),;:").upper()
    cands = [t]
    m = re.match(r"^\d{1,3}-(.+)$", t)                   # '8-SOIC': DigiKey's pin count first
    if m:
        cands.append(m.group(1))
    for c in list(cands):
        m = re.match(r"^(.+?)-\d{1,3}$", c)                # 'SOT-23-5', 'SOIC-8': the pin count last
        if m:
            cands.append(m.group(1))
    if t.replace("-", "") not in FAMILIES:
        m = re.match(r"^([A-Z]{2,6})\d{1,3}$", t)          # 'TSSOP28', 'HVQFN28': NXP's header, the count run on
        if m:
            cands.append(m.group(1))
    for c in cands:
        if c.replace("-", "") in FAMILIES:
            return c.replace("-", "")
    return ""


def package_families(texts):
    """The package families a part's land names and case texts name ('SOT-23-5', 'Package_SO:SOIC-8_3.9x4.9mm',
    '8-SOIC (0.154", 3.90mm Width)', 'SOT-353_SC-70-5' -> {'SOT353', 'SC70'})."""
    out = set()
    for t in texts or ():
        t = str(t or "").split(":")[-1]
        for tok in re.split(r"[_\s,]+", re.sub(r"\([^)]*\)", " ", t)):
            f = _family(tok)
            if f:
                out.add(f)
    return out


def _package_header(text, width):
    """The columns of the page's pin-table header that names one package per number column ('NAME SOT-23 SC70' for a
    two-column table -> [('SOT23', 'SOT-23'), ('SC70', 'SC70')]: family, as printed), or None: no such line, several different ones, or one whose
    package names are not `width`."""
    found = []
    for line in str(text or "").splitlines():
        toks = line.split()
        fams = [_family(t) for t in toks]
        named = [f for f in fams if f]
        if len(named) < 2:
            continue
        rest = [t for t, f in zip(toks, fams) if not f]
        if any(not re.fullmatch(r"(?i)NAME|PIN|NO\.?|FUNCTION|DESCRIPTION|TYPE|I/O|[A-Z]{1,4}\d?|\([A-Z0-9]{1,5}\)", t)
               for t in rest):
            continue                                  # a sentence that names packages, not a header ('DBV' / '(D)' codes may stand beside them)
        if len(named) == width and named not in found:
            found.append(named)
            printed = [t.strip("(),;:") for t, f in zip(toks, fams) if f]
    return list(zip(found[0], printed)) if len(found) == 1 else None


_TITLE = re.compile(r"(?i)\bpin\s+(?:functions?|descriptions?|configurations?|assignments?)\s*[:\-–]\s*(.+)$")
_DEVICE = re.compile(r"\b[A-Z]{1,6}\d{2,}[A-Za-z0-9]*")


def _titled_for(text):
    """The devices a page's pin table titles name: 'Table 4-1. Pin Functions: TL071x' -> {'TL071'} (the title's
    trailing lower-case x is its wildcard); a page with no such title: empty."""
    out = set()
    for line in str(text or "").splitlines():
        m = _TITLE.search(line.strip())
        if m:
            out |= {d for d in (re.sub(r"x+$", "", t).upper() for t in _DEVICE.findall(m.group(1))) if len(d) >= 4}
    return out


def _title_devices(line):
    """The devices one line names as a pin table's title ('Pin Functions - UCC27511' -> {'UCC27511'}), else empty."""
    return _titled_for(str(line or "").strip().split("\n")[0])


def _own_title(text, pins, col, loose=()):
    """The devices named by the title of the pin table these pins agree in, and those the page's other pin table
    titles name: (own, others). A page's tables are the rows under each title line that names a device ('Table 5-2.
    Pin Functions: LMV321'). The pins' own table is one in which EVERY pin agrees in column `col`: a drawing's labels
    stand over their table's title, under the table before, and some agree there too. own is empty when there is no
    such table: no title names a device, the pins agree only in rows above the first title, or only when the rows
    of two tables are put together."""
    at = []
    rows, lines = _rows(text, at), _joined_lines(text)
    titles = [(i, d) for i, d in ((i, _title_devices(ln)) for i, ln in enumerate(lines) if _TITLE.search(ln.strip())) if d]
    if not titles:
        return set(), set()
    index, full = _index(rows), None
    for n, nm in pins:
        mine = {sum(1 for i, _ in titles if i < at[k]) - 1                 # the title each agreeing row stands under
                for k in _naming(rows, nm, norm_name(nm) in loose, index=index)
                if col < len(rows[k][1]) and str(n) in _numbers(rows[k][1][col][1])}
        full = mine if full is None else full & mine
    full = {t for t in full or () if t >= 0}
    own = set().union(*[titles[t][1] for t in full]) if full else set()
    return own, set().union(*[d for t, (_, d) in enumerate(titles) if t not in full])


def _other_device(page_texts, pages, pins, col, loose=(), part=None, titles=None):
    """Why the pin table these pins agree with (on `pages`, in column `col`) may be another device's, or None. Its own
    title names devices (_own_title), and
    - the part number is known, and another pin table of the page or of the document is titled for this part while
      this one is not ('Pin Functions - UCC27512' for UCC27511DBVR, beside 'Pin Functions - UCC27511'), or names
      it more exactly (TLV9001S's table for TLV9001SIDBVR, when the list agrees with TLV9001's);
    - or no part number was given, and the page has another table titled for another device: which of the two this
      part is, the check was not told.
    titles: {page: text} of the pages in another reading; their titles are the document's too (round 2: the page
    laid out keeps a title that pypdf's text of the same page lost).
    Review 2026-12-09 (A2): the table agreed whatever its title said."""
    text = "\n".join(str((page_texts or {}).get(pg) or "") for pg in pages)
    own, others = _own_title(text, pins, col, loose)
    if not own:
        return None
    said = lambda devices: ", ".join(sorted(devices)[:3])
    if not part:
        if others - own:
            return (f"page {pages[0]}'s table agrees, and its title names {said(own)}; the page has another pin table "
                    f"titled for {said(others - own)}, and which device this part is was not given to the check")
        return None
    p = re.sub(r"[^A-Z0-9]", "", str(part).upper())
    exact = lambda devices: max([len(d) for d in devices if p.startswith(d)], default=0)   # how exactly a title names it
    for pg, t in list((page_texts or {}).items()) + list((titles or {}).items()):
        if pg not in pages:
            others = others | _titled_for(t)
    if exact(others) > exact(own):
        mine = max((d for d in others if p.startswith(d)), key=len)
        return (f"page {pages[0]}'s table agrees, but its title names {said(own)}, and another pin table is titled "
                f"for {mine}: this one is not {part}'s")
    return None


def _is_part(devices, part):
    """Does one of a title's device names begin this part number ('TL072' and TL072CDR; not 'TL072M', not 'TL071')?"""
    p = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())
    return bool(p) and any(p.startswith(d) for d in devices)


def _package_name(word):
    """Is what a pin table's title names a package and not a device? A title's device is a run of capitals and digits
    (_DEVICE), and so is a package's name written without its hyphen: 'SC70', 'SOT23', 'TO220AB', 'SOIC14', 'QFN16'."""
    w = str(word or "").upper()
    return bool(package_words(w) or _family(w) or _PACKAGE_COUNT.match(w))


def _others_only(text, part):
    """Do a page's pin table titles name other devices only ('Pin Functions: TL071x' for TL072CDR)? Not when they
    name no device, this part, or a package: 'Pin Functions: SC70 package' may head this part's own other package
    (review 2026-12-09, round 2, own finding: such a page was left out as another device's table)."""
    titled = _titled_for(text)
    return bool(titled) and not _is_part(titled, part) and not any(_package_name(d) for d in titled)


def _named_column(text, lines, per, mine):
    """A table whose number columns are packages, its header naming each ('NAME SOT-23 SC70'): (the column of this
    part's family, a 'where' text) when exactly one header column is one of `mine` and every pin is printed with its
    number in that column; else None (the table stays unchecked)."""
    if not mine:
        return None
    width = max((len(c) for f in lines for c in f.values()), default=0)
    head = _package_header(text, width)
    if not head:
        return None
    cols = [k for k, (f, _) in enumerate(head) if f in mine]
    if len(cols) != 1 or not all(cols[0] in c for c, _ in per):
        return None
    if any(len(f.get(cols[0]) or ()) != width for f in lines):
        return None                                   # a row the text layer printed with fewer cells ('VSS 8 444 4 44'):
        #                                               its numbers may not sit under the header's columns
    return cols[0], f"pin table, its {head[cols[0]][1]} column (the header names one package per column)"


ABOVE = 8                 # the lines over a pin table that are its heading: its title and the lines just above


def _heading(text, pins, col, loose=()):
    """A pin table's own heading on its page, as text: the ABOVE printed lines over the first row the pins matched
    in column `col`, and the table down to the last such row (a header may name the package in a row of its own). ''
    when the rows are not found. Review 2026-11-23, round 2 (C2): what names a text pin order's package."""
    at = []
    rows, lines = _rows(text, at), _joined_lines(text)
    hit = [at[k] for k in range(len(rows)) for n, nm in pins
           if col in _find([rows[k]], nm, n, loose=norm_name(nm) in loose)[0]]
    if not hit:
        return ""
    lo, left = min(hit), ABOVE
    while lo > 0 and left:
        lo -= 1
        left -= bool(lines[lo].strip())
    return "\n".join(lines[lo:max(hit) + 1])


def _printed_low(rows, name, num, col, names=()):
    """Does the row of pin `num` (its number in column `col`) print `name` with an active-low mark the text layer
    itself carries (/EN, EN#, nRESET, a combining overline)? A bar drawn as a line is not in the text."""
    from .eval.score import active_low
    target = norm_name(name)
    for cells, nums in rows:
        if col >= len(nums) or str(num) not in _numbers(nums[col][1]):
            continue
        words = cells[:nums[0][0]] or cells[nums[-1][0] + 1:][:3]
        if any(norm_name(raw) == target and active_low(raw, names) for k in range(len(words))
               for j in range(k + 1, min(len(words), k + 3) + 1) for raw in ["".join(words[k:j])]):
            return True
    return False


def _bar_num(w):
    """A word of bar_rows' line as a pin-number cell: '12', '3,', '#1' (a table that prints its numbers '#1')."""
    w = w.strip(",;:()").replace("–", "-")
    return w[1:] if re.fullmatch(r"#\d{1,3}", w) else w


def _bar_hits(lines, name, num):
    """Every sight of `name` on a row of pin `num`, as the reader sees the page (bar_rows' lines): [barred?], one for
    each line that has the name within three words of the number."""
    target, hits = norm_name(name), []
    for line in lines or ():
        at = [i for i, (_, w, _) in enumerate(line) if str(num) in _numbers(_bar_num(w))]
        mine = [(min(abs(i - k) for k in at), b) for i, (_, w, b) in enumerate(line)
                if at and i not in at and norm_name(w.strip(",;:()")) == target]
        if mine and min(mine)[0] <= 3:                 # the copy nearest the number (two as near, a drawing printed
            hits += [b for d, b in mine if d == min(mine)[0]]   # twice on one line: both count)
    return hits


def _drawn_low(lines, name, num):
    """Is `name` on the row of pin `num` printed with a bar over it, as the reader sees the page (bar_rows' lines)?
    True / False when every line that has the name within three words of the number says the same, else None (the
    row was not found, or two lines differ)."""
    hits = _bar_hits(lines, name, num)
    return None if not hits or len(set(hits)) > 1 else hits[0]


def _marks(pins, rows, col, pages, bars=None):
    """The active-low marks of the pins that agreed, compared on their own (review 2026-11-23, 1.9): norm_name drops
    the mark, so ~{Q} and Q are both 'Q' and each is found on both rows; a PDF draws the bar as a line, so the text
    has 'Q' twice. -> None when no mark is in doubt, else the verdict: 'disagreed' when the PDF marks a pin active
    low (in its text, or a bar drawn over that row's name: bars) and the symbol does not; 'unchecked' when the symbol
    marks a pin active low, or has the same name with and without the mark on two pins, and neither the text nor a
    drawn bar shows which row is the barred one.
    And 'unchecked' when the symbol's pin has no mark and the PDF could not show that it has none (review 2026-12-09,
    A1: a bar that was not seen counted as no bar): the page prints the pin both with a bar and without (two devices'
    rows in one table); the name is printed with a bar on the page and its own row was not found (a number column
    stored as one word); or the name is printed sideways (a landscape table: bar_rows sees no bar there)."""
    from .eval.score import active_low
    names = [nm for _, nm in pins]
    low = {n: active_low(nm, names) for n, nm in pins}
    printed = {n: _printed_low(rows, nm, n, col, names) for n, nm in pins}
    group = {}
    for n, nm in pins:
        group.setdefault(norm_name(nm), []).append(n)
    try:
        seen = bars(pages) if bars else {}
    except Exception:
        seen = {}
    seen = seen or {}
    lines = [ln for pg in pages for ln in seen.get(pg) or ()]
    barred = {norm_name(w.strip(",;:()")) for ln in lines for _, w, b in ln if b}       # names printed with a bar
    turned = set().union(*[set((seen.get("turned") or {}).get(pg) or ()) for pg in pages])
    sideways = any(pg in (seen.get("sideways") or ()) for pg in pages)
    flipped, unsettled, both, apart, unseen = [], [], [], [], []
    for n, nm in pins:
        twins = [m for m in group[norm_name(nm)] if m != n]
        pair = any(low[m] != low[n] for m in twins)             # Q beside ~{Q}
        hits = _bar_hits(lines, nm, n) if lines else []
        bar = None if not hits or len(set(hits)) > 1 else hits[0]
        pdf = True if printed[n] or bar else False if bar is False or any(printed[m] for m in twins) else None
        if pdf and not low[n]:
            flipped.append(f"pin {n} {nm}")
        elif low[n] and not pdf or pair and pdf is None:
            unsettled.append(f"pin {n} {nm}")
        elif not low[n] and not printed[n] and len(set(hits)) > 1:
            both.append(f"pin {n} {nm}")
        elif not low[n] and not printed[n] and not hits and norm_name(nm) in barred:
            apart.append(f"pin {n} {nm}")
        elif not low[n] and not printed[n] and not hits and (sideways or norm_name(nm) in turned):
            unseen.append(f"pin {n} {nm}")
    page = pages[0]
    if flipped:
        return {"status": "disagreed", "page": page,
                "why": f"the pin numbers agree with page {page}, but it prints {', '.join(flipped[:4])} with an "
                       "active-low bar or mark and the symbol's pin has none"}
    if unsettled:
        return {"status": "unchecked", "page": page,
                "why": f"the pin numbers agree with page {page}, but the text layer cannot show an active-low bar (a "
                       f"drawn line), and {'no bar is drawn over the name on the row of' if lines else 'there is no PDF to look for the bar of'} "
                       f"{', '.join(unsettled[:4])}"}
    if both:
        return {"status": "unchecked", "page": page,
                "why": f"the pin numbers agree with page {page}, but it prints {', '.join(both[:4])} both with an "
                       "active-low bar and without one (two rows of the table, or a row and a drawing): which is this "
                       "part's is not settled"}
    if apart:
        return {"status": "unchecked", "page": page,
                "why": f"the pin numbers agree with page {page}, but it prints {', '.join(apart[:4])} with an active-low "
                       "bar somewhere, and the pin's own row was not found to see whether the bar is this pin's"}
    if unseen:
        return {"status": "unchecked", "page": page,
                "why": f"the pin numbers agree with page {page}, but its table is printed sideways on the page, where an "
                       f"active-low bar drawn over a name cannot be seen ({', '.join(unseen[:4])}"
                       f"{' ...' if len(unseen) > 4 else ''})"}
    return None


_NC_ROW = re.compile(r"(?i)^(?:N\.?\s*/?\s*C\.?|DNC|DNU|NU|NO(?:T|N)?[\s-]*(?:INTERNAL(?:LY)?\s*)?CONNECT(?:ION|ED)?|"
                     r"DO\s*NOT\s*CONNECT|RESERVED|RSVD|NOT\s*USED|UNUSED|[-–—‒]+)$")


# What a no-connect row may not say of its pin (review 2026-11-23, round 3, minor: 'RESERVED 3 Must be tied to VIN'
# counted as not connected): an order to connect it. 'Do not connect', 'must be left open', 'may be tied to GND' are none.
_TIE = re.compile(r"(?i)\b(?:must|shall|should|needs?\s+to|ha(?:s|ve)\s+to|required?)\b[^.;]*?\b(?:tie|tied|connect|connected|"
                  r"pull|pulled|ground|grounded|short|shorted|bias|biased|bypass|bypassed)\b|"
                  r"^\W*(?:tie|connect|pull|short|ground|bypass)\b")
_NOT_TIE = re.compile(r"(?i)\bnot\b|\bleft\b|\bleave\b|float|\bopen\b|unconnected|\bmay\b|\bcan\b|\boptional")
_NC_SAID = re.compile(r"(?i)\bno(?:t|n)?[\s-]*(?:internal(?:ly)?\s*)?(?:connect|bond|used|pin)|\bunconnected|\bunused|\bleave\b|"
                      r"\bleft\b|\bfloat|\bopen\b|\bN\.?\s*/?\s*C\b|\breserved\b")
_DASHES = re.compile(r"^[-\u2013\u2014\u2012\s]+$")
# A line between two rows that starts another table (round 3, A7): a table's title or header, or a short line that
# names a package or a version ('SOT-23-5 version'). A row's description running on to the next line is none.
_TABLE_HEAD = re.compile(r"(?i)\bpin\s+(?:functions?|descriptions?|configurations?|assignments?|names?|outs?)\b|"
                         r"^\s*(?:table|figure|fig\.)\s*\d|^\s*(?:(?:PIN|NAME|NO\.?|NUMBER|SYMBOL|FUNCTION|DESCRIPTION|TYPE|I/O)\s*){2,}$")
_VERSION = re.compile(r"(?i)\b(?:versions?|variants?|options?|packages?)\b")


def _breaks(text, rows=None):
    """The rows of a page (their index in _rows) before which another table starts: a blank line, or a heading
    (_TABLE_HEAD; a line of six words or fewer that names a package or a version), stands between the row and the one
    before it. Review 2026-11-23, round 3 (A7): the rows of a second table lower on the page, or of one above, were
    taken for rows of the table the pins agreed with."""
    at = []
    got = _rows(text, at)
    if rows is not None and len(got) != len(rows):
        return set()
    lines, out = _joined_lines(text), set()
    for k in range(1, len(at)):
        for ln in lines[at[k - 1] + 1:at[k]]:
            if not ln.strip() or _TABLE_HEAD.search(ln) \
                    or len(ln.split()) <= 6 and (_VERSION.search(ln) or package_words(ln)):
                out.add(k)
                break
    return out


def _quiet(quiet, pins, rows, col, pages, loose=(), cut=()):
    """The pins the symbol calls NC, or leaves without a name, confirmed too (review 2026-11-23, 1.10: they were
    dropped before comparing, so a read that called EN and FB 'NC' agreed on the six pins left). In the table the
    named pins agreed with (its rows from the first to the last matched one, and the rows next to them of the same
    width), the row that prints such a pin's number in the agreeing column must be a no-connect row (NC, N.C., DNC,
    RESERVED, a dash, 'No internal connection'). -> None, or the verdict: 'disagreed' when the table names
    the number of a pin the symbol calls NC otherwise, 'unchecked' for one the symbol leaves blank (check's
    `blank`), and 'unchecked' when the table has no row the check recognises for such a pin's number (review
    2026-11-23, round 2, C4: no row counted as nothing against it, and a row is not recognised when its number is
    printed '3*', '3(1)', '03', after a dash, first in a table that prints the name first, or under its name on the
    line above: the read's 'NC' for EN then agreed). Only a no-connect row confirms, and EVERY row of the table that
    prints the number must be one (round 3, A7: 'NC 3 No connection (fixed)' beside 'EN 3 Enable' confirmed the
    read's NC). cut: the rows before which another table starts (_breaks): the table is the stretch between two of
    them that holds most of the agreeing rows; another pin table on the page that names the number otherwise leaves
    it 'unchecked' (which of the two is this part's is not in the text)."""
    if not quiet:
        return None
    page = pages[0]
    said = lambda ps: f"{', '.join(ps[:4])}, which the symbol {'calls not connected' if any(nm for _, nm in quiet) else 'gives no name'}"
    names = [(n, norm_name(nm), loose_class(nm) if norm_name(nm) in loose else None) for n, nm in pins]
    cells = [[x for _, x in nums] for _, nums in rows]

    def cands(k):
        c, nums = rows[k]
        words = c[:nums[0][0]] or c[nums[-1][0] + 1:][:3]
        return {" ".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, min(len(words), i + 3) + 1)}

    def has(k, n):
        return col < len(cells[k]) and str(n) in _numbers(cells[k][col])

    def lead(k):
        """The dash cells between a row's name and its first number: the columns in which it has no pin."""
        c, nums = rows[k]
        before = c[:nums[0][0]]
        return sum(1 for w in before if w in EMPTY) if any(w not in EMPTY for w in before) else 0

    def nc_parts(k):
        """A row whose whole name is a no-connect one ('NC', 'N.C.', a dash, 'No internal connection') -> (its name,
        what it says after it), else None. Not a part of the name: 'EN - 3' is EN's row with a dash column."""
        c, nums = rows[k]
        before = [w for w in c[:nums[0][0]] if w not in EMPTY] or c[:nums[0][0]]
        after = c[nums[-1][0] + 1:]
        for name, rest in ([(before, after)] if before else [(after[:j], after[j:]) for j in (1, 2, 3)]):
            if name and _NC_ROW.match(" ".join(name).strip(" .,;:()")):
                return name, " ".join(rest)
        return None

    def tied(k):
        """A no-connect name whose row orders the pin connected ('N.C. No connection. Must be connected to ground')."""
        got = nc_parts(k)
        return bool(got) and bool(_TIE.search(got[1])) and not _NOT_TIE.search(got[1])

    def nc_row(k):
        """Is the row a no-connect row: a no-connect name, and nothing after it that gives the pin a net?"""
        got = nc_parts(k)
        if not got or tied(k):
            return False                               # 'RESERVED 3 Must be tied to VIN': a pin that needs a net
        name, said = got
        if _DASHES.match(" ".join(name)) and said.strip(" .,;:()-\u2013\u2014\u2012") and not _NC_SAID.search(said):
            return False                               # '- 3 Enable input': a dash for a name, and a function after it
        return True
    hit = [k for k in range(len(rows)) for n, nm, kind in names if has(k, n)
           and any(norm_name(c) == nm or kind and loose_class(norm_name(c)) == kind for c in cands(k))]
    if not hit:                                        # the table's rows are not found again: nothing was confirmed
        return {"status": "unchecked", "page": page,
                "why": f"page {page}'s table has no no-connect row for {said([f'pin {n}' for n, _ in quiet])}: not confirmed"}
    part = lambda k: sum(1 for b in cut if b <= k)       # which table of the page row k stands in
    count = {}
    for k in set(hit):
        count[part(k)] = count.get(part(k), 0) + 1
    own = max(count, key=lambda t: (count[t], -t))       # the table most of the named pins agreed in
    hit = [k for k in hit if part(k) == own]
    lo, hi, wide = min(hit), max(hit), max(len(cells[k]) for k in hit)
    while lo > 0 and len(cells[lo - 1]) == wide and part(lo - 1) == own:
        lo -= 1
    while hi + 1 < len(rows) and len(cells[hi + 1]) == wide and part(hi + 1) == own:
        hi += 1
    first = sum(1 for k in set(hit) if rows[k][1][0][0] == 0) * 2 > len(set(hit))     # the table prints the number first
    named, blank, unseen, elsewhere, must = [], [], [], [], []
    title = lambda k: " ".join(rows[k][0][:rows[k][1][0][0]] or rows[k][0][rows[k][1][-1][0] + 1:][:1])
    for n, nm in quiet:
        # another pin table on the page (two or more of the named pins agree in it too) that names this number
        elsewhere += [f"pin {n} {title(k)}" for k in range(len(rows)) if count.get(part(k), 0) >= 2 and part(k) != own
                      and has(k, n) and (rows[k][1][0][0] == 0) == first and not nc_row(k)]
        mine = [k for k in range(lo, hi + 1) if has(k, n) and (rows[k][1][0][0] == 0) == first]
        if not mine:                                   # no row for its number that the check can read: it may be
            # left out of the table, or printed in a way not recognised. A no-connect row whose number stands in this
            # column once the dashes before it are counted as cells confirms it (TI's 'N/C - 4 - No internal
            # connection' under X2SON and SOT-23 columns: _rows starts the cells at the first number)
            if not any(len(cells[k]) < wide and (rows[k][1][0][0] == 0) == first and nc_row(k) and 0 <= col - lead(k) < len(cells[k])
                       and lead(k) and str(n) in _numbers(cells[k][col - lead(k)]) for k in range(lo, hi + 1)):
                unseen.append(f"pin {n}")
            continue
        other = [k for k in mine if not nc_row(k)]
        if not other:
            continue                                   # no-connect rows only: confirmed
        c, nums = rows[other[0]]                       # a row that names it otherwise, whatever the rows beside it say
        what = title(other[0])
        if nm and tied(other[0]):                      # the table's own 'N.C.' that must be tied (DS3231's pins 5-12):
            must.append((f"pin {n}", " ".join((c[:nums[0][0]] + c[nums[-1][0] + 1:])[:9])))   # said as an order to
            continue                                   # connect it, not as a name (review 2026-12-09, 8)
        if _NC_ROW.match(what.strip(" .,;:()")):       # a no-connect name, and a row that gives the pin a net or a function
            what += f" ('{' '.join(c[nums[-1][0] + 1:][:6])}')"
        (named if nm else blank).append(f"pin {n} {what}")
    if must:
        return {"status": "disagreed", "page": page,
                "why": f"page {page}'s table says {', '.join(p for p, _ in must[:4])}{' ...' if len(must) > 4 else ''} "
                       f"must be connected ('{must[0][1]}'), and the symbol calls "
                       f"{'it' if len(must) == 1 else 'them'} not connected"}
    if named:
        return {"status": "disagreed", "page": page,
                "why": f"page {page}'s table names {', '.join(named[:4])}, and the symbol calls "
                       f"{'it' if len(named) == 1 else 'them'} not connected"}
    if blank:
        return {"status": "unchecked", "page": page,
                "why": f"page {page}'s table names {', '.join(blank[:4])}, and the symbol gives "
                       f"{'it' if len(blank) == 1 else 'them'} no name: not compared"}
    if unseen:
        return {"status": "unchecked", "page": page,
                "why": f"page {page}'s table has no no-connect row for {said(unseen)}: not confirmed (the row may be "
                       "left out, or printed in a way the text check does not read)"}
    if elsewhere:
        return {"status": "unchecked", "page": page,
                "why": f"page {page} has another pin table that names {', '.join(elsewhere[:4])}, and the symbol calls "
                       f"{'it' if len(elsewhere) == 1 else 'them'} not connected: which table is this part's is not in the text"}
    return None


# a pin table's row for the exposed pad, named with no number of its own (TI "PGND PowerPAD(TM) Power ground", "GND
# Exposed Thermal Pad", "EP — Exposed pad"): a read numbers it one above the package's pins (TPS63020: PGND = 15)
_EP_CELL = r"(?:PowerPAD|Power\s*Pad|Exposed\s+(?:Thermal\s+|Die\s+)?Pad|Thermal\s+Pad|EPAD|E\.?P\.?|PAD)(?![A-Za-z])"


def _ep_pin(pins, pin_count=None):
    """The read's exposed pad among `pins`, or None: the one pin numbered one above every other (and above the
    package's pin count, when known), so a table that prints it by name only can still agree."""
    nums = sorted((int(n), (n, nm)) for n, nm in pins if str(n).isdigit())
    if len(nums) < 3 or nums[-1][0] != nums[-2][0] + 1 or len(nums) != len(pins):
        return None
    if re.fullmatch(r"N\.?C\.?|DNC|NIC|-+|", norm_name(nums[-1][1][1]), re.I):   # a no-connect is no exposed pad (an NC
        return None                                                        # the table leaves out stays unconfirmed)
    if isinstance(pin_count, int) and nums[-1][0] != pin_count + 1:
        return None
    # with no pin count, a three-terminal part's pin 3 named as its input or output is a lead (a regulator's VI=3 on
    # SOT-223 / DPAK, where the tab is another pin), not an exposed pad: AMS1117, MCP test 2026-12-15
    if not isinstance(pin_count, int) and len(nums) == 3 and loose_class(nums[-1][1][1]) in IO:
        return None
    if [k for k, _ in nums[:-1]] != list(range(1, nums[-1][0])):   # the others must be 1..N, each once
        return None
    return nums[-1][1]


def _ep_printed(ep, texts):
    """Does one of the agreeing table's pages print the exposed pad's name on a row that gives the exposed pad in place
    of a number ("PGND PowerPAD(TM) Power ground", "EP Exposed Pad ...", "Exposed Thermal Pad GND")?"""
    name = norm_name(ep[1])
    for t in texts:
        for line in str(t or "").splitlines():
            cells = line.split()
            if not cells:
                continue
            m = re.match(_EP_CELL, line.strip(), re.I)
            if re.match(r"\s*\S+\s+" + _EP_CELL, line, re.I) and norm_name(cells[0]) == name:
                return True                            # "PGND PowerPAD ..."
            if m and name in {norm_name(c) for c in line.strip()[m.end():].split()[:2]}:
                return True                            # "Exposed Pad GND ..."
    return False


def check(page_texts, pins, figures=(), pin_count=None, part=None, package=(), bars=None, blank=False, _ep=True,
          titles=None):
    """page_texts: {page number: text}; pins: [(num, name)]; figures: [(page, text)] of pinout drawings
    (figure_lines), each read as a table of its own; bars: bar_rows for these pages, when there is a PDF (the bars
    drawn over active-low names: _marks); pin_count: the package's, when known; part: the part number,
    when known (a table on another page titled only for other devices of the family is then not a doubt about the
    agreeing table titled for this part); titles: {page: text} of the PDF's pages in another reading, whose pin
    table titles count too when a table titled for this part is looked for (check_pdf's second reading: the page
    of the part's own table may be one it did not read again) -> verdict dict (see the
    module doc). A table elsewhere that names these pins otherwise but prints a pin number above this part's highest
    (TL074's 20-pin LCCC table after its 14-pin SOIC one) is another package's: it is not a doubt about this one."""
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or [] if str(n).strip()]
    ep = _ep_pin(pins, pin_count) if _ep else None     # (from every pin: a no-connect left out is never the pad)
    every = pins                                       # (the plain check below gets the no-connects too)
    most = max([int(n) for n, _ in pins if n.isdigit()] + [pin_count if isinstance(pin_count, int) else 0])
    # confirmed after the named ones agree (_quiet). blank: a pin with no name too (a datasheet read's symbol; not a
    # KiCad symbol's, which draws an op-amp's outputs and a gate's pins without a name)
    quiet = [(n, nm) for n, nm in pins if NC.match(nm) or blank and not nm]
    pins = [(n, nm) for n, nm in pins if nm and not NC.match(nm)]
    if len(pins) < 2:
        return {"status": "unchecked", "why": "fewer than two named pins to compare"}
    units = sorted((page_texts or {}).items()) + [(pg, t) for pg, t in figures or ()]
    if not any(str(t or "").strip() for _, t in units):
        return {"status": "unchecked", "why": "the PDF has no text layer (scanned?)"}
    if ep:                                             # the exposed pad, printed by name with no number: matched
        v = check(page_texts, every, figures, pin_count, part, package, bars, blank, _ep=False, titles=titles)
        if v["status"] in ("agreed", "disagreed") or v.get("doubt") or "page" in v:
            return v                                   # (only when the plain check finds no table at all: one that
            #                                            prints every pin with its number and leaves a no-connect pin
            #                                            or a bar open says so, not 'the exposed pad is not printed')
        pins = [p for p in pins if p != ep]            # after the table that names the others agrees (_ep_printed)
    loose = loose_names(pins)
    mine = package_families(package)
    best, agreed, conflicts, at = None, None, [], None     # at: the agreeing table's rows, column and page(s)
    cut = set()                                            # the rows of that page before which another table starts
    for i, (page, text) in enumerate(units):
        drawn = i >= len(units) - len(figures or ())
        rows = _figure_rows(text) if drawn else _rows(text)
        if not rows:
            continue
        lines, index = [{} for _ in pins], _index(rows)
        per = [_find(rows, nm, n, f, loose=norm_name(nm) in loose, index=index) for (n, nm), f in zip(pins, lines)]
        named = sum(1 for _, seen in per if seen)
        if named < len(pins):
            if best is None or named > best[1]:
                best = (page, named, None)
            continue
        common = set.intersection(*[cols for cols, _ in per])
        if common:
            col = min(common)
            other = variant_columns(lines, col, most, _span(rows, lines, col))
            named = _named_column(text, lines, per, mine) if other and not drawn else None
            if named is not None:                   # the header names each column's package, and one is this part's
                col, other = named
            elif other:                             # another package or variant of the part numbers these pins other
                return {"status": "unchecked", "page": page, "doubt": True,   # ways: which column is this part's is not in
                        "why": f"page {page}'s table gives these pins other numbers in another column ({other}): which "
                               "column is this part's package or variant is not in the text"}
            if agreed is None:
                agreed = {"status": "agreed", "page": page, "column": col, "pins": len(pins),
                          "where": "pin drawing" if drawn else other if named is not None else "pin table"}
                if not drawn:                       # the table's own heading: what may name its package (package_doubt)
                    agreed["above"] = _heading(text, pins, col, loose)
                at = (rows, col, [page])
                cut = set() if drawn else _breaks(text, rows)
            continue
        miss = [f"{nm}={n}" for (n, nm), (cols, _) in zip(pins, per) if not cols]
        if miss and most and _top(rows, pins, loose) > most:  # a bigger package's table (TL074M's 20-pin LCCC): not this one
            continue
        missed = [nm for (n, nm), (cols, _) in zip(pins, per) if not cols]
        if miss and (not _a_table_names(rows, missed, loose) or _fewer_channels(rows, pins)):
            continue                                   # spec lines that only mention the names, or a single's table
        if miss:                                       # every pin named on this page, some only with other numbers:
            conflicts.append((page, miss))             # maybe another variant's table (MCP6L01 / MCP6L01R on two pages)
        if agreed is not None:
            continue
        if all(cols for cols, _ in per):
            best = (page, named, "the numbers are in different columns of the table (a mix of packages?)")
            continue
        if len(per) >= 3 and len(miss) * 3 <= len(per):  # most pins right, a few printed with other numbers: a real
            return {"status": "disagreed", "page": page,      # difference, not a page that only mentions the names
                    "why": f"page {page} prints {', '.join(miss[:4])} with other numbers"}
        best = (page, named, f"page {page}: {', '.join(miss[:4])} not printed with that number")
    if agreed is None:                                 # a table that runs over two pages: read as one
        pages = sorted((page_texts or {}).items())
        for (pa, ta), (pb, tb) in zip(pages, pages[1:]):
            rows = _rows(ta) + _rows(tb) if pb == pa + 1 else []
            lines, index = [{} for _ in pins], _index(rows)
            per = [_find(rows, nm, n, f, loose=norm_name(nm) in loose, index=index)
                   for (n, nm), f in zip(pins, lines)] if rows else []
            common = set.intersection(*[cols for cols, _ in per]) if per else set()
            if not common:
                continue
            col, where = min(common), f"pin table (pages {pa} and {pb})"
            if variant_columns(lines, col, most, _span(rows, lines, col)):
                # a column per package (NXP's 'TSSOP28 HVQFN28', the header printed again on the second page): the
                # header must name this part's package for one column, every pin printed in it (_named_column)
                named = _named_column(f"{ta}\n{tb}", lines, per, mine)
                if named is None:
                    continue
                col, where = named[0], named[1].replace("pin table", where, 1)
            agreed = {"status": "agreed", "page": pa, "column": col, "pins": len(pins), "where": where, "above": ""}
            at = (rows, col, [pa, pb])
            cut = _breaks(ta) | {k + len(_rows(ta)) for k in _breaks(tb)}     # the page break itself is none
            break
    if agreed is not None and agreed["where"] != "pin drawing":
        why = _other_device(page_texts, at[2], pins, at[1], loose, part, titles)   # a table titled for a sibling device
        if why:
            return {"status": "unchecked", "page": agreed["page"], "doubt": True, "why": why}
    if agreed is not None and conflicts and part and _is_part(_titled_for((page_texts or {}).get(agreed["page"])), part):
        conflicts = [(pg, miss) for pg, miss in conflicts           # 'Pin Functions: TL071x' beside the agreeing
                     if not _others_only((page_texts or {}).get(pg), part)]    # 'Pin Functions: TL072x': another device's table
    if agreed is not None and ep and not _ep_printed(ep, [(page_texts or {}).get(pg) for pg in at[2]]):
        return {"status": "unchecked", "page": agreed["page"],
                "why": f"page {agreed['page']}'s table names {len(pins)} of {len(pins) + 1} pins: the exposed pad "
                       f"{ep[1]}={ep[0]} is not printed as this part's exposed pad"}
    if agreed is not None and ep:
        agreed["pins"] += 1
    if agreed is not None:
        if conflicts:                                  # a table on another page names the same pins with other numbers:
            pg, miss = conflicts[0]                    # which table is this part's is not in the text, whichever came first
            return {"status": "unchecked", "page": agreed["page"], "doubt": True,
                    "why": f"page {agreed['page']}'s table agrees, but page {pg} prints {', '.join(miss[:4])} with other "
                           "numbers (another package or variant?): which table is this part's is not in the text"}
        return _quiet(quiet, pins, *at, loose=loose, cut=cut) or _marks(pins, *at, bars=bars) or agreed
    if best is None:
        return {"status": "unchecked", "why": "no pin table found in the text layer"}
    out = {"status": "unchecked", "why": best[2] or f"page {best[0]} names {best[1]} of {len(pins)} pins"}
    if best[2] or conflicts:                           # names printed with other numbers somewhere: a doubt about the
        out["doubt"] = True                            # read, which no other check may settle (pin_drawing)
    return out


_INT = re.compile(r"^\d{1,3}$")
_NAME = re.compile(r"^[A-Za-z0-9+\-−–_/#~.()]{1,12}$")


def _merged(runs):
    """Text runs (x, y, text, size) with a name split across runs joined (pypdf gives "V" and the subscript "CC" as
    two, the subscript a little lower): a run that starts where an earlier one on its line ends. Pin numbers are never
    joined."""
    out = []
    for x, y, t, sz in sorted(runs, key=lambda r: r[0]):
        for i, (px, py, pt, psz) in enumerate(out):
            if not _INT.match(t) and not _INT.match(pt) and abs(y - py) <= 0.45 * psz \
                    and -0.5 <= x - (px + 0.6 * psz * len(pt)) <= 0.3 * psz:
                out[i] = (px, py, pt + t, psz)
                break
        else:
            out.append((x, y, t, sz))
    return out


def _gap(a, b):
    """The room between two placed runs (x, y, text, size) on one line, from the near end of one to the near start of
    the other (a run is about 0.6 x size wide per character): a long name printed left of its pin number ('RA3/MCLR/VPP
    4', PIC12F1572) starts far from the number but ends beside it (2026-12-01)."""
    wa, wb = 0.6 * a[3] * len(str(a[2])), 0.6 * b[3] * len(str(b[2]))
    return max(0.0, a[0] - (b[0] + wb), b[0] - (a[0] + wa))


def figure_lines(runs):
    """Pinout drawings on one page -> one text per drawing, "NAME NUMBER" a line, for check(figures=...).
    runs: [(x, y, text, size)] as the PDF places its text (page_figures). A drawing is columns of pin numbers (each
    column at least two numbers one above the other, at one x) whose numbers together are exactly 1..K, each once
    (a lone number beside them, SOT-23's pin 3, joins when it completes the run). Each number takes the one name on its
    line nearest to it, when that name is clearly nearer (1.6 x) than any other on the line and its own nearest
    number is this one: a name halfway between two numbers is left out (unchecked, never guessed). Rotated text
    (a QFN's top and bottom rows) is not read here."""
    runs = _merged(runs)
    nums = [(x, y, int(t), sz) for x, y, t, sz in runs if _INT.match(t) and 0 < int(t) <= 300]
    names = [(x, y, t, sz) for x, y, t, sz in runs if not _INT.match(t) and _NAME.match(t)]
    cols = []                                          # numbers at one x (left or right edge), one above the other
    for n in sorted(nums, key=lambda r: (r[0], -r[1])):
        for c in cols:
            if abs(c[0][0] - n[0]) <= 1.5 or abs(c[0][0] + 0.6 * c[0][3] * len(str(c[0][2]))
                                                   - n[0] - 0.6 * n[3] * len(str(n[2]))) <= 1.5:
                c.append(n)
                break
        else:
            cols.append([n])
    cols = [c for c in cols if len(c) >= 2 and len({round(r[1]) for r in c}) == len(c)]
    figs = []                                          # columns side by side (rows overlapping, under 250 pt apart)
    for c in sorted(cols, key=lambda c: c[0][0]):
        lo, hi = min(r[1] for r in c), max(r[1] for r in c)
        for f in figs:
            if lo <= f["hi"] + 1 and hi >= f["lo"] - 1 and c[0][0] - f["x"] < 250:
                f["nums"] += c
                f["lo"], f["hi"], f["x"] = min(lo, f["lo"]), max(hi, f["hi"]), c[0][0]
                break
        else:
            figs.append({"nums": list(c), "lo": lo, "hi": hi, "x0": c[0][0], "x": c[0][0]})
    out = []
    for f in figs:
        have = {r[2] for r in f["nums"]}
        k = max(have)
        for n in nums:                                 # a lone number completing 1..K (SOT-23's pin 3)
            if n not in f["nums"] and (n[2] == k + 1 or n[2] not in have) and n[2] <= k + 1 \
                    and f["lo"] - 2 <= n[1] <= f["hi"] + 2 and f["x0"] - 150 <= n[0] <= f["x"] + 150:
                f["nums"].append(n)
                have.add(n[2])
                k = max(have)
        vals = [r[2] for r in f["nums"]]
        if sorted(vals) != list(range(1, len(vals) + 1)) or len(vals) < 3:
            continue
        line_of = lambda a, b: abs(a[1] - b[1]) <= 0.45 * max(a[3], b[3]) + 0.5
        lines = []
        for n in f["nums"]:
            near = sorted((_gap(m, n), m) for m in names if line_of(m, n) and _gap(m, n) <= 60)
            if not near or len(near) > 1 and near[1][0] < 1.6 * near[0][0] + 2:   # (+2 pt: two names both touching
                # the number, gap 0 each, are as near as each other)
                continue
            nm = near[0][1]
            mine = sorted((_gap(nm, o), o[2]) for o in nums if line_of(nm, o))
            if mine[0][1] != n[2] or len(mine) > 1 and mine[1][0] < 1.6 * mine[0][0] + 2:
                continue                               # the name is another number's, or halfway between two
            lines.append(f"{nm[2]} {n[2]}")
        if lines:
            out.append("\n".join(lines))
    return out


TERMINAL = {"GATE": "G", "SOURCE": "S", "DRAIN": "D", "BASE": "B", "EMITTER": "E", "COLLECTOR": "C"}
# a transistor's terminal written out and as its letter are one name for check() (_find): onsemi's 'G 1 / S 2 / D 3'
# drawing against a read's 'Gate' / 'Source' / 'Drain' (2026-12-01)
TERMINAL_ALT = {**{k: {v} for k, v in TERMINAL.items()}, **{v: {k} for k, v in TERMINAL.items()}}
_TERMINAL_SETS = ({"G", "S", "D"}, {"B", "E", "C"})


_PIN_WORD = re.compile(r"(?i)^pin\s?([1-3])$")


def _terminal_pairs(runs, words, letters=(), pin_words=True):
    """(x, y, key, number) for each terminal name on a page (a word of 'words': a dict, or a function of the run's
    text that gives its key or None; or a capital letter of 'letters')
    whose pin number 1-3 is right beside it: the number within two text heights, clearly nearer (1.6 x) than any
    other, and the name that number's nearest too. A number between two names: nothing."""
    names, nums = [], []
    for x, y, t, sz in runs:
        if not sz or sz <= 0:
            continue
        key = (words(t) if callable(words) else words.get(t.upper())) if len(t) > 1 else t if t in letters else None
        pin = pin_words and _PIN_WORD.match(t)         # Infineon: 'Gate' over 'pin1', 'Drain' over 'pin 3'
        if key:
            names.append((x + 0.25 * sz * len(t), y, key, sz))
        elif t in ("1", "2", "3") or pin:
            nums.append((x + 0.25 * sz * len(t), y, int(pin.group(1) if pin else t), sz))
    dist = lambda a, b: ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5

    def nearest(a, others):
        near = sorted((dist(a, o), i) for i, o in enumerate(others))
        if not near or near[0][0] > 2 * a[3] or len(near) > 1 and near[1][0] < 1.6 * near[0][0]:
            return None
        return near[0][1]
    pairs = []
    for i, nm in enumerate(names):
        j = nearest(nm, nums)
        if j is not None and nearest(nums[j], names) == i:
            pairs.append((nm[0], nm[1], nm[2], nums[j][2]))
    return pairs


def terminal_lines(runs):
    """A transistor's pin drawing on one page -> one text per drawing, "G 1" a line (as figure_lines gives). The
    schematic symbol is drawn with each terminal's name (GATE / SOURCE / DRAIN, BASE / EMITTER / COLLECTOR, or the
    capital letter) and its pin number right beside it, above or below (_terminal_pairs). A drawing is three such
    pairs close together: one full set of terminals, the numbers 1, 2, 3 each once.
    Letters with no numbers (Diodes Inc.), a number between two names, a set drawn twice side by side: nothing."""
    pairs = _terminal_pairs(runs, TERMINAL, ("G", "S", "D", "B", "E", "C"))
    dist = lambda a, b: ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    groups = []                                        # pairs within 110 pt of one another: one drawing
    for pr in sorted(pairs):
        mine = [g for g in groups if any(dist(pr, q) <= 110 for q in g)]
        for g in mine[1:]:
            mine[0].extend(g)
            groups.remove(g)
        (mine[0] if mine else groups.append([]) or groups[-1]).append(pr)
    out = []
    for g in groups:
        keys, vals = [q[2] for q in g], [q[3] for q in g]
        if len(g) == 3 and set(keys) in _TERMINAL_SETS and sorted(vals) == [1, 2, 3]:
            out.append("\n".join(f"{k} {v}" for k, v in zip(keys, vals)))
    return out


DIODE_TERMINAL = {"ANODE": "A", "CATHODE": "K"}
_CASE_STYLE = re.compile(r"\bCASE\s+(\d{2,4}[A-Z]{0,2})(?:[-−–]\d{2})?\s*,?\s*STYLE\s+(\d{1,2})\b", re.I)
_STYLE_BLOCK = r"\bSTYLE\s+{n}\s*:\s*PIN\s+1\s*\.\s*(.+?)\s+2\s*\.\s*(.+?)\s+3\s*\.\s*(.+?)(?=\s+STYLE\s+\d|\s+(?:4\s*\.|DIM\b|NOTES?\b)|$)"
_NC_WORDS = re.compile(r"(?i)^(?:N\.?\s*C\.?|NO\s+CONNECT(?:ION)?|NOT\s+CONNECTED)$")


_CAPTION_WORDS = re.compile(r"(?i)\bCASE\s+\d{2,4}[A-Z]{0,2}(?:-\d{2})?\b|\bSTYLE\s+\d{1,2}\b")


def _outline_caption(text):
    """Is a text run the caption under a package outline and nothing else: the package's name(s), 'CASE 318',
    'STYLE 8' ('SOT-23', 'SOT-23 (TO-236)', 'CASE 318-08 STYLE 8')? It says which outline is drawn, not what a lead
    is. A run with any other word in it ('SOT-23 COMMON') is none."""
    t = re.sub("[−–—‐‑‒]", "-", " ".join(str(text or "").split()))
    rest = _CAPTION_WORDS.sub(" ", t)
    for a, b, _, _ in sorted(_package_spans(rest), reverse=True):
        rest = rest[:a] + " " + rest[b:]
    return rest != t and not re.sub(r"[\s(),;.]", "", rest)


def _diode_role(word):
    w = " ".join(str(word or "").split()).strip(" .,;").upper()
    return "A" if w == "ANODE" else "K" if w == "CATHODE" else "N" if _NC_WORDS.match(w) else None


def _diode_word(text):
    """A text run that CONTAINS anode or cathode is a diode terminal: 'A', 'K', or 'X' when it names both (a series
    pair's joined third lead, 'CATHODE/ANODE': review 2026-11-23, only the exact words counted and the pair was read
    as one diode with pin 3 not connected)."""
    t = str(text or "").upper()
    a, k = "ANODE" in t, "CATHODE" in t
    return "X" if a and k else "A" if a else "K" if k else None


def diode_orders(page_texts, page_runs=(), package=None, doubts=None, part=None):
    """The pin orders of a single diode in a three-lead package (SOT-23, SC-70) that the datasheet's own words give:
    'ANK' = pin 1 anode, pin 2 not connected, pin 3 cathode. Two sources, read as text, never guessed:
    (a) the symbol drawn with the words ANODE and CATHODE, each with its pin number right beside it (onsemi's '3
    CATHODE' / '1 ANODE'), the third lead drawn there with no label or a no-connect one (any other label, 'COMMON',
    'CATHODE/ANODE': a pair, nothing); (b) the outline's style table that the front page points to ('CASE 318 STYLE
    8' -> 'STYLE 8: PIN 1. ANODE 2. NO CONNECTION 3. CATHODE'). Every ANODE / CATHODE pair in the PDF must name the
    same pin (a sheet that draws a common-cathode pair too has two anodes: nothing), the front page names one style
    only, that style's table is found (a style named but not found is not settled, whatever is drawn), and it names
    one anode, one cathode and one pin not connected. -> sorted list of distinct orders: one
    order settles it; none or two do not. package: this part's land name(s): the one order then counts only when
    every page it was read on is this package's (package_doubt; review 2026-11-23, 1.4), else [] and the reason is
    added to the list `doubts`. Not given (None): the bare text check, which no release may rest on. part: this
    part's number (package_doubt)."""
    found, used = set(), []                            # used: the pages an order was read on
    drawn = []                                         # (page, pairs) of every page with an ANODE / CATHODE pair
    for page, runs in page_runs or ():
        pairs = _terminal_pairs(runs, _diode_word, pin_words=False)
        if pairs:
            drawn.append((page, runs, pairs))
    if drawn:
        if len(drawn) != 1 or len(drawn[0][2]) != 2 or {q[2] for q in drawn[0][2]} != {"A", "K"}:
            return []        # pairs on two pages, a second anode or cathode: a pair, a family, two parts drawn
        _, runs, pairs = drawn[0]
        nums = {q[3] for q in pairs}
        if len(nums) != 2:
            return []
        third = ({1, 2, 3} - nums).pop()
        cx, cy = sum(q[0] for q in pairs) / 2, sum(q[1] for q in pairs) / 2
        thirds = [r for r in runs if r[2] == str(third) and abs(r[0] - cx) <= 110 and abs(r[1] - cy) <= 110]
        mid = lambda r: (r[0] + 0.25 * r[3] * len(r[2]), r[1])           # as _terminal_pairs places a run
        taken = {(q[0], q[1]) for q in pairs}                             # the two words, each by its own number
        if any(len(r[2]) > 1 and _diode_word(r[2]) and mid(r) not in taken and abs(mid(r)[0] - cx) <= 110
               and abs(r[1] - cy) <= 110 for r in runs if r[3] and r[3] > 0):
            return []            # another anode / cathode word in the drawing, by no number of its own: not one diode
        for x, y, t, sz in thirds:                                        # the third lead's own label, when it has one,
            for r in runs:                                                # must say not connected: any other wording
                if r[3] and r[3] > 0 and not _INT.match(r[2]) and not _PIN_WORD.match(r[2]) and mid(r) not in taken \
                        and ((mid(r)[0] - mid((x, y, t, sz))[0]) ** 2 + (r[1] - y) ** 2) ** 0.5 <= 3 * (sz or r[3]) \
                        and not _NC_WORDS.match(" ".join(r[2].split()).strip(" .,;")) and not _outline_caption(r[2]):
                    return []                                             # ('COMMON', 'K1, A2') is a second diode's.
        #                                                                   (the outline's own caption, 'SOT-23' /
        #                                                                   'CASE 318' / 'STYLE 8' under the picture
        #                                                                   whose pin 2 this is, labels no lead)
        if max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a in pairs for b in pairs) <= 110 and thirds:
            order = ["N", "N", "N"]
            for q in pairs:
                order[q[3] - 1] = q[2]
            found.add("".join(order))
            used.append(drawn[0][0])
        # else: the two words far apart, or no third lead drawn beside them (a 2-pin variant's symbol, or the
        # package not drawn there): the words settle nothing; the style table may
    pages = sorted((page_texts or {}).items())
    texts = [" ".join(str(t or "").split()) for _, t in pages]
    styles = {(m.group(1), m.group(2)) for t in texts[:2] for m in _CASE_STYLE.finditer(t)}
    if len(styles) > 1:
        return []                                      # two styles named up front: two variants on one sheet
    if styles:
        case, n = next(iter(styles))                   # that case's own outline page: its style table
        blocks = {m.groups() for t in texts if re.search(r"\bCASE\s+" + re.escape(case) + r"\b", t, re.I)
                  for m in re.finditer(_STYLE_BLOCK.format(n=n), t, re.I)}
        if not blocks:
            return []                                  # the style the front page names is not in the text: not settled
        orders = set()
        for b in blocks:
            roles = [_diode_role(w) for w in b]
            if sorted(r or "?" for r in roles) == ["A", "K", "N"]:
                orders.add("".join(roles))
            else:
                return []                              # the style names something else (a pair, a transistor)
        found |= orders
        if orders:                                     # the front page that names the case and style ties it to the part
            used += [pg for (pg, _), t in list(zip(pages, texts))[:2] if _CASE_STYLE.search(t)]
    if len(found) == 1 and package is not None:
        why = next((w for w in (package_doubt(page_texts, pg, package, 3, part=part) for pg in used) if w), None)
        if why:
            if doubts is not None:
                doubts.append(f"it names pins 1, 2, 3 {', '.join(sorted(found)[0])}, but {why}")
            return []
    return sorted(found)


def diode_orders_pdf(pdf_bytes, package=None, doubts=None, part=None):
    """diode_orders on a PDF's text and placed text, [] when it cannot be read."""
    if not pdf_bytes:
        return []
    return diode_orders(page_texts(pdf_bytes), page_runs(pdf_bytes), package, doubts, part)


_PKG_LETTERS = "|".join(sorted({f for f in FAMILIES if f.isalpha()} | {"D2PAK", "SOP"}, key=len, reverse=True))
# A numbered package name as makers print it (review 2026-11-23, round 2, C2: 'TO 92', 'to-92', 'TO-' at a line's end
# and '92' on the next, 'TO-92MOD', 'TO-92Package' were not seen, so a sheet with one of them 'named one package
# only'): the family in either case when a hyphen or nothing joins it to its number, in capitals when only a space or
# a line break does (see _spaced), then any letters run on to it.
# Round 3 (A5): four digits for SOT and SOD (SOT-1123, SOT1061) and, in capitals with a hyphen, one (TO-3, TO-5, DO-4; not '1-to-8').
# Groups: 1 a lead count before, 2 the family and 3 / 4 its number (hyphen / joined), 5 and 6 the one-digit form, 7 and
# 8 the spaced form, 9 the letters run on, 10 a lead count after.
_PKG_NUM = re.compile(r"(?<![A-Za-z0-9])(?:(\d{1,3})-)?(?:(?i:(SOT|SOD|SC|TO|DO))(?:-\s*(\d{2,4})|(\d{2,4}))|"
                      r"(SOT|SOD|SC|TO|DO)-(\d)|(SOT|SOD|SC|TO|DO)\s+(\d{2,3}))"
                      r"(?!\d)([A-Za-z]*)(?![A-Za-z0-9])(?:-(\d{1,3})(?![A-Za-z0-9]))?")
_PKG_WORD = re.compile(r"(?i)(?<![A-Za-z0-9])(?:(\d{1,3})-)?(" + _PKG_LETTERS + r")(?:-(\d{1,3}))?(?![A-Za-z0-9])")
_PACKAGE_COUNT = re.compile(r"^(?:" + _PKG_LETTERS + r")\d{1,3}[A-Z]{0,2}$")     # 'SOIC14', 'TSSOP14', 'QFN16' (_package_name)
# Makers' own names for a package, which carry no JEDEC family: Zetex's E-Line and ROHM's SPT are TO-92-like leaded
# bodies; ROHM's SST3 / SMT3 / UMT3 / EMT3 / VMT3 / MPT3 / CPT3 are its names for SOT-23, SC-59, SOT-323, SOT-416,
# SOT-723, SOT-89 and DPAK (_SAME_PACKAGE)
_PKG_MAKER = re.compile(r"(?<![A-Za-z0-9])(?:(?i:E-?Line)|SPT|SST3|SMT3|UMT3|EMT3|VMT3|MPT3|CPT3)(?![A-Za-z0-9])")
_TO_NUMBERS = {"18", "39", "46", "52", "66", "72", "92", "126", "202", "218", "220", "225", "226", "236", "243", "247",
               "251", "252", "253", "261", "262", "263", "264", "268", "269", "270", "274", "277"}
# Two names of one outline (JEDEC's, JEITA's SC number, the maker's): review 2026-11-23, round 3, B4: a one-package
# sheet that prints both ('SOT89 (SC-62)', 'TO-92 (TO-226)') was a doubt. Only pairs that are one outline: SC-59 is
# not SOT-23, SC-88A (five leads) is not SC-88
_SAME_PACKAGE = ({"SOIC", "SO", "SOP"}, {"DPAK", "TO252", "TO252AA", "CPT3"}, {"D2PAK", "TO263", "TO263AB"},
                 {"SOT23", "SST3"}, {"SC59", "SMT3"}, {"SOT323", "SC70", "UMT3"}, {"SOT416", "SC75", "EMT3"},
                 {"SOT723", "VMT3"}, {"SOT89", "SC62", "TO243", "TO243AA", "MPT3"}, {"SOT223", "SC73", "TO261", "TO261AA"},
                 {"TO92", "TO226", "TO226AA", "SOT54", "SC43"}, {"SOD323", "SC76"}, {"SOD523", "SC79"}, {"SOT363", "SC88"})
# what a value has after its number and a package name has not: '%', a unit ('UP TO 92 %', 'TO 220 OHM', 'SC 70 pF')
_UNIT_NEXT = re.compile(r"[ \t]*(?:%|°|[pnuµμmkMG]?(?:V|A|W|F|H|Hz|Ω)(?![A-Za-z])|(?i:ohms?|volts?|amps?|watts?|percent|degrees?)(?![A-Za-z]))")


def _spaced(text, m):
    """Is 'TO 92' (the family, a space or a line break, the number) a package name and not words? The family in
    capitals, the number one JEDEC gives a TO outline, no number before it on its line ('-55 TO 150', '-65 TO
    92': a range) and no unit after it ('UP TO 92 %', 'CONNECT TO 220 OHM LOAD', 'SC 70 pF': round 3, B4)."""
    if m.group(7) == "TO" and m.group(8) not in _TO_NUMBERS:
        return False
    if not m.group(9) and _UNIT_NEXT.match(text, m.end(8)):
        return False
    return not re.search(r"\d[ \t]*(?:°[ \t]*C|[A-Za-z%]{0,2})[ \t]*\Z", text[:m.start()])     # on its own line


def package_words(text):
    """The packages a text names as words: {(name, lead count or None)}: 'SOT-23 (TO-236AB)' -> {('SOT23', None),
    ('TO236AB', None)}, 'SOT-23-5' -> {('SOT23', 5)}, '8-SOIC' -> {('SOIC', 8)}, 'to-92' / 'TO 92' -> {('TO92', None)},
    'TO-92MOD' -> {('TO92MOD', None)}, 'E-Line' -> {('ELINE', None)}. Up to three capitals after the number are part
    of the name (TO-236AB, TO-92MOD: another outline than TO-92); a word run on to it is not ('SOT-23Package' is
    SOT-23). A short family word with no lead count (SO, DIP, QFN: plain words and prefixes too) is not one."""
    return {(name, count) for _, _, name, count in _package_spans(text)}


def _package_spans(text):
    """package_words with each name's place in the text: [(start, end, name, lead count or None)]."""
    text = re.sub("[−–—‐‑‒]", "-", str(text or ""))             # onsemi's minus sign (one character for one)
    out = []
    for m in _PKG_NUM.finditer(text):
        if m.group(7) and not _spaced(text, m):
            continue
        if len(m.group(3) or m.group(4) or "") == 4 and (m.group(2) or "").upper() not in ("SOT", "SOD"):
            continue                                   # 'DO3316P-103' is a part number; four digits: SOT and SOD only
        tail = m.group(9) if m.group(9).isupper() and len(m.group(9)) <= 3 else ""
        count = m.group(1) or m.group(10)
        name = (m.group(2) or m.group(5) or m.group(7)).upper() + (m.group(3) or m.group(4) or m.group(6) or m.group(8)) + tail
        out.append((m.start(), m.end(), name, int(count) if count else None))
    for m in _PKG_WORD.finditer(text):
        count = m.group(1) or m.group(3)
        if count or len(m.group(2)) >= 4:
            out.append((m.start(), m.end(), m.group(2).upper(), int(count) if count else None))
    for m in _PKG_MAKER.finditer(text):
        out.append((m.start(), m.end(), m.group().replace("-", "").upper(), None))
    return out


# ---- Whose table is it? (review 2026-11-23, round 3, A5.) Two rounds listed more package names and each time a
# reviewer found a spelling not on the list ('To 92', 'TO-5', 'S-Mini', 'leaded'): a sheet whose other package is
# not recognised 'named this part's package only'. The order is tied to the PART instead. A part number is a run of
# capitals and digits as makers print one (2N3904, MMBT3904LT1G, BC847B); a sheet whose title or table heading
# names a part number that is not this part's, or prints beside a part number a package claim that is not this
# part's package, recognised or not ('ZQX package (XYZ3904)', 'MMXYZ3904 (ZQX)'), may print another variant's order.
_PART_NO = re.compile(r"(?<![A-Za-z0-9])\d{0,2}[A-Z]{1,6}\d{2,}[A-Z0-9]*(?=x*(?![A-Za-z0-9]))")
_NOT_PART = re.compile(r"^(?:Q[12]0[01]|UL94\w*|(?:ISO|IEC|EN|MIL|JESD|JEP|EIA|IPC|DIN|STD|MSL)\d+\w*)$")   # AEC-Q101, UL94V-0
TITLE = 4                 # the printed lines at the top of a page that are its title
# Words that stand beside a package's name and are none themselves. A word not here, in a package claim, is taken
# for a package name: 'leaded', 'radial', 'Flat', 'ZQX'.
_FILLER = {"package", "packages", "pkg", "plastic", "smd", "smt", "surface", "mount", "mounted", "mounting", "small",
           "outline", "signal", "in", "a", "an", "the", "of", "for", "is", "are", "type", "pin", "pins", "lead", "leads",
           "terminal", "terminals", "pb", "free", "halogen", "rohs", "compliant", "green", "npn", "pnp", "n", "p",
           "channel", "note", "notes", "see", "top", "bottom", "view", "continued", "marking", "code", "case", "style"}
_JOINS = {"and", "or", "/", "&", ",", "+"}


def _part_numbers(text):
    """The part numbers a text prints: [(start, end, number)]. A package's name (SOT23, TO236AB) and a standard's
    (AEC-Q101) are none."""
    text = str(text or "")
    inside = [(a, b) for a, b, _, _ in _package_spans(text)]
    return [(m.start(), m.end(), m.group()) for m in _PART_NO.finditer(text)
            if not _NOT_PART.match(m.group()) and not package_words(m.group())
            and not any(a <= m.start() < b for a, b in inside)]


def _listed(line):
    """The part numbers of a line that lists two or more, one after the other ('XYZ3904 / MMXYZ3904 NPN ...',
    'BC846, BC847 and BC848'): a title wherever the text layer puts it."""
    found = _part_numbers(line)
    if any(re.fullmatch(r"(?i)x*(?:\s|[,/;&|+]|and|or)*", line[a[1]:b[0]]) for a, b in zip(found, found[1:])):
        return {t for _, _, t in found}
    return set()


def _other_parts(numbers, part):
    """The part numbers of `numbers` that are not this part's: this part's are the ones its number begins with
    ('MMBT3904' and 'MMBT3904L' for MMBT3904LT1G). When the sheet prints none of those but a longer number that
    begins with this part's (the BOM has the base name), that one is this part's. part None: the longest."""
    p = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())
    numbers = set(numbers)
    if not any(p and p.startswith(t) for t in numbers):
        longer = [t for t in numbers if t.startswith(p)]
        if not longer:
            return sorted(numbers)
        p = max(sorted(longer), key=len)
    return sorted(t for t in numbers if not p.startswith(t))


def _claim(line, is_mine):
    """A package claimed beside a part number on `line` that is not this part's package -> the claim as printed, or
    None. A claim is what stands in brackets beside the number ('MMXYZ3904 (ZQX)'), what stands before the number in
    brackets ('ZQX (MMXYZ3904)') and what stands before the word 'package' ('in a ZQX package'). It is this part's
    when it is a name of this part's package (is_mine) with only filler words (_FILLER) by it; any other word in
    it is taken for a package name, known or not."""
    parts = _part_numbers(line)
    if not parts:
        return None
    marked = list(re.sub("[−–—‐‑‒]", "-", line))
    for a, b, _ in parts:
        marked[a:b] = " " * (b - a)
    for a, b, name, count in _package_spans(line):
        marked[a:b] = ("\x01" if is_mine((name, count)) else "\x02") + " " * (b - a - 1)
    marked = "".join(marked)
    words = lambda t: re.findall(r"[\x01\x02]|[A-Za-z0-9]+|[/&,+]", t)
    plain = lambda w: w.lower() in _FILLER or w.lower() in _JOINS or w.isdigit()

    def before(end):
        """The claim that ends at `end`: read backwards from there, this part's package (and others joined to it
        by 'and', '/') must come before any word that is no filler."""
        at = max(marked.rfind(c, 0, end) for c in ";:|()") + 1
        seen = need = False
        for w in reversed(words(marked[at:end])):
            if w == "\x01":
                seen, need = True, False
            elif w == "\x02" or not plain(w) and (need or not seen):
                return line[at:end].strip()
            elif w.lower() in _JOINS:
                need = seen
            elif not plain(w):
                break                                  # prose before this part's package name
        return None
    for m in re.finditer(r"\(([^()]*)\)", marked):
        if any(m.start() <= a < m.end() for a, _, _ in parts):      # 'ZQX (MMXYZ3904)': what stands before the number
            bad = before(m.start())
        else:                                                       # 'MMXYZ3904 (ZQX)': what stands in the brackets
            bad = line[m.start(1):m.end(1)].strip() if any(w == "\x02" or w != "\x01" and not plain(w)
                                                           for w in words(m.group(1))) else None
        if bad:
            return bad
    for m in re.finditer(r"(?i)\b(?:packages?|pkg)\b", marked):
        bad = before(m.start())
        if bad:
            return bad
    return None


def _variant_doubt(page_texts, page, package, leads, above, part):
    """Why the table (or drawing) on page `page` may be another variant's than this part's, or None: see _PART_NO.
    The table's own heading decides (above: its title and the lines over it; a drawing's page: its top lines); the
    datasheet's title (the top of its first page) when the heading names no part number. A line anywhere on those
    pages that lists two part numbers counts as a title."""
    mine, count = own_packages(package)
    is_mine = lambda w: w[0] in mine and (w[1] is None or w[1] in (count, leads) or not (count or leads))
    printed = lambda t: [ln for ln in str(t or "").splitlines() if ln.strip()]
    pages = page_texts or {}
    here = printed(pages.get(page))
    head = printed(above) if above else here[:TITLE]
    numbers = {t for ln in head for _, _, t in _part_numbers(ln)}
    lines, what = here, f"page {page}'s heading"
    if not numbers:                                    # the heading names no part: the datasheet's title does
        first = printed(pages[min(pages)]) if pages else []
        numbers = {t for ln in first[:TITLE] for _, _, t in _part_numbers(ln)}
        head, lines, what = head + first[:TITLE], here + first, "the datasheet's title"
    numbers |= {t for ln in lines for t in _listed(ln)}
    others = _other_parts(numbers, part)
    if others:
        return f"{what} names {'another part number' if len(others) == 1 else 'other part numbers'} " \
               f"({', '.join(others[:4])}): the order may be that part's package's, not this part's"
    for ln in head:
        bad = _claim(ln, is_mine)
        if bad:
            return f"{what} prints '{bad[:40]}' beside a part number, which is not this part's package: which " \
                   "package's order it prints is not in the text"
    return None


def own_packages(package):
    """The names this part's package goes by, from its land's name and the names the package tables file under that
    land ('SOT-23' -> SOT23, TO236, TO236AB; 'SOT-323_SC-70' -> SOT323, SC70; 'SOIC-8_3.9x4.9mm_P1.27mm' -> SOIC, SO,
    SOP with 8 leads) -> (names, lead count or None). package: the land name(s); a distributor's case group is not
    used here (DigiKey's 'TO-236-3, SC-59, SOT-23-3' lists SC-59, another body, for every SOT-23 part)."""
    from .stdparts import ALIASES
    names, count = set(), None
    for t in package or ():
        land = str(t or "").split(":")[-1]
        for base, n in package_words(land.replace("_", " ")):
            names.add(base)
            count = count or n
        names |= {b for k, v in ALIASES.items() if v and v == land for b, _ in package_words(k)}
    for same in _SAME_PACKAGE:
        if names & same:
            names |= same
    return names, count


def package_doubt(page_texts, page, package, leads=None, where="", above=None, part=None):
    """Why a pin order read on page `page` of a PDF may not be this part's, or None: the packages the PDF names
    (_named_doubt), then the part numbers and package claims of the table's heading (_variant_doubt; round 3, A5:
    the first alone rests on recognising every other package's name). A table whose own header named this
    package's column needs no more. part: this part's number, when known."""
    why = _named_doubt(page_texts, page, package, leads, where, above)
    if why or "the header names one package per column" in str(where or ""):
        return why
    return _variant_doubt(page_texts, page, package, leads, above, part)


def _named_doubt(page_texts, page, package, leads=None, where="", above=None):
    """Why a pin order read on page `page` of a PDF may not be this part's package's, or None (review 2026-11-23,
    1.4: a family datasheet whose text prints only the TO-92 table gave the TO-92 order to the SOT-23 part). It is
    this package's when every package the PDF names is this part's own (one package only), or the table's header
    named this package's column (check's `where`), or the table's own heading names it: above, check()'s 'above' of
    an agreeing table (its title and the lines just over it), names this part's package and no other, and nothing
    else on the page names another (round 2, C2: the rule turned round; a package named somewhere on the page was
    enough). above None: an order read from a drawing or a style table, which has no heading in the text: the page
    it is on names this part's package and no other.
    leads: the part's lead count ('SOT-23-5' is not the three-lead SOT-23). A PDF that names no package: a doubt."""
    mine, count = own_packages(package)
    if not mine:
        return "this part's package is not known, so the order cannot be tied to it"
    is_mine = lambda w: w[0] in mine and (w[1] is None or w[1] in (count, leads) or not (count or leads))
    said = lambda ws: ", ".join(sorted({b + (f"-{n}" if n else "") for b, n in ws}))
    every = set().union(*[package_words(t) for t in (page_texts or {}).values()]) if page_texts else set()
    if every and all(is_mine(w) for w in every):
        return None                                    # the PDF names this package only
    if "the header names one package per column" in str(where or ""):
        return None                                    # the table's own header picked this package's column
    here = package_words((page_texts or {}).get(page))
    near = here if above is None else package_words(above)
    if near and all(is_mine(w) for w in here | near):
        return None                                    # a family PDF, but this table (this page) is headed for this package alone
    if not every:
        return "the PDF names no package, so the order cannot be tied to this part's"
    if here and (near or above is None):
        return f"page {page} is not headed for this part's package alone (it names {said(here | near)}): which " \
               "package's order it prints is not in the text"
    return f"the PDF names other packages too ({said(w for w in every if not is_mine(w))}) and " + \
           (f"the lines above page {page}'s table name" if above is not None and here else f"page {page} names") + \
           " none: which package's order it prints is not in the text"


def pin_orders(page_texts, names, figures=(), part=None, package=None, doubts=None):
    """The orders of a three-terminal part's names ('GSD', 'BEC') on pins 1, 2, 3 that the datasheet's text agrees
    with (check): ['GSD'] when it prints one order and no other. Two orders agreeing (two packages drawn), or none: the
    text does not settle it. package: this part's land name(s), as check() takes them: the one order then counts only
    when it is this package's and this part's (package_doubt; review 2026-11-23, 1.4, and round 3, A5), else []
    and the reason is added to the list `doubts`. Not given (None): the bare text check, which no release may rest on."""
    from itertools import permutations
    got = [("".join(o), v) for o in permutations(names)
           for v in [check(page_texts, list(zip("123", o)), figures, part=part, package=package or ())]
           if v["status"] == "agreed"]
    if len(got) == 1 and package is not None:
        why = package_doubt(page_texts, got[0][1].get("page"), package, len(names), got[0][1].get("where"),
                            got[0][1].get("above"), part)
        if why:
            if doubts is not None:
                doubts.append(f"it prints {', '.join(got[0][0])} on pins 1, 2, 3, but {why}")
            return []
    return [o for o, _ in got]


def pin_orders_pdf(pdf_bytes, names, part=None, package=None, doubts=None):
    return pin_orders(page_texts(pdf_bytes), names, page_figures(pdf_bytes), part, package, doubts) if pdf_bytes else []


# A line that heads a pin table: its title ('Pin Functions', 'TABLE 3-1: PIN FUNCTION TABLE', 'Pin description') or
# its row of column names ('PIN NAME', 'NO. NAME', 'Pin Symbol Description'). A drawing's caption ('Pin
# configuration', 'Figure 2') is none.
_PIN_TABLE = re.compile(r"(?i)\bpin\s+(?:functions?|descriptions?|assignments?|names?|definitions?|"
                        r"configurations?\s+and\s+functions?)\b|"
                        r"^\s*(?:(?:PINS?|NAMES?|NO\.?|NUMBER|SYMBOL|FUNCTIONS?|DESCRIPTION|TYPE|I/O)\s*){2,}$")


def _table_pages(texts, pins):
    """The pages of `texts` that hold a pin table of these pins: a line that heads one (_PIN_TABLE) and at least
    half of the pins' names printed somewhere on the page."""
    names = {norm_name(nm) for _, nm in pins}
    out = set()
    for page, text in (texts or {}).items():
        if any(_PIN_TABLE.search(ln) for ln in str(text or "").splitlines()):
            flat = norm_name(text)
            if 2 * sum(1 for n in names if n in flat) >= len(names):
                out.add(page)
    return out


_NOTE_CELL = re.compile(r"^(?:\(\d{1,2}\)|[*†‡§]+)$")      # a footnote's mark standing as a cell of its own


def _beside(cells, nums, numbers, most, at=None):
    """The rows a line may hold beside its own: a second table printed side by side puts its row on the same line
    ('1 P VDD 1 I IN+', 'VDD 1 P IN+ 1 I'), and only the line's first run of numbers is read as the row's. Every
    later cell that is one pin number of this part (one of `numbers`, or a plain number up to `most`) may start
    one. It is read both ways: number first (the number, then what follows it) and name first (the one to three
    cells right before it as one name, a footnote's mark left out, then the number). at: a list that is given, for
    each row handed back, which cell of the line its number is (the readings of one number stand together)."""
    out, end = [], nums[-1][0]
    for j in range(end + 2, len(cells)):
        c = cells[j]
        if not (c in numbers or re.fullmatch(r"\d{1,3}", c) and (not most or int(c) <= most)):
            continue
        n = len(out)
        if cells[j + 1:]:
            out.append((cells[j:], [(0, c)]))
        before = [w for w in cells[end + 1:j] if not _NOTE_CELL.match(w)][-3:]
        out += [(["".join(before[k:]), c], [(1, c)]) for k in range(len(before))]
        if at is not None:
            at.extend([j] * (len(out) - n))
    return out


_MARKED = re.compile(r"^(.*[A-Za-z0-9+\-])\(\d{1,2}\)$")       # 'IN+(1)': a footnote's mark glued to the name before it
_PIN_LIKE = re.compile(r"^[nx]?[A-Z0-9][A-Z0-9+\-.()]+$")


def _unmarked(word):
    """A word with a footnote's mark glued to its end taken off ('IN+(1)' -> 'IN+'). The page laid out glues a raised
    '(1)' to the name it follows."""
    m = _MARKED.match(word)
    return m.group(1) if m else word


def _pin_like(word):
    """Does a word look like a pin's name as a table prints one ('ADJ', 'BYP', '1OUT', 'IN+', '/CS', 'nRESET', 'NC',
    'P1.0')? Two characters or more, capitals and digits with a capital among them (one small n or x may lead: an
    active-low name). A word in small letters ('Pin', 'October', 'page', 'DocID8784'), a number ('2022', '3/14'), a
    value ('3.3V') and a lone letter (a unit: '5 V', '2 A') are none."""
    w = _OVER.sub("", _unmarked(str(word or "").replace("−", "-").replace("–", "-").strip(" ,;:.")))
    return bool(_PIN_LIKE.match(w)) and any(c.isalpha() and c.isupper() for c in w) and not re.fullmatch(r"\d+\.\d+[A-Z]*", w)


_NAME_WORD = re.compile(r"^[A-Z][A-Za-z0-9+\-]{1,11}$")
# what a number counts or measures ('8 Pin', '2 Wire', '3 MHz'), what a line refers to ('Table 2', 'Note 1')
_NO_NAME = re.compile(r"(?i)^(?:pins?|leads?|balls?|pads?|tables?|figures?|fig|notes?|pages?|rev|sheets?|sections?|steps?|"
                      r"[kmg]?hz|[km]?ohms?|volts?|amps?|watts?|bits?|bytes?|wires?|channels?|phases?|ports?|layers?|"
                      r"years?|days?|hours?|minutes?|seconds?|times?|degrees?|percent)$")


def _name_word(word):
    """May a word be a pin's name in a table that does not print its names in capitals ('Adj', 'Vout', 'Rext',
    'Bypass')? A capital, then letters and digits, twelve characters at most. So is the first word of many lines
    ('6 Specifications', 'Feedback 3'): such a word counts only in a row that is one of a table's by its place
    (_rival_table). What a number counts or measures and what a line refers to (_NO_NAME) are none."""
    w = _OVER.sub("", _unmarked(str(word or "").replace("−", "-").replace("–", "-").strip(" ,;:.")))
    return bool(_NAME_WORD.match(w)) and not _NO_NAME.match(w)


def _name_parts(name):
    """A name for comparing, and each of the names it lists: 'RA0/ICSPDAT' -> {'RA0ICSPDAT', 'RA0', 'ICSPDAT'}; 'SDA
    (MOSI)' the same way. Words with a space between them are one name ('OUT A')."""
    s = str(name or "")
    return {norm_name(s)} | {norm_name(x) for x in re.split(r"[/(),;]+", s) if norm_name(x)}


def _name_words(cells, nums):
    """The words a line's name is among, as _index reads a line: ('before', those before its numbers) when there are
    any, else ('after', those after them). Dashes and footnote marks are no words."""
    word = lambda ws: [w for w in ws if w not in EMPTY and not _NOTE_CELL.match(w)]
    if cells[:nums[0][0]]:
        return "before", word(cells[:nums[0][0]])
    return "after", word(cells[nums[-1][0] + 1:])


def _name_slots(cells, nums, keys, loose=()):
    """Where a line prints one of the names `keys` (as norm_name gives them; one of `loose` by its class too):
    {(side, offset, words, lead)}. After the numbers: the name starts `offset` words after them. Before them:
    `offset` words stand between the name and the numbers; lead: the name starts the line."""
    side, words = _name_words(cells, nums)
    if side == "after":
        words = words[:4]
    out = set()
    for s in range(len(words)):
        for n in range(1, min(3, len(words) - s) + 1):
            w = norm_name("".join(words[s:s + n]))
            if any(w == key or w in TERMINAL_ALT.get(key, ()) or
                   key in loose and _loose_of(key) and _loose_of(w) == _loose_of(key) for key in keys):
                out.add((side, len(words) - s - n, n, s == 0) if side == "before" else (side, s, n, False))
    return out


def _slot_names(cells, nums, slots):
    """What a line prints where the rows of `slots` (_name_slots) print their names: [the words]. A row that starts
    with its name (lead) is matched by a line that starts with one to three words and then the numbers."""
    side, words = _name_words(cells, nums)
    out = []
    for sd, off, n, lead in slots:
        if sd != side:
            continue
        if side == "after":
            w = words[off:off + n]
        elif lead:
            w = words[:len(words) - off] if 1 <= len(words) - off <= 3 else []
            n = len(w)
        else:
            w = words[max(0, len(words) - off - n):len(words) - off]
        if w and len(w) == n and w not in out:
            out.append(w)
    return out


def _rival_table(rows, cut, pins, col, most=0, loose=(), count=0, quiet=()):
    """Why a page's rows may hold another table for these pins beside the one they agree with in column `col`, or
    None. rows: the page's (_rows; of both pages when the table runs over two), cut: the rows before which another
    table starts (_breaks), pins: the named ones, quiet: the numbers of the pins the read calls not connected (or
    leaves without a name), most: the part's highest pin number, count: its pin count when the caller knows it. col
    None: a page the pins do NOT agree on (another page that holds a pin table): it has no table of theirs, every
    line is read by all its numbers.
    A name is matched here exactly as it is matched to agree (_named_rows: any one to three words before the
    numbers or of the three after them, a loose name by its class), so whatever lets a row agree lets a row be seen
    as a rival: a type column before the name ('1 P VDD'), a footnote's mark ('IN+ (1) 1'), a dash column, the rows
    of two devices under one heading. The pins' own table is the rows from the first to the last that agree (and
    the lines next to them with no number in this column and none of the pins' names: '9 - EP' under a 'DFN
    SOT-23-5' heading). Only a row of it that has a cell in this column is read in this column alone, a dash there
    as no pin of this package ('2 - VDD' between '1 4 VDD' and '3 3 VBAT'); every other line is read by all its
    numbers, wherever it stands. The page is doubted when
    - a line names one of the pins and prints none of the numbers the read gives that name (a sibling's or another
      package's table above or below: UCC27512's under UCC27511's; a bigger package's too: with no pin count
      given, a read of the small table would pass for the big device; a sibling's rows with one number column
      right under or among a table with two);
    - a row of the pins' own table does so in this very column (a mix of two tables that stand one over the other);
    - a row prints a named pin's number and calls it not connected (the fixed version's '4 NC' beside the
      adjustable one's '4 FB');
    - a line holds a second row beside its own that gives one of the names another number (_beside: two tables
      side by side);
    - a row gives one of the read's NUMBERS another name (review 2026-12-09, round 2, F1: the fixed version's
      '4 BYP' over the adjustable one's '4 ADJ', every other row the same, agreed with either list). Such a row
      names none of the read's pins, stands in a table (the rows between two headings) that prints two or more of
      the read's pins on their own numbers, and prints, where those rows print their names (_name_slots: right
      after the number, after a type column, before the number), a word that looks like a pin's name (_pin_like)
      and is none of the names the read gives that number ('RA0' is one of 'RA0/ICSPDAT': _name_parts). The
      number it names is the one its name stands next to (a drawing's 'OUT 1 6 VS' names pin 1 OUT and pin 6 VS).
      For a pin the read calls not connected, any name but a no-connect one. A heading ('TABLE 2 ...') and a page
      count ('AP2125 2 of 25') are no rows. The same for a row beside (two tables side by side). A name that is
      not written in capitals ('4 Adj', '4 Bypass': _name_word) looks like the first word of any line, so it
      counts only where the line is a row of the table by its place: the table prints that number with no name
      of the read's, the line stands next in number to a row that agrees, or (name first) between two such rows;
    - a row of the pins' own table with a dash in this column does so in another column that prints the very same
      pin numbers (one table with a number column for each version of the device: '4 - BYP' and '- 4 ADJ'). A
      column with other numbers is another package's;
    - one cell lists several pins ('2, 5 GND'), the read gives one of them that name and another a name of its own.
    Which of the two tables is this part's is not in the rows. One kind of line is no row of a rival: a sentence
    that only mentions the name (it starts with other words, neither a pin number nor the name, and other words
    stand between the name and the number) and prints only numbers above the part's pin count, when the caller
    knows it (count): 'resistor to VCC (typical 10 k' beside a 5-pin part's table.
    The rows are read twice: as they are printed, and with a footnote's mark that the layout glued to a name taken
    off ('IN+(1)' -> 'IN+', _unmarked; round 2, C: the mark on every name of a sibling's table hid its rows). A
    doubt of either reading is a doubt."""
    pins = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins]
    why = _rival_rows(rows, cut, pins, col, most, loose, count, quiet)
    if why:
        return why
    bare = [([c if any(i == j for j, _ in nums) else _unmarked(c) for i, c in enumerate(cells)], nums) for cells, nums in rows]
    plain = [(n, _unmarked(nm)) for n, nm in pins]
    if bare == list(rows) and plain == pins:
        return None                                    # (no mark on the page nor in the names: the same reading)
    return _rival_rows(bare, cut, plain, col, most, loose_names(plain) if loose else (), count, quiet)


def _rival_rows(rows, cut, pins, col, most=0, loose=(), count=0, quiet=()):
    """_rival_table's reading of the rows as they are given (see there)."""
    numbers = {n for n, _ in pins}
    quiet = {str(n).strip() for n in quiet} - numbers
    side, group = [], []                               # the rows beside, and for each which number of which line it reads
    for k, (cells, nums) in enumerate(rows):
        at = []
        side += _beside(cells, nums, numbers, most, at)
        group += [(k, j) for j in at]
    hits, index = {}, _index(list(rows) + side)
    for _, nm in pins:
        if norm_name(nm) not in hits:
            hits[norm_name(nm)] = _named_rows(rows, nm, norm_name(nm) in loose, side, index)
    given, called = {}, {}                             # name -> the numbers the read gives it; number -> what the
    for n, nm in pins:                                 # read calls it (each name a name lists too: _name_parts)
        given.setdefault(norm_name(nm), set()).add(n)
        called.setdefault(n, set()).update(_name_parts(nm))

    def printed(nums, only=None):
        return {x for j, (_, c) in enumerate(nums) if only is None or j == only for x in _numbers(c) if x}
    agree = {k for k, (_, nums) in enumerate(rows) if any(hits[key][k] and given[key] & printed(nums, col) for key in given)}
    if not agree and col is not None:
        return None

    def cell(k):                                       # what row k prints in this column: its numbers, none for a
        cells, nums = rows[k]                          # dash (no such pin in this package); None: it has no such
        if col < len(nums):                            # column (a line with fewer number cells and no dash there)
            return {x for x in _numbers(nums[col][1]) if x}
        after = cells[nums[-1][0] + 1:][:col - len(nums) + 1]       # (_rows drops the dashes after the last number)
        return set() if len(after) > col - len(nums) and all(c in EMPTY for c in after) else None

    def sentence(k, key):
        # Does line k only mention `key`? The name stands in the middle of the words before the line's number. A
        # table row starts with its pin number ('8 P VCC') or with its name ('VCC (1) 8'), or its name stands right
        # before the number ('... the supply terminal VCC 8': a description that wraps into the row).
        before = rows[k][0][:rows[k][1][0][0]]
        ends = {norm_name("".join(w)) for j in (1, 2, 3) for w in (before[:j], before[-j:])}
        return len(before) >= 3 and key not in ends and not TERMINAL_ALT.get(key, set()) & ends \
            and not (key in loose and _loose_of(key) and any(_loose_of(c) == _loose_of(key) for c in ends))

    def renamed(cells, nums, slots, got, soft=()):
        # The number of `got` this line gives another name than the read does, or None: where the table's rows that
        # agree print their names (slots) it prints a word that looks like a pin's name (_pin_like) and is none of
        # the names the read gives that number. For the numbers of `soft` (the line is a row of the table by its
        # place) a name that is not in capitals counts too (_name_word). A heading ('TABLE 2 ...') and a page count
        # ('AP2125 2 of 25') are no rows.
        after = cells[nums[-1][0] + 1:]
        if not got or _TABLE_HEAD.search(" ".join(cells)) \
                or len(after) >= 2 and after[0].lower() == "of" and after[1].strip(".,;").isdigit():
            return None
        for words in _slot_names(cells, nums, slots):
            caps = _pin_like("".join(words))
            some = got if caps else set(soft) & got if all(_name_word(w) for w in words) else ()
            for x in sorted(some):                     # (a pin the read calls not connected: any name but a no-connect
                if x not in quiet:                     # one; '5 - No internal connection', '5 Leave open' are none)
                    if not _name_parts(" ".join(words)) & called.get(x, set()):
                        return x
                elif not _nc_name(words) and (caps or not _NC_SAID.search(" ".join(cells))):
                    return x
        return None
    lo, hi = (min(agree), max(agree)) if agree and col is not None else (0, -1)
    edge = lambda k: not cell(k) and not any(hits[key][k] for key in given)
    while 0 < lo <= hi and lo not in cut and edge(lo - 1):   # the table's rows next to them for pins this package
        lo -= 1                                        # does not have ('9 - EP' under a DFN column): no number in
    while lo <= hi < len(rows) - 1 and hi + 1 not in cut and edge(hi + 1):   # this column, none of the pins' names
        hi += 1
    here = [cell(k) if lo <= k <= hi else None for k in range(len(rows))]
    read = [printed(nums) if here[k] is None else here[k] for k, (_, nums) in enumerate(rows)]   # each row's numbers, as read
    table = lambda k: sum(1 for b in cut if b <= k)    # which table of the page (the rows between two headings)
    paired, slots, pair = {}, {}, {}                   # table -> the read's numbers it prints with the read's name,
    for k, (cells, nums) in enumerate(rows):           # and where those rows print the name (_name_slots); row ->
        keys = [key for key in given if hits[key][k] and given[key] & read[k]]     # the numbers it so prints
        if keys:
            pair[k] = set().union(*[given[key] & read[k] for key in keys])
            paired.setdefault(table(k), set()).update(pair[k])
            slots.setdefault(table(k), set()).update(_name_slots(cells, nums, keys, loose))

    def place(k, got):
        # The numbers of `got` for which line k is a row of its table by its place, so that a name not written in
        # capitals counts there: the table prints the number with no name of the read's (a sibling's table under
        # its own heading); or the line stands next in number to a row that agrees ('3 En' / '4 Adj' / '5 Vout': a
        # heading '6 Specifications' under the last row, a wrapped '2 Wire interface' between two rows do not);
        # or, name first, between two rows that agree (such tables are often sorted by name).
        nxt = lambda j, x, d: x.isdigit() and str(int(x) + d) in pair.get(j, ())
        lone = lambda x: x not in quiet and x not in paired.get(table(k), ())     # (a pin the read calls not connected
        if rows[k][0][:rows[k][1][0][0]]:                                         # is never paired: by its place only)
            return {x for x in got if lone(x) or k - 1 in pair and k + 1 in pair}
        return {x for x in got if lone(x) or nxt(k - 1, x, -1) or nxt(k + 1, x, 1)}
    twin = set()                                       # the other number columns of the pins' own table that print the
    if lo <= hi:                                       # very same pin numbers as this one: the same package, another
        wide = max(len(rows[k][1]) for k in range(lo, hi + 1))      # version of the device
        column = lambda j: {x for k in range(lo, hi + 1) for x in printed(rows[k][1], j)}
        twin = {j for j in range(wide) if j != col and column(j) and column(j) == column(col)}
    said = lambda cells: " ".join(cells[:5])
    other = lambda x: f"pin {x}, which the symbol calls not connected, a name" if x in quiet else f"pin {x} another name"
    for k, (cells, nums) in enumerate(rows):
        inside, mine = here[k] is not None, read[k]
        named = any(hits[key][k] for key in given)
        mate = slots.get(table(k), ()) if len(paired.get(table(k), ())) >= 2 and not named else ()
        if inside and not mine:                        # a dash in this column: no pin of this package, but a pin of
            got = {x for j in twin for x in printed(nums, j)} & (numbers | quiet)      # the other version?
            x = renamed(cells, nums, mate, got, got)
            if x:
                return (f"the table gives {other(x)} in another column that prints the same pin numbers "
                        f"('{said(cells)}')")
            continue
        if not mine:
            continue
        beyond = bool(count) and all(x.isdigit() and int(x) > max(most, count) for x in mine)
        for key in given:
            if hits[key][k] and not given[key] & mine and not (beyond and sentence(k, key)):
                return (f"a row of the table prints {key} with another number ('{said(cells)}')" if inside else
                        f"another pin table on the page prints these names with other numbers ('{said(cells)}')")
        before, after = cells[:nums[0][0]], cells[nums[-1][0] + 1:]
        if k not in agree and mine & numbers \
                and (_nc_name(before) if before else any(_nc_name(after[:j]) for j in (1, 2, 3))):
            return f"a table on the page calls pin {sorted(mine & numbers)[0]} not connected ('{said(cells)}')"
        # the number a line's name stands next to is the one it names: a drawing's 'OUT 1 6 VS' names 1 OUT and 6 VS
        got = (mine if inside else printed(nums, 0 if before else len(nums) - 1)) & (numbers | quiet)
        x = renamed(cells, nums, mate, got, place(k, got) if mate else ())
        if x:
            return f"a table on the page gives {other(x)} ('{said(cells)}')"
        for j, (_, c) in enumerate(nums):              # '2, 5 GND': one cell, one name, and the read gives pin 5 another
            listed = {x for x in _numbers(c) if x} if (not inside or j == col) else set()
            for key in given:
                if hits[key][k] and given[key] & listed and (listed - given[key]) & numbers:
                    return (f"a row gives pin {sorted((listed - given[key]) & numbers)[0]} the name {key} too "
                            f"('{said(cells)}')")
    beside, where, known = set(), set(), set()         # the rows beside: the read's numbers they print with the read's
    for v, (cells, nums) in enumerate(side):           # name, where they print the name, the numbers so read
        keys = [key for key in given if hits[key][len(rows) + v]]
        for key in keys:
            if not given[key] & printed(nums):
                return f"a second table stands beside the pin table and prints {key} with another number ('{said(cells)}')"
        if keys:
            beside.update(*[given[key] & printed(nums) for key in keys])
            where |= _name_slots(cells, nums, keys, loose)
            known.add(group[v])
    for v, (cells, nums) in enumerate(side):           # (a number one of its readings gives the read's name is settled)
        got = printed(nums) & (numbers | quiet)        # (a name not in capitals: for a number the table beside does not pair)
        x = renamed(cells, nums, where, got, got - beside) if len(beside) >= 2 and group[v] not in known else None
        if x:
            return f"a second table stands beside the pin table and gives {other(x)} ('{said(cells)}')"
    return None


def _own_column(rows, pins, loose=()):
    """The number column of a page's rows in which every pin is printed with its number, as check() finds a table
    the pins agree with; None when there is none."""
    index, cols = _index(rows), None
    for n, nm in pins:
        got, _ = _find(rows, nm, n, loose=norm_name(nm) in loose, index=index)
        cols = got if cols is None else cols & got
        if not cols:
            return None
    return min(cols)


def _rival_pages(texts, tables, pages, col, pins, most=0, count=0, quiet=(), part=None):
    """Why the pages read as they are laid out may hold another table for these pins beside the one they agree with
    (on `pages`: one page, or the two a table runs over; in column `col`), or None. The agreeing pages' rows are
    read together (_rival_table), then every other page of `tables` (the pages that hold a pin table: each was read
    as it is laid out) by itself: a sibling's table may stand on the page before the part's (review 2026-12-09,
    round 2, D2: a page that names only some of the pins was never looked at). Such a page is read as one with no
    table of the pins' own, or in the column every pin agrees in when it has one (the same table printed again).
    The rules are the agreeing page's: a bigger package's table is a rival here too. One kind of page is left out,
    as check() leaves it out of its conflicts: with the part number given and the agreeing table titled for this
    part ('Pin Functions: TL071x' for TL071CDR), a page whose pin tables are titled for other devices only ('Pin
    Functions: TL072x'). On the agreeing page itself a title settles nothing."""
    loose = loose_names(pins)
    rows, cut = [], set()
    for pg in pages:
        mine = _rows(texts.get(pg))
        cut |= {k + len(rows) for k in _breaks(texts.get(pg), mine)}                  # (the page break itself is none)
        rows += mine
    why = _rival_table(rows, cut, pins, col, most, loose, count, quiet)
    own = _own_title("\n".join(str(texts.get(pg) or "") for pg in pages), pins, col, loose)[0] if part else set()
    for pg in sorted(set(tables) - set(pages)):
        rows = _rows(texts.get(pg))
        if why:
            break
        if _others_only(texts.get(pg), part) and _is_part(own, part):
            continue
        why = _rival_table(rows, _breaks(texts.get(pg), rows), pins, _own_column(rows, pins, loose), most, loose, count, quiet)
        why = why and f"page {pg} holds a pin table too, and {why}"
    return why


def check_pdf(pdf_bytes, pins, pin_count=None, part=None, package=(), blank=False):
    """check() on a PDF: its text layer's tables and its pinout drawings (page_figures). No PDF: unchecked.
    package: this part's land name and case texts (a table with one column per package then checks its column).
    part: the part number: a table titled for another device of the family is refused only when it is given.
    The text is read as the PDF hands it over (page_texts). When that reading finds no table that names every pin
    (pypdf gives a table's cells in the order the file wrote them: 'VCC 2 8' as '82', a row's number on one line
    and its name on another), the pages that hold a pin table (_table_pages) are read once more as they are laid
    out (layout_texts), every other page as before, with the same rules; the titles of every page laid out count
    (check's `titles`). A doubt, a disagreement or an unconfirmed no-connect pin of the first reading is never set
    aside by the second. An agreement of the second is taken only when no page that holds a pin table gives these
    pins other numbers, or these numbers other names, anywhere (_rival_pages): a page laid out shows a sibling's
    table under or beside the part's own, and which of the two is this part's is not in the rows. A doubt or a
    disagreement of the second reading, and an agreement set aside for a rival, is a doubt that says what the page
    prints (review 2026-12-09, round 2: a rival came back as 'no pin table found', and the pinout drawing was
    checked next as if no table had been read)."""
    if not pdf_bytes:
        return {"status": "unchecked", "why": "none of the part's datasheet links gave a PDF to check it against"}
    figures = page_figures(pdf_bytes)
    bars = lambda pages: bar_rows(pdf_bytes, pages)
    texts = page_texts(pdf_bytes)
    first = check(texts, pins, figures=figures, pin_count=pin_count, part=part, package=package, bars=bars, blank=blank)
    every = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins or [] if str(n).strip()]
    named = [(n, nm) for n, nm in every if nm and not NC.match(nm)]
    if first.get("status") != "unchecked" or first.get("doubt") or "page" in first or len(named) < 2:
        return first                                   # a verdict, or a table found and a doubt about it
    laid = layout_texts(pdf_bytes)
    tables = _table_pages(laid, named)
    if not tables:
        return first
    both = {**texts, **{pg: laid[pg] for pg in tables}}
    again = check(both, pins, figures=figures, pin_count=pin_count, part=part, package=package, bars=bars, blank=blank,
                  titles=laid)
    if again.get("status") == "disagreed" or again.get("doubt"):
        return {**first, "doubt": True, **({"page": again["page"]} if again.get("page") else {}),
                "why": f"read as the page is laid out: {again.get('why')}"}
    if again.get("status") != "agreed":
        return first
    over = re.search(r"\(pages (\d+) and (\d+)\)", str(again.get("where") or ""))       # check's two-page table
    pages = [int(x) for x in over.groups()] if over else [again.get("page")]
    count = pin_count if isinstance(pin_count, int) else 0
    most = max([int(n) for n, _ in every if n.isdigit()] + [count])
    quiet = [n for n, nm in every if NC.match(nm) or blank and not nm]      # (as check() takes them: _quiet)
    why = _rival_pages(both, tables, pages, again.get("column") or 0, named, most, count, quiet, part)
    if why:
        return {**first, "doubt": True, "page": again["page"],
                "why": f"read as the page is laid out: page {again['page']}'s table agrees, but {why}: which table is "
                       "this part's is not in the text"}
    again["where"] = f"{again.get('where') or 'pin table'}, read as the page is laid out"
    return again


def bar_rows(pdf_bytes, pages):
    """{page: lines} for the 1-based pages: each line the words on it as the reader sees them, left to right,
    [(x, word, barred)]. barred: the word is printed with a bar over it (active low), which the text layer does not
    carry: a thin line drawn over it, a font that draws the bar, or combining overlines (ecadlib.pdf_overline reads
    them; here by position, row by row). {} when the PDF cannot be read.
    A word whose letters do not run left to right as the PDF stores the page (a landscape page, a table printed
    sideways, a page stored upside down) stands on no line and no bar over it is seen: such words are left out of
    the lines and given under "turned": {page: the names printed that way}; "sideways": the pages most of whose
    words are (review 2026-12-09, A1)."""
    try:
        import ctypes
        import pypdfium2 as pdfium
        import pypdfium2.raw as R
        from . import pdf_overline as OV
        doc = pdfium.PdfDocument(bytes(pdf_bytes))
    except Exception:
        return {}
    out = {}
    try:
        for p in pages:
            if not isinstance(p, int) or not 1 <= p <= len(doc):
                continue
            try:
                page = doc[p - 1]
                tp = page.get_textpage()
                n = tp.count_chars()
                text = tp.get_text_range(0, n) if n else ""
                drawn = OV._bars(page)
                buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()

                def font_bar(i):
                    R.FPDFText_GetFontInfo(tp.raw, i, buf, 256, ctypes.byref(flags))
                    return bool(OV.FONT_BAR.search(buf.value.decode("latin-1", "replace")))
                words, sideways, upright, turned = [], set(), 0, 0
                for m in re.finditer(r"\S+", text):
                    core = re.search(r"[A-Za-z0-9].*[A-Za-z0-9]|[A-Za-z0-9]", re.sub("[̅¯]", " ", m.group()))
                    if not core:
                        continue
                    a, b = m.start() + core.start(), m.start() + core.end()
                    keep = [i for i in range(a, b) if text[i] not in "̅¯"]
                    box = [tp.get_charbox(i) for i in keep]
                    if not box or any(q[3] - q[1] <= 0 for q in box):
                        continue
                    # a bar over the name's own letters, its subscript left out (D2 F2: STM's VCC with a bar, LO
                    # printed small and low after it, is one run 'VCCLO'): the letters before the first smaller one
                    size = [R.FPDFText_GetFontSize(tp.raw, i) for i in keep]
                    head = next((k for k, z in enumerate(size) if z < 0.9 * size[0]), len(keep))
                    barred = bool(re.search("[̅¯]", m.group())) or all(font_bar(i) for i in range(a, b)) \
                        or bool(drawn) and OV._under_bar(tp, drawn, a, b) \
                        or bool(drawn) and 0 < head < len(keep) and all(z < 0.9 * size[0] for z in size[head:]) \
                        and OV._under_bar(tp, drawn, keep[0], keep[head - 1] + 1)
                    dx, dy = box[-1][0] + box[-1][2] - box[0][0] - box[0][2], box[-1][1] + box[-1][3] - box[0][1] - box[0][3]
                    if len(box) > 1 and (abs(dy) > abs(dx) or dx < 0):        # its letters do not run left to right as
                        sideways.add(norm_name(m.group().strip(",;:()")))     # the PDF stores the page (up, down, or
                        turned += 1                                           # upside down): on no line, and under no
                        continue                                              # bar that is seen here
                    upright += len(box) > 1
                    words.append((box[0][0], (box[0][1] + box[0][3]) / 2, max(q[3] - q[1] for q in box), m.group(), barred,
                                  box[-1][2], len(keep)))
                if sideways:
                    out.setdefault("turned", {})[p] = sideways
                    if turned >= max(upright, 3):
                        out.setdefault("sideways", set()).add(p)
                lines = []
                for x, y, h, w, barred, right, k in sorted(words, key=lambda r: (-r[1], r[0])):
                    if lines and abs(lines[-1][0] - y) <= 0.5 * max(h, lines[-1][1]):
                        lines[-1][2].append((x, w, barred, right, k, h))
                    else:
                        lines.append([y, h, [(x, w, barred, right, k, h)]])
                out[p] = [_letter_bars(sorted(ln[2])) for ln in lines]
            except Exception:
                continue
    finally:
        doc.close()
    return out


def _letter_bars(line):
    """bar_rows' words of one line [(x, word, barred, right, letters, height)] -> [(x, word, barred)], with a name the
    PDF bars letter by letter (Allegro's R¯ E¯ S¯ E¯ T¯, each letter a word of its own) joined into one barred word:
    one-letter barred words side by side, each starting within a letter's width of the last one's end."""
    out = []
    for x, w, barred, right, k, h in line:
        if out and barred and k == 1 and out[-1][2] and out[-1][4] and x - out[-1][3] <= 0.8 * h:
            px, pw, _, _, _ = out[-1]
            out[-1] = (px, pw + w, True, right, True)
        else:
            out.append((x, w, barred, right, barred and k == 1))
    return [(x, re.sub("[̅¯]", "", w) if one and len(re.sub("[^A-Za-z0-9]", "", w)) > 1 else w, b)
            for x, w, b, _, one in out]


def row_bars(pdf_bytes, pins, pages=None):
    """{pin number: True} for the pins whose OWN row in the PDF prints the name with an active-low bar (D2 F2: the bar
    is settled row by row, not by counting the name over the whole PDF): a line of the PDF's text, as the reader sees it
    (bar_rows), that has the name within three words of the pin's number with a bar over it, a bar the text itself
    carries (R̅E̅S̅E̅T̅, ¯R¯ ¯E¯ ..., a combining overline), or the mark the text prints (/EN, EN#, nRESET) on a table row
    of that number; and no such line printing it plainly (a table row with no bar beside a drawing with one: not
    settled). Pins already marked active low are left out. pages: 1-based, None for all of the text's pages."""
    import hashlib
    if not pdf_bytes:
        return {}
    key = (hashlib.sha256(bytes(pdf_bytes)).hexdigest(), tuple(pages) if pages else None,
           tuple((str(n), str(nm)) for n, nm in pins))
    got = _ROW_BARS.get(key)
    if got is None:                                    # (handed back from a local, as _loose_of does)
        if len(_ROW_BARS) > 32:
            _ROW_BARS.clear()
        got = _ROW_BARS[key] = _row_bars(pdf_bytes, pins, pages)
    return dict(got)


_ROW_BARS = {}


def _row_bars(pdf_bytes, pins, pages):
    from .eval.score import active_low
    names = [nm for _, nm in pins]
    want = [(str(n).strip(), str(nm or "").strip()) for n, nm in pins
            if str(n).strip() and str(nm or "").strip() and not active_low(nm, names) and not NC.match(str(nm).strip())]
    if not want:
        return {}
    texts = page_texts(pdf_bytes)
    look, printed = {}, {}
    for pg, text in texts.items():
        if pages and pg not in pages:
            continue
        rows = _rows(text)
        for n, nm in want:
            target = norm_name(nm)
            for cells, nums in rows:
                if target in _row_names(cells, nums) and any(n in _numbers(c) for _, c in nums):
                    look.setdefault(pg, set()).add(n)
                    if _printed_low([(cells, nums)], nm, n, next(k for k, (_, c) in enumerate(nums) if n in _numbers(c)),
                                    names):
                        printed[n] = True
    if not look:
        return {}
    seen = bar_rows(pdf_bytes, sorted(look))
    out = {}
    for n, nm in want:
        got = [_drawn_low(seen.get(pg) or (), nm, n) for pg in sorted(look) if n in look[pg]]
        got = [g for g in got if g is not None]
        if (printed.get(n) or True in got) and False not in got:
            out[n] = True
    return out


def page_figures(pdf_bytes, limit=80):
    """[(page, text)] of the pinout drawings in the PDF (figure_lines on each page's placed text), or [] when it
    cannot be read."""
    out = [(i, f) for i, runs in page_runs(pdf_bytes, limit) for f in figure_lines(runs) + terminal_lines(runs)]
    seen = set(out)
    for i, runs in glyph_runs(pdf_bytes, min(limit, GLYPH_PAGES)):     # the same drawings read glyph by glyph: what
        for f in figure_lines(runs) + terminal_lines(runs):              # pypdf joins ('12' for pins 1 and 2 an inch
            if (i, f) not in seen:                                       # apart, numbers in a form) comes apart here
                seen.add((i, f))
                out.append((i, f))
    return out


GLYPH_PAGES = 15          # a pinout drawing is on the first pages; reading glyph by glyph is slower than pypdf


def glyph_runs(pdf_bytes, limit=GLYPH_PAGES):
    """[(page, runs)] as page_runs gives them, built from each character's own box (pypdfium2): characters on one
    line and close together make one run, a space or a gap wider than about half a character ends it. pypdf hands
    over text as the PDF writes it, which can be two pin numbers far apart in one string ('12') or letters inside a
    form at the form's own origin; the glyph boxes are where the reader sees them. [] when it cannot be read."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw  # noqa: F401  (FPDFText_GetCharAngle)
        pdf = pdfium.PdfDocument(bytes(pdf_bytes))
    except Exception:
        return []
    out = []
    try:
        for i in range(min(len(pdf), limit)):
            try:
                tp = pdf[i].get_textpage()
                runs, cur = [], None
                for k in range(tp.count_chars()):
                    c = tp.get_text_range(k, 1)
                    x0, y0, x1, y1 = tp.get_charbox(k)
                    turned = abs(pdfium.raw.FPDFText_GetCharAngle(tp.raw, k)) > 0.02    # rotated text: not read
                    if not c.strip() or y1 - y0 <= 0 or turned:
                        if cur:
                            runs.append(cur)
                        cur = None
                        continue
                    h = y1 - y0
                    if cur and abs((y0 + y1) / 2 - cur[1]) < 0.3 * max(h, cur[3]) and -0.5 <= x0 - cur[4] <= 0.6 * max(h, 1):
                        cur[2] += c
                        cur[4] = x1
                    else:
                        if cur:
                            runs.append(cur)
                        cur = [x0, (y0 + y1) / 2, c, h, x1]
                if cur:
                    runs.append(cur)
                # a glyph box is the ink's height (a digit about 0.7 of the font size): size as pypdf gives it
                out.append((i + 1, [(r[0], r[1], r[2], r[3] * 1.4) for r in runs]))
            except Exception:
                continue
    finally:
        pdf.close()
    return out


def page_runs(pdf_bytes, limit=80):
    """[(page, runs)]: each page's text as the PDF places it, [(x, y, text, size)], upright text only; [] when the
    PDF cannot be read."""
    try:
        import io, logging
        import pypdf
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        rd = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    except Exception:
        return []
    out = []
    for i, p in enumerate(rd.pages[:limit], 1):
        runs = []

        def seen(text, cm, tm, fd, fs, _r=runs):
            t = str(text or "").strip()
            if not t or "\n" in t:
                return
            m = pypdf.mult(tm, cm)
            if abs(m[1]) > 0.01 or abs(m[2]) > 0.01 or m[0] <= 0:      # rotated or mirrored text: not read here
                return
            _r.append((m[4], m[5], t, fs * m[0] if fs else m[0]))
        try:
            p.extract_text(visitor_text=seen)
        except Exception:
            continue
        out.append((i, runs))
    return out


def page_texts(pdf_bytes, limit=80):
    """{page: text} from the PDF (pypdf), or {} when it cannot be read."""
    try:
        import io, logging
        import pypdf
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        rd = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        out = {}
        for i, p in enumerate(rd.pages[:limit], 1):
            try:
                out[i] = p.extract_text() or ""
            except Exception:
                out[i] = ""
        return out
    except Exception:
        return {}


LAYOUT_PAGES = 80         # as page_texts reads


def _glyph_words(textpage, raw):
    """One page's words where the reader sees them: [[x0, baseline, text, height, x1, end]], from each character's
    own box and origin (pypdfium2). Characters on one baseline with no space between them are one word; rotated text
    is left out (as glyph_runs does). x0, x1 and height are the ink's; end is where the last character's own width
    ends (a narrow '1' has room after its ink: what follows 'T1' starts at its end, not at its ink)."""
    import ctypes
    left, right, low, top, ox, oy = (ctypes.c_double() for _ in range(6))
    loose = raw.FS_RECTF()
    ref = ctypes.byref
    words, cur = [], None
    for k in range(textpage.count_chars()):
        u = raw.FPDFText_GetUnicode(textpage.raw, k)
        if u in (0x02, 0xAD, 0xFFFE) and not raw.FPDFText_IsGenerated(textpage.raw, k):
            u = 0x2D                                   # a '-' that ends its line ('IN-' in a table cell): pdfium takes it
        #                                                for a word broken over two lines and hides the character
        c = chr(u) if 32 < u < 0x110000 and u != 0xFFFF and not 0xD800 <= u <= 0xDFFF else ""
        if not c or c.isspace() or not raw.FPDFText_GetCharBox(textpage.raw, k, ref(left), ref(right), ref(low), ref(top)) \
                or top.value - low.value <= 0 or abs(raw.FPDFText_GetCharAngle(textpage.raw, k)) > 0.02:
            if cur:
                words.append(cur)
            cur = None
            continue
        base = oy.value if raw.FPDFText_GetCharOrigin(textpage.raw, k, ref(ox), ref(oy)) else low.value
        h = top.value - low.value
        end = right.value
        if raw.FPDFText_GetLooseCharBox(textpage.raw, k, ref(loose)) and right.value <= loose.right <= right.value + h:
            end = loose.right
        if cur and abs(base - cur[1]) <= 0.12 * max(cur[3], 1) \
                and -0.5 * max(cur[3], 1) <= left.value - cur[4] <= 0.6 * max(cur[3], h, 1):
            cur[2] += c
            cur[3] = max(cur[3], h)
            cur[4] = max(cur[4], right.value)
            cur[5] = max(cur[5], end)
        else:
            if cur:
                words.append(cur)
            cur = [left.value, base, c, h, right.value, end]
    if cur:
        words.append(cur)
    return words


def _scripts_joined(words):
    """_glyph_words with a subscript or superscript joined to the word it hangs on ('V' and a lowered 'DD' are VDD;
    pypdf prints 'V DD'): a word that starts where another ends, on its line or a little under or over it and then
    smaller. Two numbers are never joined (a footnote's raised 1 after a pin number is not a digit of it)."""
    out, ends = [], {}
    for w in sorted(words, key=lambda w: (w[0], -w[1])):
        for key in range(int(w[0]) - 4, int(w[0]) + 5):
            for p in ends.get(key, ()):
                off = abs(w[1] - p[1])
                if -0.3 * p[3] <= w[0] - p[5] <= 0.25 * p[3] and off <= 0.75 * p[3] \
                        and (off <= 0.12 * max(p[3], 1) or w[3] <= 0.9 * p[3]) \
                        and not (_INT.match(w[2]) and p[2][-1:].isdigit()):
                    p[2] += w[2]
                    p[4], p[5] = max(p[4], w[4]), max(p[5], w[5])
                    ends.setdefault(int(p[5]), []).append(p)
                    break
            else:
                continue
            break
        else:
            w = list(w)
            out.append(w)
            ends.setdefault(int(w[5]), []).append(w)
    return out


def _layout_lines(words):
    """Words -> the page's lines from its top down, each line's words from left to right with one space between
    them. Words stand on one line when their baselines are within a third of a letter's height."""
    lines = []
    for w in sorted(words, key=lambda w: -w[1]):
        for ln in reversed(lines[-4:]):
            if abs(w[1] - ln[0]) <= 0.3 * max(w[3], ln[1]):
                ln[2].append(w)
                break
        else:
            lines.append([w[1], w[3], [w]])
    return [" ".join(w[2] for w in sorted(ln[2], key=lambda w: w[0])) for ln in lines]


def layout_texts(pdf_bytes, limit=LAYOUT_PAGES):
    """{page: text} with each page's lines as the reader sees them (pypdfium2: every character's own place), or {}
    when the PDF cannot be read. pypdf (page_texts) hands a page over in the order the file wrote it, which for many
    tables is cell by cell: a row's number and its name on different lines, two cells run together ('82' for pins 8
    and 2). Here a line is what stands on one baseline, left to right, so a table row is one line."""
    try:
        import pypdfium2 as pdfium
        import pypdfium2.raw as raw
        pdf = pdfium.PdfDocument(bytes(pdf_bytes))
    except Exception:
        return {}
    out = {}
    try:
        for i in range(min(len(pdf), limit)):
            try:
                out[i + 1] = "\n".join(_layout_lines(_scripts_joined(_glyph_words(pdf[i].get_textpage(), raw))))
            except Exception:
                out[i + 1] = ""
    finally:
        pdf.close()
    return out
