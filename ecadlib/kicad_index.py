"""Index a local KiCad library directory (*.kicad_sym, *.pretty/*.kicad_mod) for BOM matching."""
import functools, hashlib, json, re, unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import sexpr

MPN_KEYS = {"mpn", "manufacturer part number", "mfr part number", "mfr_pn", "mpn1", "part number", "manufacturer_part_number"}
LCSC_KEYS = {"lcsc", "lcsc part", "lcsc part #", "lcsc_part", "jlcpcb part #", "jlc"}
SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0, "r": 1.0,
      "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
PKG_RE = re.compile(r"(?<![0-9])(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?![0-9])|"
                    r"(?<![A-Z0-9])(SOT-?23(?:-\d)?|SOT-?223|SOIC-?\d+|SOP-?\d+|TSSOP-?\d+|QFN-?\d+|VQFN-?\d+|LQFP-?\d+|SMA|SMB|SOD-?\d+)(?![A-Z0-9])", re.I)
EP_NAME = re.compile(r"-\d*EP(?=[_-]|$)|_EP\d", re.I)              # KiCad's exposed-pad lands: QFN-16-1EP_..._EP1.7x1.7mm
EP_HINT = re.compile(r"\bEPAD\b|-\d*EP\b|\bEP\b|exposed|thermal ?pad|power ?pad|heat ?sink ?pad", re.I)   # not 'pad'
                                                                    # alone ('touch pad controller')
# KiCad's copies of one land: a hand-solder land (longer pads), thermal vias in the exposed pad, castellated pads
LAND_VARIANT = re.compile(r"(?:_Pad\d+(?:\.\d+)?x\d+(?:\.\d+)?mm)?_Hand[_-]?Solder(?:ing)?$|_ThermalVias$|_Castellated$", re.I)
NO_LEAD = re.compile(r"QFN|DFN|SON|MLF|MLP|LGA", re.I)            # leadless: an exposed pad is common and BOM text rarely
                                                                  # says so


def plain_land(name):
    """A footprint name without KiCad's variant suffix: R_0603_1608Metric_Pad0.98x0.95mm_HandSolder -> R_0603_1608Metric."""
    while LAND_VARIANT.search(name):
        name = LAND_VARIANT.sub("", name)
    return name
BODY_RE = re.compile(r"(?<![0-9.])(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)(?:x\d+(?:\.\d+)?)?mm", re.I)


DECIMAL_POINT = re.compile(r"(?<=\d)\.(?=\d)")
DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d{1,2}(?!\d))")      # 'SMAJ5,0A'; three digits are a maker's packing code: 'BAV99,215'


