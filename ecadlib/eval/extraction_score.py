"""How accurately was the datasheet read? Every fact of a read (extraction.json / answer.json) against the truth.

    python -m ecadlib.eval.extraction_score DIR [--set 110|aside] [--half tune|check|both] [--parts] [--facts VERDICT ...]
                                            [--pins read|app] [--against DIR2] [--md FILE] [--json FILE] [--show-check]

This is neither "ready" (would the part be released?) nor "footprint right" (are the pads KiCad's?): it asks whether each
value was taken correctly from the maker's datasheet. DIR is any run: a folder holding <part>.extraction.json files
(anywhere below it) or an assistant pool (<part>-<key>/answer.json + job.json; the first reads only).

Fact kinds
  pin_number  one per pin of the truth: is the number in the read; one more per number the read has and the truth has not
  pin_name    one per named pin of the truth
  package     family, pin_count, body (both sizes together), pitch: up to four per part
  land        the maker's recommended land / hole pattern: one per printed value, or for a pad table one per pad for its
              place, its size (SMD) and its hole

Verdicts
  right     the read says what the truth says
  wrong     the hand-checked truth says otherwise (or the datasheet has no such pin)
  missing   the datasheet has the fact and the read does not
  disputed  only KiCad says otherwise and nobody has looked at the page: NOT counted as an error, listed to be settled
  unknown   no source of truth for this fact

Truth, most trusted first; every fact carries the source that judged it
  hand      extraction/hand.json (values seen on the rendered page, with the page number) and the eval set's errata
  kicad     KiCad's symbol of the exact part, and the footprint it names. It only ever confirms: a difference is
            "disputed" until a hand entry settles it, because KiCad is wrong or spelled another way often enough
hand.json, per part: pins {number: [accepted names]}, pins_all (that is the whole list), pins_elsewhere (the pin list is a
separate document), optional_pins (drawn, not numbered), not_pins; package {family, pin_count, body, pitch}; land {value} with
[low, high] as printed or {"any": [...]}, or pads [[num, x, y, w, h, drill]]; false = looked, the datasheet does not print it;
page; doc: beginnings of the sha256 of the PDF it was read off. A read of another edition is judged without the entry.
Judged on the pin names: the same after typesetting (case, spaces, bars' spelling, _ - . , brackets); one of the names the pin
lists; for KiCad only also GND/VSS, VIN/VI, VOUT/VO, EP/PAD, KiCad's short form, op-amp signs, a pad named by its net. A lost or
added overbar is always a difference.
A land that differs from KiCad's is "unknown", never "disputed": KiCad works most lands out from the package.

The part numbers of the set-aside set are split by a fixed hash into "tune" and "check" (half_of). Per-part results of the
check half are never printed or written unless --show-check asks for them: look at it only to measure, never to fix."""
import argparse
import copy
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from .. import datasheet as D
from ..kicad_index import norm_mpn
from . import runner as R, score as S

HERE = Path(__file__).with_name("extraction")
VERDICTS = ("right", "wrong", "missing", "disputed", "unknown")
KINDS = ("pin_number", "pin_name", "package", "land")
TOL_MM = 0.03            # a printed value copied by hand against the read's, after rounding inch drawings to mm
TOL_KICAD_BODY = S.NAME_BODY_TOL     # KiCad's names round the body (4.4x5 for 4.9-5.1)
TOL_PITCH = 0.011
TOL_PAD = 0.06           # a pad table against a footprint's pads (KiCad rounds to 0.05)
SALT = "ecadlib-extraction-aside-1222"               # never change: it would move parts between the halves


def half_of(mpn):
    """'tune' or 'check', fixed by the part number alone."""
    return "check" if hashlib.sha256(f"{SALT}:{norm_mpn(mpn)}".encode()).digest()[0] & 1 else "tune"


