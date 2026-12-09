"""Checks on a footprint converted from EasyEDA (librarian.src_easyeda) before it is built into a part.

EasyEDA's library is drawn by many hands and is not checked against the makers' datasheets: the live 110-part benchmark
of 2026-12-07 built 10 parts wrong, every one from an EasyEDA footprint (a 9-pad LFPAK33, a power package numbered
another way, chip and QFP lands that are not the standard land). ecadlib checks such a footprint against what is known
about the part's package without it:

* the standard land of the package (ecadlib.stdparts: KiCad's own land, built and checked), when the package is one:
  EasyEDA's pads must be the same pads, numbered and placed alike (pads_placed_alike), or the footprint is not used at
  all, nor the symbol drawn for its numbering. Pads placed alike but sized otherwise: the standard land is built in
  their place (lands_within), and EasyEDA's symbol, numbered as the standard land is, is kept.
* else the pin count the package's name gives (SOIC-8, LQFP-100, 8-PowerTDFN, TO-252-5): pad numbers past it, or too
  many of them, or (for packages whose leads are never cut) a lead number missing, and the footprint is not used.

Pure functions on .kicad_mod text; librarian.src_easyeda decides what to build."""
import math
import re

from . import footprint_bench as B

# where a pad may sit from the standard land's pad of its number (mm), after both are centred on their pads and one is
# turned 0 / 90 / 180 / 270 degrees: a lead's pad moves in or out along its lead by a few tenths between two lands
# of one package, while a pad numbered as its neighbour is a whole pitch away (0.4 mm at least)
PLACE_TOL = 0.3
# the benchmark's own tolerances (eval.score.TOL pos / size): within them a land is the standard land
SAME_POS, SAME_SIZE, SAME_PITCH = 0.05, 0.10, 0.01
TWO_PAD_PITCH = 0.25          # mm: two chip lands of one size differ in pad spacing by a tenth or two, sizes by 0.5+

# IC families whose leads are numbered 1..N with none cut: every number must have a pad
FULL_FAMILIES = {"SOIC", "SO", "SOP", "SSOP", "TSSOP", "HTSSOP", "MSOP", "VSSOP", "QSOP", "TSOP", "QFP", "LQFP", "TQFP",
                 "HTQFP", "PQFP", "QFN", "VQFN", "WQFN", "UQFN", "TQFN", "HVQFN", "DFN", "TDFN", "WDFN", "UDFN", "SON",
                 "VSON", "WSON", "USON", "DIP", "PDIP", "SOT", "SC", "TSOT"}
# families whose name gives a pin count but whose makers cut leads (TO-252-5 with pin 3 on the tab only), or name the
# pins the package was drawn for (8-PowerTDFN with 5 pins): no number may go past the count + 1, none must be there
CUT_FAMILIES = {"TO", "DPAK", "D2PAK", "POWERTDFN", "POWERVDFN", "POWERWDFN", "POWERPAK", "PQFN", "PG-TO",
                "POWERDI", "POWERSO"}
_OUTLINE = {"SOT", "SC", "TO", "TSOT", "PG-TO"}   # the number after these names the outline, the next one the pins
_FAM = "|".join(sorted((FULL_FAMILIES | CUT_FAMILIES) - _OUTLINE, key=len, reverse=True))
_OUT = "|".join(sorted(_OUTLINE, key=len, reverse=True))
_END = r"(?![\d.xX×]|EP)"                        # 'HTSSOP-16-1EP': 1EP is the exposed pad; 'QFN 4x4': a body size
# an SO-8 sized power package (PowerPAK SO-8, SO-8FL, Power-SO8): leads joined on the drain side, fewer pads than 8
POWER_SO = re.compile(r"(?i)power|\bSO-?8-?FL\b|\bFL\b")
# 'SOIC-8', 'LQFP-100_L14.0-W14.0' / 'SOT-23-6', 'TO-252-5', 'PG-TO252-5' / '8-SOIC', '8-PowerTDFN' (DigiKey's case)
NAME_PINS = re.compile(rf"(?<![A-Z0-9])(?P<fam>{_FAM})[-_ ]?(?P<n>\d{{1,3}}){_END}", re.I)
OUTLINE_PINS = re.compile(rf"(?<![A-Z0-9])(?P<fam>{_OUT})-?(?P<sub>\d{{2,3}}[A-Z]{{0,2}})[-_ ](?P<n>\d{{1,3}}){_END}", re.I)
CASE_PINS = re.compile(rf"(?<![A-Z0-9.])(?P<n>\d{{1,3}})-(?P<fam>{_FAM}|{_OUT})(?![A-Z])", re.I)


