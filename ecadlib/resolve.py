"""Fix held parts: rank symbol / footprint candidates for a plan item, convert the chosen one, re-check it.

    python3 -m ecadlib.resolve out/librarian/plan.json list                      # held items and their reasons
    python3 -m ecadlib.resolve out/librarian/plan.json --part NAME show          # one item: halves, pins vs pads
    python3 -m ecadlib.resolve out/librarian/plan.json --part NAME list [--kind symbol|footprint] [--limit N]
    python3 -m ecadlib.resolve out/librarian/plan.json --part NAME choose symbol|footprint ID [--map PIN=PAD ...]
        [--lib DIR ...] [--cache out/http_cache] [--offline] [--json]

Candidates come from the official KiCad library name index (the librarian's cached GitLab index; files fetched
through httpcache), --lib KiCad library dirs (kicad_index), ecadlib's package specs (spec:<name>, built by
footprint_gen) and any `alternatives` the plan item records. Ids: kicad:<Lib>:<Name>, local:<Lib>:<Name>,
spec:<Name>. Names are ranked by the tokens they share with the item (footprint / symbol names, description,
folder, MPN; rare tokens weigh more), an MPN prefix, package and body size, the designator class's usual
libraries and, for connectors, the generic Conn_ symbol for the pad count. The best few are opened and their
pins (or pads) compared with the item's other half the way release_check does; a full match ranks first, and a
near miss gets a suggested pin map (e.g. a USB-C symbol's shield pin S1 onto the footprint's SH pads).
`choose` converts the candidate through kicad_import into <plan dir>/models (like the librarian), updates the
plan item (file, kicad_mod, source, librarian.tried "chosen by user") and librarian_state.json (so a librarian
re-run keeps the choice), then re-runs release_check on that item only. --map remaps symbol pin numbers to pad
numbers (choosing a footprint with --map re-converts the item's KiCad symbol with the map).
API (plain dicts / lists, nothing printed): held(plan), show(plan, part, src), candidates(item, kind, base, src),
choose(plan, part, kind, id, src=..., pin_map=...)."""
import argparse, copy, fnmatch, json, math, os, re, sys
from pathlib import Path

from . import altium_lib as AL, footprint_gen as F, holds as HL, kicad_import as K, librarian as L, messages as M, release_check as RC, rules as RU, sexpr
from .cliutil import shell_word
from .fsutil import build_record, write_text_atomic
from .httpcache import CachedHTTP
from .kicad_index import KiCadIndex, _body, norm_mpn, package_of

KINDS = ("symbol", "footprint")
REF_CLASS = {"Resistors": "R", "Capacitors": "C", "Inductors": "L", "Diodes": "D", "Transistors": "Q",
             "Crystals": "Y", "Connectors": "J", "ICs": "U",
             "Thermistors": "TH", "Varistors": "RV"}
LIB_HINT = {"R": ("Device", "Resistor"), "C": ("Device", "Capacitor"), "L": ("Device", "Inductor"),
            "D": ("Device", "Diode", "LED"), "Q": ("Transistor", "Package_TO"), "Y": ("Device", "Oscillator", "Crystal"),
            "J": ("Connector",)}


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
        """[(id, lib, name, tokens)] for every known name of this kind, plus the token document frequencies."""
        if kind not in self._pools:
            k, ix, rows = self.kicad(), self.index(), []
            names = k.symbols if kind == "symbol" else k.footprints
            rows += [(f"kicad:{lib}:{n}", lib, n) for n, libs in names.items() for lib in libs]
            if kind == "symbol":
                rows += [(f"local:{s.lib}:{s.name}", s.lib, s.name) for s in ix.symbols]
            else:
                rows += [(f"local:{r}", r.split(":")[0], r.split(":")[-1]) for r in ix.footprints]
                local = {r.split(":")[-1] for r in ix.footprints}
                if self.specs and self.specs.is_dir():
                    rows += [(f"spec:{f.stem}", "spec", f.stem) for f in spec_files(self.specs) if f.stem not in local]
            rows = [(i, lib, n, tokens(n)) for i, lib, n in rows]
            df = {}
            for r in rows:
                for t in r[3]:
                    df[t] = df.get(t, 0) + 1
            self._pools[kind] = (rows, df)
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