# ------------------------------------------------------------------------------------------------ the reads
def _ext_of_answer(a):
    """An assistant's answer.json through the same parser a paid answer goes through."""
    return D.parse_message({"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(a)}]})


def spec_of(ext, part):
    """(the read's numbers in mm, the review lines): only the app's unit conversion and land arithmetic."""
    review = []
    try:
        return D.to_spec(copy.deepcopy(ext["package"]), part, "", "score", 0, review)[0], review
    except Exception as e:                            # noqa: BLE001 -- a read we cannot convert is still a read
        return {}, [f"to_spec failed: {e!r}"]


def load_reads(folder):
    """{part: read}; a read is {part, ext, spec, pages, file, error}."""
    root = Path(folder)
    if "hidden_DO_NOT_TUNE" in str(root.resolve()):
        raise SystemExit("that folder is hidden test data: not opened")
    if not root.is_dir():
        raise SystemExit(f"{folder}: no such folder")
    out = {}
    for f in sorted(root.rglob("*.extraction.json")):
        j = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(j.get("extraction"), dict):
            continue
        off = j.get("page_offset")
        out[j["part"]] = _read(j["part"], j["extraction"], f, pages=off if isinstance(off, list) else None,
                               doc=(j.get("pdf") or {}).get("sha256") or "")
    pool = {}
    for f in sorted(root.rglob("answer.json")):
        job = f.with_name("job.json")
        if not job.is_file():                         # an answer whose question nobody saved: not known which part
            continue
        o = json.loads(job.read_text(encoding="utf-8"))
        if re.match(r"(check|pins)-", str(o.get("key") or "")):          # the cross-check's reads, not the first read
            continue
        pool.setdefault(o["part"], []).append((bool(o.get("wider")), o.get("n_pages") or 0, f.parent.name, f, o))
    for part, fs in pool.items():                     # asked again: the last, widest request is the one that is used
        f, job = max(fs, key=lambda x: x[:3])[3:]
        key = re.match(r"[0-9a-f]{16}(?=-|$)", str(job.get("key") or ""))    # the pool's key begins with the PDF's sha256
        sent = job.get("datasheet_pages")
        try:
            out.setdefault(part, _read(part, _ext_of_answer(json.loads(f.read_text(encoding="utf-8-sig"))), f,
                                        sent if isinstance(sent, list) else None, key.group(0) if key else ""))
        except (D.DatasheetError, ValueError) as e:
            out.setdefault(part, {"part": part, "ext": None, "spec": {}, "pages": None, "file": str(f), "error": str(e),
                                  "doc": key.group(0) if key else ""})
    return out


def _read(part, ext, f, pages=None, doc=""):
    spec, review = spec_of(ext, part)
    return {"part": part, "ext": ext, "spec": spec, "review": review, "pages": pages, "file": str(f), "error": "", "doc": doc}


def with_final_pins(read):
    """The read with the pins the app built from it (<part>.json next to the read): lost overbars put back and the like."""
    f = Path(read["file"])
    f = f.with_name(f.name.replace(".extraction.json", ".json"))
    if not read.get("ext") or not f.is_file() or str(f) == read["file"]:
        return read
    pins = json.loads(f.read_text(encoding="utf-8")).get("pins") or []
    return dict(read, ext=dict(read["ext"], pins=pins)) if pins else read


# ------------------------------------------------------------------------------------------------ the truth
FAMILY = [   # KiCad / JEDEC package names -> one word per kind of outline; body, pitch and pins tell the rest apart
    ("bga", r"BGA|WLCSP|CSP|WLB"), ("qfp", r"QFP"),
    ("no-lead", r"QFN|DFN|(?<![A-Z])[UWVX]*SON(?![A-Z])|TDSON|LGA|PQFN|LFCSP|HX2QFN"),
    ("dpak", r"TO-?252|TO-?263|D2?-?PAK|LFPAK|SOT-?669|SOT-?1210|PPAK"),
    ("sot", r"SOT|SC-?\d\d|VESM"), ("dip", r"DIP(?!SW)|CDIP"),
    ("so", r"SO-?\d|SOIC|SOP|SO-|SO\d"), ("to-tht", r"TO-?2[24]\d|TO-?92|TO-?3\d?\b|TO-?126"),
    ("bridge", r"BRIDGE|GUFP|GBU|KBU"), ("crystal", r"CRYSTAL|OSCILLATOR|XTAL|RESONATOR"), ("inductor", r"^L_|INDUCTOR"),
    ("connector", r"JACK|XLR|JST|MOLEX|HIROSE|USB|TAG-?CONNECT|PINHEADER|HEADER|SPEAKON|MICROSD|TERMINALBLOCK|_1X\d|_2X\d|\d{2}-?PH|-EH|GHS|PHD"),
    ("switch", r"SW_|SWITCH|BUTTON|EVQ"), ("relay", r"RELAY"), ("pot", r"POTENTIOMETER"), ("battery", r"BATTERY"), ("led", r"^LED"),
]


def family_of(name, ptype=None):
    n = str(name or "").upper().split(":")[-1]
    for fam, rx in FAMILY:
        if re.search(rx, n):
            return fam
    return {"qfn": "no-lead", "qfp": "qfp", "bga": "bga", "connector": "connector", "pin_header": "connector"}.get(ptype)


def kicad_package(name, numbers):
    """What KiCad's footprint says of the package: {family, pin_count: [allowed], body, pitch}."""
    pads = [p for p in (numbers or {}).get("pads") or []]
    nums = {p[0] for p in pads if p[0] and not re.fullmatch(r"(?i)MP\d*|SH\d*|S\d*", p[0])}
    ep = set(S.ep_numbers({"pads": pads})) if len(nums) > 4 else set()
    counts = {len(nums), len(nums - ep)}
    m = re.search(r"-(\d+)(?:-\d+)?-1EP(?=_|$)", name.split(":")[-1])
    if m:
        counts = {int(m.group(1)), len(nums - ep)}
    b = S.NAME_BODY_RX.search(name.split(":")[-1])
    p = re.search(r"_P(\d+(?:\.\d+)?)mm", name)
    pitch = float(p.group(1)) if p else None          # not from the pads: two leads and a tab, a jack ... have no one pitch
    return {"family": family_of(name), "pin_count": sorted(counts - {0}) or None,
            "body": sorted((float(b.group(1)), float(b.group(2)))) if b else None, "pitch": pitch}


def load_hand(path=None):
    return json.loads((Path(path) if path else HERE / "hand.json").read_text(encoding="utf-8"))["parts"]


def load_truth(which, hand=None):
    """{mpn: {pins: [[n, name]], footprint, numbers, hand: {...}, skip: [kinds]}} of one set."""
    hand = load_hand() if hand is None else hand
    out = {}
    if which == "110":
        st = R.load_set("kicad-v1")
        errata = R.load_errata("kicad-v1")
        for c in R.select(st["cases"], limit=110):
            e = errata.get(c["mpn"]) or {}
            fp = R.reference_for(c, errata)
            h = _from_errata(e)
            for k, v in (hand.get(c["mpn"]) or {}).items():
                h[k] = dict(h.get(k) or {}, **v) if k in ("pins", "package") and isinstance(v, dict) else v
            out[c["mpn"]] = {"pins": c["pins"], "footprint": fp, "numbers": R.reference_numbers(c, errata, st["references"]),
                             "hand": h, "skip": [], "mpn": c["mpn"], "from": c.get("from") or {}, "case": c, "errata": errata}
    elif which == "aside":
        for mpn, c in json.loads((HERE / "aside.json").read_text(encoding="utf-8"))["parts"].items():
            out[mpn] = {"pins": c.get("pins") or [], "footprint": c.get("footprint") or "", "numbers": c.get("numbers"),
                        "hand": hand.get(mpn) or {}, "skip": c.get("skip") or [], "from": c, "half": half_of(mpn)}
    else:
        raise SystemExit(f"no truth set {which!r} (110 or aside)")
    return out


def for_document(truth, read):
    """The truth for the PDF this read was made from. A hand entry with "doc" (sha256 beginnings) was read off that very
    file: a read of another edition is judged without it, by the errata and KiCad."""
    h, doc = truth["hand"], (read or {}).get("doc") or ""
    if not h.get("doc") or not doc or any(doc.startswith(d) for d in h["doc"]):
        return truth
    return dict(truth, hand=_from_errata((truth.get("errata") or {}).get(truth.get("mpn")) or {}))


def _from_errata(e):
    """The eval set's hand-checked errata as hand truth: pin names, a whole pin list, the maker's land."""
    h = {}
    if e.get("symbol_names"):
        h["pins"] = {str(n): [s] for n, s in e["symbol_names"]["ours"]}
        h["pins_why"] = e["symbol_names"]["why"]
    if e.get("symbol_pins"):
        h["pins"] = {str(n): [s] for n, s in e["symbol_pins"]["ours"]}
        h["pins_all"], h["pins_why"] = True, e["symbol_pins"]["why"]
    if e.get("land"):
        h["land"] = {k: v for k, v in e["land"].items() if isinstance(v, (int, float))}
        h["land_why"] = e["land"]["why"]
    return h


# ------------------------------------------------------------------------------------------------ comparing names
def plain(s):
    """A pin name without what a drawing's typesetting adds: case, spaces, bars, _ - . , brackets (GPIO_1 = GPIO1).
    A name that is only a sign (a bridge's + - ~) stays itself."""
    if re.fullmatch(r"[+\-\u2212\u2013~]", str(s or "").strip()):
        return {"\u2212": "-", "\u2013": "-"}.get(str(s).strip(), str(s).strip())
    s = S.norm_name(s)
    return re.sub(r"[.,()\[\]:'\"]", "", s.replace("Μ", "U")) or s


def same_name(ours, want, mine, theirs, strict=False):
    """-> the rule under which the two names are one pin's name, or "". mine / theirs: every name of the two symbols.
    strict (the truth was seen on the page): only typesetting and the aliases a name itself lists are forgiven."""
    if len(plain(ours)) == 1 and not plain(ours).isalnum():              # a sign: + - ~
        return "same" if plain(ours) == plain(want) else ""
    if S.active_low(ours, mine) != S.active_low(want, theirs) and not _marks_agree(ours, want, mine, theirs):
        return ""
    if strict and not _bars_kept(ours, want, mine, theirs):
        return ""
    if plain(ours) == plain(want):
        return "same" if str(ours) == str(want) else "typesetting"
    from ..crosscheck import _names
    from ..pin_drawing import _one_of
    if _one_of(ours, want, (list(mine), list(theirs))):
        return "some of the pin's functions"
    if _names(ours) & _names(want):
        return "alias in the name"
    if strict:
        return ""
    if S.same_name(S.norm_name(ours), S.norm_name(want)):
        return "GND/VSS, VIN/VI, VOUT/VO, EP/PAD"
    if S.short_form(ours, want):
        return "KiCad's short form"
    if S.one_of(ours, want):
        return "some of the pin's functions"
    if S.opamp(ours, want):
        return "op-amp sign / rail"
    from ..crosscheck import names_agree
    if names_agree(ours, want):
        return "exposed pad named by its net"
    return ""


def _bars_kept(ours, want, mine, theirs):
    """RD/SCLK for ~{RD}/SCLK, or VCC_LO for ~{VCC}_LO, lost a bar, though the whole name is active low in neither."""
    return "~{" not in ours + want or ours.count("~{") == want.count("~{") or _marks_agree(ours, want, mine, theirs)


def _marks_agree(ours, want, mine, theirs):
    """Multi-function names carry a bar per function (~{RESET}/PB5): each shared function must carry the same."""
    from ..crosscheck import norm_pin_name
    from ..pin_drawing import _alternates
    a = {norm_pin_name(t): S.active_low(t, mine) for t in _alternates(ours)}
    b = {norm_pin_name(t): S.active_low(t, theirs) for t in _alternates(want)}
    both = set(a) & set(b) - {""}
    return max(len(a), len(b)) > 1 and bool(both) and all(a[k] == b[k] for k in both)


# ------------------------------------------------------------------------------------------------ the facts of one part
def facts(read, truth):
    """[{kind, fact, got, want, verdict, by, how, note}] for one part."""
    rows, truth = [], for_document(truth, read)

    def add(kind, fact, verdict, got=None, want=None, by="", how="", note=""):
        if kind in ("pin_name", "pin_number"):
            if "pins" in truth["skip"]:
                return
            if truth["hand"].get("pins_elsewhere") and verdict in ("disputed", "missing"):
                if got is None:                       # the read is right to have none
                    return
                verdict, by, note = "unknown", "", "the pin list is not in this document"
        rows.append({"kind": kind, "fact": fact, "got": got, "want": want, "verdict": verdict, "by": by, "how": how, "note": note})
    if read is None or read.get("ext") is None:
        return [{"kind": "package", "fact": "read", "got": None, "want": None, "verdict": "missing", "by": "", "how": "",
                 "note": (read or {}).get("error") or "no read"}]
    _pin_facts(read, truth, add)
    _package_facts(read, truth, add)
    _land_facts(read, truth, add)
    return rows


def _natural(s):
    return S._natural(s)


def _pin_facts(read, truth, add):
    h = truth["hand"]
    pins = [(str(p["num"]).strip(), str(p.get("name") or "")) for p in read["ext"].get("pins") or []]
    mine = {}
    for n, s in pins:
        mine.setdefault(n, s)
    twice = {n for n, s in pins if S.norm_name(mine[n]) != S.norm_name(s)}
    ref = truth["pins"]
    if truth.get("errata") is not None:
        ref = R.reference_pins(truth["case"], truth["errata"], pins)
    kicad = {str(n): str(s) for n, s in ref or []}
    seen = {str(n): (v if isinstance(v, list) else [v]) for n, v in (h.get("pins") or {}).items()}
    absent, optional = {str(n) for n in h.get("not_pins") or []}, {str(n) for n in h.get("optional_pins") or []}
    want = dict(seen) if h.get("pins_all") else {**{n: [s] for n, s in kicad.items() if n not in absent}, **seen}
    if not want:
        for n in mine:
            add("pin_number", n, "unknown", n)
            add("pin_name", n, "unknown", mine[n])
        return
    all_mine = list(mine.values())
    all_want = [v[0] for v in want.values()]
    by = {n: "hand" if n in seen else "kicad" for n in want}
    nums_by = "hand" if h.get("pins_all") else "kicad"
    top = max((int(n) for n in want if n.isdecimal()), default=0)
    # a bridge drawn without numbers: either end may be pin 1, but its two ends never read the same sign
    ends = sorted((n for n, v in seen.items() if {plain(x) for x in v} == {"+", "-"}), key=_natural)
    end = ends[1] if len(ends) == 2 else None
    for n in sorted(want, key=_natural):
        if n in mine:
            add("pin_number", n, "right", n, n, by[n])
        elif n not in optional:
            add("pin_number", n, "missing" if by[n] == "hand" else "disputed", None, n, by[n],
                note="" if by[n] == "hand" else "KiCad has this pin, the read has not")
        elif by[n] == "hand":
            continue
        name = want[n][0]
        if not plain(name) or re.fullmatch(r"PIN\d+", plain(name)) or name.strip() == n and by[n] == "kicad":
            if n in mine and by[n] == "kicad":
                add("pin_name", n, "unknown", mine[n], name, "", note="KiCad gives the pin no name")
            continue
        if n not in mine:
            if n not in optional:
                add("pin_name", n, "missing" if by[n] == "hand" else "disputed", None, name, by[n])
            continue
        if n in twice:
            add("pin_name", n, "wrong", " / ".join(s for m, s in pins if m == n), name, by[n], note="pin number read twice")
            continue
        how = ""
        for w in want[n]:
            how = how or same_name(mine[n], w, all_mine, all_want, strict=by[n] == "hand")
        if how and how not in ("same", "typesetting"):   # a loose match that is exactly another pin's name is a swap
            other = [m for m in want if m != n and plain(want[m][0]) == plain(mine[n]) and plain(want[m][0]) != plain(name)
                     and not (m in mine and plain(mine[m]) == plain(mine[n]))]
            how = "" if other else how
        if how and n == end and plain(mine[n]) == plain(mine.get(ends[0], "")):
            how = ""
        add("pin_name", n, "right" if how else "wrong" if by[n] == "hand" else "disputed", mine[n], name, by[n], how)
    for n in sorted(set(mine) - set(want), key=_natural):
        nm = S.norm_name(mine[n])
        if n in optional:
            add("pin_number", n, "right", n, n, "hand", note="the datasheet draws it and gives it no number")
        elif n in absent or nums_by == "hand":
            add("pin_number", n, "wrong", n, None, "hand", note="no such pin in the datasheet")
        elif S.NC_RX.match(nm or ""):
            add("pin_number", n, "unknown", n, None, "", note="no-connect: KiCad leaves these out")
        elif n.isdecimal() and int(n) == top + 1 and (S.pad_or_nc(nm) or nm in {S.norm_name(s) for s in mine.values() if s != mine[n]}
                                                      or S.rail(nm)):
            add("pin_number", n, "unknown", n, None, "", note="exposed pad: not in KiCad's symbol")
        else:
            add("pin_number", n, "disputed", n, None, "kicad", note=f"not in KiCad's symbol ({mine[n]!r})")


def _nums(d):
    return {k: d[k] for k in ("min", "nom", "max") if isinstance(d, dict) and isinstance(d.get(k), (int, float))}


def _mid(d):
    d = _nums(d)
    if not d:
        return None
    return d["nom"] if "nom" in d else (min(d.values()) + max(d.values())) / 2


def read_body(spec):
    """The read's body as two {min, nom, max}, from its dimensions or a pad table's body box."""
    a, b = _nums(spec.get("body_length") or {}), _nums(spec.get("body_width") or {})
    if a and b:
        return a, b
    box = S._table_body(spec) if spec.get("pad_table") else None
    return ({"nom": box[0]}, {"nom": box[1]}) if box else None


def _dim_is(got, want, tol):
    """A read dimension against a truth: a number, [low, high] anywhere between, or {min, nom, max} as printed (every
    bound both give must agree)."""
    if isinstance(want, list):
        return want[0] - tol <= _mid(got) <= want[1] + tol
    g = _nums(got)
    if isinstance(want, (int, float)):                    # inside the read's own range, one no wider than a tolerance
        lo, hi = min(g.values()), max(g.values())
        return lo - tol <= want <= hi + tol and hi - lo <= max(0.2 * want, 4 * tol)
    both = set(g) & set(want)
    if "nom" in g and "nom" not in both and not min(want.values()) - tol <= g["nom"] <= max(want.values()) + tol:
        return False
    if both:
        return all(abs(got[k] - want[k]) <= tol for k in both)
    return min(want.values()) - tol <= _mid(got) <= max(want.values()) + tol


def _package_facts(read, truth, add):
    spec, hp = read["spec"], truth["hand"].get("package") or {}
    raw = (read["ext"].get("package") or {})
    k = kicad_package(truth["footprint"], truth["numbers"]) if truth["footprint"] else {}
    if truth.get("numbers") is None and truth["footprint"]:
        k["pin_count"] = None

    def judge(fact, got, want_h, want_k, same, tol_h, tol_k):
        if want_h is False:                           # looked: not printed. Nothing to read, and a value is invented
            if got is not None:
                add("package", fact, "wrong", got, None, "hand", note="the datasheet does not print it")
        elif want_h is not None:
            v = "missing" if got is None else "right" if same(got, want_h, tol_h) else "wrong"
            add("package", fact, v, got, want_h, "hand")
        elif want_k is not None:
            v = "right" if got is not None and same(got, want_k, tol_k) else "disputed"        # KiCad only confirms
            add("package", fact, v, got, want_k, "kicad", note="" if got is not None else "KiCad has it, the read has not")
        elif got is not None:
            add("package", fact, "unknown", got)
    fam = family_of(raw.get("name"), spec.get("package_type")) or family_of(raw.get("description"))
    judge("family", fam or raw.get("package_type"), hp.get("family"), k.get("family"), lambda g, w, _: g == w, 0, 0)
    pc = spec.get("pin_count")
    if pc is None and spec.get("pad_table"):
        pads = _table_pads(spec) or []
        pc = len({p[0] for p in pads if p[0] and not re.fullmatch(r"(?i)MP\d*|SH\d*", p[0])}) or None
    if pc is None:                                    # left blank: the app takes it from the read's own pin list
        pc = D._pin_count_from(spec, read["ext"])[0] or pc
    if pc is None and spec.get("rows") and spec.get("cols") and not spec.get("depopulated") and not spec.get("ball_map"):
        pc = spec["rows"] * spec["cols"]
    if pc is None and spec.get("package_type") == "bga":                  # no grid either: the balls it lists
        pc = len({str(p["num"]) for p in read["ext"].get("pins") or []}) or None
    listy = lambda w: w if isinstance(w, list) or w is None or w is False else [w]
    judge("pin_count", pc, listy(hp.get("pin_count")), k.get("pin_count"), lambda g, w, _: g in w, 0, 0)

    def body_same(g, w, tol):
        return any(_dim_is(x, w[0], tol) and _dim_is(y, w[1], tol) for x, y in (g, g[::-1]))
    judge("body", read_body(spec), hp.get("body"), k.get("body"), body_same, TOL_MM, TOL_KICAD_BODY)
    judge("pitch", spec.get("pitch"), hp.get("pitch"), k.get("pitch"),
          lambda g, w, t: any(abs(g - x) <= t for x in listy(w)), TOL_PITCH, TOL_PITCH)


LAND = ("pad_length", "pad_width", "pad_center", "pad_center_y", "ep_across", "ep_along", "tab_length", "tab_width", "tab_center",
        "tab_pitch", "land_diameter", "drill")


def read_land(spec):
    land = dict(spec.get("land") or {})
    for k in ("land_diameter", "drill"):
        if _mid(spec.get(k) or {}) is not None:
            land[k] = _mid(spec[k])
    return {k: v for k, v in land.items() if k in LAND and isinstance(v, (int, float))}


def _table_pads(spec):
    """A pad table as [num, x, y, w, h, drill] rows in mm; None when it cannot be laid out."""
    from .. import footprint_adv as FA
    try:
        pads = FA.table_layout(copy.deepcopy(spec))[0]
    except Exception:                                 # noqa: BLE001 -- a table with sizes left blank does not lay out
        return None
    big = lambda d: max((v for v in d if isinstance(v, (int, float))), default=0.0) if isinstance(d, (list, tuple)) else d or 0.0
    return [[p["num"], p["x"], p["y"], p["w"], p["h"], big(p.get("drill"))] for p in pads]      # a slot: its longer side


def _land_facts(read, truth, add):
    h, spec = truth["hand"], read["spec"]
    want, got = h.get("land"), read_land(spec)
    if spec.get("pad_table") or want is None and isinstance(h.get("pads"), list):
        return _table_facts(read, truth, add)
    if want is None:
        for k, v in got.items():
            ok = k in _kicad_land(truth["numbers"], got)
            add("land", k, "right" if ok else "unknown", v, v if ok else None, "kicad" if ok else "")
        return
    if want is False or want == {}:                   # looked: the datasheet recommends no land
        for k, v in got.items():
            add("land", k, "wrong", v, None, "hand", note="the datasheet prints no such land")
        return
    if "tab_pitch" in want and "pad_center" in got and "tab_center" in got:      # where between them is 0 is free
        got = {k: v for k, v in dict(got, tab_pitch=got["pad_center"] + got["tab_center"]).items() if k not in ("pad_center", "tab_center")}
    for k in LAND:
        w = want.get(k)
        if w is None and k in got:
            if k == "pad_center_y" and abs(got[k] - got.get("pad_center", got[k])) <= TOL_MM:
                continue
            add("land", k, "wrong" if h.get("land_all") else "unknown", got[k], None, "hand" if h.get("land_all") else "")
        elif w is not None and k not in got:
            if k in (h.get("land_optional") or []):
                continue
            add("land", k, "missing", None, w, "hand")
        elif w is not None:
            ways = [(k, w)]
            if k in ("ep_across", "ep_along") and "ep_across" in want and "ep_along" in want and h.get("ep_square_on"):
                ways.append((k, want["ep_along" if k == "ep_across" else "ep_across"]))
            ok = any(_land_is(got[k], x) for _, x in ways)
            add("land", k, "right" if ok else "wrong", got[k], w, "hand")


def _land_is(v, want):
    """want: a number, [low, high] as printed, or {"any": [...]} where the sheet draws two (mask opening and copper)."""
    if isinstance(want, dict):
        return any(_land_is(v, x) for x in want["any"])
    lo, hi = want if isinstance(want, list) else (want, want)
    return lo - TOL_MM <= v <= hi + TOL_MM


def _kicad_land(numbers, got):
    """Which of the read's land values KiCad's own pads show too (within TOL_MM): a maker's land KiCad took as well."""
    pads = [p for p in (numbers or {}).get("pads") or [] if p[0]]
    if not pads:
        return set()
    cx, cy = S._centre(pads)
    near = lambda a, b: a is not None and abs(a - b) <= TOL_MM
    out = set()
    for p in pads:
        for x, l, w in ((abs(p[1] - cx), p[3], p[4]), (abs(p[2] - cy), p[4], p[3])):
            if near(got.get("pad_length"), l) and near(got.get("pad_width"), w):
                out |= {"pad_length", "pad_width"}
                out |= {k for k in ("pad_center", "pad_center_y") if near(got.get(k), x)}
            if near(got.get("ep_across"), l) and near(got.get("ep_along"), w):
                out |= {"ep_across", "ep_along"}
            if near(got.get("tab_length"), l) and near(got.get("tab_width"), w):
                out |= {"tab_length", "tab_width"} | ({"tab_center"} if near(got.get("tab_center"), x) else set())
        if near(got.get("land_diameter"), p[3]):
            out.add("land_diameter")
        if p[5] and near(got.get("drill"), p[5]):
            out.add("drill")
    return out


def _table_facts(read, truth, add):
    h = truth["hand"]
    pads = _table_pads(read["spec"])
    ref, by = (h["pads"], "hand") if isinstance(h.get("pads"), list) else ((truth["numbers"] or {}).get("pads") or [], "kicad")
    if h.get("land") is False:
        if pads:
            add("land", "pad table", "wrong", len(pads), None, "hand", note="the datasheet prints no such land")
        return
    if pads is None:
        add("land", "pad table", "missing" if by == "hand" else "unknown", None, len(ref) or None, by if by == "hand" else "",
            note="no pad table, or one that cannot be laid out (sizes left blank)")
        return
    ref = [p for p in ref if p[0] or p[5]]
    if not ref:
        for p in pads:
            add("land", f"pad {p[0] or 'hole'}", "unknown", p[1:])
        return
    best = None
    for k in range(4):                                # the same land drawn another way round; never mirrored
        t = S._turn({"pads": pads, "courtyard": []}, k)["pads"]
        shared = {p[0] for p in t if p[0]} & {p[0] for p in ref if p[0]}
        a, b = [p for p in t if p[0] in shared] or t, [p for p in ref if p[0] in shared] or ref
        (mx, my), (rx, ry) = S._centre(a), S._centre(b)
        t = [[p[0], p[1] - mx + rx, p[2] - my + ry, *p[3:]] for p in t]
        left, pairs = list(t), []
        for r in ref:
            c = [p for p in left if p[0] == r[0]]
            q = min(c, key=lambda p: (p[1] - r[1]) ** 2 + (p[2] - r[2]) ** 2) if c else None
            if q:
                left.remove(q)
            pairs.append((r, q))
        off = [max(abs(q[1] - r[1]), abs(q[2] - r[2])) if q else 9.9 for r, q in pairs]
        rank = (-sum(o <= TOL_PAD for o in off), sum(off))
        if best is None or rank < best[0]:
            best = (rank, pairs, left)
    bad = "wrong" if by == "hand" else "unknown"      # KiCad's own land differs: says nothing about the read
    for r, q in best[1]:
        nm = f"pad {r[0]}" if r[0] else "hole"
        if q is None:
            add("land", f"{nm} place", "missing" if by == "hand" else "unknown", None, r[1:3], by if by == "hand" else "")
            continue
        ok = max(abs(q[1] - r[1]), abs(q[2] - r[2])) <= TOL_PAD
        add("land", f"{nm} place", "right" if ok else bad, [round(v, 3) for v in q[1:3]], r[1:3], by if ok or by == "hand" else "")
        if r[5] and q[5]:                             # a hole: the drawing prints its diameter, seldom the copper around it
            ok = abs(q[5] - r[5]) <= TOL_PAD
            add("land", f"{nm} hole", "right" if ok else bad, q[5], r[5], by if ok or by == "hand" else "")
        elif not r[5]:
            ok = max(abs(q[3] - r[3]), abs(q[4] - r[4])) <= TOL_PAD
            add("land", f"{nm} size", "right" if ok else bad, q[3:5], r[3:5], by if ok or by == "hand" else "")
    for q in best[2]:
        add("land", f"pad {q[0]} extra" if q[0] else "hole extra", bad, [round(v, 3) for v in q[1:]], None, by if by == "hand" else "")


# ------------------------------------------------------------------------------------------------ the score of a run
def cause_hint(read, truth, row):
    """What the score itself can say of why a fact is wrong or missing; '' when only the page can tell."""
    page = (truth["hand"].get("page") or {}).get(row["kind"])
    if page and read and read.get("pages") and page not in read["pages"]:
        return f"page not sent (printed on p{page}, sent {read['pages']})"
    if row["kind"] == "land" and read and row["got"] is not None and isinstance(row["want"], (int, float)):
        raw = ((read["ext"].get("package") or {}).get("land") or {}).get(row["fact"])
        if isinstance(raw, (int, float)) and abs(raw - row["want"]) <= TOL_MM:
            return "our conversion (the read itself has the right value)"
    return ""


def score_run(folder, which="110", half="both", hand=None, pins="read"):
    """{parts: {mpn: {facts, half, all_right}}, not_read: [...], table: {kind: Counter}, headline: {...}}"""
    reads = load_reads(folder)
    if pins == "app":
        reads = {k: with_final_pins(v) for k, v in reads.items()}
    truth = load_truth(which, hand)
    if which == "aside" and half != "both":
        truth = {k: v for k, v in truth.items() if v["half"] == half}
    by_norm = {norm_mpn(k): v for k, v in reads.items()}
    parts, not_read = {}, []
    for mpn, t in truth.items():
        rd = reads.get(mpn) or by_norm.get(norm_mpn(mpn))
        if rd is None:
            not_read.append(mpn)
            continue
        rows = facts(rd, t)
        for r in rows:
            if r["verdict"] in ("wrong", "missing"):
                r["cause"] = cause_hint(rd, t, r)
        parts[mpn] = {"facts": rows, "half": t.get("half", ""), **verdict(rows)}
    return {"set": which, "half": half, "pins": pins, "dir": str(folder), "parts": parts, "not_read": sorted(not_read),
            "no_truth": len([p for p in reads if norm_mpn(p) not in {norm_mpn(m) for m in truth}]), **tally(parts)}


def verdict(rows):
    """state: 'right' = every fact that has a truth is right and pins or package were judged at all; 'error' = something
    wrong or missing; 'open' = no error, but a disputed fact is not settled."""
    c = Counter(r["verdict"] for r in rows)
    judged = c["right"] and any(r["verdict"] == "right" and r["kind"] in ("pin_number", "package") for r in rows)
    return {"state": "error" if c["wrong"] or c["missing"] else "open" if c["disputed"] or not judged else "right",
            "unknown": c["unknown"]}


def tally(parts):
    table = {k: Counter() for k in KINDS}
    by, how = Counter(), Counter()
    for p in parts.values():
        for r in p["facts"]:
            table[r["kind"]][r["verdict"]] += 1
            if r["verdict"] != "unknown":
                by[r["by"] or "-"] += 1
            if r["kind"] == "pin_name" and r["verdict"] == "right":
                how[r["how"]] += 1
    st = Counter(p["state"] for p in parts.values())
    kinds = {k: sum(1 for p in parts.values() if any(r["kind"] == k and r["verdict"] in ("right", "wrong", "missing") for r in p["facts"])
                    and all(r["verdict"] in ("right", "unknown") for r in p["facts"] if r["kind"] == k)) for k in KINDS}
    return {"table": table, "by": by, "how": how, "headline": {"read": len(parts), **{k: st[k] for k in ("right", "error", "open")},
                                                              "right_and_all_known": sum(p["state"] == "right" and not p["unknown"] for p in parts.values())},
            "parts_right_by_kind": kinds}


# ------------------------------------------------------------------------------------------------ printing
def _s(v):
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, dict):
        return "..".join(f"{x:g}" for x in v.values())
    if isinstance(v, (list, tuple)):
        return " x ".join(_s(x) for x in v)
    return "-" if v is None else str(v)


def md(res, parts=False, facts_of=(), show_check=False):
    h, t = res["headline"], res["table"]
    where = {"110": "the 110 benchmark parts", "aside": f"the set-aside parts ({res['half']} half)" if res["half"] != "both"
             else "the set-aside parts (both halves)"}[res["set"]]
    out = [f"### {where}: {res['dir']}", "",
           f"**Parts with every fact right: {h['right']} of {h['read']} read.** {h['error']} have a wrong or missing fact, {h['open']} "
           f"only a disputed one. In {h['right_and_all_known']} of the right ones every fact has a truth. {len(res['not_read'])} parts of the set have no read here.", "",
           "| Fact | Right | Wrong | Missing | Truth unknown | of it disputed | Right of those judged | Parts with all of these right |",
           "|---|---|---|---|---|---|---|---|"]
    tot = Counter()
    for k in KINDS:
        tot.update(t[k])
    for k, c in [(k, t[k]) for k in KINDS] + [("all", tot)]:
        n = c["right"] + c["wrong"] + c["missing"]
        pr = res["parts_right_by_kind"].get(k, h["right"])
        out.append(f"| {k.replace('_', ' ')} | {c['right']} | {c['wrong']} | {c['missing']} | {c['unknown'] + c['disputed']} | {c['disputed']} | "
                   + (f"{100 * c['right'] / n:.2f} %" if n else "-") + f" | {pr} |")
    out += ["", "Judged by: " + ", ".join(f"{k} {v}" for k, v in res["by"].most_common())
            + ". Names right because: " + ", ".join(f"{k} {v}" for k, v in res["how"].most_common()) + "."]
    hidden = [m for m, p in res["parts"].items() if p["half"] == "check" and not show_check]
    show = {m: p for m, p in res["parts"].items() if m not in hidden}
    if hidden and (parts or facts_of):
        out += ["", f"{len(hidden)} parts of the check half are counted above and not listed (--show-check)."]
    if parts and show:
        out += ["", "| Part | State | " + " | ".join(f"{k.replace('_', ' ')} (r/w/m/?)" for k in KINDS) + " |", "|---" * (2 + len(KINDS)) + "|"]
        for m, p in sorted(show.items()):
            cells = []
            for k in KINDS:
                c = Counter(r["verdict"] for r in p["facts"] if r["kind"] == k)
                cells.append(f"{c['right']}/{c['wrong']}/{c['missing']}/{c['unknown'] + c['disputed']}")
            out.append(f"| {m} | {p['state']} | " + " | ".join(cells) + " |")
    for v in facts_of:
        rows = [(m, r) for m, p in sorted(show.items()) for r in p["facts"] if r["verdict"] == v]
        out += ["", f"{v} ({len(rows)}):", ""] + _listed(rows)
    return "\n".join(out) + "\n"


def _listed(rows, most=12):
    """One line per fact; past `most` of one kind in one part (a 256-ball package) only their count."""
    out, n = [], Counter()
    for m, r in rows:
        n[m, r["kind"]] += 1
        if n[m, r["kind"]] <= most:
            out.append(f"- {m} {r['kind'].replace('_', ' ')} {r['fact']}: read {_s(r['got'])}, "
                       f"{'datasheet' if r['by'] == 'hand' else 'KiCad'} {_s(r['want'])}"
                       + (f"; {r['note']}" if r["note"] else "") + (f"; {r['cause']}" if r.get("cause") else ""))
    return out + [f"- {m} {k.replace('_', ' ')}: {c - most} more" for (m, k), c in n.items() if c > most]


def against(a, b):
    """Facts that changed between two runs, on the parts both read: what a change to the extraction gained and lost."""
    both = sorted(set(a["parts"]) & set(b["parts"]))
    key = lambda p: {(r["kind"], r["fact"]): r["verdict"] for r in p["facts"]}
    ch = Counter()
    for m in both:
        x, y = key(a["parts"][m]), key(b["parts"][m])
        ch.update((x.get(k, "-"), y.get(k, "-")) for k in set(x) | set(y) if x.get(k, "-") != y.get(k, "-"))
    n = lambda r: sum(r["parts"][m]["state"] == "right" for m in both)
    return "\n".join([f"### On the {len(both)} parts both runs read", "", f"Every fact right: {n(a)} against {n(b)}.", "",
                      "| was (second run) | is (first run) | facts |", "|---|---|---|"]
                     + [f"| {y} | {x} | {c} |" for (x, y), c in ch.most_common()]) + "\n"


def public(res, show_check=False):
    """The result as JSON; the check half's parts are left out unless asked for."""
    parts = {m: p for m, p in res["parts"].items() if show_check or p["half"] != "check"}
    return dict(res, parts=parts, not_read=[m for m in res["not_read"] if show_check or res["set"] != "aside" or half_of(m) != "check"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m ecadlib.eval.extraction_score", description=__doc__.split("\n")[0])
    ap.add_argument("dir")
    ap.add_argument("--set", default="110", choices=("110", "aside"))
    ap.add_argument("--half", default="both", choices=("tune", "check", "both"), help="of the set-aside set")
    ap.add_argument("--pins", default="read", choices=("read", "app"),
                    help="app: judge the pins the app built from the read (<part>.json), not the read itself")
    ap.add_argument("--parts", action="store_true", help="one line per part")
    ap.add_argument("--facts", nargs="*", default=[], choices=VERDICTS, help="list the facts with these verdicts")
    ap.add_argument("--against", help="a second run: compare on the parts both read")
    ap.add_argument("--show-check", action="store_true", help="also list parts of the check half (then it is no check half any more)")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    res = score_run(a.dir, a.set, a.half, pins=a.pins)
    text = md(res, a.parts, a.facts, a.show_check)
    if a.against:
        text += "\n" + against(res, score_run(a.against, a.set, a.half, pins=a.pins))
    print(text)
    if a.md:
        Path(a.md).write_text(text, encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps(public(res, a.show_check), indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