def package_pins(text):
    """A package name -> (family, pin count) or None. 'SOIC-8_L4.9-W3.9-P1.27' -> ('SOIC', 8); 'SOT-23-6' -> ('SOT',
    6); 'TO-252-5' -> ('TO', 5); '8-PowerTDFN' -> ('POWERTDFN', 8). A bare 'SOT-23' or 'TO-220' (the number names
    the outline) -> None."""
    t = str(text or "")
    found = [m for rx in (OUTLINE_PINS, NAME_PINS) for m in rx.finditer(t)]
    if found:
        m = min(found, key=lambda m: m.start())
        fam = m.group("fam").upper()
        if fam in ("SO", "SOIC", "SOP") and POWER_SO.search(t):
            fam = "POWERSO"
        return fam, int(m.group("n"))
    m = CASE_PINS.search(t)
    if m:
        return m.group("fam").upper(), int(m.group("n"))
    return None


def _pads(text):
    """Numbered copper pads of a .kicad_mod: [(number, x, y, w, h)]."""
    return [(str(p[0]), p[1], p[2], p[3], p[4]) for p in B.numbers(text)["pads"] if str(p[0] or "").strip()]


def _pin_key(n):
    """A read's pin number as compared with a land's: upper case, a number's leading zeros dropped (a datasheet that
    prints "01" means pad 1, "A01" ball A1)."""
    n = str(n).strip().upper()
    return re.sub(r"^([A-Z]*)0+(?=[0-9])", r"\1", n)


def read_pins_problem(text, pins, groups=()):
    """The lead and ball numbers a datasheet read lists (pins: datasheet.read_pin_numbers, the read not built) against
    the footprint's pad numbers -> a message, or None (no such pins, or a pad for each). A land with no pad for one of
    them numbers the part otherwise than its datasheet read and the benchmark's maker lands (FDMT800100DC, 110-part
    stand-in 2026-12-08: the read lists the bottom drain pad as 9, after the leads, as every exposed pad is numbered;
    EasyEDA's land numbers it 8 and has no pad 9: built wrong). groups (datasheet.read_pin_groups): leads the read
    joins with the exposed pad; a land that numbers such a group as one pad, with its lowest number and none of the
    others, has them all (KiCad's TDSON-8-1). The read's tab, removed leads and mounting pads are left out of pins."""
    want = [n for n in dict.fromkeys(str(x).strip() for x in pins or () if x is not None) if n]
    if not want:
        return None
    nums = {p[0].strip() for p in _pads(text)}           # the land's numbers as written: "01" or "a1" is not pad 1
    for g in groups or ():                                 # or A1 to the benchmark's scorer; the read's is (its print)
        g = [_pin_key(x) for x in g if str(x or "").strip()] if isinstance(g, (list, tuple)) else []
        if len(g) > 1 and g[0] in nums and not any(x in nums for x in g[1:]):
            want = [n for n in want if _pin_key(n) not in g[1:]]
    miss = [n for n in want if _pin_key(n) not in nums]
    if not miss:
        return None
    more = f" and {len(miss) - 6} more" if len(miss) > 6 else ""
    return (f"no pad {miss[0]}, a lead the datasheet's read lists" if len(miss) == 1 else
            f"no pads {', '.join(miss[:6])}{more}, leads the datasheet's read lists")


