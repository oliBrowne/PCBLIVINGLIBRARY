"""The value, chip size and kind a resistor's or capacitor's maker part number states by its maker's published ordering
code, read offline: RC0603FR-0710KL is a 10 kOhm 0603 resistor, GRM188R71H104KA93D a 100 nF 0603 capacitor,
T491A106K016AT a 10 uF tantalum in KEMET case A (EIA 3216-18).

Only whole part numbers that fit a series' code exactly are read (each rule is anchored at both ends); anything else
reads as nothing, never as a guess. Used by the librarian to fill an empty Value on a part-number-only BOM line and to
hold a line whose Value names another value than its part number (fill_lines).

    python3 -m ecadlib.mpn_decode RC0603FR-0710KL GRM188R71H104KA93D
"""
import re
import sys
import unicodedata

from .part_words import english

IMP = r"(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)"
METRIC_SIZE = {"0402": "01005", "0603": "0201", "1005": "0402", "1608": "0603", "2012": "0805", "3216": "1206",
               "3225": "1210", "4532": "1812", "5025": "2010", "5750": "2220", "6432": "2512"}
M2 = {"02": "01005", "03": "0201", "15": "0402", "18": "0603", "21": "0805", "31": "1206", "32": "1210", "43": "1812", "55": "2220"}   # Murata
CL = {"03": "0201", "05": "0402", "10": "0603", "21": "0805", "31": "1206", "32": "1210", "43": "1812", "55": "2220"}   # Samsung
ERJ = {"PB3": "0603", "PB6": "0805", "S02": "0402", "S03": "0603", "S06": "0805", "S08": "1206", "XG": "01005", "1G": "0201", "2": "0402", "3": "0603", "6": "0805", "8": "1206", "14": "1210",
       "12Z": "2010", "12S": "2010", "12": "1812", "1T": "2512", "P03": "0603", "P06": "0805", "P08": "1206", "PA2": "0402", "PA3": "0603",
       "PA6": "0805", "PA8": "1206"}
# Taiyo Yuden MLCC size code (EMK107BJ105KA-T is an 0603), TDK CGA size digit (CGA3E2X7R1H104K080AA is an 0603)
TY = {"042": "01005", "063": "0201", "105": "0402", "107": "0603", "212": "0805", "316": "1206", "325": "1210", "432": "1812"}
CGA = {"1": "0201", "2": "0402", "3": "0603", "4": "0805", "5": "1206", "6": "1210", "8": "1812", "9": "2220"}
# Rohm chip resistor size code (MCR03EZPFX2201 is a 2.2 kOhm 0603; ESR / KTR / UCR use the same code)
ROHM = {"006": "0201", "01": "0402", "03": "0603", "10": "0805", "18": "1206", "25": "1210", "50": "2010", "100": "2512"}
KOA = {"1H": "0201", "1E": "0402", "1J": "0603", "2A": "0805", "2B": "1206", "2E": "1210", "2H": "2010", "3A": "2512"}
# tantalum case letter -> EIA metric case (KiCad CP_EIA-<case>_Kemet-<letter> / _AVX-<letter>): the cases both makers
# give the same size and height for; others (KEMET E, R, S, T, U, V, W, X; AVX E, H, K ...) read as no case
TANT_CASE = {"A": "3216-18", "B": "3528-21", "C": "6032-28", "D": "7343-31"}

RKM = r"(\d+[RKM]\d*|[RKM]\d+)"                      # 10K, 4K7, 100R, 0R1, R047, 1M
EIA_R = r"(\d{3,4}|\d+R\d+|R\d+)"                    # 103, 1002, 4R7, 49R9, R10 (ohms)
EIA_C = r"(\d{3}|\dR\d|R\d\d)"                       # 104, 1R0, R50 (picofarads)

# What a code's letters say beside the value (audit 2026-12-21, P2: a 6.3 V capacitor was released on a line that asks
# for 50 V): each maker's published tables. A letter that is not in its table says nothing.
TOL_R = {"W": .05, "B": .1, "C": .25, "D": .5, "F": 1, "G": 2, "J": 5, "K": 10}             # percent
TOL_C = {"F": 1, "G": 2, "J": 5, "K": 10, "M": 20, "Z": 80}         # (B, C, D are picofarads, as F is below 10 pF)
V_EIA = {"0E": 2.5, "0G": 4, "0J": 6.3, "1A": 10, "1C": 16, "1D": 20, "1E": 25, "1V": 35, "YA": 35, "1H": 50, "1J": 63,
         "1N": 75, "1K": 80, "2A": 100, "2D": 200, "2E": 250, "2W": 450, "2H": 500, "2J": 630, "3A": 1000, "3D": 2000}  # Murata, TDK
V_CL = {"S": 2.5, "R": 4, "Q": 6.3, "P": 10, "O": 16, "A": 25, "L": 35, "B": 50, "C": 100, "D": 200, "E": 250, "G": 500,
        "H": 630, "I": 1000, "J": 2000, "K": 3000}
V_TY = {"A": 4, "J": 6.3, "L": 10, "E": 16, "T": 25, "G": 35, "U": 50, "H": 100, "Q": 250, "S": 630}
V_VJ = {"Q": 10, "J": 16, "X": 25, "A": 50, "B": 100, "C": 200, "P": 250, "E": 500, "L": 630, "G": 1000}
V_KEMET = {"7": 4, "9": 6.3, "8": 10, "4": 16, "3": 25, "6": 35, "5": 50, "1": 100, "2": 200, "A": 250, "C": 500, "B": 630,
           "D": 1000, "F": 1500, "G": 2000}
V_CC = {"4": 4, "5": 6.3, "6": 10, "7": 16, "8": 25, "9": 50, "0": 100, "A": 200, "Y": 250, "B": 500, "Z": 630, "C": 1000,
        "D": 2000}
V_AVX = {"4": 4, "6": 6.3, "Z": 10, "Y": 16, "3": 25, "5": 50, "1": 100, "2": 200, "7": 500}
V_TANT = {"002": 2.5, "004": 4, "006": 6.3, "010": 10, "016": 16, "020": 20, "025": 25, "035": 35, "050": 50}
D_MURATA = {"5C": "C0G", "7U": "U2J", "R6": "X5R", "R7": "X7R", "C7": "X7S", "C8": "X6S", "D7": "X7T", "D8": "X6T",
            "Z7": "X7R", "F5": "Y5V", "R9": "X8R", "L8": "X8L"}
D_CL = {"A": "X5R", "B": "X7R", "C": "C0G", "X": "X6S", "Y": "X7S", "Z": "X7T", "F": "Y5V"}
D_TY = {"BJ": "X5R", "B7": "X7R", "C6": "X6S", "C7": "X7S", "CG": "C0G"}
D_VJ = {"A": "C0G", "Y": "X7R"}
D_KEMET = {"G": "C0G", "R": "X7R", "P": "X5R", "V": "Y5V", "U": "Z5U", "J": "U2J"}
D_FH = {"CG": "C0G", "N": "C0G", "B": "X7R", "X": "X5R", "F": "Y5V", "S": "X6S"}
D_AVX = {"A": "C0G", "U": "C0G", "C": "X7R", "D": "X5R", "G": "Y5V", "Z": "X7S"}
# ceramic dielectrics, the least stable first: by the highest temperature, then by the change over it
DIELECTRICS = ("Z5U", "Y5V", "X5S", "X5R", "X6T", "X6S", "X7U", "X7T", "X7S", "X7R", "X8L", "X8R", "U2J", "C0G")
SAME_DIELECTRIC = {"COG": "C0G", "NP0": "C0G", "NPO": "C0G"}

# (series, kind, regex, size group or None, size map | None (imperial as written) | 'metric', value group, value code,
#  (voltage table, dielectric table) of the groups volt / diel; the group tol (tol2) is the tolerance letter)
RULES = [
    ("Yageo RC/AC/AF/RT/RL/PT/PE", "R",
     re.compile(r"^(?:RC|AC|AF|RT|RL|PT|PE)" + IMP + r"(?P<tol>[BCDFGJK])[RKSP](?:-|[A-Z])(?:\d\d|\d[A-Z])" + RKM + r"L$"), 1,
     None, 3, "rkm", None),
    ("Samsung RC", "R", re.compile(r"^RC(0402|0603|1005|1608|2012|3216|3225|5025|6432)(?P<tol>[BDFGJ])" + EIA_R + r"CS$"), 1,
     "metric", 3, "eia", None),
    ("Panasonic ERJ", "R", re.compile(r"^ERJ-?(XG|1G|1T|12[SZ]|12|14|PA[2368]|PB[36]|P0[368]|S0[2368]|[2368])[A-Z]{0,3}?"
                                      r"(?:(?P<tol>[BDF])(\d{4}|\d{1,2}R\d{1,2}|R\d{2,3})|(?P<tol2>[GJ])(\d{3}|\dR\d|R\d\d)|(0R00))"
                                      r"[A-Z]$"), 1, ERJ, (3, 5, 6), "eia", None),          # ERJ-3GEY0R00V: a jumper
    # ERA-3AEB103V, ERA-6AEB9533V: size, temperature coefficient letter, tolerance, E24 / E96 value, packing
    ("Panasonic ERA", "R", re.compile(r"^ERA-?([12368])[AV][A-Z](?P<tol>[WBCD])(\d{3,4}|\d{1,2}R\d{1,2})[A-Z]$"), 1,
     {"1": "0201", "2": "0402", "3": "0603", "6": "0805", "8": "1206"}, 3, "eia", None),
    ("Vishay CRCW/TNPW/RCG/RCS", "R",
     re.compile(r"^(?:CRCW|TNPW|RCG|RCS)" + IMP + r"(?:(?=[0-9RKM]{4}[BCDFGJ])(\d{1,3}[RKM]\d{0,3})(?P<tol>[BCDFGJ])[A-Z0-9]{1,4}|"
                r"(0000)Z(?:0[A-Z]{2}|ST[A-Z]))(?:HP)?$"), 1, None, (2, 4), "rkm", None),    # ...FKEDHP; 04020000Z0ED: a jumper
    ("Stackpole RMCF/RMCP", "R", re.compile(r"^RMC[FP]" + IMP + r"(?P<tol>[BDFGJZ])[TG]" + RKM + r"$"), 1, None, 3, "rkm", None),   # Z: 0R00
    ("Stackpole RNCF/RNCP", "R", re.compile(r"^RNC[FP]" + IMP + r"(?P<tol>[BCDFG])[TK][A-Z]" + RKM + r"$"), 1, None, 3, "rkm", None),
    ("TE CPF", "R", re.compile(r"^CPF" + IMP + r"(?P<tol>[BCDFG])" + RKM + r"[A-Z]\d$"), 1, None, 3, "rkm", None),   # CPF0402B200KE1
    ("Fojan FRC", "R", re.compile(r"^FRC" + IMP + r"(?P<tol>[BDFGJ])(\d{3,4}|\d{1,2}R\d{1,2})TS$"), 1, None, 3, "eia", None),
    ("Walsin WR", "R", re.compile(r"^WR(04|06|08|12)X" + EIA_R + r"(?P<tol>[FJ])T[A-Z]$"), 1, {"04": "0402", "06": "0603", "08": "0805", "12": "1206"},
     2, "eia", None),
    ("Bourns CR", "R", re.compile(r"^CR" + IMP + r"-(?P<tol>[BDFJ])[XW/]-" + EIA_R + r"E?LF$"), 1, None, 3, "eia", None),
    ("KOA RK73", "R", re.compile(r"^RK73[HB](1H|1E|1J|2A|2B|2E|2H|3A)TT[DP]" + EIA_R + r"(?P<tol>[BDFGJ])$"), 1, KOA, 2, "eia",
     None),
    ("KOA RK73", "R", re.compile(r"^RK73Z(1H|1E|1J|2A|2B|2E|2H|3A)TT[DP]()$"), 1, KOA, 2, "jumper", None),
    ("Rohm MCR/ESR/KTR/UCR", "R", re.compile(r"^(?:MCR|ESR|KTR|UCR)(006|01|03|10|18|25|50|100)[A-Z]{3}(?P<tol>[BDFGJ])X?"
                                             + EIA_R + r"$"), 1, ROHM, 3, "eia", None),
    # 0402WGF1002TCE, 0805W8F1002T5E: size, power, tolerance, value (a last J / K / L is x0.1 / x0.01 / x0.001: 0603WAF220KT5E
    # is 2.2 Ohm), tape, reel, lead-free
    ("UNI-ROYAL", "R", re.compile(r"^" + IMP + r"[WS][A-Z0-9](?P<tol>[BDFGJ])(\d{3}[0-9JKL])T[0-9A-Z]E$"), 1, None, 3, "eia_jkl", None),
    ("Murata GRM/GCM/GJM/GRT/GCJ/GQM", "C",
     re.compile(r"^(?:GRM|GCM|GJM|GRT|GCJ|GCQ|GQM|ZRB)(02|03|15|18|21|31|32|43|55)[0-9A-Z](?P<diel>[0-9A-Z]{2})"
                r"(?P<volt>[0-9A-Z]{2})" + EIA_C + r"(?P<tol>[BCDFGJKMWZ])[0-9A-Z]{2,4}$"), 1, M2, 4, "eia", (V_EIA, D_MURATA)),
    ("Samsung CL", "C", re.compile(r"^CL(03|05|10|21|31|32|43|55)(?P<diel>[A-Z])" + EIA_C + r"(?P<tol>[ABCDFGJKMZ])(?P<volt>[A-Z])"
                                   r"[0-9A-Z]{5}$"), 1, CL, 3, "eia", (V_CL, D_CL)),
    ("TDK C", "C", re.compile(r"^C(0402|0603|1005|1608|2012|3216|3225|4532|5750)(?P<diel>C0G|NP0|X[5-8][RSTPV]|JB|CH)(?P<volt>\d[A-Z])"
                              + EIA_C + r"(?P<tol>[BCDFGJKMZ])(?:\d{3}[A-Z]{2}|T\d{3}E|TJ\d{2}E)$"), 1, "metric", 4, "eia",
     (V_EIA, None)),                                      # ...MT000E, ...MTJ00E
    ("TDK CGA", "C", re.compile(r"^CGA([1-689])[A-Z]\d(?P<diel>C0G|NP0|X[5-8][RSTPV])(?P<volt>\d[A-Z])" + EIA_C +
                                r"(?P<tol>[BCDFGJKMZ])(?:\d{3}[A-Z]{2}|\d{3}|T0Y0[A-Z])$"), 1, CGA, 4, "eia",
     (V_EIA, None)),                                      # CGA3E2X7R1H104K080AA
    ("Taiyo Yuden", "C", re.compile(r"^(?P<volt>[AEGHJLMQTU])MK(042|063|105|107|212|316|325|432)(?:A|B|C|S|BB|AB|SD|AS)?"
                                    r"(?P<diel>BJ|B7|C6|C7|CG|CK|SD|F|SJ)" + EIA_C + r"(?P<tol>[BCDFGJKMZ])[A-Z]{1,3}(?:-[A-Z]{1,2})?$"),
     2, TY, 4, "eia", (V_TY, D_TY)),                      # EMK107BJ105KA-T, LMK107BBJ106MALT, JMK325B7476MM-PR
    ("Vishay VJ", "C", re.compile(r"^VJ" + IMP + r"(?P<diel>[ADGQXY])(\d{3}|\dR\d)(?P<tol>[BCDFGJKMZ])[A-Z](?P<volt>[A-Z])[A-Z]?"
                                  r"[A-Z0-9]{2,4}$"), 1, None, 3, "eia9", (V_VJ, D_VJ)),
    ("KEMET C", "C", re.compile(r"^C" + IMP + r"[CX](\d{3}|\dR\d)(?P<tol>[BCDFGJKMZ])(?P<volt>[0-9A-DFG])(?P<diel>[A-Z])[AE][CL]"
                                r"(?:TU|AUTO|\d{4}|7\d{3})?$"), 1, None, 2,
     "eia9", (V_KEMET, D_KEMET)),                         # failure rate A, or E (C0805C102K5GECAUTO, ...RECTU)
    # (AC0603KRX7R9BB104: Yageo's automotive MLCC series, the same code as CC; not an AC resistor: review 2026-11-23;
    #  the voltage code is a digit or, from 200 V up, a letter: CC1206KKX7RABB105 is 200 V, round 2)
    ("Yageo CC/AC", "C", re.compile(r"^(?:CC|AC)" + IMP + r"(?P<tol>[BCDFGJKMZ])[RKP](?P<diel>NPO|COG|C0G|X7R|X5R|X7S|X6S|X8R|Y5V)"
                                    r"(?P<volt>[0-9A-DYZ])B[BN]" + EIA_C + r"$"), 1, None, 5, "eia", (V_CC, None)),
    ("KYOCERA AVX", "C", re.compile(r"^" + IMP + r"(?P<volt>[0-9YZ])(?P<diel>[ACDGUZ])(\d{3}|\dR\d)(?P<tol>[BCDFGJKMZ])A[T7J]"
                                    r"[0-9A-Z]{2}$"), 1, None, 4, "eia9", (V_AVX, D_AVX)),
    # 0402B104K160CT (Walsin), 0402CG330J500NT (Fenghua): size, dielectric, value, tolerance, voltage (500 = 50 V, 6R3)
    ("Fenghua / Walsin MLCC", "C", re.compile(r"^" + IMP + r"(?P<diel>CG|[NBXFS])(\d{3}|\dR\d)(?P<tol>[BCDFGJKMZ])"
                                              r"(?P<volt>\d{3}|\dR\d)[NC]T$"), 1, None, 3, "eia", ("eia", D_FH)),
    ("KEMET T491", "CP", re.compile(r"^T491([ABCD])(\d{3})(?P<tol>[JKM])(?P<volt>\d{3})A[TS]\d{0,4}$"), 1, TANT_CASE, 2, "eia_uf",
     (V_TANT, None)),
    ("KYOCERA AVX TAJ", "CP", re.compile(r"^TAJ([ABCD])(\d{3})(?P<tol>[JKM])(?P<volt>\d{3})R[NJ]J?$"), 1, TANT_CASE, 2, "eia_uf",
     (V_TANT, None)),
]


