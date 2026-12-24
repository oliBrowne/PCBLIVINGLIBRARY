"""Fix held parts: rank symbol / footprint candidates for a plan item, convert the chosen one, re-check it.

    python3 -m ecadlib.resolve out/librarian/plan.json list                      # held items and their reasons
    python3 -m ecadlib.resolve out/librarian/plan.json --part NAME show          # one item: halves, pins vs pads
    python3 -m ecadlib.resolve out/librarian/plan.json --part NAME list [--kind symbol|footprint] [--limit N]
    python3 -m ecadlib.resolve out/librarian/plan.json --part NAME choose symbol|footprint ID [--map PIN=PAD ...]
        [--lib DIR ...] [--cache out/http_cache] [--offline] [--json]

Candidates come from the official KiCad library name index (the librarian's cached GitLab index; files fetched
through httpcache), --lib KiCad library dirs (kicad_index), ecadlib's package specs (spec:<name>, built by
footprint_gen) and any `alternatives` the plan item records. Ids: kicad:<Lib>:<Name>, local:<Lib>:<Name>,
spec:<Name>. A name is offered only with evidence that it is this part's (`why` says which): the part number or its
maker's series in the name, the package the BOM line names (a footprint), or, for a generic part, a KiCad name whose
every word the line says (D_TVS, TestPoint, Conn_ for the pad count); and never from another class of part's library.
Other words they share, pitch, pin grid and body size only rank them. No evidence, no candidate: no_candidate() says
what to give instead. The best few are opened and their pins (or pads) compared with the item's
other half the way release_check does; a full match ranks first (it says the pin numbers agree, not that it is the
part), and a near miss gets a suggested pin map (e.g. a USB-C symbol's shield pin S1 onto the footprint's SH pads).
`choose` converts the candidate through kicad_import into <plan dir>/models (like the librarian), updates the
plan item (file, kicad_mod, source, librarian.tried "chosen by user") and librarian_state.json (so a librarian
re-run keeps the choice), then re-runs release_check on that item only. --map remaps symbol pin numbers to pad
numbers (choosing a footprint with --map re-converts the item's KiCad symbol with the map).
API (plain dicts / lists, nothing printed): held(plan), show(plan, part, src), candidates(item, kind, base, src),
choose(plan, part, kind, id, src=..., pin_map=...)."""
import argparse, copy, difflib, fnmatch, json, os, re, sys
from pathlib import Path

from . import altium_lib as AL, footprint_gen as F, holds as HL, kicad_import as K, kicad_land_check as KL, librarian as L, messages as M, release_check as RC, rules as RU, sexpr
from .cliutil import shell_word
from .fsutil import build_record, write_text_atomic
from .httpcache import CachedHTTP
from .kicad_index import KiCadIndex, _body, norm_mpn, package_of, split_value

KINDS = ("symbol", "footprint")
REF_CLASS = {"Resistors": "R", "Capacitors": "C", "Inductors": "L", "Diodes": "D", "Transistors": "Q",
             "Crystals": "Y", "Connectors": "J", "ICs": "U",
             "Thermistors": "TH", "Varistors": "RV"}
# the class of part a KiCad library holds, by its name; the libraries of all classes (Device, ecadlib's specs) by the
# part's own name. No class: ICs, modules, switches ... and every IC / transistor package
LIB_CLASS = re.compile(r"(?P<R>Resistor_|Potentiometer_(?:SMD|THT))|(?P<C>Capacitor_)|(?P<L>Inductor_|Ferrite_)|(?P<D>Diode|LED)|"
                       r"(?P<Q>Transistor_|Triac_)|(?P<Y>Crystal|Oscillator)|(?P<J>Connector|TerminalBlock)|(?P<RV>Varistor)")
NAME_CLASS = re.compile(r"(?P<R>R(?=_|$))|(?P<C>CP?(?=_|$))|(?P<L>L(?=_|$)|FerriteBead)|(?P<D>(?:D|LED|DIAC)(?=_|$))|(?P<Q>Q_)|"
                        r"(?P<Y>Crystal|Resonator)|(?P<TH>Thermistor)|(?P<RV>Varistor)|(?P<J>Pin(?:Header|Socket)|USB_|Conn_)")
NO_PART = {"power", "Simulation_SPICE", "Graphic", "Symbol", "Auxiliary_Items", "Calibration_Scale", "Panelization",
           "Fiducial", "NetTie"}                       # drawings and simulation models: no part to buy
WORD_CLASS = (("D", r"\bdiodes?\b|\btvs\b|schottky|zener|\brectifier\b|\bleds?\b"), ("Q", r"mosfet|\btransistor\b|\bbjt\b"),
              ("Y", r"\bcrystal\b|\bresonator\b|\boscillator\b"),       # a part with no class of its own (Misc): by its words
              ("J", r"\bconnector\b|\breceptacle\b|\bpin ?header\b|\bterminal block\b"))


class ResolveError(ValueError):
    """A mistake in what was asked (a part name, a candidate id): one line and a hint, exit 2 (cliutil.friendly)."""
    plain_error = True
    __str__ = Exception.__str__

    def __init__(self, msg, hint=""):
        super().__init__(msg)
        self.hint = hint


class NotInPlan(ResolveError, KeyError):
    """A part name the plan does not have (a KeyError too, for callers that look parts up)."""


class Sources:
    """Where candidates come from. Everything is lazy: nothing is fetched until a candidate list needs it."""

    def __init__(self, cache="out/http_cache", libs=(), offline=False, http=None, specs=L.SPECS, kicad=None):
        self.cache, self.libs, self.specs = Path(cache), [str(l) for l in libs], Path(specs) if specs else None
        self.http = http or CachedHTTP(cache, min_interval=0.5, offline=offline, timeout=60)
        self._kicad, self._index, self._pools = kicad, None, {}

    def kicad(self):
        if self._kicad is None:
            self._kicad = L.KiCadLibrary(self.http, self.cache / "kicad_library_index.json")
        return self._kicad

    def index(self):
        if self._index is None:
            self._index = KiCadIndex(self.libs)
        return self._index

    def pool(self, kind):
        """(rows, index): every known part name of this kind as (id, lib, name, runs, class), and the row numbers by what
        can speak for a name: a run of its characters, its first word, its pin grid or pitch, its package."""
        if kind not in self._pools:
            k, ix, rows = self.kicad(), self.index(), []
            names = k.symbols if kind == "symbol" else k.footprints
            rows += [(f"kicad:{lib}:{n}", lib, n) for n, libs in names.items() for lib in libs if lib not in NO_PART]
            if kind == "symbol":
                rows += [(f"local:{s.lib}:{s.name}", s.lib, s.name) for s in ix.symbols]
            else:
                rows += [(f"local:{r}", r.split(":")[0], r.split(":")[-1]) for r in ix.footprints]
                local = {r.split(":")[-1] for r in ix.footprints}
                if self.specs and self.specs.is_dir():
                    rows += [(f"spec:{f.stem}", "spec", f.stem) for f in spec_files(self.specs) if f.stem not in local]
            rows, by = [(i, lib, n, _runs(n), _class_of(lib, n)) for i, lib, n in rows], {}
            for at, (_, _, n, runs, c) in enumerate(rows):
                word = next((w for w in n.split("_") if re.search(r"[A-Za-z]{3}", w)), "")
                keys = set(runs) | {"w:" + w for w in [word.lower()] + _parts(word)[:1]}
                if c == "J":
                    keys |= {f"{int(x)}x{int(y)}" for x, y in GRID.findall(n)} | {f"p{p}mm" for p in PITCH.findall(n)}
                if len(norm_mpn(n)) >= 12:
                    keys.add("=" + norm_mpn(n))
                if c != "J" and kind == "footprint":
                    keys |= {"p:" + p for p in _packages(n)} | {"p:" + n[:m.start()] for m in re.finditer("_|$", n)}
                for key in keys:
                    by.setdefault(key, set()).add(at)
            self._pools[kind] = (rows, by)
        return self._pools[kind]


def spec_files(specs):
    """The package specs offered as `spec:Name`: package_specs/*.json, then the advanced ones (connectors, headers)."""
    specs = Path(specs)
    return sorted(specs.glob("*.json")) + sorted(f for f in (specs / "advanced").glob("*.json") if not (specs / f.name).is_file())