# ---------------------------------------------------------------- tokens, pins and pads
def tokens(*texts):
    """Lower-case name tokens; '16-pin' / '4Pin' -> '16p', '2x5' == '2x05', '1.27mm' -> 'p1.27mm', plural 's' dropped,
    CamelCase also split (PinHeader -> pinheader, pin, header)."""
    out = set()
    for t in texts:
        t = str(t or "")
        t += " " + re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t) if re.search(r"[a-z][A-Z]", t) else ""   # PinHeader: also pin, header
        s = re.sub(r"(\d+)[- ]?pins?(?![a-z])", r"\1p", t.lower())
        for w in re.split(r"[^a-z0-9.]+", s):
            w = w.strip(".")
            m = re.fullmatch(r"(\d{1,2})x(\d{1,2})", w)
            if m:
                out.add(f"{int(m[1])}x{int(m[2])}")
                continue
            if re.fullmatch(r"p?\d+(\.\d+)?mm", w):
                w = "p" + w.lstrip("p")
            if len(w) >= 3 or re.fullmatch(r"\d+p", w):
                out.add(w)
                if w.endswith("s") and len(w) > 4 and w[:-1].isalpha():
                    out.add(w[:-1])
    return out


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
def _query(item, kind):
    """{token: weight}. For a missing footprint the item's own footprint ref is usually just the MPN (KiCad did not
    know it), so its tokens count half; the description and the other half's KiCad name count fully."""
    par, other = _par(item), ("footprint" if kind == "symbol" else "symbol")
    full = [item.get("description"), par.get("Value"), str((item.get("source") or {}).get(other) or "").split(":")[-1],
            item[other].get("ref")]
    if kind == "symbol":
        full.append(item["folder"].split("/")[-1])
    q = {t: 0.5 for t in tokens(item["footprint"].get("ref"))} if kind == "footprint" else {}
    q.update({t: 1.0 for t in tokens(*full)})
    return q


def _alternatives(item, kind):
    alts = list(item.get("alternatives") or []) + list((item.get("librarian") or {}).get("alternatives") or [])
    out = {}
    for a in alts:
        a = {"id": a} if isinstance(a, str) else a
        if a.get("id") and a.get("kind", kind) == kind:
            out[a["id"]] = a.get("why", "")
    return out


def _name_scores(item, kind, src):
    rows, df = src.pool(kind)
    n, q = len(rows) or 1, _query(item, kind)
    idf = {t: w * math.log(n / df.get(t, 1)) for t, w in q.items()}
    mpn = norm_mpn(re.sub(r"\(.*", "", _par(item).get("Manufacturer Part Number", "") or item["name"]))
    cls = REF_CLASS.get(item["folder"].split("/")[-1], "")
    pkg = package_of(item["footprint"].get("ref"), item.get("description"))
    body = _body(item["footprint"].get("ref")) or _body(item.get("description"))
    out = {}
    for cid, lib, name, toks in rows:
        why, s = [], 0.0
        hit = sorted(q.keys() & toks)
        part = [t for t in q.keys() - toks if len(t) >= 5 and any(t in u or (len(u) >= 5 and u in t) for u in toks)]
        s += sum(idf[t] for t in hit) + 0.5 * sum(idf[t] for t in part)
        if hit or part:
            why.append("shares " + ", ".join(hit + [f"~{t}" for t in part]))
        nm = norm_mpn(name)
        k = len(os.path.commonprefix([nm, mpn]))
        if len(mpn) >= 5 and k >= max(5, int(len(mpn) * 0.6)) and (k == len(nm) or kind == "footprint"):
            s += 8 + 4 * (k == len(mpn))
            why.append(f"MPN prefix {mpn[:k]}")
        elif kind == "footprint" and len(mpn) >= 6 and mpn[:6] in nm:
            s += 4
            why.append(f"name contains {mpn[:6]}")
        if cls in LIB_HINT and lib.startswith(LIB_HINT[cls]) and s:
            s += 1
        for label, rx in (("pitch", r"p\d+(\.\d+)?mm"), ("grid", r"\d+x\d+")):     # stated pitch / pin grid must agree
            want, have = {t for t in q if re.fullmatch(rx, t)}, {t for t in toks if re.fullmatch(rx, t)}
            if want and have and not want & have:
                s -= 10
                why.append(f"{label} {'/'.join(sorted(have))}, not {'/'.join(sorted(want))}")
        if kind == "footprint":
            p = package_of(name)
            if pkg and p:
                s, _ = (s + 3, why.append(f"package {pkg}")) if p == pkg else (s - 10, why.append(f"package {p}, not {pkg}"))
            b = _body(name)
            if body and b:
                s, _ = (s + 2, why.append("body size agrees")) if b == body else (s - 10, why.append(f"body {b[0]}x{b[1]} mm differs"))
        if s > 0:
            out[cid] = (s, why)
    return out