def _rkm(code):
    m = re.fullmatch(r"(\d*)([RKM])(\d*)", code)
    if not m or not (m.group(1) or m.group(3)):
        return 0.0 if code == "0000" else None        # Vishay's jumper
    mult = {"R": 1, "K": 1e3, "M": 1e6}[m.group(2)]
    return float(f"{m.group(1) or '0'}.{m.group(3) or '0'}") * mult


def _eia(code, low_mult=False):
    """'103' -> 10e3, '1002' -> 100e2, '4R7' -> 4.7 (the code's own unit); low_mult: a last digit 8 / 9 is x0.01 /
    x0.1 (KEMET, AVX: 109 = 1.0 pF). None for a code no maker writes ('107' as 7 is a 10^7 multiplier on a resistor:
    left to the caller's range check)."""
    if "R" in code:
        a, _, b = code.partition("R")
        return float(f"{a or '0'}.{b or '0'}")
    if not code.isdigit():
        return None
    digits, power = code[:-1], int(code[-1])
    if low_mult and power in (8, 9):
        return int(digits) * (0.01 if power == 8 else 0.1)
    if power > 7:
        return None
    return int(digits) * 10 ** power


def decode(mpn):
    """-> {"kind": "R" | "C" | "CP", "value": base units (ohm / farad), "size": imperial chip size or None, "case": EIA
    tantalum case ('3216-18') or None, "series": maker series, "volts", "tol" (percent), "diel": the ratings its letters
    say, None where they say none the tables hold} for a part number one rule reads whole, else None."""
    s = re.sub(r"\s+", "", str(mpn or "")).upper()
    if not s:
        return None
    for series, kind, rx, sg, smap, vg, how, tables in RULES:
        m = rx.match(s)
        if not m:
            continue
        code = next((m.group(g) for g in (vg if isinstance(vg, tuple) else (vg,)) if m.group(g) is not None), None)
        if code is None:
            return None
        if how == "rkm":
            v = _rkm(code)
        elif how == "jumper":
            v = 0.0
        elif how == "eia_jkl" and code[-1] in "JKL":
            v = int(code[:-1]) * {"J": 0.1, "K": 0.01, "L": 0.001}[code[-1]]
        elif how == "eia_uf":
            v = _eia(code)
            v = v * 1e-12 if v is not None else None             # tantalum codes are pF too: 106 = 10 uF
        else:
            v = _eia(code, low_mult=how == "eia9")
            if v is not None and kind == "C":
                v *= 1e-12
        if v is None:
            return None
        raw = m.group(sg)
        size = case = None
        if kind == "CP":
            case = smap.get(raw)
            if not case:
                return None
        else:
            size = METRIC_SIZE.get(raw) if smap == "metric" else smap.get(raw) if isinstance(smap, dict) else raw
            if not size:
                return None
        if kind == "R" and not (v == 0 or 1e-3 <= v <= 1e9):
            return None
        if kind in ("C", "CP") and not (1e-13 <= v <= 1e-2):
            return None
        return {"kind": kind, "value": v, "size": size, "case": case, "series": series, **_ratings(m, kind, v, tables)}
    return None


def _ratings(m, kind, value, tables):
    """{"volts", "tol", "diel"} the letters of a matched part number say (see RULES)."""
    g, (volt, diel) = m.groupdict(), tables or ({}, {})
    letter, said = g.get("tol") or g.get("tol2") or "", g.get("diel") or ""
    tol = (TOL_R if kind == "R" else TOL_C).get(letter)
    if (kind == "R" and not value) or (kind == "C" and letter == "F" and value < 10e-12):
        tol = None                                    # a jumper has none; F is +-1 pF below 10 pF
    code = g.get("volt") or ""
    volts = (float(code.replace("R", ".")) if "R" in code else _eia(code)) if volt == "eia" else volt.get(code)
    said = diel.get(said) if diel else SAME_DIELECTRIC.get(said, said)
    return {"volts": volts, "tol": tol, "diel": said if said in DIELECTRICS else None}


def value_text(d):
    """'10kΩ', '4.7kΩ', '0Ω', '100nF', '10uF' for a decode() result (a resistor with its Ω: a bare '100' is no value)."""
    from . import rules as RU
    if d["kind"] == "R":
        return (RU.fmt_number(d["value"], "Resistors", "si_unit") if d["value"] else "0") + "Ω"
    return RU.fmt_number(d["value"], "Capacitors", "si_unit")


KIND_PREFIX = {"R": ("R",), "C": ("C",), "CP": ("C", "CP", "CT", "EC", "TC")}    # the designator letters a decoded kind may sit on


# a number with a unit in a description: the value it names, read loosely (a hold, never a fill, follows from it)
NAMES_A_VALUE = {
    "Resistors": re.compile(r"(?i)(?<![A-Za-z\d.,])\d+(?:[.,]\d+)?\s*(?:[kmg]?\s*(?:Ω|ohms?\b)|[kmgr](?![a-z])|[kmr]\d)"),
    "Capacitors": re.compile(r"(?i)(?<![A-Za-z\d.,])\d+(?:[.,]\d+)?\s*(?:[pnuµμm]\s*f?|f)(?![a-z])"),
}


# a column that states a rating by its header (as bom_triage._fold writes it): its cell is asked of the part as the Value
# and the description are. Any other column's is when it holds a rating and nothing else (_only_a_rating)
_VOLT_HEADER = r"volt\w*|\w*spannung|tension\w*|^(?:(?:max|min|rated|nom|work\w*|dc) ?)?(?:v|u|wv) ?(?:dc|ac|max|min|nom|rated|r|n)?(?: v)?$"
_WATT_HEADER = (r"^(?:(?:max|min|rated|nom\w*) ?)?(?:power|pwr|watt\w*|p(?= m? ?w$)|\w*leistung|puissance|potencia|potenza)"
                r"(?: (?:rat\w+|diss\w*|max|nom\w*|m|m?w|watts?))*$")                      # (not 'Power supply', 'Low power')
_RATING_HEADER = re.compile(rf"(?<![a-z])(?:{_VOLT_HEADER}|{_WATT_HEADER}|rating|rated|tol|toll?er\w*|dielectric|temp\w* (?:char|coef)\w*|tempco)(?![a-z])")
_WATTS = re.compile(r"(?i)(?<![A-Za-z\d.,])(?<!\d/)(?<!\d/ )(?:(\d+) ?[/\u2044] ?)?(\d+(?:[.,]\d+)?) ?(m?)W(?:atts?)?(?![\w/])"   # 1/4W, 250 mW, 10/2.4W
                    r"(?![ -]?(?:(?:power|white|red|green|blue|rgb|uv|ir) )?(?:leds?|lamps?|lasers?|motors?|speakers?|amp(?:lifier)?s?|heaters?|loads?|chargers?|suppl(?:y|ies)|psu)\b)")   # '5W LED': the LED's
# the watts of a chip resistor by its size: an ordinary one, the best film chip sold, the best of all (metal strip, made
# below 1 ohm, and ceramics of their own). An 0402 is sold as 1/16 W and as 0.1 W, and lists mix the two: 0.1
CHIP_WATTS = {"0201": (.05, .1, .2), "0402": (.1, .25, .5), "0603": (.1, .4, 1), "0805": (.125, .65, 1.5), "1206": (.25, 1, 3),
              "1210": (.5, 1.5, 3), "2010": (.75, 1.5, 3), "2512": (1, 3, 7)}
# the series with the ordinary power of their size. UNI-ROYAL writes the power in the number (0603WAF1002T5E: A is 0.1 W)
_ORDINARY = re.compile(r"(?:RC|AC|AF)\d{4}[A-Z]{2}-(?:07|10|13)|RT\d{4}[A-Z]{3}(?:07|10|13)|RC\d{4}[BDFGJ]\w+CS$|CRCW(?!.*HP$)|RMCF|CR\d{4}-|MCR|WR\d\dX|FRC\d{4}|"
                       r"ERJ-?(?:1G|2G|2R|3G|3E|6G|6E|8G|8E|14[NY]|1T)")
_ROYAL_WATTS = {"M": .05, "G": .1, "A": .1, "8": .125, "4": .25, "2": .5}
# precision film chips, from the makers' tables: Panasonic ERA-A/V, TE CPF (document 1773200), Stackpole RNCF (only the sizes
# that could be read). Not here: Vishay TNPW, sold with a higher power mode, and KOA RK73, whose table was not readable
_FILM_WATTS = {"ERA": {"0201": .05, "0402": .063, "0603": .1, "0805": .125, "1206": .25},
               "CPF": {"0402": .063, "0603": .063, "0805": .1, "1206": .125, "1210": .125, "2010": .25, "2512": .5},
               "RNCF": {"0402": .063, "0603": .1}}


def chip_watts(mpn, part):
    """The watts of the chip resistor a part number names (part: its decode), None when its series is none of the ordinary ones."""
    mpn = str(mpn or "").strip().upper()
    if not part.get("value"):                                     # a jumper has none
        return None
    royal = re.match(r"\d{4}[WS]([MGA842])", mpn)
    if royal:
        return _ROYAL_WATTS[royal.group(1)]
    film = re.match(r"ERA|CPF|RNCF", mpn)
    if film:
        return _FILM_WATTS[film.group()].get(part.get("size"))
    return CHIP_WATTS[part["size"]][0] if _ORDINARY.match(mpn) and part.get("size") in CHIP_WATTS else None


# a title that names a place in the circuit: '12V' under Net is the net's voltage, no rating of the part
_CIRCUIT_HEADER = re.compile(r"\b(?:net|rail|signal|node|function|circuit|sheet|block|section|group|module|page)s?\d*\b")
# .. and one that says when it is bought, where it is kept or what is built with it: '12W' is a lead time in weeks, '24V' the board's
_ELSEWHERE_HEADER = re.compile(r"\b(?:lt|deliver\w*|dates?|weeks?|cw|bin|shelf|locations?|applications?|products?|variants?|models?|versions?|revisions?|rev|"
                               r"boards?|projects?|assembl\w*|supply|input|output|domains?|zones?|areas?|regions?|subsystems?|channels?|usage|purpose|used)\b")
# .. and one that describes the part, whatever other words the cell has ('RES 10K 1W 1%' under Details)
_SPEC_HEADER = re.compile(r"\b(?:details?|spec\w*|param\w*|characteristics?|attributes?|ratings?)\b")
# the words a note asks for a rating with ('must be 50V', 'min. 50 V or higher')
_ASKING = frozenset("must should has have to be min minimum at least rated rating or higher more better above needs need required use only type part "
                    "volts volt voltage dc ac working wv vmin vmax watts watt power dielectric".split())


def _only_a_rating(cell, kind, note=False):
    """The cell holds a capacitor's voltage or dielectric, or a resistor's power, and nothing that says it is about something
    else than the part ('50V', 'X7R 10%', 'must be 50V'; not '3.3V rail'): a rating whatever its title (audit 2026-12-22, P2). A tolerance is
    one only in a note: '10%' may be a discount."""
    from . import stdparts as SP
    says = ratings_in(cell, "", kind)
    toks = [x.strip(".,<>=\u2265!") for x in SP._SPLIT.split(SP._GLUE_UNIT.sub("", str(cell)))]
    return bool((says.get("watts") if kind == "R" else says["volts"] or says["diel"]) or note and says["tol"]) and all(
        not x or SP._UNDERSTOOD.fullmatch(x) or x.lower() in _ASKING or re.fullmatch(r"(?i)\d+(?:[.,]\d+)?WV(?:DC)?", x) for x in toks)


def _volts_in_clear(text):
    """The text with its voltages written as '6.3V': 6V3 (not '50V10%' or '50V0603'), 50v, 16 volts, 50WV."""
    from .change_diff import unpack
    text = re.sub(r"(?i)(?<![a-z\d.,])(\d+)v(\d{1,3})(?![a-z\d%])", r"\1.\2V", unpack(text))
    return re.sub(r"(?i)(\d\s*k?)(?:v(?:olts?)?|w\.?v)(?=(?:dc|ac)?(?![a-z\d]))", r"\1V", text)


def ratings_in(text, header="", kind="C"):
    """{"volts": the lowest voltage, "tol": the widest tolerance in percent, "diel": the lowest ceramic class} a text
    names, each only when it names one ('10uF 6V3 X5R +-10%'), and for a resistor "watts", the lowest power; a bare number or
    letter under a Voltage / Tolerance / Power header is one."""
    from .bom_triage import _camel_header, _fold
    from .change_diff import electrical_facts
    text, head = re.sub("[\u00bc-\u00be\u2150-\u215e]", lambda m: " " + unicodedata.normalize("NFKC", m.group()), str(text or "")).strip(), str(header or "").lower()     # \u00bdW
    title = _fold(_camel_header(header))
    if kind == "R" and re.search(rf"(?<![a-z])(?:{_WATT_HEADER})(?![a-z])", title) and re.fullmatch(r"\d+(?:[.,]\d+)?(?: ?/ ?\d+)?", text):
        n = 0 if "/" in text else float(text.replace(",", "."))
        text += "mW" if re.search(r"(?<![a-z])mw(?![a-z])", head) or n >= 50 else "W" if n <= 3 or re.search(r"(?<![a-z])w(?:atts?)?(?![a-z])", head) else ""
    if re.fullmatch(r"[±+\-/ ]*\d+(?:[.,]\d+)?", text):
        n = float(re.sub(r"[^\d.]", "", text.replace(",", ".")))
        if re.search(rf"(?<![a-z])(?:{_VOLT_HEADER})", title):
            text += "V"
        elif re.search(r"(?<![a-z])tol", head):       # Excel stores 5% as 0.05; a resistor's 0.1, 0.25 and 0.5 are percents
            text = f"{n * 100 if 0 < n < 1 and '%' not in head and not (kind == 'R' and n in (0.1, 0.25, 0.5)) else n:g}%"
    text = _volts_in_clear(text)
    facts = electrical_facts(text)
    volts, tols = [v for v, u in facts if u == "V" and v > 0], [v for v, u in facts if u == "%" and v > 0]
    if re.search(r"\+\s*80\s*%?\s*[/,~]?\s*[-\u2212]\s*20", text):
        tols.append(80.0)
    if not tols and re.search(r"(?<![a-z])tol", head) and text.upper() in (TOL_R if kind == "R" else TOL_C):
        tols = [(TOL_R if kind == "R" else TOL_C)[text.upper()]]
    words = [SAME_DIELECTRIC.get(w, w) for w in re.findall(r"[A-Z0-9]+", text.upper())]
    named = [DIELECTRICS.index(w) for w in words if w in DIELECTRICS]
    out = {"volts": min(volts, default=None), "tol": max(tols, default=None), "diel": DIELECTRICS[min(named)] if named else None}
    if kind == "R":
        own = re.split(r"(?i)\b(?:for|f\u00fcr|pour|para|per)\b", text)[0]            # 'resistor for the 5W LED': the LED's
        said = [(float(a or 0), float(b.replace(",", ".")), 1e-3 if m else 1) for a, b, m in _WATTS.findall(own)]
        out["watts"] = min(((a / b if 0 < a <= 3 and a < b and b % 1 == 0 and unit == 1 else b) * unit for a, b, unit in said if b), default=None)   # (10/500mW: 10 ohm)
    return out


def _rating_cells(line, kind, supply=True):
    """[(which column, its header, text)] of the cells beside a BOM line's Value and description that say what the part has to stand: a column
    of ratings or details, and a cell that is a rating and nothing else. supply: with a rating's column that is the circuit's ('Supply voltage')."""
    from .bom_triage import _ALTERNATE_HEADER, _camel_header, _fold, admin_header, other_cells
    from .stdparts import _NOTE_HEADER
    cells = []
    for h, v in other_cells(line).items():
        head = _fold(_camel_header(h))
        rated = bool(_RATING_HEADER.search(head))
        if _ALTERNATE_HEADER.search(head) or not (rated and supply) and (_CIRCUIT_HEADER.search(head) or _ELSEWHERE_HEADER.search(head)):
            continue
        cells += [(f"the column {h!r}", h, c) for c in v.split(" | ") if rated or _SPEC_HEADER.search(head)
                  or (_NOTE_HEADER.search(head) or not admin_header(h)) and _only_a_rating(c, kind, bool(_NOTE_HEADER.search(head)))]
    return cells