def count_problem(text, names):
    """The pin count the package names give against the footprint's pad numbers -> a message, or None (no count known,
    or the pads fit it). An exposed pad or tab numbered count + 1 (or a repeat of a lead's number) fits."""
    got = None
    for n in names:
        got = package_pins(n)
        if got:
            src = str(n)
            break
    if not got:
        return None
    fam, n = got
    nums = {p[0] for p in _pads(text)}
    digits = sorted(int(x) for x in nums if x.isdecimal())
    if not nums:
        return f"no numbered pads, while its package {src!r} has {n} pins"
    if digits and digits[-1] > n + 1:
        return f"pad {digits[-1]}, while its package {src!r} has {n} pins"
    if len(nums) > n + 1:
        return f"{len(nums)} pad numbers, while its package {src!r} has {n} pins"
    missing = [i for i in range(1, n + 1) if str(i) not in nums]
    if fam in FULL_FAMILIES and missing:
        return f"no pad {', '.join(map(str, missing[:4]))}, while its package {src!r} has {n} pins numbered 1-{n}"
    if missing and str(n + 1) in nums:           # a lead's number left out and one past the count used: the tab
        return (f"no pad {', '.join(map(str, missing[:4]))} but a pad {n + 1}, while its package {src!r} has {n} pins: "
                f"numbered otherwise than the maker (a cut lead's number is usually the tab's)")
    return None


def _centred(ps):
    cx = (min(p[1] for p in ps) + max(p[1] for p in ps)) / 2
    cy = (min(p[2] for p in ps) + max(p[2] for p in ps)) / 2
    return [(n, x - cx, y - cy, w, h) for n, x, y, w, h in ps]


def _turned(ps, turn):
    out = []
    for n, x, y, w, h in ps:
        for _ in range(turn):
            x, y, w, h = -y, x, h, w
        out.append((n, x, y, w, h))
    return out


def _near(p, q, tol):
    """Pad p sits on pad q: centres within tol, or p's centre inside q (a piece of a split exposed pad)."""
    return max(abs(p[1] - q[1]), abs(p[2] - q[2])) <= tol or \
        (abs(p[1] - q[1]) <= q[3] / 2 + 1e-9 and abs(p[2] - q[2]) <= q[4] / 2 + 1e-9)


def pads_placed_alike(a, b, tol=PLACE_TOL):
    """Footprint a's pads are b's pads numbered alike: the same pad numbers, and each pad of either sits on a pad of
    the same number in the other, at one of four quarter turns -> (True, how) or (False, why). Pad sizes are not
    compared. A mirrored or otherwise renumbered land fails (pad 1 where the other has pad 4)."""
    try:
        pa, pb = _pads(a), _pads(b)
    except Exception as e:
        return False, f"not readable ({type(e).__name__})"
    if not pa or not pb:
        return False, "no numbered pads"
    na, nb = {p[0] for p in pa}, {p[0] for p in pb}
    if na != nb:
        extra, missing = sorted(na - nb, key=_natural), sorted(nb - na, key=_natural)
        return False, (f"{len(na)} pad numbers, the standard land has {len(nb)}"
                       + (f" (extra {', '.join(extra[:4])})" if extra else "")
                       + (f" (missing {', '.join(missing[:4])})" if missing else ""))
    A, Bc = _centred(pa), _centred(pb)
    if len(nb) > 2 and self_turns(Bc, tol):  # a near-square land (SOT-343, SC-82AB) fits itself turned, renumbered:
        if lands_within(a, b):               # a turned, renumbered pinout would pass on positions alone, so only the
            return True, f"{len(pa)} pads, the same land"    # same land, pad sizes too, is taken
        return False, ("a land that fits itself turned with other pad numbers (near-square): only the very same land "
                       "is taken, and this one's pads differ")
    for turn in range(4):
        R = _turned(A, turn)
        on = lambda p, q: _near(p, q, tol) or _near(q, p, tol)
        if all(any(on(p, q) for q in Bc if q[0] == p[0]) for p in R) and \
                all(any(on(q, p) for p in R if p[0] == q[0]) for q in Bc):
            return True, f"{len(pa)} pads numbered and placed alike" + (f", turned {turn * 90} degrees" if turn else "")
    # the nearest wrong one, for the message: which pad sits furthest from its number's place
    R, worst = A, None
    for p in R:
        d = min(math.hypot(p[1] - q[1], p[2] - q[2]) for q in Bc if q[0] == p[0])
        if worst is None or d > worst[1]:
            worst = (p[0], d)
    return False, f"pads not numbered where the standard land's are (pad {worst[0]} is {worst[1]:.2f} mm from its place)"