def same_mpn(a, b):
    """Two part numbers name one part: equal by norm_mpn, or both all digits and equal but for leading zeros (Molex
    writes 22-23-2021 in its catalogue and 0022232021 at the distributors; 47219-2001 is 0472192001). Never a suffix,
    prefix or a near number: those can be another part."""
    ka, kb = norm_mpn(a), norm_mpn(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    return ka.isdigit() and kb.isdigit() and len(ka.lstrip("0")) >= 7 and ka.lstrip("0") == kb.lstrip("0")


def norm_mpn(s, dots=True):
    """An MPN without case and punctuation, for comparing: 'LM358-DR' == 'lm358dr'. The micro sign is U (µA741CN ==
    UA741CN), fullwidth / accented letters fold to ASCII; a letter that has no ASCII form is kept, never dropped
    (µA741CN must not become A741CN, another part). A decimal point between two digits is kept: SMAJ5.0A (a 5 V TVS)
    is not SMAJ50A (a 50 V one), 1.5KE6.8A is not 1.5KE68A; so is a decimal comma (SMAJ5,0A), read as the point.
    dots=False drops it too, for reading a file name or a text one character at a time (datasheet file names), never for
    deciding two MPNs are one part."""
    s = unicodedata.normalize("NFKD", str(s or "")).replace("µ", "U").replace("μ", "U")\
        .replace("Μ", "U")                                      # micro sign / mu ('µ'.upper() is a capital mu)
    s = DECIMAL_COMMA.sub(".", "".join(c for c in s if not unicodedata.combining(c)).upper())
    if dots and "." in s:
        return ".".join(norm_mpn(t, False) for t in DECIMAL_POINT.split(s))
    if not s.isascii():
        return re.sub(r"[\W_]", "", s)
    return re.sub(r"[^A-Z0-9]", "", s)


_UNIT = r"((?i:ohms?|hz|[fhωvwa]))?(?![A-Za-z0-9])"   # optional unit, then the number must end (74HC595 is not 74)
UNITS = {"o": "R", "ω": "R", "f": "F", "h": "H", "v": "V", "w": "W", "a": "A", "hz": "Hz"}


# a multiplier and a unit written as words, or ohm misspelt: '10 kOm', '5.1 kR', '2.2 Megohm', '10 kilohm', '100
# nanofarad'. Only words that can mean one thing ('kilo', 'MFD', 'mR' alone are left unread)
_PREFIX_WORD = {"kilo": "k", "kil": "k", "meg": "M", "mega": "M", "milli": "m", "micro": "u", "nano": "n", "pico": "p"}
_UNIT_WORDS = re.compile(
    r"(?<=\d)\s*(?:(?P<word>(?i:kilo?|mega?|milli|micro|nano|pico))[\s-]?|(?P<letter>[kKMGmuµμnp])\s?)?"
    r"(?:(?P<ohm>(?<![np])(?i:ohms?|oms?|omhs?|ohns?|onms?|ohmms?|ohhms?|ohmns?|ohoms?))|(?P<farad>(?i:farads?))|"
    r"(?P<henry>(?i:henr(?:y|ys|ies))))(?![A-Za-z0-9])")
_KILO_R = re.compile(r"(?<![\w.,])((?!0\d)\d{1,3}(?:[.,]\d{1,3})?\s*[kK])R(?![A-Za-z0-9])")   # '5.1 kR' (never 'MR': the
                                                                  # fuse 0448.400MR; nor a size, '0402KR')


# What lists write right behind a value with no space between: '100nF50V', '10uF16VX5R0603', '10k1%0603', '100p0603'. Only ratings and sizes that parts
# are sold in: there is no 716 V, so '4u716V' is 4.7 uF and 16 V; '2u250V' (2 uF and 250 V, or 2.2 uF and 50 V) can be cut in two ways and stays whole
_SOLD = lambda numbers: "|".join(re.escape(n) for n in numbers.split())
_BEHIND = re.compile(
    r"(?P<volts>(?:" + _SOLD("2.5 4 6.3 10 16 20 25 35 50 63 75 80 100 125 150 160 200 250 275 300 305 310 350 400 440 450 500 600 630 1000 1500 2000 2500 3000 "
                             "4000 5000 6000") + r")V(?:DC)?|(?:" + _SOLD("1 1.5 2 2.5 3 4 5 6") + r")kV|6V3|2V5)|"
    r"(?P<tolerance>(?:" + _SOLD("0.01 0.02 0.05 0.1 0.25 0.5 1 2 5 10 20") + r")%)|"
    r"(?P<watts>(?:" + _SOLD("1/2 1/3 1/4 1/5 1/6 1/8 1/10 1/16 1/20 1/32 2/3 3/4 0.05 0.0625 0.063 0.1 0.125 0.2 0.25 0.3 0.33 0.4 0.5 0.6 0.66 0.75 1 1.5 2 3 5 7 10 15 20 25 50 100")
    + r")W|(?:" + _SOLD("50 62.5 63 75 100 125 150 200 250 330 400 500 600 660 750") + r")mW)|"
    r"(?P<dielectric>X[5-8][RSTU]|C[0O]G|NP[0O]|Y5V|Z5U|U2J)|(?P<size>01005|0201|0402|0603|0805|1206|1210|1812|2010|2220|2512)", re.I)
_OF_KIND = {"R": {"tolerance", "watts", "size"}, "C": {"tolerance", "volts", "dielectric", "size"}}
_HEAD = re.compile(r"(\d+(?:[.,]\d+)?)(?:([pnuµμ]|[PNU](?=[FH]))([FfHh]?)|m([FfHh])|([mkKMGRr]?)([\u2126Ωω]|(?i:ohms?))|([mkKMGRr]))")
_GAP = re.compile(r"([\s;_|()]+|,(?!\d)|/(?!\d+W))")             # ('10k1/4W': the bar of a fraction is no gap)


def _cuts(s, allowed):
    """The ways to cut a text whole into the ratings, dielectric and size named in allowed, each at most once: two ways at most."""
    if not s:
        return [[]]
    out = []
    for n in range(2, min(len(s), 7) + 1):
        m = _BEHIND.fullmatch(s, 0, n)
        if m and m.lastgroup in allowed:
            out += [[s[:n], *rest] for rest in _cuts(s[n:], allowed - {m.lastgroup})]
    return out[:2]


def _ways(word):
    """The ways to cut a Value's first word whole into its value and what stands right behind it: [['10k', '1%', '0603']]. Two when it reads two ways:
    '2u250V' is 2 uF and 250 V or 2.2 uF and 50 V, '1k1/2W' 1 kohm and 1/2 W or 1.1 kohm and 2 W, '0R0402' 0 ohm of size 0402 or 40.2 milliohm."""
    from .librarian import _e_series
    m = _HEAD.match(word)
    if not m:
        return []
    farads = bool(m[2] or m[4])
    allowed, ends = _OF_KIND["C" if farads else "R"], [m.end()]
    if m[1].isdigit() and (m[2] and not m[3] or m[7]):              # '4k71%', '4n7F50V': one or two decimals behind the multiplier
        for n in (1, 2):
            dec = word[m.end():m.end() + n]
            if len(dec) == n and dec.isdigit() and _e_series(m[1] + dec) and (not farads or len((m[1] + dec).strip("0")) < 3):
                unit = re.match(r"[FfHh]" if farads else r"[\u2126Ωω]|(?i:ohms?)", word[m.end() + n:])
                ends.append(m.end() + n + (unit.end() if unit else 0))
    ways = [[word[:e], *cut] for e in ends for cut in _cuts(word[e:].removeprefix("/"), allowed)]
    if re.fullmatch(r"\d+[kKMRr]\d{3,}", word) and _e_series(re.sub(r"\D", "", word)):
        ways.append([word])                                         # ('0R0402' read as it stands)
    return ways


@functools.lru_cache(maxsize=4096)
def unglue(s):
    """A Value with what stands right behind its value set apart: '100nF50V' -> '100nF 50V', '10k1%0603' -> '10k 1% 0603', '4k71%' -> '4k7 1%'. A text
    that can be cut in two ways (_ways) or not at all stays as it is."""
    toks = _GAP.split(s)
    m, ways = _HEAD.match(toks[0]), _ways(toks[0])
    if len(ways) != 1:
        return s
    toks[0], allowed = " ".join(ways[0]), _OF_KIND["C" if m[2] or m[4] else "R"]
    for i in range(2, len(toks), 2):                                # '100nF 50V10%'
        cut = _cuts(toks[i], allowed) if toks[i] else []
        if len(cut) == 1:
            toks[i] = " ".join(cut[0])
    return "".join(toks)


_PROGRAM = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d+)?[eE]-\d\d?)\s*([FH])(?![A-Za-z0-9])")     # '1e-06F', '4.7E-6 F', '100e-9F': a number as a program writes it