def _title(header):
    """A column's title as the header patterns read it: 'RatedVoltage' -> 'rated voltage'."""
    from .bom_triage import _camel_header, _fold
    return _fold(_camel_header(header))


def ratings_beside(line, kind):
    """{"tolerance": "10%", "voltage": "16V", "dielectric": "X7R", "power": "0.25W"} of a resistor, capacitor or inductor by the columns beside its
    Value and description, '' where they say nothing; the strictest where two do. A part without a number is built from its line
    alone: 4u7 beside a Voltage of 16 V was released as a plain 4.7 uF (review 2026-12-23)."""
    asks = [ratings_in(cell, head, kind) for _, head, cell in _rating_cells(line, kind, supply=False)]
    volts, tols, watts, diel = ([a[k] for a in asks if a.get(k)] for k in ("volts", "tol", "watts", "diel"))
    return {"tolerance": f"{min(tols):g}%" if tols else "", "voltage": f"{max(volts):g}V" if volts else "",
            "dielectric": max(diel, key=DIELECTRICS.index, default=""), "power": f"{max(watts):g}W" if watts else ""}


# a rating that is asked for as a lowest or highest one, which a better part meets: '\u226516V', 'min. 25V', '16V or higher', 'X5R or better', 'max 5%'
_AT_LEAST = re.compile(r"(?i)[\u2265\u2264<>]|(?<![a-z])(?:min(?:imum|dest\w*)?|max(?:imum)?|at least|up to)(?![a-z])|(?<=[\dv%r])\s?\+(?!\s?/)|"
                       r"(?<![a-z])(?:or|and|oder|und|ou|o) (?:better|higher|more|greater|above|up|mehr|h\u00f6her|besser)")


def _own_volts(text, kind):
    """The voltages a description states as the ratings of a capacitor or resistor itself: ones such parts are sold for, beside nothing but words and
    figures of a plain part ('Ceramic 16V X7R', '10uF, 25V'), not the circuit's ('24V input bulk', '10V rail')."""
    from . import stdparts as SP
    plain = SP._PLAIN | SP._PLAIN_KIND.get(kind, set()) | _ASKING
    toks = [x for x in (t.strip(".,<>=\u2265\u2264!+") for t in SP._SPLIT.split(SP._GLUE_UNIT.sub("", _volts_in_clear(text)))) if x]
    volts = [re.fullmatch(r"(?i)(\d+(?:[.,]\d+)?)(k?)v(?:dc)?", x) for x in toks]
    known = [bool(m or x.lower() in plain or SP._UNDERSTOOD.fullmatch(x) or SP._SIZE_TOKEN.fullmatch(x)) for x, m in zip(toks, volts)]
    said = [(i, float(m.group(1).replace(",", ".")) * (1e3 if m.group(2) else 1)) for i, m in enumerate(volts) if m]
    return {v for i, v in said if v in SP._VOLTS and all(known[max(i - 1, 0):i + 2])}


# a title that says nothing but that the column is a rating of the part ('Rated Voltage', 'Power (W)'): not 'Test voltage', 'Voltage (applied)', 'Dissipation'
_OWN_TITLE = re.compile(r"(?:(?:volt(?:age|s)?|v|vdc|dc|(?:nenn)?spannung|tension\w*|tensao|pwr|power|wattage|watts?|m?w|(?:nenn)?leistung|puissance|potencia|potenza|tol|toll?er\w*|"
                        r"dielectric\w*|temp\w*|char\w*|coeff?\w*|tempco|tcc?|rat(?:ed|ing|ings)|nom(?:inal)?|max(?:imum)?|part|component|capacitor|resistor|of|the)(?: |$))+")


def _two_in_one(text, unit, own):
    """(a, b): two ratings of one kind that a text states apart, each with a word of its own ('16V ceramic 25V', '1/4W resistor 1/10W'); None for one
    rating, or for a list of allowed ones ('16V/25V', 'X5R or X7R'). own: the values that are the part's, not the circuit's."""
    figure = lambda m: (float(m[1]) / float(m[2]) if m[2] else float(m[1].replace(",", "."))) * (1e-3 if m[3] else 1)
    read = {"V": (r"(\d+(?:[.,]\d+)?)(k?)V", lambda m: float(m[1].replace(",", ".")) * (1e3 if m[2] else 1)), "W": (r"(\d+(?:[.,]\d+)?)(?:/(\d+))? ?(m?)W(?![a-z])", figure),
            "dielectric": ("|".join(sorted({*DIELECTRICS, *SAME_DIELECTRIC}, key=len, reverse=True)), lambda m: SAME_DIELECTRIC.get(m[0].upper(), m[0].upper()))}
    said = [(m, read[unit][1](m)) for m in re.finditer(rf"(?i)(?<![\w.,/])(?:{read[unit][0]})", text)] if unit in read else []
    said = [(m, v) for m, v in said if unit == "W" or v in own]
    for (m, a), (n, b) in zip(said, said[1:]):
        if a != b and not (unit == "W" and abs(a - b) < 0.05 * max(a, b)) and re.search(r"(?i)(?<![a-z])(?!(?:or|to|bis|oder|ou)(?![a-z]))[a-z]{2,}", text[m.end():n.start()]):
            return a, b
    return None


def two_ratings(line, kind):
    """The line of a resistor or capacitor without a part number states a rating twice and not the same one ("the BOM line says 16V in its description
    and 25V in the column 'Voltage' ..."): it is built from these words alone, and no one can tell which is meant (stress test 2026-12-23). A lowest
    or highest rating that the other one meets, a list of allowed ones and a voltage of the circuit are no contradiction. -> the sentence, or ''."""
    from . import stdparts as SP
    from .change_diff import electrical_facts
    said = {"V": [], "%": [], "W": [], "dielectric": []}
    show = lambda unit, values: " / ".join(sorted(v if unit == "dielectric" else f"{v:g}{unit}" for v in values))
    beside = [c for c in _rating_cells(line, kind, supply=False)
              if _OWN_TITLE.fullmatch(_title(c[1])) or (SP._NOTE_HEADER.search(_title(c[1])) or _SPEC_HEADER.search(_title(c[1]))) and _only_a_rating(c[2], kind)]
    for where, head, cell in (("its Value", "", line.get("value")), ("its description", "", line.get("description")), *beside):
        text = _volts_in_clear(str(cell or ""))
        one, facts = ratings_in(text, head, kind), electrical_facts(text)
        got = {"V": _own_volts(text, kind) if where == "its description" else ({v for v, u in facts if u == "V"} or {one["volts"]}) & SP._VOLTS,     # (no 3.3V)
               "%": {v for v, u in facts if u == "%" and v <= 20} or {one["tol"]} - {None}, "W": {one.get("watts")} - {None},
               "dielectric": {SAME_DIELECTRIC.get(v, v) for v, u in facts if u == "dielectric"}}
        for unit, values in got.items():
            if values:
                said[unit].append((where, values, bool(_AT_LEAST.search(text))))
            if values and not _AT_LEAST.search(text) and (two := _two_in_one(text, unit, values)):
                return (f"the BOM line says {show(unit, two[:1])} and {show(unit, two[1:])} in {where}: with no part number the part is not released as a "
                        "generic one; correct one of the two, or give its part number")
    better = {"V": lambda a, b: min(a) >= min(b), "W": lambda a, b: min(a) >= min(b), "%": lambda a, b: max(a) <= max(b),
              "dielectric": lambda a, b: min(map(DIELECTRICS.index, a)) >= min(map(DIELECTRICS.index, b))}
    for unit, each in said.items():
        for i, (where, a, low) in enumerate(each):
            for there, b, least in each[i + 1:]:
                if not a & b and not (unit == "W" and abs(min(a) - min(b)) < 0.05 * max(*a, *b)) and not (least and better[unit](a, b) or low and better[unit](b, a)):
                    return (f"the BOM line says {show(unit, a)} in {where} and {show(unit, b)} in {there}: with no part number the part is not released as a "
                            "generic one; correct one of the two, or give its part number")
    return ""


def worse_than_line(line, part, kind, who):
    """"Value '10uF 50V' asks for 50 V but <who> is 6.3 V ..." when a cell of a BOM line (Value, description, a column of
    ratings or details, a cell that is a rating and nothing else) asks for more than the part is: a higher voltage, a tighter tolerance, a
    more stable dielectric, more watts. part: {"volts", "tol", "diel", "watts"}, None where not known. A better part than the
    line asks for, or a cell that says nothing, is no clash (audit 2026-12-21, P2). -> the sentence, or ''."""
    from .stdparts import _TOL_OR_WATTS, _VOLTS
    value = str(line.get("value") or "")
    bare = re.fullmatch(r"\s*\d+(?:[.,]\d+)?\s*[pnuµμ]F?\s*[ /]\s*(\d+(?:[.,]\d+)?)\s*", value) if kind == "C" else None    # '10u 50'
    cells = [("Value", "", value + "V" if bare and float(bare.group(1).replace(",", ".")) in _VOLTS - _TOL_OR_WATTS else value),
             ("the description", "", line.get("description")), *_rating_cells(line, kind)]
    for where, head, cell in cells:
        ask, short = ratings_in(cell, head, kind), []
        if ask.get("watts") and part.get("watts") and part["watts"] < ask["watts"] * 0.98:       # (63 mW is 1/16 W)
            short.append((f"{ask['watts']:g} W", f"{part['watts']:g} W"))
        if ask["volts"] and part.get("volts") and part["volts"] < ask["volts"] * 0.999:
            short.append((f"{ask['volts']:g} V", f"{part['volts']:g} V"))
        if ask["tol"] and part.get("tol") and part["tol"] > ask["tol"] * 1.001:
            short.append((f"{ask['tol']:g}% tolerance", f"{part['tol']:g}%"))
        if ask["diel"] and part.get("diel") and DIELECTRICS.index(part["diel"]) < DIELECTRICS.index(ask["diel"]):
            short.append((ask["diel"], part["diel"]))
        if short:
            cell = value if where == "Value" else cell
            return (f"{where} {str(cell).strip()[:60]!r} asks for {' and '.join(a for a, _ in short)} but {who} is "
                    f"{' and '.join(b for _, b in short)}: the part is worse than the line asks for; fix the BOM line")
    return ""


# a package or mounting word a Value adds to a part's name ('XC6203-SOT-89-3', 'LM2596-SMD', 'TP4056-ESOP8')
_PACKAGE_TAIL = re.compile(r"(?i)[-./ ]+(?:SM[DT]|THT|[A-Z]{0,3}DIP|[A-Z]{0,2}SOP|SOIC|SO|SOT|SOD|SC|TO|[A-Z]{0,2}QF[NP]|[A-Z]?DFN|"
                           r"[A-Z]{0,2}BGA)(?:[- ]?\d+)*(?![A-Za-z\d])")


# a word for a kind of part with its count of pins or its volts, amperes or ohms: HDR26, RJ45, DB9, ZENER5V1, NTC10K (REG104 is a part of TI's)
_KIND_COUNT = re.compile(r"(?i)(?:hdr|header|conn?|connector|jst|jumper|pins?|term|terminal|sw|switch|btn|button|led|ldo|zener|zd|tvs|diode|fuse|ptc|ntc|"
                         r"mov|xtal|osc|relay)-?\d{1,3}(?:v\d{0,2}|[akmpf]|pin|pos|way|r[at]?)?|rj-?(?:9|1[0-4]|25|45|48)|d[abcde]-?(?:9|15|25|26|37|50)[mf]?")


def _part_code(text):
    """True for a cell that is one maker's part number by its shape: one word of letters and digits, no underscore
    (KiCad's and EAGLE's names have them), with a piece that mixes both and is no value, rating, package or kind of part."""
    from . import bom_triage as T
    text = str(text or "").strip()
    if _KIND_COUNT.fullmatch(text) or not re.fullmatch(r"[A-Za-z0-9][-A-Za-z0-9./+#,()]{3,}", text) or T.KICAD_GENERIC.fullmatch(text) or T._spec_token(text) \
            or T._package_word(text) or T.parse_value(text) is not None:
        return False
    value = T._VALUE_ONLY.match(text)                             # '10uF25V', '4R7M-0630'; but 74HC14 is no 74 henry
    if value and not re.match(r"(?!(?i:hz|ohm)|[A-Za-z]+\d{4}(?![A-Za-z\d]))[A-Za-z]{1,3}\d{2}", text[value.end():]):
        return False
    mixed = lambda t: (n := len(re.findall(r"\d", t))) >= 2 and len(re.findall(r"[A-Za-z]", t)) >= (1 if n > 2 else 2)
    return any(mixed(t) and not T._spec_token(t) and not re.match(r"(?i)\d+x\d", t)       # SS34, 2N7002, B140
               for t in re.split(r"[-/+#,()]+", _PACKAGE_TAIL.sub("", text)))


def two_parts(value, mpn):
    """True when the Value and the part number cell each hold a part number and they are two parts (audit 2026-12-21,
    P1b: AO3400A with the Value SI2318CDS, AMS1117-3.3 with AMS1117-5.0). One part: one in the other
    (74HC595 / SN74HC595DR), KiCad's x for any letters (STM32F407VETx), or every piece of one in the other in its order
    (LM1117-3.3 / LM1117IMPX-3.3/NOPB); a package word or a plain word of three letters or more says nothing."""
    return _part_code(value) and _part_code(mpn) and not re.fullmatch(r"(?i)C\d+", str(mpn).strip()) and _apart(value, mpn)


def _apart(value, mpn):                                       # (two_parts of two texts known to be part numbers)
    value, mpn = (re.sub(r"^NCV(?=\d)", "NCP", str(s).strip()) for s in (value, mpn))         # (onsemi's NCV is its NCP for cars)
    flat = lambda s: re.sub(r"[^A-Z0-9]", "", str(s).upper())
    a, b = _PACKAGE_TAIL.sub("", str(value).strip()), re.sub(r"^\d{2,3}-(?=.{6})", "", str(mpn).strip())     # Mouser's 603-...
    bare = lambda s: flat(re.sub(r"\([^()]*\)", "", str(s)))                      # XT30PB(2+2)-M / XT30(2+2)PB-M.G.B
    if any(f(a) in f(mpn) or f(b) in f(value) for f in (flat, bare)):
        return False
    if "x" in a and re.search("".join("[A-Z0-9]{0,4}" if c == "x" and i else re.escape(c.upper())
                                      for i, c in enumerate(re.sub(r"[^A-Za-z0-9]", "", a))), flat(b)):
        return False

    def in_order(p, q):
        fixed = re.search(r"-\d(?:\d|\.\d+)?(?:[Vv]\d?)?(?![\dA-Za-z])", q)
        q, at = flat(q), 0
        for t in re.split(r"[^A-Za-z0-9.]+", p):
            t = re.sub(r"(?i)^(\d+)v(\d+)$", r"\1.\2", t)                        # 3V3 is 3.3
            t = flat(re.sub(r"(?i)^(\d+(?:\.\d+)?)(?:v|[kmg]?hz)$", r"\1", t))
            if t.isalpha() and len(t) >= 3 and t not in q and not (t == "ADJ" and fixed):
                continue                             # (ADJ beside -3.3 / -12 is a regulator of another output)
            k = q.find(t, at)
            if k < 0:
                return False
            at = k + len(t)
        return True
    return not in_order(a, b) and not in_order(b, a)


_TYPE = re.compile(r"(1N|2N|[A-Z]{1,6})(\d{4,5})(?!\d)")
# a maker's code for the reel, tape or tube at the end of a part number, behind the part's whole name: Diodes' '-7-F' / '-13-F',
# Nexperia's ',215' / ',235', onsemi's 'T1G' / 'T3G', Vishay's '-E3/61T' / '-E3/5AT', ADI's '-REEL7' / '-R2' / '-RL7'
_REEL = [re.compile(rx) for rx in (r"-(?:7|13)(?=(?:-F)?$)", r",\d{3}$", r"(?<=[A-Z\d])T[1-4](?=G$)", r"(?<=-[EM]3)/\w{2,3}$",
                                   r"(?<=-HE3)/\w{2,3}$", r"-(?:REEL7?|RL7?|R2|R5|R7)$")]