def spec_file(specs, name):
    """package_specs/<name>.json, else package_specs/advanced/<name>.json; None without a specs folder."""
    if not specs:
        return None
    f = Path(specs) / f"{name}.json"
    return f if f.is_file() or not (Path(specs) / "advanced" / f"{name}.json").is_file() else Path(specs) / "advanced" / f"{name}.json"


# ---------------------------------------------------------------- pins and pads
def symbol_pins(chain, pin_map=None):
    """KiCad symbol chain -> sorted pin numbers (after pin_map) and its properties."""
    sym = K.convert_symbol(chain, pin_map=pin_map, notes=[])
    return sorted({pr[1]["num"] for pr in sym["prims"] if pr[0] == "pin"}), K._props(chain)


def footprint_pads(text):
    """.kicad_mod text -> [(designator, mechanical)]; mechanical as release_check counts it."""
    return [(str(p[1]), not p[1] or p[2] == "np_thru_hole" or bool(RC.MECH_PAD.fullmatch(str(p[1]))))
            for p in sexpr.find(sexpr.parse(text), "pad") if len(p) > 2]


def compare(pins, pads):
    """Pins vs pads with release_check's rule, plus a suggested pin_map for a near miss."""
    pins, every = set(pins), {d for d, _ in pads}
    numbered = {d for d, m in pads if not m}
    nopad, nopin = sorted(pins - every, key=_nat), sorted(numbered - pins, key=_nat)
    res = {"match": bool(pins) and bool(pads) and not nopad and not nopin, "pins": len(pins), "pads": len(numbered),
           "pins_without_pad": nopad, "pads_without_pin": nopin, "pin_map": None}
    free = sorted((every - pins) - {""}, key=_nat)
    if len(nopad) == len(nopin) == 1:                    # one pin, one pad: the only pairing there is. Two or more
        res["pin_map"] = dict(zip(nopad, nopin))         # (B, C, E onto 1, 2, 3) can be paired in several ways, and
        # in sorted order was a guess one "y" accepted (wrong for a SOT-23 transistor; full review 2026-11-10)
    elif len(nopad) == 1 and len(free) == 1 and not nopin:
        res["pin_map"] = {nopad[0]: free[0]}
    return res


def _nat(s):
    return [int(p) if p.isdecimal() else p for p in re.split(r"(\d+)", str(s))]


def _par(item):
    return {p["name"]: p["value"] for p in item.get("parameters", [])}


def _path(base, p):
    return RC._path(base, p)


def item_pins(item, base):
    """Pin numbers of the item's current .SchLib, or None."""
    f = _path(base, item["symbol"].get("file"))
    if not f or not f.exists():
        return None
    from .kicad_export import _pick
    syms = AL.read_schlib(f)[1]
    try:                                       # a library of many: the symbol the plan names
        syms = [_pick(syms, item["symbol"].get("ref"), f, "symbol")] if syms else []
    except ValueError:                         # not in the file (the release check holds it): no pins known
        return None
    return sorted({r["num"] for s in syms for r in s["records"] if r.get("RECORD") == "2"}, key=_nat)


def item_pads(item, base):
    """[(designator, mechanical)] of the item's current footprint (.kicad_mod, else .PcbLib), or None."""
    f = _path(base, item["footprint"].get("file"))
    if not f or not f.exists():
        return None
    km = RC._kicad_mod(item, base, f)
    if km:
        return footprint_pads(km.read_text(encoding="utf-8"))
    from .kicad_export import _pick
    fps = AL.read_pcblib(f)                    # a file that does not read raises, as in item_pins
    try:                                       # a library of many: the footprint the plan names
        fp = _pick(fps, item["footprint"].get("ref"), f, "footprint")
    except ValueError:                         # not in the file (the release check holds it): no pads known
        return None
    pads = [r for r in fp["records"] if r["type"] == "pad"]
    return [(p["designator"], not p["designator"] or (p["hole"] and not p["plated"]) or bool(RC.MECH_PAD.fullmatch(p["designator"])))
            for p in pads]


# ---------------------------------------------------------------- loading a candidate
def load(cid, kind, src, rules=None):
    """Candidate id -> (KiCad text or symbol chain, extra) without writing anything.
    symbol: (chain, None); footprint: (kicad_mod text, height_mm or None). rules: the library rules (IPC density
    for spec: candidates); None = ecadlib's own."""
    origin, _, ref = cid.partition(":")
    if kind == "symbol":
        if origin == "kicad":
            return K.load_symbol(ref, src.http)[0], None
        if origin == "local":
            lib, name = ref.split(":", 1)
            f = next((p for r in src.libs for p in Path(r).rglob(f"{lib}.kicad_sym")), None) or \
                next((p for r in src.libs for p in Path(r).rglob(f"{name}.kicad_sym")), None)
            if not f:
                raise FileNotFoundError(f"{cid}: no {lib}.kicad_sym under --lib")
            return K.load_symbol(f"{f}:{name}", None)[0], None
    else:
        if origin == "kicad":
            return K.load_footprint(ref, src.http)[0], None
        if origin == "local":
            hit = src.index().footprints.get(ref)
            if not hit:
                raise FileNotFoundError(f"{cid}: not in the --lib footprints")
            spec = spec_file(src.specs, ref.split(':')[-1])
            hm = json.loads(spec.read_text(encoding="utf-8")).get("height_max") if spec and spec.exists() else None
            return Path(hit["path"]).read_text(encoding="utf-8"), (F.dim(hm)[2] if hm else None)
        if origin == "spec":
            f = spec_file(src.specs, ref)
            if f is None or not f.is_file():
                raise FileNotFoundError(f"{cid}: no package spec {ref}.json in {src.specs} (or its advanced/ folder)")
            spec = json.loads(f.read_text(encoding="utf-8"))
            return F.build(spec, RU.density_for(spec, rules or RU.DEFAULTS))[0], (F.dim(spec["height_max"])[2] if spec.get("height_max") else None)
    raise ResolveError(f"unknown {kind} candidate id {cid!r}", "use kicad:Lib:Name, local:Lib:Name or spec:Name "
                       "(`ecadlib resolve PLAN --part PART list` shows the candidates with their ids)")


# ---------------------------------------------------------------- ranking
def _class_of(lib, name):
    m = (NAME_CLASS if lib in ("Device", "spec", "standard") else LIB_CLASS).match(name if lib in ("Device", "spec", "standard") else lib)
    return "" if not m or name.startswith("TestPoint") else m.lastgroup


def item_class(item):
    """R C L D Q Y J TH RV, "U" (an IC) or "" (not known) for a plan item: its folder, else the words of its line."""
    cls = REF_CLASS.get(item["folder"].split("/")[-1], "")
    text = f"{item.get('description') or ''} {_par(item).get('Value') or ''}"
    return cls or next((c for c, rx in WORD_CLASS if re.search(rx, text, re.I)), "")


def _runs(text):
    """'MCP73831T-2ACI/OT' -> ['MCP', '73831', 'T', '2', 'ACI', 'OT']: compared run by run, a number is never cut (the
    TPS62160 is no TPS62162)."""
    return re.findall(r"\d+|[A-Z]+", str(text or "").upper().replace("\u00b5", "U").replace("\u03bc", "U"))


COUNTED = re.compile(r"(?i)(?:pin|box|idc)?[ _-]*(?:header|socket|conn(?:ector)?|terminal|jumper|pins?|plug|jack|screw)[ _-]*\d{1,2}(?:x\d{1,2})?")
#                                                     # 'Header 2', 'PinHeader 1x04': a word and a pin count, no part number