def _as_people_write(m):
    v = float(m.group(1))
    size, letter = next(((f, p) for f, p in ((1e-3, "m"), (1e-6, "u"), (1e-9, "n")) if v >= f * 0.9999), (1e-12, "p"))
    return f"{round(v / size, 6):g}{letter}{m.group(2)}"


def newly_read(s):
    """True for a Value spelled in a way that 0.4.2 and older did not read ('10uF16V', '10r', '1e-06F', '10muF'): names made of values keep it as it is."""
    s = str(s or "").strip()
    return not unglue(s).startswith(_GAP.split(s)[0]) or bool(re.match(r"\d+(?:[.,]\d+)?\s*(?:r|mu[FH])", s) or _PROGRAM.match(s))


def short_units(s):
    """A text with its unit words in the short form split_value reads: '10 kOm' -> '10kΩ', '1 Meg' -> '1M', '100
    nanofarad' -> '100nF', '5.1 kR' -> '5.1kΩ', '1e-06F' -> '1uF', '10muF' -> '10uF', and what is glued to the value set apart
    (unglue: '100nF50V' -> '100nF 50V')."""
    s = re.sub(r"(?<=\d)\s*mu(?=[FH](?![A-Za-z0-9]))", "u", _PROGRAM.sub(_as_people_write, unglue(str(s or "")), count=1))
    s = _UNIT_WORDS.sub(lambda m: (_PREFIX_WORD[m.group("word").lower()] if m.group("word") else m.group("letter") or "")
                        + ("F" if m.group("farad") else "H" if m.group("henry") else "Ω"), _KILO_R.sub(r"\1Ω", str(s or "")))
    return re.sub(r"(?i)(?<=\d)\s*mega?(?![A-Za-z])|(?<=\d)meg", "M", s)