def part_relation(a, b):
    """How two part numbers that two_parts tells apart stand to each other: 'same' part (both codes read as one value,
    size and kind and b is no worse; 'R10K' for a 10k; TI's reel letter R / T, another reel code (_REEL); a 1N / 2N number after a maker's own letters:
    2N3904 / MMBT3904), 'similar' (the same digits and output voltage after other maker letters: LM7805 / L7805CV),
    'ending' (one type number, another ending: MMBT3904-7-F / MMBT3904LT1G) or 'other'."""
    a, b = str(a or "").strip().upper(), str(b or "").strip().upper()
    if any(rx.search(a) and rx.search(b) and rx.sub("", a) == rx.sub("", b) for rx in _REEL):
        return "same"
    x, y = decode(a), decode(b)
    if x and y:
        rank = lambda d: DIELECTRICS.index(d["diel"]) if d.get("diel") else None
        worse = any(p is not None and q is not None and p > q for p, q in (
            (x.get("volts"), y.get("volts")), (y.get("tol"), x.get("tol")), (rank(x), rank(y))))
        return "same" if says(a) == says(b) and not worse else "other"
    value = re.fullmatch(r"([RC])(\d.*)", a)
    if value and y and y["kind"][0] == value[1]:
        reads = value_reads(value[2], "Resistors" if value[1] == "R" else "Capacitors")
        return "same" if any(_near(v, y["value"]) for v in reads) else "other"
    if a[:-1] == b[:-1] and {a[-1:], b[-1:]} == {"R", "T"}:
        return "same"
    m, n = _TYPE.match(a), _TYPE.match(b)
    if m and n and m[1] != n[1] and m[2] == n[2] and {m[1], n[1]} & {"1N", "2N"}:
        return "other" if {m[1], n[1]} & {"CD", "HEF", "HCF", "TC", "MC"} else "same"            # 1N4001, but CD4001
    volts = []
    for t, k in ((a, m), (b, n)):                              # '-3.3', '-5.0', 'ST33T3'; not the reel '-7', '-13-F'
        v = re.search(r"(?:-(\d)[.V]?(\d?)|[A-Z](\d)[.V]?(\d))V?(?!\d)", re.sub(r"-(?:7|13)(?:-F)?$", "", t[k.end() if k else 0:]))
        volts.append((v[1] or v[3]) + (v[2] or v[4] or "0") if v and k else "")
    if volts[0] != volts[1]:
        return "other"
    if m and n and m[1] != n[1] and m[2] == n[2]:
        return "similar"
    k = next((i for i, (c, d) in enumerate(zip(a, b)) if c != d), min(len(a), len(b)))
    p, q = a[k:], b[k:]
    if len(re.findall(r"\d", a[:k])) >= 3 and max(len(p), len(q)) > 1 and p[-2:] != q[-2:] and not (
            p[:1].isdigit() and q[:1].isdigit() or a[k - 1].isdigit() and (p[:1].isdigit() or q[:1].isdigit())):
        return "ending"
    return "other"


def listing_differs(line, listed, package=""):
    """How the part an LCSC number is listed as stands to its BOM line's part number (audit 2026-12-21, P5: a 2N7002 with
    an LM358's LCSC number was released): 'other' part, only 'similar', or '' (one part, another maker's or reel's ending, or no part
    number on the line). A number that only looks alike is another part when its package is not the line's land. A
    Value alone is often a loose name, so it is another part only when both start with a type number and the digits differ."""
    from . import bom_triage as T, providers as P
    from .altium_export import lands_differ
    mpn = str(line.get("mpn") or "").strip()
    own = mpn or next(iter(T.part_numbers(line)), "")
    number = r"(?=(?:\D*\d){3})[A-Za-z0-9][-A-Za-z0-9./+#,()]{5,}" if mpn else r"(?:1N|2N|[A-Z]{1,6})\d{3,5}(?!\d)\S*"
    if not listed or re.fullmatch(r"(?i)C\d+", own) or not (_part_code(own) or re.fullmatch(number, own)) or not _apart(own, listed):
        return ""
    how = part_relation(own, listed)
    if how != "other" and lands_differ(P.bom_land(line), package):
        how = "other"
    if how == "other" and not mpn:
        digits = [t and t[1] for t in (re.match(r"(?:1N|2N|[A-Z]{1,6})(\d{3,5})(?!\d)", t.upper()) for t in (own, listed))]
        how = "other" if all(digits) and digits[0] != digits[1] else "similar"
    return {"same": "", "ending": "similar"}.get(how, how)


def says(mpn):
    """What the maker's code says a part number is, in words ('10kΩ 0603 resistor'); '' when no code reads it."""
    d = decode(mpn)
    kind = d and {"R": "resistor", "C": "ceramic capacitor", "CP": "tantalum capacitor"}[d["kind"]]
    return f"{value_text(d)} {d['size'] or d['case']} {kind}" if d else ""


def _two_types(a, b, choice=False):
    """Whether two numbers that part_relation calls 'other' are two parts ("two"), one part in another grade or packing
    ("one": LM358ADR / LM358DR, BAV99LT1G / BAV99-7-F, BC847B / BC847C) or not known (""). Two: one maker's series with another
    type number, output voltage or value (MMBT3904 / MMBT3906, AMS1117-3.3 / -5.0) or another letter right behind it (BAT54S /
    BAT54C), or two transistors or TVS diodes of another polarity (2N7002 / BSS84). A number of another maker's own series
    (AO3400A / SI2302, SS34 / B340A) can be its second source."""
    from . import stdparts as SP
    from .package_text import _forms
    a, b = str(a).strip().upper(), str(b).strip().upper()
    m, n = (re.match(r"(\d{0,2}[A-Z]+)(\d+)([A-Z]*)", t) for t in (a, b))
    kind = [next((what[0] for rx, _, what in SP.FAMILY if re.match(rx, t)), "") for t in (a, b)]
    if _forms(a) & _forms(b):
        return "one"
    if m and n and {m[2], n[2]} & {*METRIC_SIZE, *METRIC_SIZE.values()}:       # RC0603FR-0710KL / CRG0603F10K: a chip's size,
        return ""                                                              # no type number
    if all(kind) and kind[0] != kind[1] or SP.tvs_bidirectional(a) != SP.tvs_bidirectional(b):
        return "two"
    if not m or not n or m[1] != n[1]:                           # another maker's letters: AMS1117-3.3 / LM1117-5.0 are two
        volts = bool(_TYPE.match(a) and _TYPE.match(b) and m[2] == n[2]) or kind == ["REG", "REG"]
        longer = m and n and not choice and m[2] != n[2] and len(m[2]) == len(n[2]) and min(len(m[1]), len(n[1])) > 1 \
            and (m[1].endswith(n[1]) or n[1].endswith(m[1]))     # a maker's letters before the type's own: MMSS8550 / SS8050
        return "two" if volts or longer else "one" if kind[0] and kind[0] == kind[1] else ""
    if choice and kind[0] == kind[1] and kind[0] in ("NPN", "PNP", "NMOS", "PMOS"):       # 'MMBT2222A or MMBT3904'
        return "one"
    k = next((i for i, (c, d) in enumerate(zip(a, b)) if c != d), min(len(a), len(b)))
    if a[k:k + 1].isdigit() and b[k:k + 1].isdigit():
        return "two"
    ends = m[3].endswith(n[3]) or n[3].endswith(m[3])            # (a letter more, or none: a grade)
    return "two" if m[2] == n[2] and not ends and m[3][0] != n[3][0] and not kind[0] else "one" if m[2] == n[2] and kind[0] else ""


def listed_parts(numbers, places=0, choice=False):
    """Why the part numbers of one cell are no alternates of one part ('RC0603FR-0710KL is a 10kΩ 0603 resistor,
    RC0603FR-07100RL a 100Ω 0603 resistor'; 'MMBT3904 and MMBT3906 are two parts'), or '' when all that the maker codes read
    agree in kind, value and size and no two others are two parts (_two_types). places: how many designators the line has,
    where its cell is a list and no choice: as many numbers as places can be one for each (audit 2026-12-21, BOM-4: the
    first of a list was released for every designator of the line)."""
    read = {n: t for n in numbers if (t := says(n))}
    if len(set(read.values())) > 1:
        return ", ".join(f"{n} is a {t}" for n, t in read.items())
    for i, a in enumerate(numbers):
        if b := next((b for b in numbers[i + 1:] if _one_or_two(a, b)), ""):
            return f"{a} and {b} are two parts"
        for b in (b for b in numbers[i + 1:] if two_parts(a, b) and part_relation(a, b) == "other"):
            how = "one" if a in read and b in read else _two_types(a, b, choice)
            if how == "two" or not how and places == len(numbers) and not read:
                return f"{a} and {b} are two parts"
    return ""


def _hold(ln, text):
    ln["bom_hold"] = f"{ln['bom_hold']}; {text}" if ln.get("bom_hold") else text


def _near(a, b):
    return abs(a - b) <= 1e-6 * max(abs(a), abs(b), 1e-15)


def value_reads(text, cat):
    """Every value (ohm, farad, henry) a cell can mean on a line of category cat, [] when it names none: the shared
    reader's (librarian.passive_value), else the spellings it skips -- BOM capitals ('100N'), '22r', '22E 1%', '4E7',
    '20mR', '75B' (an ohm sign lost in an encoding), and a bare number, which on a resistor is ohms or the 3 / 4 digit
    code ('103'; not '470', which is 470 ohm) and on a capacitor uF, pF or the 3 digit code ('0.1', '22', '104')."""
    from .librarian import passive_value
    text = str(text or "").strip()
    for t in (text,) if cat == "Resistors" else (text, text.lower()):
        v = passive_value(t, cat)
        if v is not None:
            return [v]
    if cat == "Capacitors" and re.fullmatch(r"\d+(?:[.,]\d+)?", text):
        n, code = float(text.replace(",", ".")), _eia(text, low_mult=True) if re.fullmatch(r"\d{3}", text) else None
        return [n * 1e-6, n * 1e-12] + ([code * 1e-12] if code is not None else [])
    if cat in ("Resistors", "Capacitors"):            # 'CAP CER 0.1UF 50V X7R 0805', 'R_10K_0603': the value among its words
        from .stdparts import stated_value
        said = stated_value(text, cat[0])
        if said:
            return [passive_value(said, cat)]
    if cat != "Resistors" or not re.match(r"\d", text):
        return []
    reads = []                                        # '47,5' is 47.5 ohm, '47,5%' and '47,0603' are 47 ohm
    first = re.split(r"[\s;]+|(?<!\d),|,(?!\d)|,(?=\d{4}|\d+(?:[./]\d+)?\s*(?:%|m?W|k?V|ppm))", text)[0]
    for core in dict.fromkeys((re.sub(r"(?<=\d)\s+(?=[A-Za-zΩ])", "", text), first, text)):
        core = re.sub(r"(?i)(?<=[\dkm])\s*(?:r|e|b|f|j|g|d|ohms?|Ω|\?)$", "", core)            # whole, or before a '1%'
        core = re.sub(r"(?i)^(\d+)[er](\d+)$", r"\1.\2", core)                                # '4E7', '4r7': 4.7 ohm
        reads.append(passive_value(core, cat))
        if re.fullmatch(r"\d+(?:[.,]\d+)?", core):
            reads += [float(core.replace(",", ".")), _eia(core) if re.fullmatch(r"\d{2,3}[1-9]", core) else None]     # (470: ohms)
        elif re.fullmatch(r"\d+[kKM]\d+", core):                                              # '2k49'
            reads.append(passive_value(core.lower().replace("m", "M"), cat))
        elif re.fullmatch(r"\d+(?:\.\d+)?m", core):                                           # '100mR': 0.1 ohm
            return [float(core[:-1]) / 1000]
    return [x for x in dict.fromkeys(reads) if x is not None]


_CHIP = "|".join(["01005", "2220", "2520", *sorted({*METRIC_SIZE, *METRIC_SIZE.values()} - {"01005"})])
# how a value stands in a part number, by the kind of part: the letter in the place of the decimal point and what it counts in
# (one letter, two makers: 10M is 10 megohm or, on a shunt, 10 milliohm), and what bare digits with a power of ten count in
_CODES = {"Resistors": ({"R": (1,), "K": (1e3,), "M": (1e6, 1e-3), "L": (1e-3,)}, (1,)),
          "Capacitors": ({"R": (1e-12, 1e-6), "N": (1e-9,), "U": (1e-6,), "P": (1e-12,)}, (1e-12, 1e-6)),
          "Inductors": ({"R": (1e-6,), "N": (1e-9,), "U": (1e-6,)}, (1e-6, 1e-9)),
          "Beads": ({}, (1,))}


def _code_reads(text, i, cat):
    """Every value (ohm, farad, henry) the code that begins at text[i] can mean on a part of that kind; [] for no code."""
    (marks, plain), out = _CODES[cat], []
    m = marks and re.match(rf"(?=\D?\d)(\d{{0,4}}(?:\.\d+)?)([{''.join(marks)}])(\d{{0,4}})(K?)", text[i:])
    if m:                                                                # 4R7, R47, 10K0, 5.1K, 5L000; 2R2K, typed for 2K2
        n = float(m[1]) if "." in m[1] else float(f"{m[1] or 0}.{m[3] or 0}")
        out += [n * u for u in marks[m[2]]] + ([n * 1e3] if m[4] and m[2] == "R" and cat == "Resistors" else [])
    run = re.search(r"\d*$", text[:i])[0] + re.match(r"\d*", text[i:])[0]
    tail = cat == "Resistors" and re.search(r"[#\d]\W*R\d*$|\d[A-Z]*R\d*$", text[:i])     # (the 0100 of R0100: decimals)
    for k in (3, 4) if cat == "Resistors" else (3,):                     # 103, 1002 (whose 100 is no code of its own)
        code = text[i:i + k]
        if re.fullmatch(rf"\d{{{k}}}", code) and (code[0] != "0" or not text[i - 1:i].isdigit()) and not (tail and code[0] == "0") and not (
                k == 3 and len(run) == 4 and cat == "Resistors"):
            v = _eia(code, low_mult=True)
            out += [v * u for u in plain] if v is not None else []
            out += [float(code) * 1e-6] if cat == "Capacitors" and code[2] == "0" else []        # a can's 470: 470 uF
    low = cat == "Resistors" and re.match(r"(\d{3})([JKL])", text[i:])     # UNI-ROYAL's 100K: 1 ohm
    return [v for v in out + ([int(low[1]) * {"J": 0.1, "K": 0.01, "L": 0.001}[low[2]]] if low else []) if v]


def code_values(mpn, cat):
    """(the value code that stands in a part number, what it can mean, every value any place in the number can mean), each read
    each way makers of that kind write one: '100' on a coil is 10 uH, or 10 nH where the maker counts nH; '103' 10 mH or 10
    uH; '100' on a can 10 or 100 uF. ('', [], []) when none stands there marked off by a sign or a tolerance letter (Wuerth's
    885012206071). A chip size and the first number of a series name (SRN4018-100M) are no value."""
    text = re.sub(r"\s.*", "", re.sub(r"^\D*[:\s]\s*(?=\S*\d)", "", str(mpn or "").strip().upper()))
    if re.fullmatch(r"C?[\d.]+", text):                                  # a catalogue number, an LCSC number
        return "", [], []
    mark, ohm = "".join(_CODES[cat][0]) or "~", cat == "Resistors"
    text = re.sub(rf"^(\D*)(?:{_CHIP}){'' if ohm else '(?:[0-3][0-9](?![0-9R]))?'}", r"\1#", text)      # (a coil's 201610: its body)
    text = text if "#" in text else re.sub(rf"^(\D*)\d{{4,}}(?![\d{mark}])", r"\1#", text)
    text = re.sub(r"(?<=T)(?:26|52)[AR]?(?=\d)", "#", text)              # KOA's MF1/4CT52R1002F: on 52 mm tape
    rest = re.sub(r"^[^\d#]*\d+", lambda m: "#" * len(m[0]), text)       # (the first number may be a code, but does not show one)
    # a marked code (at most 4 digits, but 0R0100), bare digits, R47; at the very end only R010: '-R52', 'FR500' name a reel
    forms = (rf"(?<![\dXYZ.])(?!0\d)(?=0|[\d.{mark}]{{2,5}}(?![\d{mark}]))\d{{1,3}}(?:\.\d+)?[{mark}]\d{{0,{4 if ohm else 2}}}",
             r"(?<![\dR])\d{3,4}" if ohm else r"(?<!\d)\d{3}", rf"[{mark}](?:\d{{2,4}}(?!$)" + (r"|0\d{2,3})" if ohm else ")"))
    behind = {"Beads": "AR", "Resistors": "E", "Inductors": "L"}.get(cat, "") + "BCDFGHJKMNSTVY"                    # (a tolerance or packing letter)
    shown = next((m for f in forms for m in re.finditer(rf"(?:{f})(?=[{behind}]|X(?!\dR)|[^A-Z\d]|$)", rest) if _code_reads(text, m.start(), cat)), None)
    if not shown:
        return "", [], []
    return shown[0], _code_reads(text, shown.start(), cat), [v for i in range(len(text)) for v in _code_reads(text, i, cat)]


# coils below 100 nH whose plain code counts nH: Coilcraft's chips (0805CS-100XJBC: 10 nH), EPCOS (B82496C3689J: 6.8 nH)
_COUNTS_NH = re.compile(r"(?i)\d{4}[A-Z]{2}-|B82")