def _generic_connectors(n):
    if n < 1:
        return []
    names = [f"Conn_01x{n:02d}"] + ([f"Conn_02x{n // 2:02d}_Odd_Even", f"Conn_02x{n // 2:02d}_Counter_Clockwise"] if n % 2 == 0 else [])
    return [f"kicad:Connector_Generic:{x}" for x in names]


def candidates(item, kind, base=".", src=None, limit=10, open_=12):
    """Ranked candidates for one half of a plan item: [{id, kind, name, origin, score, why[], count, match,
    pins_without_pad, pads_without_pin, pin_map, current, error?}]. `open_` = how many top names are opened."""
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
                    s += 10; c["why"].append(f"pins match the {'footprint' if kind == 'symbol' else 'symbol'}")
                else:
                    s += 3 * (cmp["pins"] == cmp["pads"]) + 5 * bool(cmp["pin_map"])
                    c["why"].append(f"{cmp['pins']} pins vs {cmp['pads']} pads" + (f": suggest pin_map {cmp['pin_map']}" if cmp["pin_map"] else ""))
        except Exception as e:
            s -= 5
            c["error"] = f"{type(e).__name__}: {e}"
        c["score"] = round(s, 1)
        out.append(c)
    out.sort(key=lambda c: (-c["score"], len(c["id"]), c["id"]))
    return out[:limit]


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
        mpn = _par(item).get("Manufacturer Part Number", "")
        st.update(kind=L.passive_kind(item), passive=L.is_passive_part(item))    # put_sym: the shared R / C / L symbol
        shared = st["kind"] in L.SHARED_KINDS
        notes = []
        sym = K.convert_symbol(got, item["symbol"]["ref"], None if shared else item["footprint"]["ref"],
                               L.kicad_params(mpn, shared, cid.startswith("kicad:")), pin_map, notes)
        if pin_map:
            notes.append("pin map " + ", ".join(f"{a}->{b}" for a, b in pin_map.items()))
        r.put_sym(st, sym, cid, notes,      # a KiCad symbol's power_out / no_connect, for the KiCad export's read-back
                  kicad_types=L.kicad_chain_types(got, pin_map) if cid.startswith(("kicad:", "local:")) else None)
    rec = dict(st[kind], chosen=True)
    if kind == "footprint" and item["footprint"].get("bom_ref"):     # a name fp_share gave: re-runs keep it as the ref
        rec["renamed_from"] = item["footprint"]["bom_ref"]
    if pin_map and kind == "symbol":
        rec["pin_map"] = dict(pin_map)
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
    return dict({x: h[x] for x in ("file", "kicad_mod", "kicad_types", "mount_pads", "model", "pin_map") if h.get(x)},
                source=src or "plan", notes=[], by=it["name"], **({"name": h.get("ref")} if k == "footprint" else {}),
                **({"renamed_from": h["bom_ref"]} if h.get("bom_ref") else {})) if h.get("file") else None