def _numbers(item):
    """[(text, own)] that can hold the part's number: the part number and the Value, whole and word by word ("FTDI: FT2232D",
    "D_BAT54C"; a distributor's order code stands beside the KiCad name in the Value: 895-FT231XS-R, FT231XS), and the first
    word of the description when both are empty (own=True; a line without one is named by its designator, TP4). And the
    pieces of the BOM's own footprint name, which is often named after the part or its series (SRN6045TA_SMD_Inductor,
    CONN-TH_B2B-PH-K-S): own=False."""
    par, fp = _par(item), item["footprint"]
    mpn = re.sub(r"\(.*", "", par.get("Manufacturer Part Number", "") or "").strip()
    split = lambda t, at=r"[_\s,;:]+": [w for w in re.split(at, str(t or "")) if w]
    whole = [str(t).strip() for t in (mpn, par.get("Value")) if str(t or "").strip()]
    texts = [(t, True) for t in whole] + [(w, True) for t in whole for w in split(t)[:6] if w != t]
    texts += [(w, False) for t in (fp.get("bom_ref"), fp.get("ref")) for w in split(str(t or "").split(":")[-1], r"[_\s,;()]+")]
    texts += [(w, True) for w in split(item.get("description"))[:1] if not whole]
    out = {}
    for t, own in texts:
        t = str(t or "").strip()
        if own and t == mpn and len(re.sub(r"\D", "", t)) >= 6:           # digits only: 61300811121, 282834-2
            out.setdefault(t, own)
        elif len(norm_mpn(t)) >= 4 and re.search(r"[A-Za-z]", t) and re.search(r"\d", t) and (
                split_value(t)[0] is None or re.fullmatch(r"(?i)\d+n\d{3,}[a-z]*", t)):      # (1n4148, 2n7002: no nanofarads)
            if own and t in whole or not re.search(r"(?i)\d ?mm$|^\d+metric$|^[PLWHDT]?[\d.]+(?:x[\d.]+)*$|^L[\d.]+-W", t) \
                    and not _packages(t, diode=True):
                out.setdefault(t, own)                # (10uF 25V is a value; P2.54mm, 1608Metric a size, SOD-123 a package)
    return list(out.items())


def _stem(text):
    """How many of the part number's first runs name its series: up to its first number of 3 digits or more (TL432, W25Q128,
    USB4110), else its first number that makes 5 characters (BAT54), else all it takes to make 5 (B2B-PH)."""
    runs = _runs(text)
    long = next((i + 1 for i, r in enumerate(runs) if r.isdigit() and len(r) >= 3), 0)
    size = lambda n: sum(map(len, runs[:n]))
    ends = [n for n in range(max(long, 1), len(runs) + 1) if size(n) >= 5]
    return next((n for n in ends if runs[n - 1].isdigit()), ends[0] if ends else 0) if not long or size(long) < 5 else long


def _same_series(text, name_runs, whole=False, maker=False):
    """How many runs a KiCad name shares with a part number, from the number's start (0: not its series). The number's
    first '-' group is a series too (ABM8-25.000MHZ -> ABM8). A name that starts with the maker's or the family's words
    counts from where the number starts in it (L_Bourns_SRN6045TA); whole, a symbol's: only right at its start or after its
    maker's (Inolux_IN-PI554FCH), never its package at the end (XC6SLX4-CSG225), and a name with another long number is
    another part (MSP430F2013 for an MSP430G2553)."""
    runs, need = _runs(text), _stem(text)
    head = _runs(re.split(r"[-/ ]", text.strip())[0])
    if not whole and len(head) > 1 and sum(map(len, head)) >= 4 and head[0].isalpha():
        need = min(need or len(head), len(head))
    best = 0
    for i in range(len(name_runs)) if need else ():
        if name_runs[i] == runs[0] and (not whole or i == 0 or i == 1 and maker or name_runs[i:i + len(runs)] == runs and len("".join(runs)) >= 7):
            n = next((k for k, (x, y) in enumerate(zip(runs, name_runs[i:])) if x != y), min(len(runs), len(name_runs) - i))
            best = max(best, n)
    if best < need or not any(r.isdigit() for r in runs[:best]) or \
            whole and {r for r in name_runs if r.isdigit() and len(r) >= 3} - set(runs):
        return 0
    return best


def _alternatives(item, kind):
    alts = list(item.get("alternatives") or []) + list((item.get("librarian") or {}).get("alternatives") or [])
    out = {}
    for a in alts:
        a = {"id": a} if isinstance(a, str) else a
        if a.get("id") and a.get("kind", kind) == kind:
            out[a["id"]] = a.get("why", "")
    return out


GRID = re.compile(r"(?<![\d.])(\d{1,2})[xX](\d{1,2})(?![\d.]| ?mm)")     # 2x05 pins; 3.2x2.5 or 1x2mm is a body
PITCH = re.compile(r"(?i)(?<![\d.])P?([12]\.\d\d?|0\.\d+|[2-9]\.\d\d)(?= ?mm)")   # P1.27mm, '2.54 mm'
NAMED_PITCH = re.compile(r"(?<![A-Za-z\d.])P(\d+(?:[.,]\d+)?) ?mm")                   # a land's name: P0.4mm, P5.0mm, P10.00mm
TYPED = re.compile(r"(?i)\b(?:usb|hdmi|type|micro|mini)[ _-]*(?:\d(?:\.\d)?[ _-]*)?(?:type[ _-]*|micro[ _-]*|mini[ _-]*)?([a-d])\b|"
                   r"\b([a-d])[ _-]type\b")                               # USB-C, Micro-B, 'B type'
NO_FAMILY = {"type", "series", "horizontal", "vertical", "straight", "angled", "side", "entry"}   # words any connector may have