def code_clash(mpn, value, cat):
    """Why the Value of a resistor, capacitor, coil or bead is not the part number's, for a number no rule reads: a value code
    stands in it and none of its readings is the Value ('Value 47uH but the part number SRN4018-100M says 100 ...'). '' when one is,
    when no code stands there, or when the Value names no value. (A bead of a known series: words_clash.)"""
    from . import rules as RU, stdparts as SP
    value = str(value or "").strip()
    reads = value_reads(value, cat) if cat != "Inductors" or not SP.is_ferrite(mpn=mpn) else []
    if cat == "Inductors" and not reads and re.search(r"(?i)\d\s*(?:[rk]|ohms?|Ω)(?![a-z])", value):       # a bead's '120R@100MHz'
        cat, reads = "Beads", value_reads(re.split(r"[@/\s-]", value)[0], "Resistors")
    code, means, every = code_values(mpn, cat) if any(reads) and not SP.is_ferrite(mpn=mpn) else ("", [], [])
    if cat == "Inductors" and re.fullmatch(r"\d{3}", code) and not _COUNTS_NH.match(mpn.strip()):   # (10 nH is written 10N; a 100 is 10 uH)
        means, every = ([v for v in some if v >= 1e-7] for some in (means, every))
    if not code or any(abs(r - v) <= 0.02 * max(r, v) for r in reads for v in every):
        return ""
    said = [RU.fmt_number(v, "Resistors" if cat == "Beads" else cat, "si_unit") + ("Ω" if cat in ("Beads", "Resistors") else "")
            for v in means if v == means[0] or v < 0.02 or cat == "Resistors"][:2]                    # (the 0.1 F a 104 is on a supercap: unsaid)
    return (f"Value {value} but the part number {mpn} says {code}, which is {' or '.join(dict.fromkeys(said))}: one of the two is "
            "wrong; fix the BOM line")


_PART_PLACE = re.compile(r"(?i)(?:R|C|L|FB|D|LED|Q|T|TR|U|IC)_?\d")    # a designator that says what stands there (no J, JP, TP)


def _on_kind(kind, designator):
    """(the designators of a cell, True when every one is a place for that kind: R1, R_AUX1, AUX_R1 for "R")."""
    toks = [t for t in re.split(r"[\s,;/|]+", str(designator or "")) if re.search(r"[A-Za-z]", t)]
    ours = lambda t: any(c.upper() in KIND_PREFIX[kind] for c in          # R1; R_AUX1 (leading R); AUX_R1
                         re.findall(r"^[A-Za-z]+(?=\d|_)|(?<![A-Za-z])[A-Za-z]+(?=\d)", t))   # (the R before the 1)
    return toks, all(ours(t) for t in toks)


# letters that only begin like a resistor's or a capacitor's: RN1 a network, RV1 / RT1 / RP1 a part whose number has other codes, CN1 a plug
_NO_R_OR_C = re.compile(r"(?i)R(?:N|V|TH?|P|POT|LY?|Y|F|LED)|C(?:N|ONN?|R|B|T|MC?)")


def _may_be(kind, designator):
    """_on_kind for a line whose part number says the kind already: CIN1 and RSENSE1 are places for it too, so is a C? with no number
    yet, and a word beside the designators says nothing ('C7 to C9')."""
    toks, ours = _on_kind(kind, designator)
    refs = [(t, re.match(r"[A-Za-z]+", t)[0]) for t in toks if re.match(r"[A-Za-z]+[\d_?*]", t)]
    return toks, ours or bool(refs) and all(_on_kind(kind, t)[1] or c[0].upper() == KIND_PREFIX[kind][0] and not _NO_R_OR_C.fullmatch(c)
                                            for t, c in refs)


def bead_clash(line):
    """Why a line with a ferrite bead's part number (its series: stdparts.is_ferrite), a coil's, a fuse's or an LED's
    (stdparts.mpn_size) is not that part: every designator is a resistor's or a capacitor's (1 ohm on R1 with Littelfuse's
    0467001.NR), or a bead's Value, or with none its description, is an inductance. '' for the part's own line (600R@100MHz on
    FB1 or L1), and for any other part number (audit 2026-12-21, P4: 10u with TDK's MPZ1005S300CT000, a 30 ohm bead)."""
    from . import stdparts as SP
    from .altium_export import description_values
    from .librarian import passive_value
    mpn, value, desc = (str(line.get(k) or "").strip() for k in ("mpn", "value", "description"))
    bead = bool(mpn) and SP.is_ferrite(mpn=mpn)
    kind = "a ferrite bead's" if bead else {"L": "an inductor's", "F": "a fuse's", "LED": "an LED's"}.get(
        SP.mpn_size(mpn, line.get("manufacturer"))[0] or SP.COIL_MPN.match(SP._norm(mpn)) and "L")
    if not kind:
        return ""
    says = f"the part number {mpn} is {kind} by its series: one of the two is wrong; fix the BOM line"
    if bead and value and passive_value(value, "Inductors") is not None:
        return f"Value {value} is an inductance but {says}"
    if bead and not value and any(c == "Inductors" for c, _ in description_values(desc, "Inductors")):
        return f"the description {desc[:60]!r} is an inductance but {says}"
    for letter, what in (("R", "resistor"), ("C", "capacitor")):
        toks, ours = _on_kind(letter, line.get("designator"))
        if toks and ours:
            return f"{toks[0]} is a {what} but {says}"
    return ""


def made_of_clash(line):
    """Why a capacitor's or coil's line calls it another kind than the series of its number is (stress test 2026-12-23: the word won, so
    a Murata GRM with '4.7uF tant' came out with a polarized capacitor's symbol): tantalum, electrolytic or film words or a polarized
    capacitor's footprint on a ceramic's number, a ceramic's words on a tantalum's, a bead's on a coil's. A cell that names the number's own kind
    too is right ('X7R, replaces the tantalum', '4.7uH Ferrite Bead Inductor'), and a symbol is often a stand-in. '' otherwise."""
    from . import stdparts as SP
    from .altium_export import description_values
    from .bom_triage import said_cells
    mpn, land = (str(line.get(k) or "").strip() for k in ("mpn", "footprint"))
    if not mpn:
        return ""
    kind = SP.mpn_size(mpn, line.get("manufacturer"))[0] or (decode(mpn) or {}).get("kind")
    if not kind and SP.POLAR_CAP.match(SP._norm(mpn)) and all(_on_kind("C", line.get("designator"))):
        kind = "CP"
    elif not kind and SP.COIL_MPN.match(SP._norm(mpn)):
        kind = "L"
    ceramic, polar = SP.CERAMIC_WORD.search, lambda t: SP.polar_word(t) or SP.FILM_WORD.search(t)
    henry = lambda t: any(c == "Inductors" for c, _ in description_values(t, "Inductors"))
    is_, other, own = {"C": ("a ceramic capacitor", polar, ceramic), "CP": ("a polarized capacitor", ceramic, SP.polar_word),
                       "L": ("an inductor", SP.BEAD_WORD.search, henry)}.get(kind if kind != "L" or not SP.is_ferrite(mpn=mpn) else "", ("", None, None))
    if not is_:
        return ""
    cells = [("Value", line.get("value")), ("the description", line.get("description"))]
    cells += [("the line", t) for t in said_cells(dict(line, footprint="", libref=""), admin=False)]
    said = next((f"{where} {str(t).strip()[:60]!r}" for where, t in cells if t and other(str(t)) and not own(str(t))), "")
    if not said and kind == "C" and SP.polar_size_prefix(land):
        said = f"the footprint {land.split(':')[-1]} is a polarized capacitor's"
    return f"{said} but the part number {mpn} is {is_} by its series: one of the two is wrong; fix the BOM line" if said else ""


# where a thermistor's resistance at 25 °C stands in its number (103: 10k): Murata NCP / NCU / NXFT, TDK NTCG, EPCOS B57,
# Panasonic ERTJ, Vishay NTCS / NTCLE, Sunlord SDNT, Semitec 103AT-2 (stdparts.SENSOR_MPN knows the series, not the value)
_THERMISTOR = re.compile(r"(?:N(?:C[PU]|XFT)\d\d[A-Z]{2}|NTCGS?\d{3}[A-Z]{2}|B57\d{3}[A-Z]\d|ERT-?J[01Z][A-Z]{2}|NTCS\d{4}E\d|NTCLE\d{3}E\d|"
                         r"SDNT\d{4}X)(\d{3})[A-Z]|(\d{3})[AGJ]T-\d")
_LIKE = re.compile(r"(?i)replac|instead|compat|equiv|alternat|similar|sibling|substitut|complement|second source|\b(?:like|for|or|vs|not|to|of|than|"
                   r"was|old|ex|and|with)\b")


# the voltage a regulator's or Zener's number says in clear (AMS1117-3.3, AP2112K-3.3TRG1, BZT52C3V3-7-F), and those a Value names
# ('LDO 3.3V 1A', '1117-5.0', 'ZENER5V1')
_SAYS_VOLTS = re.compile(r"-(\d{1,2}\.\d)(?!\d)|(?<!\d)(\d{1,2}V\d)(?!\d)")
_NO_OUTPUT = re.compile(r"(?i)[\d.]+ ?V? ?(?:to|-|\u2013|~|\.\.+) ?[\d.]+ ?V(?:DC)?\b|[\d.]+ ?V(?:DC)? (?:(?:[a-z]+ ){1,3}(?=in(?:put)?\b))?(?:drop|in|max|min|ref)\w*|"      # a range, an input, a
                        r"\b(?:(?<!low )(?<!low-)drop\w*|v?in(?:put)?|max\w*|min\w*|v?ref\w*)(?: voltage| of|:| =)* ?[\d.]+ ?V")                      # dropout, a reference
_VOLTS_NAMED = re.compile(r"(?i)(?<![\d.])(\d{1,2}(?:\.\d+)?)\s?V(?:DC)?(?![a-z\d])|(?<![\d.])(\d{1,2})V(\d)(?!\d)|(?<=[a-z\d])-(\d{1,2}\.\d)(?![\d.])")


# a Zener's whole volts behind its type (BZT52C12, BZV55-B10, BZX84C15VLYFHT116, MM3Z16VT1G, ZMM18), and the two JEDEC series, whose
# numbers only count the voltages (1N4733A, MMSZ5231B; checked against onsemi's 1N5221B sheet, the 1N5221B-5281B sheet Mouser keeps and
# a 1N4728A sheet)
_ZENER = re.compile(r"(?:S?Z)?(?:BZ[DGMTVX]\d{2,3}[A-Z]?-?[ABC]|ZMM55-?[ABC]|ZM[MDY](?!55)|ZP[DY]|ZY|MM[135]Z|MMSZ|[PTU]DZ[SV]?|SMAZ|TZM[BC])"
                    r"(\d{1,3}(?:\.\d)?)(?!\.?\d|V\d)")
_JEDEC = re.compile(r"(?:S?Z)?(?:1N|LL|DL|ZMM?|MM[SB]Z|TZM)(47|52)(\d\d)(?!\d)")
_JEDEC_VOLTS = {"47": (28, "3.3 3.6 3.9 4.3 4.7 5.1 5.6 6.2 6.8 7.5 8.2 9.1 10 11 12 13 15 16 18 20 22 24 27 30 33 36 39 43 47 51 56 62 68 75 82 91 100".split()),
                "52": (21, "2.4 2.5 2.7 2.8 3 3.3 3.6 3.9 4.3 4.7 5.1 5.6 6 6.2 6.8 7.5 8.2 8.7 9.1 10 11 12 13 14 15 16 17 18 19 20 22 24 25 27 28 30 33 "
                           "36 39 43 47 51 56 60 62 68 75 82 87 91 100".split())}
_IS_ZENER = re.compile(r"(?:S?Z)?(?:BZ[DGMTVX]\d|ZM[MDY]|ZP[DY]|ZY\d|MM[135]Z|MM[SB]Z|[PTU]DZ|TZM|SMAZ|(?:1N|LL|DL)(?:47|52)\d\d(?!\d))")
# the volts right beside the word in a description; its test points and leakage are others ('ZENER 12V 500MW', '15V Zener')
_ZENER_SAID = re.compile(r"(?i)zener\W{0,3}(?:(?:diode|voltage)\w*\W{0,3})?(\d{1,3}(?:\.\d+)?)\s?V(\d?)(?![a-z\d])|(?<![\d.])(\d{1,3}(?:\.\d+)?)\s?V(\d?)\W{0,3}zener")


# a rectifier's number says its amperes and volts: SS34 / B340A / SB360 (3 A), 1N5819, 1N4007 / M7, S1M / US1J / ES2D. onsemi's MBR gives
# the volts alone in clear (MBR745 is 7.5 A, MBRS2040 2 A). A B250C1500 is a bridge for 250 V, an M1F70 no M1
_RECTIFIER = re.compile(r"(?:S[SK](?P<ss>\d)(?P<tens>[1-9]\d?)|(?:SB|B)(?P<amps>05|10|20|[1-8])(?P<volts>[2-9]0|45|1[05]0|200)(?!C\d)"
                        r"|MBRS?\d{1,2}?(?P<mbr>[2-9][05]|1[05]0|2[05]0)|1N58(?P<schottky>17|18|19|20|21|22)|(?:1N400(?=\d)|M(?=\d(?:[^A-Z]|$)))(?P<std>[1-7])"
                        r"|(?:S|US|RS|ES)(?P<fast>[1235])(?P<letter>[ABDGJKM]))(?!\d)")
_STD_VOLTS = (50, 100, 200, 400, 600, 800, 1000)
_VOLTS_ASKED = re.compile(r"(?i)(?<![\w.,/-])(\d{1,4}(?:[.,]\d+)?)\s?(k?)V(?![a-z\d])")
_AMPS_ASKED = re.compile(r"(?i)(?<![\w.,/-])(\d{1,3}(?:[.,]\d+)?)\s?(m?)A(?![a-z\d])")


def _rectifier(number):
    """(volts, amperes or None) of a rectifier or Schottky diode by its number, or None."""
    m = _RECTIFIER.match(number)
    if not m:
        return None
    if m["ss"]:
        return 10 * int(m["tens"]), int(m["ss"])
    if m["volts"]:
        return int(m["volts"]), 0.5 if m["amps"] == "05" else int(m["amps"])
    if m["mbr"]:
        return int(m["mbr"]), None
    if m["schottky"]:
        return (20, 30, 40)[(int(m["schottky"]) - 17) % 3], 1 if int(m["schottky"]) < 20 else 3
    return _STD_VOLTS[int(m["std"]) - 1 if m["std"] else "ABDGJKM".index(m["letter"])], 1 if m["std"] else int(m["fast"])


def _more_than(asked, has):
    """The line asks for more than the diode has: its own figure is not among those named, and one is higher. More than 20 times as high is a
    surge; the 1000 V of a 1N4007 beside the 1N4001 of 50 V are just that."""
    return bool(has) and not any(_near(a, has) for a in asked) and any(has < a <= 20 * has for a in asked)


def _fixed_volts(number):
    """The one voltage a regulator's or Zener's number says, or None. A converter's R-78E5.0-0.5 names volts and amperes, and
    PESD5V0 is a protection diode for lines up to 5 V."""
    whole, jedec = _ZENER.match(number), _JEDEC.match(number)
    if jedec:
        first, volts = _JEDEC_VOLTS[jedec[1]]
        return dict(enumerate(map(float, volts), first)).get(int(jedec[2]))
    if whole:
        return float(whole[1])
    said = {a or b.replace("V", ".") for a, b in _SAYS_VOLTS.findall("" if number.startswith("R-78") else number)}       # (R-78HB24-0.3: amperes)
    return float(said.pop()) if len(said) == 1 and len(re.findall(r"\d\.\d", number)) <= 1 and not re.search(r"ESD|TVS", number) else None


_A_VOLT = r"(?<![A-Za-z\d.])(\d{1,2}(?:\.\d+)?) ?V(?:DC)?(?:(\d{1,2})(?![\d.]))?(?![a-z\d])"
_TO = r" ?(?:to|-+>?|\u2192|=+>|\.\.+|~|\u2013) ?"
_A_RANGE = re.compile(rf"(?i)(?<![\w.])(\d+(?:\.\d+)?) ?V?(?:DC)?{_TO}(?:max(?:imum)? )?(\d+(?:\.\d+)?) ?V(?:DC)?(\d)?(?![a-z\d])")
_PUTS_OUT = re.compile(rf"(?i){_A_VOLT}[ ,/]{{0,2}}(?:DC )?(?:(?:positive |negative )?fixed(?! (?:LDO|input))|v?out(?:puts?)?(?![a-z]))|"
                       rf"(?<![a-z])(?:fixed|v_?o(?:ut)?|outputs?|out)(?:[ :=,]+(?:output|voltage|volts?|vo(?:ut)?|positive|negative|of|is|at|fixed))*[ :=,-]*{_A_VOLT}")
_REGULATOR = re.compile(rf"(?i)(?:(?<!A )(?<!A, )(?<!A,)|(?<=\bA )){_A_VOLT}(?:[ ,]+\d+(?:\.\d+)? ?m?A)?[ ,]+(?:(?:fixed|linear|positive|negative|voltage|low[- ]?drop(?:out)?|buck|boost|step-?(?:down|up)) )*(?:regulators?|reg|ldo|converters?|buck|supply|(?:(?:shunt|series|precision|micropower|voltage) )*(?:references?|v?ref))(?![a-z])|"
                        rf"(?<![a-z])(?:regulator|reg|ldo|reference|v?ref)[ :,-]+{_A_VOLT}|^\W*{_A_VOLT}\W*$")