def split_value(s):
    """'100nF 50V' -> (1e-07, 'F', '50V'): the leading value in base units, its unit ('F', 'H', 'R' ohm, 'V', 'W', 'A',
    'Hz', or '' when not stated) and the rest of the text; (None, '', text) when it does not start with a value, or
    when the word after the number begins with a multiplier that was not read ('10 kFoo' is not 10)."""
    v, _, u, rest = read_value(s)
    return v, u, rest


# '0603R', '1206 ohm', '0402K': a chip size where the number of a value would be, and '047uF', which lost its point. No resistor or capacitor has these
# values (1210 ohm is one of the E96 series), and '603 ohm' or '0.0603 ohm' ('R0603') is not what the cell says
NO_NUMBER = re.compile(r"0+[1-9]\d*|1005|1206|1608|1808|1812|1825|2010|2012|2220|2225|2512|3216|3225|4532|5025|5750|6332")
R_AND_SIZE = re.compile(r"[Rr](0201|0402|0603|0805|1206|1210|1812|1825|2010|2220|2225|2512)(?!\d)")


def no_number(s):
    """The chip size, or number with a lost point, that a Value has where the number of a value would be: '0603' of '0603R', '0603 ohm', 'R0603' and '0603nF',
    '047' of '047uF'. '' for a value, and for a size alone or beside a value ('0603', '0603 10k')."""
    s = short_units(str(s or "").strip())
    if m := R_AND_SIZE.fullmatch(s):
        return m[1]
    m = re.match(r"(\d+)\s*(?:([pnuµμm]?[FfHh]|[PNU][FH]|[pnuµμPNU])|[mkKMGRr]?[\u2126Ωω]|[mkKMGRr])(?![A-Za-z0-9])", s)
    return m[1] if m and (NO_NUMBER.fullmatch(m[1]) or m[2] and m[1] == "1210") else ""


def read_value(s):
    """split_value with the multiplier it used: (value, multiplier letter or '', unit, rest)."""
    s = short_units(str(s or "").strip())
    s = re.sub(r"^\.(?=\d)", "0.", s)                                # '.1uF'
    s = re.sub(r"^(\d+(?:[.,]\d+)?\s*)([UNP])(?=[FH](?![A-Za-z0-9]))", lambda m: m.group(1) + m.group(2).lower(), s)   # 10UF
    m = re.match(r"^R(\d+)\s*(?:Ω|ω|(?i:ohms?))?(?=\s|$)", s)          # R47 = 0.47 ohm (R005 = 5 milliohm); never
    if m and not R_AND_SIZE.match(s):                                  # 'R1,R2' (designators) or 'R5F104' (an MPN)
        return float("0." + m.group(1)), "R", "R", s[m.end():].strip()
    m = re.match(r"^(\d+)([pnuµμmkKMGRr])(\d+)" + _UNIT + "(?!%)", s)   # 4k7 / 4R7 / 4r7 notation
    if m:
        v, pre, u = float(f"{m.group(1)}.{m.group(3)}"), m.group(2), m.group(4)
    elif re.match(r"^(\d+)([VvWwAa])(\d+)(?![A-Za-z0-9])", s):        # 3V3 / 1A5 notation
        m = re.match(r"^(\d+)([VvWwAa])(\d+)", s)
        v, pre, u = float(f"{m.group(1)}.{m.group(3)}"), "", m.group(2)
    else:
        m = re.match(r"^(\d+(?:[.,]\d+)?)(?![.,]?\d)\s*([pnuµμmkKMGRr]?)" + _UNIT, s)  # '4,7k' / '2,2µF': European
                                              # decimals; the number never stops short of its decimals (3.3V is not 3)
        if not m:
            return None, "", "", s
        v, pre, u = float(m.group(1).replace(",", ".")), m.group(2), m.group(3)
        if not pre and not u and unread_multiplier(s) or (pre or u) and no_number(s):
            return None, "", "", s
    pre = "R" if pre == "r" else pre
    v *= SI["r" if pre == "R" else pre]
    u = "R" if pre == "R" else UNITS.get((u or "").lower(), UNITS.get((u or "").lower()[:1], ""))
    return v, pre, u, s[m.end():].strip()