def _last_checks(it, st, was, halves, approve, src, base):
    """A pick ends in the librarian's own last step (librarian.Run.sources_done): what a run asks of a finished part is
    asked of a picked one (review 2026-12-22: the free pass had no symbol, so it never asked who says the package is the
    BOM's SOT-23, and a picked symbol released it). A person's footprint settles the package of this BOM line, a symbol
    does not. was: the build record before the pick; what that step says of it goes first."""
    run = L.Run(base, src.http, None, src.libs, [], rules=RU.load(None, start=base))
    ask = lambda s: run.sources_done(s, *L.given_before(it, s))["verify"]
    if approve and "footprint" in halves:
        st["footprint"]["chosen_for"] = L.package_line(it, L.given_before(it, st)[1])
    gone = ask(dict(copy.deepcopy(was), verify=[]))
    st["verify"] = [v for v in st["verify"] if v not in gone]
    now = ask(dict(copy.deepcopy(st), **{k: dict(st[k], chosen_by="assistant") for k in halves if not approve}))
    said = [v for v in now if v not in st["verify"]]
    item, ln = L.given_before(it, st)[:2]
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
    if pin_map and kind == "footprint":            # the map lives in the symbol: re-convert it
        sid = ((waiting or it).get("source") or {}).get("symbol") or ""
        if not sid.startswith(("kicad:", "local:")):
            raise ResolveError(f"--map with a footprint needs a KiCad symbol to re-convert; {part}'s symbol is from "
                               f"{sid or 'nowhere'}", f"choose a KiCad symbol for {part} first, or leave out --map")
        done.append(("symbol", sid, pin_map))
    if waiting:
        gate.put_in_place(it, waiting)
    if not approve:                            # picking again what the part has changes nothing: not whose pick it is,
        same = [d for d in done if (it.get("source") or {}).get(d[0]) == d[1] and it[d[0]].get("file")    # nor a hold
                and (base / it[d[0]]["file"]).is_file() and _plain_map(it[d[0]].get("pin_map")) == _plain_map(d[2])]
        done = [d for d in done if d not in same]
    st = {"name": part, "tried": [], "review": [], "verify": [], "found": {}, "hint_fp": "", **((state or {}).get(part) or {})}
    for k in KINDS:                            # the build record; a half it has not, or (the record is a waiting change's
        r = st.get(k) or {}                    # and the pick changes the released part) not the released one: the plan's
        if not r or held and done and not waiting and not (r.get("chosen") and r.get("file") == it[k].get("file")
                                                           and r.get("source") == (it.get("source") or {}).get(k)):
            st[k] = _plan_half(it, k)
    before = copy.deepcopy(st), list(it.get("verify") or [])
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
    for k, cid, pm in done:
        try:
            rec = _write(it, k, cid, src, base, pm, others if k == "footprint" else None, gate.released_lands(items))
        except BaseException:
            if waiting:                        # the change waits on as it was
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
    halves, head = [k for k, _, _ in done], gate.ledger.head(part)
    moved = head and gate._bom_edited(it, head)     # its BOM line was corrected: what the pick replaced is not the released
    if done:                                        # part's, so what was said of it goes whatever the gate decides
        _last_checks(it, st, before[0], halves, approve, src, base)
        for e in (it, st) if moved else ():
            RC.clear_doubts(e, it["source"], halves)
    if state is not None:                      # the gate's own release check reads the record's holds from the file
        write_text_atomic(state_f, json.dumps(state, indent=2))
    gate.built = {part}
    gated = gate.settle([it] + [i for i in items if i["name"] in rewritten])
    for r in gated:
        if r["action"] == "hold" and r.get("refused"):
            notes.append(f"change to released {r['part']} r{r['revision']} not applied ({r['summary']}): {r['refused']}; "
                         f"it waits as a held change (ecadlib part show {shell_word(plan)} {shell_word(r['part'])})")
        elif r["action"] == "hold":
            notes.append(f"change to released {r['part']} r{r['revision']} held for a second approval ({r['summary']}): "
                         f"ecadlib part approve {shell_word(plan)} --part {shell_word(r['part'])}")
    if any(r["part"] == part and r["action"] == "hold" for r in gated):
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
        for h in r:
            print(f"{h['name']}  ({h['folder']}){'  missing ' + ' + '.join(h['missing']) if h['missing'] else ''}")
            for e in M.explain_all(h["hold_reasons"]):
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
        for e in M.explain_all(r["hold_reasons"]):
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
            print(f"{k} candidates for {a.part}:")
            for c in cs:
                flag = "match" if c["match"] else "-" if c["match"] is None else "differ"
                print(f"  {c['score']:>5}  {c['id']:<62} {c['count'] if c['count'] is not None else '?':>4} {'pins' if k == 'symbol' else 'pads'}  {flag:<6}"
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
        for e in M.explain_all(r["hold_reasons"]):
            print(f"    held: {e['text']}  next: {e['fix']}")
        for n in r["notes"]:
            print(f"    note: {n}")
    return 0 if r["status"] == "ready" and not gated else 2


if __name__ == "__main__":
    sys.exit(main())
