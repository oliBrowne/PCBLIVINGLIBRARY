"""Columns that hold one figure of the part, as the exports of distributors, Altium and part databases have them ('Output Voltage: 5V', 'Pins: 14',
'Frequency (MHz): 16'), in the words the checks of a line's description read: '5V output', '14 pin', '16 MHz' (audit 2026-12-23: of 76 wrong
cells of such columns 51 went out unread)."""
import re

_NUMBER = r"(?P<n>\d+(?:[.,]\d+)?|[.,]\d+)"
_REST = r"(?: ?\(.*\)| ?@.*)?"                                                       # ('128Mb (16M x 8)', '600 Ohm @ 100 MHz')
_OF = r"(?:(?:total )?(?:number|no|nr|num|qty|count) (?:of )?)?"
_MOST = r"(?: (?:min|max|maximum|nom|nominal|typ|typical|fixed|rated|rating|value|dc|ac|amps?))*"
_VOLT_SIGNS = "vdss|vds|vceo|vrrm|vrwm|vr|vz"
_RATED = rf"{_VOLT_SIGNS}|rated|rating|max|maximum|min|nom|nominal|typ|typical|value|dc|ac|working|operating|withstand|peak|repetitive|reverse|stand ?off|zener|drain|collector|(?:to )?(?:source|emitter)"
_VOLTS, _AMPS = rf"[±+]?{_NUMBER} ?(?P<u>[mk]?V?)(?:olts?)?(?: ?[AD]C)?{_REST}", rf"{_NUMBER} ?(?P<u>[mµu]?A?)(?:mps?)?{_REST}"
_COUNT, _COLOURS = rf"(?P<n>\d{{1,4}})(?:\.0+)?(?: ?(?:pins?|leads?|pos(?:itions?)?|ways?|contacts?|ch(?:annels?)?|circuits?))?{_REST}", \
    ((320, 405, "uv"), (440, 485, "blue"), (510, 580, "green"), (581, 612, "yellow"), (613, 700, "red"), (740, 1100, "infrared"))


def _colour(m):
    """An LED's colour by its wavelength; '' between two."""
    return next((colour for a, b, colour in _COLOURS if a <= float(m["n"].replace(",", ".")) <= b), "")


def _millimetres(m):
    n = float((m["mm"] or m["n"]).replace(",", "."))
    return f"{n * (1 if m['mm'] else {'mil': 0.0254, 'in': 25.4, chr(34): 25.4}.get((m['u'] or '').lower()[:3], 1)):.4g}mm pitch"


def _with(unit, form="{}"):
    """The figure with its own unit, else the usual one; millivolts as volts."""
    return lambda m: form.format(f"{float(m['n'].replace(',', '.')) / 1000:g}V" if m["u"] == "mV" else m["n"] + m["u"] + (unit if not re.search("[AVHhBb]", m["u"]) else ""))


_COLUMNS = [(re.compile(title), re.compile(cell, re.I), said) for title, cell, said in (
    (rf"(?:nominal |fixed |regulated )?(?:output (?:voltage|volts?|v)|(?:voltage|volts?|v) out(?:put)?|vout){_MOST}", _VOLTS, _with("V", "{} output")),
    (rf"(?:(?:{_RATED}) )*(?:voltage|volts?)(?: (?:{_RATED}))*|(?:{_VOLT_SIGNS})(?: (?:{_RATED}))*", _VOLTS, _with("V")),
    (rf"(?:(?:rated|output|max|maximum|hold|holding|fuse) )?current(?: (?:rating|output|hold|ih|out))*{_MOST}|iout{_MOST}|amperage|amps", _AMPS, _with("A")),
    (rf"(?:(?:nominal|crystal|centre|center|clock|oscillator|oscillation|resonant|resonance) )?freq(?:uency)?(?: nominal)?{_MOST}", rf"{_NUMBER} ?(?P<u>[kMG]?(?:Hz)?){_REST}", _with("Hz")),
    (r"(?:(?:program|flash|memory|storage) )?(?:memory|density|capacity|flash|storage|organi[sz]ation)(?: (?:size|density|capacity))?", rf"{_NUMBER} ?(?P<u>[kMGT](?:bits?|bytes?|B|b))(?![a-z]){_REST}", _with("")),
    (rf"{_OF}(?:channels?|circuits?|elements?|amplifiers?|op ?amps?|comparators?|gates?)(?: (?:count|per chip|per ic|qty))?", _COUNT, lambda m: f"{int(m['n'])} channel"),
    (rf"{_OF}bits?|resolution(?: bits?)?|(?:data )?bus width|core size", r"(?P<n>\d{1,2})(?:[- ]?bits?)?", lambda m: f"{int(m['n'])}-bit"),
    (rf"(?:(?:pin|lead|contact|terminal|row) )?(?:pitch|spacing)(?: mating)?{_MOST}", rf"(?:{_NUMBER} ?(?P<u>mm|mils?|in(?:ch)?|\")?)(?: ?\((?P<mm>\d+(?:[.,]\d+)?) ?mm\))?", _millimetres),
    (rf"{_OF}(?:positions?|contacts?|ways?|poles?|conductors?)(?: (?:count|loaded|total|qty))?", _COUNT, lambda m: f"{int(m['n'])} pos"),
    (rf"{_OF}(?:pins?|leads?|terminals?|terminations?|balls?)(?: (?:count|qty))?", _COUNT, lambda m: f"{int(m['n'])} pin"),
    (r"(?:contact |connector )?gender", r"(?P<n>(?:fe)?male|plug|socket|receptacle)", lambda m: m["n"].lower()),
    (r"(?:product |connector )?series", r"(?P<n>[A-Z][A-Z\d-]{1,7})", lambda m: f"{m['n']} series"),
    (r"(?:(?:dominant|peak|led) )?wave ?length(?: (?:dominant|peak|typ))*", rf"{_NUMBER} ?(?:nm)?{_REST}", _colour))]
_UNIT = re.compile(r"[(\[/, ] ?((?:[kmµuMG]?(?:V|A|Hz)|[kMG]?(?:bits?|bytes?)|mm|mils?|nm))(?:[AD]C)? ?[)\]]?$")


def only_mounting(cell):
    """True for a cell that says how the part is mounted and nothing else ('SMD', 'Through Hole'), whatever its column is called."""
    return bool(re.fullmatch(r"(?i)\s*(?:pkg |type )?(?:surface[- ]?mount(?:ed|ing)?|smd|smt|through[- ]?hole|thru[- ]?hole|tht|pth|贴片|插件|直插)(?: (?:type|part|component|mount(?:ing)?|technology))?\s*", str(cell)))


def says(title, cell):
    """What a cell says of the part when its column's title names one figure of it ('5V output' for 'Voltage - Output: 5 V', '16MHz' for 'Frequency (MHz): 16'),
    '' for any other title, a range, a list or a cell that is no figure."""
    from .bom_triage import _camel_header
    title = str(title).strip()
    unit = _UNIT.search(title)
    title = re.sub(r"[^a-z\d]+", " ", _camel_header(title[:unit.start()] if unit else title).lower()).strip()
    cell = re.sub(r"\s+", " ", str(cell or "")).strip()
    for named, figure, said in _COLUMNS:
        if named.fullmatch(title):
            m = figure.fullmatch(cell) or unit and re.fullmatch(r"[\d.,]+", cell) and figure.fullmatch(cell + unit[1])
            if m and unit and "u" in m.groupdict() and not m["u"]:
                m = figure.fullmatch(cell + unit[1]) or m
            return said(m) if m else ""
    return ""