def unread_multiplier(s):
    """The word after a value's number that begins with a multiplier letter and is neither read as one nor a word the
    tool knows ('10 kFoo' -> 'kFoo', '4.7 k5%' -> 'k5%', '0.1 uF50V' -> 'uF50V'), else ''. '100 metal film', '47 KOA'
    are 100 and 47."""
    m = re.match(r"\s*\d+(?:[.,]\d+)?\s+(([pnuµμmkKMG][^\W\d_]*)[^\s,;/|()]*)", str(s or ""))
    if not m:
        return ""
    from .stdparts import ordinary_word
    return "" if ordinary_word(m.group(2)) else m.group(1)


COMMA_3_RE = re.compile(r"\s*([1-9]\d{0,2}),(\d{3})(?![\d,.])")


def two_readings(s):
    """'4,700pF' -> ('4.7pF', '4700pF'): a leading number with a comma before exactly three digits is a decimal comma
    in Europe and a thousands separator elsewhere (as change_diff._readings), so the value is ambiguous; None for any
    other value ('4,7pF', '0,100uF', '4,700.5pF' read one way). split_value takes the decimal comma: what these
    values store does not change, but nothing should pick, rename or merge a part by such a value."""
    s = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in str(s or ""))   # '４,７００pF': every digit
    m = COMMA_3_RE.match(s)                                                                   # split_value's \d reads
    if not m:
        return None
    rest, dec = s[m.end():].strip(), m.group(2).rstrip("0")
    return m.group(1) + ("." + dec if dec else "") + rest, m.group(1) + m.group(2) + rest


# an R and whole ohms at the start of a Value (as read_value takes it), or behind its size, tolerance, power or voltage: '1% R100', '0603 1/10W R22'
_R_FIRST = re.compile(r"R([1-9]\d*)\s*(?:Ω|ω|(?i:ohms?))?(?=\s|$)|(?=\d)(?:(?:0201|0402|0603|0805|1206|1210|1812|2010|2512|\d[\d./]*\s*(?:%|m?W|V|ppm)|[A-Za-z]{3,})"
                      r"(?:[\s,;/_-]|[()])+)+[Rr]([1-9]\d*)(?:Ω|ω|\s*(?i:ohms?))?(?![\w.])")


# '10.000', '4.700 ohm': the point of a number with three decimals, or a thousands point ('0.100' and '4.70' can only be the first)
_POINT_3 = re.compile(r"([1-9]\d{0,2})\.(\d\d0)(?!\d)\s*(?:[\u2126Ωω]|R(?![A-Za-z0-9])|(?=$|[\s,;/(]))")