_FED = re.compile(r"(?i)\b(?:from|(?:powered|supplied|fed|driven|runs?|running|works?|operates?)(?: (?:only|directly|by|from|off|with|at|on))+|v?_?in(?:put)?(?: voltage)?|max(?:imum)?|up to)(?: (?:only|directly|a|an|the|its|max|of|voltage))*[ :=]*"
                  r"(?:\d+(?:\.\d+)? ?V? ?(?:to|-|\u2013|~|\.\.+) ?)?\d+(?:\.\d+)? ?V(?:DC)?(?![a-z\d])")


def _volts(found):
    return {float(f"{a}.{b}") if b else float(a) for g in found for a, b in zip(g[::2], g[1::2]) if a}


def _not_put_out(text):
    """A text on a regulator or a voltage reference without its ranges, what it is fed with, the most it takes and, for a regulator, its reference."""
    if re.search(r"(?i)(?<![a-z])ref(?:erences?)?(?![a-z])", text) and not re.search(r"(?i)regul|LDO|drop|buck|boost|converter", text):
        text = re.sub(r"(?i)(?<![a-z])ref(?:erences?)?(?![a-z])", "output", text)
    return _FED.sub(" ", _NO_OUTPUT.sub(" ", _A_RANGE.sub(" ", text)))


def fixed_output(number, text=""):
    """The voltages a regulator of a fixed output or a voltage reference gives, by its number or by the text that knows it (KiCad's): 3.3 for AMS1117-3.3,
    for 'Fixed Output 3.3V' and for a TPS73633DBV, 'Low Drop 3.3V Regulator'; an empty set when it is adjustable or neither says."""
    number, text = re.sub(r"\s", "", str(number).upper()), re.sub(r"(?<=\d),(?=\d)", ".", str(text or "")[:2000])
    own = None if _ZENER.match(number) or _JEDEC.match(number) else _fixed_volts(number)
    if own or not re.search(r"(?i)regul|LDO|low[- ]drop|DC[-/ ]?(?:to )?DC|buck|boost|step[- ]?(?:up|down)|converter|voltage reference|shunt ref", text) or re.search(r"(?i)\badj|variable|programmable", text):
        return {own} - {None}
    plain = _not_put_out(text)
    named = _volts(re.findall(rf"(?i){_A_VOLT}", plain))
    if len(named) == 1 and re.search(r"(?i)voltage reference|shunt ref", text):
        return named
    if fixed := re.search(r"(?i)fixed|\d ?V(?:DC)? output", plain) and _volts(_PUTS_OUT.findall(plain)):
        return fixed
    code = lambda v: rf"{v:.1f}|{v:g}V|{int(v)}V{round(v * 10) % 10}|{round(v * 10):02d}(?:0\d?)?" + (rf"|(?<!\d){int(v):02d}|-{int(v)}(?!\d)" if v == int(v) else "")
    return {v for v in named if re.search(rf"(?<=[A-Z\d-])(?:{code(v)})(?!\d)", number)}


def other_output(text, own):
    """The voltage a text gives a regulator to put out when it is none of its `own`: 9 for '9V output', 'Vout = 9V', '12V to 9V' or '9V regulator'
    beside one of 3.3 V, 5 for 'LDO 5V 1A'; None when it names the right one too, or only what the part is fed with or the most it takes (the
    second of two ratings: '1A 15V LDO')."""
    text = re.sub(r"(?<=\d),(?=\d)", ".", text[:2000])
    down = {float(b) if not c else float(f"{b}.{c}") for a, b, c in _A_RANGE.findall(text) if float(a) > float(b)}
    rest = _not_put_out(text)
    out, all_ = down | _volts(_PUTS_OUT.findall(rest)), {float(a or c or f"{b}.{d}") for a, b, d, c in _VOLTS_NAMED.findall(rest)}
    said = out or {v for v in all_ if v <= 5} | _volts(_REGULATOR.findall(rest))
    return min(said) if own and said and not any(abs(v - o) <= 0.05 * o for v in (down or said | all_) for o in own) else None


# one diode or two in the package: BAT54 beside BAT54A / C / S, BAS40 beside BAS40-04 / -05 / -06; one transistor or two: 2N7002 beside
# 2N7002DW, BC847B beside BC847BS / BC847BPN / BC847BDW1T1G
_DIODES = re.compile(r"(BAT54|BAR43)([ACS])?(?!\d|-0[4-7])|(BA[ST]\d\d)(?:-?(0[4-7]))?(?!\d)")
_TRANSISTORS = re.compile(r"(BC8[45]\d)[ABC]?(S|PN|P?DW|V[NC]?)?(?![A-DF-RU-Z])|((?:\d?[A-Z]+)\d{2,4}[A-Z]?)(DW)?(?=1?T?\d?G?(?:$|[-,/ ]))")


def _one_or_two(a, b):
    """True when of two part numbers one is a single diode or transistor and the other two of the same type in one package, whose
    pins are others (BAT54 / BAT54A, BC847 / BC847S)."""
    for rx in (_DIODES, _TRANSISTORS):
        m, n = (rx.match(re.sub(r"\s", "", str(t).upper())) for t in (a, b))
        if m and n and (m[1] or m[3]) == (n[1] or n[3]):
            return bool(m[2] or m[4]) != bool(n[2] or n[4])
    return False


def _other_ending(a, b):
    """True when two part numbers are one type with other letters at the end, those of its package or grade (FT232RL / FT232RQ)."""
    a, b = (re.sub(r"[^A-Z0-9]", "", str(t).upper()) for t in (a, b))
    k = next((i for i, (c, d) in enumerate(zip(a, b)) if c != d), min(len(a), len(b)))
    return sum(map(str.isdigit, a[:k])) >= 3 and all(re.fullmatch(r"[A-Z]{1,3}", t[k:]) for t in (a, b)) and part_relation(a, b) != "same"


# a type's name with its number right behind it (ATMEGA8, ATTINY85), however few digits it has; not a version ('eMMC5.1')
_TYPE_NAME = re.compile(r"(?<![A-Z\d])([A-Z]{4,}(?=\d))(\d+)(?!\d|\.\d)([^\s,;()\[\]]*)")


def _sister(text, number, whole=False):
    """The part a text names that has the letters of the part number's type and other digits, where two_parts() of the two (whole: of all the text)
    does not see it: ATMEGA328P beside ATMEGA8-16AU, which with one digit is no _part_code, or ATMEGA16 beside ATMEGA168PA-AU. '' when the text
    says the number's own digits anywhere ('ATMEGA48/88/168') or names none."""
    number, text = (str(t or "").strip().upper() for t in (number, text))
    own = _TYPE_NAME.match(number)
    if not own or len(number.split()) > 1 or decode(number) or re.search(rf"(?<!\d){own[2]}(?!\d)", text):
        return ""
    flat = re.sub(r"[^A-Z\d]", "", number)                          # (ATMEGA256016AU is ATMEGA2560-16AU)
    return next((m[0] for m in _TYPE_NAME.finditer(text) if m[1] == own[1] and not re.match(m[1] + m[2] + r"(?!\d)", flat)
                 and not two_parts(text if whole else m[0], number)), "")


def _short_name_clash(line):
    """True when a line's Value is the short name of another part than its number, which two_parts() cannot tell: a sister of its type
    (_sister), the bare digits of another type ('3906' on MMBT3904, '7805' on AMS1117-3.3), the single part's name on the double one's number or the
    other way round (_one_or_two), or the number with letters behind it that order no BSS138 (BSS138W, in a smaller case: order_codes)."""
    from . import order_codes as OC
    if _sister(line.get("value"), line.get("mpn"), whole=True):
        return True
    value, number = (re.sub(r"\s", "", str(line.get(k) or "").upper()) for k in ("value", "mpn"))
    place = re.match(r"\W*([A-Z]+)_?\d", str(line.get("designator") or "").upper())
    kind = place[1] if place else ""
    if kind in ("U", "IC", "VR", "REG", "Q", "T", "VT", "D", "VD") and re.fullmatch(r"\d{3,5}", value):
        own = re.match(r"\d?[A-Z]+(\d{3,5})(?!\d)", number)                      # (an LED's 5050 is its size)
        led = kind in ("D", "VD") and re.fullmatch(r"5050|3528|2835|3535|3030|2020|1206|0805|0603|0402", value)
        return bool(own) and len(own[1]) == len(value) and value not in number and not led
    if kind not in ("Q", "T", "VT", "D", "VD", "CR"):
        return False
    more = value[len(number):] if len(number) > 4 and value.startswith(number) and len(str(line["value"]).split()) == 1 else ""
    return _one_or_two(value, number) or bool(re.fullmatch("[A-Z]{1,3}", more)) and not OC.same_part(number, more)


_HOLE = re.compile(r"(?i)mounting_?hole|fiducial|test_?point")
_SIZES = ((re.compile(r"(?i)(?<![A-Z\d.])M(\d{1,2}(?:\.\d)?)(?![\d.A-Z])"), "M{:g}"), (re.compile(r"(?i)(?<![\d.])(\d{1,2}(?:\.\d+)?)\s?mm"), "{:g} mm"))


def hole_clash(line):
    """Why the Value of a mounting hole, a fiducial or a test point is another thread or diameter than its footprint ('M3' on
    MountingHole_2.2mm_M2); '' where one of the two names none."""
    value, land = str(line.get("value") or "").replace("_", " "), str(line.get("footprint") or "").split(":")[-1]
    if not _HOLE.search(land):
        return ""
    for rx, say in _SIZES:
        said, built = ([float(x) for x in rx.findall(re.sub(r"(?i)mask\s?[\d.]+\s?mm", "", t.replace("_", " ")))] for t in (value, land))
        if said and built and not set(said) & set(built):
            return (f"Value {line['value']} but the footprint {land} is for {' or '.join(say.format(x) for x in built)}: one of the two is "
                    "wrong; fix the BOM line")
    return ""


# what a type's name or a symbol's says of the pins: a transistor's polarity, how the two diodes of a pair are joined
_POLAR = re.compile(r"(?<![A-Z])(?:(N)PN|(P)NP|([NP])[-_ ]?(?:MOS|J?FET|CH(?:AN|(?![A-Z])))|MOS(?:FET)?[-_ ]?([NP])(?![A-Z]))")
_JOINED = {"in series": r"BAV1?99|(?:BAT54|BAR43)S|BA[ST]\d\d-?04|.*(?:IN[-_ ]SERIES|SERIES[-_ ]CONN|_SERI(?:AL|ES)(?![A-Z]))",
           "common cathode": r"BAV1?70|(?:BAT54|BAR43)C|BA[ST]\d\d-?05|.*(?:COMMON[-_ ]?CATHODE|_KCOM(?![A-Z]))",
           "common anode": r"BAW1?56|(?:BAT54|BAR43)A|BA[ST]\d\d-?06|.*(?:COMMON[-_ ]?ANODE|_ACOM(?![A-Z]))"}


def _wired(name):
    """What a part number, a symbol's name or a description says of the pins: "N" or "P" of a transistor (2N7002, MMBT3906,
    Q_PMOS_GSD), how a pair of diodes is joined (BAV99, D_x2_KCom_AAK), or '' when it says neither or two of them."""
    from . import stdparts as SP
    name = str(name or "").strip().upper()
    kind = next((what[0] for rx, _, what in SP.FAMILY if re.match(rx, name)), "")
    said = {"P" if SP.PNP_RE.match(name) else "N"} if kind == "NPN|PNP" else {kind[0]} if kind in ("NPN", "PNP", "NMOS", "PMOS") else set()
    said |= {x for g in _POLAR.findall(name) for x in g if x} | {how for how, rx in _JOINED.items() if re.match(rx, name)}
    return said.pop() if len(said) == 1 else ""


def wiring_clash(line):
    """Why the symbol a line names, or its description, is wired otherwise than the type its part number names: a P-channel's symbol
    on a 2N7002, 'common cathode' beside BAV99 (audit 2026-12-22). Another part's symbol with the same pins is a stand-in: ''."""
    from .bom_triage import line_cells
    mpn, desc = str(line.get("mpn") or "").strip(), str(line.get("description") or "").strip()
    own, words = _wired(mpn), english(desc)
    other = lambda text: own and (is_ := _wired(text)) and is_ != own and (len(is_) == 1) == (len(own) == 1)
    for role, _, cell in line_cells(line):
        if role == "symbol" and other(cell.split(":")[-1]):
            return f"the symbol {cell} and the part number {mpn} name two different parts: check which of the two the line is, then fix the BOM line"
    if len(own) > 1 and other(words):
        return f"the description {desc[:60]!r} but the part number {mpn} is a pair of diodes {own.replace('common', 'with a common')} by its type: one of the two is wrong; fix the BOM line"
    return ""


def words_clash(line):
    """Why the Value or the description of a line is not its part number's, for the kinds no value rule reads (audit 2026-12-21, BOM-8):
    a thermistor (NCP18XH103F03RB is 10k) or ferrite bead (BLM18PG121SN1D: 120 ohm) beside other ohms; a regulator or Zener whose
    number says another voltage than the Value or the output its description names ('3.3V' on AMS1117-5.0); a TVS of a lower voltage
    than every one the text names ('TVS 24V' on SMAJ12A; its breakdown and clamp voltages are up to 1.9 times its own); a type's
    short name that is another part's (_short_name_clash); a short description that is another part of the same family
    ('AMS1117-5.0 regulator' on AMS1117-3.3), not one that says what it replaces."""
    from . import stdparts as SP
    from .altium_export import description_values
    mpn, value, desc = (str(line.get(k) or "").strip() for k in ("mpn", "value", "description"))
    number = re.sub(r"\s", "", mpn.upper())
    ntc, tvs, bead = _THERMISTOR.match(number), SP.TVS_SERIES.match(number), SP.is_ferrite(mpn=mpn)
    ohms = [_eia(ntc[1] or ntc[2], low_mult=True)] if ntc else code_values(mpn, "Beads")[1] if bead else []
    regulator = re.match(r"(?i)\W*(?:U|IC|VR|REG|LDO|PS|V?DZ?|ZD?|CR|TVS)_?\d", str(line.get("designator") or ""))
    fixed, zener = _fixed_volts(number) if regulator else None, _IS_ZENER.match(number)
    diode = _rectifier(number) if re.match(r"(?i)\W*(?:V?D|CR|SD|DS)_?\d", str(line.get("designator") or "")) else None
    for text, named, cell in ((english(value), f"Value {value}", True), (english(desc), f"the description {desc[:60]!r}", False)):
        is_ = ""
        if ohms:                                      # ('NTC10K 3950K' is 10k and its B value; a bead's 50 mOhm its DC resistance)
            plain = re.sub(r"(?i)[@:,|]|\b[2-4]\d{3}\s*K\b|(?<=[a-z])(?=\d+(?:\.\d+)?k?(?:ohms?|r|Ω)?(?![\w.]))", " ", text)
            said = [float(v) for _, v in description_values(plain, "Resistors", loose=True)] or (value_reads(text, "Resistors") if cell else [])
            said = [v for v in said if v >= 3 or not bead]
            is_ = said and not any(abs(v - o) <= (0.1 if bead else 0.01) * o for v in said for o in ohms) and value_text({"kind": "R", "value": ohms[0]})
        elif tvs:
            volts = [float(a or b) for a, b in re.findall(r"(?i)(?<![\w.])(\d+(?:\.\d+)?)\s*V|\bTVS[-_ ]?(\d{1,2}(?:\.\d)?)(?![\w.])", text)]
            pair = re.search(r"(?i)\bTVS DIODE\S* (\d+(?:\.\d+)?)V(?:WM)?,? \d+(?:\.\d+)?V", text)      # (DigiKey's: the stand-off, then the clamp voltage;
            is_ = (not 0.97 <= float(tvs[1]) / float(pair[1]) <= 1.25 if pair else volts and min(volts) > 1.9 * float(tvs[1])) and f"a {tvs[1]}V TVS"
            #                                                                                 the number has the stand-off or the breakdown voltage, 1.18 times it)
        elif diode:
            figures = lambda rx, k: [float(n.replace(",", ".")) * (k if unit else 1) for n, unit in rx.findall(text)]
            if _more_than(figures(_VOLTS_ASKED, 1e3), diode[0]) or _more_than(figures(_AMPS_ASKED, 1e-3), diode[1]):
                is_ = f"a {diode[0]}V {f'{diode[1]:g}A ' if diode[1] else ''}diode"
        elif fixed and zener and not cell:
            volts = [float(f"{a or c}.{b or d}" if b or d else a or c) for a, b, c, d in _ZENER_SAID.findall(re.sub(r"(?<=\d),(?=\d)", ".", text))]
            is_ = volts and not any(0.945 * fixed <= v <= 1.065 * fixed for v in volts) and f"{fixed:g}V"           # ('19.1V Zener', the most a C18 has)
        elif fixed and not cell:
            is_ = other_output(text, {fixed}) is not None and f"{fixed:g}V"
        elif fixed:                                   # ('5.0' under Value is volts)
            volts = [float(a or c or f"{b}.{d}") for a, b, d, c in _VOLTS_NAMED.findall(text)]
            volts += [float(text.replace(",", "."))] if re.fullmatch(r"\d{1,2}[.,]\d{1,2}", text) else []
            is_ = volts and not any(abs(v - fixed) <= 0.05 * fixed for v in volts) and f"{fixed:g}V"
        if is_:
            return f"{named} but the part number {mpn} is {is_} by its series code: one of the two is wrong; fix the BOM line"
    whole = _fixed_volts(re.sub(r"\s", "", value.upper())) if regulator and not fixed and len(number) > 4 else None
    if whole and re.sub(r"\s", "", value.upper()).startswith(number + "-"):           # (KiCad's AMS1117 is the adjustable one)
        return f"Value {value} names the {whole:g}V version, the part number {mpn} none: one of the two is wrong; write the whole number in the BOM line"
    if _short_name_clash(line):
        return f"Value {value} and the part number {mpn} name two different parts: check which of the two the line is, then fix the BOM line"
    own, words = mpn or value, re.split(r"[\s,;()\[\]]+", desc)
    family = lambda t: re.sub(r"\d", "0", re.match(r"\d{0,2}[A-Z]*\d*", t.upper())[0])                    # AMS1117: AMS and four digits
    others = [w for w in words if _part_code(w)]
    if len(words) <= 8 and not _LIKE.search(desc) and (_sister(desc, own) or _part_code(own) and len(others) == 1 and family(others[0]) == family(own)
                                                       and _apart(others[0], own) and _two_types(others[0], own) == "two"):
        return f"the description {desc[:60]!r} and the part number {own} name two different parts: check which of the two the line is, then fix the BOM line"
    return ""


