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

The same is asked of a footprint from the person's own library (own_land_fits, librarian.own_land_clash): there nothing is
rebuilt, a land that is another package's than the one the line names is held.

Pure functions on .kicad_mod text; librarian.src_easyeda decides what to build."""
import functools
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


# ---------------------------------------------------------------- a land of the person's own
# Two pads: how far a land is from a size's land (mm), and by how much another size must be nearer. Measured on KiCad's
# lands at IPC density A, B and C, its hand-solder ones and IPC-SM-782's: a land of the size named is never 0.1 farther
# from it than from another size, another size's land is 0.25 nearer to its own (only 01005 / 0201 and the like are not)
OTHER_SIZE, OTHER_KIND, NO_SIZE = 0.25, 0.6, 0.75


def _two_pads(ps):
    """Two pads -> (the gap between them, the length over both, their width across), or None for any other land."""
    if len(ps) != 2:
        return None
    (_, x, y, w, h), (_, u, v, a, b) = ps
    if abs(x - u) < abs(y - v):
        x, w, h, u, a, b = y, h, w, v, b, a
    c = abs(x - u)
    return c - (w + a) / 2, c + (w + a) / 2, (h + b) / 2


@functools.lru_cache(maxsize=None)
def _standard(name, density=None):
    from . import stdparts as SP
    return tuple(_pads(SP.build(name, density)[0]))


@functools.lru_cache(maxsize=1)
def _two_pad_lands():
    """Every two-pad surface-mount land of the standard table -> {name: its three IPC densities' (gap, length, width)}."""
    from . import stdparts as SP
    return {n: [_two_pads(_standard(n, d)) for d in "ABC"] for n in SP.packages() if re.match(r"(?:R|CP?|L|LED|D|Fuse)_", n)
            and len(_standard(n)) == 2 and "thru_hole" not in SP.build(n)[0]}


def _case(name):
    """What a two-pad land is told apart by: a chip's size, whatever it is for (R_0603 and LED_0603 are one), or its name."""
    m = re.match(r"(?:R|C|L|LED|D|Fuse)_(\d{4,5})_\d{4,5}Metric$", name)
    return m.group(1) if m else name


def _off(own, std):
    """How far a two-pad land is from a standard one: gap and width, and the length over both pads (pads that reach
    farther out, for a hand iron, count a third)."""
    longer = own[1] - std[1]
    return abs(own[0] - std[0]) + (0.3 * longer if longer > 0 else -longer) + abs(own[2] - std[2])


def _shared(own, std):
    """How much of their copper two two-pad lands, both centred, have in common (1: the same land)."""
    both = max(0.0, min(own[1], std[1]) - max(own[0], std[0])) / 2 * min(own[2], std[2])
    return both / ((own[1] - own[0]) / 2 * own[2] + (std[1] - std[0]) / 2 * std[2] - both)


def _two_pads_fit(own, names):
    """A two-pad land against the two-pad standard lands `names` the line can mean -> True, or False: another size's
    land is nearer, or it is nowhere near them. One that lies on their copper more than on any other's is theirs however
    its maker draws it (Vishay's, onsemi's SMA; KiCad's own SMA/SMB universal land)."""
    lands = _two_pad_lands()
    share = lambda n: max(_shared(own, s) for s in lands[n])
    most = max(map(share, names))
    if most >= 0.4 and all(share(n) - most < 0.2 for n in lands if _case(n) not in {_case(m) for m in names}):
        return True
    far = lambda n: min(_off(own, s) for s in lands[n])
    mine = min(map(far, names))
    cases, chip = {_case(n) for n in names}, any(_case(n) != n for n in names)
    for n in lands:
        if _case(n) not in cases and mine - far(n) >= (OTHER_SIZE if (_case(n) != n) == chip and
                                                       (chip or n[:2] == min(names)[:2]) else OTHER_KIND):
            return False
    return mine <= NO_SIZE * max((lands[n][1][0] + lands[n][1][1]) / 2 for n in names)


def _many_pads_fit(own, std, numbered):
    """A land of more pads than two against a standard one, at one of four quarter turns: a pad on each of its places,
    within PLACE_TOL or on the pad, none elsewhere (a pad in the middle of the leads that the standard land lacks is an
    exposed pad), and the leads' pitch and rows as far apart (as same_frame). numbered: the pads also carry its numbers;
    one with a number it does not use (a tab '4' or 'EP') is the pad it sits on."""
    A, S = _centred(own), _centred(std)
    use = {q[0] for q in S}
    inner = [max(abs(q[k]) for q in S) - 0.3 for k in (1, 2)]
    for turn in range(4):
        on, ok = [], True
        for p in _turned(A, turn):
            hit = [q for q in S if (_near(p, q, PLACE_TOL) or _near(q, p, PLACE_TOL)) and
                   (not numbered or p[0] == q[0] or p[0] not in use)]
            if hit:
                on.append((p, min(hit, key=lambda q: math.hypot(p[1] - q[1], p[2] - q[2]))))
            elif not (abs(p[1]) < inner[0] and abs(p[2]) < inner[1]):
                ok = False
                break
        if ok and {id(q) for _, q in on} == {id(q) for q in S} and _rows_fit(on):
            return True
    return False


def _rows_fit(on):
    """Each own pad beside the standard pad it sits on (on): the leads (pads up to 2.5 mm across) have the standard land's
    pitch and spread (SC-70-5 on SOT-23-5 has every pad within 0.3 mm of its place), rows farther apart only as pads that
    reach farther out (a hand-solder SOT-23), and no pad is another kind's by its size (a SOT-223's tab on a TO-252's)."""
    from .eval import score as S
    if any(not q[k] / 3 <= p[k] <= q[k] * 3 for p, q in on if sum(r is q for _, r in on) == 1 for k in (3, 4)):
        return False
    each = sorted(q[3] * q[4] for q in {id(q): q for _, q in on}.values())

    def tab(q):                                              # a SOT-89's, 1.7 mm wide: one piece, or its lead and the tab
        mine = [p[3] * p[4] for p, r in on if r is q]
        return 3 * each[(len(each) - 1) // 2] < q[3] * q[4] <= 3 * sum(mine) and len(mine) <= 3
    leads = [(p, q) for p, q in on if min(q[3], q[4]) <= 2.5 and not tab(q)]
    if len(leads) < 2:
        return True
    a, b = ([list(x[k]) for x in leads] for k in (0, 1))
    ta, tb = S.pitch(a), S.pitch(b)
    if (ta is None) != (tb is None) or ta is not None and abs(ta - tb) > 0.03:
        return False
    ext = lambda ps, k: max(p[k] for p in ps) - min(p[k] for p in ps)
    out = all(_near(q, p, 0) for p, q in leads)              # every standard pad's middle is on the own pad
    return all(-0.6 - 1e-9 <= ext(a, k) - ext(b, k) <= (1.2 if out else 0.6) + 1e-9 for k in (1, 2))


def own_land_fits(text, names, numbered=True):
    """A land from the person's own library (text) against the standard lands `names`, any of which the line can mean ->
    True: it has the pads of one of them, in whatever style (a house's longer or shorter pads); False: of none; None:
    nothing to compare (no numbered pads, or only through-hole parts whose leads are bent as the board wants them)."""
    from . import stdparts as SP
    own = _pads(text)
    names = [n for n in sorted(names) if n.startswith("DIP-") or "thru_hole" not in SP.build(n)[0]]
    if not own or not names:
        return None
    two = [n for n in names if n in _two_pad_lands()]
    if _two_pads(own) and two and "thru_hole" not in text and _two_pads_fit(_two_pads(own), two):
        return True
    return any(_many_pads_fit(own, _standard(n), numbered) for n in names if n not in two)


def pitch(ps):
    """The pads' most common spacing, as the benchmark measures it (0 for a single pad)."""
    from .eval import score as S
    return S.pitch([list(p) for p in ps]) or 0


def may_be(own, apart, pins=0, legs=False, body=()):
    """Whether an own land can be the land of an outline the table has none for: its pitch, and rows as far apart as the body
    puts them (legs stand 0.3 to 3.2 mm over it, a no-lead package's pads at its edge). Test pads, a pad in pieces: the pitch alone."""
    rows, (lo, hi) = [max(p[k] for p in own) - min(p[k] for p in own) for k in (1, 2)], (0.3, 3.2) if legs else (-0.6, 0.6)
    return abs(pitch(own) - apart) <= 0.03 and (len(own) - pins not in (0, 1) or any(lo <= r - b <= hi for r in rows for b in body))


def pads_said(ps):
    """A land's pads in words, for the sentence that sets two lands side by side."""
    two = _two_pads(ps)
    if two:
        return f"2 pads {(two[0] + two[1]) / 2:.2f} mm apart, {two[2]:.2f} mm wide"
    ext, apart = [max(p[k] for p in ps) - min(p[k] for p in ps) for k in (1, 2)], pitch(ps)
    return f"{len(ps)} pad{'s' if len(ps) != 1 else ''}" + (
        f" at {apart:g} mm pitch, {ext[0]:.2f} x {ext[1]:.2f} mm between the outer ones" if apart else "")


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(s))]