def two_ohms(s):
    """'R100' -> ('100', '0.1'), the two values in ohm of a resistor's Value that reads two ways; None for any other value. An R in front of whole ohms is
    the decimal point of a marking (0.1 ohm), and lists write 100 ohm so too; 'R010' has a zero behind the R (10 milliohm; nobody writes 010 ohm), 'R0'
    is 0 either way. '1k1/2W' is 1 kohm and 1/2 W or 1.1 kohm and 2 W, '0R0402' 0 ohm of size 0402 or 40.2 milliohm (_ways), '10.000' 10 ohm or ten
    thousand. read_value takes one of them: a part number says which it is, and without one nothing should be built, picked or merged by such a value. A
    coil's R47 is 0.47 uH: not asked for one."""
    text, number = short_units(str(s or "").strip()), lambda v: f"{v:.0f}" if v == int(v) else f"{v:g}"
    if m := _R_FIRST.match(text):
        ohms = m.group(1) or m.group(2)
        return ohms, f"{float('0.' + ohms):g}"
    word = _GAP.split(text)[0]
    ways = _ways(word)
    if len(ways) > 1 and _HEAD.match(word)[7]:                      # (a farad's or henry's value that can be cut in two ways is not read at all)
        one, two = (read_value(w[0])[0] for w in ways[:2])
        return (number(one), number(two)) if one != two else None
    m = _POINT_3.match(text)
    return (number(float(f"{m[1]}.{m[2]}")), m[1] + m[2]) if m else None


def parse_value(s, with_unit=False):
    """'10k' / '10kΩ' / '4k7' / '100nF' / '0.1uF' / '10K 1%' / '0R' / '3.3V' -> float, else None.
    with_unit=True -> (value, unit) with unit in 'F', 'H', 'R' (ohm), 'V', 'W', 'A', 'Hz' or '' when not stated."""
    v, u, _ = split_value(s)
    if v is None:
        return (None, "") if with_unit else None
    return (v, u) if with_unit else v


IPC_CHIP_RE = re.compile(r"(?:RES|CAP|IND|LED|DIO)C(\d{4})X\d+", re.I)    # IPC-7351 chip names: RESC1608X55N
METRIC_TO_IMPERIAL = {"0402": "01005", "0603": "0201", "1005": "0402", "1608": "0603", "2012": "0805",
                      "3216": "1206", "3225": "1210", "4532": "1812", "5025": "2010", "6332": "2512"}


def package_of(*texts):
    for t in texts:
        m = IPC_CHIP_RE.search(str(t or ""))
        if m and m.group(1) in METRIC_TO_IMPERIAL:
            return METRIC_TO_IMPERIAL[m.group(1)]
        # chip size codes are read by stdparts.chip_size: a metric marker ('0603 metric' is an imperial 0201) and a
        # code inside a part number (LT1206CS8, TPS7A0201PDBVR: no chip) are not read as that imperial chip
        if PKG_RE.search(str(t or "")):
            from .stdparts import chip_size
            chip = chip_size(t)
            if chip in CHIP_CODES:
                return chip
        m = next((m for m in PKG_RE.finditer(str(t or "")) if m.group(2)), None)
        if m:
            return m.group(2).upper().replace("-", "")
    return None


CHIP_CODES = {"01005", "0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512"}


EP_SIZE = re.compile(r"EP(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)", re.I)
EP_FAMILY = re.compile(r"(?<![A-Za-z])(H(?:TSSOP|VSSOP|SOP|SOIC|MSOP|LQFP|TQFP)|PowerPAD|PowerSO)", re.I)   # always a pad


def _same_ep(hits, hint):
    """The package guesses whose exposed pad is the one the line names (R-BF-4): the line says EP -> lands with one,
    of its size when it gives one (EP1.7x1.7 is not EP1.45x1.45); a leaded line that says none -> lands without one
    (SOIC-8 is not SOIC-8-1EP). A leadless line that says nothing keeps both (most QFNs have a pad; the caller decides)."""
    ep = bool(EP_HINT.search(hint) or EP_NAME.search(hint) or EP_FAMILY.search(hint))
    size = EP_SIZE.search(hint)
    out = []
    for k in hits:
        name = k.split(":")[-1]
        has = bool(EP_NAME.search(name))
        if ep and not has or not ep and has and not NO_LEAD.search(name):
            continue
        s = EP_SIZE.search(name)
        if size and s and {float(size.group(1)), float(size.group(2))} != {float(s.group(1)), float(s.group(2))}:
            continue
        out.append(k)
    return out