# the most farads a ceramic chip of each size is sold with, rounded up (part numbers in 589 real lists stop at 2.2 / 22 / 47 / 100 / 220 uF
# on 0201 / 0402 / 0603 / 0805 / 1206)
_MOST_FARADS = {"01005": 2.2e-6, "0201": 10e-6, "0402": 47e-6, "0603": 100e-6, "0805": 220e-6, "1206": 470e-6, "1210": 1e-3}


def no_such_chip(line):
    """Why a capacitor of more than its chip size is sold with is not that part ('100uF' on an 0402: 100 nF is far more likely
    meant, or an 0402 was put on KiCad's C_01005_0402Metric). The size is the footprint's, else the description's."""
    from . import stdparts as SP
    value, land, (toks, ours) = str(line.get("value") or "").strip(), str(line.get("footprint") or ""), _may_be("C", line.get("designator"))
    reads = value_reads(value, "Capacitors") if toks and (ours or re.search(r"(?i)(?:^|:)C(?:AP)?_?0\d{3}", land)) else []     # (Cout4)
    size = SP.chip_size(land or str(line.get("description") or "")) if any(reads) else ""
    return (f"Value {value} reads as {min(reads) * 1e6:g}uF, which no {size} capacitor has: one of the two is wrong; fix the BOM line"
            if size in _MOST_FARADS and min(reads) > 1.01 * _MOST_FARADS[size] else "")


# DigiKey's own numbers for chip resistors say the value in clear: Yageo's 311-10.0KHRCT-ND, Vishay's 541-, Panasonic's P, ROHM's RHM
_DK_SHORT = re.compile(r"(?i)(?:P|RHM|311-|541-)(\d+(?:\.\d+)?)([KM]?)[A-Z]{1,3}(?:CT|TR|DKR)-ND")


def _another_ordered(line, head, cell, mouser=False):
    """The distributor's order code in a cell that holds another part's number than the line's own ('MMSS8550-H-TPMSCT-ND', a PNP,
    beside an SS8050; '863-BSS84LT1G' beside a BSS138), or ''. What stands before DigiKey's ending can be DigiKey's own (X1018-ND,
    F4201-ND), so only a number _two_types or KiCad (_two_names) knows to be another counts; behind Mouser's digits stands the maker's,
    and beside a number read from the Value (mpn_from) it is the better witness: there any other one does."""
    from . import bom_triage as T
    mpn, head = str(line.get("mpn") or "").strip(), T._hnorm(T._camel_header(head))
    for tok in re.split(r"[\s,;]+", T._WEB_WORD.sub(" ", cell)) if mpn else ():
        seller = T._order_code(tok, bool(T._DIST_HEADER.search(head)), mouser or "mouser" in head)
        core = re.sub(r"(?i)(?:CT|TR|DKR|-\d)?-ND$", "", re.sub(r"^\d{2,4}-(?=[A-Za-z\d]{4})", "", tok))
        if seller and T.value_number(core)[0] and _apart(core, mpn):
            how = _two_types(core, mpn)
            if how == "two" or not how and (seller == "Mouser" and line.get("mpn_from") or _two_names(core, mpn)):
                return tok
    return ""


def _two_names(a, b):
    """True for the numbers of two parts KiCad's library has both, with other digits behind their first letters: BAT54W / 1N4148W (not
    NE555 / LM555, one type of two makers). Of 1,617 order codes with a maker's number on 1,250 real lists it holds none that is right."""
    from .librarian import _kicad_kind
    a, b = (re.sub(r"^\d{2,3}-(?=[A-Z])", "", str(t).upper()) for t in (a, b))
    x, y = (re.match(r"\d?[A-Z]+(\d+)", re.sub(r"\W", "", t)) for t in (a, b))
    names, own = _kicad_kind(a)[0], _kicad_kind(b)[0]
    return bool(x and y and x[1] != y[1] and names and own and not names & own)


def order_code_clash(line, own=""):
    """Why a part number the codes do not read as it stands (a distributor's order code in a 'Digikey PN' column or in
    the MPN cell, the symbol's name) contradicts its line: without the distributor's ending or prefix the maker's code
    reads as another value than the Value, another size than the footprint or a worse part than the line asks for; or on a
    resistor the value it says in clear is another (_DK_SHORT, Mouser's 71-CRCW0402-10K-E3). '' when it agrees or no code reads it (the owner's decision: bom_triage.HOLD_ORDER_CODES; audit 2026-12-21, BOM-16 /
    P7: RMCF0805JT10K0CT-ND beside a 47R on R_0603). On any other part: _another_ordered. own: the value of the line's own part number, when a code reads that; a
    distributor's number (...-ND, 603-...) is then compared with that value and the footprint, another number of the line (under
    'Supplier Part Number', in the description) with that value only (a second maker's part may be another size), and only where
    neither the Value nor the description says the same: then two of three agree, and a price list's 'Source' names a like part."""
    from . import bom_triage as T, stdparts as SP
    from .altium_export import description_agrees
    value, land = own or str(line.get("value") or "").strip(), str(line.get("footprint") or "").strip()
    first = str(line.get("digikey") or line.get("mpn") or "")           # (read_bom moves a '...-ND' out of the MPN)
    mine = decode(str(line.get("mpn") or "")) if own else None
    mouser = any(re.search(r"(?i)\bmouser\b", f"{h} {c}") for h, c in T.other_cells(line).items())
    alone = mine and not str(line.get("value") or "").strip() and not description_agrees(
        line.get("description"), "Resistors" if mine["kind"] == "R" else "Capacitors", mine["value"])
    for head, cell in [("MPN", first), *T.other_cells(line).items(), ("LibRef", str(line.get("libref") or "")),
                       *([("Description", str(line.get("description") or ""))] if own else [])]:
        code = "" if own else _another_ordered(line, head, cell, mouser)
        if code:
            return (f"the part number {line['mpn']} and the order code {code} name two different parts: check which of the two the line "
                    "is, then fix the BOM line")
        for tok in T._PN_SPLIT.split(cell):
            second = own and not re.search(r"(?i)-ND$|^\d{2,3}-(?=[A-Z])", tok)
            if second and (not alone or head in ("MPN", "LibRef") or T._ALTERNATE_HEADER.search(T._fold(T._camel_header(head)))):
                continue
            core = re.sub(r"(?i)(?:CT|TR|DKR|-\d)?-ND$", "", tok)                              # DigiKey's ending
            core = core if decode(core) else re.sub(r"^\d{2,3}-", "", core)                    # Mouser's 603-...
            d = decode(core)
            if not d and not second and all(_may_be("R", line.get("designator"))):
                short, reads = _DK_SHORT.fullmatch(tok), value_reads(value, "Resistors")
                ohms = float(short[1]) * {"K": 1e3, "M": 1e6}.get(short[2].upper(), 1) if short else 0
                if short and reads and not any(abs(x - ohms) <= 0.01 * max(x, ohms) for x in reads):
                    return (f"the cell under {head!r} holds {tok}, which is {value_text({'kind': 'R', 'value': ohms})}, not {value}: one "
                            "of the two is wrong; fix the BOM line")
                clash = code_clash(re.sub(r"^\d{2,3}-", "", tok), value, "Resistors") if re.match(r"\d{2,3}-[A-Z]", tok) and not tok.endswith("-ND") else ""
                if clash:
                    return clash.replace("the part number", f"under {head!r}", 1)
            if not d or not all(_may_be(d["kind"], line.get("designator"))):
                continue
            reads = value_reads(value, "Resistors" if d["kind"] == "R" else "Capacitors")
            size, says = SP.chip_size(land), []
            if reads and not any(_near(x, d["value"]) for x in reads):
                says.append(f"{value_text(d)}, not {value}")
            if size and not second and not str(size).startswith("conflict") and d["size"] and size != d["size"]:
                says.append(f"an {d['size']}, not the {size} of {land}".replace("an 1", "a 1").replace("an 2", "a 2"))
            if says:
                return (f"the cell under {head!r} holds {tok}, which is {' and '.join(says)} by its {d['series']} code: one "
                        "of the two is wrong; fix the BOM line")
            worse = "" if own else worse_than_line(line, dict(d, watts=chip_watts(core, d)), d["kind"], f"{tok} under {head!r}, by its {d['series']} code,")
            if worse:
                return worse
    return ""


def fill_lines(lines):
    """For each BOM line whose part number decode() reads, on a designator of that kind (R1 for a resistor code, C1 for
    a capacitor's): an empty Value is filled with the value the part number states (ln['value_from_mpn'] records the
    series), and a Value that names another value is held (ln['bom_hold']), since one of the two is a slip, as is a
    line that asks for a better part than the number is (worse_than_line). A line of any kind whose Value is another
    part's number is held too (two_parts). A Value that reads as no value of the kind ('104', a rating) is left to the
    release check. -> the number of lines filled."""
    from . import release_check as RC
    from .stdparts import undecided
    filled = 0
    for ln in lines:
        mpn = str(ln.get("mpn") or "").strip()
        two = part_relation(ln["value"], mpn) if two_parts(ln.get("value"), mpn) else "same"
        if two in ("other", "ending"):
            _hold(ln, f"Value {str(ln['value']).strip()} and the part number {mpn} name two different parts: check which of "
                      "the two the line is, then fix the BOM line")
        elif two == "similar":                        # LM7805 / L7805CV: another maker's part of the same number
            note = f"Value {str(ln['value']).strip()} and the part number {mpn} are numbers of two makers for a similar part"
            ln["bom_note"] = "; ".join(x for x in (ln.get("bom_note"), note) if x)
        if other := made_of_clash(ln):
            _hold(ln, other)
        d = decode(mpn) if mpn else None
        if not d:                                     # (a number of its own that the codes read is compared below)
            for other in (bead_clash(ln) or words_clash(ln) or wiring_clash(ln) or no_such_chip(ln) or hole_clash(ln), order_code_clash(ln)):
                if other:
                    _hold(ln, other)
            continue
        toks, ours = _may_be(d["kind"], ln.get("designator"))
        if not ours:                                  # a designator of another kind. '10k' at R1 with a capacitor's number,
            text, value = value_text(d), str(ln.get("value") or "").strip()     # RED at D1 with a resistor's: the part built
            what = {"R": "resistor", "C": "capacitor", "CP": "capacitor"}[d["kind"]]      # is the designator's, the number another's
            reads = value_reads(value, what.capitalize() + "s") or ()                     # (10uF at J5; the 2 of a jumper is a count)
            if d["value"] and RC._filled(value) and not any(_near(x, d["value"]) for x in reads) and (reads and not value.isdigit() or all(
                    _PART_PLACE.match(t) and not _on_kind(d["kind"], t)[1] for t in toks)):
                _hold(ln, f"{toks[0]} with Value {value}, but the part number {mpn} is a {text} {what} by its {d['series']} "
                          "code: check which part the line is, then fix the BOM line")
            continue                                  # (a 0 ohm link in place of L1 or D1 is nobody's slip)
        worse = worse_than_line(ln, dict(d, watts=chip_watts(mpn, d)), d["kind"], f"the part number {mpn}, by its {d['series']} code,") \
            or order_code_clash(ln, value_text(d))
        if worse:
            _hold(ln, worse)
        text, value = value_text(d), str(ln.get("value") or "").strip()
        cat = "Resistors" if d["kind"] == "R" else "Capacitors"
        if undecided(value):
            continue                                  # 'TBD' is no empty cell: the line is held (stdparts.value_hold)
        if not toks and not RC._filled(value):
            continue                                  # no designator: nothing filled from the code; but a Value
                                                      # there is still checked against it (2026-11-24 real BOM: a
                                                      # purchase list, no designators, '1kΩ' on ERJ-6ENF1002V, a 10k,
                                                      # was released as 1k)
        if not RC._filled(value):
            from .altium_export import description_agrees, description_value
            agrees = description_agrees(ln.get("description"), cat, d["value"])
            if agrees is False:                   # 'RES 4.7K or 10K' on a 4.7 kOhm code: the BOM says another value
                hold = (f"the description {str(ln.get('description'))[:60]!r} names another value than the part "
                        f"number {mpn} ({text} by its {d['series']} code): fix the BOM line")
                _hold(ln, hold)
                continue
            if agrees and description_value(ln.get("description"), cat):    # the plan takes it in the BOM's spelling
                continue
            if not agrees and NAMES_A_VALUE[cat].search(str(ln.get("description") or "")):   # 'RES 4.7 kOhm', '4,7 kΩ': a value the
                hold = (f"the description {str(ln.get('description'))[:60]!r} names a value the tool cannot read "  # reader
                        f"exactly; the part number {mpn} is {text} by its {d['series']} code: fill the Value")  # misses
                _hold(ln, hold)
                continue
            ln["value"], ln["value_from_mpn"] = text, f"part number {mpn} ({d['series']} code)"
            filled += 1
            continue
        reads = value_reads(value, cat)
        if reads and not any(_near(x, d["value"]) for x in reads):
            _hold(ln, f"Value {value} but the part number {mpn} is {text} by its {d['series']} code: one of the two is "
                      "wrong; fix the BOM line")      # (JLCPCB: Value 430 on a 43 kOhm 0603WAF4302T5E was released)
        elif not reads and cat == "Resistors" and re.match(r"\d", value) and re.sub(r"\W", "", value.upper()) != re.sub(r"\W", "", mpn.upper()):
            _hold(ln, f"Value {value} does not read as the part number's value: {mpn} is {text} by its {d['series']} "
                      "code: fix the BOM line")
    return filled


# --- what the number of an LED, a fuse or a crystal states -------------------------------------------------------------
# an LED's colour: each code stands beside its colour on real lists (Lite-On, Würth, KENTO, Everlight, Kingbright; 2026-12-23)
_LED_CODES = [(re.compile(rx), dict(p.split("=") for p in colours.split())) for rx, colours in (
    (r"LTST-[A-Z]\d{3}[KT]?([A-Z])KT", "G=green R=red C=red B=blue S=yellow F=orange"), (r"150\d{3}([A-Z])S\d{5}", "G=green V=green R=red B=blue Y=yellow A=amber"),
    (r"KT-\d{4}([A-Z])", "R=red G=green B=blue W=white Y=yellow"), (r"1[5-9]-2\d\d/([A-Z])\w*C-", "G=green B=blue Y=yellow R=red"),
    (r"(?:AP|KP)[A-Z]{0,3}-?\d{4}(SUR|EC|L?CG|[ZSM]G|L?SY)(?=C)", "SUR=red EC=red CG=green LCG=green ZG=green SG=green MG=green SY=yellow LSY=yellow"))]
# a fuse's amperes: Littelfuse's four signs behind the series (0466003.NR), and the hold current of a resettable one in hundredths (MF-MSMF050, 1206L150)
ONE_TIME_FUSE = re.compile(r"(?:Littelfuse )?0[1-9]\d\d[\d.]+[A-Z]", re.I)
_FUSE_CODES = ((re.compile(r"0\d{3}((?=.{4})\d{0,3}\.\d{0,3})(?=[A-Z])"), 1), (re.compile(r"(?:MF-[A-Z]{1,6}|\d{4}L|SMD\d{4}P|0ZC[A-Z]0)(\d{3})(?!\d)"), 100))