def self_turns(ps, tol):
    """A centred land that fits itself turned 90 / 180 / 270 degrees, pads on other numbers' places, within tol but not
    exactly (SOT-343: pad 1 is the wider one; SC-82AB) -> those turns. There a turned, renumbered pinout passes on
    positions alone. A land that is exactly symmetric (SOIC-8 turned 180 degrees) is the same land turned: not one."""
    out = []
    for turn in (1, 2, 3):
        R = _turned(ps, turn)
        moved, fits, exact = False, True, True
        for p in R:
            q = min(ps, key=lambda q: math.hypot(p[1] - q[1], p[2] - q[2]))
            d = max(abs(p[1] - q[1]), abs(p[2] - q[2]))
            if d > tol:
                fits = False
                break
            moved = moved or q[0] != p[0]
            exact = exact and d <= SAME_POS and max(abs(p[3] - q[3]), abs(p[4] - q[4])) <= SAME_SIZE
        if fits and moved and not exact:
            out.append(turn)
    return out


def same_frame(a, b, pitch=SAME_PITCH, span=0.6):
    """Two lands of one package size: the same pitch (the benchmark's measure) and the same spread of pad centres
    (within span mm, either way round: a maker moves pads out along their leads). SC-70-5 against SOT-23-5, 0402 against 0603, MSOP-8 against TSSOP-8 are
    placed alike pad by pad at 0.3 mm but are other packages -> (True, '') or (False, why)."""
    from .eval import score as S
    pa, pb = _pads(a), _pads(b)
    ta, tb = S.pitch([list(p) for p in pa]), S.pitch([list(p) for p in pb])
    if len({p[0] for p in pb}) <= 2:               # a chip's two pads: their spacing is the land's design, not the
        pitch = TWO_PAD_PITCH                       # package's (0805: 1.9 or 2.0 mm); 0402 vs 0603 is 0.6 mm apart
    if (ta is None) != (tb is None) or (ta is not None and abs(ta - tb) > pitch + 1e-9):
        return False, f"pitch {ta} mm, the standard land's {tb} mm"
    ext = lambda ps: sorted((max(p[1] for p in ps) - min(p[1] for p in ps), max(p[2] for p in ps) - min(p[2] for p in ps)))
    ea, eb = ext(pa), ext(pb)
    if max(abs(x - y) for x, y in zip(ea, eb)) > span + 1e-9:
        return False, (f"pad centres spread {ea[0]:.2f} x {ea[1]:.2f} mm, the standard land's {eb[0]:.2f} x "
                       f"{eb[1]:.2f} mm: another size of package")
    return True, ""


def lands_within(a, b, pos=SAME_POS, size=SAME_SIZE):
    """The same land within pos / size mm, pad by pad, at one of four quarter turns -> bool. The pad lists must match
    one for one (a split exposed pad is another land)."""
    try:
        pa, pb = _pads(a), _pads(b)
    except Exception:
        return False
    if not pa or sorted(p[0] for p in pa) != sorted(p[0] for p in pb):
        return False
    from .eval import score as S                 # the pitch as the benchmark measures it: 0.6 vs 0.66 mm is another
    ta, tb = S.pitch([list(p) for p in pa]), S.pitch([list(p) for p in pb])    # 0201 land, though each pad is
    if (ta is None) != (tb is None) or (ta is not None and abs(ta - tb) > SAME_PITCH + 1e-9):   # within 0.05 mm
        return False
    A, Bc = _centred(pa), _centred(pb)
    for turn in range(4):
        left = list(Bc)
        ok = True
        for n, x, y, w, h in _turned(A, turn):
            cand = [q for q in left if q[0] == n]
            q = min(cand, key=lambda q: abs(q[1] - x) + abs(q[2] - y))
            if max(abs(q[1] - x), abs(q[2] - y)) > pos + 1e-9 or max(abs(q[3] - w), abs(q[4] - h)) > size + 1e-9:
                ok = False
                break
            left.remove(q)
        if ok:
            return True
    return False


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(s))]