def _body(text):
    m = BODY_RE.search(str(text or ""))
    return tuple(sorted((float(m.group(1)), float(m.group(2))))) if m else None


def content_id(x):
    """A short id of what a library item holds (a footprint file's text, a symbol's parsed tree): the item put right
    under its old name has another one."""
    text = x if isinstance(x, str) else json.dumps(x)
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


@dataclass
class Symbol:
    lib: str
    name: str
    props: dict = field(default_factory=dict)
    content: str = ""                  # content_id of the symbol, with that of the one it extends

    @property
    def mpn(self):
        return next((v for k, v in self.props.items() if k.lower() in MPN_KEYS), "")

    @property
    def lcsc(self):
        return next((v for k, v in self.props.items() if k.lower() in LCSC_KEYS), "")


class KiCadIndex:
    def __init__(self, roots, generated=()):
        """generated: those of the roots that are a workspace's own footprints folder (what its footprint generator
        and approve_footprint saved), not a library the person gave with --lib; their keys are in self.generated
        (bom_triage.local_footprint: such a footprint, matched only by its package, never replaces a KiCad-library
        or standard-table land the BOM line names exactly)."""
        self.symbols, self.footprints = [], {}       # footprints: "lib:name" -> {"path", "has_3d", "content"}
        self.generated = set()
        own = {str(Path(g).resolve()) for g in generated or ()}
        for root in roots:
            root = Path(root)
            for f in root.rglob("*.kicad_sym"):
                self._load_sym(f)
            for d in root.rglob("*.pretty"):
                for m in d.glob("*.kicad_mod"):
                    txt = m.read_text(encoding="utf-8", errors="replace")
                    self.footprints[f"{d.stem}:{m.stem}"] = {"path": str(m), "has_3d": "(model " in txt,
                                                             "content": content_id(txt)}
                    if str(root.resolve()) in own:
                        self.generated.add(f"{d.stem}:{m.stem}")

    def _load_sym(self, f):
        try:
            tree = sexpr.parse(f.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            return
        ids, base, first = {}, {}, len(self.symbols)
        for s in sexpr.find(tree, "symbol"):
            props = {p[1]: p[2] for p in sexpr.find(s, "property") if len(p) > 2}
            ids[s[1]], base[s[1]] = content_id(s), str((sexpr.first(s, "extends") or ["", ""])[1])
            self.symbols.append(Symbol(f.stem, s[1], props, ids[s[1]]))
        for sym in self.symbols[first:]:
            up, chain = base.get(sym.name), []
            while up in ids and up not in chain:               # (KiCad's own chains are one long; a ring ends)
                chain.append(up)
                up = base[up]
            sym.content += "".join(f"+{ids[n]}" for n in chain)

    def content(self, half, ref):
        """The content id of the symbol or footprint 'Lib:Name' of these libraries, '' when it is not there."""
        if half == "footprint":
            return (self.footprints.get(ref) or {}).get("content", "")
        return next((s.content for s in self.symbols if f"{s.lib}:{s.name}" == ref), "")

    def footprint(self, ref):
        """Resolve 'Lib:Name' (or bare name) to an indexed footprint."""
        if not ref:
            return None, None
        if ref in self.footprints:
            return ref, self.footprints[ref]
        name = ref.split(":")[-1]
        for k, v in self.footprints.items():
            if k.split(":")[-1] == name:
                return k, v
        return None, None

    def match(self, mpn="", lcsc="", value="", package="", footprint="", ref_class=""):
        """Return (symbol, how) - by MPN, LCSC number, or (for passives) value + package.
        ref_class (R, C, L...) keeps a C 10u 0805 line off an L 10u 0805 symbol."""
        nm = norm_mpn(mpn)
        for s in self.symbols:
            if nm and nm in (norm_mpn(s.name), norm_mpn(s.mpn)):
                return s, "mpn"
        for s in self.symbols:
            if lcsc and s.lcsc.upper() == lcsc.upper():
                return s, "lcsc"
        v, u = parse_value(value, True)
        words = lambda t: " ".join(str(t or "").split()).upper()
        if v is not None and package and not two_readings(value):    # '4,700pF': 4.7 pF or 4.7 nF, so neither
            for s in self.symbols:
                own = s.props.get("Value")
                sv, su = parse_value(own, True)
                if (sv is not None and abs(sv - v) <= 1e-6 * v and not (u and su and u != su)     # 0R == 0; 10uF != 10uH
                        and not two_readings(own)
                        and (ref_class not in ("", "R") or words(own) == words(value) or not (two_ohms(value) or two_ohms(own)))
                        and package_of(s.props.get("Footprint"), s.name) == package and self._same_class(s, ref_class)):
                    return s, "value+package"         # ('R100' is 100 or 0.1 ohm: only a part whose Value is written the same)
        return None, None

    CLASS_PREFIX = {"R": ("R_",), "C": ("C_",), "L": ("L_",), "FB": ("L_", "FB_"), "D": ("D_", "LED_"), "LED": ("LED_",)}

    def _same_class(self, s, ref_class):
        if not ref_class:
            return True
        sref = re.match(r"[A-Z]+", str(s.props.get("Reference", "")).upper())
        if sref:
            return sref.group(0) == ref_class or (ref_class, sref.group(0)) in (("FB", "L"), ("LED", "D"), ("D", "LED"))
        pref = self.CLASS_PREFIX.get(ref_class)
        fp = str(s.props.get("Footprint", "")).split(":")[-1]
        return pref is None or not fp or fp.startswith(pref)

    def find_footprint_for_package(self, package, ref_class="", hint="", without=()):
        """Best-effort: an indexed footprint whose name mentions the package (e.g. 0603, SOIC8).
        For 2-terminal passives the footprint family must match the designator class
        (an LED 0603 must not land on R_0603). without: keys that are no candidate."""
        if not package:
            return None
        pref, hits = self.CLASS_PREFIX.get(ref_class), []
        array = re.search(r"array|network|\b\d+ ?x ?\d{4}\b", str(hint or ""), re.I)
        for k in self.footprints:
            if k in without:
                continue
            name = k.split(":")[-1]
            if package_of(name) == package and (pref is None or name.startswith(pref)):
                if pref is None and re.match(r"(R|C|L|D|LED)_", name):
                    continue                      # don't hand a passive footprint to an IC/connector
                if "_Array_" in name and not array:
                    continue                      # R_Array_Convex_4x0603 is four resistors, asked for by name only
                if array and "_Array_" not in name:
                    continue                      # and an array is never handed a single resistor's land
                hits.append(k)
        names = {k.split(":")[-1] for k in hits}
        hits = [k for k in hits if plain_land(k.split(":")[-1]) == k.split(":")[-1]
                or plain_land(k.split(":")[-1]) not in names]   # the hand-solder / thermal-vias copy of a land that
                                                                # is there too is no second choice: the plain one
        bodies = {k: _body(plain_land(k)) for k in hits}
        want = _body(hint)
        if want:                                  # body size known: it must agree (QFN-32 4x4 is not 5x5)
            hits = [k for k in hits if bodies[k] in (want, None)]
        elif len({b for b in bodies.values() if b}) > 1:
            return None                           # several body sizes and nothing to choose by: ambiguous
        hits = _same_ep(hits, str(hint or ""))   # R-BF-4: a guess never drops, adds or resizes an exposed pad
        if len(hits) > 1:                         # one body, several lands (with / without an exposed pad, EP sizes):
            ep = bool(EP_HINT.search(str(hint or "")))       # the one the line's words name, never the first indexed
            has = {bool(EP_NAME.search(k.split(":")[-1])) for k in hits}
            if not ep and has == {True, False} and any(NO_LEAD.search(k.split(":")[-1]) for k in hits):
                return None                       # 'QFN-16 3x3mm' saying nothing of a pad: most have one, some not
            hits = [k for k in hits if bool(EP_NAME.search(k.split(":")[-1])) == ep]
            if len(hits) > 1:
                return None
        return hits[0] if hits else None