def stated(mpn, kind):
    """What an LED's, a fuse's or a crystal's part number states of it by its maker's code or in clear: {'red'} for 150060RS75000, {3.0} (amperes) for
    0466003.NR, {12e6} (hertz) for ABLS-12.000MHZ-B4-T and CSTNE12M0G55; an empty set when it states nothing the tool knows."""
    number = re.sub(r"^(?:[A-Z][A-Z -]*[:\s]\s*|\d{3}-(?=[A-Z]{3}))", "", str(mpn or "").strip().upper())          # ('Littelfuse 0466003.NR', Mouser's 859-LTST...)
    if kind == "an LED":
        return {colours[m[1]] for rx, colours in _LED_CODES if (m := rx.match(number)) and m[1] in colours}
    if kind == "a fuse":
        return {float(m[1]) / per for rx, per in _FUSE_CODES if (m := rx.match(number)) and m[1] != "."}
    if kind != "a crystal":
        return set()
    out = {float(m[1]) * (1e3 if m[2] == "K" or not m[2] and m[1].startswith("32.768") else 1e6) for m in re.finditer(r"(?<![\dA-Z.])(\d{1,3}\.\d{3,6})(?!\d) ?([MK]?)", number)}
    out |= {float(m[1] or m[2]) * 1e6 for m in re.finditer(r"(?<![\d.])(\d{1,3}) ?MHZ|(?<=-)(\d{1,3})M(?=-|$)", number)}
    if m := re.match(r"(?:CST|XRC)[A-Z]*(\d{1,2})M(\d{1,3})", number):                     # (Murata: 8M00 is 8.00 MHz)
        out.add(float(f"{m[1]}.{m[2]}") * 1e6)
    return out


# --- whose number it is ------------------------------------------------------------------------------------------------
# How part numbers begin that only one maker has. Tried on KiCad's symbols (each of the 15,776 datasheet links to a maker's site leads to the
# row's maker) and on the 8,341 lines of 1,250 real lists that name a maker (two are held: Würth's 61300611121 called Amphenol's; 2026-12-23).
# Left out: what several makers sell under one number (LM358, MAX3232, SN74, LT1013, AD7524, TLV431, IRF540, SMBJ24A) or begin alike
# (Kingbright's AP2012 LEDs, KOA's LPC4045 coils, onsemi's ADP3120 and KSC3265, a bridge rectifier ABS10)
_OWN_NUMBERS = [(maker, re.compile(rx)) for maker, rx in (
    ("Texas Instruments", r"TPS\d{4}|BQ\d{4}|DRV\d{4}|INA\d{3}|OPA\d{3}|UCC\d{4}|ADS\d{4}|ISO\d{4}|CSD\d{5}[QWFKNV]|LM[RZ][A-Z]?\d{4}|TMUX\d|TCAN\d|"
                          r"THVD\d|TX[BSU]\d{4}|TUSB\d|SN65[A-Z]|MSP(?:4|M0)|CC(?:1[13]|2[56]|3[23])\d\d"),
    ("STMicroelectronics", r"STM(?:32|8)|STUSB\d|STSPIN\d|LIS[23][A-Z]|LSM[69]|VL53"),
    ("Microchip", r"(?:DS)?PIC\d\d|AT(?:MEGA|XMEGA|TINY|SAM|ECC|SHA|WIN)|MCP\d{4}|KSZ\d{4}|LAN\d{4}|ENC28J"),
    ("Analog Devices", r"LT(?!10)[CM]?\d{4}|AD(?!75[234])\d{4}|ADUM\d|ADXL\d|ADAU\d|ADA\d{4}|ADG\d{3}|MAX\d{5}"),
    ("NXP", r"MK(?:[ELVW]\d\d|\d\d[A-Z])|LPC(?:1[1-8]|2[1-4]|5[45])\d\d|MIMX|TJA\d{4}|PCAL\d|S32K"), ("onsemi", r"NC[PV]\d{3}|FUSB\d|FODM?\d"),
    ("Infineon", r"BTS\d|BS[CZ]\d{3}|IRLML|CY(?:[78]C|BL|PD)|XMC\d"), ("Nexperia", r"PMEG\d|BUK\d|PESD\d+V|PMV\d"),
    ("Diodes Incorporated", r"DM[GNP]H?\d\d|ZXMN\d|AP(?!1005|1608|2012|3216)\d{4}"), ("Nordic Semiconductor", r"NRF\d"), ("Espressif", r"ESP(?:32|8[26])"),
    ("Silicon Labs", r"EF[MR]\d|CP21\d\d"), ("Raspberry Pi", r"RP2040|RP235\d"), ("WCH", r"CH(?:3[2-9]|5[45]|9)\d"), ("GigaDevice", r"GD(?:32|25)"),
    ("Winbond", r"W25[QXNMRH]"), ("Macronix", r"MX25"), ("FTDI", r"FT2[0-6]\d[A-Z]|FT[24]232"), ("Bosch Sensortec", r"BM[AEGIMPX]\d{3}|BNO055"),
    ("Sensirion", r"SHT[2348]\d|SCD[34]\d"), ("Semtech", r"SX1[2-5]\d\d"), ("Monolithic Power Systems", r"MPQ?\d{4}[A-Z]"), ("AMD", r"XC[2-7][A-Z]"),
    ("Alpha & Omega Semiconductor", r"AO[NZ]?\d{4}"), ("Allegro MicroSystems", r"ACS\d{3}"), ("Renesas", r"ISL\d{4}|SLG\d"), ("Lattice", r"LFE5|ICE40|LCMXO"),
    ("Power Integrations", r"LNK\d|TNY\d"), ("Torex", r"XC6\d{3}[A-Z]"), ("Richtek", r"RT[6-9]\d{3}"),
    ("TDK", r"ICM-\d|MPU-\d|VL[SF]\d{4}|MLZ\d{4}|[SC]LF\d{4}|SPM\d{4}|M[PM]Z\d{4}|AC[MT]\d{4}"),
    # LEDs, fuses, coils, crystals, buttons and connectors
    ("Lite-On", r"LTST-|LTW-|LTL-?\d"), ("Everlight", r"\d\d-\d\d[\dA-Z]*/[A-Z]"), ("Littelfuse", r"04(?:3[5-8]|5[1-9]|6\d)(?=[\d.]*\.)[\d.]{4,5}[A-Z]"),
    ("Bourns", r"SR[NPRU]\d{4}|SDR\d{4}|MF-[A-Z]{2,5}\d|PTV\d\d"), ("Würth Elektronik", r"74[34]\d{6,}|15\d{4}[A-Z]{2}\d{5}|6[12569]\d{9,}"),
    ("Coilcraft", r"X[AEF]L\d{4}|MSS\d{4}-|LPS\d{4}-|DO\d{4}[A-Z]*-"), ("Sumida", r"CDRH\d|CDEP\d"), ("Vishay", r"IHL[PM]\d{4}|SI\d{4}[A-Z]{2,3}-T1"),
    ("Murata", r"CST[CN][EW]|XRCGB|LQ[BGHMPW]\d\d|DFE\d{6}|BLM\d\d|NFM\d\d|DLW\d"), ("Taiyo Yuden", r"NR[SV]?\d{4}T|BRL\d{4}|FBM[HJ]\d{4}|BK\d{4}H"),
    ("Abracon", r"ABM\d+[A-Z]*-|ABLS|ABLNO|ASFL"), ("ECS", r"ECS-\d"), ("Epson", r"FA-\d{3}|TSX-\d{4}"), ("NDK", r"NX\d{4}[A-Z]"),
    ("C&K", r"PTS\d{3}|KMR\d{3}|KSC\d{3}[A-Z]|PCM12"), ("Omron", r"B3[FSUW]-\d"), ("Panasonic", r"EV[QP]-?[A-Z\d]{3}|EEE-?[A-Z\d]{4}"),
    ("E-Switch", r"TL\d{4}[A-Z]{1,3}\d{3}Q"), ("GCT", r"USB4\d{3}-"), ("Hirose", r"DF\d{1,2}[A-Z]*-\d|FH\d\d[A-Z]*-|U\.FL-|ZX62"),
    ("JST", r"[BS]M?\d{1,2}B-(?:P[AHU]|XH|EH|ZR|GH|SH|SRSS|VH|XA|ZE)"),
    ("Samtec", r"(?:TSW|SSW|FTSH|LSHM|QTH|QSH|SEA[FM]|TFM|SFM|HSEC8|ER[FM]8|QTE|QSE|HLE|CLP|TMM|MTMM|ESQ|TSM|SSM)-\d"))]
_KNOWN_MAKERS = {m for m, _ in _OWN_NUMBERS} | {m for r in RULES for m in r[0].rsplit(" ", 1)[0].split(" / ")} | {
    "Molex", "TE Connectivity", "Amphenol", "Phoenix Contact", "Harwin", "Kingbright", "Osram", "Cree", "Dialight", "Schurter", "Eaton", "Bel Fuse", "TXC", "Alps Alpine"}


def not_that_makers(mpn, maker):
    """The maker whose own numbers begin as `mpn` does (STM32..., TPS...) when `maker` is another one the tables above know; ''
    for a number several makers have, and for a maker they don't know: who copies a chip sells it under the maker's own number."""
    from .providers import same_maker
    own = next((m for m, rx in _OWN_NUMBERS if rx.match(re.sub(r"\s", "", str(mpn or "")).upper())), "")
    if not own or same_maker(maker, own) or re.sub(r"\W", "", own).lower() in re.sub(r"\W", "", str(maker)).lower():               # ('Vishay Lite-On')
        return ""
    return own if any(same_maker(maker, m) for m in _KNOWN_MAKERS) else ""


# --- IC ordering codes: the package an IC maker's part number names (built-wrong hunt 2026-12-06) ---------------------
# A part search can list a part with another member of its family's package (an MSOP-8 listing on a SOIC-8 'D' part);
# the maker's own ordering code is a second, offline source for the package. Each maker's code table is published in
# its datasheets' ordering information; a code not in the table, or a part number that does not fit the maker's form,
# reads as nothing (never a guess). The package is written the way DigiKey writes it, so the librarian's package
# check (package_clash) compares it like any part search's package.
_SOIC = '{n}-SOIC (0.154", 3.90mm Width)'
_SOICW = '{n}-SOIC (0.295", 7.50mm Width)'
_TSSOP = '{n}-TSSOP (0.173", 4.40mm Width)'
_MSOP = '{n}-TSSOP, {n}-MSOP (0.118", 3.00mm Width)'
_SSOP = '{n}-SSOP (0.209", 5.30mm Width)'
# a DIP's row spacing goes with its lead count (JEDEC MS-001 / MS-011): up to 20 leads 0.300", 32 and more 0.600";
# 22 to 28 leads are made both ways (a 28-lead 'skinny' DIP beside the 0.600" one), so the code names the lead count
# only there (review 2026-12-06, F9: PIC16F877A-I/P, a 40-lead 0.600" DIP, read as 0.300" and held a right land)
_DIP = {n: f'{n}-DIP (0.300", 7.62mm)' if n <= 20 else f'{n}-DIP (0.600", 15.24mm)' if n >= 32 else f"{n}-DIP"
        for n in range(3, 65)}
# (3 leads: DigiKey writes 'TO-236-3, SC-59, SOT-23-3', which names no one land -- KiCad's SOT-23-3 is another body --
# so the code could never contradict a land; the maker's code is the TO-236 SOT-23: review 2026-12-06 R2)
_SOT = {3: "SOT-23", 5: "SC-74A, SOT-753", 6: "SOT-23-6"}
_SOT_THIN = {5: "SOT-23-5 Thin, TSOT-23-5", 6: "SOT-23-6 Thin, TSOT-23-6"}
_SC70 = {3: "SC-70, SOT-323", 5: "5-TSSOP, SC-70-5, SOT-353", 6: "6-TSSOP, SC-88, SOT-363"}
# TI package designators (ti.com "Package designators"). Codes not mapped (None) are listed so the longest code is
# taken: INA219AIDCNR is DCN (SOT-23-8), never 'N' (PDIP)
TI_CODES = {"D": _SOIC, "DW": _SOICW, "PW": _TSSOP, "DGK": _MSOP, "DGS": _MSOP, "DB": _SSOP, "N": _DIP, "P": _DIP,
            "DBV": _SOT, "DCK": _SC70, "DDC": _SOT_THIN, "DBZ": {3: _SOT[3]}}
for _c in ("DBQ", "DCN", "DCY", "DCT", "DDA", "DGN", "DGQ", "DGV", "DQE", "DRB", "DRC", "DRL", "DRV", "DRY", "DSG", "DSK",
           "DSQ", "DYY", "NS", "PWP", "RGE", "RGT", "RGY", "RGW", "RHB", "RTE", "RTW", "RUM", "RSA", "RSE", "RUK", "RUG",
           "RUC", "RVA", "YZP", "YZF", "YFF", "KTT", "KCS", "KVU", "LP", "DQN", "DPW", "DSF", "DBT", "DGG", "DL", "PM",
           "PN", "PAG", "PFB", "PZ", "RHA", "RHH", "RGZ", "RTV", "RTJ", "RSN", "DRG", "DRN", "DRT", "DPN", "DMT", "DNT",
           "DSE", "DQK", "DTB", "DRK", "DKD", "DGQ", "DAP", "DCQ", "DWP", "DPR", "DPF", "YKA", "DEF", "DSS", "NE",
           "NT", "DBQR", "PT"):
    TI_CODES.setdefault(_c, None)
# the letters after a TI part number's last digit are its option letters (A, B, I, Q ...: grade, temperature) and then
# its package code, then R / T (reel); every split must name a code of the table exactly, so a code the table lacks
# (TPA3116D2DADR's DAD, TAS5711PHPR's PHP) reads as nothing, never as its last letter (review 2026-12-06)
_TI = re.compile(r"^[A-Z]{2,}\d[A-Z0-9]*?\d([A-Z]{1,7})$")
TI_OPTIONS = set("ABCEIMQS")
# Microchip: '-I/SN', '-E/ST', 'T-I/OT' (the letters after the slash)
MCHP_CODES = {"SN": _SOIC, "SL": _SOIC, "SO": _SOICW, "ST": _TSSOP, "MS": _MSOP, "SS": _SSOP, "P": _DIP, "OT": _SOT}
_MCHP = re.compile(r"^[A-Z]{2,}\d[A-Z0-9]*-[A-Z0-9]*?[IEHAV]/([A-Z]{1,3})$")
# Nexperia / NXP / TI 74-series logic: 74HC4051D,653 / 74LVC1G08GW,125 / 74HC595PW-Q100J
NXP_CODES = {"D": {n: (_SOIC if n <= 16 else _SOICW).format(n=n) for n in range(3, 29)}, "PW": _TSSOP, "DB": _SSOP,
             "N": _DIP}   # Nexperia SO20 / SO24 (SOT163-1, SOT137-1) are the 7.5 mm body
_NXP = re.compile(r"^74[A-Z]{1,5}\d{1,5}(D|PW|DB|N|BQ|GW|GV|GM|GN|GS|GF|GX|DP|DC)(?:-Q100)?(?:,\d{3}|J|H|\d{3})?$")
# onsemi standard ICs: MC33063ADR2G (SOIC), LM339DTBR2G (TSSOP), ...DWR2G (wide SOIC)
ON_CODES = {"D": _SOIC, "DTB": _TSSOP, "DW": _SOICW}
_ON = re.compile(r"^[A-Z]{2,}\d[A-Z0-9]*?(DTB|DW|D)R2G$")


def _ti_code(s):
    """A TI part number's package code: the letters after its last digit, reel letter off, option letters before."""
    m = _TI.match(s)
    if not m:
        return None
    run = m.group(1)
    for tail in {"R": (run[:-1], run), "T": (run, run[:-1])}.get(run[-1], (run,)):          # (DBT and PT are packages)
        for k in range(0, min(3, len(tail) - 1) + 1):
            if set(tail[:k]) <= TI_OPTIONS and tail[k:] in TI_CODES and (len(tail[k:]) > 1 or run != tail + "T"):
                return tail[k:]                       # (never D + T: LM35DT is a TO-220, LM317MDT a TO-252)
    return None


def ic_package(mpn, maker, pins):
    """The package an IC maker's ordering code in `mpn` names, in DigiKey's wording, for a part with `pins` leads ->
    (text, code) or None. `maker`: the BOM's or the part search's maker (the code tables are each maker's own)."""
    from .providers import same_maker
    s = re.sub(r"\s+", "", str(mpn or "")).upper()
    mk = str(maker or "")
    if not s or not mk or not isinstance(pins, int) or pins < 3:
        return None
    for names, rx, table in ((("Texas Instruments", "TI"), _TI, TI_CODES), (("Microchip Technology", "Microchip"), _MCHP,
                                                                           MCHP_CODES),
                             (("Nexperia", "NXP", "NXP Semiconductors", "Texas Instruments", "TI"), _NXP, NXP_CODES),
                             (("onsemi", "ON Semiconductor"), _ON, ON_CODES)):
        if not any(same_maker(mk, n) for n in names):
            continue
        m = rx.match(re.sub(r"(?:G4|Q1)$", "", s) if rx is _TI else s)
        if not m:
            continue
        if rx is _TI:
            code = _ti_code(re.sub(r"(?:G4|Q1)$", "", s))
            if not code:
                continue
        else:
            code = m.group(1)
        form = table.get(code)
        text = form.get(pins) if isinstance(form, dict) else form.format(n=pins) if form else None
        if text:
            return text, code
    return None


def main(argv=None):
    for a in (sys.argv[1:] if argv is None else argv):
        d = decode(a)
        print(a, "->", f"{d['kind']} {value_text(d)} {d['size'] or d['case']} ({d['series']})" if d else "not read")


if __name__ == "__main__":
    main()