def _parts(word):
    """'MountingHole' -> ['mounting', 'hole']; 'USB2.0' -> ['usb', '2', '0']."""
    return [p.lower() for p in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", word)]


def _said(name, words, grids, typed=()):
    """The words of a KiCad name the BOM line says, and those it does not: 'D_TVS' for "TVS Diode, 43V, SMC" (the class
    letter in front is no word), 'USB_B' only for a line that says USB B or type B (typed; the A of USB4105-GF-A is none),
    'MountingHole' for "mounting hole"."""
    yes, no = [], []
    for w in re.sub(r"^[RCLDQ]_(?=.)", "", name).split("_"):
        grid = GRID.fullmatch(w)
        parts = _parts(w)
        said = f"{int(grid[1])}x{int(grid[2])}" in grids if grid else w.lower() in (typed if w in ("A", "B", "C", "D") else words) \
            or len(parts) > 1 and set(parts) <= words
        if said or w != "Receptacle":                  # (KiCad's word for every socket: USB_C_Receptacle for "USB-C")
            (yes if said else no).append(w)
    return yes, no


def _packages(*texts, diode=False):
    """The packages the texts name, by the readers the librarian uses: {its name for comparing: as shown}."""
    out = {}
    for t in texts:
        p = package_of(t)
        out.update({p: p} if p else {})
        out.update({f"{k}{n}": f"{k}-{n}" for k, n, _, _ in L._families_named(t)})
        out.update({n: n for n in L._lands_named(t, diode)})
    return out


def _outline(*texts):
    """The body size a text gives: '3.9x4.9mm', or EasyEDA's 'L4.9-W3.9'."""
    for t in texts:
        m = re.search(r"(?<![A-Z])L(\d+(?:\.\d+)?)-W(\d+(?:\.\d+)?)", str(t or ""))
        b = tuple(sorted((float(m.group(1)), float(m.group(2))))) if m else _body(t)
        if b:
            return b


def _name_scores(item, kind, src):
    """{id: (score, why)}: every known name with evidence that it is this part's (see the module docstring), its score to
    rank them. A word they happen to share is none: the folder's "ICs" made ICS-43434, a microphone, the first symbol
    for two of three held ICs, and "voltage" a warning sign a footprint (audit 2026-12-21, U3)."""
    rows, by = src.pool(kind)
    cls, fp, par, lib = item_class(item), item["footprint"], _par(item), src.kicad()
    texts = [str(t) for t in (fp.get("ref"), fp.get("bom_ref"), item.get("description"), par.get("Value")) if t]
    other = str((item.get("source") or {}).get("footprint" if kind == "symbol" else "symbol") or "").split(":")[-1]
    line = " ".join(texts + [other, item["name"]]).replace("_", " ")
    words = set(re.findall(r"[a-z0-9.+]+", line.lower())) | {p for w in re.findall(r"[A-Za-z]+", line) for p in _parts(w)}
    grids = {f"{int(x)}x{int(y)}" for x, y in GRID.findall(line) + re.findall(r"(?i)[a-z](\d{1,2})x(\d{1,2})(?!\d)", line)} \
        or {f"1x{int(p)}" for p in re.findall(r"(?i)(?<![\d.])(\d{1,2})[ -]?(?:pins?|p|ways?|pos|positions?)\b", line)}
    pitch, typed = {f"p{p}mm" for p in PITCH.findall(line)}, {(x or y).lower() for x, y in TYPED.findall(line)}
    mm = lambda t, any_=False: {float(p.replace(",", ".")) for p in NAMED_PITCH.findall(t.replace("_", " ")) + (PITCH.findall(t) if any_ else [])}
    pitches = mm(line), mm(line, True)                # (for a chip only a land's own P0.5mm, never another size in its text)
    pkgs = _packages(*texts, diode=cls == "D") if kind == "footprint" else {}
    body, numbers, named = _outline(*texts), _numbers(item), {}
    for text, own in numbers:                         # the librarian's own matching of a number to a KiCad name
        ref, how = lib.find_symbol(text) if own and kind == "symbol" else (
            own and not COUNTED.fullmatch(text) and lib.footprint_by_mpn(text), "in its name")
        cut = re.search(r"ordering suffix '(\d)", how or "") and re.search(r"\d$", str(ref)) and "-" + how.split("'")[1] not in text
        if ref and not cut:
            named.setdefault(f"kicad:{ref}", f"part number {text}: {how}")
    if other and kind == "footprint":                 # (the symbol found carries the part's own name)
        numbers = numbers + [(t, False) for t in [other] if len(norm_mpn(t)) >= 5]
    lands = set()
    for t in (fp.get("bom_ref"), fp.get("ref"), *([par.get("Value")] if kind == "symbol" else [])):   # the BOM names a KiCad
        t = norm_mpn(str(t or "").split(":")[-1])                       # land itself, whole or with a word after it (..._custom)
        n = next((n for n in range(len(t), 11, -1) if "=" + t[:n] in by and not (t[n - 1:n].isdigit() and t[n:n + 1].isdigit())), 0)
        lands |= by["=" + t[:n]] if n and (kind == "footprint" or n == len(t)) else set()
    at = set().union(lands, *(by.get((_runs(t) or [""])[0], ()) for t, _ in numbers), *(by.get("w:" + w, ()) for w in words),
                     *(by.get("p:" + p, ()) for p in pkgs), *(by.get(g, ()) for g in grids or pitch if cls == "J"))
    at |= {i for r in named for i in by.get((_runs(r.split(":")[-1]) or [""])[0], ()) if rows[i][0] == r}
    out, best = {}, 0
    for i in at:
        cid, libname, name, runs, c = rows[i]
        own_class = not c or c == cls or cls in ("TH", "RV") and c == "R"
        s, why = 0.0, []
        maker = kind == "symbol" and bool(L.MAKER_NAMED.fullmatch(name))
        shared, text, own = max(((_same_series(t, runs, kind == "symbol", maker) if o or own_class else 0, t, o) for t, o in numbers),
                                key=lambda x: (x[0], x[2]), default=(0, "", False))
        if i in lands:
            s, why = 25.0, [f"the BOM names this {kind}"]
        elif cid in named:
            s, why = 20.0, [named[cid]]
        elif shared:
            stem = "".join(_runs(text)[:shared])
            s = 6 + 4 * difflib.SequenceMatcher(None, norm_mpn(text), norm_mpn(name)).ratio()
            why = [f"the same series {stem}" if own else f"the BOM's footprint name has {stem}"]
            best = max(best, len(stem))
        pk = next((p for p in pkgs if i in by.get("p:" + p, ())), None) if c and own_class or not c and (
            libname.startswith("Package_") or not cid.startswith("kicad:")) else None      # (no fuse for an 0402 resistor)
        if pk:
            s, why = s + 5, why + [f"package {pkgs[pk]}"]
        yes, no = _said(name, words, grids, typed) if c == cls or not cls else ([], [])     # a generic part, named by the line's
        if not s and any(re.search(r"[A-Za-z]{3}", w) for w in yes) and not any(re.search(r"\d\d", w) and not GRID.search(w)
                                                                                for w in yes):       # own words, no number
            if kind == "symbol" and all(re.fullmatch(r"GND\d+", w) for w in no) or c == cls == "J" and len(yes) >= 3:
                s, why = s + 5 + len(yes) / 2 - len(no), why + ["the BOM line says " + " ".join(yes)]
        if not s and kind == "footprint" and len(yes) > 1 and not no and any(re.search(r"[A-Za-z]{3}", w) for w in yes) \
                and (c == cls or re.search(rf"(?i)\b{re.escape(name.split('_')[0])}\b", line)):  # (no D_1206 for Fuse_1206)
            s, why = 5 + len(yes) / 2, ["the BOM line says " + " ".join(yes)]          # (every word: Heatsink_38x38mm)
        have = {k: v for k, v in (("grid", {f"{int(x)}x{int(y)}" for x, y in GRID.findall(name)} if c == "J" else ()),
                                  ("pitch", mm(name))) if v}
        pitch = pitches[c == "J"]
        agree = [k for k, want in (("grid", grids), ("pitch", pitch)) if want & have.get(k, set())]
        if cls == "J" and agree and (name.startswith("Conn_") if kind == "symbol" else
                                     any(len(p) >= 4 and p in words - NO_FAMILY for w in name.split("_") for p in _parts(w))):
            s, why = s + 2 + len(agree), why + ["the same pin " + " and ".join(agree)]
        if s <= 0:
            continue
        for label, want in (("grid", grids), ("pitch", pitch)):          # stated on both sides: must agree
            if want and have.get(label) and not want & have[label]:
                s, why = s - 10, why + [f"{label} {'/'.join(map(str, sorted(have[label])))}, not {'/'.join(map(str, sorted(want)))}"]
        b = _outline(name) if kind == "footprint" and body else None
        if b:
            s, why = (s + 2, why + ["body size agrees"]) if b == body else (s - 10, why + [f"body {b[0]}x{b[1]} mm differs"])
        if s > 0:                                     # (ecadlib's own copy of a land comes after KiCad's)
            out[cid] = (s + len(words & {p for w in name.split("_") for p in _parts(w)}) / 4 - (libname == "spec"), why,
                        len("".join(_runs(text)[:shared])) if shared and cid not in named and i not in lands and not pk else None)
    # of the names of a series only those that agree with the part number longest (SM04B-SRSS, not SM04B-GHS)
    return {cid: (s, why) for cid, (s, why, stem) in out.items() if stem is None or stem == best}


def no_candidate(item, kind):
    """What a person reads when nothing has evidence: what to give so that ecadlib can find or draw the part."""
    from .altium365 import mpn_of
    has = "number, series or package" if kind == "footprint" else "number or series"
    give = "a link to its datasheet" if mpn_of({"parameters": item.get("parameters")}) else "its part number"
    return f"No good {kind} candidate: no library name has this part's {has}. Add {give} to the BOM line, then run again."


def _generic_connectors(n):
    if n < 1:
        return []
    names = [f"Conn_01x{n:02d}"] + ([f"Conn_02x{n // 2:02d}_Odd_Even", f"Conn_02x{n // 2:02d}_Counter_Clockwise"] if n % 2 == 0 else [])
    return [f"kicad:Connector_Generic:{x}" for x in names]


def candidates(item, kind, base=".", src=None, limit=10, open_=12):
    """Ranked candidates for one half of a plan item: [{id, kind, name, origin, score, why[], count, match,
    pins_without_pad, pads_without_pin, pin_map, current, error?}]. `open_` = how many top names are opened. match: the
    pin numbers are the other half's (any 2-pin part's are), no evidence that it is the part. A symbol the line only
    describes (D_TVS), or one of the series for another package, goes when its pin count is not the part's."""
    if kind not in KINDS:
        raise ResolveError(f"kind must be one of {KINDS}")
    src = src or Sources()
    other = item_pads(item, base) if kind == "symbol" else item_pins(item, base)
    scored = _name_scores(item, kind, src)
    pool_ids = {r[0] for r in src.pool(kind)[0]}
    forced = {}
    for cid, why in _alternatives(item, kind).items():
        forced[cid] = (4.0, [f"recorded by the librarian{': ' + why if why else ''}"])
    cur = (item.get("source") or {}).get(kind)
    if cur and cur.startswith(("kicad:", "local:", "spec:")):
        forced.setdefault(cur, (0.0, ["current choice"]))
    if kind == "symbol" and REF_CLASS.get(item["folder"].split("/")[-1]) == "J" and other:
        for cid in _generic_connectors(len({d for d, m in other if not m})):
            if cid in pool_ids:
                forced.setdefault(cid, (3.0, [f"generic connector for {len({d for d, m in other if not m})} pads"]))
    for cid, (s, why) in forced.items():
        s0, w0 = scored.get(cid, (0.0, []))
        scored[cid] = (s0 + s, why + w0)
    top = sorted(scored.items(), key=lambda kv: (-kv[1][0], len(kv[0]), kv[0]))
    top = [kv for kv in top if kv[0] in forced] + [kv for kv in top if kv[0] not in forced][:max(open_ - len(forced), open_ // 2)]
    other_fp = str((item.get("source") or {}).get("footprint") or "").partition(":")[2]
    filters = _fp_filters(item, src) if kind == "footprint" else []
    leads = _leads(item) if kind == "symbol" and other is None else None
    out = []
    for cid, (s, why) in top:
        c = {"id": cid, "kind": kind, "name": cid.split(":")[-1], "origin": cid.split(":")[0], "why": list(why),
             "count": None, "match": None, "pins_without_pad": [], "pads_without_pin": [], "pin_map": None, "current": cid == cur}
        try:
            got, _ = load(cid, kind, src)
            if kind == "symbol":
                pins, props = symbol_pins(got)
                c["count"] = len(pins)
                if other_fp and props.get("Footprint", "").split(":")[-1] == other_fp.split(":")[-1]:
                    s += 3; c["why"].append("its default footprint is the item's footprint")
                if other_fp and _filter_hit(props.get("ki_fp_filters", ""), other_fp):
                    s += 2; c["why"].append("its footprint filter accepts the item's footprint")
                cmp = compare(pins, other) if other is not None else None
            else:
                pads = footprint_pads(got)
                c["count"] = len({d for d, m in pads if not m})
                if filters and _filter_hit(" ".join(filters), cid.partition(":")[2]):
                    s += 2; c["why"].append("the symbol's footprint filter accepts it")
                cmp = compare(other, pads) if other is not None else None
            if cmp:
                c.update({k: cmp[k] for k in ("match", "pins_without_pad", "pads_without_pin", "pin_map")})
                if cmp["match"]:
                    s += 10; c["why"].append(f"same pin count as the {'footprint' if kind == 'symbol' else 'symbol'}")
                else:
                    s += 3 * (cmp["pins"] == cmp["pads"]) + 5 * bool(cmp["pin_map"])
                    c["why"].append(f"{cmp['pins']} pins vs {cmp['pads']} pads" + (f": suggest pin_map {cmp['pin_map']}" if cmp["pin_map"] else ""))
            guess = not why[0].startswith(("part number", "recorded", "generic connector", "current"))
            if kind == "symbol" and guess and (
                    cmp and not cmp["match"] and not cmp["pin_map"] and _class_of(cid.split(":")[1], c["name"]) != "J"
                    or leads and c["count"] not in (leads, leads + 1)):      # (+ 1: an exposed pad)
                continue
        except Exception as e:
            s -= 5
            c["error"] = f"{type(e).__name__}: {e}"
        c["score"] = round(s, 1)
        out.append(c)
    out.sort(key=lambda c: (-c["score"], len(c["id"]), c["id"]))
    return out[:limit]


def _leads(item):
    """The lead count of the package the BOM line names (SOT-89-3: 3), or None: for a part with no footprint yet."""
    from . import stdparts as SP
    fp = item["footprint"]
    for t in (fp.get("ref"), fp.get("bom_ref"), item.get("description")):
        counts = {n for _, n, _, _ in L._families_named(t)} | {(SP.packages().get(x) or {}).get("pin_count") for x in
                                                             L._lands_named(t, item_class(item) == "D")}
        if len(counts) == 1 and None not in counts:
            return counts.pop()


def _fp_filters(item, src):
    """ki_fp_filters of the item's symbol when it came from a KiCad library."""
    sid = str((item.get("source") or {}).get("symbol") or "")
    if not sid.startswith(("kicad:", "local:")):
        return []
    try:
        return symbol_pins(load(sid, "symbol", src)[0])[1].get("ki_fp_filters", "").split()
    except Exception:
        return []


def _filter_hit(filters, fp_ref):
    lib, _, name = fp_ref.rpartition(":")
    for f in str(filters or "").split():
        if fnmatch.fnmatchcase(f"{lib}:{name}" if ":" in f else name, f):
            return True
    return False


# ---------------------------------------------------------------- plan access and choosing
def _load_plan(plan):
    from .kicad_export import load_plan            # some other JSON file: "not a librarian plan" (PlanError)
    return load_plan(plan)


def _item(items, part):
    it = next((i for i in items if i["name"] == part), None)
    if not it:
        import difflib
        near = difflib.get_close_matches(str(part), [i["name"] for i in items], 3)
        raise NotInPlan(f"{part!r} is not in the plan", (f"did you mean {', '.join(near)}? " if near else "") +
                        "names are the plan's Part Numbers (`ecadlib resolve PLAN list` shows the held ones)")
    return it


def missing(item):
    return [k for k in KINDS if not item[k].get("file")]


def held(plan):
    """Held items: [{name, folder, missing[], hold_reasons[], source{}}]."""
    return [{"name": i["name"], "folder": i["folder"], "missing": missing(i), "hold_reasons": i.get("hold_reasons", []),
             "source": i.get("source") or {}} for i in _load_plan(plan) if i.get("status") == "held"]


def show(plan, part):
    """One item: status, reasons, each half's ref/file/source and the pins-vs-pads comparison."""
    base, it = Path(plan).parent, _item(_load_plan(plan), part)
    pins, pads = item_pins(it, base), item_pads(it, base)
    return {"name": it["name"], "status": it.get("status"), "hold_reasons": it.get("hold_reasons", []),
            "description": it.get("description"), "folder": it["folder"], "missing": missing(it),
            "symbol": dict(it["symbol"], source=(it.get("source") or {}).get("symbol"), pins=pins),
            "footprint": dict(it["footprint"], source=(it.get("source") or {}).get("footprint"),
                              pads=[d for d, _ in pads] if pads is not None else None),
            "pins_vs_pads": compare(pins, pads) if pins is not None and pads is not None else None,
            "tried": (it.get("librarian") or {}).get("tried", []), "review": (it.get("librarian") or {}).get("review", [])}


def _write(item, kind, cid, src, base, pin_map=None, others=None, released=None):
    """Convert candidate `cid` into <base>/models like the librarian; returns the librarian-style half record.
    others: {PcbLib path: footprint record} of the plan's other parts: a footprint file one of them uses is shared only
    when the pads are the same, else the chosen footprint gets its own name (fp_share), so it never rewrites theirs.
    released: change_gate.released_lands."""
    rules = RU.load(None, start=base)              # the house rules (layers, density), as the librarian uses them
    r = L.Run(base, src.http, None, src.libs, [], rules=rules)
    r.written.update(others or {})
    r.released = released or {}
    st = {"name": item["name"], "symbol": None, "footprint": None}
    got, height = load(cid, kind, src, rules)
    if kind == "footprint":
        r.put_fp(st, got, item["footprint"]["ref"], cid, src.http if cid.startswith("kicad:") else None, height, "package spec")
    else:
        st.update(kind=L.passive_kind(item), passive=L.is_passive_part(item))    # put_sym: the shared R / C / L symbol
        r.put_picked_sym(st, item, got, cid, pin_map)
    rec = dict(st[kind], chosen=True)
    if kind == "footprint" and item["footprint"].get("bom_ref"):     # a name fp_share gave: re-runs keep it as the ref
        rec["renamed_from"] = item["footprint"]["bom_ref"]
    return rec


def _plain_map(pm):
    """A pin map without the pairs that map a number to itself (None: nothing is mapped)."""
    return {a: b for a, b in (pm or {}).items() if str(a) != str(b)} or None


def _assistant_picks(it, state, items, halves, rewritten, gated, approve, base, was):
    """After a pick was applied: an assistant's (approve False) holds the part for a person, and so does each part whose
    symbol file it rewrote (`rewritten`), unless change control holds that one already; a person's pick ends such a
    hold on every part that now uses it. In the plan and in the build record, so a re-run keeps it. A pick that wrote the
    same file changes no other part and leaves a ready part ready. was: {part: (status, {half: file hash})} before."""
    from .rebuild import norm_sha
    held = {r["part"] for r in gated if r["action"] == "hold"}
    others = [i for i in items if i is not it and i["name"] in rewritten and i["name"] not in held] \
        if "symbol" in halves else []
    pick = {k: HL.assistant_pick(k, {"source": it["source"][k], "pin_map": it[k].get("pin_map")}) for k in halves}
    for i in [it] + others:
        st = (state or {}).get(i["name"])
        for k in halves if i is it else ["symbol"]:
            status, sha = was[i["name"]]
            if not approve and sha.get(k) and sha[k] == norm_sha(base / i[k]["file"]) and (i is not it or status == "ready"):
                continue
            for e in (i, st):
                if e is None:
                    continue
                verify = [v for v in e.get("verify") or []
                          if (HL.ASSISTANT_PICK.match(str(v)) or [None, None])[1] != k]
                if not approve:
                    verify.append(pick[k])
                if verify or "verify" in e:
                    e["verify"] = verify
            if st is not None and st.get(k):
                st[k].pop("chosen_by", None)
                if not approve and i is it:           # (another part built onto the file again gets this record's copy)
                    st[k]["chosen_by"] = "assistant"


def _plan_half(it, k):
    """One half of a build record as the plan item has it (None: it has no file)."""
    h, src = it.get(k) or {}, (it.get("source") or {}).get(k)
    return dict({x: h[x] for x in ("file", "kicad_mod", "kicad_types", "pin_names", "mount_pads", "model", "pin_map") if h.get(x)},
                source=src or "plan", notes=[], by=it["name"], **({"name": h.get("ref")} if k == "footprint" else {}),
                **({"renamed_from": h["bom_ref"]} if h.get("bom_ref") else {})) if h.get("file") else None


def _last_checks(it, st, was, halves, approve, src, base):
    """A pick ends in the librarian's own last step (librarian.Run.sources_done): what a run asks of a finished part is
    asked of a picked one (review 2026-12-22: the free pass had no symbol, so it never asked who says the package is the
    BOM's SOT-23, and a picked symbol released it). A person's footprint settles the package of this BOM line, a symbol
    does not. was: the build records before the pick, the part's and that of a change of it which waits; what that step says of them goes
    first."""
    run = L.Run(base, src.http, None, src.libs, [], rules=RU.load(None, start=base))
    ask = lambda s: run.sources_done(s, *L.given_before(it, s))["verify"]
    if approve and "footprint" in halves:
        st["footprint"]["chosen_for"] = L.package_line(it, L.given_before(it, st)[1])
    gone = [v for w in was for v in ask(dict(copy.deepcopy(w), verify=[]))]
    gone += [v for v in (*st["verify"], *(it.get("verify") or [])) if HL.PICK_ASKS.match(str(v))]       # (asked of any symbol picked before)
    st["verify"] = [v for v in st["verify"] if v not in gone]
    now = ask(dict(copy.deepcopy(st), **{k: dict(st[k], chosen_by="assistant") for k in halves if not approve}))
    said = [v for v in now if v not in st["verify"]]
    item, ln = L.given_before(it, st)[:2]
    run.drawn_as(st, ln)
    own = L.line_clashes(dict(copy.deepcopy(st), verify=[]), item, ln, {}, L.passive_kind(item, ln))
    st["rerun_clashes"] = [v for v in said if v in own]    # the BOM line's own words against the pick: every run asks
    #                          them again, with or without a part search, so putting the line right ends the hold
    st["verify"] += said
    it["verify"] = [v for v in it.get("verify") or [] if v not in gone and v not in said] + said


def _waiting(gate, part, held):
    """The change a pick goes onto when the part's last build (held: its digest) waits for approval: the one a corrected
    BOM line made, since the released part is the old line's (never the picked land under the old line's symbol). None:
    the pick changes the released part."""
    prop = gate.line_change(part) if held else None
    if prop and prop.get("digest") != held:    # an edit by hand took the place of the part built from the line
        raise ResolveError(f"{part}: its BOM line changed ({prop['edited']}) and an edit made by hand waits in the place "
                           "of the part built from it", f"build the part again first (run the BOM with --refresh {part})")
    return prop


def _asks_land(gate, it, held, state):
    """The symbol (its build record) that a person picked for a released part and that waits with a question about its footprint or package, or
    None. The footprint a person picks next is the answer, so the two are one pick: on the released part alone it would be the new land under
    the symbol that was to be replaced, and the question would stay. So it is where the released part has that symbol and what waits is the
    same one drawn anew (librarian.picked_sym_again). Not one your assistant picked: nobody said yes to that yet."""
    from . import change_gate as CG
    prop, rec = gate.open_change(it["name"]) if held else None, ((state or {}).get(it["name"]) or {}).get("symbol") or {}
    same = rec.get("source") == (it.get("source") or {}).get("symbol")
    if not prop or prop.get("digest") != held or not rec.get("chosen") or not (same or rec.get("chosen_by") == "person") \
            or not str(rec.get("source")).startswith(("kicad:", "local:")) \
            or same and gate.same_half(prop, gate.ledger.head(it["name"]), "symbol"):       # (only its footprint waits: nothing to draw)
        return None
    asked = [*CG.asked_of(prop), *((it.get("verify") or []) if same else [])]
    return rec if any(HL.PICK_ASKS.match(str(q)) or HL.PACKAGE_ASKS.search(str(q)) for q in asked) else None


WAITS_FOR_YOU = "assistant, not approved"      # chosen_by of a half your assistant picked for a released part, while its change waits


def choose(plan, part, kind, candidate_id, base=None, src=None, pin_map=None, user=None, approve=True):
    """Use candidate_id for one half of a plan item, write plan.json (and librarian_state.json when present), re-run
    release_check on that item. Returns {name, status, hold_reasons, warnings, file, source, notes, pins_vs_pads}.
    A released part goes through change control (#105): the choice is `user`'s approval (default: approvals.identity),
    so it is released as a new revision, or held for a second person under [change] approvers = 2. Parts sharing an
    overwritten symbol file go with it; a footprint file another part uses is never overwritten (fp_share: the same
    pads share it, other pads get their own name). The result's "change" lists what the gate did. approve=False (an MCP agent that named
    no person): the choice is nobody's approval, so a change to a released part is held for a person to approve, and any
    other part is built with the pick but held (holds.assistant_pick) until a person releases it or picks that half."""
    if kind not in KINDS:
        raise ResolveError(f"kind must be one of {KINDS}")
    plan, src = Path(plan), src or Sources()
    base = Path(base) if base else plan.parent
    items = _load_plan(plan)
    it = _item(items, part)
    state_f = base / "librarian_state.json"
    state = build_record(base) if state_f.exists() else None
    from . import approvals as AP, change_gate as CG
    gate = CG.Guard(plan.parent, "resolve", base=base, chosen_by=AP.identity(user, cwd=plan.parent) if approve else None)
    gate.begin(items)
    held = gate.build_held(part)               # the build record describes that change, the plan the released part
    waiting = _waiting(gate, part, held)
    done = [(kind, candidate_id, pin_map if kind == "symbol" else None)]
    asks = _asks_land(gate, it, held, state) if kind == "footprint" and approve and not waiting else None
    if kind == "footprint" and (pin_map or asks):  # the map lives in the symbol: re-convert it
        sid = (asks or {}).get("source") or ((waiting or it).get("source") or {}).get("symbol") or ""
        if not sid.startswith(("kicad:", "local:")):
            raise ResolveError(f"--map with a footprint needs a KiCad symbol to re-convert; {part}'s symbol is from "
                               f"{sid or 'nowhere'}", f"choose a KiCad symbol for {part} first, or leave out --map")
        done.append(("symbol", sid, pin_map or asks.get("pin_map")))
    if waiting:
        gate.put_in_place(it, waiting)
    if not approve:                            # picking again what the part has changes nothing: not whose pick it is,
        same = [d for d in done if (it.get("source") or {}).get(d[0]) == d[1] and it[d[0]].get("file")    # nor a hold
                and (base / it[d[0]]["file"]).is_file() and _plain_map(it[d[0]].get("pin_map")) == _plain_map(d[2])]
        done = [d for d in done if d not in same]
    st = {"name": part, "tried": [], "review": [], "verify": [], "found": {}, "hint_fp": "", **((state or {}).get(part) or {})}
    head, prop, out = gate.ledger.head(part), gate.open_change(part) if held else None, gate.picks_out(part, st) if held else {}
    for k in KINDS:                            # the build record; a half it has not, or (the record is a waiting change's
        r = st.get(k) or {}                    # and the pick changes the released part) not the released one: what the part's
        if not r or held and done and not waiting:                                      # own picks were, or the plan's
            own = lambda x: x.get("chosen") and x.get("file") == it[k].get("file") and x.get("source") == (it.get("source") or {}).get(k)
            its = gate.same_half(prop, head, k) if prop else not r.get("pin_map")       # (the plan does not say whose pin map it has)
            st[k] = next((dict(x) for x in (out.get(k) or {}, r if its else {}) if own(x)), None) or _plan_half(it, k)
            if r and st[k] and not st[k].get("chosen"):
                st[k].pop("pin_map", None)     # (the plan item keeps the map of the change that waits)
    before = copy.deepcopy(st), list(it.get("verify") or [])
    if was := gate.released_picks(part, before[0]):
        st["released_picks"] = was
    last, was_built = (state or {}).get(part) or {}, [before[0]]
    if held and all(last.get(k) for k in KINDS) and any(last[k] != st[k] for k in KINDS):     # (what the last run asked, it asked of these)
        was_built.append(dict(before[0], **{k: copy.deepcopy(last[k]) for k in KINDS}))
    if state is not None and part in state:
        state[part] = st
    shared_with = lambda k: [i["name"] for i in items if i is not it and i[k].get("file") and
                             i[k]["file"] == os.path.relpath(base / "models" / ("SchLib" if k == "symbol" else "PcbLib") /
                                                             f"{AL.file_stem(it[k]['ref'])}.{'SchLib' if k == 'symbol' else 'PcbLib'}", base).replace(os.sep, "/")]
    shared = shared_with(kind) if kind == "symbol" and done else []
    rewritten = {n for k, _, _ in done if k == "symbol" for n in shared_with(k)}   # parts whose symbol file this overwrites
    from .rebuild import norm_sha
    was = {i["name"]: (i.get("status"), {k: norm_sha(base / i[k]["file"]) for k in KINDS if i[k].get("file")})
           for i in items if i is it or i["name"] in rewritten}
    others = {}                                # the other parts' footprint files: shared only with the same pads
    for i in items:
        f = i is not it and (i.get("footprint") or {}).get("file")
        if f:
            rec = ((state or {}).get(i["name"]) or {}).get("footprint") or {}
            same = rec.get("file") == f and rec.get("by") and not gate.build_held(i["name"])
            # hash "": the pads are read from the file, where a revert may have put an older land back
            others[str(base / f)] = dict(rec, hash="") if same else dict(
                {k: v for k, v in i["footprint"].items() if k in ("file", "kicad_mod")}, by=i["name"],
                name=i["footprint"].get("ref"), source=(i.get("source") or {}).get("footprint"),
                **({"renamed_from": i["footprint"]["bom_ref"]} if i["footprint"].get("bom_ref") else {}))
    notes = [] if done else [f"{part} already has the {kind} {candidate_id}: nothing changed"]
    if asks:
        notes.append(f"with the symbol {sid}, which you picked before and which waited for its footprint")
    for k, cid, pm in done:
        try:
            rec = _write(it, k, cid, src, base, pm, others if k == "footprint" else None, gate.released_lands(items))
        except BaseException:
            if waiting or asks:                # the change waits on as it was
                gate.take_back(part)
            raise
        it[k]["file"] = rec["file"]
        if k == "footprint":
            it[k]["kicad_mod"] = rec.get("kicad_mod")
            shared = [i["name"] for i in items if i is not it and (i.get("footprint") or {}).get("file") == rec["file"]]
            if rec.get("name") and rec["name"] != it[k].get("ref"):     # another part's file has other pads: own name
                old = it[k]["ref"]
                it[k]["bom_ref"], it[k]["ref"] = it[k].get("bom_ref") or it[k]["ref"], rec["name"]
                rec["renamed_from"] = it[k]["bom_ref"]
                srec = st.get("symbol") or {}
                sf = base / it["symbol"]["file"] if it["symbol"].get("file") else None
                if sf and sf.is_file() and not any(h == "symbol" for h, _, _ in done) and srec.get("by", part) == part \
                        and AL.relink_schlib(sf, old, rec["name"]):    # its footprint link: the new name, as the
                    note = f"footprint link {rec['name']} (the BOM's {old} is another footprint)"   # librarian relinks
                    if srec:
                        srec.setdefault("notes", []).append(note)
                    notes.append(f"symbol {note}")
                    rewritten.update(shared_with("symbol"))      # parts sharing that symbol file: settled, re-checked
        if pm:
            it[k]["pin_map"] = dict(pm)
        else:
            it[k].pop("pin_map", None)
        lib = it.setdefault("librarian", {"tried": [], "review": [], "notes": []})
        if k == "footprint":                                    # what a look at the maker's drawing said of the pads replaced
            no = None if approve else KL.earlier_no(st)         # (a person settles it; else kept for a run that meets those
            for e in (lib, st):                                 # pads again)
                e.pop("land_check", None)
                e.pop("land_before", None)
            if no:
                st["land_before"] = no
        if pm or (it.get("source") or {}).get(k) != cid:       # no longer KiCad's own symbol on the land it names
            for e in (lib, st):
                e.pop("kicad_pair", None)
        it.setdefault("source", {"symbol": None, "footprint": None})[k] = cid
        msg = f"resolve: {k} {cid} chosen by {'user' if approve else 'your assistant'}" + (f" (pin map {pm})" if pm else "")
        lib.setdefault("tried", []).append(msg)
        notes += rec.get("notes", [])
        st[k] = rec
        st["tried"].append(msg)
    if shared:
        notes.append(f"{kind} file is shared with {', '.join(shared)}: " +
                     (f"they now use this {kind} too" if kind == "symbol" else "the same pads"))
    halves = [k for k, _, _ in done]
    unsaid = [] if not waiting else list(halves) if not approve else [k for k in KINDS if k not in halves and (st.get(k) or {}).get(
        "chosen_by") == WAITS_FOR_YOU and not gate.same_half(waiting, head, k)]       # what of the change of a corrected line is your
    for k in unsaid:                                # assistant's, and nobody has said yes to: a person's pick of the other half does not let it out
        st[k]["chosen_by"] = "assistant"
    moved = head and gate._bom_edited(it, head)     # its BOM line was corrected: what the pick replaced is not the released
    if done:                                        # part's, so what was said of it goes whatever the gate decides
        _last_checks(it, st, was_built, halves, approve, src, base)
        for e in (it, st) if moved else ():
            RC.clear_doubts(e, it["source"], halves)
        for e in (it, st) if unsaid else ():
            e["verify"] = [*e["verify"], *(HL.assistant_pick(k, st[k]) for k in unsaid)]
    if state is not None:                      # the gate's own release check reads the record's holds from the file
        write_text_atomic(state_f, json.dumps(state, indent=2))
    gate.built, gate.halves = {part}, tuple(halves)
    gated = gate.settle([it] + [i for i in items if i["name"] in rewritten])
    if state is not None and held and not waiting and head and not any(r["part"] == part for r in gated) and gate.build_held(part):
        # what the part has already, picked while another build waits or was refused: the record stays that one's, with this pick for the part
        state[part] = dict(last, released_picks={"revision": head["revision"], "halves": {**out, **{k: st[k] for k in halves}}})
    for r in gated:
        if r["action"] == "hold" and r.get("refused"):
            notes.append(f"change to released {r['part']} r{r['revision']} not applied ({r['summary']}): {r['refused']}; "
                         f"it waits as a held change (ecadlib part show {shell_word(plan)} {shell_word(r['part'])})")
        elif r["action"] == "hold":
            notes.append(f"change to released {r['part']} r{r['revision']} held for a second approval ({r['summary']}): "
                         f"ecadlib part approve {shell_word(plan)} --part {shell_word(r['part'])}")
    if any(r["part"] == part and r["action"] == "hold" for r in gated):
        for k in halves if not waiting or approve else ():               # (whose pick waits: _asks_land, `unsaid`)
            st[k]["chosen_by"] = "person" if approve else WAITS_FOR_YOU
        if not moved:                          # the released part stays as it was, so what was said of the pick goes
            it["verify"] = before[1]
            st.update(verify=before[0]["verify"], rerun_clashes=before[0].get("rerun_clashes") or [])
    else:                                                                     # applied, not held by change control:
        for e in (it, (state or {}).get(part)):                                # a doubt about the half it replaced goes
            if e is not None:
                RC.clear_doubts(e, it["source"], halves)
        _assistant_picks(it, state, items, halves, rewritten, gated, approve, base, was)
    if state is not None:                      # the build record first: the release check reads its holds from the file
        write_text_atomic(state_f, json.dumps(state, indent=2))
    RC.apply([it] + [i for i in items if i["name"] in rewritten], base)   # the parts sharing the overwritten file are
                                                                          # re-checked too: their old `ready` no longer holds
    write_text_atomic(plan, json.dumps(items, indent=2))
    L.refresh_review(plan, items)              # review.md / .csv / .html say what the plan now says
    from . import timing                       # a person picked a part: review time runs to here
    timing.mark_review(plan.parent, f"choose {kind}")
    pins, pads = item_pins(it, base), item_pads(it, base)
    return {"name": part, "status": it["status"], "hold_reasons": it["hold_reasons"],
            "warnings": it["release_check"]["warnings"], "file": it[kind]["file"], "source": it["source"][kind],
            "notes": notes, "pins_vs_pads": compare(pins, pads) if pins is not None and pads is not None else None,
            "change": [{k: r[k] for k in ("part", "action", "revision", "summary")} for r in gated]}


# ---------------------------------------------------------------- CLI
def _pin_map(pairs):
    out = {}
    for p in pairs or []:
        a, sep, b = p.partition("=")
        if not sep or not a or not b:
            raise SystemExit(f"--map wants PIN=PAD, got {p!r}")
        out[a] = b
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fix held plan items: rank symbol/footprint candidates, choose one, re-check")
    ap.add_argument("plan")
    ap.add_argument("--part", help="plan item (Part Number); without it, `list` shows the held items")
    ap.add_argument("--lib", action="append", default=[], help="local KiCad library dir (repeatable)")
    from .firstrun import default_cache    # <workspace>/http_cache when a workspace is set up
    ap.add_argument("--cache", default=default_cache())
    ap.add_argument("--offline", action="store_true", help="use the HTTP cache only")
    ap.add_argument("--json", action="store_true", help="print the API result as JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ls = sub.add_parser("list", help="held items, or with --part the candidates for its missing half")
    ls.add_argument("--kind", choices=KINDS, help="default: the missing half (both when neither is missing)")
    ls.add_argument("--limit", type=int, default=10)
    sub.add_parser("show", help="one item: halves, sources, pins vs pads, hold reasons")
    ch = sub.add_parser("choose", help="use a candidate for one half of --part")
    ch.add_argument("kind", choices=KINDS)
    ch.add_argument("id", help="kicad:Lib:Name, local:Lib:Name or spec:Name")
    ch.add_argument("--map", action="append", metavar="PIN=PAD", help="symbol pin number -> pad number (repeatable)")
    a = ap.parse_args(argv)
    emit = (lambda r: print(json.dumps(r, indent=2))) if a.json else None
    src = lambda: Sources(a.cache, a.lib, a.offline)
    if a.cmd == "list" and not a.part:
        r = held(a.plan)
        if emit:
            return emit(r) or 0
        by = {i["name"]: i for i in _load_plan(a.plan)}
        for h in r:
            print(f"{h['name']}  ({h['folder']}){'  missing ' + ' + '.join(h['missing']) if h['missing'] else ''}")
            for e in M.explain_all(h["hold_reasons"], by[h["name"]]):
                print(f"    {e['text']}" + (f" {e['note']}" if e["note"] else "") + f"\n      next: {e['fix']}")
        print(f"{len(r)} held")
        return 0
    if not a.part:
        ap.error(f"{a.cmd} needs --part")
    if a.cmd == "show":
        r = show(a.plan, a.part)
        if emit:
            return emit(r) or 0
        print(f"{r['name']}: {r['status']}  ({r['folder']}) {r['description'] or ''}")
        for k in KINDS:
            h = r[k]
            n = h.get("pins") if k == "symbol" else h.get("pads")
            print(f"  {k:<9} {h['ref']}  file={h.get('file') or '-'}  from={h.get('source') or '-'}"
                  + (f"  {len(n)} {'pins' if k == 'symbol' else 'pads'}" if n is not None else ""))
        c = r["pins_vs_pads"]
        if c:
            print(f"  pins vs pads: {'match' if c['match'] else 'pins without pad ' + str(c['pins_without_pad']) + ', pads without pin ' + str(c['pads_without_pin'])}"
                  + (f"; suggest --map {' --map '.join(f'{x}={y}' for x, y in c['pin_map'].items())}" if c and c["pin_map"] else ""))
        for e in M.explain_all(r["hold_reasons"], _item(_load_plan(a.plan), a.part)):
            print(f"  held: {e['text']}\n        next: {e['fix']}")
        return 0
    if a.cmd == "list":
        plan = _load_plan(a.plan)
        it, s = _item(plan, a.part), src()
        kinds = [a.kind] if a.kind else (missing(it) or list(KINDS))
        r = {k: candidates(it, k, Path(a.plan).parent, s, a.limit) for k in kinds}
        if emit:
            return emit(r) or 0
        for k, cs in r.items():
            print(f"{k} candidates for {a.part}:" if cs else no_candidate(it, k))
            for c in cs:
                flag = "same pin count" if c["match"] else "-" if c["match"] is None else "differ"
                print(f"  {c['score']:>5}  {c['id']:<62} {c['count'] if c['count'] is not None else '?':>4} {'pins' if k == 'symbol' else 'pads'}  {flag}"
                      f"{'  (current)' if c['current'] else ''}")
                print(f"         {'; '.join(c['why'])}" + (f"  ERROR {c['error']}" if c.get("error") else ""))
                if c["pin_map"]:
                    print(f"         suggest: --map {' --map '.join(f'{x}={y}' for x, y in c['pin_map'].items())}")
        return 0
    from .approvals import cli_plan_lock
    with cli_plan_lock(a.plan):                # the web UI may be recording into this plan right now
        r = choose(a.plan, a.part, a.kind, a.id, src=src(), pin_map=_pin_map(a.map))
    # change control: the choice of a released part may be held (refused by the release check, or waiting for a
    # second person); the released version then stays, so the part is not "now ready" with the choice
    gated = next((c for c in r.get("change") or [] if c["part"] == a.part and c["action"] == "hold"), None)
    if emit:
        emit(r)
    elif gated:
        print(f"{a.part}: {a.kind} <- {r['source']}: held, not applied; the released revision r{gated['revision']} stays "
              f"({gated['summary']})")
        for n in r["notes"]:
            print(f"    note: {n}")
    else:
        print(f"{a.part}: {a.kind} <- {r['source']} ({r['file']}); now {r['status']}")
        for e in M.explain_all(r["hold_reasons"], _item(_load_plan(a.plan), a.part)):
            print(f"    held: {e['text']}  next: {e['fix']}")
        for n in r["notes"]:
            print(f"    note: {n}")
    return 0 if r["status"] == "ready" and not gated else 2


if __name__ == "__main__":
    sys.exit(main())
